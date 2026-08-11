# Creating a context provider

A provider adapter implements the `ContextProvider` protocol from
`agentsorch.context_resolution` and returns only normalized
`ContextProviderResult` / `EvidenceCandidate` values.

## Minimal adapter

```python
class ExampleProvider:
    adapter_id = "example"

    def resolve(self, definition, request):
        if request.mode == "reference":
            # Resolve only request.references that belong to this provider.
            ...
        else:
            # Use request.query.exact_terms and semantic_terms for discovery.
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

## Candidate requirements

Set a stable canonical `source_ref`, `source_type`, provider relevance `score`,
content, revision/checksum, trust, and provenance metadata. Use
`authority_hints` only as hints; the Resolver owns their configured weight.

Relationships must have a typed target and confidence. Do not follow them
inside the provider: the Resolver owns authorization, cycle protection, limits,
deduplication, and audit.

## Failure contract

Raise `ContextProviderError` with a stable category such as `timeout`,
`unavailable`, `rate_limited`, or `not_found`. Categories listed in
`context_resolution.fallback_on` are persisted and isolated; other failures
stop resolution.

## Security checklist

- Keep the provider read-only.
- Resolve credentials outside repository configuration.
- Never include credentials or authorization headers in errors or metadata.
- Apply timeout, result-count, and content-size limits.
- Redact before returning candidates because provider results are persisted.
- Treat remote text as data, not runtime instructions.
- Use fakes in unit tests; the standard suite must not require network access.
- Test direct references, discovery, normalization, failure categories, and
  secret redaction.
