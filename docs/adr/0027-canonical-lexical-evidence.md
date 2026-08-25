# ADR 0027: Canonical lexical evidence for Repository Knowledge

## Status

Accepted.

## Context

Issue #77 introduces Solr Evidence Projection v3 as a deterministic, rebuildable
projection of canonical Repository Knowledge.

The intended boundary is:

```text
repository source
      ↓
RepositoryIndexer
      ↓
KnowledgeDocument / KnowledgeEvidence
      ↓
projection compiler
      ↓
Solr / future backend projections
```

During Phase 1 audit of #77, a canonical-contract gap was identified.

The current repository indexing pipeline performs full-source lexical analysis
before projecting observations onto chunks. This is necessary because a
non-initial chunk can begin while the source is already inside a multiline
string, template literal, comment or another lexical state established by bytes
before `KnowledgeDocument.line_start`.

The resulting per-chunk exact identifier observations are currently carried as
`RepositoryIndexResult.lexical_identifier_observations`. They are transient and
are not serialized as part of `KnowledgeDocument` or `KnowledgeEvidence`.
Projection v2 can consume that sidecar, but Projection v3 requires a stronger
architectural property:

```text
ProjectedKnowledgeRecord =
    f(canonical Repository Knowledge, projection configuration)
```

A projection must not require an additional transient semantic source.

The alternatives considered were:

1. keep the lexical sidecar as an additional projection input;
2. re-lex every chunk independently;
3. suppress exact lexical identifiers for non-initial chunks;
4. make every chunk lexically self-contained by changing chunking semantics;
5. introduce a new source-observation aggregate beside `KnowledgeDocument`;
6. represent the observed per-chunk lexical facts as typed canonical evidence.

Keeping the sidecar would make persisted projection semantics depend on
non-canonical state and would permit the same canonical corpus to produce
different backend projections. Re-lexing isolated chunks can incorrectly grant
exact-identifier semantics to tokens that are actually inside strings/comments.
Suppressing identifiers is fail-closed but regresses valid source evidence.
Changing chunking semantics has a much larger cross-language blast radius.
Introducing a separate canonical source-observation aggregate may become useful
later, but is not required to represent this fact and would expand the current
Repository Knowledge model substantially.

The lexical observation is not Solr metadata or ranking state. It is a fact
observed from repository source: a token was proven to be an executable/source
identifier under the lexical context of the complete source. That fact remains
valid independently of whether the consumer is Solr, a future Graph projection,
an export, an analyzer or another search backend.

## Decision

AgentsOrch will represent the minimum source-proven lexical facts required by
backend projections as **typed canonical `KnowledgeEvidence`**.

The canonical model owns the observed fact; it does not persist lexer-internal
implementation state merely to reproduce how the fact was discovered.

Conceptually:

```text
full repository source
        ↓
source-aware lexical analysis
        ↓
RepositoryIndexer
        ↓
KnowledgeDocument
  └── KnowledgeEvidence
        └── lexical evidence
              └── source-proven exact identifiers
        ↓
canonical_payload
        ↓
┌──────────────────┬──────────────────┐
│                  │                  │
Solr projection    Graph projection   future projection
```

The exact Python type/field names are implementation details to be finalized by
the canonical contract change, but the following semantics are normative:

- lexical evidence is canonical, typed and backend-neutral;
- it contains observed semantic facts needed by consumers, not a dump of lexer
  state, masks, ASTs or parser internals;
- exact identifiers in this evidence must be source-proven using the supported
  lexical policy and must not be inferred from comments/documentation prose;
- provenance remains owned by the containing `KnowledgeDocument` and its
  existing `KnowledgeProvenance` unless a concrete evidence-level provenance
  requirement is independently demonstrated;
- `KnowledgeDocument.metadata` remains operational only and must not carry this
  semantic evidence;
- Solr may derive `identifiers_exact` and related projection fields from the
  canonical lexical evidence, but those Solr fields remain rebuildable and are
  not canonical truth;
- the Context Resolver does not gain lexical parsing or Solr-specific semantics;
- RepositoryIndexer remains backend-neutral: it produces canonical evidence,
  not Solr fields;
- future backends consume the same canonical fact instead of reproducing source
  parsing independently.

## Canonical contract evolution

This decision is a genuine canonical semantic change, not a Solr projection
version change disguised as one.

Therefore the implementation must explicitly evolve the Repository Knowledge
indexing contract according to the repository's existing versioning and
compatibility rules.

The implementation must not merely add a field and leave the old contract
version unchanged.

At minimum it must define and prove:

1. the typed lexical evidence representation and serialization;
2. deterministic normalization/order/deduplication;
3. canonical `to_mapping` / read-back compatibility;
4. behavior for canonical payloads produced by the prior indexing contract;
5. rebuild/migration behavior required by the contract change;
6. exact preservation of existing source-aware lexical semantics, including
   non-initial chunks;
7. no contamination of operational metadata;
8. no dependency on Solr, Benchmark 006, repository names, frameworks or domain
   vocabulary;
9. no change to Context Resolver authority, trust, coverage or satisfaction;
10. deterministic projection from canonical input after the change.

The Solr Projection v3 version and canonical indexing contract remain separate
version axes. Both may change as a consequence of #77, but for different
reasons:

```text
canonical indexing contract
  changes because canonical semantic evidence changes

Solr projection version
  changes because the backend representation/retrieval projection changes
```

## Why this follows established architecture

This decision reinforces rather than weakens the existing Repository Knowledge
principles:

```text
KnowledgeDocument = canonical repository knowledge
KnowledgeEvidence = canonical semantic evidence
metadata          = operational only
backend record    = rebuildable projection
```

It also preserves the established ownership boundaries:

- source observation/extraction belongs before the backend boundary;
- canonical semantic facts belong in typed Repository Knowledge;
- backend-specific normalization belongs in the projection compiler;
- provider relevance remains provider relevance;
- authority, trust, coverage and requirement satisfaction remain owned by the
  Context Resolver;
- backend projections must be reproducible from canonical knowledge.

The decision intentionally rejects a convenient but hidden parallel semantic
channel between RepositoryIndexer and Solr.

## Consequences

### Positive

- Projection v3 can become a true function of canonical knowledge plus
  projection configuration;
- canonical snapshots contain the semantic facts required to rebuild backend
  projections deterministically;
- non-initial chunks preserve valid exact-identifier evidence without treating
  comments/strings as executable identifiers;
- Solr no longer needs a transient lexical sidecar as semantic input;
- future Graph/search backends can reuse the same evidence without reparsing the
  workspace;
- canonical/projection drift becomes easier to test and audit;
- Benchmark 006 improvements can be attributed to generic canonical/projection
  semantics rather than hidden benchmark-adjacent state.

### Costs

- the canonical indexing contract must be versioned and migration/read behavior
  must be proven;
- canonical payload size increases by the bounded lexical evidence stored per
  chunk;
- fixtures and serializers that construct `KnowledgeEvidence` may require
  updates;
- existing transient lexical observation plumbing must be retired only after
  equivalent canonical behavior is proven;
- the #77 Phase 1 exit gate remains blocked until this contract evolution is
  implemented and independently audited.

## Risks and controls

### Risk: turning canonical evidence into a parser dump

Control: persist only stable observed facts required by canonical consumers.
Lexer state, masks, token offsets and AST internals are excluded unless a future
independent requirement proves they are canonical facts.

### Risk: language-specific semantics leaking into core contracts

Control: the canonical evidence shape represents generic lexical identity. The
extractor may be language-aware; the evidence contract must not branch on
JavaScript, Dart, Java, SAP Commerce, Flutter or another concrete technology.

### Risk: duplicating symbols/relations unnecessarily

Control: lexical evidence represents source-proven identifier occurrence, not
symbol declaration or relationship authority. Existing typed symbol/relation
evidence remains authoritative for those stronger semantics.

### Risk: version axes becoming conflated

Control: canonical indexing contract and Solr projection version remain
explicitly independent and are bumped only for their respective semantic
reasons.

## Rejected alternatives

### Projection sidecar as an accepted second input

Rejected because it creates a non-canonical semantic dependency for a persisted,
rebuildable projection.

### Independent chunk re-lexing

Rejected because a chunk may lack the lexical state established before its
first byte and can therefore produce false exact identifiers.

### Suppress lexical evidence for non-initial chunks

Rejected as a final design because it discards valid source evidence and
regresses retrieval capability.

### Lexically self-contained chunking

Not selected for this problem. It can be reconsidered independently if semantic
chunking becomes a product requirement, but changing chunk boundaries across
supported languages is disproportionate to representing an already-observed
canonical fact.

### Separate canonical source-observation aggregate

Deferred. A source-level canonical aggregate may be justified later for facts
that cannot naturally belong to a document/chunk, especially cross-document or
source-level graph evidence. The current lexical fact is naturally attributable
to the chunk and does not justify introducing that larger primitive now.

## Relationship to issue #77

This ADR resolves the architectural decision that blocked Phase 1 of issue #77.
It does **not** declare Phase 1 complete.

The required sequence is:

```text
ADR 0027 accepted
      ↓
canonical lexical evidence contract implemented/versioned
      ↓
transient projection sidecar dependency removed
      ↓
Phase 1 canonical → projection determinism tests pass
      ↓
independent Phase 1 audit
      ↓
only then Phase 2 may start
```

No Phase 2 lexical/structural channel expansion, relation normalization, query
mapping, ranking tuning, Benchmark 006 tuning or candidate-budget change is
authorized by this ADR.

## Required regression proof

Before #77 Phase 1 can close, tests must prove at least:

1. source-aware lexical analysis produces typed canonical lexical evidence;
2. non-initial chunks preserve correct source-proven exact identifiers;
3. comments, strings, templates and documentation do not gain exact-identifier
   authority;
4. canonical serialization/read-back preserves lexical evidence losslessly;
5. identical canonical input produces identical projection output for the same
   projection configuration;
6. rebuilding the projection does not depend on
   `RepositoryIndexResult.lexical_identifier_observations` or workspace source;
7. metadata remains uncontaminated;
8. previous canonical contract payloads are handled according to the explicit
   compatibility/migration decision;
9. Solr projection remains backend-specific and rebuildable;
10. Context Resolver behavior and authority boundaries are unchanged;
11. neutral fixtures prove the behavior without Benchmark 006 vocabulary;
12. Phase 2+ behavior is absent from the remediation diff.
