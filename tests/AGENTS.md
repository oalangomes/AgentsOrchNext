# Engineering Harness test instructions

These instructions apply to tests under `tests/` and complement the repository root `AGENTS.md`.

Tests are executable architecture contracts, not only regression counters.

## Acceptance criteria

For every material acceptance criterion, provide traceable evidence:

`AC -> test(s) -> evidence/file`

A green suite or a coverage percentage does not by itself prove an AC.

## Semantic naming

Test names are part of the executable architecture documentation.

For new or materially reworked tests, name modules, test functions/classes, fixtures, and helpers after the behavior, invariant, failure mode, or contract they prove. A reader must be able to understand the protected property without first opening an issue, PR, benchmark report, phase plan, or slice document.

Do not use tracking identifiers as the primary semantic identity of a test, for example:

- `test_issue_41_ac_03`;
- `test_slice02`;
- `test_lifecycle_slice02_guardrails.py`;
- `slice02_fixture`.

Prefer behavior-first names, for example:

- `test_correction_limit_blocks_execution_after_max_attempts`;
- `test_executor_claim_cannot_override_governed_stage_outcome`;
- `test_lifecycle_correction_limits.py`;
- `governed_functional_context_fixture`.

Issue, PR, benchmark, phase, slice, or AC identifiers may still appear in comments, docstrings, markers, evidence matrices, commit/PR text, or other traceability metadata. They supplement semantic names; they do not replace them.

Do not perform broad historical renames solely to satisfy this rule. When legacy tracking-based names are already present, avoid extending the pattern and prefer semantic names for new proof.

## Positive and negative proof

For architectural behavior, test both:

1. what must happen; and
2. what must not happen.

When applicable, negative assertions include:

- executor/provider call count did not increase;
- no Artifact was approved;
- no StageOutcome was produced;
- no Transition occurred;
- no terminal completion occurred;
- event count did not change unexpectedly;
- no orphan event was persisted;
- no duplicate source blob/state was persisted;
- replay caused no external side effect.

Do not treat `assert raises(...)` as sufficient when a forbidden side effect could have happened before the exception.

## Contract tests

Schema tests must prove semantic fidelity, not only JSON Schema validity.

When adapters/readers/upcasters are involved, test as applicable:

- semantic round-trip;
- previous-version readability;
- no invented semantic values;
- no governed fields silently disappearing.

## Concurrency

Concurrency tests must prove:

- exactly one winner when only one writer may commit;
- the losing writer performs no forbidden work;
- no orphan event/canonical mutation remains;
- replay remains deterministic.

## Replay

Replay tests must assert that replay does not call executors/providers/network or repeat mutable effects.

## Benchmark regressions

When a benchmark reveals a product failure, prefer a deterministic general regression fixture. Never encode the benchmark answer, issue number or domain-specific shortcut into runtime behavior.
