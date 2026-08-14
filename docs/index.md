# Documentacao do AgentsOrch

Este diretorio consolida as decisoes tomadas durante a redefinicao do
AgentsOrch. A documentacao separa intencionalmente a visao de produto, a
arquitetura alvo e o que ja esta implementado no repositorio.

## Leitura recomendada

1. [Definicao do produto](product-definition.md): problema, proposta, escopo e
   principios.
2. [Resumo das decisoes](decision-summary.md): cada pergunta da descoberta e a
   decisao correspondente.
3. [Arquitetura](architecture.md): componentes, responsabilidades e ciclo de
   execucao.
4. [Configuracao e flows](configuration-and-flows.md): onde o usuario configura
   agentes, flows, coders, scripts e politicas.
5. [Context packs](context-packs.md): contexto por perfil, coletores e controle
   de custo.
6. [Runtime e coder adapters](runtime-and-coder-adapters.md): contrato de
   execucao para Codex CLI e outros coders.
7. [Executores builtin](builtin-executors.md): Git, CI/PR, build e test sob
   confirmacao, policy de rede e receipts.
8. [Registry e Hub](registry-and-hub.md): agentes repo-owned/adopted e evolucao
   para um Hub federado.
9. [Estrategia de reaproveitamento](reuse-strategy.md): o que trazer do
   prototipo anterior e o que deixar para tras.
10. [Estado atual](current-status.md): capacidades reais, lacunas e criterio de
   pronto.
11. [Roadmap](roadmap.md): sequencia de entrega.
12. [Estado e contexto governados](adr/0008-governed-state-and-context.md):
    estado canonico, projecoes, eventos, replay e memory.
13. [Benchmark AgentsOrch vs Codex CLI direto](benchmarks/agentsorch-vs-direct-codex-2026-08-09.md):
    comparacao controlada de aceite, seguranca, qualidade, custo e governanca.
14. [Benchmark do AgentsOrch legado implementando a ADR 0008](benchmarks/omestree-implements-adr8-2026-08-09.md):
    tentativa isolada, gates finais e lacunas operacionais do runtime anterior.
15. [Context Resolution V2](context-resolution.md): providers multi-source,
    referencias deterministicas, ranking por autoridade e evidence graph.
16. [Criando um Context Provider](context-provider-development.md): contrato,
    seguranca, falhas e testes de adapters externos.
17. [Knowledge Search backends](knowledge-search.md): contrato substituivel de
    retrieval, normalizacao e configuracao declarativa de backend.
18. [Context Resolution V2 — Benchmark 003](benchmarks/context-resolution-v2-benchmark-003-2026-08-11.md):
    gates reais de referencia explicita e discovery no NeuroTrack_MS.
19. [Regressao offline — Benchmark 002](benchmarks/context-resolution-regression-002.md):
    corpus sintetico para discovery local, authority e ground truth.
20. [Regressao offline — Benchmark 003](benchmarks/context-resolution-regression-003.md):
    grafo congelado de issues para referencia direta e discovery sem rede.
21. [Regressao offline — Benchmark 004](benchmarks/local-semantic-regression-004.md):
    Top-K global, consolidacao e metricas do provider local.
22. [Repository indexing](repository-indexing.md): contrato canonico de
    `KnowledgeDocument`, identidade, scanning seguro e lifecycle incremental.
23. [Solr Knowledge Search](solr-knowledge-search.md): projecao persistente,
    snapshot por revision, BM25 estruturado e ambiente Docker local.

## Decisoes arquiteturais

- [ADR 0001: tese do produto](adr/0001-product-thesis.md)
- [ADR 0002: definicoes de agentes e flows](adr/0002-agent-definitions-and-flows.md)
- [ADR 0003: context packs por perfil](adr/0003-profile-context-packs.md)
- [ADR 0004: adapters por coder](adr/0004-coder-adapters.md)
- [ADR 0005: UX Agent, configuracao e planner](adr/0005-ux-agent-configuration-and-planner.md)
- [ADR 0006: Hub depois do nucleo local](adr/0006-local-first-hub-compatible.md)
- [ADR 0007: Solr como Knowledge Provider](adr/0007-solr-knowledge-provider.md)
- [ADR 0008: estado e contexto governados](adr/0008-governed-state-and-context.md)

## Regra de interpretacao

Os documentos de arquitetura descrevem o destino. O arquivo
`current-status.md` e a referencia para saber o que funciona hoje. Uma
capacidade so deve ser anunciada como pronta quando estiver implementada,
testada e exercitada por um teste real via CLI.
