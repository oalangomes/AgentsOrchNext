# Exec plan — OpenCode repository development harness

status: active
issue: n/a (repository tooling preparation; related to #33 but does not implement it)
pr: pending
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

OpenCode's official agent/skill/rules/permissions documentation is an
implementation-compatibility reference for `.opencode/` syntax, not AgentsOrch
architecture authority.

## Boundary

### Starts with

Repository-owned `AGENTS.md`, `CODEX_RULES.md`, exec-plan convention, PR
evidence contract and canonical Architecture Guardian development skill.

### Ends with

A thin OpenCode-native development harness that discovers the existing
repository rules, exposes bounded PRECHECK/IMPLEMENT/AUDIT agents, bridges the
existing Architecture Guardian skill, and is mechanically prevented from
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

- root `AGENTS.md` remains the shared top-level instruction map and is consumed
  natively by OpenCode;
- `CODEX_RULES.md` remains the detailed shared repository workflow despite its
  historical filename;
- OpenCode-native agents map to PRECHECK/IMPLEMENT/AUDIT development modes but
  are not AgentsOrch product agents;
- `.opencode/skills/agentsorch-architecture-guardian/SKILL.md` is only a
  discovery bridge to the canonical `skills/...` implementation;
- no OpenCode agent pins provider/model;
- PRECHECK/AUDIT are read-only; IMPLEMENT permits repository edits while shell
  and network actions remain bounded/approval-gated;
- subagent launching and external-directory access are denied by default in the
  repository OpenCode agents;
- ADR 0026 remains authoritative for governed runtime execution and requires the
  future runtime adapter to isolate this repository-owned `.opencode/` config.

## Affected contracts / files

Development tooling only:

- `.opencode/README.md`;
- `.opencode/agents/*.md`;
- `.opencode/skills/agentsorch-architecture-guardian/SKILL.md`;
- root `AGENTS.md`;
- `CODEX_RULES.md`;
- `scripts/verify_repository_guidance.py`;
- this exec plan.

No canonical schema or `src/agentsorch` product contract changes.

## Risks and failure modes

- OpenCode instructions fork from Codex/repository guidance and create two
  architecture sources;
- a repository agent silently pins a provider/model and makes development
  environment-specific;
- permissive OpenCode defaults grant edits/shell/network to review agents;
- the wrapper copies Architecture Guardian invariants and drifts later;
- `.opencode/` leaks into runtime defaults or is mistaken for product agents;
- future issue #33 accidentally inherits this local development configuration,
  violating ADR 0026 isolation;
- guardrails only check files exist but do not enforce the development/runtime
  boundary.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | OpenCode reuses root/shared repository guidance instead of creating parallel rules | static review | `AGENTS.md`, `CODEX_RULES.md`, `.opencode/README.md` | implemented |
| AC-02 | PRECHECK agent is read-only and architecture-aware | static verifier | `.opencode/agents/agentsorch-precheck.md` | implemented |
| AC-03 | IMPLEMENT agent can edit but keeps shell/network bounded and does not push | static verifier | `.opencode/agents/agentsorch-implement.md` | implemented |
| AC-04 | AUDIT agent is read-only and can run safe validation | static verifier | `.opencode/agents/agentsorch-audit.md` | implemented |
| AC-05 | OpenCode discovers one Architecture Guardian bridge without duplicating invariants | static verifier | `.opencode/skills/agentsorch-architecture-guardian/SKILL.md` | implemented |
| AC-06 | repository OpenCode agents do not pin model/provider | static verifier | `.opencode/agents/*.md` | pending verifier update |
| AC-07 | development harness cannot be referenced by product Python | static verifier | `scripts/verify_repository_guidance.py` | pending verifier update |
| AC-08 | `.opencode/` is explicitly development-only and future governed execution must isolate it | static review | `.opencode/README.md`, ADR 0026 | implemented |
| AC-09 | existing Codex/repository workflow remains the source for PRECHECK/IMPLEMENT/AUDIT semantics | static review | `CODEX_RULES.md`, wrapper skill | implemented |

## Negative assertions

- `src/agentsorch/**/*.py` must not reference `.opencode/` or OpenCode
  development-agent names;
- no `.opencode` agent contains `model:` or a provider/model identifier;
- PRECHECK/AUDIT contain `edit: deny`;
- every repository OpenCode agent contains `external_directory: deny` and
  `task: deny`;
- wrapper skill references the canonical Architecture Guardian and does not
  reproduce the invariant catalogue;
- no `opencode.json` is required to make the repository harness work.

## Open questions

none

## Implementation notes

OpenCode currently supports project `AGENTS.md`, project agents under
`.opencode/agents/`, project skills under `.opencode/skills/`, and per-agent
`allow`/`ask`/`deny` permissions. Keep this integration thin so changes in
OpenCode syntax do not become AgentsOrch semantic changes.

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
- residual risks: OpenCode CLI syntax evolves independently and should remain
  isolated to development-harness compatibility details
