# Exec plan — issue #12 Product Gate readiness

status: completed — Product Gate readiness blocked
issue: #12
pr: pending
owner: human/coder

## Goal

Audit whether the post-#46 `main` can run Benchmark 006 from Demand through
governed QA with real cognitive executors, and provide a read-only executable
preflight. This delivery does not execute or tune the Product Gate.

## Verdict and classification

Overall: **FOUNDATION_BLOCKER**.

- `READY`: the inspected contract/configuration is sufficient for that check;
- `FOUNDATION_BLOCKER`: production/runtime capability is missing and cannot be
  supplied by benchmark-only code;
- `BENCHMARK_ONLY_GAP`: a controlled benchmark/environment choice remains to be
  frozen after the production foundation is ready.

The lifecycle and its governed non-mutable execution seam exist through QA.
Technical Discovery, Implementation Design, and QA can select a capable
non-fake binding and call the generic `LifecycleExecutor` contract. That fact is
only seam readiness: the repository ships no concrete process-backed
`LifecycleExecutor` that translates an `ExecutionContextEnvelope` to the
existing Codex adapter and a normalized structured `ExecutionResult`. Therefore
none of those stages has a real executor or real Codex runnable today.

Implementation has the stronger blocker anticipated by the request:
`ConfiguredLifecycleRuntime.advance()` and `execute_mutable_proposal()` require
`DeterministicMutableFake`; the latter checks the exact type and requires a
`fake_executor` binding. In addition, `governed-coder` does not declare
`inspect-targeted-source` or `request-context`, so it cannot satisfy
`developer-default` even if reported available.

## Authority and required reading

- `docs/document-authority.md`
- `docs/adr/0001-product-thesis.md`
- `docs/adr/0004-coder-adapters.md`
- `docs/adr/0008-governed-state-and-context.md`
- `docs/adr/0016-execution-context-envelope.md`
- `docs/adr/0018-new-project-v1-and-execution-policy.md`
- `docs/adr/0033-event-driven-governed-execution-and-external-demand-intake.md`
- `docs/adr/0033-intent-conditioned-retrieval.md`
- `docs/context-resolution.md`
- `docs/context-packs.md`
- `docs/runtime-and-coder-adapters.md`
- `docs/current-status.md`
- `docs/lifecycles/new-project-v1.md`
- `docs/lifecycles/new-project-v1-slice-03-technical-discovery.md`
- `docs/lifecycles/new-project-v1-slice-04-implementation.md`
- `docs/lifecycles/new-project-v1-slice-05-quality-delivery.md`
- issue #12 and the historical Benchmark 006 documentation/fixtures

## Architecture Guardian PRECHECK

### Affected contracts and runtime stages

- `LifecycleExecutor.execute(ExecutionContextEnvelope) -> ExecutionResult`;
- `ExecutionPolicy`, `CapabilityBinding`, and availability-based selection;
- the immutable Envelope v5 source/workspace/base-revision/read-write boundary;
- proposal-only mutable execution and `ImplementationResult` normalization;
- Technical Discovery, Implementation Design, Implementation, and QA;
- LocalSemantic and Solr hybrid/RRF readiness configuration.

### Invariants checked

- AG-01 context-first core;
- AG-04 provenance is first-class;
- AG-05 distinct artifacts keep distinct lifecycles;
- AG-07 no builtin engineering/domain-agent dependency;
- AG-08 executors remain interchangeable;
- AG-09 bounded, diagnosable retrieval;
- AG-11 visible projection loss;
- AG-13 replay does not repeat effects;
- AG-14 governed network/cross-repository access;
- AG-15 runtime does not know benchmark ground truth;
- AG-16 benchmarks become regressions, not product hints;
- AG-19 development tooling stays outside product semantics;
- AG-20 explicit contract evolution over silent drift.

### Likely failure modes

- wrapping `CodexCliAdapter` in benchmark code and bypassing lifecycle selection,
  Envelope audit, result normalization, or replay boundaries;
- letting a CLI mutate the authoritative workspace before current-state/base
  revision and write-scope checks can fence the effect;
- treating CLI JSON/text, exit code, or claimed files as approved Artifact or
  source-change evidence;
- making `LifecycleExecutor` Codex-specific or introducing a second mutable
  lifecycle path;
- selecting the declared `governed-coder` despite missing required capabilities;
- replaying a process, provider, source mutation, or validator;
- embedding NeuroTrack paths, ground truth, or retrieval tuning in production.

### Minimum regression proof for the production prerequisite

- shared contract tests for at least one fake and one real process-backed
  lifecycle executor over the same Envelope/Result contract;
- malformed/missing/extra artifact output fails before approval/outcome;
- executor claims cannot rewrite source/workspace/base revision, scope,
  capabilities, provenance, Gate outcome, or approval;
- path escapes and writes outside scope are rejected with no target mutation;
- stale base/current governed state rejects promotion with no target mutation;
- process failure, timeout, cancellation, and malformed JSON preserve auditable
  normalized failure without approval/transition;
- replay performs zero process/provider/source/validator calls;
- real Codex smoke proof runs in an isolated disposable fixture, not NeuroTrack.

### Explicit non-expansion

No official runner, evaluator, metric comparison, retrieval tuning, Solr rebuild,
Product Gate execution, new lifecycle primitive, builtin agent, or
executor-specific core policy belongs in this delivery.

## Post-sync normative review

The branch was rebased onto `origin/main` at
`dfeb9a9abbbdd56299f0cd955d623b129ad2db4c` before this correction.

- `0033-event-driven-governed-execution-and-external-demand-intake` reinforces
  the distinction corrected here: a generic lifecycle contract, a concrete
  process/dispatch implementation, and a provider-specific runnable are not the
  same capability. It also preserves lifecycle authority, source/workspace and
  revision governance, adapter neutrality, and side-effect-free replay. This
  readiness slice does not absorb its asynchronous dispatch, event intake,
  reconciliation, or cross-repository implementation roadmap.
- `0033-intent-conditioned-retrieval` leaves the current neutral
  LocalSemantic/Solr capability checks valid. Intent conditioning is default-off
  and its benchmark/tuning roadmap is outside this Product Gate preflight, so no
  retrieval behavior or configuration changed.
- Both new files currently claim the identifier `ADR 0033`; only the retrieval
  ADR is listed in `docs/index.md`. This same-level document identity conflict is
  recorded here but not renumbered or otherwise resolved by an executor-readiness
  correction.

## Boundary

### Starts with

`main` at `dfeb9a9abbbdd56299f0cd955d623b129ad2db4c`, post-#46 and post-ADR
documentation merges, with
the configured lifecycle implemented through governed QA using deterministic
Harness executors.

### Ends with

A checked-in readiness audit and a preflight that reads configuration/source/Git
state, emits human and JSON reports, and fails closed while any official
cognitive stage is fake-only or lacks real Codex lifecycle support.

## Product Gate stage matrix

| stage | runtime path | executor contract | capable non-fake binding declaration | generic `LifecycleExecutor` path? | real process-backed executor available? | fake-only? | real Codex runnable? | workspace mutation semantics | artifact normalization | evidence capture | blocker | required production change | classification |
|---|---|---|---|---:|---:|---:|---:|---|---|---|---|---|---|
| Technical Discovery | `ConfiguredLifecycleRuntime.advance` → context resolution/projection → `GovernedExecutionRuntime.execute_lifecycle` | Generic `LifecycleExecutor.execute(ExecutionContextEnvelope) -> ExecutionResult` | `governed-agent` is policy-capable but only a declarative `runtime-registry` binding | **yes** | **no** | no | **no** | Read-only/guided source discovery through governed providers and bounded ContextView; executor has no direct lifecycle authority | `_record_proposals` converts declared `technical-discovery@1` output to `ArtifactCandidate`, validates contract/provenance/relations, then gates approval and unit canonicalization | context Need/report/View audits; immutable envelope/result audit; `execution.recorded`; artifact validation/gate/events | No process-backed lifecycle adapter connects real Codex to the generic seam | Add a production-neutral Envelope→mechanical invocation→structured ExecutionResult adapter, selected through existing binding policy | `FOUNDATION_BLOCKER` |
| Implementation Design | Same configured path, scoped/fan-out by current `ImplementationUnit` | Generic `LifecycleExecutor.execute(ExecutionContextEnvelope) -> ExecutionResult` | `governed-agent` is capable but declarative only | **yes** | **no** | no | **no** | No source mutation; scoped evidence reuse precedes provider rediscovery | `_record_proposals` normalizes exactly one `implementation-unit-context@1`, validates scope relations/traceability, and only the governed gate approves it | scoped Need/View/Envelope/result audits; artifact validation, gate, join, and events | Same missing concrete lifecycle adapter | Reuse the same neutral adapter; do not create a stage-specific executor | `FOUNDATION_BLOCKER` |
| Implementation | `ConfiguredLifecycleRuntime.advance` → `execute_mutable_proposal` → internal `_MutableTarget` → governed execution runtime | Exact `DeterministicMutableFake` plus in-process `MutableCapabilities`; not the generic real process contract | None. `governed-coder` is eligible by name but lacks two required policy capabilities; selection therefore leaves only `fake-implementation` | **no** | **no** | **yes** | **no** | Current POSIX adapter verifies source/workspace/base revision, locks physical scope, fences writes, verifies content-addressed changes, and enforces handoff-derived write scope | Runtime distrusts executor claims, verifies source change facts, rebuilds provenance/relations, emits proposal-only `implementation-result@1`; later validation/gates may approve | canonical Envelope v5 and result audits; attempt/result receipt facts; source change evidence; proposal/validation/gate/events | Exact fake type check; fake binding requirement; non-fake binding capability mismatch; no external-process isolation/promotion boundary | Generalize mutable execution around an executor-neutral isolated workspace/change-set boundary, fix binding capability truth, and reuse a parameterized process adapter | `FOUNDATION_BLOCKER` |
| Quality Assurance | Configured non-mutable path plus governed-input evidence aggregation and `qa-ready` composite gate | Generic `LifecycleExecutor.execute(ExecutionContextEnvelope) -> ExecutionResult` | `governed-agent` is capable but declarative only | **yes** | **no** | no | **no** | QA is assessment-only; it must not mutate source | `_record_proposals` normalizes `qa-assessment@1`; configured validations, traceability/coverage, blockers, and gap predicates govern approval/outcome independently of executor recommendation | current approved inputs and validation refs in ContextView; Envelope/result audits; assessment evidence, gates, gaps, corrections, outcomes/events | Same missing concrete lifecycle adapter | Reuse the same neutral adapter with read-only effective permissions and structured QA result validation | `FOUNDATION_BLOCKER` |

## Readiness checks observed on this checkout

| check | result | classification | evidence |
|---|---|---|---|
| NeuroTrack Git checkout exists | PASS | `READY` | `/home/alangomes/projetos/GitHub/NeuroTrack_MS` |
| frozen baseline exists | PASS | `READY` | `74ce3244956a65baed61f1dae6f498cb2be4f3b7^{commit}` resolves |
| AgentsOrch checkout clean | PASS | `READY` | confirmed on the committed delivery with `git status --porcelain=v1 --untracked-files=all` |
| benchmark Demand exists | PASS | `READY` | `benchmarks/006/demand.txt` |
| ground truth exists | PASS | `READY` | `benchmarks/006/ground-truth.json` |
| Codex executable exists | PASS | `READY` | `codex` resolves via `PATH`; preflight does not execute it |
| concrete Codex model/options resolved | FAIL | `BENCHMARK_ONLY_GAP` | defaults freeze reasoning/context/sandbox/timeout but no model |
| Developer settings can be frozen | FAIL | `BENCHMARK_ONLY_GAP` | blocked only by missing reviewed model identity |
| LocalSemantic required config exists | PASS | `READY` | enabled `knowledge-search`/`local-semantic` repository-source provider |
| Solr hybrid + RRF capability exists | PASS | `READY` | neutral dense+hybrid intent validates against Solr lexical+dense+hybrid capabilities; strategy is `rrf` |
| lifecycle through QA exists | PASS | `READY` | the four official stage definitions/contracts/policies load together |
| `*_generic_lifecycle_executor_seam` per stage | TD PASS; Design PASS; Implementation FAIL; QA PASS | `READY` or `FOUNDATION_BLOCKER` per stage | declarative non-fake binding plus selectable generic path exists only for the three non-mutable stages |
| `*_process_backed_executor` per stage | all FAIL | `FOUNDATION_BLOCKER` | no concrete process-backed `LifecycleExecutor` implementation is shipped |
| `technical_discovery_real_executor` | FAIL | `FOUNDATION_BLOCKER` | generic seam alone is insufficient; `real_codex_runnable=false` |
| `implementation_design_real_executor` | FAIL | `FOUNDATION_BLOCKER` | generic seam alone is insufficient; `real_codex_runnable=false` |
| `implementation_real_codex` | FAIL | `FOUNDATION_BLOCKER` | fake-only mutable path and no process-backed Codex lifecycle adapter |
| `quality_assurance_real_executor` | FAIL | `FOUNDATION_BLOCKER` | generic seam alone is insufficient; `real_codex_runnable=false` |
| no official cognitive stage is fake-only | FAIL | `FOUNDATION_BLOCKER` | Implementation is fake-only |
| real process-backed lifecycle executor exists | FAIL | `FOUNDATION_BLOCKER` | no concrete process-backed `LifecycleExecutor` |
| real Codex lifecycle adapter exists | FAIL | `FOUNDATION_BLOCKER` | Codex mechanical adapter exists, but no process-backed lifecycle bridge exists |

## Smallest production-neutral prerequisite

The prerequisite should be a separate runtime issue. It should not introduce
`CodexLifecycleExecutor`, `ProductGateExecutor`, or
`BenchmarkMutableExecutor`.

### 1. Reuse one generic lifecycle adapter

Add a parameterized process-backed implementation of the existing
`LifecycleExecutor` contract. It receives a `CoderDefinition`/registered
mechanical adapter and runtime-owned execution options. It translates the
immutable Envelope to an invocation, requires a versioned structured result,
and returns a normalized `ExecutionResult`.

Codex remains one `CoderAdapter`; model/reasoning/sandbox/timeout remain binding
and adapter facts outside the semantic Envelope. Technical Discovery,
Implementation Design, Implementation, and QA use the same lifecycle adapter
with stage-specific Envelope contracts and permissions.

### 2. Keep normalization and authority in the runtime

The adapter may report proposals, gaps, process status, and safe usage metadata.
It cannot approve Artifacts, evaluate Gates, choose StageOutcome/Transition, or
assert authoritative source-change provenance. Existing contract validation,
`_record_proposals`, validation, gate, reducer, and replay paths remain the
governance boundary.

### 3. Add an executor-neutral external mutable boundary

The real CLI cannot directly satisfy the current in-process
`MutableCapabilities` callback contract. Do not pretend it can. The smallest
safe bridge is:

```text
verified source/base revision + governed read/write scope
  -> runtime-created isolated staging workspace
  -> generic process lifecycle adapter
  -> runtime-observed change set (ignore executor change claims)
  -> verify paths/content/base/source/workspace and structured proposal
  -> one fenced promotion/apply operation under current-state + source locks
  -> proposal-only ExecutionResult / ArtifactCandidate
```

The child process must receive only the staged workspace and effective
permissions. It must not inherit a broader parent repository, hidden user/repo
instructions, unrestricted network, or unapproved secrets. A stale state/base,
scope escape, malformed output, timeout, or failed verification discards the
staging workspace and leaves the governed target unchanged.

Promotion/recovery must define how an accepted observed change and its durable
receipt are reconciled if persistence is interrupted. Replay reads those facts
and never starts a process, touches source, queries providers, or reruns
validators.

### 4. Make binding capability claims true

Either evolve `governed-coder` so its concrete adapter demonstrably supports
`inspect-targeted-source` and `request-context` within policy, or use a new
organization-owned generic binding whose declared capabilities are enforced by
the adapter. Do not weaken `developer-default` merely to make selection pass.

## Non-goals / forbidden expansion

- no changes to historical Benchmark 006 Demand, ground truth, baselines,
  runners, results, or conclusions;
- no Direct/LocalSemantic/Solr Product Gate runner or evaluator yet;
- no retrieval weights, K, aliases, queries, projection, or corpus tuning;
- no Product Gate execution or Solr rebuild;
- no benchmark-specific production path, executor, binding, stage, or prompt;
- no source/workspace safety weakening;
- no claim that a validated executor result is an approved Artifact.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | readiness audit covers every official cognitive stage and distinguishes generic seam, process-backed executor, and real Codex | document review + `test_stage_readiness_distinguishes_generic_seam_from_real_process_and_codex` | this document; `benchmarks/006/product-gate/preflight.py` | implemented |
| AC-02 | preflight checks repository, baseline, fixtures, executable/config, providers, lifecycle, and real-executor readiness | `test_current_product_gate_contract_fails_closed_on_production_blockers` | `tests/test_product_gate_preflight.py` | implemented |
| AC-03 | output is human-readable and JSON schema v2 is machine-readable | `test_report_rendering_preserves_fail_closed_status` + `test_json_cli_output_is_machine_readable_and_fail_closed` | preflight `render_human()`/`to_mapping()` | implemented |
| AC-04 | every stage check named `*_real_executor`/`*_real_codex` equals the stage's fail-closed `real_codex_runnable`; generic seam checks remain independent | `test_stage_readiness_distinguishes_generic_seam_from_real_process_and_codex` | preflight stage/check aggregation | implemented |
| AC-05 | preflight never invokes Codex/providers/lifecycle/index or mutates target/results | `test_preflight_source_has_only_read_only_external_inspection` + source audit | preflight implementation/README | implemented |
| AC-06 | smallest production-neutral prerequisite preserves authority, isolation, provenance, proposal boundary, and replay | Architecture Guardian REVIEW | prerequisite design above | passed |
| AC-07 | historical benchmark controls remain byte-identical | Git diff review | only new `product-gate/` files plus this plan/tests | passed |
| AC-08 | branch is synchronized with current main and new architecture documents are evaluated without lateral implementation | rebase ancestry + document review | post-sync normative review above | implemented |

## Negative assertions

- no Codex process invocation;
- no lifecycle advance/run;
- no provider search/query;
- no Solr query/rebuild/index operation;
- no NeuroTrack write/worktree creation;
- no benchmark result/artifact creation;
- no historical fixture/baseline edit;
- no `src/agentsorch` production edit;
- no skip/xfail/TODO used as readiness evidence.

## Open questions

- The concrete Developer/Technical Lead model identity and options must be
  selected and versioned in the later benchmark configuration. The repository
  defaults intentionally do not choose a Codex model today.
- The production issue must freeze interruption recovery for isolated change-set
  promotion before implementing the external mutable adapter; benchmark code
  cannot define that runtime semantic.

## Validation

```bash
git diff --check
ruff check src tests benchmarks/006/product-gate
mypy src/agentsorch
pytest -q tests/test_product_gate_preflight.py
python scripts/verify_repository_guidance.py
```

The official benchmark, historical runner, lifecycle, executors, providers, and
Solr are explicitly excluded from validation of this readiness-only delivery.

Observed results:

```text
ruff check src tests benchmarks/006/product-gate                    PASS
mypy src/agentsorch                                                PASS (103 files)
MYPYPATH=src mypy preflight + focused test                         PASS (2 files)
pytest -q tests/test_product_gate_preflight.py                     PASS (7 tests)
pytest focused lifecycle/TD/mutable implementation/QA              PASS (131 tests)
python scripts/verify_repository_guidance.py                       PASS
git diff --check                                                   PASS
historical Benchmark 006 tracked-file diff                         empty
official Product Gate / Codex / providers / Solr                   NOT RUN
```

## Architecture Guardian REVIEW/AUDIT

### Verdict

`PASS` for this readiness-only diff. Product Gate readiness itself remains
`FOUNDATION_BLOCKER`.

### Scope reviewed

Product Gate development tooling/documentation and its focused tests after
rebasing onto current `origin/main`. The correction changes only readiness
facts/checks and the machine-readable schema; no runtime, provider,
reference-pack, historical benchmark, or target repository file changed.

### Invariants checked

- AG-05 distinct contract, execution, result, Artifact, and gate lifecycles;
- AG-08 generic executor semantics remain provider-neutral;
- AG-13 replay and this preflight emit no process/provider/source effects;
- AG-16 no benchmark-specific production hint or shortcut;
- AG-19 readiness tooling stays outside product runtime;
- AG-20 the ambiguous JSON fields were replaced explicitly in schema v2 and
  regression-tested.

### Findings

No finding in the submitted diff. The audit now reports rather than conceals
the distinction between a generic seam and an actual runnable: every
`*_real_executor`/`*_real_codex` stage check fails with
`real_codex_runnable=false`. The existing production blockers remain: no
process-backed real `LifecycleExecutor`, fake-only mutable Implementation, and
incomplete `governed-coder` capabilities.

### Missing regression proof

None for this readiness-only correction. Its regression proves the three facts
and fail-closed check relationship directly. The separate runtime prerequisite
still needs the contract, isolation, mutation, normalization, concurrency,
failure, and replay proofs listed in the PRECHECK before it can be considered
complete.

### Scope drift

None observed. The new event-driven and intent-conditioned retrieval ADRs were
reviewed without implementing their later slices. No benchmark answer/tuning
entered production, process-backed executor was added, and no official A/B/C
runner or benchmark execution surface was introduced.

### Minimal next action

Open and implement a separate production runtime issue for the generic
process-backed lifecycle adapter and isolated mutable change-set boundary. Then
rerun this preflight, freeze the reviewed model/options, and only after a clean
`READY` result implement the official A/B/C runners.

## Completion record

- final status: readiness delivery complete; official Product Gate blocked
- merged PR: pending
- residual risks: production prerequisite and benchmark model/config freeze
