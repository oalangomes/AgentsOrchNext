# Runtime engineering instructions

These instructions apply to changes under `src/agentsorch/` and complement the repository root `AGENTS.md`.

## Boundary

This directory implements product/runtime behavior. Development tooling must not become product semantics.

Do not import or register:

- repository `AGENTS.md` / `CODEX_RULES.md`;
- files under `skills/`;
- `docs/exec-plans/`;
- development-only reviewers or prompts.

## Canonical contracts

Before changing a runtime primitive, read `docs/document-authority.md` and the applicable canonical contract/ADR.

Never create a helper with the name of a canonical primitive if its semantics or shape differ. Either:

1. implement the canonical primitive;
2. use an explicitly named resolved/internal helper; or
3. introduce an explicit, lossless, versioned contract evolution.

Lossy adapters are forbidden. Schema-valid output alone is not proof of semantic fidelity.

## Runtime invariants

Never collapse these distinctions:

- `Demand != Run != Execution`;
- `LifecycleDefinition != LifecycleInstance`;
- `StageDefinition != StageInstance`;
- `ExecutionResult != Artifact`;
- `GateDefinition != GateEvaluation`;
- `GateEvaluation != StageOutcome`;
- `StageOutcome != Transition`;
- `validated != approved`;
- `NEEDS_REVISION != BLOCKED`.

Executor output is proposal/operational data, never governance authority.

## Genericity

Core runtime must not hardcode:

- `new-project-v1` stage names or artifact names;
- benchmark answers, issue IDs or fixture-specific aliases;
- Vivo/SAP/Jira/Confluence semantics;
- executor/vendor-specific lifecycle behavior.

Executor/provider differences belong behind typed contracts and bindings.

## State, concurrency and replay

- Demand is the aggregate mutation boundary.
- Persistence/audit ordering and semantic state progression are distinct concepts.
- Check + governed write decisions that depend on the check must be atomic.
- Losing writers must leave no orphan domain events or canonical state.
- Replay reconstructs persisted state and must not invoke executors, providers, network, validators with external side effects, or mutable workspace writes.
- New semantic events require deterministic reducer coverage and replay tests.

## Scope discipline

Implement only the active issue/slice. Do not implement future slice behavior to make the current design easier.

If a missing contract blocks implementation, surface the contract gap explicitly instead of hiding policy in runtime code.
