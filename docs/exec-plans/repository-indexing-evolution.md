# Exec plan — Repository indexing evolution

status: active
branch: feat/repository-indexing-evolution
owner: implementation

## Goal

Evolve repository indexing in small, independently validated deliveries without coupling repository acquisition, canonical knowledge extraction, Solr persistence, or future graph projection.

Each part is validated before implementation advances to the next one. No pull request is required during this staged work.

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
backend projections
   ↙          ↘
 Solr         Graph (future)
```

Repository-specific transports and credentials must not leak into `RepositoryIndexer`. Solr remains a rebuildable projection, not the canonical source of truth.

## Delivery sequence

| Part | Scope | Status |
|---|---|---|
| 1 | Repository source abstraction + local workspace materialization | validated |
| 2 | Git-aware incremental discovery + targeted Solr persistence | implemented, awaiting final validation |
| 3 | Structural extractors for priority languages | planned |
| 4 | Knowledge-type-aware structural chunking | planned |
| 5 | Rich structural `KnowledgeDocument` evidence contract | planned |
| 6 | Declarative `.agentsorch/indexing.yaml` repository policy | planned |
| 7 | Operational CLI: status, inspect and dry-run | planned |
| 8 | Multi-repository indexing orchestration | planned |

Later candidates, after Part 8 validation: remote provider adapters/credentials, workers/queue, Kafka/event transport, hybrid retrieval/embeddings and graph projection.

## Part 1 — Repository source abstraction

### Contract

Introduced backend-neutral acquisition contracts:

- `RepositorySourceRequest`;
- `MaterializedRepository`;
- `RepositorySourceProvider`;
- `LocalWorkspaceSourceProvider`.

The source provider owns acquisition and identity observation. The indexer owns deterministic scanning, classification, chunking, provenance, diff calculation and telemetry.

### Validation record

Validated manually on 2026-08-19:

- focused tests: `9 passed`;
- current AgentsOrchNext workspace indexed successfully as `oalangomes/AgentsOrchNext`;
- explicit NeuroTrack workspace indexed successfully as `oalangomes/NeuroTrack_MS`;
- existing multi-repository Solr collection behavior remained intact.

## Part 2 — Git-aware incremental indexing

### Discovery contract

`GitRepositoryChangeDetector` proves whether the previous snapshot can safely use a Git delta:

- previous revision must exist locally;
- configured current revision must equal `HEAD`;
- previous revision must equal or be an ancestor of current `HEAD`;
- committed changes are combined with staged/unstaged changes and untracked files;
- deletes and rename-old paths become removals;
- rename-new paths are indexed normally;
- invalid paths, unavailable history or ambiguous Git state force full scan.

`RepositoryIndexer.index(Path)` remains the canonical full-scan fallback.

### Part 2.1 — targeted Solr persistence

A proven Git delta must not pay the cost of a complete Solr backup and complete post-write re-read.

The optimized path now:

```text
snapshot
   ↓
Git delta proof
   ↓
changed paths only
   ↓
load previous canonical corpus once
   ↓
rebuild complete in-memory corpus
   ↓
backup only affected previous documents
   ↓
upsert/delete affected IDs
   ↓
write snapshot
   ↓
validate affected IDs + repository count + snapshot
```

The no-op path is resolved before `load_documents()`, so an unchanged repository reads only its snapshot plus Git state.

The targeted persistence contract relies on the existing repository writer invariant: one active index writer per repository projection. Full-scan/rebuild paths keep complete Solr validation and rollback semantics.

Rollback of a targeted delta restores:

- documents overwritten by the delta;
- documents removed by the delta;
- absence of newly-added IDs;
- previous repository document count;
- previous active snapshot.

### Validation already recorded

Manual Part 2 discovery validation on 2026-08-19:

- focused tests: `14 passed`;
- Ruff clean after lint correction;
- AgentsOrchNext delta from `7b0e45d...` to `54d03ba...` detected exactly 5 targeted paths;
- targeted repository indexing took `79 ms` before Solr lifecycle persistence;
- immediate same-revision rerun reported `targeted_paths=0`, `noop=true`, `duration_ms=0` and `indexing_duration_ms=0`.

### Final Part 2 validation

After pulling Part 2.1:

```bash
git pull
pytest -q \
  tests/test_repository_incremental.py \
  tests/test_repository_incremental_persistence.py \
  tests/test_repository_sources.py \
  tests/test_solr_cli.py
ruff check src tests
mypy \
  src/agentsorch/repository_incremental.py \
  src/agentsorch/repository_incremental_persistence.py \
  src/agentsorch/repository_sources.py \
  src/agentsorch/solr_cli.py
```

Run a real delta:

```bash
agentsorch-solr index
```

Then immediately rerun unchanged:

```bash
agentsorch-solr index
```

Expected unchanged result:

```text
discovery.mode = git-delta
targeted_paths = 0
noop = true
duration_ms = 0
indexing_duration_ms = 0
```

For a changed repository, storage `duration_ms` should be materially lower than the previous full-projection lifecycle baseline while preserving the resulting snapshot and corpus.

## Part 3 — Structural extractors

Implement structural extraction for priority languages, beginning with the languages most useful to current repositories. Extraction must be deterministic and must fall back safely when parsing fails.

The extractor contract must already anticipate Part 5 and expose facts such as declarations, qualified symbols, imports, annotations/decorators and relation candidates rather than only symbol names.

## Part 4 — Structural chunking

Chunk according to the kind of knowledge instead of applying line windows universally.

Examples:

- source code: class/function/method boundaries;
- Markdown: heading hierarchy;
- JSON/YAML: structural keys/objects where practical;
- XML/configuration: relevant structural nodes;
- unsupported content: deterministic line-based fallback.

## Part 5 — Rich structural KnowledgeDocument

Promote observed repository structure into an explicit evidence contract.

Target shape includes evidence such as:

```json
{
  "symbol": {
    "name": "OrderService",
    "qualified_name": "com.example.orders.OrderService",
    "kind": "class",
    "visibility": "public"
  },
  "structure": {
    "module": "orders",
    "package": "com.example.orders",
    "imports": [],
    "exports": [],
    "annotations": [],
    "decorators": []
  },
  "behavior": {
    "methods": [],
    "routes": [],
    "events_produced": [],
    "events_consumed": [],
    "config_keys": []
  },
  "relations": {
    "references": [],
    "dependencies": [],
    "calls": []
  }
}
```

The indexer records observable evidence; it does not manufacture architectural conclusions. For example, `OrderService imports PaymentClient` is indexable evidence, while `OrderService belongs to the Checkout domain` requires an explicit source or a later reasoning layer.

This contract should be suitable for both Solr retrieval and a future graph projection without recrawling the repository.

## Part 6 — Repository indexing policy

Introduce `.agentsorch/indexing.yaml` for repository-specific include/exclude rules, limits, structural extractor options and knowledge-type policy without repository-name hardcoding.

## Part 7 — Operational CLI

Add operational visibility such as:

- `status`;
- `inspect`;
- `dry-run`.

The CLI should expose snapshot state, repository identity, document counts, knowledge-type distribution and planned mutations before execution.

## Part 8 — Multi-repository orchestration

Support declarative indexing of multiple repositories while preserving repository identity and collection-by-purpose boundaries.

The orchestration layer may materialize repositories sequentially or concurrently, but each repository continues through the same canonical indexing pipeline and writer-safety rules.

## Gate to Part 3

Do not start Part 3 until Part 2.1 is tested and explicitly approved. Part 3 must be designed for the richer Part 5 evidence contract so structural extraction is not implemented twice.
