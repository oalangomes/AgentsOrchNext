# Architecture Guardian — Issue #181 final REVIEW

Date: 2026-09-14  
Reviewed base: `8e52f3297f745d362d6e9cff5f4f6a53734b4a54`  
Reviewed branch: `chore/issue-181-benchmark-cleanup`  
Mode: `REVIEW`

## Verdict

**PASS**

## Scope reviewed

Issue #181 retires completed #120/#123 issue-specific benchmark orchestration while preserving the scientific evidence and reusable benchmark implementation.

Reviewed changes:

- deletion of four completed experimental GitHub Actions workflows;
- addition of a durable #120/#123 retrieval decision/evidence record;
- retention of frozen benchmark implementations, protocol, scorer manifest, capture/replay tooling, Ground Truth and runtime code;
- separation of future generic benchmark orchestration into follow-up #184.

The cleanup diff remains isolated from runtime/context/retrieval semantics after replay on the current `main` head.

## Invariants checked

- **AG-04 — Provenance is first-class**
- **AG-09 — Retrieval is bounded, deterministic where promised, and diagnosable**
- **AG-13 — Replay does not repeat effects**
- **AG-15 — Runtime does not pretend to know benchmark ground truth**
- **AG-16 — Benchmarks become general regressions, not product hints**
- **AG-19 — Development tooling stays outside product semantics**
- **AG-20 — Prefer explicit contract evolution over silent semantic drift**

## Findings

No BLOCKER, MAJOR or MINOR findings.

### Evidence preservation

`docs/benchmarks/retrieval-promotion-decision-2026-09-11.md` records the completed experiment identities, authoritative workflow/artifact references, frozen scorer/protocol/corpus identities, observed metrics and explicit promotion decisions.

The record distinguishes observations from product promotion and states that deleted workflow paths are historical provenance rather than active execution instructions.

This preserves AG-04 and AG-09 without depending solely on GitHub Actions artifact retention.

### Runtime/product isolation

The cleanup contains no changes under `src/agentsorch/**` and no changes to Resolver, ContextView, QueryPlan, P6, Projection, Ground Truth, retrieval flags, scorer settings, RRF, embeddings, candidate budgets, or permanent CI/routing workflows.

Development-only benchmark orchestration remains outside product semantics, preserving AG-19 and AG-20.

### Benchmark integrity

The cleanup does not recompute results, change Ground Truth, tune parameters, rewrite historical failures, or use #123 to retroactively upgrade #120.

The retained evidence explicitly records #120 as `INCONCLUSIVE` for promotion and #123 as supporting hybrid recommended opt-in with BGE remaining experimental.

This preserves AG-15 and AG-16.

### Replay / reusable tooling

The reusable same-pool capture/replay implementation remains present under `benchmarks/120/capture-replay/**`; removing the workflow does not alter replay semantics or introduce any runtime effect.

This preserves AG-13.

## Missing regression proof

No new runtime regression test is required because this PR does not alter runtime behavior.

Required validation is repository/CI-level:

- normal PR CI must remain green;
- workflow inventory must no longer contain the four completed one-off workflows;
- retained benchmark/protocol assets must remain in place;
- no active documentation may instruct contributors to invoke the removed workflows.

A rerun of completed #120/#123 scientific benchmarks is explicitly not required and would not strengthen the cleanup invariant.

## Scope drift

None observed.

The generic reusable benchmark executor was deliberately not implemented in #181. It is tracked separately by #184, preventing cleanup from silently defining a new benchmark execution contract or promoting historical experiment assumptions into generic defaults.

## Minimal next action

Allow normal PR CI to complete on the refreshed head. If green, #181 is architecturally ready for merge review.
