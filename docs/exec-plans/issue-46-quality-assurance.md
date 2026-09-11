# Exec plan — Governed quality assessment and selective gap routing

status: completed
issue: #46
owner: Codex

## Goal

Implement AC-01 through AC-20 of #46 and the complete Golden Harness.

## Authority and required reading

- `docs/document-authority.md`
- ADRs 0008, 0017, 0022, 0023 (0029 is proposed, not implementation authority)
- canonical lifecycle, artifact, demand state, envelope and gate contracts
- `docs/lifecycles/new-project-v1.md` and reference pack
- completed implementation validation handoff (#45)

## Boundary

Starts with the current implementation join; ends at delivery-readiness READY.
No Delivery execution, Product Gate #12, retrieval changes, new executor or merge.

## Frozen decisions

Reuse ConfiguredValidationResult and its accepted Execution/evidence ledger;
reuse Gap, composite Gates, approval, corrections, transition counters, current
StageInstance lineage and reducers. QAAssessment remains qa-assessment@1.
The illustrative preserve_scope QA example cannot express an unscoped-to-scoped
route; replace it explicitly with affected_scopes as required by #46 and ADR 0023.
TransitionDefinition v4 / LifecycleDefinition v5 represent the new strategy;
previous versions stay frozen/readable. State v7 already preserves all facts.

## Affected contracts / files

Lifecycle definitions, configured runtime, validation and recovery helpers;
reference stages/gates/transitions, versioned schemas; QA acceptance Harness.

## Architecture Guardian PRECHECK

Verdict: PASS WITH CONCERNS. AG-03/04/05/08/13/17/18/20 apply.
Existing generic governance must remain authoritative. Principal risks: unchecked
executor scope/evidence, historical join substitution, validation effects during
recovery, incomplete multi-target release and unconditional downstream restart.
Prove exact negative effects as well as success; no parallel QA state machine.

## Risks and failure modes

Empty/unknown scopes; partial multi-target crash; stale QA start; incomplete refs;
recommendation authority; absent validation mislabeled PASS; third correction or
backward transition; upstream changes preserving incompatible downstream work.

## Acceptance evidence

All named tests are in `tests/test_quality_assessment_acceptance.py`.
All rows passed in the final full suite and branch-coverage run. The test names
below identify exact scenarios; aggregate counts are supplementary evidence.

| AC | Behavior | Test(s) | Implementation / persisted evidence | Status |
|---|---|---|---|---|
| AC-01 | Current join before QA; historical QA never executes | `test_current_join_and_historical_qa_admission_have_zero_executor_calls` | configured.py: advance / applicability | passed |
| AC-02 | Configured input, validation and limitation refs survive bounded projection | `test_assessment_approval_requires_composite_and_releases_only_delivery` | assessment_evidence.py: input_evidence; ContextNeed/View/Envelope refs | passed |
| AC-03 | Assessment and validation Executions share the current QA StageInstance | `test_assessment_validations_preserve_states_limitations_and_same_stage_executions` | implementation_validation.py: run_configured_validations; execution ledger | passed |
| AC-04 | Real QAAssessment, proposal/approval distinction and nonauthoritative recommendation | `test_assessment_approval_requires_composite_and_releases_only_delivery`; `test_schema_correction_stays_in_same_qa_and_third_correction_never_executes` | qa-assessment@1; configured.py: gate-before-approval path | passed |
| AC-05 | PASS/FAIL/UNAVAILABLE/NOT_APPLICABLE and limitations remain distinct | `test_assessment_validations_preserve_states_limitations_and_same_stage_executions` | ConfiguredValidationResult; configured-validation.recorded | passed |
| AC-06 | Broken source/evidence refs and absent assessment coverage prevent PASS | `test_broken_required_traceability_prevents_qa_ready_even_with_pass_recommendation` | assessment_evidence.py: governed-input-traceability | passed |
| AC-07 | Governed Gap identity/origin/evidence/scopes; prose cannot route | `test_governed_affected_scopes_reopen_only_selected_units_and_rejoin_current_cohort`; `test_free_text_gap_cannot_create_governed_routing` | configured.py: Gap preparation; gap.recorded | passed |
| AC-08 | Separate completion and three outcome gates; revision/block are operational | `test_assessment_approval_requires_composite_and_releases_only_delivery`; `test_governed_affected_scopes_reopen_only_selected_units_and_rejoin_current_cohort`; `test_upstream_gap_uses_outcome_gate_and_unscoped_stage_preserving_units` | reference stages/stages.yaml and gates/gates.yaml | passed |
| AC-09 | Two same-Stage corrections; exhausted state blocked; no third execution | `test_schema_correction_stays_in_same_qa_and_third_correction_never_executes` | configured.py / recovery.py: configured correction disposition | passed |
| AC-10 | Single affected unit A reopens and supersedes A only | `test_governed_affected_scopes_reopen_only_selected_units_and_rejoin_current_cohort[scopes0-expected0]` | TransitionResolver.resolve_scopes; _release_target_stages | passed |
| AC-11 | Multi-unit A/B reopen; C remains current | `test_governed_affected_scopes_reopen_only_selected_units_and_rejoin_current_cohort[scopes1-expected1]` | stage.created lineage and causal release refs | passed |
| AC-12 | Empty/unknown rejected, duplicates sorted/deduplicated; generic resolver | `test_invalid_affected_scopes_never_route_or_approve`; `test_governed_affected_scopes_reopen_only_selected_units_and_rejoin_current_cohort[scopes2-expected2]`; `test_affected_scope_contract_is_generic_lossless_and_previous_versions_stay_readable` | TransitionDefinition v4 / LifecycleDefinition v5; Gap v1 | passed |
| AC-13 | Functional/architecture gaps retain causal units but route unscoped | `test_upstream_gap_uses_outcome_gate_and_unscoped_stage_preserving_units` | reference lifecycle scope strategies; recovery.py | passed |
| AC-14 | Each QA backward transition permits two uses across runs, blocks third | `test_each_backward_transition_counts_two_uses_across_runs_and_blocks_third` | transition.use.recorded; configured max_uses=2 | passed |
| AC-15 | Historical completed units cannot substitute current incomplete units | `test_governed_affected_scopes_reopen_only_selected_units_and_rejoin_current_cohort` | configured.py: _current_join_satisfied | passed |
| AC-16 | Rejoin creates a new current QA; prior QA and assessment revisions persist | `test_governed_affected_scopes_reopen_only_selected_units_and_rejoin_current_cohort` | StageInstance lineage; Artifact revision/approval history | passed |
| AC-17 | Equivalent unit survives upstream revision; changed shared behavior invalidates consumers | `test_upstream_revision_preserves_equivalent_unit_and_replaces_changed_unit`; `test_upstream_changed_behavior_invalidates_units_that_consumed_it` | unit_input_compatibility.py; current fan-out release | passed |
| AC-18 | Auditable ALL of assessment, validations, traceability/coverage and blockers | `test_assessment_approval_requires_composite_and_releases_only_delivery`; `test_assessment_validations_preserve_states_limitations_and_same_stage_executions`; `test_broken_required_traceability_prevents_qa_ready_even_with_pass_recommendation` | reference qa-ready children; assessment_evidence.py | passed |
| AC-19 | Delivery READY only after gate, approval, outcome and transition | `test_assessment_approval_requires_composite_and_releases_only_delivery`; `test_governed_affected_scopes_reopen_only_selected_units_and_rejoin_current_cohort` | configured.py / recovery.py; no Delivery execution enabled | passed |
| AC-20 | Replay preserves state/history with zero effects; recovery reuses accepted evidence | `test_replay_reconstructs_assessment_and_history_with_zero_effects`; `test_assessment_recovery_finishes_governance_without_repeating_execution`; `test_partial_multi_unit_release_recovers_missing_scope_without_duplicates`; `test_recovery_uses_accepted_validation_evidence_when_runner_is_now_unavailable` | existing reducer/state v7; recovery.py / governance_recovery.py | passed |

## Negative assertions

Zero executor before current join / for historical QA / third correction;
no approval/outcome/transition on incomplete gates; no unaffected restart;
no replay executor/provider/validator/source/audit mutation.

## Open questions

None. The bounded compatibility comparison preserves equivalent units using
existing unit-set/source/artifact history. Contracts do not identify per-unit
subsets of every shared behavior, so a shared behavior change invalidates its
consumers conservatively; no dependency granularity is invented.

## Validation

Focused Harness; git diff --check; ruff check src tests; mypy src/agentsorch;
pytest -q; pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q;
python -m build; python scripts/verify_repository_guidance.py.

## Completion record

Implementation and validation complete. AC-01 through AC-20 passed; all 37
Golden Harness scenarios passed. Architecture Guardian final verdict: PASS.
No unresolved in-scope finding. Delivery ends at READY. No Product Gate #12,
Delivery execution, push, PR or merge was performed.


## Implementation notes

- Reuse one configured validation execution/result implementation for both
  mutable proposals and readonly assessments. An accepted validation survives
  runner loss during recovery; only the observed binding is reconstructed as
  available, with other bindings explicitly not re-evaluated.
- Missing outcome-gap evidence does not count as a local Artifact correction.
  Correction decisions use completion gates, and the exhausted correction is
  blocked immediately in both live governance and recovery.
- A current unscoped consumer receives all current approved scoped inputs.
  The configured governed-inputs need includes validation/limitation refs under
  the existing projection budget; no retrieval engine is introduced.
- A relevant-input comparison permits completed C to retain its historical
  unit-set membership and current applicability when A changes. Source,
  upstream payload/relations, unit fields and discovery risks must agree;
  missing provenance cannot establish equivalence. Intervening governed Gaps are
  relevant inputs too: identical upstream payloads still reopen affected A,
  while equivalent C remains current. Empty unit sets never satisfy an all-join.
- Gap resolution remains the existing explicit governed operation. Successful
  reimplementation does not silently erase an open finding. The Harness records
  resolution with an approved corrective artifact before reassessing for Delivery.
- Branch created from freshly fetched `origin/main` = `b97a521`. Main advanced
  independently into retrieval work during implementation; that parallel front
  was not incorporated or modified by this delivery.

## Additional recovery and compatibility proof

The Golden scenarios also inject crashes after assessment Execution, configured
validation, GateEvaluation, Artifact approval, StageOutcome, Transition and the
first member of a multi-unit release. They check no repeated assessment, no
repeated runner, no duplicate scoped occurrence and deterministic replay.
Standalone TransitionDefinition v1/v2/v3 readers remain unchanged; v4 carries
new strategy semantics losslessly. CanonicalDemandState v7 is reused.

## Compatibility boundaries

Earlier schema readers and previously supported explicit migrations remain
covered. Migration fixtures pin their prior v4 target rather than silently
asking an old migration path to adopt the new QA routing policy. No automatic
migration of pinned definitions to LifecycleDefinition v5 is introduced.

## Architecture Guardian REVIEW / AUDIT

Scope: governed QA input projection, shared configured validations, composite
Gates, Gap routing, selective downstream applicability and deterministic recovery.
Invariants checked: AG-03, AG-04, AG-05, AG-08, AG-11, AG-13, AG-17, AG-18, AG-20.

The diff keeps executor claims outside authority. `qa-assessment@1` is unchanged;
its schema gate, validation facts, traceability and open blockers are separate
children of `qa-ready`. Approval precedes the completed StageOutcome and the
configured transition. The event-order assertions prove that sequence.

The following findings were corrected during implementation:

- A generic pre-execution join return masked the existing mutable
  `MutablePolicyViolation` diagnostic. The readonly join guard now leaves mutable
  admission to its existing mechanism. The fabricated-ready Implementation test
  and premature/historical QA test both pass with zero forbidden effects.

- Accepted validator execution could lose its result when the runner vanished
  before `configured-validation.recorded`. `run_configured_validations` now
  reuses its receipt/checksum and records only observed availability. The runner
  loss recovery test proves one execution, preserved evidence and no retry.
- Equivalent upstream payloads alone could preserve the affected unit and leave
  no new completion to trigger rejoin. `equivalent_unit_inputs` also checks
  intervening governed Gap facts. Both upstream loop tests include unchanged
  payloads: A is re-evaluated, C remains current, a new QA supersedes the prior one.
- A final failed local correction was only blocked on the next advance. Live
  governance and recovery now record the exhausted correction immediately.
  Completion gates, not unrelated outcome gates, determine correction state.

Final verdict: **PASS**. No unresolved architecture finding or scope drift
identified in the reviewed diff. No runtime import of development skills, new provider/retrieval mechanism,
Delivery execution or Product Gate was introduced. The final full suite and branch-coverage run both passed; the coverage comparison
against the exact starting base is non-regressing.

## Changed files

- `docs/current-status.md`
- `docs/exec-plans/issue-46-quality-assurance.md`
- `docs/lifecycle-definition.md`
- `docs/lifecycles/new-project-v1.md`
- `docs/reference-packs/new-project-v1/gates/gates.yaml`
- `docs/reference-packs/new-project-v1/lifecycle.yaml`
- `docs/reference-packs/new-project-v1/roles/roles.yaml`
- `docs/reference-packs/new-project-v1/stages/stages.yaml`
- `docs/schemas/v4/README.md`
- `docs/schemas/v4/transition-definition.schema.json`
- `docs/schemas/v5/README.md`
- `docs/schemas/v5/lifecycle-definition.schema.json`
- `src/agentsorch/lifecycle/assessment_evidence.py`
- `src/agentsorch/lifecycle/canonical.py`
- `src/agentsorch/lifecycle/configured.py`
- `src/agentsorch/lifecycle/definitions.py`
- `src/agentsorch/lifecycle/governance_recovery.py`
- `src/agentsorch/lifecycle/implementation_validation.py`
- `src/agentsorch/lifecycle/recovery.py`
- `src/agentsorch/lifecycle/unit_input_compatibility.py`
- `tests/test_lifecycle_slice02.py`
- `tests/test_lifecycle_slice02_event_safety.py`
- `tests/test_lifecycle_slice02_review_regressions.py`
- `tests/test_quality_assessment_acceptance.py`

## Final validation results

- Full branch coverage: `pytest --cov=agentsorch --cov-branch
  --cov-report=term-missing -q -n 6 --dist=worksteal -x` — 1472 passed,
  2 existing skips, 1997.53 s. 25295 statements, 3153 missed, 9014 branches,
  1913 partial; **84.0916%**, up from **83.9228%** on the fresh base
  (**+0.1688 percentage points**). No coverage regression.
  Log: `/tmp/qa-coverage-final-parallel.log`.

- Full suite: `pytest -q -n 2 --dist=worksteal -x` — 1472 passed, 2 existing
  opt-in Solr skips, 1527.17 s. All 37 Golden Harness scenarios are included.
  Log: `/tmp/qa-full-final-parallel.log`.
- Focused mutable admission / premature and historical QA: 2 passed, 27.32 s.
  Log: `/tmp/qa-join-fixed.log`.
- Focused migration / scope / upstream preservation regressions: 10 passed,
  231.18 s. Log: `/tmp/qa-regression-fixes.log`.
- Focused event order / schema configuration: 2 passed, 25.25 s;
  focused scoped routing and re-assessment: 3 passed, 118.11 s.
  Logs: `/tmp/qa-order-proof.log`, `/tmp/qa-scoped-proof.log`.
- Ruff, touched production docstrings, mypy (98 files), build, guidance and
  whitespace validation passed. Build log: `/tmp/qa-build-final.log`.
- Fresh base coverage at `b97a521`: 1435 passed, 2 existing skips, 2532.64 s;
  25033 statements, 3152 missed, 8866 branches, 1904 partial, 83.9228%.
  Log: `/tmp/qa-base-coverage.log`.

Full and coverage runs use isolated temporary directories. `pytest-xdist 3.8.0`
and `execnet 2.1.2` were installed only in the local virtualenv; pytest remained
9.1.1 and no dependency file was changed. Parallel scheduling changes no test
selection. No new skip or xfail was introduced. Solr integration is opt-in and
no changed path requires the real Solr validation lane.
