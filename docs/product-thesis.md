# Product Thesis

## Definição

**AgentsOrch é um runtime governado para executar ciclos de engenharia configuráveis, mantendo estado, evidências, decisões, contexto, artefatos, gates e handoffs ao longo do ciclo de vida de uma demanda, independentemente do modelo ou executor utilizado.**

O AgentsOrch não tem como objetivo fornecer a inteligência principal da execução. Modelos, coders, agentes, skills, scripts e automações podem executar trabalho dentro do ciclo, mas não são responsáveis por manter a verdade global do processo.

O AgentsOrch governa como essas capacidades participam do ciclo de engenharia da organização.

## Problema

Ferramentas de IA normalmente recebem uma demanda e precisam reconstruir repetidamente:

- o que já foi decidido;
- quais fontes são válidas;
- qual arquitetura e quais restrições devem ser seguidas;
- quais sistemas, repositórios ou componentes estão envolvidos;
- quais padrões existentes devem ser reutilizados;
- qual contexto pertence à etapa atual;
- o que etapas anteriores já descobriram ou produziram;
- quais gates precisam ser satisfeitos;
- quais artefatos devem ser entregues ao próximo papel.

Esse comportamento favorece redescoberta, perda de contexto, interpretações divergentes, retrabalho, consumo desnecessário de tokens, baixa rastreabilidade e fuga do processo definido pela organização.

O AgentsOrch transforma esse trabalho em um ciclo explícito, governado, versionado, rastreável e reutilizável.

## Tese central

A unidade principal do AgentsOrch não é o agente. É a demanda e seu estado ao longo do lifecycle.

```text
Demand
  -> Lifecycle
    -> Stage
      -> Role / ContextNeed
        -> ContextView
          -> ExecutionContextEnvelope
            -> Execution
              -> Artifact / Decision / Evidence
                -> Gate
                  -> Canonical Demand State vN+1
```

Agentes, skills, coders, scripts e automações são formas substituíveis de executar trabalho dentro desse ciclo.

## Estado governado

Cada demanda possui um estado canônico versionado que pode representar, ao longo do tempo:

- lifecycle e StageInstances;
- artefatos produzidos, aprovados ou superseded;
- decisões e aprovações;
- evidências;
- gaps, blockers e pending actions;
- implementation units;
- relações;
- handoffs;
- execuções e resultados;
- provenance;
- versões e checksums.

As fontes originais continuam sendo as fontes de verdade. Código, documentos, sistemas de gestão, ADRs, APIs e outras fontes organizacionais não são substituídos pelo estado do AgentsOrch.

O estado é a representação operacional governada necessária para conduzir a demanda.

A evolução de `CanonicalContextState` para `CanonicalDemandState` é incremental, preservando mecanismos já provados de versioning, events, reducer, replay, evidence e relationships.

## Lifecycle configurável

O AgentsOrch não impõe um SDLC universal.

A organização configura os ciclos adequados às suas necessidades, por exemplo:

- projeto novo;
- evolução de feature;
- pequena alteração;
- bugfix;
- incidente;
- migração.

Um lifecycle pode declarar stages, entradas, saídas, gates, loops, aprovações, conditions, fan-out, joins e critérios de término.

**O runtime conhece a mecânica semântica de executar lifecycles; o processo de engenharia pertence à configuração da organização.**

A semântica normativa de lifecycle é detalhada em `docs/lifecycle-definition.md`.

## Contexto orientado à necessidade

O contexto de execução é uma projeção do estado e das fontes relevantes para a necessidade corrente.

Conceitualmente:

```text
Canonical Demand State
+ Current StageInstance
+ RoleProfile
+ Expected ArtifactContract
+ Known Gaps
- already sufficient knowledge
      -> ContextNeed
      -> Evidence / Context Resolution
      -> ContextView
```

`ContextNeed` representa o delta de conhecimento ainda necessário. Conhecimento já suficiente deve ser reutilizado antes de iniciar nova descoberta.

O estado pode acumular a história operacional da demanda, enquanto cada execução recebe apenas o contexto necessário ao seu papel e objetivo.

## Contrato de execução

`ContextView` descreve o conhecimento governado entregue à execução. `ExecutionContextEnvelope` descreve o contrato completo daquela Execution.

```text
ContextView
= o que precisa ser conhecido

ExecutionContextEnvelope
= conhecimento
+ objetivo
+ escopo
+ inputs governados
+ permissões efetivas
+ capabilities autorizadas
+ outputs esperados
+ completion criteria
+ gap protocol
+ provenance
```

O envelope é executor-independent e imutável para a Execution. Model/executor/options concretos permanecem nas camadas de binding/adapter/invocation.

## Handoffs e redução de redescoberta

Conhecimento produzido em uma etapa deve ser reutilizável pelas etapas seguintes.

Um exemplo conceitual de amadurecimento de uma demanda é:

```text
Demand
  -> HighLevelSolution
    -> Functional
      -> FunctionalSpecification
        -> Technical Lead
          -> ImplementationUnit[]
            -> ImplementationUnitContext[]
              -> Developer
```

`Product Breakdown` é tratado como artefato do processo organizacional quando aplicável, e não como perfil ou stage canônico obrigatório do runtime.

`ImplementationUnitContext` é o handoff técnico canônico por unidade de implementação. A unidade pode ser um serviço, frontend, integração, biblioteca, API, job, componente de infraestrutura ou um repositório inteiro quando essa for de fato a fronteira adequada.

Um Developer executando uma feature não deveria refazer silenciosamente o Discovery técnico já realizado e governado pelo Technical Lead. Quando faltar informação necessária, a execução deve poder declarar um gap explícito para que o lifecycle resolva a lacuna de forma governada.

## Artefatos first-class

Resultados relevantes do lifecycle são artefatos governados, versionados e independentes do executor que os produziu.

A semântica canônica do Artifact é separada de sua apresentação humana:

```text
ArtifactContract
      -> define semântica e validade

Artifact
      -> conteúdo canônico

ArtifactRenderProfile
      -> define apresentação por formato/audiência

ArtifactRenderer
      -> gera representação

ArtifactPublication
      -> registra publicação/destino
```

Assim, o mesmo Artifact pode ser renderizado como Markdown, HTML, DOCX, wiki/Confluence ou outras representações sem alterar sua versão canônica.

Tabelas, listas, headings, convenções wiki e layout pertencem ao `ArtifactRenderProfile` quando forem apenas apresentação. Modelos semanticamente relevantes, como OpenAPI, Gherkin, BPMN ou C4, podem continuar pertencendo ao Artifact quando carregarem significado de domínio.

A organização pode versionar seus próprios RenderProfiles sem acoplar o ArtifactContract a um padrão visual corporativo.

## Gates e loops

O lifecycle não assume caminho feliz linear.

Um stage pode avançar, bloquear, retornar a uma etapa anterior, solicitar correção, abrir um gap ou exigir aprovação conforme contratos configurados.

Gates podem ser determinísticos ou assistidos por modelos, incluindo:

- validação de schema;
- scripts e testes;
- policies;
- cobertura de evidência/context needs;
- critérios de artefato;
- aprovação humana;
- avaliações por modelo quando necessárias.

A transição pertence ao lifecycle e às policies do runtime, não à vontade isolada do executor.

## Engineering Harness

A confiabilidade do produto deve ser comprovada por engineering harness, não apenas por prompts ou avaliação subjetiva de respostas.

O harness deve validar propriedades como:

- transições de estado;
- schemas de artefato;
- evidências e ContextNeeds obrigatórios;
- preservação de handoffs;
- comportamento de gates e loops;
- replay;
- determinismo quando aplicável;
- provenance;
- enforcement de policy;
- fuga de contexto ou de fluxo;
- compatibilidade/concorrência de ExecutionResult com a state version de origem.

Modelos podem participar da avaliação quando necessário, mas não devem ser o único mecanismo de validação.

## Independência de executor

O mesmo lifecycle deve poder utilizar executores diferentes sem alterar a semântica do processo.

```text
StageInstance
  -> ContextNeed
  -> ContextView
  -> ExecutionContextEnvelope
  -> Codex | Copilot | Gemini | OpenCode | Agent | Skill | Script | Automation
```

Adapters e bindings traduzem contratos governados para a superfície específica de cada executor ou capacidade.

## UX Integration

Cada ambiente de IA pode possuir uma integração UX própria — agente, skill, comando ou mecanismo equivalente — para facilitar o uso do AgentsOrch naquele host.

Essa integração pode:

- interpretar a intenção do usuário;
- localizar ou sugerir o lifecycle apropriado;
- coletar parâmetros necessários;
- configurar corretamente a execução do runtime;
- localizar agentes, skills, scripts ou automações existentes que possam ser reaproveitados;
- auxiliar a configuração do próprio AgentsOrch através de capabilities governadas, incluindo ArtifactContracts e ArtifactRenderProfiles;
- explicar plano, gates, riscos e estado da demanda.

A UX Integration não é o runtime e não mantém um lifecycle, estado, policy ou configuração canônica paralelos. Ela traduz a experiência do host para os contratos/capabilities do AgentsOrch.

Uma skill/agente especializado em configuração de artifacts pode existir como `CapabilityBinding` reutilizável. Isso não transforma a UX Integration em proprietária da configuração nem cria uma nova primitiva central.

## Reaproveitamento de capacidades existentes

AgentsOrch deve reutilizar capacidades organizacionais já existentes quando elas puderem ser governadas por contrato, incluindo, por exemplo:

- scripts de repositório;
- automações de CI/CD;
- skills;
- custom agents;
- comandos;
- ferramentas MCP;
- build/test tooling;
- automações de release;
- capabilities de configuração/renderização/publicação de artifacts.

O AgentsOrch governa o uso dessas capacidades; não precisa reimplementá-las.

## O que AgentsOrch não é

AgentsOrch não é:

- um modelo;
- um coding agent;
- um framework que exige agentes para funcionar;
- uma coleção de personas;
- um RAG;
- um wrapper de Solr;
- um Graph DB;
- um substituto de Jira, Confluence, GitHub ou ferramentas equivalentes;
- um CI/CD;
- um gerenciador universal de prompts;
- um workflow engine genérico;
- uma tentativa de recriar todas as ferramentas de engenharia.

Essas capacidades podem ser integradas ao produto quando servirem a um lifecycle governado.

## Princípios

### State over transcript

A história operacional da demanda pertence ao estado governado, não ao transcript de um agente.

### Sources remain authoritative

Índices, resumos, artifacts derivados e ContextViews são projeções governadas. As fontes originais continuam identificáveis e preservam sua autoridade.

### Context is need-driven

Cada execução recebe o contexto necessário à sua responsabilidade, não um dump indiscriminado do conhecimento disponível.

### Handoff over rediscovery

Conhecimento já produzido e aprovado deve ser reutilizado antes de iniciar nova descoberta.

### Profiles are not agents

Perfis descrevem responsabilidades, necessidades e políticas de contexto; não impõem uma implementação específica de agente.

### Lifecycle is configuration

O runtime não deve hardcodar o processo de engenharia da organização.

### Executors are replaceable

A inteligência e a ferramenta de execução podem mudar sem redefinir a semântica do lifecycle.

### Policies are runtime-owned

O executor não decide sozinho suas fronteiras de execução, contexto ou transição.

### Artifacts are first-class

Resultados relevantes precisam sobreviver ao executor e ser reutilizáveis, versionáveis e auditáveis.

### Artifact semantics over formatting

Conteúdo governado e apresentação humana são responsabilidades diferentes. Formatação pode variar sem duplicar ou alterar a semântica canônica do Artifact.

### Governance must be observable

O sistema deve permitir explicar o que aconteceu, por que aconteceu, com qual contexto, usando quais fontes, sob qual versão, qual capacidade produziu o resultado e qual gate permitiu a transição.

## Forma curta

**AgentsOrch transforma ciclos de engenharia em workflows governados de estado, contexto, artefatos e execução, permitindo que diferentes IAs e automações trabalhem segundo o processo da organização.**
