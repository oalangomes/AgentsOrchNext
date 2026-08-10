# Arquitetura

## Visao geral

```text
Chat / CLI
    |
    v
UX Agent -------- configuracao e defaults do usuario
    |
    v
Intent + Flow Selection
    |
    v
Planner --------- Agent Registry + Flow Registry + Coder Registry
    |
    v
ExecutionPlan
    |
    v
Canonical Context State <------ Knowledge/Evidence
    |
    +----> Context Projector ----> ProfileContextPacks
    |
    v
Runtime ---------- policies + budgets + gates + audit
    |
    +----> Agent Binding
              |
              +----> prompt/skill/script
              |
              +----> Coder Adapter ----> Codex/Claude/Gemini CLI
    |
    v
AgentResult -> Events -> State Reducer -> State + Receipt
```

## Componentes e responsabilidades

### UX Agent

- recebe linguagem natural do chat ou da CLI;
- identifica intencao, alvo, risco e informacoes ausentes;
- escolhe um flow permitido ou recomenda uma configuracao;
- aplica overrides explicitos do usuario;
- explica o plano e solicita confirmacao quando a politica exigir;
- nao executa shell diretamente e nao redefine politicas.

O UX Agent e a porta principal do produto, mas nao e um agente onipotente. Ele
orquestra contratos que continuam visiveis e substituiveis.

### Planner

- recebe `UserRequest`, flow, agentes, coders e politicas;
- valida tipos e compatibilidades;
- resolve dependencias entre passos;
- calcula budgets e requisitos de confirmacao;
- congela versoes/checksums relevantes;
- produz um `ExecutionPlan` deterministico e inspecionavel.

O planner pode usar um LLM para decompor uma demanda complexa ou escolher entre
flows candidatos. A saida final precisa passar pela validacao deterministica.
O proprio planner pode ser composto por mais de um agente, desde que essa
composicao esteja declarada e limitada por budget e profundidade.

### Registries

O MVP usa registries locais para:

- `AgentDefinition`;
- `FlowDefinition`;
- `CoderDefinition`;
- `ContextProfileDefinition`;
- scripts/commands permitidos.

Os registries resolvem configuracao, nao executam trabalho. No futuro, o Hub
pode federar essas definicoes sem mudar o contrato do runtime.

### Canonical Context State

- consolida evidencias, decisoes, handoffs, relacoes e progresso da run;
- preserva source, revision, checksum e trust sem duplicar fontes autoritativas;
- usa versao monotona, snapshots atomicos e optimistic locking;
- pode ser reconstruido pelo reducer a partir dos eventos sem historico de chat.

### Context Projector

- seleciona coletores conforme o perfil e a demanda;
- executa scripts builtin ou do repositorio dentro de politicas;
- limita tamanho, arquivos, saidas e tempo;
- projeta somente campos do estado autorizados pelo perfil;
- aplica budget por categoria, ranking e deduplicacao;
- gera packs tipados com proveniencia, state version e checksum;
- incorpora apenas resultados necessarios de passos anteriores.

### Runtime

- percorre o grafo do ExecutionPlan;
- cria o contexto de cada passo;
- resolve o binding do agente;
- chama script, skill ou coder adapter;
- aplica timeout, retry, gates e cancelamento;
- registra eventos, custos e resultados;
- persiste invocation, resultado e receipt para cada tentativa;
- reduz resultados estruturados em novas versoes do estado;
- bloqueia passos dependentes quando um gate falha.

### Agent Binding

Conecta uma `AgentDefinition` canonica a sua forma executavel. Exemplos:

- prompt Markdown dentro do repositorio;
- skill instalada no ambiente do coder;
- script com entrada e saida estruturadas;
- agente builtin do AgentsOrch;
- referencia externa permitida por politica.

Identidade e binding sao separados. Mover a implementacao nao deve trocar a
identidade logica do agente, mas altera checksum/versao e pode invalidar um
plano ja criado.

### Coder Adapter

Recebe uma invocacao normalizada e a converte para argumentos, stdin, arquivos
temporarios e variaveis suportadas por uma CLI especifica. Tambem normaliza o
resultado para o runtime.

## Ciclo de uma execucao

1. `ask`: registra a demanda e cria um `UserRequest`.
2. `interpret`: UX Agent classifica a intencao e resolve parametros.
3. `plan`: planner seleciona/instancia o flow e valida contratos.
4. `approve`: politica decide se a execucao exige confirmacao.
5. `prepare`: context builder gera packs e congela checksums.
6. `execute`: runtime chama os bindings/adapters por ordem de dependencia.
7. `gate`: testes, lint, review ou politicas avaliam cada resultado.
8. `reduce`: evidencias, decisoes e handoffs evoluem o estado.
9. `handoff`: apenas saidas declaradas entram na projecao seguinte.
10. `finish`: runtime gera resultado, receipt e snapshot final.

## Estados

```text
planned -> awaiting_confirmation -> preparing -> running
running  -> succeeded | failed | cancelled | blocked
```

Cada passo possui seu proprio estado. Uma run so e `succeeded` quando todos os
passos obrigatorios e gates requeridos forem aprovados.

## Fronteiras de confianca

- configuracao do repositorio nao ganha permissao automaticamente;
- agente adopted inicia com confianca menor que builtin/repo-owned revisado;
- comandos precisam existir no inventario permitido;
- paths de leitura e escrita sao limitados por pack e policy;
- segredos nunca entram no context pack ou no log;
- confirmacao humana e exigida para acoes destrutivas ou fora do workspace;
- drift de agente, flow, script ou contexto invalida a execucao congelada.

## Persistencia local

```text
.agentsorch/
  agents.yaml
  coders.yaml
  context-profiles.yaml
  flows.yaml
  policies.yaml
  scripts.yaml
  agents/
  runs/                 # ignorado pelo Git por padrao
    <run-id>/
      request.yaml
      plan.yaml
      demand.yaml
      plans/plan-vN.yaml
      state/current.yaml
      state/state-vN.yaml
      context/<step>.yaml
      invocations/<step>-attempt-N.yaml
      results/<step>-attempt-N.yaml
      receipts/<step>-attempt-N.yaml
      events.jsonl
      result.yaml
```

So configuracoes deliberadas entram no controle de versao. Prompts montados,
logs detalhados e material temporario pertencem a `runs/` e devem ter retencao
configuravel.
