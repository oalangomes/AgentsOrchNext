# ADR 0033: Intent-conditioned retrieval semantics and backend translation

## Status

Proposed.

Tracking epic: #183.

Architecture issue: #186.

Representation-readiness audit: #187.

## Context

The retrieval work through #123 established a stronger acquisition baseline:

```text
ContextNeed
    ↓
LEXICAL + DENSE
    ↓
RRF (k=60)
    ↓
high-recall bounded candidate pool
    ↓
Resolver
    ↓
ContextView
```

The heterogeneous study behind #123 made 14 of 15 expected ground-truth items
available to the downstream pipeline with generic hybrid acquisition, compared
with 2 of 15 for lexical-only acquisition. Post-acquisition BGE reranking had
mixed ordering effects and remains experimental rather than mandatory.

The next retrieval question is therefore not simply which engine or model to
use. It is whether the acquisition layer can use the **kind of context being
requested** to improve early useful-context concentration while preserving the
high-recall pool, provenance, grounding, governance and backend neutrality.

Examples are materially different information needs:

- API: contracts, routes, schemas, DTOs, interfaces and integration boundaries;
- architecture: current design decisions, module boundaries and integrations;
- implementation: concrete code and its smallest useful technical neighborhood;
- QA: requested test surfaces plus code/contracts/behavior being validated;
- functional: requirements, acceptance criteria and domain behavior;
- DevOps: build, delivery, deployment and operational evidence;
- security: defensive security-relevant code/configuration/dependency surfaces.

A fixed generic query representation leaves some of this known intent unused.
The opposite extreme — one retriever per intent, backend-specific profile types,
or global per-engine tuning — would duplicate semantics and weaken the neutral
retrieval architecture.

## Decision

AgentsOrch will introduce a **backend-neutral, deterministic,
intent-conditioned retrieval layer** at the QueryPlanning/acquisition boundary.

The canonical concepts are:

```text
RetrievalIntent
ContextDimension
ResolvedRetrievalProfile
```

The phrase **faceted retrieval** may describe the approach, but `Facet` is not
the canonical type name because search engines already use faceting for native
aggregation/grouping concepts.

Definitions:

```text
RetrievalIntent
    what kind of knowledge the request primarily wants

ContextDimension
    typed qualifiers that refine the request

ResolvedRetrievalProfile
    deterministic acquisition policy compiled from intent + dimensions
```

Target shape:

```text
ContextNeed v3
    ↓
deterministic intent resolution
    ↓
primary intent
+ supporting intents
+ typed ContextDimensions
    ↓
ResolvedRetrievalProfile
    ↓
QueryPlanningInput
    ↓
ContextQueryPlan
    ↓
backend-neutral acquisition preferences
    ↓
┌────────────┬────────────┬────────────┐
│    Solr    │ OpenSearch │   Qdrant   │
│ translator │ translator │ translator │
└─────┬──────┴──────┬─────┴──────┬─────┘
      ↓             ↓            ↓
        lexical + dense channels
                 ↓
             RRF k=60
                 ↓
      high-recall bounded pool
                 ↓
              Resolver
                 ↓
            ContextView
```

The following separation is normative:

```text
intent/profile semantics
    != RetrievalConfig capability mechanics
    != backend-native faceting
    != backend query DSL
    != governed access scope
    != authority/currentness/trust
    != final ContextView selection
    != RequirementSatisfaction
```

and:

```text
acquisition != fusion != reranking != selection != satisfaction
```

## Opt-in and compatibility

Intent conditioning is **opt-in and disabled by default** until evidence supports
promotion.

The exact configuration key is an implementation detail, but the behavior is
not:

```text
intent conditioning disabled
→ no profile-derived query hints
→ no profile-derived metadata preference
→ existing generic retrieval behavior
```

Merely installing a profile catalog or adding an intent mapping must not alter
existing requests. Enabling the feature is an explicit compatibility decision.

No result from #183 automatically changes the global default.

## Intent composition

A request is not restricted to one mutually exclusive intent.

V1 supports:

```text
primary_intent
supporting_intents[]
context_dimensions{}
```

Example:

```yaml
primary_intent: qa
supporting_intents:
  - implementation
  - functional
context_dimensions:
  qa_kind: unit
  context_granularity: module
  depth: focused
```

This is a QA-centered need that should make unit-test evidence highly visible
while preserving implementation and functional evidence needed to understand
what is being tested.

Initial intent catalog:

```text
api
architecture
implementation
qa
functional
devops
security
```

These are semantic knowledge families, not agents, `RoleProfile` values,
lifecycle stages, search backends or dedicated pipelines.

Initial typed dimensions include:

```text
qa_kind:
  unit | integration | contract | e2e | regression | acceptance

security_concern:
  authn | authz | dependency | input_validation | crypto | supply_chain

ops_kind:
  build | ci | delivery | deployment | infrastructure | observability | rollback

context_granularity:
  symbol | file | module | repository | multi_repository | system

depth:
  overview | focused | neighborhood | exhaustive_bounded

evidence_kind:
  source_code | test | api_contract | architecture_doc | requirement |
  config | pipeline | iac | schema | runbook
```

`context_granularity` deliberately does **not** use the name `scope`.
`ContextNeedScope` already owns governed repository/path access coordinates.
Retrieval granularity may refine how evidence is preferred **inside** allowed
scope; it can never grant access to another path/repository or widen policy.

Likewise, `depth` cannot increase hard candidate/request/provider budgets in V1.
It may only select among bounded semantic hints/preferences when the treatment
contract allows it.

The catalog/schema must bound supporting-intent count, dimension cardinality,
preference count and generated query-hint count. Unbounded profile composition
or query expansion is invalid.

Framework/vendor names such as Spring, Swagger, Kubernetes, Solr or OpenSearch
do not become canonical intent/dimension identifiers. They may be observed
facts or bounded query hints where justified.

## Catalog ownership

`RetrievalProfileCatalog` belongs to the QueryPlanning/retrieval-policy layer.

Ownership is split as follows:

```text
core/product
    catalog schema + deterministic compiler + validation

configured QueryPlanning/retrieval policy
    selected catalog/version + exact intent mappings

ContextNeed
    governed knowledge-need semantics and governed scope

repository indexing policy
    corpus classification facts

backend adapter
    native query translation
```

The catalog is not owned by `RoleProfile`, a lifecycle Stage, `RetrievalConfig`,
a repository index or one backend.

Organization/product configuration may select a catalog/version through the
normal configuration boundary but cannot inject backend-native query syntax into
canonical profile semantics.

Repository-local indexing policy may expose extra typed corpus facts. It does
not redefine the meaning of `qa`, `api`, `architecture`, or another intent.

## Intent resolution

V1 intent selection is deterministic and provenance-bearing.

Precedence:

```text
1. explicit governed intent/profile selection supplied to QueryPlanning
2. exact configured mapping from ContextNeed.kind / typed governed semantics
3. generic compatibility behavior
```

The result records `resolution_source`, source references, catalog/mapping
version and fingerprint.

V1 does not:

- call an LLM to classify intent;
- infer intent from Ground Truth;
- silently classify arbitrary free-form `question`/`objective` text through
  keyword/NLP heuristics;
- choose semantic intent based on backend availability.

An explicitly requested unsupported specialized intent fails explicitly. An
ordinary unmapped Need may use the generic compatibility path.

If explicit selection conflicts with an exact configured mapping, the system
must use one documented deterministic composition/precedence rule or fail
validation. Backend capability never resolves the semantic conflict.

## Profile semantics and deterministic composition

V1 profiles compile semantic tiers:

```text
PRIMARY
SUPPORTING
NEUTRAL
```

Arbitrary numeric ranking weights are not canonical profile semantics.

Composition rules:

1. primary-intent preferences dominate supporting-intent preferences;
2. duplicate criteria collapse to the strongest semantic tier;
3. typed dimensions refine intent preferences;
4. dimensions never widen `ContextNeedScope` or another governed boundary;
5. conflicting catalog entries follow an explicit deterministic precedence rule
   or fail validation;
6. V1 has no generic negative/exclusion tier;
7. V1 has no profile-driven hard exclusion;
8. no profile fabricates evidence, authority, trust or satisfaction.

A profile fingerprint covers at least catalog version, resolved intent set,
ContextDimensions and compiled neutral preferences.

## RetrievalConfig remains mechanical

Intent semantics are not added to `RetrievalConfig`.

`RetrievalConfig` continues to express mechanics/capability intent such as:

```text
lexical
dense
hybrid
embedding identity
fusion
reranking
ltr
```

This keeps separate:

```text
What retrieval mechanics are enabled?
    !=
What kind of context is being requested?
```

## ContextNeed remains stable in V1

`ContextNeed v3` remains unchanged for the first slice.

Profiles are resolved at the QueryPlanning/acquisition boundary from existing
governed Need semantics plus explicit deterministic retrieval-policy
configuration.

The implementation must not create `ContextNeed v4` merely to run this study.
If later evidence shows retrieval intent is itself lifecycle-owned canonical
meaning, that requires a separate schema and architecture decision.

## Reuse existing QuerySignal semantics

Profile-derived semantic query hints must reuse the existing `ContextQuery` /
`QuerySignal` epistemic model rather than create a second untyped query-signal
pipeline.

Where compatible with the existing contract, a catalog-derived semantic hint is
represented as a semantic planner-derived signal with explicit provenance. It is
**ungrounded** unless an existing governed/observed source actually grounds it.
A profile hint never becomes an exact identifier or lexical fact merely because
it helped dense/semantic retrieval.

Conceptually:

```text
profile/catalog semantic hint
    ↓
existing semantic QuerySignal
    ↓
provenance identifies profile/catalog derivation
    ↓
no fabricated lexical grounding
```

Soft structural/metadata preference is a separate accepted acquisition-policy
sidecar/plan concern; it must not be smuggled into fake exact query terms.

The exact schema shape is implementation-owned, but the epistemic reuse and
provenance rules are mandatory.

## QueryPlanning durability and replay

Accepted profile semantics become durable before backend consumption.

Expected direction:

```text
QueryPlanningInput v2
    + resolved intent/profile input

ContextQueryPlan v3
    + accepted profile identity/version/fingerprint
    + applied neutral acquisition semantics/provenance
```

Exact version numbers may differ if a smaller compatible evolution proves the
same guarantees. Required invariants are:

- old `QueryPlanningInput v1` remains readable as generic/no-profile semantics;
- old `ContextQueryPlan v1/v2` remains readable losslessly;
- accepted profile identity and semantics are persisted before provider use;
- relevant input/plan digests include accepted profile semantics;
- the hints/preferences actually accepted for execution are durably identifiable;
- historical replay does not recompute profile behavior from a mutable future
  catalog;
- profile selection provenance is auditable;
- Ground Truth never participates in resolution;
- replay remains provider/executor side-effect free.

A future catalog update may create a new fingerprint for a new run but must not
reinterpret a historical accepted plan.

## Representation-readiness gate and Projection v3

Projection v3 remains the initial projection.

It already exposes neutral signals including:

```text
knowledge_type
source_type
technical_role
symbol_types
structural_tokens
route metadata
dependency metadata
documentation text
path metadata
```

The #183 semantic vocabulary is richer than current zero-config indexing.
Concepts such as `api_contract`, `architecture_doc`, `pipeline`, `iac`,
`requirement`, `schema` or `runbook` are not automatically typed indexed facts.

Before a semantic criterion becomes a structural/metadata preference, #187 must
map it to actual canonical/indexed evidence and classify it as:

```text
EXACT_TYPED
DERIVABLE_STRUCTURAL
QUERY_HINT_ONLY
REPOSITORY_POLICY_DEPENDENT
UNAVAILABLE
```

Rules:

- `EXACT_TYPED` and justified `DERIVABLE_STRUCTURAL` facts may participate in
  soft structural/metadata preference;
- `QUERY_HINT_ONLY` concepts remain bounded query-side hints;
- `REPOSITORY_POLICY_DEPENDENT` capability stays explicitly labeled and is not
  reported as zero-config generalization;
- `UNAVAILABLE` semantics are not invented by adapters.

A representation gap is split from retrieval ranking behavior. Projection v4 is
not introduced unless a separate issue proves a canonical fact exists but cannot
be represented by Projection v3, or first establishes a canonical evidence
source for a fact that does not yet exist.

## V1 treatment boundary

V1 permits only:

1. bounded deterministic semantic query hints/expansion;
2. soft structural/metadata preference over proven projected evidence.

V1 does not change:

- hard request/provider/candidate budgets;
- per-channel candidate allocation;
- RRF strategy or `k=60`;
- lexical:dense weighting;
- embedding model/provider/version;
- stored document embedding serialization;
- BM25 `k1`/`b` or other global lexical tuning;
- ANN/HNSW parameters;
- BGE/post-acquisition reranking;
- LTR;
- Resolver authority/currentness/satisfaction;
- global retrieval defaults.

Profile-driven hard filtering is out of V1. Existing governed repository/path/
security constraints remain separate and authoritative.

The first hypothesis is intentionally narrow:

> Does knowing the kind of context being requested improve early useful-context
> concentration while preserving the high-recall hybrid baseline?

## Dense query behavior

Intent conditioning may add bounded, catalog-defined request-side semantic hints
to the dense query representation.

For example, a QA/unit need may add bounded semantic concepts such as `unit test`
or `test behavior`. This does not create a new embedding model or stored vector
corpus.

V1 dense conditioning must not:

- change embedding model/provider/version;
- change stored vectors or their serializer;
- invent benchmark-specific aliases;
- allow backend-generated unbounded free-form expansion.

The accepted dense query representation and a safe fingerprint are auditable.

## Backend translation boundary

Core owns semantic preference; adapters own transport/native query syntax.

```text
ResolvedRetrievalProfile
        ↓
neutral preference contract
        ↓
backend profile translator
        ↓
Solr | OpenSearch | Qdrant | future backend
```

The neutral translation capability model distinguishes at least:

```text
semantic_query_hints
soft_metadata_preference
structural_preference
hard_scope_filter  # only existing governed scope semantics
```

Each translation reports:

```text
exact | equivalent | partial | unsupported
```

and evidence including:

```text
backend id
translator id/version/fingerprint
profile fingerprint
applied preferences
unapplied preferences
translation fidelity
safe query fingerprint
```

No canonical profile contains backend field names/query DSL.

There is no silent degradation. Partial support is observable, and unsupported
required semantics fail explicitly according to application policy.

### Partial-translation policy

Translation fidelity and runtime acceptance are separate facts.

V1 must expose an explicit application policy for partial translation rather
than silently proceeding. Exact names are implementation-owned, but semantics
must support the equivalent of:

```text
require_full
allow_partial
```

Default behavior for an **explicit specialized intent/profile** is fail-closed
when a PRIMARY preference required to realize that profile is unsupported.
A caller/policy may explicitly allow partial application; all unapplied
preferences then remain auditable.

For the controlled #192 reference-backend experiment, a G1 scenario is valid
only when its intended PRIMARY semantics are actually applicable. A partially
unsupported PRIMARY treatment is classified as unsupported/invalid for that
scenario, not silently compared as though the treatment were complete.

Cross-backend validation compares semantic behavior/fidelity, not raw score or
rank equality.

## Semantic preference vs translator calibration

Canonical profile meaning is, for example:

```text
PRIMARY(test evidence)
SUPPORTING(source code)
```

A concrete backend may need bounded native constants/clauses to materialize the
semantic tiers. Those values belong to a **versioned backend profile translator
policy**. They are not canonical intent semantics and do not become global
search-engine tuning.

```text
PRIMARY(test)
    ├──> Solr translator vN      → request-local native representation
    ├──> OpenSearch translator vM→ request-local native representation
    └──> Qdrant translator vK    → supported dense/payload representation
```

Rules:

- native constants/clauses are bounded and deterministic;
- translator parameters are fingerprinted;
- changes produce a new translator version/fingerprint;
- calibration, if needed, uses development scenarios only;
- translator policy freezes before holdout evaluation;
- holdout results are not used to retune and then reported as independent proof;
- calibration never mutates global BM25, RRF, candidate K, ANN/HNSW, embedding
  model or stored vectors.

Thus:

```text
semantic profile = what to prefer
translator policy = how this backend minimally realizes the preference
global engine tuning = separate future optimization problem
```

## Backend expectations

### Solr

Solr is the V1 reference translator where practical. It may use request-local
query/boost mechanisms while leaving global lexical defaults unchanged. No
`SolrQaProfile`, `SolrApiProfile`, or similar semantic type is introduced.

### OpenSearch

OpenSearch consumes the same neutral profile contract. Backend-specific
bool/should/function-score/hybrid restrictions remain below the translator
boundary. Semantic fidelity, not raw-score equality with Solr, is required.

### Qdrant

The current product Qdrant backend is dense-only, so V1 profile support may
truthfully be partial.

Dense query hints may be supported while preserving the same embedding model.
Payload/structural preference is allowed only when the current payload/adapter
actually exposes #187-approved facts.

The architecture does not pretend Qdrant has lexical+hybrid parity before #118.
After #118, the same semantic profile must remain reusable without redefining the
intents/dimensions.

A backend advertising `dense` does not automatically advertise every profile
translation capability.

## Initial intent semantics

### API

Prefer public/integration contract evidence such as routes, handlers/controllers,
request/response DTOs or schemas, public interfaces/protocols, RPC/event
contracts, GraphQL surfaces and contract tests when those facts exist.

API is not REST-only and does not require Swagger/OpenAPI.

### Architecture

Prefer current architecture/design docs, ADRs, module boundaries, entrypoints,
subsystem interfaces, manifests/dependencies, integration contracts and runtime
topology evidence where represented.

Architecture preference does not make documentation authoritative; Resolver
currentness/authority remains decisive.

### Implementation

Prefer concrete functions/classes, services, repositories/adapters,
handlers/controllers, implemented interfaces/protocols, direct relations and
relevant nearby tests.

### QA

Prefer the requested test surface — unit, integration, contract, e2e,
regression, acceptance — together with fixtures/mocks/test utilities, code under
test, public contracts and governed behavior evidence where available.

Finding a test file never proves `RequirementSatisfaction`.

### Functional

Prefer requirements, acceptance criteria, business/domain rules, functional
flows, feature descriptions, domain terminology/models and configuration that
materially expresses expected behavior.

Functional evidence is not assumed repository-only. Future ordinary Context
Providers may supply it without changing intent semantics or creating another
provider registry.

### DevOps

Prefer build/CI/delivery/deployment/infrastructure/observability/rollback
surfaces such as CI workflows, Docker/Compose, Kubernetes/Helm, IaC, release
manifests, environment templates, monitoring configuration and runbooks where
represented.

### Security

Prefer already-indexed defensive evidence around authentication, authorization,
dependencies, input validation, cryptography, security configuration and
supply-chain surfaces.

Security intent is not a secret scanner/vulnerability engine. This ADR does not
authorize raw-secret harvesting, credential validation/cracking or a hidden DLP
subsystem. Typed secret-risk evidence may be preferred only when it already
exists through a separate safe canonical evidence boundary.

## Benchmark protocol

Scientific comparison:

```text
G0 = generic hybrid
G1 = intent-conditioned hybrid
```

Freeze between G0/G1:

- repository/corpus revision and checksum;
- Ground Truth;
- ContextNeed semantics and governed scope;
- repository indexing policy;
- Projection v3 and fingerprint;
- embedding provider/model/document serializer;
- hard K/request/provider budgets;
- lexical+dense capability;
- RRF strategy and `k=60`;
- backend;
- Resolver/P6/currentness/authority/satisfaction;
- reranking disabled;
- LTR disabled;
- inference disabled unless separately controlled.

Only the accepted profile-conditioned acquisition semantics and already-frozen
translator policy differ in G1.

Profile catalog, mappings, hints and translator policy are developed/calibrated
on a declared development set and frozen before holdout. Final promotion
evidence comes from separate holdout scenarios/corpora. No post-hoc holdout
tuning is accepted as independent evidence.

The scenario matrix covers API, architecture, implementation, QA, functional,
DevOps and security and includes at least one composite intent/dimension case.
Not every intent must be forced onto every repository; each scenario must contain
real evidence with GT frozen independently of runtime retrieval.

Final controlled self-hosted execution should use #184 rather than creating
another permanent study-specific Actions workflow.

## Promotion boundary

Evidence is classified per intent:

```text
PROMISING
NEUTRAL
REGRESSION
INCONCLUSIVE
```

Mixed results are valid; aggregate gains do not hide profile-specific regression.

A profile is eligible for recommendation only when it improves early useful
context concentration or budgeted context yield without material loss of
candidate recall, grounding correctness, false coverage or safety.

Nothing in this ADR/#183 automatically:

- enables intent conditioning by default;
- changes hybrid to the global default;
- changes RRF `k=60`;
- changes embedding model;
- enables BGE reranking;
- introduces LTR;
- changes Resolver semantics.

## Alternatives considered

### One retriever per intent

Rejected. `ApiRetriever`, `QaRetriever`, `SecurityRetriever`, etc. would duplicate
acquisition mechanics and produce diverging backend implementations.

### Backend-specific semantic profiles

Rejected. `SolrQaProfile` or `OpenSearchArchitectureProfile` would make product
meaning engine-dependent.

### Canonical numeric weights

Rejected for V1. Native numeric realization belongs to a versioned translator,
not `RetrievalIntent`/`ContextDimension`.

### LLM/free-text intent classifier

Rejected for V1. It adds another probabilistic/heuristic variable before the
value of deterministic conditioning is established.

### Profile-driven hard filtering

Rejected for V1. Architecture may still need code, QA needs production code and
requirements, and API retrieval may need implementation even without an API
spec. Soft preference protects recall.

### `scope` as a ContextDimension

Rejected. `ContextNeedScope` already owns governed scope. The non-authoritative
retrieval qualifier is named `context_granularity` to avoid accidental policy
confusion.

### ContextNeed schema bump before evidence

Rejected. Intent can initially be resolved at QueryPlanning.

### Projection v4 before a proven representation gap

Rejected. Projection v3 remains baseline; #187 audits representation first.

### Security profile as secret scanner

Rejected. Defensive context retrieval and secret/vulnerability detection are
separate responsibilities.

### Require fake backend parity

Rejected. Backends may truthfully report partial/unsupported translation.
Backend neutrality means shared meaning + explicit capability, not identical
primitives.

### Tune RRF/BM25/K/ANN together with profiles

Rejected for V1 because it destroys experimental isolation. Global tuning may be
studied separately after semantic conditioning has independent evidence.

## Consequences

Positive:

- retrieval can use known knowledge intent without creating one pipeline per
  domain;
- lexical+dense+RRF stays intact;
- semantics remain backend-neutral/auditable;
- profile hints reuse existing query-signal epistemic boundaries;
- backends can expose truthful translation fidelity;
- semantic conditioning stays separable from global engine tuning/reranking;
- historical replay preserves exact accepted semantics;
- representation gaps become visible instead of guessed in adapters.

Costs/risks:

- QueryPlanning durability likely needs lossless schema evolution;
- catalog/version management becomes explicit configuration;
- adapters need translation capability/fidelity contracts;
- translator policies may need development-set calibration/fingerprinting;
- some desired evidence kinds are not zero-config typed today;
- partial-translation policy becomes explicit product behavior;
- heterogeneous holdout scenarios are required before promotion;
- backend ranks may differ under semantically equivalent translation.

## Implementation roadmap

Tracked by #183:

1. #186 — ADR 0033 and architecture acceptance;
2. #187 — representation-readiness audit against indexing/Projection v3;
3. #188 — neutral compiler + QueryPlanning durability;
4. #189 — translation contract + Solr reference adapter;
5. #190 — OpenSearch semantic-portability translation;
6. #191 — truthful Qdrant partial-support boundary;
7. #192 — controlled heterogeneous generic-vs-conditioned benchmark;
8. #184 — governed generic self-hosted benchmark executor for final runs.

A representation/indexing evolution is opened only if #187 proves a real gap
that blocks a valid scenario.

## Required regression proof

Before any profile is promoted, prove at minimum:

- default-off/no-profile behavior remains compatible;
- intent resolution/profile composition are deterministic and bounded;
- `context_granularity` never widens `ContextNeedScope`;
- profile semantic hints reuse existing QuerySignal provenance/grounding rules;
- profile/translator fingerprints are stable and replayable;
- no Ground Truth enters runtime planning;
- no backend fabricates missing semantic metadata;
- no profile changes hard budgets, RRF, embedding identity or global engine
  parameters;
- soft preference does not silently become hard exclusion;
- partial/unsupported translation is explicit and policy-controlled;
- authority/trust/currentness/satisfaction ownership stays unchanged;
- security/profile explainability adds no sensitive-value exposure;
- replay does not recompute semantics from a future catalog;
- holdout evaluation is isolated from development calibration.

## Relationship to earlier ADRs

- ADR 0008 remains authoritative for governed state/context boundaries.
- ADR 0012 remains authoritative for `RoleProfile`; retrieval intent does not
  replace role semantics.
- ADR 0015 remains authoritative for lifecycle-owned `ContextNeed` semantics and
  governed scope.
- ADR 0025 remains authoritative for governed context access/retrieval cache;
  conditioning creates no second provider/cache authority.
- ADR 0028 remains authoritative for governed internal inference; V1 intent
  resolution is deterministic and does not require inference.
- ADR 0033 decides retrieval-intent semantics and backend translation. It does
  not redefine lifecycle authority, retrieval capability mechanics, Resolver
  satisfaction or final ContextView selection.
