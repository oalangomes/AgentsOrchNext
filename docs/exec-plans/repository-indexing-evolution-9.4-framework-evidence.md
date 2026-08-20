# Exec plan — Repository indexing evolution 9.4: framework behavior evidence

status: implemented, awaiting validation
branch: feat/repository-indexing-evolution
owner: implementation

## Goal

Promote high-signal framework behavior into canonical repository knowledge without
turning arbitrary decorators, annotations, receiver names, or dynamic expressions
into architectural truth.

Parts 9.1–9.3 established typed imports, references, and calls. Part 9.4 adds typed
HTTP route and event evidence only when a dedicated framework extractor can tie the
semantic claim to observable syntax plus supporting imports.

This remains repository evidence, not runtime authority. Solr remains a rebuildable
projection and a future Graph/Neo4j backend remains optional.

## Canonical target

Routes become typed evidence:

```json
{
  "source_symbol": "modules.medication.routes.index",
  "http_method": "GET",
  "path": "/occurrences",
  "framework": "express",
  "mechanism": "router.get",
  "line": 64,
  "resolution": "framework_pattern"
}
```

Events become typed evidence:

```json
{
  "source_symbol": "com.example.MedicationEvents.publish",
  "name": "medication.events",
  "direction": "produced",
  "framework": "spring-kafka",
  "mechanism": "KafkaTemplate.send",
  "line": 55,
  "resolution": "framework_syntax"
}
```

Canonical types:

```text
RouteEvidence
├── source_symbol
├── http_method
├── path
├── framework
├── mechanism
├── line
└── resolution

EventEvidence
├── source_symbol
├── name
├── direction
├── framework
├── mechanism
├── line
└── resolution
```

`KnowledgeDocument` continues to provide repository/path/revision/chunk provenance.
The behavior object carries the source-level owner and line needed to project the
observation as a graph edge later.

## Scope and architecture

Framework recognition lives in `repository_framework.py`, behind typed extraction
contracts. `RepositoryIndexer` is unchanged.

```text
file structure + typed imports + chunk
                 ↓
       framework extractor
                 ↓
          FrameworkEvidence
        ↙                    ↘
 RouteEvidence[]          EventEvidence[]
                 ↓
        KnowledgeEvidence.behavior
                 ↓
            canonical payload
                 ↓
       Solr v2 / Graph future
```

The framework extractor is additive to existing 9.1–9.3 evidence. It does not
change dependency, reference, call, chunking, source acquisition, or persistence
semantics.

## Initial framework coverage

### Express — JavaScript / TypeScript

Enabled only when typed import evidence proves source `express`.

Recognized route registration patterns:

```text
app.get("/path", ...)
router.post("/path", ...)
router.get(
  "/path",
  ...
)
```

Supported methods: GET, POST, PUT, PATCH, DELETE, OPTIONS, HEAD and `all`.
`all` preserves a route with `http_method=null` rather than inventing one method.

The first route argument must be a literal string. Dynamic expressions are omitted.
Receiver names are intentionally limited to conventional `app` / `router`, and the
resolution is therefore `framework_pattern`, not a stronger type-binding claim.
Comments and strings cannot create route evidence.

### FastAPI — Python

Enabled only when typed import evidence proves `fastapi` / `fastapi.*`.

The Python AST recognizes literal decorators on conventional app/router receivers:

```text
@app.get("/path")
@router.post("/path")
```

Only literal first arguments and explicit HTTP decorator names are promoted.
Dynamic expressions and arbitrary decorators remain empty. Resolution is
`framework_pattern` because the chunk does not necessarily prove the runtime type
of the receiver instance.

### Spring MVC — Java

Enabled only when imports prove `org.springframework.web.bind.annotation.*`
semantics.

Recognized mappings:

- `@GetMapping`;
- `@PostMapping`;
- `@PutMapping`;
- `@PatchMapping`;
- `@DeleteMapping`;
- `@RequestMapping`.

Class-level `@RequestMapping` is treated only as a route prefix. Method-level
mapping annotations produce endpoints and are assigned to the narrowest known
method span. A `RequestMapping` with multiple explicit `RequestMethod` values emits
one evidence item per observed method. A mapping with no explicit method preserves
`http_method=null` rather than guessing.

Annotation scanning is line-oriented and bounded to at most eight physical lines
per annotation. Malformed annotations cannot consume the rest of the source file.

### Spring Kafka — Java

Enabled independently by exact Spring Kafka imports.

Consumed events:

```text
@KafkaListener(topics = "literal.topic")
```

Produced events:

```text
KafkaTemplate<String, Object> kafkaTemplate;
kafkaTemplate.send("literal.topic", payload);
```

A producer receiver must be explicitly typed as `KafkaTemplate` inside the current
chunk before `.send(...)` is treated as produced-event evidence. Receiver names do
not imply types. Dynamic/property-placeholder topics such as `${events.topic}` are
omitted.

## File-level versus chunk-level behavior

Framework evidence is chunk-local, just like references and calls. For class chunks,
existing nested method spans identify the most specific behavior owner. For source
files without a primary structural symbol — a common shape for Express route
registries — the canonical module/package/namespace identity becomes the behavior
owner when available.

This does **not** relax the Part 9.2/9.3 rule: top-level route chunks do not suddenly
receive reference/call evidence merely because 9.4 can identify framework behavior.

Chunk overlap may cause the same route/event observation to appear in more than one
`KnowledgeDocument` when the source line belongs to both overlapping chunks. Each
document remains faithful to its own source window. Future aggregate/graph
projections should deduplicate identical observations by canonical provenance
(repository, revision, path, source line and evidence identity) rather than deleting
valid evidence from one overlapping chunk.

## Fail-closed rules

- missing supporting framework import → no framework evidence;
- unknown framework → no framework evidence;
- arbitrary annotation/decorator → no semantic promotion;
- dynamic route path → omitted;
- dynamic Kafka topic / property placeholder → omitted;
- unknown Kafka producer receiver type → omitted;
- multiple ambiguous class-level Spring route prefixes → routes omitted;
- malformed/unbounded Java annotation → omitted and scanner recovers;
- no payload type inference;
- no runtime receiver/type inference;
- no cross-file route composition inference;
- no event payload/schema inference;
- no SAP Commerce-specific semantics.

## Compatibility

`BehaviorEvidence` evolves:

```text
routes            tuple[str, ...] → tuple[RouteEvidence, ...]
events_produced   tuple[str, ...] → tuple[EventEvidence, ...]
events_consumed   tuple[str, ...] → tuple[EventEvidence, ...]
```

Old canonical string values remain readable through lossless legacy wrappers:

- `RouteEvidence.legacy(...)` preserves the complete old route string as `path`
  and leaves method/framework/mechanism/line unknown;
- `EventEvidence.legacy(...)` preserves the old event name and obtains only the
  direction already encoded by the containing behavior field.

No provenance or framework values are invented during hydration.

Solr projection remains version `2`; typed framework behavior is serialized through
`canonical_payload`. `INDEXING_CONTRACT_VERSION` advances from `6` to `7` because
canonical payload semantics change for an unchanged repository revision.

## Graph readiness

A future graph projection can map the same canonical evidence without changing the
indexer contract:

```text
(source_symbol)-[:EXPOSES_ROUTE {
  method, path, framework, mechanism, line, provenance
}]->(route)

(source_symbol)-[:PRODUCES_EVENT {
  framework, mechanism, line, provenance
}]->(event)

(source_symbol)-[:CONSUMES_EVENT {
  framework, mechanism, line, provenance
}]->(event)
```

Neo4j is not a dependency of this delivery.

## Architecture-guardian precheck

Relevant invariants:

- AG-04 — provenance is first-class;
- AG-12 — repository knowledge is repository-owned and not automatically trusted;
- AG-17 — missing information remains missing;
- AG-20 — persisted/canonical semantic evolution is explicit and compatible.

Primary failure modes guarded here are semantic overreach, dynamic-value guessing,
framework hardcoding inside the indexer, and silent loss of old route/event payloads.

## Acceptance evidence matrix

| AC | Required proof | Evidence |
|---|---|---|
| 9.4-01 | FastAPI literal decorators produce typed routes; dynamic paths fail closed | `tests/test_repository_framework.py` |
| 9.4-02 | Express literal single/multiline registrations produce routes only with typed `express` import | `tests/test_repository_framework.py` |
| 9.4-03 | Spring MVC class prefix + method mapping produce scoped route evidence | `tests/test_repository_framework.py` |
| 9.4-04 | Spring `RequestMapping` preserves multiple explicit HTTP methods | `tests/test_repository_framework.py` |
| 9.4-05 | `KafkaListener` literal topic produces consumed-event evidence | `tests/test_repository_framework.py` |
| 9.4-06 | Explicitly typed `KafkaTemplate` receiver + literal topic produces produced-event evidence | `tests/test_repository_framework.py` |
| 9.4-07 | Dynamic topics and untyped producers remain missing | `tests/test_repository_framework.py` |
| 9.4-08 | Malformed Java annotation scan is bounded and recovers | `tests/test_repository_framework.py` |
| 9.4-09 | Legacy string routes/events hydrate without invented facts | `tests/test_repository_evidence.py` |
| 9.4-10 | Top-level Express route chunks gain behavior without gaining references/calls | `tests/test_repository_evidence.py` |
| 9.4-11 | Solr projection v2 round-trip preserves typed framework behavior | `tests/test_repository_evidence.py` |
| 9.4-12 | Contract v7 forces one safe rebuild at unchanged repository revision | real NeuroTrack dry-run |
| 9.4-13 | NeuroTrack exposes real route evidence with absolute line provenance | real NeuroTrack in-memory inspection |
| 9.4-14 | Document cardinality remains unchanged | real NeuroTrack dry-run |
| 9.4-15 | Runtime remains in the same practical performance order as 9.1–9.3 | real NeuroTrack timed dry-run |
| 9.4-16 | Ruff/mypy/focused regressions pass | local validation commands |

## Validation evidence recorded

### Real NeuroTrack dry-run — passed

Observed on 2026-08-20:

```text
mode: full_rebuild
noop: False
reason: indexing_contract_changed
fingerprint: sha256:69555741b7f2205089b7a599a34a7640a23fb38b58baebcad37aa4417d945a46
added: 7163
updated: 0
deleted: 0
unchanged: 0
resulting_document_count: 7163
replace_repository: True
real: 4.761s
```

This proves contract v7 invalidates the previous snapshot safely, cardinality is
unchanged, and framework extraction remains in the same practical performance order
as Parts 9.1–9.3.

### Real NeuroTrack Express inspection — semantic gate passed

The current local working-copy revision of
`src/modules/medication/routes/index.js` was clean according to `git status --short`
and contains route literals including `/occurrences`, `//usages`,
`//usages/reschedule`, `//usage` and `/` in the inspected source. The direct 9.4
extractor and the canonical `RepositoryIndexer` documents reproduced those exact
route literals with:

- owner `modules.medication.routes.index`;
- framework `express`;
- mechanism `router.<verb>`;
- absolute source lines;
- resolution `framework_pattern`.

The multiline `router.get(... '/occurrences' ...)` declaration was detected. Swagger
comment paths were not promoted as Express behavior. The initially suspicious loss
of `:id` was therefore traced to the checked-out NeuroTrack source revision rather
than semantic rewriting by the extractor. The repository's focused Express fixture
also preserves `/:id/usage` when that literal exists in source.

The route at line 145 legitimately appears in both overlapping source documents
(`1-160` and `141-192`). That duplication reflects Part 4 chunk overlap and is not a
framework-extraction mutation.

## Validation gate

9.4 is not validated until:

1. focused framework/evidence/import/reference/call/structure tests pass;
2. Ruff is clean for new/modified source and tests;
3. focused mypy is clean;
4. NeuroTrack dry-run reports `indexing_contract_changed` for contract v7;
5. resulting document count remains `7163` unless an independently explained source
   change occurred;
6. real Express route registry documents expose typed routes with correct absolute
   line provenance;
7. service chunks that do not declare framework behavior remain empty;
8. dry-run remains in the same practical performance order as the validated
   ~4–5 second 9.1–9.3 baseline.

Gates 4, 5, 6 and 8 are now proven by real NeuroTrack execution. Gate 7 has focused
regression coverage but still belongs to the pending executable test suite. Gates
1–3 remain pending until local pytest/Ruff/mypy evidence is recorded.

## Explicit non-goals

- SAP Commerce `items.xml`, Spring XML bean wiring, ImpEx, extensioninfo or event
  semantics;
- framework auto-discovery/configuration;
- cross-file route prefix composition;
- OpenAPI/Swagger comment parsing;
- event payload/schema inference;
- Graph/Neo4j persistence;
- new Solr projection fields;
- ranking changes.

SAP-specific semantic extractors remain a later pack built on top of the generic
9.1–9.4 evidence contracts.
