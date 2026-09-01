# ContextNeed

## Definition

`ContextNeed` is the runtime, provider-independent and verifiable description of knowledge that is still required to execute a specific piece of governed work correctly.

It represents a knowledge delta, not a dump of everything a RoleProfile usually prefers.

Conceptually:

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

A `ContextNeed` is specific to the current work. It is derived from what must be done now and what is already known.

## Incremental evolution

AgentsOrch already has `EvidenceRequirement` and `RequirementSatisfaction` concepts that express provider-independent information requirements and deterministic satisfaction rules.

`ContextNeed` evolves those concepts instead of introducing a parallel context system.

Existing fields such as knowledge type, required/optional status, minimum relevant evidence, target, priority, capabilities and minimum alignment remain useful inputs to the new contract.

The current Context Resolver, targeted retrieval, requirement satisfaction and projection coverage mechanisms are architectural foundations to preserve and generalize.

## ContextNeed is not a query

`ContextNeed` expresses what must be known. `ContextQuery` expresses one search strategy for satisfying it.

```text
ContextNeed
  -> Query Planning
  -> ContextQuery
  -> Provider resolution
```

A need such as "identify components that depend on the CheckoutPolicy contract" may produce exact terms, semantic terms, references and query signals, but those query details do not belong to the semantic need itself.

`ContextNeed != ContextQuery`.

## ContextNeed is provider-independent

A need must not fundamentally declare infrastructure such as Solr, GitHub, LocalSemantic or Confluence as its semantic identity.

It may declare knowledge type, subject, scope and satisfaction requirements. Resolution policy chooses eligible sources/providers.

```text
ContextNeed
  -> Resolution Policy
  -> State / Artifacts / direct references / Solr / Local / GitHub / Confluence / HumanInput / ...
```

## Conceptual structure

A conceptual need may carry:

- stable id;
- Demand / LifecycleInstance / StageInstance scope;
- optional ImplementationUnit scope;
- subject;
- knowledge type;
- natural-language question or objective;
- required vs optional;
- priority;
- satisfaction requirements;
- authority/trust expectations where applicable;
- derivation provenance;
- current satisfaction status.

Example (not a frozen schema):

```yaml
id: need-technical-dependencies
scope:
  demand: DEM-123
  stage_instance: technical-design/backend
  implementation_unit: checkout-api
subject: checkout-policy-dependencies
knowledge_type: relationships
question: Which components depend on the CheckoutPolicy contract?
required: true
priority: high
satisfaction:
  minimum_evidence: 1
  required_capabilities:
    - dependency-evidence
status: pending
```

## Versioned semantics and planning input

`ContextNeed` v2 remains a readable, lossless compatibility shape for the
currently derived id/type/requirement/status fields and its historical
derivation/provenance maps. Those opaque maps are not treated as a safe source
from which to invent subject, question, scope or satisfaction semantics.

`ContextNeed` v3 adds required `semantics` with typed:

- subject and question/objective;
- governed scope coordinates;
- satisfaction requirements.

The lifecycle/context foundation remains the owner of these values. Query
Planning and Context Resolver consume the v3 projection; they do not derive it
from `Demand`, reinterpret v2 metadata or turn it into provider/backend syntax.

Dynamic planning state is separate:

```text
ContextNeed
+ allowed governed context and explicit references
+ optional prior-pass observed evidence
-> QueryPlanningInput
-> QueryPlanningStrategy
-> ContextQueryPlan
```

Observed repository signals, prior-pass evidence, `pass_index` and
planner-inferred aliases never become part of `ContextNeed`. The Need remains a
stable lifecycle-owned snapshot across resolution passes.

Because a v2 reader cannot consume the added semantics without loss, v3 is an
explicit schema version rather than an additive field under the old version.
The v2 reader/round-trip remains supported. Upcasting v2 to v3 fails closed
when the typed semantics are unavailable instead of manufacturing values.

The configured lifecycle therefore uses persisted v3 Needs on the native
Context Resolution path automatically. Persisted v2 Needs and fresh lifecycle
configuration that supplies only legacy `context_need_kinds` remain v2
compatibility inputs, and mixed v2/v3 state fails closed. Resolver defaults may
help evaluate a legacy requirement but never become persisted lifecycle-owned
v3 semantics.

Slice 03/#43 owns future richer lifecycle derivation of v3 Needs from Stage,
scope, state and contract semantics. Context Resolution V2 is designed to
consume those Needs without Resolver redesign; it does not claim that #43's
richer derivation is implemented by issue #3.

## Required vs optional

A required need represents knowledge without which the work cannot be considered sufficiently grounded, unless a governed waiver is explicitly granted.

An optional need improves quality or confidence but may remain unresolved according to policy.

`required` and `priority` are independent dimensions.

Priority influences resolution order, retrieval budget and projection preference. Required controls whether work may proceed without satisfaction.

## Satisfaction

Satisfaction is explicit and verifiable.

Initial semantic statuses may include:

- `pending`;
- `satisfied`;
- `partially_satisfied`;
- `unresolved`;
- `waived`.

`satisfied` means sufficient knowledge was found according to the applicable satisfaction rule.

`waived` means the need was not sufficiently satisfied, but governed policy/decision/approval explicitly allowed continuation. A waiver must preserve rationale and provenance and must never be represented as successful information discovery.

`waived != satisfied`.

Candidate recovery is not satisfaction. A provider may retrieve a candidate,
the Resolver may admit it, and bounded global composition may retain it as
useful selected evidence while the candidate still fails the applicable
candidate x Need decision for relevance, grounding, authority, trust,
knowledge type, alignment, capability or structural query support. Only
qualifying candidate x Need decisions count toward `minimum_relevant` and
`target`; global selection alone grants neither coverage nor satisfaction.

Offline ground-truth recovery is a quality measurement outside ordinary
runtime authority. A benchmark label must not make a candidate satisfy a Need
that its governed runtime evidence does not satisfy. Therefore:

```text
retrieval / candidate recovery
!= global evidence selection
!= resolution satisfaction
!= projection satisfaction
!= permission to execute
```

## Sources that may satisfy a need

A ContextNeed may be satisfied through one or more governed sources, including:

- CanonicalDemandState;
- approved Artifacts;
- already selected Evidence;
- SourceArtifacts;
- direct repository/source references;
- configured knowledge providers;
- external systems;
- HumanInput.

HumanInput is a legitimate evidence/context source when provenance, authority and policy are preserved.

## HumanInput, Decision and Approval

Missing information and missing choice/authorization remain distinct.

```text
Missing information
  -> ContextNeed
  -> HumanInput may satisfy it

Choice required
  -> PendingAction: human_decision
  -> Decision

Authorization required
  -> PendingAction/Gate: human_approval
  -> Approval
```

A Decision or Approval must not be used to pretend that missing factual knowledge was found. A Decision/Approval may authorize a waiver or assumption, but the need remains semantically unsatisfied and is marked accordingly.

## ContextNeed and Gap

`Gap` and `ContextNeed` are distinct.

A Gap records a problem: some information, contract or understanding is missing or insufficient.

A ContextNeed formalizes what knowledge is needed to resolve or prevent that problem.

A Gap may derive one or more ContextNeeds.

A ContextNeed may also exist proactively without a prior Gap, for example because an ArtifactContract requires dependency knowledge before an `ImplementationUnitContext` can be valid.

Derivation origin should be preserved, for example:

```text
derived_from:
- stage: technical-design
- artifact_contract: implementation-unit-context@1
- gap: GAP-17
```

## ArtifactContract contribution

ArtifactContract may declare semantic knowledge requirements that contribute to ContextNeed derivation.

For example, a valid `ImplementationUnitContext` may require knowledge of:

- change targets;
- affected contracts;
- dependencies;
- existing patterns;
- required tests.

The runtime compares these requirements with current canonical knowledge and derives needs only for what remains insufficient.

ArtifactContract must not embed provider-specific queries.

## RoleProfile contribution

RoleProfile provides stable knowledge preferences/defaults. These are inputs to need derivation, not commands to always retrieve every preferred knowledge type.

The runtime should reuse already sufficient knowledge before generating new retrieval work.

This is `handoff over rediscovery` applied to context resolution.

## Resolution order and reuse

Before external discovery, the runtime should evaluate whether the need can already be satisfied from governed knowledge.

A typical reuse-first strategy is:

1. CanonicalDemandState;
2. approved Artifacts;
3. existing selected Evidence;
4. direct authoritative references;
5. configured providers;
6. HumanInput when appropriate.

This is a reuse strategy, not a universal authority ordering. Resolver authority/trust/ranking policies remain responsible for evidence evaluation.

## Iterative and targeted resolution

Resolution may occur in bounded passes.

```text
ContextNeed
  -> discovery/reference resolution
  -> satisfaction check
  -> targeted resolution for remaining unsatisfied portion
  -> final satisfaction check
```

Targeted resolution is therefore semantically driven by remaining unmet needs rather than by an unstructured instruction to "search more".

The number of passes and other budgets remain governed by policy.

## Resolution satisfaction vs projection satisfaction

A required need must remain satisfied after context projection, not merely after retrieval.

Two checks are therefore distinct:

### Resolution satisfaction

Did resolution find sufficient governed knowledge/evidence?

### Projection satisfaction

Did the final projected ContextView preserve sufficient evidence/knowledge for the need?

```text
ContextNeed
  -> Resolver
  -> Resolution Satisfaction
  -> ContextProjector
  -> Projection Satisfaction
  -> ContextView
```

If projection removes evidence required to satisfy a mandatory ContextNeed, the final ContextView is not valid for execution.

The runtime may respond by reallocating budget, compacting optional information, increasing an allowed budget, or blocking according to policy. It must not silently execute with lost required coverage.

Existing projection coverage telemetry and dynamic budget reallocation should be evolved rather than replaced.

## ContextNeed and CanonicalDemandState

CanonicalDemandState remains an operational index rather than a complete ContextNeed history store.

It may reference active/unresolved needs that are operationally relevant. Detailed resolution attempts, candidates and diagnostics may remain in dedicated resolution/audit records.

A separate `ContextNeedSet` domain entity is not required in v1; executions may simply operate over `ContextNeed[]` until a demonstrated need requires a stronger aggregate.

## ContextNeed and ContextView

ContextNeed describes what must be known.

Context resolution produces/chooses governed evidence and knowledge.

ContextProjector determines what of that material is actually delivered under budget and profile/policy constraints.

```text
ContextNeed
  -> Resolution
  -> Evidence / State / Artifacts / HumanInput
  -> ContextProjector
  -> ContextView
```

`ContextNeed != ContextView`.

## Unresolved needs

A required unresolved ContextNeed must not silently reach an executor.

Depending on lifecycle/stage policy it may produce or relate to:

- `Gap`;
- `Blocker`;
- HumanInput request;
- return to another Stage;
- explicit waiver by Decision/Approval;
- Stage failure.

The ContextNeed itself does not decide the lifecycle consequence.

Optional unresolved needs may be carried forward as known context limitations when policy allows.

## Developer strict-context example

A Developer consuming an approved `ImplementationUnitContext` and `BddSpecification` may initially have no new ContextNeeds because upstream handoff already satisfies the implementation information requirements.

If the Developer discovers missing technical context, the execution raises a governed `context_gap`. Policy may return work to Technical Lead or allow targeted resolution, depending on the configured lifecycle.

The existence of a Developer role does not imply broad rediscovery.

## Invariants

1. ContextNeed represents a specific information need for current governed work.
2. ContextNeed represents a knowledge delta, not all RoleProfile preferences.
3. ContextNeed is not ContextQuery.
4. ContextNeed is not a Provider.
5. ContextNeed is not ContextView.
6. ContextNeed is not Gap.
7. ContextNeed is not Human Decision.
8. ContextNeed is not Approval.
9. RoleProfile, StageDefinition, ArtifactContract, CanonicalDemandState and Gaps may contribute to derivation.
10. Already sufficient knowledge must not trigger unnecessary retrieval.
11. Required and priority are distinct dimensions.
12. Needs may be required or optional.
13. Satisfaction is explicitly verifiable.
14. `satisfied` and `waived` are distinct.
15. HumanInput may satisfy a ContextNeed with provenance/policy.
16. Decision/Approval do not automatically substitute missing information.
17. ArtifactContract may declare semantic requirements but not provider-specific queries.
18. RoleProfile provides preferences/defaults rather than blind search requirements.
19. ContextNeed resolution is provider-independent.
20. Resolution may be iterative/targeted and must be bounded by policy.
21. Required unresolved needs must not silently reach the executor.
22. Optional unresolved needs may proceed only as known limitations under policy.
23. Satisfaction is checked before and after projection.
24. ContextView must preserve required ContextNeed coverage.
25. Existing EvidenceRequirement/RequirementSatisfaction/resolver/projection coverage mechanisms evolve into this model rather than being discarded for a parallel implementation.
26. Evolution is incremental.
