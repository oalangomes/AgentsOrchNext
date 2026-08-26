# Repository indexing

Repository indexing converts an authorized repository into a canonical corpus.
It is ingestion infrastructure, not retrieval or governance:

```text
Repository / source of truth
    -> RepositoryIndexer
        -> KnowledgeDocument[]
            -> backend projection (Solr or another index)
```

`RepositoryIndexer` never imports a search backend or `ContextResolver`. It
produces complete `KnowledgeDocument` values with typed `KnowledgeEvidence`, so
a future backend does not need to inspect the filesystem to understand source,
classification, symbols, chunk boundaries, provenance, or source-proven lexical
facts.

## Identity

There are three distinct identities:

- repository plus path forms the logical `source_ref`;
- `source_ref` plus a symbol/line discriminator forms `chunk_ref`;
- `KnowledgeDocument.id` is `kdoc_` plus SHA-256 of `chunk_ref`.

The discriminator is a stable symbol identity and segment number when the
language has an extractor. Non-symbol text uses a deterministic region ordinal
and segment number; its exact line range remains explicit in the document and
provenance.
Re-indexing the same repository, path, and logical chunk therefore produces
the same ID even when repository HEAD changes. `revision` and `branch` describe
the observed repository version; they are provenance, not logical identity.
Chunk content has its own SHA-256 `checksum`, while provenance also retains the
whole-source checksum. Those checksums detect content changes, including an
uncommitted working tree whose Git revision did not change.

For a non-Git directory, the revision observation is a deterministic digest of
the safely read source paths and checksums. `revision`, `branch`, `indexed_at`,
and ingestion duration do not participate in source, chunk, or document ID.

`RepositoryIndexer.resolve_repository_identity(workspace)` exposes the same
configured-or-Git-origin identity used by `index()`. Persistent backends call it
before loading prior state, preventing an unspecified repository from selecting
another repository's snapshot merely because both share one index service.

### Chunk identity uniqueness

Every logical chunk within a source has a unique discriminator. Symbol chunks
use symbol type, name, occurrence, and segment identity. Each non-symbol region
has its own deterministic region identity in addition to its segment identity,
so separate regions cannot repeat a fallback discriminator.

The indexer validates the completed corpus before producing a diff: every
`chunk_ref`, logical chunk key, and `KnowledgeDocument.id` must be unique.
Duplicate identity is an explicit indexing error with source and discriminator
context, never a silent overwrite. This preserves `KnowledgeDocument.id` as a
safe future upsert key without coupling identity to a backend.

## Classification and language support

Files live in one corpus. Ordered declarative rules classify tests before the
generic code fallback, followed by documentation and configuration rules.
Defaults cover common cross-language conventions such as `tests/`, `test/`,
`__tests__/`, `test_*`, `*_test`, `*.test.*`, `*.spec.*`, Java `*Test`, and C#
`*Tests`. Rules and include/exclude patterns can be replaced through
`RepositoryIndexConfig`; classification never assigns retrieval priority.

Language detection is extension-based. Python initially has symbol-level
extraction through the standard-library AST for top-level functions and
classes. Other languages use deterministic line chunks and do not fail because
an extractor is absent. Additional extractors implement `SymbolExtractor` and
are registered by language when creating `RepositoryIndexer`.

### Architectural role classification

`KnowledgeDocument.technical_role` remains a singular optional string. The
zero-config taxonomy covers generic roles such as controller, service, facade,
repository/DAO, client/gateway/adapter, mapper/converter/populator,
configuration, model/entity/DTO, event/listener/handler/command, job/cron,
process/workflow, interceptor/validator/strategy/factory/provider, test,
fixture, migration, and script.

Precedence is deterministic: tests and configuration use their established
knowledge type; ordered symbol/filename suffix rules run next; confident path
segments are a fallback; otherwise the role stays absent. Symbol and filename
signals therefore outrank path, and source content is never scanned for
incidental role words. The same suffix heuristic covers common PascalCase,
camelCase and snake_case names across Java, Node, Python, .NET, Go and similar
repositories. Projects may replace the ordered `TechnicalRoleRule` defaults
without changing `KnowledgeDocument`.

Technical role is classification metadata for retrieval and diagnostics. It
does not grant capability, authority, trust, coverage, or requirement
satisfaction.

## Safe scanning and chunking

The indexer reuses `scan_repository_text`, including its workspace boundary,
symlink rejection, race-safe regular-file reads, include/exclude handling, and
file/count/total-byte limits. Generated, vendor, dependency, cache, build, and
coverage directories are excluded by declarative defaults.

Supported symbols become chunks. Large symbols are split using the same
bounded line chunker. Content outside symbols and unsupported languages use
line chunks with configurable size and overlap. Every emitted range is
one-based, inclusive, and reproducible.

### Canonical lexical evidence

For supported programming languages, exact identifiers are observed by a
single deterministic lexical analysis of the complete source and projected
onto each emitted chunk as `KnowledgeEvidence.lexical.exact_identifiers`.
Consequently a non-initial chunk preserves the opening string, comment and
template state established by preceding source bytes without requiring a
backend to re-read the workspace or guess that the chunk starts in code.

This evidence contains only the per-chunk exact identifiers proven by the
source analysis. Lexer state, masks, source bytes and AST implementation details
are not persisted. The evidence is backend-neutral canonical truth: it is not
stored in operational `KnowledgeDocument.metadata`, and it is not carried by a
transient indexing-result side channel. Re-lexing an isolated non-initial chunk
or maintaining a Solr-only lexical observation would create a second semantic
source and is forbidden.

The canonical indexing contract moved from v21 to v22 because this is a
serialized semantic addition to `KnowledgeEvidence`. That version is
independent from Solr Projection v3. Readers remain compatible with pre-v22
payloads by hydrating absent lexical evidence as empty; they do not invent
facts. A persisted snapshot with the preceding indexing fingerprint is stale
and selects the existing full-rebuild path before its corpus is loaded for
incremental projection.

## Incremental lifecycle

`index()` always reconstructs the complete current corpus from the source of
truth. Passing the prior documents also produces explicit changes:

- `added`: a current logical chunk has no predecessor;
- `updated`: the same repository/path/chunk discriminator has changed content
  or source metadata and carries the prior document ID for a natural upsert.
  Because every chunk preserves its whole source checksum, a changed source
  updates its retained chunks so provenance cannot become stale;
- `removed`: a prior chunk has no current counterpart and carries enough
  identity for backend deletion;
- `unchanged`: the logical content representation is identical. Changes only
  to `revision`, `branch`, provenance revision, or `indexed_at` are observations
  and do not cause index churn.

This supports incremental persistence without making an index canonical and
still allows a full rebuild by omitting prior documents.

### Conservative removal detection

Deletion detection is conservative and globally disabled whenever the current
corpus was not observed safely. Skip reasons have the following final
classification:

- `excluded`, `not_included`, and `max_file_bytes` are intentional
  ineligibility policy and do not block removal detection;
- `invalid_path`, `io_error`, `changed_or_oversized`, and
  `unsafe_path_or_symlink` mean source observation was unsafe or transiently
  incomplete and block removals;
- `max_files` and `max_total_bytes` mean bounded traversal stopped early;
- unknown future skip reasons block removals by default.

When a blocking reason occurs, `removal_detection_complete` is false and no
removals are emitted. A transient read failure is never evidence of deletion.
This intentionally prefers retaining a stale backend document until a complete
scan over issuing a false tombstone.

## Telemetry

`RepositoryIndexTelemetry` distinguishes:

- `files_discovered`: all paths returned by repository enumeration;
- `files_evaluated`: paths whose eligibility/safety evaluation began;
- `files_eligible`: evaluated paths matching include/exclude policy;
- `files_read`: safely read sources, including empty sources;
- `files_indexed`: read sources that produced at least one document;
- `files_skipped`: evaluated paths not safely read;
- `files_unvisited_due_to_truncation`: discovered paths never evaluated because
  bounded traversal stopped.

It also records skip/truncation reasons, `scan_traversal_complete`, removal
blockers, documents by knowledge type, technical role and source, lifecycle
counts, and duration. Missing roles are counted explicitly as `unknown`.
`scan_truncated` reports any configured truncation event and is distinct from
complete traversal and safe removal detection. Telemetry contains no relevance,
requirement-satisfaction, coverage, or Resolver decisions.
