# Context Resolution Foundation Review — Initial Audit

Status: **INITIAL AUDIT — no runtime redesign decision yet**

Tracks: #315

Baseline: `main@bf2040b7da29dde8ac6cd8bc1734dad16dadf48d`

## Purpose

This document is the first durable artifact of #315. It maps the current executable Context Resolution path and records semantic-loss candidates before any implementation treatment.

It is intentionally diagnostic. A row marked `CONCERN` is not automatically a defect; it means the current behavior needs an explicit contract decision. `BLOCKER CANDIDATE` means the behavior can violate the proposed foundation invariants if no higher-level contract justifies it.

## Current executable path

`ConfiguredLifecycleRuntime` currently assembles native ContextNeeds, creates `QueryPlanningInput` per Need, calls the deterministic planner, persists `ContextQueryPlan`, invokes the Resolver/providers, verifies persisted resolution, derives projection retention dependencies from satisfaction evidence, then projects a bounded ContextView.

High-level current path:

`ContextNeed -> QueryPlanningInput -> DeterministicQueryPlanningStrategy -> ContextQueryPlan v3 -> ContextResolutionRequest -> KnowledgeSearchProvider -> SearchIntent -> backend query -> SearchResult -> EvidenceCandidate -> Resolver -> RequirementSatisfaction -> ContextProjector -> ContextView`

## Transformation map v0

| ID | Boundary | Current owner / code | Must survive | Current observation | Initial classification |
|---|---|---|---|---|---|
| T0 | governed work -> ContextNeed | lifecycle/context; `lifecycle/configured.py`, ContextNeed contracts | Need identity, kind, scope, satisfaction policy, provenance | scoped implementation fallback constructs semantics from `kind + unit.scope`; other Needs may come configured/governed artifacts | REVIEW |
| T1 | ContextNeed -> QueryPlanningInput | `lifecycle/configured.py`, `context/resolution.py` | exact Need semantics, scope, requested identifiers, explicit refs, governed refs | `need.semantics` is passed directly; `unit.scope` becomes requested identifier when present | GOOD BASELINE / REVIEW RICHNESS |
| T2 | QueryPlanningInput -> ContextQueryPlan | `context/query/strategies.py`, `context/query/planning.py` | Need semantic lineage, provenance, protected/required meaning, bounded retrieval expansion | deterministic planner decomposes phrases/identifiers, ranks signals, builds provenance and `signal_groups` | CONCERN |
| T3 | ContextQueryPlan -> provider-facing query | `knowledge/search.py` | whatever acquisition semantics are required to retrieve the Need faithfully | `KnowledgeSearchProvider` constructs `SearchIntent` from exact/semantic/hint/signals only; `signal_groups` and signal provenance are not part of `SearchIntent` | BLOCKER CANDIDATE |
| T4-L | SearchIntent -> lexical backend query | `knowledge/backends/solr.py`, `knowledge/backends/opensearch.py`, `knowledge/projection_semantics.py` | signal type, structural field intent, any required boolean/branch meaning | signals are mapped to typed fields; top-level matching is broad OR / should+minimum_should_match=1 | CONCERN |
| T4-D | SearchIntent -> dense query text | `knowledge/embedding.py` | semantic meaning required for dense acquisition | serializer preserves signal classes but flattens provenance/group/branch meaning into exact/reference/semantic/hint lists | CONCERN |
| T5 | backend result -> SearchResult -> EvidenceCandidate | backend + `KnowledgeSearchProvider` normalization | source identity, revision, checksum, query-match evidence, capabilities, relationships, scores | normalization preserves substantial diagnostics/provenance; deeper loss audit pending | REVIEW |
| T6 | repository/index facts -> canonical relationships | repository evidence/projection semantics | relation type, target, proof/provenance, language-neutral meaning | several neutral structural facts exist; `tests` derivation needs language-general proof review | CONCERN |
| T7 | EvidenceCandidate + QueryPlan -> grounding/alignment | `context/resolution.py` | no self-grounding, Need-owned authority, relationship evidence, candidate-specific match proof | self-originated repository observation is explicitly rejected; grouped alignment reuses plan groups after acquisition | GOOD GUARD + COUPLING REVIEW |
| T8 | alignment/grounding -> RequirementSatisfaction | `context/resolution.py` | canonical Need obligation, required capabilities, minimum relevance, provenance | satisfaction depends partly on query-plan semantics; must prove it evaluates Need meaning rather than planner accidents | BLOCKER CANDIDATE |
| T9 | satisfaction -> retention dependencies | lifecycle/configured resolution verification | exact proof/support dependency closure | selected evidence and `supporting_evidence_refs` are validated before projection | GOOD BASELINE |
| T10 | governed evidence -> Projection | `context/models.py`, lifecycle projection policy | required evidence closure, hard limits, deterministic representation | current Projection is bounded and preserves evidence requirements/retention; richer ContextProfile is not active | REVIEW, NOT CURRENT ROOT CAUSE |
| T11 | Projection -> ContextView | ContextProjector / ContextView contracts | checksum/provenance, delivered evidence, lost-coverage telemetry | existing 006 heterogeneous failures can occur before this boundary | PARK FOR FOUNDATION REVIEW |

## Semantic Loss Ledger v0

| Loss ID | Boundary | Semantic fact | Before | After | Loss | Is it justified today? |
|---|---|---|---|---|---|---|
| L-001 | T1 | `ContextNeedSemantics` object | canonical Need semantics | same object in QueryPlanningInput | none observed | yes |
| L-002 | T2 | full natural-language subject authority | subject/objective/question | selected planner signals + provenance | potentially partial | **unresolved** |
| L-003 | T2 | semantic phrase coverage | arbitrary phrase | bounded phrases / identifiers / terms | intentional lossy planning | boundedness justified; authority impact unresolved |
| L-004 | T2 batch | per-Need signal capacity | one Need can use full planner cap | cap divided across sibling Needs | yes | acquisition boundedness plausible; semantic-authority effect unresolved |
| L-005 | T3 | `signal_groups` | persisted in ContextQueryPlan v3 | absent from SearchIntent | yes | **not currently justified** |
| L-006 | T3 | signal provenance knowledge kind | persisted alongside plan signals | not part of SearchIntent | yes | acquisition may not need authority provenance, but fidelity must be explicit |
| L-007 | T4-L | boolean/branch semantics | potentially grouped plan | broad top-level OR/should | yes | **unresolved**: may be correct high-recall behavior, but must be contract-owned |
| L-008 | T4-D | branch/provenance semantics | plan has grouping/provenance | dense text groups only by signal type | yes | **unresolved** |
| L-009 | T7 | planner inference authority | planner aliases exist | grouped alignment distinguishes Need-owned vs planner-only | authority intentionally restricted | yes, protective |
| L-010 | T7 | observed self-grounding | grounded observed signal may point to same candidate | same-source observation rejected as grounding | information intentionally rejected | yes, protective |
| L-011 | T8 | canonical Need meaning | ContextNeed semantics upstream | satisfaction uses requirement + candidate + query-plan evidence | possible mediation by planner | **unresolved / critical** |
| L-012 | T10 | optional evidence verbosity | selected governed evidence | bounded/possibly compacted ContextView | yes | expected Projection responsibility if proof meaning is preserved |

## Finding F-001 — QueryPlan is richer than SearchIntent

**Status: BLOCKER CANDIDATE**

`ContextQueryPlan v3` persists `signal_groups` and `signal_provenance`. `KnowledgeSearchProvider.resolve()` constructs `SearchIntent` only from `request.query.exact_terms`, `semantic_terms`, `hints`, and `signals`.

Therefore the provider-facing acquisition contract cannot currently express all grouping/provenance semantics present in the durable plan.

This does not yet prove SearchIntent must contain the full plan. It does prove that the loss is currently implicit and must be classified.

Questions:

- Are signal groups only Satisfaction semantics, or acquisition semantics too?
- If acquisition deliberately uses broad OR for recall, should that be explicit in a separate RetrievalQuery contract?
- If a backend can preserve a branch/conjunction, how is fidelity represented?

## Finding F-002 — Lexical acquisition is intentionally broad, but the contract does not say how broad

**Status: CONCERN**

Solr compiles typed signal clauses and combines them at top level with OR semantics. OpenSearch uses bool `should` with `minimum_should_match: 1`.

This may be a valid high-recall policy. The problem is not OR itself; the problem is that current provider-facing contracts do not explicitly distinguish:

- canonical Need meaning;
- retrieval alternatives;
- retrieval conjunctions;
- supporting expansion;
- high-recall broadening.

Until that distinction exists, it is difficult to tell semantic loss from intentional recall expansion.

## Finding F-003 — Dense serialization is deterministic but semantically under-specified

**Status: CONCERN**

`ProjectionV3EmbeddingSerializer.serialize_query()` produces deterministic text grouped as:

`exact -> reference -> semantic -> hint`

This is good for replay and audit, but determinism alone does not establish semantic adequacy. The serializer does not preserve `signal_groups` or provenance class as first-class meaning.

The foundation review must decide whether dense retrieval should embed:

- canonical Need meaning directly;
- a retrieval projection of the Need;
- planner expansions;
- intent-conditioned hints;
- or a bounded combination with explicit roles.

Do not change the embedding model while answering this question.

## Finding F-004 — Planner budget can vary with sibling Needs

**Status: CONCERN**

`DeterministicQueryPlanningStrategy.plan_many()` divides one `max_query_signals` budget across all planning inputs.

That can legitimately bound acquisition work, but the invariant should be:

> sibling Needs may reduce retrieval breadth; they must not change the epistemic meaning/authority of the Need that remains.

Property/metamorphic tests should plan the same Need alone and in larger batches and compare canonical semantic lineage separately from retrieval breadth.

## Finding F-005 — Planner output participates in both search and Satisfaction

**Status: BLOCKER CANDIDATE**

`_grouped_query_alignment()` distinguishes authority-bearing Need groups from planner-only and observed groups. This is a strong anti-self-grounding guard.

However, because the planner decides which semantic fragments become `context_need_semantic` vs `planner_inferred_alias`, a lossy decomposition can affect later satisfaction.

The review must separate two questions:

1. What retrieval representation helps find evidence?
2. What canonical Need semantics are authoritative for proving that evidence satisfies the Need?

A future design may keep one physical contract if it can prove those responsibilities remain explicit, but they must not be accidentally coupled.

## Finding F-006 — Existing self-grounding protection is a foundation strength

**Status: KEEP / REGRESSION GUARD**

`_evaluate_need_grounding()` rejects self-originated repository observations as Need grounding and requires independent grounding, requested-identifier observation, explicit reference resolution, governed reusable evidence, or compatible relationship evidence as applicable.

The foundation review must not 'fix recall' by weakening this guard.

## Finding F-007 — ContextProfile is downstream and should remain parked

**Status: NON-BLOCKING / PARK**

The current failure family can stop before Projection. Therefore rich ContextProfile/ContextView treatment is not a valid workaround for upstream query/satisfaction uncertainty.

The refined #303 contract remains useful but should resume only after governed evidence reaches Projection with foundation invariants intact.

## Initial invariants to encode in tests

### Need / planning

- equivalent textual forms cannot silently change Need authority class;
- adding a sibling Need cannot silently remove canonical semantic lineage;
- planner aliases remain non-authoritative even if retrieved;
- observed repository signals never self-ground;
- protected/required semantic facts either survive or fail explicitly.

### Query translation

- every semantic feature has per-backend fidelity: exact/equivalent/partial/unsupported;
- no required semantic feature is silently dropped;
- broadening from conjunction to OR, if allowed, is explicit and test-visible;
- dense query serialization has a stable documented semantic input contract.

### Satisfaction

- retrieval rank/score never creates satisfaction;
- planner expansion alone never creates authority;
- Satisfaction can explain which canonical Need fact the evidence supports;
- mutation/removal of authoritative Need lineage causes an invariant test to fail.

## Validation plan — no new benchmark family

1. **Property-based:** form/length/case/punctuation/identifier variants, multiple Needs, follow-up signals.
2. **Metamorphic:** transformations with known semantic invariants.
3. **Mutation:** remove provenance/groups/revision/grounding/required flags and require failures.
4. **Cross-backend conformance:** compare semantic fidelity rather than rank equality.
5. **Adversarial false-positive:** attempt self-grounding, alias authority, unsupported translation, stale/current confusion.
6. **Existing heterogeneous benchmarks last:** use them only to falsify the corrected/frozen foundation.

## Open decisions

Do not implement these choices until the audit resolves them:

- whether canonical Need meaning needs a first-class representation distinct from retrieval projection;
- whether SearchIntent should evolve or be replaced/succeeded by a richer backend-neutral retrieval query contract;
- whether `signal_groups` are acquisition semantics or Satisfaction-only semantics;
- whether lexical OR broadening is canonical default or adapter behavior with reported fidelity;
- what exactly is embedded for dense acquisition;
- which planner provenance classes Satisfaction may consume;
- whether signal budget should be per Need, batch-wide only for acquisition, or split into canonical-vs-expansion budgets;
- how language-specific extractors prove canonical `tests/tested_by` relationships.

## Current decision

**No runtime fix yet.**

The code audit already justifies the #315 gate, but not a redesign. The next step is to complete the ledger across normalization, relationship derivation, Resolver/Satisfaction and Projection, then encode invariants that can falsify the current contracts.

Possible final classifications remain:

- `FOUNDATION_COMPATIBLE`
- `CONTRACT_REFINEMENT_REQUIRED`
- `FOUNDATION_REWORK_REQUIRED`
