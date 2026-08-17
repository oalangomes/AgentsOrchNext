# ADR 0018: new-project-v1 and organizational ExecutionPolicy

## Status

Accepted.

## Context

The architectural foundations through Gates/loops/Engineering Harness are now defined. The next step is to stop expanding primitives and prove the model through a real lifecycle.

The first lifecycle must reflect a realistic new-project engineering flow while preserving the separation between organizational process semantics and replaceable infrastructure/execution technology.

Two concrete needs must be represented:

1. technical discovery must identify implementation boundaries before per-unit technical context can fan out deterministically;
2. the organization must be able to choose which agents, skills, executors or automations may perform each stage without coupling the lifecycle itself to Codex, Copilot, Gemini or another specific vendor.

## Decision

AgentsOrch adopts `new-project-v1` as the first concrete lifecycle used to prove the governed runtime end to end.

Its initial shape is:

```text
RequirementGathering SourceArtifact
  -> Solution Definition
  -> Functional Design
  -> Technical Discovery
  -> Implementation Design (fan-out by ImplementationUnit)
  -> Implementation (fan-out by ImplementationUnit)
  -> Quality Assurance
  -> Delivery Readiness
  -> completed
```

The stage names and artifact set belong to lifecycle configuration and are not universal core stages.

### Technical Discovery and Implementation Design are separate

`TechnicalDiscovery` is a first-class Artifact that explains which `ImplementationUnit`s were identified, why they are affected and how they relate.

`ImplementationUnit` becomes a first-class operational entity in CanonicalDemandState.

`Implementation Design` then fans out by those units and creates one `ImplementationUnitContext` per unit.

This separation avoids a stage discovering an unknown fan-out set and simultaneously creating child work whose scope did not exist when the stage began.

### Scoped backward transitions

A StageOutcome scoped to an ImplementationUnit may route only that unit to a previous per-unit stage when the lifecycle marks the transition as scope-preserving.

For example:

```text
implementation/unit-a
  -> context_gap
  -> implementation-design/unit-a
```

Unrelated units are not automatically restarted.

Upstream functional or architecture gaps may intentionally broaden scope because new global artifacts can affect multiple units.

### Initial joins

The first lifecycle uses `all` joins for Implementation Design and Implementation fan-outs. Streaming release of a unit as soon as its technical context becomes ready is deferred until deterministic v1 behavior is proven.

### ExecutionPolicy

Each executable StageDefinition may reference an organization-owned `ExecutionPolicy`.

`ExecutionPolicy` defines constraints/preferences for selecting a concrete execution binding while keeping the `ExecutionContextEnvelope` executor-independent.

It supports three semantic control modes:

- required binding: a specific binding is mandatory;
- preferred with fallback: preferred bindings are selected before explicitly allowed fallbacks;
- capability-based selection: any allowed binding satisfying required capabilities may be selected according to runtime/UX policy.

The concrete schema remains unfrozen, but lifecycle semantics may reference the policy by id.

`ExecutionPolicy` is distinct from:

- `RoleProfile`, which describes the organizational function;
- `ExecutionContextEnvelope`, which describes one concrete work contract;
- `CapabilityBinding`, which maps semantic capability to implementation;
- `Executor`, which performs the work;
- `Adapter`, which translates the envelope/invocation to a concrete executor surface.

Conceptually:

```text
StageDefinition
  -> ExecutionPolicy
       -> allowed/preferred/required binding selection

Stage + State + Context + effective policies
  -> ExecutionContextEnvelope

ExecutionContextEnvelope + selected binding
  -> Invocation
```

### Replaceable infrastructure remains outside lifecycle semantics

`new-project-v1` may use Solr, Codex, Copilot, Gemini, Jira/Azure Boards, Confluence, repository scripts, CI/CD, artifact renderers or other tooling.

These participate through providers, capabilities, ExecutionPolicy, CapabilityBinding, adapters and publication/rendering configuration rather than being hardcoded into stage semantics.

Organization-specific requirements such as DAS/C1/C2 may be required by ArtifactContracts, ContextNeeds, Stage/Gate configuration or policy without becoming hardcoded AgentsOrch behavior.

### Incremental implementation

The lifecycle is implemented in slices:

1. skeleton + Engineering Harness contract;
2. entry + Solution Definition;
3. Functional Design;
4. Technical Discovery + Implementation Design fan-out;
5. Developer implementation + scoped context-gap loop;
6. QA + Delivery + backward scoped transitions.

Real-model execution is not required to prove lifecycle mechanics. Fake executors should be used by the Engineering Harness whenever intelligence is not part of the behavior under test.

## Consequences

The first lifecycle now exercises the previously approved concepts instead of introducing another abstract layer.

The separation between Technical Discovery and Implementation Design gives deterministic provenance to ImplementationUnit fan-out and validates that one RoleProfile can participate in multiple stages with different work contracts.

ExecutionPolicy gives the organization explicit control over which agents/skills/executors are mandatory, preferred or allowed while preserving executor independence of lifecycle semantics and ExecutionContextEnvelope.

Scoped transitions allow a context or implementation problem in one unit to be corrected without unnecessarily restarting unrelated units.

The runtime and Engineering Harness must support lifecycle causality, scoped StageInstances, joins, immutable artifacts, supersession, gates and deterministic replay before the complete lifecycle depends on real executors.

## Non-goals

This ADR did not originally freeze serialized contracts. The minimum lifecycle and `ExecutionPolicy` v1 shapes are now frozen by `docs/schemas/v1/`, and the concrete reference artifact schemas live in `docs/reference-packs/new-project-v1/`. Corporate tool bindings, deployment process, streaming fan-out release and vendor-specific executor selection algorithms remain out of scope.

It also does not introduce an agent-centric ownership model. Agents and skills remain replaceable bindings/capabilities governed by the lifecycle.
