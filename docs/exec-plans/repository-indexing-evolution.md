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
| 1 | Repository source abstraction + local workspace materialization | validated |
| 2 | Git-aware incremental discovery with safe full-scan fallback | implemented, awaiting validation |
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

### Validation record

Validated manually on 2026-08-19:

- focused tests: `9 passed`;
- current AgentsOrchNext workspace indexed successfully as `oalangomes/AgentsOrchNext`;
- explicit NeuroTrack workspace indexed successfully as `oalangomes/NeuroTrack_MS`;
- existing multi-repository Solr collection behavior remained intact.

## Part 2 — Git-aware incremental discovery

### Contract

Introduce a conservative Git delta layer outside `RepositoryIndexer`:

- `GitRepositoryChangeDetector` proves whether the previous snapshot revision can be safely compared with current `HEAD`;
- committed changes from `previous_revision..HEAD` are combined with current staged/unstaged changes and untracked files;
- adds/modifications/type changes target only current paths for re-indexing;
- deletes and rename-old paths become explicit removals;
- rename-new paths are indexed normally;
- divergent history, unavailable revisions, invalid paths, Git failures or unsafe targeted scans fall back to the existing full repository scan;
- `RepositoryIndexer.index(Path)` remains unchanged and remains the full-scan canonical fallback.

The optimized path reconstructs the complete canonical corpus from persisted unchanged documents plus newly indexed changed paths before Solr publishes a replacement snapshot. Solr therefore still validates document count and corpus checksum against a complete `RepositoryIndexResult`.

### Observable result

`agentsorch-solr index` and `sync` add discovery diagnostics to their JSON result:

```json
{
  "discovery": {
    "mode": "git-delta",
    "reason": "safe_git_delta",
    "changed_paths": 1,
    "removed_paths": 0,
    "targeted_paths": 1
  },
  "indexing_duration_ms": 12,
  "noop": false
}
```

A safe clean same-revision run is an actual no-op: it does not mutate Solr and reports `noop: true`.

Fallback remains explicit:

```json
{
  "discovery": {
    "mode": "full-scan",
    "reason": "history_not_ancestor"
  }
}
```

### Acceptance criteria

- previous Git revision must exist locally;
- current configured revision must equal Git `HEAD`;
- previous revision must be the current revision or an ancestor of current `HEAD`;
- committed, staged/unstaged, untracked, deleted and renamed paths are accounted for;
- unsupported/ambiguous Git status or unsafe path forces full scan;
- changed files outside the configured indexing include/exclude policy are not indexed;
- the complete corpus is reconstructed before Solr snapshot publication;
- clean same-revision synchronization performs no Solr mutation;
- direct rebuild continues to force the existing full scan;
- focused unit tests cover committed delta, dirty delta, deletion, fallback and no-op behavior.

### Manual validation

Update the branch and run:

```bash
git pull
pytest -q tests/test_repository_incremental.py tests/test_repository_sources.py tests/test_solr_cli.py
ruff check src tests
mypy src/agentsorch/repository_incremental.py src/agentsorch/repository_sources.py src/agentsorch/solr_cli.py
```

Then run the unchanged repository twice:

```bash
agentsorch-solr index
agentsorch-solr index
```

Expected second result:

```text
discovery.mode = git-delta
targeted_paths = 0
noop = true
```

Then modify one indexed source file without committing and run again. Expected:

```text
discovery.mode = git-delta
changed_paths = 1
noop = false
```

Finally restore/commit the workspace and repeat against another indexed repository such as NeuroTrack. The result must preserve repository document counts/checksums while reducing targeted indexing work.

## Gate to Part 3

Do not start Part 3 until Part 2 is tested and explicitly approved. Part 3 introduces structural symbol extractors for priority languages without changing the Git delta or Solr lifecycle contracts validated here.
