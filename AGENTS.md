# AGENTS.md - Repository engineering map

This file is the short operating map for Codex/Copilot/Jules and other coding agents working on **AgentsOrchNext itself**.
Detailed rules live in `CODEX_RULES.md`; architecture authority lives in `docs/`.

## Before coding

1. Read the issue and identify the exact acceptance criteria.
2. Read `docs/document-authority.md`.
3. Read only the ADRs/canonical contracts referenced by the issue or affected primitive.
4. Read the closest subtree `AGENTS.md` for files you will change.
5. For architectural work, run/use `$agentsorch-architecture-guardian` in PRECHECK before implementation and REVIEW/AUDIT after the diff.
6. If an active exec plan exists under `docs/exec-plans/`, treat it as the task handoff, never as higher authority than canonical docs.
7. Verify branch synchronization with `origin/main` before material implementation work.

If sources conflict, surface the conflict. Do not pick the newest or easiest interpretation silently.

## Product thesis

AgentsOrch is a governed runtime for configurable engineering lifecycles.
The central asset is governed Demand/state/context and evidence, not an agent prompt or agent catalog.

Development skills and these repository instructions are **development-only**. They are not product agents, profiles, executors, providers or registry entries.

## Authority and frozen distinctions

Follow the authority order in `docs/document-authority.md`.
Never collapse:

- `Demand != Run != Execution`;
- `LifecycleDefinition != LifecycleInstance`;
- `StageDefinition != StageInstance`;
- `StageDefinition != RoleProfile != Agent != Executor`;
- `ContextNeed != ContextView != ExecutionContextEnvelope`;
- `ExecutionResult != Artifact`;
- `GateDefinition != GateEvaluation`;
- `GateEvaluation != StageOutcome`;
- `StageOutcome != Transition`;
- `validated != approved`;
- `NEEDS_REVISION != BLOCKED`.

Executor output is proposal/operational evidence, never governance authority.

## Contract evolution

Never introduce a lossy adapter to make a simplified runtime object look canonical.
If semantics cannot fit an existing persisted/public schema losslessly:

1. evolve the contract explicitly;
2. preserve the prior reader/upcast/compatibility path when promised;
3. add semantic round-trip/regression tests;
4. document the reason for the version change.

Internal/resolved helpers must use names that clearly distinguish them from canonical primitives.

## Scope rule

Implement only the active issue/slice.
Do not implement future slices, benchmark-specific shortcuts, provider/vendor policy or organization-specific semantics to make the current task easier.

If the architecture is genuinely underspecified after reading authoritative sources, record the open question instead of inventing a default in code.

## Engineering Harness

Tests must prove architecture, not only produce a green suite.
For every material criterion maintain:

`AC -> test(s) -> evidence/file`

Where applicable, negative tests must prove forbidden side effects did not occur: no extra executor/provider call, no approval, no StageOutcome/Transition, no orphan event, no duplicate persisted state, no replay side effect.

Use `docs/exec-plans/TEMPLATE.md` for material multi-step/architectural work.

## Required validation

At minimum before declaring work complete:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

Also respect required GitHub Actions checks.

## PR completion

- Follow `.github/PULL_REQUEST_TEMPLATE.md`.
- Reference the issue with `Closes #<number>` only when every applicable AC is fully proven.
- Update `docs/current-status.md` only for behavior actually implemented and tested.
- Do not use test count or coverage percentage as a substitute for the AC evidence matrix.

## AgentsOrch product bootstrap

For commands of the product itself, `.agentsorch/config.yaml` remains the current repository configuration. If it is absent and product commands are required, use the supported `agentsorch init` flow rather than legacy agent/pipeline commands.

## Architecture Guardian

`skills/agentsorch-architecture-guardian/` is the existing architecture reviewer for development of this repository. Use it to challenge plans/diffs against repository invariants.

It must never be imported into `src/agentsorch`, runtime defaults or any product agent/executor registry merely to make the development skill callable by AgentsOrch.
