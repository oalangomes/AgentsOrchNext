# Estado atual

Data de referencia: 9 de agosto de 2026.

## Resumo

As decisoes dos ADRs 0001 a 0007 estao implementadas para o produto local-first:

```text
ask -> UX -> flow/planning panel -> typed context packs
    -> coder adapter -> retry/gates/handoff -> audit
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

## Validacao automatizada

```text
pytest: 37 passed
coverage: 73% (branch coverage, gate minimo 70%)
mypy strict: success
ruff: success
skill validation: success
```

O E2E final executou o painel de dois advisors: ambos produziram flows validos,
o consenso preservou o baseline minimo e registrou toda a evidencia. Depois, o
Codex CLI alterou somente `tests/test_calculator.py`, cobriu nove casos, passou o
gate com `9 passed` e persistiu request, plan, packs, events e result. O pack de
implementacao teve 592 tokens estimados. O coder reportou 64.053 tokens de
entrada, 55.296 cacheados, 8.757 nao cacheados e 828 de saida.

## Limites intencionais

- o Hub distribuido, marketplace, publicacao e lifecycle remoto nao fazem parte
  dos ADRs implementados do nucleo local;
- MCP, GitHub, Confluence e CDP requerem providers proprios; Solr e o provider
  externo de referencia;
- Claude e Gemini possuem adapters testados por contrato, mas suas CLIs nao
  estao instaladas neste ambiente para um E2E real;
- agentes builtin functional e QA usam handlers deterministas simples quando
  nenhum coder e associado ao passo;
- allowed write paths sao verificados depois da execucao; a barreira preventiva
  continua sendo o sandbox oferecido por cada coder;
- custo monetario depende do modelo/provider e nao e calculado localmente.

## Definicao de pronto

Cada decisao normativa dos ADRs possui contrato, implementacao, comando ou API
publica e cobertura automatizada. Capacidades explicitamente adiadas pelos ADRs
nao sao apresentadas como prontas.
