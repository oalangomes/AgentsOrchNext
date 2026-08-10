# Definicao do produto

## Problema

Ferramentas de coding agent sao poderosas, mas exigem que o usuario conheca o
agente certo, monte o prompt certo, selecione contexto, escolha modelo e
raciocinio e ainda governe a execucao. Quando tudo isso e misturado em uma CLI
ou em um prompt grande, o resultado tende a ser caro, pouco previsivel e cheio
de artefatos que nao contribuem para a entrega.

O prototipo anterior do AgentsOrch validou varias ideias, mas cresceu rapido em
muitas direcoes: runtime, Hub, registry, packs, skills, bootstrap, exports,
documentacao gerada e diferentes estilos de orquestracao. O novo repositorio
preserva os aprendizados e reduz a tese.

## Proposta

AgentsOrch e uma camada de experiencia e governanca entre a demanda humana e
agentes executados por CLIs de coding.

```text
usuario no chat ou terminal
  -> UX Agent entende a necessidade
  -> flow e selecionado/configurado
  -> planner gera um ExecutionPlan tipado
  -> context packs sao construidos por perfil
  -> runtime executa cada passo
  -> coder adapter chama Codex CLI ou outro coder
  -> gates, resultados e auditoria sao registrados
```

O nome do produto permanece **AgentsOrch**. `agentsorch-next` e apenas o nome
local usado durante a reconstrucao.

## Experiencia desejada

O usuario deve poder dizer:

```text
Cubra os testes da classe PaymentService.
```

O AgentsOrch deve:

1. entender que a intencao e cobertura de testes;
2. localizar o repositorio e o alvo;
3. escolher um flow compativel;
4. coletar somente o contexto necessario para developer e QA;
5. selecionar agentes e coder adapters permitidos;
6. apresentar um plano quando houver custo ou risco relevante;
7. executar via CLI;
8. validar o resultado e informar alteracoes, testes e riscos residuais.

O usuario pode usar defaults simples ou sobrescrever flow, agente, coder,
modelo, raciocinio, contexto e sandbox quando precisar.

## Principios

### UX primeiro, politica declarativa

O UX Agent interpreta a linguagem natural, faz perguntas minimas e explica o
plano. Ele nao concentra agentes, politicas nem comandos dentro do proprio
prompt. Essas definicoes ficam versionadas em contratos declarativos.

### Agentes tipados

Um agente tem identidade, tipo, capacidades, perfis de contexto aceitos,
artefatos produzidos, origem, nivel de confianca e coders compativeis. Ele nao
precisa ser uma classe Python do AgentsOrch.

### Adapters por coder

Cada coder possui um adapter. O runtime usa um contrato comum e o adapter
traduz opcoes como modelo, nivel de raciocinio, contexto e sandbox para a CLI
real.

### Contexto pequeno e rastreavel

Cada agente recebe um context pack adequado ao seu perfil. Fontes e comandos
sao coletados deterministicamente sempre que possivel. Resumos por LLM devem
apontar para as fontes usadas.

### Multiagente explicito

Um flow pode ter um ou varios agentes. Dependencias, entradas, saidas, budgets
e gates precisam aparecer no ExecutionPlan e na auditoria.

### Local primeiro, Hub compativel

O primeiro produto precisa funcionar bem dentro de um repositorio. Os
contratos preservam identidade, origem, versao e checksum para permitir um Hub
federado depois, sem colocar sua complexidade no MVP.

### Sem sujeira como efeito colateral

AgentsOrch so cria artefatos persistentes que tenham funcao operacional ou de
auditoria clara. Arquivos temporarios ficam em uma area de run ignorada pelo
Git. Documentacao gerada, scaffolds extensos e copias de contexto nao fazem
parte do fluxo padrao.

## Escopo inicial

- entrada por CLI e integracao com chat/skills;
- selecao de flow a partir da demanda;
- agentes builtin, repo-owned e adopted;
- flows de um ou varios agentes;
- context packs por perfil;
- scripts do repositorio e coletores builtin;
- adapter para Codex CLI;
- configuracao de modelo, raciocinio, contexto e sandbox;
- auditoria local, gates e budgets;
- execucao real de uma demanda de engenharia.

## Fora do MVP

- marketplace de agentes;
- catalogo remoto completo;
- Hub distribuido;
- plugins genericos;
- suporte simultaneo a todos os coder CLIs;
- geracao ampla de documentacao e scaffolding;
- shell arbitrario sem contrato e politica;
- migracao integral do repositorio anterior.

## Criterio de sucesso

O MVP estara validado quando uma instalacao limpa puder executar, via CLI, uma
demanda real como cobertura de testes em um repositorio externo, usando um
agente repo-owned ou builtin, context packs pequenos, Codex CLI configuravel,
gates de teste e um registro auditavel do resultado.
