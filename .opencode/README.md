# OpenCode development harness

This directory configures OpenCode for **developing AgentsOrchNext itself**.
It is development tooling, not AgentsOrch product/runtime configuration.

OpenCode consumes the repository root `AGENTS.md` natively. The detailed shared
workflow remains in `CODEX_RULES.md`; this directory only maps that existing
repository-owned guidance onto OpenCode-native agents and skill discovery.

## Development agents

- `agentsorch-precheck` — read-only architecture/task precheck before material work;
- `agentsorch-implement` — primary implementation mode with edits enabled and
  shell/network actions intentionally bounded or approval-gated;
- `agentsorch-audit` — read-only review/audit mode with safe validation commands.

The agents deliberately do not pin a model or provider. Model/provider selection
belongs to the developer's OpenCode environment and must not become repository
architecture.

## Development skill

`.opencode/skills/agentsorch-architecture-guardian/SKILL.md` is a thin OpenCode
discovery bridge to the canonical development skill at:

`skills/agentsorch-architecture-guardian/SKILL.md`

The wrapper must not fork or duplicate the architecture invariants. The existing
canonical skill remains the source for review behavior.

## Product/runtime boundary

The `.opencode/` tree must never be imported, registered or treated as an
AgentsOrch runtime agent, skill, executor, provider or `CapabilityBinding`.

ADR 0026 is intentionally stricter than this interactive development harness.
A governed OpenCode execution launched by AgentsOrch must isolate repository and
user OpenCode configuration. Therefore the presence of this repository-owned
`.opencode/` directory is also a real local-configuration case that the future
OpenCode executor integration must prove cannot widen a governed execution.

In short:

```text
repository .opencode tooling
  -> helps humans/OpenCode develop AgentsOrchNext
  !=
AgentsOrch governed OpenCode execution configuration
```

## Workflow

For material changes:

1. use `agentsorch-precheck` or load the architecture-guardian skill in PRECHECK;
2. perform the scoped change with `agentsorch-implement`;
3. use `agentsorch-audit` / the guardian REVIEW contract;
4. run the repository quality gates from `AGENTS.md` / `CODEX_RULES.md`;
5. keep the PR `AC -> test(s) -> evidence/file` matrix current.
