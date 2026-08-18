# Exec plan — <issue/title>

status: active
issue: #<number>
pr: <optional>
owner: <human/coder>

## Goal

<What this work must prove/deliver.>

## Authority and required reading

- `docs/document-authority.md`
- <ADR / canonical contract>
- <reference lifecycle / schema when applicable>

## Boundary

### Starts with

<precondition / prior slice output>

### Ends with

<exact capability/state this issue may establish>

## Non-goals / forbidden expansion

- <future slice capability>
- <new primitive not required by the issue>

## Frozen decisions

- <decision and authoritative source>

## Affected contracts / files

- <contract/path>

## Risks and failure modes

- <what a superficially green implementation could still get wrong>

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 |  |  |  | pending |

## Negative assertions

- <forbidden side effect that must be proven absent>

## Open questions

none

## Implementation notes

<task-specific notes only; do not duplicate normative docs>

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

## Completion record

- final status: pending
- merged PR: pending
- residual risks: pending
