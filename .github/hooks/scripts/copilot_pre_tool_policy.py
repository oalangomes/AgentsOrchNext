"""Repository-scoped safety policy for GitHub Copilot CLI tool execution."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Mapping
from typing import Any

_SHELL_TOOL_NAMES = {"bash", "shell", "execute", "powershell"}

_DENY_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"(?i)(?:^|[;&|]\s*)(?:sudo|su)\b|\brunas\b"),
     "privilege escalation is not allowed from the repository coding harness"),
    (re.compile(r"(?i)\bgit\s+push\b"),
     "Copilot must not push repository refs directly"),
    (re.compile(r"(?i)\bgh\s+pr\s+merge\b"),
     "Copilot must not merge pull requests directly"),
    (re.compile(r"(?i)\bgit\s+reset\s+--hard\b"),
     "destructive git reset is not allowed"),
    (re.compile(r"(?i)\bgit\s+clean\s+-[^\s;|&]*f[^\s;|&]*\b"),
     "destructive git clean is not allowed"),
    (re.compile(r"(?i)\brm\s+-(?=[A-Za-z]*r)(?=[A-Za-z]*f)[A-Za-z]+\s+(?:/|~(?:/|$)|\$HOME(?:/|$)|\.(?:/|$)|\.\.(?:/|$))"),
     "destructive recursive filesystem deletion is not allowed"),
    (re.compile(r"(?i)\b(?:mkfs(?:\.[a-z0-9_-]+)?|fdisk|parted)\b"),
     "filesystem/device mutation is not allowed"),
    (re.compile(r"(?i)\bdd\s+[^\n]*\bof=/dev/"),
     "raw device writes are not allowed"),
    (re.compile(r"(?is)\b(?:curl|wget)\b[^\n|]*\|\s*(?:bash|sh|zsh)\b"),
     "download-and-execute shell pipelines are not allowed"),
    (re.compile(r"(?is)\b(?:iex|invoke-expression)\b[^\n]*(?:irm|invoke-restmethod|iwr|invoke-webrequest)\b"),
     "download-and-execute PowerShell patterns are not allowed"),
)


def _tool_args(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    raw = payload.get("toolArgs", payload.get("tool_input", {}))
    if isinstance(raw, Mapping):
        return raw
    if isinstance(raw, str):
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            return {}
        return parsed if isinstance(parsed, Mapping) else {}
    return {}


def _command(args: Mapping[str, Any]) -> str:
    raw = args.get("command", args.get("cmd", ""))
    if isinstance(raw, str):
        return raw
    if isinstance(raw, list):
        return " ".join(str(item) for item in raw)
    return ""


def _deny(reason: str) -> int:
    json.dump(
        {
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        },
        sys.stdout,
        separators=(",", ":"),
    )
    sys.stdout.write("\n")
    return 0


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0

    if not isinstance(payload, Mapping):
        return 0

    tool_name = str(payload.get("toolName", payload.get("tool_name", ""))).casefold()
    if tool_name not in _SHELL_TOOL_NAMES:
        return 0

    command = _command(_tool_args(payload))
    if not command:
        return 0

    for pattern, reason in _DENY_RULES:
        if pattern.search(command):
            return _deny(reason)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
