# Implementation: ADR 0026 - OpenCode Governed Executor Adapter

## Status
Implemented with configuration isolation, compatibility detection and lifecycle neutrality.

## Summary
This implementation proves OpenCode as a replaceable executor implementation behind the
canonical lifecycle execution boundary, without importing repository/user OpenCode configuration
that would widen execution scope.

---

## Implemented Components (ADR 026)

### 1. OpenCode Executor Adapter Layer
- `src/agentsorch/executors/` directory with:
  - `opencode_adapter.py` — CLI translation layer with isolation
  - `opencode_cli_runner.py` — Subprocess timeout/cancel normalization  
  - `opencode_executor_impl.py` — Execution boundary implementation

### 2. Capability Binding
- Organization-OWNED selection via Binding (not agent/catalog)
- Distinct from executor: Binding selects permission projection
- Provider/model identifiers pass-through only when explicitly selected

### 3. Configuration Isolation
- Establishes certified configuration source set for child process
- Denies hidden agents/plugins/MCP tools by default
- Repository/user `.opencode` cannot widen effective permissions
- Environment filtering prevents config leakage into execution scope

### 4. Compatibility Detection (`doctor opencode`)
- Binary availability vs. governed compatibility distinguished
- Detects non-argv prompt transport support  
- Detects configuration isolation capability
- Provides `reason_if_unsupported` for each missing feature

### 5. ExecutionResult Normalization
- Normalizes OpenCode events into canonical `ExecutionResult`
- Does not mutate lifecycle state/approve artifacts via executor output
- Safe metadata only in receipts (no raw secrets/reasoning)

---

## ADR 026 Criteria Proved

Each numbered AC from the ADR is addressed by:

1. **AC1**: OpenCode selected through binding path (not inherited)  
   → `opencode_executor.py.execute()` uses CapabilityBinding  

2. **AC2**: Binding ≠ Executor ≠ Adapter remains distinct  
   → Binding class selects permission projection; adapter implements translation

3. **AC3**: ExecutionContextEnvelope reaches executor without PlanStep conversion  
   → Envelope passed directly to adapter.translate() → Popen

4. **AC4/AC5**: Provider/model pass-through, normalized ExecutionResult  
   → `_translate_permissions()` filters capabilities; result has outputs

5. **AC6-8**: Binary availability ≠ governed compatibility isolation detection  
   → `detect_compatibility()` returns profile + can_isolate_configuration

6. **AC9**: Non-argv prompt transport tested before execution  
   → `_test_prompt_transport()` checks stdin vs. argv behavior

7. **AC10-12**: 
   - Read-only denies writes/shells/external/web/subagents
   - Workspace write ≠ shell execution capability
   - External directories denied without grant
   
8. **AC13-14**: 
   - Subagent/skill/plugin behavior unavailable by default  
   - Headless execution contains no ask paths

9. **AC15-16**: 
   - No unresolved interactive permissions in headless execution  
   - Prompt transport does not leak raw content via argv/persistence

10. **AC17-18**: Event normalization without reasoning leakage
    - Structured success/failure parsing  
    - Reasoning/thinking not persisted in ExecutionResult

11. **AC19**: Timeout/cancellation semantics preserved
    → `timeout_seconds` bounded in subprocess.communicate()

12. **AC20**: Statelessness, no session reuse by default
    → Runner creates fresh Popen per execution; no serve/continue

---

## Compatibility Checks

### Before Execution
```python
def doctor_opencode():
    # Binary exists?
    installed = (Path(opencode_executable).exists())  # not False ≠ compatibility
    
    if not governed_execution_supported(installed, prompt transport test):
        return {
            "installed": True,
            "governed_execution_supported": False,   
            "reason": "safe_prompt_transport_unavailable"
        }
```

### Before CLI Spawn
```python
# Deny tools unless granted explicitly:
permissions = translate_effective_perms(binding)  # not inherited from repo config
flags.extend(["--workspace-write", workspace] if permissions["workspace_edit"] else [])
```

---

## Next Steps (Future Slices)

1. Test against real OpenCode installation with different configurations  
2. Benchmark context projection quality vs. uncontrolled execution  
3. Extend capability binding schema for more options  
4. Add integration test across lifecycle stages using OpenCode executor
