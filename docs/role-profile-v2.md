# RoleProfile v2

## Definition

`RoleProfile` is a declarative, versioned definition of the stable responsibilities, knowledge preferences, context behavior, and default operating boundaries of an organizational function.

It is independent of a specific stage, demand, agent, model, or executor.

```text
RoleProfile
  != Agent
  != Executor
  != StageDefinition
  != Prompt
```

## Purpose

A RoleProfile answers:

> How should someone exercising this function work inside AgentsOrch?

It does not answer:

> What must be done for this specific demand right now?

That belongs to lifecycle/stage contracts, current demand state, ContextNeed, ArtifactContract, and runtime policies.

## Composition

```text
RoleProfile
    +
StageDefinition
    +
CanonicalDemandState
    +
ContextNeed
    +
ArtifactContract
    +
Runtime Policies
    -> ExecutionContextEnvelope
```

The RoleProfile contributes stable semantics and defaults. It must not become a hidden prompt containing demand-specific execution state.

## Canonical concerns owned by RoleProfile

### Identity and version

A profile has a stable id and version.

```yaml
id: technical-lead
version: 1
```

Executions and receipts must record the exact profile version used.

### Purpose

The stable mission of the role.

Example for `technical-lead`:

> Transform functional requirements and architectural decisions into implementable technical context, identifying implementation units, contracts, dependencies, risks, and gaps.

### Responsibilities

Stable responsibilities of the organizational function.

Examples for `technical-lead`:

- perform technical discovery;
- identify ImplementationUnits;
- locate existing patterns;
- map dependencies;
- identify impacted contracts;
- identify technical risks;
- raise governed gaps when upstream information is insufficient.

Examples for `developer`:

- implement approved technical context;
- preserve existing contracts and patterns;
- produce required automated tests;
- report `context_gap` when required context is insufficient;
- not silently replace upstream decisions.

### KnowledgePreferences

A profile may express which knowledge types are generally relevant for that function.

Examples:

```yaml
knowledge_preferences:
  - architecture-decisions
  - source-code
  - api-contracts
  - repository-patterns
  - dependencies
  - tests
```

A preference is not a ContextNeed. ContextNeed determines what knowledge is actually missing for a concrete execution.

### AuthorityPreferences

A profile may express general source-authority preferences, for example preferring approved architecture over informal notes or source at the target revision over generated documentation.

Authority is still governed by resolver/runtime policy. A RoleProfile does not unilaterally declare truth.

### Discovery defaults

A profile may define a default discovery mode:

- `none`
- `restricted`
- `guided`
- `exploratory`

Semantics:

- `none`: no discovery is expected;
- `restricted`: navigation is limited to explicit references and directly related context;
- `guided`: discovery may satisfy governed ContextNeeds using allowed knowledge sources/capabilities;
- `exploratory`: discovery may expand when discovery itself is part of the problem, such as incident or bug investigation.

A stage or higher-level policy may restrict the profile default.

### Default permissions

A profile may define default operating boundaries such as:

- source read;
- workspace write;
- test execution;
- build execution;
- network access;
- artifact creation;
- request human input;
- request human decision.

Concrete paths, repository-specific write targets, and demand-specific permissions do not belong in the RoleProfile.

### Context defaults

A profile may define default context budget and projection preferences.

Examples of projection preferences for a Developer:

- change targets;
- contracts;
- patterns;
- tests;
- constraints;
- direct dependencies.

Examples for a Technical Lead:

- architecture;
- repository structure;
- cross-repository relationships;
- contracts;
- patterns;
- historical decisions.

The final context budget and ContextView are computed at runtime.

### Capability preferences

A RoleProfile may declare semantic capabilities that are commonly compatible or useful for the function, such as:

- source-inspection;
- code-editing;
- test-execution;
- architecture-analysis.

A concrete stage/task requires capabilities. CapabilityBinding resolves those requirements to existing implementations such as scripts, skills, agents, workflows, or tools.

### Human interaction behavior

A profile may declare whether the role may request HumanInput or HumanDecision. This does not create approval gates by itself. LifecycleDefinition owns process-level approval requirements.

### Gap reporting

A profile may declare gap types that the role is allowed to raise, for example:

```yaml
gaps:
  may_raise:
    - functional_gap
    - architecture_gap
    - context_gap
```

RoleProfile declares what the role may detect/report. LifecycleDefinition declares what happens after the gap is produced.

### Generic execution guidance

A RoleProfile may include stable, executor-independent behavior guidance, for example:

- prefer existing repository patterns;
- preserve upstream decisions;
- report gaps explicitly instead of silently inventing missing context.

RoleProfile is still not a prompt. These semantics may later be rendered into an executor-specific instruction inside the ExecutionContextEnvelope.

## Precedence and restriction

Profile values are defaults and preferences, not unconditional authority.

The restriction order is:

```text
Organization Policy
    -> Lifecycle Policy
        -> Stage Policy
            -> RoleProfile defaults
```

A lower layer cannot expand a permission restricted by a higher layer.

Example:

```text
RoleProfile Developer discovery = guided
Stage implementation discovery = restricted
Effective discovery = restricted
```

## Concerns that do not belong to RoleProfile

### Concrete inputs

Concrete stage inputs belong to StageDefinition.

A `technical-lead` role can participate in different lifecycles and consume different artifacts. Therefore `functional-specification` must not be hardcoded as a RoleProfile input.

### Concrete outputs

Concrete outputs belong to StageDefinition + ArtifactContract.

The Technical Lead role can produce different artifacts depending on lifecycle/stage semantics.

### Specific EvidenceRequirements

General evidence behavior may belong to the RoleProfile. Demand-specific evidence requirements belong to ContextNeed and/or ArtifactContract.

### Concrete providers

A profile should depend on knowledge semantics, not infrastructure, whenever possible.

```text
Technical Lead requires source-code knowledge
not
Technical Lead requires Solr
```

The runtime resolves available providers such as Solr, LocalSemantic, GitHub, Confluence, or future sources.

### Executor/model binding

RoleProfile does not select Codex, Copilot, Gemini, or any other executor/model. That belongs to binding/execution policy.

### Lifecycle transitions

RoleProfile never owns transitions.

Invalid:

```yaml
technical-lead:
  functional_gap:
    go_to: functional-design
```

Correct ownership:

```text
RoleProfile: may raise functional_gap
LifecycleDefinition: functional_gap -> functional-design
```

## No RoleProfileInstance in v1

A separate mutable `RoleProfileInstance` is not currently needed.

The runtime references a versioned RoleProfile. Actor identity, executor, model, and concrete execution metadata belong to Execution and Receipt.

## No inheritance in v1

Profile inheritance/composition is intentionally deferred. Profiles remain explicit and independent until real duplication demonstrates a need for inheritance, traits, or composition.

## Migration rule for the current developer profile

Existing profile concerns should be separated as follows:

| Existing/conceptual content | Canonical owner |
| --- | --- |
| purpose | RoleProfile |
| responsibilities | RoleProfile |
| knowledge types | RoleProfile |
| authority preferences | RoleProfile |
| generic permissions | RoleProfile |
| default context budget | RoleProfile |
| projection preferences | RoleProfile |
| generic guidance | RoleProfile |
| demand-specific objective | Stage/Execution |
| concrete inputs | StageDefinition |
| concrete outputs | StageDefinition |
| artifact schema | ArtifactContract |
| specific EvidenceRequirement | ContextNeed / ArtifactContract |
| concrete provider | runtime/provider resolution |
| concrete paths | ExecutionContextEnvelope |
| model/executor | binding/execution policy |
| transition | LifecycleDefinition |

## Invariants

1. RoleProfile represents an organizational function, not a task.
2. RoleProfile is not an Agent.
3. RoleProfile is not an Executor.
4. RoleProfile is not a StageDefinition.
5. RoleProfile owns no lifecycle transitions.
6. RoleProfile does not define ArtifactContracts.
7. Concrete inputs and outputs belong to StageDefinition.
8. Specific EvidenceRequirements belong to ContextNeed and/or ArtifactContract.
9. RoleProfile may define knowledge and authority preferences.
10. RoleProfile may define discovery, permission, context-budget, and projection defaults.
11. Higher-level policies may restrict RoleProfile defaults.
12. RoleProfile should depend on knowledge semantics rather than concrete providers whenever possible.
13. RoleProfile contains no model/executor binding.
14. RoleProfile may declare gaps it may raise; LifecycleDefinition owns their consequences.
15. RoleProfile is versioned.
16. Profile inheritance is out of scope for v1 without proven need.
17. No RoleProfileInstance is required for v1.
18. RoleProfile is semantic; prompts are later representations of the effective execution contract.
