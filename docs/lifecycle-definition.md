# LifecycleDefinition

## Propósito

`LifecycleDefinition` é o contrato declarativo que determina quais estados de trabalho uma `Demand` pode atravessar, quais condições permitem progressão e como gaps, bloqueios, decisões, paralelismo e término são governados.

O AgentsOrch governa a semântica do lifecycle de engenharia. Ele não precisa ser um workflow engine genérico.

## Definição e instância

`LifecycleDefinition` descreve o processo configurado pela organização.

`LifecycleInstance` representa a execução de uma versão específica dessa definição para uma `Demand`.

Uma `Demand` permanece vinculada à versão do lifecycle com a qual iniciou, salvo migração governada explícita.

```text
LifecycleDefinition new-project@1
        |
        +-- Demand A -> LifecycleInstance A
        +-- Demand B -> LifecycleInstance B
```

## Estrutura conceitual

```text
LifecycleDefinition
├── identity
├── applicability
├── entry contract
├── stages
├── transitions
├── gates
├── terminal conditions
├── failure/block behavior
└── lifecycle-level policies
```

Não pertencem ao lifecycle: prompt concreto, flags de executor, queries de Solr, modelo específico, arquivos específicos de uma demanda ou contexto concreto.

## Identidade e versão

Todo lifecycle possui identidade estável e versão explícita.

```yaml
id: new-project
version: 1
```

Status administrativos como `draft`, `active`, `deprecated` e `retired` podem existir como governança de configuração, sem alterar a semântica central.

## Applicability

A seleção inicial pode ser simples e declarativa, por exemplo por `Demand.type`. A UX Integration pode sugerir um lifecycle, mas o runtime deve validar compatibilidade.

A primeira versão não exige uma DSL arbitrária para seleção.

## Entry contract

Um lifecycle pode exigir pré-condições mínimas para começar, como a presença de determinados `SourceArtifact`s.

```yaml
entry:
  requires:
    - requirement-gathering
```

Falha no entry contract não equivale a falha de execução; normalmente produz um `Blocker` apropriado.

## StageDefinition

`StageDefinition` é a unidade declarativa de progresso do lifecycle.

Conceitualmente pode referenciar:

```text
StageDefinition
├── id
├── purpose
├── role/profile
├── required inputs
├── optional inputs
├── expected outputs
├── context policy
├── execution policy
├── completion gates
└── allowed outcomes
```

`StageDefinition` não é `RoleProfile`, agente ou model call.

Um stage pode produzir múltiplos artifacts.

## StageInstance

`StageInstance` representa uma ocorrência concreta de um `StageDefinition` para uma `LifecycleInstance`.

Isso permite fan-out sem criar novos tipos de stage.

```text
StageDefinition: technical-design

StageInstance: technical-design/checkout-api
StageInstance: technical-design/customer-api
StageInstance: technical-design/web-store
```

## Inputs e outputs

Inputs podem ser required ou optional.

Outputs são artifacts governados e podem ser múltiplos.

```yaml
inputs:
  required:
    - functional-specification
  optional:
    - bdd-specification

outputs:
  - implementation-unit-context
```

`ImplementationUnitContext` é o handoff técnico canônico por `ImplementationUnit`; ele não pressupõe que uma unidade de implementação seja sempre um repositório inteiro.

## Stage completion

Sucesso de executor não implica conclusão do stage.

```text
Execution completed
  -> ExecutionResult
  -> proposed artifacts
  -> validation
  -> Gate[]
  -> Stage completion
```

O stage só conclui quando seus contratos e gates permitirem.

## Status e outcome

`StageInstance.status` representa condição operacional, por exemplo:

```text
pending
ready
running
blocked
completed
failed
cancelled
```

`Outcome` representa o resultado semântico usado para transição, por exemplo:

```text
completed
functional_gap
architecture_gap
context_gap
rejected
```

Um stage pode concluir corretamente com `Outcome=functional_gap`; gap não é failure.

## Transition

Uma transition possui semântica de domínio e é explicitamente permitida pelo lifecycle.

```yaml
technical-design:
  on:
    completed: implementation
    functional_gap: functional-design
    architecture_gap: ideation
```

A ordem do lifecycle é governada por transitions. Os inputs de cada stage governam suas pré-condições. Não é necessário manter um DAG paralelo apenas para dependências.

## Gaps e blockers

`Gap` representa conhecimento, decisão, contexto ou contrato ausente que precisa ser resolvido.

`Blocker` representa a razão estruturada pela qual uma `StageInstance` não pode continuar naquele momento.

Exemplos de blocker:

```text
human_input_required
human_decision_required
human_approval_required
external_dependency
policy_violation
unresolved_context
```

Human interaction incidental não precisa virar um stage. Uma `StageInstance` pode ficar `blocked` com uma ação pendente e voltar a `ready` quando o bloqueio for resolvido.

Aprovações processuais, quando obrigatórias pela organização, podem ser Gates explícitos do lifecycle.

## Gates

Gates ficam na fronteira entre trabalho produzido e progressão.

```text
Stage work
  -> proposed result
  -> ArtifactContract validation
  -> Gate[]
  -> Transition
```

Um conjunto de gates pode combinar schema, evidence, coverage, policy, tests, scripts, human approval e avaliações assistidas por modelo.

## Local correction loop vs lifecycle loop

Correção de artifact dentro do mesmo stage não é transition de lifecycle.

```text
produce -> validate -> correct -> validate
```

Esse loop deve ser bounded por policy.

`TransitionDefinition` v3 torna a recuperacao scoped explicita. A estrategia
`preserve_origin` cria somente a occurrence do target correspondente a
`StageInstance.scope_ref` de origem e pode declarar `max_uses`; ela nao reabre
automaticamente scopes irmas nem substitui o join current-only.

Já um gap que retorna a outra responsabilidade é loop de lifecycle:

```text
technical-design
  -> functional_gap
  -> functional-design
  -> technical-design
```

Da mesma forma, retry de executor não é transition de lifecycle.

## Fan-out

Fan-out é first-class semanticamente, mas não requer uma DSL de processamento distribuído.

```text
Technical Design
  -> detect ImplementationUnit[]
  -> StageInstance per implementation unit
```

Cada instância pode produzir seu próprio `ImplementationUnitContext` governado.

## Join

Join determina quando um conjunto de StageInstances paralelas permite continuação.

A política inicial recomendada é `all`. Políticas como `any`, `minimum` ou custom podem ser adicionadas apenas quando houver necessidade comprovada.

## Conditions e skipping

Stages condicionais devem preferir policies/conditions nomeadas em vez de expressões arbitrárias embutidas no YAML.

```yaml
when: security-review-required
```

A lógica da condição permanece testável e governável fora da definição declarativa.

## Stage execution

Um stage pode envolver múltiplas `Execution`s e nem toda execution precisa usar IA.

```text
StageInstance
├── script
├── targeted discovery
├── agent/model execution
├── validator
└── gates
```

`Stage` representa trabalho governado, não uma chamada de IA.

## Loops e histórico

Retornar a um stage anterior não apaga histórico nem restaura o passado como se nada tivesse ocorrido.

```text
FunctionalSpecification v1
TechnicalDiscovery attempt
functional_gap
FunctionalSpecification v2
TechnicalDiscovery v2
```

Artifacts novos podem superseder versões anteriores, mantendo auditabilidade e provenance.

## Terminal conditions

Uma `LifecycleInstance` deve possuir outcomes terminais explícitos, pelo menos distinguindo sucesso e término não bem-sucedido.

Exemplos:

```text
completed
cancelled
failed
```

## Limites arquiteturais

AgentsOrch não precisa implementar para suportar `LifecycleDefinition`:

- general-purpose DAG scheduler;
- distributed queue system;
- generic cron engine;
- distributed transaction coordinator;
- arbitrary expression language;
- workflow visual programming runtime;
- generic durable job platform.

Se essas capacidades se tornarem necessárias, a semântica do lifecycle pode continuar no AgentsOrch enquanto um mecanismo externo executa parte da mecânica.

## Invariantes

1. Lifecycle é versionado.
2. Demand é vinculada a uma versão específica.
3. Stage é unidade de progresso, não agente nem model call.
4. Stage pode possuir várias executions.
5. Stage pode produzir múltiplos artifacts.
6. Execution success não implica Stage completion.
7. Stage completion depende de validação/gates.
8. Gap não é failure.
9. Blocker não encerra necessariamente a Demand.
10. HumanInput, Decision e Approval permanecem distintos.
11. Artifact correction loop não é lifecycle loop.
12. Execution retry não é lifecycle transition.
13. Loops preservam histórico e geram novas versões.
14. Transitions são explicitamente permitidas pelo lifecycle.
15. Fan-out cria StageInstances, não novos tipos de stage.
16. Lifecycle não pressupõe IA.
17. Lifecycle não pertence ao executor.
18. Processo organizacional permanece configuração.

## Modelo mental

```text
LifecycleDefinition
        |
        v
LifecycleInstance
        |
        v
StageDefinition
        |
        v
StageInstance
        |
        +-- ContextNeed
        +-- Executions
        +-- Artifacts
        +-- Validation
        +-- Gates
        +-- Gaps / Blockers
                 |
                 v
             Transition
                 |
                 v
        CanonicalDemandState vN+1
```

## Governed affected-scope routing

TransitionDefinition v4 adds `scope_strategy: affected_scopes`; reference
LifecycleDefinition v5 embeds that version without rewriting older definitions.
The target must fan out over canonical ImplementationUnits. The resolver uses
only the Gap refs evaluated by the passing outcome gate for the origin
StageInstance. Empty or unknown scopes are non-routable; duplicate proposed
scopes are canonicalized to a sorted unique set before Gap persistence.
A multi-unit route consumes one transition use per LifecycleInstance and creates
new occurrences only for affected scopes. Recovery completes missing causal
releases without duplicating already-created occurrences.

A completed scoped occurrence can remain applicable across unit-set revisions
when its canonical unit fields and governed upstream payloads/relations are
unchanged. Comparison reads historical proposal/approval/source events;
identities, checksums and historical membership are never rewritten. Missing
input provenance is incompatible. Changed shared upstream behavior invalidates
all units that consumed that behavior; a unit-only discovery revision can
preserve units with equivalent inputs. This bounded comparison does not infer
per-unit behavioral dependencies absent from the current contracts.

A governed Gap between the consumed and current discovery revisions is a
relevant input for its affected units, even if revised payloads are identical.
An empty causal scope list cannot establish an unaffected unit. Such work is
re-evaluated; the resulting current join releases a new assessment occurrence.
Readers for earlier definition/state versions remain supported. A pinned
lifecycle is not silently migrated to the new routing policy; the existing
explicit migration paths and their version constraints remain unchanged.
