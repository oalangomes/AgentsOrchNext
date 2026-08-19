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
| 2 | Git-aware incremental discovery + targeted Solr persistence | validated |
| 3 | Structural extractors for priority languages + indexing contract fingerprint | validated |
| 4 | Knowledge-type-aware structural chunking | implemented, awaiting validation |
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

The optimized path:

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

Rollback of a targeted delta restores overwritten/removed documents, absence of newly-added IDs, previous document count and the previous active snapshot.

### Part 2.2 — semantic no-op after Git delta

A changed Git path does not necessarily mean the canonical knowledge corpus changed. After targeted re-indexing, if there are zero added, updated or removed `KnowledgeDocument`s and the active snapshot already represents the same revision/branch, synchronization returns a true no-op and does not commit or revalidate Solr.

### Validation record

Validated manually on 2026-08-19:

- focused Part 2 suite: `18 passed`;
- Ruff clean;
- focused mypy clean;
- first Git-aware delta baseline: about `30.5 s` end-to-end with `79 ms` indexing;
- targeted persistence reduced real deltas to about `6.8 s` and then `5.7 s`;
- same-revision path with no canonical corpus mutation returned `noop=true`, `duration_ms=0`, `indexing_duration_ms=55`.

Part 2 is approved and closed for this staged evolution.

## Part 3 — Structural extractors

### Goal

Introduce rich, deterministic source-structure extraction for the highest-value current languages without coupling the structural contract to Solr or to one repository.

Priority languages:

- Python;
- TypeScript/JavaScript;
- Java.

Other languages remain compatible with the registry and line-based fallback until an extractor is added.

### Rich extractor contract

```text
SourceStructure
 ├─ file facts
 │   ├─ module/package/namespace
 │   ├─ imports
 │   └─ exports
 ├─ symbols
 │   ├─ top-level declarations
 │   └─ nested members/methods
 └─ chunk_symbols
     └─ non-overlapping spans safe for current chunking
```

`StructuralSymbolSpan` adds directly observed facts such as qualified name, visibility, container, signature, parameters, modifiers, annotations and decorators.

The separation between `symbols` and `chunk_symbols` prevents duplicate content when a class contains methods. Nested members remain available for Part 5 evidence while current source chunks remain non-overlapping.

### Language behavior

Python uses the standard-library AST. TypeScript/JavaScript uses deterministic lexical analysis with comment/literal masking and brace-depth proof. Java observes package/import/type/member declarations conservatively. These are evidence extractors, not compilers or type inference engines.

### Part 3.1 — indexing contract fingerprint

Repository revision and Solr projection version are not sufficient to prove that a stored corpus is current. The active snapshot also records a canonical indexing fingerprint derived from:

- explicit indexing contract version;
- corpus-producing `RepositoryIndexConfig` values except repository/branch/revision identity;
- language extractor registry and extractor contract versions.

The fingerprint is persisted atomically inside the existing snapshot `canonical_payload`, so Solr schema v2 does not require migration.

```text
same Git HEAD
    ↓
indexing fingerprint equal?
    ├─ yes → Git/no-op evaluation may continue
    └─ no  → full canonical rebuild
```

Legacy snapshots without fingerprint remain readable but stale and are rebuilt once.

### Validation record

Part 3 and 3.1 were validated manually on 2026-08-19:

- structural suite passed;
- final focused Part 3/3.1 pytest gate passed;
- Ruff clean;
- focused mypy clean;
- real NeuroTrack `src/modules/user/services/userService.js` extraction correctly observed the `UserServiceError` class, constructor, exported async functions, parameters, imports, exports and qualified names;
- NeuroTrack full rebuild migrated from `2422` to `4744` structural documents with corpus checksum `835c7d512c16ac3fb919a6e05ebf47ea60b2e5c9f581b0af487327ad554046cd`;
- fingerprinted snapshot persisted `sha256:356d1179b2797ac299e760c2067e14343f9731b98c3f55cb5044165ef9782133`;
- subsequent unchanged NeuroTrack index returned `noop=true`, `duration_ms=0`, `indexing_duration_ms=0`, `unchanged=4744`.

Part 3 is approved and closed for this staged evolution.

## Part 4 — Knowledge-type-aware structural chunking

### Goal

Stop applying one universal line-window strategy to every repository artifact. Choose chunk boundaries from observable structure when a format supports a conservative deterministic proof, and retain line windows as the fallback.

```text
source
  ↓ classify
knowledge_type + language
  ├─ code/tests      → safe source-symbol boundaries
  ├─ Markdown        → heading sections
  ├─ JSON            → top-level object members
  ├─ YAML            → documents + top-level keys
  ├─ XML             → direct root-child elements
  └─ unsupported     → line windows
```

### Contract

`repository_knowledge_chunking.py` introduces backend-neutral `KnowledgeChunk` values with:

- stable structural discriminator;
- exact chunk content;
- line start/end provenance;
- observable `strategy`.

`RepositoryIndexer` routes documentation/configuration artifacts through `chunks_for_knowledge()`. Code and tests continue through language symbol extractors validated in Part 3. Every emitted `KnowledgeDocument` now records `metadata.chunk_strategy` without changing the public `KnowledgeDocument` schema.

Supported strategies in this delivery:

- `source-symbol` / `source-lines` for code and tests;
- `markdown-heading` and `markdown-preamble`;
- `json-key` and `json-object` envelope chunks;
- `yaml-key` and `yaml-document`;
- `xml-element` and `xml-envelope`;
- `lines` fallback.

Structural ranges larger than `max_chunk_lines` are segmented deterministically using the existing overlap rule inside that structural unit.

### Safety and fallback rules

- Markdown structure is accepted only from ATX headings;
- JSON must parse successfully and expose unambiguous top-level member start lines;
- YAML uses conservative unindented top-level-key/document boundaries and never infers nested semantics;
- XML uses lexical stack proof, rejects DTD/DOCTYPE structural parsing, and falls back on malformed/ambiguous structure;
- unsupported formats and failed structural proof remain indexable through deterministic line chunks;
- no new runtime dependency is introduced.

Tests remain source-structural where the registered extractor provides safe declaration spans. Framework-specific semantics such as arbitrary JavaScript `describe()`/`it()` calls are intentionally not fabricated in this part.

### Indexing contract

Part 4 changes corpus semantics, therefore `INDEXING_CONTRACT_VERSION` is bumped from `1` to `2`. Existing Part 3 snapshots must rebuild automatically once even when Git HEAD has not changed.

### Validation gate

```bash
git pull

pytest -q \
  tests/test_repository_knowledge_chunking.py \
  tests/test_repository_indexing.py \
  tests/test_repository_structure.py \
  tests/test_repository_index_contract.py \
  tests/test_repository_incremental.py \
  tests/test_repository_incremental_persistence.py \
  tests/test_solr_cli.py

ruff check src tests

mypy \
  src/agentsorch/repository_knowledge_chunking.py \
  src/agentsorch/repository_indexing.py \
  src/agentsorch/repository_structure.py \
  src/agentsorch/repository_index_contract.py \
  src/agentsorch/repository_incremental.py \
  src/agentsorch/repository_incremental_persistence.py \
  src/agentsorch/solr_cli.py
```

Then run NeuroTrack twice:

```bash
agentsorch-solr index --workspace ~/projetos/GitHub/NeuroTrack_MS
agentsorch-solr index --workspace ~/projetos/GitHub/NeuroTrack_MS
```

The first run should report `indexing_contract_changed` and rebuild because the contract version changed. The new fingerprint must differ from the Part 3 fingerprint. The second unchanged run must return `noop=true` with the same new fingerprint.

For content-level validation, inspect representative Markdown/JSON/YAML artifacts and confirm their `chunk_strategy`/discriminators follow structural boundaries rather than arbitrary 160-line windows.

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

This contract should be suitable for Solr retrieval and a future graph projection without recrawling the repository.

## Part 6 — Repository indexing policy

Introduce `.agentsorch/indexing.yaml` for repository-specific include/exclude rules, limits, structural extractor options and knowledge-type policy without repository-name hardcoding.

## Part 7 — Operational CLI

Add operational visibility such as `status`, `inspect` and `dry-run`, exposing snapshot state, repository identity, document counts, knowledge-type distribution and planned mutations before execution.

## Part 8 — Multi-repository orchestration

Support declarative indexing of multiple repositories while preserving repository identity and collection-by-purpose boundaries.

## Gate to Part 5

Do not start Part 5 until Part 4 is tested and explicitly approved. Part 5 enriches the canonical document/evidence contract but must consume the structural extraction/chunking already established rather than introducing a second parser stack.
