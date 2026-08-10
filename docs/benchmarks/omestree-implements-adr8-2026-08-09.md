# Benchmark: AgentsOrch legado implementando a ADR 0008

Data: 9 de agosto de 2026 (America/Sao_Paulo).

## Objetivo

Usar o `agentsorch runtime invoke-executor --name coder-cli` do repositorio
`omestree` para implementar integralmente `TASK_SPEC.md` em um clone isolado do
AgentsOrch Next no baseline `6d416c2`.

O workspace entregue em `agentsorch-next` nao foi alterado. O experimento usou
`gpt-5.6-sol`, sandbox `workspace-write` e duas invocacoes governadas:

1. implementacao, reasoning `medium`, timeout de 1.200 segundos;
2. retomada para gates e lacunas, reasoning `low`, timeout de 600 segundos.

## Resultado do orquestrador

As duas invocacoes terminaram com status `failed` por timeout. A segunda nao
retomou a sessao Codex anterior; iniciou outra thread sobre o worktree parcial.

Mesmo assim, o worktree final conteve uma implementacao substancial:

- 21 arquivos rastreados alterados, com +1.239/-135 linhas;
- tres arquivos novos: ADR, exemplo de run e testes governados;
- contratos, estado, contexto, runtime, CLI, schemas, configuracao e docs;
- Demand/constraints, replan, reducer, snapshots, replay, receipts, resume,
  forks/merge, memory, migracao e paralelismo read-only.

## Gates finais

| Gate | Resultado |
| --- | --- |
| Testes proprios | 46 passed |
| Branch coverage | 72% |
| Ruff lint | passou |
| Ruff format | passou |
| Compileall | passou |
| Git diff check | passou |
| MyPy strict | **falhou: 1 erro** |

O erro MyPy esta em `cli.py`: um `dict[str, KnowledgeProvider]` e passado para
uma API que espera a uniao de tres protocols em um dicionario invariante.

## Avaliacao externa

A suite de referencia do AgentsOrch Next nao foi copiada para o agente. Depois
da execucao:

- 36/37 testes de referencia fora do modulo governado passaram;
- o unico desvio foi a exportacao de dois schemas adicionais, `Decision` e
  `Handoff`, que nao e defeito funcional;
- a suite governada de referencia nao coletou porque espera o modulo publico
  `agentsorch.retrieval`, enquanto a tentativa colocou os protocols e o provider
  local dentro de `agentsorch.context`;
- os testes proprios nao exercitam paralelismo real, drift de resume nem uma
  invocation real produzindo receipts.

Um smoke E2E do CLI produzido criou Demand, plano, context packs, invocations,
results, receipts, dez snapshots e event log. `runs replay` reproduziu o
checksum persistido.

O smoke tambem revelou que o context pack de QA inclui o plano completo e todos
os `steps`. A implementacao de referencia envia somente a visao do passo atual,
dependencias, proximo passo e gates. Portanto a projecao minima por perfil ficou
incompleta na tentativa.

## Auditoria do AgentsOrch legado

O runtime antigo preservou envelopes e audit logs, mas apresentou quatro
problemas operacionais:

1. ambos os processos Codex foram encerrados por timeout sem checkpoint ou
   resume de sessao;
2. `raw_log_available` foi marcado como `true`, embora a policy configure
   `raw_log_artifact: false` e apenas previews truncados sejam persistidos;
3. o primeiro stdout capturado tinha cerca de 715 KB e o segundo 285 KB, mas o
   material util foi truncado para 2.000 caracteres;
4. a telemetria registrou zero tokens reais e estimou custo como
   `gpt-4o-mini`, apesar da invocation usar `gpt-5.6-sol`.

Por isso nao existe comparacao de tokens/custo confiavel para este experimento.

## Comparacao com a entrega atual

| Metrica | Tentativa via omestree | Implementacao atual |
| --- | ---: | ---: |
| Status da invocacao | 2 timeouts | concluida |
| Testes | 46 | 46 |
| Coverage | 72% | 76% |
| MyPy strict | 1 erro | passou |
| E2E real com coder | nao concluido | passou |
| Replay smoke | passou | passou |
| Projecao minima do plano | incompleta | passou |
| Telemetria real | indisponivel | persistida |

## Conclusao

O AgentsOrch legado consegue disparar o coder e produzir uma tentativa coerente
sobre outro repositorio. Ele nao concluiu a demanda de forma autonoma: precisou
de duas invocacoes, ambas expiraram, deixou um gate de tipos vermelho e nao
preservou telemetria suficiente para medir o custo real.

O principal ganho demonstrado foi o envelope governado da chamada. Os pontos
que precisam evoluir no `omestree` sao checkpoint/resume da sessao do coder,
captura estruturada incremental do JSONL, propagacao de usage real, gates
executados pelo runtime e decomposicao de demandas grandes em passos menores.

## Artefatos locais

```text
/tmp/omestree-agentsorch-next-attempt
/tmp/omestree-agentsorch-next-smoke
/tmp/omestree-agentsorch-next-request.json
/tmp/omestree-agentsorch-next-resume.json
```
