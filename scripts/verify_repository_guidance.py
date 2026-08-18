from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = {
    "AGENTS.md": (
        "docs/document-authority.md",
        "agentsorch-architecture-guardian",
        "AC ->",
    ),
    "CODEX_RULES.md": (
        "PRECHECK",
        "IMPLEMENT",
        "AUDIT",
        "AC ->",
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
}

FORBIDDEN_RUNTIME_REFERENCES = (
    "skills/agentsorch-architecture-guardian",
    "docs/exec-plans",
    "CODEX_RULES.md",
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
