"""Run the writer, analyst and a limited strategist with an ephemeral, read-only Codex CLI."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from .base import BackendUnavailable, QUOTA_PATTERN, ModelError, QuotaExhausted, quota_reset_time, validate
from .structured_cli import normalize_reply, prepare_request
# Keep the original schema and prompt imports available to existing callers.
from .structured_cli import role_prompt, role_schema, strict_object, writer_schema  # noqa: F401


def build_argv(binary, folder, model, effort):
    args = [binary, "exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check",
            "--sandbox", "read-only", "-c", 'approval_policy="never"', "-c", 'web_search="disabled"',
            "--disable", "shell_tool", "--disable", "unified_exec", "--disable", "apps",
            "--disable", "plugins", "--disable", "hooks", "--disable", "multi_agent_v2",
            "--json", "--color", "never", "--output-schema", str(folder / "schema.json"),
            "--output-last-message", str(folder / "answer.json")]
    if model and model != "codex-default":
        args += ["--model", model]
    if effort and effort != "model_default":
        args += ["-c", "model_reasoning_effort=" + json.dumps(effort)]
    return args + ["-"]


def parse_result(proc, model):
    """Read only token counts, model and failure status from CLI events.

    Diagnostics can include input or credentials. Keep them out of the run
    record, and never infer a quota refusal from the model's answer.
    """
    out = {"cost_usd": None, "model": model, "input_tokens": None, "output_tokens": None}
    failures = []
    failed = bool(proc.returncode)
    for line in (proc.stdout or "").splitlines():
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            continue
        if not isinstance(event, dict):
            continue
        if event.get("type") in ("error", "turn.failed"):
            failures.append(str(event.get("error") or event.get("message") or ""))
            if event["type"] == "turn.failed":
                failed = True
        if event.get("type") in ("turn.completed", "turn.failed") and isinstance(event.get("usage"), dict):
            # One CLI invocation represents one turn. A later failure can
            # repeat the usage summary or omit counts already reported.
            for k in ("input_tokens", "output_tokens"):
                value = event["usage"].get(k)
                if type(value) is int and value >= 0:
                    out[k] = max(out[k] or 0, value)
        if isinstance(event.get("model"), str) and event["model"]:
            out["model"] = event["model"]
    if failed:
        if not (out["input_tokens"] or out["output_tokens"]):
            message = "\n".join(failures + [proc.stderr or ""])
            detail = message.replace("_", " ").lower()
            if any(phrase in detail for phrase in (
                    "not logged in", "not signed in", "not authenticated", "unauthenticated",
                    "authentication required", "authentication failed", "401 unauthorized",
                    "invalid api key", "incorrect api key", "please log out and sign in again")):
                raise BackendUnavailable("Codex login required. Run 'codex login' and resume the search.")
            if QUOTA_PATTERN.search(detail):
                raise QuotaExhausted("Codex account usage limit reached", quota_reset_time(message))
        status = f"exited with status {proc.returncode}" if proc.returncode else "reported a failed turn"
        error = ModelError(f"Codex CLI {status}. Check sign-in and CLI availability.")
        error.usage = out
        raise error
    return out


class CodexCLIBackend:
    def __init__(self, cfg, binary="codex"):
        self.cfg = cfg
        self.binary = shutil.which(binary) or binary

    def call(self, role, system, user, schema, context=None):
        spec, prompt = prepare_request(role, system, user, context, provider="Codex")
        model = self.cfg.model_for(role)
        with tempfile.TemporaryDirectory(prefix="evoloop-codex-") as folder:
            folder = Path(folder)
            (folder / "schema.json").write_text(json.dumps(spec), encoding="utf-8")
            args = build_argv(self.binary, folder, model, self.cfg.effort_for(role))
            timeout = float(self.cfg.model.call_timeout_seconds)
            try:
                proc = subprocess.run(args, input=prompt, cwd=folder, capture_output=True,
                                      encoding="utf-8", errors="replace", timeout=timeout)
            except subprocess.TimeoutExpired:
                # No response is available to price. Preserve the requested model and
                # timeout for the audit without logging partial output or the prompt.
                error = ModelError(f"Codex {role} timed out after {timeout:g} seconds")
                error.usage = {"model": model, "cost_usd": None}
                raise error from None
            except (FileNotFoundError, PermissionError):
                raise BackendUnavailable("Cannot start Codex CLI. Check 'codex' on PATH and resume the search.") from None
            except OSError:
                error = ModelError("Codex CLI could not start the request.")
                error.usage = {"model": model, "cost_usd": None}
                raise error from None
            usage = parse_result(proc, model)
            try:
                reply = json.loads((folder / "answer.json").read_text(encoding="utf-8"))
            except (ValueError, OSError, RecursionError):
                error = ModelError("Codex did not return a JSON answer")
                error.usage = usage
                raise error from None
            if validate(reply, spec):
                error = ModelError(f"Invalid Codex {role} reply: output did not match the requested schema")
                error.usage = usage
                raise error
            return normalize_reply(role, reply, context), usage
