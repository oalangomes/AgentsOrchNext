# OpenCode development harness

This directory configures OpenCode for **developing AgentsOrchNext itself**.
It is development tooling, not AgentsOrch product/runtime configuration.

OpenCode consumes the repository root `AGENTS.md` natively. The detailed shared
workflow remains in `CODEX_RULES.md`; this directory maps that existing
repository-owned guidance onto OpenCode-native development helpers.

## Compatibility baseline

Repository agents intentionally live under `.opencode/agent/` (singular).
OpenCode 1.0.190 discovers that path, while current OpenCode also accepts it.
Do not move these files to the newer plural-only-looking `.opencode/agents/`
layout without deliberately changing the supported development baseline.

Repository commands intentionally live under `.opencode/command/` (singular).
OpenCode 1.0.190 loads `command/**/*.md` and treats plural `commands/` as an
invalid compatibility directory. Current OpenCode documentation may show the
newer plural layout; do not migrate while 1.0.190 remains the repository
baseline.

The agent files use both the older `tools:` enable/disable map and the supported
permission controls needed by this harness. They avoid pinning a model/provider
and avoid depending on newer fine-grained permission keys where the same safety
property can be expressed compatibly.

Current OpenCode can discover project skills from `.opencode/skills/`. Older
OpenCode versions may not expose that project skill discovery consistently, so
every architecture-sensitive agent also has an explicit fallback: read
`skills/agentsorch-architecture-guardian/SKILL.md` directly and apply the same
PRECHECK/REVIEW contract.

The canonical skill under `skills/` remains the source of truth either way.

## Project developer configuration

The repository now includes root `opencode.json` as **development-only**
OpenCode configuration. It intentionally does not pin a model/provider.

It currently:

- starts the project-local Serena MCP integration with
  `--project-from-cwd --context=agent`;
- starts a local read-only Graphify MCP over the current
  `graphify-out/graph.json` through `scripts/opencode_graphify_mcp.py`;
- connects the official Context7 remote MCP endpoint for current third-party
  library/framework documentation;
- gives Serena/Graphify suitable startup timeouts;
- ignores noisy build/cache/graph directories in OpenCode's file watcher.

Graphify MCP requires the locally installed `graphifyy` tool to include its
`mcp` extra. The launcher derives the Python interpreter from the installed
`graphify` console script instead of hardcoding a developer-specific path.

This configuration belongs to developing AgentsOrchNext. ADR 0026 governed
runtime execution must isolate it rather than inherit it as runtime policy.

Serena is the primary symbol/reference integration. Graphify provides repeated
graph traversal/impact queries when a current local graph exists. ast-grep
remains a CLI structural-search tool rather than an MCP server. Context7 is for
external dependency docs only and never owns AgentsOrch architecture semantics.

## Development agents

- `agent/agentsorch-discover.md` — read-only canonical contract discovery;
- `agent/agentsorch-precheck.md` — read-only architecture/task PRECHECK;
- `agent/agentsorch-implement.md` — primary implementation mode with edits
  enabled while shell/network are bounded or approval-gated;
- `agent/agentsorch-audit.md` — read-only REVIEW/AUDIT with safe validation
  commands;
- `agent/agentsorch-doctor.md` — read-only local development-environment
  diagnostics.

The agents deliberately do not pin a model or provider. Model/provider selection
belongs to the developer's OpenCode environment and must not become repository
architecture.

## Bounded implementation scope

OpenCode is intentionally **not** the default implementation path for every
AgentsOrchNext change.

`.opencode/DEV_SCOPE.md` classifies implementation work as:

- `DIRECT` — bounded work derived from existing contracts;
- `PRECHECKED` — product/runtime work allowed only after a separate
  discovery/PRECHECK handoff proves the slice can reuse existing canonical
  semantics;
- `REVIEW_ONLY` — authority-defining or cross-cutting work where OpenCode may
  discover, precheck and audit, but must not edit.

The classification is semantic, not path-based. Diff size and model strength do
not lower the risk class.

## Slash commands

For repeatable workflows, compatibility-baseline project commands live under
`.opencode/command/`:

- `/agentsorch-discover <task>` — produce the Contract Discovery Report;
- `/agentsorch-precheck <task>` — run canonical Architecture Guardian PRECHECK;
- `/agentsorch-implement <task>` — implement one prechecked slice;
- `/agentsorch-audit <scope>` — audit a diff/branch/task without editing;
- `/agentsorch-doctor` — verify OpenCode, Serena/MCP, optional Graphify,
  GitHub CLI and Python quality-tool readiness.

These commands intentionally do not pin a model. Select the desired model in the
OpenCode environment (for example through `/models`) before running them.

## Contract Discovery Gate

Architecture-sensitive implementation must not begin from an ADR noun and infer
new Python types from memory. Before the first edit, the developer/model must map:

`concept -> canonical symbol -> owner file -> current consumer`

and, when relevant:

`configuration -> loader/parser -> schema/model -> bootstrap tests`.

The discovery step also checks for Python import collisions such as a new
`executors/__init__.py` shadowing an existing `executors.py` module. If a required
canonical owner cannot be located, the correct result is an architecture gap,
not a newly invented replacement contract.

## Evidence discipline

Behavioral acceptance criteria require behavioral proof. The harness rejects as
insufficient evidence:

- `assert True`;
- comment-only or empty tests;
- existence-only checks for behavior requirements;
- constructing an object without asserting observable semantics;
- verifiers that count files/markers and then declare behavioral ACs complete;
- avoidable skips where a fake, injected runner or temporary workspace could
  provide deterministic proof.

Negative requirements must prove the forbidden side effect did not happen.

## Model strategy

AgentsOrchNext is architecture-heavy enough that one model tier should not be
used for every step.

Recommended operating policy:

- **discovery / PRECHECK / architecture AUDIT:** use the strongest reasoning and
  tool-calling model you are willing to pay for;
- **material implementation:** use a strong coding model, preferably after a
  discovery/precheck handoff exists;
- **mechanical refactors, grep-driven edits, formatting and focused tests:** a
  cheaper or local coding model is appropriate;
- **high-risk review:** when practical, use a different strong model family from
  the implementation model to reduce correlated mistakes.

Do not encode current vendor/model names into repository architecture. The model
market changes faster than this repository's contracts; use OpenCode's current
`/models` catalogue and developer-local configuration.

## Development skills

OpenCode can load focused project skills on demand:

- `agentsorch-architecture-guardian` — bridge to the canonical repository
  architecture reviewer;
- `agentsorch-repository-navigation` — targeted Serena/Graphify/ast-grep/ripgrep
  navigation before broad reads;
- `agentsorch-test-evidence` — behavioral and negative-evidence test workflow;
- `agentsorch-library-docs` — Context7-backed current documentation for
  third-party libraries/frameworks with an explicit AgentsOrch authority
  boundary.

For compatibility with older OpenCode installations, the agents can read these
project `SKILL.md` files directly when project-skill discovery is unavailable.

### Architecture Guardian bridge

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

## Local readiness

From OpenCode, run:

```text
/agentsorch-doctor
```

Outside OpenCode, the most useful manual checks are:

```bash
opencode --version
opencode mcp list
serena --help
graphify --version
ast-grep --version
```

If Serena is not available on `PATH`, install/configure it before relying on
semantic navigation. The repository already owns `.serena/project.yml`.

For local Graphify MCP support, the installed Graphify version must include its
`mcp` extra. `/agentsorch-doctor` should preserve the detected local version
when suggesting a reinstall so enabling MCP does not silently upgrade Graphify.

Then rebuild/update `graphify-out/graph.json` as usual.

Context7 uses its official remote MCP endpoint and keeps credentials out of the
repository. If OpenCode reports that authentication is required, run:

```bash
opencode mcp auth context7
```

Graphify degrades to CLI/source navigation when its MCP cannot start. Context7
is needed only when a task depends on current third-party documentation.

## Workflow

For material architecture/runtime changes:

1. classify the task using `.opencode/DEV_SCOPE.md`;
2. run `/agentsorch-discover <task>`;
3. run `/agentsorch-precheck <task>` and resolve every blocker;
4. invoke `/agentsorch-implement <task>` only for `DIRECT` or eligible
   `PRECHECKED` work;
5. for `REVIEW_ONLY`, hand implementation to the explicitly selected
   implementation path and keep OpenCode read-only;
6. run `/agentsorch-audit <scope>`;
7. run the repository quality gates from `AGENTS.md` / `CODEX_RULES.md`;
8. keep the PR `AC -> test(s) -> evidence/file` matrix current.

For a truly small mechanical change, discovery/precheck can be proportionate,
but canonical ownership and namespace-collision checks still apply before
introducing new domain types or Python packages.
