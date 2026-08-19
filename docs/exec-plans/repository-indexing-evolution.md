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
| 3 | Structural extractors for priority languages | implemented, awaiting validation |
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

Rollback of a targeted delta restores:

- documents overwritten by the delta;
- documents removed by the delta;
- absence of newly-added IDs;
- previous repository document count;
- previous active snapshot.

### Part 2.2 — semantic no-op after Git delta

A changed Git path does not necessarily mean the canonical knowledge corpus changed. After targeted re-indexing, if there are zero added, updated or removed `KnowledgeDocument`s and the active snapshot already represents the same revision/branch, synchronization returns a true no-op and does not commit or revalidate Solr.

```text
Git path changed
      ↓
re-index affected path
      ↓
canonical corpus unchanged
      ↓
same snapshot revision
      ↓
NO-OP
```

### Validation record

Validated manually on 2026-08-19:

- focused Part 2 suite: `18 passed`;
- Ruff: clean;
- focused mypy: no issues in the four Part 2 source files;
- first Git-aware delta baseline: about `30.5 s` end-to-end with `79 ms` indexing;
- targeted persistence reduced subsequent real deltas to about `6.8 s` and then `5.7 s`, with indexing remaining around `75–78 ms`;
- same-revision path with no canonical corpus mutation returned `noop=true`, `duration_ms=0`, `indexing_duration_ms=55`;
- snapshot/document count remained stable through the no-op path.

Part 2 is approved and closed for this staged evolution. Further Solr transport tuning is not part of the current gate.

## Part 3 — Structural extractors

### Goal

Introduce rich, deterministic source-structure extraction for the highest-value current languages without coupling the structural contract to Solr or to one repository.

Priority languages for this delivery:

- Python — AgentsOrch and Python tooling;
- TypeScript/JavaScript — Node/NeuroTrack-style repositories;
- Java — SAP Commerce and enterprise Java repositories.

Other languages remain compatible with the existing registry and line-based fallback until their extractor is added.

### Rich extractor contract

Part 3 introduces two layers:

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

`StructuralSymbolSpan` extends the existing `SymbolSpan` contract with directly observed facts:

```text
name
symbol_type
line_start / line_end
qualified_name
visibility
container
signature
parameters
modifiers
annotations
decorators
```

The separation between `symbols` and `chunk_symbols` is deliberate. A class and its methods overlap in source ranges; methods are valuable evidence for Part 5, but feeding both into the current chunker would duplicate content. The current indexer therefore consumes only non-overlapping `chunk_symbols`, while the richer `SourceStructure.symbols` remains available for the later evidence projection.

Imports are already explicit relation/dependency candidates. Part 5 may promote them, along with additional observable behavior such as calls/routes/events/config references, into the canonical evidence shape without changing the language registry contract.

### Language behavior

Python uses the standard-library AST and observes:

- modules derived from repository-relative paths when requested;
- imports and `from` imports;
- explicit `__all__` exports;
- top-level classes/functions;
- class methods;
- decorators;
- async modifier;
- parameters;
- qualified names and Python visibility convention.

TypeScript/JavaScript uses a deterministic lightweight lexical extractor that masks comments/literals, proves brace depth, and observes supported declaration syntax:

- ES imports, `require()` and dynamic import sources;
- explicit exports;
- class/interface/enum declarations;
- class methods/constructors;
- named functions;
- common arrow-function declarations;
- decorators, visibility/modifiers and parameters where syntactically observable.

Java observes:

- package;
- imports;
- top-level class/interface/enum/record declarations;
- annotations;
- modifiers/visibility;
- constructors and methods;
- parameters;
- qualified names.

These extractors are intentionally evidence extractors, not full compilers or type inference engines. Unsupported or malformed syntax must degrade safely rather than fabricate structure.

### Operational integration

`agentsorch-solr index`, `sync` and `rebuild` construct their `RepositoryIndexer` with `default_structural_symbol_extractors()`.

The existing Git-aware incremental layer preserves the configured extractor registry when it creates a targeted delta indexer, so changed Java/TypeScript/JavaScript files receive the same structural behavior as full indexing.

### Acceptance criteria

- structural extraction is backend-neutral;
- Python, JavaScript, TypeScript and Java are registered explicitly;
- current `SymbolExtractor` compatibility is preserved;
- top-level chunk spans remain non-overlapping;
- nested methods are available in rich source structure without being double-chunked;
- package/module/import/export facts are deterministic where supported;
- decorators/annotations, visibility, modifiers, signatures and parameters are observed without architectural inference;
- malformed/unsupported syntax fails soft to empty/partial structure;
- operational Solr indexing uses the structural registry;
- Git-aware targeted indexing carries the same registry forward;
- no new runtime dependency is introduced.

### Manual validation

```bash
git pull
pytest -q \
  tests/test_repository_structure.py \
  tests/test_repository_indexing.py \
  tests/test_repository_incremental.py \
  tests/test_repository_incremental_persistence.py \
  tests/test_solr_cli.py
ruff check src tests
mypy \
  src/agentsorch/repository_structure.py \
  src/agentsorch/repository_indexing.py \
  src/agentsorch/repository_incremental.py \
  src/agentsorch/repository_incremental_persistence.py \
  src/agentsorch/solr_cli.py
```

Then index AgentsOrchNext and a TypeScript/Java repository. The operational result should remain Git-aware while JavaScript/TypeScript/Java source files now produce structural class/function chunks rather than universal line-only chunks.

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

## Gate to Part 4

Do not start Part 4 until Part 3 is tested and explicitly approved. Part 4 consumes the structural contracts established here but must not collapse nested evidence into duplicated chunks.
