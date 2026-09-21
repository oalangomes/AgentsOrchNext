# Exec plan — Issue #294 Projection dependency closure

status: complete
issue: #294
pr: pending
owner: Codex

## Goal

Preserve the typed, minimal evidence dependency closure needed to reconstruct a
pre-projection `RequirementSatisfaction` decision while keeping selection and
Projection bounded and leaving post-projection re-evaluation as final coverage
authority.

## Authority and required reading

- issue #294 and every comment through the frozen implementation TaskContract;
- `docs/document-authority.md`;
- ADR 0009 and ADR 0015;
- `docs/context-need.md` and `docs/context-resolution.md`;
- `docs/context-packs.md`;
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`.

## Boundary

### Starts with

`RequirementSatisfaction` can use strong same-source capability corroboration
or a corroborated direct canonical relationship, but the concrete supporting
candidate identity is durable only inside human-readable reasons. Selection
does not close over support, and source-derived compaction can discard that
support before post-projection re-evaluation.

### Ends with

Satisfied decisions expose typed candidate support refs; selected evidence is
closed over those refs within existing limits; the verified lifecycle report is
adapted to neutral Projection retention dependencies; and the bounded
Projector preserves a deterministic transitive closure when it fits, otherwise
reports loss for independent post-projection verification.

## Non-goals / forbidden expansion

- No retrieval, RRF, BM25, hybrid, embedding, backend, QueryPlan or ContextNeed
  semantic changes.
- No capability, relationship, grounding or satisfaction semantics inside the
  Projector.
- No budget/limit increase, benchmark IDs, corpus paths or evaluator GT in
  runtime code.
- No scheduler change from #292 and no canonical `tests` semantic change from
  #271.
- No Benchmark 006 run, merge or automatic merge.

## Frozen decisions

- `RequirementSatisfaction.supporting_evidence_refs` contains deterministic,
  deduplicated `EvidenceCandidate.id` values needed to reconstruct that
  candidate × requirement decision.
- Same-source strong capability witnesses and concrete canonical relationship
  target witnesses are the current producers; local or weak/ambiguous proof
  emits no dependency.
- Lifecycle derives `ProjectionRetentionDependency` only from verified
  `coverage.requirements[].satisfied_by[]` rows and validates every ref against
  verified selected evidence.
- Retention dependencies are not grounding, satisfaction or authority.
- Selection and Projection closure are cycle-safe, deterministic and bounded.
- Post-projection `evaluate_need_evidence()` remains unchanged as final truth.

## Pre-implementation contract analysis

1. Supporting refs are derived in `evaluate_requirement_satisfaction()` from
   typed capability and relationship corroboration outputs, never by parsing
   `reasons`.
2. Canonical relationship corroboration retains both the canonical target
   `source_ref` used for grounding telemetry and the deterministic matching
   candidate ID used for retention.
3. `_select()` admits a satisfying anchor only when its dependency closure can
   be admitted atomically under `max_candidates`, `max_evidence`,
   `max_evidence_per_source` and existing eligibility checks.
4. Lifecycle converts verified satisfied rows into the backend-neutral
   `ProjectionRetentionDependency(anchor_item_id, required_item_ids)` contract.
5. Projector compaction preserves dependency graph participants as distinct
   items before required-item ordering and then expands transitive closure.
6. `max_items`, category targets and `max_input_tokens` stay hard; incomplete
   closure remains coverage loss and never raises a budget.
7. Context Resolution schema v2 and lifecycle ContextView v2 can represent the
   additive fields losslessly. The concrete ContextView checksum changes with
   items/telemetry. Repository Knowledge Projection v3 version/fingerprint is a
   separate frozen contract and is not changed. No standalone ContextProjector
   semantic fingerprint currently exists.
8. RED proof covers the run-42-shaped A+B failure, relationship target closure,
   local/weak support, transitive/cyclic closure, insufficient budget, unused
   candidates and unchanged edge-free compaction before production behavior is
   corrected.

## Affected contracts / files

- `src/agentsorch/context/resolution.py` — decision refs and bounded selection.
- `src/agentsorch/context/models.py` — neutral retention dependency and bounded
  compaction/inclusion.
- `src/agentsorch/lifecycle/configured.py` — verified report adapter.
- `src/agentsorch/schemas.py` — additive RequirementSatisfaction field.
- context package facades and relevant contract/current-status documentation.
- focused RequirementSatisfaction, Resolver, Projector and lifecycle tests.

## Risks and failure modes

- Persisting all possible witnesses rather than a minimal deterministic proof.
- Selecting an anchor after one required dependency was rejected or exceeded a
  hard limit.
- Treating source identity, reasons, capability names or relation types as a
  Projector policy.
- Counting a cyclic/shared dependency more than once.
- Treating truncated dependency content or historical satisfaction as proof.
- Changing edge-free compaction, #271 canonical relations or #292 scheduling.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Typed deterministic refs for strong capability and canonical relationship witnesses | focused RequirementSatisfaction tests | `tests/test_requirement_satisfaction.py` | pass |
| AC-02 | Selection closes satisfied evidence without exceeding hard limits | focused Resolver selection tests | `tests/test_context_resolution_issue03.py` | pass |
| AC-03 | Neutral Projector contract preserves transitive/cyclic closure before compaction | retention/compaction tests | `tests/test_context_composition_p1.py` | pass |
| AC-04 | Insufficient Projection budget loses coverage without bypass | retention budget test plus lifecycle block regression | Projector/lifecycle tests | pass |
| AC-05 | Verified lifecycle report derives and validates retention dependencies | native lifecycle integration tests | `tests/test_issue03_p7_lifecycle_integration.py` | pass |
| AC-06 | Schema/replay/determinism remain valid | schema and persistence/replay suites | focused validation record | pass |
| AC-07 | #271 canonical `tests` semantics remain valid | canonical relationship suites | 57 tests passed | pass |
| AC-08 | #292 scheduler invariants remain valid | phase-aware scheduler suites | 66 tests passed | pass |
| AC-09 | Architecture invariants pass independent audit | Architecture Guardian REVIEW/AUDIT | PASS; no findings | pass |

## Negative assertions

- No executor call or recorded ContextView when a required closure is lost.
- No dependency inferred from a reason string, weak source, ambiguous target or
  source similarity alone.
- No duplicated item/token consumption through shared or cyclic closure.
- No limit, threshold, backend, scheduler or benchmark-specific behavior
  change.

## Open questions

none

## Implementation notes

The first edit after this plan is test/scaffold-only RED proof. Production
behavior is changed only after the semantic compaction failure is observed.

## Validation

Run focused RequirementSatisfaction, coverage, Resolver, Projector, lifecycle,
schema, replay, #271 and #292 suites; then:

```bash
python scripts/local_validation.py fast
python scripts/local_validation.py pre-push
```

Do not run Benchmark 006.

## Completion record

- final status: implementation and local review complete
- branch: `codex/issue-294-projection-dependency-closure`
- base: `ec2561b81475ebcdaff2fa2cda19372f95253d1e`
- RED evidence: run-42-shaped lifecycle fixture failed as `unresolved`; five
  dependency-aware Projector fixtures failed before the correction while the
  edge-free compaction control remained green.
- validation: 124 core focused tests, 153 extended context/relationship/#292
  tests, 76 governance/schema/lifecycle tests, 213 repository `fast` tests,
  and 965 permitted affected-shard tests passed before the public-facade
  snapshot correction; its failed assertion and all focused/package tests then
  passed (131 tests). Ruff and mypy pass.
- pre-push constraint: the generated affected-shard command was interrupted
  before its `test_benchmark_*` selectors because issue #294 forbids Benchmark
  006. The same three affected shards were rerun with all benchmark files
  explicitly excluded. `python -m build` is unavailable in this environment
  because the `build` package is not installed; GitHub Actions remains the
  authoritative packaging/full-suite gate.
- version audit: ContextResolution v2 and ContextView v2 remain unchanged under
  additive optional data; concrete view checksums change with retained
  items/telemetry. Repository Knowledge Projection v3 version and fingerprint
  are untouched. There is no separate ContextProjector semantic fingerprint.
- Architecture Guardian: PASS for AG-01/02/03/04/09/10/11/13/16/17/20, with
  no findings, missing regression proof or scope drift.
- residual risks: CI packaging/full-suite confirmation remains external; no
  Benchmark 006 run was performed.
