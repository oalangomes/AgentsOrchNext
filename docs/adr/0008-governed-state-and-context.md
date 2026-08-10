# ADR 0008: Estado e contexto governados

## Status

Aceito e implementado.

## Contexto

Context packs por perfil resolvem selecao e custo, mas nao representam tudo o
que uma execucao sabe. Sem um estado separado, decisoes, evidencias, handoffs e
progresso tendem a ficar dispersos em prompts, resultados e logs. Isso limita
replay, resume, replanejamento e comparacao entre executores.

## Decisao

O AgentsOrch mantem um `CanonicalContextState` versionado por run. Fontes de
verdade continuam sendo codigo, documentacao e sistemas externos; o estado
guarda referencias, trechos selecionados, decisoes, relacoes, handoffs e
progresso relevantes para a execucao.

Os artefatos possuem responsabilidades separadas:

| Artefato | Responsabilidade |
| --- | --- |
| `Demand` | objetivo e restricoes originais |
| `ExecutionPlan` | estrategia versionada para atingir o objetivo |
| `CanonicalContextState` | conhecimento operacional corrente |
| `ProfileContextPack` | projecao minima para um agente/perfil |
| `InvocationRecord` | chamada normalizada e opcoes do executor |
| `AgentResult` | saida estruturada do agente |
| `RunEvent` | historico append-only do que ocorreu |
| `Evidence` | origem e sustentacao de fatos e decisoes |
| `Receipt` | prova do que foi executado e sob quais condicoes |
| `MemoryCandidate` | conhecimento candidato a sobreviver a run |

Constraints explicitas podem ser adicionadas a Demand com `--constraint` e
permanecem imutaveis em todas as versoes do plano.

## Fluxo

```text
Demand -> ExecutionPlan -> CanonicalContextState
                            |
retrieval -> Evidence ------+
                            v
                    ContextProjector
                            v
                    ProfileContextPack
                            v
                       Invocation
                            v
                   Coder/AgentResult
                            v
                     Events + Reducer
                            v
               CanonicalContextState seguinte
```

## Projecoes por perfil

Context profiles continuam sendo a unidade de especializacao. Eles agora
controlam tambem `state_projection`, prioridades e budget por categoria. A
mesma versao do estado pode gerar views diferentes para functional,
architecture, developer, QA, security e review.

O pack registra `state_version`, `state_checksum`, `evidence_refs` e
`budget_usage`. O projector aplica filtro, ranking, sumarizacao, deduplicacao e
limite antes da invocation.

## Retrieval

Retrieval usa intencoes independentes do backend:

- `SemanticSearchIntent`: query, tipos, filtros e `top_k`;
- `GraphQueryIntent`: sujeito, relacao, direcao, profundidade, limite, tipos de
  relacao e filtros.

Solr traduz essas intencoes para consultas fisicas. Um provider de grafo local
implementa o mesmo contrato sem introduzir Solr ou Cypher nos contratos
canonicos. Resultados selecionados tornam-se `Evidence` com source, revision,
checksum, trust e metadata.

## Eventos e reducer

Eventos semanticos incrementam a versao do estado. Telemetria permanece no
event log, mas nao altera o estado. O `StateReducer` e puro e permite reconstruir
o snapshot atual a partir de `Demand`, plano inicial e `events.jsonl`.

Snapshots usam optimistic locking. Uma gravacao com versao esperada diferente
da persistida falha com conflito em vez de sobrescrever estado concorrente.

## Planos e recuperacao

Planos sao imutaveis. Replanejamento cria `plan-vN`, referencia o plano pai e
registra motivo e evidencia. Resume valida replay, checksum de configuracao,
checksums de agentes e revision Git antes de continuar passos pendentes ou que
falharam.

O comando `runs drift` expoe essa mesma verificacao sem retomar a run. Nao ha
um arquivo de baseline adicional: plano e estado canonico ja preservam os
checksums e a revision necessarios, evitando duplicacao e divergencia.

## Paralelismo e forks

Passos independentes e `read-only` podem executar concorrentemente ate
`max_parallel_steps`. Seus resultados sao reduzidos em ordem deterministica.
Passos que escrevem no mesmo working tree continuam serializados; paralelismo
de escrita exigira isolamento por worktree, nao compartilhamento inseguro.

Forks copiam Demand, planos e um snapshot governado para outra run. O fork
possui evento causal, replay proprio e pode ser comparado por estado, uso,
decisoes, evidencias e arquivos relevantes.

Runs da mesma Demand podem ser consolidadas de forma nao destrutiva. O merge
detecta conflitos de evidence, decisions e handoffs com o mesmo ID, ordena as
colecoes de forma deterministica e materializa uma terceira run com evento
`run.merged`; nenhuma das fontes e alterada.

## Memory

Memory nao armazena estado de runtime. Apenas runs bem-sucedidas podem gerar
`MemoryCandidate`. A promocao para conhecimento reutilizavel exige confirmacao
explicita e policy `memory.write: explicit`. Memory aprovada pode entrar como
provider opcional e volta ao estado como evidencia.

Runs anteriores ao estado governado podem ser migradas por comando explicito.
O log legado e preservado, e os artefatos disponiveis sao reduzidos em uma nova
trilha tipada sem reexecutar agentes.

## Persistencia local

```text
.agentsorch/runs/<run-id>/
  demand.yaml
  request.yaml
  plan.yaml
  plans/plan-vN.yaml
  state/current.yaml
  state/state-vN.yaml
  context/<step>.yaml
  invocations/<step>-attempt-N.yaml
  results/<step>-attempt-N.yaml
  receipts/<step>-attempt-N.yaml
  events.jsonl
  result.yaml
```

## Consequencias

- contexto por perfil permanece e ganha uma fonte governada compartilhada;
- uma run pode ser auditada e reconstruida sem historico de chat;
- handoffs sao transicoes estruturadas, nao transferencia integral de prompts;
- providers e coders permanecem intercambiaveis;
- o custo de persistencia cresce, compensado por retencao e snapshots;
- escrita concorrente no mesmo workspace permanece bloqueada por seguranca.
