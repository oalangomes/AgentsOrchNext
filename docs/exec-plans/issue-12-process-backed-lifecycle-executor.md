# Exec plan — Product Gate process-backed lifecycle executor

status: completed
issue: #12
pr: pending
owner: human/coder

## Goal

Add the first provider-neutral, process-backed implementation of
`LifecycleExecutor.execute(ExecutionContextEnvelope) -> ExecutionResult`, with
Codex as a replaceable mechanical adapter, for non-mutable lifecycle stages.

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

Technical Discovery, Implementation Design and QA can select a truthful
non-fake binding and use the same generic process-backed executor contract.
The process result remains an unapproved proposal for the existing runtime.

## Non-goals / forbidden expansion

- real mutable Implementation or any change to `execute_mutable_proposal()`;
- lifecycle-stage, Product Gate, benchmark, or Codex-specific core branches;
- Artifact approval, Gate evaluation, StageOutcome or Transition authority in
  an executor;
- model/provider routing or a default model.

## Frozen decisions

- A new mechanical Envelope-to-process adapter boundary is required because
  `PlanStep` is transitional and cannot losslessly represent the canonical
  Envelope.
- Effective model/options/timeout/sandbox/environment belong to constructor
  configuration, never to the Envelope semantic checksum.
- Non-mutable processes are read-only and run with explicit workspace,
  non-argv prompt transport, bounded diagnostics, no ambient environment, and
  Codex user-config/rule isolation.
- Malformed structured output becomes a normalized failed `ExecutionResult`,
  never a proposal.

## Affected contracts / files

- `src/agentsorch/execution/adapters.py`
- new generic process-backed lifecycle executor under `src/agentsorch/execution/`
- reference-pack binding declarations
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
| AC-02 | TD, Design and QA use the contract with real process boundary | TD/Design and QA process-executor tests | `tests/test_process_backed_lifecycle_executor.py` | passed |
| AC-03 | Codex is a replaceable isolated mechanical bridge | `test_codex_lifecycle_invocation_is_isolated_and_keeps_options_out_of_envelope` | `execution/adapters.py`; focused test | passed |
| AC-04 | failure and replay have no proposal/state/process side effect | normalization + malformed-output/replay tests | `tests/test_process_backed_lifecycle_executor.py` | passed |
| AC-05 | preflight reports three non-mutable stages runnable and Implementation blocked | `test_stage_readiness_distinguishes_generic_seam_from_real_process_and_codex` | Product Gate preflight JSON report | passed |

## Negative assertions

- no Artifact approval, StageOutcome or Transition on process failure;
- no process execution during replay;
- no mutable execution path or `DeterministicMutableFake` behavior changed;
- no provider/model/options added to an Envelope.

## Open questions

none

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

Focused executor, lifecycle and Product Gate regressions pass. `ruff`, `mypy`,
`git diff --check`, repository guidance verification, and `.venv/bin/python -m
build` pass. The complete suite is run from the repository virtual environment
because the ambient interpreter lacks the optional document-test dependencies.

## Architecture Guardian REVIEW/AUDIT

### Verdict

PASS.

### Invariants checked

AG-01, AG-05, AG-08, AG-13, AG-14, AG-16 and AG-20.

### Findings

No findings. The new class is a generic mechanical boundary: it receives an
immutable Envelope, validates the exact resolved process invocation, and
returns only an `ExecutionResult`. Existing configured-runtime code owns
proposal validation, gates, state, outcomes and transitions. Codex-specific
flags remain in its adapter, and the reference pack declares a truthful
executor binding without adding Codex to lifecycle semantics. Replay reads the
persisted execution/result facts and does not call the adapter.

### Scope drift

None. Mutable execution remains unchanged and fake-only.

## Completion record

- final status: complete
- merged PR: pending
- residual risks: mutable execution remains intentionally fake-only. The full
  `.venv` suite completed with 1580 passed / 4 skipped and one failure in the
  pre-existing cross-process mutable-workspace serialization test; its isolated
  rerun passed, and it is outside this non-mutable process-executor diff.
