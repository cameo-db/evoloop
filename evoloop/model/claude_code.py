"""Backend: Claude Code run non-interactively as a subprocess, with no tools.

Invocation checked against `claude --help` (2.1.311): the prompt goes on standard input,
`--tools ""` disables every built-in tool and `--strict-mcp-config` drops MCP servers.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Tuple

from ..store import finite_number
from .base import BackendUnavailable, QUOTA_PATTERN, ModelError, QuotaExhausted, TransientError, quota_reset_time


def build_argv(binary: str, system: str, model: Any = None, effort: Any = None) -> List[str]:
    argv = [binary, "--print", "--output-format", "json", "--tools", "", "--strict-mcp-config",
            "--disable-slash-commands", "--no-session-persistence", "--system-prompt", system]
    from . import catalog
    effort = catalog.effort_to_send(model, effort)      # an effort the model does not take is left out, not sent to fail
    if effort:   # checked against `claude --help` (2.1.329): low, medium, high, xhigh, max
        argv += ["--effort", str(effort)]
    if model:
        argv += ["--model", str(model)]
    return argv


def _failure(detail: str, status: Any = None, usage: Optional[Dict[str, Any]] = None) -> ModelError:
    """Classify failed turns without copying provider diagnostics to logs or the run ledger."""
    # A session can expire between the CLI's status check and the request. Never
    # release a call if the provider says it already consumed tokens or money.
    spent = usage and any(usage.get(k) for k in ("input_tokens", "output_tokens", "cost_usd"))
    if not spent:
        lower = detail.lower()
        if status == 401 or any(phrase in lower for phrase in (
                "not logged in", "not signed in", "please run /login", "authentication required",
                "invalid api key", "this login reached its time limit and cannot be renewed")):
            return BackendUnavailable("Claude Code login required. Run 'claude auth login' and resume the search.")
        if status == 402 or QUOTA_PATTERN.search(detail):
            return QuotaExhausted("Claude Code account usage limit reached", quota_reset_time(detail))
    # A retry replaces the previous attempt's usage. Do not discard a billed turn.
    if not spent and (status in (408, 409, 429) or (isinstance(status, int) and status >= 500)):
        error = TransientError("Claude Code reported a temporary service error.")
    else:
        error = ModelError("Claude Code request failed. Check the CLI, account and model settings.")
    if usage:
        error.usage = usage
    return error


def parse_output(stdout: str) -> Tuple[str, Dict[str, Any]]:
    """The reply text and token counts from `claude --print --output-format json`."""
    try:
        data = json.loads(stdout)
    except (ValueError, RecursionError):
        raise ModelError("Claude Code returned invalid JSON.") from None
    if isinstance(data, list):  # some versions print the whole event list
        data = next((item for item in reversed(data) if isinstance(item, dict) and item.get("type") == "result"),
                    None)
    if not isinstance(data, dict) or data.get("type") != "result":
        raise ModelError("claude output has no result object")
    usage = data.get("usage") or {}
    models = data.get("modelUsage") or {}
    cost = data.get("total_cost_usd")
    input_keys = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    if not isinstance(usage, dict) or not isinstance(models, dict):
        raise ModelError("Claude Code returned invalid usage data.")
    for key in (*input_keys, "output_tokens"):
        value = usage.get(key)
        if value is not None and (type(value) is not int or value < 0):
            raise ModelError("Claude Code returned an invalid token count.")
    if cost is not None and (not finite_number(cost) or cost < 0):
        raise ModelError("Claude Code returned an invalid cost.")
    if any(not isinstance(m, dict) for m in models.values()):
        raise ModelError("Claude Code returned invalid model usage.")
    # A failed turn may leave the top-level totals empty or zero even though
    # individual models already reported usage. Never add the two sources.
    costs = {name: m["costUSD"] for name, m in models.items() if m.get("costUSD") is not None}
    if any(not finite_number(value) or value < 0 for value in costs.values()):
        raise ModelError("Claude Code returned invalid model usage.")
    if not cost and costs:
        cost = sum(costs.values())
        if not finite_number(cost):
            raise ModelError("Claude Code returned an invalid cost.")
    for key, field in (("input_tokens", "inputTokens"), ("output_tokens", "outputTokens"),
                       ("cache_creation_input_tokens", "cacheCreationInputTokens"),
                       ("cache_read_input_tokens", "cacheReadInputTokens")):
        if not usage.get(key):
            counts = [m[field] for m in models.values() if m.get(field) is not None]
            if any(type(n) is not int or n < 0 for n in counts):
                raise ModelError("Claude Code returned an invalid token count.")
            if counts:
                usage[key] = sum(counts)
    tokens_in = sum(usage.get(key) or 0 for key in input_keys)
    main = max(models, key=lambda name: costs.get(name, 0)) if models else None
    measured = {"input_tokens": tokens_in, "output_tokens": usage.get("output_tokens"), "cost_usd": cost, "model": main}
    result = str(data.get("result") or "")
    if data.get("is_error") or data.get("subtype") != "success":
        raise _failure(result, data.get("api_error_status"), measured)
    return result, measured


class ClaudeCodeBackend:
    def __init__(self, cfg: Any, binary: str = "claude"):
        self.cfg = cfg
        self.binary = shutil.which(binary) or binary

    def call(self, role: str, system: str, user: str, schema: Dict[str, Any],
             context: Any = None) -> Tuple[str, Dict[str, Any]]:
        argv = build_argv(self.binary, system, self.cfg.model_for(role), getattr(self.cfg, "effort_for", lambda _: None)(role))
        with tempfile.TemporaryDirectory(prefix="evoloop-cc-") as cwd:  # no project context is picked up
            try:
                done = subprocess.run(argv, input=user, capture_output=True, encoding="utf-8", errors="replace",
                                      cwd=cwd, timeout=float(self.cfg.model.call_timeout_seconds))
            except (FileNotFoundError, PermissionError):
                raise BackendUnavailable("Cannot start Claude Code. Check 'claude' on PATH and resume the search.") from None
            except subprocess.TimeoutExpired:
                raise TransientError("Claude Code timed out.") from None
            except OSError:
                raise ModelError("Claude Code could not start the request.") from None
        if not done.stdout.strip():
            raise _failure(done.stderr or "")
        return parse_output(done.stdout)
