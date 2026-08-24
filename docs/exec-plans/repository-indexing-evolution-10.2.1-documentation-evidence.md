# Exec plan — Repository indexing evolution 10.2.1 documentation evidence

status: implemented-validation-pending

## Goal

Associate directly observable JavaDoc/JSDoc documentation with canonical source symbols
without changing structural chunk boundaries or introducing a Solr-specific path.

## Confirmed corpus cases

- `oalangomes/ponto-inteligente-api` — JavaDoc immediately preceding annotated Spring
  controller methods such as `listarPorFuncionarioId`.
- `oalangomes/open-notebook` — JSDoc immediately preceding exported TypeScript functions
  such as `convertSourceReferences`.

## Canonical contract

A new backend-neutral `DocumentationEvidence` contract records:

- documentation kind (`javadoc` / `jsdoc`);
- source symbol identity;
- documentation line range;
- normalized directly observable summary;
- documented parameters;
- return documentation;
- thrown exceptions/errors;
- deprecated marker.

The raw/full JavaDoc/JSDoc body is not copied into evidence. Source remains lossless in
repository content.

`KnowledgeEvidence.documentation` owns the canonical documentation evidence. Legacy
payloads without that field hydrate to an empty tuple.

## Association rule

Association is fail-closed. A `/** ... */` block must end on the line immediately before
the already-observed declaration boundary. Because Java/TS structural symbols already
include contiguous annotations/decorators in `line_start`, documentation may precede
those annotations/decorators without changing symbol spans.

Ordinary `/* ... */`, line comments, documentation separated by a blank line, and
ambiguous backward scans are not promoted.

Co-located symbols sharing the exact same structural span have one documentation owner:
the first symbol in stable source order.

## Chunking invariant

This evolution intentionally does not extend `StructuralSymbolSpan.line_start` to include
documentation. Existing chunk boundaries, discriminators and overlap invariants therefore
remain structurally unchanged by documentation association itself.

## Versioning

- `INDEXING_CONTRACT_VERSION`: `9` -> `10`
- fingerprint shape: remains `sha256:<digest>`
- `SOLR_PROJECTION_VERSION`: remains `2`
- no new Solr fields
- no ranking/retrieval changes

## Regression coverage added

`tests/test_repository_documentation.py` covers:

- JSDoc summary, params, JSDoc type syntax, returns, throws and deprecated;
- rejection of ordinary comments and separated documentation;
- deterministic ownership for co-located symbols;
- JavaDoc through annotations into a Java class chunk's method evidence;
- realistic multiline TypeScript function signatures and neighboring JSDoc isolation;
- mapping round-trip and legacy hydration;
- canonical contract 10 / Solr projection 2.

`tests/test_repository_index_contract.py` now proves contract 10 generates a different
fingerprint than contract 9 without changing the Solr projection version.

## Validation status

Source-level proof was performed against the real corpus patterns already retrieved from
GitHub. The connected environment does not expose a materialized workspace/Solr runtime,
and the latest branch commits currently have no reported GitHub status checks. Therefore
full pytest/mypy/Ruff/build and persisted Solr corpus rebuild are still pending external
execution and must not be reported as passing yet.

## Explicit non-goals

This slice does not implement:

- Python docstrings;
- Markdown documentation association;
- `.mjs` / `.cjs` selection;
- class-field arrow methods;
- Groovy or Dart;
- Next.js route semantics;
- package/pom semantic extraction;
- Solr Evidence Projection v3;
- ranking changes;
- Graph/SAP semantic packs.
