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

Use focused AC tests during implementation, then the repository local validation
levels:

```bash
python scripts/local_validation.py fast
python scripts/local_validation.py pre-push
```

Run `python scripts/local_validation.py full` only when the issue explicitly
requires local full evidence, when reproducing CI, or when GitHub Actions is
unavailable. Pull-request CI remains the authoritative full-suite/coverage gate.

## Completion record

- final status: pending
- merged PR: pending
- residual risks: pending
