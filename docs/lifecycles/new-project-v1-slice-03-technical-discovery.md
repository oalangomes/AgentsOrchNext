# new-project-v1 — Slice 03: Technical Discovery + Implementation Design

> **Status:** implementation/Harness guidance derived from the canonical lifecycle and frozen v1 contracts; not an independent normative source.

## Objetivo

Este slice prova a passagem de comportamento funcional aprovado para decomposição técnica governada. Ele introduz `ImplementationUnit` como entidade operacional first-class do runtime, usa `TechnicalDiscovery` como ArtifactContract do reference organization pack para identificar essas unidades e realiza fan-out de `implementation-design` por unidade para produzir `ImplementationUnitContext` configurável por organização.

O slice termina quando todas as ImplementationUnits possuem contexto técnico validado e o join `all` libera as StageInstances de `implementation` como `ready`. A execução do Developer pertence ao Slice 04.

## Fronteira core versus reference organization pack

### Core AgentsOrch

O core conhece as mecânicas genéricas:

- `ImplementationUnit` como entidade operacional identificável e relacionável;
- `StageInstance` com scope por ImplementationUnit;
- fan-out e join;
- ArtifactContract e ArtifactRelation;
- ContextNeed, ContextView e ExecutionContextEnvelope;
- ExecutionPolicy e CapabilityBinding;
- GateDefinition/GateEvaluation;
- lifecycle transitions, gaps, events e replay.

### Reference organization pack

O pack de referência define os ArtifactContracts e conteúdo organizacional:

- `TechnicalDiscovery`;
- `ImplementationUnitContext`;
- schemas, semantic rules, relations e render profiles desses artifacts;
- RoleProfile `technical-lead` usado neste lifecycle;
- ExecutionPolicies para discovery/design;
- GateDefinitions concretos do lifecycle.

`TechnicalDiscovery` e `ImplementationUnitContext` não são schemas universais do core.

## Fluxo de referência derivado

```text
Functional Design approved
        ↓
technical-discovery
        ↓
ContextNeed[]
        ↓
ExecutionContextEnvelope
        ↓
TechnicalDiscovery proposed
        ↓
validation / gates
        ↓
ImplementationUnit candidates
        ↓
runtime canonicalization
        ↓
ImplementationUnit[] in CanonicalDemandState
        ↓
fan-out implementation-design by ImplementationUnit
        ↓
ImplementationUnitContext[]
        ↓
per-unit gate
        ↓
join all
        ↓
implementation/<unit> READY
```

## Stage: technical-discovery

### Objetivo semântico

> Identificar as fronteiras concretas de implementação impactadas, suas relações, dependências, riscos e conhecimento técnico necessário para decompor a Demand em unidades implementáveis.

### RoleProfile de referência

```text
technical-lead
```

### Inputs governados típicos do pack

- `HighLevelSolution`;
- `FunctionalSpecification`;
- `BddSpecification`;
- `ProductBreakdown`;
- `CanonicalDemandState` corrente;
- HumanInputs/Decisions relevantes;
- approved artifacts/evidence que satisfaçam ContextNeeds aplicáveis.

Os tipos concretos continuam sendo ArtifactContracts configurados pela organização.

## Context behavior de Technical Discovery

Technical Discovery possui comportamento de discovery mais amplo do que Developer no reference lifecycle.

Pode usar `context_access` efetivo `guided` ou `exploratory`, conforme policy, e capabilities semânticas como:

- `inspect-repository`;
- `search-code-knowledge`;
- `resolve-dependencies`;
- `request-context`.

Providers concretos como Solr, LocalSemantic, GitHub, repository clone ou Graph futuro permanecem bindings/infrastructure e não fazem parte da semântica do Stage.

```text
ContextNeed
   ↓
provider-independent resolution
   ↓
Evidence
   ↓
ContextProjector
   ↓
ContextView
```

Raw provider dumps não devem ser entregues automaticamente ao executor.

## TechnicalDiscovery como ArtifactContract do pack

O Artifact de referência pode representar semanticamente:

- technical scope;
- affected systems/domains;
- identified implementation units;
- cross-unit dependencies;
- integration points;
- relevant existing patterns;
- technical constraints;
- risks;
- functional gaps;
- architecture gaps;
- evidence refs.

O schema exato pertence à organização.

## Canonicalização de ImplementationUnit

`ImplementationUnit` é uma entidade operacional do runtime e não deve permanecer escondida apenas dentro do payload de `TechnicalDiscovery`.

Fluxo conceitual:

```text
TechnicalDiscovery proposed
        ↓
Artifact validation
        ↓
ImplementationUnit candidates
        ↓
runtime validation/canonicalization
        ↓
ImplementationUnitIdentified events
        ↓
CanonicalDemandState
```

Cada unit precisa possuir identidade estável e fronteira semanticamente útil.

Exemplo conceitual:

```yaml
id: checkout-api
type: service
repository_ref: optional
component: checkout
stack: java-spring
ownership: ...
dependencies:
  - pricing-service
```

Repository é uma localização possível, não identidade universal da unidade.

## Relações entre ImplementationUnits

O runtime pode preservar relações necessárias ao lifecycle, por exemplo:

```text
web-store
  depends_on
checkout-api
```

Essas relações podem ser derivadas de TechnicalDiscovery e ficam disponíveis para ContextNeed derivation, scope projection, gates e downstream handoffs.

CanonicalDemandState não se torna Graph DB; mantém apenas relações operacionalmente relevantes.

Em v1, `depends_on` é somente informação de traceability/engenharia. Não agenda, ordena, bloqueia nem cria semântica de DAG; qualquer ordem deve estar explícita no lifecycle/policy.

## Gate: technical-discovery-ready

Gate composto de referência:

```text
technical-discovery-ready
          ALL
     ┌─────┼──────────┬───────────────┐
     ▼     ▼          ▼               ▼
artifact  units    required       relationships
 valid    valid    ContextNeeds        valid
                   satisfied
```

Quando `TechnicalDiscovery` identifica referências inválidas ou units inconsistentes, o Gate não deve permitir fan-out silencioso.

## Outcomes upstream

Technical Discovery pode concluir semanticamente com outcomes diferentes de `completed`.

### functional_gap

Quando a implementação não pode ser corretamente decomposta porque existe comportamento funcional indefinido:

```text
technical-discovery
        ↓ functional_gap
functional-design
```

Functional produz novas versions dos artifacts necessários e nova StageInstance de technical-discovery trabalha sobre o State evoluído.

### architecture_gap

Quando a solução de alto nível precisa de revisão:

```text
technical-discovery
        ↓ architecture_gap
solution-definition
```

Não há rollback; artifacts, gaps, transitions e StageInstances anteriores permanecem auditáveis.

## Stage: implementation-design

### Objetivo semântico

> Produzir, para uma ImplementationUnit específica, o contexto técnico governado suficiente para permitir implementação sem redescobrir silenciosamente o problema inteiro.

### RoleProfile

O reference pack usa novamente:

```text
technical-lead
```

Isso demonstra que `StageDefinition != RoleProfile`: o mesmo papel pode participar de stages com objetivos, scopes, ContextNeeds, permissions e ExecutionPolicies diferentes.

## Fan-out por ImplementationUnit

Após Technical Discovery aprovado:

```text
ImplementationUnit A
ImplementationUnit B
ImplementationUnit C
```

O runtime cria:

```text
implementation-design/A
implementation-design/B
implementation-design/C
```

Cada StageInstance possui scope explícito:

```yaml
stage: implementation-design
scope:
  implementation_unit_ref: A
```

O scope influencia ContextNeed derivation, ContextView, ExecutionContextEnvelope, ArtifactRelations, GateEvaluation e transitions.

## ContextNeed em Implementation Design

Apesar de usar o mesmo RoleProfile do Technical Discovery, os needs são diferentes.

Technical Discovery tende a perguntar:

- quais unidades são impactadas?;
- quais relações existem?;
- quais padrões arquiteturais importam?;

Implementation Design tende a perguntar por unit:

- onde alterar?;
- quais símbolos/componentes?;
- quais contratos?;
- quais domain rules?;
- quais padrões seguir?;
- quais testes existem/devem ser executados?;
- quais dependências locais/cross-unit importam?;

```text
same RoleProfile
+ different Stage
+ different scope/state/artifact requirements
= different ContextNeed[]
```

## ImplementationUnitContext como ArtifactContract do pack

O handoff técnico de referência pode conter semanticamente:

- identity/ref da ImplementationUnit;
- objective;
- change targets;
- contracts;
- domain rules;
- patterns to follow;
- dependencies;
- BDD refs;
- tests/validations;
- constraints;
- risks;
- open questions;
- evidence refs.

O schema é configurado pela organização.

O Artifact deve relacionar-se explicitamente à ImplementationUnit correspondente.

## Sufficiency do handoff técnico

`ImplementationUnitContext` não precisa conter todo conhecimento disponível. Deve conter ou referenciar conhecimento suficiente para a implementação daquela unit sob as policies aplicáveis.

O objetivo é maximizar handoff reuse e reduzir rediscovery do Developer.

Essa suficiência será posteriormente observável por sinais como:

- context gaps levantados pelo Developer;
- broad rediscovery requests;
- arquivos fora do scope esperado;
- tempo até primeira edição;
- busca adicional antes de implementação.

## Dependencies cross-unit

Quando Unit B depende de Unit A, o IUC de B pode receber/projetar apenas o contrato/relação relevante.

Não há obrigação de entregar todo o contexto de A ao executor de B.

## Local ContextNeed versus lifecycle gap

Falta de informação local, como localizar mapper, test fixture ou símbolo, pode ser resolvida dentro de `implementation-design/<unit>` através de ContextNeed e providers permitidos.

Somente quando a necessidade não é resolvível sob a policy ou revela problema upstream ela deve evoluir para Gap/Blocker/outcome de lifecycle.

## Outcomes de Implementation Design

### completed

IUC daquela unit validado e aprovado.

### functional_gap

Pode retornar para Functional Design quando o contexto técnico revela comportamento funcional indefinido.

### architecture_gap

Pode retornar para Solution Definition quando revela conflito/omissão arquitetural.

Esses retornos upstream podem ampliar scope, pois a revisão pode afetar várias ImplementationUnits. O runtime preserva a unit que causou o gap como causation/provenance, sem limitar a correção upstream a ela.

## ExecutionPolicy

Technical Discovery e Implementation Design podem usar ExecutionPolicies diferentes mesmo compartilhando RoleProfile.

Exemplo conceitual:

```yaml
technical-discovery-default:
  required_binding: technical-lead-agent
```

```yaml
implementation-design-default:
  preferred_bindings:
    - technical-lead-agent
  fallback_bindings:
    - codex
```

A organização controla bindings obrigatórios, preferred/fallback ou seleção capability-based.

## Gate por ImplementationUnitContext

Cada StageInstance scoped deve possuir gate equivalente a:

```text
implementation-unit-ready
          ALL
    ┌──────┼───────────┐
    ▼      ▼           ▼
artifact context   traceability
 valid   sufficient    valid
```

Apenas a unit correspondente é considerada por essa GateEvaluation.

## Join de Implementation Design

O reference lifecycle v1 usa:

```text
join: all
```

Exemplo:

```text
IUC A PASS
IUC B PASS
IUC C BLOCKED
```

Resultado:

```text
join not satisfied
implementation not released
```

Quando C passa, o join fica satisfeito e o runtime cria/libera StageInstances de `implementation` scoped para as mesmas units.

Streaming fan-out não faz parte do v1.

## Context reuse before rediscovery

Knowledge produzido e aprovado em Technical Discovery deve ser reutilizado durante Implementation Design antes de iniciar external retrieval equivalente.

```text
TechnicalDiscovery Artifact / canonical evidence / relationships
        ↓
ContextNeed derivation
        ↓
already sufficient?
  yes → reuse
  no  → provider resolution
```

Esse comportamento concretiza `handoff over rediscovery`.

## Provider independence

O mesmo ContextNeed pode ser satisfeito por LocalSemantic, Solr ou outro provider configurado.

O lifecycle observa satisfaction/coverage e não o vendor do provider.

Se providers diferentes satisfazem corretamente o mesmo required Need, downstream lifecycle semantics permanecem equivalentes.

## Golden scenarios do Engineering Harness

O slice deve provar pelo menos:

1. happy discovery com duas ImplementationUnits → duas entities canonicalizadas;
2. fan-out cria duas StageInstances do mesmo StageDefinition com scopes diferentes;
3. IUC A PASS + IUC B BLOCKED → join não libera implementation;
4. B passa posteriormente → join satisfeito → implementation/A e implementation/B ficam ready;
5. technical-discovery levanta functional_gap → retorna para functional-design, preservando causation;
6. technical-discovery levanta architecture_gap → retorna para solution-definition;
7. implementation-design/A levanta architecture_gap → upstream scope pode ampliar, mantendo A como causa;
8. local ContextNeed é resolvido sem lifecycle loop quando provider/policy permite;
9. approved knowledge de Technical Discovery é reutilizado antes de external retrieval redundante;
10. providers diferentes que satisfazem o mesmo Need produzem as mesmas lifecycle semantics;
11. repository_ref ausente não invalida ImplementationUnit legítima;
12. replay dos mesmos events produz o mesmo CanonicalDemandState checksum.

O Harness deve usar fake executors/providers sempre que inteligência ou infraestrutura real não for necessária para a propriedade testada.

## Critério de conclusão do slice

O slice está pronto quando fixtures aprovadas de Functional Design conseguem produzir deterministicamente:

```text
TechnicalDiscovery approved
        ↓
ImplementationUnit A + B
        ↓
implementation-design/A + /B
        ↓
ImplementationUnitContext A + B approved
        ↓
join all satisfied
        ↓
implementation/A READY
implementation/B READY
```

sem executar Developer e com replay determinístico.

## Invariantes congeladas

1. `TechnicalDiscovery` é ArtifactContract do reference organization pack, não schema universal do core.
2. `ImplementationUnitContext` também é ArtifactContract do pack.
3. `ImplementationUnit` é entidade operacional first-class do runtime.
4. Technical Discovery identifica/canonicaliza ImplementationUnits antes do fan-out.
5. Technical Discovery e Implementation Design são Stages distintos mesmo usando o mesmo RoleProfile.
6. StageInstance fan-out é scoped por ImplementationUnit.
7. ContextNeed varia por Stage e scope mesmo com o mesmo RoleProfile.
8. repository não é unidade universal de implementação.
9. cross-unit dependencies são relações governadas.
10. local ContextNeed pode ser resolvido sem lifecycle loop.
11. functional/architecture gaps podem provocar backward transitions.
12. upstream transitions podem ampliar scope preservando causation.
13. IUC deve ser suficiente para Developer sob policy, não conter todo conhecimento existente.
14. join `all` é usado no v1.
15. nenhuma Implementation execution começa antes do join no v1.
16. context reuse deve preceder rediscovery equivalente.
17. provider implementation permanece independente da semântica do lifecycle.
18. Engineering Harness prova fan-out, scope, joins, loops, reuse, provider independence e replay.
19. o Slice 03 termina com Implementation StageInstances ready, não executadas.
