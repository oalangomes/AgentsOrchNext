# Exec plan — Implementation validation, acceptance, scoped recovery and join

status: active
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
| AC-01 | validations derive from effective policy | `test_validation_plan_comes_from_effective_policy` | implementation validation Harness | pending |
| AC-02 | non-applicable records `NOT_APPLICABLE` with zero execution | `test_not_applicable_validation_is_not_executed_or_rewritten_as_pass` | Harness call counts/state | pending |
| AC-03 | availability spans all eligible bindings before selection | `test_weak_binding_cannot_mask_available_validation_capability` | Harness binding receipt | pending |
| AC-04 | four validation outcomes remain distinct | `test_validation_outcomes_roundtrip_without_normalization` | state/schema round-trip | pending |
| AC-05 | required unavailable blocks without StageOutcome/join | `test_required_unavailable_blocks_without_stage_outcome_or_join` | negative state assertions | pending |
| AC-06 | required-when-available absence remains limitation | `test_required_when_available_unavailable_is_visible_and_nonblocking` | validation/limitation refs | pending |
| AC-07 | executor text is not verifiable validation evidence | `test_executor_test_claim_cannot_satisfy_configured_validation` | negative approval assertions | pending |
| AC-08 | approval occurs only after implementation-ready PASS | `test_implementation_ready_pass_approves_result_then_completes_stage` | events/state | pending |
| AC-09 | composite gate is unit-scoped and traceable | `test_implementation_ready_evidence_cannot_cross_unit_scope` | Gate child refs | pending |
| AC-10 | allowed outcomes exclude revision/block | `test_reference_implementation_stage_declares_only_semantic_outcomes` | reference pack/schema | pending |
| AC-11 | failure schedules same-Stage correction only | `test_validation_failure_requests_same_stage_correction_without_transition` | Stage identity/events | pending |
| AC-12 | two configured corrections, no third | `test_correction_limit_blocks_before_third_correction_execution` | call/event counts | pending |
| AC-13 | context gap is first-class and scoped | `test_governed_context_gap_preserves_origin_and_unit_scope` | Gap state | pending |
| AC-14 | context outcome requires context-gap-valid PASS | `test_context_gap_requires_passing_outcome_gate` | Gate/StageOutcome ordering | pending |
| AC-15 | scope-preserving transition is limited to two uses | `test_context_gap_transition_blocks_on_third_configured_use` | transition counters | pending |
| AC-16 | recovered A occurrences supersede old A | `test_scoped_recovery_creates_current_design_and_implementation_occurrences` | lineage assertions | pending |
| AC-17 | unrelated B/C current work is preserved | `test_scoped_recovery_does_not_restart_unaffected_units` | currentness assertions | pending |
| AC-18 | compatibility decision records relevant inputs | `test_compatibility_decision_preserves_relevant_input_fingerprint` | compatibility record | pending |
| AC-19 | same-unit IUC supersession prevents silent approval | `test_superseded_same_unit_handoff_is_not_silently_approved` | stale/revalidation state | pending |
| AC-20 | unrelated state drift does not stale A | `test_unrelated_unit_state_progress_keeps_result_compatible` | compatibility record | pending |
| AC-21 | source revision divergence prevents approval | `test_source_revision_divergence_prevents_silent_approval` | source compatibility | pending |
| AC-22 | policy violation is not ordinary correction | `test_policy_violation_never_schedules_normal_correction` | negative correction assertions | pending |
| AC-23 | join ignores historical completed occurrences | `test_historical_completed_occurrence_cannot_satisfy_current_join` | join state | pending |
| AC-24 | all current PASS releases exactly one QA READY | `test_current_join_releases_one_quality_assurance_stage_idempotently` | Stage/event count | pending |
| AC-25 | limitations retain original status/refs for QA | `test_validation_limitations_remain_available_to_quality_assurance` | state/context handoff | pending |
| AC-26 | replay reconstructs all new state with zero effects | `test_implementation_acceptance_replay_is_deterministic_and_effect_free` | checksum/call/audit counts | pending |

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

## Completion record

- final status: pending
- merged PR: pending
- residual risks: pending
