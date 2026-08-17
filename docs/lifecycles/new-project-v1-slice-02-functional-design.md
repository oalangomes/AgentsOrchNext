# new-project-v1 — Slice 02: Functional Design + BDD

> **Status:** implementation/Harness guidance derived from the canonical lifecycle and frozen v1 contracts; not an independent normative source.

## Objetivo

Este slice adiciona `functional-design` ao reference organization pack do `new-project-v1`. Ele transforma artifacts aprovados de Solution Definition em especificação funcional e comportamento verificável configurados pela organização, preserva traceability e somente libera `technical-discovery` quando o Functional Gate estiver satisfeito.

`FunctionalSpecification` e `BddSpecification` são ArtifactContracts do reference organization pack. Seus schemas não pertencem ao core do AgentsOrch e podem ser alterados, substituídos ou removidos por outra organização/lifecycle.

## Fluxo de referência derivado

```text
Solution Definition
        ↓
ProductBreakdown
HighLevelSolution
        ↓
functional-design
        ↓
ContextNeed[]
        ↓
ExecutionContextEnvelope
        ↓
Execution
        ↓
FunctionalSpecification proposed
BddSpecification proposed
        ↓
Artifact validation
        ↓
functional-ready
        ↓
StageOutcome: completed
        ↓
technical-discovery READY
```

## Stage: functional-design

Objetivo semântico:

> Transformar escopo, requisitos e solução de alto nível em comportamento funcional suficientemente explícito, verificável e rastreável para permitir descoberta técnica.

### RoleProfile de referência

```text
functional
```

### Inputs do reference pack

- `RequirementGathering`;
- `ProductBreakdown`;
- `HighLevelSolution`;
- `CanonicalDemandState` corrente;
- HumanInputs/Decisions relevantes;
- knowledge/artifacts aprovados necessários aos ContextNeeds aplicáveis.

### Outputs do reference pack

- `FunctionalSpecification`;
- `BddSpecification`.

## Artifact contracts configuráveis

O core do AgentsOrch não conhece schemas universais de Functional Specification ou BDD. O Stage referencia ArtifactContracts organization-owned.

Um reference contract de `FunctionalSpecification` pode representar, por exemplo:

- functional scope;
- business rules;
- journeys/use cases;
- actors;
- preconditions/postconditions;
- exceptions;
- data expectations;
- integration behavior observável;
- acceptance criteria;
- assumptions/open questions;
- traceability.

Esses campos são apenas referência para o pack; não definem o domínio universal do runtime.

## BddSpecification separado

`BddSpecification` permanece separado de `FunctionalSpecification`.

```text
FunctionalSpecification
= comportamento/regra funcional

BddSpecification
= expressão verificável de comportamentos observáveis
```

O reference pack pode utilizar Given/When/Then, mas o core não assume que BDD equivale a arquivos `.feature` ou Gherkin. O ArtifactContract pode modelar comportamento de outra forma, e um ArtifactRenderProfile pode produzir Gherkin quando a organização desejar.

Gherkin também pode ser conteúdo semântico do Artifact quando a organização decidir governá-lo diretamente.

## Traceability

O reference pack deve permitir verificar uma cadeia como:

```text
Source Requirement
      ↓
ProductBreakdown Item
      ↓
Functional Rule
      ↓
BDD Scenario
```

Exemplo:

```text
REQ-013
  ↓
PB-004
  ↓
FR-021
  ↓
BDD-009
```

O runtime precisa fornecer relations/provenance e validação suficientes; IDs e taxonomia pertencem ao pack.

## ContextNeeds funcionais

ContextNeeds são derivados do Stage, RoleProfile, ArtifactContracts, CanonicalDemandState e gaps, descontando conhecimento já suficiente.

Exemplos possíveis:

- business-rule ambiguity;
- actor/role ambiguity;
- expected failure behavior;
- required validation;
- data ownership;
- integration behavior;
- scope boundary.

Conhecimento já suficiente não deve gerar retrieval desnecessário.

No reference lifecycle, Functional Design não deve assumir responsabilidades de Technical Discovery como descobrir classes, métodos, paths ou repositories a alterar.

## Knowledge missing versus organizational choice

Se uma regra já existe mas falta descobri-la:

```text
ContextNeed
```

Se a organização precisa escolher uma nova regra:

```text
Decision / PendingAction
```

Essas situações não devem ser tratadas como equivalentes.

## BDD não inventa comportamento

Quando a produção/validação do BDD revela um caso de borda sem comportamento definido, o executor não deve criar silenciosamente uma regra.

A execução deve produzir uma saída governada adequada, por exemplo:

- ContextNeed quando conhecimento existente precisa ser descoberto;
- HumanInput quando uma pessoa pode fornecer informação factual;
- Decision quando uma nova escolha organizacional é necessária;
- Gap quando a lacuna compromete o trabalho.

## ExecutionPolicy

O Stage referencia uma `ExecutionPolicy` organization-owned, podendo usar:

1. binding obrigatório;
2. preferred + fallback explícito;
3. seleção capability-based entre bindings permitidos.

Uma policy de referência pode requerer semanticamente capabilities como:

- `analyze-business-requirements`;
- `create-artifact`;
- `create-bdd`;
- `request-context`.

Uma única Execution pode produzir os dois Artifacts. O runtime não exige um Stage/Executor por Artifact.

## ExecutionContextEnvelope

O Envelope de Functional Design reúne:

- objective da Execution;
- RoleProfile `functional`;
- governed input refs;
- ContextView ref/checksum;
- effective permissions/constraints;
- authorized capability grants;
- expected ArtifactContract refs;
- completion criteria;
- gap protocol;
- source State version/checksum;
- provenance.

Executor/model/options concretos continuam fora do Envelope semântico.

## Gate: functional-ready

Composite Gate de referência:

```text
functional-ready
       ALL
   ┌────┼─────┬─────────────┐
   ▼    ▼     ▼             ▼
 FS    BDD  required       traceability
valid valid ContextNeeds      valid
             satisfied
```

Human approval somente participa quando configurado pelo processo da organização.

## Correction loop

Artifact inválido corrigível produz `NEEDS_REVISION` e permanece na responsabilidade da StageInstance corrente.

```text
FunctionalSpecification v1
        ↓
ValidationReport
        ↓
NEEDS_REVISION
        ↓
correction execution
        ↓
FunctionalSpecification v2
```

Corrections são bounded por policy.

Um Artifact já válido não precisa ser recriado sem necessidade apenas porque outro output do mesmo Stage requer correção, desde que a policy e as relações permitam preservar sua validade.

## Lifecycle loop: architecture_gap

Se Functional Design identifica uma lacuna que exige revisão da solução de alto nível:

```text
functional-design
      ↓
StageOutcome: architecture_gap
      ↓
solution-definition
```

Solution Definition pode produzir novas versões de `HighLevelSolution` e/ou outros Artifacts aplicáveis. Em seguida uma nova `functional-design StageInstance` trabalha sobre o State atualizado.

Isso é evolução causal, não rollback.

## Taxonomia de gaps

O reference pack não introduz `product_gap` no v1 sem caso concreto. Lacunas devem utilizar a semântica já existente quando possível:

- `context_gap` para conhecimento ausente;
- `architecture_gap` quando solução upstream precisa ser revista;
- Decision/PendingAction quando uma escolha é necessária.

Novos tipos só devem surgir quando houver semântica real distinta.

## Golden scenarios do Engineering Harness

O slice deve provar pelo menos:

1. happy path: FS + BDD válidos → `functional-ready PASS` → `technical-discovery READY`;
2. FunctionalSpecification inválida → `NEEDS_REVISION`, sem transition;
3. BDD inválido → correction local, preservando output já válido quando permitido;
4. required ContextNeed unresolved → `BLOCKED`;
5. HumanInput satisfaz ambiguidade → nova ContextView/Envelope e continuação;
6. `architecture_gap` → transition para `solution-definition`;
7. Solution Definition revisa HLS → nova Functional Design StageInstance com causalidade preservada;
8. BDD revela comportamento indefinido → executor não inventa; gap/need/decision adequado;
9. traceability inválida → Gate não passa;
10. replay do lifecycle loop → mesmo State checksum.

Os cenários usam fake executors sempre que inteligência real não for necessária para provar runtime semantics.

## Invariantes congeladas

1. `FunctionalSpecification` e `BddSpecification` são ArtifactContracts do reference organization pack.
2. Seus schemas pertencem à organização, não ao core.
3. BDD permanece separado da especificação funcional no reference pack.
4. BDD não precisa ser Gherkin no core.
5. Traceability upstream → Functional → BDD é configurável e verificável.
6. Functional Design não executa Technical Discovery no reference lifecycle.
7. required ContextNeed unresolved produz `BLOCKED`.
8. Artifact corrigível inválido produz `NEEDS_REVISION`.
9. BDD não inventa comportamento ausente.
10. falta de conhecimento e escolha organizacional permanecem semanticamente distintas.
11. `functional-ready` é Composite Gate.
12. uma StageInstance pode produzir múltiplos Artifacts.
13. não existe exigência de Stage separado por Artifact.
14. `architecture_gap` pode provocar lifecycle loop para Solution Definition.
15. retorno upstream cria novas versions/artifacts/stage instances; nunca rollback.
16. Engineering Harness deve provar loop, traceability, correction e replay determinístico.
