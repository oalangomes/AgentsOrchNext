from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = {
    "AGENTS.md": (
        "docs/document-authority.md",
        "agentsorch-architecture-guardian",
        "AC ->",
        ".opencode/agent/",
    ),
    "CODEX_RULES.md": (
        "PRECHECK",
        "IMPLEMENT",
        "AUDIT",
        "AC ->",
        "OpenCode mapping",
        ".opencode/agent/",
    ),
    "src/agentsorch/AGENTS.md": (
        "Lossy adapters are forbidden",
        "Demand != Run != Execution",
        "Replay",
    ),
    "tests/AGENTS.md": (
        "AC -> test(s) -> evidence/file",
        "negative assertions",
        "orphan event",
    ),
    "docs/AGENTS.md": (
        "document-authority.md",
        "exec-plans",
        "not normative product contracts",
    ),
    "docs/exec-plans/README.md": (
        "not normative product contracts",
        "active",
        "completed",
    ),
    "docs/exec-plans/TEMPLATE.md": (
        "Acceptance evidence",
        "Negative assertions",
        "Open questions",
    ),
    ".github/PULL_REQUEST_TEMPLATE.md": (
        "Acceptance evidence",
        "Negative assertions",
        "Closes #",
    ),
    ".opencode/README.md": (
        "development tooling",
        "Compatibility baseline",
        ".opencode/agent/",
        "ADR 0026",
        "skills/agentsorch-architecture-guardian/SKILL.md",
    ),
    ".opencode/agent/agentsorch-precheck.md": (
        "mode: subagent",
        "tools:",
        "edit: false",
        "task: false",
        "websearch: false",
        "edit: deny",
        "external_directory: deny",
        "skills/agentsorch-architecture-guardian/SKILL.md",
    ),
    ".opencode/agent/agentsorch-implement.md": (
        "mode: primary",
        "tools:",
        "edit: true",
        "task: false",
        "websearch: false",
        "external_directory: deny",
        '"git push*": deny',
        "skills/agentsorch-architecture-guardian/SKILL.md",
    ),
    ".opencode/agent/agentsorch-audit.md": (
        "mode: subagent",
        "tools:",
        "edit: false",
        "task: false",
        "websearch: false",
        "edit: deny",
        "external_directory: deny",
        "skills/agentsorch-architecture-guardian/SKILL.md",
    ),
    ".opencode/skills/agentsorch-architecture-guardian/SKILL.md": (
        "name: agentsorch-architecture-guardian",
        "../../../skills/agentsorch-architecture-guardian/SKILL.md",
        "thin bridge",
    ),
}

OPENCODE_AGENT_PATHS = (
    ".opencode/agent/agentsorch-precheck.md",
    ".opencode/agent/agentsorch-implement.md",
    ".opencode/agent/agentsorch-audit.md",
)

READ_ONLY_OPENCODE_AGENTS = (
    ".opencode/agent/agentsorch-precheck.md",
    ".opencode/agent/agentsorch-audit.md",
)

FORBIDDEN_RUNTIME_REFERENCES = (
    "skills/agentsorch-architecture-guardian",
    "docs/exec-plans",
    "CODEX_RULES.md",
    ".opencode/agent/agentsorch-",
    ".opencode/skills/agentsorch-architecture-guardian",
    "agentsorch-precheck",
    "agentsorch-implement",
    "agentsorch-audit",
)


def _fail(message: str, failures: list[str]) -> None:
    failures.append(message)


def verify_required_files(failures: list[str]) -> None:
    for relative_path, markers in REQUIRED_FILES.items():
        path = ROOT / relative_path
        if not path.is_file():
            _fail(f"missing required guidance file: {relative_path}", failures)
            continue
        content = path.read_text(encoding="utf-8")
        for marker in markers:
            if marker not in content:
                _fail(f"{relative_path}: missing marker {marker!r}", failures)


def verify_opencode_harness(failures: list[str]) -> None:
    plural_agent_dir = ROOT / ".opencode" / "agents"
    if plural_agent_dir.exists():
        _fail(
            ".opencode/agents/ must not exist: compatibility baseline uses "
            ".opencode/agent/ for OpenCode 1.0.190 and current releases",
            failures,
        )

    for relative_path in OPENCODE_AGENT_PATHS:
        path = ROOT / relative_path
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        for line in content.splitlines():
            if line.strip().startswith("model:"):
                _fail(
                    f"{relative_path}: repository OpenCode agent must not pin model/provider",
                    failures,
                )
        if "task: false" not in content:
            _fail(f"{relative_path}: subagent/task tool must remain disabled", failures)
        if "websearch: false" not in content:
            _fail(f"{relative_path}: web search must remain disabled", failures)
        if "external_directory: deny" not in content:
            _fail(f"{relative_path}: external directory access must remain denied", failures)
        if "skills/agentsorch-architecture-guardian/SKILL.md" not in content:
            _fail(
                f"{relative_path}: missing canonical Architecture Guardian fallback",
                failures,
            )

    for relative_path in READ_ONLY_OPENCODE_AGENTS:
        path = ROOT / relative_path
        if not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        if "write: false" not in content or "edit: false" not in content:
            _fail(f"{relative_path}: review agent tools must remain read-only", failures)
        if "edit: deny" not in content:
            _fail(f"{relative_path}: review agent permission must deny edits", failures)

    skill_path = ROOT / ".opencode/skills/agentsorch-architecture-guardian/SKILL.md"
    if skill_path.is_file():
        content = skill_path.read_text(encoding="utf-8")
        if "AG-01" in content or "AG-20" in content:
            _fail(
                "OpenCode Architecture Guardian bridge must not duplicate invariant catalogue",
                failures,
            )


def verify_runtime_boundary(failures: list[str]) -> None:
    runtime_root = ROOT / "src" / "agentsorch"
    for path in runtime_root.rglob("*.py"):
        content = path.read_text(encoding="utf-8")
        for forbidden in FORBIDDEN_RUNTIME_REFERENCES:
            if forbidden in content:
                relative = path.relative_to(ROOT)
                _fail(
                    f"runtime imports/references development harness: "
                    f"{relative} -> {forbidden!r}",
                    failures,
                )


def main() -> int:
    failures: list[str] = []
    verify_required_files(failures)
    verify_opencode_harness(failures)
    verify_runtime_boundary(failures)

    if failures:
        print("Repository guidance verification failed:")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("Repository guidance verification passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
