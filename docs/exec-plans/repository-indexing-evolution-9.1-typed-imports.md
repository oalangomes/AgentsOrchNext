# Exec plan — Repository indexing evolution 9.1: typed import evidence

status: implemented, awaiting validation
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
