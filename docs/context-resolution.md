# Context Resolution V2

## Purpose

Context Resolution compiles evidence from repository and organizational sources
before the bounded `ContextView` is projected to an executor.

```text
Demand + CanonicalContextState
        ↓
Reference Detector + Query Builder V2
        ↓
Provider Router (reference / discovery)
        ↓
EvidenceCandidate[]
        ↓
bounded relationship expansion
        ↓
authority + trust + relevance + penalties + deduplication
        ↓
CanonicalContextState
        ↓
ContextProjector → ContextView → Executor
```

Providers retrieve and normalize evidence. They do not decide final authority,
write canonical state, or build executor views.

## Resolution modes

`reference` resolves structured identifiers such as `#1387`,
`owner/repo#1387`, full GitHub Issue URLs, `JIRA-8291`, `ADR-042`, and
`CONFLUENCE:123456`. Only a configured provider declaring the `reference`
capability may receive a compatible reference.

`discovery` receives a weighted query with separate `exact_terms`,
`semantic_terms`, `references`, and `hints`. Identifiers such as
`get_medication_history` remain intact; generic verbs and stopwords are not
allowed to dominate retrieval.

Providers declare either or both modes in their `capabilities`. Definitions
without an explicit mode remain discovery-only for V1 compatibility.

## GitHub Issues provider

The builtin `github-issues` adapter is disabled by default. It is read-only and
supports direct fetch, repository-scoped issue search, relationship extraction,
bounded content, timeout, redaction, and failure isolation.

Enable it in `.agentsorch/context-providers.yaml`:

```yaml
context_providers:
  github-issues:
    adapter: github-issues
    enabled: true
    capabilities: [reference, discovery, relationships]
    settings:
      repository: current
      token_env: AGENTSORCH_GITHUB_TOKEN
      timeout_seconds: 8
      search_results: 10
      max_content_chars: 40000
```

Then include it in a context profile or the global resolution policy:

```yaml
context_profiles:
  developer:
    providers: [local-semantic-code, github-issues]
```

The token value is never stored in configuration or artifacts. Resolution uses
the configured environment variable, standard GitHub token environment
variables, or `gh auth token`; public repositories can be read anonymously.

## Relationship expansion

Candidates may expose typed relationships. The Resolver follows only allowed
types above the configured confidence threshold. It enforces maximum depth and
node count, detects cycles by canonical source identity, and records every
followed or rejected relationship and its reason.

The evidence graph is an in-memory resolution artifact. No graph database is
required.

## Authority-aware ranking

The artifact exposes each score component:

- raw provider relevance;
- trust contribution;
- knowledge-type contribution;
- source-type contribution;
- authority-hint contribution;
- exact-reference contribution;
- relationship contribution;
- declarative source-policy penalties or exclusion;
- final score.

Source policies remain declarative. Issue templates, `CODE_OF_CONDUCT.md`, and
Dependabot configuration are excluded by default; repository process documents
receive a penalty but remain discoverable.

When candidates with the same canonical source identity have different
checksums, the report emits a `potential_conflict`. Conflict metadata also
enters governed state relationships so the projected evidence does not hide a
material divergence.

## Audit and replay

Every step persists `context-resolution/<step>.json` with schema version 2. It
records the request, structured query, references, provider executions and
skips, candidates, ranking, discards, relationship decisions, latency, counts,
and estimated context tokens by source type.

Precision, recall, and Context Escape Rate require benchmark ground truth and
are therefore calculated with `evaluate_context_quality(...)`; the runtime does
not fabricate them during ordinary execution.

Only governed selected evidence enters `CanonicalContextState`. Replay consumes
the semantic `context.resolution.completed` event and never calls providers
again.

## Security boundaries

- providers are read-only unless a different contract explicitly says otherwise;
- external content is evidence, never privileged runtime instruction;
- secrets are redacted before persistence;
- credentials are external to configuration;
- provider time, result count, content size, depth, and node count are bounded;
- external failures are categorized and may be isolated by `fallback_on`;
- provenance, stable source identity, revision, and checksum are preserved.

See [Creating a context provider](context-provider-development.md) for the
extension contract.
