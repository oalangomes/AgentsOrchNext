# FetchCore consumer adapter

Tracking: #324

## Purpose

AgentsOrch now exposes FetchCore as a parallel retrieval implementation without
removing the frozen internal retrieval path.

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

The old ids remain untouched for the equivalence gate.

## Late binding

FetchCore is currently a separate private repository.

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

## Next gate

No default configuration changes in this slice.

The next phase runs frozen Benchmark 006 with paired implementations:

```text
internal Solr/OpenSearch/Qdrant
vs
FetchCore Solr/OpenSearch/Qdrant
```

Only after equivalence passes should duplicated internal retrieval code be
deprecated or removed.
