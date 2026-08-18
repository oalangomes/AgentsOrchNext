# Exec plan — Issue #40: Slice 01 Entry admission + Solution Definition

status: complete
issue: #40
pr: #52 — remediation in progress
owner: Codex

## Goal

Prove the first functional, configuration-driven lifecycle slice: a governed
SourceArtifact is admitted before any lifecycle/stage creation; the admitted
Demand reaches its configured first StageInstance; derived ContextNeeds are
resolved/projected before an immutable executor-independent envelope; generic
policy and artifact mechanics produce, validate, gate, approve and transition
configured outputs; replay reconstructs the same state without effects.

## Authority and required reading

- `docs/document-authority.md`
- `docs/adr/0018-new-project-v1-and-execution-policy.md`
- `docs/adr/0019-new-project-slice-01-solution-definition.md`
- `docs/lifecycle-definition.md`
- `docs/context-need.md`
- `docs/role-profile-v2.md`
- `docs/execution-context-envelope.md`
- `docs/artifact-contract.md`
- `docs/canonical-demand-state.md`
- `docs/gates-loops-engineering-harness.md`
- `docs/lifecycles/new-project-v1.md`
- `docs/lifecycles/new-project-v1-slice-01-solution-definition.md`
- `docs/schemas/v1/`, `docs/schemas/v2/`, `docs/schemas/v3/`
- `docs/reference-packs/new-project-v1/`

## Boundary

### Starts with

Slice 0 / #38 merged at `5a32546`: Demand-keyed canonical state, versioned
lifecycle/stage contracts, one synthetic output path, deterministic replay,
and the reference pack structural validation are available.

### Ends with

The generic runtime can execute a configured entry and configured multi-output
first stage through admitted source, governed context, binding selection,
proposals, validation, composite gates, approval, completed StageOutcome and
TransitionResolver release of the next configured stage.

## Non-goals / forbidden expansion

- Functional Design execution, BDD, Technical Discovery, fan-out/join and
  lifecycle backward loops.
- Selective per-artifact correction/supersession (Slice 02).
- First-class Gap routing, `outcome_gate_refs`, a workflow/DAG engine or a
  lifecycle-specific runtime registry.
- Real provider, model, LLM, source mutation, publication or approval
  framework beyond current contract mechanics.
- Domain classes or core behavior that name reference-pack artifacts, roles,
  stages, or lifecycle IDs.

## Frozen decisions

- Entry is lifecycle admission, not a Stage; failure has an auditable typed
  result but creates no LifecycleInstance, StageInstance, envelope, execution
  or proposal. (ADR 0019; `lifecycle-definition.md`)
- SourceArtifact remains authoritative; its content is not duplicated into
  CanonicalDemandState and media type is never inferred. (ADR 0019;
  `artifact-contract.md`)
- ContextNeed is the existing evidence/satisfaction/resolution/projection
  pipeline evolved as a knowledge delta, with lossless canonical statuses.
  (`context-need.md`)
- RoleProfile is a versioned organizational function; execution binding is
  selected only by organization-owned ExecutionPolicy. (ADR 0018;
  `role-profile-v2.md`)
- Envelope is immutable, executor-independent, one per Execution; bindings,
  models and options live in invocation/receipt, not its semantic checksum.
  (`execution-context-envelope.md`)
- Artifact validation, GateEvaluation, approval, StageOutcome and Transition
  remain distinct; executor claims have no governance authority.
  (`artifact-contract.md`; `gates-loops-engineering-harness.md`)
- Correction is bounded by configured StageDefinition policy, counts only
  corrections per StageInstance, and is neither a StageOutcome nor transition.
- The core consumes resolved typed configuration and never branches on
  reference-pack vocabulary.

## Affected contracts / files

- LifecycleDefinition / StageDefinition schemas and readers: explicit entry
  requirements, configured stage correction policy and exact contract refs.
- ContextNeed schema/reader: canonical lossless statuses and provenance.
- ExecutionContextEnvelope schema/reader: multiple configured expected outputs
  plus role/context/effective policy semantics where not already lossless.
- CanonicalDemandState schema/reducer/replay: entry, operational context,
  pending action/human input, execution, gates, artifacts and correction refs.
- Generic lifecycle configuration resolver/runtime and existing context
  resolver/projector integration.
- Reference pack lifecycle, stages, roles, artifacts, gates and policies.
- `tests/test_lifecycle_slice01.py` and compatibility/schema regression tests.
- `docs/current-status.md` only after full evidence exists.

## Risks and failure modes

- Creating a lifecycle or artificial entry Stage before failed admission.
- Conflating `validated` with `approved`, or letting executor-reported PASS,
  outcome or target stage gain authority.
- A parallel ContextNeed resolver/projector, retrieval before reuse, or sending
  a resolution-satisfied but projection-insufficient need to execution.
- A lossy schema adapter hiding missing entry/status/multi-output semantics.
- Binding/model leakage into the envelope checksum or a fallback not explicitly
  authorized by policy.
- Aggregate gate diagnostics being discarded, historical evaluations replaced,
  or correction count reset by a Run change.
- Side effects during replay, state drift, orphan events or hardcoded reference
  pack vocabulary in core behavior.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Configured entry admission precedes lifecycle/stage creation and failure has zero execution effects. | `test_entry_admission_is_configured_and_failure_creates_no_lifecycle_effects`; `test_entry_rejects_checksum_provenance_and_media_policy_without_execution` | `tests/test_lifecycle_slice01.py`; `AdmissionStore` | verified |
| AC-02 | Schema evolution is lossless with prior readers/upcasts preserved. | `test_stage_definition_v2_rejects_v3_context_requirements_and_v3_round_trips`; `test_historical_source_checksum_is_accepted_without_rewriting_and_tampering_fails`; existing v3/v4 reader tests | `StageDefinition`; `SourceArtifact`; canonical readers | verified |
| AC-03 | Source requirement is input-only; stage no longer emits a source copy. | `test_reference_pack_solution_definition_uses_source_as_input_only` | reference lifecycle/stage configuration | verified |
| AC-04 | Derived required ContextNeed uses the existing resolution/projector path and blocks pre-envelope. | `test_context_reuses_governed_source_knowledge_before_resolution`; `test_role_preference_without_configured_delta_creates_no_required_need`; `test_unresolved_context_blocks_before_envelope_or_execution` | `ConfiguredLifecycleRuntime._resolve_context`; `ContextResolver` | verified |
| AC-05 | All canonical ContextNeed statuses round-trip without mapping waived to satisfied. | `test_context_need_statuses_are_lossless` | `ContextNeed v2` | verified |
| AC-06 | Exact RoleProfile version and configured discovery behavior are auditably materialized. | `test_happy_path_is_generic_multi_artifact_governed_transition`; `test_contract_versions_round_trip_without_loss_and_core_stays_vocabulary_neutral` | `ExecutionContextEnvelope v3`, execution audit | verified |
| AC-07 | Projection coverage loss prevents envelope/execution. | `test_real_projection_budget_loss_blocks_before_execution`; `test_role_profile_runtime_and_schema_reject_zero_default_budget` | `ContextProjector` integration | verified |
| AC-08 | HumanInput resolves the same lifecycle/stage with a new context/envelope. | `test_human_input_resumes_same_lifecycle_and_stage_with_new_context`; `test_nonempty_insufficient_human_input_keeps_need_and_pending_action_open`; blank-input regression | state events/audit | verified |
| AC-09 | Policy selects preferred, permitted fallback, and blocks unavailable required binding without call. | `test_execution_policy_prefers_then_explicitly_falls_back_and_required_unavailable_blocks` | `LifecycleConfigurationCatalog.select_binding` | verified |
| AC-10 | Configured multi-output candidates validate against real reference schemas. | `test_happy_path_is_generic_multi_artifact_governed_transition`; `test_multi_artifact_contract_failures_remain_proposals_without_approval_or_transition`; `test_invalid_configured_artifact_payload_remains_unapproved` | `ValidationReport` and pack schemas | verified |
| AC-11 | Configured traceability passes/fails from typed evidence/relations. | `test_invalid_traceability_and_malicious_executor_claim_do_not_govern`; `test_typed_artifact_relation_must_be_configured` | artifact traceability config | verified |
| AC-12 | Child evaluations are persisted and composite ALL has deterministic outcomes/config validation. | `test_happy_path_is_generic_multi_artifact_governed_transition`; `test_composite_all_preserves_children_and_precedence` | `GateEvaluation v2` | verified |
| AC-13 | Only composite PASS approves validated artifacts; downstream sees approved refs. | happy-path and invalid-output tests above | reducer artifact status/approval events | verified |
| AC-14 | Correctable invalid work yields NEEDS_REVISION without StageOutcome/transition; operational impossibility blocks. | multi-artifact, traceability and required-binding tests above | `ConfiguredLifecycleRuntime.advance` | verified |
| AC-15 | Configured correction limit allows exactly two corrections per StageInstance. | `test_correction_limit_is_stage_scoped_across_runs` | v4 correction refs/replay | verified |
| AC-16 | Only governed PASS + approval + completed outcome permits configured TransitionResolver release. | `test_happy_path_is_generic_multi_artifact_governed_transition`; malicious-executor test | `TransitionResolver` | verified |
| AC-17 | Replay returns the same semantic state/checksum and invokes no external effect. | `test_replay_is_effect_free_and_v4_state_round_trips` | `DemandRepository.replay` | verified |
| AC-18 | An alternate configuration proves one core path and static regression forbids reference-pack behavior names. | `test_alternate_configuration_uses_the_same_generic_runtime_path`; static assertion in contract test | generic configuration catalog/runtime | verified |

## Negative assertions

- Admission failure: no LifecycleInstance, StageInstance, envelope, execution,
  Artifact proposal, approval, outcome, transition or executor call.
- Required unresolved or projection-insufficient context: no envelope,
  execution, proposal, approval, outcome or transition; no unneeded resolver
  call when approved governed knowledge already satisfies the Need.
- Required binding unavailable: no executor call or proposal.
- Any invalid/missing/undeclared/wrong-version/duplicate output: no approval,
  StageOutcome or transition.
- NEEDS_REVISION: no approval, StageOutcome or transition; third correction:
  no executor call and a deterministic blocker only.
- Malicious executor governance claims: no unauthorized approval, outcome or
  release of the next Stage.
- Replay: no executor/provider/validator-with-effects/human-input effect,
  event, gate evaluation, artifact, correction or mutation.

## Resolved decisions

- Artifact traceability remains data-driven: every configured relation rule
  must name both an allowed relation type and a well-formed target reference;
  the target must resolve to a governed applicable input/source/artifact. No
  relation vocabulary is special-cased in the runtime.
- The issue calls out a historical `solution-definition-default` versus
  `solution-architect-default` discrepancy. ADR 0019 / the current pack use
  `solution-architect-default`; retain that configured ID and do not rename or
  hardcode it in runtime.

## PR #52 review remediation (2026-08-18)

The prior completion verdict is superseded. The following review findings are
blocking until the listed regression evidence passes; the PR must not close
Issue #40 while this section remains in progress.

| Finding | Required correction | Regression proof |
|---|---|---|
| F-01 | Replace Slice-01 local ContextNeed resolver/evidence model with the existing resolver and projector contracts. | Existing resolver/provider path is invoked; replay has no effect. |
| F-02 | Derive Needs only from a typed knowledge delta, never merely from role preferences. | Sufficient governed input creates no artificial required Need. |
| F-03 | Persist factual HumanInput evidence and re-evaluate it through the same requirement path on resume. | Valid/invalid human input produces the corresponding status without fabricated content. |
| F-04 | Keep v4 strict for its native records without claiming implicit v3-to-v4 validity. | v3 and v4 readers remain versioned; v4 nested semantic round trips retain every native field. |
| F-05 | Restrict Slice 01 execution to its configured entry stage boundary. | A second advance after release makes no executor/state side effect. |
| F-06 | Validate traceability relation target format, version and governed applicability from contract data. | Bad target/reference/version fails before approval. |
| F-07 | Restore the lifecycle transition invariant for every configured stage/outcome. | Invalid later-stage lifecycle configuration is rejected. |
| F-08 | Model context/composite gates without fabricated artifact/report identifiers. | Their canonical payloads omit irrelevant fields. |
| F-09 | Reject unknown/wrong outputs diagnostically without materializing ArtifactCandidate state. | No artifact proposal/ref is persisted for rejected output. |
| F-10 | Scope child gate diagnostics to their declared contract/input. | An invalid contract cannot poison unrelated child gates. |
| F-11 | Correct event causation to actual predecessor facts and preserve it on replay. | Causation-chain regression asserts no self-causation. |
| F-12 | Carry concrete governed input instance refs separately from expected contract refs. | Envelope identifies source/artifact instances and its v4 reader preserves both. |
| F-13 | Keep reference pack lifecycle transitions structurally complete without executing future stages. | Pack validates and only Slice-01 entry may execute. |

### Remediation PRECHECK (2026-08-18)

**Affected path:** configuration -> admission -> existing context resolver ->
projector -> envelope -> executor result -> proposal/gates -> reducer/replay.

**Invariants at risk:** AG-01, AG-03–AG-05, AG-10–AG-11, AG-13, AG-17 and
AG-20. The corrections must retain the Slice-01 boundary, preserve historical
readers, keep the reference pack declarative and introduce no executor/provider
or future-stage policy.

**Minimum proof:** focused regressions for F-01 through F-13, strict JSON
schema validation of every persisted canonical version, replay equivalence with
zero effects, and the repository validation suite. A new Architecture Guardian
REVIEW is required after the final diff.

### Architecture Guardian REVIEW (2026-08-18)

#### Verdict

`PASS`

#### Scope reviewed

PR #52 remediation: typed configuration/lifecycle invariants, entry-stage
execution boundary, ContextNeed evidence normalization and projection,
HumanInput provenance, envelope/gate/state contract evolution, proposal/gate
causation, reference-pack structural validation and replay.

#### Invariants checked

AG-01, AG-03–AG-05, AG-08, AG-10–AG-11, AG-13, AG-17 and AG-20.

#### Findings

No remaining blocking or major finding. The runtime uses shared
`EvidenceCandidate` and `evaluate_requirement_satisfaction` semantics, keeps
HumanInput content only in its governed content record, carries source/artifact
instance identities separately from expected input contracts, and limits
execution to the lifecycle's configured entry StageInstance. Rejected executor
outputs are auditable events, never artifact state. Gate and transition facts
now cite predecessor facts rather than themselves.

#### Regression evidence

- `tests/test_lifecycle_slice01.py`: 36 passed, including blank HumanInput,
  no-effect second advance, rejected unknown output, causation and v4 envelope
  regressions.
- Full suite: `389 passed, 1 skipped`; coverage `85.09%`.
- `ruff`, `mypy`, package build, repository-guidance verification and
  `git diff --check` passed.

#### Scope drift

None. No future-stage execution, provider-specific policy, lifecycle-specific
runtime branch, or development tooling dependency was introduced.

## PR #52 architectural remediation — round 2 (2026-08-18)

Status: **resolved**. This round was complete when recorded; its completion
declaration is superseded by round 3 while the findings below are rechecked.

| Finding | Status | Required evidence |
|---|---|---|
| F-01 canonical ContextResolver integration | resolved | `test_happy_path_is_generic_multi_artifact_governed_transition`; `test_context_reuses_governed_source_knowledge_before_resolution`; provider-bound fake and replay-negative proof. |
| F-02 governed knowledge-delta derivation | resolved | `test_role_preference_without_configured_delta_creates_no_required_need`; configured `context_need_kinds` delta in the happy/unresolved paths. |
| F-03 strict canonical state v4 | resolved | `test_v4_state_rejects_malformed_nested_canonical_records`; v4 nested v3 defs plus Slice-01 defs and semantic round trip. |
| F-04 semantic future-stage outcomes | resolved | `test_future_stage_outcomes_exclude_operational_gate_states`; normative stage and transition pack. |
| F-05 canonical GateEvaluation v3 | resolved | `test_gate_evaluation_v3_canonical_round_trips_without_placeholder_ids`. |
| F-06 real projection coverage | resolved | `test_real_projection_budget_loss_blocks_before_execution`. |
| F-07 traceability target regression | resolved | `test_configured_traceability_relation_requires_governed_exact_target`. |
| F-08 replay isolation | resolved | `test_replay_is_effect_free_and_v4_state_round_trips` snapshots all governed refs/counters and provider/executor calls. |

### Architecture Guardian REVIEW — remediation round 2 (2026-08-18)

#### Verdict

`PASS`

#### Evidence

That round's diff retained the Slice-01 boundary and used the existing
ContextResolver/ContextProjector pipeline. Stage knowledge requirements are
typed configuration rather than RoleProfile mandates; v4 preserves strict
native records plus explicit Slice-01 records; GateEvaluation v3 remains
lossless without fabricated identifiers; future-stage pack outcomes do not
model operational gate states. No reference-pack vocabulary branch, provider
policy, future-stage execution, or replay side effect was introduced.

Validation: `397 passed, 1 skipped`; coverage `85.12%`; Ruff, mypy, build,
repository guidance and `git diff --check` passed.

## PR #52 architectural remediation — round 3 (2026-08-18)

Status: **resolved**. AC-02, AC-07 and AC-08 were reverified after the
localized compatibility and consistency corrections below.

| Finding | Status | Required evidence |
|---|---|---|
| F-01 HumanInput/PendingAction consistency | resolved | Insufficient/blank input leaves the required Need unresolved and PendingAction open; sufficient declared evidence resolves both during canonical reevaluation; replay retains each state. |
| F-02 StageDefinition v2 lossless boundary | resolved | v2 rejects `context_need_kinds`; v3 mapping/canonical reader round-trips it. |
| F-03 SourceArtifact checksum compatibility | resolved | Historical checksum version 1 is accepted without rewriting, tampering fails and version 2 remains valid. |
| F-04 valid projection-loss proof | resolved | Runtime and schema reject a zero budget; valid budget 1 causes real Projector coverage loss before execution. |
| F-05 CDS v3/v4 compatibility wording | resolved | Documentation preserves versioned readers and makes no implicit v3-to-v4-validity claim. |

### Final Architecture Guardian Review (2026-08-18)

#### Verdict

`PASS`

#### Scope reviewed

Round 3 only: factual HumanInput evidence and pending-action state, versioned
SourceArtifact checksum compatibility, StageDefinition version boundary,
RoleProfile budget parity, ContextProjector coverage proof and v3/v4 contract
wording.

#### Invariants checked

AG-01, AG-03–AG-05, AG-10–AG-11, AG-13, AG-17 and AG-20.

#### Findings

No remaining blocker or major finding. HumanInput no longer gains relevance,
alignment, authority, trust or knowledge type by being non-empty; its declared
facts go through the canonical evaluator before resolving its PendingAction.
SourceArtifact checksum version 1 retains historical canonicalization while
version 2 covers the new auditable fields. No migration, future-stage behavior
or reference-pack hardcode was introduced.

#### Regression proof

The isolated required battery passed. Full validation: `401 passed, 1 skipped`;
coverage `85.11%`; Ruff, mypy, build, repository guidance and `git diff --check`
passed.

## Implementation notes

Contract versions will be chosen only after inspecting current schema capacity.
Each added version will preserve historical payload readers and receive a
semantic round-trip test. Resolved internal types will carry names distinct
from their canonical public counterparts.

### Architecture Guardian PRECHECK (2026-08-18)

#### Verdict

`PASS WITH CONCERNS`

#### Scope reviewed

The proposed generic entry-to-first-stage path and its effects on lifecycle
configuration, source provenance, context resolution/projection, envelope,
execution binding, artifacts, gates, state/replay and the reference pack.

#### Invariants checked

AG-01 context-first core; AG-03 authority beats convenience; AG-04 provenance
first-class; AG-05 distinct lifecycle/artifact concepts; AG-06 RoleProfile is
not a persona; AG-08 executor interchangeability; AG-10 relevance-preserving
evidence requirements; AG-11 visible projection loss; AG-13 effect-free
replay; AG-17 missing information remains missing; AG-18 configuration is not
a god object; AG-20 explicit contract evolution.

#### Findings

1. **MAJOR — admission must not route through Slice 0 `ensure`.**
   `GovernedLifecycleRuntime.advance` calls `DemandRepository.ensure` before
   source processing (`src/agentsorch/lifecycle_runtime.py`), which materializes
   a LifecycleInstance before admission. The Slice 01 path must evaluate and
   persist `AdmissionEvaluation` at the Demand boundary first, then call the
   aggregate initializer only on PASS. This protects AG-03, AG-04 and AG-05.
2. **MAJOR — current schemas cannot losslessly carry Slice 01 semantics.**
   Lifecycle v1 has no entry requirements; Stage v1 has no explicit output
   cardinality/correction policy; RoleProfile v1 lacks exact version/discovery;
   ContextNeed v1 lacks canonical statuses; Envelope v2 has one output;
   GateEvaluation v1 requires one artifact/validation pair; state v3 lacks
   operational Need/PendingAction/HumanInput/ContextView/correction references.
   Add only the next individual versions and compatibility readers, rather than
   a global generation or lossy field mapping. This protects AG-20.
3. **MAJOR — context must compose through the existing resolver/projector.**
   The new runtime must turn derived Needs into existing `EvidenceRequirement`
   satisfaction/coverage checks and use a `ContextView` projection whose
   coverage is rechecked. A lifecycle-local resolver or a claim that retrieval
   succeeded while projection lost required evidence violates AG-01, AG-10,
   AG-11 and AG-17.
4. **MAJOR — reference-pack behavior must remain data.**
   Selection, outputs, validation/traceability and gates are all driven by a
   typed generic configuration catalog. The current Slice 0
   `StageResolutionRegistry` remains a compatibility harness, not the new
   production semantic path. This protects AG-03, AG-05, AG-06, AG-08 and
   AG-18.
5. **MINOR — aggregate diagnostics/provenance need durable references.**
   Composite GateEvaluation must retain child IDs/outcomes, and artifact/source/
   HumanInput records must retain structured provenance without embedding source
   payloads, ContextViews or transcripts in state. This protects AG-04 and
   AG-13.

#### Missing regression proof

The AC matrix must add negative proof for pre-admission non-creation,
reuse-before-resolution, projection loss, binding unavailability, rejected
multi-output shapes, malicious executor claims, correction count across Runs,
and replay event/effect immutability. It must also prove an alternate
configuration follows the same runtime path and scan core behavior for
reference-pack vocabulary.

#### Scope drift

None approved. Do not introduce provider-specific retrieval, real executors,
selective correction, Functional Design execution, lifecycle-specific registry
or development-tool integration.

#### Minimal next action

Implement a typed generic configuration catalog and an admission-first Slice 01
runtime path; evolve the individual canonical contracts only where the current
shape cannot represent the required semantics, then attach deterministic
Harness tests before updating `current-status.md`.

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

- final status: complete
- merged PR: pending
- residual risks: none within Slice 01; later lifecycle stages and selective
  correction remain explicitly out of scope.

### Architecture Guardian REVIEW (2026-08-18)

#### Verdict

`PASS`

#### Scope reviewed

The final diff covers admission-before-aggregate creation, versioned lifecycle
contracts, generic configuration resolution, governed context reuse/projection,
immutable envelope/audit, multi-artifact validation, composite gates,
correction/replay, and the reference-pack data.

#### Invariants checked

AG-01, AG-03 through AG-06, AG-08, AG-10, AG-11, AG-13, AG-17, AG-18 and
AG-20.

#### Findings

None. The review specifically verified that reused source knowledge now creates
and satisfies a ContextNeed while still reaching the projected ContextView;
the previous shortcut would have hidden that evidence and was corrected before
this review.

#### Missing regression proof

None for the approved Slice 01 boundary. The harness covers admission failure,
reuse, projection loss, human resume, binding availability, invalid output
shapes, typed traceability/relations, composite aggregation, correction across
runs, effect-free replay and alternate vocabulary.

#### Scope drift

None. No provider, model, organization-specific runtime branch, later-stage
execution, selective correction or development tooling integration was added.

#### Minimal next action

Ready for PR review with the issue evidence matrix and required validation
results.
