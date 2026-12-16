# Exec plan — Product Gate executor freeze

- status: active
- issue: #302
- runtime dependency: #33 (PR #331)

## Goal and authority

Freeze the auditable Developer identity that the direct and governed
treatments will share. Use [ADR 0026](../adr/0026-opencode-governed-executor-adapter.md),
the canonical [ExecutionContextEnvelope](../execution-context-envelope.md) and
the existing `ProcessBackedLifecycleExecutor`. Store comparison controls in the
benchmark directory. Changes to repository retrieval, gate authority and the
core executor selection mechanism are outside this slice.

## Findings on `main@3eee822`

- PR #331 is present on main. Its OpenCode adapter reuses the canonical
  process executor, scoped mutable staging and normalized ExecutionResult.
- The executable on PATH was OpenCode 1.19.5. Doctor reported
  `uncertified_opencode_version` and `governed_execution_supported=false`.
- The official OpenCode 1.18.35 release archive matched the SHA-256 published
  by GitHub. The isolated Linux x64 executable reported 1.18.35 and doctor
  recognized `opencode-cli-1.18.35-governed-v1`. Binary SHA-256
  `77b2cfe4b97df6f15c3673b22100b9f79c711f25ecb9bf513bb82526b15d24fa`.
  The check used a disposable path and left the PATH installation in place.
- 53 focused tests passed for the OpenCode adapter, process execution, mutable
  staging and current preflight. Version and tests establish local adapter
  compatibility. Provider/model inference and project and user configuration
  isolation still need behavioral evidence with the exact binary.
- The reference pack declares `governed-coder` with `runtime-registry`
  availability. The current stage audit requires concrete evidence that this
  binding (and the other cognitive stage bindings) resolves to a
  process-backed executor on the intended host.

## Architecture Guardian precheck

- Scope covers the Benchmark 006 manifest, its read-only audit and the four
  cognitive stages through QA. The shipped catalog supplies binding selection
  and the canonical execution receipt supplies the operational audit boundary.
- AG-03, AG-04, AG-08, AG-13, AG-17, AG-19 and AG-20 apply. A CLI path on
  disk, an advertised compatibility profile and a configured binding are
  independent facts. Missing or mismatched evidence must block readiness.
- Minimum proof covers stale source revisions and binary hashes, strict
  control equality, deliberate permission differences, real binding
  selection and zero process/network effects during inspection.
- P0–P2 stop at offline audit. P3–P5 require real approved provider/model
  routing, host certification and protocol freeze.

## Acceptance evidence

| Criterion | Regression evidence in `tests/test_product_gate_preflight.py` | Status |
| --- | --- | --- |
| P0 manifest v1 and explicit DRAFT/FROZEN | `test_v1_schema_is_valid_and_draft_cannot_have_a_freeze_timestamp`, `test_draft_does_not_infer_a_model_or_declare_a_freeze`, `test_executor_freeze_rejects_missing_or_invalid_manifest` | Implemented |
| P1 resolve executor and distinguish available binary from compatibility | `test_executor_freeze_checks_control_equality_and_local_binary` checks missing executables, drift, explicit model/options and supported surfaces | Implemented |
| P1 distinguish configured seam, real process and stage readiness | `test_stage_readiness_distinguishes_generic_seam_from_observed_execution`, `test_reviewed_process_evidence_must_match_the_host_identity_and_policy`, `test_declarative_process_summary_requires_canonical_receipt_envelope_and_result` | Implemented |
| P1 zero subprocess/network effects and no Git mutation | `test_preflight_invokes_no_external_process_or_network_and_preserves_git_index`, `test_git_check_is_read_only_with_an_external_filter_configured` | Implemented |
| P2 equal observed direct/governed identity and explained permission differences | `test_executor_freeze_checks_control_equality_and_local_binary`, `test_only_documented_permission_differences_are_comparable`, `test_only_complete_observations_and_comparable_arms_can_open_the_gate` | Implemented |
| Versioned report, fail-closed exit code and class precedence | `test_current_product_gate_contract_fails_closed_on_production_blockers`, `test_report_rendering_preserves_fail_closed_status`, `test_json_cli_output_is_machine_readable_and_fail_closed` | Implemented |
| Real host and per-stage certification, safety and replay evidence | Approved explicit provider/model route, observed direct and governed smokes, negative cases and reviewed runtime audit | Pending P3–P4 |
| Final identity and experiment recorded on #12 | Freeze the evaluated identity alongside FetchCore and evaluator controls | Pending P5 |

## Publication and protocol

The [current issue #12 protocol](https://github.com/oalangomes/AgentsOrchNext/issues/12#issuecomment-6028183298)
supersedes the earlier A/B/C wording. This slice follows A/B with one frozen
FetchCore configuration. The original LocalSemantic and Solr static
diagnostics remain informational in report v3.

The local branch originally matched remote main at `3eee822`. The worktree
held three unstaged files and two untracked files. All 13 original preflight
cases ran successfully before editing. The diff and untracked files were
archived locally before adapting those tests to report v3. PR #335
(`def4f32`) supplies the already-reviewed baseline fixes for repository-wide
Ruff and Mypy. This PR is based on #335 so its own diff contains only #302
changes.

## Architecture Guardian review

**PASS for P0–P2.** Reviewed AG-03, AG-04, AG-08, AG-13, AG-17, AG-19 and
AG-20. The selected-executor policy and evidence schema stay in Benchmark
006. The audit uses the canonical catalog and audit files, validates each
receipt against its Envelope and result, and rejects a fake selection,
missing or modified artifacts, and unexplained treatment differences. The
tests cover both a complete synthetic evidence bundle and fail-closed cases
without running a provider. No unresolved architectural findings for this
slice. A real provider route and reviewed observations remain P3–P4.
