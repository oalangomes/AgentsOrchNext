# AgentsOrchNext — GitHub Copilot repository instructions

These are repository-development instructions for GitHub Copilot CLI and
supported Copilot IDE surfaces. They are not AgentsOrch runtime semantics.

Load and follow the shared repository guidance:

@AGENTS.md
@CODEX_RULES.md
@docs/document-authority.md
@.github/COPILOT_DEV_SCOPE.md

## Harness isolation — mandatory

This session runs under GitHub Copilot. Treat `.github/**` as the Copilot-native
development surface.

Do not read or invoke `.opencode/**`, OpenCode agents, OpenCode commands or
OpenCode skills as task guidance unless the active issue explicitly changes or
reviews the OpenCode development harness. Mentions of OpenCode in shared files
such as `AGENTS.md` or `CODEX_RULES.md` describe repository boundaries; they
do not make OpenCode helpers applicable to a Copilot task.

A selected Copilot custom agent owns the active mode. Do not delegate to another
repository custom agent merely because it exists. Delegate only when the active
agent instructions or the task explicitly require it.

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

### DIRECT implementation path

For a `DIRECT` task, prefer the shortest sufficient path:

`resolve task -> classify -> inspect relevant source/tests -> edit -> focused validation`

Do not invoke `agentsorch-discover`, `agentsorch-precheck`,
`agentsorch-audit`, `agentsorch-doctor` or the Architecture Guardian merely
because they are available. Use them only when the task/handoff requires them,
architecture is actually affected, or a concrete repository contradiction
blocks implementation.

Once the target implementation surface and relevant tests are known, edit. Do
not continue broad discovery just because more repository context is available.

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

Serena, Graphify and Context7 are optional development aids. If an optional MCP
server is unavailable, fall back to Copilot-native read/search/execute and source
inspection instead of blocking a bounded task.

Optional tooling must not block a bounded task.

## Safety

Repository Copilot hooks may deny destructive shell actions such as direct push,
merge, hard reset, clean, privilege escalation or download-and-execute patterns.
Do not work around those guardrails.

Do not pin a model/provider in repository instructions or agent profiles.
Developer-local model selection must remain replaceable.
