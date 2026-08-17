# new-project-v1 — Slice 01: Entry + Solution Definition

## Objetivo

Este slice é o primeiro corte executável do lifecycle `new-project-v1`. Ele prova a admissão governada de uma Demand a partir de um `RequirementGathering` original, a resolução do contexto necessário para `solution-definition`, a produção de `ProductBreakdown` e `HighLevelSolution`, sua validação/gating e a transição determinística para `functional-design`.

O slice deve ser provado inicialmente com fake executors e Engineering Harness, sem depender de Codex, Copilot, Solr, Jira, Confluence ou qualquer outro provider/executor concreto.

## Fluxo normativo

```text
Demand
  +
RequirementGathering SourceArtifact
        ↓
Entry Contract
        ↓
LifecycleInstance(new-project@1)
        ↓
StageInstance(solution-definition)
        ↓
ContextNeed[]
        ↓
Context resolution / projection
        ↓
ExecutionContextEnvelope
        ↓
Execution
        ↓
ProductBreakdown proposed
HighLevelSolution proposed
        ↓
Artifact validation
        ↓
solution-definition-ready
        ↓
StageOutcome: completed
        ↓
Transition: functional-design
```

## Entry validation não é Stage

A admissão no lifecycle é uma validação de pré-condições e não trabalho de engenharia.

O Entry Contract responde se há material governável suficiente para iniciar `new-project-v1`.

Pré-condições mínimas do slice:

- Demand identificável;
- `new-project@1` existente e resolvível;
- `RequirementGathering` original presente como `SourceArtifact`;
- source reference resolvível;
- checksum da fonte conhecido;
- provenance/origin conhecida;
- media type suportado/configurado.

O Entry Contract não deve tentar provar que o RG está completo ou semanticamente perfeito. Ambiguidades e lacunas de conteúdo são tratadas depois por `ContextNeed`, `HumanInput`, gaps e policies.

## RequirementGathering como SourceArtifact

O RG original permanece a fonte governada e identificável. Seu conteúdo não deve ser duplicado integralmente dentro do `CanonicalDemandState`.

Metadados conceituais esperados:

```yaml
type: requirement-gathering
source:
  ref: ...
  media_type: ...
  revision: ...
  checksum: ...
origin:
  actor_or_system: ...
received_at: ...
content_ref: ...
```

## RequirementGatheringExtract

Uma extração estruturada pode existir como Artifact derivado opcional:

```text
RequirementGathering
        ↓
extract-source-artifact capability
        ↓
RequirementGatheringExtract
```

A extração:

- nunca substitui silenciosamente o SourceArtifact original;
- preserva `derived_from`/source refs;
- deve permitir rastrear afirmações relevantes de volta ao RG;
- não é requisito universal para iniciar Solution Definition;
- pode ser criada somente quando útil à política/organização.

Payload conceitual possível:

```yaml
business_problem: ...
objective: ...
scope:
  included: []
  excluded: []
requirements: []
constraints: []
stakeholders: []
assumptions: []
open_questions: []
source_refs: []
```

O schema final será definido quando o ArtifactContract for implementado.

## Stage: solution-definition

Objetivo semântico:

> Transformar a demanda de negócio e o conhecimento disponível numa definição governada de escopo/produto e numa solução de alto nível suficientemente fundamentada para permitir Functional Design.

### RoleProfile

```text
solution-architect
```

O RoleProfile não implica uma persona monolítica. PO, Functional e outras pessoas podem contribuir através de SourceArtifacts, `HumanInput`, `Decision` e `Approval` quando o processo exigir.

### Inputs governados

- `RequirementGathering`;
- `CanonicalDemandState` corrente;
- HumanInputs relevantes;
- Decisions já registradas;
- knowledge/artifacts aprovados que satisfaçam ContextNeeds aplicáveis.

### Outputs governados

- `ProductBreakdown`;
- `HighLevelSolution`.

## ExecutionPolicy

O Stage referencia uma `ExecutionPolicy` organization-owned.

A política pode operar em três modos:

1. binding obrigatório;
2. binding preferido com fallbacks explícitos;
3. seleção capability-based entre bindings permitidos.

Exemplos conceituais:

```yaml
solution-definition-default:
  required_binding: solution-architect-agent
```

ou:

```yaml
solution-definition-default:
  preferred_bindings:
    - solution-architect-agent
  fallback_bindings:
    - codex
    - copilot-cli
```

ou:

```yaml
solution-definition-default:
  required_capabilities:
    - analyze-demand
    - create-artifact
    - request-context
  allowed_bindings:
    - solution-architect-agent
    - codex
    - copilot-cli
```

A indisponibilidade de binding obrigatório produz `BLOCKED`; indisponibilidade de preferido permite fallback apenas quando explicitamente autorizado.

## ProductBreakdown — contrato mínimo conceitual

`ProductBreakdown` representa decomposição semântica da demanda sem antecipar implementação técnica.

Estrutura conceitual:

```yaml
problem:
  statement: ...
objectives: []
scope:
  included: []
  excluded: []
breakdown_items:
  - id: PB-001
    title: ...
    description: ...
    rationale: ...
    requirement_refs: []
impacted_capabilities: []
constraints: []
assumptions: []
open_questions: []
source_refs: []
```

Cada breakdown item deve possuir identidade estável para suportar rastreabilidade downstream.

Detalhes como repository, class, method, database table ou arquivo não pertencem a este Artifact.

## HighLevelSolution — contrato mínimo conceitual

Estrutura conceitual:

```yaml
solution_summary: ...
architecture_scope: ...
impacted_systems: []
high_level_components: []
integrations: []
high_level_flows: []
constraints: []
non_functional_considerations: []
assumptions: []
decisions: []
risks: []
open_questions: []
assessment_refs: []
evidence_refs: []
```

`HighLevelSolution` deve poder relacionar decisões de alto nível com `breakdown_item_refs` e requirements relevantes.

## Assessments organizacionais

DAS, C1, C2 e outros assessments podem ser exigidos por ArtifactContract, Stage policy ou configuration da organização.

Esses conceitos não são hardcoded no runtime.

A configuração pode exigir referências/sections/artifacts correspondentes; a modelagem exata depende do processo organizacional real.

## ContextNeed em Solution Definition

Os ContextNeeds são derivados do Stage, RoleProfile, ArtifactContracts, CanonicalDemandState e gaps conhecidos, descontando conhecimento já suficiente.

Exemplos possíveis:

- business objective;
- scope ambiguity;
- existing system landscape;
- architectural constraints;
- organizational standards;
- required assessment criteria;
- known integrations;
- relevant previous decisions.

`ContextNeed` required unresolved não chega silenciosamente ao executor.

### Exemplo de HumanInput

Se o RG não deixa claro o escopo de negócio:

```text
ContextNeed: checkout-business-scope
required: true
        ↓
resolution unsuccessful
        ↓
PendingAction: human_input
        ↓
HumanInput: "Somente Fixa B2C"
        ↓
ContextNeed satisfied
        ↓
new ContextView
        ↓
new ExecutionContextEnvelope
```

Open questions não se tornam Blockers automaticamente; apenas requirements efetivamente obrigatórios impedem progressão.

## ExecutionContextEnvelope

O Envelope da Execution deve conter semanticamente:

- work objective;
- `solution-architect` RoleProfile ref;
- governed input refs;
- ContextView ref/checksum;
- effective permissions/constraints;
- authorized capability grants;
- expected ArtifactContracts;
- completion criteria;
- gap protocol;
- source State version/checksum;
- provenance.

Executor/model/options concretos permanecem no binding/invocation, não no contrato semântico do Envelope.

## Executor output e canonicalização

O executor produz `ExecutionResult` com proposals canônicas de:

- `ProductBreakdown`;
- `HighLevelSolution`;
- gaps/evidence quando aplicável.

Markdown formatado não é o produto canônico do Stage.

Fluxo:

```text
ExecutionResult
        ↓
Artifact proposals
        ↓
Artifact validation
        ↓
GateEvaluation
        ↓
State/transition
```

## Gate: solution-definition-ready

Gate composto conceitual:

```text
solution-definition-ready
             ALL
      ┌──────┼──────────┬───────────┐
      ▼      ▼          ▼           ▼
Product   HighLevel   Required    Traceability
Breakdown Solution   ContextNeeds   valid
 valid     valid      satisfied
```

Human approval não faz parte do gate por default. Caso a organização exija approval real, ela pode compor um Human Approval Gate adicional.

### NEEDS_REVISION versus BLOCKED

- Artifact estrutural/semanticamente corrigível inválido → `NEEDS_REVISION`;
- ContextNeed required unresolved / approval externa ainda ausente → `BLOCKED`.

Esses estados não são intercambiáveis.

## Transition

Quando o gate passa:

```text
GateEvaluation: PASS
        ↓
StageOutcome: completed
        ↓
TransitionResolver
        ↓
functional-design READY
```

O executor não escolhe a transition.

## Golden scenarios do Engineering Harness

O slice deve cobrir pelo menos:

1. RG válido → LifecycleInstance e Solution Definition criados;
2. RG ausente → prerequisite bloqueado e nenhuma execução de Solution Definition;
3. happy path → ProductBreakdown + HighLevelSolution válidos → Gate PASS → `functional-design` ready;
4. Artifact inválido → `NEEDS_REVISION`, sem transition;
5. ContextNeed required unresolved → `BLOCKED` + PendingAction;
6. HumanInput satisfaz Need → novo ContextView/Envelope e continuação;
7. replay dos mesmos events → mesmo State checksum;
8. required binding indisponível → `BLOCKED`;
9. preferred binding indisponível + fallback permitido → binding fallback selecionado.

O Harness deve usar fake executors para testar essas invariantes sem depender de inteligência/modelo real.

## Critério de conclusão do slice

O slice está pronto quando uma fixture governada de RG consegue seguir deterministicamente até:

```text
RequirementGathering
   ↓
new-project-v1
   ↓
Fake Solution Definition
   ↓
ProductBreakdown + HighLevelSolution
   ↓
validation
   ↓
Gate PASS
   ↓
CanonicalDemandState vN
   ↓
functional-design READY
```

E o replay dos mesmos eventos produz o mesmo checksum de State.

## Invariantes congeladas

1. Entry validation não é Stage.
2. RG original é `RequirementGathering SourceArtifact`.
3. Structured extraction é Artifact derivado e opcional.
4. Extração nunca substitui silenciosamente a fonte.
5. Solution Definition produz `ProductBreakdown` e `HighLevelSolution`.
6. ProductBreakdown não contém detalhes de implementação técnica.
7. HighLevelSolution representa solução arquitetural de alto nível.
8. Assessments organizacionais entram por configuration/contracts/policies, não core hardcoded.
9. ProductBreakdown e HighLevelSolution preservam traceability ao RG.
10. Stage usa `ExecutionPolicy` para governar bindings/executores permitidos.
11. Colaboradores humanos entram via SourceArtifact/HumanInput/Decision/Approval, não persona composta obrigatória.
12. required ContextNeed unresolved produz `BLOCKED`.
13. Artifact corrigível inválido produz `NEEDS_REVISION`.
14. Human approval só existe quando configurado pelo processo.
15. `solution-definition-ready` é composite gate determinístico sempre que possível.
16. fake executors provam runtime/lifecycle antes de executores reais.
17. o slice termina quando `functional-design` está ready e replay é determinístico.
