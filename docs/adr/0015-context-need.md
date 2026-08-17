# ADR 0015: ContextNeed as the runtime knowledge delta

## Status

Accepted.

## Context

AgentsOrch already has provider-independent `EvidenceRequirement`, deterministic requirement satisfaction, targeted retrieval, evidence ranking, and ContextView projection with coverage-preservation telemetry.

The governed lifecycle now needs a higher-level runtime concept that explains why knowledge is needed for a specific StageInstance and what remains missing after considering current state, approved artifacts, RoleProfile preferences, ArtifactContract requirements and known gaps.

Introducing an unrelated second context-requirement mechanism would duplicate proven behavior and create competing contracts.

## Decision

AgentsOrch adopts `ContextNeed` as the runtime, provider-independent and verifiable description of knowledge still required to execute a specific governed work item correctly.

`ContextNeed` represents a knowledge delta:

```text
Work Objective
+ StageDefinition
+ RoleProfile defaults/preferences
+ ArtifactContract semantic requirements
+ CanonicalDemandState
+ Known Gaps
- Knowledge already sufficient
= ContextNeed[]
```

The existing `EvidenceRequirement`/`RequirementSatisfaction` mechanisms evolve into this model rather than being replaced by a parallel implementation.

The following rules are normative:

- ContextNeed is specific to current governed work;
- ContextNeed is distinct from ContextQuery, Provider, ContextView and Gap;
- ContextNeed is independent of Solr, LocalSemantic, GitHub, Confluence or other concrete provider identity;
- RoleProfile preferences do not automatically trigger retrieval when knowledge is already sufficient;
- ArtifactContract may contribute semantic knowledge requirements without embedding queries/providers;
- required and priority are independent dimensions;
- satisfaction is explicit and verifiable;
- `satisfied` is distinct from `waived`;
- HumanInput may satisfy a need with provenance and policy;
- Decision/Approval may authorize a waiver or assumption but must not falsely mark missing factual knowledge as found;
- Gap may derive one or more ContextNeeds, while proactive ContextNeeds may also exist without a Gap;
- resolution should reuse CanonicalDemandState, approved Artifacts and existing Evidence before unnecessary rediscovery;
- bounded targeted resolution may address the remaining unsatisfied portion of a need;
- required unresolved needs must not silently reach an executor;
- optional unresolved needs may proceed only as known limitations under applicable policy;
- satisfaction is checked both after resolution and after projection;
- a ContextView that loses required ContextNeed coverage is not valid for execution;
- detailed ContextNeed resolution history does not need to be embedded in CanonicalDemandState; the state may keep operational refs only;
- no separate `ContextNeedSet` aggregate is required in v1 without demonstrated need.

## Existing foundation preserved

The current core already provides important implementation foundations that should evolve rather than be rewritten:

- `EvidenceRequirement` fields such as knowledge type, required/optional, minimum relevant evidence, target, priority, capabilities and minimum alignment;
- `RequirementSatisfaction` semantics introduced to prevent false coverage;
- Context Resolver evidence selection/ranking;
- `reference`, `discovery` and `targeted` resolution modes;
- Query Planning and `ContextQuery` separation;
- projection budget/compaction behavior;
- projection coverage-loss telemetry and dynamic budget reallocation.

## Consequences

Context retrieval becomes driven by explicit unresolved knowledge needs rather than by broad role-based search defaults.

Upstream handoffs can prevent unnecessary Developer rediscovery because a fully approved `ImplementationUnitContext` may satisfy implementation needs before any external search occurs.

Targeted retrieval gains lifecycle semantics: it is used to resolve remaining unmet needs instead of simply increasing retrieval breadth.

The runtime can explain why a query occurred, which contract/stage/gap caused the need, whether the need was actually satisfied, whether projection preserved its evidence, and whether any unresolved requirement was explicitly waived.

## Non-goals

This ADR did not originally define the JSON representation. The minimum `ContextNeed` v1 implementation shape is now frozen in `docs/schemas/v1/context-need.schema.json`; a closed hierarchy of need types, provider-routing DSL, separate ContextNeedSet aggregate and executor-specific prompt formatting remain out of scope.

Those concerns remain for later implementation contracts and `ExecutionContextEnvelope`.
