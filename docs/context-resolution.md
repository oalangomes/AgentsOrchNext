# Context Resolution v1

## Purpose

Context Resolution is the discovery stage between the governed demand/state and the bounded context projection sent to an executor.

```text
Demand + CanonicalContextState
        ↓
Query Builder
        ↓
Context Resolver
        ↓
Context Providers
        ↓
Evidence Candidates
        ↓
normalization / ranking / trust / deduplication
        ↓
CanonicalContextState
        ↓
ContextProjector
        ↓
ContextView
```

The resolver discovers knowledge. The projector decides what an execution is allowed and able to see within its profile and token budget.

## Local semantic provider

The bootstrap provider is `local-semantic-code`. It is intentionally local, deterministic and explainable. It adapts the reusable core ideas from the `semantic-search-extractor` Python skill:

- lexical repository search;
- query aliases;
- line-context slices;
- semantic classification rules;
- technical-role hints;
- domain/product hints;
- test/document/config classification;
- source and line provenance.

It does **not** require embeddings, Solr, a graph database or an LLM.

Search is implemented in portable Python. Git is used only to enumerate tracked/unignored files when available; filesystem enumeration is the fallback.

## Provider contract

A provider receives a `ContextResolutionRequest` and returns a normalized `ContextProviderResult` containing `EvidenceCandidate` objects.

Providers do not write the canonical state and do not build a `ContextView`.

Each candidate may carry:

- source path;
- line range;
- content slice;
- knowledge type;
- provider score;
- query terms that matched;
- semantic categories/types;
- symbols;
- revision and checksum;
- trust level;
- selection reasons.

The resolver owns cross-provider composition.

## Authority and trust

Provider relevance and source authority are separate signals. The default resolution policy boosts business-rule and ADR sources and marks legacy paths as untrusted. These are declarative source policies in `defaults/config.json`, not Python product decisions.

This lets a semantically relevant legacy implementation remain discoverable without being silently treated as the current source of truth.

## Run artifacts

Each execution step persists:

```text
.agentsorch/runs/<run-id>/
  context-resolution/<step-id>.json
  state/current.json
  contexts/<step-id>.json
  events.jsonl
```

The resolution artifact records:

- derived queries;
- providers called;
- provider candidates;
- selected candidates;
- discarded candidates and reasons;
- scores and provenance;
- resolution metrics.

Events record:

- `context.resolution.started`;
- `context.provider.completed`;
- `context.resolution.completed`;
- then `context.projected`.

`context.resolution.completed` is a semantic event. The reducer uses it to enrich `CanonicalContextState` with evidence, relevant files, symbols, business rules, relevant tests and relationships. Replay therefore reconstructs the same state without rerunning providers.

## Configuration

Providers are loaded from declarative definitions under `defaults/context-providers/` and may be overridden from repository/global configuration.

The active provider list is selected by the context profile or the global `context_resolution.providers` policy. The resolver itself does not select product provider IDs.

## Deliberate non-goals for v1

The first vertical does not include:

- vector search or embeddings;
- Solr retrieval;
- graph traversal;
- LLM query generation or reranking;
- memory promotion;
- a second provider-specific state/cache subsystem.

Those capabilities can be introduced as providers only after benchmarks show that the local deterministic resolver has reached its useful limit.

## Benchmark metric

A useful validation metric is **Context Escape Rate**:

```text
relevant sources discovered by the executor outside ContextView
---------------------------------------------------------------
             total relevant sources used by executor
```

The goal is not necessarily zero. The executor remains allowed to inspect additional source when projected context is insufficient. The resolver should substantially reduce unnecessary rediscovery while preserving correctness and traceability.
