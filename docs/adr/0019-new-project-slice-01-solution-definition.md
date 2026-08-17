# ADR 0019 — new-project-v1 Slice 01: Entry + Solution Definition

## Status

Accepted

## Context

A fundação conceitual do AgentsOrch já definiu Demand, LifecycleDefinition, StageDefinition/StageInstance, RoleProfile, ArtifactContract, CanonicalDemandState, ContextNeed, ExecutionContextEnvelope, GateDefinition/GateEvaluation, bounded loops, Engineering Harness e ExecutionPolicy.

O próximo passo precisa deixar de adicionar primitives e provar essas abstrações em um primeiro slice executável do lifecycle `new-project-v1`.

O processo organizacional real parte de um Requirement Gathering original, normalmente em DOCX/PDF ou fonte equivalente, e precisa amadurecer essa demanda até uma definição de solução suficientemente governada para permitir Functional Design.

## Decision

O primeiro slice executável de `new-project-v1` será **Entry + Solution Definition**.

### Entry validation

Entry validation é uma pré-condição de admissão do lifecycle e não um StageDefinition.

Para iniciar `new-project@1`, o slice exige uma Demand governável e um `RequirementGathering` original como `SourceArtifact`, preservando source reference, checksum, provenance e media type configurado.

A admissão não tenta provar completude semântica do RG; ambiguidades de conteúdo são tratadas posteriormente por ContextNeed/HumanInput/gaps/policies.

### RequirementGathering SourceArtifact

O RG original continua autoritativo e não é substituído silenciosamente por extrações ou resumos.

Uma `RequirementGatheringExtract` pode ser produzida como Artifact derivado opcional por capability de extração. Toda extração deve preservar `derived_from` e provenance suficiente para voltar à fonte original.

### Solution Definition

O primeiro StageInstance real é `solution-definition`.

Seu objetivo é produzir:

- `ProductBreakdown`;
- `HighLevelSolution`.

O Stage usa RoleProfile `solution-architect` no `new-project-v1`, sem transformar colaboração de PO/Functional/arquitetura em uma persona composta obrigatória. Contribuições humanas continuam entrando por SourceArtifact, HumanInput, Decision e Approval.

### ExecutionPolicy

`solution-definition` referencia uma ExecutionPolicy organization-owned. A policy pode exigir binding específico, definir preferred+fallback ou permitir seleção capability-based entre bindings explicitamente autorizados.

Binding obrigatório indisponível bloqueia a execução. Fallback só ocorre quando permitido pela policy.

### ProductBreakdown

`ProductBreakdown` representa decomposição semântica da demanda e deve possuir breakdown items com identidades estáveis e traceability ao RG.

Detalhes como repository/class/method/table/path não pertencem a esse Artifact.

### HighLevelSolution

`HighLevelSolution` representa solução arquitetural de alto nível e deve preservar relações com requirements/ProductBreakdown, constraints, decisions, risks, integrations, assessments e evidence quando aplicável.

Assessments organizacionais como DAS/C1/C2 podem ser exigidos por configuration/ArtifactContract/Stage policy, mas não são hardcoded no runtime.

### ContextNeed

ContextNeeds são derivados do trabalho concreto e do conhecimento ainda insuficiente. Required ContextNeed unresolved não chega silenciosamente ao executor.

Quando informação humana for necessária, o runtime cria PendingAction/HumanInput governados; open questions opcionais não se tornam Blockers automaticamente.

### Gate

O slice usa um composite gate `solution-definition-ready` que verifica, no mínimo:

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

## Consequences

- O primeiro slice prova end-to-end SourceArtifact → ContextNeed → ContextView → Envelope → Execution → Artifact → Validation → Gate → Transition → State.
- Leitura/extraction de DOCX/PDF não exige um Stage artificial.
- O RG original permanece rastreável e autoritativo.
- A escolha do executor/agente permanece governada por ExecutionPolicy, não hardcoded no lifecycle.
- O runtime pode ser validado sem dependência de LLMs reais.
- Functional Design pode ser adicionado como próximo slice sem reabrir a fundação conceitual.

## Rejected alternatives

### Criar um Stage de ingestão do RG

Rejeitado porque admissão e extração são mechanics/capabilities, não necessariamente trabalho de engenharia.

### Tornar a extração estruturada obrigatória

Rejeitado porque diferentes organizações/providers podem resolver ContextNeeds diretamente da fonte e porque isso produziria trabalho desnecessário em alguns casos.

### Substituir RG por JSON extraído

Rejeitado por perda de autoridade e provenance da fonte original.

### Hardcodar DAS/C1/C2 no runtime

Rejeitado porque são requirements organizacionais configuráveis, não primitives universais.

### Usar LLM real para provar o primeiro slice

Rejeitado porque o objetivo inicial do Harness é provar comportamento determinístico do runtime/lifecycle, independentemente da qualidade de um modelo.
