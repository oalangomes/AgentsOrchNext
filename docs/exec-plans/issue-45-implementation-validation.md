# Exec plan — Implementation validation, acceptance, scoped recovery and join

status: complete
issue: #45
owner: Codex

## Goal

Continue from the Slice 04A `implementation-result@1` proposal and decide from
governed, verifiable inputs whether one scoped implementation is approved,
needs bounded correction in the same StageInstance, is blocked, or produces a
validated scoped `context_gap`. Release exactly one `quality-assurance` READY
StageInstance only after the current applicable Implementation join is satisfied.

## Authority and required reading

- `docs/document-authority.md`
- ADRs 0008, 0009, 0011 and 0022
- `docs/lifecycle-definition.md`
- `docs/artifact-contract.md`
- `docs/canonical-demand-state.md`
- `docs/execution-context-envelope.md`
- `docs/gates-loops-engineering-harness.md`
- `docs/lifecycles/new-project-v1.md`
- `docs/lifecycles/new-project-v1-slice-04-implementation.md`
- `docs/reference-packs/new-project-v1/`
- `docs/exec-plans/issue-44-scoped-mutable-execution.md`

## Boundary

### Starts with

A current applicable `implementation/<unit>` StageInstance in `running`, its
accepted Execution/Envelope audit, a schema-valid `implementation-result@1`
Artifact in `proposed`, verified source/change facts and execution evidence from
Slice 04A.

### Ends with

- governed configured-validation results with distinct
  `PASS`/`FAIL`/`UNAVAILABLE`/`NOT_APPLICABLE` outcomes;
- explicit relevant-input compatibility decision;
- scoped `implementation-ready/<unit>` GateEvaluation;
- approved ImplementationResult plus completed StageOutcome only on Gate PASS;
- bounded same-Stage correction or blocked Stage without StageOutcome;
- validated first-class scoped context gap and bounded scope-preserving revisit;
- current-only Implementation join and idempotent QA READY release;
- deterministic, effect-free replay of every new fact.

## Non-goals / forbidden expansion

- no retrieval or Context Resolver semantic changes;
- no source/workspace mutation redesign from #44;
- no real coder or CI provider integration;
- no QA execution, Delivery, deployment or streaming join;
- no #84 operational-profile abstractions;
- no Graph/MCP/vector/hybrid work;
- no executor/vendor-specific lifecycle policy in the core.

## Frozen decisions

- Validation requirements come from the effective `developer-default` policy;
  no test capability is universal in core.
- Applicability precedes availability; availability considers every eligible
  binding before concrete selection.
- Executor prose and output claims are proposals, never validation evidence or
  governance authority.
- `validated != approved`; approval follows `implementation-ready/<unit>` PASS.
- `NEEDS_REVISION` and `BLOCKED` are Gate/operational conditions, never
  StageOutcomes.
- Initial execution is not a correction. The correction and backward-loop
  limits come from Stage/Transition configuration.
- Compatibility is based on relevant input identities/checksums/revisions, not
  global `state_version` alone.
- Join considers current applicable scoped StageInstances only.
- Persisted/public semantics evolve losslessly; prior readers remain supported.

## Affected contracts / files

- `src/agentsorch/lifecycle/definitions.py`
- `src/agentsorch/lifecycle/state.py`
- `src/agentsorch/lifecycle/canonical.py`
- `src/agentsorch/lifecycle/configured.py`
- `src/agentsorch/lifecycle/mutable_execution.py`
- `src/agentsorch/lifecycle/governance_recovery.py`
- `src/agentsorch/lifecycle/recovery.py`
- `docs/reference-packs/new-project-v1/`
- applicable schemas under `docs/schemas/`
- behavior-first tests for implementation validation/acceptance/recovery
- `docs/current-status.md`

## Architecture Guardian PRECHECK

Verdict: `PASS WITH CONCERNS`.

Relevant invariants: AG-03, AG-04, AG-05, AG-08, AG-13, AG-17, AG-18,
AG-20. The implementation must retain proposal/evidence/validation/gate/outcome/
transition boundaries, preserve source and artifact provenance, remain
executor-independent and add deterministic reducer coverage for every new
semantic event. Replay must perform zero executor, validator, provider, source
or audit effects.

## Risks and failure modes

- selecting a weak implementation binding before capability availability;
- treating `UNAVAILABLE` or `NOT_APPLICABLE` as PASS;
- accepting executor text or unverified refs as validation evidence;
- approving a proposed Artifact before all scoped composite children pass;
- routing `NEEDS_REVISION`, `BLOCKED` or an ungoverned gap as StageOutcome;
- counting initial execution as correction or hardcoding either retry bound;
- applying a result after same-unit IUC/source/policy/context divergence;
- making unrelated global state progress stale another unit;
- allowing a historical completed occurrence to satisfy the join;
- duplicating scoped revisits, transition usage, validation effects or QA release;
- adding persisted fields without a lossless versioned reader/replay path.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | validations derive from effective policy | `test_reference_implementation_policy_and_semantic_outcomes` | reference policy + Harness | passed |
| AC-02 | non-applicable records `NOT_APPLICABLE` with zero execution | `test_not_applicable_precedes_availability_and_executes_nothing` | runner call counts/state | passed |
| AC-03 | availability spans all eligible bindings before selection | `test_policy_validations_preserve_binding_availability_and_four_outcomes` | binding receipts | passed |
| AC-04 | four validation outcomes remain distinct | `test_validation_outcomes_roundtrip_without_normalization` | typed round-trip | passed |
| AC-05 | required unavailable blocks without StageOutcome/join | `test_required_unavailable_blocks_without_outcome_or_transition` | negative state assertions | passed |
| AC-06 | required-when-available absence remains limitation, but an available FAIL governs correction | `test_required_when_available_unavailable_is_visible_but_nonblocking`, `test_available_required_when_available_failure_requires_same_stage_correction` | limitation refs + FAIL/NEEDS_REVISION negative approval assertions | passed |
| AC-07 | validation evidence is governed, content-addressed and correlated to a persisted Execution | `test_policy_validations_preserve_binding_availability_and_four_outcomes`, `test_fabricated_validation_evidence_cannot_satisfy_ready_gate_or_join` | accepted-result checksum + execution/evidence refs + negative approval assertions | passed |
| AC-08 | approval occurs only after implementation-ready PASS | `test_policy_validations_preserve_binding_availability_and_four_outcomes` | gate/artifact/outcome state | passed |
| AC-09 | composite gate is unit-scoped with four auditable children | `test_reference_implementation_policy_and_semantic_outcomes`, `test_policy_validations_preserve_binding_availability_and_four_outcomes` | configured GateDefinition + child evaluation identities/scope | passed |
| AC-10 | allowed outcomes exclude revision/block | `test_reference_implementation_policy_and_semantic_outcomes` | reference stage/schema | passed |
| AC-11 | failure schedules same-Stage correction only | `test_failure_requests_bounded_same_stage_corrections` | Stage identity/events | passed |
| AC-12 | second failed correction blocks immediately and no third executes | `test_failure_requests_bounded_same_stage_corrections` | configured count, terminal reason and zero third call | passed |
| AC-13 | targeted governed ContextNeed resolves in the same StageInstance only after gap evidence preflight | `test_resolvable_targeted_gap_stays_in_same_implementation_stage`, `test_fabricated_gap_evidence_blocks_once_without_external_or_replay_effects`, `test_gap_preflight_preserves_causal_execution_across_unit_interleaving` | satisfied governed Need + zero provider call for fabricated evidence + explicit same-unit Execution causality | passed |
| AC-14 | genuinely unresolved gap is first-class and scoped; Slice 04B rejects multiple candidates deterministically | `test_governed_context_gap_revisits_only_origin_scope`, `test_executor_context_gap_string_cannot_authorize_transition`, `test_multiple_mutable_gap_candidates_are_rejected_as_a_policy_violation` | Gap/Gate/outcome ordering + cardinality policy violation | passed |
| AC-15 | scope-preserving transition is limited to two uses | `test_reference_implementation_policy_and_semantic_outcomes`, `test_transition_max_uses_is_lifecycle_scoped_across_runs` | config + transition counter | passed |
| AC-16 | recovered A occurrences supersede old A | `test_governed_context_gap_revisits_only_origin_scope` | design/implementation lineage | passed |
| AC-17 | unrelated B/C current work is preserved | `test_governed_context_gap_revisits_only_origin_scope` | sibling identity assertions | passed |
| AC-18 | compatibility is a persisted child of implementation-ready and records relevant inputs | `test_policy_validations_preserve_binding_availability_and_four_outcomes` | v7 compatibility record + composite child | passed |
| AC-19 | approved same-unit IUC supersession prevents silent approval/join | `test_same_unit_iuc_supersession_prevents_silent_approval_and_join` | stale decision + negative approval/outcome/transition/QA assertions | passed |
| AC-20 | unrelated state drift does not stale A | `test_unrelated_global_state_progress_does_not_stale_current_unit` | compatible decision | passed |
| AC-21 | source revision divergence prevents approval | `test_source_divergence_requires_revalidation_and_prevents_approval` | source compatibility | passed |
| AC-22 | policy violation and malicious authority claims are not ordinary correction/governance | `test_scope_escape_and_unauthorized_capability_are_policy_violations`, `test_malicious_executor_governance_claims_have_no_authority` | zero retry/correction and zero approval/outcome/join effects | passed |
| AC-23 | historical Implementation PASS cannot satisfy the QA join when current C is incomplete | `test_historical_implementation_pass_cannot_satisfy_current_qa_join` | current C remains required; no early QA | passed |
| AC-24 | all current PASS releases exactly one QA READY | `test_current_join_releases_exactly_one_qa_and_replay_has_no_effects`, `test_historical_implementation_pass_cannot_satisfy_current_qa_join` | QA Stage/event count after current cohort completion | passed |
| AC-25 | limitations retain original status/refs for QA | `test_required_when_available_unavailable_is_visible_but_nonblocking` | v7 validation state | passed |
| AC-26 | replay/recovery reconstructs new state with zero repeated validation effects | `test_current_join_releases_exactly_one_qa_and_replay_has_no_effects`, `test_recovery_reuses_governed_validation_execution_before_result_fact`, `test_recovery_finishes_persisted_acceptance_without_rerunning_validator`, `test_fabricated_gap_evidence_blocks_once_without_external_or_replay_effects`, `test_gap_rejection_recovery_blocks_without_duplicate_rejection` | canonical equality/checksum, one rejection across crash recovery, terminal Stage and zero repeated provider/validator/source effects | passed |

## Negative assertions

- no validation execution for `NOT_APPLICABLE` or unavailable capability;
- no approval, StageOutcome, Transition or join contribution without Gate PASS;
- no third correction Execution and no third backward Transition;
- no routing from free-form executor claims;
- no unaffected-unit restart and no historical join contribution;
- no duplicate QA StageInstance/event under repeated advance/recovery;
- replay invokes no executor, validation runner, provider or mutable source and
  appends/rewrites no event or audit record.

## Open questions

none

## Implementation notes

Prefer one explicit post-proposal validation/acceptance boundary that reuses the
existing configured Gate, Stage lineage, TransitionResolver, current-applicable
join, ExecutionAttempt and reducer infrastructure. Any new persisted semantic
record requires a native versioned contract rather than an untyped/lossy adapter.

Validation availability proves policy membership, declared capability,
`implementation-unit` scope eligibility, the binding's governed availability
probe result and runner presence. `CapabilityBinding@1` has no permission or
environment constraint fields, so this slice does not claim those dimensions;
adding them belongs to separately governed operational-profile work, not to an
invented #45 default.

Executed validations reuse `execution.recorded` and its accepted-result/audit
path. Evidence identities derive from the execution identity, ordinal and
canonical evidence content; the reducer admits an executed
`ConfiguredValidationResult` only when execution, binding, capability, result
checksum and evidence refs correlate.

`implementation-ready` is a configured `all` composite of
`implementation-result-valid`, `result-compatible`,
`configured-validations-satisfied` and `implementation-traceability-valid`.
Each child evaluation is persisted before the composite evaluation and carries
the same scoped StageInstance identity.

For a structured `context_gap` candidate that supplies an applicable targeted
ContextNeed, the runtime first performs the same governed semantic preparation
used by Gap persistence: configured type, scope, evidence and required
provenance correlation. Only a valid candidate may invoke the existing Context
Resolver on the same StageInstance. A satisfied Need continues local validation
without a Gap, StageOutcome or Transition; only an unresolved Need enters the
existing first-class governed Gap path. Slice 04B declares cardinality 1 for
`gap_candidates` and rejects larger collections as a policy violation.

Gap preparation receives the governing Execution identity explicitly; it never
infers causation from the last global `execution_refs` item. Its result preserves
the distinct internal states no gap, valid gap and rejected gap. Rejection emits
one `execution.output.rejected`, blocks the StageInstance terminally with
`invalid_gap_candidate`, and repeated advance/replay cannot repeat proposal,
provider, validator or mutable-source effects.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q tests/test_implementation_validation_acceptance.py
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

Run the current official GitHub Actions checks and the real Solr integration
only if the final changed paths bring repository knowledge/Solr/CI integration
into scope.

Final local evidence on the corrected HEAD:

- `git diff --check`: passed;
- `ruff check src tests`: passed;
- changed-production-file public-docstring Ruff check: passed;
- `mypy src/agentsorch`: passed;
- focused acceptance Harness: 42 passed;
- `pytest -q`: 1,435 passed, 2 skipped;
- branch coverage: 83.93%, above both the required 70% floor and the
  comparable `main` baseline;
- comparable successful `main` run `34293763533` at commit `52bbe44`:
  1,393 passed, 2 skipped and 83.92% coverage. The commits through synced
  `609674d` changed documentation only, so the code baseline is equivalent;
  the measured delta is +0.01 percentage points;
- `python -m build`: passed and produced both sdist and wheel;
- packaged defaults smoke check: passed;
- `python scripts/verify_repository_guidance.py`: passed;
- official fast-check selection: 88 passed;
- real Solr integration: not applicable because no repository-knowledge, Solr,
  integration-workflow or dependency path changed.

## Architecture Guardian AUDIT

Verdict: `PASS`.

Scope reviewed: configured validation execution/evidence, result compatibility,
composite readiness gating, gap preflight and targeted context resolution,
single-candidate policy, scoped recovery/current-occurrence join, canonical
state v7 and the new acceptance Harness.

Invariants checked: AG-03, AG-04, AG-05, AG-08, AG-10, AG-13, AG-17, AG-18,
AG-20.

Findings: none after correction. Gap preparation now receives and verifies the
explicit same-Stage Execution identity instead of deriving authority from the
last global Execution. Cross-unit interleaving proves that Gap causation and
rejection remain on A after B executes. Gap proposals prove configured type,
origin scope, governed evidence and required execution/scope provenance before
any Context Resolver/provider call. Fabricated evidence emits one idempotent
rejection, reaches terminal `invalid_gap_candidate` blocking, and has zero
provider, validation, Gap, outcome, transition, QA or replay effects, including
recovery from a crash between rejection and blocking. Cardinality,
`required_when_available` FAIL, current-only QA join and prior rejected-validation
recovery remain covered.

Missing regression proof: none for the issue boundary. Scope drift: none; in
particular, the slice does not invent permission/environment fields absent from
`CapabilityBinding@1`, does not add executor-specific policy, and does not alter
repository knowledge or Solr behavior.

Minimal next action: publish the remediation and wait for required GitHub Actions;
do not merge automatically.

## Completion record

- final status: complete
- merged PR: not performed; the user explicitly requested PR creation without merge
- residual risks: permission/environment availability cannot be claimed until a
  separately versioned binding/operational contract represents it
