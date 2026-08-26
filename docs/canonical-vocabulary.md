# Vocabulário Canônico do AgentsOrch

Este documento define os termos canônicos usados pela arquitetura e pelo runtime do AgentsOrch. O objetivo é evitar que processo, papel, artifact, estado, contexto e execução sejam tratados como conceitos equivalentes.

## Demand

Unidade de trabalho governada pelo AgentsOrch. Representa aquilo que precisa atravessar um lifecycle e pode ser originada por RG, Jira/Azure Boards, GitHub Issue, incidente, pedido manual, documento ou integração externa.

`Demand` não é prompt, RG, plano, estado ou artifact produzido durante o lifecycle. Um RG pode originar ou alimentar uma Demand, mas `RG != Demand`.

## LifecycleDefinition

Contrato declarativo que descreve como uma categoria de Demand pode evoluir. Pode definir stages, transitions, gates, loops, conditions, fan-out, joins e terminal states.

O lifecycle pertence à organização/configuração. O runtime conhece sua semântica de execução, mas não impõe um SDLC organizacional único.

`LifecycleDefinition` não é agente, prompt, pipeline de shell ou código organizacional hardcoded.

## LifecycleInstance

Execução de uma versão específica de `LifecycleDefinition` para uma Demand. A Demand permanece vinculada à versão do lifecycle com a qual iniciou, salvo migração governada explícita.

## StageDefinition

Fase governável do lifecycle. Responde ao que precisa acontecer em determinado ponto para que a Demand possa avançar.

Um stage pode referenciar profile/role, inputs, artifacts esperados, gates, permissions, transition rules, execution policy e comportamento diante de gaps.

`StageDefinition != RoleProfile`.

## StageInstance

Ocorrência concreta de um `StageDefinition` dentro de uma `LifecycleInstance`. Permite fan-out e trabalho paralelo sem criar novos tipos de stage.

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
- `TechnicalDiscovery`;
- `ImplementationUnitContext`;
- `ImplementationResult`;
- `QAAssessment`.

`ProductBreakdown` é Artifact. Não é StageDefinition nem RoleProfile.

## SourceArtifact

Artifact originado fora do AgentsOrch e utilizado como entrada governada. Preserva source, revision, checksum e provenance. Extrações estruturadas derivadas não substituem silenciosamente a fonte original.

## ArtifactContract

Definição declarativa e versionada da estrutura, semântica, provenance, relações e critérios de validade de um tipo de Artifact.

`ArtifactContract = definição`; `Artifact = instância`.

## ValidationReport

Relatório estruturado e first-class da validação de um Artifact, usado para explicar violações e orientar correções bounded por policy.

## ArtifactRenderProfile

Definição declarativa e versionada de como um Artifact canônico é apresentado para determinado formato, audiência ou convenção organizacional. Pode definir headings, tabelas, listas, ordem de seções, wiki conventions e outras decisões de apresentação sem contaminar o payload semântico.

## ArtifactRenderer

Capability que transforma um Artifact usando um `ArtifactRenderProfile` em uma representação concreta, como Markdown, HTML, DOCX ou wiki representation.

## ArtifactPublication

Registro first-class da publicação de uma representação de Artifact em destino externo. Preserva artifact/render profile/renderer refs, destino, checksum e status de publicação sem alterar o conteúdo canônico do Artifact.

## BddSpecification

Artifact first-class que descreve comportamentos esperados de forma verificável, podendo usar cenários Given/When/Then ou representação equivalente.

Pode ser consumida por Developer e QA e referenciada por `ImplementationUnitContext`.

## TechnicalDiscovery

Artifact técnico governado que registra quais fronteiras de implementação foram identificadas, por que são afetadas e como se relacionam. Pode sustentar a criação de `ImplementationUnit[]` e o fan-out posterior de Implementation Design.

`TechnicalDiscovery` não é o mesmo que `ImplementationUnitContext`: o primeiro identifica e relaciona unidades; o segundo prepara uma unidade específica para implementação.

## ImplementationUnit

Entidade operacional first-class que representa uma fronteira concreta de implementação identificada durante o lifecycle. Pode ser serviço, frontend, library, integração, BFF, API, job, infra component ou um repository inteiro quando apropriado.

## ImplementationUnitContext

Artifact técnico governado associado a uma `ImplementationUnit`, contendo o contexto necessário para sua implementação: objective, change targets, contracts, patterns, dependencies, tests, constraints, risks, evidence e referências correlatas.

Substitui `RepositoryImplementationContext` como termo canônico porque repository não é assumido como unidade universal de implementação.

## CanonicalDemandState

Projeção operacional, versionada e reproduzível da situação governada corrente de uma Demand, derivada de domain events.

Pode referenciar lifecycle/stage instances, implementation units, artifacts, decisions, approvals, gaps, blockers, pending actions, evidence e executions sem incorporar integralmente seus conteúdos.

`state_schema_version` e `state_version` são distintos.

## Evidence

Informação com origem identificável usada para sustentar fatos, contexto, decisões, artifacts ou gates. Evidence não significa verdade automaticamente; authority, trust, relevance, conflicts e provenance continuam governados pelo Resolver/policy.

## ContextNeed

Descrição runtime, provider-independent e verificável do conhecimento ainda necessário para executar corretamente um trabalho específico.

É derivada do lifecycle/stage, RoleProfile, ArtifactContract, CanonicalDemandState e gaps, descontando conhecimento já suficiente.

`ContextNeed` representa knowledge delta, não query, provider ou resultado de busca.

## ContextView

Projeção governada do conhecimento efetivamente entregue a um consumidor após resolução e projeção dos ContextNeeds aplicáveis.

Princípio: `ContextNeed` pergunta; `ContextView` responde.

## HumanInput

Informação fornecida por uma pessoa para satisfazer um gap ou ContextNeed, preservando provenance e policies.

## Decision

Escolha governada entre alternativas relevantes. Não equivale a HumanInput nem Approval.

## Approval

Autorização explícita para aceitar um artifact, stage, solução, release ou outra unidade governável.

## PendingAction

Ação pendente necessária para permitir continuação operacional, como `human_input`, `human_decision`, `human_approval` ou ação externa.

## Gap

Necessidade explicitamente identificada de conhecimento, contexto ou contrato que compromete a continuação adequada do trabalho.

## Blocker

Motivo estruturado que impede temporariamente a continuação de uma StageInstance ou transition.

`Gap != Blocker`.

## ExecutionContextEnvelope

Contrato imutável, executor-independent e auditável de uma `Execution`
lifecycle-native. Reúne objective, scope, governed input refs, ContextView,
effective permissions/constraints, authorized capabilities, expected outputs,
completion criteria, gap protocol e provenance.

```text
ContextView
= o que precisa ser conhecido

ExecutionContextEnvelope
= o que precisa ser conhecido
+ o que precisa ser feito
+ sobre qual escopo
+ sob quais permissões/restrições
+ o que pode ser solicitado
+ o que deve ser entregue
```

O envelope não transfere autoridade de lifecycle ou CanonicalDemandState ao executor.

## ExecutionPolicy

Definição organizacional que governa como o runtime pode selecionar o mecanismo concreto para executar trabalho de um StageDefinition sem acoplar a semântica do lifecycle a um vendor, modelo ou agente específico.

Uma ExecutionPolicy pode expressar:

- binding obrigatório;
- binding preferido com fallbacks explicitamente permitidos;
- seleção baseada em capabilities entre bindings permitidos.

Exemplos de bindings concretos podem incluir Codex, Copilot CLI, Gemini CLI, custom agent, skill, script, pipeline ou automação, mas esses mecanismos não se tornam semântica do StageDefinition.

`ExecutionPolicy` define restrições/preferências de seleção.
`ExecutionContextEnvelope` define o contrato de uma Execution lifecycle-native
concreta.

```text
StageDefinition
  -> ExecutionPolicy
       -> selection constraints/preferences

Stage + State + Context
  -> ExecutionContextEnvelope

ExecutionContextEnvelope + selected binding
  -> Invocation
```

Internal Inference pode usar a mesma resolução governada de binding/policy para
originar uma `Execution`, mas seu contrato pre-execution é `InferenceRequest` e
seu resultado normalizado é `InferenceResult`.

## Executor

Mecanismo que efetivamente realiza uma execução, como Codex CLI, GitHub Copilot CLI, Gemini CLI, OpenCode, script ou outro runtime futuro.

## Adapter

Componente que traduz contratos do AgentsOrch para a superfície concreta de um Executor e normaliza sua saída de volta para o runtime.

## ExecutionResult

Resultado bruto normalizado de uma `Execution` lifecycle-native. Não se torna
automaticamente estado canônico ou Artifact aprovado.

## InferenceRequest

Solicitação imutável, bounded e provider/vendor-neutral para Internal Inference
não-lifecycle. Pode declarar objetivo, caller, referências de
causation/correlation, inputs governados ou conteúdo bounded, schema/version de
saída esperado, limites, seleção configurada e requisitos/restrições de
permissão.

`InferenceRequest` pode originar uma `Execution` pelo runtime de Execution
existente, mas não é `PlanStep` e nunca substitui `ExecutionContextEnvelope`
para trabalho lifecycle-native.

O effective permission profile de uma Internal Inference não pertence ao
`InferenceRequest`. Ele resulta da resolução governada de policy/binding antes
da invocation e deve ser auditável na Execution/Receipt.

## InferenceResult

Resultado normalizado de uma `Execution` de Internal Inference. É separado de
raw stdout/stderr, final_message, streams do adapter e do resultado semântico do
caller.

`InferenceResult` nunca substitui `ExecutionResult` para trabalho
lifecycle-native. Um `InferenceResult` só pode virar proposal aceita depois de
bounded output, schema/version parsing, parse validation, schema validation,
policy validation e provenance validation.

## Gate

Regra governada que determina se determinado state/result/artifact permite uma transition.

## Transition

Mudança governada entre stages/estados do lifecycle, preservando causa e resultado que a autorizou.

## Handoff

Transferência governada de responsabilidade e conhecimento entre trabalhos ou stages. Handoff não é transcript.

## Capability

Função semântica que pode ser realizada dentro do processo, como `inspect-repository`, `run-tests`, `generate-functional-spec`, `validate-openapi` ou `deploy`.

## CapabilityBinding

Ligação entre uma Capability requerida e uma implementação disponível, como script, skill, custom agent, command, pipeline ou automação.

## UXIntegration

Integração específica do host/coder usada pelo usuário para interagir com AgentsOrch. Pode ser Codex Skill, Copilot Agent, Gemini integration, CLI, IDE command ou chat integration.

Pode interpretar pedido, ajudar na configuração, selecionar lifecycle, coletar parâmetros, consultar capabilities e facilitar configuração de ArtifactContracts/RenderProfiles através de capabilities governadas.

A UXIntegration não possui lifecycle, state ou policy paralelos.

## Run e Execution

`Run` é uma tentativa governada de fazer a Demand avançar dentro do lifecycle e pode envolver vários stages, executions e gates.

`Demand` é o aggregate persistente e a chave do event stream. `Run` é uma sessão/tentativa correlacionada por `run_id`; terminar uma Run não encerra nem recria automaticamente a Demand.

`Execution` é uma chamada concreta a um Executor ou CapabilityBinding. Cada Execution pode possuir seu próprio `ExecutionContextEnvelope`.

Para trabalho lifecycle-native, a fronteira canônica permanece:

```text
ExecutionContextEnvelope
  -> Execution
  -> ExecutionResult
```

Para Internal Inference não-lifecycle, conforme ADR 0028, a fronteira é:

```text
InferenceRequest
  -> Execution
  -> InferenceResult
```

Ambas reutilizam a mesma identity/runtime/Receipt mechanics de `Execution`.
`InferenceRequest` não cria aggregate, scheduler, lifecycle, Stage, gate,
transition, Artifact approval, mutação direta de `CanonicalDemandState` ou event
stream paralelo.

## Event

Registro append-only de algo que aconteceu e que sustenta causalidade, auditoria e replay.

## Receipt

Prova normalizada pós-execution. Pode registrar envelope checksum, executor, model, options, state/context provenance, timestamps e result metadata.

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
Artifact != ArtifactRenderProfile
ArtifactRenderProfile != ArtifactRenderer
ArtifactRenderer != ArtifactPublication
Artifact != CanonicalDemandState
TechnicalDiscovery != ImplementationUnitContext
BddSpecification != ImplementationUnitContext
ContextNeed != ContextQuery
ContextNeed != Provider
ContextNeed != ContextView
ContextNeed != HumanInput
ContextView != ExecutionContextEnvelope
ExecutionPolicy != ExecutionContextEnvelope
ExecutionPolicy != CapabilityBinding
ExecutionPolicy != Executor
InferenceRequest != PlanStep
InferenceRequest != ExecutionContextEnvelope
InferenceResult != ExecutionResult
CompletionCriteria != Gate
Capability != CapabilityBinding
CapabilityGrant != CapabilityBinding
HumanInput != Decision
Decision != Approval
Gap != Blocker
Executor != Adapter
ExecutionResult != Approved Artifact
Gate != Executor
Handoff != Transcript
UXIntegration != Runtime
```

## Regra central

> AgentsOrch governa a evolução da Demand. Modelos e executores realizam trabalho dentro dessa evolução.
