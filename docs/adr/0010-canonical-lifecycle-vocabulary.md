# ADR 0010: Vocabulário canônico do lifecycle governado

## Status

Accepted.

## Contexto

A Product Thesis v2 posiciona o AgentsOrch como runtime governado para ciclos de engenharia configuráveis. Para que os próximos contratos não misturem processo, papel, artifact, contexto, estado, apresentação e mecanismo de execução, o produto precisa de um vocabulário canônico antes de definir schemas implementáveis.

O histórico do produto usou termos como flow, agent, profile, pack e execution em sentidos que parcialmente se sobrepunham. O recorte context-first já removeu Agent Registry como requisito do bootstrap, mas o lifecycle completo precisa tornar essas fronteiras explícitas.

## Decisão

O documento `docs/canonical-vocabulary.md` é a referência normativa de termos do produto.

As distinções abaixo são obrigatórias:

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

### Product Breakdown

`ProductBreakdown` é um Artifact organizacional quando o lifecycle configurado o utilizar. Não é RoleProfile nem StageDefinition canônico.

### BDD e ImplementationUnitContext

`BddSpecification` é Artifact first-class e pode ser compartilhada entre Developer e QA. O `ImplementationUnitContext` pode referenciá-la, mas não deve incorporá-la obrigatoriamente como conteúdo interno.

`ImplementationUnitContext` substitui `RepositoryImplementationContext` como termo canônico. Um `ImplementationUnit` pode ser serviço, frontend, library, integração, API, job, componente de infraestrutura ou um repositório inteiro quando este for de fato a fronteira correta.

BDD e DDD permanecem conceitos distintos e complementares.

### Artifact validation

`ArtifactContract` pode ser validado por schemas, scripts, regras semânticas, evidence requirements e policies. Falhas devem gerar `ValidationReport` estruturado e correções bounded por policy, evitando loops ilimitados de repetição do executor.

### Artifact presentation

A semântica do Artifact é separada de sua apresentação e publicação.

- `ArtifactRenderProfile` define, de forma declarativa e versionada, como um Artifact é apresentado para determinado formato/audiência;
- `ArtifactRenderer` executa a renderização como Capability/CapabilityBinding;
- `ArtifactPublication` registra a publicação da representação em um destino externo.

Tabelas, listas, headings, wiki conventions e layout pertencem ao RenderProfile quando forem apresentação. Conteúdo como OpenAPI, Gherkin, BPMN ou C4 pode permanecer semântico quando representar um modelo governado, não apenas layout.

Renderizar/publicar não cria nova Artifact revision se o conteúdo canônico não mudou.

### Artifact configuration and UX

Configurar ArtifactContracts, ArtifactRenderProfiles, previews ou publication behavior é capability governada do AgentsOrch.

A UXIntegration pode expor essa configuração através de Codex Skill, Copilot Agent, Gemini integration, CLI ou outra superfície. Um agente/skill especializado de configuração pode existir como `CapabilityBinding`, mas não se torna proprietário da configuração nem nova primitiva central.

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
- Technical Design pode fan-out por ImplementationUnit sem assumir um repositório como unidade universal;
- BDD pode orientar implementação e validação QA usando o mesmo artifact;
- apresentação documental pode variar por organização/audiência sem duplicar a semântica canônica;
- participação humana entra no estado com provenance e sem depender de transcript;
- validação de artifact pode ser determinística e auditable;
- capabilities existentes podem ser reaproveitadas por binding;
- UX agents/skills podem auxiliar configuração sem possuir state/configuração paralelos.

## Regra central

> AgentsOrch governa a evolução da Demand. Modelos e executores realizam trabalho dentro dessa evolução.
