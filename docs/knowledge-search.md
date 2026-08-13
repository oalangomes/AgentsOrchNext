# Knowledge Search backends

Knowledge Search is retrieval infrastructure. It finds bounded, normalized
results; it does not decide authority, requirement satisfaction, coverage,
selection, or projection.

```text
ContextResolver
    -> KnowledgeSearchProvider
        -> KnowledgeSearchBackend
            -> LocalSemanticBackend
            -> future backends (for example Solr)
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
  satisfied.
- `SearchResult` preserves result identity, canonical source identity, score,
  content, matched terms/signals, classification metadata, and provenance
  needed for normalization.
- `KnowledgeSearchResponse` records backend status, results, duration, and
  passive diagnostics.

Backend-native scores remain retrieval signals. The Context Resolver still
owns normalization policies, ranking, trust, authority, relationship traversal,
requirement satisfaction, coverage, and final evidence selection.

## Declarative selection

```json
{
  "adapter": "knowledge-search",
  "settings": {
    "backend": "local-semantic",
    "backend_settings": {
      "max_matches": 60
    }
  }
}
```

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
and duration.

The context-resolution report exposes `telemetry.knowledge_search_calls` with
provider, backend, mode, status, candidate count, truncation, and duration.
Backend identity is also retained on each normalized candidate for provenance.

Solr, indexing, embeddings, vector search, and GraphRAG are outside this
contract implementation and can be added later without changing the Resolver.
