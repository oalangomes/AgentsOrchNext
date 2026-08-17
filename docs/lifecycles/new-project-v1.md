# new-project-v1

## Status

Approved conceptual lifecycle skeleton. This document is intentionally configuration-oriented and does not yet freeze the final runtime schema.

## Purpose

`new-project-v1` is the first concrete lifecycle configuration used to prove the governed engineering runtime end to end.

It starts from a governed `RequirementGathering` SourceArtifact and matures a Demand through solution definition, functional design, technical discovery, implementation-unit design, implementation, quality assurance and delivery readiness while preserving artifacts, context, gaps, gates, scoped loops, provenance and causal history.

The goal is not to introduce new core primitives. The lifecycle exists to exercise the primitives already approved.

## Entry contract

The lifecycle requires a governed `RequirementGathering` SourceArtifact with source identity, revision/checksum and provenance.

Structured extraction may be produced as a derived Artifact, but it never silently replaces the original source.

If the required source artifact is missing, implementation work must not begin. The runtime may represent the missing prerequisite through a PendingAction/Blocker according to policy.

## Lifecycle shape

```text
RequirementGathering
    SourceArtifact
         |
         v
Solution Definition
         |
         +--> ProductBreakdown
         +--> HighLevelSolution
         |
         v
Functional Design
         |
         +--> FunctionalSpecification
         +--> BddSpecification
         |
         v
Technical Discovery
         |
         +--> TechnicalDiscovery
         +--> ImplementationUnit[]
         |
         v
Implementation Design
    fan-out by ImplementationUnit
         |
         +--> ImplementationUnitContext[]
         |
       join: all
         |
         v
Implementation
    fan-out by ImplementationUnit
         |
         +--> ImplementationResult[]
         |
       join: all
         |
         v
Quality Assurance
         |
         +--> QAAssessment
         |
         v
Delivery Readiness
         |
         +--> DeliveryReadiness
         |
         v
      COMPLETED
```

Stage names in this lifecycle are organizational configuration, not universal runtime primitives.

## Solution Definition

RoleProfile: `solution-architect`.

Inputs may include:

- RequirementGathering;
- current CanonicalDemandState;
- governed organizational knowledge required by ContextNeed derivation.

Expected Artifacts:

- `ProductBreakdown`;
- `HighLevelSolution`.

`ProductBreakdown` remains an Artifact, not a StageDefinition or RoleProfile.

The ArtifactContracts may represent organization-specific concerns such as system/domain impacts, architectural assumptions, DAS/C1/C2 requirements or other required solution criteria. These concerns belong to configuration/contracts, not hardcoded core behavior.

A solution-definition completion gate may compose Artifact validation and any explicit approvals required by organizational policy.

## Functional Design

RoleProfile: `functional`.

Inputs:

- RequirementGathering;
- ProductBreakdown;
- HighLevelSolution.

Expected Artifacts:

- `FunctionalSpecification`;
- `BddSpecification`.

In this lifecycle configuration, Functional may be the initial producer of BddSpecification. This is not a universal AgentsOrch rule; another lifecycle may assign BDD creation differently.

The functional gate may require valid traceability from requirement/business rule to observable BDD behavior.

## Technical Discovery

RoleProfile: `technical-lead`.

Technical Discovery answers which concrete implementation boundaries are affected and how they relate.

Expected Artifact:

- `TechnicalDiscovery`.

`TechnicalDiscovery` may contain or reference:

- affected domains/systems;
- architectural constraints;
- identified implementation units;
- cross-unit dependencies;
- integration points;
- relevant existing patterns;
- technical risks;
- functional/architecture gaps;
- supporting evidence.

A successful TechnicalDiscovery identifies `ImplementationUnit[]`, which become first-class operational entities in CanonicalDemandState.

The separation is normative for this lifecycle:

```text
Technical Discovery
  -> identifies ImplementationUnit[]

Implementation Design
  -> creates ImplementationUnitContext per unit
```

Discovery and per-unit design are not collapsed into one StageInstance.

Possible semantic outcomes include:

- `completed`;
- `functional_gap` -> Functional Design;
- `architecture_gap` -> Solution Definition.

Loops evolve state and artifacts; they do not roll back history.

## Implementation Design

RoleProfile: `technical-lead`.

This stage fans out by the ImplementationUnits produced by TechnicalDiscovery.

Each StageInstance is scoped to one ImplementationUnit and produces one governed `ImplementationUnitContext` for that unit.

The scope is conceptually:

```text
stage: implementation-design
implementation_unit_ref: <unit>
```

The concrete schema notation remains an implementation detail.

A unit context can use FunctionalSpecification, BddSpecification, TechnicalDiscovery, current State and ContextNeeds relevant to that unit.

The initial join policy is `all`: all required ImplementationUnitContext artifacts must be ready before the lifecycle releases the implementation fan-out. Streaming release of individual units is intentionally deferred until the simpler semantics are proven.

A context/functional/architecture gap remains structured and routed by lifecycle policy.

## Implementation

RoleProfile: `developer`.

The stage fans out by the same ImplementationUnits.

Each Developer StageInstance consumes its corresponding approved `ImplementationUnitContext` plus relevant BddSpecification and projected ContextView.

For a mature feature flow, the default effective context access is expected to be restrictive rather than broad rediscovery.

The Developer does not receive all TechnicalDiscovery material by default. Cross-unit information required for correct implementation should be represented/referenced by the relevant ImplementationUnitContext and ContextView.

If a Developer raises a `context_gap`, the lifecycle can return only that unit to `implementation-design`, preserving scope:

```text
implementation/<unit>
  -> context_gap
  -> implementation-design/<same unit>
  -> ImplementationUnitContext new version
  -> implementation/<same unit>
```

Other implementation units are not automatically restarted.

## Scoped transitions

A StageOutcome with an identifiable ImplementationUnit scope may create a target StageInstance with the same scope when the configured transition is scope-preserving.

Example:

```text
implementation/checkout-api
  -> context_gap
  -> implementation-design/checkout-api
```

A transition to an upstream global concern, such as `functional_gap` or `architecture_gap`, may intentionally drop local scope because the resulting change can affect multiple units.

Scope preservation is lifecycle semantics expressed by configuration; it is not delegated to the executor.

## Quality Assurance

RoleProfile: `qa`.

QA starts after the implementation fan-out satisfies its initial `all` join.

Inputs may include:

- BddSpecification;
- FunctionalSpecification;
- ImplementationResult[];
- test/CI evidence;
- known gaps, waivers and assumptions relevant to quality.

Expected Artifact:

- `QAAssessment`.

QA may evaluate observable behavior, BDD coverage, implementation evidence, regressions and known context limitations.

A scoped implementation defect may route back only to the affected ImplementationUnit, followed by a new QA StageInstance after the required implementation work is completed.

A functional gap may route to Functional Design when the problem is upstream rather than implementation-local.

## Delivery Readiness

RoleProfile: `delivery`.

Expected Artifact:

- `DeliveryReadiness`.

Detailed delivery/release semantics are intentionally deferred. The stage exists in the skeleton so the lifecycle has an explicit governed transition from quality evidence to completion rather than treating QA success as deployment/release success.

Possible concerns include approved QA, required publications, approvals, blockers and release/change evidence, when required by organizational configuration.

## ExecutionPolicy

Each executable StageDefinition may reference an `ExecutionPolicy` owned by organizational configuration.

`ExecutionPolicy` governs how the runtime may select the concrete execution mechanism without embedding vendor/tool identity into lifecycle semantics.

It may express three useful levels of organizational control:

1. **required binding** — one specific binding/agent/automation is mandatory and the stage blocks when it is unavailable;
2. **preferred with fallback** — one or more preferred bindings are tried/selected before explicitly allowed fallbacks;
3. **capability-based selection** — any allowed binding satisfying required capabilities may be selected by runtime/UX policy.

Conceptually:

```yaml
stages:
  technical-discovery:
    role: technical-lead
    execution_policy: technical-discovery-default

  implementation:
    role: developer
    execution_policy: developer-default
```

Separate organizational configuration may conceptually define:

```yaml
execution_policies:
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

The exact schema remains unfrozen.

`ExecutionPolicy` is distinct from `ExecutionContextEnvelope`:

```text
StageDefinition
   |                    
   +--> semantic work requirements
   |
   +--> ExecutionPolicy
           -> binding selection constraints/preferences

Stage + State + Context + effective policies
   -> ExecutionContextEnvelope

ExecutionContextEnvelope + selected binding
   -> Invocation
```

The Envelope remains executor-independent. Executor/model/provider-specific options remain invocation/binding concerns.

## Infrastructure is integrated through bindings/providers

The lifecycle may use Solr, Codex, Copilot, Gemini, Jira/Azure Boards, Confluence, repository scripts, CI/CD, DOCX renderers or organization-specific capabilities.

These are not forbidden. They are intentionally not embedded in the semantic definition of `new-project-v1`.

They participate through mechanisms such as:

- Context Providers / KnowledgeSearchBackend;
- Capability / CapabilityBinding;
- ExecutionPolicy;
- Executor Adapter;
- ArtifactRenderProfile / ArtifactRenderer;
- ArtifactPublication;
- external source integrations.

The same lifecycle semantics should therefore survive replacement of infrastructure or executor vendor.

## Conceptual skeleton

The following is explanatory notation, not a frozen runtime schema:

```yaml
id: new-project
version: 1

entry:
  requires:
    - requirement-gathering

stages:
  solution-definition:
    role: solution-architect
    execution_policy: solution-definition-default
    outputs:
      - product-breakdown
      - high-level-solution
    on:
      completed: functional-design

  functional-design:
    role: functional
    execution_policy: functional-default
    inputs:
      - product-breakdown
      - high-level-solution
    outputs:
      - functional-specification
      - bdd-specification
    on:
      completed: technical-discovery
      architecture_gap: solution-definition

  technical-discovery:
    role: technical-lead
    execution_policy: technical-discovery-default
    outputs:
      - technical-discovery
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
      - implementation-unit-context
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
    inputs:
      - implementation-unit-context
      - bdd-specification
    join:
      mode: all
    on:
      completed: quality-assurance
      context_gap:
        stage: implementation-design
        preserve_scope: true

  quality-assurance:
    role: qa
    execution_policy: qa-default
    inputs:
      - implementation-results
      - bdd-specification
    outputs:
      - qa-assessment
    on:
      completed: delivery-readiness
      implementation_gap:
        stage: implementation
        preserve_scope: true
      functional_gap: functional-design

  delivery-readiness:
    role: delivery
    execution_policy: delivery-default
    inputs:
      - qa-assessment
    outputs:
      - delivery-readiness
    on:
      completed: done
```

`creates`, `preserve_scope`, `on` and other notation above illustrate required semantics and do not freeze the concrete configuration format.

## Initial Engineering Harness scenarios

Before using a real LLM executor, the lifecycle must be proven with deterministic fake executors.

### Happy path

RequirementGathering -> Solution Definition -> Functional Design -> Technical Discovery -> N ImplementationUnits -> N ImplementationUnitContexts -> N ImplementationResults -> QA -> Delivery -> completed.

Assertions include monotonic state versioning, artifact preservation, correct fan-out count, correct joins, correct scopes, gate causality and deterministic replay.

### Functional gap loop

TechnicalDiscovery reports functional_gap -> Functional Design produces a new FunctionalSpecification -> Technical Discovery runs again over evolved state.

### Developer context gap

Implementation for Unit A reports context_gap -> only Implementation Design for Unit A runs again -> new ImplementationUnitContext supersedes the previous version -> Unit A implementation resumes without automatically restarting Unit B.

### QA scoped implementation gap

QA identifies implementation_gap scoped to Unit B -> Unit B implementation runs again -> QA runs again over the updated implementation evidence.

## Incremental delivery plan

The lifecycle should not be implemented in one big-bang change.

1. lifecycle skeleton + harness contract;
2. entry + Solution Definition;
3. Functional Design;
4. Technical Discovery + Implementation Design fan-out;
5. Developer + scoped context-gap loop;
6. QA + Delivery + backward scoped transitions.

Each slice must prove the required runtime semantics before the next slice is added.

## Non-goals

This document does not freeze:

- the final lifecycle YAML/JSON schema;
- concrete executor/model selections;
- Solr/Jira/Confluence configuration;
- concrete Artifact schemas;
- concrete corporate RenderProfiles;
- deployment/release implementation;
- a generic workflow DSL;
- streaming implementation release before all ImplementationUnitContexts are ready.

## Invariants

1. `new-project-v1` is organizational lifecycle configuration, not core hardcoded process.
2. RequirementGathering remains an authoritative SourceArtifact reference; derived extraction does not replace it silently.
3. ProductBreakdown remains an Artifact.
4. Technical Discovery identifies ImplementationUnits; Implementation Design produces ImplementationUnitContext per unit.
5. ImplementationUnit is an operational entity; ImplementationUnitContext is an Artifact.
6. Initial fan-out joins use `all` for deterministic v1 semantics.
7. Scope-preserving backward transitions may affect one ImplementationUnit without restarting unrelated units.
8. Upstream functional/architecture loops may intentionally broaden scope.
9. Developer feature work reuses governed technical handoff before broad rediscovery.
10. QA may consume known waivers/assumptions as explicit quality risk context.
11. Delivery Readiness is distinct from QA success.
12. StageDefinition may reference ExecutionPolicy; lifecycle does not embed concrete vendor/tool bindings in semantic work definitions.
13. ExecutionPolicy can require, prefer/fallback or capability-select execution bindings according to organization policy.
14. ExecutionPolicy != ExecutionContextEnvelope.
15. Concrete Solr/Codex/Copilot/Jira/Confluence/render/publish mechanisms enter through providers, capabilities, policies and bindings rather than hardcoded lifecycle semantics.
16. The first lifecycle is proven with deterministic Engineering Harness scenarios before depending on real model behavior.
17. Implementation proceeds incrementally; each added stage must prove the already-approved invariants.
