# ADR 0019 — new-project-v1 Slice 01: Entry + Solution Definition

## Status

Accepted

## Context

A fundação conceitual do AgentsOrch já definiu Demand, LifecycleDefinition, StageDefinition/StageInstance, RoleProfile, ArtifactContract, CanonicalDemandState, ContextNeed, ExecutionContextEnvelope, GateDefinition/GateEvaluation, bounded loops, Engineering Harness e ExecutionPolicy.

O próximo passo precisa deixar de adicionar primitives e provar essas abstrações em um primeiro slice executável do lifecycle `new-project-v1`.

O processo organizacional real parte de um Requirement Gathering original, normalmente em DOCX/PDF ou fonte equivalente, e precisa amadurecer essa demanda até uma definição de solução suficientemente governada para permitir Functional Design.

Durante o refinamento do Slice 01, também foi necessário explicitar uma fronteira arquitetural essencial: usar artifacts realistas para provar o runtime não pode transformar `RequirementGathering`, `ProductBreakdown`, `HighLevelSolution` ou qualquer outro artifact do lifecycle de referência em schema universal hardcoded do AgentsOrch.

Different organizations may use different source artifacts, decomposition models, architecture artifacts, naming conventions, schemas, approval requirements and publication formats. Therefore, concrete artifact vocabulary and schemas belong to organization configuration, while generic Artifact mechanics remain core runtime semantics.

## Decision

O primeiro slice executável de `new-project-v1` será **Entry + Solution Definition** e será entregue como parte de um **reference organization pack**, não como processo universal hardcoded do core.

### Reference organization pack boundary

A separação normativa é:

```text
AgentsOrch Runtime
        +
Organization Configuration
        =
Executable engineering process
```

Organization Configuration pode conter:

- LifecycleDefinitions;
- RoleProfiles;
- ArtifactContracts;
- ArtifactRenderProfiles;
- GateDefinitions;
- ExecutionPolicies;
- CapabilityBindings;
- organization/lifecycle/stage policies.

Artifact mechanics pertencem ao core. Concrete ArtifactContracts, schemas, semantic rules, lifecycle usage, approvals and render/publication choices pertencem à configuração da organização.

O `new-project-v1` e seus artifacts formam uma configuração de referência usada para provar um lifecycle realista. Eles não são obrigatórios para outros lifecycles ou organizações.

### Core responsibilities for artifacts

O core entende mechanics genéricas como:

- Artifact e SourceArtifact envelopes;
- ArtifactContract resolution/versioning;
- schema and semantic validation;
- provenance and ArtifactRelations;
- immutable artifact versions;
- ArtifactRenderProfile/Renderer/Publication mechanics;
- ContextNeed derivation from configured requirements;
- lifecycle input/output references to ArtifactContracts.

O core não exige classes/schemas hardcoded para `RequirementGathering`, `ProductBreakdown`, `HighLevelSolution`, `FunctionalSpecification`, `BddSpecification`, `TechnicalDiscovery`, `ImplementationUnitContext`, `ImplementationResult`, `QAAssessment`, `DeliveryReadiness` ou artifacts organizacionais equivalentes.

### Organization responsibilities for artifacts

A organização decide:

- quais artifact types existem;
- IDs e versions;
- schemas e required fields;
- deterministic semantic rules;
- provenance/relations obrigatórias;
- quais stages consomem/produzem cada contract;
- quais RenderProfiles são usados;
- quais approvals/gates/publications aplicam-se.

### Entry validation

Entry validation é uma pré-condição de admissão do lifecycle e não um StageDefinition.

Para iniciar `new-project@1`, o reference pack exige uma Demand governável e um `RequirementGathering` original como `SourceArtifact`, preservando source reference, checksum, provenance e media type configurado.

Isso é configuração do `new-project-v1`; outro lifecycle pode iniciar por JiraEpic, RFC, BusinessCase, BugReport, IncidentRecord ou múltiplos SourceArtifacts sem alterar runtime semantics.

A admissão não tenta provar completude semântica do RG; ambiguidades de conteúdo são tratadas posteriormente por ContextNeed/HumanInput/gaps/policies.

### RequirementGathering SourceArtifact

O RG original continua autoritativo e não é substituído silenciosamente por extrações ou resumos.

Uma `RequirementGatheringExtract` pode ser produzida como Artifact derivado opcional por capability de extração. Toda extração deve preservar `derived_from` e provenance suficiente para voltar à fonte original.

A própria `RequirementGatheringExtract`, quando usada, é ArtifactContract do organization pack, não primitive universal.

### Solution Definition

O primeiro StageInstance real é `solution-definition`.

Seu objetivo no reference pack é produzir:

- `ProductBreakdown`;
- `HighLevelSolution`.

Esses nomes e seus schemas pertencem ao pack organizacional. Outra organização pode substituir, renomear, adicionar ou remover esses artifacts sem alterar as mechanics do runtime.

O Stage usa RoleProfile `solution-architect` no `new-project-v1`, sem transformar colaboração de PO/Functional/arquitetura em uma persona composta obrigatória. Contribuições humanas continuam entrando por SourceArtifact, HumanInput, Decision e Approval.

### ExecutionPolicy

`solution-definition` referencia uma ExecutionPolicy organization-owned. A policy pode exigir binding específico, definir preferred+fallback ou permitir seleção capability-based entre bindings explicitamente autorizados.

Binding obrigatório indisponível bloqueia a execução. Fallback só ocorre quando permitido pela policy.

### ProductBreakdown

No reference pack, `ProductBreakdown` representa decomposição semântica da demanda e deve possuir breakdown items com identidades estáveis e traceability ao RG.

Detalhes como repository/class/method/table/path não pertencem a esse Artifact no reference lifecycle.

O payload/schema exato continua organization-owned.

### HighLevelSolution

No reference pack, `HighLevelSolution` representa solução arquitetural de alto nível e deve preservar relações com requirements/ProductBreakdown, constraints, decisions, risks, integrations, assessments e evidence quando aplicável.

Assessments organizacionais como DAS/C1/C2 podem ser exigidos por configuration/ArtifactContract/Stage policy, mas não são hardcoded no runtime.

O payload/schema exato continua organization-owned.

### Technical artifact boundary carried forward

`ImplementationUnit` permanece entidade operacional do runtime porque fan-out e scoped transitions exigem um scope concreto.

`ImplementationUnitContext`, porém, é ArtifactContract organization-owned associado a uma ImplementationUnit. O nome pode permanecer no vocabulário canônico/reference pack por utilidade, mas seu payload schema não é universal.

### ContextNeed

ContextNeeds são derivados do trabalho concreto e do conhecimento ainda insuficiente. Required ContextNeed unresolved não chega silenciosamente ao executor.

Quando informação humana for necessária, o runtime cria PendingAction/HumanInput governados; open questions opcionais não se tornam Blockers automaticamente.

### Gate

O slice usa um composite gate `solution-definition-ready` que verifica, no mínimo conforme o reference pack:

- ProductBreakdown válido;
- HighLevelSolution válido;
- required ContextNeeds satisfeitos/waived conforme policy;
- traceability válida.

Artifact corrigível inválido produz `NEEDS_REVISION`; required context ainda indisponível produz `BLOCKED`.

Human approval só é composto no gate quando o processo da organização realmente exigir.

### Transition

Gate PASS consolida `StageOutcome: completed`, e o TransitionResolver torna `functional-design` ready. O executor não escolhe transition.

### Engineering Harness

O slice deve ser provado primeiro com fake executors. O Harness cobre happy path, entry failure, artifact correction, unresolved ContextNeed, HumanInput, ExecutionPolicy binding/fallback e deterministic replay.

O Harness prova as mechanics configuradas e não a universalidade do vocabulário de artifacts do reference pack.

## Consequences

- O primeiro slice prova end-to-end SourceArtifact → ContextNeed → ContextView → Envelope → Execution → Artifact → Validation → Gate → Transition → State.
- Leitura/extraction de DOCX/PDF não exige um Stage artificial.
- O RG original permanece rastreável e autoritativo.
- A escolha do executor/agente permanece governada por ExecutionPolicy, não hardcoded no lifecycle.
- O runtime pode ser validado sem dependência de LLMs reais.
- Functional Design pode ser adicionado como próximo slice sem reabrir a fundação conceitual.
- ArtifactContract mechanics são core; concrete ArtifactContracts são configuration.
- Stage inputs/outputs referenciam ArtifactContract IDs/versions em vez de depender de classes de domínio hardcoded.
- `new-project-v1` é reference organization configuration, não built-in universal SDLC.
- Artifact schemas e conceitos organizacionais como DAS/C1/C2 permanecem substituíveis/configuráveis.

## Invariants

1. `ArtifactContract` mechanics são core; concrete ArtifactContracts são configuration.
2. Stage inputs/outputs referenciam ArtifactContract IDs/versions em vez de hardcoded artifact classes.
3. `new-project-v1` é reference organization configuration, não universal built-in SDLC.
4. `RequirementGathering`, `ProductBreakdown` e `HighLevelSolution` são reference-pack artifacts.
5. Outra organização pode substituir, renomear, adicionar ou remover esses artifacts sem alterar runtime semantics.
6. Artifact schemas e concepts organizacionais como DAS/C1/C2 não são core-hardcoded.
7. SourceArtifact originals permanecem autoritativos; derivative extractions preservam provenance.
8. Engineering Harness prova configured mechanics e não universalidade do reference artifact vocabulary.
9. `ImplementationUnit` é runtime operational entity; `ImplementationUnitContext` é organization-owned ArtifactContract.

## Rejected alternatives

### Criar um Stage de ingestão do RG

Rejeitado porque admissão e extração são mechanics/capabilities, não necessariamente trabalho de engenharia.

### Tornar a extração estruturada obrigatória

Rejeitado porque diferentes organizações/providers podem resolver ContextNeeds diretamente da fonte e porque isso produziria trabalho desnecessário em alguns casos.

### Substituir RG por JSON extraído

Rejeitado por perda de autoridade e provenance da fonte original.

### Hardcodar DAS/C1/C2 no runtime

Rejeitado porque são requirements organizacionais configuráveis, não primitives universais.

### Hardcodar artifacts do reference pack como classes universais

Rejeitado porque isso acoplaria o core ao processo de uma organização e impediria organizations/lifecycles com vocabulários e schemas diferentes.

### Usar LLM real para provar o primeiro slice

Rejeitado porque o objetivo inicial do Harness é provar comportamento determinístico do runtime/lifecycle, independentemente da qualidade de um modelo.
