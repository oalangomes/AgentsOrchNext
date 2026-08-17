# Runtime e coder adapters

> **Documento do runtime atual/transicional.** Adapters, receipts e normalizacao sao legado reaproveitavel; `ExecutionPlan`/`StepResult` nao substituem o lifecycle normativo. Veja [Architecture](architecture.md).

## Objetivo

O runtime executa um `ExecutionPlan` sem depender da sintaxe particular de
Codex, Claude, Gemini ou outro coder CLI. Cada ferramenta possui um adapter que
implementa o mesmo contrato logico.

Adapters implementados: `codex-cli`, `claude-cli`, `gemini-cli` e
`generic-cli`. Opcoes sem traducao equivalente falham explicitamente.

```text
Invocation
  -> CoderAdapter
  -> processo da CLI
  -> AdapterResult
  -> StepResult
```

## CoderDefinition

```yaml
coders:
  codex:
    adapter: codex-cli
    command: codex
    defaults:
      model: gpt-5-codex
      reasoning_effort: medium
      max_context_tokens: 24000
      sandbox: workspace-write
      timeout_seconds: 900
    allowed:
      reasoning_effort: [low, medium, high]
      sandbox: [read-only, workspace-write]
```

Configuracao e por adapter porque nem toda CLI oferece os mesmos nomes,
valores ou capacidades. O contrato comum preserva a intencao; o adapter valida
e traduz apenas o que sua CLI suporta.

## Invocation normalizada

Uma invocacao deve conter, no minimo:

- run, step, agente e flow;
- objetivo e prompt renderizado;
- context pack ou referencia imutavel;
- workspace e paths permitidos;
- modelo e reasoning desejados;
- budget de contexto, tempo e custo;
- sandbox, rede e permissoes;
- formato de saida esperado;
- variaveis de ambiente permitidas;
- flags de dry-run e confirmacao.

## Responsabilidades do adapter

- localizar e validar o executavel;
- consultar capacidades/versao quando suportado;
- validar modelo, reasoning, sandbox e limites;
- construir argumentos e stdin sem shell injection;
- preparar arquivos temporarios dentro da run;
- executar com timeout e cancelamento;
- capturar stdout, stderr, exit code e sinais;
- normalizar uso de tokens/custo quando disponivel;
- distinguir erro de configuracao, adapter, processo e agente;
- limpar material temporario conforme a politica de retencao.

## Escolha de modelo, raciocinio e contexto

O usuario pode escolher os valores por execucao. O flow e o agente podem
sugerir defaults. A resolucao e:

```text
default do adapter
  < default do agente/flow
  < configuracao do repositorio
  < override explicito da run
  -> validacao por capabilities e policies
```

Se um adapter nao suporta uma opcao, ele deve falhar de forma explicita ou
aplicar um fallback previamente configurado. Nunca deve ignorar silenciosamente
uma escolha que afete custo, seguranca ou qualidade.

## Agentes existentes no repositorio

O runtime pode executar agentes que ja existem no repositorio instalado com
AgentsOrch. Eles entram no registry como `repo-owned` ou `adopted` e recebem um
binding compativel com o coder.

Exemplos de fontes:

- `.agentsorch/agents/*.md`;
- `.github/agents/*.md`;
- skills instaladas no workspace;
- manifests de outras ferramentas;
- scripts que implementam entrada/saida estruturada.

Descobrir um arquivo nao concede confianca nem permissao. O onboarding/adoption
gera uma definicao revisavel com source ref, checksum, capacidades e binding.

## Descoberta do executavel

O erro `coder_cli_command_not_found:codex` significa que o adapter nao encontrou
o comando configurado no ambiente efetivo do runtime. A validacao correta deve
acontecer antes da execucao e informar:

- comando procurado;
- `PATH` efetivo sem expor segredos;
- adapter selecionado;
- instrucao de instalacao/configuracao;
- possibilidade de configurar caminho absoluto.

O fluxo esperado e:

```text
agentsorch doctor coder codex
agentsorch coder inspect codex
agentsorch ask "cobrir testes da classe X" --coder codex
```

Reinstalar AgentsOrch nao garante que `codex` esteja disponivel para um runtime
isolado. O comando precisa existir no mesmo ambiente, ou ser configurado por
caminho absoluto/container binding.

## Resultado normalizado

```yaml
status: succeeded
exit_code: 0
files_changed:
  - tests/unit/test_payment_service.py
commands_run:
  - pytest -q tests/unit/test_payment_service.py
gates:
  focused_tests: passed
usage:
  input_tokens: 12000
  output_tokens: 1800
artifacts:
  patch_summary: ...
residual_risks: []
```

O runtime decide sucesso com base no contrato e nos gates, nao apenas em exit
code zero da CLI.

Os outputs declarados pelo context profile, pelo contrato `produces` do agente
e pelos handoffs downstream sao obrigatorios. Se uma chave estiver ausente, o
step falha e seus dependentes ficam bloqueados. Steps de QA tambem precisam
emitir `acceptance_status: passed`; qualquer outro valor reprova a run, mesmo
quando o processo do coder terminou com exit code zero.

Nos flows builtin, o Functional transforma requisitos numerados em uma matriz
com cenarios positivos, negativos, de fronteira e adversariais. O QA recebe os
arquivos alterados, resultados estruturados dos gates e a matriz persistida no
estado. `feature_delivery` e `test_coverage` associam um coder independente ao
QA; flows customizados podem omitir o coder e usar o verificador deterministico,
que exige ao menos um gate executado e aprovado pelo runtime.

## Interface CLI implementada

```bash
agentsorch doctor coder codex
agentsorch plan "cobrir testes da classe X" --coder codex
agentsorch ask "cobrir testes da classe X" --execute --confirmed
agentsorch run .agentsorch/runs/run_123/plan.yaml
agentsorch runs show run_123
agentsorch runs cancel run_123
agentsorch runs prune
agentsorch runs state run_123
agentsorch runs events run_123
agentsorch runs replay run_123
agentsorch runs resume run_123 --confirmed
agentsorch runs replan run_123 --reason "nova dependencia"
agentsorch runs fork run_123 run_codex_variant
agentsorch runs compare run_codex_variant run_claude_variant
agentsorch runs merge run_codex_variant run_claude_variant run_merged
agentsorch runs drift run_123
agentsorch runs receipt run_123
agentsorch runs migrate legacy_run --confirmed
agentsorch memory extract run_123
agentsorch memory approve memory_123 --confirmed
```

`plan` e `dry-run` nao executam o coder. `ask --execute` pode planejar e
executar, mas ainda respeita policies de confirmacao.

Retry usa `step.retries`, limitado por `policies.max_retries`, com backoff.
Gates podem apontar para um script ou composicao `all|any`. Cancelamento sinaliza
a run e encerra o grupo do processo externo. Retencao remove runs por idade e
quantidade antes de uma nova execucao.

Passos independentes e read-only podem executar em paralelo ate o limite da
policy. Escritas no mesmo workspace permanecem sequenciais. Cada tentativa gera
uma invocation sanitizada e um receipt com state before/after, contexto,
revision, uso e gates. Replay deve reproduzir o checksum do estado persistido
antes que uma run seja retomada.

`runs drift` antecipa a verificacao de revision, configuracao e definicoes de
agentes sem executar passos. `runs merge` exige a mesma demanda, detecta
conflitos de IDs sem sobrescrever as fontes e cria uma terceira run reproduzivel.
