# Estado atual

Data de referencia: 17 de agosto de 2026.

## Autoridade e target aprovado

Este arquivo descreve somente o que esta implementado. A arquitetura normativa
atual e lifecycle-first e esta listada em `docs/index.md`; seu Slice 0 generico
esta implementado, enquanto os proximos slices funcionais permanecem pendentes. `ExecutionPlan`, `PlanStep`, `CanonicalContextState`,
`ContextProfileDefinition` e persistencia por Run sao estruturas transicionais
do bootstrap, nao uma arquitetura concorrente.

## Recorte atual

A branch `refactor/context-first-core` redefine o bootstrap do AgentsOrch para
provar uma unica vertical:

```text
Demand -> ExecutionPlan -> CanonicalContextState
       -> ContextProfile -> ContextView
       -> Executor -> Result
       -> events + StateReducer -> novo estado
```

## Implementado neste recorte

- zero agentes builtin e zero dependencia obrigatoria de Agent Registry;
- um profile declarativo inicial: `developer`;
- dois executores intercambiaveis no bootstrap: Codex CLI e GitHub Copilot CLI;
- planner deterministico de um passo, baseado em profile + executor;
- `CanonicalContextState` versionado e reconstruivel por eventos;
- `ContextProjector` com include/exclude, prioridades e budget;
- Context Resolution V2 com referencias deterministicas, discovery separado,
  eligibility por relevance e precedencia estrutural por autoridade/trust;
- provider read-only `github-issues`, desabilitado ate configuracao explicita;
- rede de contexto independente da rede do executor e cross-repo deny-by-default;
- GitHub Issues com source refs canonicas, chunking Markdown, classificacao por
  sinais verificaveis e erros tipados;
- expansion de relationships em memoria com limite de profundidade/nos,
  deduplicacao, protecao contra ciclos e audit trail;
- `ContextView` JSON sem campo `agent` obrigatorio;
- Demand, Plan, State, Context, Invocation, Result e Receipt persistidos em JSON;
- Slice 0 executavel com lifecycle e stage genericos, sem termos de dominio;
- aggregate persistente por Demand, event stream, snapshots, replay/checksum e
  optimistic concurrency por state version;
- envelope imutavel criado para uma Execution ja identificada, auditado antes
  da invocacao e com checksum semantico independente de `run_id`; fake
  deterministico, Artifact `proposed`/`validated`/`approved`, GateEvaluation,
  StageOutcome e TransitionResolver separados;
- `NEEDS_REVISION` preservado como condicao corrigivel/runnable distinta de
  `BLOCKED`; `FAIL` permanece um GateEvaluation auditavel e o Slice 0 aplica
  `blocked` apenas como fallback operacional seguro; `CanonicalDemandState v3`
  preserva as referencias Slice 0 sem blobs e readers mantem v1/v2 legiveis;
- Engineering Harness pytest para sucesso, artefato invalido, gate bloqueado,
  replay sem efeitos, duas runs, concorrencia e upcast do legado;
- `events.jsonl` append-only;
- CLI minima para plan, context build, ask/run, doctor e schemas;
- JSON Schemas para os artefatos publicos do core;
- configuracao humana opcional sem catalogo builtin de agentes ou flows.
- `KnowledgeSearchBackend` substituivel, com LocalSemantic default e Solr BM25
  opcional;
- projecao Solr versionada de `KnowledgeDocument`, snapshot por repository,
  sync incremental seguro, rebuild e Docker Compose local pinado;

O adapter do GitHub Copilot usa a mesma `ContextView` do Codex. A diferenca fica
confinada ao contrato de executor: prompt via stdin, execucao programatica sem
perguntas interativas e permissoes de ferramenta limitadas pelo sandbox
`read-only` ou `workspace-write`.

## Intencionalmente fora do bootstrap

- Entry admission e resolução de ContextNeed;
- RoleProfile/ExecutionPolicy funcionais e gates compostos;
- reference organization pack executado pelo runtime;
- catalogo de agentes builtin;
- flows multi-step como pre-requisito de planejamento;
- UX Agent e planners multiagente;
- embeddings e retrieval vetorial (Solr lexical e opcional ja esta disponivel);
- graph database e graph providers externos (a expansao limitada de evidencias
  do Resolver nao depende deles);
- memory persistente;
- Claude e Gemini como adapters builtin;
- Hub, marketplace e federacao remota;
- forks, merge/resume avancado de runs;
- executores builtin de Git, PR, CI, build e deploy.

Codigo historico de algumas dessas experiencias pode continuar no repositorio
durante a transicao, mas nao pertence a API publica nem ao caminho de bootstrap
e nao conta como capacidade pronta do core.

## Criterio de pronto da vertical

Uma execucao deve funcionar com nenhum agente configurado:

```text
zero builtin agents
        -> demand.json
        -> plan.json
        -> state/current.json
        -> developer ContextView JSON
        -> Codex ou GitHub Copilot
        -> result.json
        -> state atualizado + events.jsonl
```

O replay dos eventos deve reproduzir o checksum do estado persistido.

## Proxima validacao

Depois da estabilidade tecnica, comparar a mesma demanda executada diretamente
pelo coder e via ContextView governada, medindo ao menos:

- tokens de entrada e tokens nao cacheados quando o executor reportar uso;
- quantidade de arquivos/contexto irrelevante lido;
- tempo;
- retrabalho;
- testes/criterios atendidos;
- qualidade e rastreabilidade do resultado.

O objetivo atual nao e provar uma plataforma completa de agentes. E provar que
a preparacao e projecao governada de estado/contexto gera valor mensuravel e
permanece independente do coder escolhido.

O Slice 0 implementado esta descrito em
`docs/lifecycles/new-project-v1.md`. Ele prova o esqueleto do lifecycle
com fakes determinísticos:

```text
SourceArtifact -> Demand -> LifecycleInstance -> StageInstance
-> Fake Execution -> ExecutionResult -> Artifact candidate/validation
-> GateEvaluation -> StageOutcome -> TransitionResolver
-> Domain Event -> CanonicalDemandState -> Replay
```

Slice 01 continua sendo o primeiro slice funcional. Slice 0 não usa modelos,
providers reais nem lógica de Solution Definition, e replay não repete efeitos.

O estado mantém dois identificadores: `checksum` integral para persistência e
auditoria, e `semantic_checksum` para identidade do trabalho governado. Runs,
timestamps e demais metadados operacionais permanecem auditáveis sem alterar a
identidade semântica do mesmo trabalho.

`state_version` agora é a versão semântica governada; `event_sequence` ordena
todo o stream persistido. Eventos `run.started`/`run.resumed` avançam somente a
sequência de auditoria, não a versão semântica.
