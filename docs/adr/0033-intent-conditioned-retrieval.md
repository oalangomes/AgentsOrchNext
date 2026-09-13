# ADR 0033: Intent-conditioned retrieval semantics and backend translation

## Status

Proposed.

Tracking epic: #183.

Architecture issue: #186.

Representation-readiness audit: #187.

## Context

The retrieval work leading through #123 established a stronger default research
baseline for repository knowledge acquisition:

```text
ContextNeed
    |
    v
LEXICAL + DENSE
    |
    v
RRF (k=60)
    |
    v
high-recall bounded candidate pool
    |
    v
Resolver
    |
    v
ContextView
```

The heterogeneous benchmark behind #123 showed that the largest observed gain
came from candidate acquisition: the generic hybrid path made 14 of 15 expected
ground-truth items available to the downstream pipeline where lexical-only
acquisition had exposed only 2 of 15. Post-acquisition BGE reranking produced
mixed ordering effects and therefore remains experimental rather than a
mandatory hot-path stage.

That result changes the next retrieval question. The immediate problem is no
longer simply whether lexical or dense retrieval can find relevant repository
material. The next question is whether an already high-recall candidate pool can
be shaped earlier according to the **kind of context being requested** without
weakening recall, provenance, grounding, authority boundaries or backend
neutrality.

Examples are materially different retrieval needs:

- an API question should make contracts, routes, schemas and public interfaces
  easier to find;
- an architecture question should make current design decisions, boundaries and
  integration contracts easier to find;
- an implementation question should make concrete code and its technical
  neighborhood easier to find;
- a QA question may need unit, integration, contract or end-to-end tests while
  retaining the code and governed behavior being tested;
- a functional question should prefer requirement/domain behavior evidence;
- a DevOps question should prefer build, delivery, deployment and operational
  evidence;
- a security question should prefer defensive security-relevant surfaces without
  becoming a secret-harvesting or vulnerability-scanning subsystem.

Using one fixed generic query representation for all of these needs leaves
information already known by QueryPlanning unused. Conversely, solving the
problem by introducing `ApiRetriever`, `QaRetriever`, backend-specific profile
classes or global per-engine tuning would duplicate retrieval semantics and
weaken the backend-neutral architecture.

The architecture therefore needs a semantic conditioning layer above backend
query syntax and below lifecycle-owned requirement satisfaction.

## Decision

AgentsOrch will introduce a **backend-neutral, deterministic
intent-conditioned retrieval layer** at the QueryPlanning/acquisition boundary.

The canonical concepts are:

```text
RetrievalIntent
ContextDimension
ResolvedRetrievalProfile
```

The phrase **faceted retrieval** may be used to describe the approach, but
`Facet` is not the canonical contract name. Solr, OpenSearch, Qdrant and other
search systems already use facet/faceting for native aggregation or grouping
concepts, and conflating those mechanics with product semantics would create
avoidable ambiguity.

Definitions:

```text
RetrievalIntent
    what kind of knowledge the request primarily wants

ContextDimension
    typed qualifiers that refine the request

ResolvedRetrievalProfile
    deterministic acquisition policy compiled from intent + dimensions
```

The target architecture is:

```text
ContextNeed v3
    |
    v
deterministic intent resolution
    |
    +--> primary intent
    +--> supporting intents
    `--> typed ContextDimensions
              |
              v
     ResolvedRetrievalProfile
              |
              v
       QueryPlanningInput
              |
              v
       ContextQueryPlan
              |
              v
backend-neutral acquisition preferences
              |
       +------+------+------+
       |             |      |
       v             v      v
      Solr       OpenSearch Qdrant
   translator    translator translator
       |             |      |
       +------+------+------+
              |
              v
      lexical + dense channels
              |
              v
          RRF (k=60)
              |
              v
    high-recall bounded pool
              |
              v
           Resolver
              |
              v
         ContextView
```

This preserves the established separation:

```text
intent/profile semantics
    != retrieval capability configuration
    != backend-native faceting
    != backend query syntax
    != authority
    != trust/currentness
    != final selection
    != RequirementSatisfaction
```

and:

```text
acquisition != fusion != reranking != selection != satisfaction
```

## Intent composition

A request is not restricted to one mutually exclusive semantic label.

The V1 model supports:

```text
primary_intent
supporting_intents[]
context_dimensions{}
```

For example:

```yaml
primary_intent: qa
supporting_intents:
  - implementation
  - functional
context_dimensions:
  qa_kind: unit
  scope: module
  depth: focused
```

This represents a QA-centered need that should make unit-test evidence highly
visible while preserving implementation and functional evidence needed to judge
what is being tested.

The initial intent catalog is:

```text
api
architecture
implementation
qa
functional
devops
security
```

These are semantic knowledge families. They are not agents, RoleProfiles,
lifecycle stages, search backends or fixed pipelines.

Initial typed dimensions include:

```text
qa_kind:
  unit | integration | contract | e2e | regression | acceptance

security_concern:
  authn | authz | dependency | input_validation | crypto | supply_chain

ops_kind:
  build | ci | delivery | deployment | infrastructure | observability | rollback

scope:
  symbol | file | module | repository | multi_repository | system

depth:
  overview | focused | neighborhood | exhaustive_bounded

evidence_kind:
  source_code | test | api_contract | architecture_doc | requirement |
  config | pipeline | iac | schema | runbook
```

The catalog is versioned and extensible. Framework and vendor names such as
Spring, Swagger, Kubernetes, Solr or OpenSearch do not become canonical intent
or dimension identifiers. They may be observed facts or bounded query hints
where justified.

## Catalog ownership

`RetrievalProfileCatalog` belongs to the QueryPlanning/retrieval-policy layer.

Ownership is intentionally split:

```text
core/product
    owns catalog schema, compiler and validation

configured QueryPlanning/retrieval policy
    selects a catalog and version

ContextNeed
    supplies governed knowledge-need semantics

repository indexing policy
    supplies corpus classification facts

backend adapter
    supplies native query translation
```

The catalog is not owned by:

- `RoleProfile`;
- a lifecycle Stage;
- `RetrievalConfig`;
- a repository search index;
- a backend adapter.

Organization/product configuration may select a catalog/version through the
normal configuration boundary, but it cannot inject backend-native query DSL
into canonical profile semantics.

Repository-local indexing rules may expose additional typed corpus facts. They
do not redefine what `qa`, `api`, `architecture`, or another intent means.

## Intent resolution

V1 intent selection is deterministic and provenance-bearing.

The precedence is:

```text
1. explicit governed intent/profile selection supplied to QueryPlanning
2. exact configured mapping from ContextNeed.kind / typed governed semantics
3. generic compatibility behavior
```

The selected result records a `resolution_source`, source references,
catalog/mapping version and fingerprint.

V1 does not:

- call an LLM to classify the intent;
- infer intent from Ground Truth;
- silently classify arbitrary free-form `question` or `objective` text through
  hidden keyword/NLP heuristics;
- choose intent based on which backend happens to be available.

An explicitly requested unsupported specialized intent fails explicitly. An
ordinary unmapped Need may resolve to the generic compatibility path.

If an explicit selection conflicts with a configured typed mapping, the system
must either apply one documented deterministic composition/precedence rule or
fail validation. Backend availability never resolves the semantic conflict.

## Profile semantics and composition

V1 profiles compile semantic preference tiers:

```text
PRIMARY
SUPPORTING
NEUTRAL
```

Arbitrary numeric ranking weights are not canonical product semantics.

Composition is deterministic:

1. primary-intent preferences dominate supporting-intent preferences;
2. duplicate criteria collapse to the strongest semantic tier;
3. typed dimensions refine intent preferences;
4. dimensions never widen governed repository/path/security scope;
5. conflicting catalog entries either follow an explicit deterministic
   precedence rule or fail validation;
6. V1 has no generic negative/exclusion tier;
7. V1 has no profile-driven hard exclusion;
8. no profile may fabricate evidence, authority, trust or satisfaction.

A profile fingerprint covers at least catalog version, resolved intent set,
ContextDimensions and compiled neutral preferences.

## RetrievalConfig remains mechanical

Intent semantics are not added to `RetrievalConfig`.

`RetrievalConfig` continues to express retrieval mechanics and capability intent
such as:

```text
lexical
dense
hybrid
embedding identity
fusion
reranking
ltr
```

Adding `api`, `qa`, `security` or similar domain semantics to that contract would
mix two different questions:

```text
What retrieval mechanics are enabled?
    !=
What kind of context is being requested?
```

## ContextNeed remains stable in V1

`ContextNeed v3` remains unchanged for the first intent-conditioned retrieval
slice.

The initial profile is resolved at the QueryPlanning/acquisition boundary from
existing governed Need semantics plus explicit deterministic retrieval-policy
configuration.

The implementation must not introduce `ContextNeed v4` merely to run the
experiment. If later evidence shows that retrieval intent is itself
lifecycle-owned canonical meaning, that promotion requires a separate schema
and architectural decision.

## QueryPlanning durability and replay

The accepted profile semantics must become durable before backend consumption.

The expected implementation direction is:

```text
QueryPlanningInput v2
    + resolved intent/profile input

ContextQueryPlan v3
    + accepted profile identity/version/fingerprint
    + applied neutral acquisition semantics/provenance
```

The exact version numbers may be reduced if implementation proves the same
lossless guarantees through a smaller compatible evolution, but the following
invariants are mandatory:

- old `QueryPlanningInput v1` remains readable as generic/no-profile semantics;
- old `ContextQueryPlan v1/v2` remains readable losslessly;
- accepted profile identity and semantics are persisted before provider use;
- relevant input/plan digests include the accepted profile semantics;
- historical replay does not recompute profile behavior against a mutable future
  catalog;
- the query hints/preferences actually accepted for execution are durably
  identifiable;
- profile selection provenance is auditable;
- Ground Truth never participates in profile resolution;
- replay remains provider/executor side-effect free.

A future catalog update may produce a new profile fingerprint for a new run, but
it must not reinterpret a historical accepted `ContextQueryPlan`.

## Projection v3 remains the initial projection

The first slice retains Projection v3.

Projection v3 already exposes useful neutral signals including:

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

However, the semantic vocabulary of #183 is intentionally richer than the
current zero-config index classification. Concepts such as `api_contract`,
`architecture_doc`, `pipeline`, `iac`, `requirement`, `schema` or `runbook` must
not be treated as typed indexed facts merely because the retrieval profile wants
them.

Before a semantic criterion can become a typed structural/metadata preference,
its representation must be audited against canonical repository evidence,
indexing and Projection v3.

The representation-readiness classes are:

```text
EXACT_TYPED
DERIVABLE_STRUCTURAL
QUERY_HINT_ONLY
REPOSITORY_POLICY_DEPENDENT
UNAVAILABLE
```

The rules are:

- `EXACT_TYPED` and justified `DERIVABLE_STRUCTURAL` signals may participate in
  soft metadata/structural preference;
- `QUERY_HINT_ONLY` concepts remain request-side semantic hints;
- `REPOSITORY_POLICY_DEPENDENT` support remains explicitly labeled and is not
  reported as zero-config capability;
- `UNAVAILABLE` semantics are not invented by backend adapters.

A genuine representation gap is split from retrieval-profile ranking behavior.
Projection v4 is introduced only by a separate justified evolution when a
canonical fact exists but cannot be represented by the current projection, or
a new canonical evidence contract is first established where the fact does not
yet exist.

## V1 acquisition controls

V1 intentionally permits only two treatment classes:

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
- Resolver authority/currentness/satisfaction semantics;
- global retrieval defaults.

Profile-driven hard filtering is out of V1. Existing governed repository/path
and security scope constraints remain separate and authoritative.

The purpose of the first experiment is therefore narrow:

> Does knowing the kind of context being requested improve early useful-context
> concentration while preserving the already high-recall hybrid pool?

## Dense query behavior

Intent conditioning may add bounded, catalog-defined request-side semantic hints
to the dense query representation.

For example, a QA/unit need may add bounded semantic concepts such as `unit test`
or `test behavior` to the request representation. This does not create a new
embedding model or stored vector corpus.

V1 dense conditioning must not:

- change the embedding model/provider/version;
- change stored document vectors or their serializer;
- invent benchmark-specific aliases;
- allow a backend to create unbounded free-form query expansion.

The accepted dense query representation and its safe fingerprint are auditable.

## Backend translation boundary

Core owns semantic preference. Adapters own transport and native query syntax.

```text
ResolvedRetrievalProfile
        |
        v
neutral preference contract
        |
        v
backend profile translator
        |
        +--> Solr native request/query semantics
        +--> OpenSearch native request/query semantics
        `--> Qdrant native request/query semantics
```

The neutral translation capability model distinguishes at least:

```text
semantic_query_hints
soft_metadata_preference
structural_preference
hard_scope_filter  # only existing governed scope semantics
```

Each translation produces an explicit fidelity outcome:

```text
exact
equivalent
partial
unsupported
```

The translation evidence records at least:

```text
backend id
translator id/version/fingerprint
profile fingerprint
applied preferences
unapplied preferences
translation fidelity
safe query fingerprint
```

No canonical profile contains Solr/OpenSearch/Qdrant field names or query DSL.

There is no silent degradation. Unsupported required semantics fail explicitly;
partial support is observable. Cross-backend validation compares semantic
behavior and evidence, not raw score equality.

## Semantic preference is distinct from translator calibration

The canonical product contract says, for example:

```text
PRIMARY(test evidence)
SUPPORTING(source code)
```

A concrete backend may require bounded native constants or clauses to materialize
those tiers. Those values belong to a **versioned backend profile translator
policy**. They are not canonical intent/profile semantics and they do not become
global search-engine tuning.

For example:

```text
PRIMARY(test)
    |
    +--> Solr translator vN -> request-local boost/query representation
    +--> OpenSearch translator vM -> request-local should/function representation
    `--> Qdrant translator vK -> supported dense/payload representation
```

Translator rules are:

- native constants/clauses are bounded and deterministic;
- translator parameters are fingerprinted;
- translator changes produce a new version/fingerprint;
- translator calibration, if necessary, uses development scenarios only;
- translator configuration freezes before holdout evaluation;
- holdout results are not used to retune and then reported as independent
  evidence;
- translator calibration does not mutate global BM25, RRF, candidate K,
  ANN/HNSW, embedding model or stored vectors.

This is the architectural boundary between intent-conditioned retrieval and
future engine tuning. The semantic profile states **what to prefer**; the
translator states **how this backend minimally realizes that semantic tier**;
global search-engine tuning remains a separate optimization problem.

## Backend expectations

### Solr

Solr is the V1 reference translator where practical.

It may express soft preferences through existing request-local query/boost
mechanisms while leaving global lexical defaults unchanged. No `SolrQaProfile`,
`SolrApiProfile` or equivalent product-semantic type is introduced.

### OpenSearch

OpenSearch consumes the same neutral profile semantics through its adapter.
OpenSearch-specific bool/should/function-score/hybrid restrictions stay below the
translation boundary.

The implementation does not require raw-rank or raw-score identity with Solr.
It requires truthful semantic preference, explicit fidelity and preserved
safety/provenance boundaries.

### Qdrant

The current Qdrant product backend is dense-only. Therefore its V1 profile
support may legitimately be partial.

Dense query hints may be supported where they preserve the same embedding model
and query contract. Payload/structural preference may be used only when the
current Qdrant payload and adapter actually expose the required proven signals.

The architecture does not pretend Qdrant has lexical+hybrid parity before #118.
When #118 proves dense+sparse/hybrid capability, the same semantic profile must
remain reusable without changing the meaning of the intents or dimensions.

A backend that supports `dense` does not automatically support every profile
preference. Profile-translation capability is explicit and separate from the
existing lexical/dense/hybrid capability flags.

## Initial intent semantics

### API

Prefer public/integration contract evidence such as routes, handlers/controllers,
request/response DTOs or schemas, public interfaces/protocols, RPC/event
contracts, GraphQL surfaces and contract tests when those facts are actually
available.

API is not REST-only and does not require Swagger/OpenAPI to exist.

### Architecture

Prefer current architecture/design documents, ADRs, module boundaries,
entrypoints, subsystem interfaces, manifests/dependencies, integration contracts
and runtime-topology evidence where represented.

Architecture preference does not make documentation authoritative. Resolver
currentness/authority remains decisive.

### Implementation

Prefer concrete functions/classes, services, repositories/adapters,
handlers/controllers, implemented interfaces/protocols, direct dependency or
relation evidence and relevant nearby tests.

### QA

Prefer the requested test surface: unit, integration, contract, e2e, regression
or acceptance evidence, together with fixtures/mocks/test utilities, code under
test, public contracts and governed behavior evidence where available.

Finding a test file never proves `RequirementSatisfaction`.

### Functional

Prefer requirements, acceptance criteria, business/domain rules, functional
flows, feature descriptions, domain terminology/models and configuration that
materially expresses expected behavior.

Functional evidence is not assumed to be repository-only. Future ordinary
Context Providers may supply relevant functional knowledge without changing the
intent semantics or creating another provider registry.

### DevOps

Prefer build/CI/delivery/deployment/infrastructure/observability/rollback
surfaces such as CI workflows, Docker/Compose, Kubernetes/Helm, IaC, release
manifests, environment templates, monitoring configuration and runbooks where
represented.

### Security

Prefer already-indexed evidence relevant to defensive review, including
authentication, authorization, dependency, input-validation, cryptography,
security-configuration and supply-chain surfaces.

Security intent is not a secret scanner or vulnerability engine. This ADR does
not authorize raw-secret harvesting, credential validation/cracking, or a hidden
DLP subsystem. Typed secret-risk evidence may be preferred only when it already
exists through a separate safe canonical evidence boundary.

## Benchmark protocol

The scientific comparison is:

```text
G0 = generic hybrid
G1 = intent-conditioned hybrid
```

Between G0 and G1 the following remain frozen:

- repository/corpus revision and checksum;
- Ground Truth;
- ContextNeed semantics;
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

Only the accepted profile-conditioned acquisition semantics and its already
frozen backend translator are different in G1.

Profile catalog, mappings, query hints and translator policy are developed on a
declared development set and frozen before holdout evaluation. Final promotion
evidence comes from separate holdout scenarios/corpora. Post-hoc holdout tuning
is not accepted as independent evidence.

The scenario matrix covers API, architecture, implementation, QA, functional,
DevOps and security and includes at least one composite intent/dimension case.
Not every intent must be forced onto every repository; scenarios must contain
real evidence with Ground Truth frozen independently of runtime retrieval.

The final controlled self-hosted execution should use the governed generic
benchmark executor tracked by #184 rather than introducing another permanent
study-specific Actions workflow.

## Promotion boundary

Evidence is classified per intent:

```text
PROMISING
NEUTRAL
REGRESSION
INCONCLUSIVE
```

A mixed matrix is valid. Aggregate gains do not hide a profile-specific
regression.

A profile is eligible for recommendation only when it improves early useful
context concentration or budgeted context yield without material loss of
candidate recall, grounding correctness, false-coverage behavior or safety.

Nothing in this ADR or #183 automatically:

- changes hybrid to the global default;
- changes RRF `k=60`;
- changes embedding model;
- enables BGE reranking;
- introduces LTR;
- changes Resolver semantics.

## Alternatives considered

### One retriever per intent

Rejected. `ApiRetriever`, `QaRetriever`, `SecurityRetriever` and similar classes
would duplicate acquisition mechanics and eventually create diverging backend
implementations.

### Backend-specific semantic profiles

Rejected. `SolrQaProfile` or `OpenSearchArchitectureProfile` would make product
meaning depend on a search engine.

### Canonical numeric weights

Rejected for V1. Numeric backend realization belongs to a versioned translator,
not to `RetrievalIntent` or `ContextDimension`.

### LLM intent classifier

Rejected for V1. It would add a second probabilistic variable before the value
of deterministic semantic conditioning has been established.

### Profile-driven hard filtering

Rejected for V1. Architecture may still need code, QA may still need production
code and requirements, and API retrieval may need implementation evidence even
without an explicit API spec. Soft preference protects recall.

### ContextNeed schema bump before evidence

Rejected. Retrieval intent can initially be resolved at QueryPlanning without
changing lifecycle-owned canonical Need semantics.

### Projection v4 before a proven representation gap

Rejected. Current Projection v3 remains the baseline. Representation gaps are
audited and split from ranking semantics.

### Security profile as secret scanner

Rejected. Retrieval of defensive security-relevant context and creation of a
secret/vulnerability detection engine are different responsibilities.

### Require fake backend parity

Rejected. A backend may truthfully report partial or unsupported profile
translation. Backend neutrality means shared meaning and explicit capability,
not pretending every engine has identical primitives.

### Tune RRF/BM25/K/ANN together with profiles

Rejected for V1 because it destroys experimental isolation. Global engine tuning
may be studied separately after semantic conditioning has independent evidence.

## Consequences

Positive:

- retrieval can use the known type of knowledge need without introducing one
  retrieval pipeline per domain;
- the proven lexical+dense+RRF composition remains intact;
- intent/profile semantics stay backend-neutral and auditable;
- Solr, OpenSearch, Qdrant and future engines can expose truthful differing
  translation fidelity;
- the experiment isolates semantic conditioning from global engine tuning and
  reranking;
- historical replay can preserve the exact accepted profile semantics;
- representation gaps become visible instead of being guessed in adapters.

Costs and risks:

- QueryPlanning durability likely requires lossless schema evolution;
- profile catalog/version management becomes another explicit configuration
  concern;
- adapters require a profile-translation capability/fidelity contract;
- native translator policies may need development-set calibration and strict
  fingerprinting;
- some desired semantic evidence types may not yet exist in zero-config indexing;
- heterogeneous holdout scenarios are required before promotion claims;
- backend ranks may differ even when semantic translation is equivalent.

## Implementation roadmap

Tracked by #183:

1. #186 — ADR 0033 and architectural acceptance;
2. #187 — representation-readiness audit against current indexing/Projection v3;
3. #188 — neutral intent/dimension/profile compiler and QueryPlanning durability;
4. #189 — translation contract and Solr reference adapter;
5. #190 — OpenSearch semantic-portability translation;
6. #191 — truthful Qdrant partial-support boundary;
7. #192 — controlled heterogeneous generic-vs-conditioned benchmark;
8. #184 — generic governed self-hosted benchmark executor used for final runs.

A representation/indexing evolution is opened only if #187 proves a real gap
that blocks a valid scenario.

## Required regression proof

Before any intent-conditioned profile is promoted, the implementation must prove
at minimum:

- generic/no-profile behavior remains compatible;
- intent resolution and profile composition are deterministic;
- profile and translator fingerprints are stable and replayable;
- dimensions never widen governed scope;
- no Ground Truth enters runtime planning;
- no backend adapter fabricates missing semantic metadata;
- no profile changes hard candidate budgets, RRF, embedding identity or global
  engine parameters;
- soft preferences do not silently become hard exclusions;
- partial/unsupported backend translation is explicit;
- authority, trust, currentness and satisfaction ownership remain unchanged;
- no sensitive-value exposure is introduced by security/profile explainability;
- historical replay does not recompute semantics from a future mutable catalog;
- the holdout experiment is isolated from development calibration.

## Relationship to earlier ADRs

- ADR 0008 remains authoritative for governed state/context and context
  projection boundaries.
- ADR 0012 remains authoritative for `RoleProfile`; retrieval intent is not a
  replacement for role semantics.
- ADR 0015 remains authoritative for lifecycle-owned `ContextNeed` semantics.
- ADR 0025 remains authoritative for governed context access and retrieval cache;
  profile conditioning does not create a second provider/cache authority.
- ADR 0028 remains authoritative for governed internal inference; V1 intent
  resolution is deterministic and does not require internal inference.
- ADR 0033 decides retrieval-intent semantics and the backend translation
  boundary. It does not redefine lifecycle authority, retrieval capability
  mechanics, Resolver satisfaction or final ContextView selection.
