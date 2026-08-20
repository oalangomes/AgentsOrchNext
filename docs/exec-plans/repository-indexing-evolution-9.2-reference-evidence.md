# Exec plan — Repository indexing evolution 9.2: reference evidence

status: validated
branch: feat/repository-indexing-evolution
owner: implementation

## Goal

Promote chunk-local, syntax-observed references into canonical repository knowledge
without inferring calls, runtime types, framework behavior, or cross-file symbol
existence.

Part 9.1 established typed import bindings. Part 9.2 uses only those bindings as a
safe resolution table and records a reference only when the binding identifier is
actually observed inside the current source chunk.

## Canonical target

```json
{
  "relations": {
    "references": [
      {
        "source_symbol": "medication.MedicationService",
        "name": "Repository",
        "target": "MedicationRepository",
        "source": "./MedicationRepository",
        "kind": "identifier",
        "line": 15,
        "resolution": "import_binding"
      }
    ]
  }
}
```

The canonical type is:

```text
ReferenceEvidence
├── source_symbol
├── name
├── target
├── source
├── kind
├── line
└── resolution
```

`source_symbol` makes the relation self-contained enough for future graph
projection, while the enclosing `KnowledgeDocument` still owns repository/path/
revision/chunk provenance.

## Scope rule: structure is file-level, relations are chunk-level

The NeuroTrack validation of 9.1 showed that one file can produce many symbol
chunks while sharing the same import/export structure. Part 9.2 therefore makes a
strict distinction:

```text
file-level
├── module
├── package
├── namespace
├── imports
└── exports

chunk/symbol-level
└── references
```

The indexer passes the exact `chunk.content` and `chunk.line_start` into evidence
construction. A reference is never copied from one function/class chunk to another
just because both live in the same file. Split symbols also keep references scoped
to the segment that actually contains the observed identifier.

## Resolution semantics

9.2 resolves only unambiguous bindings already proven by 9.1.

### Python

- `import package.module` resolves the bound first identifier (`package`) to the
  imported module source;
- aliases resolve through the alias;
- `from package import Symbol` resolves `Symbol` or its alias;
- wildcard and legacy imports do not create guessed bindings;
- tokenization ignores comments and strings and tolerates incomplete chunk edges.

### JavaScript / TypeScript

- default, named, aliased, namespace and type imports become eligible bindings;
- CommonJS `require()` is eligible only when 9.1 proved an explicit identifier
  binding;
- side-effect imports and dynamic imports are not lexical bindings and are not
  promoted to references;
- comments and quoted/template literals are masked before identifier observation.

### Java

- explicit type and explicit static imports become eligible bindings;
- wildcard imports remain unresolved and therefore do not produce references;
- comments and quoted literals are masked before identifier observation.

## Fail-closed rules

- ambiguous local binding → no reference;
- legacy import without a proven binding → no reference;
- wildcard source without a proven target → no reference;
- identifier text found only in comments/strings → no reference;
- unsupported language → no reference;
- no local-name/type inference;
- no module/file existence check;
- no call inference from a reference.

A construct such as:

```ts
return User.findById(id)
```

may produce a 9.2 reference to imported `User`, but `findById` is **not** a
`CallEvidence` until Part 9.3 proves the call relation independently.

## Compatibility

- `RelationEvidence.references` evolves from strings to
  `tuple[ReferenceEvidence, ...]`;
- old canonical payloads containing string references remain hydratable through
  `ReferenceEvidence.legacy(...)` without invented source, line, or symbol facts;
- `relations.dependencies` keeps its 9.1 source-string semantics;
- `relations.calls` remains unchanged and empty unless older payloads already
  contain values;
- Solr projection stays at version `2`; rich references remain inside the existing
  `canonical_payload`;
- `INDEXING_CONTRACT_VERSION` advances from `4` to `5` because canonical payload
  semantics change for an unchanged repository revision.

## Graph readiness

9.2 remains backend-neutral. A future graph projection can deterministically map:

```text
(source_symbol)-[:REFERENCES {
  line,
  resolution,
  repository/path/revision provenance
}]->(target qualified by import source)
```

No Neo4j dependency belongs in this delivery.

## Validation gate

9.2 is accepted only after proving:

1. typed reference extractor tests pass for Python, JS/TS and Java;
2. aliases and type-only bindings preserve target/source identity;
3. comments and strings do not create false references;
4. ambiguous, wildcard, dynamic, side-effect and legacy imports fail closed;
5. canonical mapping round-trip preserves typed references;
6. legacy string references remain readable without invented provenance;
7. a JS file proves chunk isolation: a class with no `User` use gets no `User`
   reference while `getById` in the same file does;
8. `relations.calls` remains empty;
9. Solr projection v2 round-trip preserves typed references through
   `canonical_payload`;
10. Ruff and mypy pass for new/modified source and tests;
11. real NeuroTrack dry-run reports `indexing_contract_changed` for contract v5;
12. real NeuroTrack documents expose references only inside chunks where the
    corresponding imported bindings are actually observed;
13. dry-run runtime remains within the same practical order of magnitude as the
    validated 9.1 run (~4 seconds), with no regex/backtracking regression.

## Validation evidence

Validated against the real `oalangomes/NeuroTrack_MS` workspace at revision
`74ce3244956a65baed61f1dae6f498cb2be4f3b7`.

The contract-v5 dry-run reported:

```text
mode: full_rebuild
noop: False
reason: indexing_contract_changed
added: 7163
updated: 0
deleted: 0
unchanged: 0
resulting_document_count: 7163
replace_repository: True
```

Runtime remained healthy and effectively unchanged from 9.1:

```text
9.1 real: 4.065s
9.2 real: 4.127s
```

The real `src/modules/user/services/userService.js` corpus proved chunk-local
semantics:

```text
UserServiceError  lines 13-18
references: []
calls: []

getById  lines 43-55
references:
- mongoose -> mongoose                     line 44
- User     -> ../models/user.js            line 48
- mongoose -> mongoose                     line 50
calls: []
```

This proves that file-level imports are reusable structural context while
reference occurrences stay attached only to the chunk/symbol where the imported
binding is actually observed. Repeated uses of the same binding remain separate
line-provenanced observations rather than being collapsed into one inferred
relationship.

## Next step

Part 9.3 introduces typed `CallEvidence`. It may use 9.1 import bindings and 9.2
reference facts as resolution inputs, but it must independently prove call syntax
and must not convert every reference into a call.
