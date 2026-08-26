# Exec plan — Repository indexing evolution 10.2.2 JavaScript module extensions

status: implemented-validation-pending

## Goal

Make `.mjs` and `.cjs` source files first-class members of the existing JavaScript repository-knowledge pipeline without introducing a second extractor or CommonJS-specific semantics.

## Confirmed corpus cases

- `oalangomes/NeuroTrack_Integrations/tooling/scripts/validate-workspace.mjs` uses ESM imports, top-level `const`, calls and template interpolation.
- `oalangomes/NeuroTrack_MS/stryker.config.cjs` is executable JavaScript configuration using `module.exports` plus comments and string-heavy configuration data.

Before this change both extensions were absent from `DEFAULT_INCLUDE_PATTERNS` and `_detect_language`, so they were intentionally skipped by the default repository scan.

## Implementation

The default selection now includes:

- `*.mjs`
- `*.cjs`

Language detection maps both suffixes to canonical language `javascript`.

No new extractor exists. The files reuse the existing JavaScript path end-to-end:

- full-source lexical masking;
- exact identifier hygiene;
- structural extraction;
- typed imports/references/calls where observable;
- JavaScript/JSDoc documentation evidence;
- canonical chunking;
- existing backend projections.

## CommonJS boundary

This slice does not restore the richer CommonJS export semantics deliberately removed from Part 10.1. A `.cjs` file is now observable JavaScript, but `module.exports` / `exports.foo` are not promoted to canonical `structure.exports` unless a future scoped evolution explicitly adds deterministic CommonJS semantics.

## Versioning

- `INDEXING_CONTRACT_VERSION`: remains `10`.
- `SOLR_PROJECTION_VERSION`: remains `2`.

This is a default corpus-selection change, not a new canonical evidence shape. `RepositoryIndexConfig` is already part of `indexing_contract_fingerprint`, so adding the two default include patterns changes the fingerprint for default-configured indexers without requiring a synthetic contract-version bump.

Repositories using `replace_default_includes: true` retain their explicit selection authority.

## Regression coverage

`tests/test_repository_js_module_extensions.py` covers:

- default inclusion of `.mjs` and `.cjs`;
- `.mjs` detection as JavaScript;
- reuse of the existing structural extractor and lexical observation path;
- `.cjs` detection as JavaScript without inventing CommonJS exports;
- comment prose remaining absent from lexical exact identifiers;
- fingerprint difference between the expanded defaults and an explicit legacy include set;
- Solr projection remaining v2.

## Validation status

The real corpus examples were retrieved through the connected GitHub repositories and match the supported JS syntax exercised by the regression tests. Full pytest/Ruff/mypy/build and persisted local Solr corpus rebuild remain pending because the connected environment does not expose the user's materialized workspace/Solr runtime.

## Explicit non-goals

This slice does not implement:

- `.mts` / `.cts` until real corpus pressure is confirmed;
- richer CommonJS exports;
- class-field arrow members;
- Groovy;
- Dart;
- Next.js route semantics;
- package/pom semantics;
- Solr Evidence Projection v3;
- ranking or retrieval changes.
