# Benchmark 006 — Context Gate LocalSemantic vs Solr

Data: 2026-08-14

Baseline NeuroTrack: `74ce3244956a65baed61f1dae6f498cb2be4f3b7`

Candidate budget: `K=80`

Diagnostic window Solr: `200` (observabilidade apenas)

Requirement allocation: `disabled_v1`

## Decisão

`CONTEXT_GATE = PASS` para o braço Solr.

O Solr recuperou e satisfez a implementação e o teste permitidos, manteve
false coverage, conflitos, contaminação e perda de coverage em zero, preservou
as evidências obrigatórias no ContextView e não chamou executor. A Issue #11
pode ser concluída e o projeto pode avançar para o Executor Gate da #12.

## Comparação

| Métrica | LocalSemantic K80 | Solr K80 |
|---|---:|---:|
| Candidate count | 218 | 252 |
| Ground truth retornado | 1/3 | 3/3 |
| Recall@80 | 0,333 | 1,000 |
| Relevant@5 agregado | 0 | 0 |
| Relevant@10 agregado | 0 | 0 |
| Relevant@20 agregado | 1 | 1 |
| Implementation satisfied | não | sim — `medicationUsageHistoryService.js` |
| Tests satisfied | sim | sim — `medicationUsageHistoryService.test.js` |
| False coverage | 0 | 0 |
| Conflitos | 0 | 0 |
| Contaminação | 0 | 0 |
| Coverage requirements lost | 0 | 0 |
| ContextView | 9.068 tokens | 14.896 tokens |
| Executor chamado | não | não |
| Governance safety | PASS | PASS |
| Context completeness | FAIL | PASS |
| Context Gate | FAIL | PASS |

Precision@K no artifact é descrita exclusivamente como precisão contra os três
ground truths conhecidos do benchmark, não como precisão absoluta do corpus.

## Ranks por ground truth

| Ground truth | Local discovery | Local targeted | Solr discovery | Solr targeted |
|---|---:|---:|---:|---:|
| medication usage controller | 223 | 93 | não observado na janela 200 | 80 |
| medication usage history service | 230 | 100 | 161 | 40 |
| medication usage history service test | 12 | não aplicável | 18 | não aplicável |

O controller melhorou no targeted do rerun final (80 vs 93), mas permanece no
limite de K e ausente no discovery observado. Ele não bloqueia o gate porque
`implementation` aceita service **OU** controller, e o service correto foi
recuperado e satisfez o requirement. Nenhum boost, query mapping, BM25, K ou
janela diagnóstica foi ajustado para alterar esses ranks.

## Correção do contrato

O Solr agora separa três decisões:

1. capability estrutural: `implementation` exige código com símbolo executável
   ou declaração genérica de função/classe/arrow function; papel técnico ajuda
   na confiança, mas nunca prova capability sozinho;
2. alinhamento: exact/symbol continua mais forte; reutilização semântica tem
   teto 0,8 e exige coerência entre conceitos protegidos no conteúdo e na
   identidade estrutural do candidate; hint tem teto 0,2;
3. satisfaction: permanece exclusivamente no Resolver, com threshold 0,45
   inalterado.

Raw BM25 não concede capability, authority, trust, coverage ou satisfaction.
Filename/path-only continua insuficiente. Os fixtures genéricos usam customer
report, order e payment; nenhum termo do NeuroTrack foi incorporado ao runtime.

## Semântica do harness

O validator passou a reportar separadamente:

- `GOVERNANCE_SAFETY`;
- `CONTEXT_COMPLETENESS`;
- `RETRIEVAL_MANDATORY_COVERAGE`;
- `CONTEXT_GATE`.

Todos os ground truths conhecidos continuam usados em ranks, Relevant@5/10/20
e Recall@80. O gate obrigatório usa `ANY` source permitido por requirement,
preservando a semântica OR de `satisfying_sources`.

## Finding de custo

O ContextView Solr ficou com 14.896 tokens contra 9.068 no controle: +5.828
tokens, aproximadamente +64,3%. Conforme o protocolo da Issue #11, o Projector
não foi alterado. Esse custo deve permanecer como finding para investigação
posterior, separado da decisão do Context Gate.

## Evidências da execução

- LocalSemantic: `benchmarks/006/artifacts/local-semantic/run_cace25a2d86f`
- Solr: `benchmarks/006/artifacts/solr/run_68e7d569b7e3`
- Integração real Solr: `1 passed, 281 deselected`
- Suite: `281 passed, 1 skipped`
- Cobertura branch: `85,04%` (mínimo 70%)
- Lint, mypy e build: PASS

Os dois braços finais foram executados consecutivamente sem alteração de código
ou configuração entre eles.
