# Exec plan — Context Resolution phase-aware residual fairness

status: complete
issue: benchmark-derived generic scheduler correction
pr: pending
owner: Codex

## Goal

Prevent an earlier candidate-consuming phase from monopolizing the cumulative
hard residual while later configured phases of the same unresolved Need still
have valid work. Preserve the existing hard ledger, Need fairness, structural
target fairness, reclaim, satisfaction and replay contracts.

## Authority and required reading

- `docs/document-authority.md`
- `docs/adr/0008-governed-state-and-context.md`
- `docs/adr/0015-context-need.md`
- `docs/adr/0025-governed-context-access-and-retrieval-cache.md`
- `docs/context-need.md`
- `docs/context-resolution.md`
- `docs/exec-plans/context-resolution-need-aware-budget-b2.md`
- `docs/exec-plans/context-resolution-structural-evidence-refinement.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`

## Boundary

### Starts with

The current progressive allocator protects initial retrieval and shares
relationship/targeted work across Needs inside a phase. Its relationship and
targeted leases derive their candidate allowance only from the hard residual
and same-phase waiting Needs, so a single remaining Need can consume capacity
needed by later configured phases.

### Ends with

Relationship navigation and non-final targeted rounds include deterministic
future-phase workload in their soft-share derivation. Only actual admission
changes `_ResolutionBudget`; unused protection is immediately reusable and
reclaim can consume the final residual.

## Non-goals

- no hard budget, candidate cap, ranking, threshold or satisfaction change;
- no provider/backend/benchmark/domain-specific policy;
- no QueryPlan, ContextNeed, Projection or replay schema change;
- no rigid per-phase pools or persistent reservation ledger;
- no change to canonical `tests` relationship or corroboration semantics.

## Risks and regression proof

| Risk / criterion | Proof |
|---|---|
| early Need completion amplifies relationship residual | synthetic two-Need relationship fan-out followed by targeted-only satisfaction |
| first targeted round starves a later round | synthetic two-round targeted refinement under one small hard cap |
| satisfied phase leaves capacity reusable | relationship- and first-round-satisfaction negative call assertions |
| structural and Need fairness regress | existing multi-target and multi-Need allocator regressions |
| hard ledgers or provider isolation regress | existing request/provider/call/node cap suites plus focused assertions |
| audit becomes opaque | phase, future phases, protected residual, allowance and actual/released assertions |
| satisfaction or #271 semantics drift | RequirementSatisfaction and canonical tests-relation suites remain unchanged and green |
| replay gains effects | existing P6 replay zero-effect regression remains green |

## Validation

Use focused scheduler, relationship, satisfaction and canonical relation tests,
then `python scripts/local_validation.py fast` and
`python scripts/local_validation.py pre-push`. Do not run Benchmark 006.

## Completion record

- red proof before implementation: the early-completion regression ended with
  the remaining Need in `gap`, and the two-round regression admitted `11`
  candidates in round 1 with no round-2 provider call;
- focused allocator/relationship/satisfaction/replay suites: `161 passed`;
- full Context Resolution and related Need/query suites: `307 passed`;
- canonical dynamic-import/tests-relation regressions from #271: `84 passed`;
- local harness `fast`: `154 passed` plus guidance, Ruff and diff checks;
- local harness `pre-push`: `452 passed` plus global Ruff, mypy over `106`
  source files, exact CI shard cover and package build;
- Architecture Guardian REVIEW/AUDIT: `PASS`, with no remaining findings or
  scope drift;
- Benchmark 006 and every real backend benchmark: not run by design.
