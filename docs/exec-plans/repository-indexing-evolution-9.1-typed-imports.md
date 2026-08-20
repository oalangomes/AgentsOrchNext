# Exec plan — Repository indexing evolution 9.1: typed import evidence

status: validated
branch: feat/repository-indexing-evolution
owner: implementation

## Goal

Evolve canonical repository knowledge from source-only import strings to typed,
syntax-observed import bindings without changing repository acquisition, chunking,
Solr schema, or the existing dependency relation semantics.

This is the first staged increment of Part 9 — rich structural and relational
evidence. References, calls, routes, and events remain out of scope until their
own extractors can prove them.

## Canonical target

New source documents expose imports as structured evidence:

```json
{
  "structure": {
    "imports": [
      {
        "name": "MedicationRepository",
        "source": "./MedicationRepository",
        "alias": null,
        "kind": "named",
        "line": 1
      }
    ]
  }
}
```

The canonical type is:

```text
ImportEvidence
├── name
├── source
├── alias
├── kind
└── line
```

## Architecture

```text
existing language structural extractor
        │
        ├── raw SourceStructure.imports (compatibility/dependency source)
        │
        └── source content + language
                     ↓
          typed import observation
                     ↓
        KnowledgeDocument.evidence
                     ↓
          StructureEvidence.imports[]
```

The Part 3 `SourceStructure.imports` contract remains unchanged in 9.1. Typed
imports are promoted at the canonical evidence boundary so structural chunking
and the existing extractors do not need a breaking migration.

## Supported observations

### Python

- `import package` → `module`;
- `import package as alias` → `module` + alias;
- `from package import Symbol` → `named`;
- relative `from` imports preserve leading dots in `source`;
- wildcard imports are recorded as `wildcard`;
- only top-level imports are promoted, matching the existing structural scope.

### JavaScript / TypeScript

- default imports;
- named imports;
- aliased named imports;
- namespace imports;
- `import type` and inline `type` bindings;
- side-effect imports;
- CommonJS `require()` observations supported by the existing source scan;
- dynamic `import()` observations supported by the existing source scan.

Static JS/TS imports are scanned linearly by declaration. A malformed import
cannot cause cross-file regular-expression backtracking or consume the remainder
of the source file. Multiline static and dynamic imports remain covered.

### Java

- normal type imports;
- wildcard imports;
- static imports;
- static wildcard imports.

## Compatibility rules

- old canonical payloads with `"imports": ["source"]` remain readable;
- legacy string imports hydrate as `kind=legacy`, `line=null` and do not invent
  binding or alias facts;
- if the typed parser cannot represent a source already observed by the Part 3
  structural extractor, a legacy `ImportEvidence` fallback preserves coverage;
- `relations.dependencies` continues to use the pre-9.1 raw source list and its
  ordering, so 9.1 does not silently redefine dependency semantics;
- `relations.references` remains empty;
- `relations.calls` remains empty;
- Solr projection version remains `2`; rich imports are persisted through the
  existing canonical payload;
- `INDEXING_CONTRACT_VERSION` advances from `3` to `4` because canonical corpus
  payload semantics changed at an unchanged repository revision.

## Evidence scoping rule for later relational parts

`StructureEvidence` is file-level evidence and is intentionally repeated across
chunks produced from the same source file. This is correct for imports, exports,
module/package/namespace, and dependency sources.

Parts 9.2 and 9.3 must not blindly reuse that file-level replication for
`references` or `calls`. Relational observations must be scoped to the symbol or
chunk that actually contains the syntax proving the relation. A `getById` chunk,
for example, must not inherit calls observed only inside another function in the
same `userService.js` file.

## Non-goals

9.1 does **not** perform:

- module/file resolution;
- imported-symbol existence checks;
- type inference;
- reference resolution;
- call graph extraction;
- framework route/event inference;
- Graph/Neo4j projection changes.

## Validation gate

9.1 is accepted only after proving:

1. focused import parser tests pass for Python, JS/TS, and Java;
2. canonical evidence round-trip preserves typed imports losslessly;
3. legacy string-import canonical payloads still hydrate without invented facts;
4. an unparsed import source falls back to legacy evidence without disappearing
   from dependencies;
5. Solr projection v2 round-trip preserves the typed import objects through
   `canonical_payload`;
6. Ruff passes on the new/modified source and tests;
7. strict mypy passes on the new/modified source modules;
8. a real NeuroTrack source document exposes meaningful typed imports while
   `references` and `calls` remain empty until Parts 9.2/9.3;
9. unchanged NeuroTrack revision reports `indexing_contract_changed` because
   contract version 4 requires one safe rebuild before the next true no-op.

## Validation evidence

Validated on the real `oalangomes/NeuroTrack_MS` repository at revision
`74ce3244956a65baed61f1dae6f498cb2be4f3b7`.

Static and functional gates passed after fixing the 9.1 protocol typing issue.
During the first real dry-run, a pathological JS/TS static-import regular
expression caused one CPU core to remain saturated for more than six minutes.
The parser was replaced with a linear declaration scanner and regression coverage
was added for a malformed import followed by 2,000 source lines, while preserving
multiline static and dynamic import coverage.

After the correction, the real NeuroTrack dry-run completed in:

```text
real    0m4.065s
user    0m3.185s
sys     0m0.218s
```

The unchanged repository revision correctly planned a safe rebuild for contract
version 4:

```text
mode: full_rebuild
noop: False
reason: indexing_contract_changed
fingerprint: sha256:31f9efd368b6a1e9f8711b61e664e1b6cd3b3dd800a7eb07f261e3f92a9d2b0b
added: 7163
updated: 0
deleted: 0
unchanged: 0
resulting_document_count: 7163
replace_repository: True
```

Corpus cardinality remained 7,163 documents, proving 9.1 enriched canonical
payload semantics without changing chunk cardinality.

A real `src/modules/user/services/userService.js` document exposed typed imports
including default and named bindings with source and line provenance, for example:

```json
[
  {
    "name": "mongoose",
    "source": "mongoose",
    "alias": null,
    "kind": "default",
    "line": 1
  },
  {
    "name": "User",
    "source": "../models/user.js",
    "alias": null,
    "kind": "default",
    "line": 3
  },
  {
    "name": "getUserByEmail",
    "source": "../models/user.js",
    "alias": null,
    "kind": "named",
    "line": 3
  }
]
```

The same document retained the previous dependency-source semantics and kept the
future relation layers fail-closed:

```text
relations.dependencies: populated
relations.references: []
relations.calls: []
```

The source produced 17 symbol chunks. File-level structure was consistently
available to each chunk, while symbol and method evidence remained scoped to the
relevant declaration. This directly establishes the chunk-scoping requirement
for Parts 9.2 and 9.3.
