# Knowledge Search backends

Knowledge Search is retrieval infrastructure. It finds bounded, normalized
results; it does not decide authority, requirement satisfaction, coverage,
selection, or projection.

```text
ContextResolver
    -> KnowledgeSearchProvider
        -> KnowledgeSearchBackend
            -> LocalSemanticBackend
            -> SolrBackend
            -> OpenSearchBackend
            -> QdrantVectorBackend
```

The Resolver only invokes the generic context-provider contract. The
`KnowledgeSearchProvider` translates the structured Query Plan into a
`SearchIntent`, the authorized corpus and limits into a `SearchScope`, and the
profile needs into `SearchRequirement` values. A backend returns
`SearchResult` values; the provider is the only layer that normalizes them to
`EvidenceCandidate`.

## Contracts

- `SearchIntent` keeps exact terms, semantic terms, hints, and typed
  `QuerySignal` values separate.
- `SearchScope` carries workspace/revision, allowed knowledge types, mode,
  backend settings, and the result limit.
- `SearchRequirement` is a retrieval hint. A backend cannot mark a requirement
  satisfied. Its `id`, `knowledge_type`, `capabilities`, `required`,
  `minimum_relevant`, `target`, and `priority` may guide candidate allocation,
  diversification, or requirement-specific searches. Satisfaction thresholds
  such as `min_alignment_score` remain exclusively in the Resolver.
- `SearchResult` preserves result identity, canonical source identity, score,
  content, matched terms/signals, classification metadata, and provenance
  needed for normalization.
- `KnowledgeSearchResponse` records backend status, results, duration, and
  passive diagnostics.

Backend-native scores remain retrieval signals. The Context Resolver still
owns normalization policies, ranking, trust, authority, relationship traversal,
requirement satisfaction, coverage, and final evidence selection.

## Provider, backend, projection, and dialect identity

These identities are deliberately independent:

```text
provider identity (configured Context Provider and frozen evidence provenance)
    -> backend identity (local-semantic, solr, opensearch)
        -> Projection v3 semantics (shared fields, matching, alignment, scoring)
            -> persistence/query dialect (Solr schema/query string or OpenSearch mapping/DSL)
```

Changing the selected backend does not rename the configured provider or grant
new authority. Solr and OpenSearch consume the same backend-neutral Projection
v3 compiler, canonical reader, query-channel mappings, alignment, score
normalization, structural observations, relationships and bounded diagnostics.
They retain separate settings, transports, persistence lifecycles, physical
schemas/mappings, query compilers, backend IDs, raw-score metadata and telemetry.
Query-match normalization receives explicit provenance so the established
`solr_projection_v3_match` and `opensearch_projection_v3_match` identities remain
distinct. Raw ranks and scores may differ while normalized semantics and Resolver
policy remain shared.

## Backend-neutral retrieval intent

Retrieval mode is product intent and is configured independently from the
selected engine:

```yaml
context_providers:
  repository-knowledge:
    adapter: knowledge-search
    settings:
      backend: solr
      retrieval:
        dense:
          enabled: false
          embedding:
            provider: ollama
            model: embeddinggemma
        hybrid:
          enabled: false
          strategy: rrf
        reranking:
          enabled: false
        ltr:
          enabled: false
      backend_settings:
        # endpoint/index/collection settings remain backend-owned
        ...
```

The `settings.retrieval` block belongs to the product/provider layer: it is
unchanged when `settings.backend` is swapped between compatible engines. It is
therefore one retrieval intent for the provider, not a Solr/OpenSearch/Qdrant
feature switch.

The current acquisition semantics are:

```text
dense=false, hybrid=false -> lexical/structured
dense=true,  hybrid=false -> dense-only
dense=true,  hybrid=true  -> lexical/structured + dense + fusion
dense=false, hybrid=true  -> invalid configuration
```

`rrf` is the only accepted fusion strategy in this foundation. Solr now
declares lexical, dense, and hybrid support; OpenSearch remains lexical-only
pending its dedicated dense/hybrid slice, while Qdrant remains dense-only.
Candidate-acquisition capabilities are validated by the core before backend
execution and unsupported requests fail with the stable
`unsupported_capability` category. There is no silent downgrade or fallback.

Reranking is different from those acquisition capabilities. The neutral
`retrieval.reranking.enabled` toggle remains product-level configuration, but
reranking operates **after** a backend has returned an already bounded candidate
set. Solr, OpenSearch, Qdrant, and future `KnowledgeSearchBackend`
implementations therefore do not own or authorize reranking availability.

Issue #115 deliberately does not implement that post-acquisition stage. Until
#120 provides the backend-neutral reranking boundary, setting
`retrieval.reranking.enabled: true` fails explicitly with
`unsupported_capability` owned by `post_acquisition`. This prevents both backend
coupling and a silent no-op that would otherwise look like successful reranking.

The initial `RetrievalBackendCapabilities.reranking` field is retained only as a
non-authoritative compatibility/reserved shape while #115 is in flight. It is
not consulted to authorize reranking and must not become the ownership boundary
for #120.

The neutral `retrieval` section is never copied into `backend_settings`.
Endpoint/index/collection, transport/security and engine-native tuning remain
owned by each backend adapter.

The reusable embedding boundary lives in `agentsorch.knowledge.embedding`:
`EmbeddingProvider`, `OllamaEmbeddingProvider`, `ProjectionV3EmbeddingSerializer`,
serializer version/fingerprint and vector-dimension validation are independent
from Qdrant. Qdrant keeps ownership of collection naming, payloads, filters,
transport, snapshots and query semantics. Solr/OpenSearch dense slices can
therefore reuse the neutral embedding representation without importing a
Qdrant backend.
For compatibility, a provider definition created before this contract and
omitting `settings.retrieval` keeps its exact historical backend behavior. This
is especially important for the existing Qdrant dense-only benchmark. Once a
neutral `retrieval` section is present, it is authoritative; Qdrant consumes the
neutral embedding provider/model identity and the core validates the requested
mode before search.
## Declarative selection

```json
{
  "adapter": "knowledge-search",
  "settings": {
    "backend": "local-semantic",
    "backend_settings": {
      "max_files_scanned": 1000
    }
  }
}
```

The builtin retrieval candidate budget is 80. An explicit
`context_resolution.max_candidates_per_provider` overrides that default.
Backend-specific `max_matches` remains an optional lower cap, while
`SearchScope.max_results` always controls the maximum number returned to the
core.

These are deliberately different budgets:

```text
retrieval candidate budget (SearchScope.max_results)
    != Resolver selected evidence (governed max_evidence and requirements)
    != ContextView budget (Projector max items and tokens)
```

Increasing the retrieval budget only exposes more already-ranked candidates to
the Resolver. It does not increase selected evidence automatically and does not
change the final ContextView budget.

For compatibility, existing LocalSemantic settings may remain directly under
`settings`; `backend_settings` overrides them. New provider definitions should
use `adapter: knowledge-search` and select a registered backend by ID. The old
`local-semantic-code` adapter ID remains available as a compatibility facade.

Backends are registered with `register_knowledge_search_backend`. Multiple
backends can receive the same immutable `SearchIntent`, which allows backend
comparison without coupling governance to a retrieval implementation.

## LocalSemantic baseline

`LocalSemanticBackend` is the offline, zero-infrastructure implementation. Its
existing scoring, ordering, limits, scanning, slicing, and lexical behavior are
unchanged by the adapter. It emits passive telemetry for candidate counts,
cutoff/truncation, score distribution, match channels, matched query signals,
the complete stable pre-cutoff order, and duration. The ordered telemetry is
generic; benchmark harnesses may correlate it with external ground truth, but
the backend never receives or knows that ground truth.

The context-resolution report exposes `telemetry.knowledge_search_calls` with
provider, backend, mode, status, candidate count, truncation, and duration.
Backend identity is also retained on each normalized candidate for provenance.

`SolrBackend` is the optional persistent BM25 implementation. It projects the
canonical repository corpus, validates revision against an active snapshot,
normalizes raw BM25 into bounded relevance and reports explicit backend errors.
It remains outside the default local bootstrap and requires no Resolver change.
See [`solr-knowledge-search.md`](solr-knowledge-search.md) for schema, lifecycle,
Docker commands and integration tests.

`OpenSearchBackend` is the first backend-parity implementation over the same
backend-neutral Projection v3 contract. It preserves the typed
exact/semantic/reference/hint channel boundaries while compiling them to
OpenSearch Query DSL and uses repository-scoped blue/green aliases for safe full
replacement. It has no dependency on the Solr backend module. See
[`opensearch-knowledge-search.md`](opensearch-knowledge-search.md).

Qdrant remains an experimental dense-vector implementation over Projection v3.
Solr additionally implements opt-in dense KNN and lexical+dense hybrid retrieval
behind the same neutral `retrieval` contract. Dense queries serialize the
structured `SearchIntent` with `ProjectionV3EmbeddingSerializer`, obtain the
query vector through the neutral embedding provider, and execute native Solr
KNN against the vector field. Hybrid mode runs lexical/structured and dense
retrieval independently and fuses their bounded candidate lists with RRF. Each
hybrid result retains its lexical rank, dense rank, fused rank, and per-channel
RRF contribution. Dense similarity never creates lexical matched terms,
matched signals, or `QueryMatchEvidence`; those remain available only from the
lexical channel. Solr vector snapshots persist provider/model/dimension and
serializer identity, and query-time drift fails closed with rebuild required.
OpenSearch dense/hybrid, reranking, LTR and GraphRAG remain outside this slice.
