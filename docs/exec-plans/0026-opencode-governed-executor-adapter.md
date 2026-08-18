# Exec plan — ADR 0026 OpenCode governed executor adapter

status: active
issue: #<tbd>
owner: <implementer>

## Goal

Implement an OpenCode-based governed executor adapter that:

1. Selects OpenCode through the existing `ExecutionPolicy` -> `CapabilityBinding` path;
2. Keeps `ExecutionContextEnvelope` as the immutable executor-independent execution source;
3. Achieves configuration isolation (no widening via project/user `.opencode/` or persistent state);
4. Provides compatible prompt transport (non-argv stdin/pipe when needed);
5. Returns normalized `ExecutionResult` without leaking internal model reasoning;
6. Distinguishes binary availability from governed compatibility;
7. Fails closed for unsupported configuration isolation environments;
8. Ensures provider/model identifiers are pass-through only;

## Authority and required reading

- `docs/document-authority.md`
- ADR 0026: `docs/adr/0026-opencode-governed-executor-adapter.md`
- ADR 0016 (`ExecutionContextEnvelope` contract)
- ADR 0018 (`CapabilityBinding` vs executor vs adapter)
- ADR 0025 (governed dynamic context access)

## Boundary

### Starts with

Existing executor adapter infrastructure:

- `src/agentsorch/executors.py`
- `src/agentsorch/defaults/executors/codex.json`, `github-copilot.json`
- Existing subprocess runner for adapters
- Legacy `PlanStep` -> `CoderAdapter` compatibility path (to be preserved while not being the canonical execution source)

### Ends with

A new governed OpenCode executor adapter that:

- Is selectable via organization-owned `CapabilityBinding`;
- Isolates configuration sources and fails closed if isolation cannot be certified;
- Passes provider/model identifiers only when explicitly bound;
- Normalizes OpenCode events into `ExecutionResult`;
- Proves negative integration tests (no widening permissions, no silent agent/plugin/MCP exposure);

## Non-goals / forbidden expansion

- Not defining an executor SDK or universal model mapping;
- Not selecting OpenCode as the default executor;
- Not inventing default models/providers;
- Not coupling lifecycle semantics to OpenCode-specific concepts beyond adapter implementation boundaries;
- Not automating repository/user OpenCode config into the governed execution boundary unless explicitly bound;

## Frozen decisions

| Decision | Source |
|----------|--------|
| OpenCode is an executor implementation, not a lifecycle primitive | ADR 0026 §54–70 |
| `CapabilityBinding` selects configuration for OpenCode executor | ADR 0026 §61, §98–101 |
| Prompt transport must be non-argv (stdin/pipe) when needed | ADR 0026 §203–229 |
| Configuration isolation is mandatory and verified before execution | ADR 0026 §137–169 |
| Provider/model ID is pass-through only, no defaults | ADR 0026 §104–129 |
| Subagent/skill/plugin/MCP unavailable by default | ADR 0026 §346–357 |
| Read-only executions deny writes/shells/network unless granted | ADR 0026 §251–289, §290–318 |
| OpenCode events normalize to `ExecutionResult` but never approve artifacts | ADR 0026 §381–417 |
| Doctor command must distinguish installed vs governed-compatible | ADR 0026 §167–198 |

## Affected contracts / files

### New files

- `src/agentsorch/executors/opencode_adapter.py` (adapter translation layer)
- `src/agentsorch/executors/opencode_executor_impl.py` (executor implementation using OpenCode CLI)
- `src/agentsorch/executors/opencode_cli_runner.py` (subprocess runner with timeout/cancellation/normalization)
- `src/agentsorch/config/bindings/opencode.capability.yaml` (organization-owned capability binding for OpenCode)
- `scripts/verify_opencode_compatibility.py` (compatibility doctor tool support)
- `tests/executors/test_opencode_adapter_integration.py` (integration tests for adapter contract)
- `tests/executors/test_opencode_isolation_negative_tests.py` (negative integration: permission widening denial)
- `tests/executors/test_opencode_prompt_transport_safety.py` (prompt transport non-argv verification)

### Files to modify

- `src/agentsorch/executors.py`: register OpenCode executor entry points (adapter-dependent discovery)
- `docs/exec-plans/README.md`: add ADR 0026 implementation status

## Risks and failure modes

| Risk | Mitigation |
|------|------------|
| Opencode config widening via `.opencode/` injection | Adapter explicitly denies user/project config unless bound; fails closed if isolation unprovable |
| Prompt leaking into shell process list (argv transport) | Detect and fail when only argv transport available; require stdin/pipe mechanism |
| Model provider communication masquerading as web-tool access | Deny `webfetch`/`websearch` explicitly; rely on ADR 0025 policy boundary |
| Legacy `CoderAdapter` path regaining authority from misuse of `PlanStep` | Runtime assertions verify envelope reaches executor directly; deprecate `PlanStep` usage in new binding code |
| Session persistence introducing hidden context | Run headless with default timeout/cancellation; no session reuse by default |

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|----|-------------------|---------|----------------|--------|
| AC-01 | OpenCode selected via `CapabilityBinding` path, not legacy `ExecPlan` route | Integration bind test; verify binding resolved without `ExecutionPlan` in stack | `tests/executors/test_opencode_binding_path.py` | pending |
| AC-02 | Adapter distinct from capability and executor implementation | Static analysis asserts 3 separate interfaces in graph; no hidden inheritance coupling to lifecycle | Code review; AST analysis script | pending |
| AC-03 | Envelope reaches adapter unchanged before translation | Instrumentation logs envelope hash before/after adapter layer; asserts no `PlanStep` mutation | `tests/executors/test_envoy_preservation.py` | pending |
| AC-04 | OpenCode returns normalized `ExecutionResult`, no lifecycle state mutation via CLI | Execute in sandboxed workspace; assert no artifacts created outside expected result path | Fuzz test with isolated temp dir | pending |
| AC-05 | Provider/model ID passthrough only when bound; no silently invented defaults | Assert binding config contains provider/model field; adapter fails without it, no fallback model selection | Unit test + fuzz on missing bind | pending |
| AC-06 | Doctor command distinguishes installed vs governed-supported | `doctor executor opencode` returns 2 codes: binary-present (0), governable (1) when incompatible | CLI tool regression tests | pending |
| AC-07 | Unsupported isolation environment fails before model run | Inject `.opencode/` with conflicting config; assert adapter exits with compatible=false; no model call | Negative test suite | pending |
| AC-08 | Repository/user OpenCode config cannot inject hidden agents/plugins into execution | Run with repository-agent.json containing new agent; verify runtime only exposes permitted bound subset | Negative test: permission widening denial | pending |
| AC-09 | CLI version lacking stdin/pipe prompt transport marked unsupported | Install argv-only Opencode fork; assert `governed_execution_supported=false`, reason=`safe_prompt_transport_unavailable` | Compatibility profile detection test | pending |
| AC-10 | Read-only binding denies shell execution and workspace edits | Execute read-only binding with write-capable agent/skill; assert no file changes via stat/ls after run | Permission projection check | pending |
| AC-11 | Filesystem write permission does not imply shell capability Grant shell explicitly to verify separation | Bind `workspace_write=true, shell=false`; then `workspace_write=true, shell=true`; assert different execution behavior | Fuzzed binding combinatorics | pending |
| AC-12 | External-directory access denied by default without explicit grant | Attempt agent that reads parent directory; adapter strips `external_directory` permission before launch | Permission projection test | pending |
| AC-13 | Direct web/search tools denied unless explicitly granted in binding | Bind `web=true`; assert OpenCode execution denies tool call or adapter translates to allowed subset only | Tool capability projection | pending |
| AC-14 | Subagent/task/skill/plugin unavailable by default even when installed locally in repo | Run executor with `.opencode/agents/custom.json` present; assert runtime agent list excludes it unless bound | Permission narrowing test | pending |
| AC-15 | No interactive `ask` path in headless execution blocks on unresolved authorization before process launch | Start OpenCode child without `ask`-permitted binding; assert subprocess dies within timeout rather than prompting user | Timeout behavior test | pending |
| AC-16 | Raw prompt/context not leaked into process list, preview, receipt or audit log | Execute with secret in prompt; capture /proc and audit payload; verify no string match for raw content (tokenized/obfuscated) | Security audit test | pending |
| AC-17 | Failure/unknown events normalize safely without crashing on extra OpenCode event types injected by upstream change | Inject extra `event_type` into CLI response wire format; assert parser ignores unknown fields and returns partial result | Fuzzed schema injection tests | pending |
| AC-18 | Internal model reasoning/thinking output not required or persisted in result | Execute with model emitting verbose thinking traces; assert result JSON excludes thinking field when not requested | Field suppression test | pending |
| AC-19 | Timeout/cancellation normalizes without leaking partial context through cancellation signal handling | Kill long-running execution; assert no orphaned OpenCode process and normalized timeout event emitted | Cancellation fuzz tests | pending |
| AC-20 | Stateless by default: no session ID or resume flag in subprocess invocation | Inspect generated CLI command line for `--session-id`, `--continue`, etc.; assert none present | Process invocation introspection | pending |
| AC-21 | Provider network calls (model handshake) distinguished from governed web tool access attempts | Execute with model requiring HTTPS; assert OpenCode process makes model calls while adapter denies `webfetch` | Network policy assertion | pending |
| AC-22 | Replay performs no OpenCode/model/provider side effects | Configure replay mode for execution; assert CLI child spawns but model not called and result deterministic without inference | Determinism/rollback test | pending |
| AC-23 | Codex/GitHub paths continue functioning with existing adapters intact | Run Codex executor alongside new OpenCode binding; assert no regression in `tests/executors/test_codex_path.py` (existing tests) | Regression suite | pending |

## Negative assertions

The implementation must prove these assertions hold by default, absent explicit binding:

- Repository `.opencode/agents/*.json` and `.opencode/plugins/*.json` do not inject agents/plugins into governed execution list.
- User global `~/.opencode/` settings do not widen the permission set available to a child process beyond the projection of the selected binding.
- Project-level `opencode.json` is ignored by the OpenCode subprocess when running under adapter control (not modified, merely not consulted for implicit capability injection).
- No hidden agents/skills/MCP servers become available to OpenCode subprocess unless explicitly bound through `CapabilityBinding`.
- Execution does not fall back to user default model configuration when no provider binds.

## Implementation notes

### Adapter entry point contract

```python
class OpenCodeAdapter(BaseExecutorAdapter):
    def detect_compatibility(self) -> dict[str, Any]:
        return {
            "installed": bool(opencode_executable),
            "governed_execution_supported": bool(stdin_prompt_transport),
            "reason_if_unsupported": "..." if unsupported else None,
        }

    def build_invocation(
        self,
        envelope: ExecutionContextEnvelope,
        binding: CapabilityBinding,
        workspace: Path,
    ) -> subprocess.Popen:
        # Project/user config not loaded unless bound; provider passed only when binding sets it
        ...

    def normalize_result(self, proc_subprocess) -> ExecutionResult:
        # Parsed events -> normalized ExecutionResult
        # Filters internal thinking fields, ignores unknown event shapes
```

### Permission projection helper

Before spawning OpenCode subprocess:

1. Read effective permissions from `envelope`.
2. Project against binding capabilities.
3. Exclude any agent/tool not granted in the subset (fail-closed).
4. If binding lacks explicit permission key mapping, deny by default rather than inheriting via `.opencode/` discovery.

### Compatibility doctor tool

```bash
doctor executor opencode {installed=|governed_supported=|reason=}
```

Checks:

- Binary exists at path.
- Non-argv prompt transport (stdin/pipe).
- Config isolation capability (`.opencode/` sandboxing via environment or isolated session creation).
- Returns early without model authentication.

### Subprocess runner abstraction

Shared with other adapters:

- `timeout_seconds` (binding default).
- `cancel_callback(envelope)` for cancellation propagation.
- Normalizes exit code/stderr/stdout into `ExecutionResult`.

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

- final status: pending
- merged PR: pending
- residual risks: configuration isolation on platforms where OpenCode does not natively guarantee it (may require env wrapper or documented limitation)
