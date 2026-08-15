# ADR 0010: Vocabulário canônico do lifecycle governado

## Status

Accepted.

## Contexto

A Product Thesis v2 posiciona o AgentsOrch como runtime governado para ciclos de engenharia configuráveis. Para que os próximos contratos não misturem processo, papel, artifact, contexto, estado e mecanismo de execução, o produto precisa de um vocabulário canônico antes de definir `LifecycleDefinition`, profiles v2 e schemas de artifacts.

O histórico do produto usou termos como flow, agent, profile, pack e execution em sentidos que parcialmente se sobrepunham. O recorte context-first já removeu Agent Registry como requisito do bootstrap, mas o lifecycle completo precisa tornar essas fronteiras explícitas.

## Decisão

O documento `docs/canonical-vocabulary.md` é a referência normativa de termos do produto.

As distinções abaixo são obrigatórias:

```text
Demand != SourceArtifact
LifecycleDefinition != Pipeline
StageDefinition != RoleProfile
RoleProfile != Agent
RoleProfile != Executor
ArtifactContract != Artifact
Artifact != CanonicalDemandState
BddSpecification != RepositoryImplementationContext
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
UXIntegration != Runtime
```

### Product Breakdown

`ProductBreakdown` é um Artifact organizacional quando o lifecycle configurado o utilizar. Não é RoleProfile nem StageDefinition canônico.

### BDD

`BddSpecification` é Artifact first-class e pode ser compartilhada entre Developer e QA. O `RepositoryImplementationContext` pode referenciá-la, mas não deve incorporá-la obrigatoriamente como conteúdo interno.

BDD e DDD permanecem conceitos distintos e complementares.

### Artifact validation

`ArtifactContract` pode ser validado por schemas, scripts, regras semânticas, evidence requirements e policies. Falhas devem gerar `ValidationReport` estruturado e correções bounded por policy, evitando loops ilimitados de repetição do executor.

### Human participation

Contribuições humanas são first-class e semanticamente distintas:

- `HumanInput`: fornece informação;
- `Decision`: escolhe entre alternativas;
- `Approval`: autoriza aceite ou avanço.

Quando uma necessidade humana bloquear o fluxo, o modelo preferido é manter a Demand ativa, marcar o stage como `blocked` e registrar um `Blocker`, por exemplo `human_input_required`, `human_decision_required` ou `human_approval_required`, em vez de multiplicar estados globais da Demand.

`HumanInput` pode satisfazer um `ContextNeed`, desde que provenance e policies sejam preservadas.

### Capability reuse

`Capability` descreve semanticamente uma função necessária. `CapabilityBinding` resolve essa função para implementação existente, que pode ser script, skill, custom agent, command, pipeline ou automação.

Isso permite que a UX Integration ajude a localizar e reaproveitar capacidades existentes sem tornar essas implementações conceitos hardcoded do core.

## Consequências

- lifecycle, stage, role e artifact podem evoluir sem ambiguidade conceitual;
- profiles permanecem independentes de agentes e executores;
- artifacts podem ser usados como handoff durável entre papéis;
- BDD pode orientar implementação e validação QA usando o mesmo artifact;
- participação humana entra no estado com provenance e sem depender de transcript;
- validação de artifact pode ser determinística e auditable;
- capabilities existentes podem ser reaproveitadas por binding;
- o próximo contrato a ser refinado é `LifecycleDefinition`.

## Regra central

> AgentsOrch governa a evolução da Demand. Modelos e executores realizam trabalho dentro dessa evolução.
