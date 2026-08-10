# Executores builtin

O primeiro recorte de executores operacionais do AgentsOrch Next preserva os
IDs usados no prototipo, mas os executa por um contrato pequeno e governado.
Eles nao dependem de `BaseAgent`, de imports `src.agents.*` ou do orquestrador
classico.

## Inventario inicial

| Executor | Efeito | Rede | Confirmacao |
| --- | --- | --- | --- |
| `sync-with-main` | `fetch` e merge da main na branch de trabalho | sim | sim |
| `resolve-conflicts` | lista conflitos ou aplica `ours`/`theirs` e faz stage | nao | sim |
| `ci-check` | consulta runs do GitHub Actions | sim | nao |
| `generate-pr-message` | monta corpo deterministico de PR | nao | nao |
| `finalize-and-pr` | push opcional e criacao do PR | sim | sim |
| `discussion-resolver` | resolve thread IDs explicitamente informados | sim | sim |
| `merge-pr` | valida estado, review e checks antes do merge | sim | sim |
| `build` | executa build detectado ou permitido | nao | sim |
| `test` | executa testes detectados ou permitidos | nao | nao |

## Uso

```bash
agentsorch executors list
agentsorch executors inspect sync-with-main

agentsorch executors run sync-with-main \
  --input '{"branch":"feature/pagamentos","main_branch":"main"}' \
  --dry-run

agentsorch executors run test \
  --input '{"command":["python3","-m","pytest","-q"]}'

agentsorch executors run build --confirmed
```

O input aceita um objeto JSON ou YAML. `--dry-run` retorna os comandos
planejados sem executa-los. Operacoes mutaveis retornam `blocked` sem
`--confirmed`.

Executores que acessam GitHub ou fazem `fetch` respeitam a policy de rede:

```yaml
policies:
  allow_network: true
```

Cada chamada grava um receipt em
`.agentsorch/executor-runs/<execution-id>.yaml`, incluindo comandos, outputs,
erros e status normalizados. stdout e stderr sao truncados e passam por
redaction de tokens conhecidos.

## Contratos reduzidos desta primeira entrega

- `resolve-conflicts` nao cria commit e nao continua merge/rebase; apenas
  resolve e faz stage dos arquivos escolhidos.
- `discussion-resolver` exige `thread_ids`; descoberta de threads por PR fica
  para a integracao GitHub posterior.
- `ci-check` consulta o snapshot mais recente, sem polling.
- `finalize-and-pr` cria o PR, mas nao agrega todos os gates historicos do
  executor legado; gates devem rodar antes como scripts/flows do Next.
- `build` e `test` aceitam somente familias de binarios de build/test
  conhecidas. Nao ha execucao por shell.

Neste recorte, os executores sao invocados diretamente pela CLI. A composicao
deles como steps de `FlowDefinition` fica separada para nao misturar a migracao
operacional com o contrato de agentes/coders.
