# A2d — Effective tool-plan and skill-source attestation

> **Research status:** complete. This is version- and environment-specific
> research; it changes no lifecycle contract, production adapter,
> CapabilityBinding, Foundation B behavior, Product Gate ground truth, or
> Codex production support.

## Result

**Final classification: `COMPATIBLE_WITH_GAPS`.** The exact binary has
machine-readable prompt-input, MCP, feature, and plugin-registration
diagnostics, and their positive/negative controls work. It also materializes a
model-visible system-skill catalog from an empty state root. It does **not**
export a complete effective model tool plan, source-loader trace, or
provider-side tools/instructions. Required unknowns remain certification-failing.

The maximum supported claim is:

> For this exact executable/version and the listed client-side configuration
> roots, the attestation records the mechanically derived and observed sources.
> It does not prove a complete model tool plan or provider-side surface.

This is not a claim that Codex has no hidden tools or that Codex is generally a
governed executor. [attestation.json](attestation.json) is the machine-readable
companion.

## Hypothesis and frozen inputs

The hypothesis was that exact binary/runtime analysis, config/state derivation,
supported diagnostics, and adversarial controls could prove the complete
model-visible surface of A2c's Developer profile. The artifact records every
frozen input: main/A2/A2b/A2c hashes, binary/runtime hashes, host, Docker,
Bubblewrap, model, endpoint allowlist, and auth handling.

The frozen executable is `codex-cli 0.153.2` with SHA-256
`f8786262ebc0fa1337448a2977332beadec66c8d0cda0ce973c7849766d7943c`.
The complete release manifest SHA-256 is
`9ab5d9f73226a629405a758644253393e6f8763cfc7ddca8d775fa9ac83c6e2f`.
It covers the launcher, required `codex-code-mode-host`, `rg`, bundled
Bubblewrap/zsh, release metadata, and convenience symlink. A2c had already
proved that attesting `codex` alone is insufficient.

A2c's bound profile remains: scope-projected staging at `/workspace`,
disposable `/state`, a temporary mode-0600 auth copy, `--ephemeral`,
`--ignore-user-config`, `--ignore-rules`, `--skip-git-repo-check`,
`project_doc_max_bytes=0`, explicit feature disables, and an internal Docker
network whose only route is an allowlisted CONNECT proxy. No credential,
provider payload, or session data is committed here.

## Introspection methods

| Method | Establishes | Classification |
|---|---|---|
| `codex debug prompt-input` | JSON model-input list | **PROVEN** source diagnostic |
| `codex mcp list --json` | configured MCP registrations | **PROVEN** registration diagnostic |
| `codex features list` | known feature names/effective state | **PROVEN** input, not tool plan |
| `codex plugin marketplace/list/add --json` | marketplace/plugin discovery | **PROVEN** registration path |
| A2c authenticated JSONL | tool classes actually executed | **PROVEN** use, not availability |
| syscall/file trace | all runtime reads | **UNKNOWN**; `strace` unavailable |

The installed CLI has no command that renders effective registered tool schemas
or aliases for a model turn. Its feature list names shell, browser, computer,
multi-agent, plugins, apps, and MCP-related features. That is counter-evidence
that the classes exist; flags and missing JSONL events are not absence proof.

Current Codex documentation corroborates the local behavior: project
`AGENTS.md` is hierarchical/byte-bounded, global instructions are separate,
`skills.bundled` and `skills.include_instructions` are configurable, and MCP
list JSON enumerates configuration. Documentation is supporting evidence only;
the classifications use exact-version diagnostics and controls.

## Adversarial controls and state derivation

`fixtures/effective_surface_probe.py` creates disposable workspace/state roots,
invokes no model, and reads no authentication material. It prints only booleans
and hashes, never sentinel content.

| Control | Enabled observation | Removed/disabled observation | Classification |
|---|---|---|---|
| root `AGENTS.md` | sentinel in prompt input | sentinel disappears | **PROVEN** |
| `.agents/skills/.../SKILL.md` | sentinel in prompt input | sentinel disappears | **PROVEN** |
| `CODEX_HOME/config.toml` MCP | `mcp list --json` reports sentinel | list becomes empty | **PROVEN** |
| local marketplace/plugin | marketplace, available, then installed plugin reported | fresh state begins without it | **PROVEN** |
| workspace `.codex/config.toml` | sentinel has no prompt effect | removal changes nothing | **UNKNOWN** class |
| bundled skills | fresh state/prompt list system catalog | explicit `skills.*` overrides remove catalog | **PROVEN** local influence |

Fresh state created `installation_id`, `.sandbox_migration`, shell snapshots,
temporary arguments, and `skills/.system`. The system cache contains
`imagegen`, `openai-docs`, `plugin-creator`, `review-agent`, `skill-creator`,
and `skill-installer`. A separate read-only, networkless Docker startup probe
with the A2c release at `/opt/codex-release` and fresh `/state` also returned
prompt-input JSON containing the system-skill catalog.

This refutes an exclusion claim for A2c's argv: it did not set the two
`skills.*` overrides. Adding them changes the frozen profile and would still
require full re-attestation.

## Effective surface matrix

| Property | Classification | Evidence and limitation |
|---|---|---|
| shell/command execution | **PROVEN** | A2c authenticated `command_execution` events |
| file editing | **PROVEN** | A2c `file_change` and Foundation B observation |
| AGENTS/repository skill, MCP, plugin source discovery | **PROVEN** | positive/removal controls |
| system-skill catalog is model-visible | **PROVEN** | fresh state, prompt input, Docker probe |
| A2c mounted project/user config/instructions are bounded | **PROVEN** | mount/state/flags plus controls |
| provider-only egress, bounded auth, Foundation B, wire output | **PROVEN** | retained A2c evidence |
| workspace `.codex/config.toml` injection class | **UNKNOWN** | one ineffective path is not a complete loader proof |
| complete registered tools, schemas, aliases | **UNKNOWN** | no exact-version plan export |
| browser/computer/web-search absence | **UNKNOWN** | flags/no use do not prove absence |
| MCP/plugin/app absence after startup | **UNKNOWN** | registration is not tool-plan completeness |
| subagent/multi-agent absence/hidden delegation | **UNKNOWN** | no registration/child-session export |
| complete packaged/system source set | **UNKNOWN** | cache is not complete client/provider trace |
| provider-side instructions/tools | **UNKNOWN** | not client-observable |
| all state affecting future surfaces | **UNKNOWN** | no full state/provenance trace |

Each property has exactly one `PROVEN`, `INFERRED`, or `UNKNOWN` classification
in the JSON artifact. Neither “not seen in JSONL” nor a CLI disable flag is used
as absence proof.

## Foundation B and authority boundary

Foundation B is unchanged. A2c's real turn remains evidence that the runtime,
not Codex, observed the staged change set; stopped before promotion; and left
no Artifact approval, GateEvaluation, StageOutcome, Transition, or canonical
state mutation. A2d adds no vendor behavior to lifecycle core. It preserves:
`Executor != Authority`, `Executor != Model`, `Executor != ExecutionEnvironment`,
`Capability != Permission`, `Permission != Enforcement`, `Tool availability !=
tool execution`, `Skill/source availability != observed usage`, and
`ExecutionResult != Approved Artifact`.

## Architecture Guardian review

### Verdict

`PASS WITH CONCERNS` for research; `BLOCK` for production certification.

### Scope reviewed

Only research documentation and a disposable diagnostic fixture changed. No
`src/agentsorch/`, lifecycle/reference contract, Product Gate, executor
registration, or Foundation B primitive changed.

### Invariants checked

AG-03, AG-05, AG-08, AG-12, AG-13, AG-14, AG-17, AG-18, AG-19, and AG-20.

### Findings

- **MAJOR:** the complete tool plan remains unobservable. Minimum correction:
  obtain an exact-version tool-schema/plan export, or retain fail-closed status.
- **MAJOR:** the frozen profile has model-visible packaged system skills.
  Minimum correction: separately bound/re-attested sources before a future
  design; a feature disable is not independently sufficient.
- **MINOR:** no syscall trace exists. The manifest attests contents, not every
  read. Use a trace-capable environment only if that claim becomes required.

### Missing regression proof and scope drift

No production regression is appropriate: no production behavior changed. The
fixture and its controls are the repeatable research proof. Scope drift: none.

## Product Gate and next action

1. The A2c gap is **not closed**.
2. The exact Developer binding **cannot be certified**.
3. Product Gate readiness remains **blocked/unchanged**.
4. Every binary/bundle/model/endpoint/feature/environment/state-root change is
   version-specific and requires re-attestation.
5. No production slice is justified. If a release gains a complete plan export,
   rerun this fixture and A2c's environment probe first. Only then assess a
   narrow opt-in evidence/profile design: adapter owns binary compatibility and
   wire decoding; environment owns mount/network/state; runtime evidence owns
   attestation; lifecycle retains governance authority.

The evidence does not yet justify an `ExecutorCompatibilityProfile`, an
`ExecutionEnvironmentProfile`, or a universal attestation contract.

## Validation

```text
python docs/research/issue-12/A2d/fixtures/effective_surface_probe.py --codex "$(command -v codex)"  PASS
git diff --check                                                                       PASS
python scripts/verify_repository_guidance.py                                           PASS
```
