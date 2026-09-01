# ADR 0030: Optional Neo4j relationship graph provider

## Status

Proposed.

Tracking issue: #89.

## Context

AgentsOrch already defines the architectural boundary that a graph database must
respect:

```text
sources of truth
    -> providers
    -> EvidenceCandidate / EvidenceRelationship
    -> Context Resolver
    -> governed state
    -> projection
    -> ContextView
```

ADR 0007 deliberately kept a graph database out of the mandatory runtime and
defined Solr as an optional, replaceable knowledge-search backend. ADR 0008
states that graph and semantic retrieval must use provider-independent intents;
Cypher, Solr syntax, or another physical query language must not enter canonical
contracts. ADR 0027 further establishes that source-proven lexical facts belong
to canonical Repository Knowledge and may be projected into Solr, a future graph
projection, or another backend without making the projection authoritative.

The current codebase also already contains provider-neutral graph vocabulary:

- `GraphQueryIntent` in `agentsorch.contracts`;
- `GraphRetrievalProvider` and `InMemoryGraphProvider` in
  `agentsorch.context.retrieval`;
- `EvidenceRelationship` in `agentsorch.context.resolution`;
- bounded relationship expansion in Context Resolution.

Benchmark 006 B2.2 exposed a concrete reason to make this capability real.
Solr can discover structurally relevant candidates very well, but follow-up
resolution also needs to understand how those candidates connect. A controller
may expose a useful symbol while calling a service through another identifier;
a test may reference the implementation it exercises without declaring that
identifier as one of its own symbols. Search answers "what candidates match?";
a graph can answer "how are these candidates structurally connected?".

The missing capability must not turn Neo4j into a required hop between Solr and
the Resolver. AgentsOrch must still work when no graph database is installed,
configured, reachable, or desired.

## Decision

AgentsOrch will support an **optional relationship graph capability** with
Neo4j as the first external graph implementation.

Neo4j is:

- **disabled by default**;
- **replaceable behind provider-neutral graph contracts**;
- a **derived projection / relationship provider**, never a source of truth;
- complementary to Solr and direct repository providers, not a replacement for
  them;
- read-only during context resolution;
- bounded, auditable, revision-aware, and governed by the Resolver.

The runtime must preserve identical non-graph behavior when the capability is
disabled.

### Architectural shape

The intended data path is:

```text
                         canonical Repository Knowledge
                          /                       \
                         /                         \
                Solr projection               Graph projection
                     |                              |
              search/discovery                Neo4j backend
                     |                              |
                     v                              v
              EvidenceCandidate              typed relationships
                     \                              /
                      \                            /
                       +------ Context Resolver ---+
                                  |
                                  v
                         governed evidence graph
                                  |
                                  v
                              ContextView
```

Neo4j is not inserted as a mandatory serial dependency:

```text
Solr -> Neo4j -> Resolver
```

is explicitly rejected as the required architecture.

Instead, Solr/search providers and graph providers are independently optional
capabilities coordinated by Context Resolution.

### Provider-neutral contracts

The core must not know Neo4j node labels, property names, indexes, driver
objects, or Cypher syntax.

The existing provider-independent contracts are the starting point:

```text
GraphQueryIntent
EvidenceCandidate
EvidenceRelationship
```

The implementation should reuse or evolve `GraphRetrievalProvider` rather than
introducing a second graph-intent abstraction with overlapping semantics.

A native adapter may be required to bridge the existing graph-retrieval
protocol into Context Resolution V2, but that adapter must normalize Neo4j
results before they cross the provider boundary.

Neo4j-specific concepts remain behind the adapter/backend:

```text
GraphQueryIntent
      |
      v
Graph provider adapter
      |
      v
Neo4j parameterized query
      |
      v
normalized graph result
      |
      v
EvidenceRelationship / EvidenceCandidate
```

### Relationship graph versus structural observations

Repository facts and graph relationships are related but not identical.

A source-proven fact such as:

```text
identifier:listMedicationUsages
```

belongs to the provider-neutral structural-evidence contract.

A connection such as:

```text
medicationUsageController.getUsageHistory
    --calls-->
medicationUsageHistoryService.listMedicationUsages
```

belongs to the relationship contract.

The graph implementation must not collapse both concepts into an untyped bag.

The intended evidence shape is conceptually:

```text
EvidenceCandidate
  |- structural observations
  |    |- identifiers
  |    |- references
  |    `- other source-proven structural facts
  |
  `- relationships
       |- calls
       |- imports
       |- depends_on
       |- implements
       |- tests
       `- tested_by
```

The exact structural-observation type is a separate explicit contract evolution.
Neo4j must consume/produce that contract once available rather than teaching
the Resolver Solr fields or Neo4j properties.

### Graph as a projection, not authority

Neo4j stores a rebuildable representation derived from canonical Repository
Knowledge.

Nodes and edges must retain enough coordinates to reconcile back to canonical
sources, including where applicable:

- repository identity;
- canonical `source_ref`;
- revision;
- checksum/source checksum;
- symbol or target identity;
- relationship type;
- provider/projection provenance.

The graph does not gain authority because a relation exists in Neo4j.

A stale or mismatched graph snapshot cannot override fresher canonical source
evidence. If revision/fingerprint proof is unavailable, freshness remains
unknown or the provider is rejected according to policy; it is never silently
upgraded to fresh.

### Navigation does not automatically mean grounding

Graph edges have two different uses:

1. **navigation/discovery** — deciding where bounded follow-up should look next;
2. **grounding** — contributing authority to satisfaction of a ContextNeed.

Those uses must remain distinct.

For example:

```text
A --calls--> B
```

may justify a bounded traversal from A toward B. It does not, by itself, prove
that A or B satisfies a Need.

Only relationship types already accepted by governed requirement semantics, or
future types explicitly added by contract, may contribute to grounding.
Current examples include `implements`, `tests`, and `tested_by` where the
requirement makes them compatible.

Generic relationships such as `calls`, `imports`, `depends_on`,
`related_to`, and references are navigation evidence unless another ADR
explicitly grants them stronger semantics.

A graph-derived path must never recreate self-grounding. Evidence originating
from canonical source A cannot become independent corroboration merely because
the same fact was projected through Neo4j or split into multiple graph nodes.

### Bounded traversal

Every graph operation is bounded before execution.

At minimum the graph intent/provider policy must constrain:

- maximum traversal depth;
- maximum nodes/items returned;
- maximum edges considered;
- allowed relationship types;
- repository/revision scope;
- timeout;
- cross-repository authorization.

Cycle detection and canonical-source deduplication remain Resolver concerns for
relationship expansion. The provider may apply backend safety limits as an
additional bound but must not replace the Resolver's global policy.

The runtime never accepts arbitrary user-generated Cypher as canonical graph
intent. `GraphQueryIntent` is compiled into parameterized backend queries by
the Neo4j adapter.

### Enable/disable semantics

Graph support is opt-in.

A configuration shape equivalent to the following is expected:

```yaml
context_providers:
  neo4j-relationships:
    adapter: graph-retrieval
    enabled: false
    requires_network: true
    capabilities:
      - discovery
      - relationships
    settings:
      backend: neo4j
      uri_env: AGENTSORCH_NEO4J_URI
      user_env: AGENTSORCH_NEO4J_USER
      password_env: AGENTSORCH_NEO4J_PASSWORD
      max_depth: 2
      max_items: 100
```

The exact field names remain implementation detail until the provider schema is
added, but the following behavior is normative:

#### Disabled

When disabled:

- no Neo4j client/driver is created;
- no Neo4j health requirement participates in startup;
- no graph network connection is attempted;
- no graph provider call consumes runtime budget;
- existing Solr/local/provider behavior is unchanged;
- replay remains independent of Neo4j.

Neo4j libraries should be packaged as an optional dependency so installing the
base runtime does not require them.

#### Enabled

When enabled:

- the provider is considered only when the active resolution/profile policy
  includes it;
- context network permission is checked independently from executor network
  permission;
- credentials are read from external environment/secret mechanisms and are
  never persisted in configuration or run artifacts;
- the provider validates graph snapshot/revision compatibility before returning
  evidence where such proof is required;
- failures are normalized into existing provider failure categories;
- fallback is controlled by Context Resolution policy rather than hidden inside
  the Neo4j adapter.

An enabled-but-unavailable graph must not silently fabricate relationships.
If other providers may continue under configured fallback policy they do so; if
a required information need cannot be satisfied without graph evidence, the
Need remains unresolved.

### Write path and read path are separated

Context resolution is read-only.

Graph mutation belongs to repository indexing/projection operations, not to a
normal runtime resolution request.

Conceptually:

```text
WRITE / projection lifecycle

repository
   -> RepositoryIndexer
   -> canonical Repository Knowledge
   -> GraphProjectionCompiler
   -> Neo4jGraphStore


READ / resolution lifecycle

Context Resolver
   -> GraphQueryIntent
   -> Neo4j graph provider
   -> normalized relationships/evidence
   -> Resolver policy
```

A context request must never decide to refresh/rebuild Neo4j implicitly.

### Solr and Neo4j responsibilities

The default intended split is:

| Capability | Solr / search backend | Neo4j / graph backend |
| --- | --- | --- |
| lexical discovery | primary | not primary |
| exact structural search | primary | optional lookup |
| semantic/vector retrieval | backend capability | not required by this ADR |
| relationship traversal | limited/projected support possible | primary external graph implementation |
| global evidence authority | no | no |
| Need satisfaction | no | no |
| canonical source of truth | no | no |

Context Resolution remains the component that decides whether normalized
evidence is relevant, independently grounded, authoritative enough, and within
budget.

### P6 integration

P6 may use graph information for bounded follow-up after the provider-neutral
observation/relationship boundary is explicit.

Examples:

```text
candidate
  -> observed identifier
  -> exact search

candidate
  -> calls/imports relationship
  -> bounded graph expansion
  -> target source/symbol
  -> search or direct relationship evidence
```

Graph traversal must not bypass the existing durable follow-up plan, global
budgets, provenance, candidate x Need evaluation, or self-grounding protection.

Graph support does not authorize benchmark-specific aliases, paths, relationship
types, or ranking rules.

### Replay and audit

Replay never reconnects to Neo4j.

A live graph provider call records enough safe telemetry to explain:

- provider/backend identity;
- graph intent digest or normalized intent;
- repository/revision scope;
- traversal direction;
- allowed relationship types;
- requested/effective depth;
- nodes/edges considered and returned;
- truncation/budget exhaustion;
- followed and rejected relationships;
- normalized failure category;
- snapshot/revision evidence when available.

Persisted normalized evidence and relationship decisions are replayed without
rerunning Cypher or contacting the graph.

Secrets, connection strings containing credentials, and authorization material
must never appear in artifacts.

## Implementation plan

Implementation is intentionally incremental.

### Slice 1 — contract alignment

- audit the existing `GraphQueryIntent`, `GraphRetrievalProvider`,
  `InMemoryGraphProvider`, `EvidenceRelationship`, and native Context
  Resolution V2 boundaries;
- preserve the existing provider-neutral intent unless a concrete gap requires
  explicit versioned evolution;
- complete the provider-neutral structural observation contract needed by P6;
- ensure canonical source identity and provenance can survive Solr and graph
  projections without backend-specific metadata becoming authority.

### Slice 2 — Neo4j projection

- introduce a rebuildable graph projection from canonical Repository Knowledge;
- define deterministic node/edge identity;
- persist repository/revision/projection metadata;
- support rebuild first; incremental synchronization may follow after parity and
  idempotency are proven;
- keep graph writes outside context resolution.

### Slice 3 — optional Neo4j graph backend/provider

- implement Neo4j behind the graph-retrieval abstraction;
- compile bounded `GraphQueryIntent` into parameterized Cypher;
- normalize results into existing evidence/relationship contracts;
- provide health/status diagnostics without making graph health a base-runtime
  dependency;
- package the Neo4j client as optional.

### Slice 4 — native Resolver/P6 integration

- allow configured relationship graph providers to participate in native
  Context Resolution V2;
- reuse the existing relationship authorization, cycle, depth, node-count,
  provenance, and audit machinery;
- allow navigation relationships to improve bounded follow-up without promoting
  them automatically to grounding;
- preserve request-global budgets and durable query-plan semantics.

### Slice 5 — controlled evaluation

- add backend-independent tests using the in-memory graph provider;
- add optional Neo4j integration tests against disposable infrastructure;
- run controlled Context Resolution benchmarks only after the generic contracts
  and regressions pass;
- treat benchmark findings as regressions, never as runtime hints.

## Required regression proof

Before Neo4j can be considered implemented:

1. base runtime works with no Neo4j dependency installed;
2. disabled graph performs zero Neo4j calls;
3. enabled graph uses only authorized repository/revision scope;
4. graph traversal obeys depth/node/edge/time limits;
5. cross-repository traversal remains deny-by-default;
6. graph failures are typed and observable;
7. replay performs zero Neo4j calls;
8. canonical source identity survives graph projection and round trip;
9. same-source graph nodes cannot manufacture independent corroboration;
10. source A may legitimately lead to independent source B while preserving
    provenance;
11. navigation-only edges cannot satisfy a Need by themselves;
12. compatible grounding relationship types retain existing Resolver semantics;
13. stale/mismatched graph projections cannot override canonical source
    evidence;
14. Solr-only behavior remains unchanged when graph is disabled;
15. no Neo4j, Cypher, benchmark, or corpus-specific vocabulary leaks into
    canonical Resolver policy.

## Alternatives considered

### Make Neo4j mandatory

Rejected.

It would turn a replaceable retrieval capability into a runtime infrastructure
dependency, violate the local/optional provider direction of ADR 0007, and make
graph availability a prerequisite even when search/direct evidence is enough.

### Replace Solr with Neo4j

Rejected.

The B2.2 diagnostic showed that Solr's lexical and structural channels can rank
a useful independent controller very highly. Relationship traversal solves a
different problem. Replacing a working discovery backend would collapse search
and relationship concerns unnecessarily.

### Store all relationships only in Solr

Not selected as the strategic graph implementation.

Solr may continue carrying relationship fields useful for search and bounded
single-hop discovery, but a dedicated graph provider is better suited to
explicit multi-hop traversal, relationship inspection, and future graph-backed
capabilities. The Resolver contract remains the same either way.

### Let providers follow relationships internally

Rejected.

Provider-local traversal would hide authorization, cycle handling, global
limits, and audit from Context Resolution. Providers normalize evidence;
governed composition owns the cross-provider decision.

### Treat Neo4j paths as authoritative grounding

Rejected.

A derived graph representation does not gain authority merely because it is
structured. Grounding remains an explicit Resolver decision backed by canonical
identity, provenance, compatible relationship semantics, and independent
evidence.

## Consequences

Positive:

- AgentsOrch gains first-class relationship traversal without becoming
  graph-dependent;
- Solr remains focused on discovery while Neo4j specializes in graph traversal;
- the same Resolver can work with Neo4j, the in-memory graph provider, or a
  future graph backend;
- P6 can evolve from symbol-only discovery toward structural relationship-aware
  follow-up;
- source provenance and authority stay outside backend-specific ranking/storage;
- local/offline operation remains possible.

Costs:

- Repository Knowledge gains another projection lifecycle to maintain;
- snapshot/revision parity between canonical knowledge, Solr, and Neo4j must be
  observable;
- graph traversal introduces additional latency and budget dimensions;
- graph schemas and relationship extraction require deterministic versioning;
- integration tests need disposable Neo4j infrastructure when that optional
  backend is exercised.

## Explicit non-goals

This ADR does not:

- make Neo4j mandatory;
- replace Solr;
- introduce GraphRAG as the canonical retrieval model;
- add LLM-generated graph edges as trusted facts;
- implement vector search in Neo4j;
- grant `calls`, `imports`, or generic dependency edges automatic grounding
  authority;
- change Benchmark 006 budgets, ranking, ContextNeed fixtures, or ground truth;
- change P6 multi-observation alignment semantics;
- change request-global candidate or targeted-pass budgets;
- introduce benchmark-specific graph nodes, aliases, or edges.
