# Exec plan — Repository indexing evolution 9.3: call evidence

status: validated
branch: feat/repository-indexing-evolution
owner: implementation

## Goal

Promote chunk-local, syntax-observed calls into canonical repository knowledge while
keeping target resolution honest. Part 9.3 independently proves call syntax; it does
not convert every Part 9.2 reference into a call and does not infer runtime types.

Part 9.1 supplies typed import bindings. Part 9.2 proves imported identifier use.
Part 9.3 observes call expressions and resolves the callee through an import binding
only when that binding is unambiguous and runtime-eligible.

## Canonical target

```json
{
  "relations": {
    "calls": [
      {
        "source_symbol": "modules.user.services.userService.getById",
        "callee": "User.findById",
        "target": "User.findById",
        "source": "../models/user.js",
        "kind": "member_call",
        "line": 48,
        "resolution": "import_binding"
      }
    ]
  }
}
```

The canonical type is:

```text
CallEvidence
├── source_symbol
├── callee
├── target
├── source
├── kind
├── line
└── resolution
```

`callee` preserves the observed source-level callee. `target` is equal to that
callee when no stronger resolution is available, or is normalized through a
proven import alias/binding when possible.

## Call kinds

9.3 records syntax-level kinds only:

- `direct_call` — an imported binding is directly invoked;
- `member_call` — a dotted/optional member chain is invoked;
- `constructor_call` — `new <callee>(...)` proves constructor syntax in JS/TS/Java.

These kinds do not claim runtime dispatch, polymorphic target, or concrete type.

## Resolution levels

### `import_binding`

The root callee identifier resolves unambiguously through a runtime import binding.
Examples:

```text
User.findById(...)
  → target=User.findById
  → source=../models/user.js

Repository.findHistory(...)
where Repository aliases MedicationRepository
  → target=MedicationRepository.findHistory
  → source=./MedicationRepository

import payments.gateway as gateway
gateway.charge(...)
  → target=payments.gateway.charge
  → source=payments.gateway
```

Type-only imports are not treated as runtime call targets.

### `syntax`

Call syntax is unambiguous, but target identity is not.

```text
this.repository.findHistory(...)
  → callee=this.repository.findHistory
  → target=this.repository.findHistory
  → source=null
  → resolution=syntax
```

This preserves real call evidence without inventing that `repository` is a
`MedicationRepository`. A later deterministic receiver/type resolver may enrich
that relation if the source proves the binding.

## Chunk and caller scope

Calls remain chunk-local. The indexer already passes `chunk.content` and
`chunk.line_start` from 9.2; 9.3 reuses that boundary and does not change chunking.

For class chunks, the existing structural extractor already exposes nested method
and constructor spans. 9.3 uses those spans as narrower `CallScope` values:

```text
class chunk: MedicationService
  └── method span: getMedicationHistory
       └── call at line 37
            source_symbol = MedicationService.getMedicationHistory
```

This improves graph readiness without creating method chunks or changing document
cardinality.

## Language observations

### Python

- standard tokenizer observes identifier/member call chains;
- imported module aliases and named imports can resolve targets;
- comments and string literals are naturally excluded by tokenization;
- `def`, `class`, decorators and nested member tokens are not mistaken for direct
  calls;
- unresolved member calls such as `self.repository.save(...)` remain syntax-level;
- incomplete chunk edges fail closed rather than inventing targets.

### JavaScript / TypeScript

- deterministic bounded lexical scan over masked source;
- default, named, namespace and explicit CommonJS bindings are runtime-eligible;
- type-only imports are not runtime-resolved;
- member calls can remain syntax-level when the receiver is not import-resolved;
- `new` marks constructor syntax;
- comments, strings/templates and decorators are excluded from call evidence.

### Java

- explicit type imports resolve constructor/static-member roots;
- explicit static imports resolve direct calls;
- wildcard imports do not produce resolved targets;
- unresolved member receivers may remain syntax-level;
- annotations are excluded from call evidence and remain a framework/behavior
  concern for 9.4.

## Fail-closed rules

- ambiguous import binding → never claim `import_binding` resolution;
- legacy import → never claim resolved target;
- wildcard import → never claim resolved target;
- type-only TypeScript import → never claim runtime resolution;
- direct lexical `name(...)` without a proven import or `new` is omitted because
  it can be confused with declarations in JS/TS/Java;
- member call syntax may be preserved with `resolution=syntax` because the call
  expression itself is directly observable;
- direct unresolved constructs such as `super(...)` remain omitted when the
  lexical parser cannot prove call-vs-declaration semantics safely;
- no return-type inference;
- no dynamic-dispatch inference;
- no receiver-property type inference;
- no cross-file symbol existence validation;
- no framework route/event semantics.

## Compatibility

- `RelationEvidence.calls` evolves from strings to `tuple[CallEvidence, ...]`;
- old canonical payloads containing string calls remain hydratable through
  `CallEvidence.legacy(...)` without invented caller/source/line facts;
- `relations.dependencies` keeps existing semantics;
- `relations.references` keeps 9.2 semantics;
- Solr projection remains version `2`; typed calls live in `canonical_payload`;
- `INDEXING_CONTRACT_VERSION` advances from `5` to `6` because canonical payload
  semantics change at an unchanged repository revision.

## Graph readiness

9.3 remains backend-neutral. A future graph projection can distinguish resolved and
unresolved call edges:

```text
(source_symbol)-[:CALLS {
  line,
  kind,
  resolution,
  repository/path/revision provenance
}]->(target)
```

Graph projection may choose to materialize only resolved targets, or preserve
syntax targets as unresolved nodes/edges. Neo4j is not a dependency of this part.

## Validation record

Validated manually on 2026-08-20 against the real NeuroTrack repository.

Operational dry-run:

- `mode=full_rebuild`;
- `noop=false`;
- `reason=indexing_contract_changed`;
- `added=7163`, `updated=0`, `deleted=0`, `unchanged=0`;
- `resulting_document_count=7163`;
- `replace_repository=true`;
- runtime `4.724 s` real (`3.935 s` user, `0.183 s` sys), preserving the same
  practical order of magnitude as the validated 9.1/9.2 runs and showing no
  pathological scan/backtracking regression.

Real `src/modules/user/services/userService.js` semantic inspection:

- `UserServiceError` chunk `13-18` had no references and no calls inherited from
  other symbols in the same file;
- `getById` chunk `43-55` retained chunk-local references to `mongoose` and `User`;
- `mongoose.Types.ObjectId.isValid` at line 44 resolved through the `mongoose`
  import with `resolution=import_binding`;
- `User.findById` at line 48 resolved through `../models/user.js` with
  `resolution=import_binding`;
- local `new UserServiceError(...)` calls at lines 45 and 51 were preserved as
  `constructor_call` with `resolution=syntax` and no invented source;
- reference evidence and call evidence remained distinct: an imported identifier
  reference did not become a call unless call syntax was independently observed.

## Validation gate

9.3 is accepted only after proving:

1. focused call extractor tests pass for Python, JS/TS and Java;
2. imported member calls resolve with source and absolute line provenance;
3. named/static direct imports resolve independently from references;
4. aliases normalize `target` while preserving observed `callee`;
5. unresolved member calls remain `resolution=syntax` without invented source;
6. nested method/constructor spans select the most specific caller symbol;
7. comments, strings/templates and decorators do not create false calls;
8. type-only, wildcard, legacy and ambiguous imports never claim resolved calls;
9. legacy string call payloads remain readable without invented provenance;
10. canonical/Solr projection v2 round-trip preserves typed calls;
11. Ruff and mypy pass for new/modified source and tests;
12. real NeuroTrack dry-run reports `indexing_contract_changed` for contract v6;
13. real NeuroTrack `getById` exposes resolved calls such as `User.findById` while
    `UserServiceError` does not inherit them;
14. real dry-run remains within the same practical order of magnitude as the
    validated 9.1/9.2 runs (~4 seconds);
15. document cardinality remains unchanged because 9.3 does not alter chunking.

All acceptance criteria were satisfied by the focused automated gates plus the real
NeuroTrack operational and semantic validation recorded above.

## Next step

Part 9.4 introduces semantic/framework evidence such as routes, produced/consumed
events, annotations/decorators, Spring/SAP wiring and other framework-specific facts.
It may consume 9.1–9.3 evidence but must preserve the same provenance-first,
backend-neutral and fail-closed rules.
