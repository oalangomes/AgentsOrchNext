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
- `ContextResolutionRequest` is provider-facing and contains no `PlanStep`,
  `ExecutionPlan`, `CanonicalContextState`, `LifecycleDefinition`, StageOutcome,
  Transition, ImplementationUnit, fan-out or join objects.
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
| AC-01 | v1-v4 remain lossless and unchanged | version-parametrized canonical regression | `tests/test_lifecycle_canonical.py` | pending |
| AC-02 | v5 represents v4 with and without bounded fan-out/join | schema/model/canonical round-trip tests | `tests/test_lifecycle_canonical.py` | pending |
| AC-03 | fan-out/join participate in deterministic lifecycle checksum | checksum variants | `tests/test_lifecycle_canonical.py` | pending |
| AC-04 | invalid v5 role/outcomes/fan-out/join fail closed | negative schema/model tests | `tests/test_lifecycle_canonical.py` | pending |
| AC-05 | future implementation-design shape is representable but not executable | contract fixture test plus zero execution assertion | focused lifecycle canonical test | pending |
| AC-06 | bootstrap and neutral resolver inputs select equivalent evidence | resolver equivalence regression | focused context test | pending |
| AC-07 | provider request is neutral and provider imports remain independent | structural field/import guards | package/context boundary tests | pending |
| AC-08 | configured lifecycle creates none of the four bootstrap bridge contracts | dependency/monkeypatch guard plus happy paths | Slice 01/02 focused tests | pending |
| AC-09 | ContextNeed defaults retain exact behavior with explicit owner | policy/default regression | Slice 01 hardening/context tests | pending |
| AC-10 | lifecycle view preserves scope, need, evidence, reuse, projection and budget audit data | mapping/checksum tests | focused lifecycle context tests | pending |
| AC-11 | distinct scope or needs cannot collide with identical evidence | identity/checksum variants | focused lifecycle context tests | pending |
| AC-12 | unresolved context and projection coverage loss still prevent execution | existing and strengthened negative tests | Slice 01 tests | pending |
| AC-13 | human-input resume and sufficient reuse keep provider effects bounded | existing/strengthened call-count tests | Slice 01 hardening tests | pending |
| AC-14 | replay preserves state/view refs and causes zero provider/executor/events | replay regressions | Slice 01/02 replay tests | pending |
| AC-15 | legacy documented facade and existing exports remain available | identity/export regression | `tests/test_package_boundaries.py` | pending |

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

## Completion record

- final status: pending
- merged PR: pending
- residual risks: pending
