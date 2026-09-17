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

### Experimental post-acquisition reranking

Reranking is deliberately separate from candidate acquisition. Its neutral
configuration can identify a scorer and semantic version, set a positive
bounded window, and pass scorer-specific scalar parameters:

```yaml
context_providers:
  repository-knowledge:
    adapter: knowledge-search
    settings:
      backend: solr
      retrieval:
        reranking:
          enabled: true
          scorer:
            id: example-reranker
            version: v1
          window_size: 20
          parameters:
            instruction: code-relevance
```

That schema is **not a promotion signal**. While #120 is producing controlled
evidence, ordinary product execution with `retrieval.reranking.enabled=true`
fails closed before candidate acquisition with
`state=experimental_not_promoted`. There is no built-in scorer, vendor, model,
endpoint or window default, and the product provider does not silently fall
back to baseline after an attempted rerank.

The experimental boundary used by #120 is instead:

```text
one frozen acquisition/capture
    -> bounded normalized candidate pool
        +-> R0: captured baseline ordering
        +-> R1: explicit experimental scorer -> RerankingKernel
```

R0 and R1 reuse the same captured candidate identities, original ordering,
provider-native scores, source/revision/checksum provenance, candidate budget
and candidate-set fingerprint. R1 does not call a `KnowledgeSearchBackend`,
increase K, restore an out-of-scope result, change QueryPlan/P6, or admit a new
candidate.

A concrete scorer implementation is registered independently from
`KnowledgeSearchBackend`. Ordinary scorer resolution is deliberately blocked
while the capability is unpromoted. Controlled benchmark/replay code must make
that choice explicit with `allow_experimental=True`; only then is the scorer
resolved by exact `scorer.id` + `scorer.version`.

`RerankingKernel` owns deterministic ordering and scorer-output validation.
`RerankScorer` owns only scoring of the supplied bounded window. The stable tie
order is rerank score descending, then original rank, then stable candidate
identity. Candidates outside the window retain their baseline order. Scorer
failures, identity/version mismatches, duplicate/missing/extra scorer outputs,
and invalid scores fail explicitly; controlled execution has no silent
fallback.

Rerank score is an **experimental ordering signal**, not authority or canonical
Resolver relevance. The experiment deliberately preserves
`EvidenceCandidate.score`, `query_alignment_score`, trust, authority hints,
query-match evidence, provenance, revision and checksum. The current Resolver
continues to evaluate and normatively sort evidence using its existing
contracts. Therefore a better R1 ordering is evidence that a scorer may be
worth promoting; it is not evidence that the current product Resolver already
consumes that ordering as a new ranking dimension.

This distinction is required because `EvidenceCandidate.score` is the
provider-native retrieval score used by existing Resolver ranking and relevance
eligibility. Overwriting it with a rerank score would silently change its
meaning. Reusing `query_alignment_score`, authority or trust would also change
existing requirement-satisfaction or governance semantics. Any future product
promotion must define an explicit composition contract rather than repurpose
those fields.

`RetrievalBackendCapabilities.reranking` is retained only as a
non-authoritative compatibility/reserved shape from the initial #115 schema. It
is not consulted to authorize or deny reranking. Reranking ownership is
post-acquisition and backend-neutral regardless of whether the acquisition
backend is Solr, OpenSearch, Qdrant or another compatible implementation.

`RerankInput` captures the already bounded candidate set, scoring query, window,
scorer identity/version and semantic scorer parameters. Its candidate-set
fingerprint is distinct from the scorer-specific input fingerprint, and
`RerankResult` adds a deterministic output fingerprint. Ground truth and
benchmark labels are not runtime scoring fields. Latency, timestamps and cost
are operational telemetry and do not alter semantic replay identity.

Scorer-facing query construction is independently frozen as
`agentsorch.rerank-query` version `1`. It preserves typed `exact`, `reference`,
`semantic` and `hint` groups in stable order and is independent from dense
embedding serialization.

The controlled R0/R1 rules are frozen in
[`benchmarks/benchmark-120-reranking-protocol.md`](benchmarks/benchmark-120-reranking-protocol.md).
The Architecture Guardian pre-experiment review is recorded in
[`validation/issue-120-reranking/architecture-guardian-pre-experiment.md`](validation/issue-120-reranking/architecture-guardian-pre-experiment.md).
A product activation or new Resolver ordering signal remains outside #120 and
requires evidence/promotion review through #123 and an explicit follow-up
contract.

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
OpenSearch dense/hybrid, concrete reranker selection, LTR and GraphRAG remain
outside this slice.
