# Repository indexing evolution 10.2.6 — corpus duplication diagnostics

## Problem

A repository can be safely indexed while still containing duplicated, generated,
runtime, mirrored, extracted, cache-like, or output-like sources. Document counts alone
cannot distinguish useful breadth from corpus inflation, and path names alone are not
strong enough evidence to mutate selection policy automatically.

The preceding corpus-purpose/source-origin delivery made origin observable. This delivery
adds bounded diagnostics over the canonical documents without changing canonical knowledge,
selection, ranking, or Solr projection.

## Design

`corpus_diagnostics.py` analyzes unique indexed source paths. Multiple chunks belonging to
one source are collapsed before analysis.

Exact source duplication is proven with the whole-source checksum already carried in
`KnowledgeProvenance.source_checksum`. The report exposes:

- observed unique source count;
- source distributions by `source_origin` and `corpus_purpose`;
- indexed generated/runtime/mirrored source counts;
- exact duplicate group count;
- duplicate source-file count;
- redundant file count and redundant bytes;
- duplicate groups crossing origins or purposes;
- bounded duplicate-group details;
- descriptive path signals for generated/cache/output/extracted/mirror/runtime-like paths;
- inconsistent source metadata observations.

Path signals are diagnostics only. They never exclude a source or rewrite
`source_origin`/`corpus_purpose`.

## Operational exposure

`inspect_repository_index` now includes:

- `documents.corpus_purposes`;
- `documents.source_origins`;
- `documents.corpus_diagnostics`.

Non-noop dry-run/full-rebuild previews also expose `corpus_diagnostics` calculated from the
resulting canonical corpus. No Solr write is required to compute the report.

## Bounded output

Totals are calculated over the complete observed corpus, but detailed output is bounded:

- at most 25 duplicate groups are rendered;
- at most 20 sample paths are rendered per path-signal category.

This prevents a pathological duplicated repository from turning diagnostics into another
large corpus artifact.

## Contract boundary

This delivery is observational only.

- `INDEXING_CONTRACT_VERSION` remains `13`;
- `SOLR_PROJECTION_VERSION` remains `2`;
- `KnowledgeDocument` shape is unchanged;
- chunk IDs/checksums are unchanged;
- selection/exclusion is unchanged;
- ranking/retrieval is unchanged.

A future repository policy change based on these diagnostics would remain an explicit,
separate decision.

## Regression coverage

`tests/test_repository_corpus_diagnostics.py` covers:

1. exact source duplicates across authored/mirrored origins;
2. multiple chunks from one source not being treated as duplicate sources;
3. generated/runtime/cache/extracted path signals remaining observational;
4. same filename with different content not being a duplicate;
5. `inspect` exposing purpose/origin/duplication diagnostics while contract 13 and Solr
   projection 2 remain unchanged.

## Integration gate

The implementation is committed, but the full local repository suite and all-repository
Solr/corpus rebuild remain a separate integration gate. Real corpus candidates include
`c4Gen`, `Neurotrackmobile`, `caverna-cortes`, and any repository where source coverage
reports unusually high document/source ratios.
