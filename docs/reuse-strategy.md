# Estrategia de reaproveitamento

> **Status atual:** esta estrategia continua valida, mas o corte de autoridade e feito por [Document authority](document-authority.md). Estado/replay, contexto, adapters, receipts, registry e validacoes sao candidatos a evolucao incremental; planner/flow/run nao devem virar um segundo motor concorrente do lifecycle.

## Por que um novo repositorio

O prototipo anterior cresceu mais rapido que sua tese de produto. Continuar
somente removendo partes criaria risco de carregar acoplamentos, nomenclaturas
e fluxos que ja nao representam a experiencia desejada.

O novo repositorio e uma reconstrucao orientada por contratos. O anterior e
fonte de aprendizado e implementacoes candidatas, nao uma base que precisa ser
migrada integralmente.

## Reaproveitar

- conceitos de registry canonico/federado das issues #275 e #446;
- descoberta e adoption de agentes repo-owned;
- contratos de executor e resultados que tenham testes claros;
- adapter funcional de Codex CLI, depois de reduzido ao novo contrato;
- validacao de comandos e mensagens de erro aprendidas no teste real;
- patterns de audit, gates, retry e policy que tenham uso demonstrado;
- fixtures e cenarios de teste representativos;
- conhecimento de setup necessario para instalar a CLI e encontrar coders.

## Reescrever de forma pequena

- UX Agent e entrada `ask`;
- planner tipado;
- schemas de `AgentDefinition`, flow, context pack e invocation;
- configuracao local e precedencia;
- context builders por perfil;
- persistencia de runs;
- CLI publica.

## Nao migrar agora

- Hub completo;
- marketplace e catalogs remotos;
- geracao extensa de docs/skills/packs;
- bootstrap de ecossistema amplo;
- especialistas sem caso de uso no MVP;
- wrappers duplicados para a mesma operacao;
- arquivos gerados que possam ser produzidos sob demanda;
- compatibilidade legada sem usuario ou teste real.

## Regra para portar codigo

Um componente antigo so entra quando:

1. atende um contrato do novo nucleo;
2. e necessario para o proximo teste end-to-end;
3. pode ser extraido sem trazer dependencias laterais excessivas;
4. possui ou recebe testes focados;
5. reduz tempo ou risco em comparacao com uma implementacao pequena.

Portar codigo nao e objetivo de milestone. Entregar o fluxo real e.

## Controle de sujeira

- nenhum gerador roda implicitamente durante `ask`;
- dry-run nao grava configuracao do repositorio;
- temporarios e logs ficam em `.agentsorch/runs/`;
- artifacts possuem owner, retencao e finalidade;
- todo novo arquivo persistente precisa fazer parte de um contrato publico,
  configuracao versionada ou evidencia de run;
- features adiadas nao recebem scaffolding preventivo;
- documentacao acompanha capacidades entregues, sem copiar toda a internals.
