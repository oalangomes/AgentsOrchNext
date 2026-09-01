# Exec plan — #3 Context Resolution V2

status: active
issue: #3
pr: pending
owner: Context Resolution / governed execution

## Goal

Evolve the existing `ContextResolver` path so lifecycle-provided
`ContextNeed[]` drive provider-independent planning, governed resolution,
satisfaction, projection and replay, including optional structured Internal
Inference through the existing Execution/Receipt mechanics.

This plan is a task handoff. It cites, but does not restate, the normative issue
and ADR contracts.

## Authority and required reading

- issue #3, including its owner comment;
- PR #81 merge commit `adc1ad7193892fb4c8933a5f96059afcb4f505bd`;
- `AGENTS.md`, `CODEX_RULES.md` and applicable subtree `AGENTS.md` files;
- `docs/document-authority.md`;
- `docs/adr/0016-execution-context-envelope.md`;
- `docs/adr/0004-coder-adapters.md`;
- `docs/adr/0008-governed-state-and-context.md`;
- `docs/adr/0018-new-project-v1-and-execution-policy.md`;
- `docs/adr/0024-demand-persistent-lifecycle-aggregate.md`;
- `docs/adr/0025-governed-context-access-and-retrieval-cache.md`;
- `docs/adr/0026-opencode-governed-executor-adapter.md`;
- `docs/adr/0028-governed-internal-inference-existing-execution-runtime.md`;
- `docs/context-need.md`;
- `docs/context-packs.md`;
- `docs/execution-context-envelope.md`;
- `docs/context-resolution.md`;
- `docs/canonical-demand-state.md`;
- `docs/runtime-and-coder-adapters.md`;
- `docs/current-status.md`;
- Architecture Guardian invariants `AG-01` through `AG-20`, with emphasis on
  `AG-02`, `AG-04`, `AG-05`, `AG-08` through `AG-11`, `AG-13`, `AG-14`,
  `AG-16`, `AG-17` and `AG-20`.

## Boundary

### Starts with

`main` at `adc1ad7193892fb4c8933a5f96059afcb4f505bd`, where PR #81/ADR 0028 is
merged and the existing resolver already provides deterministic query signals,
provider-independent candidates, ranking, satisfaction, bounded traversal,
targeted passes, projection coverage and bootstrap/lifecycle-neutral entry
points.

### Ends with

The same resolver consumes lifecycle-owned Needs, resolves reusable and fetched
evidence under explicit policy, supports deterministic/LLM-assisted/hybrid
planning through a replaceable strategy boundary, persists accepted inference
and resolution facts before their effects, and reconstructs them without
external work during replay. Lifecycle execution still uses
`ExecutionContextEnvelope -> ExecutionResult`.

## Non-goals / forbidden expansion

- derive or reinterpret lifecycle `ContextNeed`s;
- create another resolver, Execution runtime, aggregate, scheduler, lifecycle
  or event stream;
- create synthetic `PlanStep`s or a universal Executor Registry/taxonomy;
- introduce provider/vendor syntax into semantic planning;
- duplicate vendor adapters for inference;
- certify an existing adapter without enforceable compatibility evidence;
- add automatic model discovery, cost/quota routing or implicit model defaults;
- expand LocalSemantic into a search engine or change Projection v3/Solr
  ownership;
- increase candidate budgets or add Benchmark 006/repository/domain-specific
  vocabulary;
- modify or integrate `feat/issue-43-slice-03` in this branch;
- run Benchmark 006 before deterministic contracts, replay proof and final
  Architecture Guardian review are green.

## Frozen decisions

- `ContextNeed` is supplied by the lifecycle/context foundation and is not
  derived by this work.
- Existing `ContextResolutionInput`, `ContextResolutionRequirement`,
  `EvidenceRequirement`, `RequirementSatisfaction`, `ContextQuery`,
  `QuerySignal`, `EvidenceCandidate`, `CandidateEvaluation`,
  `ContextResolutionReport` and `ContextResolver` are evolution points, not
  concepts to duplicate.
- The existing `ContextQuery`/`QuerySignal` semantic shape is the starting point
  for the accepted query plan. P1 must decide explicitly whether its persisted
  semantics fit an additive evolution or require a next schema version; no
  alias/type may claim lossless compatibility without round-trip proof.
- Query planning receives bounded governed Need inputs. It does not read the
  workspace, call providers or invoke a CLI/model directly.
- Deterministic planning remains independently usable and is the fallback only
  when caller policy explicitly permits the triggering failure category.
- Internal Inference uses `InferenceRequest -> Execution -> InferenceResult` and
  the same execution identity/audit/Receipt mechanics as lifecycle execution,
  without using an Envelope or PlanStep as a semantic adapter.
- Effective Internal Inference permissions are resolved by governed runtime
  policy and binding selection, default-deny, before adapter invocation.
- An adapter is eligible only through an explicit inference compatibility
  profile. Incompatibility is detected before a model call.
- Model output remains a structured proposal. Size, schema identity/version,
  parse, schema, caller-policy and provenance validation all precede acceptance.
- Accepted inference facts are durably recorded before the plan can reach a
  ContextProvider. Replay only reads those facts and performs no selection,
  adapter/model/CLI/provider call or fallback.
- Relevance, Need grounding, authority, trust and satisfaction remain separate
  explainable decisions.
- Follow-up is limited by resolution-pass policy and may use only bounded,
  provenance-carrying vocabulary observed in governed inputs or first-pass
  evidence.
- Candidate, provider, pass, inference-attempt, output and time budgets apply to
  the whole resolution request. Processing multiple Needs must not multiply a
  nominal per-request bound into unbounded work.

## Current implementation inventory

- Resolver/contracts/ranking: `src/agentsorch/context/resolution.py`,
  `src/agentsorch/context/ranking.py`.
- Deterministic query planning: `src/agentsorch/context/query/planning.py`.
- Provider boundary: `src/agentsorch/context/retrieval.py`,
  `src/agentsorch/context/providers/`, `src/agentsorch/knowledge/search.py`.
- Lifecycle `ContextNeed`, reuse and projection integration:
  `src/agentsorch/lifecycle/configured.py`.
- Execution contracts/mechanics: `src/agentsorch/lifecycle/runtime.py`,
  `src/agentsorch/lifecycle/definitions.py`, `src/agentsorch/contracts.py`,
  `src/agentsorch/execution/adapters.py`.
- Demand execution audit/replay: `src/agentsorch/lifecycle/state.py`.
- Transitional bootstrap persistence/replay: `src/agentsorch/runtime.py`,
  `src/agentsorch/state.py`.
- Configuration/public exports: `src/agentsorch/configuration.py`,
  `src/agentsorch/__init__.py`, defaults and applicable schemas.

## Risks and failure modes

- planning remains Demand-wide because Need semantics are tunneled only through
  an id/knowledge type or an opaque metadata map;
- a requested/new identifier is accidentally promoted to observed repository
  proof, or an inferred alias is emitted as exact;
- reuse is checked by only one lifecycle caller, allowing other resolver callers
  to perform avoidable planning/provider/model work;
- provider capabilities are copied into candidate proof or broad similarity
  closes a required Need;
- follow-up repeats the first query, consumes unbounded candidate text, or loses
  observed-vocabulary provenance;
- an inference helper becomes a hidden second runtime or bypasses binding,
  permission, timeout, cancellation, Receipt or adapter compatibility;
- lifecycle-oriented `CoderInvocation` or `ExecutionResult` is relabeled as an
  inference contract and silently loses semantics;
- current Codex/Copilot adapters inherit repository/user capabilities or are
  treated as compatible without proof;
- accepted inference affects provider retrieval before persistence succeeds;
- replay performs fallback or effectful resolution because only the final query
  plan, not its acceptance facts, was recorded;
- report evolution is written under schema version 2 despite incompatible
  semantics;
- lifecycle-native Envelope execution regresses while extracting shared
  mechanical execution code;
- E2E tests pass through fixture-specific vocabulary or a larger candidate
  budget rather than generic grounding.

## Phased implementation

### P0 — Baseline and PRECHECK

- record branch/base/PR #81 evidence;
- inspect the existing resolver, planner, providers, execution/adapters,
  persistence/replay and relevant tests;
- create this plan and run Architecture Guardian PRECHECK;
- stop before production changes.

Exit gate: PRECHECK is not `FAIL`; every finding is assigned to a later phase or
recorded as a blocker.

### P0 Architecture Guardian PRECHECK — 2026-08-26

#### Verdict

`PASS WITH FINDINGS`

The plan is safe to enter P1. Approval is phase-gated: the P1 contract decisions
and tests must close the first two findings before execution/adapters or resolver
integration production changes begin.

#### Scope reviewed

Issue #3 exec plan and the current boundaries from lifecycle `ContextNeed` and
resolver planning through provider retrieval, candidate governance, projection,
Execution/Receipt audit and replay. No production diff was reviewed because none
exists.

#### Invariants checked

`AG-01`, `AG-02`, `AG-04`, `AG-05`, `AG-08`, `AG-09`, `AG-10`, `AG-11`,
`AG-13`, `AG-14`, `AG-16`, `AG-17`, `AG-19`, `AG-20`.

#### Findings

1. **MAJOR — Need semantics are not yet a sufficient explicit planning input.**
   `ContextResolutionRequirement` in
   `src/agentsorch/context/resolution.py` carries id/type/required plus opaque
   derivation/provenance, while `_build_context_query_from_inputs(...)` still
   starts from Demand-wide text/state inputs. `ContextNeed` v2 in
   `src/agentsorch/lifecycle/configured.py` likewise has no first-class bounded
   subject/question/reference fields. This threatens `AG-09`, `AG-17` and
   `AG-20`. P1 must select an explicit lossless/versioned Need-to-planning input
   and prove old-reader/round-trip behavior before P2 production changes.
2. **MAJOR — existing Execution mechanics do not yet expose a shared neutral
   seam.** `CoderAdapter.build_invocation(...)` in
   `src/agentsorch/execution/adapters.py` requires `PlanStep`, while
   `DemandRepository.write_execution_envelope_audit(...)` and
   `write_execution_result_audit(...)` in `src/agentsorch/lifecycle/state.py`
   assume lifecycle Envelope/result shapes. A casual adapter would either fake a
   PlanStep or create a second runtime, threatening `AG-05`, `AG-08`, `AG-13`
   and ADR 0028. P1/P3 must identify and test the smallest mechanical shared
   contract below both semantic request types before integrating inference.
3. **MAJOR — lifecycle resolver consumption currently lacks the required full
   pre-consumption persistence boundary.**
   `ConfiguredLifecycleRuntime._resolve_need_with_context_resolver(...)` returns
   a report whose selected evidence is consumed by `_resolve_context(...)`, but
   the lifecycle path does not first persist the versioned resolution report and
   accepted-plan facts. Bootstrap `RunStore.write_context_resolution(...)`
   persists only after resolution has already completed. This threatens
   `AG-04` and `AG-13`. P4/P7 must make persistence success a prerequisite to
   provider/downstream consumption and prove ordering with spies/failure tests.
4. **MINOR — current targeted retrieval is bounded but not yet evidence-grounded.**
   `ContextResolver._targeted_retrieve(...)` currently sets
   `focused_query = query`, so it repeats the initial plan instead of deriving a
   pass-indexed plan from bounded observed evidence. P6 already owns the minimal
   correction and must preserve request-global budgets (`AG-09`, `AG-10`).
5. **MINOR — issue state is operationally inconsistent with the requested
   implementation.** GitHub reports #3 as closed, while accepted ADR 0028 and
   the explicit user instruction authorize its implementation. This is not an
   architecture blocker, but PR text must not use `Closes #3` unless repository
   issue-state intent is reconciled.

#### Missing regression proof

The AC table supplies the required plan, but P1 must make these tests concrete
before their corresponding production phases: semantic round-trip/version
compatibility; no synthetic PlanStep; no second execution/event path;
persistence-before-provider ordering; replay zero-effects; and global budget
enforcement across multiple Needs.

#### Scope drift

None in the proposed phases. Benchmark 006, Projection v3/Solr tuning,
automatic model routing, vendor adapter duplication and Slice 03 are explicitly
excluded.

#### Minimal next action

P1 only: write contract/compatibility characterization tests and resolve the two
open contract seams. Do not yet integrate a concrete model adapter or change the
resolver/provider execution flow.

### P1 — Contract and compatibility characterization

- add focused tests for the existing public/persisted shapes and forbidden
  semantic collapses;
- define the minimum Need planning input, accepted plan/provenance, strategy
  selection, inference request/result, validation outcome and audit fact shapes;
- decide schema evolution explicitly, including prior readers/upcasters and
  semantic round-trip tests where persisted/public shapes change;
- keep lifecycle Need derivation and provider compilation unchanged.

Exit gate: contracts and versioning are reviewable independently; no model,
provider or E2E execution is needed.

#### P1 completion record — 2026-08-26

Status: `PASS`.

- `ContextNeed` v2 remains the lossless compatibility/read shape used by the
  current lifecycle derivation path. `ContextNeed` v3 requires a typed
  `semantics` containing only subject, question/objective, governed scope and
  satisfaction requirements. A v2 mapping is never upcast to v3 by
  interpreting opaque derivation/provenance.
- `QueryPlanningInput` v1 owns pass-specific governed refs, requested
  identifiers, explicit references, observed signals, prior-pass evidence refs
  and `pass_index`; no observed or inferred planning state is written into the
  Need.
- `ContextResolutionRequirement` carries stable Need semantics unchanged and
  uses its explicit satisfaction requirements. Existing v2 requirements
  continue through the prior resolver-owned defaults.
- `ContextQueryPlan` v1 records an accepted provider-independent query,
  explicit strategy selection and one typed `ContextQuerySignalProvenance` per
  legacy `QuerySignal`. Requested, explicit, governed, observed and inferred
  knowledge remain distinct without redefining legacy `origin`. Signal origin,
  grounding status and grounding evidence are separate. Requested identifiers
  and explicit references may be grounded only by explicit evidence while
  retaining their originating knowledge kind. A planner-inferred alias begins
  ungrounded and semantic, but may become grounded (and exact or semantic) only
  with an explicit evidence reference while retaining its
  `planner_inferred_alias` provenance.
- `InferenceRequest`, `InferenceResult`, `InferenceValidationOutcome` and
  `InferenceAuditFacts` are distinct v1 contracts. Request/result JSON-like
  inputs are recursively snapshotted and each `to_mapping()` returns an
  independent mutable projection. The contracts contain no lifecycle
  progression authority, execution implementation or persistence path.
- `MechanicalInvocation` is a structural internal protocol limited to process
  transport fields. The existing `CoderInvocation` satisfies it without
  becoming a canonical contract; `_run_process(...)` is the only current
  execution-code consumer changed in P1.
- Current lifecycle Need derivation, `ContextResolver` execution, provider
  compilation/execution, adapter compatibility, Execution/Receipt persistence
  and replay behavior remain unchanged for P2/P3/P4.

Focused evidence:

```text
pytest focused P1/contract/resolver/executor/lifecycle suites: 173 passed
ruff check src tests: PASS
mypy src/agentsorch: PASS
python3 scripts/verify_repository_guidance.py: PASS
git diff --check: PASS
```

#### Architecture Guardian P1 REVIEW — 2026-08-27

Verdict: `PASS`.

Scope reviewed: the complete P1 contract/schema/test diff through commit
`03228bea4b26246f3d6e0c990c0744df4e0de1a9` plus the final independent-review
correction for requested/reference origin-grounding independence. No model,
provider, planner behavior, resolver execution, Execution/Receipt persistence
or replay implementation was introduced.

Invariants checked: `AG-01`, `AG-02`, `AG-03`, `AG-04`, `AG-05`, `AG-08`, `AG-09`,
`AG-10`, `AG-11`, `AG-13`, `AG-14`, `AG-16`, `AG-17`, `AG-19`, `AG-20`.

Findings: none. The independent-review findings are closed: stable Need
semantics and pass-specific planning input are separate; accepted signal origin,
grounding and grounding evidence are typed independently of legacy
`QuerySignal.origin`; grounding requested identifiers, explicit references or
inferred aliases preserves their originating knowledge kind; inference
request/result mappings are stable snapshots; and Python/schema/index
representations are synchronized. No P1 scope drift was found.

Schema/cardinality note: JSON Schema validates the `signal_provenance` item
shape and grounding conditions; the Python v1 reader additionally enforces the
one-to-one ordered cardinality against `query.signals`, which JSON Schema
2020-12 cannot express across sibling arrays.

Missing proof intentionally assigned to later phases: deterministic Need-driven
planning behavior (P2); governed selection, explicit adapter compatibility and
effective permission projection through the existing Execution/Receipt runtime
(P3); persistence-before-consumption and replay zero-effects (P4). These are not
implemented or claimed by P1.

Minimal next action: P2 only, using the v3 Need input and v1 query-plan contract
to build the deterministic harness without provider or inference execution.

### P2 — Need-driven deterministic planning harness

- put the existing deterministic planner behind the replaceable strategy
  contract;
- derive each plan only from the supplied Need plus allowed governed signals;
- preserve requested, explicit/governed, observed and inferred origins;
- keep direct references structural and provider syntax absent;
- enforce request-global planning/signal budgets across all Needs;
- prove identical inputs/config produce identical accepted plans.

Exit gate: deterministic fixtures cover novel requested identifiers and generic
Need wording without calling providers, executors or inference.

#### P2 completion record — 2026-08-27

Status: `PASS`.

- `QueryPlanningStrategyProtocol` is the minimal provider-independent strategy
  seam. `DeterministicQueryPlanningStrategy` is the only implementation in P2
  and delegates semantic candidate extraction/ranking to the existing
  `plan_query_terms(...)`; the legacy resolver path remains unchanged.
- The strategy accepts only `QueryPlanningInput`. Need subject,
  question/objective and governed scope remain lifecycle-derived inputs;
  Demand, lifecycle state, providers, executors and adapters are absent from
  the strategy API.
- Requested identifiers and explicit references are emitted as exact/reference
  structural signals. Observed repository identifiers are exact and grounded;
  deterministic expansions remain semantic and ungrounded. Every accepted
  `QuerySignal` has one ordered `ContextQuerySignalProvenance` sidecar.
- Origin and grounding remain independent when an observed signal confirms a
  requested identifier: the requested origin is retained and the actual
  evidence ref/pass supplies grounding.
- `plan_many(...)` divides one `max_query_signals` budget across the complete
  input batch before invoking the existing planner. Accepted signals across
  Needs cannot silently receive the full budget per Need.
- Plan id, input digest, signal/reference ordering and provenance are derived
  only from canonical input mappings, deterministic strategy configuration,
  planner policy and explicit batch allocation. No time, randomness or ambient
  repository state is consulted.
- Explicit references use an unbound structural `ContextReference`; no backend
  compiler syntax or ranking policy is generated. Translation is fail-closed
  for this P2 strategy so planning performs no translator/provider side effect.
- No resolver/provider execution, Internal Inference, adapter change, lifecycle
  transition, canonical-state mutation, persistence/replay integration or
  Slice 03 change is included.

Focused evidence:

```text
pytest tests/test_issue03_p2_deterministic_planning.py: 11 passed
focused P2/P1/planner/resolver/lifecycle regressions: 221 passed, 1 deselected
ruff check src tests: PASS
mypy src/agentsorch: PASS
python3 scripts/verify_repository_guidance.py: PASS
git diff --check: PASS
python -m build: PASS
```

The deselected public-facade digest assertion is a pre-P2 baseline mismatch:
approved P1 HEAD exports 165 names while the unchanged assertion still expects
151. P2 preserves the facade and does not modify that test or export set.

#### Architecture Guardian P2 REVIEW — 2026-08-27

Verdict: `PASS`.

Scope reviewed: the P2-only deterministic strategy, generic harness and this
completion/AC evidence. The existing resolver/provider path and all P3+
boundaries are unchanged.

Invariants checked: `AG-01`, `AG-02`, `AG-03`, `AG-04`, `AG-05`, `AG-08`,
`AG-09`, `AG-10`, `AG-13`, `AG-16`, `AG-17`, `AG-19`, `AG-20`.

Findings: none. The strategy is Need-driven, provider-independent, bounded and
deterministic; typed provenance remains separate from legacy origin; inferred
terms gain no structural authority; and the negative harness proves zero
provider, adapter, subprocess, lifecycle-transition or state-reducer calls.

Missing proof intentionally assigned to later phases: resolver/provider
integration, Internal Inference execution, accepted-plan persistence/replay and
targeted follow-up. No P2 scope drift was found.

Minimal next action: P3 only, without connecting provider execution or changing
the lifecycle-native execution path.

#### P2 independent findings closure — 2026-08-27

Status: `PASS`.

- Accepted-signal deduplication now uses normalized literal plus query modality.
  Equivalent signals within one modality still collapse, while an exact
  requested identifier and a structural explicit reference with the same
  literal both remain accepted with distinct ordered provenance.
- `plan_many(...)` fails closed before planning when the request-global signal
  budget cannot allocate at least one signal to every supplied Need. The limit
  remains global and unchanged; no later Need receives an accepted empty plan
  as an artifact of tuple order.

Focused evidence:

```text
pytest tests/test_issue03_p2_deterministic_planning.py: 13 passed
focused P1/P2/planner/resolver/lifecycle/architecture regressions: 143 passed, 1 deselected
ruff check src tests: PASS
mypy src/agentsorch: PASS
python3 scripts/verify_repository_guidance.py: PASS
git diff --check: PASS
```

Architecture Guardian P2 REVIEW: `PASS`. No P3 behavior, provider execution,
Internal Inference, adapter integration, Slice 03 or Benchmark 006 work is part
of this correction.

### P3 — Shared governed Internal Inference boundary

- implement `InferenceRequest`/`InferenceResult` as contracts distinct from
  PlanStep, Envelope, ExecutionResult and raw adapter output;
- reuse/extract only the minimum execution identity, selection, invocation,
  timeout/cancellation and Receipt mechanics below lifecycle and inference
  request types;
- make binding, executor and adapter roles explicit without a new registry;
- add explicit adapter compatibility and fail-closed default-deny permission
  projection;
- use injectable deterministic compatible adapters/fakes for the Harness before
  certifying any concrete CLI.

Exit gate: two compatible fake adapters preserve equivalent structured
semantics; an incompatible adapter produces zero model/process calls; lifecycle
Envelope tests remain unchanged and green.

#### P3 completion record — 2026-08-27

Status: `PASS`.

- `GovernedExecutionRuntime` is the shared execution boundary. Both canonical
  lifecycle runtime paths now delegate their unchanged
  `ExecutionContextEnvelope -> ExecutionResult` call through it, and Internal
  Inference enters separately as `InferenceRequest -> Execution ->
  InferenceResult`.
- `allocate_execution(...)` is the single stable Execution identity primitive
  used by lifecycle and inference. Lifecycle execution mappings and ids remain
  compatible; inference adds only request/correlation and selected execution
  facts to its non-lifecycle scope.
- The runtime consumes the existing `ExecutionPolicy` shape for explicit
  required `CapabilityBinding` selection. A separate runtime-owned
  `InferenceExecutionPolicy` pins executor, model, compatibility profile,
  permission grants and model-provider transport. The request can declare
  bounds but cannot grant effective permissions.
- `CapabilityBinding`, `CoderDefinition` executor configuration and the
  injected Adapter remain separate inputs. There is no registry, discovery,
  cheapest/quota routing or default-model inheritance.
- `InferenceAdapterCompatibility` must be present and prove the selected
  profile, structured output, supported grants and enforceable denials before
  invocation construction. Existing Codex/Copilot adapters remain uncertified
  and fail closed before build/run/process work.
- `InferenceInvocation` implements the P1 `MechanicalInvocation` seam without
  PlanStep, Stage, Gate, outcome, transition or artifact authority. It receives
  only the explicitly selected command/model, canonical bounded prompt,
  workspace process boundary, timeout and runtime-resolved permissions; coder
  defaults and environment are not inherited.
- Permissions are partitioned across the complete Internal Inference permission
  set and default-deny. `workspace_read` requires request, policy and adapter
  support. Model-provider transport is represented separately from direct
  web/tool permission.
- The default-deny path now executes from an ephemeral scratch directory rather
  than the repository. A repository workspace or descendant scope is admitted
  only when `workspace_read` is granted, runtime policy allowlists it and the
  caller supplies that exact scope; missing, external or unrequested scopes
  fail before adapter work.
- Internal Inference opts out of ambient process-environment inheritance. The
  runtime projects only executor environment entries named by the inference
  policy, while lifecycle `CoderInvocation` retains its legacy inheritance
  default. Environment values are not included in Execution identity.
- Optional cancellation is runtime-owned and projected onto the existing
  mechanical `cancel_file` seam. Its control file must remain outside the
  repository, does not grant inference permissions, and remains optional;
  request timeout continues to bound the same shared process loop.
- P3 performs only strict JSON-object normalization from raw `CoderResult` into
  immutable `InferenceResult`. Raw stdout/stderr/final_message are not the
  result and do not flow into structured semantics. Full size/schema/policy/
  provenance acceptance, persistence-before-consumption, Receipt persistence
  and replay remain P4 work.

Focused evidence:

```text
pytest tests/test_issue03_p3_governed_inference.py: 13 passed
focused P1/P2/P3/lifecycle/executor/architecture regressions: 347 passed
ruff check src tests: PASS
mypy src/agentsorch: PASS
python3 scripts/verify_repository_guidance.py: PASS
git diff --check: PASS
```

The deselected public-facade digest assertion remains the pre-P2 baseline
mismatch recorded above. P3 does not modify the top-level facade.

#### Architecture Guardian P3 REVIEW — 2026-08-27

Verdict: `PASS`.

Scope reviewed: the shared governed execution extraction, lifecycle delegation,
Internal Inference selection/permission/compatibility/normalization boundary,
generic fake-adapter harness and this completion evidence.

Invariants checked: `AG-01`, `AG-03`, `AG-04`, `AG-05`, `AG-08`, `AG-13`,
`AG-14`, `AG-17`, `AG-19`, `AG-20`.

Findings: none. `InferenceRequest` is never converted into a PlanStep or
Envelope; lifecycle execution retains its Envelope/ExecutionResult semantics;
the shared mechanical invocation has no lifecycle authority; incompatible or
under-enforcing adapters fail before invocation/model work; and no provider,
state mutation, event stream, persistence/replay or resolver integration was
introduced.

Missing proof intentionally assigned to P4: durable request/result/Receipt and
validation facts, persistence-before-consumption, full ordered validation and
replay zero-effects. No P3 scope drift was found.

Minimal next action: P4 only, extending existing execution/audit persistence
without connecting provider execution before accepted facts are durable.

#### Architecture Guardian P3 findings-closure REVIEW — 2026-08-27

Verdict: `PASS`.

Scope reviewed: only the independent P3 corrections for inference workspace
isolation, process-environment isolation and runtime-owned cancellation, plus
their fake/mechanical regression harness and completion evidence.

Invariants checked: `AG-05`, `AG-08`, `AG-14`, `AG-17`, `AG-19`, `AG-20`.

Findings: none. Denied workspace read now selects a cleaned ephemeral cwd;
granted read requires an exact policy-allowlisted repository scope. Internal
Inference explicitly disables ambient environment inheritance and receives
only allowlisted values from the selected executor configuration, while the
lifecycle invocation compatibility default remains unchanged. Optional
cancellation is supplied by the governed runtime, stays outside the repository,
and reuses the existing bounded process loop without adding request, PlanStep
or lifecycle authority.

Missing regression proof: none for these three P3 findings. P4 still owns only
the previously recorded persistence-before-consumption, full validation and
replay zero-effects proofs.

Scope drift: none. No Context Resolver/provider connection, concrete inference
adapter certification, persistence/replay, second runtime, Benchmark 006 or
Slice 03 change was introduced. The unrelated pre-existing modification under
`scripts/part10_local_validation/run.sh` was not touched or reviewed.

Minimal next action: stop at the P3 boundary. P4 may begin only under a separate
explicit instruction.

### P4 — Validation, persistence ordering and replay

- normalize bounded adapter output into `InferenceResult`;
- validate output size, schema id/version, structured parse, schema,
  caller-owned policy and provenance/correlation in order;
- persist request/config/binding digests, safe identities, Execution/Receipt
  refs, result digest, validation outcome, accepted proposal and bounded
  attempt/fallback facts before returning an accepted proposal;
- persist every accepted query plan before provider consumption, including a
  deterministic plan or a deterministic fallback accepted after a recorded
  inference skip/failure;
- extend the existing Demand execution/audit persistence and replay path rather
  than creating inference storage/event ownership beside it;
- make persistence failure prevent downstream consumption.

Exit gate: replay reproduces accepted/skipped/failed/fallback facts with zero
binding, selection, adapter/CLI/model/provider/fallback work.

#### P4 completion record — 2026-08-27

Status: `PASS`.

- `InferenceValidationOutcome` and `InferenceAuditFacts` retain their frozen v1
  shapes. Their explicit v2 successors add the ordered bounded-output and
  declared-schema checks plus safe binding/executor/model and correlation refs;
  v1 readers do not manufacture facts absent from v1.
- `GovernedExecutionRuntime.execute_inference_and_persist(...)` exposes a
  proposal only through `GovernedInferenceOutcome`, after bounded output,
  declared schema, structured parse, JSON Schema, caller policy and provenance
  checks all pass and the Demand-owned audit store completes.
- Rejected, failed and runtime-owned skipped inference facts are committed with
  no accepted proposal. A valid proposal whose persistence fails is never
  returned as downstream-eligible.
- `DemandRepository` extends the existing run `executions/results/receipts`
  audit layout. Validation and accepted-proposal components are written before
  the existing Receipt path; the Receipt is written last as the commit marker.
  No Demand event, aggregate, repository, scheduler or Receipt model was added.
- Persisted request facts omit bounded input content and prompt/audit metadata;
  Execution/Receipt facts retain digests, safe selection identities, resolved
  permission facts and environment variable names, never values or ambient
  environment.
- `replay_inference(...)` reconstructs only a committed Receipt and its
  digest-checked result, validation, audit and proposal components. It receives
  no binding, executor, adapter, model, fallback, provider or workspace scope.
- `persist_context_query_plan(...)` returns a `PersistedContextQueryPlan` only
  after atomic write plus read-back validation. Deterministic,
  Internal-Inference and deterministic-fallback provenance use the same
  provider-independent durability boundary; no provider is connected in P4.
- Persistence accepts a normalized result only while the same runtime instance
  retains its internal `_ExecutedInferenceFacts` snapshot. The snapshot binds
  request, allocated Execution, result and selected runtime configuration
  digests; fabricated or replaced results fail before any Receipt/proposal.
- Caller-policy version/fingerprint is explicit, safe audit data and is part of
  `effective_config_digest`; callable implementation and secrets remain absent.
- Deterministic fallback writes the exact correlated `ContextQueryPlan` before
  the inference Receipt commit marker. The v2 audit retains its plan ref, and
  replay discovers that plan without strategy execution. Standalone
  deterministic plans remain independent; inference-backed plans must resolve
  committed accepted/fallback facts before downstream eligibility.

Focused evidence:

```text
pytest tests/test_issue03_p4_inference_persistence.py: 21 passed
focused P1/P2/P3/P4/lifecycle/executor/audit regressions: 351 passed
architecture/repository contract regressions: 18 passed
ruff check src tests: PASS
mypy src/agentsorch: PASS
python3 scripts/verify_repository_guidance.py: PASS
git diff --check: PASS
python -m build: PASS
```

#### Architecture Guardian P4 REVIEW — 2026-08-27

Verdict: `PASS`.

Scope reviewed: ordered Internal Inference acceptance, Demand-owned
Execution/Receipt audit persistence, provider-independent ContextQueryPlan
durability, effect-free replay, v2 contract successors and the P4 deterministic
fake harness.

Invariants checked: `AG-03`, `AG-04`, `AG-05`, `AG-08`, `AG-13`, `AG-14`,
`AG-17`, `AG-19`, `AG-20`.

Findings: none. Raw adapter success remains only an `InferenceResult`; all six
acceptance checks are fail-closed and later checks remain `not_run` after an
earlier failure. The existing Demand run audit owns the facts and writes its
Receipt commit marker last. Replay accepts no executable selection or provider
inputs, and deterministic fallback replay loads the persisted plan instead of
calling the strategy again.

Missing regression proof: none for P4. Provider consumption of the durable plan
wrapper remains intentionally unconnected until P6; resolver evaluation,
candidate ranking, grounding and satisfaction remain P5/P6 scope.

Scope drift: none. No provider retrieval, real adapter certification, second
runtime/repository/event stream/Receipt model, Slice 03, Benchmark 006 tuning or
ADR 0029 `ValidationTool`/`ValidationEvidence` taxonomy was introduced.

Minimal next action: stop at P4. P5 may begin only under a separate explicit
instruction.

#### Architecture Guardian P4 findings-closure REVIEW — 2026-08-27

Verdict: `PASS`.

Scope reviewed: only the independent P4 corrections for governed Execution
origin proof, durable fallback-plan linkage, inference-backed plan provenance
and explicit caller-policy semantic fingerprinting, plus their v2 schema and
negative harness.

Invariants checked: `AG-03`, `AG-04`, `AG-05`, `AG-08`, `AG-13`, `AG-14`,
`AG-17`, `AG-19`, `AG-20`.

Findings: none. The runtime-owned execution snapshot is internal mechanical
proof rather than a new aggregate; direct/fabricated results cannot reach the
Receipt boundary. Deterministic fallback persists the exact correlated plan
before the existing Receipt commit marker, and replay reconstructs it from the
persisted ref with zero strategy/provider/executor work. Internal-Inference and
fallback plan durability rejects fabricated/unresolvable inference refs.
Caller-policy version/fingerprint changes the effective configuration digest
without persisting or introspecting the validator implementation.

Missing regression proof: none for these P4 findings.

Scope drift: none. No provider retrieval, resolver integration, targeted
follow-up, ranking/satisfaction change, second runtime/event path, Slice 03,
Benchmark 006 execution/tuning or ADR 0029 implementation was introduced.

Minimal next action: stop at P4. P5 remains blocked until a separate explicit
instruction.

### P5 — Incremental resolver pipeline evolution

- make reusable governed evidence an explicit resolver input/evaluation phase;
- plan and resolve only still-unmet Need portions;
- apply provider/candidate/pass budgets globally across the request rather than
  restarting full budgets independently for every Need;
- preserve direct-reference-before-discovery behavior and provider eligibility;
- keep candidate normalization/dedup and universal `EvidenceCandidate` output;
- evolve candidate-by-Need evaluation so relevance, grounding, authority, trust
  and satisfaction remain separately auditable;
- keep unresolved required/optional semantics explicit.

Exit gate: the same `ContextResolver` handles reuse through final selection and
satisfaction; no optional inference/provider call occurs for already-satisfied
Needs.

#### P5 implementation record — 2026-08-27

- `ContextResolutionInput` now accepts precomputed `ContextQueryPlan`s and
  reusable governed `EvidenceCandidate`s as explicit additive inputs. Supplying
  either selects the native Need-driven path in the existing `ContextResolver`;
  bootstrap and prior lifecycle-neutral calls remain on the isolated legacy
  adapter/path.
- Reuse is normalized, ranked, evaluated and selected before repository-hint
  discovery, manifest loading or any provider effect. Only missing requirements
  with a matching precomputed plan enter reference/discovery retrieval.
- Candidate × Need decisions now expose separate relevance, grounding,
  authority eligibility, trust eligibility, evidence compatibility, capability
  compatibility and final satisfaction. Provider alignment is scoped to the
  Need whose request produced it; ungrounded requested identifiers require an
  actual candidate observation.
- One request-global ledger bounds provider calls, cumulative per-provider and
  total candidate admission, selected candidate output and relationship nodes.
  Exhaustion is diagnostic and leaves remaining Needs unresolved.
- Direct references remain structural and precede discovery. Their failures are
  retained per Need even when policy permits discovery fallback. The existing
  repeated-query targeted behavior remains only as an explicitly reported,
  bounded compatibility path; no observed-vocabulary follow-up was added.
- `ContextResolutionReport` v2 gained only additive/optional schema fields under
  `need_resolution`; lifecycle consequences remain outside the report.

P5 focused Engineering Harness (`tests/test_context_resolution_issue03.py`):

| Scenario | Proof | Status |
|---|---|---|
| A reuse satisfies all | zero provider/planner/subprocess effect; reuse provenance | passed |
| B partial reuse | only unmet Need reaches retrieval | passed |
| C cross-Need false coverage | A-scoped alignment cannot satisfy B | passed |
| D requested identifier | generic evidence remains insufficiently grounded | passed |
| E direct reference | reference first; failure survives discovery | passed |
| F provider replacement | satisfaction stable; provider provenance changes only | passed |
| G global budgets | provider calls, admission and output do not multiply by Need | passed |
| H network/cross-repo denial | zero external call; typed reason preserved | passed |
| I relationship grounding | grounding contribution plus global node/capability bounds | passed |
| J bootstrap regression | `resolve(...)` keeps legacy Demand query/provider fields | passed |

P5 focused result: 19 passed. P1-P4 plus architecture/package regression result:
81 passed. Resolver/provider/LocalSemantic/Solr regression result: 176 passed.
The package-boundary suite exposed and corrected a pre-existing P1-P4 golden
that still counted the public API before the 14 already-approved issue #3
exports; P5 itself adds no public export.

Required repository gates after the final P5 diff: `ruff`, `mypy`, diff-check,
build and repository guidance passed; the complete suite passed with 977 tests
and 2 skips; branch coverage passed at 85.02% against the 70% threshold. The
Benchmark 006 harness was not executed.

#### Architecture Guardian P5 REVIEW — 2026-08-27

Verdict: `PASS`.

Scope reviewed: only the existing `ContextResolver` native Need-driven input,
reuse/evaluation/retrieval sequence, request-global ledger, candidate × Need
decisions, additive report/schema fields, compatibility regression and P5
documentation.

Invariants checked: `AG-03`, `AG-04`, `AG-05`, `AG-08`, `AG-13`, `AG-14`,
`AG-17`, `AG-19`, `AG-20`.

Findings: none after closure. Review hardened semantic candidate identity across
provider composition, rejected a native invocation without any Need, and made
the empty legacy `query_plan` compatibility shape conditional on the additive
native diagnostics. Reuse and provider output use the same resolver semantics;
retrieval alignment remains scoped to its originating Need; budget exhaustion
cannot create satisfaction; and provider output remains proposal/evidence only.

Missing regression proof: none for P5. Lifecycle consumption and Envelope
consequences remain intentionally absent until P7; evidence-grounded observed-
vocabulary follow-up and strategy integration remain P6 scope.

Scope drift: none. No parallel resolver, ContextNeed derivation, internal
inference/LLM call, subprocess, provider-specific candidate, lifecycle mutation,
real inference-adapter certification, Slice 03, Benchmark 006 harness/tuning or
ADR 0029 implementation was introduced.

Minimal next action: stop at P5. P6 may begin only under a separate explicit
instruction.

An independent review subsequently superseded this initial local verdict with
`PASS WITH FINDINGS`: retrieval membership was still accepted as grounding, an
unobserved requested identifier short-circuited independent grounding,
relationship expansion did not retain Need causality, reuse shared one
synthetic provider quota, and raw plans could reach providers without the P4
durability proof.

#### P5 independent findings closure — 2026-08-27

- retrieval membership now affects only Need-scoped retrieval provenance and
  relevance/alignment; grounding requires observed evidence, explicit reference,
  Need-causal relationship evidence or bounded coherent query support;
- all valid grounding sources are evaluated before an unobserved requested
  identifier is reported, so a separately grounded repository signal can satisfy
  grounding without changing the requested identifier's provenance;
- relationship-expanded candidates inherit only the originating candidate's
  Need causality; relationship type/capability alone cannot cross-satisfy another
  Need and the existing global depth/node/cycle/call budgets remain unchanged;
- governed reuse is admitted directly against the request-global candidate/output
  budgets, retains each candidate's provider/source provenance and is no longer
  charged to a synthetic per-provider quota;
- `ContextResolutionInput` accepts the canonical P4 persisted-plan proof through
  a neutral read-only protocol. Provider consumption requires the actual
  `PersistedContextQueryPlan` wrapper with an intact digest; a raw plan or
  fabricated raw internal-inference lineage yields zero provider calls.

Focused findings proof (`tests/test_context_resolution_issue03.py`): 26 passed.
P1-P4 plus architecture/package contracts: 81 passed. Resolver/provider/
LocalSemantic/Solr regressions: 183 passed. Full suite: 984 passed, 2 skipped.
Branch coverage: 85.02%. `ruff`, `mypy`, diff-check, build and repository
guidance all passed. No Benchmark 006 operational run/tuning was performed.

#### Architecture Guardian P5 findings-closure REVIEW — 2026-08-27

Verdict: `PASS`.

Scope reviewed: only the five independent P5 corrections in resolver grounding,
relationship causality, reuse admission, persisted-plan provider eligibility,
their generic regressions and descriptive documentation.

Invariants checked: `AG-03`, `AG-04`, `AG-05`, `AG-09`, `AG-10`, `AG-13`,
`AG-17`, `AG-19`, `AG-20`.

Findings: none after closure. Retrieval provenance, relevance, grounding,
authority and satisfaction remain distinct. Requested provenance is immutable;
relationships remain Need-causal; reuse preserves provenance under the global
ledger; and the existing P4 `PersistedContextQueryPlan` remains the sole
downstream-eligibility carrier accepted before a provider effect.

Missing regression proof: none for the five P5 findings. Existing P4 replay
tests continue to prove zero adapter/provider/process work while reconstructing
the same persisted plan. Lifecycle consumption and Envelope consequences remain
P7 scope.

Scope drift: none. No LLM/hybrid selection, observed-vocabulary follow-up,
inference orchestration, lifecycle mutation, Slice 03, real adapter
certification, Benchmark 006 operational execution/tuning or ADR 0029 work was
introduced.

Minimal next action: stop after the P5 findings closure. P6 requires a separate
explicit instruction.

### P6 — Bounded evidence-grounded follow-up and strategy integration

- build follow-up planning input from the unmet Need and bounded first-pass
  observed evidence/diagnostics;
- preserve observed-versus-inferred provenance and pass index;
- enforce total pass/output/attempt/time budgets;
- integrate deterministic, LLM-assisted and hybrid selection/fallback;
- enforce the persistence-before-provider-call boundary for every accepted plan.

Exit gate: invalid/unpersisted inference cannot cause retrieval, and follow-up
stops deterministically at policy bounds.

#### P6 completion — 2026-08-27

P6 is complete and stops before P7. `ContextResolutionInput` can opt into one
request-scoped follow-up policy and the existing Resolver targets only Needs
that remain unmet after reuse/reference/discovery. It admits a bounded set of
source-native identifiers only from actual Need-causal `EvidenceCandidate`
facts, retains candidate/provider evidence refs and pass indices, and copies the
same lifecycle-owned `QueryPlanningInput` without rewriting requested
identifiers or deriving new Need semantics.

`GovernedQueryPlanningCoordinator` implements deterministic, LLM-assisted and
hybrid composition behind the existing strategy boundary. Optional inference
uses the P3 `GovernedExecutionRuntime` with explicit binding/executor/model and
the P4 ordered validation/audit boundary. Accepted inference plans and
deterministic fallbacks are durable and replay-verified before targeted
retrieval. Pre-execution unavailability records an explicit deterministic
selection/fallback in the durable plan without fabricating execution facts via
`record_skipped_inference`. A rejected inference with allowed fallback uses the
atomic P4 fallback commit and linked plan ref. Invalid/unpersisted plans produce
zero targeted provider effects.

Passes are allocated globally across Needs. Observations per pass, total new
planning signals and inference attempts are additionally cumulative and bounded;
the existing provider/candidate/output/relationship ledger is unchanged. The
native path stops on satisfaction, no new grounded observation, no useful new
signal, pass/budget exhaustion or typed planning/policy failure. The unchanged
same-query targeted path remains bootstrap compatibility only when P6 is not
enabled.

Validation evidence: 23 P6 focused tests passed; 262 P1-P6 plus resolver,
provider, LocalSemantic, Solr, architecture and package regressions passed;
the final repository suite passed with `1003 passed, 2 skipped` while
`tests/test_benchmark_006.py` was explicitly excluded and no Benchmark 006
runner/preparation/measurement was executed. Branch coverage is `85.05%`.
Ruff, mypy, build, repository guidance and diff-check passed.

Architecture Guardian P6 REVIEW: `PASS`. Checked `AG-02`, `AG-03`, `AG-04`,
`AG-05`, `AG-08`, `AG-09`, `AG-10`, `AG-13`, `AG-14`, `AG-17` and `AG-20`.
No lifecycle/Envelope authority moved into the Resolver; provider/inference
output remains evidence/proposal; provenance and false-coverage boundaries are
preserved; replay is effect-free; and no P7, Slice 03, ADR 0029, budget increase,
provider syntax, real-adapter certification or Benchmark 006 work entered the
diff.

#### P6 independent findings closure — 2026-08-28

The approved P6 design remains unchanged and the three independent findings are
closed without entering P7. Follow-up strategy selection now owns a stable
reason-specific `inference_fallback_on` policy. The actual normalized
`fallback_cause` is committed in the durable fallback plan, while denied skips
retain the normalized stop cause in P6 resolution facts. Timeout/cancellation
are classified from `InferenceResult.status`; binding, executor/model,
permission, invocation and isolation invariant failures remain fail-closed and
are not relabeled as availability. Conditional fallback no longer has a generic
boolean runtime path.

Repository observation now requires a supported symbol nomination plus the
same identifier in bounded candidate source content, and preserves the
candidate `source_ref` and evidence pass. Uncontracted `observed_identifiers`
metadata is ignored. The inference acceptance policy was explicitly advanced
to v2 and rejects proposals whose combined observed terms and semantic aliases
exceed the single `max_new_signals` bound before acceptance.

Regression evidence is in `tests/test_issue03_p6_evidence_followup.py`:

- timeout allowed/denied, cancellation and schema-invalid allowed/denied;
- incompatible adapter allowed/denied with zero model work;
- selection/security invariant preservation without availability fallback;
- metadata-only invented/model-echoed identifiers versus source-native proof;
- aggregate proposal budget acceptance/rejection and provider-call ordering.

Compatibility proof in `tests/test_issue03_p1_contracts.py` keeps the prior
boolean-only reader lossless without inventing a reason allowlist. The existing
P4 linked fallback commit, persistence-before-provider boundary, replay
zero-effects, global budgets and false-coverage protections remain unchanged.

Validation evidence: 40 P6 focused tests passed; 311 P1-P6 plus Resolver,
providers, LocalSemantic, Solr, inference/durability, architecture and package
regressions passed with 2 skips; the repository suite passed with `1021 passed,
2 skipped`, excluding exactly `tests/test_benchmark_006.py`. Branch coverage is
`85.07%`. Ruff, mypy, build, repository guidance and diff-check passed. No
Benchmark 006 runner/preparation/measurement was executed.

Architecture Guardian P6 findings-closure REVIEW: `PASS`. The review checked
`AG-02`, `AG-03`, `AG-04`, `AG-05`, `AG-08`, `AG-09`, `AG-10`, `AG-13`,
`AG-14`, `AG-17` and `AG-20`. There are no residual findings or missing
regression proofs for the stated closure. Provider metadata gained no authority,
security/configuration failures retained fail-closed behavior, persisted facts
remain replay-safe, all existing budgets are unchanged and no scope drift into
P7, lifecycle/Envelope, Slice 03, real-adapter certification or Benchmark 006
entered the diff.

#### P6 final residual findings closure — 2026-08-28

The two final residual findings are closed without changing the approved P6
design. Caller-owned inference-attempt budget exhaustion is now the typed,
schema-backed cause `inference_attempt_budget_exhausted`; it is distinct from
runtime/model/binding availability, never starts an N+1 inference attempt and
uses deterministic fallback only when the exact cause appears in
`inference_fallback_on`. A two-Need regression fixes the global attempt limit at
one, proves that Need A consumes it, and proves both the allowed durable fallback
and denied normalized stop paths for Need B with exactly one adapter/model call.

The Draft 2020-12 query-plan schema now enforces the same membership invariant
as Python: every non-null `fallback_cause` must be contained in
`inference_fallback_on`. The required `timed_out` mismatch is rejected by both
contracts; the matching allowlist passes both contracts and round-trips without
loss. The prior boolean-only mapping still reads as an empty reason policy and
does not invent fallback authority.

Validation evidence: 42 P6 focused tests passed; 346 P1-P6 plus Resolver,
providers, LocalSemantic, Solr, inference/durability, architecture and package
regressions passed with 2 skips; the repository suite and branch-coverage suite
each passed with `1024 passed, 2 skipped`, excluding exactly
`tests/test_benchmark_006.py`. Branch coverage is `85.08%`. Ruff, mypy, build,
repository guidance and diff-check passed. No Benchmark 006 runner,
preparation or measurement was executed.

Architecture Guardian P6 final-residual REVIEW: `PASS`. The review checked
`AG-02`, `AG-03`, `AG-04`, `AG-05`, `AG-08`, `AG-09`, `AG-10`, `AG-13`,
`AG-14`, `AG-17` and `AG-20`. The diff changes no lifecycle/Envelope code,
provider authority, persistence/replay ordering, timeout/cancel classification,
source-native observation proof, aggregate proposal acceptance, production
budget or Slice 03/P7 behavior. No residual P6 finding remains.

### P7 — Projection and lifecycle integration

- pass lifecycle-owned Needs and governed reusable evidence into the evolved
  resolver without moving derivation into it;
- persist the versioned resolution report/facts and selected evidence before
  projection consumption;
- re-evaluate satisfaction after projection;
- block an execution-ready Envelope when required coverage is unresolved or
  lost, while preserving optional limitations/waivers;
- preserve bootstrap compatibility and local-semantic/Solr provider semantics.

Exit gate: deterministic lifecycle E2E proves the complete boundary through
Envelope creation or pre-execution blocking, with no lifecycle authority granted
to inference/provider output.

P7 implementation record (2026-08-28): `PASS` in the focused harness. The
existing `ConfiguredLifecycleRuntime` now owns one native multi-Need resolution
boundary, persists and verifies P4 plans and the Demand-owned resolution audit
before projection, and re-evaluates retained original evidence with Resolver
satisfaction semantics before recording a ContextView or creating an Envelope.
Required loss fails closed; optional loss remains explicit; HumanInput recovery
is reuse-first. The findings-closure removed the ephemeral constructor switch:
the normal runtime now selects the native path for persisted v3 Needs and the
isolated compatibility path for persisted v2 Needs or a fresh lifecycle with
only legacy `context_need_kinds`. Mixed v2/v3 state fails closed. Resolver
policy defaults no longer manufacture or rewrite lifecycle-owned Need
semantics; an explicit v3 Need is consumed exactly as persisted, while legacy
configuration continues to produce v2 without semantic upcast. P8 work remains
pending and no Benchmark 006 run was performed.

The independent lifecycle-reuse findings-closure keeps coarse
`knowledge_type` compatibility separate from Need-specific causality and
grounding. A compatible SourceArtifact remains globally reusable, but only an
explicit governed `context_need_ref(s)` or `HumanInput.context_need_id` creates
`ReusableEvidenceNeedAssociation`; otherwise the existing Resolver candidate x
Need rules decide independent grounding. The persisted association sidecars are
filtered, not broadened, during post-projection re-evaluation.

The residual candidate-composition closure also preserves `knowledge_type` in
the provider-neutral composition identity. Physical source/checksum/line
equality therefore still deduplicates truly equivalent candidates of the same
type, but cannot erase two typed candidate semantics whose difference directly
controls candidate x Need compatibility. No provider-specific candidate,
Projector authority, compatibility weakening or new lifecycle derivation was
introduced.

Residual composition AC evidence:

| Criterion | Regression/evidence | Result |
|---|---|---|
| one source, code + tests, both explicitly grounded | `test_multi_kind_source_preserves_typed_candidates_through_projection` | two typed candidates satisfy only their matching Needs; zero provider calls; both survive post-projection |
| one typed association does not broaden | `test_multi_kind_projection_does_not_broaden_one_typed_association` | code satisfies; unrelated tests Need remains unresolved; no ContextView/Envelope/execution |
| composition keeps semantic distinction | `test_composition_preserves_distinct_typed_candidate_semantics` | same physical source/checksum with different type remains two candidates |
| equivalent duplicate still deduplicates | `test_composition_still_deduplicates_equivalent_same_type_candidates` | same physical source/checksum/type retains one candidate |
| candidate-specific associations and post-projection semantics | multi-kind lifecycle regression audit + captured Resolver re-evaluation | exact candidate/Need pairs preserved; Projector remains bounded selection only |

P7 validation evidence:

- P7 lifecycle harness: `26 passed`;
- P1-P7 plus Slice01/Slice02 lifecycle regression: `375 passed`;
- Resolver/provider/LocalSemantic/Solr/projection/Envelope/HumanInput and
  architecture/package contract regression: `325 passed, 2 skipped`;
- full repository suite with only `tests/test_benchmark_006.py` excluded:
  `1052 passed, 2 skipped`;
- the same excluded suite under branch coverage: `1052 passed, 2 skipped`,
  `84.91%`;
- `ruff`, `mypy` (`79` source files), build, repository guidance and
  `git diff --check`: passed.

Architecture Guardian P7 findings-closure REVIEW: `PASS`. The review checked
`AG-01`, `AG-02`,
`AG-03`, `AG-04`, `AG-05`, `AG-08`, `AG-09`, `AG-10`, `AG-11`, `AG-13`,
`AG-17`, `AG-19` and `AG-20`. No finding remains: persisted Need schema, not
runtime construction, selects the path; lifecycle owns Need/status/blocking/
Envelope authority; Resolver owns candidate x Need evaluation and does not
persist policy defaults into lifecycle-owned semantics; coarse evidence type
compatibility never manufactures a causal association or grounding, while
explicit SourceArtifact/HumanInput bindings remain Need-specific through
projection;
typed candidates with the same physical source remain distinct when their
`knowledge_type` changes satisfaction, while equivalent same-type candidates
still deduplicate; Projector remains bounded selection; plans and resolution
evidence are durable
and verified before consumption; replay is effect-free; required loss is
diagnosable and fail-closed; and no provider, benchmark, budget-tuning, ADR 0029
or P8 behavior entered the runtime diff.

### P8 — Full validation, documentation and Architecture Guardian AUDIT

- update normative/descriptive docs only for implemented behavior;
- run focused suites, full required repository gates and final Architecture
  Guardian REVIEW/AUDIT;
- verify production/config/test fixtures contain no Benchmark 006-specific
  vocabulary, budget increase or provider leakage;
- only after P8 approval, schedule the separately controlled Benchmark 006
  rerun with frozen controls.

Exit gate: all AC evidence is concrete and final AUDIT has no unresolved blocker.

## Acceptance evidence

The numbered rows map one-to-one to the issue's deterministic Engineering
Harness scenarios; short labels below avoid duplicating the normative text.
P8 re-verified every row against the implementation and named tests. The
residual observation is `none` for every `passed` row unless the proof cell says
otherwise; no criterion is marked passed merely because related code exists.

| AC | Proof | Test/evidence | Phase owner | Status |
|---|---|---|---|---|
| AC-01 | reuse has zero external/planner effects | `tests/test_context_resolution_issue03.py` | P5 | passed |
| AC-02 | direct reference precedes discovery | existing governance tests + issue03 regression | P5 | passed |
| AC-03 | below-threshold discovery rejected | existing governance tests | P5 | passed |
| AC-04 | authority precedence after eligibility/grounding | issue03 evaluation fixture | P5 | passed |
| AC-05 | bounded relationship type/depth/nodes/cycles | existing V2 tests + regression | P5 | passed |
| AC-06 | provider fallback preserves unresolved reference | issue03 resolver fixture | P5 | passed |
| AC-07 | context/executor/inference network policies differ | `test_permissions_are_runtime_resolved_default_deny_and_not_inherited` | P3 | passed |
| AC-08 | projection loss invalidates readiness | existing composition/lifecycle tests + E2E | P7 | passed |
| AC-09 | required unresolved Need cannot reach Envelope | issue03 E2E | P7 | passed |
| AC-10 | optional unresolved Need remains explicit | issue03 E2E | P7 | passed |
| AC-11 | provider order/ranking deterministic | issue03 resolver fixture | P5 | passed |
| AC-12 | replay calls neither providers nor planner inference | `test_replay_of_accepted_inference_has_zero_external_effects` + fallback replay proof | P4 | passed |
| AC-13 | external evidence stays out of file-only state | existing V2 test + issue03 regression | P7 | passed |
| AC-14 | provider replacement preserves Need semantics | issue03 provider contract test | P5 | passed |
| AC-15 | requested identifier is not observed proof | `test_new_requested_identifier_stays_exact_requested_and_ungrounded` | P2 | passed |
| AC-16 | inferred alias remains semantic until grounded | `test_deterministic_identifier_expansion_stays_semantic_and_ungrounded` | P2/P5 | passed |
| AC-17 | semantic similarity cannot create false coverage | issue03 satisfaction fixture | P5 | passed |
| AC-18 | follow-up uses bounded observed vocabulary | `tests/test_issue03_p6_evidence_followup.py` observed vocabulary/mismatch/no-observation fixtures | P6 | passed |
| AC-19 | follow-up stops at pass budget | P6 global pass and multi-Need budget fixtures | P6 | passed |
| AC-20 | deterministic fallback follows explicit policy | P6 rejected/pre-execution inference fallback fixtures | P6 | passed |
| AC-21 | recorded result replays identical plan | inference and durable ContextQueryPlan replay tests | P4 | passed |
| AC-22 | plan contains no backend syntax | `test_strategy_boundary_is_need_driven_and_has_no_external_or_lifecycle_effects` | P2 | passed |
| AC-23 | inference uses adapter path without PlanStep | `test_inference_uses_shared_execution_identity_without_plan_step_authority` | P3 | passed |
| AC-24 | compatible adapter swap preserves semantics | `test_compatible_adapter_swap_preserves_structured_inference_semantics` | P3 | passed |
| AC-25 | planner cannot invoke CLI/subprocess/vendor SDK | deterministic strategy + governed inference boundary tests | P2/P3 | passed |
| AC-26 | permissions do not inherit lifecycle writes | P3 permission projection/isolation tests | P3 | passed |
| AC-27 | existing Execution/Receipt path; no parallel runtime | P3 shared runtime + P4 Demand Receipt audit proofs | P3/P4 | passed |
| AC-28 | incompatible adapter fails before model call | P3 incompatible adapter tests | P3 | passed |
| AC-29 | restricted default-deny capability matrix | P3 permission matrix and workspace/environment isolation | P3 | passed |
| AC-30 | invalid outputs have no acceptance/retrieval | P4 ordered validation negative matrix | P4 | passed |
| AC-31 | accepted facts persist before consumption | Receipt-last failure ordering + P6 provider integration/persistence-failure fixtures | P4/P6 | passed |
| AC-32 | replay has zero selection/model/fallback effects | accepted/rejected/failed/skipped/fallback replay matrix | P4 | passed |

Additional cross-cutting proof:

| AC | Proof | Planned test/evidence | Phase | Status |
|---|---|---|---|---|
| AC-33 | canonical/public schema evolution is lossless | `tests/test_issue03_p1_contracts.py` schema + round-trip/previous-reader tests | P1 | passed |
| AC-34 | resolver is evolved, not duplicated | package/import graph + Guardian final AUDIT | P5/P8 | passed |
| AC-35 | lifecycle Envelope/ExecutionResult remains canonical | existing lifecycle suites + regression | P3/P7 | passed |
| AC-36 | model/executor selection is explicit, no routing invention | P3 config and selection tests | P3 | passed |
| AC-37 | Projection v3/Solr remain provider infrastructure | boundary tests + unchanged backend checksums + Guardian final AUDIT | P5/P8 | passed |
| AC-38 | no benchmark tuning/budget change | P2 global-budget test + final diff/config/checksum scan | P2/P8 | passed |

P1 contract-gate evidence:

| AC | Proof | Test/evidence | Status |
|---|---|---|---|
| P1-01 | ContextNeed v3 semantics are typed, stable and lossless | `test_context_need_v3_semantics_round_trip_without_dynamic_planning_state` | passed |
| P1-02 | v2 remains readable and v3 semantics are never invented | `test_context_need_v2_remains_lossless_and_v3_semantics_are_not_invented` | passed |
| P1-03 | pass-specific evidence/state stays in QueryPlanningInput | `test_query_planning_input_owns_pass_context_without_mutating_context_need` | passed |
| P1-04 | ContextNeed remains distinct from QueryPlanningInput/ContextQuery and derivation stays upstream | `test_context_need_semantics_are_not_query_or_demand_derivation` | passed |
| P1-05 | no synthetic PlanStep and the shared seam has no lifecycle authority | existing-path characterization + `test_mechanical_seam_is_structural_and_has_no_lifecycle_authority` | passed |
| P1-06 | inference/validation/audit shapes are versioned without a second runtime/event path | inference contract round-trips and negative source/field assertions | passed |
| P1-07 | signal knowledge kind, grounding, source and pass remain typed independently of legacy origin | accepted-plan round-trip + `test_context_query_plan_rejects_inferred_alias_as_exact_or_grounded` | passed |
| P1-08 | inference request/result digest-relevant data is deeply stable | `test_inference_request_and_result_are_deeply_stable_snapshots` | passed |

P2 deterministic-planning evidence:

| AC | Proof | Test/evidence | Status |
|---|---|---|---|
| P2-01 | strategy consumes QueryPlanningInput without Demand/Need derivation | `test_strategy_boundary_is_need_driven_and_has_no_external_or_lifecycle_effects` | passed |
| P2-02 | new requested identifier remains exact, requested and initially ungrounded | `test_new_requested_identifier_stays_exact_requested_and_ungrounded` | passed |
| P2-03 | generic Need yields deterministic semantic terms without invented exact identifiers | `test_generic_semantic_need_does_not_invent_exact_identifiers_and_is_deterministic` | passed |
| P2-04 | explicit structural reference remains reference-only | `test_explicit_reference_remains_structural_and_not_semantic` | passed |
| P2-05 | prior-pass repository observation remains exact, grounded and pass-indexed | `test_observed_follow_up_identifier_is_exact_grounded_and_pass_indexed` | passed |
| P2-06 | deterministic expansions remain semantic and ungrounded | `test_deterministic_identifier_expansion_stays_semantic_and_ungrounded` | passed |
| P2-07 | broad governed distractor cannot become lexical Need semantics | `test_broad_governed_context_does_not_become_need_semantics` | passed |
| P2-08 | accepted governed context preserves grounded provenance | `test_selected_governed_context_preserves_grounded_provenance` | passed |
| P2-09 | one batch-global signal budget is not multiplied per Need | `test_batch_planning_uses_one_global_signal_budget` | passed |
| P2-10 | planning has zero provider/adapter/process/lifecycle/state effects and no backend syntax | `test_strategy_boundary_is_need_driven_and_has_no_external_or_lifecycle_effects` | passed |
| P2-11 | identical literals retain distinct exact/reference modalities while equivalent signals deduplicate | `test_same_literal_preserves_distinct_signal_modalities_and_dedupes_equivalents` | passed |
| P2-12 | insufficient request-global budget fails closed before any accepted empty plan | `test_batch_planning_fails_closed_when_global_budget_cannot_cover_each_need` | passed |

P3 governed-execution evidence:

| AC | Proof | Test/evidence | Status |
|---|---|---|---|
| P3-01 | lifecycle and inference share Execution allocation/runtime while retaining distinct request/result contracts | `test_inference_uses_shared_execution_identity_without_plan_step_authority` + lifecycle regressions | passed |
| P3-02 | no synthetic PlanStep or lifecycle authority enters Internal Inference | `test_inference_uses_shared_execution_identity_without_plan_step_authority` | passed |
| P3-03 | two explicitly compatible adapters preserve structured proposal semantics | `test_compatible_adapter_swap_preserves_structured_inference_semantics` | passed |
| P3-04 | incompatible and uncertified lifecycle adapters perform zero build/run/process work | `test_incompatible_adapter_fails_before_invocation_or_process_call` + `test_existing_lifecycle_adapter_is_not_implicitly_inference_compatible` | passed |
| P3-05 | compatibility profile must enforce every effective denial | `test_compatibility_profile_must_enforce_every_effective_denial` | passed |
| P3-06 | default-deny permissions and explicit provider transport do not inherit lifecycle executor defaults | `test_permissions_are_runtime_resolved_default_deny_and_not_inherited` | passed |
| P3-07 | workspace read requires caller request, runtime policy and adapter support | `test_workspace_read_requires_request_policy_and_adapter_support` + denial matrix | passed |
| P3-08 | binding availability, executor and model selection are explicit policy decisions | `test_binding_executor_model_and_adapter_are_explicit_and_distinct` | passed |
| P3-09 | lifecycle PlanStep adapter behavior remains compatible | `test_lifecycle_plan_step_adapter_and_execution_boundary_remain_intact` + lifecycle/executor regressions | passed |
| P3-10 | Internal Inference performs no ContextProvider call | `test_compatible_adapter_swap_preserves_structured_inference_semantics` | passed |
| P3-11 | denied workspace read uses an ephemeral non-repository cwd; granted read requires an explicit authorized scope | `test_permissions_are_runtime_resolved_default_deny_and_not_inherited` + `test_workspace_read_requires_request_policy_and_adapter_support` | passed |
| P3-12 | Internal Inference does not inherit ambient host environment and admits only policy-allowed executor entries | `test_internal_inference_process_environment_is_explicit_and_isolated` + lifecycle compatibility regression | passed |
| P3-13 | runtime-owned optional cancellation reuses bounded mechanical process handling without PlanStep or permission authority | `test_runtime_owned_cancellation_uses_mechanical_seam_without_authority` + `test_missing_cancellation_configuration_remains_valid` | passed |

P4 validation/persistence/replay evidence:

| AC | Proof | Test/evidence | Status |
|---|---|---|---|
| P4-01 | valid proposal is returned only after Execution/result/validation/Receipt facts are durable | `test_valid_result_is_returned_only_after_inference_audit_is_durable` | passed |
| P4-02 | Receipt write failure leaves no downstream-eligible proposal or replay commit marker | `test_valid_result_is_not_returned_when_persistence_fails` | passed |
| P4-03 | malformed output persists parse failure and no proposal | `test_malformed_output_persists_typed_failure_without_proposal` | passed |
| P4-04 | oversized output stops before declaration/schema/policy | `test_oversized_output_stops_before_declaration_schema_or_policy` | passed |
| P4-05 | declared schema/version mismatch fails before parse acceptance | `test_schema_version_mismatch_is_a_typed_declaration_rejection` | passed |
| P4-06 | JSON Schema failure stops before caller policy | `test_json_schema_invalid_proposal_stops_before_policy` | passed |
| P4-07 | caller policy can reject a schema-valid proposal | `test_schema_valid_proposal_can_still_fail_caller_owned_policy` | passed |
| P4-08 | provenance/digest mismatch is rejected and persisted | `test_provenance_mismatch_is_rejected_and_persisted` | passed |
| P4-09 | accepted replay performs zero adapter/provider/process work | `test_replay_of_accepted_inference_has_zero_external_effects` | passed |
| P4-10 | rejected/failed facts replay unchanged despite current adapter availability | `test_replay_preserves_rejected_failed_and_skipped_facts_without_reselection` | passed |
| P4-11 | runtime-owned skip persists/replays with zero adapter invocation | `test_replay_preserves_runtime_owned_skip_without_any_adapter_call` | passed |
| P4-12 | deterministic, inference and fallback plans share one durable eligibility boundary | `test_durable_context_query_plan_is_the_only_downstream_eligible_shape` | passed |
| P4-13 | persisted deterministic fallback replays without re-running planning | `test_persisted_deterministic_fallback_replays_without_running_fallback` | passed |
| P4-14 | only a result backed by runtime-issued Execution facts can reach persistence | `test_fabricated_result_without_runtime_execution_proof_is_not_persisted` + replacement negative | passed |
| P4-15 | inference/fallback plans require exact resolvable audit linkage before eligibility | accepted inference, unlinked/fabricated provenance and fallback-source tests | passed |
| P4-16 | caller-policy semantic identity is explicit and digest-relevant | `test_acceptance_policy_semantic_fingerprint_changes_effective_config_digest` | passed |

## P8 Definition of Done matrix

Every issue #3 Definition-of-Done item was re-checked against concrete code and
tests. `Residual` is explicit even when empty.

| DoD | Status | Implementation/proof | Test/evidence | Phase owner | Residual |
|---|---|---|---|---|---|
| DoD-01 | PASS | `ContextResolutionInput` and the configured lifecycle native path consume typed, provider-independent v3 Need semantics | `test_all_required_needs_use_one_native_reuse_first_resolution` | P5/P7 | none |
| DoD-02 | PASS | Existing `EvidenceRequirement`, `RequirementSatisfaction` and `ContextResolver` are the evolved satisfaction path | `test_native_need_path_rejects_an_input_without_needs`; package-boundary regression | P5 | none |
| DoD-03 | PASS | `QueryPlanningStrategyProtocol` accepts only `QueryPlanningInput` and produces `ContextQueryPlan` per Need | `test_strategy_boundary_is_need_driven_and_has_no_external_or_lifecycle_effects` | P2 | none |
| DoD-04 | PASS | Deterministic, internal-inference and hybrid selection are composed by `GovernedQueryPlanningCoordinator`; fallback is reason-policy-owned | P6 strategy/fallback matrix | P2/P6 | none |
| DoD-05 | PASS | Inference output remains a bounded proposal until ordered validation and caller acceptance | P4 malformed/oversized/schema/policy/provenance matrix | P4 | none |
| DoD-06 | PASS | `InferenceRequest` enters the existing `GovernedExecutionRuntime` without becoming `PlanStep` | `test_inference_uses_shared_execution_identity_without_plan_step_authority` | P3 | none |
| DoD-07 | PASS | Internal inference adds no aggregate, scheduler, lifecycle event stream or lifecycle mutation authority | inference contract/source assertions and P3/P4 Guardian audit | P3/P4 | none |
| DoD-08 | PASS | `CapabilityBinding`, configured executor and Adapter remain distinct explicit selection inputs; no registry/taxonomy was added | `test_binding_executor_model_and_adapter_are_explicit_and_distinct` | P3 | none |
| DoD-09 | PASS | Adapter compatibility profile is mandatory before build/run; allowed fallback occurs without a model call | incompatible/uncertified adapter tests in P3/P6 | P3/P6 | none |
| DoD-10 | PASS | Ordered provenance sidecars distinguish requested, explicit, governed, observed and inferred signals independently of grounding | P1 round-trip/negative tests and P2 provenance tests | P1/P2 | none |
| DoD-11 | PASS | Planner inference reuses executor/adapter mechanics with `InferenceInvocation`, never a synthetic lifecycle step | `test_inference_uses_shared_execution_identity_without_plan_step_authority` | P3 | none |
| DoD-12 | PASS | Only structural `MechanicalInvocation` process mechanics were shared below lifecycle and inference requests | `test_mechanical_seam_is_structural_and_has_no_lifecycle_authority` | P1/P3 | none |
| DoD-13 | PASS | Query strategy/coordinator contain no direct CLI or subprocess execution; model work is delegated to governed Execution | `test_native_path_has_no_demand_query_derivation_inference_or_subprocess`; source scan | P2/P3/P8 | none |
| DoD-14 | PASS | No vendor-specific inference Adapter class was introduced; existing adapters remain uncertified unless explicitly compatible | adapter source/diff scan and `test_existing_lifecycle_adapter_is_not_implicitly_inference_compatible` | P3/P8 | none |
| DoD-15 | PASS | Effective inference permissions are runtime-resolved, default-deny and isolated from lifecycle defaults/environment | P3 permission, workspace and environment matrix | P3 | none |
| DoD-16 | PASS | `InferenceResult` is structured and distinct from raw stdout/stderr/final message; v2 validation orders size, declaration, parse, schema, policy and provenance | P1 contract tests and P4 validation matrix | P1/P4 | none |
| DoD-17 | PASS | Request/config/binding, Execution/result/validation/proposal/fallback and Receipt facts commit before proposal/plan/report consumption | P4 persistence-failure tests; P6/P7 ordering tests | P4/P6/P7 | none |
| DoD-18 | PASS | Replay accepts only committed audit identifiers and reconstructs facts without executable dependencies | P4 accepted/rejected/skipped/fallback replay matrix | P4 | none |
| DoD-19 | PASS | Candidate × Need evaluation separately records relevance, grounding, authority and satisfaction | `test_semantic_overlap_is_relevance_and_alignment_but_not_grounding` | P5 | none |
| DoD-20 | PASS | Semantic overlap, same kind, retrieval membership and relationship type alone cannot create required coverage | P5 cross-Need/grounding tests and P7 lifecycle reuse tests | P5/P7 | none |
| DoD-21 | PASS | Governed reusable evidence is evaluated before planning/provider/inference work | `test_reuse_satisfies_all_before_any_planning_or_provider_effect`; P7 reuse-first tests | P5/P7 | none |
| DoD-22 | PASS | `ContextReference` and reference mode remain structural and precede discovery | direct-reference regressions in P2/P5 and existing resolver governance suite | P2/P5 | none |
| DoD-23 | PASS | Follow-up uses bounded, source-native, Need-causal observations only for still-unmet Needs | P6 observed-vocabulary, no-observation and global-budget matrix | P6 | none |
| DoD-24 | PASS | Providers and governed reuse normalize to the single `EvidenceCandidate` contract | provider replacement and candidate round-trip tests | P5/P7 | none |
| DoD-25 | PASS | Authority participates only after relevance/grounding eligibility and remains separately auditable | AC-04 fixture plus candidate × Need matrix tests | P5 | none |
| DoD-26 | PASS | Relationship type, depth, node, cycle and Need-causality rules are bounded and reported | P5 relationship grounding/causality tests plus V2 regressions | P5 | none |
| DoD-27 | PASS | Provider eligibility derives from policy, modes and capabilities, not RoleProfile infrastructure identities | network/cross-repository/capability/provider-replacement tests | P5 | none |
| DoD-28 | PASS | Resolver satisfaction precedes projection and lifecycle re-evaluates retained original candidates after projection | P7 post-projection association/loss tests | P7 | none |
| DoD-29 | PASS | An unresolved required Need blocks before ContextView, Envelope and executor; waiver remains explicit | P7 unresolved, waiver and projection-loss tests | P7 | none |
| DoD-30 | PASS | Reports/plans are deterministic and replay reads committed facts without providers or planner inference | P4/P6 replay tests and P7 resolution verification test | P4/P6/P7 | none |
| DoD-31 | PASS | LocalSemantic remains on the provider contract and its backend/source is unchanged from `origin/main` | LocalSemantic suites in the full repository run; backend checksum comparison | P5/P8 | none |
| DoD-32 | PASS | Projection v3/Solr files are unchanged and remain backend infrastructure; Resolver owns satisfaction | Solr/projection suites, package-boundary test and checksum comparison | P5/P8 | none |
| DoD-33 | PASS | All 32 deterministic Engineering Harness scenarios and phase-specific regressions are green | focused P1-P7 + Slice01/02: `375 passed`; full suite excluding Benchmark 006: `1052 passed, 2 skipped` | P1-P8 | none |
| DoD-34 | PASS | Resolver core has no Solr compiler/query syntax and no new concrete provider dependency | package-boundary tests plus source/import diff scan | P5/P8 | none |
| DoD-35 | PASS | Production/config/defaults and generic issue #3 fixtures contain no Benchmark 006/NeuroTrack implementation vocabulary | P8 case-insensitive static scan after generic fixture neutralization | P8 | generated `src/agentsorch.egg-info/SOURCES.txt` names the excluded benchmark test file only; it is file inventory, not runtime policy |
| DoD-36 | PASS | Binding/executor/model are explicit; no cheapest/quota/model-discovery router exists | P3 selection tests and source scan | P3/P8 | none; automatic routing remains out of scope |
| DoD-37 | PASS | Canonical docs now state the lifecycle-owned Need flow, v2/v3 compatibility, #43 ownership, #77 infrastructure boundary and benchmark role | `docs/context-need.md`, `docs/context-resolution.md`, `docs/execution-context-envelope.md`, schema indexes and current status | P8 | none |
| DoD-38 | PASS | Final Guardian AUDIT found no unresolved boundary leakage after re-checking the full `origin/main...HEAD` diff plus P8 worktree | P8 final AUDIT record below | P8 | none |

## Negative assertions

- zero provider/inference calls when reusable evidence satisfies the Need;
- zero model/process calls for incompatible binding/adapter or denied policy;
- zero provider calls after rejected or unpersisted inference output;
- zero synthetic PlanStep, Envelope, Artifact, GateEvaluation, StageOutcome,
  Transition, approval or direct canonical-state mutation from inference;
- zero new aggregate/scheduler/event stream and zero universal executor registry;
- zero replay binding/model/adapter/CLI/provider/fallback/session effects;
- zero implicit workspace read/write, shell, web/tools, external directory,
  plugin, MCP, persistent session or subagent grant;
- zero provider-specific syntax in the accepted semantic plan;
- zero external evidence in repository-file-only state fields;
- zero Benchmark 006/NeuroTrack vocabulary or candidate-budget inflation.

## Open questions

1. Existing Codex/Copilot adapters are PlanStep-oriented and are not proven to
   enforce the full restricted Internal Inference profile. They remain
   inference-incompatible until tests prove every required compatibility
   property; deterministic fakes are sufficient for initial contract proof.

## Implementation notes

- Add tests before each production slice and keep the AC table current.
- Prefer typed fields over policy-significant opaque metadata.
- Preserve old readers/facades where compatibility is promised.
- Do not run Benchmark 006 in P1–P7.

## Validation

Focused tests grow phase-by-phase. Before completion run:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

### P5 second independent findings closure — 2026-08-27

The second independent P5 review returned four bounded findings. They are now
closed without entering P6, targeted observed-vocabulary follow-up, LLM/hybrid,
Benchmark 006 or Slice 03:

| Finding | Regression/evidence | Closure |
|---|---|---|
| semantic overlap is relevance/alignment, not grounding | `test_semantic_overlap_is_relevance_and_alignment_but_not_grounding` | `_query_overlap_score` remains available to relevance/alignment, but no longer returns grounding; only the equivalent candidate carrying an independently grounded observed signal satisfies |
| persistence precedes semantic consumption | `test_raw_unpersisted_plan_cannot_trigger_provider_consumption`; `test_raw_internal_inference_plan_cannot_influence_reuse_or_provider`; `test_governed_reuse_can_satisfy_without_any_query_plan` | raw plans are diagnostic-only; satisfaction and provider queries consume only durably verified plans; plan-free reuse uses governed Need association and grounding facts |
| wrapper type is not durability proof | `test_manual_persisted_wrapper_without_durable_record_is_rejected`; `test_persisted_deterministic_plan_allows_provider_consumption`; P4 accepted-inference persistence/replay matrix; `test_fabricated_internal_inference_plan_cannot_trigger_provider_consumption` | Resolver uses a read-only audit-reader seam and `replay_context_query_plan`; persistence ownership remains in the durability/store boundary |
| governed reuse relationships preserve Need causality | `test_governed_reuse_relationship_propagates_only_its_need_association`; provider-origin relationship regression | neutral `ReusableEvidenceNeedAssociation` sidecar creates no semantic-overlap association; bounded expansion propagates only an originating governed Need association |

Validation evidence:

- P5 focused suite: `31 passed`;
- P1-P4 + resolver/provider/LocalSemantic/Solr + architecture/package:
  `229 passed, 2 skipped`;
- full repository suite: `989 passed, 2 skipped`;
- coverage suite: `989 passed, 2 skipped`, `85.01%` branch coverage;
- `ruff check src tests`: passed;
- `mypy src/agentsorch`: passed (`78` source files);
- build, repository-guidance verification and diff check: passed.

Architecture Guardian findings-closure REVIEW: `PASS`. The review checked AG-03,
AG-04, AG-05, AG-09, AG-10, AG-13, AG-17 and AG-20. Resolver persistence
ownership did not expand, executor/provider output did not gain governance
authority, no lifecycle side effect was introduced, all global budgets remain
unchanged and the bootstrap compatibility path remains intact. Residual P5
findings: none.

## P8 final Architecture Guardian AUDIT — 2026-08-28

### Verdict

`PASS`.

### Scope reviewed

Fresh review of the complete `origin/main...HEAD` issue #3 implementation diff
(P1-P7), the P8 documentation/fixture worktree, canonical contracts, schema
indexes and regression harness. The audit traced lifecycle Need ownership
through query planning, plan durability, provider retrieval, Resolver candidate
evaluation, bounded follow-up, resolution durability, projection,
post-projection satisfaction, ContextView, Envelope and the existing Execution
runtime.

Audited code HEAD: `4c90fca316c1bd46add9f94f76b46b3684f64af2`.
The P8 record itself is a documentation/test-fixture worktree update on that
HEAD; it contains no production-runtime change.

### Invariants checked

`AG-01` through `AG-20`, with direct emphasis on `AG-02`, `AG-03`, `AG-04`,
`AG-05`, `AG-08`, `AG-09`, `AG-10`, `AG-11`, `AG-13`, `AG-14`, `AG-16`,
`AG-17`, `AG-19` and `AG-20`.

### Findings

One P8 pre-audit finding was discovered and closed before the final re-audit:

| Severity | Evidence | Invariant | Correction | Final state |
|---|---|---|---|---|
| MINOR | generic fixtures in `tests/test_issue03_p2_deterministic_planning.py` and `tests/test_context_resolution_issue03.py` reused Benchmark 006 medication vocabulary | `AG-16` | replaced only fixture identities/terms with neutral shipment-audit vocabulary; behavior and assertions stayed unchanged | resolved; focused `46 passed`, focused phase suite `375 passed`, full and coverage suites green; repeat scan clean |

Final re-audit findings: none. No `BLOCKER`, `MAJOR`, `MINOR` or unresolved
scope drift remains. An unchanged generated file inventory,
`src/agentsorch.egg-info/SOURCES.txt`, names
`tests/test_benchmark_006.py`; this is not executable production policy and was
classified `INFO`, not leakage.

### Ownership and boundary result

| Boundary | Audited result |
|---|---|
| ContextNeed derivation | lifecycle/context foundation only; Resolver consumes persisted semantics and never derives or rewrites v3 Needs |
| Query planning | `QueryPlanningInput -> ContextQueryPlan`, provider-independent and free of backend syntax/direct CLI |
| Provider | retrieval and normalization only; unchanged Solr/LocalSemantic backends and no lifecycle semantics |
| Resolver | candidate × Need relevance, grounding, authority, trust, satisfaction, selection, coverage and bounded relationships |
| Projection | bounded representation only; retained original candidates are re-evaluated by Resolver semantics |
| Lifecycle | Need status/waiver/PendingAction/blocking, ContextView and Envelope eligibility remain lifecycle-owned |
| Execution | lifecycle and Internal Inference reuse `GovernedExecutionRuntime`; request/result semantics remain distinct |
| Internal inference | bounded consumer of Execution, with explicit compatibility, default-deny permissions, validated proposal and no aggregate/scheduler/lifecycle/event stream |

No reverse dependency was found in which a provider owns lifecycle semantics,
projection grants satisfaction, planner/model grants grounding, Resolver
derives Needs, inference mutates `CanonicalDemandState`, or an Adapter grants
Stage/Gate authority. The existing neutral use of `CapabilityBinding` by the
shared Execution boundary does not collapse binding, executor and Adapter.

### No parallel engines

Static class/name/import inspection found no `ContextResolverV2`,
`QueryPlannerV2`, separate `InferenceRuntime`, lifecycle context scheduler,
alternate ContextNeed aggregate, second provider taxonomy/registry or parallel
event stream. Legitimate versioned contract names and audit-store protocols
were retained.

### Compatibility, identity and false coverage

- persisted v3 Needs select the native P7 path automatically;
- persisted v2 Needs and fresh legacy `context_need_kinds` select v2
  compatibility without fabricated v3 semantics;
- mixed v2/v3 state fails closed and Resolver defaults do not upcast;
- same physical source/checksum with different `knowledge_type` remains two
  typed candidates; equivalent same-source/checksum/type candidates dedupe;
- Need-specific associations stay attached to the exact typed candidate through
  projection;
- same kind, requested identifier, semantic overlap, provider membership,
  relationship type and reusable identity are each insufficient alone to grant
  grounding or satisfaction.

### Durability ordering

Verified effectful ordering:

```text
initial ContextQueryPlan -> persist -> read/verify -> Resolver/provider
follow-up plan -> persist -> read/verify -> targeted provider
Internal Inference -> Execution/validation/audit -> accepted proposal
                   -> plan persist/read -> provider
deterministic fallback -> linked durable plan/Receipt -> read -> provider
ContextResolutionReport -> persist components/Receipt-last -> read/verify
                        -> projection
projection -> retained original EvidenceCandidate[]
           -> post-projection satisfaction -> ContextView -> Envelope
```

Persistence/read-back failure tests prove the next effect does not occur.

### Replay zero-effects

Inference, fallback-plan and resolution replay accept only committed refs and
facts. Their APIs have no provider, planner, binding, adapter or projection
input. Regression spies prove zero provider/relationship retrieval, strategy,
inference, binding selection, adapter/process/CLI, fallback, projection,
executor and lifecycle-event mutation effects while returning identical facts.

### Provider independence and frozen controls

Provider replacement tests preserve canonical satisfaction for equivalent
normalized candidates. Full LocalSemantic, Solr and Projection suites are
green. Resolver core gained no Solr query syntax and query compilation remains
backend-owned.

`origin/main` comparison found no changes to default configuration,
LocalSemantic, Solr, Solr Projection or projection composition. Resolver
defaults remain `max_candidates_per_provider=80`, `max_candidates=100`,
`max_evidence=24` (code fallback; configured default remains `30`) and
`max_targeted_passes=1`. Default-config, Solr and LocalSemantic checksums match
`origin/main`; no ranking weight, projection token budget or Benchmark candidate
K changed.

### Benchmark-specific leakage scan

Method: case-insensitive recursive scan of production source/config/defaults
and all generic issue #3 fixtures for Benchmark 006, NeuroTrack and the known
medication identifiers; added-line diff scan for provider/vendor syntax; class
scan for parallel engines; exact diff/checksum comparison of defaults and
provider/projection backends.

Result: `NONE`. The generic fixture finding above was corrected and re-scanned.
Historical/descriptive Benchmark 006 references remain only where they explain
the #77 evidence or controlled next measurement. Benchmark 006 was not
collected or executed in P8.

### Python/JSON Schema parity

Representative round-trips and negative invariants are green for ContextNeed
v3, QueryPlanningInput v1, ContextQueryPlan v1, InferenceRequest v1,
InferenceResult v1, InferenceValidationOutcome v1/v2 and InferenceAuditFacts
v1/v2. The schemas and Python reject the closed grounding/fallback/acceptance
invariants tested by P1/P4/P6. The documented cross-array cardinality limitation
for ContextQueryPlan remains enforced by the Python reader because Draft
2020-12 cannot express that sibling-array relation.

### Validation evidence

- focused P1-P7 + Slice01/Slice02: `375 passed`;
- full suite excluding exactly `tests/test_benchmark_006.py`:
  `1052 passed, 2 skipped`;
- branch coverage with the same exclusion: `1052 passed, 2 skipped`, `84.91%`;
- Ruff: PASS;
- mypy: PASS (`79` source files);
- build: PASS (sdist and wheel);
- repository guidance: PASS;
- `git diff --check`: PASS;
- Benchmark 006: **NOT RUN**.

### Missing regression proof

None for issue #3. A real compatible CLI certification, richer Slice 03/#43
Need derivation and the separately controlled Benchmark 006 rerun remain
outside this issue's completion boundary.

### Scope drift

None. No Slice 03/#43, ADR 0029, budget, Solr tuning, new planner strategy,
provider certification, lifecycle/context engine or Benchmark execution entered
P8.

### Minimal next action

Run Benchmark 006 only as a separate controlled measurement with the frozen
corpus/revision, ground truth, candidate K, budgets and Projection v3. A red
measurement must be classified before any architecture is reopened.

## P8 final report

```text
P8:
PASS

Definition of Done:
38/38

Provider independence:
PASS

False coverage safety:
PASS

Need ownership:
PASS

Inference authority:
PASS

Execution-runtime reuse:
PASS

Durability ordering:
PASS

Replay zero-effects:
PASS

Projection authority:
PASS

Lifecycle/Envelope boundary:
PASS

v2 compatibility:
PASS

v3 canonical path:
PASS

Python/schema parity:
PASS

Benchmark-specific leakage:
NONE

Budget/weight tuning leakage:
NONE

Full suite excluding Benchmark 006:
1052 passed, 2 skipped

Coverage:
84.91% branch coverage; required 70% reached

Static gates:
ruff PASS; mypy PASS; build PASS; repository guidance PASS; git diff --check PASS

Architecture Guardian final AUDIT:
PASS

Unresolved BLOCKER:
0

Unresolved MAJOR:
0

Ready for controlled Benchmark 006 rerun:
YES

Ready for merge:
YES
```

## Completion record

### Post-P8 structural-opportunity fairness PRECHECK — 2026-09-01

A controlled native measurement exposed a generic scheduler defect after the
P8 completion record: relationship navigation soft-shared residual capacity
between unresolved Needs, but `_expand_relationships()` still spent each
Need/provider lease in root-major order. One early canonical target could
therefore return enough chunks to consume the lease or provider residual before
later structural targets received a call.

The bounded correction remains inside Context Resolution V2:

- collect and canonicalize Need-causal relationship opportunities before calls;
- collapse equivalent canonical targets while retaining every deterministic
  origin, inbound relationship and causal Need association;
- order opportunities by existing Need/query affinity, relationship confidence,
  type, canonical target and stable source identity;
- soft-share only the currently available hard candidate capacity across the
  remaining eligible targets, releasing unused share immediately;
- re-run the existing candidate evaluation/satisfaction/coverage snapshot after
  each early structural opportunity and stop that Need's remaining navigation
  when the gap closes;
- retain `_ResolutionBudget` as the sole cumulative hard ledger for request,
  provider, call, relationship-node and output limits.

PRECHECK risks and required negative proof: deduplication must not lose
provenance or Need causality; navigation must not grant authority, trust,
capability, relevance or satisfaction; depth/node/cycle/repository boundaries
must remain bounded; Need-level fairness, P6 residual use and reclaim must not
regress. No benchmark corpus/configuration, provider cap, request cap, ranking
weight, lifecycle behavior, provider contract or public canonical schema is in
scope.

#### Structural-opportunity fairness implementation and AUDIT — 2026-09-01

The Resolver now represents a canonical relationship target as an internal
`_RelationshipOpportunity`. Each bounded breadth frontier is canonicalized,
deduplicated and sorted before provider effects. Candidate capacity is derived
from current hard residual divided across the remaining eligible opportunities;
the share is soft, actual admission remains owned by `_ResolutionBudget`, and
unused share is immediately available to later targets/P6. Early Need-causal
navigation commits each result/candidate batch to the existing candidate matrix
and snapshots coverage before scheduling the next target.

Acceptance evidence:

| Behavior | Regression proof | Status |
|---|---|---|
| later canonical target survives earlier chunk fan-out; request/provider/call/node hard caps remain cumulative | `test_relationship_chunk_fanout_cannot_starve_a_later_canonical_target` | passed |
| equivalent canonical targets use one call while retaining every origin/inbound relationship | `test_equivalent_canonical_relationship_targets_share_one_call_and_keep_origins` | passed |
| a satisfying structural result stops later targets without targeted retrieval | `test_relationship_snapshot_stops_later_targets_after_gap_is_satisfied` | passed |
| partial structural admission releases residual capacity to P6 | `test_partial_relationship_use_releases_residual_capacity_to_p6` | passed |
| zero-result target releases its whole share to later navigation and P6 | `test_empty_relationship_target_releases_share_to_later_navigation_and_p6` | passed |
| navigation remains distinct from satisfaction; Need fairness, depth, nodes, cycles, repository boundaries and reclaim remain intact | existing Context Resolution V2, P6 and repository-navigation regressions | passed |

Validation: focused relationship/P6 modules `80 passed`; wider Context
Resolution/query-signal/satisfaction matrix `233 passed`; full suite excluding
exactly `tests/test_benchmark_006.py` `1130 passed, 2 skipped`; branch coverage
`85.09%`; Ruff, mypy (`79` source files), build, repository guidance and
`git diff --check` passed. Benchmark 006 was not executed.

Architecture Guardian AUDIT: `PASS`. Checked `AG-01`, `AG-02`, `AG-03`,
`AG-04`, `AG-09`, `AG-10`, `AG-12`, `AG-13`, `AG-14`, `AG-16`, `AG-17` and
`AG-20`. No authority promotion, budget reset/parallel ledger, benchmark
hardcode, provider/lifecycle scope drift, replay effect or unresolved finding
was found.

- branch: `codex/issue-3-internal-inference`
- base: `adc1ad7193892fb4c8933a5f96059afcb4f505bd`
- synchronized `origin/main` at P8: `41050922c2035638cf9299519c56e3991769b4a0`
- audited code HEAD: `4c90fca316c1bd46add9f94f76b46b3684f64af2`
- Architecture Guardian PRECHECK: `PASS WITH FINDINGS`
- P1 status: `PASS`
- Architecture Guardian P1 REVIEW: `PASS`
- independent P1 findings: resolved
- P2 status: `PASS`
- P3 status: `PASS`
- P4 status: `PASS`
- P5 status: `PASS`
- Architecture Guardian P5 REVIEW: `PASS`
- independent P5 findings: resolved, including the second closure on 2026-08-27
- Architecture Guardian P5 findings-closure REVIEW: `PASS`
- P6 status: `PASS`
- P7 status: `PASS`
- Architecture Guardian P7 REVIEW: `PASS`
- P7 architectural findings: resolved
- Architecture Guardian P7 findings-closure REVIEW: `PASS`
- P7 lifecycle-reuse false-coverage finding: resolved
- P7 multi-kind candidate-composition finding: resolved
- P8 status: `PASS`
- Definition of Done: `38/38`
- Architecture Guardian final AUDIT: `PASS`
- unresolved BLOCKER/MAJOR: `0/0`
- Benchmark 006 executed in P8: `NO`
- ready for controlled Benchmark 006 rerun: `YES`
- ready for merge: `YES`
- final status: issue #3 implementation complete
- merged PR: pending
- residual risks: real inference-compatible CLI certification, richer Slice
  03/#43 Need derivation and the controlled Benchmark 006 measurement remain
  separate work; none blocks issue #3
