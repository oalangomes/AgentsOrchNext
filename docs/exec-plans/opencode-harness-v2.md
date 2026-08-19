# Exec plan — OpenCode repository harness v2

status: active
issue: n/a
pr: pending
owner: ChatGPT

## Goal

Harden the repository-owned OpenCode development harness so architecture-sensitive
work discovers and reuses canonical AgentsOrchNext contracts before editing, and
so repository guidance verification rejects two concrete regression classes:
canonical contract redefinition and Python module/package namespace collisions.

## Authority and required reading

- `docs/document-authority.md`
- root `AGENTS.md`
- `CODEX_RULES.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `.opencode/README.md`

## Boundary

### Starts with

The merged OpenCode repository harness from PR #60: PRECHECK, IMPLEMENT, AUDIT and
Architecture Guardian discovery bridge.

### Ends with

A development-only `discover -> precheck -> implement -> audit` workflow,
OpenCode slash commands for those stages, stricter evidence instructions, and CI
checks that protect canonical class ownership and Python import namespaces.

## Non-goals / forbidden expansion

- no AgentsOrch runtime OpenCode executor implementation;
- no change to ADR 0026 product semantics;
- no provider/model pin committed to the repository;
- no product agent/profile/executor/capability binding registration;
- no automatic subagent orchestration in the compatibility baseline.

## Frozen decisions

- `.opencode/` remains development tooling only.
- `.opencode/agent/` singular remains the OpenCode 1.0.190 compatibility baseline.
- `.opencode/command/` singular remains the OpenCode 1.0.190 command compatibility baseline.
- model/provider selection remains developer-local.
- canonical Architecture Guardian semantics remain owned by `skills/`, not copied
  into `.opencode/`.
- architecture gaps are reported; they are not solved by inventing parallel
  canonical-looking contracts.

## Affected contracts / files

- `.opencode/README.md`
- `.opencode/agent/agentsorch-discover.md`
- `.opencode/agent/agentsorch-precheck.md`
- `.opencode/agent/agentsorch-implement.md`
- `.opencode/agent/agentsorch-audit.md`
- `.opencode/command/agentsorch-*.md`
- `scripts/verify_repository_guidance.py`

## Risks and failure modes

- overfitting the harness to ADR 0026 instead of enforcing reusable repository
  architecture hygiene;
- breaking the OpenCode 1.0.190 development compatibility baseline;
- accidentally pinning volatile vendor/model names in repository configuration;
- verifier false positives if canonical owners or intentional Python namespaces
  change without explicit guidance evolution.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | OpenCode has a read-only canonical discovery stage before PRECHECK/IMPLEMENT | repository guidance verifier markers | `.opencode/agent/agentsorch-discover.md` | implemented |
| AC-02 | Repeatable OpenCode commands expose discover/precheck/implement/audit without model pins | repository guidance verifier markers/model-pin checks | `.opencode/command/agentsorch-*.md` | implemented |
| AC-03 | Implementation guidance forbids duplicate canonical primitives and placeholder evidence | repository guidance verifier markers | `.opencode/agent/agentsorch-implement.md` | implemented |
| AC-04 | Audit guidance explicitly checks duplicate contracts, loader compatibility and namespace shadowing | repository guidance verifier markers | `.opencode/agent/agentsorch-audit.md` | implemented |
| AC-05 | CI guidance fails when a protected canonical class is redefined outside its owner | `verify_canonical_class_ownership` | `scripts/verify_repository_guidance.py` | implemented |
| AC-06 | CI guidance fails on sibling `name.py` and `name/__init__.py` import collisions | `verify_python_namespace_collisions` | `scripts/verify_repository_guidance.py` | implemented |
| AC-07 | No OpenCode agent/command pins a model/provider | `verify_opencode_harness` | `scripts/verify_repository_guidance.py` | implemented |
| AC-08 | Compatibility baseline rejects plural `.opencode/agents/` and `.opencode/commands/` directories | `verify_opencode_harness` | `scripts/verify_repository_guidance.py` | implemented |

## Negative assertions

- no file under `src/agentsorch` imports or references the OpenCode development harness;
- no model/provider is pinned in repository OpenCode agents or commands;
- no `.opencode/agents/` plural directory is introduced while 1.0.190 remains the baseline;
- no `.opencode/commands/` plural directory is introduced while 1.0.190 remains the baseline;
- no product/runtime contract is added or changed by this slice.

## Open questions

none

## Implementation notes

The stronger harness is intentionally model-neutral. Current model recommendations
belong in developer guidance/conversation rather than frozen repository contracts
because available coding models change quickly.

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

- final status: pending validation
- merged PR: pending
- residual risks: OpenCode 1.0.190 slash-command behavior should be smoke-tested in the user's local installation
