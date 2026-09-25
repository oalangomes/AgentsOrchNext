# AgentsOrch documentation

AgentsOrch is a governed runtime for configurable engineering lifecycles. The
central unit is a persistent Demand; agents, models, scripts and executor CLIs
are replaceable implementations behind governed contracts.

Read [Document authority](document-authority.md) before using older design
material. It defines precedence and distinguishes target contracts from shipped
runtime behavior.

## Current normative architecture

Read in this order:

1. [Product Thesis](product-thesis.md)
2. [Canonical Vocabulary](canonical-vocabulary.md)
3. [LifecycleDefinition](lifecycle-definition.md)
4. [RoleProfile v2](role-profile-v2.md)
5. [ArtifactContract](artifact-contract.md)
6. [CanonicalDemandState](canonical-demand-state.md)
7. [ContextNeed](context-need.md)
8. [ExecutionContextEnvelope](execution-context-envelope.md)
9. [Gates, Loops and Engineering Harness](gates-loops-engineering-harness.md)
10. [new-project-v1](lifecycles/new-project-v1.md)
11. [Demand persistent aggregate decision](adr/0024-demand-persistent-lifecycle-aggregate.md)
12. [Governed context access and retrieval cache decision](adr/0025-governed-context-access-and-retrieval-cache.md)
13. [Governed Internal Inference via the existing Execution runtime](adr/0028-governed-internal-inference-existing-execution-runtime.md)

The implementation contracts are frozen by the versioned schema indexes,
including [v1](schemas/v1/README.md) and [v3](schemas/v3/README.md), and the
[new-project-v1 reference organization pack](reference-packs/new-project-v1/README.md).

The five lifecycle slice documents under `docs/lifecycles/` are implementation
and Engineering Harness guidance derived from the contracts above. They are not
parallel normative definitions.

## Current implemented runtime

[Current status](current-status.md) is the authoritative capability inventory.
The implemented context-first vertical currently provides Demand,
ExecutionPlan, CanonicalContextState, evidence resolution, bounded ContextView,
executor adapters, events, reducer/replay and receipts. The configured
lifecycle runtime implements Slices 0-2 and now consumes persisted ContextNeed
v3 through the native Context Resolution V2 path while preserving v2
compatibility. This does not imply that richer Slice 03/#43 Need derivation or
later lifecycle slices are complete merely because their target contracts are
documented.

Implementation detail and extension references:

- [Consolidated architecture](architecture.md)
- [Context resolution](context-resolution.md)
- [Context projection compatibility](context-packs.md)
- [Runtime and executor adapters](runtime-and-coder-adapters.md)
- [Context provider development](context-provider-development.md)
- [Knowledge search](knowledge-search.md)
- [Repository indexing](repository-indexing.md)
- [Intent-profile signal coverage audit](retrieval/intent-profile-signal-coverage.md)
- [Solr knowledge search](solr-knowledge-search.md)

## ADRs

Current architecture decisions:

- [ADR 0008: Governed state and context](adr/0008-governed-state-and-context.md)
- [ADR 0009: Governed lifecycle product thesis](adr/0009-governed-engineering-lifecycle-product-thesis.md)
- [ADR 0010: Canonical vocabulary](adr/0010-canonical-lifecycle-vocabulary.md)
- [ADR 0011: LifecycleDefinition](adr/0011-lifecycle-definition.md)
- [ADR 0012: RoleProfile v2](adr/0012-role-profile-v2.md)
- [ADR 0013: ArtifactContract](adr/0013-artifact-contract.md)
- [ADR 0014: CanonicalDemandState](adr/0014-canonical-demand-state.md)
- [ADR 0015: ContextNeed](adr/0015-context-need.md)
- [ADR 0016: ExecutionContextEnvelope](adr/0016-execution-context-envelope.md)
- [ADR 0017: Gates, loops and Engineering Harness](adr/0017-gates-loops-engineering-harness.md)
- [ADR 0018: new-project-v1 and ExecutionPolicy](adr/0018-new-project-v1-and-execution-policy.md)
- [ADRs 0019–0023: reference lifecycle slices](adr/0019-new-project-slice-01-solution-definition.md)
- [ADR 0024: Demand persistent aggregate](adr/0024-demand-persistent-lifecycle-aggregate.md)
- [ADR 0025: Governed context access and retrieval cache](adr/0025-governed-context-access-and-retrieval-cache.md)
- [ADR 0028: Governed Internal Inference via the existing Execution runtime](adr/0028-governed-internal-inference-existing-execution-runtime.md)
- [ADR 0031: Local durable runtime persistence and SQLite backend](adr/0031-local-durable-runtime-persistence-sqlite.md)
- [ADR 0033: Intent-conditioned retrieval semantics and backend translation](adr/0033-intent-conditioned-retrieval.md)

Executor-specific decisions are normative for their executor integration but do
not belong to the mandatory core-architecture reading chain:

- [ADR 0026: OpenCode as a governed executor adapter](adr/0026-opencode-governed-executor-adapter.md)

Historical or partially superseded decisions remain available for rationale:

- [ADR 0001: initial product thesis](adr/0001-product-thesis.md)
- [ADR 0002: agent definitions and flows](adr/0002-agent-definitions-and-flows.md)
- [ADR 0003: profile context packs](adr/0003-profile-context-packs.md)
- [ADR 0004: coder adapters](adr/0004-coder-adapters.md)
- [ADR 0005: UX Agent, configuration and planner](adr/0005-ux-agent-configuration-and-planner.md)
- [ADR 0006: local-first Hub compatibility](adr/0006-local-first-hub-compatible.md)
- [ADR 0007: Solr knowledge provider](adr/0007-solr-knowledge-provider.md)

## Historical and superseded design

The following documents preserve previous product framing and migration
lessons. They do not override current contracts:

- [Previous product definition](product-definition.md)
- [Previous discovery decision summary](decision-summary.md)
- [Legacy flow/configuration model](configuration-and-flows.md)
- [Registry and Hub history](registry-and-hub.md)
- [Reuse strategy](reuse-strategy.md)
- [Roadmap history](roadmap.md)

Each affected document states which parts remain reusable.

## Benchmarks and research

- [AgentsOrch vs direct Codex](benchmarks/agentsorch-vs-direct-codex-2026-08-09.md)
- [Legacy implementation of ADR 0008](benchmarks/omestree-implements-adr8-2026-08-09.md)
- [Context Resolution V2 benchmark](benchmarks/context-resolution-v2-benchmark-003-2026-08-11.md)
- [Context resolution regression 002](benchmarks/context-resolution-regression-002.md)
- [Context resolution regression 003](benchmarks/context-resolution-regression-003.md)
- [Local semantic regression 004](benchmarks/local-semantic-regression-004.md)
- [Context gate benchmark 006](benchmarks/context-gate-benchmark-006-2026-08-14.md)
- [Benchmark 007 — Codebase Memory MCP](benchmarks/benchmark-007-codebase-memory-mcp-2026-09-25.md)

Benchmarks evaluate runtime behavior; they are not product semantics or sources
of architectural authority.
