# Vocabulário Canônico do AgentsOrch

Este documento define os termos canônicos usados pela arquitetura e pelo runtime do AgentsOrch. O objetivo é evitar que processo, papel, artifact, estado, contexto, apresentação e execução sejam tratados como conceitos equivalentes.

## Demand

Unidade de trabalho governada pelo AgentsOrch. Representa aquilo que precisa atravessar um lifecycle e pode ser originada por RG, Jira/Azure Boards, GitHub Issue, incidente, pedido manual, documento ou integração externa.

`Demand` não é prompt, RG, plano, estado ou artifact produzido durante o lifecycle. Um RG pode originar ou alimentar uma Demand, mas `RG != Demand`.

## LifecycleDefinition

Contrato declarativo que descreve como uma categoria de Demand pode evoluir. Pode definir stages, transitions, gates, loops, conditions, fan-out, joins e terminal states.

O lifecycle pertence à organização/configuração. O runtime conhece sua semântica de execução, mas não impõe um SDLC organizacional único.

`LifecycleDefinition` não é agente, prompt, pipeline de shell ou código organizacional hardcoded.

## LifecycleInstance

Execução de uma versão específica de `LifecycleDefinition` para uma Demand concreta.

Uma Demand permanece vinculada à versão de lifecycle com a qual iniciou, salvo migração governada explícita.

## StageDefinition

Fase governável do lifecycle. Responde ao que precisa acontecer em determinado ponto para que a Demand possa avançar.

Um stage pode referenciar profile/role, inputs, artifacts esperados, gates, permissions, transition rules e comportamento diante de gaps.

`StageDefinition != RoleProfile`.

## StageInstance

Ocorrência concreta de um `StageDefinition` em uma `LifecycleInstance`.

Permite fan-out e paralelismo sem criar novos tipos de stage para cada unidade de trabalho concreta.

## RoleProfile

Definição declarativa de como uma função participa do processo. Pode descrever purpose, responsibilities, knowledge preferences, authority preferences, default permissions, context behavior, capabilities permitidas e generic execution guidance.

`RoleProfile` descreve uma função, não sua implementação.

```text
RoleProfile != Agent
RoleProfile != Executor
RoleProfile != StageDefinition
```

## Artifact

Produto persistente e versionável gerado ou consumido ao longo do lifecycle.

Exemplos:

- `RequirementGathering`;
- `ProductBreakdown`;
- `HighLevelSolution`;
- `FunctionalSpecification`;
- `BddSpecification`;
- `ImplementationUnitContext`;
- `ImplementationResult`;
- `QAAssessment`.

`ProductBreakdown` é Artifact. Não é StageDefinition nem RoleProfile.

Artifacts podem possuir status como `proposed`, `validated`, `approved`, `superseded` e `rejected`, além de version, producer, source state, evidence refs, decisions, relations e checksum.

## SourceArtifact

Artifact originado fora do AgentsOrch e utilizado como entrada governada.

Exemplo: um `RG.docx` pode ser registrado como `SourceArtifact` do tipo `RequirementGathering`, preservando source, revision, checksum e provenance.

Esta distinção é semântica e não exige herança de classes:

```text
Artifact
├── SourceArtifact
│   └── RequirementGathering / RG
└── ProducedArtifact
    ├── ProductBreakdown
    ├── HighLevelSolution
    ├── FunctionalSpecification
    └── ...
```

## ArtifactContract

Definição declarativa, versionada e executor-independent da estrutura, semântica, provenance, relações e critérios de validade de um tipo de Artifact.

`ArtifactContract = definição`; `Artifact = instância`.

O contrato pode ser validado deterministicamente por schema, scripts, regras semânticas, evidence requirements ou policies.

Quando um artifact não aderir ao contrato, o runtime deve produzir um `ValidationReport` estruturado e pode solicitar uma correção limitada e governada. Não deve usar loops ilimitados de “faça novamente”.

Exemplo conceitual:

```text
Artifact v1
  ↓
Artifact Validator
  ↓
INVALID
  ↓
ValidationReport
  ↓
correction attempt bounded by policy
  ↓
Artifact v2
```

`ArtifactContract` define semântica e validade. Não define layout visual, destino de publicação, executor, papel produtor ou transition.

## ValidationReport

Resultado estruturado da validação de um Artifact contra seu ArtifactContract e policies aplicáveis.

É first-class e separado do Artifact. Permite correção dirigida, auditoria e gates determinísticos.

## BddSpecification

Artifact first-class que descreve comportamentos esperados de forma verificável, podendo usar cenários Given/When/Then ou representação equivalente.

`BddSpecification` pode ser consumida por Developer para orientar implementação e testes automatizados e pelo QA para validar o comportamento entregue.

`BddSpecification != ImplementationUnitContext`.

O `ImplementationUnitContext` pode referenciar uma ou mais `BddSpecification` sem incorporar seu conteúdo integral.

BDD e DDD são dimensões distintas. DDD pode fornecer ubiquitous language, bounded contexts, aggregates, entities, value objects e invariants; BDD descreve comportamento observável. Eles podem ser usados conjuntamente.

## ImplementationUnit

Unidade concreta de mudança/implementação identificada durante o lifecycle.

Pode representar, conforme o domínio organizacional:

- backend service;
- frontend;
- library;
- integration;
- BFF;
- API;
- job;
- infrastructure component;
- repositório inteiro, quando este for de fato a unidade apropriada.

`ImplementationUnit` evita assumir que `repository == unidade de implementação`.

Pode preservar repository/location, component, stack, ownership, target revision e dependencies quando aplicável.

## ImplementationUnitContext

Artifact técnico governado que contém o contexto necessário para implementar uma `ImplementationUnit` específica.

É o termo canônico que substitui `RepositoryImplementationContext`.

Pode conter ou referenciar:

- `implementation_unit_ref`;
- repository/location e target revision quando aplicável;
- objective;
- change targets;
- contracts;
- domain rules;
- patterns to follow;
- dependencies;
- `BddSpecification` refs;
- tests to create/update;
- constraints;
- risks;
- open questions;
- evidence refs.

Um Technical Design pode produzir múltiplos `ImplementationUnitContext` por fan-out.

## ArtifactRenderProfile

Definição declarativa e versionada de como o conteúdo canônico de determinado tipo de Artifact deve ser apresentado para um formato, audiência ou convenção organizacional.

Pode definir, por exemplo:

- ordem e títulos de seções;
- prose, listas e passos ordenados;
- tabelas e suas colunas;
- code blocks;
- callouts;
- apresentação de BDD/Gherkin;
- convenções wiki;
- links/referências;
- apresentação de diagramas quando esta for apenas uma questão visual;
- regras específicas de Markdown, HTML, DOCX, Confluence/wiki ou outro formato.

`ArtifactRenderProfile` não altera a semântica do Artifact e é versionado independentemente de `ArtifactContract` e `Artifact`.

A organização é proprietária de seus RenderProfiles; o core não hardcoda um padrão documental corporativo.

## ArtifactRenderer

Capability responsável por transformar um Artifact usando um `ArtifactRenderProfile` em uma representação concreta.

Pode usar implementação determinística, template, renderer customizado ou outro `CapabilityBinding` governado.

Renderizar o mesmo Artifact para Markdown, HTML, DOCX ou wiki não cria nova Artifact version.

`ArtifactRenderer != ArtifactRenderProfile`.

## ArtifactPublication

Registro governado da publicação de uma representação renderizada de Artifact em um destino externo.

Pode preservar artifact/render-profile/renderer refs, formato, destino, location, timestamps, checksum e resultado da publicação.

Exemplos de destino incluem repository docs, GitHub Wiki, Confluence ou outro sistema organizacional.

Publicação não altera o Artifact canônico.

## Artifact Configuration Capability

Capability governada usada para criar, refinar, validar ou visualizar configurações de Artifact do próprio AgentsOrch.

Exemplos semânticos:

- `configure-artifact-contract`;
- `configure-artifact-render-profile`;
- `preview-artifact-rendering`;
- `validate-artifact-configuration`;
- `publish-artifact`.

Uma UXIntegration pode expor essas capabilities por agente, skill, CLI ou outra superfície. A configuração continua pertencendo ao runtime/configuração versionada, não ao agente UX.

Um agente/skill especializado em configuração de artifacts é um `CapabilityBinding` reutilizável, não uma nova primitiva central.

## CanonicalDemandState

Estado operacional governado corrente da Demand. Representa onde a Demand está, o que já é conhecido/aprovado, o que ainda falta e o que aconteceu.

Pode conter ou referenciar lifecycle, stage instances, artifacts, decisions, evidence, gaps, blockers, relationships, gates, handoffs, executions e implementation units.

O state não precisa replicar integralmente o conteúdo das fontes ou artifacts; pode referenciá-los. Mudanças significativas produzem novas versões.

## Evidence

Informação com origem identificável usada para sustentar fatos, contexto, decisões, artifacts ou gates.

Evidence preserva provenance e pode carregar source, revision e checksum. Evidence não significa verdade automaticamente; authority, trust, relevance, conflicts e provenance continuam governados pelo Resolver/policy.

## ContextNeed

Descrição estruturada da informação necessária para que um trabalho específico possa ser executado adequadamente.

Conceitualmente:

```text
Demand State
+ Stage
+ RoleProfile
+ Expected Artifact
+ Known Gaps
- Knowledge already sufficient
= ContextNeed
```

`ContextNeed` descreve o que precisa ser conhecido ou descoberto. Não é o resultado da busca.

## HumanInput

Informação fornecida por uma pessoa para satisfazer um gap ou ContextNeed.

HumanInput deve preservar provenance, autor, timestamp, razão e necessidade relacionada. Ele pode entrar na resolução como fonte humana, mas não se torna verdade canônica sem passar pelas políticas aplicáveis.

Exemplos de contribuição humana devem permanecer distintos:

```text
HumanInput   -> fornece informação
Decision     -> escolhe entre alternativas
Approval     -> autoriza avanço ou aceite
```

## Decision

Escolha governada entre alternativas relevantes. Pode ser humana, determinada por policy/regra, ou proposta por um executor e posteriormente aprovada conforme o lifecycle.

Uma Decision deve preservar pergunta, alternativa selecionada, alternativas consideradas, rationale, autor/origem e evidence refs quando aplicável.

`Decision != Approval`.

## Approval

Autorização explícita para aceitar um artifact, stage, solução, release ou outra unidade governável.

Approval pode ser exigida por Gate e não deve ser confundida com Decision.

## Gap

Necessidade explicitamente identificada que impede ou compromete a continuação adequada do trabalho.

Exemplos: `functional_gap`, `architecture_gap`, `context_gap`, `evidence_gap`, `contract_gap`.

Um Gap deve registrar o que falta, por que é necessário, onde foi detectado e qual papel/stage/capability pode resolvê-lo.

`Gap` é first-class state e não deve existir apenas em texto livre de uma resposta de executor.

## Blocker

Motivo estruturado que impede temporariamente a continuação de um stage ou transition.

Exemplos:

- `context_gap`;
- `human_input_required`;
- `human_decision_required`;
- `human_approval_required`;
- `policy_violation`;
- `artifact_invalid`;
- `external_dependency`.

`Gap != Blocker`: um Gap descreve algo que falta; um Blocker descreve por que o fluxo não pode continuar naquele momento.

O modelo preferido não exige transformar cada caso em status global da Demand. Exemplo:

```text
Demand status: active
Stage status: blocked
Blocker: human_decision_required
```

## ContextView

Projeção governada do conhecimento efetivamente entregue a um consumidor.

```text
ContextNeed
  ↓
Resolver
  ↓
Evidence / State / Artifacts / HumanInput
  ↓
Projector
  ↓
ContextView
```

Princípio: `ContextNeed` pergunta; `ContextView` responde.

`CanonicalDemandState != ContextView`.

## ExecutionContextEnvelope

Contrato executor-independent entregue à unidade de execução. Agrega o contexto necessário e as regras de execução.

Pode conter demand, lifecycle/stage, role, objective, input artifacts, ContextView, permissions, policies, consumption rules, expected artifact/result, completion criteria, gap protocol e provenance.

```text
ContextView
= o que precisa ser conhecido

ExecutionContextEnvelope
= o que precisa ser conhecido
+ o que precisa ser feito
+ como o trabalho pode ser executado
+ o que precisa ser entregue
```

## Executor

Mecanismo que efetivamente realiza uma execução. Exemplos: Codex CLI, GitHub Copilot CLI, Gemini CLI, OpenCode, script ou outro runtime futuro.

O Executor não possui a semântica do lifecycle; ele recebe um contrato e executa trabalho.

## Adapter

Componente que traduz os contratos do AgentsOrch para a superfície concreta de um Executor e normaliza sua saída de volta para o runtime.

`Executor != Adapter`.

## ExecutionResult

Resultado bruto normalizado de uma execução. Pode conter status, outputs, arquivos alterados, testes executados, usage, erros e metadata do executor.

`ExecutionResult` não se torna automaticamente estado canônico ou Artifact aprovado. Ele pode originar propostas de Artifact, Evidence, Decision ou Gap, que passam pelas regras do runtime.

## Gate

Regra governada que determina se determinado state/result/artifact permite uma transition.

Gates podem usar schema, policy, evidence, coverage, scripts, testes, human approval, LLM evaluator ou combinações.

Saídas conceituais incluem `pass`, `fail`, `blocked` e `needs_revision`.

O Executor não decide sozinho se o lifecycle avançou.

## Transition

Mudança governada entre stages/estados do lifecycle. Toda transition deve preservar causa e resultado do Gate/condição que a autorizou.

## Handoff

Transferência governada de responsabilidade e conhecimento entre trabalhos ou stages.

Handoff não é transcript. Deve preferir artifact refs, state version, decisions, known gaps e evidence refs.

Princípio: `handoff over rediscovery`.

## Capability

Função semântica que pode ser realizada dentro do processo, como `inspect-repository`, `run-tests`, `generate-functional-spec`, `configure-artifact-render-profile`, `validate-openapi` ou `deploy`.

Capability descreve o que precisa ser feito, não quem fará.

## CapabilityBinding

Ligação entre uma Capability requerida e uma implementação disponível.

A implementação pode ser repo script, skill, custom agent, command, pipeline, automation ou outro mecanismo governado.

Este conceito permite reaproveitar capacidades existentes da organização sem transformar todas elas em primitivas hardcoded do core.

## UXIntegration

Integração específica do host/coder usada pelo usuário para interagir com AgentsOrch.

Pode ser Codex Skill, Copilot Agent, Gemini integration, CLI, IDE command ou chat integration.

Pode interpretar pedido, ajudar na configuração, selecionar lifecycle, coletar parâmetros, consultar capabilities, localizar agentes/skills/scripts/automações reaproveitáveis e explicar execução.

Também pode servir como UX para configurar o próprio AgentsOrch — por exemplo ArtifactContracts ou ArtifactRenderProfiles — desde que faça isso invocando capabilities governadas e versionadas do runtime.

Limite normativo:

```text
UXIntegration != Lifecycle owner
UXIntegration != CanonicalDemandState
UXIntegration != Policy engine
UXIntegration != Context Resolver
UXIntegration != Artifact configuration owner
```

A UXIntegration é interface/facilitador; lifecycle, state, context, policies e configuração canônica permanecem no runtime.

## Run e Execution

`Run` é uma tentativa governada de fazer a Demand avançar dentro do lifecycle e pode envolver vários stages, executions e gates.

`Execution` é uma chamada concreta a um Executor ou CapabilityBinding.

```text
Run
├── Execution A
├── Gate
├── Execution B
└── Gate
```

## Event

Registro append-only de algo que aconteceu. Exemplos: `artifact_proposed`, `artifact_approved`, `gap_detected`, `gate_passed`, `stage_transitioned`, `execution_started`, `execution_completed`.

Events preservam causalidade e sustentam auditoria/replay.

## Receipt

Prova normalizada de como uma Execution ocorreu. Pode registrar executor, model, options, state version, ContextView checksum, Envelope checksum, timestamps, result e policy.

Receipt é auditoria da execução, não conhecimento da Demand.

# Relações canônicas

```text
Demand != SourceArtifact
LifecycleDefinition != LifecycleInstance
LifecycleDefinition != Pipeline
StageDefinition != StageInstance
StageDefinition != RoleProfile
RoleProfile != Agent
RoleProfile != Executor
ArtifactContract != Artifact
ArtifactContract != ArtifactRenderProfile
Artifact != CanonicalDemandState
BddSpecification != ImplementationUnitContext
ImplementationUnit != Repository
ImplementationUnit != ImplementationUnitContext
ContextNeed != ContextView
ContextNeed != HumanInput
ContextView != ExecutionContextEnvelope
HumanInput != Decision
Decision != Approval
Gap != Blocker
Executor != Adapter
ExecutionResult != Approved Artifact
Gate != Executor
Handoff != Transcript
Capability != CapabilityBinding
ArtifactRenderProfile != ArtifactRenderer
ArtifactRenderer != ArtifactPublication
UXIntegration != Runtime
UXIntegration != Artifact configuration owner
```

## Regra central

> AgentsOrch governa a evolução da Demand. Modelos e executores realizam trabalho dentro dessa evolução.
