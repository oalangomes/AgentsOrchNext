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
| 5.1 | Structural-aware Solr exact-identifier ranking | validated |
| 6 | Declarative `.agentsorch/indexing.yaml` repository policy | validated |
| 7 | Operational CLI: status, inspect and dry-run | implemented, awaiting validation |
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
   ├─ structure
   ├─ section
   ├─ behavior
   └─ relations
```

Only directly observed facts are populated. Imports become dependency evidence; class members become method evidence; JSON/YAML structural keys become config-key evidence; Markdown headings and XML elements become section evidence. Calls, routes, events and references remain empty until dedicated extractors can prove them.

The rich evidence is serialized losslessly in the canonical payload while Solr projection version remains `2`. Search/ranking-specific promotion of evidence into dedicated Solr fields is intentionally a later projection concern, not part of the canonical contract.

Part 5 bumped `INDEXING_CONTRACT_VERSION` to `3`.

### Validation record

Validated manually on 2026-08-19:

- focused Part 5 + regression suite passed;
- Ruff clean;
- focused mypy clean;
- real NeuroTrack `getUserSubscription` evidence observed qualified symbol, async/export semantics, parameters, module, imports/dependencies and exports without fabricated calls/routes/events/references;
- unchanged NeuroTrack Git revision correctly triggered `indexing_contract_changed` and a full rebuild;
- document count remained exactly `7163`;
- corpus checksum remained `e0020cd3cce03eaaae87f0ec2e31366786493812e789c51870ac88d14d19d628`;
- new indexing fingerprint persisted as `sha256:452269f2e21e666aefbb11c67ca2c762a3457c0df1b14eef20e2d62d1ae77c63`;
- immediate second index returned `noop=true`, `duration_ms=0`, `indexing_duration_ms=0`, `unchanged=7163`.

## Part 5.1 — Structural-aware exact ranking

Direct Solr validation showed the indexed declaration of `getUserSubscription` was structurally correct but ranked below short re-export/import/test mentions because `content_identifiers_exact^14` had more authority than `symbols^10`.

The query planner already keeps `semantic`/`hint` fields separate from structural `exact`/`reference` fields, so the fix remained declarative: the Solr knowledge provider now uses `symbols^50`. Benchmark 006 mirrors that value explicitly.

### Validation record

Validated manually on 2026-08-19:

- focused tests and Ruff passed;
- `getUserSubscription` definition moved from rank `#6` to rank `#1`;
- declaration score rose to `173.44162` while the previous re-export stayed at `61.376625`;
- semantic channels remain isolated from symbol authority by the typed query mapping;
- no reindex, schema migration or projection-version bump was required.

## Part 6 — Repository indexing policy

Part 6 introduces `.agentsorch/indexing.yaml` as repository-local canonical indexing policy. It is loaded from the materialized workspace before `RepositoryIndexer` construction, so local and future remote repository sources share the same behavior.

Supported v1 policy shape:

```yaml
version: 1

selection:
  include:
    - "*.graphql"
  exclude:
    - "fixtures"
  replace_default_includes: false

limits:
  max_files: 1000
  max_file_bytes: 1000000
  max_total_bytes: 32000000

chunking:
  max_lines: 160
  overlap_lines: 20

classification:
  replace_defaults: false
  rules:
    - pattern: "contracts/**"
      knowledge_type: "contract"

technical_roles:
  replace_defaults: false
  rules:
    - token: "UseCase"
      role: "use_case"

extractors:
  enabled:
    - python
    - javascript
    - typescript
    - java
```

### Contract

- absent policy resolves to the exact pre-Part-6 defaults;
- custom `selection.include` extends default includes unless `replace_default_includes: true`;
- custom excludes always extend canonical safety exclusions and cannot silently re-enable `.git`, `.agentsorch`, dependency/build/cache directories;
- classification and technical-role rules are prepended to defaults so repository-local first-match rules can override generic behavior; each rule set can explicitly replace defaults;
- `extractors.enabled` selects the structural extractor registry from Part 3; unsupported languages fail closed;
- unsupported keys, versions, malformed types and invalid chunk/limit combinations fail explicitly as `index_policy_invalid` in the Solr CLI;
- policy does not contain repository identity, source-provider credentials or backend configuration;
- resolved `RepositoryIndexConfig` values already participate in the indexing fingerprint;
- enabled extractor selection already participates through the extractor-registry fingerprint;
- therefore no policy checksum, parallel version state or Solr schema change is introduced;
- a repository with no policy keeps the same fingerprint and must not rebuild merely because Part 6 code exists.

### Validation record

Validated manually on 2026-08-19:

- focused tests, Ruff and mypy passed;
- isolated policy parsing selected exactly `javascript` and `typescript` when configured;
- a temporary NeuroTrack policy with chunking `120/20` produced indexing fingerprint `sha256:d34fbd75a9cb334b153b7f470feeee6fa3893b18bd42374a0b17a3f710fb8524`, proving corpus-affecting policy changes enter the existing indexing contract naturally;
- the temporary policy was removed before Solr synchronization, avoiding an intentional rebuild;
- with no repository policy present, unchanged NeuroTrack returned `mode=incremental`, `discovery.mode=git-delta`, `reason=safe_git_delta`, `noop=true`, `duration_ms=0`, `indexing_duration_ms=0`, `unchanged=7163`;
- persisted corpus checksum remained `e0020cd3cce03eaaae87f0ec2e31366786493812e789c51870ac88d14d19d628`;
- persisted indexing fingerprint remained exactly `sha256:452269f2e21e666aefbb11c67ca2c762a3457c0df1b14eef20e2d62d1ae77c63`, proving Part 6 is backward-compatible when no policy is configured.

During Part 7 integration, a latent runtime mismatch was found: `RepositoryIndexer` preserves a legacy Python extractor fallback even when an explicit registry is supplied. The canonical repository runtime now treats `extractors.enabled` as authoritative and removes that implicit fallback when the policy explicitly selects languages. A dedicated regression test protects this behavior; repositories without an explicit extractor list preserve the legacy/default behavior and fingerprint.

## Part 7 — Operational CLI

Part 7 adds three read-oriented commands over the existing indexing runtime:

```text
agentsorch-solr status
agentsorch-solr inspect
agentsorch-solr dry-run
```

### Contract

`status` is intentionally cheap. It resolves the materialized repository, repository-local policy, active extractor registry and current indexing fingerprint, loads the active snapshot, compares fingerprints, and runs Git delta discovery. It does not load the complete persisted corpus merely to report freshness.

`inspect` extends `status` by loading the persisted canonical documents and reporting distributions by knowledge type, language and technical role. It exposes both the requested policy and the effective extractor registry used by the indexer.

`dry-run` calculates the same canonical delta/full-rebuild decision used by indexing but never calls Solr update/commit paths. It reports:

- incremental vs full-rebuild mode;
- no-op state and reason;
- actual changed/removed path values in addition to counts;
- added/updated/deleted/unchanged counts;
- number of documents that would be upserted;
- resulting document count;
- whether repository replacement is required;
- current snapshot and resolved indexing policy;
- indexing telemetry when canonical indexing is required.

The dry-run path reuses `GitRepositoryChangeDetector`, `GitAwareSolrSynchronizer` delta calculation, `RepositoryIndexer`, repository policy and indexing fingerprint. It does not define a parallel change detector or diff model.

### Validation gate

Focused tests must prove:

- explicit extractor policy is reflected by the effective runtime registry;
- clean same-snapshot `status` reports `ready` without Solr mutation;
- `inspect` reports persisted knowledge-type/language/technical-role distributions;
- targeted `dry-run` reports the expected canonical update without any Solr write;
- missing-snapshot `dry-run` reports a full rebuild without any Solr write;
- CLI commands are registered and route through the same materialized repository/runtime preparation path;
- Ruff and focused mypy are clean;
- real NeuroTrack `status` reports the existing 7163-document snapshot as ready;
- real NeuroTrack `inspect` reports 7163 persisted documents and distributions;
- real NeuroTrack `dry-run` reports `noop=true` and zero planned mutations without changing `snapshot_indexed_at`.

## Part 8 — Multi-repository orchestration

Support declarative indexing of multiple repositories while preserving repository identity, bounded execution, failure isolation and collection-by-purpose boundaries.

## Gate to Part 8

Do not begin Part 8 until Part 7 operational commands are validated against the real NeuroTrack snapshot and dry-run non-mutation is explicitly proven.
