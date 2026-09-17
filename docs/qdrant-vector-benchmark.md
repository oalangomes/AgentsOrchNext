# Qdrant vector-only benchmark

Issue: #102

This backend measures dense semantic retrieval against the frozen Solr +
Projection v3 Benchmark 006 baseline. It is an experiment first, not a backend
replacement decision.

## Architecture

```text
RepositoryIndexer
  -> KnowledgeDocument
  -> ProjectionV3Compiler (backend-neutral current Projection v3)
  -> ProjectedKnowledgeRecord
  -> deterministic embedding serialization
  -> embedding provider
  -> Qdrant cosine search
  -> QdrantVectorBackend
  -> SearchResult
  -> existing ContextResolver
```

There is no second repository knowledge model. The embedding serializer consumes
only fields already emitted by Projection v3.

## Vector-only fairness boundary

Enabled:

- the same canonical repository corpus and chunks;
- current Projection v3;
- deterministic document/query serialization;
- one frozen embedding model for indexing and search;
- Qdrant cosine similarity;
- explicit repository/revision/type/path payload filters;
- Projection v3 structural evidence after retrieval for the existing Resolver.

Disabled:

- BM25 or lexical fallback;
- sparse retrieval;
- dense+sparse fusion;
- reranking;
- HyDE;
- LLM query expansion;
- multi-query fan-out;
- benchmark-specific vocabulary.

Dense similarity does not create fake lexical proof. The backend deliberately
returns no matched query terms, matched query signals or QueryMatchEvidence from
cosine similarity alone. Grounding still requires actual normalized evidence.

## Snapshot contract

Each repository snapshot records repository/revision, corpus checksum,
Projection v3 version/fingerprint, embedding provider/model, vector dimensions,
and embedding-serializer version/fingerprint. Search fails closed when those
contracts drift.

Rebuild uses a new concrete Qdrant collection, validates it, switches a
repository-scoped alias, and removes the old collection after activation.

Interrupted processes can leave non-active concrete generations behind. The
store can inspect repository-owned generations separately from the active alias
target and explicitly clean only orphaned generations. Cleanup re-resolves the
active alias immediately before each deletion so an alias switch observed after
the initial inventory does not delete the newly active generation. `reset`
remains the explicit destructive operation and removes both the repository alias
and all concrete generations owned by that repository namespace.

Collection lifecycle ownership is deterministic and scoped by:

- the configured Qdrant collection prefix, for example `agentsorch-vector` or an
  ablation-specific prefix;
- the repository-derived alias owned by that prefix.

Collections from another repository, another benchmark prefix, or unrelated
Qdrant data are outside that cleanup scope.

## Local setup

Start Qdrant:

```bash
docker compose --profile qdrant up -d qdrant
```

The benchmark CLI defaults to a local Ollama embedding endpoint and the
`embeddinggemma` model. Make the model available before running:

```bash
ollama pull embeddinggemma
```

Defaults:

```text
QDRANT_URL=http://localhost:6333
QDRANT_COLLECTION=agentsorch-vector
OLLAMA_URL=http://localhost:11434
QDRANT_EMBEDDING_MODEL=embeddinggemma
```

The embedding provider is an interface; Ollama is the reproducible local
benchmark implementation, not part of the KnowledgeSearchBackend contract.

## CLI

```bash
python -m agentsorch.qdrant_cli bootstrap

python -m agentsorch.qdrant_cli rebuild \
  --workspace /path/to/repository \
  --repository owner/repository \
  --revision <revision>

python -m agentsorch.qdrant_cli collections \
  --repository owner/repository

# Dry-run by default: reports planned deletions and performs no DELETE requests.
python -m agentsorch.qdrant_cli cleanup \
  --repository owner/repository

# Explicit destructive application for orphaned generations only.
python -m agentsorch.qdrant_cli cleanup \
  --repository owner/repository \
  --apply

python -m agentsorch.qdrant_cli reset \
  --repository owner/repository
```

Use `--collection <prefix>` before the command when operating on an alternate
benchmark/ablation namespace. Cleanup never crosses into a different prefix.

The dry-run output records the active collection, owned collections and exact
`planned_deletions`. Applied cleanup remains idempotent and preserves the active
generation.

Installed packages also expose `agentsorch-qdrant`.

## Benchmark 006

Frozen Solr baseline:

```text
corpus              oalangomes/NeuroTrack_MS
revision            74ce3244956a65baed61f1dae6f498cb2be4f3b7
Projection          v3
initial GT          1/3
final GT            3/3
false coverage      0
provider cap        80
request cap         100
min alignment       0.45
planning/follow-up  deterministic
```

Run the vector arm:

```bash
bash benchmarks/006/native/run-qdrant.sh /path/to/NeuroTrack_MS
```

The native harness still has the historical argument name `--solr-index`.
The Qdrant runner supplies its own rebuild snapshot artifact through that
argument only because the frozen harness validates common snapshot keys there.
Retrieval is configured as `qdrant-vector`; this arm does not search Solr.

Ground truth is still applied only after execution through the existing
Benchmark 006 validator.

A result below 3/3 remains useful evidence. Hybrid retrieval must be evaluated
in a separate follow-up only after vector-only evidence exists.
