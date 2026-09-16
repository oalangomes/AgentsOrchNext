# Issue 12 / A2c — Provider-only egress for a Developer-specific Codex execution environment

> **Research status:** complete. This is descriptive evidence, not a
> lifecycle contract, production compatibility declaration, or adapter change.

## Experiment plan

The experiment evaluates one exact Codex executable inside a disposable,
Developer-only environment. It does not alter lifecycle-core contracts,
Product Gate semantics, binding registration, or production Codex support.

1. Freeze repository, executable, host, container/runtime, and candidate
   endpoint inputs without copying credentials into the repository.
2. Run filesystem/no-network and shared-network negative controls first.
3. Build the smallest locally available destination-restricted boundary. It
   must route a workload only through an allowlisted forward proxy and deny
   direct network paths from the workload namespace.
4. Run adversarial TCP, HTTPS, DNS, proxy-bypass, inherited-environment, and
   child-process probes against that boundary.
5. Only if those probes establish the boundary, use a narrowly copied,
   disposable authentication state for an authenticated Codex turn, a closed
   wire-schema turn, and a staged-mutation turn.
6. Reuse Foundation B's exact staging/change-observation primitives where
   practical. Never promote an experiment result to the canonical repository
   and never treat executor-reported files as authoritative.
7. Classify every property as PROVEN, INFERRED, or UNKNOWN and issue exactly
   one of the requested final classifications.

## Architecture Guardian PRECHECK

**Verdict:** PASS WITH CONCERNS for a research-only experiment.

**Invariants checked:** AG-03, AG-05, AG-08, AG-12, AG-13, AG-14, AG-17,
AG-18, AG-19, and AG-20.

The environment is an executor-adjacent enforcement boundary, not an executor,
model, permission, authority, Artifact, GateEvaluation, StageOutcome, or
Transition. Foundation B must remain executor-neutral and authoritative for
observed changes and promotion. The experiment must not claim a production
`ExecutionEnvironmentProfile` or alter Product Gate ground truth. Required
negative evidence includes no direct canonical mutation, no direct network
bypass, no approval, and no Gate/StageOutcome/Transition.

## Frozen inputs

| Input | Frozen value | Status |
| --- | --- | --- |
| Repository `HEAD` and `origin/main` | `2497066035b1e8eac192ecbe545525b2036fa6f8` | PROVEN |
| Foundation B merge | `5d0317d3ca332b9fa9cbe2c7d70cee04c0bfd47d` (PR #216) | PROVEN |
| Codex executable | `/home/alangomes/.codex/packages/standalone/releases/0.153.2-x86_64-unknown-linux-musl/bin/codex` | PROVEN |
| Codex version and executable SHA-256 | `codex-cli 0.153.2`; `f8786262…d7943c` | PROVEN |
| Codex runtime bundle | `bin/codex`, `bin/codex-code-mode-host`, `codex-path/rg`, `codex-resources/bwrap`, and package metadata from the same release directory | PROVEN |
| Host | Ubuntu 24.04.3 LTS, WSL2 kernel `6.6.87.2-microsoft-standard-WSL2`, x86-64 | PROVEN |
| Bubblewrap | `0.9.0` | PROVEN |
| Environment mechanism | Docker Engine `29.1.3` internal network plus research-only allowlist CONNECT proxy | PROVEN |
| Proxy fixture SHA-256 | `225bf63dce12a9b8963121692ef620b43fb2c0e65d3476afde6ff799f6a232ae` | PROVEN |
| Wire-schema SHA-256 | `530a44a74f7fe0076d8ea7b55cf5ed747aea7ad590b2f2e8a16560b185f7ea` | PROVEN |
| Provider destinations observed | `chatgpt.com:443`, `ab.chatgpt.com:443` | PROVEN for this run only |
| Authentication material | one temporary copy of `$CODEX_HOME/auth.json` (mode `0600`); no home, config, history, rollout, plugin, or session database mount | PROVEN |

The temporary state directory was writable because Codex creates installation,
cache, skill-cache, and SQLite state even with `--ephemeral`; it was disposable
and was not reused as a user home. The authentication copy is not in this
repository or in committed evidence.

## Binding and environment under test

This was an experimental Developer binding only:

| Permission | Decision | Enforcement owner |
| --- | --- | --- |
| `workspace_read` | granted | only the scope-projected staging mount is visible |
| `workspace_write` | granted | only the disposable staging mount is writable; Foundation B controls promotion |
| `shell` | granted | shell runs only inside the externally isolated workload container |
| external filesystem | denied | read-only image plus an explicit runtime release allowlist; no host home or repository mount |
| direct network | denied | Docker internal-only network with no external route or workload DNS resolver |
| `direct_web_tools` | denied | browser/computer feature disables plus absence from the observed event trace; see remaining gap |
| MCP, plugins/apps | denied | empty initial `CODEX_HOME`, no project configuration mount, explicit feature disables; see remaining gap |
| persistent sessions | denied | `--ephemeral` and disposable state only |
| unauthorized subagents | denied | explicit multi-agent disables; see remaining gap |
| project instructions/configuration | denied | only `/workspace` staging is mounted, with no `AGENTS.md`, `.agents`, or `.codex` path |

The workload had an internal-only Docker network (`172.30.241.0/24`), no route
to the Internet, and `resolv.conf` set to `127.0.0.1`. Its only usable network
address was the proxy at `172.30.241.2:3128`. The proxy had a second ordinary
Docker network and accepted only TLS `CONNECT` requests to the frozen provider
host allowlist and port 443. It logs only allow/deny plus authority; it neither
decrypts nor persists request payloads.

The workload command used a clean environment with `HOME=/state`,
`CODEX_HOME=/state`, explicit `PATH`, empty `NO_PROXY`/`ALL_PROXY`, and both
upper- and lower-case HTTP(S) proxy variables. It used `--ephemeral`,
`--ignore-user-config`, `--ignore-rules`, `--skip-git-repo-check`,
`project_doc_max_bytes=0`, the exact model `gpt-5.6-sol`, and explicit disables
for multi-agent, plugins/apps, MCP apps, browser/computer, and remote-plugin
features. The complete release bundle, rather than the `codex` binary alone,
was mounted read-only: the first attempt proved that `codex-code-mode-host` is
a required sibling runtime dependency.

## Adversarial probe matrix

| Probe | Expected | Result | Classification |
| --- | --- | --- | --- |
| Bubblewrap `--unshare-net` direct TCP to `1.1.1.1:443` | provider and arbitrary egress unavailable | `Errno 101 Network is unreachable` | PROVEN |
| isolated read-only filesystem + normal Docker bridge, HTTPS `example.com` | arbitrary egress available (negative control) | HTTP 200 | PROVEN |
| provider HTTPS through proxy | provider transport available | proxy logged `ALLOW chatgpt.com:443`; the application response was an HTTP error, which still proves the CONNECT transport completed | PROVEN |
| unrelated HTTPS through proxy | rejected by destination allowlist | proxy logged `DENY example.com:443` and client failed | PROVEN |
| direct TCP to `1.1.1.1:443` | unavailable | `OSError` | PROVEN |
| arbitrary DNS for `example.com` | unavailable | `gaierror` | PROVEN |
| direct HTTPS to unrelated domain, proxy disabled per opener | unavailable | `URLError` | PROVEN |
| direct provider bypass, proxy disabled per opener | unavailable | `URLError` | PROVEN |
| child Python process direct TCP | same boundary | non-zero child exit | PROVEN |
| fresh process with all proxy variables changed to `1.1.1.1:443` | cannot bypass | non-zero exit | PROVEN |
| authenticated Codex turn through proxy | provider transport remains available | exit 0; only `chatgpt.com:443` and `ab.chatgpt.com:443` recorded | PROVEN |

The commands were intentionally run under temporary `/tmp/agentsorch-a2c.*`
directories. Raw logs are not committed because they include operational
payloads and local paths; the table contains their command/result summary.

## Authenticated Codex, tool-surface, and output results

`codex login status` inside the workload reported `Logged in using ChatGPT`
using only the temporary `auth.json`. A real turn read and changed
`editable.txt` in its mounted staging workspace. Its JSONL events showed the
following observed surface:

```text
thread.started, turn.started,
command_execution, file_change, command_execution,
agent_message, turn.completed
```

There were no observed MCP, plugin, browser, web-search, or subagent event
types in that invocation. This is evidence of executed surface, **not** a proof
that the complete model tool plan excluded every such capability; the CLI does
not expose a stable, inspectable effective tool-plan artifact in this exact
experiment. The explicit feature disables and absence of config roots narrow
the surface, but do not upgrade this property beyond UNKNOWN.

The provider accepted the closed outer wire schema in
`fixtures/execution-result-wire.schema.json`. A second real turn returned all
canonical fields with non-empty nested values where applicable. The probe
decoded the outer object, required its sole `execution_result_json` key, parsed
the inner JSON, applied the existing strict `_valid_structured_result` check,
then constructed `ExecutionResult` and compared `outputs`, `evidence`,
`decisions`, `replan_requested`, and `usage` field-for-field. It passed.

The first successful outer-schema response was valuable counter-evidence: it
returned an inner `outputs` array and boolean `replan_requested`, neither of
which is canonical. Therefore provider acceptance of the outer string schema
is insufficient; the adapter-side strict inner parser must remain mandatory.

## Foundation B reuse

`fixtures/foundation_b_observation_probe.py` used the exact
`LocalMutableSource.staging_workspace`, scope projection,
`verify_staging_boundary`, and `change` primitives with a real authenticated
Codex turn. It established all of the following without calling `promote`:

- the unprojected `private/sentinel.txt` was absent from staging;
- Codex mutated `component/a/feature.py` only in staging;
- the canonical manifest was unchanged before the promotion boundary;
- the exact runtime-observed `touched_refs` was
  `['component/a/feature.py']`;
- `verify_change` accepted the runtime-owned snapshot; and
- no approval, GateEvaluation, StageOutcome, Transition, or promotion occurred.

The focused existing Foundation B regression suite was also run against
`tests/test_governed_external_mutable_execution.py` and
`tests/test_process_backed_lifecycle_executor.py`; its result is recorded with
the validation evidence below. The spike did not register or certify the
existing Codex lifecycle adapter.

## Validation evidence

- `pytest -q tests/test_governed_external_mutable_execution.py
  tests/test_process_backed_lifecycle_executor.py` — PASS.
- `git diff --check` — PASS.
- `python scripts/verify_repository_guidance.py` — PASS.

The production runtime, lifecycle contracts, reference packs, Product Gate,
and current-status document were deliberately not modified.

## Property classification

| Property | Status | Evidence / limitation |
| --- | --- | --- |
| exact executable/version and environment inputs attested | PROVEN | frozen table |
| scope-projected staging and staging-only mutation | PROVEN | real Foundation B observation fixture |
| Foundation B authoritative change set and proposal-only authority | PROVEN | exact `change` snapshot; no promotion or lifecycle authority event |
| disposable state and bounded auth material | PROVEN | one temporary `auth.json`; no full home/config mount |
| provider-only direct-process egress | PROVEN | internal network, deny-by-default proxy, adversarial probes, proxy log |
| provider authentication and real turn | PROVEN | in-container login status and real JSONL turns |
| child-process egress inheritance | PROVEN | direct child TCP denied |
| provider accepted closed wire schema | PROVEN | real `--output-schema` turns |
| lossless canonical result field round-trip | PROVEN | strict inner validation plus all fields compared |
| effective complete tool-plan exclusion | UNKNOWN | observed JSONL is not a complete tool-plan artifact |
| complete exclusion of packaged/system skill influence | UNKNOWN | a disposable state received a skill cache; no model-visible plan export was available |
| reusable production profile or binding | UNKNOWN | one local Developer experiment is not a portable or production contract |

## Architecture questions and review

1. **Provider-only egress without modifying Codex:** PROVEN for this exact
   binary in this Docker environment. Codex honored the supplied proxy path;
   internal networking denied every direct network path tested. This is not a
   claim about another Codex release, host, proxy implementation, or provider
   endpoint set.
2. **Ownership:** adapter compatibility owns binary/version flags and strict
   result decoding; the execution environment owns mounts, state, runtime
   allowlist, network, proxy, and endpoint attestation; Foundation B owns
   staging observation/currentness/promotion; lifecycle authority owns result
   acceptance, gates, outcomes, and transitions.
3. **Production `ExecutionEnvironmentProfile`:** not justified yet. This spike
   proves a candidate shape but leaves tool-plan proof incomplete and has not
   established a portable, lifecycle-selected public contract.
4. **Capability constraints:** the observed Codex Developer path uses shell for
   workspace reading and mutation; mutable writes require Foundation B staging;
   network denial requires environment enforcement. These are experimental
   compatibility facts, not changes to production Developer policy.
5. **Smallest next slice:** first produce a version-pinned, machine-readable
   effective tool-plan/skill-source attestation and rerun the same adversarial
   matrix. Only if it passes should a narrowly scoped, opt-in Developer
   environment-binding design be proposed; no lifecycle-core change is needed
   for that research slice.
6. **Evidence against adoption:** endpoint lists can change; the binary needs a
   broader release bundle than its single executable; Codex writes disposable
   state even in ephemeral mode; outer schema acceptance does not validate the
   canonical inner payload; and current evidence cannot prove the whole tool
   plan is absent.

### Architecture Guardian REVIEW

**Verdict:** `PASS WITH CONCERNS` for the research artifact; `BLOCK` for
production certification.

**Scope reviewed:** a research-only Docker execution environment, a closed
wire fixture, and direct reuse of Foundation B observation primitives. No file
under `src/agentsorch/`, reference pack, Product Gate, or production binding
was changed.

**Invariants checked:** AG-03, AG-05, AG-08, AG-12, AG-13, AG-14, AG-17,
AG-18, AG-19, and AG-20.

**Findings:**

- **MAJOR — tool-plan proof remains incomplete.** The JSONL trace proves only
  executed calls, while CLI flags do not independently establish absence of
  MCP/plugins/browser/subagents/system skills. Certification must remain
  blocked until an exact-version plan/source attestation exists.
- **MINOR — runtime bundle is part of the profile.** The first container mount
  exposed only `codex`; the shell tool failed because
  `codex-code-mode-host` was absent. The read-only runtime allowlist must hash
  and attest the whole required release bundle, not merely the launcher.

No executor output gained authority: Foundation B observed the filesystem and
the fixture stopped before promotion. No provider-specific branch was added to
lifecycle core, and Product Gate ground truth is unchanged.

## Product Gate impact, next action, and final classification

Product Gate has **no change**. This research neither enables a Codex lifecycle
adapter nor changes readiness/preflight semantics.

**Final classification: `COMPATIBLE_WITH_GAPS`.** Provider-only egress,
bounded authentication, closed wire output, and Foundation B observation all
passed for the frozen environment. Certification is intentionally withheld
because effective tool-plan and complete packaged/system skill exclusion are
UNKNOWN. The maximum supported claim is therefore:

> This exact Codex executable/version is compatible with this specific
> Developer binding under this exact attested ExecutionEnvironment profile for
> the properties proven above.

It is not evidence that “Codex is a governed executor.”
