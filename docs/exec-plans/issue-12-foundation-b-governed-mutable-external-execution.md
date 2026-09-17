# Exec plan — Foundation B governed mutable external execution

status: active
issue: #12
pr: not requested
owner: human/coder

## Goal

Replace the exact-`DeterministicMutableFake` restriction with an
executor-neutral mutable path that runs an external process only inside a
runtime-created disposable staging workspace, derives the effective change set
from observed staging state, verifies currentness and scope, promotes through a
recoverable fence, and stops at an `implementation-result@1` proposal.

## Authority and required reading

- `docs/document-authority.md`
- ADR 0016 — immutable `ExecutionContextEnvelope`
- ADR 0018 — organization-owned `ExecutionPolicy` and binding selection
- ADR 0022 — governed Implementation and validation policy
- ADR 0031 — durable persistence, concurrency and replay boundaries
- ADR 0032 — independently reconcilable execution preparation/completion
- `docs/execution-context-envelope.md`, especially mutable Envelope v5
- `docs/lifecycles/new-project-v1-slice-04-implementation.md`
- `docs/exec-plans/issue-12-process-backed-lifecycle-executor.md`
- `docs/exec-plans/issue-12-product-gate-readiness.md`

## Boundary

### Starts with

A current scoped `implementation/<unit>` StageInstance, an approved and current
`ImplementationUnitContext`, a recorded `ContextView`, a verified mutable source
and base revision, resolved read/write scope, and an organization-selected
binding whose capabilities cover the mutable policy.

### Ends with

A runtime-observed and durably addressable staging change set promoted exactly
once to the canonical workspace under source and Demand currentness fences, a
normalized `ExecutionResult`, and a schema-valid `ImplementationResult` whose
status remains `PROPOSED`. No validation, approval, GateEvaluation,
StageOutcome, Transition or downstream stage release belongs to this boundary.

## Exact implementation boundary

```text
verified canonical source/base + resolved policy scope + approved IUC + ContextView
  -> runtime-owned disposable read-scope-projected staging workspace
  -> staging-bound generic LifecycleExecutor
  -> external process
  -> runtime-observed staging manifest/change snapshot
  -> reject escape/delete/rename/out-of-scope/stale/malformed/failed execution
  -> durable promotion journal + source lock + Demand currentness guard
  -> idempotent canonical apply
  -> execution.recorded + ImplementationResult PROPOSED
```

The canonical workspace is never the external process working directory. The
executor-reported file list, change reference, source/base coordinates and
provenance are untrusted claims; runtime observations replace them.

## Frozen decisions

- Envelope v5 already losslessly represents scope/source/workspace/base/isolation;
  staging is an adapter-owned workspace, not a new canonical primitive.
- `LifecycleExecutor.execute(Envelope) -> ExecutionResult` remains the lifecycle
  seam. A small optional staging-binding protocol lets a process executor receive
  the runtime-selected physical working directory without adding a provider or
  stage branch.
- Effective mutable permissions are derived from Envelope policy facts. A
  process adapter must explicitly prove the write grant and every denial.
- The existing deterministic fake remains a compatibility path. Its capability-
  mediated behavior is not treated as proof of external process isolation.
- Deletes and renames are denied because the current mutable policy has no
  explicit authorization for either operation. Add/modify is the only accepted
  Foundation B change shape.
- Promotion uses content-addressed staged files plus a durable journal. Each file
  replacement is atomic; a prepared/applied journal makes retry or recovery
  deterministic and idempotent.
- The source lock serializes conflicting canonical targets. Demand currentness,
  handoff, context and stage checks are repeated at result application.
- Process failure facts are auditable operational evidence only. They never
  become Artifact, Gate or lifecycle authority.

## Affected contracts / files

- `src/agentsorch/execution/adapters.py` — mutable permission resolution and
  process option enforcement.
- `src/agentsorch/execution/lifecycle_process.py` — staging-bound execution of the
  same provider-neutral process executor.
- `src/agentsorch/execution/mutable.py` — disposable staging, observed change set,
  verification and recoverable/idempotent promotion journal.
- `src/agentsorch/lifecycle/mutable_execution.py` — generic external mutable
  orchestration while retaining fake compatibility.
- `src/agentsorch/lifecycle/configured.py` — remove exact-fake admission.
- `src/agentsorch/lifecycle/state.py` / execution-attempt boundary only if needed
  to keep promotion and result acceptance within one currentness fence.
- reference binding/current-status documentation only for behavior actually
  proven by tests.
- focused mutable/process/replay/concurrency tests.

No Envelope, ImplementationResult, Artifact, Gate or lifecycle schema change is
planned. If implementation reveals that recovery cannot be represented
losslessly with existing operational records, stop and record that contract gap
instead of inventing canonical fields.

## Architecture Guardian PRECHECK

### Verdict

PASS WITH CONCERNS for implementation. The slice fits existing canonical
contracts, provided promotion recovery remains an operational source-adapter
fact and result application rechecks the current handoff/context/stage.

### Invariants checked

- AG-01 Demand remains the aggregate mutation boundary.
- AG-03 StageDefinition, RoleProfile, binding and Executor remain distinct.
- AG-04 ContextNeed, ContextView and Envelope remain distinct.
- AG-05 ExecutionResult remains operational; ImplementationResult is only a
  proposal; GateEvaluation/StageOutcome/Transition stay downstream.
- AG-08 no executor/model/provider-specific lifecycle branch.
- AG-12 no direct canonical source mutation by the executor.
- AG-13 replay performs no process, provider or filesystem mutation.
- AG-14 currentness checks fence the effect they authorize.
- AG-17 source/workspace/base/scope/provenance remain explicit and verifiable.
- AG-18 executor claims cannot become governance authority.
- AG-20 any persisted/public semantic evolution must be explicit and lossless.

### Primary concerns

- TOCTOU between observed staging state, canonical base verification and apply.
- a multi-file apply interrupted after only some files were replaced;
- accepting an executor-reported change list instead of the observed manifest;
- treating lexical path checks as sufficient against symlink/hardlink escapes;
- retrying an external process after it may already have produced/promoted work;
- allowing unrelated state changes while failing to reject a superseded IUC,
  changed ContextView/policy, non-running stage or changed canonical source;
- accidentally changing the proposal-only boundary inherited from #44/#45.

### Minimum regression proof

The acceptance table and negative assertions below are required before REVIEW.

## Failure matrix

| Failure | Detection/fence | Required canonical effect |
|---|---|---|
| read outside resolved read scope | scope-projected staging materialization from the verified base | sentinel is absent from process workspace; no prompt-only reliance |
| path traversal, symlink, hardlink or special file | staging manifest plus descriptor/no-follow source adapter checks | no promotion, no proposal |
| write outside resolved write scope | runtime-observed touched paths | no promotion, policy violation |
| delete or rename | before/after observed manifest; deletes denied | no promotion, policy violation |
| stale requested base | canonical manifest before staging | no process call, no promotion |
| canonical source changes during process | source lock and base recheck immediately before apply | no promotion |
| IUC/context/policy/stage changes | Demand currentness guard around result application | no promotion/proposal |
| nonzero, timeout or cancellation | normalized process terminal facts | staging discarded, canonical unchanged |
| malformed structured output | strict process result normalization | staging discarded, canonical unchanged |
| executor lies about changed files/provenance | discard claims; rebuild from observed change facts | only observed in-scope change is eligible |
| interrupted promotion | durable prepared journal and idempotent atomic file replacements | deterministic roll-forward/recovery, never double-apply |
| duplicate/concurrent completion | attempt lease + source lock + Demand guard + promotion identity | exactly one canonical apply/proposal |
| replay | event/state reconstruction only | zero process and filesystem effects |

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | external process edits staging and an in-scope observed change becomes a proposal | `test_external_process_staging_change_becomes_proposal` | `tests/test_governed_external_mutable_execution.py`; runtime change snapshot | focused PASS |
| AC-02 | canonical target is unchanged while the process is running and before promotion | `test_external_process_staging_change_becomes_proposal` | adapter observation of canonical target before return | focused PASS |
| AC-03 | read scope is mechanically projected; out-of-scope/path/symlink escape and delete/rename fail without canonical mutation | `test_external_process_cannot_observe_file_outside_read_scope`; `test_observed_unsafe_staging_change_is_rejected_without_promotion`; `test_promotion_intermediate_directory_symlink_race_cannot_escape` | scoped staging + descriptor-relative promotion | focused PASS |
| AC-04 | stale base and stale canonical/Demand state reject apply | `test_stale_requested_base_rejects_before_process_invocation`; `test_stale_canonical_state_rejects_result_application`; `test_stale_handoff_rejects_external_result_before_promotion` | source + Demand guards | focused PASS |
| AC-05 | nonzero/timeout/cancel/malformed output and incomplete adapter denials leave canonical unchanged | `test_unsuccessful_external_process_leaves_canonical_workspace_unchanged`; `test_adapter_missing_one_mutable_denial_fails_before_process` | process normalization + staging disposal | focused PASS |
| AC-06 | observed diff overrides executor self-report | `test_runtime_observed_change_set_overrides_executor_claims` | accepted result normalization/provenance | focused PASS |
| AC-07 | replay makes no process/provider/source/audit mutation | `test_replay_after_external_promotion_has_no_process_or_filesystem_effect` | DemandRepository replay | focused PASS |
| AC-08 | promotion retry/recovery is idempotent across partial/completed promotion and missing `execution.recorded` | `test_interrupted_promotion_recovers_idempotently`; `test_crash_during_promotion_recovers_staged_result_without_rerun`; `test_crash_after_promotion_before_execution_event_recovers_without_rerun` | preparation + accepted result + promotion journal | focused PASS |
| AC-09 | concurrent attempt cannot double-execute/apply | `test_concurrent_attempt_is_fenced_before_second_process_or_apply`; `test_repeated_external_attempt_cannot_double_apply` | attempt/source/Demand fences | focused PASS |
| AC-10 | provenance binds source/base/staging/change/execution refs while full manifests stay operational | `test_external_process_staging_change_becomes_proposal`; `test_external_process_cannot_observe_file_outside_read_scope` | bounded evidence plus authenticated snapshot v2 | focused PASS |
| AC-11 | deterministic fake compatibility remains | `tests/test_scoped_mutable_execution.py` | existing fake path | focused PASS |
| AC-12 | no Codex-specific class or lifecycle branch is introduced; A2 remains blocked | source review; `test_stage_readiness_distinguishes_generic_seam_from_real_process_and_codex` | generic process fixture + Product Gate preflight | focused PASS |
| AC-13 | execution stops at ImplementationResult PROPOSED | `_assert_stop` assertions used by external mutable tests | no approval/GateEvaluation/StageOutcome/Transition/QA release | focused PASS |

## Negative assertions

- external executor never receives the canonical workspace path as cwd;
- no canonical file mutation occurs before verified promotion;
- failed or rejected execution produces no Artifact proposal, approval,
  GateEvaluation, StageOutcome or Transition;
- no executor-reported path/source/base/provenance field is authoritative;
- no duplicate source apply, execution event or Artifact proposal;
- replay and proposal recovery never invoke the process, provider or source
  mutation boundary;
- no Codex, benchmark, Product Gate, retrieval, Delivery or organization-specific
  behavior enters core runtime;
- current tests/preflight are not weakened, skipped or rewritten around failures.

## Open questions

none

## Implementation notes

Use a deterministic local Python process adapter as acceptance evidence. It must
exercise the same `ProcessBackedLifecycleExecutor` path without requiring Codex.
Focused tests run first; full regression and repository-required validation run
after Architecture Guardian REVIEW findings are addressed.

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

## Architecture Guardian REVIEW

### Verdict

`PASS`

### Scope reviewed

Generic external mutable staging, scope projection, runtime-observed change
snapshots, descriptor-relative promotion, operational preparation/recovery,
proposal normalization, replay/concurrency tests, and read-only Product Gate
preflight semantics.

### Invariants checked

AG-03, AG-04, AG-05, AG-08, AG-13, AG-14, AG-17, AG-18, AG-19 and AG-20.

### Findings

No remaining finding. The checkpoint blockers were corrected as follows:

- `read_scope` is enforced by materializing only a verified scope projection;
- canonical apply traverses pinned no-follow directory descriptors and performs
  a descriptor-relative atomic replacement;
- the recovery chain is explicit and versioned: preparation before dispatch,
  durable `ExecutionAttempt.accepted_result`, authenticated change snapshot and
  promotion journal, then exactly one fenced `execution.recorded` append;
- complete manifests remain operational snapshot data and are absent from
  `ExecutionResult.evidence` and Artifact provenance.

### Missing regression proof

None within Foundation B after the focused 119-test matrix. Full repository and
coverage validation remain completion checks, not missing architecture proof.

### Scope drift

None found. There is no Codex-specific runtime branch, container certification,
retrieval change, Delivery behavior, gate authority change or lifecycle semantic
expansion. Product Gate remains read-only and A2 remains
`BLOCKED_BY_EXECUTOR_CAPABILITY`.

### Minimal next action

Run the required full regression, coverage, lint, type, build and guidance
commands; record their evidence before marking this plan complete.

## Completion record

- final status: pending full validation and Architecture Guardian REVIEW
- merged PR: not requested
- residual risks: pending REVIEW/AUDIT
