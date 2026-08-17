# Configuracao e flows

> **Documento historico/transicional.** Descreve o runtime implementado de flows e `ExecutionPlan`; nao define o lifecycle alvo. Novas configuracoes normativas seguem [LifecycleDefinition](lifecycle-definition.md), [new-project-v1](lifecycles/new-project-v1.md) e os [schemas v1](schemas/v1/README.md).

## Onde fica a configuracao

A configuracao deve ser distribuida por responsabilidade, com precedencia
explicita:

```text
defaults builtin
  < configuracao global do usuario
  < configuracao .agentsorch/ do repositorio
  < parametros do flow
  < overrides da execucao informados pelo usuario
```

Politicas de seguranca podem reduzir permissoes em qualquer nivel. Um override
de usuario nao pode ampliar uma permissao proibida por uma policy superior.

## Estrutura recomendada

```text
.agentsorch/
  agents.yaml
  coders.yaml
  context-profiles.yaml
  flows.yaml
  gates.yaml
  policies.yaml
  planning.yaml
  providers.yaml
  repositories.yaml
  scripts.yaml
  agents/
    engineering-delivery.md
```

- `agents.yaml`: identidade, tipo, origem, capacidades e binding dos agentes;
- `coders.yaml`: adapter e defaults por coder;
- `context-profiles.yaml`: coletores, limites e saidas por perfil;
- `flows.yaml`: sequencia, dependencias, gates e defaults;
- `gates.yaml`: composicao `all` ou `any` de scripts registrados;
- `policies.yaml`: permissoes, confirmacoes, budgets e restricoes;
- `scripts.yaml`: comandos do repositorio que podem ser usados pelo runtime;
- `planning.yaml`: modo deterministico ou painel de advisors;
- `providers.yaml`: retrieval e conhecimento externo, incluindo Solr;
- `repositories.yaml`: referencias locais permitidas para federacao read-only;
- `agents/`: prompts ou manifests repo-owned.

## Quem decide o flow

O usuario pode indicar um flow diretamente. Sem essa indicacao, o UX Agent
classifica a demanda e seleciona entre flows compativeis. O planner valida a
escolha; ele nao confia apenas na resposta do LLM.

```text
pedido do usuario
  -> candidatos por intent/capability
  -> UX Agent escolhe e preenche parametros
  -> planner valida contratos e policy
  -> ExecutionPlan
```

Quando nenhum flow serve, o UX Agent pode:

1. recomendar um flow builtin com parametros diferentes;
2. compor um plano ad hoc dentro de limites permitidos;
3. propor um novo flow versionavel;
4. pedir somente a informacao que muda materialmente a execucao.

## Apoio para configuracao

AgentsOrch deve fornecer uma skill/agente de configuracao, acessada pelo UX
Agent, para:

- descobrir agentes, scripts e quality gates existentes no repositorio;
- recomendar perfis e flows;
- validar configuracao antes de grava-la;
- explicar custo, permissoes e efeitos;
- gerar um diff pequeno para confirmacao.

Esse apoio nao substitui os arquivos declarativos. O agente principal coordena
a experiencia; a configuracao continua revisavel no repositorio.

```bash
agentsorch configure suggest "configurar quality gates" --mode rules
agentsorch configure suggest "configurar fluxo de release" --mode llm \
  --output .agentsorch/config.proposed.yaml
agentsorch configure apply .agentsorch/config.proposed.yaml --confirmed
```

A skill `skills/configure-agentsorch` aplica o mesmo fluxo. O modo LLM executa
read-only e somente pode propor secoes declarativas permitidas.

## Flow multiagente

```yaml
flows:
  feature_delivery:
    trigger:
      intents: [feature]
    defaults:
      coder: codex
      max_steps: 5
    steps:
      - id: functional
        agent: functional-analyst
        context_profile: functional

      - id: architecture
        agent: solution-architect
        context_profile: architecture
        needs: [functional]
        when: request.risk == "high"

      - id: implementation
        agent: engineering-delivery
        context_profile: developer
        coder: codex
        needs: [functional, architecture]

      - id: qa
        agent: qa-spec
        context_profile: qa
        needs: [implementation]
        gates: [focused_tests]
```

Um flow pode ter um unico agente. Multiagente e uma capacidade, nao uma
obrigacao. Cada agente adicional precisa justificar custo, contexto e handoff.

`--planning-mode assisted` consulta os advisors configurados, valida cada
proposta com o planner deterministico e registra consenso e rejeicoes em
`planning_evidence`.

## Scripts do repositorio e scripts builtin

Flows podem usar as duas fontes:

- **repo scripts**: comandos ja adotados pelo projeto, como `make test-unit`,
  `npm run lint` ou um coletor interno;
- **builtin scripts**: coletores e validadores portaveis fornecidos pela CLI do
  AgentsOrch.

O flow referencia um identificador logico, nao uma string de shell solta:

```yaml
scripts:
  focused_tests:
    source: repo
    command: pytest -q tests/unit/test_payments.py
    timeout_seconds: 120
    read_only: true

  repo_summary:
    source: builtin
    handler: context.repo_summary
```

Quando houver um comando oficial do repositorio para a mesma finalidade, ele
deve ser preferido. Builtins sao fallback e infraestrutura comum.

Operacoes de entrega com identidade propria, como sincronizar Git, criar PR ou
fazer merge, usam os [executores builtin](builtin-executors.md). Nesta primeira
entrega eles sao chamados diretamente por `agentsorch executors run`; nao sao
strings de shell nem steps implicitos de um flow.

## Parametros por execucao

O usuario pode sobrescrever, dentro das policies:

- flow;
- repositorio/alvo;
- agente por passo;
- coder e modelo;
- nivel de raciocinio;
- budget de contexto e custo;
- sandbox/permissoes;
- confirmacao, dry-run e gates adicionais.

Overrides precisam aparecer no plano e no log. Defaults silenciosos devem ser
resolvidos antes da confirmacao.

Agente e profile sao sobrescritos por step para evitar ambiguidade:

```bash
agentsorch plan "implementar X" \
  --agent implementation=security-delivery \
  --context-profile implementation=developer
```
