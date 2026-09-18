# Exec plan — OpenCode developer experience

status: active
issue: n/a
pr: #255
owner: repository development harness

## Goal

Strengthen OpenCode as a practical coder for developing AgentsOrchNext itself,
without implementing the AgentsOrch runtime OpenCode adapter or making OpenCode
architecture authority.

## Authority

- root `AGENTS.md`
- `CODEX_RULES.md`
- `docs/document-authority.md`
- ADR 0026 only for the product/runtime separation boundary
- current OpenCode/Serena documentation for development-tool compatibility

## Boundary

### Starts with

The merged repository harness from PR #60/#63:
discover -> precheck -> implement -> audit.

### Ends with

A stronger local OpenCode development environment with:

- project Serena MCP configuration;
- project-local Graphify MCP with CLI fallback;
- Context7 remote MCP for current third-party documentation;
- ast-grep structural search in the navigation workflow;
- targeted repository-navigation, library-docs and test-evidence skills;
- a read-only environment doctor;
- safe read-only GitHub/Graphify/structural shell commands;
- semantic implementation eligibility for selected development work;
- repository verification that protects the developer harness.

## Non-goals

- no `src/agentsorch/**` product/runtime behavior change;
- no `OpenCodeCliAdapter` or issue #33 implementation;
- no runtime `CapabilityBinding`;
- no model/provider pin;
- no user-global OpenCode configuration mutation;
- no automatic Graphify MCP requirement;
- no migration of the compatibility baseline to OpenCode V2 syntax.

## Acceptance evidence

| AC | Behavior | Evidence | Status |
|---|---|---|---|
| AC-01 | OpenCode gets project semantic navigation through Serena | `opencode.json` | implemented |
| AC-02 | OpenCode can use targeted repo navigation | `agentsorch-repository-navigation` skill | implemented |
| AC-03 | OpenCode has behavioral test/evidence guidance | `agentsorch-test-evidence` skill | implemented |
| AC-04 | Environment readiness is diagnosable without edits | `agentsorch-doctor` + command | implemented |
| AC-05 | Safe read-only development commands avoid repeated approvals | repository agents | implemented |
| AC-06 | OpenCode implementation remains selected/bounded | `.opencode/DEV_SCOPE.md` | implemented |
| AC-07 | Repository config does not pin model/provider | verifier + `opencode.json` | implemented |
| AC-08 | Runtime remains isolated from development harness | no `src/agentsorch/**` changes | implemented |
| AC-09 | Graphify exposes local graph tools without hardcoded machine paths | `opencode.json` + `scripts/opencode_graphify_mcp.py` | implemented |
| AC-10 | ast-grep is available as structural-navigation fallback | navigation skill + agent permissions + doctor | implemented |
| AC-11 | Context7 provides current third-party docs without committed credentials | `opencode.json` + library-docs skill | implemented |
| AC-12 | Context7 cannot become AgentsOrch semantic authority by guidance | `agentsorch-library-docs` + shared rules | implemented |

## Validation

```bash
git diff --check
python scripts/verify_repository_guidance.py
```

Repository CI is the executable validation authority.

## Completion record

- final status: pending CI
- merged PR: pending
- residual risk: local smoke should confirm the installed OpenCode version can
  start the configured Serena MCP and load the project skills/commands.
