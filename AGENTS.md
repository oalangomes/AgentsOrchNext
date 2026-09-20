# AGENTS.md - Repository engineering map

This file is the short operating map for Codex/Copilot/Jules/OpenCode and other coding agents working on **AgentsOrchNext itself**.
Detailed rules live in `CODEX_RULES.md`; architecture authority lives in `docs/`.

## Before coding

1. Resolve any explicit GitHub task reference (`#N`, `issue N`, or an issue/PR URL) to the exact remote task, then read it and identify the exact acceptance criteria. Do not infer task content from branch names or repository-local `issue-*` files.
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

Validation is impact-aware locally and in pull requests. Do not run the full
suite plus the same full suite again with coverage as the normal coder feedback
loop.

Use the repository-owned local harness:

```bash
# During implementation: changed tests + small invariant/contract feedback.
python scripts/local_validation.py fast

# Before push: changed tests + deterministic affected CI shard(s), lint/type/build
# as applicable. Coverage is intentionally left to CI.
python scripts/local_validation.py pre-push
```

Documentation-only changes are reduced automatically to whitespace/guidance
checks. Python/runtime changes are routed from changed production paths to the
existing deterministic CI shard partition in `scripts/ci_test_shards.py`.
Focused AC tests still must be run while implementing when they are narrower or
more specific than the inferred shard. Legacy exec-plan boilerplate that lists
plain full pytest followed by full coverage does not by itself require both
local runs; this root validation policy supersedes that boilerplate unless the
active issue explicitly requires full local evidence.

Run the expensive local path only when an issue explicitly requires local full
evidence, when reproducing CI, or when CI is unavailable:

```bash
python scripts/local_validation.py full
```

`full` runs one branch-coverage pytest pass (with xdist) rather than a plain
full pytest followed by a second full coverage pytest. GitHub Actions remains
the authoritative full-suite, aggregate-coverage and integration gate for pull
requests and main.

For performance diagnosis, use:

```bash
python scripts/local_validation.py profile
```

Real Solr integration is required when the changed paths affect repository
knowledge, the Solr backend/configuration, Solr infrastructure or the CI path
that executes the integration. Main-branch pushes and manual dispatch remain
conservative and run the full validation path.

### Python API documentation

Changed production Python files under `src/agentsorch/` must document public
modules, packages, classes, methods, functions, nested classes and constructors
with Python docstrings. CI enforces the presence-focused Ruff pydocstyle rules
`D100,D101,D102,D103,D104,D106,D107` only against production Python files
touched by the pull request. Tests and scripts are not part of this public API
docstring requirement.

This is intentionally not a repository-wide legacy docstring migration and does
not require a documentation generator in the runtime.

Also respect required GitHub Actions checks.

## PR completion

- Follow `.github/PULL_REQUEST_TEMPLATE.md`.
- Reference the issue with `Closes #<number>` only when every applicable AC is fully proven.
- Update `docs/current-status.md` only for behavior actually implemented and tested.
- Do not use test count or coverage percentage as a substitute for the AC evidence matrix.

## OpenCode development harness

OpenCode reads this `AGENTS.md` natively. Repository-specific OpenCode tooling
lives under `.opencode/`, while root `opencode.json` configures the local
development client (Serena MCP, local Graphify MCP, Context7 MCP and watcher
hygiene). These files map the
same shared PRECHECK/IMPLEMENT/AUDIT workflow onto OpenCode-native development
helpers without becoming product/runtime semantics.

The compatibility baseline uses the singular agent directory so it works with
OpenCode 1.0.190 and current releases:

- `.opencode/agent/agentsorch-discover.md`: read-only canonical discovery;
- `.opencode/agent/agentsorch-precheck.md`: read-only PRECHECK;
- `.opencode/agent/agentsorch-implement.md`: bounded implementation mode;
- `.opencode/agent/agentsorch-audit.md`: read-only REVIEW/AUDIT;
- `.opencode/agent/agentsorch-doctor.md`: read-only environment diagnostics;
- `.opencode/skills/agentsorch-architecture-guardian/SKILL.md`: architecture
  reviewer bridge;
- `.opencode/skills/agentsorch-repository-navigation/SKILL.md`: targeted
  Serena/Graphify/structural navigation;
- `.opencode/skills/agentsorch-test-evidence/SKILL.md`: behavioral test/evidence
  workflow;
- `.opencode/skills/agentsorch-library-docs/SKILL.md`: Context7-backed external
  library documentation with no AgentsOrch architecture authority.

When the installed OpenCode does not expose the project skill, the agents read
`skills/agentsorch-architecture-guardian/SKILL.md` directly. The canonical skill
under `skills/` always owns the review semantics.

These files are development-only. They must never be imported into
`src/agentsorch`, registered as product agents/skills/executors, or treated as
`CapabilityBinding`s. They intentionally do not pin an OpenCode model/provider.

ADR 0026 governs the separate AgentsOrch **runtime** OpenCode integration. A
governed OpenCode execution must isolate repository/user OpenCode configuration,
including `opencode.json` and this `.opencode/` development harness, rather
than inheriting them.

## AgentsOrch product bootstrap

For commands of the product itself, `.agentsorch/config.yaml` remains the current repository configuration. If it is absent and product commands are required, use the supported `agentsorch init` flow rather than legacy agent/pipeline commands.

## Architecture Guardian

`skills/agentsorch-architecture-guardian/` is the existing architecture reviewer for development of this repository. Use it to challenge plans/diffs against repository invariants.

It must never be imported into `src/agentsorch`, runtime defaults or any product agent/executor registry merely to make the development skill callable by AgentsOrch.

## Repository exploration and context narrowing

Before broad repository reads, prefer targeted tooling when available:

1. Use Graphify for architecture, communities, dependency paths, and blast radius.
2. Use Serena for exact symbols, definitions, references, and semantic navigation.
3. Use ast-grep for structural code patterns and `ast-grep outline` for large files.
4. Use ripgrep for literal or textual lookup.
5. Treat source files as the final evidence.
6. Avoid broad file reads when targeted tooling can identify the relevant symbols first.

These tools are development aids, not runtime dependencies. If any tool is unavailable, fall back to standard repository inspection without blocking the task.
