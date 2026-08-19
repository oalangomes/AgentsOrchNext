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
| 4 | Knowledge-type-aware structural chunking | validated |
| 5 | Rich structural `KnowledgeDocument` evidence contract | validated |
| 6 | Declarative `.agentsorch/indexing.yaml` repository policy | planned |
| 7 | Operational CLI: status, inspect and dry-run | planned |
| 8 | Multi-repository indexing orchestration | planned |

Later candidates, after the staged path is complete: searchable structural-evidence projection fields, remote provider adapters/credentials, workers/queue, Kafka/event transport, hybrid retrieval/embeddings and graph projection.

## Part 1 — Repository source abstraction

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

`GitRepositoryChangeDetector` proves whether the previous snapshot can safely use a Git delta. Ambiguous Git state, unavailable history or unsafe paths force the canonical full-scan fallback.

A proven delta indexes only changed paths, rebuilds the complete in-memory corpus, persists only affected Solr documents and updates the active snapshot atomically. A same-revision observation with no canonical corpus mutation becomes a true no-op before loading the full stored corpus.

### Validation record

Validated manually on 2026-08-19:

- focused Part 2 suite: `18 passed`;
- Ruff clean;
- focused mypy clean;
- targeted persistence reduced real delta execution from the original full path to about `5.7 s`;
- same-revision path with no canonical corpus mutation returned `noop=true`, `duration_ms=0`.

## Part 3 — Structural extractors + indexing contract fingerprint

Priority rich extractors were added for Python, TypeScript/JavaScript and Java. `SourceStructure` separates all observed symbols from non-overlapping `chunk_symbols`, so nested members remain evidence without duplicating chunks.

Observed facts include module/package/namespace, imports, exports, qualified symbol names, visibility, signatures, parameters, modifiers, annotations and decorators.

The indexing contract fingerprint is independent from Git revision and Solr projection version. It fingerprints corpus-producing semantics and forces one safe rebuild whenever extractor/chunking/indexing behavior changes even if Git HEAD does not.

### Validation record

Validated manually on 2026-08-19:

- structural and fingerprint suites passed;
- Ruff and focused mypy clean;
- real NeuroTrack `userService.js` extraction correctly observed class/functions, constructor, imports, exports, parameters and qualified names;
- NeuroTrack migrated to `4744` structural documents;
- subsequent unchanged index returned `noop=true`, `duration_ms=0`, `indexing_duration_ms=0`.

## Part 4 — Knowledge-type-aware structural chunking

Repository artifacts now choose deterministic boundaries from observable structure:

```text
code/tests      → source symbols / source-line fallback
Markdown        → ATX heading sections
JSON            → top-level object members
YAML            → documents + top-level keys
XML             → direct root-child elements
unsupported     → deterministic line windows
```

Every emitted document records the chunk strategy. Failed or ambiguous structural proof always falls back rather than guessing.

Part 4 bumped `INDEXING_CONTRACT_VERSION` to `2`.

### Validation record

Validated manually on 2026-08-19:

- focused repository indexing suite: `66 passed`;
- Ruff clean after replacing successive-pair `zip()` with `itertools.pairwise()`;
- focused mypy clean;
- NeuroTrack detected `indexing_contract_changed` at the unchanged Git revision and rebuilt from `4744` to `7163` documents;
- resulting corpus checksum: `e0020cd3cce03eaaae87f0ec2e31366786493812e789c51870ac88d14d19d628`;
- fingerprint digest: `bc4af3922ec8bfc0a6628743a8f27689e6c5cda6f400679af9b82538d3848666`;
- local and persisted fingerprint were byte-for-byte equal;
- immediate second NeuroTrack index returned `noop=true`, `duration_ms=0`, `indexing_duration_ms=0`, `unchanged=7163`.

## Part 5 — Rich structural `KnowledgeDocument` evidence

Part 5 promotes the already-observed repository structure into a backend-neutral typed evidence contract without introducing another parser stack.

```text
KnowledgeDocument
└─ evidence: KnowledgeEvidence
   ├─ symbol
   │  ├─ name / qualified_name / kind / visibility
   │  ├─ container / signature / parameters
   │  └─ modifiers / annotations / decorators
   ├─ structure
   │  ├─ module / package / namespace
   │  ├─ imports
   │  └─ exports
   ├─ section
   │  ├─ strategy
   │  ├─ kind
   │  └─ name
   ├─ behavior
   │  ├─ methods
   │  ├─ routes
   │  ├─ events_produced / events_consumed
   │  └─ config_keys
   └─ relations
      ├─ dependencies
      ├─ references
      └─ calls
```

Only directly observed facts are populated. Imports become dependency evidence; class members become method evidence; JSON/YAML structural keys become config-key evidence; Markdown headings and XML elements become section evidence. Calls, routes, events and references remain empty until dedicated extractors can prove them.

The rich evidence is serialized losslessly in the canonical payload while Solr projection version remains `2`. Search/ranking-specific promotion of evidence into dedicated Solr fields is intentionally a later projection concern, not part of the canonical contract.

Part 5 bumped `INDEXING_CONTRACT_VERSION` to `3`.

### Validation record

Validated manually on 2026-08-19:

- focused Part 5 + regression suite passed after the backend-neutral guard caught and removed a projection-specific backend name from the canonical indexing module;
- final gate: `110` tests total with the initial run at `109 passed / 1 guardrail failure`, followed by green rerun;
- Ruff clean;
- focused mypy clean;
- real NeuroTrack `getUserSubscription` evidence observed:
  - qualified symbol `modules.user.services.userService.getUserSubscription`;
  - public/exported async function semantics;
  - parameters `userId` and `options`;
  - module `modules.user.services.userService`;
  - seven concrete imports/dependencies including internal aliases, relative source, `mongoose` and `validator`;
  - complete observed export list;
  - no fabricated calls/routes/events/references;
- unchanged NeuroTrack Git revision correctly triggered `indexing_contract_changed` and a full rebuild;
- document count remained exactly `7163`, proving evidence enrichment did not alter chunk boundaries;
- corpus checksum remained exactly `e0020cd3cce03eaaae87f0ec2e31366786493812e789c51870ac88d14d19d628`, proving chunk content remained unchanged;
- new indexing fingerprint persisted as `sha256:452269f2e21e666aefbb11c67ca2c762a3457c0df1b14eef20e2d62d1ae77c63`;
- immediate second index returned `noop=true`, `duration_ms=0`, `indexing_duration_ms=0`, `unchanged=7163`.

Part 5 is technically validated. Do not begin Part 6 until the staged workflow explicitly advances to it.

## Part 6 — Repository indexing policy

Introduce `.agentsorch/indexing.yaml` for repository-specific include/exclude rules, limits, structural extractor options and knowledge-type policy without repository-name hardcoding.

The configuration must remain declarative, enter the indexing fingerprint naturally and preserve safe defaults/fallbacks.

## Part 7 — Operational CLI

Add operational visibility such as `status`, `inspect` and `dry-run`, exposing snapshot state, repository identity, document counts, knowledge-type distribution, active indexing fingerprint/config policy and planned mutations before execution.

## Part 8 — Multi-repository orchestration

Support declarative indexing of multiple repositories while preserving repository identity, bounded execution, failure isolation and collection-by-purpose boundaries.

## Gate to Part 6

Part 6 may begin only after Part 5 validation is accepted. It must configure the indexing behavior already established in Parts 1–5 rather than creating repository-specific code paths or a parallel indexing runtime.
