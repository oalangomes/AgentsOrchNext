# ADR 0005: UX Agent, configuracao e planner

## Status

Aceito.

## Implementacao

Completa. UX rules/LLM/hybrid, overrides, planner deterministico, painel
multiagente opcional, agente assessor e skill de configuracao estao disponiveis.

## Contexto

O usuario precisa poder descrever a demanda em linguagem natural sem conhecer
todos os comandos. Ao mesmo tempo, centralizar flows, politicas e especialistas
no prompt de um agente principal tornaria a execucao opaca e dificil de
versionar.

## Decisao

O UX Agent e a interface principal. Ele interpreta a demanda, escolhe um flow,
preenche parametros e explica a execucao. Configuracoes e politicas permanecem
em arquivos declarativos do AgentsOrch e do repositorio.

O planner pode usar um ou varios agentes para decomposicao, mas sua saida e um
`ExecutionPlan` validado deterministicamente. O usuario pode sobrescrever
flow, agente, coder, modelo, reasoning e contexto dentro das policies.

AgentsOrch fornecera uma skill/agente especializado em apoiar descoberta e
configuracao. Essa skill propoe mudancas; nao se torna o source of truth.

## Consequencias

- a experiencia permanece simples no chat/CLI;
- configuracao pode ser revisada, testada e versionada;
- multiagente nao fica escondido em um prompt monolitico;
- defaults e overrides aparecem no plano;
- policy continua deterministica e separada da interpretacao por LLM.
