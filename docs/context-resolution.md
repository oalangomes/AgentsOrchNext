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
relevance eligibility
        ↓
structural authority / trust / penalties + deduplication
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

When a provider receives a compatible explicit reference, direct resolution is
authoritative for routing: a complete direct result suppresses discovery in
that same provider and records `direct_reference_resolved`. A partial or failed
direct result also suppresses same-provider discovery by default. Providers
that did not receive the reference continue normal discovery. An explicit
fallback can be enabled per provider with:

```yaml
settings:
  discovery_on_reference_failure: true
```

The default is `false`; it does not affect relationship traversal from direct
evidence.

## GitHub Issues provider

The builtin `github-issues` adapter is disabled by default. It is read-only and
supports direct fetch, repository-scoped issue search, relationship extraction,
deterministic Markdown chunking, timeout, redaction, and typed failure isolation.

Enable it in `.agentsorch/context-providers.yaml`:

```yaml
context_providers:
  github-issues:
    adapter: github-issues
    enabled: true
    requires_network: true
    capabilities: [reference, discovery, relationships]
    settings:
      repository: current
      token_env: AGENTSORCH_GITHUB_TOKEN
      timeout_seconds: 8
      search_results: 10
      discovery_on_reference_failure: false
      max_chunk_chars: 12000
      max_chunks_per_issue: 20
```

Then include it in a context profile or the global resolution policy:

```yaml
context_profiles:
  developer:
    providers: [local-semantic-code, github-issues]
```

Network permission for retrieval is independent from executor permission and
must also be enabled explicitly:

```yaml
context_resolution:
  allow_network: true
  min_discovery_relevance: 0.10
```

`policies.allow_network` continues to control Codex/Copilot execution only. It
never authorizes a context provider.

The token value is never stored in configuration or artifacts. Resolution uses
the configured environment variable, standard GitHub token environment
variables, or `gh auth token`; public repositories can be read anonymously.

Resolved issues use canonical identities such as
`github://owner/repo/issues/1387`. Long issues produce separate deterministic
slice candidates (`#chunk=0`, `#chunk=1`, ...) that share the document
`source_ref`, revision and provenance. Labels and normative Markdown headings
drive classification. A generic issue remains `documentation` with no authority
hint; it is not silently promoted to a business rule.

Transport failures are normalized as `unauthorized`, `forbidden`,
`rate_limited`, `not_found`, `timeout`, `unavailable`, or
`invalid_reference`. Blocked network and repository access use
`network_not_allowed` and `cross_repository_not_allowed` in audit metadata.

## Local semantic provider

`local-semantic-code` remains offline and lexical. Its reusable safe scanner
accepts only regular files that resolve inside the workspace, rejects symlinks,
uses `O_NOFOLLOW` where available, and applies a portable path/stat validation
fallback. Existing include/exclude filters are retained. `max_file_bytes`,
`max_total_bytes`, and `max_files_scanned` bound reads; `safe_scan` metadata
records coverage, skipped-file reasons, bytes read, and truncation. A failed
file read is isolated from the rest of the scan. Redaction, revision, and
checksums are applied as before to returned evidence.

## Cross-repository policy

Only the current repository is readable by default. Cross-repository access is
an explicit union of allowed repositories and owners:

```yaml
context_resolution:
  cross_repository:
    enabled: true
    allowed_repositories: [acme/contracts]
    allowed_owners: [trusted-platform-team]
    allow_any_repository: false
```

Empty allowlists never mean global access. Global access requires both
`enabled: true` and `allow_any_repository: true`. The same decision is enforced
before direct fetch, discovery targeting, and relationship traversal; blocked
references remain visible in `unresolved_references` or relationship audit.

## Relationship expansion

Candidates may expose typed relationships. The Resolver follows only allowed
types above the configured confidence threshold. It enforces maximum depth and
node count, detects cycles by canonical source identity, and records every
followed or rejected relationship and its reason.

The evidence graph is an in-memory resolution artifact. No graph database is
required.

## Relevance and authority

`EvidenceCandidate.score` remains provider-supplied relevance. It determines
discovery eligibility through `min_discovery_relevance`; explicit references and
relationship-resolved evidence remain eligible independently of that threshold.

Eligible candidates are ordered lexicographically, not by an additive final
score:

1. explicit-reference priority;
2. authority determined by policy;
3. relationship provenance;
4. relevance;
5. trust;
6. penalties;
7. canonical source and slice identity.

This prevents a highly relevant README from outranking a less lexically similar
canonical contract. Provider facts remain in `EvidenceCandidate`; governance is
persisted separately as immutable `CandidateEvaluation` records. No ranking
decision is written into `candidate.metadata`.

Source policies express `authority`, `penalty`, `exclude`, `trust`, and
`knowledge_type`. Legacy `score_delta` remains readable for configuration
compatibility but is no longer the primary authority mechanism. Issue templates,
`CODE_OF_CONDUCT.md`, and Dependabot configuration are excluded by default;
repository process documents receive a penalty but remain discoverable.

Source-type desprioritization uses positive `source_type_penalties`; a source
type never grants authority implicitly. Legacy `source_type_weights` remains
accepted: negative values become positive penalties and positive values are
ignored. Negative `authority_hint_weights` likewise become explainable
`CandidatePenalty` entries, while positive values remain authority hints.
Legacy `exact_reference_weight` and `relationship_weight` keys are deprecated,
accepted silently, and ignored; they are absent from new defaults because V2
ordering is structural rather than additive.

When candidates with the same canonical source identity have different
checksums, the report emits a `potential_conflict`. Conflict metadata also
enters governed state relationships so the projected evidence does not hide a
material divergence.

## Audit and replay

Every step persists `context-resolution/<step>.json` with schema version 2. It
records the request, structured query, references, provider executions and
skips, normalized candidates, separate evaluations, unresolved references,
discards, relationship decisions, latency, counts, and estimated context tokens
by source type.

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
- context network and executor network permissions are independent;
- cross-repository access is deny-by-default and checked before client creation;
- external failures are categorized and may be isolated by `fallback_on`;
- provenance, stable source identity, revision, and checksum are preserved.

See [Creating a context provider](context-provider-development.md) for the
extension contract.
