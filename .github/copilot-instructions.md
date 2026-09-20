# AgentsOrchNext — GitHub Copilot repository instructions

These are repository-development instructions for GitHub Copilot CLI and
supported Copilot IDE surfaces. They are not AgentsOrch runtime semantics.

Load and follow the shared repository guidance:

@AGENTS.md
@CODEX_RULES.md
@docs/document-authority.md
@.github/COPILOT_DEV_SCOPE.md

## Working contract

Copilot CLI is primarily a coding executor for this repository. Architecture and
semantic decisions may be supplied upstream through the issue, ADRs/contracts,
exec plans, PRECHECK handoffs or explicit technical instructions. Consume those
decisions as the implementation contract; do not reopen frozen architecture
merely because another implementation is possible.

For every material task:

1. resolve every explicit GitHub issue/PR reference to the exact remote task before classification or discovery; if it cannot be resolved, stop with `TASK_RESOLUTION_BLOCKED` instead of inferring task content from branch names or repository-local `issue-*` files;
2. identify the exact issue/task and acceptance criteria;
3. discover current canonical symbols/owners before proposing new abstractions;
4. classify implementation eligibility using `.github/COPILOT_DEV_SCOPE.md`;
5. for architecture-sensitive work, apply the canonical Architecture Guardian
   from `skills/agentsorch-architecture-guardian/SKILL.md`;
6. implement only the active slice, make normal local engineering choices
   within the frozen semantics, and preserve the distinctions in `AGENTS.md`;
7. maintain `AC -> test(s) -> evidence/file`;
8. run impact-aware validation from `AGENTS.md` / `CODEX_RULES.md`;
9. audit the diff as if it were incomplete before claiming completion.

Use the closest subtree `AGENTS.md` for files being changed.

## Native Copilot workflow

Repository custom agents under `.github/agents/` map the shared development
workflow:

- `agentsorch-discover` — canonical contract discovery;
- `agentsorch-precheck` — read-only architecture/scope PRECHECK;
- `agentsorch-implement` — bounded implementation for DIRECT/PRECHECKED work;
- `agentsorch-audit` — read-only REVIEW/AUDIT;
- `agentsorch-doctor` — local harness diagnostics.

For high-risk work, do not collapse PRECHECK and IMPLEMENT into one self-approved
step. PRECHECKED work may still be architecture-sensitive when its semantics were
already frozen upstream. A REVIEW_ONLY classification must stop before repository
edits because a material design decision still remains.

## Tooling

Repository MCP configuration in `.github/mcp.json` exposes development aids
such as Serena, Graphify and Context7. They narrow or verify context; they do not
become architecture authority.

Prefer:

1. Serena for exact symbols/references;
2. Graphify for dependency/architecture neighborhood when available;
3. ast-grep for structural code patterns;
4. ripgrep/text search for literal lookup;
5. source files and canonical docs as final evidence.

Use Context7 only for current third-party API/library behavior.

## Safety

Repository Copilot hooks may deny destructive shell actions such as direct push,
merge, hard reset, clean, privilege escalation or download-and-execute patterns.
Do not work around those guardrails.

Do not pin a model/provider in repository instructions or agent profiles.
Developer-local model selection must remain replaceable.
