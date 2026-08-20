# Final report — Repository indexing and repository knowledge evolution

status: current cycle fully validated through Part 9.4.1
branch: feat/repository-indexing-evolution
date: 2026-08-20
scope: Parts 1–9.4.1

> This document is a descriptive validation/closure report for the current evolution
> cycle. It does not replace ADRs or canonical architecture contracts.

## Executive summary

The repository indexing work evolved from a single local repository scan into a
backend-neutral repository knowledge pipeline with deterministic acquisition,
incremental synchronization, structural chunking, typed semantic evidence,
repository-local policy, operational inspection and multi-repository orchestration.

The canonical architectural boundary is now:

```text
Repository source
      ↓
MaterializedRepository
      ↓
RepositoryIndexer
      ↓
KnowledgeDocument[]
      ↓
canonical repository knowledge
      ↓
backend projections
   ↙          ↘
 Solr       Graph/Neo4j (future)
```

Solr is a rebuildable search projection. It is not the source of truth for repository
knowledge. Graph/Neo4j is intentionally not part of this delivery; the canonical
knowledge model is now rich enough to support such a projection later without
coupling `RepositoryIndexer` to a graph database.

The major outcome of Parts 9.1–9.4 is that repository knowledge is no longer limited
to searchable text and declaration metadata. It can now carry typed, provenance-rich
facts about imports, references, calls, routes and framework events while preserving
fail-closed semantics whenever identity or behavior cannot be proven safely.

Part 9.4.1 then normalized the persisted canonical representation: `evidence` remains
a first-class top-level field while the legacy duplicate `metadata.evidence` shadow
is removed from newly produced documents. Legacy payloads remain readable, Solr
projection stays at version `2`, and the indexing contract advances to version `8`.

Part 8 formal validation also completed the multi-repository orchestration gate. The
same single-repository lifecycle is now proven to compose across repositories with
duplicate-writer prevention, bounded concurrency, per-collection serialization,
failure isolation, governed CLI exit semantics and a real zero-write orchestration
dry-run against the persisted Solr collection.

## Current delivery status

| Part | Capability | Status |
|---|---|---|
| 1 | Repository source abstraction | validated |
| 2 | Git-aware incremental discovery and targeted Solr persistence | validated |
| 3 | Structural extractors and indexing fingerprint | validated |
| 4 | Knowledge-type-aware structural chunking | validated |
| 5 | Rich structural `KnowledgeDocument` evidence | validated |
| 5.1 | Structural-aware exact-symbol Solr ranking | validated |
| 6 | Declarative `.agentsorch/indexing.yaml` | validated |
| 7 | `status`, `inspect`, `dry-run` operational CLI | validated |
| 8 | Multi-repository orchestration | validated |
| 8.1 | Git-backed repository source | validated |
| 9.1 | Typed import evidence | validated |
| 9.2 | Typed reference evidence | validated |
| 9.3 | Typed call evidence | validated |
| 9.4 | Typed framework route/event evidence | validated |
| 9.4.1 | Canonical evidence payload normalization | validated |

There is no remaining staged validation carry-over in this repository-indexing cycle.
The next work should begin only after a separate architecture decision chooses which
new capability family to introduce.

## What the architecture can represent now

### Canonical document

Conceptually:

```text
KnowledgeDocument
├── repository / branch / revision / path
├── content + chunk provenance
├── language / knowledge_type / technical_role
├── symbols[]
├── evidence
│   ├── symbol
│   ├── structure
│   │   ├── module / package / namespace
│   │   ├── imports: ImportEvidence[]
│   │   └── exports[]
│   ├── section
│   ├── behavior
│   │   ├── methods[]
│   │   ├── routes: RouteEvidence[]
│   │   ├── events_produced: EventEvidence[]
│   │   ├── events_consumed: EventEvidence[]
│   │   └── config_keys[]
│   └── relations
│       ├── dependencies[]
│       ├── references: ReferenceEvidence[]
│       └── calls: CallEvidence[]
└── metadata
    ├── chunk_discriminator
    ├── chunk_strategy
    ├── source_checksum
    ├── source_size_bytes
    └── symbol_extractor
```

`metadata` is operational chunk/extractor metadata. Semantic evidence is represented
once, at top level. Payloads written before Part 9.4.1 that still contain
`metadata.evidence` remain hydratable through the legacy fallback and are normalized
when reconstructed.

### Import evidence

Imports preserve source, binding name, alias, kind and source line when observable.
Raw import/dependency semantics remain available for compatibility while typed
bindings support later relational reasoning.

Example:

```json
{
  "name": "User",
  "source": "../models/user.js",
  "alias": null,
  "kind": "default",
  "line": 2
}
```

### Reference evidence

A reference means an imported binding was actually observed inside the exact source
chunk. It does not imply a call.

```json
{
  "source_symbol": "modules.user.services.userService.getById",
  "name": "User",
  "target": "User",
  "source": "../models/user.js",
  "kind": "identifier",
  "line": 48,
  "resolution": "import_binding"
}
```

### Call evidence

A call means call syntax was observed. Imported bindings are resolved when proven;
otherwise syntactically real calls may remain explicit but unresolved rather than
being assigned an invented type.

```json
{
  "source_symbol": "modules.user.services.userService.getById",
  "callee": "User.findById",
  "target": "User.findById",
  "source": "../models/user.js",
  "kind": "member_call",
  "line": 48,
  "resolution": "import_binding"
}
```

For an unresolved receiver such as `this.repository.findHistory(...)`, canonical
evidence can preserve the lexical call with `resolution="syntax"` and `source=null`
rather than guessing the repository implementation.

### Framework behavior evidence

Part 9.4 adds typed routes and events through dedicated framework extractors.
Initial high-signal coverage includes:

- Express route registration;
- FastAPI route decorators;
- Spring MVC mapping annotations;
- Spring Kafka listeners and typed `KafkaTemplate.send(...)` producers.

Example route:

```json
{
  "source_symbol": "modules.medication.routes.index",
  "http_method": "GET",
  "path": "/occurrences",
  "framework": "express",
  "mechanism": "router.get",
  "line": 63,
  "resolution": "framework_pattern"
}
```

Framework extraction remains fail-closed for dynamic paths/topics, missing framework
imports, unknown receivers, arbitrary decorators/annotations and ambiguous mappings.

## Evidence chain established by Parts 9.1–9.4

The generic semantic layer now progresses from weak structural relation to stronger
behavioral evidence without conflating the levels:

```text
ImportEvidence
      ↓ known binding
ReferenceEvidence
      ↓ binding observed in this exact chunk
CallEvidence
      ↓ actual invocation syntax
FrameworkEvidence
      ↓ framework-specific route/event semantics
```

This distinction is a key correctness property.

For example:

```text
User imported                    → dependency/import evidence
User identifier observed         → reference evidence
User.findById(...) observed      → call evidence
router.get('/users', ...)        → route evidence
```

None of the weaker observations is automatically promoted into a stronger claim.

## Real NeuroTrack validation

NeuroTrack has served as the primary real-world validation corpus across the staged
work.

### Stable corpus cardinality

After structural chunking stabilized, the real repository corpus remained at:

```text
7163 canonical KnowledgeDocument records
```

Parts 5, 9.1, 9.2, 9.3, 9.4 and 9.4.1 changed canonical evidence/serialization
semantics without changing that document cardinality. The corpus checksum remained:

```text
e0020cd3cce03eaaae87f0ec2e31366786493812e789c51870ac88d14d19d628
```

### Part 9.1 performance

```text
real 0m4.065s
```

Typed imports were validated on real JavaScript/Node service code, and a potentially
pathological multiline JS/TS regex implementation was rejected and replaced with a
linear scanner before validation.

### Part 9.2 performance

```text
real 0m4.127s
```

Real `getById` evidence proved chunk-local references:

```text
mongoose  line 44
User      line 48
mongoose  line 50
```

`UserServiceError` did not inherit those references, proving relation evidence was
not blindly copied at file scope.

### Part 9.3 performance

```text
real 0m4.724s
```

Real `getById` call evidence included:

```text
mongoose.Types.ObjectId.isValid  import_binding
User.findById                    import_binding
UserServiceError                 syntax
```

The result demonstrated that references do not automatically become calls and that
local constructor syntax remains distinguishable from imported-target resolution.

### Part 9.4 performance

```text
real 0m4.761s
```

Contract v7 dry-run:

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
```

Real Express route inspection proved:

- multiline route registration is recognized;
- module identity can own top-level route behavior when there is no primary symbol;
- Swagger/comment paths do not become Express behavior;
- route paths are preserved from the checked-out source rather than normalized or
  repaired by inference;
- overlapping chunks may both carry the same observation when the source line is in
  the overlap window.

Focused pytest, Ruff and mypy gates for Part 9.4 were reported green on 2026-08-20.
Exact test counts were not reconstructed because the individual outputs were not
captured in the final validation exchange.

### Part 9.4.1 canonical payload normalization

End-to-end inspection of the real `getById` document found that `KnowledgeEvidence`
was serialized twice inside `canonical_payload`: once as first-class `evidence` and
again as legacy `metadata.evidence`.

For the inspected evidence-rich document:

```text
before:         9671 bytes
after:          5842 bytes
saved:          3829 bytes
reduction:      39.59%
```

The reduction is document-specific and is not extrapolated to the full corpus.
However, it proved the duplicate representation had material storage, transport and
parsing cost.

Contract v8 intentionally forced one safe rebuild at the unchanged NeuroTrack Git
revision. The real rebuild persisted:

```text
mode: full_rebuild
reason: indexing_contract_changed
document_count: 7163
corpus_checksum: e0020cd3cce03eaaae87f0ec2e31366786493812e789c51870ac88d14d19d628
indexing_fingerprint: sha256:854c2a88eaa998f88335d428c8e3303bc5691c585c1946714987ae4ac99be7f2
projection_version: 2
real: 2m44.450s
```

Direct read-back from Solr then proved the stored payload, not merely the in-memory
mapper result:

```text
projection_version: 2
source_checksum_len: 71
canonical_payload_bytes: 5842
top_level_evidence: True
metadata_evidence: False
references: 3
calls: 4
```

The complete source checksum remained intact (`sha256:` plus a 64-character digest).
An earlier display ambiguity that showed only `sha256` was therefore not a data or
provenance defect.

Focused gates for the mapper/contract cleanup were reported green. The dedicated
validation record is maintained in
`repository-indexing-evolution-9.4.1-canonical-evidence-payload.md`.

## Performance trend

The semantic extraction stages remained in the same practical runtime order:

| Stage | Real NeuroTrack dry-run |
|---|---:|
| 9.1 typed imports | 4.065 s |
| 9.2 references | 4.127 s |
| 9.3 calls | 4.724 s |
| 9.4 framework behavior | 4.761 s |

Part 9.4.1 did not add semantic extraction. Its real full rebuild measured about
`2m44s` for `7163` documents and serves as a baseline for the complete Solr
persistence/validation lifecycle rather than a comparable extractor timing.

The important result is the absence of algorithmic regression as richer evidence was
added, while the full-rebuild measurement remains useful for future larger corpora.

## Source semantics and authority

Two source modes are intentionally different:

```text
local-workspace
  → current checked-out working copy
  → may include branch/staged/uncommitted state
  → working-copy authority

git
  → persistent mirror + fetch
  → exact requested branch/ref resolved to SHA
  → detached temporary worktree
  → canonical-repository authority
```

They must not be silently mixed as the same truth.

The Part 9.4 NeuroTrack route investigation reinforced this boundary: the framework
extractor preserved the route literals present in the checked-out repository state,
rather than silently substituting values observed in a different remote revision.

## Indexing contract evolution

The indexing fingerprint is deliberately independent from Git revision. Canonical
semantic or serialization changes therefore force a safe rebuild even when the
repository revision is unchanged.

Important contract milestones:

```text
v2  structural knowledge chunking
v3  rich structural evidence
v4  typed imports
v5  typed references
v6  typed calls
v7  typed framework behavior
v8  normalized first-class canonical evidence payload
```

Solr projection remains version `2`; rich evidence continues to travel through the
canonical payload. This keeps canonical evolution separate from search-schema
optimization.

## Multi-repository model

The orchestration layer treats a collection as a bounded searchable knowledge domain,
not as a one-repository container.

Conceptually:

```text
agentsorch-neurotrack
├── application repository A
├── application repository B
├── application repository C
├── application repository D
└── documentation repository
```

Each document retains repository identity and provenance. The manifest owns purpose
and collection routing. Duplicate writers for the same `(collection, repository)`
are rejected before execution.

Part 8 is formally validated. The orchestrator preserves the existing single-repository
runtime while adding bounded global concurrency, one active runner per collection,
failure isolation, disabled-target handling and aggregate result semantics.

### Part 8 formal validation

The focused regression suite closed all manifest, duplicate-writer, scheduling,
failure-isolation and CLI exit-code gates:

```text
pytest: 24 passed in 0.39s
Ruff:   All checks passed
mypy:   Success: no issues found in 5 source files
git diff --check: passed
Architecture Guardian audit: PASS
```

The final mypy-only production cleanup aligned the lock constructor with its declared
`_thread.LockType` by using `_thread.allocate_lock()`. No scheduler behavior or
mutual-exclusion semantics changed.

A real `orchestrate --dry-run` used both `oalangomes/AgentsOrchNext` and
`oalangomes/NeuroTrack_MS` against the existing `agentsorch-knowledge` collection.
The aggregate run succeeded with exit code `0`, global concurrency `2` and
per-collection concurrency `1`.

AgentsOrchNext planned a contract-driven full rebuild with `3423` upserts while
NeuroTrack remained a `7163`-document incremental no-op. Despite the planned
AgentsOrchNext replacement, persisted Solr state was unchanged:

```text
collection document count: 8889 → 8889
update requests:           255 → 255
cumulative adds:           42064 → 42064
deletes by ID:             126 → 126
deletes by query:          8 → 8
commits:                   15 → 15
auto commits:              0 → 0
soft auto commits:         0 → 0
```

Both repository snapshots retained the same revision, checksum, document count,
fingerprint, projection version, indexed timestamp and ready status before and after
the dry-run. This proves that Part 8 composes Part 7 dry-run semantics across multiple
repositories without introducing a second persistence path.

## Graph readiness assessment

The repository knowledge model is now graph-projectable without making Neo4j part of
the indexing core.

Possible future projection:

```text
(:Symbol)-[:IMPORTS]->(:Dependency)
(:Symbol)-[:REFERENCES]->(:Symbol)
(:Method)-[:CALLS]->(:Callable)
(:Symbol)-[:EXPOSES_ROUTE]->(:Route)
(:Symbol)-[:PRODUCES_EVENT]->(:Event)
(:Symbol)-[:CONSUMES_EVENT]->(:Event)
```

Graph projection must retain provenance and resolution strength. A `syntax` call must
not be upgraded to the same confidence as an `import_binding` call merely because a
graph database prefers a concrete edge target.

Chunk overlap also creates an explicit projection requirement: aggregate/graph
backends should deduplicate observations by canonical provenance and evidence
identity rather than deleting valid evidence from one canonical document.

### What is already strong enough for Graph

- repository/path/revision provenance;
- symbol and nested-method identity;
- typed import binding;
- chunk-local reference occurrences;
- call occurrences with resolution strength;
- route declarations;
- produced/consumed framework events.

### What Graph still cannot honestly infer

- runtime dispatch and polymorphic concrete targets;
- dependency-injection receiver identity unless separately proven;
- arbitrary local variable type flow;
- cross-repository symbol resolution;
- dynamic route composition;
- dynamic event topics;
- runtime configuration values;
- SAP Commerce-specific semantic relationships.

Those facts should remain missing until dedicated evidence extractors or another
trusted knowledge provider can prove them.

## Solr versus Graph

The evolved architecture supports complementary responsibilities:

```text
Solr
├── exact identifier retrieval
├── lexical/semantic document retrieval
├── ranking
└── evidence-bearing result retrieval

Graph
├── dependency traversal
├── impact traversal
├── call/route/event relationship traversal
└── topology questions
```

The Context Resolver can later compose both projections over the same canonical
knowledge instead of forcing one backend to solve every retrieval problem.

## What was deliberately not implemented

The current cycle did not add:

- Neo4j persistence;
- Kafka/event-driven indexing transport;
- graph traversal in the Context Resolver;
- cross-file type inference;
- runtime dependency-injection resolution;
- OpenAPI/Swagger parsing;
- SAP Commerce-specific semantics;
- new Solr projection fields for every evidence type;
- embedding/hybrid-search expansion beyond the existing search architecture.

This restraint is intentional. The generic knowledge contract had to become reliable
before adding platform-specific semantics or another persistence backend.

## SAP Commerce readiness

The generic layer is now a suitable foundation for a SAP-specific semantic pack, but
it does not yet understand SAP Commerce metadata as domain semantics.

High-value future extractors include:

1. `extensioninfo.xml`
   - extension identity;
   - required-extension relationships.

2. `items.xml`
   - item types;
   - inheritance;
   - attributes;
   - relations;
   - enums/collections.

3. Spring XML
   - bean id/class/parent;
   - property/reference wiring;
   - aliases.

4. ImpEx
   - operation/header/type;
   - macros;
   - referenced item types and attributes.

5. properties/configuration
   - typed configuration keys where useful.

These should be implemented as pluggable semantic extractors/packs over the same
canonical evidence architecture, not as SAP conditionals inside `RepositoryIndexer`.

## Recommended next architecture decision gate

The repository-indexing evolution is now fully validated. Do not immediately add
Neo4j, Kafka and SAP semantics in one movement.

The next decision should choose one controlled capability family and measure its value
against the canonical evidence contract already established.

### Path A — begin the SAP semantic pack

Use one representative SAP Commerce custom extension as the calibration corpus and
implement only the first high-value extractors, preferably `extensioninfo.xml`,
`items.xml` and Spring XML, measuring which relations materially improve retrieval.

### Path B — introduce a Graph projection

Project only already-proven canonical relationships first. Preserve provenance and
resolution strength and avoid using the graph to invent missing runtime/type facts.
The graph should remain a replaceable projection over canonical repository knowledge,
not a new source of truth.

Kafka/event transport remains a later operational concern and should not be introduced
merely because the indexing model now supports multiple repositories.

## Closure assessment

The repository knowledge subsystem has crossed an important architectural boundary.
It is no longer merely an indexing implementation around Solr. It is now a canonical,
backend-neutral evidence model capable of representing source structure and selected
semantic relationships with explicit provenance and confidence/resolution semantics.

Part 9.4.1 also removed the remaining duplicate semantic representation from newly
persisted canonical payloads, so the current contract is both semantically richer and
cleaner to store/transport than the validated v7 representation.

Part 8 completes the operational composition proof: multiple repositories can share
a governed orchestration layer without duplicating the canonical indexer or Solr
persistence lifecycle, and dry-run remains demonstrably zero-write across that
composition.

The core design remains intentionally conservative:

```text
observe → type → preserve provenance → project
```

not:

```text
search text → guess architecture → persist the guess as truth
```

That distinction is what makes the current model suitable for future Solr + Graph,
enterprise knowledge sources and SAP-specific enrichment without rewriting the core
indexing contract again.
