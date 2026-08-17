# ADR 0022 — Governed Implementation and Validation Policy

## Status

Accepted

## Context

O `new-project-v1` precisa executar mutações de source por `ImplementationUnit` sem transformar fan-out em concorrência destrutiva, sem transferir autoridade de scope ao coder e sem impor tipos universais de teste ao runtime.

Também é necessário distinguir `ExecutionResult` operacional de `ImplementationResult` governado, preservar source revisions/provenance, permitir correction loops bounded, rotear context gaps scoped de volta ao Implementation Design e proteger o lifecycle contra resultados stale ou produzidos sobre workspace/revision incompatíveis.

Uma preocupação explícita é que testes integrados podem não existir, não ser aplicáveis ou depender de ambiente/capability indisponível. A ausência desses testes não pode virar trava universal do AgentsOrch.

## Decision

### Implementation é scoped por ImplementationUnit

Cada `implementation` StageInstance do reference lifecycle é associado a uma `ImplementationUnit` concreta e usa o handoff técnico aprovado correspondente.

### Restricted context é bounded discovery

No `new-project-v1`, Developer opera normalmente com `context_access: restricted`, permitindo source inspection targeted, dependências diretas, testes relacionados, build/test execution e investigação local necessária. Broad semantic rediscovery não é default; quando conhecimento relevante exige trabalho upstream, o executor pode reportar `context_gap` e o lifecycle retorna de forma scoped ao Implementation Design.

### Executor selection continua organization-owned

`ExecutionPolicy` determina bindings obrigatórios, preferidos/fallback ou capability-based. O `ExecutionContextEnvelope` permanece executor-independent; modelo, reasoning effort, CLI flags e opções concretas ficam em binding/invocation/receipt.

### Mutable executions possuem source/workspace e base revision explícitos

Toda execução que altera source opera sobre referência e revisão base conhecidas, com read/write scope governado.

O código permanece na source of truth. O estado canônico e `ImplementationResult` preservam referências à mudança em vez de duplicar código por default.

### Fan-out não implica concorrência mutável irrestrita

Writes concorrentes sobre o mesmo workspace/revision exigem isolamento explícito. Na ausência dele, o runtime serializa as execuções conflitantes.

Essa é runtime safety invariant, não organization Gate configurável.

### ImplementationResult pertence ao reference organization pack

`ImplementationResult` é ArtifactContract configurável da organização/reference pack. Ele não é schema universal do core e é semanticamente distinto de `ExecutionResult`.

### Validation policy é configurável

O AgentsOrch Runtime não exige tipos universais de teste.

A organização configura validations e suas policies, incluindo por exemplo:

- `required`;
- `optional`;
- `required_when_available`.

O Gate considera apenas validations requeridas e aplicáveis segundo a configuração.

Quando uma validation `required_when_available` não possui capability/ambiente disponível, o resultado deve ser registrado como `UNAVAILABLE`/known limitation e não bloqueia progressão apenas por essa ausência.

Quando a validation não se aplica, o resultado é `NOT_APPLICABLE`.

`PASS`, `FAIL`, `UNAVAILABLE` e `NOT_APPLICABLE` são estados semanticamente distintos e não podem ser normalizados como sucesso genérico.

### Integration tests não são requisito universal

Integration tests podem ser configurados pela organização e devem ser executados quando aplicáveis/disponíveis segundo policy, mas não são requisito universal do runtime nem do `new-project-v1`.

Se executados, sua evidence real é preservada. Se falharem e a falha for corrigível, normalmente produzem `NEEDS_REVISION`. Se estiverem indisponíveis sob `required_when_available`, a ausência é visível downstream, especialmente para QA, mas não trava a implementação.

### Correction é bounded

Falhas corrigíveis de implementação/validation podem gerar novos Envelopes e executions dentro da mesma StageInstance, limitadas por policy. Não existe retry LLM infinito.

### Policy violation não é correction normal

Write fora do scope, capability não autorizada ou outra violação material não é tratada como simples Artifact correction e não pode ser canonicalmente aceita.

### Compatibility considera inputs relevantes e source revision

Diferença de `state_version` não torna automaticamente um resultado stale. O runtime avalia se artifacts/context/policies/source revision relevantes à Execution mudaram.

Resultados podem ser classificados como:

- `compatible`;
- `requires_revalidation`;
- `stale`.

Silent overwrite ou aplicação cega de resultado incompatível não é permitido.

### Join all permanece no v1

Quality Assurance só fica ready após todas as Implementation StageInstances exigidas concluírem com seus gates satisfeitos. Units não impactadas por correction/gap local não são reiniciadas automaticamente.

## Consequences

### Positivas

- Developer recebe handoff técnico em vez de refazer Discovery por default.
- A organização controla coder, capabilities e validations sem acoplamento ao core.
- Testes integrados e outros tipos de validação não viram requisitos artificiais universais.
- QA recebe coverage/known limitations reais, inclusive validations indisponíveis.
- Fan-out não compromete integridade do source.
- Resultados stale e source revision conflicts não são aceitos silenciosamente.
- Correções locais e context gaps preservam scope e causalidade.

### Custos

- Runtime precisa de compatibility analysis baseada em inputs relevantes, não só número global de State.
- Workspace isolation/serialization precisa ser resolvido pela infraestrutura/binding.
- Validation results precisam preservar estados além de PASS/FAIL.
- Harness precisa cobrir concorrência, stale results, scope violations e capability availability.

## Rejected Alternatives

### Tornar integration tests obrigatórios no runtime

Rejeitado porque nem toda ImplementationUnit possui ou consegue executar integration tests e o core não deve impor uma estratégia universal de testes.

### Tratar validation indisponível como PASS

Rejeitado porque apagaria coverage gaps e criaria falsa evidência.

### Tratar qualquer mudança de state_version como stale

Rejeitado porque destruiria fan-out/paralelismo mesmo quando mudanças são independentes.

### Executar todo fan-out em paralelo no mesmo workspace

Rejeitado por risco de concorrência destrutiva e overwrite silencioso.

### Copiar código/patch completo para CanonicalDemandState

Rejeitado porque a source of truth do código deve permanecer no source provider/repository.

## Validation

O Engineering Harness deve provar, no mínimo:

- happy path multi-unit até QA ready;
- restricted context enforcement;
- context-gap scoped loop;
- correction por validation failure;
- policy violation por write fora do scope;
- workspace serialization/isolation;
- stale result por IUC superseded;
- unrelated State change permanecendo compatible;
- source revision incompatibility;
- executor independence;
- validation evidence verificável;
- integration test PASS/FAIL quando disponível;
- integration test `UNAVAILABLE` sem bloqueio sob `required_when_available`;
- distinção entre `PASS`, `FAIL`, `UNAVAILABLE`, `NOT_APPLICABLE`;
- replay determinístico.
