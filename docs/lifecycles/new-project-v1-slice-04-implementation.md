# new-project-v1 — Slice 04: Developer / Implementation

> **Status:** implementation/Harness guidance derived from the canonical lifecycle and frozen v1 contracts; not an independent normative source.

## Objetivo

Este slice define a execução de implementação por `ImplementationUnit` no reference organization pack do `new-project-v1`. Ele começa quando os `ImplementationUnitContext`s exigidos estão aprovados e o join de Implementation Design foi satisfeito, e termina quando todas as implementações requeridas foram validadas e `quality-assurance` está ready.

O slice preserva a separação entre semântica organizacional e infraestrutura concreta: coder, modelo, CLI flags, provider de source, estratégia de workspace e comandos de teste/build são selecionados por `ExecutionPolicy`, `CapabilityBinding` e runtime policies, não hardcoded no lifecycle.

## Fluxo de referência derivado

```text
ImplementationUnitContext[] approved
             ↓
implementation/<unit> READY
             ↓
ExecutionPolicy
             ↓
Binding selection
             ↓
ExecutionContextEnvelope
             ↓
Developer / Coder
             ↓
source changes
ExecutionResult
             ↓
ImplementationResult proposal
validation/test evidence
             ↓
implementation-unit-complete Gate
             ↓
join all
             ↓
quality-assurance READY
```

## Stage `implementation`

Cada `StageInstance` é scoped por uma `ImplementationUnit`.

```text
implementation/checkout-api
implementation/web-store
implementation/integration-x
```

No reference pack:

```yaml
role: developer
execution_policy: developer-default
```

O objetivo da Execution não é implementar a Demand inteira, mas implementar a mudança definida para aquela `ImplementationUnit`, usando o handoff técnico aprovado e respeitando scope, permissions, source revision, ContextView e validations aplicáveis.

## Developer começa pelo handoff técnico

No `new-project-v1`, o Developer recebe principalmente:

- `ImplementationUnitContext` aprovado;
- `BddSpecification` relevante;
- outros artifacts/evidence aprovados explicitamente necessários;
- ContextView projetada para a unit.

O objetivo arquitetural é que broad rediscovery seja exceção, não pré-condição normal da implementação.

## Restricted context não significa ausência de inteligência

`context_access: restricted` permite investigação local e targeted necessária para implementar corretamente, incluindo:

- abrir arquivos-alvo;
- navegar dependências diretas;
- inspecionar símbolos referenciados;
- ler testes relacionados;
- interpretar compiler/runtime errors;
- executar testes/build autorizados;
- investigar localmente dentro do scope governado.

Não autoriza por default:

- semantic discovery amplo em toda a organização;
- redefinição de arquitetura;
- redescoberta integral do problema;
- mudança silenciosa de scope.

Outro lifecycle, como bugfix/incident/research, pode configurar acesso mais exploratório.

## Capability Grants

Capabilities semânticas candidatas:

- `inspect-targeted-source`;
- `edit-source`;
- `run-tests`;
- `run-build`;
- `inspect-direct-dependencies`;
- `request-context`;
- outras validations configuradas pela organização.

Bindings concretos resolvem comandos e tooling específicos, por exemplo npm, Gradle, Maven, pytest, scripts de repositório, pipelines ou agentes especializados.

## Source/workspace e revisão base

Toda Execution mutável trabalha sobre source/workspace explicitamente identificado e revisão base conhecida.

Semântica mínima:

```yaml
source:
  ref: checkout-api
  base_revision: abc123

write_scope:
  - src/checkout/**
  - tests/checkout/**
```

O v1 não cria obrigatoriamente uma nova primitiva `ExecutionWorkspace`; a implementação pode representar essas referências no Envelope/Invocation/Receipt até existir necessidade concreta de entidade própria.

## Fan-out não implica concorrência destrutiva

Múltiplos StageInstances podem estar `READY` sem serem executados simultaneamente no mesmo writable workspace.

Regra de segurança do runtime:

> Writes concorrentes sobre o mesmo workspace/revision exigem isolamento explícito; na ausência dele, o runtime serializa as executions mutáveis conflitantes.

Isolamento pode futuramente ser fornecido por git worktree, branch, sandbox, container, workspace remoto ou outra infraestrutura, mas isso não altera a semântica do lifecycle.

Silent concurrent overwrite é runtime safety violation e não Gate organizacional configurável.

## ExecutionPolicy

A organização governa coder/binding através de `ExecutionPolicy`.

Exemplos:

```yaml
developer-default:
  preferred_bindings:
    - codex
  fallback_bindings:
    - github-copilot-cli
    - gemini-cli
```

ou:

```yaml
developer-critical:
  required_binding: corporate-development-agent
```

ou seleção capability-based entre bindings autorizados.

Modelo, `reasoning_effort`, CLI flags e outras options concretas permanecem no binding/invocation e não no Envelope semântico.

## ExecutionContextEnvelope

Envelope conceitual de uma implementation Execution:

```yaml
work:
  objective: implement unit checkout-api
  implementation_unit_ref: checkout-api

inputs:
  - implementation-unit-context@3
  - bdd-specification@2

context:
  view_ref: CV-42

source:
  source_ref: checkout-api
  base_revision: abc123

permissions:
  read: ...
  write: ...

capability_grants:
  - inspect-targeted-source
  - edit-source
  - run-tests
  - run-build
  - request-context

expected_outputs:
  - implementation-result@1

completion_criteria:
  - required source change produced
  - applicable required validations satisfied
  - no hidden unresolved required context gap

gap_protocol:
  allowed:
    - context_gap
```

## Código permanece na source of truth

Código alterado não é copiado para `CanonicalDemandState` nem precisa ser duplicado no Artifact.

O runtime preserva referências governadas ao source before/change/resulting source.

`change_ref` pode apontar para commit, branch, patch, workspace snapshot, PR ou revisão equivalente conforme provider/binding. O core não assume Git como semântica universal.

## ImplementationResult

`ImplementationResult` é ArtifactContract do reference organization pack, não classe/schema universal do core.

Pode representar semanticamente:

```yaml
implementation_unit_ref: ...
change_refs: []
base_revision: ...
resulting_revision: ...
summary: ...
implemented_requirement_refs: []
bdd_refs: []
validations: []
validation_evidence_refs: []
known_limitations: []
risks: []
gap_refs: []
evidence_refs: []
```

O Artifact referencia source changes e evidências; não deve normalmente duplicar patches ou código completo.

## ExecutionResult != ImplementationResult

`ExecutionResult` contém saída operacional normalizada, como stdout/stderr, commands, exit codes, files touched e metadata de executor/tooling.

`ImplementationResult` é o handoff governado da implementação.

Fluxo:

```text
Execution
  ↓
ExecutionResult
  ↓
normalization / Artifact proposal
  ↓
ImplementationResult
```

## Validações e evidências

O AgentsOrch Runtime não impõe tipos universais de teste. A organização configura quais validations são requeridas, opcionais ou `required_when_available`.

Regra normativa:

> O runtime exige somente que a política de validação configurada seja avaliada e que o resultado real seja preservado como evidência; a inexistência de uma capability opcional ou `required_when_available` não bloqueia progressão por si só.

Exemplo conceitual:

```yaml
validations:
  - capability: unit-tests
    policy: required

  - capability: integration-tests
    policy: required_when_available
```

Semântica:

```text
validation configured
      ↓
is applicable?
  ├─ no → not applicable; no failure
  └─ yes
       ↓
capability available?
  ├─ yes → execute → PASS or FAIL
  └─ no
       ↓
policy permits absence?
  ├─ yes → UNAVAILABLE + known limitation
  └─ no → BLOCKED
```

Somente uma policy organizacional explicitamente indispensável pode bloquear pela ausência da capability.

### Integration tests

Integration tests não são requisito universal do runtime nem do `new-project-v1`.

No reference pack, a recomendação normativa é:

- executar quando aplicável e disponível;
- preservar evidência quando executado;
- registrar `UNAVAILABLE` ou `NOT_APPLICABLE` quando apropriado;
- não inventar `PASS`;
- não bloquear apenas porque a capability não existe quando a policy é `required_when_available`.

`PASS`, `FAIL`, `UNAVAILABLE` e `NOT_APPLICABLE` são semanticamente distintos.

Uma validação indisponível deve permanecer visível downstream, especialmente para QA, como known limitation/coverage gap.

## Gate `implementation-ready`

Gate composto configurado e auditável:

```text
implementation-ready/<unit>
              ALL
       ┌───────┼─────────┬──────────────┐
       ▼             ▼               ▼              ▼
 ImplResult       result         configured     implementation
   valid        compatible       validations     traceability
                                  satisfied         valid
```

Os quatro nós são `GateEvaluation`s filhos persistidos; o gate composite
referencia seus IDs e só produz `PASS` quando todos passam para a mesma
`StageInstance`/unit. Compatibility não é metadado lateral e evidência de outra
unit não satisfaz o gate atual.

`applicable validations satisfied` significa respeitar a policy configurada, não exigir universalmente unit/integration/contract/e2e tests.

## Correction local

Falha corrigível de implementação/validation normalmente produz `NEEDS_REVISION`.

```text
Execution 1
 ↓
required validation FAIL
 ↓
NEEDS_REVISION
 ↓
new correction Envelope
 ↓
Execution 2
```

O novo Envelope pode incluir ValidationReport, test failure e previous change refs. Corrections são bounded por runtime/stage policy.

Exceder o limite não dispara retry infinito; a policy decide `BLOCKED`, `FAIL` ou human intervention.

## Context gap scoped

Se o Developer não possui contexto suficiente dentro do escopo autorizado e targeted resolution não resolve corretamente:

```text
implementation/checkout-api
        ↓
context_gap
        ↓
implementation-design/checkout-api
```

O scope da `ImplementationUnit` é preservado.

Novo `ImplementationUnitContext` aprovado gera nova Execution/Envelope para aquela unit. Outras units não são reiniciadas automaticamente.

## Request-context antes do lifecycle gap

Conforme policy, Developer pode usar `request-context` para tentar resolver conhecimento local/targeted através dos mecanismos governados de ContextNeed/Resolver. Antes de qualquer chamada ao Resolver/provider, o runtime valida tipo configurado, scope, evidence refs governadas e correlação de provenance do candidato com a Execution explícita da mesma StageInstance. Evidência fabricada é rejeitada uma única vez e deixa a StageInstance em bloqueio terminal governado, sem efeito externo, sem ContextNeed satisfeito e sem Gap.

Slice 04B aceita no máximo um item em `gap_candidates` por mutable result. Cardinalidade maior que um é uma policy violation determinística; suporte a múltiplos candidates exigiria um contrato posterior explícito. Um candidato único, estruturado, governado e aplicável cria o `ContextNeed` na mesma `implementation/<unit>`; se ele for satisfeito, a validação continua localmente sem `StageOutcome=context_gap` nem transition.

Broad rediscovery não autorizado não deve ser executado silenciosamente. Somente se o Need permanecer não resolvido o runtime registra o `Gap`, avalia `implementation-context-gap-valid` e permite que o lifecycle roteie.

## Policy violations

Mutação fora do write scope, capability não autorizada ou outra violação material de execution policy não é simples Artifact correction.

Esses casos devem ser tratados como policy violation e a mudança não pode ser canonicalmente aceita até nova execução governada conforme policy.

## Compatibility e stale-result protection

Uma mutable Execution é vinculada a:

- State/input provenance relevante;
- Envelope checksum;
- ContextView checksum;
- input Artifact versions;
- ImplementationUnit scope;
- source base revision;
- policy refs.

Mudança global de `state_version` não torna automaticamente um resultado stale, porque fan-out pode produzir mudanças de State não relacionadas à unit.

Antes de aceitar resultado, runtime faz compatibility check sobre dependências relevantes.

Outcomes semânticos:

- `compatible`;
- `requires_revalidation`;
- `stale`.

Exemplos:

- outra unit completou sem alterar inputs relevantes → pode continuar `compatible`;
- source revision divergiu → pode exigir revalidation/rebase/new execution;
- IUC da mesma unit foi superseded durante a execução → não aceitar silenciosamente; normalmente `stale`/revalidation.

Optimistic concurrency nunca permite overwrite silencioso.

## Source revision safety

Mudança de target source revision também participa da compatibility analysis. O core não precisa entender Git/rebase; o provider/binding traduz a operação concreta.

## Secrets

Secrets nunca aparecem plaintext em Envelope/Receipt. Usam referências/handles governados como `credential_ref`, `secret_handle` ou environment binding equivalente.

## Join de Implementation

O `new-project-v1` usa inicialmente join `all`.

```text
implementation/A PASS
implementation/B PASS
implementation/C BLOCKED
        ↓
quality-assurance não inicia
```

Quando todas as StageInstances requeridas completam:

```text
join satisfied
      ↓
quality-assurance READY
```

Uma unit corrigida/reexecutada não reinicia outras units automaticamente, salvo quando revisão upstream relevante exigir impact analysis/revalidation.

## Engineering Harness

O slice deve provar pelo menos:

1. happy path com duas units → ImplementationResults válidos → join → QA ready;
2. restricted context impede broad discovery não autorizado;
3. `context_gap` de A retorna somente para `implementation-design/A`;
4. B permanece completed quando não impactada;
5. required validation FAIL → `NEEDS_REVISION`, sem lifecycle transition;
6. write fora do scope → policy violation, sem Artifact aceito;
7. mesmo writable workspace sem isolation → executions mutáveis são serializadas;
8. workspace isolado → paralelismo permitido quando demais constraints permitirem;
9. IUC da mesma unit superseded durante execução → resultado não aceito silenciosamente;
10. alteração de State não relacionada → resultado pode permanecer compatible;
11. source revision divergente → compatibility/revalidation;
12. mesmo Envelope semântico com fake coders diferentes → lifecycle reage de forma equivalente;
13. alegação textual de teste sem evidence requerida → Gate não passa quando a policy exige evidence verificável;
14. integration-test capability disponível + PASS → evidence preservada e implementação pode completar;
15. integration-test capability disponível + FAIL → `NEEDS_REVISION` quando corrigível;
16. integration-test capability indisponível + `required_when_available` → `UNAVAILABLE` registrado, não bloqueia, known limitation chega ao QA;
17. `NOT_APPLICABLE`, `UNAVAILABLE`, `PASS` e `FAIL` permanecem distintos;
18. replay dos mesmos events produz o mesmo State checksum.

## Critério de conclusão do slice

O Slice 04 está concluído quando o Harness demonstra deterministicamente:

```text
ImplementationUnit A
 ↓ implementation PASS

ImplementationUnit B
 ↓ implementation PASS

join all
 ↓
quality-assurance READY
```

incluindo strict context, scope enforcement, validation policy, scoped context-gap loop, workspace safety, stale-result protection e replay.

## Invariantes congeladas

1. `implementation` é fan-out scoped por `ImplementationUnit`.
2. Developer no `new-project-v1` começa pelo handoff técnico aprovado.
3. restricted context permite investigação local/targeted; não significa ausência de inteligência.
4. broad rediscovery não é default do Developer neste lifecycle.
5. `ExecutionPolicy` governa coder/binding; Envelope permanece executor-independent.
6. mutable Execution possui source/workspace e base revision explícitos.
7. fan-out não implica concorrência destrutiva.
8. writes concorrentes no mesmo workspace exigem isolamento ou serialização.
9. código permanece na source of truth; não é copiado para CanonicalDemandState.
10. `ImplementationResult` é ArtifactContract do reference pack.
11. `ImplementationResult` referencia source changes; não duplica código por default.
12. `ExecutionResult != ImplementationResult`.
13. Test/validation evidence deve ser verificável para validations efetivamente executadas; o runtime não impõe tipos universais de teste.
14. falha corrigível de validation normalmente gera `NEEDS_REVISION`.
15. correction é bounded.
16. context gap produz lifecycle loop scoped de volta a Implementation Design.
17. outras units não são reiniciadas automaticamente.
18. policy violation é distinta de Artifact correction.
19. result compatibility considera State/input provenance e source revision.
20. diferença de `state_version` não torna resultado automaticamente stale.
21. mudanças relevantes em inputs podem produzir `requires_revalidation` ou `stale`.
22. runtime nunca aceita overwrite concorrente silencioso.
23. Gate considera apenas validations requeridas e aplicáveis segundo configuração organizacional; ausência de capability opcional ou `required_when_available` é registrada sem bloquear progressão.
24. join `all` libera QA somente quando todas as implementations exigidas concluírem.
25. Harness prova strict context, scope, validations, correction, scoped gap, workspace safety, stale protection, executor independence e replay.
26. Integration tests não são requisito universal do runtime nem do `new-project-v1`; são capability/policy organizacional.
27. `UNAVAILABLE`, `NOT_APPLICABLE`, `PASS` e `FAIL` não são equivalentes.
28. validation indisponível permanece visível downstream, especialmente para QA, como coverage/known limitation.
29. Slice 04 termina com `quality-assurance` ready.

## Definição curta

> O quarto slice do `new-project-v1` executa implementação por `ImplementationUnit` a partir de handoffs técnicos aprovados, limita descoberta e mutação ao scope governado, registra mudanças e evidências verificáveis, trata validations segundo policy sem impor testes universais, retorna gaps locais ao Technical Lead sem reiniciar trabalho não impactado e somente libera QA quando todas as implementações exigidas estiverem validadas e compatíveis com o estado e as fontes correntes.
