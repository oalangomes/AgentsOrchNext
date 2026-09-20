---
name: agentsorch-test-evidence
description: Turn AgentsOrch acceptance criteria and invariants into behavioral tests and negative evidence.
compatibility: OpenCode development harness for AgentsOrchNext only.
---

# AgentsOrch test evidence

Operationalize the repository's existing AC/evidence rules without redefining
product semantics.

## Before writing tests

1. Identify the exact acceptance criterion or invariant.
2. Locate the existing implementation boundary and nearest behavioral tests.
3. Reuse established fixtures/helpers when they match the semantics.
4. Decide which observable behavior proves success and which forbidden side
   effect must remain absent.

## Test shape

Prefer tests that prove externally observable behavior rather than file/class
existence.

For negative scenarios, assert the forbidden effect did not occur when
applicable:

- no executor/provider call;
- no state mutation;
- no Artifact approval;
- no StageOutcome/Transition;
- no replay side effect;
- no filesystem/network access outside the granted boundary.

Reject placeholder evidence such as `assert True`, empty tests, existence-only
assertions for behavioral ACs, and avoidable skips.

## Validation loop

Run the narrowest affected AC test first. During implementation use
`python scripts/local_validation.py fast`; before push use
`python scripts/local_validation.py pre-push`. The pre-push harness adds
deterministic affected CI shards without running full coverage locally.

Use `python scripts/local_validation.py full` only when the active task
explicitly requires local full evidence, when reproducing CI, or when CI is
unavailable. GitHub Actions remains the authoritative full-suite/coverage gate.

Keep `AC -> test(s) -> evidence/file` traceability in the final handoff.
