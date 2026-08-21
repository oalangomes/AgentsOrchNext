# Exec plan — Pre-Slice 03 contract and context convergence

status: active
issue: #43 (preparatory hardening only; does not close the issue)
pr: pending
owner: Codex / repository maintainer

## Goal

Remove the two architectural blockers that prevent Issue #43 from starting on
lossless foundations: express modern StageDefinition semantics together with
the existing bounded fan-out declaration, and let the configured lifecycle use
context resolution/projection without manufacturing bootstrap planning/state
contracts. This plan does not implement any Slice 03 runtime behavior.

## Authority and required reading

- `docs/document-authority.md`
- `docs/lifecycle-definition.md`
- `docs/context-need.md`
- `docs/context-resolution.md`
- `docs/execution-context-envelope.md`
- `docs/role-profile-v2.md`
- `docs/adr/0008-governed-state-and-context.md`
- `docs/adr/0021-technical-discovery-and-implementation-design.md`
- `docs/lifecycles/new-project-v1-slice-03-technical-discovery.md`
- Issue #43
- frozen StageDefinition v1-v4 and RoleProfile v1-v2 schemas
- `docs/reference-packs/new-project-v1/`

## Baseline

Repository state before material changes:

- base: `origin/main` at `f6da49f` (merge of PR #67);
- working tree: clean and synchronized with `origin/main`;
- `git diff --check`: PASS;
- `ruff check src tests`: PASS;
- `mypy src/agentsorch`: PASS, 55 source files;
- `pytest -q`: PASS, 682 passed and 1 skipped;
- branch coverage: PASS, 84.63% (`pytest-cov` run through the project dev environment);
- build: PASS, sdist and wheel;
- repository guidance: PASS.

The system image has no `python` alias and its system pytest lacks pytest-cov.
Equivalent project-environment commands are `python3` for repository scripts,
`pipx run --spec '.[dev]' pytest ...` for coverage, and
`pipx run --spec 'build>=1.2' pyproject-build` for build.

## Dependency analysis

The configured lifecycle currently imports and instantiates
`PlanStep`, `ExecutionPlan`, `CanonicalContextState`, and
`ContextProfileDefinition` solely to reach the bootstrap resolver/projector
surface. Provider implementations consume only query, repository/workspace,
revision, requirements, references, mode, knowledge types, limits, and the
knowledge manifest; they do not need planning or lifecycle runtime objects.

The target dependency direction is:

```text
configured lifecycle
  -> resolver-owned neutral input/requirements
  -> unchanged resolver algorithms
  -> provider-neutral request

bootstrap contracts
  -> explicitly named compatibility adapter
  -> resolver-owned neutral input
```

Projection receives a context-owned projection policy. The existing bootstrap
`ContextProjector.compose(profile=...)` API remains as a compatibility adapter
and delegates to the same projection implementation.

## Boundary

### Starts with

- StageDefinition v4 cannot carry the bounded `fan_out_by`/`join` declaration;
- the configured lifecycle is unscoped but has real `StageInstance` and
  `ContextNeed` identities;
- persisted lifecycle context views are opaque schema-less v1 mappings;
- resolver/provider selection, ranking, traversal and coverage behavior is
  already implemented and must remain authoritative.

### Ends with

- StageDefinition v5 represents all v4 semantics plus optional bounded
  `fan_out_by=implementation_units` and `join=all` losslessly;
- configured lifecycle resolution/projection uses neutral contracts directly;
- bootstrap callers adapt explicitly to the neutral resolver input;
- newly recorded lifecycle context views are schema-versioned and include
  demand/lifecycle/stage/scope/need identity, selected/reusable evidence,
  projection decisions, coverage and budget provenance;
- old persisted view mappings remain replayable verbatim.

## Non-goals / forbidden expansion

- Technical Discovery execution or Artifact implementation;
- ImplementationUnit canonicalization or scheduling;
- runtime fan-out or join;
- ImplementationUnitContext production/validation;
- Developer execution;
- stage-name-specific runtime branches;
- provider, Solr, graph, executor, model or repository coupling;
- RoleProfile semantic expansion;
- removal of bootstrap APIs;
- changes to resolver ranking, selection, traversal, fallback or coverage;
- semantic changes to StageDefinition v1-v4 or replay.

## Frozen decisions

- StageDefinition v5 is exactly v4 plus the two optional frozen v1 fan-out
  declarations. It does not define scheduling semantics.
- v1-v4 readers/serializers remain version-specific; no upcast or reinterpretation
  is introduced.
- `ContextResolutionInput` and its neutral requirement shape are owned by
  `agentsorch.context.resolution`; they contain stable references rather than
  lifecycle runtime objects.
- `ContextResolutionRequest` is provider-facing. Its optional `PlanStep` and
  `CanonicalContextState` fields are bootstrap compatibility only; neutral
  lifecycle calls set both to `None`. It contains no `ExecutionPlan`,
  `LifecycleDefinition`, StageOutcome, Transition, ImplementationUnit, fan-out
  or join objects.
- the old `ContextResolver.resolve(...)` signature remains bootstrap-compatible
  through an explicitly named adapter and delegates to the neutral entry point.
- current ContextNeed thresholds remain exactly 1/1, priority 100/0 and minimum
  alignment 0.45, but ownership moves to context resolution policy/defaults.
- the persisted lifecycle view evolves to explicit schema version 2. Replay does
  not deserialize or recompute historical schema-less v1 checksums.
- view identity/hash includes stage instance, stage ref, scope and need/requirement
  refs even when selected evidence is identical.

## Affected contracts / files

- `docs/schemas/v5/stage-definition.schema.json`
- `src/agentsorch/lifecycle/definitions.py`
- `src/agentsorch/lifecycle/canonical.py`
- `src/agentsorch/context/resolution.py`
- `src/agentsorch/context/models.py`
- `src/agentsorch/lifecycle/configured.py`
- public compatibility facades/exports only where required by the new public
  resolver contracts
- focused canonical, lifecycle, context, replay and package-boundary tests

## Risks and failure modes

- a v5 serializer silently drops a v4 field or a fan-out declaration;
- accepting v5 accidentally changes v1-v4 validation;
- neutralization subtly changes query terms, provider order/call count, ranking,
  selected evidence or coverage;
- a provider request leaks lifecycle-specific objects;
- a compatibility shortcut leaves synthetic bootstrap objects in the configured
  lifecycle;
- projection defaults move owners but change values or ordering;
- view identity collides across scope or ContextNeed changes;
- a new view shape causes historical replay to recompute or mutate persisted data;
- required coverage loss no longer blocks before execution;
- public legacy facade loses symbol identity.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | v1-v4 remain lossless and unchanged | `test_stage_definition_prior_versions_remain_lossless` | `tests/test_lifecycle_canonical.py` | complete |
| AC-02 | v5 represents v4 with and without bounded fan-out/join | `test_stage_definition_v5_modern_shape_round_trips_with_optional_fan_out` | `tests/test_lifecycle_canonical.py` | complete |
| AC-03 | fan-out/join participate in deterministic lifecycle checksum | `test_stage_definition_v5_fan_out_and_join_each_change_lifecycle_checksum` | `tests/test_lifecycle_canonical.py` | complete |
| AC-04 | invalid v5 role/outcomes/fan-out/join fail closed | `test_stage_definition_v5_rejects_invalid_modern_or_fan_out_semantics` | `tests/test_lifecycle_canonical.py` | complete |
| AC-05 | future implementation-design shape is representable but not executable | v5 modern-shape fixture plus configured-runtime AST guard | `tests/test_lifecycle_canonical.py`, `tests/test_package_boundaries.py` | complete |
| AC-06 | bootstrap and neutral resolver inputs select equivalent evidence | `test_bootstrap_adapter_and_neutral_input_select_identical_evidence` | `tests/test_context_resolution.py` | complete |
| AC-07 | provider request is neutral and provider imports remain independent | request-field and structural import guards | `tests/test_context_resolution.py`, `tests/test_package_boundaries.py` | complete |
| AC-08 | configured lifecycle creates none of the four bootstrap bridge contracts | configured input capture and structural import guard | `tests/test_lifecycle_slice01.py`, `tests/test_package_boundaries.py` | complete |
| AC-09 | ContextNeed defaults retain exact behavior with explicit owner | `test_context_need_preserves_canonical_minimum_alignment` | `tests/test_lifecycle_slice01_hardening.py` | complete |
| AC-10 | lifecycle view preserves scope, need, evidence, reuse, projection and budget audit data | v2 event and reuse regressions | `tests/test_lifecycle_slice01.py` | complete |
| AC-11 | distinct scope or needs cannot collide with identical evidence | `test_lifecycle_context_view_identity_includes_scope_stage_instance_and_need` | `tests/test_lifecycle_slice01.py` | complete |
| AC-12 | unresolved context and projection coverage loss still prevent execution | unresolved and projection-loss negative tests | `tests/test_lifecycle_slice01.py` | complete |
| AC-13 | human-input resume and sufficient reuse keep provider effects bounded | reuse/human-input regressions | `tests/test_lifecycle_slice01.py`, `tests/test_lifecycle_slice01_hardening.py` | complete |
| AC-14 | replay preserves state/view refs and causes zero provider/executor/events | Slice 01/02 effect-free replay regressions | `tests/test_lifecycle_slice01.py`, `tests/test_lifecycle_slice02.py` | complete |
| AC-15 | legacy documented facade and existing exports remain available | facade identity and public API digest regression | `tests/test_package_boundaries.py` | complete |
| AC-16 | legacy providers receive the caller's real step/state through bootstrap resolve | legacy provider request regression | `tests/test_context_resolution.py` | complete |
| AC-17 | lifecycle-neutral provider requests leave step/state empty | native provider request regression plus configured import guard | `tests/test_context_resolution.py`, `tests/test_package_boundaries.py` | complete |
| AC-18 | semantic scope inputs change query intent while opaque scope refs do not | scoped query/protected identifier regression | `tests/test_context_resolution.py` | complete |
| AC-19 | preparatory v5 fixture uses existing role v1 and singleton scoped output | v5 lossless fixture assertions | `tests/test_lifecycle_canonical.py` | complete |
| AC-20 | resolution input does not imply resolver-owned evidence reuse | input field guard plus lifecycle reuse call-count/view tests | `tests/test_context_resolution.py`, `tests/test_lifecycle_slice01.py` | complete |

## Negative assertions

- no executor call for unresolved context or projection coverage loss;
- no extra provider call when governed reusable evidence is sufficient;
- no provider/executor call and no appended event during replay;
- no runtime fan-out/join execution;
- no concrete stage name or provider backend in the new core contracts;
- no v1-v4 field acceptance/rejection change;
- no historical context-view checksum recomputation.

## Architecture Guardian PRECHECK

### Findings

No blocking authority conflict or missing decision was found.

- `[P1]` Persisted view evolution could invalidate replay if old mappings are
  rehydrated as v2. Mitigation: reducer/state continue preserving opaque event
  payloads; only new recordings use v2 and no migration is performed.
- `[P1]` Resolver neutralization could change retrieval behavior if query or
  requirement derivation is rewritten. Mitigation: retain the algorithm body and
  delegate both bootstrap and lifecycle inputs into the same neutral path, with
  semantic equivalence/call-count tests.
- `[P1]` Moving ContextNeed thresholds could introduce implicit policy drift.
  Mitigation: make current numeric values explicit in resolution-owned defaults
  and assert the complete derived EvidenceRequirement.
- `[P2]` Adding new public resolver types can desynchronize facades. Mitigation:
  inventory and identity-test deliberate exports without creating additional
  facade modules.

### Invariants at risk

- ContextNeed != ContextView;
- ContextView != ExecutionContextEnvelope;
- required resolution/projection coverage precedes execution;
- provider/executor output has no lifecycle authority;
- RoleProfile remains a stable organizational function;
- replay is deterministic and side-effect free;
- prior public/persisted versions remain readable without invented semantics.

## Open questions

none

## Implementation notes

Use two semantic product commits as requested. The active Exec Plan may be
included with the first commit because it records the pre-implementation
baseline and decisions. Do not migrate the concrete reference-pack stages to v5;
use a synthetic contract fixture representing the required future shape.

Implementation followed that boundary. The v5 contract is additive over v4;
configured resolution delegates directly to `ContextResolutionInput`; bootstrap
resolution delegates through `BootstrapContextResolutionAdapter`; provider
requests retain canonical `Demand` and optional compatibility-only bootstrap
step/state. Neutral calls leave both fields empty. `scope_query_inputs` lets a
caller add semantic scope intent through the existing governed planner without
searching opaque `scope_ref` values. Unused `reusable_evidence_refs` was removed
from the resolution input; reuse facts remain on the lifecycle view. Newly
recorded lifecycle views use explicit version 2 while the reducer continues
materializing the historical compact CDS reference index.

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

Environment-equivalent commands described in Baseline are used when the system
image does not expose the repository command directly.

Final local results:

- `git diff --check`: PASS;
- `ruff check src tests`: PASS;
- `mypy src/agentsorch`: PASS, 55 source files;
- `pytest -q`: PASS, 703 passed and 1 skipped;
- branch coverage: PASS, 84.74%, above the 84.63% baseline;
- build: PASS, sdist and wheel;
- repository guidance: PASS.

## Architecture Guardian REVIEW/AUDIT

No blocking finding remains. The review explicitly confirmed:

1. no concrete stage name entered runtime behavior;
2. no concrete provider entered the lifecycle;
3. no lifecycle-specific concept entered Solr, LocalSemantic or GitHub providers;
4. v1-v4 schemas and version-specific semantics are unchanged;
5. no public export was lost and the documented legacy facade preserves identity;
6. bootstrap resolution delegates through the explicit compatibility adapter
   and carries the caller's real step/state only to legacy providers;
7. configured lifecycle context no longer creates PlanStep, ExecutionPlan,
   CanonicalContextState or ContextProfileDefinition;
8. stage instance and scope participate in lifecycle-view identity/checksum;
9. ContextNeed/requirement refs participate in lifecycle-view identity/checksum;
10. replay remains deterministic and side-effect free, with the v2 event payload
    reduced to the existing compact CDS reference index;
11. no Technical Discovery, ImplementationUnit, runtime fan-out/join,
    ImplementationUnitContext or Developer execution behavior was implemented.

Compatibility follow-up preserved canonical `Demand` plus optional `step` and
`state` for documented legacy providers. Lifecycle-native requests set those
fields to `None`, so the configured lifecycle remains bootstrap-free.

## Completion record

- final status: implementation and local validation complete; PR/CI pending
- merged PR: pending
- residual risks: none within the preparatory scope; Issue #43 runtime work remains
  intentionally pending
