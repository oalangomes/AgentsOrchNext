# Exec plan — Repository indexing evolution 10.2.4: source/corpus coverage diagnostics

status: implemented — validation pending

## Problem

A successful repository index currently proves that selected files produced a corpus, but it does not distinguish source visibility from structural understanding. A repository can therefore look healthy while important implementation is either outside the include policy or indexed only as generic text.

## Scope

This slice adds observational diagnostics only. It does not change canonical `KnowledgeDocument` content/evidence, ranking, Solr projection, source selection policy, or language extractors.

## Contract

`SafeScanResult.coverage` records deterministic counts by source kind for discovered, eligible, read, excluded, not-included and unvisited files.

`RepositoryIndexTelemetry.source_coverage` records:

- read/indexed sources and selected files producing no documents;
- implementation-like sources versus documentation/configuration;
- registered structural capability versus textual-only implementation;
- files that actually produced symbol chunks;
- per-language distributions;
- discovered/eligible/read source-kind distributions;
- `not_included`, `excluded`, and traversal-unvisited source-kind distributions.

The diagnostics deliberately report facts rather than automatically classifying every unknown extension as a defect. For example, `.dart` can be visible as `not_included` while an intentionally excluded dependency remains under `excluded`.

## Invariants

- telemetry is backend-neutral and observational;
- no canonical evidence shape changes;
- no chunk/document identity changes;
- no selection policy changes;
- no extractor registry changes;
- `INDEXING_CONTRACT_VERSION` remains 12;
- Solr projection remains unchanged;
- dry-run/full-rebuild operational views inherit the diagnostics through existing `indexing_telemetry`.

## Validation

Regression coverage exercises an intentionally mixed corpus containing supported Python, textual-only Go, documentation, an unselected Dart source, an excluded dependency, a custom Go extractor, and an empty selected source.

Full multi-repository/local Solr corpus validation remains a separate integration gate.
