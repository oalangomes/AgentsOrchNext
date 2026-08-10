# ADR 0008: Estado e contexto governados

## Status

Aceito; recorte context-first aplicado em `refactor/context-first-core`.

## Contexto

O ativo central do AgentsOrch nao e um catalogo de agentes. E o estado governado
que o runtime consegue montar, projetar, transportar, atualizar e auditar entre
execucoes.

Fontes de verdade continuam sendo codigo, documentacao, regras e sistemas
externos. O estado guarda a visao operacional relevante para uma run, com
proveniencia e checksums quando disponiveis.

## Decisao

Os artefatos possuem responsabilidades separadas:

| Artefato | Responsabilidade |
| --- | --- |
| `Demand` | objetivo e restricoes originais |
| `ExecutionPlan` | estrategia versionada para atingir o objetivo |
| `CanonicalContextState` | conhecimento operacional corrente |
| `ContextProfile` | regras declarativas de projecao e budget |
| `ContextView` | projecao minima entregue a uma invocation |
| `InvocationRecord` | chamada normalizada e opcoes do executor |
| `ExecutionResult` | saida estruturada da execucao |
| `RunEvent` | historico append-only do que ocorreu |
| `Evidence` | origem e sustentacao de fatos e decisoes |
| `Receipt` | prova do que foi executado e sob quais condicoes |

Um `AgentDefinition` pode existir futuramente como extensao repo-owned/adopted,
mas **nao e requisito do bootstrap**. O primeiro runtime deve planejar, projetar
contexto e executar com zero agentes configurados.

## Fluxo bootstrap

```text
Demand -> ExecutionPlan -> CanonicalContextState
                            |
                            v
                      ContextProfile
                            |
                            v
                       ContextView
                            |
                            v
                        Executor
                            |
                            v
                         Result
                            |
                            v
                     Events + Reducer
                            |
                            v
               CanonicalContextState seguinte
```

## Plano e estado

Planos e estado nao sao o mesmo artefato.

- o plano diz o que pretendemos fazer;
- o estado diz o que sabemos agora;
- eventos dizem como chegamos ao estado atual.

Replanejamento deve criar uma nova versao de `ExecutionPlan`, sem sobrescrever a
historia da run.

## Context profiles

Context profiles especializam a informacao, nao a identidade de um agente.
Podem definir:

- collectors;
- campos de estado incluidos/excluidos;
- prioridades;
- budget por categoria e total;
- allowed write paths;
- outputs esperados;
- instrucoes genericas da funcao.

O primeiro profile builtin e somente `developer`. Outros profiles entram apenas
quando uma necessidade real justificar o contrato.

## ContextView

O estado canonico pode ser grande. A `ContextView` e o objeto JSON pequeno e
rastreavel que chega a uma invocation. Ela registra pelo menos:

- `demand_id`;
- `plan_id` e versao;
- `state_version` e checksum;
- profile;
- step/objective;
- itens selecionados e suas sources;
- evidence refs;
- constraints;
- budget usage;
- checksum da propria view.

A view nao exige `agent`.

## Retrieval

Busca semantica e grafo permanecem extensoes futuras e devem usar intencoes
provider-independent. Solr, Cypher ou outro dialeto fisico nao pertence aos
contratos canonicos.

Resultados selecionados podem entrar no estado como `Evidence`; telemetria da
consulta permanece no event log.

## Memory

Memory nao armazena estado operacional da run. O core deve funcionar sem Memory
Tools ou qualquer provider persistente de memoria.

No futuro, runs bem-sucedidas podem produzir candidatos a conhecimento
reutilizavel, sempre sob policy explicita. Memory aprovada volta a novas runs
como fonte de evidence, nao como substituta do estado canonico.

## Persistencia local

Artefatos gerados pelo runtime sao JSON first-class:

```text
.agentsorch/runs/<run-id>/
  demand.json
  plan.json
  plans/plan-vN.json
  state/current.json
  state/state-vN.json
  contexts/<step>.json
  invocations/<step>-attempt-N.json
  results/<step>-attempt-N.json
  receipts/<step>-attempt-N.json
  events.jsonl
  result.json
```

Configuracao humana pode continuar em YAML quando conveniente.

## Consequencias

- o bootstrap nao precisa de Agent Registry;
- especializacao inicial acontece por profile + ContextView;
- handoffs futuros devem evoluir o estado, nao concatenar prompts;
- coders/executores permanecem intercambiaveis por contrato;
- run e auditavel sem historico de chat;
- Solr, graph, memory, multiagente, forks e Hub nao entram no core antes de uma
  necessidade comprovada;
- o primeiro criterio de sucesso e mensuravel: qualidade, contexto/tokens,
  retrabalho e rastreabilidade versus execucao direta do coder.
