# Spike — capability mediation for governed execution

> **Status:** architectural and feasibility research; no production contract,
> adapter, Product Gate, provider policy, or executor integration is changed by
> this document.
>
> **Decision:** `PROCEED_TO_EXPERIMENT` — with the narrow experiment specified
> below, not with a production MCP implementation or a new core abstraction.

## Scope and method

This spike tests the proposition that an executor can remain useful for real
engineering work while sensitive operations are exposed through governed
AgentsOrch capabilities instead of unrestricted filesystem, network, MCP, or
knowledge-source access.

It reviewed current `main` at `4cd1737` (synchronized with `origin/main`), the
canonical contracts, ADRs 0016, 0018, 0025, 0026, current lifecycle code and
tests, Product Gate #12, and the A2/A2b/A2c/A2d research. Authority order is
`docs/document-authority.md`: the status and implementation observations below
do not amend the accepted target contracts.

The Architecture Guardian DECISION precheck applies AG-01, AG-02, AG-04,
AG-05, AG-08, AG-09, AG-10, AG-11, AG-13, AG-14, AG-15, AG-16, and AG-20.
The central guardrail is that a mediated result remains evidence/proposal; it
cannot become a lifecycle decision merely because it arrived through a tool.

## Executive conclusion

The desired direction is substantially already present in the target
architecture:

```text
ExecutionContextEnvelope
  -> semantic CapabilityGrant + effective permissions + discovery mode
  -> CapabilityBinding / adapter / provider implementation
  -> bounded result + provenance + receipt
  -> Resolver / validation / gate / reducer decide what is canonical
```

`request-context` is already the deliberately narrow precedent. ADR 0025
defines `ContextAccessRequest`, `ProviderQuery`, `ProviderFetchResult`, and
`ContextAccessReceipt`; it explicitly allows an executor to request governed
external context while direct executor network access is denied. The reference
Developer policy already declares `inspect-targeted-source` and
`request-context`, and Slice 04B implements a related post-execution,
single-candidate targeted context-gap path.

The conclusion is therefore **not** to create `ExecutionCapabilitySet` as a
new persisted primitive, and not to create a shell-command facade. The smallest
delta to test is a runtime-resolved, execution-scoped **derived capability
surface** (a non-canonical view of existing envelope grants, effective
permissions, binding eligibility, scope, and environment guarantees). It
should become a persisted/public contract only if the experiment shows that the
existing `CapabilityBinding` and ADR-0025 contracts cannot losslessly carry the
needed invocation and receipt facts.

Capability mediation is not a replacement for containment. It reduces the
*authorized application path* only when the executor cannot bypass it. If a
malicious or buggy executor retains direct shell, network, host filesystem,
credential, unmanaged MCP, or plugin access, mediation merely adds a nicer
route alongside the same trust boundary. A2/A2b/A2c/A2d provide precisely this
counter-evidence for the investigated Codex CLI profile.

## What we know

| Observation | Classification | Evidence |
| --- | --- | --- |
| The semantic envelope already contains capability grants, effective permissions, discovery mode, scope, provenance, expected outputs, and an immutable checksum. | `CONFIRMATION` | [ADR 0016](../../adr/0016-execution-context-envelope.md), [canonical envelope](../../execution-context-envelope.md), `ExecutionContextEnvelope` in `src/agentsorch/lifecycle/definitions.py`. |
| A grant is distinct from a binding. The former is executor-facing semantic authorization; the latter selects an implementation. | `CONFIRMATION` | [ADR 0016](../../adr/0016-execution-context-envelope.md), [canonical vocabulary](../../canonical-vocabulary.md). |
| Current `CapabilityBinding` is intentionally small: `id`, semantic capabilities, `implementation_kind`, availability probe, and allowed scopes. `ExecutionPolicy` chooses an available binding only after it satisfies required capabilities. | `CONFIRMATION` | `src/agentsorch/lifecycle/definitions.py`, `src/agentsorch/lifecycle/configured.py`, [reference bindings](../../reference-packs/new-project-v1/capability-bindings/bindings.yaml). |
| Permission is resolved separately from semantic capability, and the process adapter fails closed unless it proves every grant and denial it claims to enforce. | `CONFIRMATION` | `src/agentsorch/execution/adapters.py`, `tests/test_process_backed_lifecycle_executor.py`. |
| Envelope v5 already binds mutable work to source/workspace/base revision/read-write scope and an isolation reference. Foundation B observes changes and keeps the result proposal-only. | `CONFIRMATION` | `src/agentsorch/lifecycle/definitions.py`, `src/agentsorch/lifecycle/mutable_execution.py`, [current status](../../current-status.md). |
| A context access request is a target contract in ADR 0025, but no `ContextAccessRequest`, `ContextAccessReceipt`, or retrieval-cache implementation is present in `src/`. | `OPPORTUNITY` | [ADR 0025](../../adr/0025-governed-context-access-and-retrieval-cache.md); repository search. |
| The implemented Slice 04B path accepts at most one structured `gap_candidate`, validates scope/provenance/correlation, invokes the Resolver, and blocks invalid claims without an external resolver call. It is not an interactive tool protocol. | `CONFIRMATION` | `src/agentsorch/lifecycle/implementation_validation.py`; [Slice 04](../../lifecycles/new-project-v1-slice-04-implementation.md). |
| Replay is contractually and operationally side-effect free: it must not rerun providers, executors, validators, promotion, or context access. | `CONFIRMATION` | [ADR 0025](../../adr/0025-governed-context-access-and-retrieval-cache.md), AG-13, lifecycle tests and current status. |
| MCP is already explicitly positioned as an optional facade/transport, not a Resolver, canonical state, or domain authority. | `CONFIRMATION` | [ADR 0025](../../adr/0025-governed-context-access-and-retrieval-cache.md), [context packs](../../context-packs.md). |
| For Codex CLI 0.153.2, A2c proved a bounded external environment with provider-only egress for the frozen run, but A2d could not attest the complete effective model tool plan, source-loader trace, or provider-side instructions/tools. | `THREAT` | [A2c report](A2c/report.md), [A2d report](A2d/report.md). |
| Current Codex governed compatibility remains fail-closed: project/configuration isolation, arbitrary MCP denial, external-directory denial, and a complete tool plan are not certified. | `THREAT` | [A2 compatibility report](../issue-12-codex-governed-compatibility.md), [A2d report](A2d/report.md). |
| Product Gate #12 distinguishes approved targeted inspection/direct dependency navigation from broad rediscovery; it does not treat every post-view read as Context Escape. | `CONFIRMATION` | Issue #12 and [Product Gate readiness](../../exec-plans/issue-12-product-gate-readiness.md). |

## What we infer

1. `CapabilityBinding` already models **which implementation can satisfy a
   semantic need**, but it cannot by itself represent the effective composition
   for one running execution: grant, resolved permission partition, scope,
   budget, context/access policy, provider route, environment guarantee, and
   attestation.
2. That composition does not require a new canonical entity yet. It is a
   deterministic, execution-scoped projection of existing facts. Calling it
   `ResolvedExecutionCapabilitySurface` in an experiment makes its derived
   status explicit and avoids confusing it with `CapabilityBinding` or an
   authoritative `ExecutionCapabilitySet`.
3. `request-context` is the best first mediated capability because ADR 0025
   has already specified its authority, cache, provenance, and replay
   boundaries. `repository.inspect` is a plausible second capability only when
   it is demonstrably narrower than the executor's filesystem/shell grant.
4. A mediated capability can be backed by native executor support, an
   AgentsOrch service/provider, or a governed provider, but those alternatives
   must be selected outside lifecycle semantics. A native implementation must
   prove equivalent scope, audit, and enforcement; otherwise it is merely an
   executor permission, not satisfaction of the mediated contract.

## What we believe

- A small semantic surface can improve useful constrained work by giving an
  executor an auditable path to ask for information without direct broad
  discovery or egress.
- The likely first value is *better handoff repair*, not generic tool access:
  a legitimate targeted gap becomes an explicit Resolver-mediated request or a
  bounded `context_gap`, rather than broad rediscovery.
- A common facade could serve Codex, Copilot, OpenCode, a workflow, and a
  corporate agent without changing lifecycle semantics, provided it receives
  an unforgeable execution binding and the environment removes alternate paths.
- MCP is a reasonable interoperability facade, but it is insufficient by
  itself to provide isolation, identity binding, authorization, provenance,
  replay safety, or reliable availability attestation.

These are hypotheses, not implementation conclusions.

## What we need to test

- Whether a bounded mediated `request-context` actually improves completion or
  reduces broad rediscovery compared with a strongly isolated executor that has
  no usable discovery path.
- Whether the executor can be prevented from using direct filesystem/network,
  shell, unmanaged MCP/plugin, or session state paths while the mediated
  capability remains usable.
- Whether the existing ADR-0025 request/receipt shape is sufficient for an
  in-execution call, including cancellation, duplicate delivery, and resume,
  or needs explicit versioned contract evolution.
- Whether the same test can use two executor adapters without changing the
  lifecycle/Resolver policy or evidence semantics.
- Whether mediation moves trust rather than reduces it: AgentsOrch, the
  capability service, its provider, and the adapter/environment still form a
  clear, attestable trust boundary.

## Current architecture map

```text
Demand / LifecycleInstance / StageInstance
  -> ExecutionPolicy (organization selection constraints)
  -> CapabilityBinding (available implementation candidate)
  -> ContextNeed -> Resolver -> Evidence -> ContextView
  -> immutable ExecutionContextEnvelope
       grants + permissions + discovery mode + scope + provenance
  -> LifecycleExecutor -> executor-specific Adapter -> executor/model
  -> ExecutionResult (proposal / operational evidence)
  -> Artifact validation -> GateEvaluation -> Approval
  -> StageOutcome -> Transition -> CanonicalDemandState

Existing dynamic-context target path (ADR 0025):
executor request-context
  -> ContextAccessRequest
  -> policy + scope + budget decision
  -> eligible provider/cache
  -> EvidenceCandidate -> Resolver
  -> ContextAccessReceipt + bounded supplemental evidence
  -> executor continues, or reports required context_gap
```

The first path is implemented through proposal/gate/replay boundaries. The
second is accepted architecture but has no general interactive invocation
surface yet. Slice 04B's gap flow is valuable evidence for its downstream
governance, not proof that it is a live capability API.

### Capability model assessment

| Concept | Current owner / representation | Spike conclusion |
| --- | --- | --- |
| Capability | Semantic work function, e.g. `request-context`, `unit-tests`. | Keep semantic and backend-neutral. Prefer work outcomes over shell verbs. |
| Capability grant | `ExecutionContextEnvelope.capability_grants`. | Keep as the per-execution authorization input. It must not imply a concrete tool. |
| Capability binding | Organization configuration mapping capability to available implementation. | Keep for selection; enrich only if experiments prove missing durable facts. |
| Permission | Envelope effective permission partition, resolved before dispatch. | Keep distinct: `repository.inspect` does not implicitly grant shell or network. |
| Enforcement | Adapter plus `ExecutionEnvironment` and provider-side controls. | Must be mechanically tested; no prompt-only claim. |
| Provider/tool | Replaceable infrastructure behind a binding or provider boundary. | Keep outside core lifecycle semantics. |
| Environment guarantee | Compatibility/environment evidence such as staging mount, egress restriction, config isolation. | Keep separate from authorization; it cannot silently manufacture a capability. |
| Invocation/receipt | `Execution`/Receipt mechanics plus ADR-0025's proposed access request/receipt. | Reuse them; only persist a new fact if exact replay/audit cannot be achieved otherwise. |

## Candidate architecture

### A. Preferred: extend the existing governed-context path

This is the only candidate to take to the experiment.

```text
Executor adapter
  -> facade (MCP, native API, or CLI/SDK transport)
  -> application service: invoke granted capability
       verifies execution/session binding, grant, permission, scope, budget,
       idempotency key, and current policy
  -> existing ContextAccessRequest / Resolver / provider boundary
  -> bounded response + Evidence refs + ContextAccessReceipt
  -> executor receives only permitted result material
```

The authoritative request is a semantic request, not `curl`, `grep`, or a raw
provider query. A request that exposes a source selector must validate it
against the envelope's repository/read scope and the applicable policy before a
provider/cache lookup. The executor may request; AgentsOrch decides.

For a **supplemental** result, the original envelope remains immutable. For a
new required knowledge delta, the service returns a structured inability/gap;
the lifecycle later creates a new Need, ContextView, Execution, and envelope.

### B. Not selected: executor-owned native capabilities normalized afterward

The adapter could let an executor use its own search/filesystem/web tool and
then report it as if it were `repository.inspect` or `external.query`.

This is acceptable only if the executor can prove equivalent scope enforcement,
complete call provenance, result/source provenance, and replay-safe receipts.
The A2d unknown effective tool surface makes it unsuitable for Codex now. It
also risks converting tool telemetry into a second context plane. Do not use it
as a fallback that silently widens authority.

## Small semantic surface for the experiment

The experiment should expose one capability first, and at most two:

| Candidate | Why it is semantic | Existing basis | Scope for this spike |
| --- | --- | --- | --- |
| `request-context` | Request a knowledge delta under policy; it does not select a provider. | ADR 0025; Developer policy. | **Required first capability.** Targeted repository or approved external context only. |
| `repository.inspect` | Inspect a bounded source target/relationship without granting general shell. | `inspect-targeted-source`, read scope, repository providers. | Optional second capability, only after A works. |
| `validation.run` | Request configured validation evidence, not arbitrary command execution. | Configured validation runner and receipts. | Out of minimal experiment; candidate follow-up. |
| `artifact.propose` / `context-gap.raise` | Lifecycle-native proposal/report interfaces. | Existing result/gap protocol. | Already exercised elsewhere; do not reimplement as tools. |

Do not add `read_file`, `grep`, `curl`, `git_status`, `pytest`, or
`list_directory` as capability contracts. They are potential adapter/provider
mechanisms, not the semantic surface.

## Responsibility matrix

| Responsibility | AgentsOrch Core | Capability Surface | ExecutionEnvironment | Adapter | Executor | Provider |
| --- | --- | --- | --- | --- | --- | --- |
| Lifecycle/state/approval/transition authority | Owns | Must not own | Must not own | Must not own | Must not own | Must not own |
| Resolve policy, grant, scope, budget | Owns | Enforces request decision | Supports | Projects fail-closed | Receives only effective constraints | Receives bounded query |
| Authenticate execution/session | Defines required binding facts | Verifies/binds every call | Protects channel/credentials | Establishes session binding | Presents opaque proof | Does not infer lifecycle identity |
| ContextNeed/authority/satisfaction | Owns Resolver | Calls existing application contract | None | Maps protocol only | Requests, never decides | Returns candidates only |
| Semantic capability-to-implementation selection | Owns policy/binding selection | Uses resolved selection | Makes selected route reachable | Translates selected route | Does not choose hidden tools | Implements selected backend |
| Host FS/process/network/credential containment | Sets required guarantees | Cannot substitute | **Primary enforcement** | Adds executor controls | Must remain within boundary | Enforces own auth/ACL |
| Source/evidence provenance/currentness | Owns acceptance rules | Returns refs/receipts | Preserves observed boundary facts | Normalizes safe facts | Cannot self-attest authority | Supplies source/revision diagnostics |
| Side-effect classification/idempotency | Owns semantic rule | Requires idempotency key/receipt | Contains duplicate process effects | Maps retries/cancellation | Avoids autonomous retry | Provides idempotent operation where applicable |
| Replay | Owns replay/no-effect rule | Serves persisted receipt only; no call | No restart | No invocation | No action | No request |

## Threat and failure analysis

| Threat | Failure mode | Required mitigation / experiment assertion |
| --- | --- | --- |
| Capability escalation | Request widens provider, repository, paths, classification, or budget. | Derive every request constraint from envelope + current policy; reject unknown/non-granted names; assert no provider call on rejection. |
| Tool bypass | Executor discovers native MCP/plugin/tool outside surface. | Start only in a profile with independently attested absence/denial; record surface attestation. A2d means Codex 0.153.2 is not currently such proof. |
| Direct shell bypass | Executor reads/searches or spawns processes despite only mediated inspection. | Deny shell mechanically, test child process attempts, and ensure mediation still succeeds. |
| Direct network bypass | Executor queries external source instead of governed provider. | Internal network/egress policy; assert direct TCP/DNS/HTTPS attempts fail while approved provider call is receipted. |
| Stale context | Cached/old response appears current enough. | Resolver evaluates source revision/currentness/freshness; cache TTL never equals semantic freshness. |
| Cross-repository scope escape | Query or source ref escapes unit/repository boundary. | Canonicalize and validate target before provider/cache; negative test no external provider call/no Evidence. |
| Malicious/buggy executor | Forges execution ID, receipt, evidence, grant, or “approved” result. | Opaque session-bound credential; server derives identity; validate result provenance; executor output never grants authority. |
| Misleading tool result | Provider content/diagnostics are accepted as truth. | Normalize to candidates; Resolver still applies authority, relevance, trust, and coverage. |
| Replay | Replay re-invokes provider/tool/side effect. | Persist request/receipt/evidence refs; replay-only test asserts zero service/provider/executor calls. |
| Non-idempotent side effect | Retry repeats write/publication/external mutation. | Minimal experiment read-only; any later side-effect capability requires idempotency key, durable intent/receipt, reconciliation, and explicit approval semantics. |
| Tool explosion | Each shell command becomes public capability. | Admit capabilities only where a policy/evidence/lifecycle distinction requires one; keep concrete commands under bindings. |
| Latency/cost explosion | Executor loops on fine-grained requests or cache misses. | Per-execution call/token/time budgets, request deduplication, bounded response, and receipts; compare total lifecycle cost. |

## MCP assessment

**Classification: `RECOMMENDED_WITH_CONSTRAINTS`.**

MCP is appropriate as one facade because it can make the same semantic surface
available to heterogeneous executors. It is not recommended as a core-domain
dependency or as a proof of safety. Native API and CLI/SDK facades must call the
same application service and produce the same audit facts.

Minimum constraints:

1. The MCP server has no independent Resolver, lifecycle, or canonical-state
   policy. It calls the same capability application contract as non-MCP clients.
2. The adapter establishes an execution-scoped, opaque, short-lived session
   binding before the executor starts. The server derives `Demand`,
   `StageInstance`, `Execution`, grant, and scope from that binding; callers
   cannot supply arbitrary IDs as authority.
3. Tool registration is an allowlist derived from the resolved surface. The
   executor must be physically unable to discover/use another MCP server in the
   governed environment. Per A2d, a configured-list diagnostic is not a full
   effective-tool-plan attestation.
4. Each invocation carries an idempotency/correlation key and creates an
   auditable request/receipt. Read-only results are candidates/evidence;
   proposal and authority remain distinct.
5. The server distinguishes read, proposal, and side-effect capabilities. A
   side-effect tool cannot be replayed merely from its receipt and cannot imply
   approval.
6. Tool names, schemas, and MCP transport details remain adapter/facade details.
   The core persists semantic request/receipt facts only when necessary for
   lifecycle audit and replay.

## ExecutionEnvironment assessment

The evidence supports this division:

```text
Capability surface = preferred governed work path
ExecutionEnvironment = indispensable containment and complementary enforcement
```

The environment must still enforce host filesystem projection, canonical
workspace protection, process spawning, direct network, credentials, persistent
state, unmanaged MCP/plugin discovery, and privilege escalation. Adapter
permissions are useful defense in depth but cannot substitute for external
containment when the adapter cannot attest its whole effective surface.

A2b showed why an executor sandbox alone was insufficient for provider-only
egress. A2c demonstrated a narrow Docker/proxy environment for one frozen
Codex run, while A2d left complete tool/source surface unknown. This supports
the above split but does not certify an environment profile or a Codex mediated
binding.

## Minimal falsifiable experiment

### Objective

Test `request-context` with a small read-only implementation task whose correct
completion needs one deliberately omitted, policy-eligible repository fact.
Use one frozen executor/model only if its environment can provide the stated
negative controls. A deterministic process fixture is acceptable for the first
protocol/replay phase; do not run a costly Product Gate benchmark yet.

### Arms

| Arm | Executor environment | Available work path | Expected discriminating result |
| --- | --- | --- | --- |
| A — direct/native baseline | Normal controlled direct environment. | Native inspection/discovery allowed. | Establish completion/cost and observed direct accesses. |
| B — strongly isolated | No shell, direct FS discovery beyond seed context, network, MCP/plugins, or external source access. | No additional capability. | Cannot complete or raises a bounded gap; demonstrates the cost of removal. |
| C — contained + mediated | Same containment as B. | Only `request-context` facade bound to one execution and one target scope. | Completes or correctly raises an unresolved governed gap, without direct bypass. |

The task, baseline revision, initial ContextView, model/options, deadline, and
validation rubric are frozen across arms. C is not compared with a different
model or larger hidden prompt. The service response is selected through the
existing Resolver rather than injected as a benchmark answer.

### Measurements available now

- lifecycle IDs, envelope/checksum, policy/binding selection, state events,
  ContextNeeds, ContextViews, Evidence/provenance, proposal/validation/gate
  outcomes, currentness/replay behavior;
- process timing/result/usage when an adapter exposes it;
- existing resolver/provider-call budgets and gap events;
- Foundation B source-change facts for mutable follow-up work.

### Instrumentation required before C

- `ContextAccessRequest` and `ContextAccessReceipt` persistence or an exactly
  equivalent append-only audit representation, including grant/policy/scope,
  query fingerprint, provider/cache decision, evidence refs, timing, causation,
  and idempotency key;
- capability-service call counts, budget-exhaustion/denial reasons, and
  executor-surface attestation reference;
- environmental probes for forbidden direct shell, filesystem, network,
  unmanaged MCP/plugin, credential, and process paths;
- source-use classification to distinguish approved targeted inspection, direct
  dependency navigation, unexpected inspection, broad rediscovery, and
  external rediscovery;
- evaluator labels for correctness/architectural fit and relevant source use.

### Acceptance matrix

| AC | Proof | Negative proof |
| --- | --- | --- |
| C is authorized only for the granted capability and bound execution/scope. | Successful request/receipt contains derived identity and grant/policy refs. | Forged ID, other execution, other repo/path, ungranted capability, or exhausted budget makes zero provider calls and persists no Evidence/approval/transition. |
| C does not bypass containment. | Mediated request returns bounded Resolver-selected evidence. | Shell, direct FS beyond projection, TCP/DNS/HTTPS, extra MCP/plugin, and direct provider attempts fail and are observable. |
| A tool result is not authority. | Result becomes candidate/evidence only and normal gate path remains required. | No direct CanonicalDemandState mutation, Artifact approval, GateEvaluation, StageOutcome, or Transition from tool output. |
| Required new context preserves immutability. | Supplemental result is receipted; required gap creates subsequent governed flow. | Original envelope checksum/payload never changes. |
| Replay is inert. | State reconstructs from facts/receipts. | Zero capability service, provider/cache, executor, validator, network, or side-effect calls. |
| Portability is real. | Repeat C through a second facade/adapter against same semantic service and fixtures. | No executor-specific fields appear in lifecycle/Resolver contracts. |

### Decision rule

Proceed beyond the experiment only if C either completes correctly or raises a
correct bounded gap, **and** all denial/replay/authority assertions hold. It
must show a material reduction in broad rediscovery or a clearer auditable
failure than B without unacceptable latency/cost. If C can be bypassed, lacks
complete surface attestation, or needs a vendor-specific lifecycle branch, the
result is `NO_ARCHITECTURAL_CHANGE` for production and the experiment remains
evidence only.

## Relationship to Product Gate #12 and A2

Product Gate #12 remains unchanged. Its existing categories are useful labels:
mediated targeted inspection is not automatically Context Escape; broad
rediscovery remains a handoff/policy signal. A future metric treatment for
mediated calls must be proposed as a new protocol/arm, never silently folded
into current A/B/C ground truth.

A2/A2b/A2c/A2d are input evidence, not work to repeat. They establish the
important adverse condition: capability mediation cannot be trusted to narrow
an executor that retains un-attested alternate tool/source paths. The experiment
therefore begins with containment and surface-attestation preconditions, not
with a Codex MCP implementation.

## Architecture impact and final decision

| Conclusion | Impact |
| --- | --- |
| Existing semantic grants, bindings, envelope, resolver, receipts, and gap rules fit the candidate direction. | `CONFIRMATION` |
| ADR 0025 provides a narrow target contract for `request-context`; its runtime invocation surface is the smallest missing feasibility seam. | `OPPORTUNITY` |
| A derived resolved capability surface may aid adapters, but a persisted `ExecutionCapabilitySet` is premature. | `NO_CHANGE` |
| Direct executor tools and unknown effective surfaces can bypass mediation; Codex 0.153.2 is not certified for this experiment's containment claim. | `THREAT` |
| MCP can be a facade only with execution-bound authorization, allowlisted discovery, receipts, and independently enforced containment. | `NEEDS_EXPERIMENT` |
| Environment containment remains required even when mediated capabilities are available. | `CONFIRMATION` |
| Side-effect capabilities, a general repository-inspection API, and persistence shape beyond ADR 0025 must wait for evidence. | `NEEDS_EXPERIMENT` |

**Final decision: `PROCEED_TO_EXPERIMENT`.** The next artifact should be a
small, separately reviewed experiment plan with an AC-to-test-to-evidence
matrix for the read-only `request-context` case. It must not alter
`src/agentsorch`, Product Gate #12, retrieval defaults, or any production
executor/MCP adapter until that plan is accepted.

## Architecture Guardian decision review

### Verdict

`PASS WITH CONCERNS`

### Scope reviewed

Research-only candidate for an execution-facing capability facade, dynamic
context access, containment, and executor portability.

### Invariants checked

AG-01, AG-02, AG-04, AG-05, AG-08, AG-09, AG-10, AG-11, AG-13, AG-14, AG-15,
AG-16, AG-20.

### Findings

- **MAJOR:** an MCP facade without independently enforced alternate-path denial
  would create a parallel convenience path, not a governed boundary. A2d's
  missing complete tool plan is concrete evidence. Minimum correction: make
  complete surface attestation and negative bypass probes a precondition.
- **MAJOR:** treating a capability response as automatic context satisfaction
  or canonical truth would violate Resolver authority. Minimum correction: use
  ADR-0025 candidate/receipt flow and prove normal Resolver traversal.
- **MINOR:** `ExecutionCapabilitySet` could duplicate grant/binding/permission
  semantics and create schema drift. Minimum correction: use a clearly named
  derived experiment view until a lossless persisted need is demonstrated.

### Missing regression proof

The acceptance matrix above, especially zero-call assertions for denial and
replay, and the two-facade portability proof.

### Scope drift

None. This report introduces no runtime, adapter, provider, benchmark, or
Product Gate behavior.

### Minimal next action

Review and approve the minimal read-only experiment plan; then implement only
the disposable experiment harness and its evidence capture outside production
runtime contracts.
