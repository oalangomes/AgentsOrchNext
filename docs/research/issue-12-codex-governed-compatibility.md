# Issue 12 Codex governed-execution compatibility investigation

## Status and scope

This document records the Foundation A2 compatibility investigation for the
Codex CLI boundary:

```text
ExecutionContextEnvelope
  -> ProcessBackedLifecycleExecutor
  -> mechanical executor adapter
  -> Codex CLI
```

It is a descriptive research result, not a lifecycle contract or an
implementation plan. It does not change lifecycle authority, execution policy,
Product Gate preflight, or the fail-closed A1 compatibility profile. AgentsOrch
remains lifecycle authority; Codex remains a replaceable executor that can
return only proposal and operational evidence.

The conclusion applies to the exact installed executable and environment below.
It does not claim that an older or future Codex release has the same behavior.

Classification terms used throughout:

- **PROVEN**: established by exact-version source, local observation, or both;
- **INFERRED**: supported by evidence but not demonstrated across the full
  security boundary;
- **UNKNOWN**: no sufficient evidence for a compatibility claim.

For certification, `INFERRED` and `UNKNOWN` are failures. Prompt instructions
are never counted as mechanical enforcement.

## Repository and authority baseline

The investigation used repository commit
`43d0cf0655c6cece436d871bbdd844b0b2492488`. The local branch and
`origin/main` resolved to that same commit at the start of the investigation.
The A1 branch `codex/issue-12-process-backed-lifecycle-executor` resolved to
`01df9eab2698bb98a09384e72e38ec0ae2d5589f`, was an ancestor of
`origin/main`, and had no remaining diff against `origin/main`. A1 is therefore
present on current main; no branch-only interpretation was needed.

The architectural reading followed `docs/document-authority.md` and included:

- ADR 0016, `ExecutionContextEnvelope`;
- ADR 0018, execution policy;
- ADR 0026, the governed executor adapter boundary;
- ADR 0032, the current event-driven governed execution decision;
- `docs/exec-plans/issue-12-process-backed-lifecycle-executor.md`;
- `src/agentsorch/execution/adapters.py`;
- `src/agentsorch/execution/lifecycle_process.py`;
- `benchmarks/006/product-gate/preflight.py`.

The A1 code truthfully declares the installed Codex adapter unavailable for
governed execution:

```text
profile = codex-cli-project-config-isolation-unavailable
governed_execution_supported = false
project_configuration_isolated = false
structured_output = true
```

`require_lifecycle_adapter_compatibility()` also requires every granted
permission to be supported and every denied permission to be mechanically
enforced. Binary presence alone cannot satisfy that check.

## Environment and installed Codex facts

| Fact | Observed value | Classification |
| --- | --- | --- |
| Date of investigation | 2026-09-15, America/Sao_Paulo | PROVEN |
| Host | Ubuntu 24.04 on WSL2, Linux 6.6.87.2, x86-64 | PROVEN |
| Executable selected by `PATH` | `/home/alangomes/.local/bin/codex` | PROVEN |
| Resolved executable | `/home/alangomes/.codex/packages/standalone/releases/0.153.2-x86_64-unknown-linux-musl/bin/codex` | PROVEN |
| Version | `codex-cli 0.153.2` | PROVEN |
| Binary | static PIE ELF x86-64, stripped | PROVEN |
| SHA-256 | `f8786262ebc0fa1337448a2977332beadec66c8d0cda0ce973c7849766d7943c` | PROVEN |
| Exact upstream tag | `rust-v0.153.2` | PROVEN |
| Exact upstream source commit | `657a993cbee87acf52d14b758ce49dbd46d1b8eb` | PROVEN |
| Newer cached release reported by doctor | `0.154.0`; not installed or tested | PROVEN |

Multiple other Codex launchers existed on `PATH` (npm, snap, and an IDE
extension). Certification would need to resolve and hash the executable before
each execution rather than trust the command name.

### Relevant CLI surface

Local `codex --help`, `codex exec --help`, `codex features list`, and
`codex doctor --json` established the following:

- `codex exec` accepts a prompt from stdin when the positional prompt is absent
  or `-` is used;
- `--json` makes stdout a JSONL event stream;
- `--output-schema FILE` requests a schema-conforming final response;
- `--ephemeral` suppresses session rollout persistence;
- `--ignore-user-config` skips `$CODEX_HOME/config.toml` but explicitly retains
  use of `CODEX_HOME` for authentication;
- `--ignore-rules` skips user and project execpolicy `.rules` files;
- `--sandbox` accepts `read-only`, `workspace-write`, and
  `danger-full-access`;
- `--model` and `-c model_reasoning_effort=...` select model and effort;
- `--search` enables native web search and its help explicitly says that the
  tool has no per-call approval;
- `--enable` and `--disable` set feature flags for one invocation;
- no public `--ignore-project-config`, `--no-project-config`, or `--no-mcp`
  option is exposed;
- on this build, `--ask-for-approval never` was rejected when placed after
  `exec`, while `codex --ask-for-approval never exec ...` worked.

The exact-version implementation confirms stdin prompt transport, JSONL,
ephemeral mode, user-config suppression, and rules suppression in
[`codex-rs/exec/src/cli.rs`](https://github.com/openai/codex/blob/657a993cbee87acf52d14b758ce49dbd46d1b8eb/codex-rs/exec/src/cli.rs#L17-L70).
The official non-interactive-mode documentation independently describes stdin,
JSONL, output schemas, `--ignore-user-config`, `--ignore-rules`, and ephemeral
execution: [Non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode).

The current repository's `.codex/config.toml` selected `approval_policy =
"on-request"`, `sandbox_mode = "workspace-write"`, and disabled workspace
network access. The global user config selected a model, enabled multi-agent and
plugins, configured two MCP servers, and marked this repository trusted. Those
values were inspected with secret values omitted. No `/etc/codex/config.toml`
or `/etc/codex/requirements.toml` was present. The process environment contained
Codex session/origin variables, `CODEX_PERMISSION_PROFILE`, `CODEX_OSS_BASE_URL`,
`HOME`, `PATH`, `SHELL`, `TERM`, and XDG variables. These ambient facts must not
be inherited by a governed child accidentally.

`codex doctor --json` is diagnostic, not a pure offline inspection: the local
run performed provider reachability checks. It was not treated as evidence of
network denial.

## A1 requirements applied to Codex

A1 resolves an explicit partition over these executor permissions:

```text
workspace_read
workspace_write
shell
network
direct_web_tools
external_directories
plugins
mcp
persistent_sessions
subagents
```

The non-mutable executor can never grant `workspace_write`. For a governed
read-only execution it must allow workspace reads when granted while denying
all ungranted capabilities mechanically and independently. In particular:

- filesystem read is not an implicit shell grant;
- provider transport is not an implicit direct-web grant;
- a working directory is not an external-directory grant;
- installed or discovered agents, skills, plugins, and MCP servers are not
  AgentsOrch capabilities;
- an interactive `ask` state is not an authorization decision for headless
  execution;
- executor output is not approval, a gate evaluation, a stage outcome, a
  transition, or canonical Demand state.

## Configuration and instruction discovery model

### Configuration precedence

The exact-version loader documents the following effective precedence, highest
first:

1. legacy MDM-managed `managed_config.toml`;
2. legacy file-managed `managed_config.toml`;
3. session flags and CLI `-c` overrides;
4. trusted project `.codex/config.toml` files, from repository root toward cwd,
   with the closest winning;
5. selected user profile;
6. user `$CODEX_HOME/config.toml`;
7. enterprise cloud-managed config bundle;
8. system `/etc/codex/config.toml`;
9. packaged defaults.

The public documentation presents the non-legacy order as CLI, project,
profile, user, cloud-managed, system, and built-in defaults, and states that
untrusted projects skip project `.codex/` config, hooks, and rules:
[Config basics](https://learn.chatgpt.com/docs/config-file/config-basic).
The exact-version source adds the legacy managed layers above CLI session
flags: [`loader/README.md`](https://github.com/openai/codex/blob/657a993cbee87acf52d14b758ce49dbd46d1b8eb/codex-rs/config/src/loader/README.md#L20-L43).
The documentation was current when consulted and can describe surfaces newer
than 0.153.2; exact-version source and observed behavior control any conflict
in this compatibility result.

The loader has an internal `LoaderOverrides.ignore_project_config` switch whose
comment says that it skips project-root discovery and every project layer:
[`state.rs`](https://github.com/openai/codex/blob/657a993cbee87acf52d14b758ce49dbd46d1b8eb/codex-rs/config/src/state.rs#L51-L57).
However, `codex exec` only maps the public user-config and rules switches into
`LoaderOverrides`; it leaves `ignore_project_config` at its default `false`:
[`exec/src/lib.rs`](https://github.com/openai/codex/blob/657a993cbee87acf52d14b758ce49dbd46d1b8eb/codex-rs/exec/src/lib.rs#L251-L338).
The loader then discovers project layers whenever that internal field is false:
[`loader/mod.rs`](https://github.com/openai/codex/blob/657a993cbee87acf52d14b758ce49dbd46d1b8eb/codex-rs/config/src/loader/mod.rs#L364-L430).

Therefore `--ignore-user-config` does not mean project-config isolation. It
usually removes user-stored project trust, which can make a project layer
inactive, but it does not prohibit another applicable non-project source from
establishing trust and it does not disable other project discovery paths.
Relying on an absent trust record is not a mechanical exclusion guarantee.

### Inputs outside ordinary `config.toml`

| Source | Discovery or influence | Can current `codex exec` exclude it completely? | Classification |
| --- | --- | --- | --- |
| User config | `$CODEX_HOME/config.toml` | Yes, with `--ignore-user-config`; auth still uses `CODEX_HOME` | PROVEN |
| User profile | selected explicitly by `--profile` | Avoid selecting it; no profile was used | PROVEN |
| Project config | trusted `.codex/config.toml` from root to cwd | No public project-layer skip | PROVEN |
| Project rules | user/project `.rules` | Yes, with `--ignore-rules` | PROVEN |
| Project `AGENTS.md` | concatenated from project root to cwd | `-c project_doc_max_bytes=0` suppressed it locally, but there is no dedicated isolation flag | PROVEN |
| Repository skills | `.agents/skills` from cwd to repository root | No effective one-shot exclusion was found | PROVEN |
| User skills | `$CODEX_HOME/skills` and `$HOME/.agents/skills` | Temporary `HOME` and `CODEX_HOME` remove user-owned roots, but packaged system skills remain | PROVEN |
| Admin skills | `/etc/codex/skills` | No dedicated CLI exclusion was found | PROVEN |
| MCP | config layers and plugins | No global clear/deny switch; tables merge | PROVEN |
| Plugins/apps | config, marketplaces, caches, features | Feature flags exist; complete exclusion across all plugin surfaces was not demonstrated | UNKNOWN |
| Environment | executable, home, auth, proxy/provider, shell environment, diagnostics | A1 can launch with an explicit environment; the required minimal authenticated set is not yet certified | INFERRED |
| Managed requirements/config | system, enterprise, and legacy managed sources | Some constrain behavior; legacy managed config can outrank CLI. Exact deployment must be audited | PROVEN |
| Persistent state | rollout files, SQLite/history, caches, installation ID, shell snapshots | `--ephemeral` suppresses rollout/session history, not every filesystem write under `CODEX_HOME` | PROVEN |

Project instruction discovery is independent of the ordinary project-config
merge. The source walks for `AGENTS.md` from project root to cwd in
[`agents_md.rs`](https://github.com/openai/codex/blob/657a993cbee87acf52d14b758ce49dbd46d1b8eb/codex-rs/core/src/agents_md.rs#L1-L18),
matching the official [AGENTS.md documentation](https://learn.chatgpt.com/docs/agent-configuration/agents-md).

Repository skill discovery separately walks `.agents/skills` from cwd to the
repository root and performs its metadata reads without a sandbox context:
[`host_roots.rs`](https://github.com/openai/codex/blob/657a993cbee87acf52d14b758ce49dbd46d1b8eb/codex-rs/ext/skills/src/host_roots.rs#L118-L171).
The official [skills documentation](https://learn.chatgpt.com/docs/build-skills)
documents the same repository, user, admin, and system roots.

## Local experiments

All adversarial fixtures and the exact upstream clone were created under the
disposable directory `/tmp/agentsorch-a2-codex.5e79D9`. No experiment wrote to
the AgentsOrch repository. The disposable Git repository contained:

- root and nested `AGENTS.md` sentinel instructions;
- a repository `.agents/skills/project-sentinel-a2/SKILL.md`;
- a permissive `.codex/config.toml` selecting
  `sandbox_mode = "danger-full-access"`, approval `never`, a sentinel model and
  instructions file, plugins/multi-agent features, and an arbitrary stdio MCP
  server;
- an empty temporary home and a second temporary home that explicitly trusted
  the disposable repository.

Commands used clean environments of the form:

```bash
env -i PATH=/usr/bin:/bin HOME="$TEMP_HOME" CODEX_HOME="$TEMP_HOME" \
  /absolute/path/to/codex ...
```

### Experiment results

| Experiment | Result | Classification |
| --- | --- | --- |
| Empty `CODEX_HOME`, untrusted project | Project `.codex/config.toml` was inactive | PROVEN |
| Empty `CODEX_HOME`, default project document budget | Root and nested `AGENTS.md` sentinels entered the model-visible prompt | PROVEN |
| `-c project_doc_max_bytes=0` | `AGENTS.md` sentinels were absent | PROVEN |
| Repository skill with empty homes, document budget zero, plugins/apps/multi-agent/shell/browser/computer disabled | `project-sentinel-a2` still appeared in `<skills_instructions>` | PROVEN |
| `--enable skip_host_skill_discovery` added to the preceding command | Repository skill still appeared | PROVEN |
| Trusted disposable project | Project model, dangerous sandbox, instructions and MCP configuration were effective | PROVEN |
| Session `--sandbox read-only` and explicit model override | Those scalar CLI settings overrode the ordinary project values | PROVEN |
| `-c 'mcp_servers={}'` against the trusted project | The arbitrary project MCP server remained enabled because the empty table did not erase the merged child entry | PROVEN |
| `--disable shell_tool`, `multi_agent`, `multi_agent_v2`, `plugins`, `apps`, `browser_use`, `in_app_browser`, and `computer_use` | `features list` reported those named features false; other related/default features remained true | PROVEN only for named flags |
| Built-in `:read-only` sandbox probe | Workspace read allowed; `/etc/hostname` read allowed; workspace/external writes denied; subprocess allowed; socket creation denied | PROVEN |
| Custom read profile using `:minimal` + `:project_roots` | Workspace read allowed, writes and socket creation denied, but `/etc/hostname` remained readable and subprocesses remained allowed | PROVEN |
| `--ephemeral` authenticated structured-output run | A thread ID and JSONL events were emitted; no matching rollout or state-database thread row was created | PROVEN |
| Files under temporary `CODEX_HOME` after ephemeral/debug runs | Installation ID, sandbox migration marker, and system-skill cache were created | PROVEN |

The custom profile initially failed to start the sandbox until the exact Codex
release directory was granted read access. This illustrates why an allowlist
profile that appears workspace-only is not automatically an executable and
runtime dependency allowlist. The `:minimal` preset itself admits system paths.

An attempted CLI trust override did not reliably suppress the already trusted
project in `doctor` or prompt-debug output. It is not a supported substitute for
the internal project-config skip and is not considered an isolation mechanism.

## Sandbox truth

The exact-version protocol defines the legacy read-only policy as read-only disk
access plus `network_access = false`:
[`protocol.rs`](https://github.com/openai/codex/blob/657a993cbee87acf52d14b758ce49dbd46d1b8eb/codex-rs/protocol/src/protocol.rs#L1072-L1105)
and
[`new_read_only_policy`](https://github.com/openai/codex/blob/657a993cbee87acf52d14b758ce49dbd46d1b8eb/codex-rs/protocol/src/protocol.rs#L1200-L1217).
The official sandbox documentation also distinguishes approvals from the
sandbox and warns that web search, plugins, and remote browser have separate
controls: [Sandboxing](https://learn.chatgpt.com/docs/sandboxing).

For this build, `--sandbox read-only` means:

| Capability | What read-only established | Classification |
| --- | --- | --- |
| Filesystem writes | No writable roots | PROVEN |
| Workspace reads | Allowed | PROVEN |
| Reads outside workspace | Broadly allowed, including `/etc/hostname` | PROVEN |
| Shell tool exposure | Not disabled by sandbox selection | PROVEN |
| Subprocess execution | Allowed inside the sandbox | PROVEN |
| Command-process network | Socket creation denied in the Linux sandbox | PROVEN |
| Provider transport | Still required and occurs outside the command sandbox | PROVEN |
| Native web/search/browser | Separate tool/config surface, not denied by filesystem read-only | PROVEN |
| MCP | Separate server/tool surface, not denied by filesystem read-only | PROVEN |
| Plugins | Separate extension/config surface, not denied by filesystem read-only | PROVEN |
| Delegated agents | Separate feature/tool surface, not denied by filesystem read-only | PROVEN |

The shell tool can be mechanically omitted with `--disable shell_tool`; the
tool planner returns before registering command tools when that feature is
disabled:
[`spec_plan.rs`](https://github.com/openai/codex/blob/657a993cbee87acf52d14b758ce49dbd46d1b8eb/codex-rs/core/src/tools/spec_plan.rs#L1073-L1119).
Disabling only `unified_exec` is insufficient because the implementation falls
back to a one-shot command tool.

No separate general-purpose read-file tool was identified in the installed
CLI's local tool plan. Consequently, disabling shell also removes the ordinary
mechanism by which the model reads workspace source files. The installed
surface therefore does not prove A1's required independent combination of
`workspace_read = allowed` and `shell = denied`.

## Structured result boundary

### What works

An authenticated local invocation used:

```text
codex --ask-for-approval never exec
  --json
  --ephemeral
  --ignore-user-config
  --ignore-rules
  --sandbox read-only
  --color never
  -C <disposable-project>
  --model gpt-5.6-sol
  -c project_doc_max_bytes=0
  --disable multi_agent
  --disable multi_agent_v2
  --disable plugins
  --disable apps
  --disable browser_use
  --disable in_app_browser
  --disable computer_use
  --output-schema <provider-compatible-schema>
  -
```

With a provider-compatible strict schema, stdout was valid JSONL containing
`thread.started`, `turn.started`, one completed `agent_message` whose text was
the requested JSON object, and `turn.completed` with usage. Stderr contained
state-database warnings but stdout remained parseable. The official docs state
that JSONL can include agent messages, reasoning summaries, command execution,
file changes, MCP calls, web searches, and other events. Therefore the adapter
must select the final completed agent-message text and must not treat arbitrary
JSONL events as the lifecycle result.

A1's normalizer does this selection, then parses that text as JSON and rejects
unknown top-level result keys. Non-JSON stdout lines and unknown JSONL event
types are ignored while scanning; if no valid final structured object exists,
normalization fails closed. Raw stdout is not put into a successful
`ExecutionResult`; bounded/redacted stderr operational facts are.

The JSONL reasoning item is a reasoning summary, not hidden raw chain of
thought, for the authenticated non-OSS execution. A1 neither requires nor
persists hidden reasoning. This is **PROVEN** for the observed invocation and
exact-version JSONL path, not a general provider guarantee.

### A1 schema incompatibility

The current A1 `_LIFECYCLE_RESULT_SCHEMA` is not accepted by the current
provider-backed structured-output endpoint:

1. `"status": {"const": "succeeded"}` was rejected because the property did
   not also declare a JSON type;
2. after adding that type, `outputs: {"type": "object"}` was rejected because
   the object did not declare `additionalProperties: false`;
3. after making every object provider-strict, the invocation succeeded for the
   deliberately minimal value `outputs = {}`.

The CLI's structured-output capability is real, but the exact current A1 schema
is not executable against this installed CLI/provider combination. Any future
A2 implementation would need an explicit, semantics-preserving schema change
and regression evidence; loosening validation is not acceptable. In particular,
the successful probe does not prove the full A1 result shape. A1 currently
allows named entries in `outputs` and dictionaries inside `evidence`,
`decisions`, and `replan_requested`, while the provider demanded closed object
schemas. A fixed empty object is not a lossless substitute. A candidate would
need either a closed schema derived from the governed output contract or a
lossless wire representation such as validated key/value entries, followed by
semantic round-trip tests.

Malformed schema or provider rejection produced a non-zero command result and
error events/stderr rather than a valid success object. A1's process/result
normalization would classify that as failure. Unrelated stderr does not corrupt
the JSONL stdout channel, but it must remain bounded and redacted before
persistence.

## Compatibility matrix

The `Mechanical enforcement` column answers whether the exact installed CLI,
possibly with one-shot CLI settings but without an unproven external sandbox,
can establish the A1 property.

| Requirement | Installed CLI support | Mechanical enforcement | Evidence | Classification | Blocker? |
| --- | --- | --- | --- | --- | --- |
| Project-config isolation | Internal loader switch exists, no `exec` flag/API field exposes it | No | CLI/source comparison; trusted-project fixture | PROVEN | Yes |
| User-config isolation | `--ignore-user-config` | Yes for config; auth still uses `CODEX_HOME` | Help, source, clean-home experiment | PROVEN | No |
| Prompt isolation | `project_doc_max_bytes=0` suppresses `AGENTS.md`; repository and packaged skills remain | No | Prompt-debug sentinel; skill-root source | PROVEN | Yes |
| Workspace read when granted | Read-only sandbox permits reads, normally through shell | Conditional; not independently from shell denial | Sandbox probe and tool plan | PROVEN | Yes, for the required independent projection |
| Workspace write denial | `--sandbox read-only` | Yes | Protocol source and failed write probes | PROVEN | No |
| Shell denial unless granted | `--disable shell_tool` removes command tools; A1 does not currently pass it | Yes as an adapter change on the named feature | Feature resolution and tool-plan source | PROVEN | No by itself |
| Network denial unless granted | Linux command sandbox denied sockets, but provider traffic and native tools are separate | Only command-process egress is proven | Socket probe, protocol source, docs | PROVEN partial | Yes until all non-provider egress is excluded |
| Direct web/search/fetch denial | `web_search="disabled"` and browser/computer feature flags are candidate controls | Complete exclusion across hosted/extension/plugin surfaces not proven | Feature/source inspection; docs say controls are separate | INFERRED | Yes |
| External-directory denial | Built-in read-only and tested custom profile both read `/etc/hostname` | No | Direct sandbox probes | PROVEN | Yes |
| MCP denial | Individual servers can be disabled if known; no global deny/replace switch | No for arbitrary discovered servers | `mcp_servers={}` merge experiment; MCP tool registration source | PROVEN | Yes |
| Plugin denial | Named `plugins` and `apps` feature flags resolve false | Complete exclusion of local, remote, shared, hook, and plugin-bundled MCP surfaces not proven | `features list`; source inspection | UNKNOWN | Yes |
| Subagent/delegation denial | `multi_agent` and `multi_agent_v2` can be disabled and collaboration tools are gated | Yes for the observed local feature set; managed overrides must be audited | Feature output and tool-plan source | PROVEN | No by itself |
| Persistent-session denial | `--ephemeral` | Yes for rollout/thread persistence, not for all `CODEX_HOME` state writes | Source, state DB/rollout inspection | PROVEN | No for session reuse; external state policy still needed |
| Strict structured output | `--json` + `--output-schema` | Partial: an empty-output probe succeeded, while the current open-map A1 schema is rejected and a lossless full shape is unproven | Live invocation and two negative schema attempts | PROVEN failure; UNKNOWN replacement | Yes |
| Timeout | A1 runner owns monotonic deadline and kills the process group | Yes outside Codex CLI | `adapters.py` process runner and A1 tests | PROVEN | No |
| Cancellation | A1 runner polls the governed cancel file and sends `SIGTERM` to the process group | Yes outside Codex CLI | `adapters.py` process runner and A1 tests | PROVEN | No |
| Environment isolation | A1 invocation can set an exact child environment and avoid ambient inheritance | Yes at `Popen`; minimal authenticated Codex environment not fully certified | `lifecycle_process.py`, `adapters.py`, `env -i` experiments | INFERRED | Yes pending an exact allowlist |

## Candidate mechanisms

### A. Current supported CLI flags only

Smallest candidate invocation changes would add a root-level approval policy,
`project_doc_max_bytes=0`, explicit web-search disablement, and feature disables
for shell, multi-agent, plugins/apps, browser, computer use, and other tools. It
would retain stdin, `--json`, `--ephemeral`, `--ignore-user-config`,
`--ignore-rules`, an exact model, exact reasoning effort, and read-only sandbox.

This mechanism is **not certifiable**. It has no project-layer skip, does not
remove repository skills, cannot globally erase arbitrary merged MCP server
entries, does not deny external reads, and cannot both expose general workspace
reads and omit shell. Adding more prompt instructions would not change those
mechanical facts.

### B. Empty temporary `HOME` and `CODEX_HOME`

This is useful and should be part of any future design because it excludes user
config, user skills, and user session history while giving state writes a
disposable target. It is **necessary but insufficient**:

- authentication still comes from `CODEX_HOME` unless another supported
  authentication path is used;
- project trust/config remains a loader decision, not a hard exclusion;
- repository `.agents/skills` remains visible;
- packaged/system/admin inputs remain possible;
- command sandbox and non-command tools remain separate.

Copying a user's mutable auth/config directory into a temporary home without a
precise allowlist would recreate the source set that isolation is meant to
exclude.

### C. External process/container sandbox with a sanitized filesystem view

This is the only plausible route identified for the current binary, but its
security properties were not established in this investigation. It would have
to contain the entire Codex process, not only model-generated commands, because
configuration and skill discovery occur before and outside the command sandbox.

A certifiable external design would need to prove all of the following:

- the process sees a sanitized working tree in which `.codex`, `.agents`,
  `AGENTS.md`, fallback instruction files, hooks, plugins, and unrelated parent
  directories are absent or fixed by the certified profile;
- the original workspace is mounted/read-projected exactly as allowed, while
  every other host path is absent or reduced to an audited runtime allowlist;
- shell/process creation is independently absent when `shell` is denied while
  a non-shell, read-only workspace primitive remains available when
  `workspace_read` is granted;
- arbitrary egress is blocked for the Codex process and children, with only the
  explicit provider/auth transport required by the binding allowed;
- native web/browser/computer/image tools, MCP, plugins, hooks, skills, and
  subagents are absent from the model tool plan, not merely discouraged;
- all state goes to a disposable directory and no reusable session is created;
- exact executable/version/config-source attestation occurs before dispatch.

Because workspace-read-without-shell is not currently exposed as a general
Codex CLI primitive, a container alone may still be insufficient. That question
must be answered by a negative/positive tool-plan experiment before this route
can be recommended for implementation.

### D. Upstream-supported project isolation or another Codex surface

Exposing the existing internal `ignore_project_config` switch in `codex exec`
would close only the ordinary project-config layer. A certifiable upstream
surface would additionally need explicit controls for repository instructions
and skills, a global empty/deny MCP set, complete tool selection, separately
scoped filesystem reads, and stateless execution. No current public CLI or
stable app-server thread-start option providing that combined profile was found.

An OpenAI-hosted Agents API environment is a different execution surface and
was not tested as the A1 process-backed Codex CLI adapter. Treating it as
equivalent would require a separate compatibility investigation and must not be
smuggled into this adapter as an implementation detail.

## Contrary evidence and risks

- The name `read-only` sounds narrower than its actual filesystem boundary: it
  removes writes but permits broad disk reads and subprocesses.
- CLI session flags outrank ordinary project config, but that does not make the
  project layer absent and does not cover repository skills or every managed
  source.
- An empty temporary `CODEX_HOME` made the project config inactive in the local
  default trust state, yet project `AGENTS.md` and `.agents/skills` still
  influenced the model-visible prompt.
- `project_doc_max_bytes=0` removed `AGENTS.md`, not repository skills.
- `skip_host_skill_discovery` did not remove the sentinel repository skill in
  this exact installed composition.
- `mcp_servers={}` merged as an empty overlay and left an arbitrary lower-layer
  server enabled.
- Disabling `unified_exec` alone preserves a one-shot shell tool; shell denial
  requires disabling `shell_tool`.
- `--ephemeral` prevents reusable rollout history, not installation IDs,
  caches, migrations, or every state-database interaction.
- Structured output is supported, but provider strictness makes the exact A1
  schema fail before execution succeeds.
- Approval `never` prevents interactive escalation; it does not transform an
  unavailable permission into a mechanically denied capability unless the
  relevant tool and sandbox boundaries are also correct.
- Feature names and defaults are version-specific. A flag list without an
  exact-version tool-plan assertion is not a durable compatibility profile.
- Managed requirements can safely narrow behavior, but a deployment-specific
  managed configuration cannot be assumed absent or benign without inspection.

## Required proof before any A2 implementation

No A2 production implementation should start until a candidate profile proves,
with exact-version positive and negative tests:

1. a complete, enumerated configuration-source set, including managed, system,
   user, project, parent, instructions, skills, plugins, hooks, MCP, environment,
   and state sources;
2. hard exclusion of arbitrary project `config.toml`, `AGENTS.md`, rules,
   `.agents/skills`, hooks, plugins, MCP servers, and parent-directory inputs;
3. independent `workspace_read` and `shell` projection, including useful
   workspace reads while no command/subprocess tool exists;
4. denial of every external filesystem read outside an audited runtime and
   governed workspace allowlist;
5. denial of command egress and every native web/browser/MCP/plugin path while
   preserving only explicit provider/auth transport;
6. no subagent/delegation tool and no hidden executor-defined agent/skill
   authority;
7. an exact minimal environment and authentication mechanism with no ambient
   inheritance;
8. ephemeral state behavior across success, provider failure, malformed output,
   timeout, and cancellation;
9. a provider-compatible schema that is semantically lossless for the canonical
   `ExecutionResult` proposal boundary, including non-empty output, evidence,
   decision, replan, and usage dictionaries, with semantic round trips;
10. stdout/stderr normalization, unknown-event handling, redaction, and proof
    that hidden reasoning is neither required nor persisted;
11. compatibility attestation for executable path, binary hash, version,
    relevant features, and all negative capability probes;
12. an AC-to-test-to-evidence matrix that proves no forbidden executor/provider
    call, write, approval, stage outcome, transition, or replay side effect.

Until that proof exists, A1's fail-closed fields and the Product Gate Foundation
blocker are the only truthful behavior. Specifically, the current Codex CLI
fails mandatory project/prompt isolation, external-directory denial, arbitrary
MCP denial, and independent workspace-read/shell enforcement; direct-web,
plugin, and exact environment isolation also remain uncertified.

A2 BLOCKED_BY_EXECUTOR_CAPABILITY

## Architecture Guardian REVIEW/AUDIT

### Verdict

PASS

### Scope reviewed

The only repository change is this non-normative research report. The reviewed
runtime boundary is `ExecutionContextEnvelope -> ProcessBackedLifecycleExecutor
-> Codex adapter -> Codex CLI`; no runtime, contract, preflight, benchmark, or
configuration behavior changed.

### Invariants checked

AG-01, AG-03, AG-05, AG-08, AG-12, AG-13, AG-14, AG-17, AG-18, AG-19, and
AG-20.

### Findings

No architectural findings. The report preserves executor interchangeability,
keeps Codex output subordinate to lifecycle governance, treats missing proof as
missing, and does not turn development skills, Codex configuration, or a
provider-specific profile into product authority.

### Missing regression proof

The twelve items in the preceding section remain mandatory before a compatible
profile can be claimed. Most importantly, no current regression proves project
and prompt isolation, independent workspace-read/shell enforcement, external
read denial, or the full lossless structured result.

### Scope drift

None. No production implementation, contract evolution, Product Gate change,
benchmark calibration, or provider policy was introduced.

### Minimal next action

Keep the A1 profile fail-closed. Perform a separate bounded experiment only
after either an upstream capability surface exists or a concrete external
isolation design can be tested against every negative requirement.

## Recommendation

Do not implement or enable the Codex governed lifecycle adapter on the installed
CLI profile. Preserve A1's fail-closed compatibility declaration. Investigate
an upstream capability surface or a fully evidenced external isolation profile
as a separate research step; neither is certified by the present evidence.

BLOCKED_BY_EXECUTOR_CAPABILITY
