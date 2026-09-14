# OpenSearch Knowledge Search

OpenSearch is an optional persistent `KnowledgeSearchBackend` that consumes the
**same Projection v3** used by the Solr backend.

It exists to test backend substitutability, not to introduce another repository
knowledge model.

```text
RepositoryIndexer
    -> KnowledgeDocument
        -> ProjectionV3Compiler
            -> ProjectedKnowledgeRecord
                -> OpenSearch lexical / dense / hybrid
```

No OpenSearch-specific `ContextNeed`, query plan, evidence type, Resolver rule,
satisfaction rule, or projector rule exists.

## Local service

OpenSearch is opt-in so the existing Solr development flow is unchanged.

```bash
docker compose --profile opensearch up -d --wait opensearch
```

The development profile uses OpenSearch 3.8.0 in single-node mode with the
Security plugin disabled. This profile is for local development and benchmark
work only.

Defaults:

```text
OPENSEARCH_URL=http://localhost:9200
OPENSEARCH_INDEX=agentsorch-knowledge
```

## CLI

```bash
python -m agentsorch.opensearch_cli bootstrap

python -m agentsorch.opensearch_cli rebuild \
  --workspace /path/to/repository \
  --repository owner/repository \
  --revision <git-revision>

python -m agentsorch.opensearch_cli search "query" \
  --repository owner/repository \
  --revision <git-revision>
```

Installed packages also expose `agentsorch-opensearch`.

## Declarative provider selection

The existing provider contract is unchanged:

```yaml
context_providers:
  repository-search:
    enabled: true
    adapter: knowledge-search
    settings:
      backend: opensearch
      backend_settings:
        url: http://localhost:9200
        index: agentsorch-knowledge
        projection_version: "3"
```

For parity experiments, `OpenSearchSettings` also accepts the existing
`collection` setting as an alias for `index`. This permits a controlled
backend-only substitution of the frozen Benchmark 006 provider configuration.


## Backend-neutral dense and hybrid retrieval

OpenSearch consumes the same retrieval intent as Solr and Qdrant. No
OpenSearch-specific product flag is introduced:

```yaml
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
```

The mode contract remains:

- dense off + hybrid off -> existing lexical/structured path;
- dense on + hybrid off -> native OpenSearch dense-only retrieval;
- dense on + hybrid on -> lexical/structured + dense candidates fused with RRF;
- hybrid on + dense off -> invalid configuration.

Dense and hybrid remain opt-in. The default lexical path does not create vector
fields and does not call an embedding provider.

Embeddings are produced by the backend-neutral `EmbeddingProvider` contract.
OpenSearch owns only its physical vector mapping, indexing lifecycle, native
ANN query and backend telemetry. Engine-native neural inference is not part of
this capability and remains outside #114.

Vector-aware rebuilds persist provider, model, dimensions and Projection v3
serializer identity in the active snapshot. Query-time identity must match that
snapshot exactly; provider/model/dimension/serializer drift fails closed with a
rebuild requirement.

The vector mapping is enabled only for a dense-capable rebuild and uses a
768-dimensional `knn_vector` with HNSW/cosine semantics. Dense queries use the
native OpenSearch KNN query with the same repository/type/path/language/source
scope used by lexical retrieval.

Vector similarity never fabricates lexical grounding. Dense-only results retain
query-independent structural observations, relationships and capability
classification, but expose empty `matched_terms`, `matched_signals` and
`query_matches`. Hybrid results inherit lexical match evidence only when the
candidate actually appeared in the lexical channel.

The initial hybrid strategy is backend-neutral RRF with `k=60`. Telemetry
preserves `lexical_rank`, `dense_rank`, `fused_rank`, per-channel RRF
contributions and embedding identity. #119 remains responsible for comparing
fusion strategies; #114 does not tune RRF against Benchmark 006.

## Projection v3 mapping

Exact/structural Projection v3 channels are mapped as keyword fields, with a
lowercase normalizer where the Solr schema previously supplied
case-insensitive identifier semantics.

Examples:

- `content_identifiers_exact`
- `identifiers_exact`
- `symbols`
- `relation_targets`
- `dependency_targets`
- `route_paths`
- `path_segments`

Semantic channels are analyzed text fields:

- `content`
- `documentation_text`
- `path_text`

Typed query signals keep the same channel restrictions and field/signal boosts
used by the Solr Projection v3 implementation. OpenSearch only compiles those
provider-neutral signals into OpenSearch Query DSL.

## Persistence

Repository projections use blue/green physical indexes with a repository-scoped
alias.

```text
compile complete Projection v3
        -> create new concrete index
        -> bulk write
        -> refresh
        -> validate snapshot + document count + projection fingerprint
        -> atomic alias switch
        -> delete superseded concrete indexes
```

A reader therefore never intentionally observes a partially built projection.

The parity implementation currently makes `sync` perform a safe full
blue/green replacement. Solr's incremental persistence is not duplicated until
the OpenSearch backend proves enough value to justify that additional
complexity.

## Benchmark 006 dense/hybrid comparison

The explicit #114 controlled arms are:

```bash
bash benchmarks/006/native/run-opensearch-lexical.sh /path/to/NeuroTrack_MS /path/to/.venv/bin/python 80
bash benchmarks/006/native/run-opensearch-dense.sh   /path/to/NeuroTrack_MS /path/to/.venv/bin/python 80
bash benchmarks/006/native/run-opensearch-hybrid.sh  /path/to/NeuroTrack_MS /path/to/.venv/bin/python 80
```

The wrappers preserve the frozen Benchmark 006 corpus, Projection v3,
ContextNeeds, QueryPlanning, Resolver/P6, satisfaction thresholds and candidate
budgets. Dense/hybrid rebuilds must prove the expected embedding and serializer
identity before the lifecycle measurement begins. Each explicit arm writes a
`retrieval-arm.json` beside the execution and index artifacts.

The runners are implementation evidence only until those commands are executed
against the frozen corpus. No new OpenSearch dense/hybrid NeuroTrack result is
claimed by this implementation.

## Benchmark 006 parity

The frozen comparison runner is:

```bash
bash benchmarks/006/native/run-opensearch.sh /path/to/NeuroTrack_MS
```

It preserves the Benchmark 006 native controls and changes only the
`KnowledgeSearchBackend` selection from `solr` to `opensearch`.

Solr baseline from issue #3:

```text
initial GT recovery  1/3
final GT recovery    3/3
false coverage       0
provider cap         80
request cap          100
min alignment        0.45
Projection           v3
planning             deterministic
```

Measured OpenSearch result after restoring repository-source path semantics:

```text
initial GT recovery  1/3
final GT recovery    3/3
false coverage       0
provider cap         80
request cap          100
Projection           v3
planning             deterministic
inference            none
```

The first valid OpenSearch execution ended at 2/3 + FC0 and exposed a generic
case-sensitive `repository_source` path lookup defect in the adapter. After
restoring the existing case-insensitive/collision-safe repository-source
contract, the controlled rerun reached 3/3 + FC0 without changing Projection
v3, Resolver/P6 semantics, thresholds, budgets, query vocabulary, or ground
truth.

See
[`validation/benchmark-006-opensearch-parity/README.md`](validation/benchmark-006-opensearch-parity/README.md)
for the two measured executions, root cause, fix, ledger, and Solr comparison.
Backend-neutral naming cleanup exposed by this parity work is tracked in #104.

## Controlled dense/hybrid measurement — 2026-09-08

Issue #114 now has a measured Benchmark 006 lexical/dense/hybrid comparison on
the frozen NeuroTrack_MS corpus.

| Mode | Initial GT | Final GT | False coverage | Initial GT ranks |
|---|---:|---:|---:|---|
| lexical | 1/3 | 3/3 | 0 | — / — / 9 |
| dense-only | 3/3 | 3/3 | 0 | 7 / 5 / 2 |
| hybrid/RRF | 3/3 | 3/3 | 0 | 14 / 12 / 1 |

Dense/hybrid used Ollama `embeddinggemma`, 768 dimensions and the
Projection-v3 embedding serializer. Hybrid preserved channel provenance: the
service/controller initial GT files were dense-only at ranks 7/5 and fused to
14/12, while the test appeared at lexical rank 9 and dense rank 2 and fused to
rank 1.

The same initial GT ranks were measured by the Solr #112 comparison. That
cross-backend reproduction supports the backend-neutral retrieval contract and
current RRF implementation under the frozen Benchmark 006 controls.

Observed end-to-end Context Resolution durations were 1.322 s lexical, 2.591 s
dense-only and 2.593 s hybrid/RRF. Observed full rebuild durations were 6.521 s,
331.688 s and 315.404 s respectively. These are execution observations, not an
isolated backend-latency benchmark and not sufficient to claim a performance
winner across engines.

All three runs still ended with the required ContextNeeds unresolved and the
stage blocked at the RequirementSatisfaction/grounding boundary. That remains
separate evidence from retrieval quality: retrieval recovered final GT 3/3 with
false coverage 0 in every arm.

Full measured record:
[`docs/benchmarks/benchmark-006-opensearch-dense-hybrid-2026-09-08.md`](benchmarks/benchmark-006-opensearch-dense-hybrid-2026-09-08.md).
