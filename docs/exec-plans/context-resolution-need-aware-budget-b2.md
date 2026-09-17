# Exec plan — Need-aware deterministic Context Resolution (Arm B2)

status: active
issue: benchmark-derived generic Context Resolution evolution
pr: pending
owner: Codex

## Goal

Evolve the native multi-Need Context Resolution path so request-global hard
budgets remain cumulative while deterministic soft retrieval opportunities
prevent one Need from starving other required Needs. Re-evaluate causal existing
evidence after a durable P6 follow-up plan and before any targeted provider call.

## Authority and required reading

- `docs/document-authority.md`
- `docs/adr/0008-governed-state-and-context.md`
- `docs/adr/0015-context-need.md`
- `docs/adr/0025-governed-context-access-and-retrieval-cache.md`
- `docs/adr/0028-governed-internal-inference-existing-execution-runtime.md`
- `docs/context-need.md`
- `docs/context-resolution.md`
- `docs/execution-context-envelope.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`

## Boundary

### Starts with

Issue #3 native multi-Need resolution at commit
`1152c6e4b465c0291a5872d181fbd2291a068c4e`, where `_ResolutionBudget` is
request-global but one Need runs initial retrieval and follow-up before the next
Need receives an initial opportunity.

### Ends with

The native multi-Need path has explicit deterministic initial-required and
follow-up scheduling, soft per-opportunity candidate limits, cumulative hard
accounting, auditable allocation/release facts, precise exhaustion reasons and
existing-evidence reevaluation before targeted retrieval. Legacy/v2 behavior,
provider ranking, Need semantics, planning and Projection remain unchanged.

## Non-goals / forbidden expansion

- no Benchmark 006, NeuroTrack, Solr or other real benchmark execution;
- no benchmark vocabulary, ground-truth path, provider or Need-kind hardcode;
- no budget/K increase, aliases, ranking, Query Planner or ContextNeed change;
- no RequirementSatisfaction or grounding weakening;
- no Projection change;
- no LLM/inference or Arm C implementation;
- no provider-policy change and no legacy-path semantic change.

## Frozen decisions

- `max_candidates_per_provider=80`, `max_candidates=100`, configured
  `max_evidence=30` and `max_targeted_passes=1` remain unchanged.
- `_ResolutionBudget` remains the only hard candidate/call accounting authority.
- Soft opportunities cap one retrieval request but never admit candidates.
- Required initial opportunities precede every follow-up opportunity.
- Initial shares protect only required Needs still awaiting an initial
  opportunity; hypothetical follow-up passes reserve no candidate capacity.
- Follow-up consumes only provider/request hard-budget residual after initial
  work.
- Priority orders equal-phase work and residual redistribution; it cannot bypass
  protected opportunities for waiting required Needs.
- Persisted/replayed facts describe the original allocation; replay performs no
  provider, planner, inference or allocator work.

## Affected contracts / files

- `src/agentsorch/context/resolution.py`
- `tests/test_context_resolution_issue03.py`
- `tests/test_issue03_p6_evidence_followup.py`
- `docs/context-resolution.md`
- `docs/current-status.md` only for behavior actually implemented and proven

## Risks and failure modes

- an opportunity limit accidentally replaces or resets the hard ledger;
- repeated provider calls for one Need consume globally protected capacity;
- optional Needs consume capacity needed by required initial/follow-up work;
- a provider incapable/unavailable for one Need blocks all scheduling;
- plan update is not visible to the native satisfaction snapshot before retrieval;
- audit reasons conflate request, provider, allocation and targeted-pass exhaustion;
- persisted report shape breaks v2 readers or replay gains effects;
- test fixtures encode benchmark/provider/domain knowledge as runtime policy.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Required Needs receive initial opportunities without priority starvation | `test_required_initial_soft_shares_prevent_priority_starvation`; multiple-provider minimum regression | `tests/test_context_resolution_issue03.py` | PASS |
| AC-02 | Soft unused capacity is released and residual capacity is redistributed | `test_unused_initial_capacity_is_released_and_reaches_follow_up`; optional residual test | `tests/test_context_resolution_issue03.py` | PASS |
| AC-03 | Optional Needs cannot compromise required work | `test_unused_follow_up_protection_is_reused_by_optional_need` | `tests/test_context_resolution_issue03.py` | PASS |
| AC-04 | N Needs and multiple providers preserve cumulative independent ledgers | three-Need, provider-exhaustion and multi-provider protected-minimum tests | `tests/test_context_resolution_issue03.py` | PASS |
| AC-05 | Request/provider/allocation/targeted exhaustion remain distinct | `test_request_and_allocation_exhaustion_reasons_remain_distinct`; P6 pass-budget tests | P5/P6 tests | PASS |
| AC-06 | Durable P6 plan re-evaluates existing causal evidence before retrieval | `test_follow_up_plan_reevaluates_existing_evidence_before_provider_call` | `tests/test_issue03_p6_evidence_followup.py` | PASS |
| AC-07 | Satisfied reevaluation causes zero targeted provider call | same P6 test asserts one initial call and zero targeted calls | `tests/test_issue03_p6_evidence_followup.py` | PASS |
| AC-08 | Reevaluation does not fabricate grounding/authority | capability-insufficient reevaluation plus existing semantic/grounding/authority regressions | P5/P6 tests | PASS |
| AC-09 | Replay, legacy/v2 and provider-policy behavior remain stable | existing full repository regressions | `1066 passed, 2 skipped` | PASS |
| AC-10 | Frozen budgets and absence of benchmark/provider/LLM hardcode | default/source assertions, static allocator test and Guardian AUDIT | tests + Guardian | PASS |
| AC-11 | A configured targeted pass does not reduce weighted initial capacity for required Needs | `test_targeted_pass_availability_does_not_reserve_initial_candidate_capacity` | `tests/test_context_resolution_issue03.py` | pending validation |

## Negative assertions

- no hardcoded allocation split, provider name, Need kind or benchmark term;
- no hard budget/counter reset between Needs or passes;
- no follow-up before all eligible required Needs complete initial opportunity;
- no candidate reservation for a hypothetical follow-up pass;
- no targeted provider call when reevaluation satisfies the Need;
- no semantic-overlap-only grounding, authority promotion or false satisfaction;
- no provider/planner/inference/reallocation effect on replay;
- no legacy/bootstrap change.

## Open questions

none

## Implementation notes

Architecture Guardian PRECHECK verdict: `PASS WITH FINDINGS`. Relevant checks:
AG-02, AG-03, AG-04, AG-09, AG-10, AG-13, AG-16, AG-17 and AG-20. The minimum
safe design is one small internal allocator/opportunity abstraction beside the
existing hard ledger; it must not become a canonical primitive or satisfaction
authority.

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

Benchmark 006 and NeuroTrack executions are explicitly excluded.

## Completion record

- focused P5/P6: `85 passed`
- focused P1-P7/Resolver/configuration: `223 passed` before the final added
  multi-provider regression; affected final focused set remained green
- full suite excluding exactly `tests/test_benchmark_006.py`:
  `1066 passed, 2 skipped`
- coverage with the same exclusion: `84.95%` branch coverage
- Ruff: PASS
- mypy: PASS (`79` source files)
- build: PASS
- repository guidance: PASS
- `git diff --check`: PASS
- Architecture Guardian final AUDIT: PASS; no unresolved BLOCKER, MAJOR or
  MINOR finding
- Benchmark 006/NeuroTrack/Solr real execution: NOT RUN
- final status: complete
- merged PR: pending
- residual risks: the separately controlled Arm B2 benchmark rerun remains a
  future measurement and is not part of this implementation task
