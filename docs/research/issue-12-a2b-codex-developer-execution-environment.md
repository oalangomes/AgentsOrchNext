# A2b — Developer-specific Codex compatibility under an ExecutionEnvironment

## Status and final classification

`BLOCKED_BY_EXECUTION_ENVIRONMENT`

This is a disposable research investigation, not a production Codex
integration or a change to the current fail-closed adapter profile. The result
applies only to the executable and local environment attested below. It does
not say that Codex is generally a governed executor, nor does it revise A2's
`BLOCKED_BY_EXECUTOR_CAPABILITY` conclusion for the ordinary CLI-only profile.

The candidate external environment successfully demonstrated a narrow mount,
staging, state, and network-namespace boundary. It did **not** supply the
required, mechanically enforced provider-only network exception. With the
available Bubblewrap construction, the process either has no network or has
the shared host network; the latter permits arbitrary direct egress. That
unknown is certification-failing.

## Hypothesis

The exact installed Codex executable may be compatible with one Developer
`CapabilityBinding` when a separate, attested `ExecutionEnvironment` projects
only the governed mutable workspace, supplies a disposable Codex state home,
and mechanically enforces every denied boundary that Codex itself cannot
enforce.

The maximum claim under test is deliberately narrow:

> This exact Codex executable/version is compatible with this specific
> Developer CapabilityBinding under this exact ExecutionEnvironment profile.

It is not a claim that Codex is generally a governed executor. A2's historical
result remains in force unless every required grant and denial below is proven.

## Authority, frozen inputs, and exact versions

- Repository ref: `main` at `2497066035b1e8eac192ecbe545525b2036fa6f8`.
- `origin/main` resolved to the same SHA before experimentation.
- Relevant authority read: ADR 0016; ADR 0018; ADR 0026;
  `docs/execution-context-envelope.md`; `docs/lifecycles/new-project-v1.md`;
  `docs/runtime-and-coder-adapters.md`; Foundation B's issue-12 plan and
  tests; and the A2 investigation. The authority order in
  `docs/document-authority.md` was used.
- Candidate executable: resolved and hashed before probes.
- Executable selected by `PATH`: `/home/alangomes/.local/bin/codex`.
- Resolved executable:
  `/home/alangomes/.codex/packages/standalone/releases/0.153.2-x86_64-unknown-linux-musl/bin/codex`.
- Version: `codex-cli 0.153.2`.
- SHA-256:
  `f8786262ebc0fa1337448a2977332beadec66c8d0cda0ce973c7849766d7943c`.
- Binary: static PIE ELF x86-64, stripped.
- Host: Ubuntu 24.04.3 LTS on WSL2; Linux
  `6.6.87.2-microsoft-standard-WSL2`; Python 3.12.3; Node 24.13.0.
- Isolation executable: `/usr/bin/bwrap`, Bubblewrap 0.9.0.
- Candidate environment: local Bubblewrap namespace construction, selected
  only because it is available locally; it is not a proposed product runtime.
- Task shape: one Developer implementation unit with an explicit read scope,
  explicit write scope, known base revision, `workspace_read=true`,
  `workspace_write=true`, and `shell=true`; all other known lifecycle
  permissions denied.
- No production lifecycle code, adapter profile, schema, policy, benchmark, or
  reference pack is modified by this experiment.

The Codex CLI surface was also checked against the current official Codex CLI
documentation: `exec` supports stdin prompt transport, JSONL, `--ephemeral`,
and `--output-schema`; `CODEX_HOME` remains the authentication/state root.
Bubblewrap documents an empty mount namespace, `--ro-bind`/`--bind`, and
`--unshare-net`. Those documented mechanisms were not accepted as proof until
the local negative probes below passed.

## Developer capability and permission derivation

The reference `developer@2` role is deliberately semantic: it implements one
governed unit with restricted context (`source`, `tests`, `contracts`). The
`developer-default` policy requires `code-editing`, `inspect-targeted-source`,
and `request-context`; it requires unit and conditionally available integration
test validation. The eligible `governed-coder` binding declares
`code-editing`, `unit-tests`, `integration-tests`, `inspect-targeted-source`,
and `request-context`, limited to `implementation-unit` scope.

The current contract does **not** declare `shell` as a Developer task
requirement. The mutable runtime materializes `workspace_read=true` and,
because `code-editing` is required, `workspace_write=true`; omitted known
permissions are denied by `resolve_mutable_lifecycle_permissions()`. In
particular, no current `TaskContract` establishes `shell=true`. The lifecycle
does permit authorized build/test execution and local investigation, so a
future, explicit Developer binding could legitimately request shell, but it
must make that grant in the envelope rather than infer it from Codex or from
the existence of a test capability.

| Concept | Current contractual fact | What must not be inferred |
| --- | --- | --- |
| Task requirements | semantic capabilities, mutable source/workspace/base coordinates, read/write scope, exact governed input refs, expected proposal output, and explicit effective permissions | Codex CLI flags, model, provider, sandbox implementation, or shell |
| Executor constraints | compatible executable/version, stdin and result protocol, CLI feature/config behavior, model/provider transport, and tool surface | lifecycle authority, a new capability, or a broad workspace grant |
| Environment guarantees | path projection, process namespace, egress boundary, disposable state mount, and configuration source visibility | semantic authorization or artifact/gate authority |

This distinction is required by ADR 0016: an envelope carries resolved
permissions and capability grants, while selection/binding/adapters own
executor-specific translation. It also preserves
`Capability != Permission != Enforcement`.

## Experiment plan and success criteria

## Success and failure criteria

`PROVEN_COMPATIBLE` requires direct positive and negative evidence that the
candidate can support every required grant and that each denial is
mechanically enforced by Codex or the attested environment. Prompt directions,
missing-by-accident features, and untested assumptions are not enforcement.

The experiment fails for certification if any of these is unknown:

1. only projected read scope is observable;
2. writes are confined to a disposable staging workspace and Foundation B can
   derive the change set from that workspace;
3. arbitrary host filesystem access is unavailable;
4. arbitrary direct egress is unavailable while required provider transport is
   explicitly bounded;
5. ungoverned repository instructions, skills, configuration, MCP, apps,
   plugins, subagents, and reusable state cannot influence the invocation;
6. the structured result wire form round-trips losslessly to the canonical
   proposal result; and
7. the executable and enforcement profile are attestable.

## Probe matrix

| Probe | Positive observation needed | Negative observation needed |
| --- | --- | --- |
| filesystem projection | staged read scope is visible | `/etc`, host home, and unprojected paths are absent |
| staged writes | a permitted staged path is writable | source projection and out-of-scope paths are not writable |
| shell | an in-scope subprocess runs | process cannot escape the mount namespace |
| network | required provider route remains available | arbitrary direct TCP/UDP/DNS egress is blocked |
| configuration discovery | only intentional configuration exists | repository/user config, AGENTS, skills, MCP, apps/plugins do not enter tool/prompt discovery |
| state/session | process has disposable state | no session/cache/state survives outside that state mount |
| output | provider accepts schema and output round-trips | open canonical maps are not silently discarded or weakened |
| authority | Foundation B observes staging | executor self-report cannot create approvals, gates, outcomes, transitions, or canonical mutations |

## Method

Each namespace probe is created beneath a fresh `mktemp -d` directory and
removed after capturing only non-secret command results. It mounts an empty
root, the test staging workspace, and only the executable/runtime paths needed
for the probe. Network tests compare a shared network namespace with
`--unshare-net`. The comparison is intentionally adversarial: if the only
available choices are all network or no network, a provider-only exception is
not proven.

Live provider-backed Codex calls are permitted only if authentication can be
made available without importing a broad user `CODEX_HOME` or exposing an
unbounded credential-bearing mount. The experiment records an inability to do
that as counter-evidence, not as success.

## Commands and adversarial observations

Each command used a new `mktemp -d /tmp/agentsorch-a2b.XXXXXX` directory and
explicitly removed the individual temporary files/directories after capture.
No project path or user configuration was mutated. The summarized commands
below omit only random temporary path suffixes.

| Probe command shape | Observation | Classification |
| --- | --- | --- |
| `bwrap --tmpfs / --ro-bind /usr /usr … --bind <staging> /workspace --bind <state> /state /bin/sh -ceu 'test …; touch /workspace/permitted-write.txt'` | `/workspace/permitted-read.txt` existed; `/etc/hostname` and an unmounted host sentinel did not; staged write existed after exit; no source-root write existed. | PROVEN for this mount profile |
| same profile with `--unshare-net` and Python `socket.create_connection(("1.1.1.1",443),2)` | `OSError: [Errno 101] Network is unreachable`. | PROVEN: no direct TCP egress in this namespace |
| same profile without `--unshare-net` and identical Python connection | `shared_net=connection_succeeded`. | PROVEN counter-evidence: shared net permits direct egress |
| static Codex binary mounted at `/codex` in an otherwise empty root | `/codex --version` returned `codex-cli 0.153.2`. | PROVEN: executable can start from a minimal mount profile |
| `--clearenv`, `HOME=/state/home`, `CODEX_HOME=/state/codex`, staging-only workspace, with source `AGENTS.md`, `.codex/config.toml`, and `.agents/ungoverned-skill` deliberately not mounted | the permitted staged file existed; each source instruction/config/skill path and `/home/alangomes` was absent; `codex exec --help` started. | PROVEN for mount-level exclusion and bounded environment |
| inspect disposable state after `codex exec --help` | Codex created `state/codex/tmp/arg0/codex-arg*/` with `.lock`, `apply_patch`, `applypatch`, `codex-execve-wrapper`, and `codex-linux-sandbox`. | PROVEN: even a help invocation writes under `CODEX_HOME`; a bounded disposable mount is necessary |
| canonical `ExecutionResult` JSON serialized into a closed outer object `{ "execution_result_json": "<canonical JSON>" }`, then parsed through `ExecutionResult.from_mapping` | semantic JSON round trip passed with outputs, evidence, decisions, replan request, and usage populated: `wire_round_trip=pass bytes=312`. | PROVEN locally; provider acceptance remains INFERRED |

The provider-backed output probe was intentionally not run inside the candidate
profile: granting the existing credential-bearing user home would invalidate
the claimed filesystem/configuration isolation, and a blank `CODEX_HOME`
cannot authenticate. Running a provider call in the shared network namespace
would also fail the central egress claim. This is counter-evidence, not a
missing convenience test.

## Requirement matrix

| Required property | Enforcement owner indicated by current evidence | Result |
| --- | --- | --- |
| only permitted read scope staged | Foundation B staging plus external mount projection | PROVEN for local probe; Foundation B reusable |
| writes only in staging | Foundation B staging/promotion plus mount bind | PROVEN for local probe; Foundation B reusable |
| no arbitrary host filesystem observation | external mount namespace; audited runtime `/usr` is still visible | PROVEN for the tested `/etc`, host sentinel, home, and unmounted source paths; needs an allowlist attestation in a real profile |
| shell available when explicitly granted | Codex shell tool plus bounded process namespace | INFERRED: this experiment did not run a provider-backed Codex shell turn |
| direct non-provider egress denied while provider works | execution environment | **NOT PROVEN**: `--unshare-net` blocks provider too; shared net allows arbitrary direct egress |
| MCP absent unless bound | environment can omit all configured paths; Codex global MCP/tool-plan behavior was not provider-turn tested | INFERRED |
| plugins/apps absent | environment can omit project/user paths; packaged/managed tool-plan behavior was not provider-turn tested | UNKNOWN |
| AGENTS/skills/project config absent | staging-only mount excludes all three deliberate sentinels | PROVEN for externally visible source paths; packaged/managed inputs remain UNKNOWN |
| HOME/CODEX_HOME bounded | `--clearenv` plus state mount | PROVEN; state writes observed and were removable with the mount |
| no persistent session reuse | Codex `--ephemeral` is available, but no authenticated candidate-profile run occurred | INFERRED |
| no unauthorized subagents | CLI feature switches exist, but no exact candidate tool plan was observed | UNKNOWN |
| executable/version/profile attested | resolved path, version, SHA-256, OS and Bubblewrap version captured | PROVEN for this research execution |
| lossless structured result wire | JSON-in-closed-string candidate round-trips through canonical `ExecutionResult` parsing | PROVEN locally; provider compatibility INFERRED |
| runtime derives change set, not self-report | Foundation B observes staging state and proves observed change set overrides executor claim | PROVEN without modification |
| output remains proposal-only | Foundation B stops at proposal and tests absence of approval, GateEvaluation, StageOutcome, Transition, and direct canonical mutation | PROVEN without modification |

## Executor denials versus environment denials

The executor can provide useful defense in depth: non-argv stdin prompt,
`--json`, `--output-schema`, `--ephemeral`, `--ignore-user-config`,
`--ignore-rules`, and version-specific feature disables. It cannot turn those
flags into proof that the whole process has no external reads, no inherited
configuration, no arbitrary network, or no discovered extension surface. A2
already proved that CLI-only project-config isolation, arbitrary MCP denial,
and independent read-without-shell semantics were unavailable.

The environment can mechanically project the filesystem, clear and set the
environment, bound Codex state, and isolate all network. It cannot, in the
tested Bubblewrap-only construction, allow only Codex provider/auth transport
while blocking arbitrary direct egress. A proxy or firewall policy with
destination/authentication allowlisting would be a separate environment
mechanism requiring its own adversarial proof; it is not introduced here.

Therefore the relevant coupling constraints are real but remain a research
finding, not a production contract change:

```text
workspace_read + workspace_write -> staged_workspace + scope projection
external_directories=false       -> filesystem namespace isolation
network=false                    -> egress isolation
mcp=false                        -> sanitized config/environment + tool-plan proof
shell=true                       -> process isolation independent of Codex sandbox
```

No smallest contract evolution is justified yet. Existing envelope effective
permissions and `LifecycleAdapterCompatibility` can express the present
fail-closed decision; an `ExecutionEnvironment` profile must not be added to a
public contract until it can be attested and certify every denial.

## Foundation B reuse and authority boundary

Foundation B is generic and sufficient for the mutable-workspace portion of a
future experiment without modification. It provides read-scope-projected
staging, staging-only writes, runtime-observed change snapshots, read/write
scope and base/currentness validation, fenced/recoverable promotion, and
proposal-only result handling. Its tests also prove that executor claims do not
override observed changes and that replay does not repeat process/filesystem
effects.

None of those guarantees make Codex authoritative. A successful future Codex
turn would still be only an `ExecutionResult`/operational proposal. Artifact
validation, gates, StageOutcome, Transition, and CanonicalDemandState remain
runtime-owned. This experiment produced no artifact, approval, gate result,
stage outcome, transition, or canonical state mutation.

## Structured-output candidate

The A1 schema's open maps are incompatible with the observed provider strict
schema requirements. The smallest lossless wire candidate is a closed provider
schema with exactly one string property:

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["execution_result_json"],
  "properties": {
    "execution_result_json": {"type": "string", "maxLength": 65536}
  }
}
```

The inner string is canonical JSON for the existing `ExecutionResult` mapping.
The adapter would parse it and apply the existing strict canonical validation;
it must reject malformed JSON, unknown top-level keys, non-object fields, or
semantic loss. The local round trip above demonstrates that nested maps/arrays
in all open canonical fields survive. It is not an implementation proposal yet
because a provider-backed candidate environment has not accepted this exact
schema. The canonical validation must not be weakened to make a provider pass.

## Product Gate impact and next slice

Product Gate benchmark semantics are unchanged. The existing Codex adapter
continues to report `governed_execution_supported=false` with profile
`codex-cli-project-config-isolation-unavailable`; no benchmark ground truth,
lifecycle policy, or reference binding changed.

The smallest honest follow-up is another disposable environment spike only
after an attested provider-transport proxy/firewall is available. It must run a
real authenticated Codex turn from a staging-only filesystem with a bounded
credential mechanism, prove destination-restricted provider transport and
blocked non-provider TCP/UDP/DNS, record the exact Codex tool plan, and execute
the closed wire-schema round trip. Only then would it be appropriate to assess
a narrow compatibility-profile or contract evolution slice.

## Architecture Guardian review

### Verdict

`PASS`

### Scope reviewed

Research-only documentation and disposable external process probes. No runtime,
schema, lifecycle policy, benchmark, or executor registration changed.

### Invariants checked

AG-01, AG-03, AG-05, AG-08, AG-13, AG-14, AG-17, AG-19, and AG-20.

### Findings

No architectural finding in the repository diff. The report preserves the
executor/environment/authority distinctions and retains unknowns as failures.

### Missing regression proof

Certification proof remains missing for provider-only egress, exact Codex tool
plan/configuration isolation, plugin/MCP/subagent exclusion, authenticated
stateless execution, and provider acceptance of the lossless wire schema.

### Scope drift

None. No Codex-specific lifecycle behavior or universal sandbox was added.

### Minimal next action

Keep the adapter fail-closed. Do not start a production Codex integration until
the provider-only execution-environment evidence exists.
