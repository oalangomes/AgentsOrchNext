# Estado atual

Data de referencia: 10 de agosto de 2026.

## Resumo

As decisoes dos ADRs 0001 a 0008 estao implementadas para o produto local-first:

```text
ask -> Demand -> ExecutionPlan -> CanonicalContextState
    -> profile projection -> coder adapter -> Result
    -> events/reducer -> state + receipt
```

O Hub distribuido, marketplace e catalogo remoto permanecem fora do escopo por
decisao do ADR 0006. Compatibilidade local para federacao existe por contratos,
repositories, `repo://`, checksums e import/export de catalogos read-only.

## Implementado

- configuracao builtin/global/repo/run validada por schemas versionados;
- UX por regras, LLM ou hibrido, com explicacao e overrides auditaveis;
- planner deterministico e decomposicao opcional por painel multiagente;
- skill e agente de configuracao que geram propostas sem alterar o source of truth;
- agentes builtin, repo-owned, adopted e external com trust e drift detection;
- flows declarativos, dependencies, handoffs, retry e gates simples/compostos;
- context packs por perfil, collectors locais/scripts e sumarizacao extrativa;
- cache persistente invalidado pelo conteudo do working tree e handoffs;
- Solr lexical/vetorial, filtros por tags/ACL/repo/revision/trust/type e multi-hop limitado;
- bootstrap de collections e ingestao com chunking, embeddings e remocao de stale data;
- adapters Codex, Claude, Gemini e generic CLI com doctor, timeout e cancelamento;
- modelo, reasoning quando suportado, contexto, sandbox e timeout por adapter;
- auditoria YAML/JSONL, redacao de secrets, telemetria, retencao e cancelamento;
- CLI para planejar/executar, contexto, configuracao, schemas, knowledge e catalogos.
- estado canonico versionado, snapshots, eventos tipados, reducer e replay;
- invocations e receipts por tentativa, com checksums e opcoes sanitizadas;
- replan imutavel, resume, drift, forks, comparacao e merge nao destrutivo de runs;
- resultados estruturados com decisions, evidence e `replan_requested`;
- projecao do estado e budget por categoria em cada context profile;
- paralelismo para passos independentes read-only e merge deterministico;
- memory local opcional com candidatos e aprovacao explicita;
- contratos provider-independent para semantic e graph retrieval, com adapter
  `local-graph` configuravel para grafos pequenos.
- matriz de aceite estruturada no Functional, outputs/handoffs obrigatorios e
  veredito de QA bloqueante com arquivos alterados e gate results independentes.
- executores builtin para sync, conflitos, CI, mensagem/finalizacao de PR,
  discussoes, merge, build e test, com dry-run, confirmacao, policy de rede e
  receipts locais.

## Validacao automatizada

```text
pytest: 64 passed
coverage: 76% (branch coverage, gate minimo 70%)
mypy strict: success em 31 arquivos
ruff: success
skill validation: success
```

O E2E do estado governado executou Codex CLI em um repositorio temporario. Ele
alterou somente `tests/test_calculator.py`, passou o gate com `11 passed`, gerou
decisao/evidencias estruturadas e entregou handoff para QA. A run persistiu
Demand, plano, 13 snapshots, events, views, invocations, resultados e receipts;
`runs replay` reproduziu exatamente o checksum final. O coder reportou 64.040
tokens de entrada, 44.032 cacheados, 20.008 nao cacheados e 1.192 de saida.

## Limites intencionais

- o Hub distribuido, marketplace, publicacao e lifecycle remoto nao fazem parte
  dos ADRs implementados do nucleo local;
- MCP, GitHub, Confluence e CDP requerem providers proprios; Solr e o provider
  externo de referencia;
- Claude e Gemini possuem adapters testados por contrato, mas suas CLIs nao
  estao instaladas neste ambiente para um E2E real;
- agentes builtin functional e QA possuem fallback deterministico quando nenhum
  coder e associado; o QA fallback exige gate executado e aprovado pelo runtime;
- allowed write paths sao verificados depois da execucao; a barreira preventiva
  continua sendo o sandbox oferecido por cada coder;
- custo monetario depende do modelo/provider e nao e calculado localmente.
- passos com escrita no mesmo working tree sao serializados; isolamento por Git
  worktree permanece uma evolucao para escrita paralela.
- runs legadas podem ser migradas explicitamente; o log anterior e preservado
  como `events.legacy.jsonl`.

## Definicao de pronto

Cada decisao normativa dos ADRs possui contrato, implementacao, comando ou API
publica e cobertura automatizada. Capacidades explicitamente adiadas pelos ADRs
nao sao apresentadas como prontas.
