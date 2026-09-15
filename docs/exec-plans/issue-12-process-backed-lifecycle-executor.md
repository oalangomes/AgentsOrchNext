# Exec plan — Foundation A1 generic process-backed LifecycleExecutor

status: in_progress
issue: #12
pr: pending
owner: human/coder

## Goal

Add the first provider-neutral, process-backed implementation of
`LifecycleExecutor.execute(ExecutionContextEnvelope) -> ExecutionResult` for
non-mutable lifecycle stages. Codex remains only a replaceable mechanical
adapter whose governed compatibility is explicitly fail-closed.

## Authority and required reading

- `docs/document-authority.md`
- ADR 0016, ADR 0018, ADR 0021, ADR 0026, ADR 0032
- `docs/lifecycles/new-project-v1-slice-03-technical-discovery.md`
- `docs/lifecycles/new-project-v1-slice-04-implementation.md`
- `docs/lifecycles/new-project-v1-slice-05-quality-delivery.md`

## Boundary

### Starts with

The configured runtime already prepares/audits an immutable Envelope and calls
the generic `LifecycleExecutor`; only `PlanStep -> CoderAdapter` can currently
start a process.

### Ends with

The non-mutable runtime can use the generic process-backed executor contract
when it is supplied by an integration. The reference-pack binding remains
unchanged and the process result remains an unapproved proposal for the
existing runtime; A1 does not claim real-Codex stage readiness.

## Non-goals / forbidden expansion

- real mutable Implementation or any change to `execute_mutable_proposal()`;
- lifecycle-stage, Product Gate, benchmark, or Codex-specific core branches;
- changing the existing `governed-agent` binding merely to wire this foundation;
- a Codex project-configuration isolation workaround or real-Codex readiness;
- Artifact approval, Gate evaluation, StageOutcome or Transition authority in
  an executor;
- model/provider routing or a default model.

## Frozen decisions

- A new mechanical Envelope-to-process adapter boundary is required because
  `PlanStep` is transitional and cannot losslessly represent the canonical
  Envelope.
- Effective model/options/timeout/sandbox/environment belong to constructor
  configuration, never to the Envelope semantic checksum.
- Non-mutable processes resolve explicit Envelope permissions before start and
  require adapter-certified project-configuration isolation plus enforcement
  of every grant and denial. Workspace mutation is always denied.
- Codex user-config/rule isolation is insufficient: until a certified Codex
  CLI surface isolates project configuration too, its governed lifecycle
  compatibility is false and it must fail closed.
- Malformed structured output becomes a normalized failed `ExecutionResult`,
  never a proposal.

## Affected contracts / files

- `src/agentsorch/execution/adapters.py`
- new generic process-backed lifecycle executor under `src/agentsorch/execution/`
- focused executor/lifecycle/preflight tests

## Risks and failure modes

- reintroducing PlanStep as lifecycle semantics;
- allowing child output to become lifecycle authority;
- false successful parsing of an unstructured CLI result;
- propagation of ambient configuration, permissions, workspace or secrets;
- replay/recovery re-executing a process;
- accidentally enabling mutable Implementation.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Generic process executor accepts Envelope and returns normalized result | `test_process_backed_executor_accepts_envelope_without_plan_step_and_normalizes_output` | `execution/lifecycle_process.py`; focused test | passed |
| AC-02 | TD, Design and QA accept the generic contract under a deterministic process adapter without changing their organization binding | TD/Design and QA process-executor tests | `tests/test_process_backed_lifecycle_executor.py` | passed |
| AC-03 | Codex cannot execute governed lifecycle work without project-config isolation | `test_codex_project_configuration_cannot_widen_governed_lifecycle_execution` | `execution/adapters.py`; focused test | passed (fail closed) |
| AC-04 | failure and replay have no proposal/state/process side effect | normalization + malformed-output/replay tests | `tests/test_process_backed_lifecycle_executor.py` | passed |
| AC-05 | preflight reports the generic A1 foundation but blocks unselected/uncertified Codex execution | `test_stage_readiness_distinguishes_generic_seam_from_real_process_and_codex` | Product Gate preflight JSON report | passed (Foundation A2 blocker retained) |
| AC-06 | adapter/project configuration cannot widen denied non-mutable capabilities | permission-resolution, project-config, and widening-adapter tests | `execution/lifecycle_process.py`; `execution/adapters.py` | passed |

## Negative assertions

- no Artifact approval, StageOutcome or Transition on process failure;
- no process execution during replay;
- no mutable execution path or `DeterministicMutableFake` behavior changed;
- no provider/model/options added to an Envelope.
- a permissive Codex project configuration starts no governed process;
- denied direct-network/web, external-directory, delegation, plugin/MCP and
  workspace-write capabilities cannot be widened by an adapter invocation.

## Foundation A2 blocker

Codex governed execution is deliberately out of scope for A1. The installed
CLI does not prove project-configuration isolation or enforcement for every
resolved capability denial; `governed_execution_supported=false` remains the
only truthful state. A later Foundation A2 must establish a certified isolated
adapter and make any organization binding selection through its own justified
contract change. A1 neither implements nor infers that compatibility.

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

After the rebase onto `origin/main`, the focused executor/Product Gate suite
passed (32 tests), and the full virtual-environment suite passed with 1599
passed / 5 skipped in 25m08s. `ruff`, `mypy`, `git diff --check`, repository
guidance verification, and `.venv/bin/python -m build` pass. The Product Gate
preflight returned the expected `FOUNDATION_BLOCKER`: A1 ships the generic
implementation, while no reference binding selects it and Codex remains the
separate A2 compatibility blocker. The coverage command was started but
interrupted before it produced a result, so it is intentionally not recorded
as passing.

## Architecture Guardian REVIEW/AUDIT

### Verdict

PASS WITH CONCERNS.

### Invariants checked

AG-01, AG-05, AG-08, AG-13, AG-14, AG-16 and AG-20.

### Findings

No architecture violation in the fail-closed A1 path. The executor derives
permission decisions from the Envelope and validates the exact invocation;
existing configured-runtime code still owns proposal validation, gates, state,
outcomes and transitions. The concern is operational, not hidden: installed
Codex has no proven project-configuration isolation or full capability
enforcement, so `governed_execution_supported=false` and Product Gate reports
a Foundation blocker rather than treating a CLI flag as proof.

### Scope drift

None. The existing `governed-agent` binding remains `agent`/`runtime-registry`;
mutable execution remains unchanged and fake-only.

## Completion record

- final status: in progress pending a completed coverage run
- merged PR: pending
- residual risks: Foundation A2 must prove Codex project-configuration
  isolation and capability enforcement before it can become a governed stage
  binding; mutable execution remains intentionally fake-only.
