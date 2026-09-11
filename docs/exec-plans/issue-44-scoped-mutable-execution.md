# Exec plan — Scoped mutable execution

status: active
issue: #44
owner: Codex

## Goal and boundary

Start at a current applicable scoped READY StageInstance with current approved
ImplementationUnitContext and governed ContextView. Execute a deterministic
mutable fake against real source, persist operational evidence and propose
`implementation-result@1`, then STOP. No completion Gate, approval, StageOutcome,
implementation join or QA release.

## Authority and required reading

- Issue #44 and `docs/document-authority.md`.
- ADRs 0009, 0013–0018, 0021, 0022, 0028.
- `execution-context-envelope.md`, `artifact-contract.md`, `context-need.md`,
  `canonical-demand-state.md`, `lifecycle-definition.md` and `new-project-v1`.
- Slice 03 implementation/durability handoffs; Slice 04 guidance only within 04A.
- Root/runtime/tests/docs AGENTS and Architecture Guardian invariants.

## Focused PRECHECK against main

Base: `610f1485f34a200f55e9f1abca396668243c8237` (fetched origin/main).
Separate worktree preserves unrelated user modifications on local main.

| Existing facility | Lossless reuse / minimum gap |
|---|---|
| Envelope v4 | Governed inputs, RoleProfile, ContextView, constraints, permissions and grants already exist. Explicit source/workspace/base/read/write/isolation and scope need v5. |
| Semantic checksum | Existing creation excludes direct Run/Execution IDs but hashes arbitrary provenance, including attempt IDs. v5 must define a semantic projection and preserve historical checksums. |
| StageInstance v2 / CDS v6 | Reuse lineage heads, current unit-set causation, approved current upstream artifacts and join release. |
| ImplementationUnit | Existing scope, optional repository locator, discovery/set refs and checksum suffice. No new entity. |
| IUC@1 | Existing unit_ref, change_targets, constraints and validation_refs suffice. |
| Artifact / implementation-result@1 | Existing immutable revision, provenance/relations and nonempty change_refs suffice. No payload evolution. |
| Execution / ExecutionResult / Receipt | Reuse existing allocation, pre-invocation envelope audit, operational outputs/evidence, result audit and accepted-result event. Code stays external. |
| ExecutionPolicy v2 | Binding selection/grants/attempt policy reusable. A v3 mutable execution declaration supplies the handoff contract and explicit isolated-parallel permission. |
| Concurrency | Demand CAS/locking and execution-attempt leases protect governance/attempts, not shared source across Demands. Add adapter-verified filesystem resource locking, without a universal workspace primitive. |
| Provenance/change refs | Artifact provenance and ExecutionResult evidence support source identity/base/touched/checksum/change refs. Addressable source-owned snapshots provide harness verification. |
| Replay/recovery | Pure reducer replay already has no external effects. Recovery must retain the recorded proposal-only boundary instead of evaluating completion gates. |

## Frozen decisions / non-goals

- No universal ExecutionWorkspace, RepositoryOperationalProfile or WorkspaceAuthority.
- No changes to ContextNeed satisfaction (#98), Context Resolution, Projection v3,
  retrieval backends or Benchmark 006.
- No real mutable coder integration, validation acceptance, correction or context-gap
  routing from #45. The reference fake performs actual filesystem mutations.
- Resource conflicts use verified OS identity; arbitrary aliases cannot prove isolation.
- Runtime owns effective permissions, mutation observations and artifact provenance.
  Executor declarations never widen grants, scope or rewrite the pre-execution base.
- Source content/patches stay in the source adapter's store, outside Demand records.

## PRECHECK verdict

PASS WITH CONCERNS. Invariants AG-01/03/04/05/08/13/14/17/18/19/20 apply.
Primary risks: currentness TOCTOU, aliased resources, source revision changes while
waiting, scope escapes, leaked secrets, correlation-dependent checksums, recovery
crossing the proposal boundary and global CAS preventing independent parallel units.
Each requires negative as well as positive regression proof.

## Acceptance evidence

Executed evidence is in `tests/test_scoped_mutable_execution.py`; the focused
Harness completed with 38 passing tests and no skip/xfail.

| AC | Implementation | Behavioral tests | Evidence |
|---|---|---|---|
| AC-01 | current-stage/join guards in `handoff_inputs()` and `execute_mutable_proposal()` | `test_before_join_has_zero_coder_calls_and_source_writes`; `test_superseded_stage_cannot_execute_even_when_historical_status_is_ready`; `test_fabricated_ready_stage_still_requires_the_current_upstream_join` | zero coder calls, writes and proposals for inapplicable occurrences |
| AC-02 | approved handoff selection and scoped `ContextView` composition | `test_current_handoff_mutates_real_source_and_proposes_addressable_result`; `test_wrong_unit_or_unapproved_current_handoff_prevents_coder_and_source_effects` | current IUC is primary input; sufficient handoff leaves provider call count unchanged |
| AC-03 | governed targeted-need continuation in the same StageInstance | `test_required_targeted_need_blocks_mutation_then_resolves_in_same_stage` | unresolved need has zero mutation; resolved need produces a new Envelope for the same stage |
| AC-04 | `ExecutionPolicy`/binding selection outside semantic Envelope inputs | `test_unrelated_binding_and_run_change_does_not_change_semantic_work`; `test_mutable_envelope_roundtrip_and_semantic_checksum_boundaries` | executor/binding/run metadata does not become Envelope authority |
| AC-05 | canonical Envelope v5 mutable coordinates and compatibility reader | `test_mutable_envelope_roundtrip_and_semantic_checksum_boundaries` | source/workspace/base/read/write/isolation round-trip and old-version readability |
| AC-06 | Envelope v5 semantic projection/checksum | `test_mutable_envelope_roundtrip_and_semantic_checksum_boundaries`; `test_unrelated_binding_and_run_change_does_not_change_semantic_work` | semantic inputs change checksum; correlation/executor-only inputs do not |
| AC-07 | `MutableCapabilities.require()` | `test_scope_escape_and_unauthorized_capability_are_policy_violations` | unauthorized capability records policy violation without a valid proposal |
| AC-08 | `scope_contains()` plus read/write capability enforcement | `test_scope_escape_and_unauthorized_capability_are_policy_violations`; `test_read_and_write_permissions_are_enforced_by_capability_operations` | in-scope write succeeds; out-of-scope/read-permission violations fail closed |
| AC-09 | `LocalMutableSource` OS identity, alias checks and host-wide lock key | `test_resource_identity_rejects_spoofed_coordinates_and_detects_aliases`; `test_source_links_cannot_escape_write_scope_or_fabricate_isolation`; `test_resource_serialization_is_process_safe_and_alias_independent` | identity is inode/device-backed rather than caller text |
| AC-10 | `LocalMutableSource.locked()` serialization | `test_conflicting_same_resource_executions_serialize`; `test_resource_serialization_is_process_safe_and_alias_independent` | conflicting same-resource writes never overlap across threads/processes |
| AC-11 | explicit verified isolation plus policy permission | `test_explicit_isolated_sources_execute_in_parallel_under_policy`; `test_isolated_parallel_permission_false_serializes_even_distinct_workspaces` | isolated workspaces parallelize only when policy allows |
| AC-12 | source-owned addressable snapshots; Demand state stores refs/checksums | `test_current_handoff_mutates_real_source_and_proposes_addressable_result` | real source changes while source text is absent from state/events |
| AC-13 | `_MutableTarget` normalization keeps operational result separate from Artifact | `test_current_handoff_mutates_real_source_and_proposes_addressable_result`; `test_untrusted_proposal_cannot_rewrite_scope_base_grants_or_change_evidence`; `test_unexpected_executor_failure_after_write_is_recorded_without_message_leak` | raw `ExecutionResult` is not copied into Artifact payload or granted authority; unexpected executor failure becomes fixed runtime-owned `failed` output |
| AC-14 | normalized `implementation-result@1` proposal and verified `change_ref` | `test_current_handoff_mutates_real_source_and_proposes_addressable_result`; `test_untrusted_proposal_cannot_rewrite_scope_base_grants_or_change_evidence` | real schema/unit/change/provenance emitted with proposed status only |
| AC-15 | secret handles in Envelope plus write/persistence redaction guards | `test_secret_environment_uses_handles_and_sentinel_never_reaches_records` | sentinel absent from source, events, state, audit and proposal |
| **AC-16** | **session expected-manifest fence in `MutableCapabilities`; accepted governed state alone advances provenance** | **`test_source_revision_drift_rejects_before_coder_call`; `test_source_drift_after_executor_entry_rejects_before_first_governed_write`; `test_external_drift_between_executor_operations_is_not_absorbed`; `test_source_drift_before_read_is_rejected_without_consuming_new_source`; `test_partial_write_followed_by_denied_capability_keeps_mutation_provenance`; `test_unexpected_executor_failure_after_write_is_recorded_without_message_leak`** | **R1 drift before entry gives 0 calls/0 writes; drift after entry gives 1 call/0 governed writes; drift after write A blocks operation B and excludes the external delta from accepted facts; unexpected executor failure retains accepted write provenance without persisting its message; no valid ImplementationResult is proposed** |
| AC-17 | pure reducer replay and proposal-only recovery | `test_replay_has_zero_executor_source_event_and_audit_rewrite`; `test_recovery_after_accepted_result_stops_at_proposal_without_source_access` | replay/recovery repeats no executor, source, event or audit effect |
| AC-18 | proposal-only stop boundary and `_assert_stop()` negative proof | `test_current_handoff_mutates_real_source_and_proposes_addressable_result`; `test_recovery_after_accepted_result_stops_at_proposal_without_source_access`; `test_unexpected_executor_failure_after_write_is_recorded_without_message_leak` | no approval, completion Gate, StageOutcome, implementation join or QA release, including after unexpected executor failure |

## Open questions

None blocking the bounded deterministic harness. General operational profiles,
approval-required authority and multi-provider remote isolation belong to #84.

## Validation

- `git diff --check`: passed.
- focused Harness: `38 passed in 154.34s`; no skip/xfail.
- full pytest: `1371 passed, 2 skipped in 386.30s`; the two skips are the
  explicitly opt-in real Solr integration tests, unrelated to #44.
- branch coverage: `83.91%` (`1371 passed, 2 skipped in 1607.20s`), above the
  configured 70% floor.
- `mypy src/agentsorch`: passed (`94 source files`).
- `python -m build`: sdist and wheel built successfully.
- `python scripts/verify_repository_guidance.py`: passed.
- `ruff check src/agentsorch/lifecycle/mutable_execution.py tests/test_scoped_mutable_execution.py`:
  passed.
- `ruff check src tests`: eight findings remain in lifecycle-state/persistence
  files and unrelated tests; each reproduces directly from the corresponding
  `origin/main` file. Both files changed by this correction pass focused Ruff.
- no skip/xfail/TODO/placeholder satisfies an AC.

## Completion record

- final status: revision-fencing and unexpected executor-failure normalization
  behaviorally validated; repository-wide lint exceptions documented above.
- PR: existing #157; no PR creation or merge performed in this round.
- Architecture Guardian AUDIT: PASS. AG-03/04/05/08/13/14/19/20 checked; no
  architecture finding or #84 scope expansion. The expected manifest remains an
  adapter-local session guard, unexpected executor text remains unpersisted, and
  no new canonical authority or provenance model was introduced.
