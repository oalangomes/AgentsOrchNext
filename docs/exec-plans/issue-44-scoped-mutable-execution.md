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

One row per AC will record implementation, semantic test names and executed results
before completion. No AC is currently claimed complete.

## Open questions

None blocking the bounded deterministic harness. General operational profiles,
approval-required authority and multi-provider remote isolation belong to #84.

## Validation

Baseline branch coverage captured before implementation; compare final coverage.
Run focused harness, full pytest, ruff, mypy, build, diff-check, branch coverage,
repository-guidance verifier and required GitHub Actions. No AC skips/xfails.

## Completion record

- final status: pending
- PR: pending
- Architecture Guardian AUDIT: pending
