# Exec plan — Repository indexing evolution

status: active
branch: feat/repository-indexing-evolution
owner: implementation

## Goal

Evolve repository indexing in small, independently validated deliveries without coupling repository acquisition, canonical knowledge extraction, Solr persistence, or future graph projection.

The user validates and approves each part before implementation proceeds to the next one. No pull request is required during this staged work.

## Architectural invariant

```text
Repository source
      ↓
materialized repository snapshot
      ↓
RepositoryIndexer
      ↓
KnowledgeDocument[]
      ↓
backend projections (Solr now, Graph later)
```

Repository-specific transports and credentials must not leak into `RepositoryIndexer`. Solr remains a projection, not the canonical source of truth.

## Delivery sequence

| Part | Scope | Status |
|---|---|---|
| 1 | Repository source abstraction + local workspace materialization | implemented, awaiting validation |
| 2 | Git-aware incremental discovery with safe full-scan fallback | planned |
| 3 | Structural symbol extractors for priority languages | planned |
| 4 | Knowledge-type-aware structural chunking | planned |
| 5 | Declarative `.agentsorch/indexing.yaml` repository policy | planned |
| 6 | Operational CLI: status, inspect and dry-run | planned |
| 7 | Multi-repository indexing orchestration | planned |

Later candidates, after Part 7 validation: remote provider adapters/credentials, queue workers, event transport/Kafka, hybrid retrieval/embeddings and graph projection.

## Part 1 — Repository source abstraction

### Contract

Introduce backend-neutral acquisition contracts:

- `RepositorySourceRequest`: source plus optional repository/branch/revision overrides;
- `MaterializedRepository`: canonical local workspace plus resolved identity metadata;
- `RepositorySourceProvider`: protocol that materializes a source as a local repository snapshot;
- `LocalWorkspaceSourceProvider`: default provider for the current workspace.

The source provider owns source acquisition/identity observation. The indexer continues to own deterministic scanning, classification, chunking, provenance, diff calculation and telemetry.

### Compatibility

Existing commands remain valid:

```bash
agentsorch-solr index
agentsorch-solr index --workspace /path/to/repo
agentsorch-solr sync --workspace /path/to/repo
agentsorch-solr rebuild --workspace /path/to/repo
```

Explicit overrides remain valid:

```bash
agentsorch-solr index \
  --workspace /path/to/repo \
  --repository owner/repository \
  --branch main \
  --revision abc123
```

Direct `RepositoryIndexer.index(Path)` callers are intentionally untouched in Part 1. The operational Solr CLI is the first consumer of the source-provider boundary.

### Acceptance criteria

- local workspace is resolved strictly and must be a directory;
- HTTPS, SSH URL and scp-style Git origin identities normalize to `owner/repository`;
- explicit repository/branch/revision overrides win over observed Git metadata;
- CLI `index`, `sync` and `rebuild` materialize the workspace before constructing the indexer;
- no repository-specific GitHub/Azure credential logic is introduced;
- existing indexing semantics and Solr snapshot safety remain unchanged;
- unit tests cover materialization, identity normalization, overrides and invalid workspace handling.

### Manual validation

From an existing repository with Solr running:

```bash
agentsorch-solr index
```

Expected: the same repository identity and indexing result as before this part.

Then verify an explicit workspace:

```bash
agentsorch-solr index --workspace /path/to/another/repository
```

Expected: the materialized repository is indexed into the configured Solr collection without requiring source-specific logic in `RepositoryIndexer`.

## Gate to Part 2

Do not start Part 2 until Part 1 is tested and explicitly approved. Part 2 may then use the materialized repository's Git revision to calculate changed paths and avoid full corpus discovery when safety conditions permit.
