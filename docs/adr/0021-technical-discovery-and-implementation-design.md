# ADR 0021 — Technical Discovery e Implementation Design no lifecycle de referência

- Status: Accepted
- Date: 2026-08-17

## Contexto

Após definir Product Thesis, lifecycle, RoleProfile, ArtifactContract, CanonicalDemandState, ContextNeed, ExecutionContextEnvelope, Gates/loops/Harness e os slices de Solution Definition e Functional Design do `new-project-v1`, o próximo problema é decompor comportamento funcional aprovado em fronteiras técnicas concretas sem assumir repository como unidade universal nem entregar ao Developer um contexto reconstruído de forma ad hoc.

O runtime também precisa suportar fan-out por unidades de implementação, preservar dependencies cross-unit, distinguir discovery técnico amplo de design técnico scoped e evitar rediscovery desnecessária entre esses trabalhos.

## Decisão

O reference organization pack separa dois stages técnicos distintos, ambos podendo usar o RoleProfile `technical-lead`:

1. `technical-discovery` identifica e fundamenta as `ImplementationUnit`s impactadas;
2. `implementation-design` realiza fan-out por `ImplementationUnit` e produz um `ImplementationUnitContext` por unidade.

`TechnicalDiscovery` e `ImplementationUnitContext` são ArtifactContracts configuráveis do reference organization pack e não schemas universais do AgentsOrch core.

`ImplementationUnit`, por outro lado, é entidade operacional first-class do runtime porque fan-out, scope, relations, context projection e downstream lifecycle semantics precisam referenciá-la diretamente.

## Technical Discovery

Technical Discovery consome os artifacts upstream configurados pela organização, deriva ContextNeeds técnicos e pode utilizar discovery `guided` ou `exploratory` conforme policies.

Providers concretos como Solr, LocalSemantic, GitHub, repository clone ou Graph são infraestrutura/bindings e não fazem parte da semântica do Stage.

O `TechnicalDiscovery` Artifact sustenta a identificação das unidades e relações. Após validação, o runtime canonicaliza `ImplementationUnit` candidates através de domain events e materializa essas entities no `CanonicalDemandState`.

## ImplementationUnit

Uma ImplementationUnit representa uma fronteira concreta de implementação. Pode ser service, frontend, library, integration, BFF, API, job, infra component ou repository inteiro quando essa for a fronteira adequada.

`repository_ref` é opcional e repository não é assumido como identidade universal.

Relations cross-unit necessárias ao lifecycle podem ser preservadas sem transformar CanonicalDemandState em Graph DB.

## Implementation Design

O runtime cria uma `StageInstance` de `implementation-design` por ImplementationUnit. Cada instância possui scope explícito pela unit e deriva seus próprios ContextNeeds.

O mesmo RoleProfile pode participar de Technical Discovery e Implementation Design sem compartilhar automaticamente objective, scope, ContextNeed ou ExecutionPolicy.

O handoff técnico produzido pelo reference pack é `ImplementationUnitContext`, associado explicitamente à unit correspondente. Seu schema pertence à organização.

O critério semântico é suficiência sob policy: o IUC deve conter ou referenciar conhecimento suficiente para implementação da unit, sem precisar conter todo conhecimento disponível.

## Fan-out e join

O `new-project-v1` usa inicialmente join `all` após Implementation Design.

Nenhuma `implementation/<unit>` execution começa antes de todos os IUCs necessários estarem aprovados no v1. Streaming fan-out fica fora do escopo inicial.

## Gaps e loops

Technical Discovery e Implementation Design podem levantar `functional_gap` ou `architecture_gap`.

Gaps upstream podem ampliar o scope da correção, preservando a ImplementationUnit que originou o problema como causation/provenance sem limitar a revisão apenas a ela.

ContextNeeds locais resolvíveis continuam dentro do Stage e não se transformam automaticamente em lifecycle loop.

## Context reuse

Knowledge aprovado em Technical Discovery, incluindo artifacts/evidence/relationships, deve ser considerado antes de external retrieval equivalente durante Implementation Design.

Essa decisão concretiza `handoff over rediscovery`.

## Provider independence

O lifecycle depende da satisfaction/coverage dos ContextNeeds, não do provider concreto. Providers diferentes podem produzir evidências diferentes e ainda assim resultar na mesma semântica downstream quando satisfazem os mesmos requirements.

## Engineering Harness

O slice deve ser provado deterministicamente com fake executors/providers sempre que possível, incluindo:

- canonicalização de múltiplas ImplementationUnits;
- fan-out scoped;
- join `all`;
- blocked child impedindo release da implementation;
- functional/architecture backward loops;
- local ContextNeed resolution sem lifecycle loop;
- context reuse antes de rediscovery;
- provider independence;
- ImplementationUnit sem repository_ref;
- replay determinístico.

## Consequências

### Positivas

- fan-out possui uma entidade operacional estável sobre a qual atuar;
- repository deixa de ser hardcoded como unidade universal;
- Technical Lead pode fazer discovery amplo sem forçar Developer a repetir discovery;
- o mesmo RoleProfile pode participar de stages semanticamente diferentes;
- dependencies e handoffs cross-unit ficam rastreáveis;
- providers permanecem substituíveis;
- o lifecycle pode provar scope e joins deterministicamente.

### Custos

- runtime precisa canonicalizar ImplementationUnits e scopes;
- fan-out/join tornam StageInstance mais importante que um único current_stage;
- backward loops precisam preservar causation e possivelmente ampliar scope;
- ArtifactContracts do reference pack precisam declarar relações suficientes para validar units/handoffs.

## Fora do escopo

- schema universal de TechnicalDiscovery;
- schema universal de ImplementationUnitContext;
- streaming fan-out;
- Graph DB como requisito;
- Solr obrigatório;
- repository obrigatório;
- definição de Developer execution, que pertence ao Slice 04.
