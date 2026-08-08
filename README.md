# AgentsOrch

AgentsOrch is a UX-first control plane for turning human engineering requests
into governed executions by agents and coder CLIs.

The product thesis is intentionally narrow:

```text
user request
  -> UX agent
  -> planner
  -> typed agent/context packs
  -> coder adapter
  -> audited result
```

This repository starts from lessons learned in the previous AgentsOrch
prototype, but does not copy its full scope. The first version avoids Hub,
packs, generated documentation, marketplace concerns, and broad bootstrap
machinery until the core flow is reliable.

## Core Concepts

- **UX Agent**: understands the user's request and chooses the correct flow.
- **Flow**: declarative multi-step plan template for a class of demand.
- **AgentDefinition**: canonical typed contract for an agent, independent of
  Python classes or where the agent lives.
- **ProfileContextPack**: small deterministic context package tailored to an
  agent profile such as functional, architecture, developer, or QA.
- **Planner**: turns request + flow + agent definitions into an execution plan.
- **CoderAdapter**: translates a governed invocation into a real coder CLI call,
  starting with Codex CLI.
- **Runtime**: executes the plan with audit, budgets, gates, and result capture.

## Non-Goals For The MVP

- Full Hub implementation.
- Cross-repo orchestration beyond a simple local repo registry.
- Reimplementing every legacy specialist agent.
- Large generated docs.
- Arbitrary shell execution without command contracts.
- Marketplace, plugins, or remote catalogs.

## Planned CLI

```bash
agentsorch ask "add focused tests for the payment service"
agentsorch plan "implement social login"
agentsorch run .agentsorch/runs/run_123/plan.yaml
agentsorch context build --profile developer
```

## Initial Repository Shape

```text
src/agentsorch/
  models.py       # typed contracts
  planner.py      # first deterministic planner
  cli.py          # thin UX entrypoint

docs/adr/
  0001-product-thesis.md
  0002-agent-definitions-and-flows.md
  0003-profile-context-packs.md

examples/
  agents.yaml
  flows.yaml
  coders.yaml
```

## First Milestone

Prove this flow end to end:

```text
agentsorch ask "add tests for X"
  -> classify intent
  -> select feature_delivery or test_coverage flow
  -> generate developer-pack and qa-pack
  -> invoke Codex through a governed adapter
  -> return audited result
```
