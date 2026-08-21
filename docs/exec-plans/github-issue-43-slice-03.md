# Exec plan — GitHub Issue #43 / Slice 03

status: complete
issue: #43
pr: #69
owner: Codex

## Goal

Implement the complete `new-project-v1` Slice 03 from approved Functional
Design through governed Technical Discovery, first-class ImplementationUnit
canonicalization, scoped Implementation Design fan-out, per-unit approved
ImplementationUnitContext, current-only `join=all`, and idempotent release of
`implementation/<unit>` in `READY`. Developer execution is not part of this
slice.

## Baseline

- branch: `feat/issue-43-slice-03`, created from `origin/main` after fetch;
- `origin/main`: `070ea637732684013dca2cf521ef86eba302093d` (`Merge pull request #68 from oalangomes/refactor/pre-slice3-contract-context-convergence`);
- precondition contracts present: StageDefinition v5,
  `ContextResolutionInput`, `scope_query_inputs`, and LifecycleContextView v2;
- working tree before this plan: clean;
- `git diff --check`: PASS;
- `.venv/bin/ruff check src tests`: PASS;
- `.venv/bin/mypy src/agentsorch`: PASS, 55 source files;
- `.venv/bin/python -m pytest -q`: PASS, 703 passed, 1 skipped, 0 xfailed;
- `.venv/bin/python -m pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q`:
  PASS, 703 passed, 1 skipped, 84.74% total branch coverage;
- `.venv/bin/python -m build`: PASS, sdist and wheel;
- `.venv/bin/python scripts/verify_repository_guidance.py`: PASS;
- `ruff`, `mypy`, and plain `pytest` are exposed by the system environment, but
  the repository `.venv` is required for `pytest-cov` and the `python` command;
- CI at the base commit: `Context-first core CI` PASS and `Repository guidance
  guardrails` PASS. The unrelated automatic release-notes workflow failed; it
  is not a required product validation check for this slice.

## Authority and required reading

- `AGENTS.md`, `src/agentsorch/AGENTS.md`, `docs/AGENTS.md`;
- `docs/document-authority.md`;
- ADR 0008 and ADR 0021;
- `docs/lifecycle-definition.md`;
- `docs/canonical-demand-state.md`;
- `docs/artifact-contract.md`;
- `docs/context-need.md`;
- `docs/context-resolution.md`;
- `docs/execution-context-envelope.md`;
- `docs/role-profile-v2.md`;
- `docs/gates-loops-engineering-harness.md`;
- `docs/lifecycles/new-project-v1.md`;
- `docs/lifecycles/new-project-v1-slice-03-technical-discovery.md`;
- `docs/reference-packs/new-project-v1/**`;
- frozen StageDefinition v1-v5, RoleProfile v1/v2, Artifact, Gate, Gap,
  Transition, StageInstance, ContextNeed, Envelope, and CanonicalDemandState
  schemas/readers;
- Issue #43 in full.

No authority conflict was found. The native CDS v5 `implementation_unit`
shape is intentionally limited to `id` and `depends_on`, while Issue #43 and
ADR 0021 require new persisted provenance, stable checksum/identity, optional
repository location, and replayable canonical mapping. Those meanings do not
fit CDS v5 losslessly. The implementation will therefore add an explicit
native successor schema and reader while leaving v1-v5 schemas and readers
unchanged; it will not smuggle new fields into v5 or create a lossy adapter.

## Contracts reused

- StageDefinition v5 for versioned role, outputs/cardinality, completion and
  outcome gates, correction bound, context kinds, `fan_out_by`, and `join`;
- RoleProfile v2 as organizational defaults only;
- ArtifactContract and ArtifactCandidate/ValidationReport for real
  `technical-discovery@1` and `implementation-unit-context@1` payloads;
- GateDefinition/GateEvaluation v3 for audit-ready artifact, context,
  relationship/traceability, and composite evidence;
- StageInstance v2 for `(stage_ref, scope_ref)` identity and supersession;
- Gap v1 and TransitionDefinition v2 for governed backward loops;
- ContextNeed v2, ContextResolutionInput, LifecycleContextView v2, and Envelope
  v4 for lifecycle-neutral scoped context;
- the Demand event stream, reducer, optimistic append, and replay boundary.

## Architecture Guardian PRECHECK

### Affected contracts and runtime stages

- Technical Discovery proposal/validation/gate/approval pipeline;
- ImplementationUnit persisted contract, event, reducer, replay, and canonical
  projection;
- config-driven stage transition expansion into scoped StageInstances;
- scoped ContextNeed/resolution/projection/envelope pipeline;
- IUC validation, scoped readiness gate, approval, current-only join, and
  downstream READY release;
- backward Gap transitions and existing correction/transition counters.

### Invariants at risk

- AG-01, AG-02, AG-03, AG-04, AG-05, AG-08, AG-10, AG-11, AG-13, AG-17,
  AG-18, AG-19, and AG-20;
- executor/provider output remains proposal/evidence rather than authority;
- candidate is not canonical unit;
- `validated != approved`;
- StageInstance currentness is lineage, not list/timestamp order;
- replay is a pure reduction with zero external effects.

### Likely failure modes

- canonicalizing units before the governing composite PASS;
- interpreting a malicious executor outcome string as StageOutcome;
- hardcoding concrete stage or artifact names in generic runtime methods;
- treating `depends_on` as a scheduler;
- using opaque `scope_ref` as a query term or leaking Demand-wide evidence into
  every scoped view;
- approving IUC after structural validation but before the scoped gate;
- allowing historical superseded PASS to satisfy join;
- duplicate unit/fan-out/approval/join/release/counter events on retry;
- using historical join authorization for a new causal unit set;
- replay invoking providers/executors or appending events.

### Minimum regression proof

- AC-01..AC-22 mapped individually below;
- all 30 golden scenarios and CTX-01..CTX-10;
- causal event-order assertions, effect counters, idempotency assertions, and
  full state/checksum replay equality;
- Slice 01/02, context, providers, canonical schemas, and package-boundary
  regressions.

### Scope not to expand

- no Developer execution, source mutation, QA, or Delivery;
- no DAG/topological/dependency scheduling;
- no provider/vendor requirement or provider-specific lifecycle policy;
- no arbitrary workflow/fan-out DSL;
- no semantic change to StageDefinition v1-v4, CDS v1-v5, bootstrap context,
  historical ContextView, or Envelope predecessor readers.

## Boundary

### Starts with

- approved/current Functional Design artifacts and `technical-discovery`
  current StageInstance in `READY`;
- modern context and StageDefinition hardening present on `origin/main`.

### Ends with

- all current applicable Implementation Design scopes governed and joined;
- exactly one idempotent `implementation/<unit>` StageInstance per current
  applicable canonical unit, status `READY`;
- no Developer execution.

## Full causal flow

```text
approved Functional Design
-> technical-discovery ContextNeed derivation/reuse/delta resolution
-> LifecycleContextView v2 -> Envelope
-> TechnicalDiscovery proposed -> structurally validated
-> derive audited ImplementationUnit candidates
-> validate unit identity + unique ids + relationships + required context
-> auditable technical-discovery-ready children -> composite PASS
-> approve TechnicalDiscovery
-> ImplementationUnitIdentified per candidate
-> reducer materializes canonical ImplementationUnits
-> ImplementationUnitSetActivated switches the complete current set
-> transition target StageDefinition declares fan_out_by=implementation_units
-> scoped implementation-design/<unit> current instances
-> scoped needs/query inputs/views/envelopes
-> IUC proposed -> validated -> scoped readiness children/composite PASS
-> approve the matching IUC
-> join all current applicable scopes for the same fan-out cause
-> release implementation/<unit> READY exactly once
```

## Canonicalization order

The implementation will derive candidates from the validated TechnicalDiscovery
payload but keep them outside CanonicalDemandState. Candidate validation and
the four child GateEvaluations are persisted before the composite. Only after
the composite `technical-discovery-ready` PASS will the runtime approve the
Artifact, append `implementation-unit.identified` events, and atomically append
`implementation-unit-set.activated` after all members are materialized. Fan-out
StageInstances are causally downstream of activation. Event-sequence tests
assert this relative order rather than incidental generated identifiers.

## ImplementationUnit model and events

- Add a canonical `ImplementationUnit` value with stable user-facing unit id,
  semantic scope, optional `repository_ref`, informational `depends_on`,
  TechnicalDiscovery/proposal provenance, and deterministic checksum.
- Identity is Demand-local and deterministic from governed candidate meaning;
  unit id uniqueness is enforced over the complete candidate set.
- `implementation-unit.identified` is domain-owned, idempotent by canonical
  identity, correlated to the Demand/run, and caused by the approved
  TechnicalDiscovery/governing gate chain.
- Identification materializes/cache units without changing the current set.
  `implementation-unit-set.activated` validates the exact materialized member
  set, checksums, Demand/discovery/producer provenance and relationship targets,
  then switches the current pointer and members together. Replay consumes only
  events; a crash during identification leaves the prior set current.
- Native persisted state evolves explicitly; v1-v5 readers remain unchanged.

## Fan-out design

- Transition/release code inspects the target StageDefinition. If it declares
  `fan_out_by=implementation_units`, the runtime expands over the current
  applicable canonical unit set; it does not branch on concrete stage ids.
- Scoped StageInstance identity includes lifecycle, stage ref, unit scope,
  visit, and predecessor lineage. Repeated advance uses the same deterministic
  causal identity and appends no duplicate `stage.created` event.
- `depends_on` is never read by scheduling/release logic.
- Execution applicability is stricter than lineage currentness for configured
  unit fan-out: a lineage head must also carry the current fan-out set ref and
  have scope membership in the activated set. Runnable selection and join share
  this helper; removed scopes remain historical but cannot execute or release.

## Scoped context design

- ContextNeeds are derived from StageDefinition concrete requirements,
  RoleProfile defaults, the scoped StageInstance, the canonical unit, current
  governed state, and output contract semantics.
- The lifecycle/application boundary converts only governed unit semantics
  (id, scope concepts, repository hints when present, and declared change
  targets/contracts/symbols/paths when present) into neutral
  `scope_query_inputs`.
- Opaque scope identity is never inserted automatically into a query.
- ContextResolver/provider contracts do not import or receive
  ImplementationUnit.
- Reuse is evaluated per need and scope before external resolution; evidence
  from another unit is reusable only when governed provenance/relationship
  authorizes that projection.

## ImplementationUnitContext design

- The configured output remains `implementation-unit-context@1`, singleton per
  scoped StageInstance.
- Schema validation is followed by deterministic `unit_ref == scope_ref` and
  ArtifactRelation/traceability validation.
- A structurally valid wrong-unit IUC receives non-PASS scoped gate evidence.
- Approval occurs only after `implementation-unit-ready/<scope>` PASS.

## Gate and outcome design

- `technical-discovery-ready` becomes a composite over explicit child gates for
  TechnicalDiscovery validity, candidate validity, required context, and
  relationship validity.
- `implementation-unit-ready` becomes a composite over IUC validity, scoped
  context sufficiency, and scoped traceability.
- Gate evaluations carry StageInstance/scope-bearing evaluated refs and
  diagnostics; StageOutcome remains separate.
- `completed` uses completion gates. `functional_gap` and `architecture_gap`
  use only configured outcome gates. Executor strings alone have no authority.
- Gap completion produces zero ImplementationUnit canonicalization/fan-out.

## Backward correction loops

- The reference lifecycle materializes four TransitionDefinition v2 backward
  transitions with `max_uses=2` and `scope_strategy=unscoped`.
- A scoped implementation-design Gap preserves
  `affected_scope_refs=[stage.scope_ref]`; transition scope strategy controls
  target broadening and does not erase Gap provenance.
- Transition-use count remains per definition/LifecycleInstance. The third use
  blocks with `lifecycle_loop_limit_exceeded` and no transition event.
- Initial execution is not a correction. Each current StageInstance uses its
  configured `max_correction_attempts=2`; the third automatic correction
  creates no Execution.
- A locally resolvable ContextNeed never synthesizes a lifecycle Gap.

## Current applicable StageInstance

- Normative key: `(stage_ref, scope_ref)`.
- A revisit must supersede the unique current lineage head with `visit+1`.
- For `fan_out_by=implementation_units`, execution applicability additionally
  requires the StageInstance's `fan_out_set_ref` to equal the activated current
  set and its scope to be a current member.
- Historical and removed-scope instances remain persisted/replayable but cannot
  be claimed, progressed, joined, or released.
- No array order, timestamp, current Run, or “last created” heuristic is used.

## Join and release

- `join=all` examines exactly the current applicable scoped StageInstances for
  the current applicable canonical unit fan-out cause.
- Each child must have governed `completed` outcome and matching readiness gate
  PASS; any current blocked/non-PASS child keeps join false.
- Historical/superseded PASS never substitutes for a current child.
- Join completion and downstream stage identity are deterministic. Release
  expands the configured next StageDefinition over the same unit set and stops
  at `READY`.
- A revised causal unit set requires fresh current children and a fresh join;
  historical join evidence is inapplicable.

## Replay

Replay must reconstruct TechnicalDiscovery/IUC artifact status, candidate audit
refs, canonical units and relationships, current/historical scoped stages,
ContextNeeds/views, scoped gates, gaps/scopes, outcomes/transitions and use
counters, corrections, join/release, causation, and correlation. Replaying the
same persisted events must produce the same native state and semantic checksum
with provider calls = executor calls = appended events = new artifacts = new
transitions = 0.

## Reference-pack migration

- migrate `technical-lead` to RoleProfile v2 with exact version;
- migrate `technical-discovery` to the modern stage version that losslessly
  carries output cardinality, context kinds, completion/outcome gates, and
  correction bound (v5 is acceptable and keeps one modern shape);
- migrate `implementation-design` to StageDefinition v5 with singleton IUC,
  bounded correction, `fan_out_by=implementation_units`, and `join=all`;
- make both readiness gates real composites with auditable children;
- configure both functional and architecture Gap gates with appropriate
  evidence requirements;
- configure all four backward transitions as v2, unscoped, `max_uses=2`;
- update the complete fixture and reference-pack validation assertions without
  activating Slice 04 execution.

## Acceptance evidence

| AC | Behavior to prove | Planned test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | real TD schema; invalid payload yields no units | `test_02_invalid_td_has_no_units_or_fanout` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-02 | candidates remain noncanonical until TD composite PASS | `test_03_04_*`, `test_11_12_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-03 | first-class identity/event/state/replay | `test_01_*`, `test_29_*` | `tests/test_lifecycle_slice03.py`, `src/agentsorch/lifecycle/state.py` | PASS |
| AC-04 | repository is optional | `test_05_repository_is_optional_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-05 | depends_on is informational | `test_06_depends_on_does_not_schedule_or_block_fanout` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-06 | provider equivalence preserves lifecycle semantics | `test_10_provider_identity_does_not_change_lifecycle_semantics` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-07 | governed handoff reuse calls provider zero times | `test_08_approved_governed_scoped_knowledge_*`, `test_08_09_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-08 | TD completion and outcome gates are distinct | `test_01_*`, `test_23_24_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-09 | N units create exactly N scoped stages idempotently | `test_13_14_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-10 | revisits supersede same-key predecessor and preserve history | `test_20_superseded_historical_pass_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-11 | Need/View/Envelope/IUC scope isolation | `test_15_*`, `test_15_16_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-12 | same role derives stage/scope-specific needs | `test_15_16_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-13 | matching IUC approved only after scoped PASS | `test_17_*`, `test_18_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-14 | ID outcomes require governed Gap gates | `test_25_*`, `test_26_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-15 | Gap preserves unit cause while transition broadens | `test_25_scoped_id_gap_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-16 | four backward transitions bounded at two uses | reference-pack contract tests, `test_27_*` | `tests/test_architecture_contracts.py`, `tests/test_lifecycle_slice03.py` | PASS |
| AC-17 | correction bound is two per scoped instance | `test_28_*` plus existing generic per-instance correction regressions | `tests/test_lifecycle_slice03.py`, `tests/test_lifecycle_slice02.py` | PASS |
| AC-18 | join all is current-only | `test_19_21_*`, `test_20_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-19 | downstream READY release is idempotent | both `test_22_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-20 | local Need resolution does not create lifecycle Gap | `test_08_09_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-21 | replay equality and zero effects | `test_22_*`, `test_29_*` | `tests/test_lifecycle_slice03.py` | PASS |
| AC-22 | generic core has no concrete stage/provider branches | package and unit-neutral guards | `tests/test_package_boundaries.py`, `tests/test_lifecycle_slice03.py` | PASS |

## Golden harness

The consolidated deterministic harness names and proves all 30 original issue
scenarios plus the final-review matrix:
TD happy A/B; invalid TD; duplicate id; broken dependency; optional repository;
depends_on non-scheduling; unresolved Need; reuse zero-call; delta call; provider
equivalence; non-PASS zero units; ordered canonicalization; A/B fan-out;
same-causal-release idempotent fan-out; real changed-set applicability and
supersession; no leakage; same role/different needs; governed IUC A/B;
wrong-unit IUC; blocked child; superseded historical PASS; final child release;
idempotent release; both TD gaps; both scoped ID gaps; malicious outcome string;
bounded transition uses; directly proven scoped correction/A-B isolation;
partial-materialization crash/replay; atomic unit-set activation; deterministic
replay; frozen TechnicalDiscovery v1 compatibility; and schema/readers.

## Context-hardening matrix

CTX-01..CTX-10 are asserted in `tests/test_lifecycle_slice03.py` and
`tests/test_package_boundaries.py`: distinct scope refs/query inputs,
opaque id excluded from query, resolver/provider boundary purity, distinct view
identities, correctly scoped Need refs, no unauthorized cross-scope reuse,
lifecycle-native configured resolution, and untouched legacy compatibility.

## Negative assertions

- no executor/provider approval, gate, canonical state, transition, currentness,
  join, correction-limit, or release authority;
- invalid Artifact/non-PASS/unresolved context produces no units/fan-out;
- retries/replay do not duplicate units, scoped stages, approvals, joins,
  releases, transition uses, or correction attempts;
- no executor call with unresolved required context or third correction;
- no downstream executor call while join waits;
- no provider call for sufficient governed scoped knowledge or during replay;
- no concrete provider dependency, `depends_on` scheduling, opaque scope query,
  or bootstrap context construction in the new path.

## Risks and failure modes

- the configured runtime is currently unscoped when selecting runnable stages
  and creating transition targets; fan-out must be introduced without changing
  Slice 01/02 selection semantics;
- current v5 Gap admission incorrectly conflates unscoped transition strategy
  with empty affected-scope provenance and must be corrected generically;
- artifact input lookup currently assumes unscoped producer instances and must
  resolve scoped inputs without permitting cross-unit leakage;
- generic composite gate evaluation currently knows artifact/context/Gap
  mechanics but not candidate-set or scoped IUC relationship semantics;
- event idempotency must be causal/deterministic, not “some item exists”.

## Non-goals / forbidden expansion

- Developer execution or implementation result;
- mutable workspace/source, code modification, QA, Delivery, deployment;
- Solr/LocalSemantic/GitHub/Graph/Kafka requirement;
- streaming fan-out or partial join release;
- DAG scheduler, dependency ordering, critical path, or cross-Demand scheduling;
- generic workflow DSL or arbitrary `fan_out_by` expressions;
- public root exports unless the new canonical primitive is consistent with
  existing lifecycle contract exports and digest tests are updated explicitly.

## Open questions

none

## Validation

```bash
git diff --check
.venv/bin/ruff check src tests
.venv/bin/mypy src/agentsorch
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
.venv/bin/python -m build
.venv/bin/python scripts/verify_repository_guidance.py
```

Focused suites will cover lifecycle canonical contracts; Slices 01/02/03;
replay; context resolution/projection/query planning/provider compatibility;
package boundaries; Solr; LocalSemantic; and repository knowledge.

## Completion record

- final status: complete; all AC-01..AC-22, 30 golden scenarios, and final-review
  ZS/UA/TC/SC/FI/RP scenarios PASS
- PR #69: open; merge pending final CI/review
- final validation: 751 passed, 1 skipped; 84.85% branch coverage; Ruff,
  mypy, build, diff-check, repository guidance, and focused suites PASS
- residual risks: CI has not run on the unpushed local head; Developer remains
  intentionally out of scope and no provider is required by the lifecycle

## Architecture Guardian REVIEW/AUDIT

### Verdict

PASS. No BLOCKER, MAJOR, or MINOR findings remain.

### Invariants checked

AG-01, AG-02, AG-03, AG-04, AG-05, AG-08, AG-10, AG-11, AG-13, AG-17,
AG-18, AG-19, and AG-20. The audit traced source/provider evidence through
resolver, CDS, scoped projection/view, executor proposal, validation/gates,
domain events, reducer, and side-effect-free replay.

### Mandatory diff audit

1. Units before TD PASS: no.
2. Executor canonicalizes units: no.
3. Executor selects outcome without governed gate: no.
4. Concrete stage-name branch in generic runtime: no.
5. `depends_on` schedules work: no.
6. Repository mandatory: no.
7. Fan-out idempotent: yes.
8. Currentness uses lineage/supersession: yes.
9. Superseded instance satisfies join: no.
10. Opaque `scope_ref` becomes query term: no.
11. ImplementationUnit enters ContextResolver/provider request: no.
12. Semantic scoped context uses `scope_query_inputs`: yes.
13. B-only evidence satisfies A without governed authorization: no.
14. Wrong-unit IUC passes: no.
15. Structurally valid IUC is approved before gate PASS: no.
16. Scoped gaps preserve `affected_scope_refs`: yes.
17. Upstream correction target uses unscoped strategy: yes.
18. Third backward transition use executes: no.
19. Third automatic correction executes: no.
20. Join considers only current applicable instances/current unit-set cause: yes.
21. Downstream release duplicates on retry: no.
22. Replay invokes provider/executor/appends: no.
23. A concrete provider became required: no.
24. Slice 01/02 semantics changed: no; focused and full regressions pass.

### Missing regression proof / scope drift

None. The new CDS v6 is the smallest lossless persisted-contract evolution;
v1-v5 remain readable. No Developer, DAG scheduler, provider-specific policy,
builtin agent, QA, or Delivery behavior entered the slice.
