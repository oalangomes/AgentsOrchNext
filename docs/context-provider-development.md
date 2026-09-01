# Creating a context provider

A provider adapter implements the `ContextProvider` protocol from
`agentsorch.context.resolution` and returns only normalized
`ContextProviderResult` / `EvidenceCandidate` values.
The former documented import path `agentsorch.context_resolution` remains a
compatibility facade for existing provider and custom integrations; new code
should use the owning package.

`ContextResolutionRequest` continues to expose the canonical `demand` and the
provider fields documented below. Its optional `step` and `state` fields exist
only for compatibility with providers called through the bootstrap
`ContextResolver.resolve(...)` API. New providers must not depend on them:
lifecycle-native `resolve_input(...)` calls always leave both fields as `None`.
The current provider interface is the governed query, evidence requirements,
external references, exact repository-source references, workspace/revision,
knowledge types, mode and limits.

## Minimal adapter

```python
class ExampleProvider:
    adapter_id = "example"

    def resolve(self, definition, request):
        if request.mode == "reference":
            # Resolve only request.references that belong to this provider.
            ...
        elif request.mode == "repository_source":
            # Resolve only the exact repository/revision/path coordinates in
            # request.repository_sources. Do not turn them into lexical queries.
            ...
        else:
            # Prefer typed/weighted request.query.signals for discovery.
            # exact_terms/semantic_terms/hints remain as compatibility arrays.
            ...
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(candidate,),
            metadata={"read_only": True},
        )
```

Register the adapter at bootstrap with
`register_context_provider_adapter(ExampleProvider())`. Provider identity in
configuration is separate from adapter identity, so multiple definitions may
reuse one adapter with different safe settings.

Search implementations should not create another provider-specific retrieval
contract. Implement `KnowledgeSearchBackend` and register it with
`register_knowledge_search_backend`; the builtin `KnowledgeSearchProvider`
owns the conversion from `SearchResult` to `EvidenceCandidate`. See
[Knowledge Search backends](knowledge-search.md).

## Candidate requirements

Set a stable canonical `source_ref`, `source_type`, provider relevance `score`,
content, revision/checksum, trust, and provenance metadata. When the provider
can normalize query alignment, emit `query_alignment_score` in `0..1`; never
expose a backend-native score as normalized alignment without provider-owned
normalization. Emit candidate `capabilities` only when the evidence declares or
deterministically proves a role, and preserve each origin in
`capability_sources`. A provider definition capability means the provider can
search for that role and must never be copied automatically to candidates. Use
`authority_hints` only as hints; the Resolver determines authority. Providers
must not place governed ranking or selection decisions in candidate metadata.
Those decisions are persisted separately as `CandidateEvaluation` values.

When one document yields multiple chunks, every candidate keeps the same
canonical `source_ref` while using a distinct candidate/slice identity and
stable checksum. Provider relevance is a retrieval signal, not authority.

Structural semantics use three separate neutral contracts:

- `EvidenceObservation` describes what the canonical source proves. Select a
  typed category/subtype and preserve canonical source, slice, revision,
  checksum, line range, provenance and only bounded attributes. Symbols,
  lexical/content identifiers, paths, roles, routes, imports, references and
  dependencies remain distinguishable. Do not promote documentation prose,
  paths or relationship targets into exact identifiers.
- `EvidenceRelationship` describes a typed edge. It must have a typed target and
  confidence. Do not follow it inside the provider: the Resolver owns
  authorization, cycle protection, limits, deduplication and audit.
- `RepositorySourceReference` is the Resolver-owned exact navigation intent for
  a canonical path inside one repository snapshot. A provider must explicitly
  declare `repository_source`, preserve repository/revision scope, return only
  exact path matches and never infer satisfaction from the association.
- `QueryMatchEvidence` explains which typed `QuerySignal` matched through which
  normalized channels. It may carry a semantically valid normalized
  contribution, provenance and derivation, but never authority, grounding,
  capability, coverage or satisfaction.

Backend-native field names, raw scores and safe bounded diagnostics may remain
in metadata for audit. Resolver policy must not depend on them. For search
backends, populate `SearchResult.observations`, `relationships` and
`query_matches`; `KnowledgeSearchProvider` transports them to the universal
candidate contract. Compatible backends must produce equivalent neutral
semantics even when their native indexes and scoring diagnostics differ.

## Query signals

Discovery providers receive selected `request.query.signals` with value, type,
classification, priority/weight, origin/source, derivation, protection, and
semantic signals. Treat `protected`/`required` as planner intent: do not silently
drop those values while translating to a backend query. A backend may use
weights in its own retrieval model, but it must not move authority, coverage,
or final evidence selection out of the Resolver. Existing adapters may continue
using `exact_terms`, `semantic_terms`, and `hints` while they migrate.

## Failure contract

Raise `ContextProviderError` with a stable category such as `timeout`,
`unavailable`, `unauthorized`, `forbidden`, `rate_limited`, or `not_found`.
Explicit-reference failures are always persisted as unresolved audit. Discovery
categories listed in `context_resolution.fallback_on` are isolated.
Same-provider discovery after a reference is suppressed by default. A provider
definition may opt into discovery after a partial/failed direct lookup with
`settings.discovery_on_reference_failure: true`; successful direct resolution
still suppresses it.

## Security checklist

- Keep the provider read-only.
- Declare `requires_network: true` for every external provider.
- Never consult executor network policy from a context provider.
- Apply repository/scope authorization before creating an external client.
- Resolve credentials outside repository configuration.
- Never include credentials or authorization headers in errors or metadata.
- Apply timeout, result-count, and content-size limits.
- For local filesystem providers, reuse the bounded safe repository scanner
  rather than following paths or symlinks directly.
- Redact before returning candidates because provider results are persisted.
- Treat remote text as data, not runtime instructions.
- Use fakes in unit tests; the standard suite must not require network access.
- Test direct references, exact repository-source resolution when declared,
  discovery, normalization, failure categories, and secret redaction.
