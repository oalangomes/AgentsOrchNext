# new-project-v1

## Status

**Approved lifecycle semantics; v1 implementation contracts frozen; runtime implementation pending.**

This document is the consolidated normative view of the first concrete lifecycle used to prove the governed engineering runtime end to end. Slice documents are derived implementation and Harness guidance; they cannot redefine the canonical contracts.

The minimum interoperable YAML/JSON shapes are frozen by the [v1 schemas](../schemas/v1/README.md) and instantiated by the [reference pack](../reference-packs/new-project-v1/README.md). Future compatible fields may be added; breaking changes require a new schema version.

## Purpose

`new-project-v1` starts from governed source material and matures a Demand through solution definition, functional design, technical discovery, implementation-unit design, implementation, quality assurance and delivery readiness while preserving artifacts, context, evidence, gaps, gates, scopes, provenance and causal history.

The lifecycle exists to exercise approved runtime primitives. It must not introduce organization-specific behavior as hardcoded core semantics.

## Core versus reference organization pack

`new-project-v1` is **reference organization configuration**, not a universal built-in SDLC.

```text
AgentsOrch Runtime
        +
Organization Configuration
        =
Executable engineering process
```

The core owns generic mechanics such as:

- Artifact / SourceArtifact envelopes;
- ArtifactContract resolution/versioning/validation;
- provenance and ArtifactRelations;
- CanonicalDemandState/events/reducer/replay;
- ContextNeed/ContextView/ContextProjector;
- ExecutionContextEnvelope;
- GateDefinition/GateEvaluation;
- StageOutcome/TransitionResolver;
- Capability/CapabilityBinding;
- ExecutionPolicy semantics;
- ArtifactRenderProfile/Renderer/Publication mechanics;
- ImplementationUnit as operational scope.

The organization owns concrete configuration such as:

- LifecycleDefinitions;
- RoleProfiles;
- ArtifactContracts and schemas;
- ArtifactRenderProfiles;
- GateDefinitions;
- ExecutionPolicies;
- CapabilityBindings;
- organization/lifecycle/stage policies;
- approvals/publications/validations required by its process.

Therefore `RequirementGathering`, `ProductBreakdown`, `HighLevelSolution`, `FunctionalSpecification`, `BddSpecification`, `TechnicalDiscovery`, `ImplementationUnitContext`, `ImplementationResult`, `QAAssessment` and `DeliveryReadiness` are ArtifactContracts of this reference pack. Their schemas are replaceable/customizable and are not universal core classes.

`ImplementationUnit` is different: it remains a first-class runtime operational entity because fan-out, joins, scoped transitions and concurrency safety require a concrete scope.

## Lifecycle shape

```text
SourceArtifact / Entry
        ↓
Solution Definition
        ↓
Functional Design
        ↓
Technical Discovery
        ↓
Implementation Design
   fan-out by ImplementationUnit
        ↓ join: all
Implementation
   fan-out by ImplementationUnit
        ↓ join: all
Quality Assurance
        ↓
Delivery Readiness
        ↓
COMPLETED
```

Reference-pack artifacts:

```text
RequirementGathering
        ↓
ProductBreakdown + HighLevelSolution
        ↓
FunctionalSpecification + BddSpecification
        ↓
TechnicalDiscovery + ImplementationUnit[]
        ↓
ImplementationUnitContext[]
        ↓
ImplementationResult[]
        ↓
QAAssessment
        ↓
DeliveryReadiness
```

Stage names and artifact names above are configuration, not universal runtime primitives.

---

## Entry contract

Entry validation is a lifecycle admission precondition, not a StageDefinition.

The reference pack requires a governed `RequirementGathering` SourceArtifact with source identity, revision/checksum and provenance. Another lifecycle may start from JiraEpic, RFC, BusinessCase, BugReport, IncidentRecord or multiple SourceArtifacts.

Structured extraction may be produced as a derived Artifact, but it never silently replaces the original source authority.

If a required SourceArtifact is missing, engineering execution does not begin; the runtime may represent the missing prerequisite through PendingAction/Blocker according to configured policy.

Entry validation checks governability of the source, not semantic completeness of the demand. Ambiguities are handled later through ContextNeed, HumanInput, Decision, Approval and gaps.

---

## Solution Definition

Reference RoleProfile: `solution-architect`.

Expected reference-pack Artifacts:

- `ProductBreakdown`;
- `HighLevelSolution`.

`ProductBreakdown` is an Artifact, not a Stage or RoleProfile. In this pack it represents semantic decomposition of the demand without implementation-level details.

`HighLevelSolution` represents the high-level architectural solution and may reference requirements, ProductBreakdown items, constraints, decisions, risks, integrations, assessments and evidence.

Organization-specific concerns such as DAS/C1/C2 may be required by ArtifactContract or Stage policy, but they are not hardcoded core concepts.

PO, Functional and other humans can contribute through SourceArtifact, HumanInput, Decision or Approval without being collapsed into a mandatory composite persona.

A composite `solution-definition-ready` Gate may check Artifact validity, required ContextNeed satisfaction/waiver and traceability. Human approval participates only when configuration requires it.

Correctable Artifact invalidity normally yields `NEEDS_REVISION`; required information still unavailable yields `BLOCKED`.

---

## Functional Design

Reference RoleProfile: `functional`.

Expected reference-pack Artifacts:

- `FunctionalSpecification`;
- `BddSpecification`.

Their schemas belong to the organization.

`FunctionalSpecification` represents configured functional behavior/rules/journeys/acceptance semantics.

`BddSpecification` is a separate first-class Artifact used to express observable/verifiable behavior. BDD is not universally equivalent to Gherkin or `.feature` files; a RenderProfile may present canonical semantic content as Given/When/Then when desired.

The reference pack may require traceability such as:

```text
Source Requirement
      ↓
ProductBreakdown Item
      ↓
Functional Rule
      ↓
BDD Scenario
```

BDD must not invent undefined behavior. Missing existing knowledge is a ContextNeed; a new organizational choice is a Decision.

Functional Design does not perform broad Technical Discovery in this reference lifecycle.

A `functional-ready` Gate can combine Artifact validity, required ContextNeed satisfaction and configured traceability.

An `architecture_gap` may route back to Solution Definition. The returned work produces new versions/new StageInstances over evolved state; it is not rollback.

---

## Technical Discovery

Reference RoleProfile: `technical-lead`.

Technical Discovery answers which concrete implementation boundaries are affected and how they relate.

Expected reference-pack Artifact:

- `TechnicalDiscovery`.

Technical Discovery may use guided/exploratory governed context discovery through ContextNeeds. Providers can include LocalSemantic, Solr, GitHub, repository access or future Graph providers without changing lifecycle semantics.

Provider output is not dumped raw into the executor by default:

```text
Provider/Search Backend
        ↓
EvidenceCandidate
        ↓
Context Resolver
        ↓
Context Projector
        ↓
ContextView
```

A successful TechnicalDiscovery identifies `ImplementationUnit[]`, which the runtime materializes as first-class operational entities in CanonicalDemandState.

The separation is normative:

```text
Technical Discovery
  → identifies/canonicalizes ImplementationUnit[]

Implementation Design
  → produces ImplementationUnitContext per unit
```

Discovery and per-unit design are not collapsed into one StageInstance.

Possible semantic outcomes include `completed`, `functional_gap` and `architecture_gap` according to lifecycle configuration.

---

## Implementation Design

Reference RoleProfile: `technical-lead`.

This Stage fans out by canonical ImplementationUnits. Each StageInstance is scoped to one unit and produces one `ImplementationUnitContext` ArtifactContract instance.

Conceptual scope:

```text
stage: implementation-design
implementation_unit_ref: <unit>
```

ContextNeed derivation is Stage-specific even when the same RoleProfile participates in both Technical Discovery and Implementation Design.

Implementation Design may resolve targeted knowledge such as change targets, contracts, patterns, dependencies, tests, constraints, risks and BDD references for that unit.

`repository_ref` is optional because repository is not the universal implementation boundary.

Cross-unit dependencies remain governed relationships and can be referenced selectively in each unit context.

The initial join policy is `all`: all required unit contexts must be accepted before implementation fan-out begins. Streaming release is deferred for v1.

Local ContextNeeds may be resolved within the Stage; functional/architecture gaps can route upstream according to lifecycle policy.

Approved knowledge should be reused before equivalent external rediscovery — **handoff over rediscovery**.

---

## Implementation

Reference RoleProfile: `developer`.

Implementation fans out by the same ImplementationUnits.

Each Developer StageInstance starts from its approved technical handoff (`ImplementationUnitContext`), relevant `BddSpecification`, approved Artifact/Evidence refs and a scoped ContextView.

### Restricted context

For mature feature work in this reference lifecycle, Developer uses bounded/restricted context rather than broad rediscovery.

Restricted does **not** mean absence of intelligence. It can allow:

- targeted source inspection;
- direct dependency navigation;
- related test inspection;
- compiler/runtime error analysis;
- authorized build/test execution;
- local investigation inside governed scope.

It does not automatically authorize organization-wide semantic rediscovery or architectural redesign.

Other lifecycles such as bugfix/incident/research may configure exploratory Developer access.

### ExecutionPolicy and bindings

Every executable Stage may reference an organization-owned `ExecutionPolicy`.

A policy can express:

1. **required binding**;
2. **preferred binding(s) with explicit fallback**;
3. **capability-based selection among allowed bindings**.

Example concepts:

```yaml
technical-discovery-default:
  preferred_bindings:
    - technical-lead-agent
  fallback_bindings:
    - codex
    - copilot-cli

developer-default:
  required_capabilities:
    - code-editing
    - test-execution
  allowed_bindings:
    - codex
    - copilot-cli
    - gemini-cli
```

The lifecycle references ExecutionPolicy; it does not embed vendor identity.

`ExecutionPolicy != ExecutionContextEnvelope != CapabilityBinding != Executor`.

The Envelope remains executor-independent. Model name, `reasoning_effort`, CLI flags and other concrete options belong to binding/invocation/receipt concerns.

### Source/workspace safety

Every mutable Execution operates on explicitly identified source/workspace and a known base revision.

The runtime does not need to create a new `ExecutionWorkspace` primitive in v1, but it must preserve semantic references for source, base revision, readable/writable scope and resulting change/revision.

Fan-out does not imply destructive parallelism.

> Concurrent writes against the same mutable workspace/revision require explicit isolation; otherwise the runtime serializes conflicting executions.

Isolation may be implemented by worktree, branch, sandbox, container, remote workspace or equivalent binding infrastructure.

Silent concurrent overwrite is a runtime safety violation, not an organization Gate.

### Code and ImplementationResult

Code remains in its source of truth. CanonicalDemandState does not copy complete source code.

The reference-pack `ImplementationResult` records/references the governed implementation handoff: unit identity, change refs, base/resulting revision where available, implemented requirements/BDD refs, validation evidence, limitations, risks and gaps.

`ExecutionResult != ImplementationResult`.

`ExecutionResult` is normalized operational output; `ImplementationResult` is an organization-configured Artifact proposal produced from that execution.

### Validation policy

The runtime does **not** impose universal test types.

Organizations configure validations as concepts such as:

```text
required
optional
required_when_available
```

Validation outcomes remain semantically distinct:

```text
PASS
FAIL
UNAVAILABLE
NOT_APPLICABLE
```

Rules:

- availability is evaluated before concrete executor selection, over every `CapabilityBinding` eligible under the Stage's `ExecutionPolicy`, scope, permissions and current environment;
- a capability is available when at least one eligible binding declares and can currently satisfy it; an unavailable preferred binding does not make the capability unavailable when another eligible binding can satisfy it;
- concrete binding selection happens after that availability set is established and is preserved in the receipt;
- `NOT_APPLICABLE` is not failure;
- `UNAVAILABLE` under `required_when_available` remains visible as a limitation/coverage gap but does not block by itself;
- an explicitly `required` validation may block when capability/evidence is unavailable;
- a waiver never converts missing evidence into fake `PASS`;
- executed validation evidence must be verifiable when the policy requires evidence.

Integration, e2e and unit tests are **not universal runtime requirements**. In the reference pack they run when configured/applicable/available according to policy.

A correctable required validation failure normally produces `NEEDS_REVISION` and a bounded correction loop in the same StageInstance.

### Context gap loop

If targeted resolution cannot satisfy a Developer ContextNeed inside authorized scope, the executor can report a scoped `context_gap`:

```text
implementation/<unit>
  → context_gap
  → implementation-design/<same unit>
  → new ImplementationUnitContext version
  → new implementation execution for <same unit>
```

Unrelated units are not restarted automatically.

### Policy violation

Writes outside scope, unauthorized capabilities or other material policy violations are distinct from Artifact correction. The change cannot be accepted canonically until a new governed execution satisfies policy.

### Compatibility and stale result protection

Global State version changes do not automatically make an execution stale because fan-out can advance unrelated work.

Compatibility analysis considers relevant inputs/provenance including:

- Envelope checksum;
- ContextView checksum;
- input Artifact versions;
- ImplementationUnit scope;
- relevant policies;
- source base revision.

Possible outcomes:

```text
compatible
requires_revalidation
stale
```

A superseded IUC for the same unit or incompatible source revision cannot be applied blindly. Optimistic concurrency never permits silent overwrite.

---

## Scoped transitions and loops

A StageOutcome with identifiable ImplementationUnit scope can create a target StageInstance with the same scope when the configured transition is scope-preserving.

Example:

```text
implementation/checkout-api
  → context_gap
  → implementation-design/checkout-api
```

A Gap can affect one or multiple ImplementationUnits.

Upstream functional/architecture transitions can intentionally broaden scope because revised upstream artifacts may affect multiple units.

Lifecycle loops create new work over evolved state. They never erase previous StageInstances, Artifact versions, Gap records, GateEvaluations or causal history.

Correction loops, retries and lifecycle loops are bounded by configuration/runtime policy; no unbounded LLM retry loops are allowed.

---

## Quality Assurance

Reference RoleProfile: `qa`.

QA starts after the implementation `all` join is satisfied.

Inputs may include:

- `BddSpecification`;
- `FunctionalSpecification`;
- `ImplementationResult[]`;
- validation/test/CI evidence;
- known limitations;
- waivers;
- change refs;
- Decisions/HumanInputs relevant to quality.

Expected reference-pack Artifact:

- `QAAssessment`.

QA is not synonymous with “run tests”. It evaluates behavior, evidence, limitations, configured validations and risk according to organization policy.

A single QA StageInstance may include multiple Executions (automated validation, QA agent, scripts, human interaction) without forcing each execution to become a separate Stage.

QA may use a broader ContextAccess policy than Developer because it correlates multiple units and evidence sources.

### QA traceability

The reference pack should be able to verify chains such as:

```text
Requirement
  ↓
ProductBreakdown Item
  ↓
Functional Rule
  ↓
BDD Scenario
  ↓
ImplementationUnit
  ↓
ImplementationResult
  ↓
QA Evidence
```

### QA gaps

QA may produce:

- `implementation_gap` scoped to one or multiple units;
- `functional_gap` when the configured behavior itself must be revised;
- `architecture_gap` when the root cause is upstream in solution architecture.

QA does not label every failure as a Developer bug.

A scoped implementation gap can re-run only affected units. After their new results, join/readiness is re-evaluated and QA runs again over updated evidence.

### qa-ready Gate

`QAAssessment.recommendation` does not authorize transition by itself.

The configured `qa-ready` Gate evaluates Artifact validity, applicable required validations/coverage, required gaps/limitations/waivers and any configured approval requirements.

Known limitations do not automatically mean FAIL.

`UNAVAILABLE` under `required_when_available` remains visible and QA may still pass if no policy blocks progression.

An explicitly required unavailable validation can produce `BLOCKED`.

---

## Delivery Readiness

Reference RoleProfile: `delivery`.

Expected reference-pack Artifact:

- `DeliveryReadiness`.

Delivery Readiness asks whether the Demand satisfies the organization-configured conditions to be considered ready for delivery/conclusion.

It is **not** synonymous with deployment.

It may verify:

- QA readiness;
- required artifacts;
- approvals;
- ArtifactPublications;
- delivery/release evidence;
- absence of active blockers;
- explicit known limitations and waivers.

### ArtifactPublication

A lifecycle may require publications such as Functional/Architecture/release documentation.

```text
Artifact
  ↓ ArtifactRenderProfile
Representation
  ↓ publication capability
ArtifactPublication
```

Destinations such as Confluence, GitHub Wiki, repository docs or SharePoint are bindings/configuration, not core semantics.

Required publication missing/failed may block; optional publication does not block by default.

### Human approval

Human approval participates only when configuration requires it.

Missing required approval produces `BLOCKED + PendingAction`; recording the Approval allows Gate re-evaluation.

`HumanInput != Decision != Approval` remains true.

### delivery-ready Gate and terminal

A configured composite Delivery Gate may combine QA readiness, required approvals, publications and absence of blockers.

When it passes:

```text
DeliveryReadiness valid
      ↓
delivery-ready PASS
      ↓
StageOutcome: completed
      ↓
TransitionResolver
      ↓
Lifecycle terminal: completed
```

In this reference lifecycle:

```text
completed = configured delivery readiness satisfied
```

It does **not** universally mean production deployment occurred.

Another lifecycle can add deployment/post-deployment stages before its terminal state.

Delivery v1 intentionally avoids becoming a generic technical backward router. Administrative/external prerequisites usually block; technical loops are preferably identified by QA unless a real organizational case requires additional Delivery transitions.

---

## ExecutionContextEnvelope

Every concrete Execution receives an immutable executor-independent Envelope built from governed state/context/policy.

Conceptually it includes:

- Demand/Lifecycle/Stage identity;
- RoleProfile;
- work objective and scope;
- ImplementationUnit when applicable;
- governed input Artifact refs;
- ContextView;
- effective permissions/constraints;
- CapabilityGrants;
- expected Artifact/result contracts;
- completion criteria;
- gap protocol;
- provenance and source State/input checksums.

Concrete executor/model/options remain outside the semantic Envelope and appear in Invocation/Receipt.

A required ContextNeed unresolved/unqueued without waiver does not silently reach the executor.

Secrets use handles/references, never plaintext in Envelope/Receipt.

---

## Gates, outcomes and transitions

The lifecycle preserves the approved separation:

```text
GateDefinition
      ↓
GateEvaluation
      ↓
StageOutcome
      ↓
TransitionResolver
      ↓
Transition
```

Gate outcomes:

```text
PASS
FAIL
NEEDS_REVISION
BLOCKED
```

Composite Gates support initially:

```text
all
any
at_least(N)
```

with deterministic aggregation, nested acyclic composition and no arbitrary Boolean expression DSL.

GateEvaluation never decides the next Stage; LifecycleDefinition + StageOutcome drive TransitionResolver.

Runtime safety invariants such as concurrency/version/source protection are not disableable organization Gates.

---

## Infrastructure through providers/bindings

The reference lifecycle may use Solr, LocalSemantic, GitHub, Jira/Azure Boards, Confluence, Codex, Copilot, Gemini, repository scripts, CI/CD, DOCX renderers, publication endpoints or organization-specific agents.

They participate through:

- Context Providers / KnowledgeSearchBackend;
- Capability / CapabilityBinding;
- ExecutionPolicy;
- Executor Adapter;
- ArtifactRenderProfile / ArtifactRenderer;
- ArtifactPublication;
- external source integrations.

They are not embedded in semantic Stage definitions.

The organizational process therefore remains valid when infrastructure or executor vendors change.

---

## Conceptual configuration skeleton

The following notation illustrates semantics and does not freeze final schema:

```yaml
id: new-project
version: 1

entry:
  artifacts:
    - contract: requirement-gathering@1
      required: true

stages:
  solution-definition:
    role: solution-architect
    execution_policy: solution-definition-default
    outputs:
      - product-breakdown@1
      - high-level-solution@1
    on:
      completed: functional-design

  functional-design:
    role: functional
    execution_policy: functional-default
    outputs:
      - functional-specification@1
      - bdd-specification@1
    on:
      completed: technical-discovery
      architecture_gap: solution-definition

  technical-discovery:
    role: technical-lead
    execution_policy: technical-discovery-default
    outputs:
      - technical-discovery@1
    creates:
      - implementation-units
    on:
      completed: implementation-design
      functional_gap: functional-design
      architecture_gap: solution-definition

  implementation-design:
    role: technical-lead
    execution_policy: implementation-design-default
    fan_out:
      by: implementation-units
    outputs:
      - implementation-unit-context@1
    join:
      mode: all
    on:
      completed: implementation
      functional_gap: functional-design
      architecture_gap: solution-definition

  implementation:
    role: developer
    execution_policy: developer-default
    fan_out:
      by: implementation-units
    join:
      mode: all
    validations:
      - capability: integration-tests
        policy: required_when_available
    on:
      completed: quality-assurance
      context_gap:
        stage: implementation-design
        preserve_scope: true

  quality-assurance:
    role: qa
    execution_policy: qa-default
    outputs:
      - qa-assessment@1
    on:
      completed: delivery-readiness
      implementation_gap:
        stage: implementation
        scope_strategy: affected_scopes
        max_uses: 2
      functional_gap: functional-design
      architecture_gap: solution-definition

  delivery-readiness:
    role: delivery
    execution_policy: delivery-default
    outputs:
      - delivery-readiness@1
    on:
      completed: done
```

Fields such as `creates`, `validations` and `on` in this illustrative excerpt express semantics conceptually. The frozen configuration syntax is the normalized lifecycle, stage and transition shape in the v1 schemas/reference pack.

---

## Engineering Harness

The lifecycle is implemented incrementally and proved with deterministic fake executors/providers whenever model intelligence is not necessary.

Mandatory scenario families include:

### Slice 0 — Minimal lifecycle skeleton

Using only deterministic fakes and fixtures, Slice 0 proves the minimum
semantic path:

```text
SourceArtifact
→ Demand
→ LifecycleInstance
→ StageInstance
→ Fake Execution
→ ExecutionResult
→ Artifact candidate
→ Artifact validation
→ GateEvaluation
→ StageOutcome
→ TransitionResolver
→ Domain Event
→ CanonicalDemandState
→ Replay
```

The fake Stage has no Solution Definition behavior or other organization
business logic. Replay consumes the persisted event and must not invoke the
fake executor, validation or transition effects again.

### Slice 01 — Entry + Solution Definition

- valid/invalid entry;
- Artifact correction;
- unresolved required ContextNeed;
- HumanInput resolution;
- ExecutionPolicy required/preferred/fallback behavior;
- deterministic replay.

### Slice 02 — Functional Design

- valid FS + BDD;
- local correction;
- BDD does not invent undefined behavior;
- traceability failure;
- architecture gap loop back to Solution Definition;
- replay of the loop.

### Slice 03 — Technical Discovery + Implementation Design

- canonicalize N ImplementationUnits;
- scoped fan-out;
- join `all`;
- functional/architecture gaps;
- context reuse before rediscovery;
- provider independence;
- replay.

### Slice 04 — Implementation

- strict/targeted Developer context;
- scoped context-gap loop;
- write-scope violation;
- workspace conflict serialization versus isolation;
- required validation FAIL → NEEDS_REVISION;
- integration validation PASS/FAIL/UNAVAILABLE/NOT_APPLICABLE semantics;
- `required_when_available` does not block on unavailable capability;
- stale/revalidation/compatible result handling;
- executor independence;
- replay.

### Slice 05 — QA + Delivery

- full happy path to `completed`;
- QA implementation gap for one/multiple units;
- functional/architecture gaps;
- unavailable required_when_available validation preserved as limitation;
- unavailable required validation blocks;
- waiver preserves missing evidence rather than inventing PASS;
- required ArtifactPublication block/re-evaluation;
- required Approval block/re-evaluation;
- historical QAAssessment/DeliveryReadiness preservation;
- full provenance explaining completion;
- full lifecycle deterministic replay.

Normative policy:

> No relevant new lifecycle semantic should enter without an Engineering Harness scenario proving its invariants.

Harness v1 uses existing test infrastructure (pytest/fixtures/builders/fakes) rather than inventing a new generic workflow-test DSL.

---

## Incremental implementation plan

The lifecycle must not be implemented as a big-bang rewrite.

0. **Slice 0 — minimum lifecycle skeleton:** validate the frozen v1 contracts/reference pack and prove one deterministic fake Stage end to end, including ExecutionResult, Artifact candidate validation, GateEvaluation, StageOutcome, transition, Demand-keyed event persistence, state projection and replay;
1. Slice 01 — Entry + Solution Definition;
2. Slice 02 — Functional Design;
3. Slice 03 — Technical Discovery + Implementation Design fan-out;
4. Slice 04 — Developer + scoped context gap + validation/source safety;
5. Slice 05 — QA + Delivery + lifecycle completion;
6. full end-to-end Harness over the integrated runtime.

Slice 0 is complete only when the minimum path above passes with deterministic fakes; replay by `demand_id` reproduces the same state without repeating execution effects; an existing run-scoped history can be migrated/upcast without losing checksums, receipts or correlation; and the reference-pack fixtures validate. It introduces no model, real provider or functional Solution Definition behavior. Slice 01 remains the first functional slice, not the first proof of lifecycle semantics.

Existing proven structures should evolve incrementally, especially:

- state/events/reducer/replay;
- EvidenceRequirement → ContextNeed evolution;
- ContextView/ContextProjector;
- execution/adapters/receipts;
- evidence/relationships.

---

## Non-goals

`new-project-v1` does not turn AgentsOrch into:

- generic DAG scheduler;
- distributed job platform;
- deployment engine;
- Kubernetes orchestrator;
- rollback engine;
- release train;
- cron scheduler;
- environment manager;
- generic CI/CD replacement;
- observability platform;
- arbitrary workflow expression DSL.

It can govern capabilities/bindings that integrate with those systems when lifecycle configuration requires them.

The design also does not freeze:

- organization artifact schemas beyond this versioned reference pack;
- corporate render profiles;
- concrete executor/model selections;
- provider-specific Solr/Jira/Confluence configuration;
- streaming Implementation release before all required unit contexts are ready.

---

## Consolidated invariants

1. `new-project-v1` is reference organization configuration, not core hardcoded process.
2. Concrete artifact types/schemas belong to organization configuration; generic Artifact mechanics belong to the core.
3. SourceArtifact originals remain authoritative; derived extraction preserves provenance and never silently replaces authority.
4. Entry validation is not a Stage.
5. ProductBreakdown remains an Artifact, not Stage/RoleProfile.
6. `BddSpecification` is separate from FunctionalSpecification and does not need to be Gherkin in the core.
7. Technical Discovery identifies/canonicalizes ImplementationUnits before fan-out.
8. `ImplementationUnit` is a runtime operational entity; `ImplementationUnitContext` is an organization-owned ArtifactContract.
9. Technical Discovery and Implementation Design are separate stages even with the same RoleProfile.
10. Fan-out StageInstances are scoped by ImplementationUnit.
11. Initial Implementation Design and Implementation joins use `all`.
12. Scope-preserving backward transitions can affect one/multiple units without restarting unrelated units.
13. Upstream functional/architecture changes may intentionally broaden scope.
14. Approved knowledge is reused before equivalent rediscovery.
15. Developer feature work uses governed technical handoff before broad rediscovery.
16. Restricted Developer context permits targeted/local reasoning; it is not absence of intelligence.
17. ExecutionPolicy governs allowed/preferred/required bindings; lifecycle does not hardcode executor vendors.
18. ExecutionContextEnvelope remains executor-independent.
19. Mutable executions identify source/workspace and base revision.
20. Fan-out never authorizes silent concurrent mutation; conflicting writes require isolation or serialization.
21. Code remains in its source of truth; CanonicalDemandState/ImplementationResult reference changes rather than duplicating source by default.
22. `ExecutionResult != ImplementationResult`.
23. Runtime imposes no universal unit/integration/e2e test requirement.
24. Validation requirement/applicability is organization-owned policy.
25. `PASS`, `FAIL`, `UNAVAILABLE`, `NOT_APPLICABLE` remain distinct.
26. `required_when_available` records unavailable capability without blocking solely for absence.
27. Waiver never converts missing evidence into fake PASS.
28. Correctable implementation/Artifact/validation issues use bounded correction; no unbounded retries.
29. Policy violation is distinct from ordinary correction.
30. Result compatibility considers relevant State/input/context/artifact/policy/source revisions; global state-version change alone does not make a result stale.
31. Results can be `compatible`, `requires_revalidation` or `stale`.
32. QA is not synonymous with running tests and may aggregate multiple Executions/evidence sources.
33. QA recommendation does not replace GateEvaluation.
34. QA may route implementation gaps to one/multiple units and functional/architecture gaps upstream.
35. Known limitation does not automatically mean FAIL.
36. HumanInput, Decision and Approval remain distinct.
37. ArtifactPublication and Human Approval block only when configured as requirements.
38. Delivery Readiness is distinct from deployment.
39. `completed` means the configured lifecycle terminal was reached; it does not universally mean production deployment.
40. GateDefinition configuration is distinct from GateEvaluation runtime result.
41. GateEvaluation does not choose the next Stage; StageOutcome + LifecycleDefinition drive TransitionResolver.
42. Composite Gate v1 supports `all`, `any`, `at_least(N)`, nested acyclic composition and deterministic aggregation.
43. Runtime safety invariants are not disableable organization Gates.
44. Lifecycle/correction loops preserve causal history; they do not rollback history.
45. Every important lifecycle semantic is proved through Engineering Harness scenarios.
46. Replay of the same event history must reproduce the same CanonicalDemandState checksum.
47. The implementation evolves existing proven structures incrementally rather than rewriting the runtime wholesale.
48. `ImplementationUnit.depends_on` is informational/traceability metadata in v1; it does not create scheduling, automatic ordering or DAG semantics.
49. Demand is the persistent aggregate and event-stream key; Run is a correlated execution session/attempt, not the lifecycle aggregate.

## Derived slice implementation guidance

The following files derive implementation and Harness scenarios from this lifecycle:

- `new-project-v1-slice-01-solution-definition.md`;
- `new-project-v1-slice-02-functional-design.md`;
- `new-project-v1-slice-03-technical-discovery.md`;
- `new-project-v1-slice-04-implementation.md`;
- `new-project-v1-slice-05-quality-delivery.md`.

When this consolidated document and a slice differ, this document, canonical architecture documents, frozen schemas and ADRs take precedence. A slice must be corrected; it cannot create competing normative semantics.
