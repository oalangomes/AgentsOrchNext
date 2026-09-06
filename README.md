# AgentsOrch

AgentsOrch is a **governed runtime for configurable engineering lifecycles**.

Its core thesis is simple:

> The organization owns the engineering process, state, context requirements,
> governance and audit trail. Models, coder CLIs, providers and search backends
> are replaceable implementations behind those contracts.

AgentsOrch is therefore not primarily an agent framework and does not require a
builtin agent catalog. It turns a Demand into governed engineering work,
resolves only the knowledge required for the current work, delegates bounded
execution to interchangeable executors, validates their outputs and advances
canonical state through explicit lifecycle rules.

## Architecture

The normative architecture is lifecycle-first:

```text
Demand
  -> LifecycleInstance
  -> StageInstance
  -> ContextNeed[]
  -> Context Resolution
  -> ContextView
  -> ExecutionContextEnvelope
  -> Executor
  -> ExecutionResult
  -> governed proposals
  -> validation + GateEvaluation
  -> Artifact approval / Gap / Decision
  -> StageOutcome
  -> TransitionResolver
  -> Domain Events
  -> CanonicalDemandState
  -> next governed work
```

The model or coder never becomes the authority for lifecycle state.

```text
executor output          != canonical truth
validated Artifact       != approved Artifact
provider relevance       != authority
ContextNeed              != provider query
search score             != RequirementSatisfaction
correction               != lifecycle transition
Run                      != Demand state
CapabilityBinding        != Executor
repository               != ImplementationUnit
```

These separations are intentional product boundaries, not implementation detail.

## Product principles

### Govern the work, not the model

A lifecycle describes what work is allowed, what inputs and outputs are required,
which gates govern progress and what transitions may occur. An executor may
propose results; it cannot approve Artifacts, force Gate outcomes or choose
lifecycle transitions.

### Handoff over rediscovery

Each Stage derives concrete `ContextNeed`s from its current scope, contracts and
state. Governed evidence and approved upstream work are reused before new
retrieval. The objective is to give downstream execution a reusable technical
handoff instead of asking every model to rediscover the system from scratch.

### Context is compiled, not dumped

```text
ContextNeed
  -> ContextQueryPlan
  -> eligible providers / existing governed evidence
  -> EvidenceCandidate[]
  -> Context Resolver
  -> RequirementSatisfaction
  -> ContextProjector
  -> ContextView
```

Required context must remain satisfied after projection before an execution-ready
context is produced.

### State belongs to the Demand

Governed state is persistent across Runs. Events are append-only and replayable;
Runs, timestamps and executor attempts remain operational/audit facts rather than
the identity of the engineering work itself.

### Infrastructure is replaceable

Concrete execution and knowledge infrastructure stays behind explicit boundaries:

```text
Lifecycle / Context / Governance
          |
          +-- Executor implementations
          |     +-- Codex
          |     +-- GitHub Copilot
          |     +-- OpenCode / Gemini / others when certified
          |
          +-- Context Providers
          |     +-- local repository knowledge
          |     +-- GitHub Issues
          |     +-- future organizational sources
          |
          +-- Knowledge Search Backends
                +-- LocalSemantic
                +-- Apache Solr
                +-- future projections/providers
```

No lifecycle should depend semantically on one coder, model, provider or search
technology.

## What the core owns

The lifecycle-first core owns concepts such as:

- `Demand` and persistent `LifecycleInstance` state;
- versioned `LifecycleDefinition`, `StageDefinition` and `StageInstance`;
- `RoleProfile`, `ExecutionPolicy` and `CapabilityBinding`;
- canonical `ContextNeed`, governed context resolution and bounded `ContextView`;
- immutable `ExecutionContextEnvelope`;
- normalized `ExecutionResult` and execution provenance;
- governed `Artifact`, `Gap`, `Decision` and `PendingAction` semantics;
- `GateEvaluation`, `StageOutcome` and configured transitions;
- canonical events, deterministic replay and `CanonicalDemandState`.

Executors and providers implement capabilities. They do not own those semantics.

## Repository Knowledge

Repository knowledge is also separated from its storage/search projection:

```text
Repository source
      -> materialization
      -> RepositoryIndexer
      -> KnowledgeDocument[]
      -> KnowledgeEvidence
      -> canonical repository knowledge
                |
                +-- Local/Search projection
                +-- Solr projection
                +-- future graph/other projections
```

`KnowledgeDocument` and typed `KnowledgeEvidence` remain backend-neutral canonical
knowledge. Apache Solr is an optional, rebuildable projection; it is not the
source of truth and its score is not lifecycle authority.

The current repository-knowledge foundation includes structural extraction across
the supported Python, JavaScript/TypeScript, Java, Groovy, Dart, shell, HTML and
repository-documentation baseline, safe incremental/removal behavior,
multi-repository orchestration, provenance-rich typed evidence and opt-in PDF/XLSX
document ingestion.

See [`docs/repository-indexing.md`](docs/repository-indexing.md) and
[`docs/solr-knowledge-search.md`](docs/solr-knowledge-search.md).

## Current shipped boundary

The current `main` implements the generic lifecycle foundation plus the first two
executable `new-project-v1` slices:

```text
SourceArtifact admission
  -> Solution Definition
  -> approved ProductBreakdown + HighLevelSolution
  -> Functional Design
  -> approved FunctionalSpecification + BddSpecification
  -> technical-discovery READY
  -> STOP
```

This includes governed context resolution, selective corrections, Artifact
revision/supersession, first-class Gaps and Decisions, bounded upstream lifecycle
loops, persistent Demand state and side-effect-free replay.

Technical Discovery execution, ImplementationUnit fan-out, Developer execution,
QA and Delivery are not claimed by this README as shipped on `main` until their
corresponding slices are merged and validated.

The Repository Knowledge 10.1/10.2 foundation is merged independently of that
lifecycle boundary. Projection/ranking improvements remain a separate concern.

For the detailed capability inventory, see
[`docs/current-status.md`](docs/current-status.md).

## No builtin agents required

AgentsOrch intentionally has **zero required builtin agents** and no mandatory
Agent Registry in its core execution path.

An organization may eventually adopt agent definitions as configuration or
extension contracts, but lifecycle semantics do not depend on an agent catalog.
A Stage describes governed work; a selected capability binding resolves an
eligible executor implementation for that work.

## Transitional bootstrap compatibility

The repository still contains the earlier context-first bootstrap built around:

```text
Demand
  -> ExecutionPlan
  -> CanonicalContextState
  -> ContextProfile
  -> ContextView
  -> Executor
  -> Result
```

`ExecutionPlan`, `PlanStep`, `CanonicalContextState`,
`ContextProfileDefinition` and Run-oriented bootstrap persistence remain useful
compatibility/transitional structures while the lifecycle-first runtime absorbs
proven mechanics.

They are **not a second normative architecture** and should not be used to define
new lifecycle semantics.

## Product proof

The project is deliberately benchmark-driven. The important product question is
not merely whether AgentsOrch can retrieve more code than a coder CLI on its own.

The target proof is:

> Can governed upstream discovery and explicit technical handoff reduce Developer
> rediscovery and improve delivery quality enough to justify the additional
> lifecycle cost and governance?

The product gate compares direct coder execution with governed lifecycle runs
using different retrieval backends and measures separately:

- retrieval/context quality;
- Technical Discovery and handoff quality;
- handoff reuse and Developer rediscovery;
- implementation quality and scope discipline;
- QA outcomes and correction loops;
- Developer cost versus total governed lifecycle cost;
- auditability and reproducibility.

A benchmark is a measurement gate, not a source of production rules. Repository,
domain or benchmark-specific ranking hacks are explicitly outside the intended
architecture.

## Current direction

The near-term path is intentionally narrower than the long-term platform vision:

```text
Repository Knowledge foundation
      -> structural/explainable retrieval projection
      -> retrieval gate
      -> Technical Discovery + scoped Implementation Design
      -> governed mutable Implementation
      -> QA
      -> product-level benchmark / decision gate
```

Graph providers, Redis, MCP, external documentation providers, enterprise source
integrations, broader observability and other infrastructure should justify their
entry against that product proof rather than become universal prerequisites.

## CLI

The current CLI includes bootstrap and infrastructure commands such as:

```bash
agentsorch plan "add focused tests for PaymentService"
agentsorch context build "understand PaymentService" --profile developer
agentsorch ask "add focused tests for PaymentService" --dry-run
agentsorch ask "add focused tests for PaymentService" --execute --confirmed
agentsorch ask "add focused tests for PaymentService" \
  --executor github-copilot --execute --confirmed
agentsorch run plan.json --demand demand.json --confirmed
agentsorch doctor executor codex
agentsorch doctor executor github-copilot
agentsorch schemas export --output schemas/generated
docker compose up -d --wait
agentsorch-solr bootstrap
```

`agentsorch init` creates only a minimal `.agentsorch/config.yaml`; it does not
generate agent catalogs or flow scaffolding.

The GitHub Copilot bootstrap adapter uses the same governed `ContextView` boundary
as Codex and keeps CLI-specific behavior inside the executor/adapter layer.

## Documentation

Start with [`docs/index.md`](docs/index.md), which defines the current normative
reading chain and distinguishes architecture from historical/transitional design.

Important entry points include:

- [`docs/product-thesis.md`](docs/product-thesis.md)
- [`docs/canonical-vocabulary.md`](docs/canonical-vocabulary.md)
- [`docs/lifecycle-definition.md`](docs/lifecycle-definition.md)
- [`docs/canonical-demand-state.md`](docs/canonical-demand-state.md)
- [`docs/context-need.md`](docs/context-need.md)
- [`docs/execution-context-envelope.md`](docs/execution-context-envelope.md)
- [`docs/gates-loops-engineering-harness.md`](docs/gates-loops-engineering-harness.md)
- [`docs/lifecycles/new-project-v1.md`](docs/lifecycles/new-project-v1.md)
- [`docs/context-resolution.md`](docs/context-resolution.md)
- [`docs/knowledge-search.md`](docs/knowledge-search.md)

## Development

```bash
python -m pip install -e '.[dev]'
ruff check src tests
mypy src/agentsorch tests
pytest --cov=agentsorch --cov-branch -q
```

Material changes should follow the repository-owned engineering harness and
architecture guidance in `AGENTS.md`, `CODEX_RULES.md` and the applicable exec
plan. Canonical contracts and versioned schemas remain authoritative over task
prompts or implementation convenience.

## Dedicatória e agradecimentos

Primeiramente, à minha esposa, **Arielle Camejo Diniz**, e aos meus filhos,
**Liz Laura Gomes Camejo** e **Simon Bjorn Gomes Camejo**. Peço desculpas por
todas as vezes em que fiquei focado demais estudando, pensando ou trabalhando
neste projeto e acabei desatento. Eu amo vocês.

O AgentsOrch também nasceu de muitas conversas, ideias e provocações de pessoas
com quem tive a sorte de trabalhar. Algumas delas deixaram contribuições que
ficaram na minha cabeça e ajudaram a formar esta arquitetura:

- **Daniel Luchesi** — pela ideia de usar Solr para indexar conhecimento de documentação, que ajudou a provocar a exploração de código e conhecimento técnico como conteúdo pesquisável e ranqueável.
- **Caio Henrique Banhos** — por compartilhar a experiência de um MCP para acesso à documentação oficial do SAP Commerce, ideia que contribuiu para reflexões sobre fontes externas e descoberta governada de contexto.
- **Guilherme Henrique** — pelas discussões sobre priorização de issues e, principalmente, sobre orquestração de agentes.
- **Bruno Oliveira Da Silva** — pela ideia de um Hub com um agente orquestrador, uma das provocações que ajudaram a moldar o caminho até o AgentsOrch.

São muitas ideias, conversas e associações que me levaram até esta conclusão,
que hoje se materializa como **AgentsOrch**. Obrigado a todos que colocaram uma
peça nessa construção, mesmo quando talvez nem soubessem onde ela iria parar.
