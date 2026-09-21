# CODEX_RULES.md - Detailed repository development rules

This guide expands the root `AGENTS.md` for Codex, OpenCode and other coding agents developing AgentsOrchNext.

The filename is historical. The workflow below is shared repository guidance and is not Codex-specific product architecture.

## Navigation

- `AGENTS.md`: short repository map and frozen distinctions.
- closest subtree `AGENTS.md`: local rules for `src/agentsorch/`, `tests/` or `docs/`.
- `docs/document-authority.md`: mandatory architecture authority order.
- `docs/exec-plans/`: stable task handoff for material work.
- `skills/agentsorch-architecture-guardian/`: canonical development-only architecture reviewer.
- active-harness native guidance: GitHub Copilot uses `.github/**`; OpenCode
  uses `opencode.json` + `.opencode/**`. These native helpers are not
  cross-applicable merely because shared guidance mentions them.
- `.github/PULL_REQUEST_TEMPLATE.md`: completion/evidence contract.
- `.agentsorch/config.yaml`: current product configuration, unrelated to this development harness.

## Three development modes

Use these as modes of work, not product agents.

### PRECHECK

Before material architecture/runtime work:

1. read the issue and exact ACs;
2. identify affected canonical contracts/ADRs;
3. read the active exec plan when present;
4. run/use `$agentsorch-architecture-guardian` PRECHECK for architecture-affecting work;
5. list invariants at risk, negative failure modes and explicit non-goals;
6. resolve documented conflicts before coding when possible.

PRECHECK must not silently invent a missing architectural decision.

### IMPLEMENT

During implementation:

- implement only the active issue/slice;
- prefer the smallest change satisfying the canonical contract;
- never let executor/provider output become governance authority;
- never introduce a lossy adapter for convenience;
- use clearly named internal/resolved helpers instead of redefining canonical primitives;
- preserve replay, provenance, concurrency and compatibility invariants;
- keep the AC evidence matrix current as tests are added.

For material work, update the active exec plan with task-specific discoveries. Do not copy or redefine normative architecture there.

### AUDIT

Before declaring the PR complete, assume the implementation is incomplete and try to break it.

Use `$agentsorch-architecture-guardian` REVIEW/AUDIT when architecture is affected and explicitly inspect:

- hidden authority in executor/provider/helper code;
- check-then-act/TOCTOU around governed mutations;
- lossy canonicalization or invented adapter fields;
- implicit defaults where contracts require explicit configuration;
- future-slice scope drift;
- replay side effects;
- missing negative assertions;
- benchmark/reference-pack-specific hardcode;
- development tooling leaking into runtime;
- tracking-number-based tests whose names do not explain the protected behavior.

A green suite is input to AUDIT, not its conclusion.

## Development harness isolation

This file defines shared engineering behavior, not a universal catalogue of
tools to invoke.

GitHub Copilot CLI and OpenCode each have native project configuration. When one
harness is active, do not inspect or invoke the other harness's agents, skills,
commands, MCP configuration or hooks as part of an ordinary implementation
task. Cross-harness files are relevant only when the active issue explicitly
changes or reviews that development harness.

Harness-native configuration may refine tool availability, permissions and
workflow ergonomics, but it must not redefine AgentsOrch product semantics or
architecture authority.

For a bounded `DIRECT` task, the active IMPLEMENT path should prefer the
shortest sufficient workflow:

`task resolution -> eligibility -> targeted source/test discovery -> edit -> focused validation`

Do not invoke peer discovery/precheck/audit/doctor modes or architecture-review
skills merely because they exist. Use those modes when the task or handoff
requires them, when architecture is actually affected, or when concrete
repository evidence blocks implementation.

For `PRECHECKED` work, consume the approved technical handoff and validate it
against current source. For `REVIEW_ONLY`, stop before edits and return the
unresolved architectural decision.

Development harnesses remain distinct from product/runtime execution. In
particular, ADR 0026 governs AgentsOrch runtime OpenCode execution independently
of the interactive repository harness.

## Acceptance evidence

For every material acceptance criterion use:

`AC -> test(s) -> evidence/file`

Do not group multiple ACs into a generic statement such as `AC-02..AC-10 covered by suite`.

The PR body must contain one row per applicable AC.

Test traceability must not replace semantic naming. New or materially reworked test modules, test functions/classes, fixtures, and helpers must describe the behavior/invariant they prove without depending on issue, PR, benchmark, phase, slice, or AC numbers for meaning. Tracking identifiers belong in evidence metadata, comments/docstrings, markers, or PR/commit text; they are not the primary test identity.

## Negative assertions

For failure/blocking/concurrency scenarios, assert forbidden effects did not occur where applicable:

- no executor/provider call;
- no Artifact approval;
- no StageOutcome;
- no Transition;
- no terminal completion;
- no orphan/duplicate domain mutation;
- no replay side effect.

`assert raises(...)` is insufficient when the system could have mutated state before raising.

## Contract and schema evolution

Before changing persisted/public semantics:

1. identify the authoritative contract;
2. determine whether the existing schema represents the semantics losslessly;
3. if not, use the repository's next explicit contract version rather than a lossy adapter;
4. preserve previous readers/upcasters where compatibility is promised;
5. add semantic round-trip/compatibility proof;
6. document the evolution in the PR.

Never call an adapter lossless merely because its output passes JSON Schema validation.

## Architecture Guardian

`agentsorch-architecture-guardian` is a reviewer for development of this repository. It is not an AgentsOrch runtime `AgentDefinition`, RoleProfile, ContextProfile, executor, provider, skill registry entry or builtin.

Use it to challenge architecture before/after material changes. Do not modify `src/agentsorch` to make the development skill executable by the product.

## Exec plans

Use `docs/exec-plans/TEMPLATE.md` for architectural/multi-step work likely to span sessions or reviews.

Exec plans capture:

- scope/start/end boundary;
- authoritative sources;
- frozen task-specific decisions;
- explicit non-goals;
- failure modes;
- AC evidence;
- unresolved questions.

They are development handoffs, not normative product documents.

## Quality gates

Use the impact-aware repository harness instead of running the full suite twice
during the normal coder loop:

```bash
# Iteration feedback.
python scripts/local_validation.py fast

# Required local gate before push.
python scripts/local_validation.py pre-push
```

The pre-push plan is deterministic: it derives changed paths from the branch and
worktree, reuses the CI shard partition, runs changed tests plus affected
regressions, and applies lint/type/build checks when applicable. It does not
replace task-specific focused AC tests.

Legacy exec-plan boilerplate that lists a plain full pytest followed by another
full coverage pytest is superseded by this root policy. Treat full local
validation as required only when the active issue explicitly requires that
evidence, when reproducing CI, or when CI is unavailable.

Do not run local full coverage on every implementation iteration or push. Use it
only when the active issue explicitly requires local full evidence, when
reproducing CI, or when GitHub Actions is unavailable:

```bash
python scripts/local_validation.py full
```

The full mode executes one pytest branch-coverage pass with xdist, avoiding the
historical duplicate plain-full + coverage-full execution. GitHub Actions
remains the authoritative full-suite, aggregate-coverage, package and integration
gate for pull requests and main.

For diagnosing slow tests:

```bash
python scripts/local_validation.py profile
```

Coverage may not regress without explicit technical justification, but coverage
percentage is not a substitute for behavioral evidence.

## Security

- Never expose tokens, secrets or credentials in code, logs, events, snapshots or PR text.
- Persist secret handles/refs instead of plaintext when runtime contracts require credentials.
- Treat network/cross-repository access as governed behavior.

## Branch / PR discipline

- Verify the branch is based on the intended `main` state before material work.
- Prefer small, reviewable commits/changes.
- Follow `.github/PULL_REQUEST_TEMPLATE.md`.
- Use `Closes #<number>` only if the issue is fully satisfied.
- If an AC remains partial, keep the issue open and document the exact gap.

## Product command bootstrap

If product commands are needed and `.agentsorch/config.yaml` is absent, use the currently supported `agentsorch init` behavior. Legacy `run-agent`, `run-pipeline`, policy/config directories or auxiliary agents are not prerequisites unless they actually exist in the current product/runtime.

## Final rule

When authoritative documentation does not answer a material question, prefer an explicit open question/decision over a hidden implementation default.
