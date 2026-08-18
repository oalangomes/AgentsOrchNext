---
name: agentsorch-architecture-guardian
description: Review AgentsOrchNext plans and diffs against the repository-owned architecture invariants before or after material changes.
compatibility: OpenCode development harness for AgentsOrchNext only.
---

# OpenCode bridge — AgentsOrch Architecture Guardian

This file exists only so OpenCode can discover the repository's existing
Architecture Guardian as an OpenCode skill.

It is a **thin bridge**, not a second architecture definition.

Before performing any review, read and follow the canonical development skill:

`../../../skills/agentsorch-architecture-guardian/SKILL.md`

Also read its invariant reference when required by that workflow:

`../../../skills/agentsorch-architecture-guardian/references/architecture-invariants.md`

The canonical files above own the review behavior and invariant definitions. If
this wrapper and the canonical skill ever disagree, the canonical skill wins and
this wrapper must be corrected.

## Mode mapping

- `PRECHECK` -> use the canonical skill's PRECHECK mode.
- `REVIEW` -> use the canonical skill's REVIEW mode.
- `DECISION` -> use the canonical skill's DECISION mode.
- `AUDIT` -> use canonical REVIEW plus the AUDIT checks in root
  `CODEX_RULES.md`.

Never treat this skill, `.opencode/`, `CODEX_RULES.md` or repository `AGENTS.md`
as AgentsOrch product/runtime agents, skills, profiles, executors, providers or
capability bindings. They are development tooling for building the repository.
