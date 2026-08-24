# Slice 03 durability remediation addendum

status: complete
issue: #43
pr: #69
supersedes: selected completion-record details in `github-issue-43-slice-03.md`

## Purpose

This addendum records the post-implementation durability and contract-admission remediation performed after the original Slice 03 completion record. The original exec plan remains the historical design/acceptance record; this document supersedes only the operational durability, test-path, and validation-status details listed below.

## Execution-attempt ownership

Execution-attempt lease/fencing is no longer a non-goal for the current Slice 03 branch. The branch now contains an operational `ExecutionAttemptStore` with reserved/executing phases, lease expiry, fencing, heartbeat, bounded physical retries, and configured retry/block behavior.

The final boundary hardening makes logical lifecycle cycle ownership explicit:

- `ConfiguredLifecycleRuntime` computes the current correction cycle from governed lifecycle state;
- `ExecutionAttemptStore.start()` receives `cycle_number` as an explicit argument;
- the operational store no longer discovers lifecycle state through directory ancestry or constructs a `DemandRepository` from its filesystem path;
- `max_attempts` is evaluated inside one logical initial/correction cycle;
- abandoned physical retries do not consume a new lifecycle correction;
- negative logical cycle numbers fail closed.

This preserves the separation between lifecycle authority and the operational execution-attempt store.

A result that returns while the attempt still owns a live fence is staged in the operational attempt record before canonical acceptance. `execution.recorded` then persists the exact accepted `ExecutionResult` payload together with the execution metadata and its `result_checksum`. The reducer deliberately projects only the execution metadata into `CanonicalDemandState.execution_refs`; the accepted payload remains event-log evidence for deterministic recovery and does not become Artifact, Gate, StageOutcome, transition, fan-out, or CDS authority.

If a process dies after the executor returned but before `execution.recorded`, the staged operational result causes fail-closed abandonment/blocking rather than a blind external retry.

## Resumable post-execution governance

The former crash window between `execution.recorded` and a complete proposal/validation/gate bundle is now resumable without re-running the executor or consulting run audit side-cars.

For modern `execution.recorded` events carrying an accepted result:

- recovery verifies that the accepted payload is canonical and matches the persisted `result_checksum` and execution status;
- the exact output-contract subset used by that execution is reconstructed by pure replay of the Demand event prefix immediately before the causal `stage.started`, then by the same `_contracts_for_execution()` logic used by the normal path;
- proposal, validation, gap, and gate semantics are delegated to the existing configured runtime helpers rather than duplicated in recovery;
- an idempotent repository wrapper suppresses only exact facts already persisted **after the causal `execution.recorded` sequence**, so identical gate results from an older correction/execution cannot satisfy the current recovery window;
- current Stage candidates are reconstructed through the same `_current_stage_candidates()` helper used by normal execution;
- after completion gates PASS, approval and any downstream ImplementationUnit canonicalization operate on that current artifact set, including valid siblings intentionally preserved by a selective correction;
- execution artifacts must remain a subset of the current Stage artifact set or recovery fails closed;
- complete-bundle recovery continues through the existing approval → canonicalization → StageOutcome → bounded transition → target-release path.

Historical execution events without an accepted-result payload remain readable. They retain the previous fail-closed behavior: recovery can resume only from governance facts that were already persisted and never invents missing executor output.

## Reference-pack admission

Reference-pack loading now validates raw persisted configuration against the versioned canonical JSON Schema before invoking permissive compatibility readers.

Admission is record-version aware rather than pack-version global:

- `LifecycleDefinition` uses its declared `schema_version`;
- each `StageDefinition`, `RoleProfile`, `ExecutionPolicy`, `GateDefinition`, and `CapabilityBinding` is validated using its own declared version;
- each `ArtifactContract` is validated before payload-schema path resolution;
- `schema_version` itself must be a positive non-boolean integer.

The compatibility readers remain available for programmatic/historical construction; strict fail-closed validation is enforced at the reference-pack persistence boundary.

## Behavioral regression names

New durability tests are named by the invariant they protect rather than review sequence labels. The current paths include:

- `tests/test_technical_discovery_scoped_design.py` — Technical Discovery, ImplementationUnit canonicalization, scoped Implementation Design, join and release;
- `tests/test_execution_attempt_lease_fencing.py` — lease/fencing, physical retries, logical correction cycles and attempt-policy admission;
- `tests/test_governed_post_execution_recovery.py` — recovery from complete persisted governance facts;
- `tests/test_unit_set_and_transition_recovery.py` — immutable unit sets, transition/use recovery and fan-out reconciliation;
- `tests/test_reference_pack_contract_admission.py` — strict reference-pack schema admission before compatibility readers;
- `tests/test_resumable_post_execution_governance.py` — accepted-result persistence and partial proposal/validation/gate crash recovery;
- `tests/test_resumable_selective_correction_governance.py` — exact correction contract selection, preserved sibling approval, complete-gate-bundle recovery and zero executor re-execution;
- `tests/test_resumable_governance_boundaries.py` — replay/CDS/package-boundary guards for accepted-result recovery.

Any old `tests/test_lifecycle_slice03*.py` or `EA-*` / `GOV-*` / `TR-*` / `SI-*` path/name references in the original completion record should be read as historical labels for the equivalent behavioral regressions above.

## Preserved architecture constraints

This remediation does not add a scheduler or DAG semantics. `depends_on` remains informational. It does not add provider-specific lifecycle policy, Developer execution, mutable workspace behavior, QA, Delivery, StageDefinition v6, CDS v7, or TechnicalDiscovery v2.

Reference-pack validation is an admission concern, not a semantic migration of frozen readers. Execution-attempt fencing remains operational support around executor invocation. Accepted executor output remains proposal/evidence. Lifecycle corrections, Artifact approval, Gate authority, StageOutcome, transitions, fan-out, join, and canonical Demand state remain governed by the lifecycle/runtime contracts.

## Validation status

The prior validated baseline remains the last full-suite evidence recorded in the original plan: 751 passed, 1 skipped, 84.85% branch coverage, with Ruff, mypy, build, diff-check, repository guidance, and focused suites passing at that baseline.

The durability remediation after that baseline was reviewed through GitHub object/commit diffs and targeted regression design. CI/router is intentionally not used for this remediation, and this addendum does not claim a fresh full-suite execution for the final remediation head because the available sandbox cannot materialize the repository checkout.

## Residual review boundary

No P0/P1 durability gap is currently known in the execution-attempt → accepted-result → resumable-governance → current-artifact approval → StageOutcome/transition path reviewed by this addendum.

Remaining merge evidence is operational rather than architectural: execute the complete local suite (plus Ruff, mypy and build) on the final head when a checkout-capable environment is available. Historical executions without accepted-result evidence remain intentionally fail-closed for incomplete governance and are not auto-reconstructed from audit side-cars.
