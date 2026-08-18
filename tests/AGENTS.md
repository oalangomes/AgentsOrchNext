# Engineering Harness test instructions

These instructions apply to tests under `tests/` and complement the repository root `AGENTS.md`.

Tests are executable architecture contracts, not only regression counters.

## Acceptance criteria

For every material acceptance criterion, provide traceable evidence:

`AC -> test(s) -> evidence/file`

A green suite or a coverage percentage does not by itself prove an AC.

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
