# Standalone Retrieval Extraction Boundary

Status: **EXTRACTED — EQUIVALENCE ACCEPTED; INTERNAL RETIREMENT TRACKED BY #329**

Tracking: #322  
Consumer adapter: #324  
Equivalence gate: #326  
Post-equivalence cleanup: #329

## Frozen source

The extraction starts from these immutable refs:

| Source | Ref | Purpose |
| --- | --- | --- |
| AgentsOrchNext main | `2c85d455c1a8ceed53e128068d0c1da1a5e048cd` | canonical extraction baseline; includes finalized Benchmark 007 Codebase Memory study |
| PR #300 | `8655d4757f8668b3bc544e896ce0a1df645cc620` | SAP benchmark assets plus generic large-corpus/indexing fixes discovered before provider-runtime closure |

PR #300 remains scientifically blocked by provider/runtime infrastructure. That does not block extraction of its generic indexing fixes or the SAP Commerce knowledge implementation.

## Decision

Repository Knowledge and retrieval become an independent product/subsystem.

AgentsOrch remains the owner of governed work semantics and becomes a consumer of the extracted retrieval product.

```text
Repository sources
  -> ingestion/indexing
  -> canonical repository knowledge
  -> search/vector/graph projections
  -> retrieval application boundary
  -> consumers

Consumers:
  - AgentsOrch
  - MCP clients
  - GAC / code-lake integration
  - benchmarks
```

The standalone core MUST NOT depend on:

- ContextNeed
- ContextView
- ContextResolver
- Demand
- Lifecycle / Stage
- Executor
- Artifact / Gate
- CanonicalDemandState

## Existing package boundary

Primary extraction source:

```text
src/agentsorch/knowledge/**
```

The package already contains the main standalone capability families:

- repository acquisition/indexing;
- canonical KnowledgeDocument/evidence;
- safe scan and corpus policy;
- incremental indexing;
- multi-repository orchestration and manifests;
- structural extraction;
- KnowledgePack contracts;
- SAP Commerce KnowledgePack;
- Projection v3;
- embeddings;
- fusion/RRF;
- reranking;
- Solr/OpenSearch/Qdrant adapters.

## Direct coupling audit

At the frozen main ref, direct `agentsorch.context` imports inside `src/agentsorch/knowledge/**` were found only in eight files:

| File | Coupling | Extraction treatment |
| --- | --- | --- |
| `reranking_query.py` | `QuerySignal`, `QuerySignalType` | ADAPT: standalone retrieval signal contract |
| `search.py` | provider/request/candidate contracts + query signal | SPLIT: retain retrieval contracts; move AgentsOrch provider normalization to compatibility adapter |
| `reranking_runtime.py` | `EvidenceCandidate` | ADAPT: rerank `RetrievalHit`/standalone candidate, then bridge in AgentsOrch |
| `backends/solr.py` | `QueryMatchEvidence` | MOVE semantic match-evidence contract into standalone retrieval domain |
| `projection_semantics.py` | `QuerySignal`, `EvidenceObservation`, `QueryMatchEvidence` | MOVE/ADAPT generic retrieval evidence contracts |
| `backends/local_semantic.py` | query/evidence contracts | MOVE/ADAPT generic retrieval evidence contracts |
| `backends/qdrant_vector.py` | query/evidence contracts | MOVE/ADAPT generic retrieval evidence contracts |
| `repository/knowledge_provider.py` | AgentsOrch provider/request/candidate contracts + `stable_id` | STAY/ADAPTER: this is an AgentsOrch-facing provider over repository knowledge, not standalone core |

Only `repository/knowledge_provider.py` directly imported `agentsorch.contracts` in the audit.

No direct `agentsorch.lifecycle`, `agentsorch.configuration`, or `agentsorch.models` imports were found inside `knowledge/**`.

This supports extraction by boundary surgery rather than rewrite.

## Contract ownership

### Standalone retrieval owns

The exact Python names may evolve, but the standalone product owns these semantics:

```text
RepositoryIdentity
RevisionIdentity
SourceIdentity
KnowledgeDocument
KnowledgeEvidence
KnowledgeProvenance
KnowledgeRelationship

SearchIntent
SearchScope
RetrievalSignal
RetrievalHit
RetrievalResult
RetrievalCapabilities

EvidenceObservation
QueryMatchEvidence
```

`EvidenceRelationship` should move only to the extent that it represents source-derived repository/retrieval relations. Any AgentsOrch-specific authority/satisfaction meaning remains outside the standalone contract.

### AgentsOrch owns

```text
ContextNeed
ContextQueryPlan
ContextProviderDefinition
ContextProviderResult
ContextResolutionRequest
EvidenceCandidate
RequirementSatisfaction
ContextResolver
ContextView
```

The compatibility direction is:

```text
standalone RetrievalHit
        ↓
AgentsOrch retrieval adapter
        ↓
EvidenceCandidate
        ↓
ContextResolver
```

The standalone package does not know that `EvidenceCandidate` exists.

## MOVE

Move with minimal semantic change:

- `knowledge/repository/indexing.py`
- source scan/admission and corpus policy
- source/revision/provenance/checksum identity
- document extraction and chunking
- incremental indexing and persistence
- repository source materialization
- orchestration / collection manifests
- canonical repository evidence
- structural evidence extraction: symbols/imports/references/calls/framework
- KnowledgePack contracts/default packs
- SAP Commerce pack and its extractors/resolution
- `projection.py`
- `projection_semantics.py` after generic contract extraction
- `embedding.py`
- `fusion.py`
- `retrieval.py`
- `reranking.py`
- backend adapters after removal of Context-owned imports

## ADAPT / SPLIT

### `knowledge/search.py`

The file currently combines two concerns:

1. backend-neutral search contracts/normalization;
2. AgentsOrch Context Provider conversion.

The standalone product keeps (1). The AgentsOrch compatibility layer keeps (2).

`SearchResult` is already documented in code as the retrieval result **before conversion to EvidenceCandidate**, making it a natural extraction seam.

### Query signals

Current retrieval receives `agentsorch.context.query.planning.QuerySignal`.

The standalone product must own a retrieval-native equivalent with only acquisition/retrieval semantics. AgentsOrch QueryPlanning translates to it at the adapter boundary.

No lifecycle, Need, authority, satisfaction or planner provenance semantics may leak into backend-native query DSLs.

### Match/observation evidence

`EvidenceObservation` and `QueryMatchEvidence` are already consumed by Projection/search backend code. Their generic source-derived/query-match semantics should be extracted into standalone retrieval contracts.

AgentsOrch-specific interpretation of those values remains outside the retrieval package.

### Reranking runtime

Post-acquisition reranking must operate over standalone retrieval candidates/hits.

AgentsOrch may rerank before or after its conversion adapter only if equivalence tests prove the same semantics. The standalone kernel does not consume `EvidenceCandidate`.

## STAY

Remain in AgentsOrch:

- repository `knowledge_provider.py` semantics that adapt repository knowledge into Context Provider contracts;
- Context provider eligibility;
- Context Resolution;
- QueryPlanning persistence/replay semantics;
- RequirementSatisfaction;
- authority/currentness policy above retrieval;
- Context projection/budgeting;
- lifecycle/execution/artifact/gate concerns;
- governed AgentsOrch MCP facade.

## PR #300 extraction rule

Do not merge scientific conclusions that did not execute.

Extract only proven implementation assets relevant to the standalone product, including as applicable:

- large-corpus safety/capacity support;
- deterministic fallback for overlapping rich structural chunk spans;
- SAP Commerce KnowledgePack/indexing semantics;
- Projection relation-contract corrections;
- benchmark/scenario assets as evidence fixtures.

Do not convert the blocked G0/G1 run into a product claim.

## Equivalence gate

Extraction succeeds only when the independent package reproduces the frozen retrieval behavior where semantics/configuration are intentionally unchanged.

Minimum checks:

- canonical source identity preserved;
- repository/revision identity preserved;
- deterministic checksums/currentness preserved;
- Projection v3 semantic contract preserved or an explicit compatible fingerprint migration is documented;
- backend capability validation remains fail-closed;
- lexical/dense/hybrid channel provenance preserved;
- fusion behavior remains reproducible;
- Benchmark 006 relevant GT recovery remains reproducible;
- no new false grounding is introduced by the AgentsOrch compatibility adapter;
- SAP pack activation remains explicit and deterministic.

## Post-equivalence decision — 2026-10-06

The bounded FetchCore Solr serving-equivalence gate from #326 / PR #328 is
accepted as sufficient evidence to proceed with the architectural migration.

Under the frozen Benchmark 006 controls, internal Solr and FetchCore Solr both
recovered 3/3 Ground Truth initially and finally, produced zero false coverage,
and preserved the measured Ground Truth ranks. The recorded treatment provenance
also confirms that the FetchCore execution crossed the adapter/backend boundary.

This is a **bounded product-migration decision**, not a claim that every future
backend, corpus or indexing path is byte-for-byte identical.

Consequences:

- do not add another equivalence round merely to re-prove the same P6 claim;
- FetchCore is the destination for new generic retrieval implementation;
- AgentsOrch remains responsible for governed context intent, result
  normalization into `EvidenceCandidate`, Resolver semantics,
  RequirementSatisfaction, Projection and ContextView;
- duplicated internal retrieval implementations retained for migration/evidence
  are retired under #329;
- historical benchmark selectors/artifacts remain readable for reproducibility.

## New-development freeze

From this extraction baseline onward, new generic retrieval capabilities should not be implemented first in AgentsOrch.

Examples that belong to the standalone product:

- multi-repository retrieval benchmark;
- GraphProjection / Neo4j adapter;
- code-knowledge MCP serving surface;
- intent-conditioned retrieval;
- repository history;
- retrieval-specific telemetry.

AgentsOrch receives these only through the compatibility boundary.

## Extraction sequence

1. Bootstrap standalone repository/package.
2. Extract canonical Repository Knowledge.
3. Extract retrieval contracts and Projection v3.
4. Extract Solr/OpenSearch/Qdrant adapters.
5. Port SAP Commerce pack and applicable #300 fixes.
6. Remove all AgentsOrch Context imports from standalone core.
7. Add AgentsOrch compatibility adapter.
8. Execute equivalence gate.
9. Remove/deprecate duplicated AgentsOrch implementation only after equivalence passes.

## Non-goals of the extraction slice

- no Graph/Neo4j implementation;
- no new MCP tool surface;
- no new multi-repository ranking behavior;
- no new retrieval-intent profiles;
- no Confluence/history expansion;
- no LTR/neural-adapter study;
- no lifecycle/context redesign.
