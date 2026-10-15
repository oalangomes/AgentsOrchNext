# Solr Knowledge Search

The Solr backend is an optional, persistent projection of the canonical
repository corpus. Its compatibility mode remains lexical/structured BM25; the
same Projection v3 records can additionally carry opt-in dense vectors and be
queried through dense-only or lexical+dense hybrid retrieval. It does not
replace the repository as source of truth and it does not own authority,
requirement satisfaction, coverage, or final context selection.

```text
RepositoryIndexer
    -> KnowledgeDocument[]
        -> ProjectionV3Compiler
            -> SolrIndexStore
                -> SolrBackend
                    -> SearchResult[]
                        -> KnowledgeSearchProvider
```

The default Context Resolution configuration remains `local-semantic`. The
builtin `solr-knowledge` provider now selects the late-bound
`fetchcore-solr` serving backend. FetchCore must be installed and configured
separately; when unavailable, provider resolution fails closed without falling
back to the historical in-tree `solr` backend. No change to
`ContextResolver` is required.

The `agentsorch-solr` CLI below still implements the **legacy in-tree indexing
and diagnostic path**, retained for frozen benchmarks and migration compatibility.
It is not the FetchCore indexing interface. New generic indexing and retrieval
development belongs in FetchCore.

## Local environment

The root `compose.yaml` pins `solr:9.10.1`, runs one standalone node and creates
the single `agentsorch-knowledge` core idempotently with `solr-precreate`. The
versioned configset is under `infra/solr/configset`; no schemaless field creation
is enabled. The named Docker volume contains only a disposable projection.

Install the project before using the operational CLI:

```bash
python3 -m pip install -e '.[dev]'
```

Start, wait for health and validate the bootstrap:

```bash
docker compose up -d --wait
agentsorch-solr health
agentsorch-solr bootstrap
```

Indexing performs an incremental sync when a compatible active snapshot exists
and a full rebuild when the core is empty or its stored projection is unusable:

```bash
agentsorch-solr index \
  --workspace /path/to/repository \
  --repository owner/repository

agentsorch-solr sync \
  --workspace /path/to/repository \
  --repository owner/repository
```

Search requires the repository and expected active revision. The limit defaults
to the frozen comparison budget K=80 and is always an absolute output bound:

```bash
REVISION="$(git -C /path/to/repository rev-parse HEAD)"
agentsorch-solr search 'order history' \
  --exact get_order_history \
  --repository owner/repository \
  --revision "$REVISION" \
  --knowledge-type code \
  --knowledge-type tests \
  --limit 80
```

Rebuild, reset and stop:

```bash
agentsorch-solr rebuild \
  --workspace /path/to/repository \
  --repository owner/repository

agentsorch-solr reset --repository owner/repository
docker compose down
```

To discard every local projection and the Docker volume:

```bash
agentsorch-solr reset --all-repositories
docker compose down --volumes
```

`SOLR_URL`, `SOLR_COLLECTION`, and `SOLR_TIMEOUT_SECONDS` override the CLI
connection defaults. URLs, collection names, timeouts, batch sizes, projection
versions, field boosts and the optional diagnostic window live in configuration
rather than business logic.

## Declarative provider selection

The builtin provider definition uses these backend settings:

```yaml
context_resolution:
  providers:
    - solr-knowledge

context_providers:
  solr-knowledge:
    adapter: knowledge-search
    enabled: true
    settings:
      backend: fetchcore-solr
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
      backend_settings:
        url: http://localhost:8983/solr
        collection: agentsorch-knowledge
        timeout_seconds: 10
        projection_version: "3"
        batch_size: 200
        field_boosts:
          identifiers_exact: 10
          content_identifiers_exact: 16
          symbols: 16
          filename_exact: 6
          path_text: 3
          technical_role: 2
          content: 1
          path_segments: 3
          route_methods: 4
          route_paths: 8
          route_mechanisms: 4
          import_targets: 8
          dependency_targets: 8
          relation_targets: 12
          documentation_text: 0.75
        signal_type_boosts:
          exact: 1
          reference: 1
          semantic: 1
          hint: 1
```

Repository configuration only needs to override the builtin provider when a
different endpoint, collection, timeout, weighting, or opt-in retrieval mode is
required. `settings.retrieval` is backend-neutral and is consumed by both
search and vector-aware indexing; no `solr.enable_vectors`-style switch exists.
Dense and hybrid remain disabled by default. There is no automatic
LocalSemantic fallback: Solr failures remain visible as Solr failures.

For operational indexing/search, `agentsorch-solr` reads the same provider
retrieval policy from the repository config or from an explicit
`--config-dir`/`--context-provider` pair. Dense/hybrid indexing and
querying must therefore agree on provider/model/serializer identity. A mismatch
fails closed and requires rebuild instead of silently using a stale vector
snapshot.

## Projection and schema

Every knowledge record is keyed by stable `KnowledgeDocument.id` and carries
`record_kind=knowledge`. Canonical fields remain backend-neutral; the projection
adds only index fields:

- `identifiers_exact`: generic whole identifiers from content, symbols,
  filename and path, normalized case-insensitively with a keyword analyzer;
- `content_identifiers_exact`: a projected search field compiled from canonical
  `KnowledgeEvidence.lexical.exact_identifiers` for supported source languages,
  kept separate so implementation evidence has structural provenance;
- `symbol_tokens`: paired generic `kind:name` tokens compiled from canonical
  symbol names and kinds;
- `filename_exact`: case-insensitive whole filename;
- `path_text`: analyzed path text;
- `path_segments`: case-insensitive repository-relative path segments;
- `route_methods`, `route_paths`, `route_mechanisms`: separate generic views of
  typed canonical route evidence;
- `import_targets` and `dependency_targets`: flat canonical import-source and
  manifest-dependency channels that remain parallel views rather than relation
  authority;
- `relation_types`, `relation_targets` and `relation_tokens`: generic views of
  canonical calls, references, imports and dependencies; the paired
  `relation_type:target` token preserves each edge even when multiple relation
  types share one target;
- `documentation_text`: typed documentation summaries, parameters, returns,
  throws and deprecation terms, separate from exact identifiers;
- `structural_tokens`: generic source/knowledge/language, symbol-kind, section,
  configuration, manifest and documentation-kind descriptors;
- `canonical_payload`: stored-only lossless canonical document used as the
  previous state for incremental indexing;
- `embedding_vector`: optional 768-dimensional `DenseVectorField` value
  derived from the same deterministic Projection v3 embedding serializer used
  by the neutral embedding contract;
- vector snapshot identity fields: embedding provider/model, vector dimensions,
  serializer mode/version/fingerprint;
- `projection_version`: compatibility guard.

The extractor recognizes ordinary programming identifiers, including
snake_case, camelCase, PascalCase and identifiers containing numbers. It has no
repository, product or benchmark vocabulary.

`identifiers_exact` deliberately remains broad because filename and path are
valuable retrieval signals. The broad field does not prove implementation. An
exact filename such as `build_order_report.ts` can boost retrieval for
`build_order_report`, but cannot emit the `implementation` capability by itself.
Implementation capability is query-independent and requires structural code
evidence: an executable symbol or a generic function, class, arrow-function,
Python function, Go function, or Rust function declaration. Match telemetry distinguishes
`identifier_exact_content`, `identifier_exact_filename`,
`identifier_exact_path`, and `symbol`.

`PROJECTION_VERSION` is v3 and canonical compilation is owned explicitly by the
backend-neutral `ProjectionV3Compiler`; canonical hydration remains the separate
responsibility of `ProjectionV3CanonicalDocumentReader`. The historical
`SolrProjectionCompiler` and `SolrCanonicalDocumentReader` names are
identity-preserving compatibility aliases over those neutral classes.
`SOLR_PROJECTION_VERSION` and `ProjectedKnowledgeRecord.to_solr()` remain
compatibility APIs. New backend code uses `ProjectedKnowledgeRecord.to_mapping()`.
The compiler's only semantic input is the canonical
`KnowledgeDocument` (plus immutable projection configuration owned by the
compiler). It never consumes indexing observations, consults the workspace or
re-lexes a non-initial chunk as an isolated source. Full-source lexical analysis
is persisted first as typed canonical evidence by indexing contract v22, then
compiled into the established P1 projected fields. The canonical indexing
contract version and Projection v3 version are intentionally independent.

Pre-v22 canonical payloads without lexical evidence remain readable as empty
evidence and are never augmented with guessed facts. Their stale indexing
fingerprint selects the existing full-rebuild path before corpus hydration. A
snapshot written with another projection version is likewise incompatible,
reports expected/actual versions, and triggers the full-rebuild path instead of
mixing records. Projection v3 also persists a deterministic projection-contract
fingerprint on each knowledge record and snapshot, so an intermediate snapshot
already stamped `3` but missing part of the current v3 contract is rebuildable,
not ready. Full rebuild validates the complete `commit=false` replacement via
Solr realtime-get while the prior committed snapshot remains active, then uses
one commit as the activation boundary. Failed staging rolls back the update log;
status/inspect exposes expected/actual version and fingerprint plus the rebuild
requirement. Schema validation continues to make every current field mandatory.
The matching/alignment, query-channel, shared boost, capability classification,
observation, relationship, score-normalization and diagnostic contracts are
also backend-neutral. Solr retains its schema, query-string compiler, snapshot
and incremental-store lifecycle, transport, raw-score provenance and telemetry.
Phase 2 adds the non-relation lexical and structural channels
listed above, Phase 3 adds deterministic relation pairing, and Phase 4 makes the
compatible projected channels queryable through the existing typed Solr query
compiler. Phase 5 assigns the generic structural ranking hierarchy and emits
bounded matched-channel diagnostics from the projected fields returned by Solr.

The schema uses BM25 (`k1=1.2`, `b=0.75`) over lexical fields. Exact identifiers
and symbols have the strongest configurable boosts, followed by exact filename,
path, technical role and normal content. Exact signals are boosted but never
turned into mandatory filters. Repository and requested knowledge types are
structural filters; `language` and `source_type` may also be configured as
backend filters. `code` and `tests` remain distinct types in the same core.
Bootstrap validates the lexical/structured schema needed by the compatibility
path. Vector fields are additionally required before any vector write. This
keeps pre-vector Solr collections usable for lexical-only retrieval while dense
indexing fails closed until the vector schema is present. Validation also
verifies that `canonical_payload` remains stored but non-indexed; an
incompatible projection fails with `schema_mismatch`.

## Typed Solr query mapping

`QuerySignal.type` is preserved until the physical Solr clauses are built. The
query remains OR-based—an exact term is strongly boosted, not made mandatory—
but each type reaches only its intended fields:

- `exact`: the established content identifiers, symbols, broad identifiers,
  filename and content fallback;
- `reference`: the established filename/path, symbols, broad identifiers,
  technical-role and content opportunities, plus generic path segments,
  routes, imports, dependencies and flat relation targets;
- `semantic`: established content/path/technical-role recall plus typed
  `documentation_text`;
- `hint`: established weak content/path/technical-role opportunities plus
  generic route method/mechanism fields.

There is no global high-boost `qf` across every term. In particular, semantic
and hint values never inherit `identifiers_exact` or `symbols` boosts merely
because their vocabulary appears in those fields. Field boosts and per-signal
type multipliers are configurable with explicit zero-config defaults. The
mapping has no product, repository or benchmark vocabulary. Phase 5 applies a
generic hierarchy: exact canonical identifiers and symbols are strongest;
relation targets follow; route/import/dependency structure is stronger than
path/role refinement; content and documentation retain weaker recall roles.
The field weights and signal factors are reported in typed query telemetry and
are configurable only through the existing validated provider settings.
Prefixed fields such as `symbol_tokens`, `relation_tokens` and
`structural_tokens` are not
queried from raw signals: `identifier_ci` preserves each complete value as one
keyword, and the current query contract does not provide enough type/prefix
information to construct those complete tokens without inference.

## Architectural technical roles

`technical_role` is a singular, generic architectural classification, not a
capability or governance decision. The initial taxonomy is:

```text
controller service facade repository dao client gateway adapter mapper
converter populator configuration model entity dto event listener handler
command job cron process workflow interceptor validator strategy factory
provider test fixture migration script
```

Classification precedence is deterministic: test knowledge wins first;
configuration knowledge is classified next; explicit symbol/filename suffixes
use ordered declarative rules; confident plural path segments are a fallback;
otherwise the role is absent and reported as `unknown` in distributions. No
content keyword heuristic is used, so incidental text such as “service history
process” cannot classify a file. Common PascalCase, camelCase and snake_case
naming works without language-specific parsers, and the ordered defaults remain
replaceable through `RepositoryIndexConfig`.

Technical role is a moderate retrieval and diagnostic signal. It can raise
confidence in already-proven executable code, but never emits `implementation`
alone, never satisfies a requirement, and never reserves result quota. An
explicit content identifier or executable symbol remains materially stronger.

## Snapshots and revision semantics

Each repository has one deterministic `record_kind=snapshot` control document:

```text
repository + branch + revision + corpus checksum
           + document count + projection version + indexed_at + status
           + optional embedding provider/model/dimensions
           + optional serializer mode/version/fingerprint
```

Normal searches always filter `record_kind=knowledge`, so control documents
cannot become candidates. `SearchScope.revision` is compared with the active
snapshot revision. A mismatch raises `snapshot_revision_mismatch`; it is never a
per-document revision filter. Dense KNN follows the same rule: repository scope
is a Solr filter, while revision is proven by the active snapshot rather than
`document_revision`. Consequently unchanged documents remain eligible and
do not need to be rewritten when only Git HEAD changes.

`SearchResult.revision` is the validated snapshot revision. The revision from
the canonical document remains visible as `metadata.document_revision`.

The corpus checksum hashes sorted document IDs and chunk checksums. It does not
concatenate the corpus content.

## Incremental lifecycle and safety

For a compatible snapshot, Solr reconstructs prior `KnowledgeDocument` values
from `canonical_payload` and supplies them to `RepositoryIndexer`. Only added and
updated documents are upserted, and only explicit safe tombstones are deleted.
Unchanged documents are not rewritten. Repository identity is resolved from the
workspace before any snapshot lookup, so an omitted CLI `--repository` can never
select another repository's previous state.

Corpus mutations and the replacement snapshot are staged before one commit.
After commit, the store reloads the persisted documents and validates document
count, corpus checksum and the active snapshot. If any update, commit, validation
or snapshot publication fails, compensating rollback replaces the repository
projection with the previously persisted documents and snapshot and commits that
restoration before reporting `index_update_failure`. Thus a successful operation
publishes the new matching pair; a failed operation preserves the previous pair.

If removal detection or repository traversal is incomplete, synchronization
fails with `unsafe_snapshot` before any update request. The active documents and
snapshot remain unchanged. Full rebuild uses the same staging, validation and
compensating rollback contract as incremental synchronization.

Vector identity is also part of the safe incremental boundary. Enabling or
disabling vectors, or changing provider/model/dimensions/serializer identity,
forces a full rebuild before a Git-aware no-op or incremental write can be
accepted. Direct and targeted incremental APIs fail closed on the same mismatch,
so unchanged chunks can never inherit a newly stamped vector snapshot without
being embedded consistently.

The standalone lifecycle assumes one index writer per repository; it does not
claim distributed transactions or SolrCloud coordination.

## Relevance and telemetry

The lexical/structured path retains the existing BM25 semantics. Dense-only
retrieval serializes the structured `SearchIntent` with
`ProjectionV3EmbeddingSerializer`, obtains one query vector through the
neutral `EmbeddingProvider`, and sends the 768-dimensional native KNN query
through Solr's JSON Request API via POST. Repository, knowledge-type, path and
other configured corpus filters remain bounded Solr filters; snapshot revision
is validated before query execution.

Dense similarity is retrieval evidence only. Dense-only results never fabricate
`matched_terms`, `matched_signals` or `QueryMatchEvidence`. Canonical
Projection v3 structural observations/relationships and query-independent
provider classification remain available.

Hybrid mode executes lexical/structured and dense retrieval independently and
fuses their bounded ranks with RRF (`k=60`). Telemetry preserves
`lexical_rank`, `dense_rank`, `fused_rank` and each channel's RRF
contribution. Dense-only candidates entering the fused list still carry no
lexical query evidence.

Raw BM25 is retained only as `metadata.raw_solr_score` and telemetry. Core
lexical relevance is bounded to `[0, 1]`:

```text
relative_bm25 = raw_score / max_observed_raw_score
structural_alignment = channel-weighted exact/reference coverage
semantic_alignment = protected content/identity coherence when protected concepts exist
semantic_reuse = 0.8 * semantic_alignment * structural_candidate_confidence
hint_support = 0.2 * hint_alignment
query_alignment_score = max(structural_alignment, semantic_reuse, hint_support)
score = monotonic_rank_envelope(0.7 * relative_bm25 + 0.3 * query_alignment_score)
```

The rank envelope prevents a lower BM25 rank from receiving a higher normalized
score. Matched signals and observable channels—content/filename/path identifier
provenance, symbol, path/source, route, import/dependency, relation target,
documentation, content and technical role—are reported without Solr `explain`
overhead. Channel values are read only from fields included in the Solr response.
When a flat relation target matches, canonical projected `relation_tokens` are
filtered by that exact target and reported as complete paired edges; relation
type is never inferred from the raw signal.
Exact content identifiers and symbols remain the strongest alignment evidence.
Filename/path-only structural matches are deliberately weak. When the Query
Plan exposes protected identifier-derived concepts, semantic reuse requires
coherence between those concepts in the candidate content and its structural
identity (path or symbols); neither side can prove reuse alone. Without
protected concepts, semantic breadth is still required, and a single semantic
concept is capped before the `0.8` reuse ceiling. Hints have an independent
`0.2` ceiling. Raw BM25 never enters alignment.

Generic provider classification emits `implementation` for structurally
executable code independently of the requested identifier. Matching test
documents retain `tests` without receiving `implementation`. Classification
provenance remains `provider_classification`; the backend never marks a
requirement satisfied. Requirement satisfaction remains exclusively in the
Resolver.

Telemetry includes backend and snapshot identity, redacted Solr query shape and
query fingerprint, query signal/type counts, found/considered/returned counts,
output limit and truncation, duration, raw and normalized score distributions,
matched channels, knowledge-type distribution, observed/returned technical-role
distribution, typed field mapping, and received requirements.
Requirement allocation is explicitly `disabled_v1`.

`diagnostic_candidate_window` is disabled by default. An offline harness may set
it to a value larger than `SearchScope.max_results` to record passive
`candidate_order_before_cutoff` entries (rank, source, raw score, normalized
provider relevance, alignment, matched channel values/weights, traced query
signals, paired relation edges and returned flag). Per-candidate detail is
bounded to 32 matched signals, eight values per channel, 16 relation edges and
256 characters per value. Candidate-window and match-detail truncation are
reported explicitly. The backend still returns at most
`SearchScope.max_results` to the core, and diagnostic candidates never affect
ranking, allocation, selection or satisfaction. No ground truth is accepted or
recorded by the runtime, and raw Solr explain payloads are never requested or
exposed.

## Error taxonomy

The backend reports explicit categories rather than returning a misleading
empty result or silently falling back:

- `unavailable`, `timeout`, `collection_missing`;
- `schema_mismatch`, `response_parsing_failure`;
- `snapshot_missing`, `snapshot_revision_mismatch`, `index_stale`, `empty_index`;
- `unsafe_snapshot`, `index_update_failure`.

An ordinary query with no matches returns `not_found`; it is distinct from an
empty or missing index.

## Tests and troubleshooting

Unit tests use a deterministic in-memory transport and run in the normal suite.
The real integration suite is opt-in locally and runs automatically in the
dedicated GitHub Actions job:

```bash
docker compose up -d --wait
agentsorch-solr bootstrap
AGENTSORCH_SOLR_INTEGRATION=1 pytest -q -m solr_integration
docker compose down --volumes
```

If `bootstrap` reports `collection_missing`, wait for the Compose healthcheck or
inspect `docker compose logs solr`. For `schema_mismatch`, discard the local
volume and recreate it after a configset change. A revision mismatch means the
repository must be synchronized or rebuilt; it must not be bypassed with a
per-document revision query.

The local Compose/bootstrap follows the Apache Solr container's documented
custom-configset `solr-precreate` flow. The pinned image is the official Apache
Solr image, not `latest`.

## Validation record (2026-08-14)

The record below is historical lexical validation and predates the #112
dense/hybrid slice. It is retained as baseline evidence, not rewritten as a new
vector measurement. #112 adds dedicated real-Solr dense/hybrid integration
coverage and isolated Benchmark 006 runners; no new NeuroTrack result is claimed
until those controlled runners are executed.

The versioned configset was exercised both through the pinned Docker Compose
service and against the SHA-512-verified official Solr 9.10.1 slim distribution
on Java 17:

- `docker compose up -d --wait`, projection-v2 bootstrap, health and schema
  validation: passed;
- real Solr integration suite (upsert, delete, rebuild, count/checksum snapshot
  consistency, schema, typed exact/semantic/hint mapping, architectural-role
  ranking, semantic-noise capability classification, revision mismatch and
  output bound): `1 passed`;
- NeuroTrack full rebuild: 886 files, 2,422 documents, 2,422 unique IDs and
  chunk refs, complete traversal/removal detection;
- knowledge types: 629 code, 521 tests, 1,017 documentation and 255
  configuration documents;
- technical roles: 3 client, 268 configuration, 65 controller, 3 event,
  1 factory, 7 handler, 3 mapper, 5 migration, 41 model, 21 process, 91 script,
  121 service, 521 test and 1,272 unknown;
- revision: `74ce3244956a65baed61f1dae6f498cb2be4f3b7`;
- corpus checksum:
  `79e88a731ba0f92e0a991b6287ee6f8117d984eea3a4d19665e080ec8b954f99`;
- immediate incremental sync: 0 add, 0 update, 0 delete and 2,422 unchanged;
- correction smoke durations: 3,361 ms full rebuild and 1,342 ms immediate sync;
- generic lexical smoke `function`, scoped to code and limit 5: 178 found,
  5 returned, bounded normalized scores and raw BM25 retained in metadata.

The official Benchmark 006 Context Gate comparison is recorded in
[`context-gate-benchmark-006-2026-08-14.md`](benchmarks/context-gate-benchmark-006-2026-08-14.md).
No benchmark-specific weight, alias, path rule, vocabulary or candidate budget
was introduced. The dedicated CI job repeats the same Compose startup and
integration suite.
