# AgentsOrch

AgentsOrch is a governed context-state runtime for engineering execution.

The bootstrap thesis is deliberately small:

```text
Demand
  -> ExecutionPlan
  -> CanonicalContextState
  -> ContextProfile
  -> ContextView
  -> Executor
  -> Result
  -> StateReducer
  -> CanonicalContextState
```

## What the core owns

- `Demand`: the user goal and immutable constraints.
- `ExecutionPlan`: the intended execution, versioned separately from state.
- `CanonicalContextState`: what the run currently knows.
- `ContextProfile`: declarative projection preferences and context budget.
- `ContextView`: the bounded JSON view sent to one execution step.
- `Invocation` / `Result` / `Receipt`: normalized execution records.
- `events.jsonl`: append-only history used to reconstruct state.

## What the bootstrap does not own

There are **no builtin agents** and no builtin agent catalog. The first vertical
uses one declarative context profile (`developer`). Executor choice is independent
from the profile; the bootstrap currently ships adapters for `codex` and
`github-copilot`.

Agent definitions remain a future extension contract for repo-owned/adopted
agents; they are not required by planning, context projection, or runtime.

The bootstrap also does not require flows, a UX Agent, Solr, graph retrieval,
memory, Hub federation, multi-agent planning, forks, or Git/PR delivery
executors. Those capabilities must justify their entry after the context-first
vertical proves value.

## Public run artifacts

Generated operational artifacts are JSON first-class:

```text
.agentsorch/runs/<run-id>/
  demand.json
  plan.json
  plans/plan-v1.json
  state/current.json
  state/state-vN.json
  context-resolution/execute.json
  contexts/execute.json
  invocations/execute-attempt-1.json
  results/execute-attempt-1.json
  receipts/execute-attempt-1.json
  events.jsonl
  result.json
```

Human-owned repository configuration may still use YAML.

Context Resolution V2 can compile repository evidence together with configured
organizational sources before projection. The builtin read-only GitHub Issues
provider supports explicit issue references, repository-scoped discovery and
bounded relationship expansion; it is disabled until explicitly enabled. See
[`docs/context-resolution.md`](docs/context-resolution.md).

An optional Apache Solr backend provides a rebuildable BM25 projection of the
canonical `KnowledgeDocument` corpus. It is not enabled by default and does not
move governance into the search engine. Local setup, lifecycle and search
commands are documented in
[`docs/solr-knowledge-search.md`](docs/solr-knowledge-search.md).

## CLI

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

To make GitHub Copilot the repository default without changing the builtin
default, set:

```yaml
default_executor: github-copilot
```

The GitHub Copilot executor expects the official `copilot` CLI to be installed
and authenticated. Its programmatic invocation sends the projected context via
stdin, disables interactive user questions and grants only the tool permissions
required by the selected AgentsOrch sandbox:

- `read-only`: read permission only;
- `workspace-write`: read, write and shell permissions.

It does not use Copilot custom agents or `--allow-all`.

## First proof

The first product question is intentionally narrow:

> Can AgentsOrch build a governed state, project only the context required for a
> developer execution, send that JSON view to an interchangeable coder CLI, and
> update the state with a reproducible trail while using less irrelevant context
> and rediscovery?

Only after that is measured should broader orchestration capabilities become
part of the core.

## Development

```bash
python -m pip install -e '.[dev]'
ruff check src tests
mypy src/agentsorch tests
pytest --cov=agentsorch --cov-branch -q
```
