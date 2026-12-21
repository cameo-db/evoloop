"""One structured EvoLoop request per native Antigravity CLI process.

The CLI reads one JSON event from stdin and exits at EOF. Only the terminal
result supplies the reply. Intermediate events, stderr and authentication
diagnostics can all contain private data.
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import re
import subprocess
import threading
import time

from .base import BackendUnavailable, ModelError, QUOTA_PATTERN, QuotaExhausted, quota_reset_time
from .structured_cli import StructuredCLIBackend, checked_reply, record_tokens, reported_usage

# Pin session permissions even on machines configured for unattended edits.
# A separate trusted CLI profile is still needed for any global hooks.
SETTINGS = {
    "agentMode": "", "toolPermission": "strict", "allowNonWorkspaceAccess": False,
    "permissions": {"deny": ["command(*)", "read_file(*)", "write_file(*)",
                             "read_url(*)", "execute_url(*)", "mcp(*)"]},
}


def build_argv(binary, folder, model, effort, timeout):
    """Run locally with an isolated working directory and a single stdin turn."""
    args = [binary, "--no-server", "--disable-slash-commands", "--settings", json.dumps(SETTINGS),
            "--input-format", "stream-json", "--output-format", "stream-json",
            "--json-schema", str(folder / "schema.json"), "--print-timeout", f"{math.ceil(timeout * 1000)}ms"]
    if model and model != "antigravity-default":
        args += ["--model", model]
    if effort and effort != "model_default":
        args += ["--effort", effort]
    return args


def parse_result(proc, role, spec, usage):
    """Accept one successful terminal result that matches the role's schema."""
    result = None
    for line in (proc.stdout or "").split("\n"):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except (ValueError, RecursionError):
            raise ModelError("Invalid Antigravity CLI JSON stream") from None
        if not isinstance(event, dict) or result is not None:
            raise ModelError("Expected one terminal Antigravity CLI result")
        if event.get("event") == "init":
            init = event.get("init")
            if not isinstance(init, dict) or init.get("permission_mode") == "always-proceed":
                raise ModelError("Unexpected Antigravity CLI session permissions")
            if isinstance(init.get("model"), str) and init["model"]:
                usage["model"] = init["model"]
        elif event.get("event") == "step_update":
            step = event.get("step_update")
            if not isinstance(step, dict) or step.get("step_type") == "tool":
                raise ModelError("Antigravity CLI reported an unexpected tool step")
        elif event.get("event") == "result":
            result = event.get("result")
            if not isinstance(result, dict):
                raise ModelError("Malformed Antigravity CLI result")
        else:
            raise ModelError("Unknown Antigravity CLI event")
    result = result or {}
    record_tokens(usage, result.get("usage"))
    if proc.returncode or result.get("status") != "SUCCESS":
        # A refusal after generation still consumed the call.
        if reported_usage(usage):
            raise ModelError("Antigravity CLI reported token usage but the request failed.")
        # Look for account refusals in errors only, never in generated content.
        failure = str(result.get("error") or "") + "\n" + (proc.stderr or "")
        message = failure.replace("_", " ")
        detail = message.lower()
        if "account verification is required" in detail or "account verification required" in detail:
            raise BackendUnavailable("Antigravity requires account verification. Complete verification with Google, "
                                     "run 'agy login' and resume the search.")
        if any(phrase in detail for phrase in ("authentication required", "authentication failed", "not signed in")):
            raise BackendUnavailable("Antigravity login required. Run 'agy login' and resume the search.")
        if QUOTA_PATTERN.search(message) or "resource exhausted" in detail:
            raise QuotaExhausted("Antigravity account usage limit reached", quota_reset_time(message))
        if not result and not proc.returncode:
            raise ModelError("Missing Antigravity CLI result")
        raise ModelError(f"Antigravity CLI failed (exit {proc.returncode}). Check the CLI version, model and effort.")
    return checked_reply("Antigravity", role, result.get("structured_output"), spec)


class AntigravityCLIBackend(StructuredCLIBackend):
    provider, command = "Antigravity", "agy"
    start_errors = OSError
    start_message = "Cannot start Antigravity CLI. Check 'agy' on PATH and resume."

    def __init__(self, cfg, binary="agy"):
        super().__init__(cfg, binary)
        self._login_lock = threading.Lock()
        self._signed_in = False

    def _check_login(self, folder, timeout):
        # A headless call without credentials can wait for interactive authorization.
        # Check once, only when the search actually needs its first agent call.
        with self._login_lock:
            if self._signed_in:
                return
            try:
                proc = subprocess.run([self.binary, "login", "--status"], cwd=folder, stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=min(timeout, 15))
            except OSError:
                raise BackendUnavailable("Cannot start Antigravity CLI. Install 'agy' on PATH and resume the search.") from None
            except subprocess.TimeoutExpired:
                raise BackendUnavailable("Antigravity login check timed out. Check 'agy login --status' and resume.") from None
            if proc.returncode:
                raise BackendUnavailable("Antigravity login required. Run 'agy login', complete any requested "
                                         "account verification and resume the search.")
            self._signed_in = True

    def _usage_reset(self, folder, timeout):
        """Only trust a single exhausted model pool. The refusal does not identify a pool."""
        try:
            proc = subprocess.run([self.binary, "usage"], cwd=folder, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  encoding="utf-8", timeout=min(timeout, 5))
            row = re.fullmatch(r"[^\t\r\n]+ Models\t(?:Hourly|Daily|Weekly|Monthly) Limit Remaining\t0%\t"
                               r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ)\r?\n?", proc.stdout or "")
            if not proc.returncode and row:
                return datetime.strptime(row[1], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        except (OSError, subprocess.TimeoutExpired, ValueError):
            pass  # Keep the ordinary retry interval if the optional status check fails.
        return None

    def _request(self, role, folder, prompt, spec, usage, timeout):
        usage.update(input_tokens=None, output_tokens=None)
        self._check_login(folder, timeout)
        args = build_argv(self.binary, folder, usage["model"], self.cfg.effort_for(role), timeout)
        request = json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
        proc = subprocess.run(args, input=request, cwd=folder, capture_output=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
        try:
            return parse_result(proc, role, spec, usage)
        except QuotaExhausted as exc:
            reset = exc.reset_at or self._usage_reset(folder, timeout)
            if not reset or reset <= time.time():
                raise
            until = datetime.fromtimestamp(reset, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            raise QuotaExhausted(f"{exc}. Calls paused until {until}.", reset) from None
