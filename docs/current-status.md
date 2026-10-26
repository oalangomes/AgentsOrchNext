# Estado atual

Data de referencia: 20 de setembro de 2026.

## Autoridade e target aprovado

Este arquivo descreve somente o que esta implementado. A arquitetura normativa
atual e lifecycle-first e esta listada em `docs/index.md`; seu Slice 0 generico
e os Slices 01, 02 e 03 de New Project estao implementados. O recorte executavel
agora executa Technical Discovery, Implementation Design e Implementation por
unidade. O Slice 04A permite execucao mutavel scoped com fake deterministico
sobre arquivos reais e termina em `ImplementationResult` PROPOSED. O Slice 04B
avalia validations configuradas, compatibilidade relevante, aceite, correction
e context gap scoped; o join current-only libera exatamente um
`quality-assurance` READY. O Slice 05A executa QA governada, agrega evidencias
por unidade, avalia `qa-ready` e libera `delivery-readiness` READY depois de
aprovar o QAAssessment. `ExecutionPlan`, `PlanStep`, `CanonicalContextState`,
`ContextProfileDefinition` e persistencia por Run sao estruturas transicionais
do bootstrap, nao uma arquitetura concorrente.

## Migração de retrieval para FetchCore (#329) — slice parcial

O provider builtin `solr-knowledge` agora seleciona `fetchcore-solr` para
serving, sem alterar o default local-first nem fazer FetchCore obrigatório no
import da aplicação. O registro de backends é seletivo por identificador.
Backends internos continuam disponíveis por seleção explícita para compatibilidade,
benchmarks congelados e ferramentas de indexação/diagnóstico ainda não migradas.
Ausência de FetchCore causa erro explícito, sem fallback para o Solr interno.
Esta etapa não remove código de indexação, não altera Resolver/Satisfaction e
não conclui a issue #329. Validação de execução e CI depende do PR.

## Boundary isolation — next FetchCore retirement slice

O facade de `agentsorch.knowledge` carrega os exports de ingestão antiga
somente quando solicitados. `KnowledgeSearchProvider` não carrega os kernels
de reranking interno durante a seleção de backend. O gate experimental continua
rejeitando scorers não promovidos antes da aquisição no produto; o kernel
permanece disponível para execução experimental controlada. A busca com `fetchcore-solr`
preserva o backend late-bound, sem import obrigatório do FetchCore nem fallback
para engines antigos. Código de indexação e backends duplicados continuam
fisicamente no repositório por compatibilidade e são inventariados em
`docs/architecture/fetchcore-internal-retirement-inventory.md`.
A execução dos testes e checks desta etapa deve ser verificada no PR.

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

- Slice 04A: Envelope v5 com source/workspace/base revision/read-write scope e
  identidade de recurso verificavel; ExecutionPolicy v3 com isolamento paralelo
  explicitamente autorizado; IUC@1 e implementation-result@1 preservados;
- handoff current approved e StageInstance current applicable antes da execucao;
  ContextNeed targeted usa a resolucao existente, sem mudar satisfaction (#98);
- fake mutavel POSIX com capabilities e write-scope enforcement, serializacao
  process-safe para recursos compartilhados, paralelismo com isolamento explicito,
  snapshots/change refs verificaveis e proveniencia sem code dump em Demand;
- resultado mutavel termina em Artifact proposed, inclusive na recuperacao apos
  execution.recorded; replay nao executa coder/provider, toca source ou regrava audit.
- Slice 04B: `ConfiguredValidationResult` preserva applicability, availability,
  binding/execution, outcomes e evidence/limitations sem usar texto do executor
  como prova; cada validation executada reutiliza `execution.recorded`, accepted
  result checksumado e evidence content-addressed; refs arbitrarias bloqueiam;
- `ResultCompatibility` compara Envelope/ContextView/IUC/scope/source/policy, sem
  tornar uma unit stale por `state_version` global, e participa como filho
  auditavel do gate composite `implementation-ready` junto de artifact validity,
  configured validations e traceability;
- `implementation-ready/<unit>` PASS governa approval e `completed`; FAIL solicita
  correction no mesmo StageInstance ate o limite configurado de 2, bloqueando
  imediatamente quando a segunda correction falha; required `UNAVAILABLE`
  bloqueia sem StageOutcome/Transition;
- um `context_gap` estruturado passa por preflight de tipo, scope, evidence e
  provenance, correlacionado por Execution explicita da mesma StageInstance,
  antes de qualquer Context Resolver/provider; evidence fabricada produz uma
  unica rejection e bloqueio terminal governado sem efeito externo. Slice 04B
  aceita cardinalidade maxima 1 em `gap_candidates`; somente o Need targeted
  governado e nao resolvido entra no Gap first-class, cujo gate preserva a scope
  de origem e tem no maximo 2 usos configurados;
  join considera occurrences current e replay/recovery nao repetem validators
  nem efeitos externos.

- Slice 05A: QAAssessment `qa-assessment@1` proposto, avaliado pelo composite
  `qa-ready` (schema, validations, traceability/coverage e blockers) e aprovado
  antes de `completed`; recommendation e claims do executor nao governam;
- QA consome inputs current aprovados e validations/limitations via
  ContextNeed/View/Envelope. Validations reutilizam o ledger da #45 e preservam
  PASS/FAIL/UNAVAILABLE/NOT_APPLICABLE; corrections usam a mesma StageInstance;
- Gap governado pode retornar de QA para uma ou varias units via
  `affected_scopes`, sem reiniciar units nao afetadas. Scopes vazios/desconhecidos
  nao roteiam e duplicados sao normalizados antes da persistencia;
- cada backward transition de QA permite 2 usos por LifecycleInstance. O join
  usa somente occurrences current e cria uma nova QA depois das correcoes;
- loops upstream preservam units com inputs comprovadamente equivalentes;
  mudancas compartilhadas e gaps relevantes exigem reavaliacao. Historico e
  membership original de unit sets permanecem intactos;
- replay e recovery preservam gaps, approvals, contadores e releases parciais
  sem repetir efeitos aceitos. Delivery termina em READY, sem execution.
  O Harness de QA possui 37 cenarios aprovados; a suite completa passou com
  1472 testes aprovados e os 2 skips Solr existentes. Branch coverage: 84.0916%,
  frente a 83.9228% na base `b97a521`. Matriz AC-01 a AC-20 e audit em
  `docs/exec-plans/issue-46-quality-assurance.md`.

- Foundation A1 process-backed: `ProcessBackedLifecycleExecutor` consome o
  `ExecutionContextEnvelope` diretamente, sem fabricar `PlanStep`, e delega a
  um adapter mecânico configurado; resultados JSON estritos são normalizados
  para `ExecutionResult` antes do caminho existente de proposals, validation,
  gates e transitions. Antes de iniciar o processo, o executor resolve as
  permissões efetivas do Envelope e exige que o adapter prove isolamento de
  configuração do projeto, grants e denials; escrita de workspace permanece
  negada. O Codex CLI instalado só isola config/rules de usuário, não a
  descoberta de configuração do projeto: sua compatibilidade de execução
  governada é portanto `false` e ele falha fechado antes de iniciar. O Product
  Gate não o contabiliza como Codex executável. A1 não altera o binding
  organizacional existente `governed-agent` (`agent`/`runtime-registry`) nem
  declara uma seleção de Codex; o executor genérico é somente a fundação
  process-backed injetável. A compatibilidade governada do Codex — isolamento
  de configuração do projeto, enforcement certificado de capabilities e uma
  seleção explícita de binding — permanece bloqueador separado da Foundation
  A2. Replay não reinicia o processo.

- Foundation B mutable external execution: o runtime materializa uma staging
  descartável projetada mecanicamente por `read_scope`, passa somente essa
  staging ao `LifecycleExecutor` process-backed, deriva o change set do estado
  observado e valida `write_scope`, base/currentness e proveniência antes da
  promoção. Manifests completos permanecem no snapshot operacional durável;
  `ExecutionResult` e Artifact carregam apenas refs, checksums e fatos bounded.
  Promoção usa IO descriptor-relative/no-follow, journal idempotente e uma
  preparação operacional versionada que permite recuperar o intervalo entre
  promoção e `execution.recorded` sem repetir executor ou apply. O resultado
  termina em `implementation-result@1` PROPOSED; fake determinístico permanece
  compatível. Nenhum adapter Codex foi certificado: A2 continua
  `BLOCKED_BY_EXECUTOR_CAPABILITY`.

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
- Slice 01 executavel por configuracao: admission de SourceArtifact antes de
  criar LifecycleInstance/StageInstance, com checksum, proveniencia e politica
  de media type verificaveis;
- RoleProfile v2, ExecutionPolicy e CapabilityBinding resolvidos por
  configuracao, com preferencia/fallback autorizado e bloqueio sem invocacao
  quando o binding obrigatorio nao esta disponivel;
- ContextNeed canonico com estados lossless, reutilizacao de evidencia,
  resolucao/projecao obrigatoria, PendingAction/HumanInput e retomada da mesma
  etapa sem incorporar conteudo humano ou de fonte ao estado;
- StageDefinition v5 preserva integralmente a semantica moderna de v4 e adiciona
  declaracoes opcionais e limitadas `fan_out_by=implementation_units`/`join=all`;
  o Slice 03 consome essas declaracoes no mesmo runtime configurado, sem DSL
  generica de DAG ou scheduler derivado de `depends_on`;
- o lifecycle configurado resolve ContextNeeds diretamente por um input neutro
  do Context Resolver, sem fabricar PlanStep, ExecutionPlan,
  CanonicalContextState ou ContextProfileDefinition; callers bootstrap usam um
  adapter de compatibilidade explicito e o request de providers preserva
  `Demand`; `step`/`state` permanecem opcionais apenas para providers bootstrap
  legados e sao sempre `None` no caminho lifecycle-native;
- o mesmo `ContextResolver` possui agora um path P5 explicitamente Need-driven
  para `ContextQueryPlan`s precomputados e `EvidenceCandidate`s governados
  reutilizaveis: reuse e avaliado antes de retrieval, mas planos raw permanecem
  apenas diagnosticos e somente um `PersistedContextQueryPlan` relido e validado
  contra fatos duraveis comprometidos pode influenciar satisfaction ou provider;
  candidate x Need separa relevancia/alinhamento lexical de grounding estrutural,
  authority/trust eligibility, compatibilidade e satisfaction; um sidecar neutro
  `ReusableEvidenceNeedAssociation` registra causalidade governada e referencias
  independentes de grounding para reuse, e essa causalidade e propagada de forma
  limitada por relationships sem contaminar outras Needs; reuse mantem a
  provenance original e consome somente o budget global, enquanto quotas por
  provider se aplicam apenas a retrieval;
- `ContextQueryPlan v3` preserva `context_need_semantic` apenas para anchors
  deterministicos diretamente derivados de `ContextNeed.semantics.subject`;
  esses anchors exigem evidência de match candidate × signal e podem contribuir
  somente para alignment. Eles nunca grounding, não promovem question/objective
  ou aliases do planner/repositório, e não alteram a rejeição de self-grounding
  por observação de repositório;
- o P6 conecta follow-up Need-specific ao mesmo path, somente para Needs ainda
  unmet: vocabulario repository-native e admitido apenas de observations
  estruturais tipadas em EvidenceCandidates reais e causalmente associados,
  quando um identifier source-proven tambem ocorre no conteudo bounded e
  preserva canonical source ref/provenance/pass; metadata nao contratada,
  documentation prose, paths e relationships nao viram identifiers; requested
  identifiers nao sao reescritos e aliases de planner/model permanecem
  semanticos e ungrounded; deterministic, LLM-assisted e hybrid usam a mesma
  boundary `QueryPlanningStrategy`, enquanto inferencia opcional passa pelo
  `GovernedExecutionRuntime` existente com binding/executor/model explicitos,
  validacao P4 e fallback deterministico auditado somente para causas
  explicitamente listadas em `inference_fallback_on`; timeout/cancel preservam
  o status terminal, invariantes de security/configuration falham fechados e o
  `fallback_cause` normalizado fica no plano duravel e precisa pertencer a essa
  allowlist tanto no contrato Python quanto no JSON Schema; exhaustion do budget
  global de tentativas usa `inference_attempt_budget_exhausted`, nunca
  `inference_unavailable`, nao inicia N+1 model call e segue a mesma policy
  reason-specific; mappings legados boolean-only continuam legiveis sem
  inventar policy; a policy de aceitacao v2
  aplica `max_new_signals` ao agregado de termos observados e aliases antes da
  aceitacao; todo plano inicial,
  inference-assisted, hybrid ou fallback precisa estar persistido e relido antes
  de um provider; passes, sinais, tentativas, provider calls, candidates,
  evidencia e relationships compartilham budgets cumulativos da requisicao;
  replay usa somente fatos P4/P6; `max_targeted_passes` agora conta rounds
  request-wide que visitam cada Need unresolved uma vez, com observations por
  round e planning/inference globais cumulativos; o targeted repetitivo antigo
  fica isolado na compatibilidade quando P6 nao esta habilitado;
- `EvidenceCandidate` separa `EvidenceObservation`, `EvidenceRelationship`,
  `QueryMatchEvidence` e diagnostics backend-native. Projection v3 e
  LocalSemantic transportam fatos estruturais para esses contratos neutros;
  query match explica retrieval sem conceder authority/satisfaction. QueryPlan
  v2 persiste grupos `all`/`any`, tratando observations independentes como
  branches alternativas sem diluir alignment; planos v1 continuam legiveis sem
  upcast semantico;
- relationship navigation repository-local agora usa o contrato neutro e
  aditivo `RepositorySourceReference`: o Resolver canonicaliza apenas alvos
  relativos explicitos contra o `source_ref` de origem, rejeita escape/target
  invalido, preserva repository/revision e roteia somente para providers com
  capability `repository_source`. LocalSemantic e Solr resolvem caminho exato
  sob o mesmo boundary; o candidato retornado continua sujeito a relevance,
  authority, trust, capability e satisfaction normais. O scheduler coleta e
  deduplica targets canonicos antes das chamadas, preserva todas as origins e
  associacoes causais, soft-shares a capacidade residual entre targets ainda
  aguardando e reavalia coverage apos cada oportunidade estrutural precoce;
  chunk fan-out de um target nao pode mais esgotar sozinho a oportunidade de
  todos os targets posteriores;
- o path native multi-Need separa `_ResolutionBudget` (ledger hard, cumulativo
  por request/provider e sem reset entre Need/pass) do allocator need-aware
  (oportunidades soft deterministicas). Todos os required Needs elegiveis recebem
  initial opportunity em ordem explicita de prioridade/id antes de follow-up;
  shares derivam de target/minimum, Needs ainda aguardando e capacidade restante
  por provider/request. Com typed follow-up habilitado, uma janela progressiva
  generica limita o initial a `ceil(hard/(rounds+1))`; capacidade nao usada e
  liberada. Relationship navigation e rounds targeted nao finais incluem as
  fases targeted futuras ainda elegiveis como workload virtual na derivacao da
  oportunidade soft por request/provider; somente admissao real consome o hard
  ledger, e retorno parcial/zero, satisfaction precoce ou fase pulada libera o
  saldo imediatamente para rounds posteriores ou reclaim. Fairness entre Needs
  e entre targets canonicos continua aplicada dentro da oportunidade de fase.
  Follow-up desabilitado preserva a janela initial legada. Exhaustion
  distingue request, provider, opportunity e targeted-pass. Depois de um plano
  P6 duravel atualizar
  `plan_by_need`, os candidates causais existentes sao reavaliados pela mesma
  machinery nativa antes de qualquer targeted provider; satisfaction nessa etapa
  produz zero nova chamada sem alterar grounding, authority, Query Planner, Need
  derivation ou Projection;
- o P7 evolui o `ConfiguredLifecycleRuntime` existente para que o caminho
  nativo de `ContextNeed` v3 planeje o conjunto bounded de Needs uma unica vez,
  persista e releia cada plano P4 antes do Resolver, passe SourceArtifact e
  HumanInput governados como evidencia reutilizavel e preserve um budget P5/P6
  global por unidade de trabalho. Compatibilidade coarse por `knowledge_type`
  apenas admite SourceArtifact como candidato reutilizavel; ela nao cria
  associacao causal nem grounding para um Need. O sidecar Need-specific existe
  somente para `HumanInput.context_need_id` ou refs explicitas
  `context_need_ref(s)` carregadas pela proveniencia governada do SourceArtifact.
  Sem esse vinculo, o Resolver aplica normalmente sua matriz candidate x Need,
  incluindo referencia direta ou outro grounding independente. O resultado e a
  evidencia selecionada sao comprometidos
  em storage de audit da Demand, com Receipt escrito por ultimo, checksum,
  correlacao lifecycle/stage/scope e verificacao de planos, antes de qualquer
  projecao. A projecao continua apenas bounded selection: o lifecycle remapeia
  os ids retidos aos `EvidenceCandidate`s originais e usa a mesma matriz
  candidate x Need do Resolver para reavaliar satisfaction. Perda required
  limpa refs satisfatorias, bloqueia antes de ContextView/Envelope/executor;
  perda optional permanece limitacao explicita e pode prosseguir. O reader do
  audit e effect-free, falha de write/read fecha o Stage, e o caminho v2
  permanece isolado sem upcast semantico. O construtor normal seleciona o
  caminho automaticamente pelo `schema_version` persistido: Needs v3 entram no
  boundary nativo, Needs v2 e configuracoes frescas que possuem somente
  `context_need_kinds` permanecem na compatibilidade v2, e estado misto v2/v3
  falha fechado. Defaults de policy do Context Resolver nao sao persistidos nem
  usados para fabricar semantica lifecycle-owned; um Need v3 explicito e
  consumido com sua satisfacao tipada inalterada. A identidade provider-neutral
  de composicao de `EvidenceCandidate` inclui o `knowledge_type`: projecoes
  tipadas distintas da mesma fonte/checksum sobrevivem separadamente para a
  matriz candidate x Need, enquanto candidatos realmente equivalentes da mesma
  fonte/slice e tipo continuam deduplicados. Associacoes Need-specific
  permanecem ligadas ao candidato tipado exato tambem apos a projecao.
  `RequirementSatisfaction` agora registra refs tipadas dos candidatos concretos
  usados por corroboracao forte de capability ou relationship canônica; a
  selecao fecha essas dependencias sob os limites existentes, e o lifecycle as
  valida no audit verificado antes de derivar edges neutras para o Projector.
  A compactacao preserva closure transitiva/ciclica sem fundir evidencias, e
  budget insuficiente continua produzindo perda de coverage seguida de
  reavaliacao independente candidate x Need;
- retrieval/admissao e selecao global de evidencia permanecem distintas de
  satisfaction candidate x Need: somente linhas satisfatorias contam para
  coverage. Evidencia recuperada ou globalmente selecionada pode continuar sem
  satisfazer qualquer Need; uma required Need unresolved bloqueia antes de
  projection, ContextView, Envelope e executor, independentemente de metricas
  offline de ground truth;
- novas projecoes do lifecycle persistem LifecycleContextView v2 com refs de
  Demand/lifecycle/stage/scope/ContextNeed, evidencia selecionada/reutilizada,
  decisoes e budget de projecao e checksum deterministico; eventos historicos
  schema-less continuam legiveis sem rehash e o CDS mantem seu indice compacto;
- Envelope v4 imutavel e independente do executor para RoleProfile exato,
  ContextView projetada, referencias separadas de contratos/instancias de input
  e multiplos contratos de saida; v3 permanece como predecessor legivel;
  ArtifactContract v2, GateEvaluation composto e CanonicalDemandState v4
  preservam rastreabilidade, correcoes e replay sem efeitos;
- o primeiro estagio configurado de `new-project-v1` produz somente os dois
  artefatos configurados, valida propostas, executa gates-filhos e composite,
  aprova apenas sob PASS governado e libera `functional-design` pelo
  TransitionResolver;
- Slice 02 generaliza o mesmo `ConfiguredLifecycleRuntime` para uma boundary
  executavel explicita, produz FunctionalSpecification + BddSpecification com
  validacao independente e rastreabilidade multi-hop, aplica correction seletiva
  bounded sem recriar sibling valido e libera `technical-discovery` somente como
  READY;
- Slice 03 executa Technical Discovery real, avalia candidates antes de
  canonicalizar `ImplementationUnit`, separa materializacao identificada da
  ativacao atomica do current unit-set no CDS v6, persiste o registry imutavel de
  todos os unit-sets ativados, expande `implementation-design` por
  `(stage_ref, scope_ref)`, resolve ContextNeeds com `scope_query_inputs`, aprova
  um ImplementationUnitContext por gate scoped, aplica runnable/join sobre
  lineage heads do current causal set e libera `implementation/<unit>` apenas
  como READY, sem executar Developer;
- a cadeia governada de routing do Slice 03 e retomavel entre persistencias:
  `StageOutcome -> transition use -> TransitionApplied -> target release` possui
  reconciliation idempotente antes do scheduling; releases fan-out e unscoped
  interrompidas sao completadas sem reexecutar o Stage produtor, sem duplicar
  transition-use e sem usar StageInstance historica para satisfazer join;
- `Gap v1`, outcome-specific gates, TransitionDefinition v2/LifecycleDefinition
  v3, StageInstance v2 e CanonicalDemandState v5 tornam o loop
  `functional-design -> architecture_gap -> solution-definition` first-class,
  bounded e replayable sem rollback; Artifacts revisados e StageInstances
  revisitadas usam lineage/supersession explicita;
- Decisions organizacionais permanecem distintas de HumanInput/Gap e entram no
  CDS v5 por refs/eventos governados; Gap open/resolved e Decision/PendingAction
  preservam canonicalizacao/checksum/replay deterministico;
- admissao de `PendingAction` no CDS v5 e fail-closed tambem no boundary de tipos
  Python/JSON: ids, refs e statements exigem strings canonicas, evidence refs
  exigem array de strings, e rejeicoes nao persistem evento nem alteram o
  `semantic_checksum`; CDS v4 preserva compatibilidade de leitura/replay;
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
- boundary explicito `ProjectionV3Compiler -> ProjectedKnowledgeRecord` para a
  Projection v3 backend-neutral, deterministico e separado da hidratacao
  canonica; aliases Solr preservam identidade, assinaturas e `to_solr()` enquanto
  codigo novo usa os nomes neutros e `to_mapping()`; o compiler
  depende somente de `KnowledgeDocument` e configuracao de projecao, preserva
  `canonical_payload` e nao executa parsing lexical de source;
- a Phase 2 da issue #77 projeta channels genericos e deterministas para exact
  identifiers, symbols/kinds, path segments, technical role, routes, imports,
  manifest dependencies, typed documentation e structural descriptors;
- a Phase 3 da issue #77 normaliza calls, references, imports e dependencies
  canonicos em `relation_types`, `relation_targets` e tokens pareados
  `relation_type:target`; esses fields sao uma projecao reconstruivel;
- a Phase 4 da issue #77 amplia a semantica compartilhada de busca para que os sinais
  `exact`, `semantic`, `reference` e `hint` consultem channels v3 compativeis;
  raw signals usam somente fields flat semanticamente compativeis, sem tentar
  casar tokens prefixados que o contrato nao consegue construir;
- a Phase 5 aplica pesos genericos e configuraveis aos channels compatíveis,
  permitindo que identidade exata, symbols e relações/estrutura provada
  superem similaridade lexical rasa em fixtures neutras; diagnostics bounded
  rastreiam query signal, channel, valor projetado, peso, rank pre-cutoff,
  returned/truncation e relation edges pareados sem Solr explain bruto;
  relevancia permanece provider-local e nao altera satisfaction, authority,
  candidate budget ou policy do Context Resolver;
- retrieval capabilities possuem agora uma boundary de configuracao
  backend-neutral no nivel do provider: `dense`, `hybrid`, `reranking` e
  `ltr` permanecem opt-in/desabilitados por default; backends declaram suporte
  independentemente da intencao, requests nao suportados falham como
  `unsupported_capability` antes da busca e configuracoes anteriores sem
  `settings.retrieval` preservam o comportamento historico. LocalSemantic,
  Solr e OpenSearch declaram somente lexical nesta fundacao; Qdrant declara
  dense-only e consome provider/model da configuracao neutra quando ela existe;
  provider Ollama, serializer Projection v3, versao/fingerprint e validacao de
  dimensoes vivem em uma boundary de embedding neutra, sem transportar
  collection/payload/query semantics do Qdrant para o core; vector score nao e
  promovido a grounding/authority;
- Solr e OpenSearch usam o mesmo compiler/reader, boosts, query channels,
  matching/alignment, classificacao, observacoes, relacionamentos,
  normalizacao monotonic e diagnostics bounded da Projection v3; continuam
  distintos provider identity, backend ID, query-match provenance, transporte,
  configuracao de backend, persistencia e dialeto fisico (Solr query string e
  OpenSearch Query DSL), sem dependencia OpenSearch do modulo backend Solr;
- a Phase 6 separa o major `projection_version` de um fingerprint deterministico
  do contrato Projection v3 completo, fazendo snapshots v3 intermediarios/incompletos
  exigirem full rebuild; o replacement completo e validado via realtime-get no
  update log antes de um unico commit de ativacao, enquanto o snapshot ready
  anterior permanece consultavel e falhas de staging executam rollback sem
  expor corpus misto;
- indexing contract v22; a mudanca v21 -> v22 promove os identificadores exatos
  por chunk, observados por analise lexical do source completo, para
  `KnowledgeEvidence.lexical`, eliminando o sidecar transitorio usado pela
  Projection v3 sem contaminar `KnowledgeDocument.metadata`; payloads anteriores
  sem essa familia permanecem legiveis como evidencia vazia e o fingerprint
  incompatível seleciona o rebuild existente;
- o contrato inclui declaracoes JS/TS top-level simples para
  `const`/`let`/`var`, coalescencia de bindings no mesmo statement e exports
  ESM diretamente observaveis; CommonJS permanece adiado ate existir prova
  deterministica de statement top-level; identificadores exatos de Python,
  JS/TS e Java agora excluem comentarios e texto quoted, preservando expressoes
  `${...}` de templates e derivando o estado lexical do source completo antes
  de projetar cada chunk; esse comportamento canonico permanece preservado na
  Projection v3;
- hardening adicional de spans JS/TS mantém o invariant de chunking sem overlap:
  tipos multiline precisam provar seu terminador e callables multiline nao podem
  consumir uma declaracao top-level seguinte; regressions reproduzem os casos
  reais observados em React/TSX e TypeScript com callback tipado;
- a policy local de AgentsOrchNext exclui `docs/validation/**` do corpus para que
  evidencias geradas pelo harness nao sejam autoindexadas; Markdown continua
  elegivel por padrao, inclusive ADRs, exec plans e documentacao de engenharia.

O adapter do GitHub Copilot usa a mesma `ContextView` do Codex. A diferenca fica
confinada ao contrato de executor: prompt via stdin, execucao programatica sem
perguntas interativas e permissoes de ferramenta limitadas pelo sandbox
`read-only` ou `workspace-write`.

## Intencionalmente fora do bootstrap

- catalogo de agentes builtin;
- flows multi-step como pre-requisito de planejamento;
- UX Agent e planners multiagente;
- dense/hybrid como comportamento default/recomendado do bootstrap; o Solr possui
  agora caminhos dense-only e hybrid opt-in atras do contrato neutro de retrieval,
  mas permanece experimental e sem promocao enquanto o Benchmark 006 comparativo
  nao for medido; OpenSearch continua lexical nesta frente ate a issue dedicada;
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

O fechamento local de P6 passou com 23 testes focados, 262 regressões P1-P6/
Resolver/providers/LocalSemantic/Solr/arquitetura/pacotes e `1003 passed,
2 skipped` na suíte do repositório, excluindo explicitamente apenas
`tests/test_benchmark_006.py`. Nenhum runner, preparação ou medição do Benchmark
006 foi executado. Branch coverage ficou em `85.05%`; Ruff, mypy, build,
repository guidance e diff-check passaram. O Architecture Guardian P6 REVIEW
foi `PASS` sem finding residual.

O fechamento dos findings independentes de P6 passou com 40 testes focados,
311 regressões P1-P6/Resolver/providers/LocalSemantic/Solr/inferencia/
durabilidade/arquitetura/pacotes (`2 skipped`) e `1021 passed, 2 skipped` na
suíte integral, excluindo exatamente `tests/test_benchmark_006.py`. Branch
coverage ficou em `85.07%`; Ruff, mypy, build, repository guidance e diff-check
passaram. Nenhum runner, preparação ou medição do Benchmark 006 foi executado.
O Architecture Guardian P6 findings-closure REVIEW foi `PASS`, sem finding
residual e sem avanço para P7.

O P8 da issue #3 reconciliou os contratos/documentos e encerrou a validação de
P1-P7 sem nova feature runtime. O fluxo implementado usa `ContextNeed` v3
persistido automaticamente no caminho nativo, mantém v2/configuração legada no
caminho de compatibilidade sem upcast, falha fechado para estado v2/v3 misto,
persiste e relê planos antes de providers e o relatório antes da projeção,
reavalia satisfaction após a projeção e só então permite ContextView/Envelope.
Slice 03/#43 continua responsável por derivação lifecycle mais rica de Needs;
Projection v3/#77 continua infraestrutura de provider.

A matriz final registrou `38/38` itens de Definition of Done e todos os 38 ACs
como PASS. O conjunto focado P1-P7 + Slice01/Slice02 passou com `375 passed`; a
suíte integral, excluindo explicitamente apenas `tests/test_benchmark_006.py`,
passou com `1052 passed, 2 skipped`; branch coverage ficou em `84.91%`. Ruff,
mypy (`79` source files), build, repository guidance e `git diff --check`
passaram. O AUDIT final do Architecture Guardian foi `PASS`, com zero BLOCKER e
zero MAJOR pendentes. O scan final não encontrou vocabulário/regra de Benchmark
006 em produção/config/defaults ou nos fixtures genéricos de #3, nem alteração
de budgets, pesos Solr, LocalSemantic ou Projection v3. Benchmark 006 não foi
executado em P8; o próximo passo autorizado é apenas a rerun controlada com os
controles congelados.

## Proxima validacao

Para a issue #3, a próxima ação separada é a rerun controlada do Benchmark 006,
mantendo corpus/revisão, ground truth, candidate K, budgets e Projection v3
congelados. Resultado vermelho deve primeiro ser classificado como gap de
retrieval/projeção, derivação lifecycle de Need (#43), benchmark/ground truth ou
defeito genuíno de Context Resolution; ele não reabre arquitetura
automaticamente.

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

O Slice 01 executa Solution Definition por configuracao. O Slice 02 estende o
mesmo runtime configurado para Functional Design, incluindo correction seletiva,
Gap governado, Decision, revisao/supersession de Artifact, lifecycle revisit
bounded e replay completo. O Slice 03 executa Technical Discovery, canonicaliza
ImplementationUnits somente depois do gate composto PASS, expande e governa
Implementation Design por unidade e para em `implementation/<unit>` READY.
Replay nao repete provider, executor, eventos, artifacts nem transitions.

A validacao final do Slice 02 passou com `557 passed, 1 skipped`, branch coverage
`85.22%`, Ruff, mypy, build, repository guidance e core canonical contracts em
PASS antes da publicacao do hardening final.

O hardening pre-Slice 03 passou localmente com `703 passed, 1 skipped`, branch
coverage `84.74%`. O baseline do Slice 03 anterior a remediation final de
durabilidade passou localmente com `751 passed, 1 skipped`, branch coverage
`84.85%`, Golden Harness completo, Ruff, mypy, build, `git diff --check` e
repository guidance em PASS. O head atual acrescenta as regressions de recovery
`TR-*`/`RC-*` e imutabilidade `SI-*`; o router de CI esta intencionalmente
desligado, portanto este arquivo nao declara uma execucao de CI do head atual.

Repository Knowledge 10.1/10.2 e a Projection v3, originalmente entregue pela
issue #77 para Solr, estao
**PASS / CLOSED**. O corpus configurado concluiu com 35
repositorios no catalogo, 34 materializados, 33 `CURRENT_RUN_VALIDATED`, um
`EXPECTED_SAFETY_REJECTION` fail-closed (Sheffield) e um `EMPTY_NO_CORPUS`.
Foram validados 45.954 documentos atuais, sem rebuild inesperado, snapshot atual
invalido, documento stale contado como atual ou violacao objetiva;
`final_gate_ready=true`. O Tier A provou rebuild → sync na mesma revisao como
no-op nos cinco repositorios, sem add/update/delete e sem mudanca nos digests
canonico ou de projecao. O Architecture Guardian REVIEW final passou sem finding
residual de P7. O hardening do reader polimorfico de snapshot falhou fechado e
nao publicou snapshot invalido; a correcao do classificador literal-v2 pertence
somente ao harness de validacao e nao alterou semantica de producao. P8 e
Benchmark 006 foram medidos sem mudanca de producao ou controles: Projection v3
manteve Recall@80 em 1/3, implementation retrieval `FAIL`, tests retrieval
`PASS`, false coverage 1 e executor nao chamado. O alvo P8 permanece **NAO
ATINGIDO** e nao houve tuning. O Architecture Guardian AUDIT final classificou
o residual fora da Projection v3: a projecao preserva os identificadores,
symbols, relacoes e documentacao canonicos, mas o query plan congelado nao
carrega os sinais repository-native necessarios para distinguir a reutilizacao
arquitetural correta, e a satisfacao atual aceita cobertura sem o exact
structural anchor. Essa dependencia pertence ao ContextNeed-driven Context
Resolution/lifecycle semantics da issue #3; Benchmark 006 deve ser reexecutado
E2E depois desse trabalho. A entrega da issue #77 esta completa, sem finding
residual no seu escopo, embora o resultado P8 continue vermelho.

A issue #104 moveu apenas ownership/naming da Projection v3 para contratos
backend-neutral, mantendo aliases Solr e o fingerprint congelado. Reruns novos
do Benchmark 006 Native confirmaram o resultado `1/3 -> 3/3`, false coverage 0,
veredito valido/PASS e zero executor calls em Solr
(`benchmark006-native-b5132884e5d5`) e OpenSearch
(`benchmark006-native-ad746e26d269-opensearch`), com o mesmo corpus, provider ID,
budgets e limite de targeted pass. Os artefatos historicos nao foram reescritos.

A issue #106 adiciona ao braço Qdrant vector-only do Benchmark 006 uma ablation
controlada de representação documental (`raw`, `path-content`, `structural` e
`projection-v3`). Projection v3, query serialization, Resolver, ContextNeeds,
P6, thresholds, K, provider policy, corpus e GT permanecem congelados; somente
o texto documental enviado ao EmbeddingGemma varia. Os quatro braços foram
executados e classificados como medição controlada válida, todos com false
coverage 0. Os ranks iniciais de GT (service/controller/test) foram
`15/1/2` em raw, `2/23/1` em path-content, `1/33/1` em structural e
`7/5/2` em projection-v3. Raw alcançou 3/3 até top-20; path-content e
structural precisaram top-40; projection-v3 foi o único braço com os três GT
dentro de top-10 e obteve o melhor mean GT rank (4.67). Structural teve MRR
maior por colocar dois GT em rank 1, mas deixou o controller em rank 33 e o
runtime recuperou apenas 2/3 initial/final, mostrando que MRR isolado não mede
bem a uniformidade necessária para montagem de contexto. Em todos os modos,
implementation/tests ContextNeeds permaneceram unresolved/gap, dominados por
insufficient grounding; retrieval vetorial e satisfaction governada continuam
sendo preocupações distintas. O registro verificável dos quatro runs e hashes
dos artefatos está em
`docs/validation/benchmark-006-qdrant-vector-ablation/`.

O estado mantém dois identificadores: `checksum` integral para persistência e
auditoria, e `semantic_checksum` para identidade do trabalho governado. Runs,
timestamps e demais metadados operacionais permanecem auditáveis sem alterar a
identidade semântica do mesmo trabalho.

`state_version` agora é a versão semântica governada; `event_sequence` ordena
todo o stream persistido. Eventos `run.started`/`run.resumed` avançam somente a
sequência de auditoria, não a versão semântica.
