# Repository indexing

Repository indexing converts an authorized repository into a canonical corpus.
It is ingestion infrastructure, not retrieval or governance:

```text
Repository / source of truth
    -> RepositoryIndexer
        -> KnowledgeDocument[]
            -> backend projection (Solr or another index)
```

`RepositoryIndexer` never imports a search backend, `ContextResolver`, or an
evidence contract. A future backend receives complete `KnowledgeDocument`
values and does not need to inspect the filesystem to understand source,
classification, symbols, chunk boundaries, or provenance.

## Identity

There are three distinct identities:

- repository revision plus path forms the canonical `source_ref`;
- `source_ref` plus a symbol/line discriminator forms `chunk_ref`;
- `KnowledgeDocument.id` is `kdoc_` plus SHA-256 of `chunk_ref`.

The discriminator is a stable symbol identity and segment number when the
language has an extractor. The fallback uses a deterministic segment number;
its exact line range remains explicit in the document and provenance.
Re-indexing the same repository, revision, path, and chunk
therefore produces the same ID. Chunk content has its own SHA-256 `checksum`,
while provenance also retains the whole-source checksum. Content changes are
detectable even for an uncommitted working tree whose Git revision did not
change.

For a non-Git directory, the revision is a deterministic digest of the safely
read source paths and checksums. `indexed_at` and ingestion duration are
observations and are intentionally not part of identity.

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

## Safe scanning and chunking

The indexer reuses `scan_repository_text`, including its workspace boundary,
symlink rejection, race-safe regular-file reads, include/exclude handling, and
file/count/total-byte limits. Generated, vendor, dependency, cache, build, and
coverage directories are excluded by declarative defaults.

Supported symbols become chunks. Large symbols are split using the same
bounded line chunker. Content outside symbols and unsupported languages use
line chunks with configurable size and overlap. Every emitted range is
one-based, inclusive, and reproducible.

## Incremental lifecycle

`index()` always reconstructs the complete current corpus from the source of
truth. Passing the prior documents also produces explicit changes:

- `added`: a current logical chunk has no predecessor;
- `updated`: the same repository/path/chunk discriminator has a changed
  canonical representation, including a new revision, and carries the prior
  document ID for deletion/upsert. Because every chunk preserves its whole
  source checksum, a changed source updates all retained chunks from that
  source so provenance cannot become stale;
- `removed`: a prior chunk has no current counterpart and carries enough
  identity for backend deletion;
- `unchanged`: the canonical representation is identical (index timestamps are
  ignored for this comparison).

This supports incremental persistence without making an index canonical and
still allows a full rebuild by omitting prior documents.

Deletion detection is conservative. If `max_files` or `max_total_bytes` stops
the scan before all candidates are evaluated, `removal_detection_complete` is
false and no removals are emitted: an unvisited file is not evidence of a
deleted file. Per-file exclusions and oversize skips do not make traversal
incomplete, so a complete pass can still remove documents that left the
eligible corpus.

## Telemetry

`RepositoryIndexTelemetry` records repository/revision, visited, eligible,
indexed and skipped files, skip/truncation reasons, documents by classification
and source, lifecycle counts, and duration. It contains no relevance,
requirement-satisfaction, coverage, or Resolver decisions.
