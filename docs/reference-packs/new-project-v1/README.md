# `new-project-v1` reference organization pack

This pack proves that the canonical v1 meta-contracts can express a complete lifecycle without hardcoding one organization's artifact classes in the core.

It contains lifecycle/stage configuration, six role profiles, ten organization-owned artifact contracts and payload schemas, gates, execution policies, capability bindings and one complete structural fixture. It is executable configuration for validation purposes, not a lifecycle runtime implementation.

`required_when_available` is resolved in two phases: first compute capability availability over all bindings eligible under the policy, current scope, permissions and environment; only then select a concrete binding. `UNAVAILABLE` is valid only when no eligible binding can currently satisfy the capability. The chosen binding and availability evidence belong in the receipt.

The fixture is intentionally deterministic and uses fake bindings. Passing it proves contract coherence, reference resolution and payload validity; it does not prove stage scheduling or execution.

## Scoped mutable execution

Slice 04A uses the existing StageDefinition v5 and RoleProfile v2 schemas for
`implementation` and `developer@2` (`restricted`). ExecutionPolicy v3
`developer-default` declares the IUC/result field mapping and permits explicitly
isolated parallel execution. The real IUC@1 and implementation-result@1 payload
schemas remain unchanged. The developer begins with the current approved IUC and
BDD refs; no unconditional broad source rediscovery is configured. Additional
persisted targeted ContextNeeds use the existing resolver/projection path and
block mutation until their required coverage is satisfied.

The configured runtime requires an explicit `MutableSourceRequest` and
`DeterministicMutableFake`. The local POSIX adapter performs actual writes and
creates verifiable content-addressed source snapshots outside Demand records.
It identifies resources by device/inode, with a host/user-wide lock namespace
independent of Demand paths and descriptive source aliases. A shared/exclusive
source policy lock composes with exclusive physical-workspace locking; a caller
that denies parallelism also excludes callers that permit it. Explicit isolated
workspaces can overlap only when that policy lock permits it. Unsupported
platforms fail closed rather than using lexical paths as an isolation proof.

The resulting `ImplementationResult` stays `proposed`; source observations and
binding/Execution/Run/Demand correlations remain operational evidence/provenance.
No `implementation-ready` Gate, Artifact approval, completed StageOutcome,
implementation join or QA release is executed by 04A, including recovery. The
complete structural fixture and broader Slice 04 target still describe later
acceptance/validation behavior; they do not authorize it in the 04A runtime.
