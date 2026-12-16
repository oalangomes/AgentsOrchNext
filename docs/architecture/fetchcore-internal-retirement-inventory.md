# Post-FetchCore internal retirement inventory

Tracking: #329 (closed after PR #333; acceptance remains partial). Baseline:
`AgentsOrchNext/main@3eee822bbc9c10da3089f6e779af88fef01286e6`.
This is a migration inventory, not a claim of completed file removal.

## Classification

| Existing AgentsOrch path | Classification | Why not physically remove now? |
| --- | --- | --- |
| `context/query/**`, `context/resolution.py`, `context/models.py` | AGENTSORCH-OWNED | Governed ContextNeed/QueryPlan, Resolver, satisfaction and projection |
| `knowledge/fetchcore_adapter.py` | AGENTSORCH-OWNED ADAPTER | Late-bound translation and normalized evidence, without FetchCore types in lifecycle |
| `knowledge/search.py` | AGENTSORCH-OWNED ADAPTER + COMPATIBILITY | Provider normalization remains here; legacy rerank and retrieval value objects still live alongside it |
| `knowledge/retrieval.py` | COMPATIBILITY/CONSUMER CONTRACT | In-tree configuration/validation is still used by the adapter and legacy callers; no lossy replacement authorized |
| `knowledge/backends/solr.py` | COMPATIBILITY-ONLY | Historical P6 backend, legacy Solr operational CLI and indexing consumers |
| `knowledge/backends/opensearch.py`, `knowledge/backends/qdrant_vector.py` | COMPATIBILITY-ONLY | Legacy explicit backend IDs, integration tests and frozen benchmark tooling |
| `knowledge/backends/local_semantic.py` | COMPATIBILITY / LOCAL BOOTSTRAP | `local-semantic-code` remains the installed-package bootstrap without FetchCore |
| `knowledge/repository/**` (except governed provider bridge) | COMPATIBILITY-ONLY | In-tree indexers, source acquisition, knowledge packs and operational/benchmark callers remain |
| `knowledge/repository/knowledge_provider.py` | AGENTSORCH-OWNED BRIDGE + COMPATIBILITY | Normalizes knowledge into ContextProviderResult; underlying acquisition is a migration liability |
| `knowledge/embedding.py`, `knowledge/fusion.py`, `knowledge/projection*.py`, `knowledge/reranking*.py`, `knowledge/qdrant_sparse.py` | COMPATIBILITY-ONLY | Older in-tree backends and reranking/evaluation paths still reference these kernels |
| `solr_cli.py`, `opensearch_cli.py`, `qdrant_cli.py` | COMPATIBILITY-ONLY | Legacy operational entry points; switching names to FetchCore without porting their contracts would mislead users |

## Current retirement slice

The base knowledge facade and the FetchCore-backed search path no longer
**eagerly import** the in-tree ingestion or post-acquisition reranking modules.
Legacy exports remain available through lazy loading. The reranking kernel is
retained for controlled experimental callers; product requests still reject
unpromoted scorers before acquisition. This is dependency isolation only: it does **not** remove
duplicated implementation code or make FetchCore mandatory.

## Next removal gates

1. Migrate operational indexing/diagnostic CLI consumers to an explicit
   FetchCore-owned operation surface, with observable compatibility behavior.
2. Preserve frozen Benchmark 006 selectors and their immutable evidence; do
   not silently replace historical `internal` execution.
3. Prove per-backend parity at the relevant frozen boundary **only where needed**;
   the accepted Solr *serving* equivalence is not proof of indexing parity.
4. Remove/deprecate each now-unreferenced internal engine and its support kernel,
   with import/build/regression checks and explicit release compatibility policy.
5. Keep local bootstrap usable without FetchCore; any removal of its internal
   local-semantic implementation requires an explicit product decision.

Forbidden scope: new retrieval tuning, semantic changes to Resolver or
RequirementSatisfaction, new backend, changes to approved artifact authority,
or treating replay as a provider invocation.
