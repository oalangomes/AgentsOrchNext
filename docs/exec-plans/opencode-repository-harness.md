# Exec plan — OpenCode repository development harness

status: completed
issue: n/a (repository tooling preparation; related to #33 but does not implement it)
pr: #60 (merged)
owner: repository development harness

## Goal

Prepare AgentsOrchNext to be developed coherently with OpenCode using the same
repository-owned architecture/process guidance already used by Codex, without
creating parallel architecture authority or leaking OpenCode development agents,
skills or permissions into AgentsOrch product/runtime semantics.

## Authority and required reading

- `docs/document-authority.md`
- root `AGENTS.md`
- `CODEX_RULES.md`
- `docs/adr/0026-opencode-governed-executor-adapter.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`

OpenCode official source/docs are implementation-compatibility references for
`.opencode/` syntax, never AgentsOrch architecture authority.

## Boundary

### Starts with

Repository-owned `AGENTS.md`, `CODEX_RULES.md`, exec-plan convention, PR
evidence contract and canonical Architecture Guardian development skill.

### Ends with

A thin OpenCode-native development harness that consumes existing repository
guidance, exposes bounded PRECHECK/IMPLEMENT/AUDIT helpers, bridges the existing
Architecture Guardian where native skill discovery exists, falls back to the
canonical skill file on older versions, and is mechanically prevented from
becoming product/runtime configuration.

## Non-goals / forbidden expansion

- no implementation of issue #33 / `OpenCodeCliAdapter`;
- no AgentsOrch runtime agent/profile/executor/provider/capability binding;
- no model/provider default or repository-pinned OpenCode model;
- no user-global OpenCode configuration mutation;
- no runtime import or discovery of `.opencode/`;
- no duplicate Architecture Guardian invariant set;
- no Context Resolver, lifecycle, Gate or Benchmark 006 behavior change.

## Frozen decisions

- root `AGENTS.md` remains the shared top-level instruction map;
- `CODEX_RULES.md` remains the detailed shared workflow despite its historical
  filename;
- repository agents use `.opencode/agent/` singular because OpenCode 1.0.190
  requires that path and current OpenCode still supports it;
- OpenCode-native agents map to PRECHECK/IMPLEMENT/AUDIT development modes but
  are not AgentsOrch product agents;
- `.opencode/skills/agentsorch-architecture-guardian/SKILL.md` is only a
  discovery bridge; agents fall back to reading the canonical `skills/...`
  file directly when project-skill discovery is unavailable;
- no OpenCode agent pins provider/model;
- compatible `tools:` disables are used together with supported permission
  controls so PRECHECK/AUDIT remain read-only across the chosen baseline;
- IMPLEMENT permits repository edits while shell/network remain bounded or
  approval-gated;
- subagent/task launching and external-directory access are denied by default;
- web search is disabled in the compatibility profile; web fetch requires
  approval;
- ADR 0026 remains authoritative for governed runtime execution and requires the
  future runtime adapter to isolate this repository-owned `.opencode/` config.

## Affected contracts / files

Development tooling only:

- `.opencode/README.md`;
- `.opencode/agent/*.md`;
- `.opencode/skills/agentsorch-architecture-guardian/SKILL.md`;
- root `AGENTS.md`;
- `CODEX_RULES.md`;
- `scripts/verify_repository_guidance.py`;
- this exec plan.

No canonical schema or `src/agentsorch` product contract changes.

## Risks and failure modes

- OpenCode instructions fork from repository guidance and create two architecture
  sources;
- repository agents silently pin provider/model;
- permissive OpenCode defaults grant edits/shell/network to review agents;
- compatibility is accidentally broken by moving agents to plural-only path;
- native skill discovery is assumed on versions where it is unavailable;
- wrapper copies Architecture Guardian invariants and drifts later;
- `.opencode/` leaks into runtime defaults or is mistaken for product agents;
- future #33 accidentally inherits this local development configuration,
  violating ADR 0026 isolation.

## Acceptance evidence

| AC | Behavior to prove | Test/evidence | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | OpenCode reuses shared repository guidance | static review | `AGENTS.md`, `CODEX_RULES.md`, `.opencode/README.md` | implemented |
| AC-02 | PRECHECK is read-only and architecture-aware | verifier | `.opencode/agent/agentsorch-precheck.md` | implemented |
| AC-03 | IMPLEMENT can edit but shell/network are bounded and push denied | verifier + review | `.opencode/agent/agentsorch-implement.md` | implemented |
| AC-04 | AUDIT is read-only and can run safe validation | verifier | `.opencode/agent/agentsorch-audit.md` | implemented |
| AC-05 | Architecture Guardian bridge does not duplicate invariants | verifier | `.opencode/skills/agentsorch-architecture-guardian/SKILL.md` | implemented |
| AC-06 | agents do not pin model/provider | verifier | `.opencode/agent/*.md` | implemented |
| AC-07 | development agent/skill identities cannot leak into product Python | verifier | `scripts/verify_repository_guidance.py` | implemented |
| AC-08 | `.opencode/` is development-only and future governed execution must isolate it | review | `.opencode/README.md`, ADR 0026 | implemented |
| AC-09 | PRECHECK/IMPLEMENT/AUDIT semantics remain shared with Codex | review | `CODEX_RULES.md`, canonical guardian | implemented |
| AC-10 | agent discovery works with 1.0.190 baseline and current OpenCode | source compatibility review + verifier | `.opencode/agent/*.md`, verifier | implemented |
| AC-11 | older versions without native project-skill discovery still use canonical guardian | static review | agent prompts + canonical skill path | implemented |

## Negative assertions

- `src/agentsorch/**/*.py` must not reference OpenCode development-agent/skill
  identities;
- `.opencode/agents/` plural must not exist in this compatibility baseline;
- no `.opencode/agent/*.md` contains `model:`;
- PRECHECK/AUDIT have compatible `tools` edit/write disables and `edit: deny`;
- every repository agent disables `task` and denies `external_directory`;
- wrapper references canonical Architecture Guardian and does not reproduce its
  invariant catalogue;
- no `opencode.json` is required.

## Open questions

none

## Implementation notes

OpenCode CLI syntax evolves independently. Keep `.opencode/` thin and treat
version-specific discovery/permission details as development-harness
compatibility, not AgentsOrch semantic architecture.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

## Completion record

- final status: pending CI/review
- merged PR: pending
- residual risks: OpenCode syntax evolves independently; compatibility must stay
  explicit and isolated to development tooling
