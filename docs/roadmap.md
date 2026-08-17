# Roadmap

> **Documento historico do bootstrap.** Os marcos abaixo registram o runtime ja construido. O proximo plano normativo e o [plano incremental de `new-project-v1`](lifecycles/new-project-v1.md#incremental-implementation-plan), iniciado pelo Slice 0 de contratos e persistencia por Demand.

## Milestone 0: Fundacao escrita

- [x] tese e principios do produto;
- [x] arquitetura alvo e fronteiras de responsabilidade;
- [x] ADRs para agentes, flows, contexto, adapters, UX e Hub;
- [x] estrategia de reaproveitamento do prototipo anterior;
- [x] modelos tipados e planner minimos;
- [x] testes unitarios iniciais do planner;
- [x] schemas versionados completos para os contratos do MVP.

## Milestone 1: Planejamento local confiavel

- [x] carregamento e merge de configuracao builtin/global/repo/run;
- [x] registry local de agentes, flows, coders, profiles e scripts;
- [x] versoes e checksums nos contratos principais;
- [x] selecao de flow para `test_coverage` e `feature_delivery`;
- [x] plano com overrides, budgets, gates e confirmacao;
- [x] comandos `list`, `inspect` e `plan` instalados pela CLI.

## Milestone 2: Contexto por perfil

- [x] `RunContext` e `ProfileContextPack` tipados;
- [x] coletores builtin de repo, alvo, testes, comandos e diff;
- [x] suporte a coletores/scripts declarados pelo repositorio;
- [x] packs por perfil deterministas;
- [x] limites, checksum e proveniencia;
- [x] provider Solr com expansao relacional limitada;
- [x] dry-run para inspecionar contexto sem chamar coder;
- [x] cache persistente de context items.

## Milestone 3: Execucao Codex end-to-end

- [x] CoderAdapter e adapter Codex CLI;
- [x] `doctor` para executavel e versao;
- [x] modelo, reasoning, contexto, sandbox e timeout configuraveis;
- [x] runtime multi-step com timeout e resultado normalizado;
- [x] audit log local;
- [x] gates de testes focados;
- [x] teste real em um repositorio consumidor;
- [x] cancelamento cooperativo e politica automatica de retencao.

## Milestone 4: UX Agent e multiagente

- [x] comando `agentsorch ask`;
- [x] interpretacao LLM da demanda e parametros;
- [x] recomendacao/ajuda de configuracao;
- [x] flows multiagente com handoffs tipados;
- [x] planner de decomposicao assistido por mais de um agente;
- [x] retry e gates compostos;
- [x] budget por passo e max-depth de retrieval.

## Milestone 5: Registry de repositorios

- [x] `repositories.yaml` local;
- [ ] selecao e troca de workspace pelo UX Agent;
- [ ] comandos e policies herdados entre repositorios;
- [x] discovery/adoption de agentes repo-owned;
- [x] execucao mista de agentes builtin e adotados.

## Milestone 6: Camada compativel com Hub

- [x] import/export de catalogos de agentes;
- [x] fontes locais federadas read-only por `repo://`;
- [ ] policies e trust centralizados;
- [x] referencias de source cross-repo;
- [ ] auditoria central;
- [ ] lifecycle e publicacao remotos.

## Milestone 7: Estado e contexto governados

- [x] `Demand`, `Evidence`, `AgentResult`, `InvocationRecord` e `Receipt` tipados;
- [x] `CanonicalContextState` versionado com snapshots e optimistic locking;
- [x] event log append-only separado de telemetria;
- [x] reducer deterministico e replay com verificacao de checksum;
- [x] context projection e budget por perfil/categoria;
- [x] handoffs, decisoes e replan requests como transicoes estruturadas;
- [x] planos imutaveis e replanejamento `plan-vN`;
- [x] resume com validacao de state/config/source drift;
- [x] paralelismo governado para passos independentes read-only;
- [x] forks reproduziveis e comparacao de executores;
- [x] memory local opcional com escrita explicita;
- [x] intencoes provider-independent para busca semantica e grafo.

## Adiado

- marketplace;
- catalogos remotos completos;
- Hub distribuido completo;
- site de documentacao gerado;
- ecossistema amplo de plugins;
- paralelismo de escrita isolado por Git worktrees;
