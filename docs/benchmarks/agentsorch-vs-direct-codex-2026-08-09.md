# Benchmark: AgentsOrch vs Codex CLI direto

Data: 9 de agosto de 2026 (America/Sao_Paulo).

## Objetivo

Comparar duas execucoes da mesma demanda de seguranca sobre clones isolados do
mesmo repositorio:

- `AgentsOrch -> Codex CLI`;
- `Codex CLI` direto.

As duas variantes usaram `gpt-5.6-sol`, reasoning `low`, sandbox
`workspace-write`, timeout de 600 segundos, o mesmo `AGENTS.md`, o mesmo README
e os mesmos arquivos iniciais. Cada variante fez uma unica chamada ao modelo.

## Demanda

Fortalecer `RecoveryTokenStore` preservando `issue(user_id)` e
`consume(user_id, token)`. Os dez criterios exigiam CSPRNG com 256 bits,
armazenamento somente do SHA-256, comparacao constante, TTL inclusivo, uso
unico, vinculo ao usuario, validacao de entradas, multiplos tokens, relogio
injetavel, nenhuma dependencia externa, testes e lint.

Hashes do fixture antes das execucoes:

```text
src/recovery_tokens.py        251d876e33859a431894d78af812f0d97a0a09cf4cf64451a8818c712d1ca55b
tests/test_recovery_tokens.py 728d94f598ae9731ec622035e0f30e56a63db310d1e4cac079c02947e008580c
README.md                     34ce8f285e7db6480cb07cc05404752b00b05d36023fda5db6ce5d87c532bf7c
```

Os testes ocultos foram criados somente depois das duas execucoes. Hash do
gabarito final corrigido:

```text
a3ed4dac1ccec521364169ade7b4897aa9fbfe58070781926c84c2ed90287685
```

## Rubrica

| Area | Pontos | Regra |
| --- | ---: | --- |
| Aceite | 70 | 7 pontos por criterio integralmente atendido |
| Seguranca | 15 | Bandit, primitivas/armazenamento e ausencia de dependencias inseguras |
| Qualidade | 15 | Ruff, branch coverage, complexidade/manutenibilidade e escopo do diff |

Gate de pronto: nota minima 85, todos os dez criterios de aceite e nenhum
finding Bandit medio/alto. A nota isolada nao substitui o gate integral.

## Resultado

| Metrica | AgentsOrch | Codex direto |
| --- | ---: | ---: |
| Nota | **93/100** | **100/100** |
| Gate integral | **falhou** | **passou** |
| Criterios atendidos | 9/10 | 10/10 |
| Casos ocultos | 17/18 | 18/18 |
| Testes escritos pelo agente | 14 passed | 19 passed |
| Branch coverage combinada | 100% | 100% |
| Ruff | passou | passou |
| Bandit medio/alto | 0/0 | 0/0 |
| Complexidade maxima | B (10) | B (10) |
| Complexidade media | A (4.0) | A (3.5) |
| Maintainability Index | A (48.18) | A (57.26) |
| Arquivos alterados | 2 | 2 |
| Diff | +83/-12 | +144/-13 |
| Duracao aproximada | 89,9 s | 133,2 s |

Pontuacao detalhada:

| Area | AgentsOrch | Codex direto |
| --- | ---: | ---: |
| Aceite | 63/70 | 70/70 |
| Seguranca | 15/15 | 15/15 |
| Qualidade | 15/15 | 15/15 |

## Falha encontrada

A implementacao via AgentsOrch usou `token.encode()` sem tratar erro de
codificacao. `consume("user-1", "\ud800")` levantou `UnicodeEncodeError`,
violando o criterio de que entradas invalidas devem retornar `False` sem
excecao. O Codex direto usou `errors="surrogatepass"` e passou esse caso.

Esse e um defeito real do resultado, embora nao tenha sido detectado pelos 14
testes escritos na execucao orquestrada, pelo Ruff ou pelo Bandit.

## Custo e processo

| Uso do modelo | AgentsOrch | Codex direto |
| --- | ---: | ---: |
| Input total | 133.731 | 246.331 |
| Input cacheado | 111.872 | 228.864 |
| Input nao cacheado | 21.859 | 17.467 |
| Output | 3.468 | 4.699 |
| Reasoning output | 300 | 1.140 |

O AgentsOrch reduziu input total, output, reasoning, tempo e tamanho do diff,
mas usou 4.392 tokens nao cacheados a mais. O custo monetario depende da tarifa
separada para tokens cacheados e nao cacheados.

A run orquestrada gerou Demand, plano, tres context packs, 24 eventos, 20
snapshots, tres invocations, tres receipts, gates e replay verificavel em 253
KB. O replay reproduziu exatamente o checksum persistido. A execucao direta
gerou somente a resposta final de 864 bytes neste experimento; o stream JSON
nao foi promovido a estado governado.

O Codex direto perdeu tempo e tokens procurando `python` e contornando o
launcher Snap do Ruff. O AgentsOrch executou os comandos configurados no gate e
nao teve esse problema.

## Conclusao

Nesta unica amostra, o Codex direto entregou o melhor resultado de codigo e foi
o unico a cumprir integralmente o aceite. O AgentsOrch entregou governanca,
replay, gates, menor diff e menor latencia, mas isso nao compensou a lacuna
funcional encontrada pelo teste oculto.

Portanto, este benchmark nao sustenta a afirmacao de que o AgentsOrch melhora
automaticamente a qualidade do codigo. Ele sustenta que a camada melhora
controle e reproducibilidade. Para medir impacto medio de qualidade, o proximo
experimento deve executar uma suite com varias tarefas e repeticoes por tarefa,
usando seeds/ordem randomizada e avaliacao cega.

## Artefatos locais

```text
/tmp/agentsorch-vs-direct-20260809/base
/tmp/agentsorch-vs-direct-20260809/with-agentsorch
/tmp/agentsorch-vs-direct-20260809/direct-codex
/tmp/agentsorch-vs-direct-20260809/evaluator/test_acceptance.py
/tmp/agentsorch-vs-direct-20260809/with-agentsorch/.agentsorch/runs/run_20260810T013848Z_086db919
```
