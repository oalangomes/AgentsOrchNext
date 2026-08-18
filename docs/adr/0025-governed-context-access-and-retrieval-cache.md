# ADR 0025: Governed context access and retrieval cache

## Status

Accepted.

## Context

AgentsOrch already separates governed knowledge needs from concrete retrieval
technology:

- `ContextNeed` describes the provider-independent knowledge delta required by
  governed work;
- `ContextResolver` owns authority, requirement satisfaction, coverage,
  selection and projection;
- context providers and Knowledge Search backends retrieve and normalize
  candidates without deciding canonical truth;
- `ExecutionContextEnvelope` is the immutable, executor-independent contract
  for one concrete `Execution` and carries effective permissions, context-access
  mode and semantic capability grants;
- replay does not rerun providers, executors, validators or other external
  effects.

The next product capability must support external documentation and other
network-backed knowledge sources, potentially exposed to coders and agents
through MCP. Multiple executions may request the same remote knowledge in a
short period, which creates avoidable latency, cost, rate-limit pressure and
repeated network access.

At the same time, caching or MCP must not create a second knowledge authority,
bypass context policy, mutate an immutable Execution contract, make Redis part
of canonical state, or allow a cached result to satisfy a `ContextNeed` merely
because it exists.

## Decision

AgentsOrch adopts **governed context access** as the execution-facing mechanism
for requesting additional knowledge and adopts a **replaceable context retrieval
cache** as an infrastructure optimization behind authorized provider access.

The normative flow remains:

```text
Governed work
  -> ContextNeed
  -> context/access policy
  -> existing governed knowledge
  -> eligible provider resolution when still needed
  -> EvidenceCandidate[]
  -> ContextResolver
  -> RequirementSatisfaction / governed Evidence
  -> ContextView
```

External discovery, MCP and caching do not create a parallel context pipeline.
They enter and leave through the same provider-independent context semantics.

The following boundaries are normative:

```text
ContextNeed != ProviderQuery
ProviderFetchResult != Evidence
Cache hit != ContextNeed satisfaction
TTL != semantic freshness
MCP != ContextResolver
Redis != canonical state
ContextAccessReceipt != ExecutionContextEnvelope
External-provider access != direct executor network access
```

## Context access contracts

The implementation introduces or evolves the following contracts without
creating a new aggregate root.

### ContextAccessRequest

`ContextAccessRequest` is an execution-scoped request to obtain additional
knowledge through governed context capabilities. It identifies, when
applicable:

- Demand/LifecycleInstance/StageInstance/Execution scope;
- the `ContextNeed` or governed reason for the request;
- subject/question/knowledge intent;
- effective classification and source constraints;
- freshness requirement;
- causation/correlation metadata.

An executor requests **knowledge**, not a concrete infrastructure implementation.
It must not need to choose `Context7`, Solr, a Web provider, GitHub or another
backend directly unless an explicit organization-owned policy intentionally
exposes such a choice.

### ProviderQuery

`ProviderQuery` is the provider-facing, provider-independent retrieval intent
produced after policy and routing decisions. It may carry normalized query
terms/signals, knowledge type, source constraints, authorization scope,
freshness requirement and bounded retrieval limits.

It does not carry authority or requirement-satisfaction decisions.

Existing `ContextProvider`, `ContextQuery`, `SearchIntent`, `SearchScope` and
Knowledge Search contracts remain valid. `ProviderQuery` must evolve or adapt
those existing structures rather than create a competing universal retrieval
pipeline.

### ProviderFetchResult

A cacheable provider implementation may materialize a `ProviderFetchResult`
representing the result of an authorized retrieval operation before governed
selection. It preserves enough information for deterministic normalization and
cache validation, including where applicable:

- provider/adapter identity and contract version;
- query fingerprint;
- retrieval timestamp;
- source identity/revision/checksum;
- content or content reference;
- provider diagnostics needed for normalization;
- security/classification metadata safe to persist.

`ProviderFetchResult` is retrieval data. It is **not** `Evidence`, does not carry
canonical authority and cannot mark a `ContextNeed` satisfied.

Providers still return normalized `EvidenceCandidate` values through the
existing governed provider boundary. A provider may use a fetch result and a
retrieval cache internally to produce those candidates.

### ContextAccessReceipt

`ContextAccessReceipt` is the auditable record of one governed context-access
operation. It records, when applicable:

- execution and ContextNeed references;
- policy/capability decision reference;
- provider and source references;
- safe query fingerprint rather than sensitive raw query material;
- cache outcome (`hit`, `miss`, `bypass`, `negative-hit` when supported);
- Evidence/EvidenceCandidate refs resulting from the access;
- freshness decision;
- timing and causation/correlation metadata.

The receipt records what was authorized and used without becoming canonical
knowledge itself.

## ExecutionContextEnvelope and dynamic access

ADR 0016 remains authoritative: the `ExecutionContextEnvelope` is immutable once
execution starts, and required `ContextNeed`s must be satisfied or explicitly
waived before a runnable envelope is created.

Therefore governed dynamic access follows these rules:

1. the envelope may grant a semantic capability such as `request-context` and
   an effective context-access mode;
2. invoking that capability does not mutate or replace the original envelope;
3. supplemental/exploratory knowledge retrieved during the same Execution is
   recorded through context-access requests/receipts and Evidence provenance;
4. dynamic retrieval must not retroactively pretend that a required pre-run
   ContextNeed had been satisfied when the Execution started;
5. if execution discovers a new **required** knowledge gap that must be part of
   the governed execution contract, the current execution reports that gap or
   inability and lifecycle policy composes a subsequent Execution/envelope after
   resolution rather than silently mutating the current envelope;
6. a pure infrastructure retry may reuse the same immutable envelope only under
   the existing ADR 0016 rules.

This preserves both useful tool-like context access and the immutable execution
contract.

## External provider access and direct network access

Access to an authorized external context provider and direct network access by
an executor are separate capabilities.

A valid policy may permit:

```text
request-context = allowed
external-context-provider = allowed
direct-network-access = denied
```

In that case an executor can request knowledge that the AgentsOrch context plane
retrieves through an authorized external provider while the executor itself has
no arbitrary network egress.

Prompt instructions are not sufficient enforcement for `direct-network-access
= denied`. Concrete enforcement belongs to `CapabilityBinding`, adapter,
sandbox or runtime environment and must be testable where the capability is
claimed as enforced.

## MCP boundary

MCP is an optional protocol facade over AgentsOrch application/runtime
capabilities. It is not a domain authority and does not own context resolution.

An AgentsOrch MCP server may expose operations equivalent to requesting context,
reading permitted context/state, or other governed capabilities, but those
operations call the same application contracts used by non-MCP clients.

The MCP layer must not:

- select authority or satisfaction rules;
- bypass `ContextNeed`, policy or Resolver semantics;
- bind lifecycle definitions to a concrete external provider;
- make an MCP server the source of canonical Demand state.

A service such as Context7 may be implemented as an external documentation
provider behind the AgentsOrch provider boundary. AgentsOrch does not depend on
Context7 or any equivalent vendor for its core semantics.

## Retrieval cache

AgentsOrch defines a replaceable `ContextRetrievalCache` infrastructure
contract. The core/domain model does not depend on Redis.

At minimum the cache abstraction supports semantics equivalent to:

```text
get(cache-key) -> cache lookup result
put(cache-key, cacheable fetch result, cache policy)
invalidate(selector) when supported
```

Initial implementations may include:

- `NullContextRetrievalCache`;
- process-local `MemoryTTLContextRetrievalCache`;
- optional shared `RedisContextRetrievalCache`.

A deployment may compose a process-local L1 cache with a shared Redis L2 cache.
This is an operational choice, not a lifecycle semantic.

### What may be cached

The primary cache target is authorized **provider retrieval output** such as a
`ProviderFetchResult` or equivalent provider-owned retrieval representation.

Normalized `EvidenceCandidate` or projected `ContextView` caching may be added
later only when their semantic invalidation keys are proven. They are not
required by this ADR.

Canonical Demand state, approval state and requirement satisfaction are never
owned by the retrieval cache. A cached value may be reused as retrieval input,
but it must still pass the normal normalization, Resolver, authority,
satisfaction and projection rules applicable to the current request.

## Policy before cache

Authorization and provider eligibility are evaluated before a cache entry may
be used.

The forbidden flow is:

```text
cache hit
  -> return knowledge
  -> check policy later
```

The required flow is:

```text
ContextNeed / ContextAccessRequest
  -> effective policy and scope
  -> provider eligible?
  -> cache lookup inside that authorized boundary
  -> provider fetch on miss when allowed
```

A result cached by a more permissive execution must not leak into an execution
that is not authorized to access the same provider/source/classification.

Cache keys and lookup validation therefore include or partition by the semantic
inputs necessary to prevent cross-boundary reuse, such as organization/tenant,
provider/adapter version, normalized query fingerprint, source constraints,
authorization/security scope, provider settings and any policy/config revision
that changes retrieval semantics.

Sensitive raw queries, secrets and proprietary terms must not be embedded in
human-readable cache keys. Deterministic hash/HMAC fingerprints are used where
appropriate.

## Freshness and TTL

Semantic freshness and cache TTL are deliberately separate.

- **Freshness requirement** belongs to the governed knowledge need/access
  semantics and answers whether previously retrieved information is recent
  enough for the current request.
- **TTL** belongs to cache storage policy and answers how long an entry may
  remain available for reuse consideration.

An entry may still exist in Redis while being too old to satisfy the current
freshness requirement. Such an entry is treated as stale for that request and
must not be reused as if fresh.

Revision-addressed immutable sources may support long cache retention. Mutable
or `latest` sources require shorter or revision-aware policies. TTL classes are
organization/provider configuration, not hardcoded core truth.

## Negative caching and stampede control

Short-lived negative caching for deterministic provider outcomes such as
`not_found` or bounded unavailable results is permitted when it does not hide a
freshness/policy change. Negative TTLs should be shorter than equivalent
positive-cache retention unless the provider semantics prove otherwise.

A shared cache may implement single-flight/short-lease behavior to reduce cache
stampedes. Such coordination is an operational optimization only. It must not
be used as the concurrency mechanism for CanonicalDemandState or the Demand
event stream.

Cache unavailability degrades to a cache miss or explicit cache diagnostic. It
must never bypass authorization, fabricate Evidence, alter canonical state or
make lifecycle correctness depend on Redis availability.

## Persistence and large content

The cache is not the durable evidence/source store.

Implementations may store bounded payloads inline or store metadata plus a
content reference when payloads exceed configured limits. Durable source,
Evidence and audit persistence follow their own governed contracts.

Secrets and data prohibited by classification policy must not be persisted in
cache merely because the cache is transient.

## Replay

Replay remains side-effect free.

Replaying Demand history or an Execution audit:

- does not call Context7, Web, Solr, Redis or another provider/cache to
  reconstruct historical meaning;
- does not repeat external context requests;
- reconstructs governed state from persisted domain events/state projections and
  references;
- uses persisted `ContextAccessReceipt`/Evidence provenance when historical
  context-access audit is required.

A cache hit/miss is operational evidence about an original access, not a command
to repeat that access during replay.

## Relationship with existing knowledge search

ADR 0007 and `knowledge-search.md` remain valid.

Solr, LocalSemantic and future search technologies remain replaceable retrieval
infrastructure. Search/backend-native scores do not become authority. The
Context Resolver continues to own ranking, trust, authority, requirement
satisfaction, coverage and final evidence selection.

External documentation providers follow the same principle. A Context7-like
provider may retrieve high-quality documentation, but the provider and cache do
not decide that the knowledge is sufficient or canonical.

## Consequences

- repeated external retrieval can be reduced without turning cache into truth;
- multiple coders/MCP clients can share retrieval work through an optional Redis
  cache while preserving organization/security boundaries;
- Context7 or another documentation service can be added/replaced without
  changing lifecycle or executor contracts;
- MCP remains a transport/integration facade instead of becoming an alternative
  runtime;
- dynamic context access is auditable without mutating the immutable execution
  envelope;
- required knowledge discovered after execution start cannot be silently added
  to the original contract;
- cache behavior can be tuned independently from semantic freshness;
- Redis outages reduce efficiency, not correctness;
- direct executor egress can be denied while governed external provider access
  remains available.

## Non-goals

This ADR does not define:

- a universal browser agent;
- a proprietary web search engine;
- a complete enterprise DLP implementation;
- a production corporate egress proxy/firewall;
- a Context7 clone;
- Redis as mandatory infrastructure;
- final MCP tool names or transport deployment;
- a universal provider-routing DSL;
- ContextView caching;
- Graph/GraphRAG semantics;
- a new aggregate for context access;
- permission to mutate `ExecutionContextEnvelope` after execution starts.

## Required regression proof

Implementation issues derived from this ADR must collectively prove at least:

1. existing governed knowledge is reused before unnecessary external retrieval;
2. policy/provider eligibility is evaluated before cache lookup/use;
3. an unauthorized execution cannot consume an otherwise valid cached entry;
4. cache hit still traverses normal candidate normalization and Resolver
   governance;
5. cache presence never directly marks a `ContextNeed` satisfied;
6. semantic freshness can reject an entry whose storage TTL has not expired;
7. sensitive query material is absent from cache keys and persisted audit where
   prohibited;
8. external provider results retain source/revision/checksum/provenance;
9. `ContextAccessReceipt` distinguishes provider/cache behavior without becoming
   canonical truth;
10. required pre-execution ContextNeeds remain enforced before envelope
    creation;
11. dynamic supplemental context access does not mutate the existing envelope;
12. newly discovered required context causes governed follow-up/new execution
    semantics rather than retroactive envelope mutation;
13. replay performs zero provider/cache/network calls;
14. Redis/cache failure cannot corrupt or replace CanonicalDemandState;
15. L1/L2 or equivalent cache implementations preserve identical domain
    semantics;
16. provider replacement preserves lifecycle semantics;
17. direct-network denial and external-provider allowance remain distinguishable;
18. no MCP-specific path bypasses the normal context-resolution contracts.
