# FetchCore consumer adapter

Tracking: #324

## Purpose

AgentsOrch consumes FetchCore through a late-bound retrieval adapter. The frozen
internal retrieval path remains only as migration/benchmark compatibility until
the post-equivalence retirement tracked by #329.

The adapter boundary is:

```text
AgentsOrch QueryPlan
  -> KnowledgeSearchProvider
  -> FetchCoreBackendAdapter
  -> FetchCore backend
  -> FetchCore SearchResult mapping
  -> AgentsOrch SearchResult
  -> existing EvidenceCandidate normalization
  -> ContextResolver
```

## Parallel backend ids

```text
local-semantic          / fetchcore-local-semantic
solr                    / fetchcore-solr
opensearch              / fetchcore-opensearch
qdrant-vector           / fetchcore-qdrant-vector
```

The old ids remain available only when explicitly selected for compatibility,
historical benchmarks and existing indexing/diagnostic callers. The builtin
`solr-knowledge` provider selects `fetchcore-solr` for new serving requests;
the local-first default provider has not changed.

Builtin backend registration is now request-scoped: selecting a FetchCore backend
does not register unrelated legacy backends. FetchCore remains late-bound and
unavailability fails closed; there is no automatic fallback to the in-tree Solr
implementation. This is a partial #329 migration: physical backend/indexer and
CLI retirement is deliberately deferred until dependent paths are migrated.

## Legacy implementation isolation

Production FetchCore backend selection now avoids eager imports of in-tree
ingestion and post-acquisition reranking internals. Legacy public ingestion
exports remain available on demand. The experimental reranking kernel remains
available to controlled callers; product requests still fail closed before
acquisition because no scorer has been promoted. Lazy loading does not change
that gate.
See [internal retirement inventory](fetchcore-internal-retirement-inventory.md)
for the classification and removal gates. This does not yet remove internal
backend implementations.

## Late binding

FetchCore is a separate repository/package.

AgentsOrch therefore does not import FetchCore at package import time and does not
make the base package depend on cross-repository credentials.

The adapter imports FetchCore only when a `fetchcore-*` backend is executed.

If FetchCore is unavailable, execution fails closed with category `unavailable`.

## Contract ownership

AgentsOrch owns:

- Context QueryPlan / QuerySignal provenance;
- EvidenceCandidate;
- ContextResolver;
- ContextView and requirement satisfaction.

FetchCore owns:

- retrieval-native QuerySignal/SearchIntent;
- SearchScope/SearchRequirement;
- backend capability contracts;
- SearchResult;
- source observations/query-match evidence.

The adapter reconstructs AgentsOrch-owned value objects from serialized FetchCore
mappings rather than passing FetchCore runtime objects directly into Context
Resolution.

## Capability drift

The adapter has an explicit capability declaration per extracted backend.

At execution time, the installed FetchCore backend capability mapping must match
the adapter declaration exactly. Drift fails closed as `schema_mismatch`.

## Equivalence result and migration

The first bounded serving-equivalence gate is complete.

#326 / PR #328 recorded **PASS** for frozen Benchmark 006 Solr serving behavior:

- internal Solr: 3/3 initial GT, 3/3 final GT;
- FetchCore Solr: 3/3 initial GT, 3/3 final GT;
- false coverage: 0 in both;
- measured Ground Truth ranks: identical.

On 2026-10-06 this evidence was accepted as sufficient for product migration.
No additional equivalence round is required merely to repeat the same claim.

Next migration work is #329:

```text
AgentsOrch governed acquisition intent
  -> FetchCore consumer adapter
  -> FetchCore retrieval
  -> AgentsOrch EvidenceCandidate
  -> ContextResolver / RequirementSatisfaction / ContextView
```

New generic retrieval implementation belongs in FetchCore. AgentsOrch retains
only the consumer boundary and its governed context semantics.
