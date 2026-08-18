# Exec plan — #49 Codex repository guidance + architecture guardrails

status: active
issue: #49
pr: pending
owner: repository development harness

## Goal

Make coding agents working on AgentsOrchNext more coherent by moving stable architectural/process context from ad-hoc prompts into repository-owned guidance, review tooling and mechanical checks.

## Authority and required reading

- `docs/document-authority.md`
- root `AGENTS.md`
- `CODEX_RULES.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`

## Boundary

### Starts with

Existing root `AGENTS.md`, `CODEX_RULES.md` and Architecture Guardian development skill.

### Ends with

Hierarchical repository instructions, exec-plan convention, PR evidence template and CI-enforced repository-guidance guardrail.

## Non-goals / forbidden expansion

- no AgentsOrch runtime agent/profile/executor/provider;
- no `src/agentsorch` product feature;
- no automatic merge agent;
- no new lifecycle primitive;
- no modification of Slice 0/01 runtime behavior.

## Frozen decisions

- repository development tooling stays outside product semantics;
- `docs/document-authority.md` remains authoritative for architecture precedence;
- Architecture Guardian is reused instead of creating a parallel architecture-agent system;
- material PRs use `AC -> test(s) -> evidence/file`;
- negative Harness assertions are first-class evidence.

## Affected contracts / files

Development tooling only:

- `AGENTS.md` / `CODEX_RULES.md`;
- subtree `AGENTS.md` files;
- `docs/exec-plans/`;
- `.github/PULL_REQUEST_TEMPLATE.md`;
- `.github/workflows/repository-guidance.yml`;
- `scripts/verify_repository_guidance.py`.

## Risks and failure modes

- guidance becomes another competing architecture source;
- repository skill leaks into runtime/product semantics;
- PR template becomes checkbox theater instead of traceable evidence;
- mechanical guardrail imports runtime or hardcodes product behavior;
- duplicate agent/reviewer concepts are created instead of reusing Architecture Guardian.

## Acceptance evidence

| AC | Behavior to prove | Test/evidence | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | root map points to authority/invariants/workflow | static guardrail | `AGENTS.md`, `scripts/verify_repository_guidance.py` | implemented |
| AC-02 | runtime subtree rules protect generic core | static guardrail | `src/agentsorch/AGENTS.md` | implemented |
| AC-03 | tests require positive + negative architecture proof | static guardrail | `tests/AGENTS.md` | implemented |
| AC-04 | docs subtree preserves authority hierarchy | static guardrail | `docs/AGENTS.md` | implemented |
| AC-05 | PRECHECK/IMPLEMENT/AUDIT workflow documented | static guardrail | `CODEX_RULES.md` | implemented |
| AC-06 | exec-plan convention/template exists | static guardrail + dogfood plan | `docs/exec-plans/` | implemented |
| AC-07 | PR requires per-AC evidence | static guardrail | `.github/PULL_REQUEST_TEMPLATE.md` | implemented |
| AC-08 | mechanical repository guidance verifier exists | direct execution/CI | `scripts/verify_repository_guidance.py` | implemented |
| AC-09 | CI runs verifier | Actions | `.github/workflows/repository-guidance.yml` | implemented |
| AC-10 | development harness not referenced by product Python | verifier scan | `scripts/verify_repository_guidance.py` | implemented |
| AC-11 | no product agent/registry entries created | diff review | development-only paths | implemented |

## Negative assertions

- `src/agentsorch/**/*.py` must not reference Architecture Guardian skill, exec plans or CODEX rules;
- no product defaults/registries are modified;
- no runtime import is needed by the guidance verifier.

## Open questions

none

## Validation

```bash
git diff --check
python scripts/verify_repository_guidance.py
```

Existing CI remains responsible for product lint/typecheck/test/build; the new guidance workflow is intentionally stdlib-only and independent.

## Completion record

- final status: pending CI/review
- merged PR: pending
- residual risks: guidance quality must continue to be maintained as architecture evolves
