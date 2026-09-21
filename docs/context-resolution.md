# Context Resolution V2

## Purpose

Context Resolution compiles evidence from repository and organizational sources
before the bounded `ContextView` is projected to an executor.

```text
governed lifecycle work
        ↓
lifecycle-owned ContextNeed[]
        ↓
QueryPlanningInput
        ↓
ContextQueryPlan
        ↓
durable write + read-back verification
        ↓
ContextResolver
        ↓
EvidenceCandidate × Need evaluation
        ↓
bounded evidence-grounded follow-up when still unmet
        ↓
durable ContextResolutionReport
        ↓
bounded projection
        ↓
post-projection satisfaction
        ↓
ContextView
        ↓
ExecutionContextEnvelope
        ↓
existing governed Execution runtime
```

Providers retrieve and normalize evidence. They do not decide final authority,
write canonical state, or build executor views.

## Lifecycle-neutral resolution input

Configured lifecycles call the Resolver through `ContextResolutionInput`, using
stable demand/lifecycle/stage/scope references and neutral requirements instead
of manufacturing bootstrap planning/state objects. `scope_ref` is identity and
audit metadata only: it is never added to a search query automatically because
it may be an opaque stable identifier. A caller that has semantic retrieval
intent for a scope supplies it separately through `scope_query_inputs`. Those
values enter the same governed query planner as other inputs, retain the
`scope_query_context` origin, and receive the existing identifier/path
classification and bounded protection rules. The Resolver does not interpret
the concrete type that produced those terms.

The original `ContextResolver.resolve(...)` API remains supported through the
bootstrap adapter. Provider requests emitted from that entry point retain the
caller's real `step` and `state` as compatibility-only fields. Requests emitted
from lifecycle-neutral `resolve_input(...)` always expose `step=None` and
`state=None`; current providers use query signals, evidence requirements,
references, workspace/revision, modes and limits instead.

The configured lifecycle selects the native path automatically for persisted
`ContextNeed` v3 records and consumes their typed semantics exactly as stored.
Persisted v2 Needs and fresh legacy lifecycle configuration that provides only
`context_need_kinds` remain on the isolated v2 compatibility path; neither the
lifecycle adapter nor Resolver policy defaults fabricate v3 subject, objective,
scope, association or satisfaction semantics. Mixed persisted v2/v3 Need state
fails closed instead of silently migrating either version.

Issue #43/Slice 03 may later derive richer lifecycle-owned v3 Needs from Stage,
scope, state and contract semantics. Context Resolution consumes those richer
Needs through the same native boundary and does not require a new Resolver.
Issue #3 does not claim that the richer #43 derivation is already implemented.

The P5/P6 native path is selected explicitly when `ContextResolutionInput`
carries precomputed provider-independent `query_plans`, planning inputs and/or
`reusable_evidence`.
Lifecycle/context ownership still derives `ContextNeed` semantics and query
planning remains outside the Resolver. The Resolver first normalizes and
evaluates reusable `EvidenceCandidate` values with its ordinary ranking and
requirement-satisfaction semantics. Only requirements still missing coverage
are sent to their corresponding plan. Provider consumption additionally
requires the canonical P4 `PersistedContextQueryPlan` downstream-eligibility
proof. Raw/transient plans remain diagnostic-only: they influence neither reuse
satisfaction nor provider calls. The Demand-wide query builder remains
isolated to bootstrap compatibility.

Reuse, reference, discovery, targeted compatibility retrieval and relationship
expansion share one request-global `_ResolutionBudget` ledger. This ledger is
the sole hard-accounting authority: candidate admission is bounded cumulatively
for the request, retrieval candidates are also bounded cumulatively per
provider, counters never reset between Needs or passes, and selected output and
relationship nodes retain their existing global bounds.

The native multi-Need path schedules consumption through a separate need-aware
allocator. It grants soft retrieval opportunities; it never admits a candidate
or decides satisfaction. Required Needs receive their initial opportunities in
explicit `(-priority, id)` order before any required Need may enter follow-up.
Each initial opportunity is a deterministic weighted share of the provider and
request capacity still available. Its weight is
`max(target, minimum_relevant, 1)` and the calculation protects eligible
required Needs still waiting. With typed follow-up disabled, the initial stage
retains the full legacy hard-cap opportunity. When it is enabled, the initial
stage is bounded by
`ceil(hard_limit / (max_targeted_passes + 1))` independently for the request and
each provider. This is a generic progressive window, not a fixed candidate
reservation: only actual admission consumes the hard ledger, unused capacity is
released immediately, and every refinement round shares the full remaining
residual deterministically among its still-eligible Needs. Priority controls
order and residual redistribution, not monopoly. Optional work participates in
the same cumulative ledger. Provider eligibility is evaluated independently, so
a disabled, incapable, unavailable or exhausted provider does not prevent
another eligible provider from continuing.

Residual scheduling is phase-aware after initial discovery. Relationship
navigation and each non-final targeted round include later configured,
candidate-consuming targeted phases as weighted virtual workload when deriving
their request-global and per-provider soft opportunity. The future workload is
derived only from unresolved Needs that still have a durable plan, planning
input, planner and an eligible provider at that scheduler snapshot. This does
not reserve or debit candidates: `_ResolutionBudget` still records only actual
admission. A phase that returns fewer candidates, returns none, satisfies its
Need or never runs leaves the hard residual immediately available to subsequent
phases, and reclaim may use the final residual after protected opportunities are
complete.

Governed reusable evidence retains its original provenance and is not modeled
as a synthetic provider. Processing more Needs increases only the bounded number
of opportunities required to visit them; it never multiplies the hard request
or provider candidate ceilings. Exhaustion remains an unresolved Need with
explicit diagnostics; it never becomes satisfaction.

## Governed query planning

Initial query planning and deterministic follow-up do not call an LLM,
embeddings, or an external service. The deterministic strategy classifies and
ranks direct references, exact identifiers, paths, architecture/domain
concepts, semantic phrases, ordinary terms, and scope hints before applying
`max_query_terms`. Repository identity terms remain hints instead of becoming
ubiquitous lexical terms.

[ADR 0028](adr/0028-governed-internal-inference-existing-execution-runtime.md)
governs optional LLM-assisted and hybrid follow-up. Both submit a distinct
`InferenceRequest` through the existing governed Execution runtime with an
explicit binding, executor, model, permission projection, timeout, single
attempt and output-byte limit. Schema, caller policy and provenance validation
must pass and the inference audit must be durable before the proposal can be
mapped to a `ContextQueryPlan`. The hybrid strategy is a deterministic base plus
an optional accepted proposal and deterministic merge; it is not an agent loop.
Model-created aliases remain semantic and ungrounded. Only identifiers selected
from independently observed repository evidence retain
`observed_repository`/grounded provenance.

The retrieval boundary receives first-class `QuerySignal` values with `value`,
`type`, `classification`, `priority`, normalized `weight`, `origin`, `source`,
`section`, `derived_from`, `protected`, `required`, and semantic `signals`.
Legacy `exact_terms`, `semantic_terms`, and `hints` remain available for
provider compatibility, but providers no longer need to reconstruct intent
from those arrays. New reports always emit `query.signals` and
`query_plan.protection`. Both remain optional in the V2 JSON Schema so artifacts
created before structured query signals continue to validate; this additive
change does not introduce a schema V3.

Demand inputs retain their origin (`goal`, `intent`, `target`, constraint, state
symbol, or relevant file). Goal text is segmented by paragraph, sentence, and
clause. Semantic phrases preserve internal connectors such as `de` and `of`,
never cross punctuation or coordinating conjunctions, and are ranked using
their section, proximity to an explicit identifier, and repository vocabulary.
Functional/domain behavior precedes architecture constraints; completion
instructions receive a strong penalty.

`query_plan.considered` records every value, classification, destination,
priority/weight, source, selected/discarded decision, protection state, budget
decision, and reason. Consequently a late exact identifier can displace earlier
instruction language, and the behavior can be diagnosed from the run artifact
without reading planner code.

Identifier protection is a bounded slot policy, not a score boost. Structural,
high-certainty values are allocated first: direct references remain outside the
lexical budget, while exact identifiers and explicit paths receive at most
eight protected structural slots by default. Remaining slots may protect at
most six useful derived concepts globally and two per protected identifier.
The planner fills all other slots by priority and considers translations last.
This guarantees survival for common forms such as `load_invoice_archive` →
`invoice` + `archive` without allowing derived concepts to evict an explicit
path or marking every possible fragment as required. The policy is configurable:

```yaml
query_planning:
  identifier_budget:
    max_structural_signals: 8
    max_exact_identifiers: 4
    max_derived_concepts: 6
    max_concepts_per_identifier: 2
```

High-confidence repository-scope nouns `repository`, `repositório`, and
`codebase` are typed as `scope_hint` and stay outside the lexical budget.
Ambiguous `project`/`projeto` are demoted only when adjacent structure establishes
repository scope, such as `repository/project`; otherwise they remain semantic
concepts (for example, `project history`). Concrete repository identities
continue to be `repository_identity` hints.

Semantic query translation is an optional planning-stage expansion. It is
disabled by default and never changes `exact_terms`, references, paths,
repository/product hints, or identifier-derived concepts. Original semantic
terms remain in the query; translated terms have lower priority than direct
references, identifiers, domain/architecture concepts, and repository aliases,
and consume the same bounded `max_query_terms` budget. Translation may use only
unprotected semantic slots and cannot replace exact identifiers or protected
identifier-derived concepts.

Enable the local Argos provider in `.agentsorch/config.yaml` only after
installing the optional package and a PT→EN Argos language package separately:

```yaml
query_planning:
  translation:
    enabled: true
    provider: argos
    source_language: pt
    target_languages: [en]
    max_workers: 2
    cache:
      enabled: true
      max_entries: 512
    warm_up: false
```

`max_workers` is bounded from 1 to 4 and defaults to 1. With more than one
worker, the first cache miss loads/warms the local session before the remaining
misses run concurrently, preserving input order. The in-memory LRU translation
cache is scoped to the resolver process, bounded by `max_entries`, keyed by
language pair and normalized term, and never stores failures. The Argos session
is also reused per language pair. No cache is persisted to disk.

Install the optional Python dependency with `pip install 'agentsorch[translation]'`.
AgentsOrch never downloads or installs language packages during resolution.
Missing dependencies, missing installed language pairs, and translation errors
are fail-open: providers receive the original query and resolution continues.
`telemetry.query_translation` records the configured languages/provider,
considered terms, selected or deduplicated expansions, and typed failure reason.
Runtime telemetry also includes requested/unique terms, cache hits and misses,
session reuse, configured workers, whether parallel execution or warm-up
occurred, and translation duration.
`query_plan.considered[*].source` distinguishes original input (`user`),
repository aliases, identifier-derived terms, and `translation_expansion`.

New deterministic and inference-assisted plans use persisted query-plan schema
v2. Every signal belongs to an explicit `QuerySignalGroup`: `all` means the
signals in that group are conjunctive, `any` means any member can support the
group, and plan-level groups are alternative investigation branches. Protected
concepts derived from the same structural identifier form one coherent `all`
branch. Repository-observed pivots remain independent retrieval/grounding
branches. Protection is a planning/retention property, not an authority grant:
planner-inferred aliases, including protected identifier-derived concepts, may
guide retrieval and ranking but cannot be combined with a grounded P6
observation to fabricate Need alignment. Once observed-repository branches are
present, grouped satisfaction remains fail-closed unless lifecycle-owned
requested identifiers, explicit references, governed evidence, or compatible
typed relationships provide the required authority through their normal
contracts. Group provenance retains source refs, derivation and pass index.
Version 1 flat plans remain readable with their historical semantics; readers
never invent grouping while upcasting them.

## Neutral structural evidence contract

`EvidenceCandidate` keeps four responsibilities separate:

- `observations`: typed facts proven by the canonical source, including
  identifier, path, technical-role, route, reference and dependency categories;
- `relationships`: typed edges between sources/entities, without automatic
  satisfaction or authority;
- `query_matches`: provider-neutral evidence explaining which `QuerySignal`
  matched through which normalized channels and with what valid contribution;
- `metadata`: bounded backend-native diagnostics used only for audit/debug.

An `EvidenceObservation` preserves category/subtype, value, canonical
`source_ref`, optional slice, revision/checksum, line range, provenance and
bounded attributes. Identifier subtypes distinguish symbol, lexical/content and
filename evidence; path/import/dependency/relationship facts are not silently
promoted to exact identifiers. `QueryMatchEvidence` explains retrieval but does
not grant grounding, authority, trust, capability or satisfaction. Providers may
retain safe native scoring diagnostics, but Resolver policy consumes only the
neutral contracts.

Solr Projection v3 is a derived transport of canonical Repository Knowledge.
Its content identifiers, symbols/kinds, filename/path segments, technical role,
routes, imports, dependencies and relation targets are normalized into the
contracts above; relation tokens remain typed relationships and matched channels
become `QueryMatchEvidence`. Documentation stays semantic support, while BM25
and raw backend scores stay diagnostics/provider relevance.

## Repository Knowledge Manifest

An optional `.agentsorch/repository-knowledge.yaml` (or JSON) declares
repository-owned sources, derived/generated artifacts, vocabulary, aliases,
topology, classification mappings, freshness inputs, refresh contracts, and
validators. Configuration precedence is builtin defaults, global manifest,
then repository manifest. Generic providers still work when no manifest exists.

The builtin `repository-knowledge` provider consumes structured JSON and JSONL
artifacts such as code inventories and dependency maps. JSONL is decoded as one
JSON entity per non-empty line, preserving file order. It emits bounded
`EvidenceCandidate` entries plus relationships and preserves the original
repository classification in metadata. `derived_from` provenance names the
source IDs; it never grants authority by filename.

Freshness outcomes are `fresh`, `stale`, `unknown`, `missing`, or `invalid`.
Deterministic revision/checksum signals take precedence; mtime is not treated as
authority. When a configured source checksum cannot be observed because its
sources are unavailable, freshness is `unknown` with
`source_checksum_unavailable`; it is never inferred as `fresh`. Validator
outcomes distinguish `valid`, `invalid`, `missing`,
`skipped`, and `unavailable`. Generator and command-validator contracts are
auditable, but retrieval never executes them. `plan_refresh(...)` only produces
a dry-run proposal whose `execution_allowed` is false.

The provider preserves every validator outcome in `artifacts_consulted` and
also exposes a conservative aggregate as
`EvidenceCandidate.metadata.artifact_validation`: no validators means
`unknown`; all outcomes must be `valid` to produce `valid`; any `invalid`
produces `invalid`; any required `missing` produces `missing`; and
`unavailable`, `skipped`, or optional missing outcomes keep the aggregate
`unknown`. A `json` validator checks only JSON syntax. The current repository
contract does not define a safe executable schema-resolution mechanism, so a
`schema` validator for an existing artifact returns `unavailable` with
`schema_validation_not_implemented`; it never reports `valid_json` as schema
validation.

Artifact validation also governs provider eligibility and initial trust.
Aggregates `invalid` and required `missing` block `EvidenceCandidate` emission;
the artifact, aggregate and complete outcomes remain in `artifacts_consulted`
with `evidence_eligibility: blocked` and an explicit exclusion reason.
Validation `unknown` remains backward-compatible and usable when freshness
allows, but emits only `reviewed` evidence. The repository-knowledge provider
emits `trusted` evidence only for the conjunction `freshness == fresh` and
`artifact_validation == valid`; every other usable combination is `reviewed`.
Being structured, generated or derived never raises trust. Because schema
validation remains deliberately unavailable, an artifact configured with a
schema validator can still be used conservatively as `reviewed`, but not as
`trusted`.

## Evidence requirements and coverage

Profiles declare information needs rather than provider quotas:

```yaml
context_profiles:
  developer:
    evidence_requirements:
      implementation:
        knowledge_type: code
        capabilities: [implementation]
        required: true
        minimum_relevant: 1
        min_alignment_score: 0.45
        target: 2
        priority: 100
      tests:
        knowledge_type: tests
        required: true
        minimum_relevant: 1
        target: 1
        priority: 90
```

Minimums never bypass relevance eligibility. The coverage artifact records
requested/found/selected/missing counts, providers attempted, artifacts
consulted, targeted retrieval, and a typed reason such as
`provider_not_capable`, `provider_unavailable`, `artifact_stale`,
`artifact_missing`, `no_evidence_found`, `below_minimum_relevant`, or
`discarded_globally`.

Requirement satisfaction is conjunctive: the candidate must be eligible, have
the exact effective `knowledge_type`, meet the requirement alignment threshold,
and prove one of the requested candidate capabilities when capabilities are
declared. `knowledge_type: code` therefore never proves `implementation` by
itself. Every requirement records selected `satisfied_by` decisions and
aggregate `rejected_by_reason` counts.

For the native Need-driven path, every candidate × requirement decision also
records Need-specific relevance, grounding, authority eligibility, trust
eligibility, evidence/knowledge compatibility, capability compatibility and the
final satisfaction decision. A provider alignment score is applicable only to
the Need whose query produced the candidate, but retrieval membership is never
grounding by itself. Reusable evidence must demonstrate bounded query support.
An ungrounded requested identifier remains ungrounded unless candidate evidence
actually observes it; its absence does not veto independent grounding from an
observed governed repository signal. Compatible relationships reached through governed expansion may provide
grounding only for the Need causally associated with that expansion, and never
confer authority, trust or capability by themselves. A direct canonical
`tests` relationship on a test candidate is also insufficient by itself: it
may contribute alignment and grounding only when its repository-local target is
deterministically resolved and corroborated by another canonical `code`
candidate from the same provider/revision snapshot. This cross-source check
preserves self-grounding protection without making relationship traversal
mandatory. Generic aligned or authoritative evidence for one Need cannot close
another Need.

Three scores have deliberately separate contracts. `EvidenceCandidate.score`
is the provider-native retrieval score used by ranking.
`EvidenceCandidate.query_alignment_score` is the provider-normalized `0..1`
alignment between evidence and query. `RequirementSatisfaction.alignment_score`
is the effective alignment for one requirement, derived from normalized query
alignment or compatible structural evidence. The Resolver never converts a
provider-native score into query alignment. Explicit references may provide
structural alignment; only semantically compatible relationships do so
(`implements` for an implementation requirement, for example). `related_to`,
`depends_on`, `blocked_by`, and generic references do not bypass the threshold.

Provider capabilities only route retrieval. Candidate capabilities prove an
evidence role and carry per-capability provenance: `provider_declared`,
`provider_classification`, `legacy_metadata`, or an explicitly audited
`inferred_compatibility`. Requirement capabilities declare which proven role is
needed. Provider capabilities are never copied automatically to candidates.

Satisfied decisions may also persist `supporting_evidence_refs`: deterministic,
deduplicated `EvidenceCandidate.id` values whose presence is required to
reconstruct that candidate x requirement proof. The current producers are
strong same-source snapshot capability corroboration and a concrete canonical
direct-relationship target. These refs are not source paths, grounding,
authority or satisfaction, and they are never derived from human-readable
`reasons`. Global selection closes over them within the existing hard limits;
when that closure cannot fit, the dependent decision does not contribute to
persisted coverage.

When gaps remain, native P6 follow-up is opt-in and only inspects actual,
Need-causal evidence already admitted by the Resolver. The EvidenceCandidate
contract remains lossless, but not every structural fact is eligible to become
an exact refinement pivot. Source-declared symbols and lexical identifiers are considered before
content identifiers, but subtype alone is never enough to create an exact P6
pivot. The candidate identifier must add information beyond the current query:
query echoes and low-specificity simple names remain observations/search facts
only. High-specificity identifiers may be recognized either from explicit
camel/Pascal/snake/digit-bearing shape or, when canonical projection has
case-folded the source spelling, from a compound identifier that extends a
lifecycle-owned Need anchor with additional identifier content. Candidates are
ranked deterministically by Need-anchor affinity, source affinity, typed subtype,
normalized query alignment, candidate relevance and only then identifier
specificity/length before the bounded observation limit is applied. The
canonical `source_ref` must match the candidate and the identifier must occur
in bounded source content. Source-occurrence proof is case-insensitive but keeps
exact identifier boundaries so case-folded canonical observations can prove
mixed-case source spelling without degrading into substring matching. Plain
lowercase query terms and generic lexical/control-flow vocabulary do not become
independently grounded exact P6 signals. Uncontracted metadata, path/route/import/dependency facts,
documentation prose, Demand/query text, semantic overlap, planner output, model
echoes and generic provider capability never become exact repository
observations. The same lifecycle-owned `QueryPlanningInput` is copied for pass
N+1; its Need semantics, requested identifiers, explicit references and
governed scope remain unchanged. Deterministic follow-up is a successor of the
already durable query plan, not a fresh wider semantic replanning pass: prior
Need-owned signals remain the semantic baseline, existing grounding may be
upgraded, and only bounded observed-repository pivots are admitted as new
structural branches. Under finite successor capacity, protected/required prior
intent is retained before optional broad semantics.

`max_targeted_passes=N` means at most N request-wide refinement rounds. After
initial Need-scoped discovery, but before broader P6 targeted refinement, the
Resolver offers bounded Need-causal relationship navigation when admitted
evidence exposes allowed, resolvable structural targets. That navigation uses
the same cumulative request/provider candidate ledger and relationship
call/node/depth limits; candidate and call opportunity are soft-shared across
still-unresolved Needs. Within one Need, resolvable relationships are first
canonicalized and equivalent targets are collapsed without losing their origin
or causal Need associations. The remaining candidate capacity is then
soft-shared across the deterministically ordered canonical targets inside the
phase-aware relationship opportunity, so chunk fan-out from one target cannot
consume the opportunity of every later target or the protected opportunity of a
later targeted phase. Unused share is immediately available to the remaining
targets and later refinement. Coverage is re-evaluated after each early
structural opportunity, and navigation for that Need stops when the normal
candidate evaluation and satisfaction matrix close its gap. Navigation ordering
may prefer Need-affine canonical targets, but navigation facts do not gain
satisfaction authority from that ordering. In each P6 round
every still-unresolved eligible Need is visited once in deterministic
priority/id order. Observation capacity is soft-shared across the still-waiting
Needs in that round so an earlier Need cannot consume the whole round while
later Needs remain eligible. Candidate capacity is also soft-shared with later
configured targeted rounds, so a non-final round cannot consume their complete
hard residual. Unused share remains available immediately to subsequent Needs
and rounds. Total new planning signals, inference attempts and
candidate/provider budgets remain cumulative for the whole request. No counter
resets between Needs, navigation, or rounds. A follow-up plan must add a useful
bounded signal, pass its strategy validation, be written durably and replay
with the same digest before any targeted provider call. Once that durable plan
updates the Need's active plan, the Resolver first re-evaluates the already
admitted causal `EvidenceCandidate` values with the same native candidate × Need
and `RequirementSatisfaction` machinery. If the new independently grounded plan
makes existing evidence sufficient, follow-up stops with zero targeted provider
calls. Semantic overlap, provider membership or the plan alone still cannot
fabricate grounding, capability, trust or authority. Invalid, rejected,
unpersisted or replay-mismatched plans cause zero targeted calls. Otherwise
targeted retrieval remains bounded and its results are re-evaluated normally,
stopping on satisfaction, pass/budget exhaustion, no new grounded observation,
no useful signal or a typed policy/planning failure. The old same-query targeted
behavior remains isolated behind the disabled-P6 bootstrap compatibility path.

Ownership of `requested_identifiers` remains upstream:
Lifecycle/ContextNeed derivation produces governed identifiers, the Query
Planner consumes them, and neither Resolver nor provider invents them.

Inference fallback is caller-policy-owned through the reason-specific
`inference_fallback_on` allowlist. Stable operational/validation causes include
disabled or unavailable inference, caller-owned inference-attempt budget
exhaustion, incompatible adapters, timeout, cancellation, execution failure and
each ordered validation family. Attempt-budget exhaustion is reported as
`inference_attempt_budget_exhausted`, never as runtime/model/binding
unavailability; it cannot start another inference and reaches deterministic
fallback only when that exact cause is allowed. Selection,
permission, invocation, workspace/environment isolation and other security or
configuration invariant failures stay fail-closed and retain their original
error. Timeout/cancellation classification reads the normalized
`InferenceResult` status before validation stages. Accepted inference proposals
also obey one aggregate `max_new_signals` bound across observed terms and
semantic aliases; post-acceptance truncation is not the acceptance policy.

## Resolution modes

`reference` resolves structured identifiers such as `#1387`,
`owner/repo#1387`, full GitHub Issue URLs, `JIRA-8291`, `ADR-042`, and
`CONFLUENCE:123456`. Only a configured provider declaring the `reference`
capability may receive a compatible reference.

`repository_source` resolves an exact canonical path inside one governed
repository snapshot. The Resolver creates `RepositorySourceReference` only by
normalizing an explicit relative relationship target (`./` or `../`) against
the origin candidate's canonical repository source. The reference preserves
repository, revision, raw target and origin source. It is never synthesized by
`detect_references()` and never becomes a query identifier.

`discovery` receives a weighted query with first-class `signals` plus separate
legacy `exact_terms`, `semantic_terms`, `references`, and `hints`. Identifiers such as
`load_invoice_archive` remain intact; generic verbs and stopwords are not
allowed to dominate retrieval.

Providers declare the modes they implement in their `capabilities`.
Definitions without an explicit mode remain discovery-only for V1
compatibility. `repository_source` is additive and must be declared explicitly;
providers without it are not invoked for repository path navigation.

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
      max_rate_limit_retries: 2
      max_rate_limit_wait_seconds: 120
      secondary_rate_limit_wait_seconds: 60
      rate_limit_jitter_seconds: 1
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

Rate-limited REST calls are serialized per API URL and credential within the
current process. Retries honor `Retry-After`, then `X-RateLimit-Reset`, and use
an exponential secondary-limit delay otherwise. Jitter reduces synchronized
retry bursts. The total wait is bounded by `max_rate_limit_wait_seconds`; a
longer server cooldown returns `rate_limited` immediately with safe
`retry_at`, `retry_after_seconds`, retry count, and accumulated wait metadata.
The default secondary-limit delay is never reduced below GitHub's recommended
60 seconds. MCP is not used as an implicit quota bypass.

## Local semantic provider

`local-semantic-code` is the **Portable / Local Search Backend**: the baseline
and zero-infrastructure fallback for offline use. It is deliberately frozen as
a small lexical implementation. Future strategic retrieval work belongs behind
the implemented `KnowledgeSearchBackend` contract (for example Solr), not in an
expanding local search engine. The declarative provider now selects
`adapter: knowledge-search` with `settings.backend: local-semantic`; the legacy
adapter ID remains compatible. Accepted LocalSemantic evolution is limited to bug fixes, safe reads,
revision/checksum handling, filters, telemetry, `QuerySignal` compatibility,
and regressions needed to protect the baseline. BM25, sophisticated stemming,
fuzzy search, ANN/vector indexes, complex inverted indexes, Learning-to-Rank,
and product/benchmark-specific heuristics are explicitly out of scope.

`local-semantic-code` remains offline and lexical. Its reusable safe scanner
accepts only regular files that resolve inside the workspace, rejects symlinks,
uses `O_NOFOLLOW` where available, and applies a portable path/stat validation
fallback. Existing include/exclude filters are retained. `max_file_bytes`,
`max_total_bytes`, and `max_files_scanned` bound reads; `safe_scan` metadata
records coverage, skipped-file reasons, bytes read, and truncation. A failed
file read is isolated from the rest of the scan. Redaction, revision, and
checksums are applied as before to returned evidence.

The scanner limits define the safe eligible corpus. Retrieval evaluates every
source actually read by the scanner before applying `max_matches` (also bounded
by the request's provider candidate limit). `max_matches` is therefore an
output Top-K limit, not a search stopping condition. Candidates use a stable
ordering of local relevance, canonical source, line range, and candidate ID, so
filesystem enumeration order cannot decide which files compete.

The builtin retrieval candidate budget is 80 and is supplied through
`SearchScope.max_results`. It bounds candidates returned to the Resolver; it is
not the Resolver's selected-evidence budget and is not the Projector's final
ContextView item/token budget. Explicit configuration can override the
candidate budget without changing LocalSemantic scoring or ordering.

The provider consumes `QuerySignal` values directly, with the legacy arrays as
a fallback for existing callers. Exact terms, semantic terms, and hints remain
separate through matching, scoring, candidate metadata, and audit output.
`query_signals_used` records the received contract and each candidate records
its `matched_query_signals`, including weights, origin, derivation, and
protection. Hints are never part of the lexical OR; a complete hint that
matches a path may contribute only a `0.01` tie-break. References remain the
responsibility of compatible reference providers.

Local relevance uses the strongest signal in a region plus small, bounded
coverage bonuses:

- exact symbol: `0.90`;
- exact identifier in content: `0.72`;
- exact filename/path: `0.60`;
- semantic filename/path: `0.50`;
- semantic phrase: `0.45`;
- isolated semantic word: `0.18`.

Additional unique semantic concepts contribute up to `0.18`, additional exact
coverage up to `0.08`, and a filename signal contributes `0.04`. Repeated
occurrences of one generic word do not accumulate relevance. Explainable
`selection_reasons` identify exact identifiers, symbols, filenames, semantic
phrases, semantic words, and any path-only hint tie-break. These values are
provider relevance only; authority, trust, source policy, relationships, and
global ordering remain in the Resolver.

Before Top-K selection, overlapping windows from the same source are merged.
Directly adjacent windows are merged by default through
`settings.merge_adjacent_lines` (set it to `0` for overlap-only behavior).
Identical redacted regions in one source are deduplicated deterministically.
The retained candidate preserves the combined terms/reasons/symbols and records
all contributing `line_ranges` in metadata; distinct distant content remains a
separate candidate.

Provider metadata distinguishes scanner coverage from retrieval coverage with
`files_eligible`, `files_evaluated`, `files_with_matches`, `raw_matches`,
`consolidated_candidates`, `candidates_eligible_by_knowledge_type`,
`candidates_returned`, `overlap_merges`, `duplicate_drops`,
`scanner_truncated`, and `output_truncated`. It also records
`exact_terms_used`, `semantic_terms_used`, `hints_considered`, and
`query_signals_used` without persisting additional source content.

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

For an allowed repository-relative target, the Resolver normalizes separators
and redundant segments against the origin source directory, rejects empty or
absolute targets and paths that escape the repository root, and keeps the
origin repository/revision scope. It then routes the exact
`RepositorySourceReference` only to an authorized provider declaring
`repository_source`. Knowledge Search carries this as a neutral exact-path
scope: LocalSemantic uses its bounded safe scan and Solr translates it to a
backend path filter, then both return only exact path/revision matches. Provider
results are revalidated by the Resolver before admission.
Case-insensitive path recovery is accepted only when it identifies one
canonical repository path; colliding case variants fail closed as
`ambiguous_repository_source`.

Navigation remains causally associated with the originating Need and shares
the cumulative request/provider candidate, call, depth and node ledgers.
`depends_on`, `imports`, `calls`, `references`, `related_to` and other
navigation edges grant no grounding, authority, trust, capability or
satisfaction. Existing compatible `implements`, `tests` and `tested_by`
semantics continue through their normal requirement-compatibility checks.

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

When the Projector compacts equivalent source and derived representations,
authority and canonical source status continue to precede freshness/validation,
source-versus-derived semantics, and structured/compact convenience. Validation
can break a tie only after authority, canonicality, trust and freshness are
equal; it cannot promote a lower-authority derived artifact over its source.

## Audit and replay

Every step persists `context-resolution/<step>.json` with schema version 2. It
records the request, structured query, references, provider executions and
skips, normalized candidates, separate evaluations, unresolved references,
discards, relationship decisions, coverage and targeted passes, latency,
counts, and estimated context tokens by source type. Additive P1 fields preserve
the V2 compatibility version.

Native P5 reports add `need_resolution` with Needs considered, reusable evidence,
pre-retrieval satisfaction, Needs sent to retrieval, the complete candidate ×
Need matrix, global budget consumption/exhaustion, unresolved required versus
optional Needs, provider skip/block reasons and whether the unchanged targeted
compatibility path was used. This report makes no lifecycle decision.

`report.selected` and the persisted selected-evidence receipt describe bounded
global composition, not which candidates satisfied a particular Need. A
selected candidate may remain diagnostically or structurally useful even when
every applicable row in `candidate_need_evaluations` is rejected. Need coverage
is derived only from satisfying rows and is recorded separately through each
coverage requirement's `satisfied_by`, `found`, `missing` and rejection counts.
The verified lifecycle adapter validates each `supporting_evidence_refs` entry
against the selected-evidence receipt and converts valid edges into a neutral
Projection retention contract. It does not overload reusable grounding
associations. Post-projection satisfaction is still recomputed from retained
raw candidates and remains the final coverage truth.
Consequently, retrieval success, offline ground-truth recovery and global
selection never imply resolution satisfaction. When a required Need remains
unresolved, the configured lifecycle blocks before projection; post-projection
satisfaction, ContextView and ExecutionContextEnvelope do not exist for that
attempt.

Need-aware reports also record the hard request and per-provider candidate
limits/used/remaining values, every allocator opportunity and derivation basis,
actual returned/admitted and unused/released capacity, required/optional initial
order, completed initial opportunities, unresolved follow-up entries and
redistribution decisions. Phase-aware opportunities additionally record future
candidate-consuming phases, their eligible Need workload, protected request and
provider residual, and the effective allowance. Exhaustion distinguishes
`request_candidate_budget_exhausted`,
`provider_candidate_budget_exhausted`,
`allocation_opportunity_exhausted` and
`targeted_pass_budget_exhausted`; compatibility booleans remain additive reader
support rather than collapsing these reasons.

Native P6 reports add the configured strategy, cumulative pass/observation/
planning/inference budgets and one record per follow-up decision. A provider
record identifies the pass, Need, prior durable plan, observed evidence refs,
accepted durable follow-up plan, strategy/fallback, provider, gap before/after,
whether existing evidence was re-evaluated, satisfaction before/after that
reevaluation, whether provider retrieval remained necessary, targeted call
count, budget consumption and normalized stop reason. Durable fallback plans retain
the allowed reason policy and the actual `fallback_cause`; both the Python
contract and JSON Schema require that cause to be a member of the policy.
Legacy boolean-only mappings remain readable with an empty reason policy.
Replay reads the committed P4 inference, query-plan and resolution records; it
does not rerun planning, selection, allocation, reevaluation, model, adapter,
fallback or provider work.

Projection v3 from issue #77 remains provider/backend infrastructure. It may
retrieve and normalize candidates, but it does not derive Needs, determine
grounding, grant authority or decide satisfaction. The frozen red Benchmark 006
result from #77 motivated generic regressions for query grounding and false
coverage; the benchmark remains a separately controlled measurement and is not
architecture authority, a production rule source or a completion gate for
Context Resolution V2.

Precision, recall, and Context Escape Rate require benchmark ground truth and
are therefore calculated with `evaluate_context_quality(...)`; the runtime does
not fabricate them during ordinary execution.

Offline pre-executor fixtures can measure retrieval precision and recall, but
do not measure Context Escape Rate. CER requires a real executor plus ground
truth for relevant sources the executor used outside the projected
`ContextView`; an empty executor observation is not a zero-rate quality gate.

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
