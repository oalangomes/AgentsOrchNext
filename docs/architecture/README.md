# Architecture diagrams

This directory contains the visual architecture views for AgentsOrch.

The diagrams are **derived representations** of the normative architecture already defined by the canonical documents and ADRs. They do not introduce new runtime semantics.

## Authority and precedence

If a diagram and a normative contract diverge, the normative contract/ADR takes precedence until the diagram is corrected.

The main source documents for these views are:

- [`../product-thesis.md`](../product-thesis.md)
- [`../lifecycle-definition.md`](../lifecycle-definition.md)
- [`../canonical-demand-state.md`](../canonical-demand-state.md)
- [`../context-need.md`](../context-need.md)
- [`../execution-context-envelope.md`](../execution-context-envelope.md)
- [`../gates-loops-engineering-harness.md`](../gates-loops-engineering-harness.md)
- [`../lifecycles/new-project-v1.md`](../lifecycles/new-project-v1.md)

## Diagram set

1. [`01-system-context.puml`](plantuml/01-system-context.puml) — AgentsOrch in relation to the engineering organization, UX integrations, knowledge sources, executors and publication destinations.
2. [`02-runtime-architecture.puml`](plantuml/02-runtime-architecture.puml) — configuration plane, runtime engines and infrastructure boundaries.
3. [`03-context-resolution.puml`](plantuml/03-context-resolution.puml) — ContextNeed-driven, reuse-first, provider-independent context resolution.
4. [`04-execution-contract.puml`](plantuml/04-execution-contract.puml) — ExecutionPolicy, CapabilityBinding, ExecutionContextEnvelope, adapter and executor boundary.
5. [`05-new-project-v1-lifecycle.puml`](plantuml/05-new-project-v1-lifecycle.puml) — reference lifecycle, fan-out/join and governed backward loops.
6. [`06-state-events-replay.puml`](plantuml/06-state-events-replay.puml) — event history, reducer, CanonicalDemandState and replay semantics.
7. [`07-demand-execution-sequence.puml`](plantuml/07-demand-execution-sequence.puml) — end-to-end sequence for one governed execution and stage progression.

## Modeling rule

The PlantUML sources intentionally use only built-in PlantUML elements. No external C4 library is required to render them.

The diagrams distinguish three different kinds of information:

- **runtime semantics** — canonical concepts owned by AgentsOrch;
- **organization configuration** — lifecycle, roles, contracts, policies and bindings configured by an organization;
- **infrastructure/bindings** — replaceable providers, adapters, executors, renderers and publication targets.

Concrete organization artifact names shown in `new-project-v1` are reference-pack configuration, not universal core classes.

## Rendering

With PlantUML installed locally:

```bash
plantuml docs/architecture/plantuml/*.puml
```

Generated PNG/SVG files are intentionally not required as source-of-truth artifacts. The versioned `.puml` files are the visual architecture sources.