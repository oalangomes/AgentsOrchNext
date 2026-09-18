# Exec plan — ContextNeed-owned semantic alignment provenance

status: implementation complete; full-suite validation pending
issue: #252
owner: Codex

## Goal

Preserve lifecycle-owned `ContextNeed.semantics.subject` provenance through
query planning so it can provide candidate-specific RequirementSatisfaction
alignment, without granting grounding authority.

## Authority and required reading

- `docs/document-authority.md`
- `docs/context-need.md`
- `docs/context-resolution.md`
- `docs/adr/0008-governed-state-and-context.md`
- #251 investigation and #252 Step 0 contract freeze

## Boundary

### Starts with

`ContextNeed v3` subject semantics being typed as `planner_inferred_alias` in
the persisted query plan.

### Ends with

`ContextQueryPlan v3` can persist a narrow `context_need_semantic` subject
anchor that contributes only candidate-specific Need alignment.

## Non-goals / forbidden expansion

- ContextNeed or QueryPlanningInput version/shape changes.
- Retrieval, provider, backend, Projection, index, Graph, relation, or
  benchmark-fixture changes.
- Grounding, requested-identifier ownership, or alignment-threshold weakening.

## Frozen decisions

- v1/v2 query plans retain their historical semantics and remain readable.
- `context_need_semantic` is only deterministic subject provenance, semantic,
  ungrounded, and never carries a grounding-evidence reference.
- Subject anchors require candidate-specific match evidence; aggregate query
  alignment cannot supply it.
- Observed repository self-grounding remains rejected.

## Affected contracts / files

- `src/agentsorch/context/resolution.py`
- `src/agentsorch/context/query/strategies.py`
- `src/agentsorch/context/query/followup.py`
- `docs/schemas/v3/context-query-plan.schema.json`
- focused planning, alignment, durability, and replay tests

## Risks and failure modes

- Changing v2 semantics while adding the new knowledge kind.
- Promoting question/objective/planner/repository aliases to Need authority.
- Using aggregate score or a loose signal fallback instead of evidence for the
  Need-owned path.
- Accidentally treating Need semantics as grounding or bypassing self-grounding.
- Downgrading a v3 plan in follow-up/fallback/replay.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | v3 provenance is lossless; v1/v2 remain historical | `test_need_semantic_provenance_round_trips_only_in_context_query_plan_v3`; existing v1/v2 contract/group-reader tests | ContextQueryPlan schema + reader | proven |
| AC-02 | direct subject anchors are isolated and alignment-only | `test_generic_semantic_need_does_not_invent_exact_identifiers_and_is_deterministic`; fixed-candidate alignment tests | strategy + grouped alignment | proven |
| AC-03 | independently grounded matching candidate can satisfy | `test_independent_grounding_and_subject_provenance_change_only_alignment_path` | RequirementSatisfaction | proven |
| AC-04 | aliases, no grounding, self-grounding, unrelated candidates stay rejected | fixed-candidate negative matrix | RequirementSatisfaction | proven |
| AC-05 | follow-up/fallback/replay retain v3 with zero effects | P6 inference/fallback persistence and replay tests | query follow-up + persistence | proven |

## Negative assertions

- No provider/planner/retrieval call is made by fixed-candidate/replay proof.
- Need semantic provenance never makes `grounded` true.
- Observed repository evidence cannot ground its own source.
- Existing requested identifier, explicit reference, and governed evidence paths
  retain their behavior.

## Open questions

none

## Implementation notes

The initial narrow contract uses only all-member identifier decomposition or an
exact normalized natural-language subject phrase. It does not promote question,
objective, translation, profile or repository-derived semantics.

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

- final status: implementation complete; full-suite validation pending
- merged PR: pending
- residual risks: full `pytest -q` and coverage runs were stopped after more than
  15 minutes while CPU-active at 16% progress in this shared host. Focused
  contract, planning, alignment, durability, and replay coverage passed.
