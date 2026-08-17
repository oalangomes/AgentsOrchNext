# ADR 0011: LifecycleDefinition semantics

## Status

Accepted.

## Context

After formalizing the governed engineering runtime thesis and canonical vocabulary, AgentsOrchNext needs a lifecycle contract that represents organizational engineering processes without coupling them to agents, models, executors or a general-purpose workflow engine.

The runtime already has governed state, events/replay, context projection, knowledge retrieval abstractions and executor adapters. The next architectural boundary is how a `Demand` progresses through configured organizational work while preserving artifacts, gaps, blockers, decisions and audit history.

## Decision

AgentsOrch owns the semantic contract of an engineering lifecycle through versioned `LifecycleDefinition`s.

A `LifecycleDefinition` describes stages, transitions, entry requirements, gates, terminal outcomes and lifecycle-level policies. Each `Demand` runs a specific version as a `LifecycleInstance`.

`StageDefinition` describes a governable unit of progress. `StageInstance` represents a concrete occurrence of that stage for a lifecycle instance and enables fan-out without inventing new stage types.

The following rules are normative:

- a Demand is bound to a specific lifecycle version unless an explicit governed migration occurs;
- Stage is not RoleProfile, agent, executor or model call;
- one StageInstance may contain multiple Executions;
- one stage may produce multiple Artifacts;
- executor success does not imply stage completion;
- validation and gates determine whether a stage can transition;
- Gap is not failure;
- Blocker pauses progress without necessarily terminating the Demand;
- HumanInput, Decision and Approval remain distinct concepts;
- local Artifact correction loops are different from lifecycle loops;
- executor retries are not lifecycle transitions;
- lifecycle loops preserve history and create new state/artifact versions instead of rolling history back;
- fan-out creates StageInstances; joins are explicit and start with a conservative `all` policy;
- Technical Design fan-out may be based on identified `ImplementationUnit`s and produce one `ImplementationUnitContext` per unit without assuming repository boundaries;
- named policies/conditions are preferred over arbitrary expression DSLs;
- lifecycle semantics do not assume AI and do not belong to the executor.

## Workflow-engine boundary

AgentsOrch does not need to implement a general-purpose DAG scheduler, distributed queue, cron engine, distributed transaction coordinator, arbitrary expression language, visual workflow runtime or generic durable job platform merely to support engineering lifecycles.

If stronger workflow mechanics are required later, AgentsOrch can preserve lifecycle semantics while delegating mechanics through a replaceable execution/runtime boundary.

## Consequences

- organizational engineering processes remain declarative configuration;
- runtime state is separated from lifecycle and stage definitions;
- fan-out across services, frontends, integrations, libraries, repositories or other ImplementationUnits can be represented safely;
- gaps and human interventions become governed behavior instead of hidden prompt logic;
- existing events/replay capabilities can preserve all lifecycle attempts and superseded artifacts;
- future integration with an external workflow engine remains possible without changing the product thesis.

## Reference

The normative semantic details and examples are maintained in `docs/lifecycle-definition.md`.
