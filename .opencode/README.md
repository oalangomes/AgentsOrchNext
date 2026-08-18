# OpenCode development harness

This directory configures OpenCode for **developing AgentsOrchNext itself**.
It is development tooling, not AgentsOrch product/runtime configuration.

OpenCode consumes the repository root `AGENTS.md` natively. The detailed shared
workflow remains in `CODEX_RULES.md`; this directory only maps that existing
repository-owned guidance onto OpenCode-native development helpers.

## Compatibility baseline

Repository agents intentionally live under `.opencode/agent/` (singular).
OpenCode 1.0.190 discovers that path, while current OpenCode also accepts it.
Do not move these files to the newer plural-only-looking `.opencode/agents/`
layout without deliberately changing the supported development baseline.

The agent files use both the older `tools:` enable/disable map and the supported
permission controls needed by this harness. They avoid pinning a model/provider
and avoid depending on newer fine-grained permission keys where the same safety
property can be expressed compatibly.

Current OpenCode can discover project skills from `.opencode/skills/`. Older
OpenCode versions may not expose that project skill discovery consistently, so
every agent also has an explicit fallback: read
`skills/agentsorch-architecture-guardian/SKILL.md` directly and apply the same
PRECHECK/REVIEW contract.

The canonical skill under `skills/` remains the source of truth either way.

## Development agents

- `agent/agentsorch-precheck.md` — read-only architecture/task PRECHECK;
- `agent/agentsorch-implement.md` — primary implementation mode with edits
  enabled while shell/network are bounded or approval-gated;
- `agent/agentsorch-audit.md` — read-only REVIEW/AUDIT with safe validation
  commands.

The agents deliberately do not pin a model or provider. Model/provider selection
belongs to the developer's OpenCode environment and must not become repository
architecture.

## Development skill bridge

`.opencode/skills/agentsorch-architecture-guardian/SKILL.md` is a thin discovery
bridge for OpenCode versions that support project skills. It points to the
canonical development skill at:

`skills/agentsorch-architecture-guardian/SKILL.md`

The bridge must not fork or duplicate the architecture invariants.

## Product/runtime boundary

The `.opencode/` tree must never be imported, registered or treated as an
AgentsOrch runtime agent, skill, executor, provider or `CapabilityBinding`.

ADR 0026 is intentionally stricter than this interactive development harness.
A governed OpenCode execution launched by AgentsOrch must isolate repository and
user OpenCode configuration. Therefore this repository-owned `.opencode/`
directory is also a real local-configuration case that the future OpenCode
executor integration must prove cannot widen a governed execution.

```text
repository .opencode tooling
  -> helps humans/OpenCode develop AgentsOrchNext
  !=
AgentsOrch governed OpenCode execution configuration
```

## Workflow

For material changes:

1. use `agentsorch-precheck` or the canonical Architecture Guardian in PRECHECK;
2. perform the scoped change with `agentsorch-implement`;
3. use `agentsorch-audit` / the canonical guardian REVIEW contract;
4. run the repository quality gates from `AGENTS.md` / `CODEX_RULES.md`;
5. keep the PR `AC -> test(s) -> evidence/file` matrix current.
