"""Run the writer, analyst and a limited strategist with an ephemeral, read-only Codex CLI."""
from __future__ import annotations

import json
import subprocess

from .base import BackendUnavailable, QUOTA_PATTERN, ModelError, QuotaExhausted, quota_reset_time
from .structured_cli import StructuredCLIBackend, checked_reply, record_tokens, reported_usage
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
    out = dict(cost_usd=None, model=model, input_tokens=None, output_tokens=None)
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
        if event.get("type") in ("turn.completed", "turn.failed"):
            record_tokens(out, event.get("usage"))
        if isinstance(event.get("model"), str) and event["model"]:
            out["model"] = event["model"]
    if failed:
        if not reported_usage(out):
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


class CodexCLIBackend(StructuredCLIBackend):
    provider, command = "Codex", "codex"
    start_errors = (FileNotFoundError, PermissionError)
    start_message = "Cannot start Codex CLI. Check 'codex' on PATH and resume the search."

    def __init__(self, cfg, binary="codex"):
        super().__init__(cfg, binary)

    def _request(self, role, folder, prompt, spec, usage, timeout):
        args = build_argv(self.binary, folder, usage["model"], self.cfg.effort_for(role))
        proc = subprocess.run(args, input=prompt, cwd=folder, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
        usage.update(parse_result(proc, usage["model"]))
        try:
            reply = json.loads((folder / "answer.json").read_text(encoding="utf-8"))
        except (ValueError, OSError, RecursionError):
            raise ModelError("Codex did not return a JSON answer") from None
        return checked_reply(self.provider, role, reply, spec)
