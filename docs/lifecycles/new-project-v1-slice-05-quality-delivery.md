# new-project-v1 — Slice 05: Quality Assurance + Delivery Readiness

> **Status:** implementation/Harness guidance derived from the canonical lifecycle and frozen v1 contracts; not an independent normative source.

## Objetivo

Este slice encerra o primeiro lifecycle end-to-end de referência do AgentsOrch. Ele prova Quality Assurance, loops de gaps de volta ao nível correto do lifecycle, Delivery Readiness e transição terminal para `completed`.

`QAAssessment` e `DeliveryReadiness` são `ArtifactContract`s do reference organization pack. Seus schemas e regras pertencem à configuração da organização; não são classes nem contratos universais hardcoded no core.

## Fluxo de referência derivado

```text
Implementation[]
      ↓ join all
Quality Assurance
      ↓
QAAssessment
      ↓
qa-ready Gate
      ↓
Delivery Readiness
      ↓
DeliveryReadiness
      ↓
delivery-ready Gate
      ↓
COMPLETED
```

## Quality Assurance

`quality-assurance` responde se as implementações produzidas satisfazem os comportamentos, critérios, riscos, validations e evidências que a configuração da organização considera relevantes para a Demand.

Inputs do reference pack podem incluir:

- `BddSpecification`;
- `FunctionalSpecification`;
- `ImplementationResult[]`;
- validation evidence;
- known limitations;
- waivers;
- source/change refs;
- Decisions e HumanInputs relevantes.

RoleProfile de referência:

```yaml
role: qa
execution_policy: qa-default
```

A `ExecutionPolicy` pode selecionar QA Agent, coder genérico, scripts, pipelines, capabilities automatizadas, HumanInput/Approval ou composição dessas alternativas.

## QA não é sinônimo de executar testes

O runtime não exige universalmente unit, integration, contract ou e2e tests.

Validations são configuradas pela organização, por exemplo:

```yaml
validations:
  - capability: functional-validation
    policy: required

  - capability: integration-tests
    policy: required_when_available

  - capability: e2e-tests
    policy: required_when_available
```

Estados de validation permanecem semanticamente distintos:

```text
PASS
FAIL
UNAVAILABLE
NOT_APPLICABLE
```

Regras:

- `NOT_APPLICABLE` não é falha;
- `UNAVAILABLE` sob `required_when_available` é registrado como limitation/coverage gap e não bloqueia por si só;
- validation explicitamente `required` pode bloquear quando capability/evidence necessária estiver indisponível;
- waiver autorizado não transforma `UNAVAILABLE` em `PASS`;
- evidence de validation efetivamente executada deve ser verificável quando a policy exigir evidence.

## QAAssessment

ArtifactContract do reference pack. Pode representar semanticamente:

```yaml
assessment_scope: ...
implementation_refs: []
behavior_coverage: []
validation_results: []
observed_defects: []
known_limitations: []
waivers: []
risks: []
implementation_gap_refs: []
functional_gap_refs: []
architecture_gap_refs: []
evidence_refs: []
recommendation: ...
```

O schema concreto é organization-owned.

`recommendation` não autoriza lifecycle transition. O fluxo continua:

```text
QAAssessment
      ↓
GateEvaluation
      ↓
StageOutcome
      ↓
TransitionResolver
```

## Traceability até QA

O reference pack deve poder verificar relações ao longo da cadeia:

```text
Requirement
    ↓
ProductBreakdown Item
    ↓
Functional Rule
    ↓
BDD Scenario
    ↓
ImplementationUnit
    ↓
ImplementationResult
    ↓
QA Evidence
```

O core suporta relations/provenance; a taxonomia e regras concretas pertencem à organização.

## QA gaps e backward routing

### implementation_gap scoped

Quando QA identifica problema de implementação em uma ou mais units:

```text
quality-assurance
      ↓
implementation_gap(A)
      ↓
implementation/A
```

ou:

```text
implementation_gap(A, B)
      ↓
implementation/A
implementation/B
```

Units não afetadas não são reiniciadas automaticamente.

Após novas implementations, o join é reavaliado e uma nova QA StageInstance/Avaliação pode ser criada.

### functional_gap

Se a implementação segue a especificação, mas o comportamento funcional está incorreto/ambíguo:

```text
quality-assurance
      ↓
functional_gap
      ↓
functional-design
```

A revisão upstream pode invalidar artifacts/context downstream e exige reavaliação de impacto, nunca rollback destrutivo.

### architecture_gap

Se a causa real estiver na solução de alto nível:

```text
quality-assurance
      ↓
architecture_gap
      ↓
solution-definition
```

QA não deve rotular toda falha como bug de Developer.

## qa-ready Gate

Composição conceitual:

```text
qa-ready
           ALL
    ┌───────┼───────────┬──────────┐
    ▼       ▼           ▼          ▼
QAAssessment applicable required  required
   valid    validations coverage    gaps
             satisfied sufficient resolved
```

Human Approval Gate pode ser adicionado pela configuração quando necessário, mas não é universal.

Known limitation não implica FAIL automaticamente. Waivers permanecem explícitos e auditáveis.

## Context em QA

O reference pack pode dar a QA `context_access: guided`, enquanto Developer usa `restricted`, porque QA frequentemente correlaciona múltiplas ImplementationUnits, BDD, FunctionalSpecification, evidence e riscos.

QA não precisa receber dumps crus nem todo o código. Source inspection continua capability governada e ContextNeeds são resolvidos/projetados antes do consumo.

## Múltiplas Executions no mesmo Stage

Uma `quality-assurance StageInstance` pode reunir múltiplas Executions, por exemplo:

```text
Execution A → automated validation
Execution B → QA Agent assessment
Execution C → HumanInput/Approval quando configurado
```

Isso não exige transformar cada execução em Stage distinto.

## Delivery Readiness

`delivery-readiness` não é sinônimo de deployment.

Objetivo:

> Determinar se a Demand possui as condições organizacionais configuradas para ser considerada pronta para entrega/conclusão.

Pode verificar:

- QA aprovado;
- ArtifactContracts requeridos presentes;
- approvals requeridos presentes;
- publications requeridas concluídas;
- delivery evidence configurada presente;
- blockers ativos inexistentes;
- known limitations e waivers explicitamente representados.

RoleProfile de referência:

```yaml
role: delivery
execution_policy: delivery-default
```

Outra organização pode mapear isso para release-manager, QA, Technical Lead, DevOps, automação ou human-only.

## DeliveryReadiness

ArtifactContract do reference pack. Estrutura conceitual possível:

```yaml
qa_assessment_ref: ...
implementation_refs: []
required_approvals: []
approval_refs: []
required_publications: []
publication_refs: []
delivery_evidence_refs: []
known_limitations: []
waivers: []
blockers: []
risks: []
readiness_summary: ...
```

O schema é configurável.

## ArtifactPublication

Publicação pode ser requisito organizacional de Delivery Readiness:

```text
Artifact
  ↓ ArtifactRenderProfile
Representation
  ↓ publication capability
ArtifactPublication
```

Destinos como Confluence, GitHub Wiki, repository docs, SharePoint ou outros permanecem bindings/configuration.

Publication obrigatória ausente/falha pode produzir `BLOCKED`; publication opcional não bloqueia por default.

## Human approval

Approval somente bloqueia quando a configuração exige explicitamente Human Approval Gate.

Sem Approval requerida:

```text
não criar gate humano fictício
```

Com Approval requerida:

```text
approval absent
→ BLOCKED + PendingAction

approval recorded
→ Gate re-evaluation
```

`HumanInput != Approval` continua válido.

## delivery-ready Gate

Composição conceitual:

```text
delivery-ready
              ALL
     ┌─────────┼─────────┬───────────┐
     ▼         ▼         ▼           ▼
 QA ready   required   required     no active
            approvals publications   blockers
```

Children adicionais são organization-owned.

Quando passa:

```text
DeliveryReadiness valid
      ↓
delivery-ready PASS
      ↓
StageOutcome: completed
      ↓
TransitionResolver
      ↓
Lifecycle terminal: completed
```

## `completed` não significa deployment universalmente

No `new-project-v1` de referência:

```text
completed = delivery readiness satisfeita
```

Outro lifecycle pode acrescentar deployment, post-deployment validation ou outros stages antes do terminal.

AgentsOrch pode governar capabilities de deployment sem se transformar em plataforma genérica de CI/CD, Kubernetes, rollback ou environment management.

## Revisões preservam histórico

Exemplo:

```text
QAAssessment v1
→ implementation_gap

Implementation A v2

QAAssessment v2
→ PASS
```

A avaliação anterior permanece auditável. O mesmo vale para DeliveryReadiness, GateEvaluations, publications, approvals e waivers.

## Delivery backward routing v1

O reference lifecycle evita transformar Delivery em roteador técnico genérico.

Prerequisites administrativos/externos ausentes normalmente produzem `BLOCKED` e PendingAction. Loops técnicos são preferencialmente identificados por QA.

Novas backward transitions em Delivery devem surgir apenas quando houver caso organizacional real.

## Engineering Harness

O Slice 05 deve cobrir pelo menos:

1. happy path end-to-end: RG → Solution Definition → Functional → Technical Discovery → Implementation Design → Implementation[] → QA → Delivery → `completed`;
2. replay do fluxo completo produz o mesmo State checksum;
3. QA `implementation_gap(A)` retorna apenas Unit A para implementation;
4. QA `implementation_gap(A,B)` retorna somente A e B;
5. QA `functional_gap` retorna para Functional Design com causalidade preservada;
6. QA `architecture_gap` retorna para Solution Definition;
7. integration tests `UNAVAILABLE` sob `required_when_available` permanecem limitation e QA pode passar quando nenhuma outra policy bloqueia;
8. validation `required` indisponível produz `BLOCKED`;
9. waiver autorizado preserva `UNAVAILABLE` e permite progressão somente conforme policy;
10. required ArtifactPublication ausente bloqueia Delivery; publication registrada permite reavaliação;
11. approval requerida ausente gera `BLOCKED + PendingAction`; approval registrada permite reavaliação;
12. QAAssessment/DeliveryReadiness revisions preservam versões anteriores;
13. full provenance permite explicar por que a Demand atingiu `completed`.

## Cadeia auditável final

Ao final, o runtime deve conseguir reconstruir causalidade como:

```text
RequirementGathering
↓
ProductBreakdown / HighLevelSolution
↓
FunctionalSpecification / BddSpecification
↓
TechnicalDiscovery
↓
ImplementationUnits
↓
ImplementationUnitContexts
↓
ImplementationResults
↓
Validation Evidence
↓
QAAssessment
↓
DeliveryReadiness
↓
GateEvaluations
↓
Transition
↓
COMPLETED
```

## Fora de escopo

Este slice não cria:

- deployment engine;
- rollback de deployment;
- Kubernetes orchestration;
- release train;
- cron scheduler;
- environment manager;
- substituto genérico de CI/CD;
- observability platform.

Essas ferramentas podem ser usadas via capabilities/bindings quando um lifecycle exigir.

## Invariantes congeladas

1. `QAAssessment` é ArtifactContract do reference pack.
2. `DeliveryReadiness` é ArtifactContract do reference pack.
3. QA não é sinônimo de executar testes.
4. Runtime não impõe tipos universais de teste.
5. QA avalia validations conforme organization policy.
6. `PASS`, `FAIL`, `UNAVAILABLE` e `NOT_APPLICABLE` permanecem distintos.
7. Known limitation não vira automaticamente FAIL.
8. Waiver não transforma ausência em evidência positiva.
9. QA pode produzir `implementation_gap` scoped.
10. Um Gap pode afetar uma ou múltiplas ImplementationUnits.
11. QA pode produzir functional/architecture gap quando a causa for upstream.
12. QA recommendation não é GateEvaluation.
13. `qa-ready` governa a transition.
14. QA pode ter múltiplas Executions dentro da mesma StageInstance.
15. HumanInput e Approval permanecem distintos.
16. QA pode usar context access mais amplo que Developer conforme policy.
17. Delivery Readiness não é deployment.
18. Deployment é capability/stage opcional de lifecycles que o exigirem.
19. ArtifactPublication pode ser requisito configurável de Delivery; destinos permanecem bindings.
20. Human approval somente bloqueia quando configurado.
21. `delivery-ready PASS` leva ao terminal `completed` no `new-project-v1`.
22. `completed` significa terminal do lifecycle, não universalmente deployed to production.
23. QA/Delivery revisions preservam avaliações anteriores.
24. Delivery v1 evita backward technical routing excessivamente complexo.
25. Harness prova happy path completo, scoped/multi-unit QA loops, upstream gaps, validation availability, waiver, publication, approval, completion e replay.
26. Toda conclusão possui causalidade auditável até sources, artifacts, evidence, gates e transitions.

## Definição curta

> O quinto slice do `new-project-v1` avalia as implementações contra comportamentos, evidências, limitações e policies configurados, retorna defeitos ao nível correto do lifecycle, determina readiness organizacional sem transformar AgentsOrch em plataforma de deployment e conclui a Demand somente quando os gates configurados de qualidade e entrega estiverem satisfeitos.
