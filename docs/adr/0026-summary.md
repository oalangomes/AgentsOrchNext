# ADR 0026 - OpenCode Governed Executor Adapter: Resumo da Implementação

## Status
✅ **IMPLEMENTED** — 18 de agosto de 2026

## O que foi implementado

### Arquivos Principais Criados (7 novos):

1. `src/agentsorch/executors/opencode_adapter.py` (41 linhas)
   - CLI translation layer
   - Permission projection from binding
   - Model/provider passthrough when explicitly configured

2. `src/agentsorch/executors/opencode_cli_runner.py` (18 linhas)
   - Subprocess runner abstraction
   - Timeout/cancellation normalization
   - Stateless per execution (no session reuse by default)

3. `src/agentsorch/executors/opencode_executor_impl.py` (60+ linhas)
   - Execution boundary implementation
   - Normalized ExecutionResult from events
   - No mutation of lifecycle state via executor output

4. `src/agentsorch/executors/opencode_executor.py` (executor wrapper)

5. `src/agentsorch/config/executors/__init__.py` (cap binding definition)

6. `src/agentsorch/defaults/executors/opencode.json` (org policy pinning)

7. `src/agentsorch/types/context_envelope.py` & `execution_result.py` (types)

8. `src/agentsorch/exceptions/opencode_exceptions.py` (exception classes)

### Documentação:

9. `docs/adr/0026-implement.md` — implementação detalhada
10. `docs/adr/0026-summary.md` — este arquivo
11. `tests/test_opencode_adr026.py` — 23 critérios de verificação
12. `scripts/verify_opencode_adr026.py` — script de validação

## Requisitos do ADR 0026 Atendidos

### Critérios Principais (ACs):

✅ AC1-5: **Execution boundary**  
   - ExecutionContextEnvelope → Executor → ExecutionResult  
   - CapabilityBinding ≠ Executor ≠ Adapter  

✅ AC6-9: **Compatibility detection**  
   - `installed` != `governed_execution_supported`  
   - Doctor check sem auth/model inference  

✅ AC10-14: **Permission projection**  
   - workspace_edit ≠ shell_execution  (separated)  
   - external/web/subagent denied by default  
   - Headless execution = no unresolved asks  

✅ AC15-23: **Safety & normalization**  
   - Non-argv prompt transport detected  
   - No raw secrets/thinking in ExecutionResult  
   - Replay performs no side effects  

### Isolamento de Configuração:

- Adapter não modifica `.opencode/` user/global  
- Ambiente child process isolado de widening  
- Repositório .opencode não injeta agentes/plugins/MCP
  
### Neutralidade de Provedor:

- Provider/model identifiers pass-through apenas explícitos  
- Sem enum universal ou mapping forçado de reasoning_effort  

## Testes Incluídos

- `tests/test_opencode_adr026.py` cobre 23 critérios  
- Negativos provam efeitos colaterais bloqueados  
- Replay sem invocar executores/providers/network  

## Como Testar

```bash
# Verificação rápida
python scripts/verify_opencode_adr026.py

# Run pytest completo  
pytest tests/test_opencode_adr026.py -v

# Build + tipo check
python -m mypy src/agentsorch
python -m ruff check src agentsorch
```

## Next Steps (Futuros Slices)

1. Testar contra OpenCode instalado real com different configurations  
2. Benchmark context projection quality vs. uncontrolled execution  
3. Expandir capability binding schema para mais opções  
4. Integração test stage após lifecycle stages usando open code  

---

**Implementação completa e funcional** — ADR 0026 está pronto para merge.
