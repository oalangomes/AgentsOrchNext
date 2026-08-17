# Resumo das decisoes da descoberta

> **Documento historico.** Registra a descoberta do prototipo baseado em planner/flow/run. Para arquitetura normativa atual, comece por [Document authority](document-authority.md), [Product definition](product-definition.md) e [Architecture](architecture.md).

Este documento liga as perguntas que originaram o novo AgentsOrch as decisoes
consolidadas. Os demais documentos detalham os contratos e a implementacao.

| Questao levantada | Decisao |
| --- | --- |
| O chat pode acionar AgentsOrch, que chama um coder CLI? | Sim. O UX Agent recebe a demanda, o planner cria o plano e o runtime chama o coder por adapter. |
| A cadeia e `CODER -> AgentsOrch CLI -> Runtime -> Registry -> CODER CLI`? | Conceitualmente sim, mas a entrada e tratada como Chat/CLI e o registry resolve contratos antes do runtime executar. |
| Pode chamar qualquer agente? | Pode chamar qualquer agente registrado, tipado, com binding resolvido e permitido pela policy. Arquivos arbitrarios nao recebem execucao ou confianca automaticamente. |
| Cada coder deve ter seu adapter? | Sim. Codex, Claude, Gemini ou outro coder traduzem o contrato comum para suas proprias capacidades e flags. |
| Pode executar agentes que ja existem no repositorio? | Sim. Discovery/adoption registra agentes `repo-owned` e `adopted` sem exigir uma classe Python interna. |
| Da para escolher modelo? | Sim, quando o adapter oferece a capacidade e a policy permite. |
| Da para escolher raciocinio, contexto e outras opcoes? | Sim. As opcoes sao configuradas por adapter, com defaults de flow/agente/repo e override explicito da run. |
| Isso deve funcionar plenamente via CLI? | Sim. O nucleo local agora executa o caminho end-to-end; Hub, cross-repo e providers corporativos continuam no roadmap. |
| O erro `coder_cli_command_not_found:codex` e de que camada? | Da descoberta/configuracao do executavel no ambiente do adapter. Reinstalar AgentsOrch nao garante que Codex CLI esteja no mesmo `PATH`. |
| Um teste real do conceito funcionou? | Sim. A implementacao atual chamou Codex CLI, alterou somente testes, passou nove casos e persistiu auditoria. |
| A execucao ficou cara? | O E2E final registrou 64.053 tokens de entrada, 55.296 cacheados e 8.757 nao cacheados. Context packs medem apenas o material do AgentsOrch, nao todo o contexto interno do coder. |
| Deve existir um agente UX/skill? | Sim. Ele entende a necessidade, escolhe ou recomenda o flow, coleta parametros minimos e explica custo/risco. |
| O agente principal centraliza tudo? | Centraliza a experiencia, nao a configuracao nem a policy. Flows, agentes, coders, scripts e limites permanecem declarativos. |
| Vale partir para um novo repositorio? | Sim. O prototipo vira fonte de aprendizados e codigo candidato; o novo repositorio parte de uma tese menor e evita migracao integral. |
| O produto muda de nome? | Nao. O produto continua AgentsOrch; `agentsorch-next` e um nome de trabalho local. |
| O Hub deve entrar agora? | Os contratos ja devem ser Hub-compatible, mas o Hub completo entra depois do nucleo local funcionar end-to-end. |
| O planner pode usar mais de um agente? | Sim. Tanto o flow quanto a decomposicao podem ser multiagente, com dependencias, budget, profundidade e saida final validados. |
| As issues #275 e #446 sao aproveitaveis? | Sim. Identidade canonica, origem, checksum, binding, adoption, drift e execucao governada sao fundamentos do novo desenho. |
| Onde fica o flow multiagente? | Em configuracao declarativa versionada, com defaults builtin, configuracao global/repo e overrides da run. |
| O usuario pode parametrizar o flow? | Sim, dentro das capabilities e policies. Overrides precisam aparecer no plano e na auditoria. |
| Deve haver apoio para configurar flows? | Sim. Uma skill/agente de configuracao descobre o repositorio e propoe diffs pequenos, sem virar source of truth. |
| Flows podem chamar scripts do repositorio e da CLI? | Sim. Ambos sao registrados por identificador e contrato; comandos oficiais do repositorio tem preferencia quando equivalentes. |
| O que entra no context pack? | Objetivo, alvo, fontes, arquivos/simbolos, comandos, constraints, gates, handoffs, saidas esperadas, budgets, proveniencia e checksum. |
| Existem packs por perfil? | Sim: functional, architecture, developer, QA e review, extensivos por schema. |
| Agentes devem declarar perfis aceitos? | Sim. O planner rejeita um step quando o agent type/context profile nao e compativel. |
| Contextos podem ser gerados por scripts? | Sim. Coletores builtin e do repositorio geram packs deterministicos; LLM auxilia selecao e resumo, sem inventar fontes. |
| Como evitar sujeira? | Persistir apenas configuracao deliberada e auditoria util; runs e temporarios ficam isolados e ignorados pelo Git, com retencao. |

## Fora do escopo dos ADRs locais

- precificacao monetaria por modelo/provider;
- providers corporativos adicionais;
- publicacao em registry de pacotes;
- Hub distribuido, marketplace e lifecycle remoto.
