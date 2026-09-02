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

Embeddings, vector search, LTR and GraphRAG remain outside these implementations.
