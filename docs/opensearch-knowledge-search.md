# OpenSearch Knowledge Search

OpenSearch is an optional persistent `KnowledgeSearchBackend` that consumes the
**same Projection v3** used by the Solr backend.

It exists to test backend substitutability, not to introduce another repository
knowledge model.

```text
RepositoryIndexer
    -> KnowledgeDocument
        -> SolrProjectionCompiler (Projection v3)
            -> ProjectedKnowledgeRecord
                -> Solr
                -> OpenSearch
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
