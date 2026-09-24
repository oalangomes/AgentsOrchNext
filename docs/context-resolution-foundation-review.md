# Context Resolution Foundation Review — Foundation Correction Plan

Status: **END-TO-END AUDIT COMPLETE — minimal contract refinement planned; no runtime change in this review**

Tracks: #315

Baseline: `main@bf2040b7da29dde8ac6cd8bc1734dad16dadf48d`

## Purpose

This document is the durable audit and implementation handoff for #315. It maps the current executable Context Resolution path, records the falsification evidence, and defines the smallest coherent correction sequence.

It is intentionally diagnostic. A row marked `CONCERN` is not automatically a defect; it means the current behavior needs an explicit contract decision. `BLOCKER CANDIDATE` means the behavior can violate the proposed foundation invariants if no higher-level contract justifies it.

## Current executable path

`ConfiguredLifecycleRuntime` currently assembles native ContextNeeds, creates `QueryPlanningInput` per Need, calls the deterministic planner, persists `ContextQueryPlan`, invokes the Resolver/providers, verifies persisted resolution, derives projection retention dependencies from satisfaction evidence, then projects a bounded ContextView.

High-level current path:

`ContextNeed -> QueryPlanningInput -> DeterministicQueryPlanningStrategy -> ContextQueryPlan v3 -> ContextResolutionRequest -> KnowledgeSearchProvider -> SearchIntent -> backend query -> SearchResult -> EvidenceCandidate -> Resolver -> RequirementSatisfaction -> ContextProjector -> ContextView`

## Transformation map v0

| ID | Boundary | Current owner / code | Must survive | Current observation | Initial classification |
|---|---|---|---|---|---|
| T0 | governed work -> ContextNeed | lifecycle/context; `lifecycle/configured.py`, ContextNeed contracts | Need identity, semantic predicate, kind, scope, satisfaction policy, provenance | fresh scoped ImplementationUnit stages synthesize v3; fresh unscoped stages with only `context_need_kinds` route through v2 compatibility unless v3 Needs were already persisted | CONTRACT / MIGRATION GAP |
| T1 | ContextNeed -> QueryPlanningInput | `lifecycle/configured.py`, `context/resolution.py` | exact Need semantics, scope, requested identifiers, explicit refs, governed refs | `need.semantics` is passed directly; `unit.scope` becomes requested identifier when present | GOOD BASELINE / REVIEW RICHNESS |
| T2 | QueryPlanningInput -> ContextQueryPlan | `context/query/strategies.py`, `context/query/planning.py` | Need semantic lineage, provenance, protected/required meaning, bounded retrieval expansion | deterministic planner decomposes phrases/identifiers, ranks signals, builds provenance and `signal_groups` | CONCERN |
| T3 | ContextQueryPlan -> provider-facing query | `knowledge/search.py` | whatever acquisition semantics are required to retrieve the Need faithfully | `KnowledgeSearchProvider` constructs `SearchIntent` from exact/semantic/hint/signals only; `signal_groups` and signal provenance are not part of `SearchIntent` | BLOCKER CANDIDATE |
| T4-L | SearchIntent -> lexical backend query | `knowledge/backends/solr.py`, `knowledge/backends/opensearch.py`, `knowledge/projection_semantics.py` | signal type, structural field intent, any required boolean/branch meaning | signals are mapped to typed fields; top-level matching is broad OR / should+minimum_should_match=1 | CONCERN |
| T4-D | SearchIntent -> dense query text | `knowledge/embedding.py` | semantic meaning required for dense acquisition | serializer preserves signal classes but flattens provenance/group/branch meaning into exact/reference/semantic/hint lists | CONCERN |
| T4-F | lexical+dense -> fused candidate pool | `knowledge/fusion.py` + backend adapters | channel identity, deterministic rank evidence, no invented lexical proof | shared RRF combines ranks only; channel ranks/contributions/fingerprints are preserved; dense-only candidates receive no lexical `QueryMatchEvidence` | FOUNDATION-COMPATIBLE / KEEP |
| T5 | backend result -> SearchResult -> EvidenceCandidate | backend + `KnowledgeSearchProvider` normalization | source identity, revision, checksum, query-match evidence, capabilities, relationships, scores | `_normalize_search_result()` preserves the material typed fields nearly 1:1; matched signals are additionally retained in metadata | GOOD BASELINE |
| T6 | repository/index facts -> canonical relationships | repository evidence/projection semantics | relation type, target, proof/provenance, language-neutral meaning | canonical `TestTargetEvidence`/`tests` relation is backend-neutral, but `_derive_test_targets()` currently promotes only proven dynamic-import calls from classified test sources | CONTRACT COVERAGE GAP |
| T7 | EvidenceCandidate + QueryPlan -> grounding/alignment | `context/resolution.py` | no self-grounding, Need-owned authority, relationship evidence, candidate-specific match proof | self-originated observations are rejected; requested identifiers require source observation; Need semantic groups require candidate-specific query-match evidence | STRONG GUARD / SEMANTIC-OWNER REVIEW |
| T8 | alignment/grounding -> RequirementSatisfaction | `context/resolution.py` | canonical Need obligation, required capabilities, minimum relevance, provenance | `EvidenceRequirement` has no subject/question/objective predicate; native semantic alignment is carried through `ContextQueryPlan.signal_groups` and provenance | CONFIRMED CONTRACT COUPLING |
| T9 | satisfaction -> retention dependencies | Resolver selection + lifecycle verified-report adapter | exact proof/support dependency closure | typed support refs are selected atomically, verified against selected evidence, converted to neutral retention dependencies, then re-evaluated after Projection | STRONG BASELINE |
| T10 | governed evidence -> Projection | `context/models.py`, lifecycle projection policy | required evidence closure, hard limits, deterministic representation | required anchors are keyed by pre-projection `satisfied_requirements`, support closure is protected, truncation/closure loss is telemetry-visible, and native lifecycle recomputes Satisfaction after Projection | FAIL-CLOSED BASELINE / LATENT PROFILE PRECEDENCE REVIEW |
| T11 | Projection -> ContextView | lifecycle ContextView + stage gate | checksum/provenance, delivered evidence, lost-coverage telemetry | required post-projection loss blocks the stage before ContextView recording/execution; optional loss remains explicit limitation | GOOD FAIL-CLOSED GATE |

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
| L-013 | T5 | typed retrieval evidence | `SearchResult` source/ref/revision/checksum/capabilities/observations/relationships/query_matches | corresponding `EvidenceCandidate` fields | no material loss found | yes |
| L-014 | T6 | canonical test-target proof coverage | generic `TestTargetEvidence` contract | only dynamic-import call derivation currently emits it | capability coverage loss | **not acceptable as generalization proof; not false authority** |
| L-015 | T8 | Need semantic predicate | `ContextResolutionRequirement.need_semantics` remains intact | candidate × Need evaluator consumes `EvidenceRequirement` + QueryPlan-derived semantic groups rather than the stable semantic object directly | compiled indirection | **safe only if compiled proof basis is lossless and invariant to retrieval heuristics** |
| L-016 | T8 | question/objective authority | stable ContextNeed fields | only `context_need_subject` can become `context_need_semantic`; question/objective are non-authoritative for grouped Need alignment | yes | **unresolved: may be deliberate but type contract does not make hierarchy obvious** |
| L-017 | T9 | concrete proof dependencies | satisfying decision + witness candidates | typed `supporting_evidence_refs` + `ProjectionRetentionDependency` | no silent loss when valid | yes |
| L-018 | T10 | truncated required evidence | selected required item | item may be truncated but is excluded from retained post-projection evidence and Satisfaction is recomputed | content loss | yes, fail-closed |
| L-019 | T10 | profile exclusion vs required evidence | evidence requirement + profile filters | filtering occurs before required-order/protection | potential loss | **latent only in current native path; must be resolved before rich ContextProfile runtime** |
| L-020 | T4-F | channel score semantics | lexical/dense ranks + normalized/raw scores | RRF rank contributions | raw score magnitude discarded by RRF | yes; RRF is explicitly rank-based and auditable |
| L-021 | T4-F/T8 | dense-only semantic similarity | dense rank/similarity can admit candidate | no lexical matched terms/signals/query matches are fabricated | proof intentionally absent | yes, protective; may cause false-negative Satisfaction without another proof path |
| L-022 | T4-F | cross-backend fusion semantics | Solr/OpenSearch lexical+dense; Qdrant sparse+dense | common `FusionInput -> RRF` contract | backend channel mechanics differ, fusion meaning preserved | yes, subject to channel-level fidelity review |
| L-023 | T0 | native Need semantics availability | lifecycle stage `context_need_kinds` | unscoped fresh stages may materialize ContextNeed v2 without typed semantics | yes | compatibility is deliberate; native-foundation coverage is incomplete |
| L-024 | T0/T8 | grounding standard | v3 Need path requires Need-specific proof | v2 compatibility with no QueryPlan reports `legacy_evaluation` grounding | semantic-strength difference | valid only as explicit compatibility, not as native foundation equivalence |
| L-025 | T0/T2 | ImplementationUnit retrieval intent | unit has `scope`, `depends_on`, repository/discovery provenance | v3 generated Need subject uses `kind + unit.scope`; planning requested identifier is only `unit.scope` | potentially lossy | **unresolved: depends_on/provenance may belong to governed handoff rather than retrieval, but omission must be deliberate** |
| L-026 | T2 | long natural-language Need subject | arbitrary subject | planner semantic phrases contain at most 3 informative words within a 5-token window; only exact subject or identifier-derived components can become `context_need_semantic` | yes | **not safe as canonical semantic representation** |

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

## Finding F-016 — ContextNeed v3 is not yet the universal fresh-lifecycle path

**Status: CONTRACT / MIGRATION GAP**

`ContextNeed` defaults to schema v2. In `_resolve_context()`, fresh v3 Needs are synthesized automatically only when the current stage has an `ImplementationUnit` scope.

For a fresh unscoped stage with no persisted Need records, `_resolve_context()` deliberately delegates to `_resolve_context_v2_compatibility()`.

This means reference lifecycle stages such as `technical-discovery` can still execute through the v2 compatibility foundation unless another governed path pre-recorded v3 Needs.

The compatibility method explicitly says it preserves Slice01/02 v2 behavior **without inventing typed semantics**. That is correct for historical compatibility. The concern is using the same compatibility path for fresh work while attempting to certify ContextNeed v3 as the generalized native foundation.

This creates two active epistemic regimes:

`v2 compatibility`
- ContextNeed has no typed `ContextNeedSemantics`;
- query is built from Demand goal/intent/target/constraints plus optional scope inputs;
- `evaluate_existing_evidence()` evaluates without a Need-specific QueryPlan;
- `_evaluate_need_grounding()` returns `legacy_evaluation` when no QueryPlan and native evaluation is false;
- scalar query alignment can participate directly.

`v3 native`
- typed Need semantics are persisted;
- QueryPlanningInput/ContextQueryPlan are durable;
- Need-owned vs planner/observed provenance is explicit;
- grounding is fail-closed and Need-specific;
- post-projection Satisfaction is re-evaluated using the plan.

These are not semantically equivalent modes.

#315 should not delete v2 replay/compatibility. It should decide the boundary:

> historical v2 remains readable/replayable, while new native lifecycle work should have one explicit governed owner that derives v3 Need semantics before Context Resolution.

If we cannot derive meaningful v3 semantics for an unscoped stage, that should be explicit configuration/capability debt rather than a silent fallback being treated as equivalent product behavior.

## Finding F-017 — Fresh scoped v3 Needs are minimal projections of ImplementationUnit

**Status: CONCERN / OWNERSHIP DECISION**

For scoped stages, the generated v3 semantics are currently:

`subject = "{kind} for {unit.scope}"`

`objective = "Resolve {kind} context for implementation unit {unit.scope}"`

and every Need gets:

`requested_identifiers = (unit.scope,)`.

`_scope_query_inputs()` similarly exposes only `unit.scope` and optional `repository_ref`.

The canonical `ImplementationUnit` also contains `depends_on`, `technical_discovery_ref`, set provenance and structured provenance, but those facts are not automatically compiled into v3 QueryPlanningInput. The reusable unit evidence is available separately.

This may be correct: dependencies and discovery evidence should not automatically become query expansion just because they exist. But the current system has no explicit contract saying which ImplementationUnit facts are:

- canonical Need semantics;
- retrieval anchors;
- governed reusable evidence only;
- or deliberately excluded from retrieval.

That ownership must be explicit before we conclude the query itself is weak.

## Finding F-018 — The planner cannot be the lossless representation of arbitrary natural-language Need meaning

**Status: CONFIRMED**

`plan_query_terms()` is intentionally a bounded retrieval planner. For ordinary semantic text it:

- tokenizes and classifies words;
- treats conjunction/function words as phrase boundaries;
- generates multiword candidates with at most **3 informative words** inside a bounded window of at most 5 tokens;
- ranks and cuts them under a signal budget;
- may add aliases/translation expansions;
- protects structural identifiers/paths preferentially.

`_need_semantic_provenance_kind()` then grants `context_need_semantic` only when:

1. a signal is directly from `context_need_subject` and its normalized value equals the whole subject; or
2. it is an identifier-derived component whose `derived_from` equals the whole subject.

Therefore a natural-language subject longer than the planner's phrase representation can legitimately have **no lossless `context_need_semantic` signal at all**, while shorter/identifier-shaped equivalents do.

This confirms the architectural issue behind the heterogeneous failure:

> the retrieval planner is a deliberately lossy compiler, but it is currently also being asked to carry the lossless semantic basis needed by native Satisfaction.

The correct conclusion is **not** to keep extending phrase length until every benchmark passes. Phrase windows, aliases and ranking are retrieval policy. Canonical Need meaning must survive independently of those heuristics.

## Finding F-015 — Fusion is not currently the semantic-loss root cause

**Status: FOUNDATION-COMPATIBLE / KEEP, with one explicit proof limitation**

The shared `FusionKernel` is pure, backend-neutral and deterministic. RRF uses only channel rank:

`lexical contribution = 1 / (k + lexical_rank)`
`dense contribution = 1 / (k + dense_rank)`
`fused score = lexical contribution + dense contribution`

with frozen default `k=60`, deterministic tie-breaking, input/output fingerprints and per-channel contribution telemetry.

This has two useful consequences:

1. raw lexical and dense score magnitudes do not need to be directly comparable for RRF;
2. fusion itself cannot manufacture Need authority; it only reorders/admits the candidate pool.

Solr and OpenSearch hybrid paths preserve an important epistemic distinction:

- if the candidate appeared lexically, matched terms/signals and typed `QueryMatchEvidence` are retained;
- if the candidate is dense-only, `matched_terms`, `matched_signals` and `query_matches` remain empty;
- dense similarity may populate `query_alignment_score`, but it is not relabeled as lexical/structural proof.

Qdrant hybrid behaves analogously: sparse participation produces typed match evidence; dense-only participation does not.

For native v3 plans, this matters because `_effective_requirement_alignment()` checks `_grouped_query_alignment()` before falling back to the provider's scalar `query_alignment_score`. Authority-bearing `context_need_semantic` groups require candidate-specific query-match evidence. Therefore a dense-only candidate with high similarity **cannot bypass the Need semantic proof requirement merely through its dense score**.

That is a strong false-positive guard.

The tradeoff is a possible false negative: dense retrieval may correctly surface a semantically relevant candidate, but dense similarity alone cannot prove the candidate satisfies an authority-bearing Need branch. Such a candidate needs another acceptable proof path: requested identifier observation, explicit reference, governed evidence, compatible/corroborated relationship, or actual lexical/structural match evidence.

This is not evidence to weaken RRF or promote dense score to authority. It reinforces F-010: the product needs a clearer **Need-owned semantic proof contract** distinct from acquisition relevance.

Conclusion for the current audit:

`query formulation / semantic proof ownership = active foundation concern`

`RRF fusion kernel = not the root cause found here`

## Finding F-008 — SearchResult normalization is a strong boundary

**Status: KEEP / REGRESSION GUARD**

`_normalize_search_result()` preserves the material backend-neutral evidence contract:

- result id/provider/source/source_ref;
- knowledge type and content;
- provider score and query-alignment score;
- capabilities plus capability provenance;
- matched terms and reasons;
- line range, revision and checksum;
- trust/source type/authority hints;
- typed observations;
- relationships with type/target/confidence/discovered-from;
- `QueryMatchEvidence`.

`matched_signals` is also copied into metadata for diagnostics. No material semantic loss was found in T5 itself.

This narrows the current foundation concern: the larger losses happen before normalization (query formulation/translation) or after it (relationship proof coverage / Need semantic evaluation), not because `SearchResult -> EvidenceCandidate` throws away the evidence needed by the Resolver.

## Finding F-009 — Canonical `tests` meaning is neutral; its derivation coverage is not

**Status: CONTRACT COVERAGE GAP**

`TestTargetEvidence` is a good backend-neutral contract: it records target source/symbol, binding, import/call lines and resolution. Projection converts that canonical evidence to a `tests:<target>` relation independently of Solr/OpenSearch/Qdrant.

However, `_derive_test_targets()` currently states and implements:

> promote only proven dynamic-import calls in already classified test sources.

It builds candidates only for `ImportEvidence.kind == dynamic`, repository-local `./`/`../` sources, and `CallEvidence.resolution == dynamic_import_binding`.

Therefore the canonical relation contract generalizes better than the extractor implementation. Static Python/Dart/Java/JS imports may expose enough structural evidence, but they cannot currently produce the same canonical `tests` proof through this function.

This should be treated as a **false-negative/generalization capability gap**, not a reason to weaken relation authority. The Resolver's corroboration is intentionally strict: a `tests` relation must resolve to an unambiguous canonical repository target at the same revision with a concrete code witness.

## Finding F-010 — Satisfaction semantic ownership is currently split across ContextNeed and QueryPlan

**Status: CONFIRMED CONTRACT COUPLING**

`ContextNeedSemantics` owns:

`subject + question + objective + scope + satisfaction requirements`.

`ContextResolutionRequirement` correctly preserves that `need_semantics` object unchanged. This is an important existing strength and means the Resolver input does **not** lose the canonical Need snapshot.

However, `ContextNeedSatisfactionRequirements.evidence_requirement()` compiles the numeric/type/capability portion to `EvidenceRequirement`, while `_build_satisfaction_matrix()` / `evaluate_requirement_satisfaction()` receive that `EvidenceRequirement` plus the `ContextQueryPlan`. The stable `ContextResolutionRequirement.need_semantics` is not itself part of the candidate × Need alignment evaluation.

For native Need evaluation, `_effective_requirement_alignment()` therefore relies on the persisted `ContextQueryPlan`; for schema v2+ plans it delegates to `_grouped_query_alignment()`. That function treats groups whose provenance is `requested_identifier` or `context_need_semantic` as authority-bearing Need alignment and deliberately prevents planner-only/observed pivots from manufacturing authority.

The protection is good. The coupling is the issue to decide:

> QueryPlanning is allowed to produce a bounded/lossy retrieval projection, but its accepted plan also carries the authority-bearing semantic proof basis used by Satisfaction.

A compiled proof basis inside `ContextQueryPlan` is not inherently wrong. It becomes wrong when the proof basis can disappear or change because retrieval heuristics, phrase windows or signal budgets changed.

The smallest likely refinement is therefore **not** necessarily to make Satisfaction parse raw `ContextNeedSemantics` directly. It is to ensure that the durable plan (or another existing versioned seam) preserves a lossless, Need-derived proof basis separately from lossy acquisition signals. Exact type/schema remains undecided.

## Finding F-011 — `subject`, `question` and `objective` do not currently have equal epistemic status

**Status: CONTRACT AMBIGUITY**

Current tests explicitly require `context_need_semantic` provenance to come from `context_need_subject`. `context_need_question`, `context_need_objective`, repository aliases and generic planner origins cannot gain Need alignment authority through this path.

That can be a sound design if the intended contract is:

`subject = canonical semantic predicate`
`question/objective = explanatory/retrieval context only`.

But `ContextNeedSemantics` currently presents all three as stable semantics without encoding that hierarchy in the type.

#315 must decide and document one of two directions:

1. subject is explicitly the only authority-bearing semantic predicate, with question/objective classified as non-authoritative descriptive context; or
2. Need meaning can require structured semantics from more than subject, in which case the current provenance rule is incomplete.

Do not simply promote question/objective signals to authority; that would change the epistemic model without proof.

## Finding F-012 — Grounding remains strongly fail-closed

**Status: KEEP / REGRESSION GUARD**

`_evaluate_need_grounding()` has several useful independent proof paths and explicit negative behavior:

- verified governed reusable evidence can ground;
- compatible relationships can ground only with causal association;
- an exact reference must actually resolve a plan reference;
- grounded signals must have candidate-specific supporting values;
- an observed-repository signal cannot ground the candidate that originated that observation;
- an ungrounded requested identifier may ground only when the candidate source independently exposes that identifier;
- otherwise native evaluation fails with `no_need_specific_evidence_support` or an explicit requested-identifier failure.

These guards should be preserved through any query/Satisfaction contract refinement.

## Finding F-013 — Projection is safer than the upstream path

**Status: GOOD FAIL-CLOSED BASELINE**

The native lifecycle does not trust Projection telemetry alone. After `ContextProjector.compose()` it:

1. treats truncated items as unavailable for retained evidence;
2. retains only Need associations whose candidates survived;
3. re-runs `evaluate_need_evidence()` on retained evidence using the same query plans and associations;
4. marks required/optional Needs again;
5. records post-projection Satisfaction facts;
6. blocks the stage with `projection_coverage_lost` before ContextView recording/execution when a required Need is lost.

`ProjectionRetentionDependency` also protects concrete supporting candidates used by pre-projection Satisfaction; incomplete closure becomes explicit loss rather than authority.

This means T9–T11 currently satisfy the desired safety direction: bounded Projection may lose content, but it does not silently convert incomplete proof into successful execution.

## Finding F-014 — Rich ContextProfile still has a latent precedence issue to solve

**Status: LATENT / #303 DEPENDENCY**

`ContextProjector.compose()` applies `state_exclude` filtering before computing required-item ordering and retention protection. The current lifecycle-native `ContextProjectionPolicy` created in `_project_context()` does not populate `state_exclude`, so this is **not the current heterogeneous failure**.

However, before #303 rich ContextProfile becomes runtime-active, the compiled effective policy must enforce the already-agreed precedence:

`required evidence / retention closure > ContextProfile representation/omission preference`.

Otherwise a future profile exclusion could remove a required item before it becomes protected. Post-projection re-evaluation would still fail closed, but the profile would create avoidable coverage loss.

## T5–T10 interim classification

| Boundary | Classification | Why |
|---|---|---|
| T0 Need derivation / compatibility | **CONTRACT REFINEMENT REQUIRED** | fresh lifecycle can use two non-equivalent epistemic modes; v3 derivation is not universal |
| T2 planner as semantic carrier | **CONTRACT REFINEMENT REQUIRED** | bounded retrieval heuristics cannot serve as the lossless canonical Need representation |
| T4-F fusion | **FOUNDATION-COMPATIBLE / KEEP** | deterministic rank fusion preserves channel identity; dense-only evidence is not forged into lexical proof |
| T5 normalization | **FOUNDATION-COMPATIBLE** | typed evidence/provenance survives normalization |
| T6 canonical relationship contract | **DIRECTIONALLY COMPATIBLE** | neutral contract is sound; extractor proof coverage is too narrow |
| T7 grounding | **FOUNDATION-COMPATIBLE / KEEP** | independent grounding and anti-self-grounding are strong |
| T8 Satisfaction semantic ownership | **CONTRACT REFINEMENT LIKELY** | concrete Need meaning is mediated by planner output rather than an explicit Need-owned semantic proof contract |
| T9 proof-dependency retention | **FOUNDATION-COMPATIBLE / KEEP** | typed support closure is durable and verified |
| T10/T11 Projection gate | **FOUNDATION-COMPATIBLE / KEEP** | post-projection Satisfaction revalidation blocks silent coverage loss |

At this point the evidence is leaning toward **`CONTRACT_REFINEMENT_REQUIRED` rather than `FOUNDATION_REWORK_REQUIRED`**. The Resolver safety model, evidence normalization, proof dependencies and Projection fail-closed behavior are worth preserving. The main architectural uncertainty is the semantic ownership boundary between `ContextNeedSemantics`, QueryPlanning and RequirementSatisfaction.

This is still an interim classification until invariant tests attempt to falsify it.

## Finding F-019 — Projection v3 is truthful and backend-neutral, but intentionally incomplete

**Status: FOUNDATION-COMPATIBLE REPRESENTATION BOUNDARY / CAPABILITY GAPS EXPLICIT**

`ProjectionV3Compiler` compiles one canonical `KnowledgeDocument` into a deterministic backend-neutral record shared by Solr, OpenSearch and Qdrant. It exposes:

- source/repository/revision/path/chunk/checksum identity;
- knowledge type and technical role;
- symbols/types/tokens;
- exact/content identifiers and path channels;
- route facts;
- imports and manifest dependencies;
- canonical relation type/target/token pairs;
- code documentation text;
- structural tokens;
- canonical payload for lossless hydration.

The relation projection is conservative: `_canonical_relations()` only normalizes explicit canonical facts already present in `KnowledgeEvidence` (`calls`, `references`, `imports`, `depends_on`, `tests`, semantic relations and manifest dependencies). Projection does not invent richer relations from proximity or names.

The existing representation-readiness audit (#187) also explicitly classifies richer concepts as `EXACT_TYPED`, `DERIVABLE_STRUCTURAL`, `QUERY_HINT_ONLY`, `REPOSITORY_POLICY_DEPENDENT` or `UNAVAILABLE`. Examples of truthful current gaps include public/export visibility, generic API-contract semantics, architecture/requirement/runbook typing, event/entrypoint projection and test subtypes.

This is the correct architectural behavior: **absence remains absence** instead of parsing hidden `canonical_payload` fields or promoting filenames/path words into canonical truth.

Therefore the current index/projection shape is not evidence that the entire retrieval representation is complete, but it is a strong foundation boundary. Gaps should be addressed at the canonical extractor/projection capability that owns the missing fact, not by backend-specific query tricks.

Combined with F-009, the current problem is best separated as:

`query/Need semantic preservation` = contract issue

`missing canonical structural fact` = extractor/projection capability issue

`backend translation` = fidelity issue

Do not collapse these into one retrieval tuning problem.

## Finding F-020 — Follow-up refinement preserves prior Need intent and does not promote inference to authority

**Status: FOUNDATION-COMPATIBLE / KEEP, inherits the initial-plan weakness**

P6 follow-up is substantially safer than a fresh replanning loop.

`_follow_up_planning_input()`:

- starts from the prior `QueryPlanningInput` via `replace`, therefore retaining the same `need_semantics`, requested identifiers, explicit refs and governed refs;
- admits only typed identifier observations from candidates causally associated with that Need;
- requires source-native identifier evidence from the candidate itself;
- rejects generic/untyped observations and duplicate pivots;
- records source_ref and pass index;
- increments pass_index and preserves prior evidence refs.

`_bounded_plan()` explicitly treats follow-up as refinement, not fresh semantic planning. `_deterministic_successor_pairs()`:

- preserves prior signals;
- allows grounding upgrades only when knowledge kind/source identity are unchanged;
- makes requested identifiers, explicit refs, governed artifacts, observed repository signals and `context_need_semantic` signals mandatory prior state;
- preserves every prior `all` group;
- admits only bounded new `observed_repository` signals from the fresh deterministic pass;
- prevents the larger single-Need follow-up window from replacing prior Need-owned semantics with new planner phrases.

Governed internal inference is also bounded epistemically:

- proposed observed terms must be a subset of actual allowed observed repository terms;
- semantic aliases are provider-independent text only;
- aliases are persisted as `knowledge_kind=planner_inferred_alias`, `grounding=ungrounded`;
- they cannot become `context_need_semantic` merely because inference proposed them;
- deterministic fallback is persisted/replayed rather than silently changing behavior.

Signal groups are remapped across successors; new observed pivots remain explicit observed branches and inference aliases fall into a separate inference branch.

This means P6 **does not appear to create the semantic-authority defect** found in F-010/F-018. It preserves whatever authoritative semantic basis existed in the initial plan.

The important limitation is therefore inherited:

> if the initial plan failed to preserve a lossless Need-owned semantic basis, follow-up deliberately preserves that weak basis rather than repairing/reinterpreting it.

That is correct for replay/authority safety. The fix belongs before/at initial Need semantic compilation, not in P6 inference.

## End-to-end audit classification before invariant testing

| Area | Classification | Action |
|---|---|---|
| fresh Need derivation / v2-v3 ownership | **CONTRACT_REFINEMENT REQUIRED / MIGRATION GAP** | #43 historical v2 behavior remains valid; define a lifecycle-owned native-v3 derivation boundary for new unscoped work and preserve v2 replay |
| Need semantic basis vs QueryPlanning | **CONTRACT_REFINEMENT_REQUIRED** | separate lossless Need-owned meaning from lossy retrieval projection |
| QueryPlan -> SearchIntent | **CONTRACT_REFINEMENT_REQUIRED / FIDELITY GAP** | decide required acquisition structure and make semantic degradation explicit |
| lexical query formulation | **REVIEW UNDER REFINED CONTRACT** | broad OR may remain a valid high-recall translation if fidelity is explicit |
| dense query serialization | **REVIEW UNDER REFINED CONTRACT** | define semantic input before changing serializer/model |
| index / Projection v3 | **FOUNDATION-COMPATIBLE / KEEP** | preserve truthful typed projection; evolve only proven representation gaps |
| hybrid/RRF fusion | **FOUNDATION-COMPATIBLE / KEEP** | no tuning during foundation correction |
| SearchResult normalization | **FOUNDATION-COMPATIBLE / KEEP** | regression guard |
| canonical relationship model | **FOUNDATION-COMPATIBLE** | keep contract |
| relationship extractor coverage | **CAPABILITY GENERALIZATION GAP** | generalize proof derivation separately, without weakening relation semantics |
| grounding / self-grounding | **FOUNDATION-COMPATIBLE / KEEP** | strong regression guard |
| RequirementSatisfaction semantic ownership | **CONTRACT_REFINEMENT_REQUIRED** | consume explicit Need-owned proof semantics, not accidental planner representation |
| proof-dependency retention | **FOUNDATION-COMPATIBLE / KEEP** | regression guard |
| Projection / post-projection gate | **FOUNDATION-COMPATIBLE / KEEP** | preserve fail-closed behavior |
| P6 follow-up / governed inference | **FOUNDATION-COMPATIBLE / KEEP** | preserve refinement/replay rules; inherit corrected initial semantic basis later |
| ContextProfile runtime | **PARKED** | resume after foundation semantics are corrected/proven |

### Architectural direction supported by the audit

The audit now supports a **refinement**, not a rewrite:

```text
ContextNeed / ContextResolutionRequirement
  -> stable lifecycle-owned semantics              # already present
  -> QueryPlanning compilation
       -> semantic proof basis                      # must be lossless/invariant
       -> retrieval projection                      # bounded/lossy allowed
            -> backend-neutral acquisition semantics
            -> backend translation + explicit fidelity
            -> candidates
  -> Resolver / RequirementSatisfaction
       compares candidate proof against the preserved Need-derived basis
  -> Projection / ContextView
```

Names and exact schema are not frozen yet. In particular, do **not** create a new `NeedSemanticContract` class just because the concept is useful in the review. First encode invariant tests against the existing contracts and identify the minimum versioned evolution.

The critical ownership rule is now clearer:

> QueryPlanning may derive a lossy retrieval representation from governed Need semantics, but retrieval heuristics must not be able to erase or redefine the durable Need-derived proof basis that RequirementSatisfaction is asked to prove.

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
- mutation/removal of authoritative Need lineage causes an invariant test to fail;
- changing only planner retrieval expansions cannot change the canonical Need predicate used by Satisfaction;
- if `subject` is the sole authority-bearing predicate, question/objective changes cannot silently change authority; if they are part of the predicate, the contract must represent that explicitly;
- relation derivation for equivalent structural test evidence must produce the same canonical relation meaning across supported languages;
- post-projection loss of an anchor or proof dependency must block required coverage.

## Validation plan — no new benchmark family

1. **Property-based:** form/length/case/punctuation/identifier variants, multiple Needs, follow-up signals.
2. **Metamorphic:** transformations with known semantic invariants.
3. **Mutation:** remove provenance/groups/revision/grounding/required flags and require failures.
4. **Cross-backend conformance:** compare semantic fidelity rather than rank equality.
5. **Adversarial false-positive:** attempt self-grounding, alias authority, unsupported translation, stale/current confusion.
6. **Existing heterogeneous benchmarks last:** use them only to falsify the corrected/frozen foundation.

## Finding F-021 — Rich natural-language subjects are valid input; #252 was intentionally narrow

**Status: CONFIRMED GENERALIZATION GAP, not benchmark misuse**

A contrary hypothesis was evaluated: perhaps `ContextNeed.semantics.subject` was intended to be only a compact slug/identifier, making long natural-language benchmark subjects invalid.

The current contracts do not support that restriction:

- `ContextNeedSemantics.__post_init__()` requires only a non-empty subject plus question/objective; it imposes no identifier/slug/word-count grammar;
- `docs/context-need.md` defines `subject` as part of stable Need semantics and separately states `ContextNeed != ContextQuery`; query details do not belong to the semantic Need;
- tests already use natural-language subjects such as `checkout authorization` and `checkout authorization enforcement`;
- issue #252 explicitly records that its **initial narrow contract** supports only all-member identifier decomposition or an exact normalized natural-language subject phrase, while forbidding broader ContextNeed shape changes in that issue.

Therefore #252 solved a valid narrow slice but did not prove arbitrary valid subject generalization.

The current failure mode is specifically:

```text
valid ContextNeed subject
  -> bounded retrieval phrase planner
  -> no exact full-subject candidate
  -> no context_need_semantic provenance
  -> native semantic alignment basis disappears
```

This is a contract/generalization gap, not evidence that benchmarks should rewrite their Need into a short identifier.

## Finding F-022 — Query-group loss is already inconsistent with declared investigation-branch semantics

**Status: CONTRACT REFINEMENT REQUIRED / ACQUISITION FIDELITY**

`docs/context-resolution.md` states that every v2+ signal belongs to a `QuerySignalGroup`, where `all` is conjunctive, `any` is alternative inside a group, and plan-level groups are alternative **investigation branches**. Repository-observed pivots are described as independent retrieval/grounding branches.

Yet the executable acquisition path is:

```text
ContextQueryPlan(signal_groups)
  -> ContextResolutionRequest(query only)
  -> KnowledgeSearchProvider
  -> SearchIntent(exact_terms, semantic_terms, hints, signals)
  -> backend
```

`ContextResolutionRequest` does not carry plan grouping, and `SearchIntent` cannot represent it. Two plans with identical signals/query but different `all`/`any` grouping are therefore observationally identical to acquisition.

#315 now encodes that as a strict-xfail metamorphic test without prescribing the future field/class shape.

This does **not** prove that every backend must enforce exact Boolean equivalence. Broad OR may remain the correct high-recall translation. What must change is the contract:

- acquisition must know the backend-neutral branch semantics it is translating, or
- the architecture must explicitly declare that grouping is Satisfaction-only and stop describing it as retrieval/investigation semantics.

The second option conflicts with current docs/P6 behavior and ADR 0033's direction toward truthful backend translation fidelity, so the first is currently better supported.

## Candidate minimal refinement — not yet frozen

The audit now supports three possible ways to close the semantic-proof gap.

### Option A — evolve ContextQueryPlan with a separate Need-derived proof basis

Conceptually:

```text
ContextQueryPlan
  need_semantic_basis   # lossless/stable, authority-bearing only for alignment
  retrieval_query       # bounded/lossy signals, aliases, observed pivots
  acquisition_branches # backend-neutral retrieval semantics / fidelity input
```

Advantages:

- reuses the existing durable/replay boundary;
- keeps ContextNeed as canonical semantic owner;
- lets P6 retain the original proof basis while refining retrieval;
- avoids forcing providers to consume authority metadata;
- allows Satisfaction to consume a compiled deterministic basis without reparsing mutable future semantics.

Risk:

- `ContextQueryPlan` can become an overloaded aggregate if proof and acquisition subcontracts are not kept explicitly separate.

### Option B — Satisfaction evaluates ContextResolutionRequirement.need_semantics directly

Advantages:

- canonical semantics already exist and are preserved;
- fewer persisted fields in QueryPlan.

Risks:

- evaluator still needs a deterministic candidate-match representation for free-form subjects;
- recompiling that representation at evaluation/replay time risks policy/version drift;
- may duplicate the planner's semantic normalization logic.

### Option C — evolve ContextNeed itself with structured semantic predicates/anchors

Advantages:

- strongest lifecycle ownership;
- can represent relationships/qualifiers more explicitly than free-form prose.

Risks:

- largest schema/lifecycle migration;
- risks prematurely turning ContextNeed into a query/DSL;
- not yet justified by evidence: current stable subject is preserved correctly; the loss occurs downstream.

### Current architectural preference

**No single option is frozen.** F-029 shows that a durable QueryPlan proof basis is useful only after the lifecycle-owned Satisfaction contract can state what evidence actually proves a Need. The smallest coherent solution may therefore combine a narrow ContextNeed/EvidenceRequirement evolution with a separate retrieval projection, while preserving the existing Resolver and replay architecture.

The key invariant is more important than the shape:

> A retrieval-policy change may alter acquisition terms/branches/ranking, but cannot erase or redefine the durable Need-derived semantic basis used by RequirementSatisfaction.

Query acquisition fidelity is a separate contract refinement and should not be solved by leaking authority/provenance wholesale into backends.

## Finding F-023 — #43 delivered stage/scope-specific Needs under the then-current v2 contract; v3 migration is partial

**Status: EVOLUTION / MIGRATION GAP — do not reopen #43 as a failed delivery**

A historical/current-code cross-check resolves the apparent contradiction around Slice 03.

#43 required:

- Technical Discovery and Implementation Design to derive ContextNeeds from stage/scope rather than RoleProfile alone;
- scope isolation across ImplementationUnits;
- same RoleProfile + different stage/scope/state/contracts -> different Need sets;
- provider-independent downstream lifecycle semantics.

The Slice 03 implementation and its completion evidence delivered those properties using the **then-current `ContextNeed v2` lifecycle contract**. Its exec-plan explicitly lists `ContextNeed v2` among the Slice 03 foundations.

Later Context Resolution evolution introduced ContextNeed v3 typed semantics and deliberately preserved v2 without silent upcast. Current tests prove both sides:

- `test_fresh_legacy_kinds_do_not_fabricate_v3_or_absorb_resolver_defaults` proves fresh lifecycle configuration that supplies only `context_need_kinds` remains schema v2 and does not fabricate semantics;
- `test_15_16_scopes_have_isolated_needs_and_distinct_query_inputs` proves current scoped `implementation-design/A` and `/B` materialize distinct schema-v3 Needs with scope-specific semantics.

The current runtime reflects that migration boundary:

```text
fresh unscoped stage + context_need_kinds only
    -> v2 compatibility

scoped ImplementationUnit stage
    -> synthesized v3 ContextNeed
       subject = "{kind} for {unit.scope}"
       objective = scoped resolution objective
       requested_identifier = unit.scope
```

Therefore:

- #43 should remain closed as a valid historical Slice 03 delivery;
- historical v2 must remain readable/replayable;
- the **native-v3 derivation owner for new unscoped work is still missing**;
- scoped v3 derivation exists but is deliberately minimal and should itself be reviewed against governed artifacts/contracts rather than expanded ad hoc inside the Resolver.

This also explains why `docs/context-need.md` says richer v3 derivation belongs to lifecycle/context ownership while the Resolver must never manufacture it from v2 metadata or policy defaults.

### Architectural implication

Do not solve this by letting `ContextResolver` upcast fresh v2 or parse Demand prose.

The eventual native-v3 path needs an explicit lifecycle-side derivation boundary that can consume governed work facts such as:

```text
StageDefinition
stage/scope
approved upstream ArtifactContract outputs
ImplementationUnit when present
known gaps/current state
existing sufficient knowledge
```

and produce the stable `ContextNeed v3` knowledge delta before QueryPlanning.

That remains separate from:

- RetrievalIntent / ResolvedRetrievalProfile;
- provider selection;
- QueryPlanning aliases;
- ContextProfile;
- executor/model choice.

Whether this requires a new first-class `ContextNeedDeriver` contract or a smaller evolution of the configured lifecycle is **not yet decided**.

## Finding F-024 — Retrieval budget can currently alter the Need semantic proof basis

**Status: CONFIRMED ARCHITECTURAL COUPLING**

The query-quality audit found a stronger counterexample than the heterogeneous benchmark.

`DeterministicQueryPlanningStrategy._accepted_signals()` submits all of the following to the same bounded `plan_query_terms()` selection:

```text
ContextNeed.subject
ContextNeed.question
ContextNeed.objective
requested identifiers
observed signals
```

For ordinary one-paragraph semantic text, `_section_for()` classifies the first paragraph as `functional_objective` regardless of whether the origin is `context_need_subject`, `context_need_question` or `context_need_objective`. Candidate priority is then driven mainly by classification/section/proximity, not by the epistemic role of subject vs explanatory question/objective.

After the bounded planner chooses signals, `_need_semantic_provenance_kind()` marks only selected direct-subject/identifier-derived signals as `context_need_semantic`.

Therefore:

```text
same ContextNeed.subject
+ same candidate evidence
+ lower retrieval signal budget / competing question phrases
=
possible disappearance of context_need_semantic
=
different RequirementSatisfaction alignment semantics
```

#315 now records a strict-xfail counterexample using the normally valid short subject `checkout authorization`: under a one-signal acquisition budget, a longer same-priority question phrase can win the lexical selection and the Need-owned proof basis disappears.

This is not a complaint that `max_query_signals=1` should retrieve well. Retrieval breadth may legitimately degrade under a tight budget.

The violated invariant is narrower and stronger:

> an acquisition budget may change what we search for, but it must not change what the governed Need means for RequirementSatisfaction.

### Query-quality implication

This also supports the user's suspicion that the query formulation deserves review independent of Satisfaction.

The current planner has no explicit semantic-role budget/precedence such as:

```text
canonical subject anchors
vs
question/objective retrieval expansion
```

Instead those candidates compete in one priority pool after structural protections.

That may be acceptable for **retrieval expansion** if measured, but it is not acceptable as the authority-bearing semantic proof mechanism.

Do not immediately add a hard subject quota or increase `max_query_signals`. First separate proof semantics from acquisition semantics; then evaluate query quality on its own merits.

## Finding F-025 — Planner protection currently changes retrieval score despite the documented boundary

**Status: CONTRACT CONTRADICTION / QUERY-RANKING REVIEW**

`docs/context-resolution.md` states:

> Identifier protection is a bounded slot policy, not a score boost.

and later describes protection as a planning/retention property rather than an authority grant.

The executable backend-neutral query compiler currently does more:

```text
query_signal_multiplier(signal)
  = max(0.1, weight)
  * (1 + priority / 100)
  * 1.25 when protected
  * 1.15 when required
```

Planner-selected protected/required flags are persisted on `QuerySignal` and passed unchanged to retrieval providers, so the `protected` and `required` decisions directly alter lexical field boosts in both Solr and OpenSearch.

No focused test or issue rationale found in the current repository establishes that this extra protected/required ranking multiplier is an intentional product contract. Existing backend tests use protected signals, but they primarily verify matching/grounding semantics rather than comparing protected vs identical-unprotected ranking.

This is not an authority bug: boosted retrieval still cannot create Resolver authority or Satisfaction. It is a **retrieval-policy ownership contradiction**.

#315 should resolve one of:

1. protection is truly only admission/retention and the ranking multiplier must not depend on it; or
2. protection intentionally means both survival and ranking preference, in which case the docs/contract must say so and the effect needs controlled ranking evidence.

Do not change the multiplier inside the foundation audit.

### Related ranking concern: priority is encoded twice

For deterministic planner output, `QuerySignal.weight` is normally `_priority_weight(priority)`, i.e. approximately `priority / 100`.

The retrieval multiplier then applies both `weight` and `(1 + priority/100)`.

Thus planner priority affects ranking twice before field boosts:

```text
priority 93 -> weight .93 * 1.93 ~= 1.79
priority 64 -> weight .64 * 1.64 ~= 1.05
```

This may be deliberate nonlinear separation, but no explicit calibration rationale was found in the reviewed contracts. Treat it as a **query-quality hypothesis**, not a defect, until controlled evidence compares the intended ranking behavior.

## Finding F-026 — `semantic` multiword signals are strict lexical phrases in lexical acquisition

**Status: QUERY-QUALITY CONCERN / NOT CURRENT FOUNDATION ROOT CAUSE**

Both production lexical backends compile multiword semantic signals as phrase queries:

- Solr: quoted field clause, e.g. `content:"medication usage history"`;
- OpenSearch: `match_phrase` on the corresponding text field.

The provider-neutral post-query matcher is consistent with that choice: non-keyword channels use substring matching of the entire signal value, so `medication usage history` does not independently match a reordered/paraphrased `medication history of usage` unless another selected signal matches.

This means `semantic` in the current QuerySignal taxonomy means **semantic/planner intent carried through lexical phrase matching**, not embedding-like conceptual equivalence.

That is not automatically wrong:

- individual semantic terms may also be present;
- hybrid/dense acquisition can recover conceptually similar candidates;
- 006B/C evidence showed relevant candidates could be recovered, so phrase strictness does not explain the already-attributed Satisfaction failure by itself.

But phrase candidates receive substantially higher planner priority than single semantic terms. Under bounded budgets, a rich question/objective can therefore consume many slots with strict phrase clauses while token-level fallback terms are omitted.

That creates a plausible recall/generalization risk and supports a later **query formulation evaluation** after proof semantics are decoupled.

The foundation review should not solve this by casually replacing `match_phrase` with OR/match queries. Once acquisition branches/fidelity are explicit, evaluate lexical formulations as controlled alternatives against fixed Need semantics and fixed evidence contracts.

## Finding F-027 — Lexical and dense channels do not preserve the same QuerySignal semantics

**Status: CONFIRMED FIDELITY ASYMMETRY / NOT YET A RANKING DEFECT**

The same backend-neutral `SearchIntent` is interpreted differently by the lexical and dense channels.

Lexical compilation uses:

```text
signal.value
signal.type
signal.weight
signal.priority
signal.protected
signal.required
```

through `typed_query_entries()` / `query_signal_multiplier()` and field boosts.

`ProjectionV3EmbeddingSerializer.serialize_query()` uses only the selected values grouped in stable order by:

```text
exact
reference
semantic
hint
```

It does not encode priority, weight, protected/required state, classification, origin, section, provenance or signal-group structure.

#315 now has an executable diagnostic proving that two SearchIntents with the same semantic value/type but different priority/weight/protection:

- produce **identical dense query text**;
- produce **different lexical query multipliers**.

This is not automatically wrong. Dense retrieval may intentionally treat all included semantic text uniformly while lexical retrieval applies planner weighting.

The architectural problem is that current `RetrievalBackendCapabilities` reports only coarse mode support (`lexical`, `dense`, `hybrid`, `ltr`). It cannot state which **query semantics** a channel preserves or ignores.

In hybrid mode, RRF then combines ranks from channels that received different effective interpretations of the same SearchIntent. RRF itself remains correct; the missing contract is upstream channel fidelity.

### Required decision

After the query contract is refined, acquisition should expose semantic fidelity per relevant feature, for example conceptually:

```text
signal values/types          lexical: exact      dense: equivalent
priority/weight              lexical: exact      dense: unsupported/ignored
group/branch semantics       lexical: partial    dense: unsupported
references/structural facts  lexical: exact      dense: textualized/partial
```

The exact schema/vocabulary is not frozen. ADR 0033 already points in this direction by requiring truthful backend translation fidelity rather than pretending all backends execute identical semantics.

Do not change embedding serialization, duplicate text according to weights, or modify RRF during this audit.

## Finding F-028 — ArtifactContract semantic contribution is architectural intent, not an implemented derivation contract

**Status: LIFECYCLE DERIVATION GAP**

ADR 0013 / ADR 0015 / `docs/artifact-contract.md` consistently state that `ArtifactContract` may contribute semantic knowledge requirements to ContextNeed derivation.

However, the current runtime `ArtifactContract` schema/class carries:

```text
id/version
required_fields
payload_schema
provenance_required
relation_kinds
traceability
```

There is no current first-class `semantic_knowledge_requirements` / evidence-predicate field.

Therefore the missing native-v3 derivation owner cannot simply read an already implemented ArtifactContract knowledge-requirement DSL; that capability does not exist yet.

At the same time, approved artifact payloads already contain useful governed facts. `ImplementationUnitContext@1`, for example, requires:

```text
unit_ref
change_targets
constraints
validation_refs
```

and `ImplementationUnit` carries scope/dependency/discovery provenance separately.

These are useful derivation inputs, but they are not themselves automatic retrieval terms or universal Satisfaction predicates.

### Implication

The future native-v3 derivation refinement should prefer **typed facts already owned by lifecycle/artifact contracts** before inventing free-form semantic anchors.

A reasonable conceptual separation is:

```text
work/artifact facts
  -> ContextNeed derivation
       subject/question/objective        # stable human/domain meaning
       scope
       satisfaction/evidence semantics   # provider-neutral proof expectations

ContextNeed
  -> proof compilation                   # deterministic, lossless enough for Satisfaction
  -> retrieval projection                # bounded/lossy optimization
```

But #315 does not yet justify a generic semantic-requirement DSL in `ArtifactContract`. Adding one would be broader than the evidence currently requires.

## Finding F-029 — Free-form ContextNeed meaning is richer than its deterministic Satisfaction contract

**Status: FOUNDATIONAL CONTRACT GAP / OWNER DECISION REQUIRED**

`ContextNeed` is documented as a **provider-independent and verifiable** knowledge delta. V3 stores stable:

```text
subject
question/objective
scope
satisfaction requirements
```

But the current typed Satisfaction requirements express only:

```text
minimum_relevant
target
priority
min_alignment_score
required_capabilities
```

They do not declare a provider-neutral semantic evidence predicate that answers:

> what observable governed facts would prove this concrete Need?

For compact identifiers/short phrases, #252 bridged this gap by compiling deterministic subject anchors into `ContextQueryPlan.context_need_semantic` and requiring candidate-specific query-match evidence.

That bridge does not generalize to an arbitrary valid natural-language Need.

Example:

```text
subject: read-only medication usage history
question: Which existing service, report contracts, models and screen integration
          should be reused ... ?
```

A correct supporting service/model may never contain the literal concept `read-only` or the whole subject phrase. Requiring exact phrase evidence is too strong. Treating embedding similarity as proof is too weak epistemically. Requiring every token is neither a stable semantic model nor necessarily correct.

This means **lossless preservation of prose alone is insufficient** for deterministic Satisfaction.

### Existing architecture points toward evolution, not a parallel mechanism

ADR 0015 explicitly says the existing `EvidenceRequirement` / `RequirementSatisfaction` mechanisms should **evolve into ContextNeed rather than be replaced by a parallel implementation**.

`docs/context-need.md` and ArtifactContract docs also state that ArtifactContract semantic requirements may contribute to Need derivation.

However, those semantic proof requirements are not implemented today in either:

- runtime `ArtifactContract`; or
- `ContextNeedSatisfactionRequirements` / `EvidenceRequirement`.

A benchmark-only precedent exists in the SAP retrieval evaluator, where frozen EvidenceRequirements have explicit all-of fact anchors. That is useful evidence that fact-oriented evaluation is expressible, but **benchmark ground truth/evaluator contracts must not be copied into runtime authority**.

### Consequence for the proposed refinement

The previous Option A ('persist a lossless semantic proof basis in ContextQueryPlan') is **necessary only if there is a valid proof basis to compile**. Persisting the whole prose or more planner tokens does not solve this gap.

The architecture review must now separate:

```text
ContextNeed descriptive semantics
  subject / question / objective

ContextNeed satisfaction semantics
  provider-neutral evidence expectations / proof predicates

Retrieval projection
  terms / references / expansions / branches / weights

Candidate evidence
  observations / relationships / query matches / governed artifacts
```

The likely minimal direction is to evolve the existing ContextNeed/EvidenceRequirement satisfaction model with a **small typed provider-neutral proof vocabulary**, and then compile retrieval independently from the same governed Need.

This does **not** mean adding arbitrary Boolean query syntax, backend fields, BM25 boosts, embeddings, paths from Ground Truth, or a generic rule language.

Potential proof semantics must be justified by lifecycle-owned facts such as:

- an explicitly required structural identifier/reference;
- a required canonical relationship kind and target;
- a required evidence capability/type;
- a governed Artifact/SourceArtifact reference;
- a typed fact contributed by an ArtifactContract or approved handoff;
- a bounded semantic criterion whose evaluator/version is itself governed.

Exact vocabulary/schema remains open.

### Important fail-closed possibility

For a Need that contains only free-form prose and no deterministic proof predicate, a valid architecture may need to distinguish:

```text
retrieval can proceed heuristically
but
automatic deterministic Satisfaction is unsupported/inconclusive
```

rather than silently treating lexical overlap or vector similarity as factual proof.

This may require a governed semantic evaluator or HumanInput for some Need classes, but #315 must not assume an LLM evaluator is universally required.

### Updated option ranking

Current evidence no longer supports freezing pure Option A as the solution.

The strongest direction is now a **combination**:

1. preserve ContextNeed as canonical lifecycle-owned meaning;
2. evolve its existing Satisfaction/EvidenceRequirement semantics only as much as needed to represent deterministic provider-neutral proof expectations;
3. compile and persist any derived proof basis/version for replay;
4. independently compile bounded retrieval/acquisition semantics;
5. keep relevance, proof and authority separate.

This remains `CONTRACT_REFINEMENT_REQUIRED`, not a new parallel context system.

## Finding F-030 — Resolver already has multiple neutral proof channels; the missing contract is Need-level sufficiency

**Status: REFINEMENT BOUNDARY NARROWED**

The current Resolver does not reduce proof to lexical overlap. Its native Need evaluation already recognizes several independent provider-neutral evidence mechanisms:

```text
explicit ContextReference resolution
requested identifier independently observed in candidate source
governed reusable evidence association / HumanInput causality
compatible canonical relationships with corroborating witnesses
candidate-specific QueryMatchEvidence
knowledge type / capability evidence
authority / trust / currentness eligibility
```

These mechanisms correctly remain distinct. For example:

- `ReusableEvidenceNeedAssociation` links already-governed evidence to one ContextNeed without making all semantically similar evidence causal;
- `HumanInput.context_need_id` creates an explicit Need-specific governed association rather than relying on text similarity alone;
- a canonical relationship can ground only under causal/structural rules and may require supporting evidence refs;
- retrieval `QueryMatchEvidence` explains candidate match but does not by itself grant authority or truth.

Therefore #315 does **not** need to invent a universal semantic judge to replace the Resolver.

The missing layer is narrower:

> the concrete ContextNeed must be able to state, provider-neutrally and replayably, what evidence conditions are sufficient/required for its knowledge obligation.

Today that declaration is incomplete. `ContextNeedSatisfactionRequirements` states cardinality/capability/alignment thresholds, while the semantic condition is effectively reconstructed from the query plan.

### Architectural direction

Prefer evolving the existing `ContextNeed -> EvidenceRequirement -> RequirementSatisfaction` line with a bounded proof contract that composes existing neutral evidence mechanisms.

Conceptually, a Need might be able to require facts in categories such as:

```text
evidence type/capability
direct governed reference/identity
canonical relationship evidence
Need-specific governed association
bounded semantic evidence criterion
```

but #315 should **not** freeze a generic Boolean rule DSL, provider fields or ranking syntax.

The first implementation should model only proof forms already demonstrated by lifecycle/product scenarios and should fail closed when a free-form Need has no deterministic proof contract.

### Important consequence for query quality

Once Need sufficiency is explicit:

- QueryPlanning can optimize recall without defining truth;
- lexical/dense representations can evolve independently;
- RetrievalIntent can condition acquisition without changing Satisfaction;
- ContextProfile can remain downstream projection only;
- RRF can remain rank fusion only;
- benchmarks can test retrieval and Satisfaction separately without using Ground Truth as runtime authority.

## Invariant coverage matrix — existing suite + #315 audit harness

The repository already protects many of the safety properties discovered by this review. The audit should extend only the gaps.

| Invariant | Current executable evidence | Coverage |
|---|---|---|
| N1 Need meaning survives planning input | QueryPlanningInput v1 round-trip tests + `test_query_planning_input_round_trip_preserves_full_need_semantics` | **COVERED at input boundary** |
| N2 textual form cannot erase authority | current planner tests cover selected forms, but the current Satisfaction API has no Need-owned proof predicate against which to state this property | **CONTRACT GAP**; define as Changeset A acceptance criterion rather than asserting planner output shape |
| N3 scope cannot widen | scoped lifecycle/query-input and provider scope tests | **COVERED** |
| N4 equivalent/related linguistic forms preserve semantic authority class | only selected short/identifier forms covered; semantic equivalence has no governed evaluator contract | **NEEDS CONTRACT/EVALUATOR EVIDENCE** |
| N5 sibling/budget does not change canonical meaning | global budget tests show acquisition behavior; proof meaning is still planner-carried | **CONTRACT GAP**; after Changeset A, express as Satisfaction invariance under planner budgets |
| P1 alias provenance explicit | P2 deterministic-planning tests | **COVERED** |
| P2 planner inference cannot become Need authority | semantic-alignment tests reject planner/question/objective aliases | **COVERED** |
| P3 observed repository cannot self-ground | Resolver/P6 semantic grounding regressions | **COVERED** |
| P4 protected/required semantics survive bounded planning | tight-budget identifier + follow-up preservation tests | **COVERED for represented semantics**; cannot protect semantics never represented initially |
| P5 branch/group semantics preserved or degradation explicit | QueryPlan replay + P6 group-remap tests preserve groups | **COVERED inside planning/replay; GAP at provider-facing acquisition** |
| R1/R2 backend semantic fidelity explicit | backend-neutral Projection and capability checks exist | **GAP for query semantics**; no group/boolean semantic fidelity contract |
| R3 retrieval relevance does not grant authority | dense-only/query-alignment/self-grounding tests | **COVERED** |
| R4 backend DSL not canonical | adapter/backend boundaries and planner purity tests | **COVERED** |
| R5 dense serializer semantic contract | deterministic serializer/replay plus direct code inspection of `ProjectionV3EmbeddingSerializer.serialize_query()` and lexical `typed_query_entries()` | **CONFIRMED FIDELITY GAP**; the provider contract cannot report which planner semantics each channel preserves |
| E1 relation requires deterministic proof | canonical relation contracts + Resolver corroboration | **COVERED where extractor emits proof** |
| E2/E5 language syntax does not redefine relation meaning | canonical `TestTargetEvidence` is neutral | **PARTIAL**; derivation coverage is narrow |
| E3 filename/path similarity cannot manufacture relation | strict relation/corroboration behavior | **COVERED directionally** |
| E4 revision/provenance survives normalization | Projection v3 + SearchResult normalization + relationship corroboration | **COVERED** |
| S1 Satisfaction evaluates governed Need meaning | native path uses QueryPlan-derived Need branch | **KNOWN CONTRACT GAP** |
| S2 score/rank cannot create Satisfaction | high scalar alignment without query evidence remains unsatisfied | **COVERED** |
| S3 aliases cannot bootstrap authority | planner/observed semantic alignment tests | **COVERED** |
| S4 proof/corroboration cannot silently disappear | typed support refs + retention dependency closure + post-projection re-evaluation | **COVERED** |
| S5 false coverage fail-closed | Resolver/Projection lifecycle blockers | **COVERED** |
| C1/C2 required proof survives Projection/compaction | #294 closure tests + lifecycle post-projection Satisfaction | **COVERED** |
| C3 ContextProfile cannot alter authority | contract only; runtime rich profile not active | **NOT YET APPLICABLE / #303** |
| C4 representation may vary without evidence identity change | #303 contract; no rich runtime treatment | **FUTURE TREATMENT TEST** |

### #315 invariant-harness correction

`tests/test_context_foundation_invariants.py` contains only properties that the current contracts can state without selecting a repair mechanism:

1. `QueryPlanningInput` round-trips the complete canonical `ContextNeedSemantics` value;
2. the lifecycle-to-Resolver `ContextResolutionRequirement` boundary preserves that value;
3. provider-facing acquisition must distinguish otherwise-identical plans whose branch/group semantics differ. This remains one strict `xfail` against the existing boundary and does not prescribe a field name or backend syntax.

The earlier planner-shape assertions were removed. Requiring one selected `context_need_semantic` signal, a subject quota, or survival under `max_query_signals=1` would prematurely make a particular QueryPlanning mechanism the architecture. The lexical/dense weighting comparison was also removed because it records an optimization choice rather than a foundation invariant.

The three decisive Satisfaction properties cannot be stated faithfully with the current API because `EvidenceRequirement` has no Need-owned proof predicate. They are acceptance criteria for Changeset A:

1. two Needs with equivalent acquisition plans but different proof expectations can produce different Satisfaction results;
2. one Need with different bounded query expansions produces the same Satisfaction result over the same evidence set;
3. direct reference, independently observed identifier, governed association and canonical relationship proof do not depend on planner signal survival.

## Foundation correction plan

### Decision

**`CONTRACT_REFINEMENT_REQUIRED`**

The falsification work does not support a wholesale Context Resolution rewrite. The stable seams and safeguards at T5-T10 are usable. The defect is that the governed Need does not yet declare a replayable evidence-sufficiency contract, so native Satisfaction reconstructs part of that contract from a bounded acquisition plan. A second, independent gap exists where the provider-facing acquisition contract silently drops plan grouping semantics.

The correction must evolve the existing line:

```text
ContextNeed.satisfaction
  -> EvidenceRequirement
  -> RequirementSatisfaction
```

`ContextQueryPlan` remains a bounded acquisition projection. It must not be the owner of the fact that Satisfaction is trying to prove.

### Minimal contract diff

#### 1. Closed Need-owned proof expectations

Add one small immutable value object, provisionally named `EvidenceProofExpectation`, under `agentsorch.context.resolution`. A separate value object is justified because the same validated semantic unit must be:

- persisted inside native `ContextNeed`;
- compiled losslessly into `EvidenceRequirement`;
- fingerprinted and replayed independently of QueryPlanning;
- recorded in `RequirementSatisfaction` without duplicating variant validation across the three owners.

This is a closed sum type, not a Boolean rule language. Version 1 permits exactly one proof kind per expectation:

```text
id: stable local identifier
kind:
  governed_reference
  observed_identifier
  governed_need_association
  canonical_relationship
  bounded_semantic_criterion

governed_reference:
  source_ref and/or artifact_ref

observed_identifier:
  identifier + identifier_kind

governed_need_association:
  association_kind + permitted_source_types

canonical_relationship:
  relation_type + target identity + minimum witness policy

bounded_semantic_criterion:
  criterion text/value + evaluator id/version + normalization version
```

V1 adds one flat composition rule beside the expectation list:

```text
proof_satisfaction_mode: all | any
```

`all` requires coverage of every declared expectation. `any` declares explicit alternatives and requires coverage of at least one. Expectations may be covered by different candidates; Need-level Satisfaction aggregates candidate-specific proof results before applying the mode. There is no nesting, `NOT`, arbitrary field access, provider syntax or query DSL.

`minimum_relevant` and `target` remain candidate/evidence cardinality. They are evaluated independently from expectation coverage: reaching the candidate count cannot compensate for an uncovered expectation, and covering all expectations does not waive minimum candidate cardinality. Existing `knowledge_type`, capabilities, scope, authority/trust/currentness and grounding checks remain conjunctive eligibility conditions; they are not standalone semantic proof.

`bounded_semantic_criterion` is allowed only when the lifecycle declares a deterministic governed evaluator/version. Plain free-form `subject`, `question` or `objective` does not silently become such a predicate.

Candidate-specific proof output is a distinct neutral value, provisionally named `ProofEvidence`:

```text
proof_expectation_ref
candidate_ref
evaluator_id/version
result
witness_refs
provenance
```

The exact name may change during contract review, but the separation may not. `QueryMatchEvidence` explains query/retrieval matching and may be an evaluator input or diagnostic; it is not semantic proof. Rank and retrieval score never become `ProofEvidence`. Authority, trust, currentness and grounding remain separate gates. Proof results and their witnesses are persisted for replay and enter Projection retention closure.

| Proof kind / constraint | Creator and provenance | Resolver validation and false-positive control | Replay, HumanInput and Projection |
|---|---|---|---|
| `governed_reference` | lifecycle deriver copies an approved SourceArtifact/Artifact/ContextReference identity, revision and checksum | exact canonical identity plus existing authority/currentness/scope checks; text mention and retrieval rank are insufficient | persisted identity is replayed; HumanInput cannot impersonate the referenced Artifact; selected evidence and identity/support refs enter retention closure |
| `observed_identifier` | lifecycle deriver copies a governed structural identifier from stage scope, ImplementationUnit or approved handoff | candidate must independently observe the identifier through typed source evidence; planner echo and self-observation remain rejected | persisted identifier/normalizer version is replayed; HumanInput may report it only through an authorized Need association, not as an automatic source observation; observation witnesses are retained |
| `governed_need_association` | lifecycle/state transition records an explicit association, including `ReusableEvidenceNeedAssociation` or `HumanInput.context_need_id`, with causal provenance | exact Need id, permitted source type, policy and governed association record are required; textual similarity cannot create the association | association event is replayed; this is the proof form through which authorized HumanInput can satisfy; candidate and association/support refs are retained |
| `canonical_relationship` | lifecycle deriver declares expected neutral relation/target from governed work; repository extractors emit candidate relation witnesses | exact canonical relation type/target plus corroborating witnesses/current revision; filename/path/import-only similarity is rejected | persisted expectation and canonical witnesses replay; HumanInput may only supply a governed association to reviewed relationship evidence; candidate, target and witness refs are retained atomically |
| `bounded_semantic_criterion` | lifecycle or an explicitly versioned governed contract declares criterion plus deterministic evaluator and normalization versions | evaluator emits candidate-specific `ProofEvidence`; `QueryMatchEvidence` may be input/diagnostic, scores/ranks cannot prove it, and authority/grounding gates still apply | criterion/evaluator versions and proof result replay; HumanInput can satisfy only through an explicit governed association allowed by policy; proof witnesses and supporting refs are retained |
| knowledge type/capability | Stage/ArtifactContract declares eligibility constraints | exact neutral type/capability evidence is necessary but cannot alone prove the concrete Need | existing mapping/replay remains; HumanInput must expose permitted type/capability; selected candidate retains the evidence source |

#### 2. Evolution of existing contracts

Evolve, rather than replace:

- `ContextNeedSatisfactionRequirements`: add required `proof_expectations` plus flat `proof_satisfaction_mode: all | any` for the new native schema;
- `EvidenceRequirement`: add `proof_contract_version`, the same typed `proof_expectations` and their flat satisfaction mode;
- `RequirementSatisfaction`: remain one candidate × requirement decision, adding only matched expectation ids and candidate-specific `proof_evidence_refs`;
- existing `EvidenceCoverage`/`CoverageReport`: aggregate expectation coverage across candidates, apply `all|any` plus independent cardinality, and expose the Need-level `proof_status`;
- candidate evaluation/report contracts: carry distinct replayable `ProofEvidence` values without changing `QueryMatchEvidence` ownership;
- `ContextResolutionReport`: carry the proof contract/result and provider translation-fidelity records in its next schema version.

For the new native contract, the Need-level coverage `proof_status` is `proven`, `not_proven` or `inconclusive`. Compatibility views also permit `not_evaluated`, which is mandatory for historical schemas that never had the new proof contract. `satisfied` remains the native coverage summary and is true only for v4 `proven` coverage that also passes cardinality and every existing eligibility gate. Free-form Needs without an executable proof expectation return `inconclusive` and remain unresolved; they do not become false facts and do not execute silently.

The evaluator consumes `EvidenceRequirement.proof_expectations` and its flat satisfaction mode directly. Candidate-specific `RequirementSatisfaction`/`ProofEvidence` results are aggregated by the existing coverage layer, then the Need-level mode and independent cardinality/eligibility gates are evaluated. This uses the current candidate-decision and coverage seams instead of inventing a parallel aggregate. `ContextQueryPlan`, planner provenance, `QueryMatchEvidence`, query rank and backend score may explain discovery or act as governed evaluator inputs, but cannot define, broaden or themselves satisfy the accepted proof expectations.

#### 3. Schema and compatibility

Introduce `ContextNeed` schema v4. Do not reinterpret persisted v3 data:

- v2 stays on the existing explicit compatibility path;
- v3 remains readable and replayable under its original planner-mediated semantics;
- v4 requires typed semantics and a non-empty proof contract, unless it explicitly declares deterministic automatic evaluation unsupported;
- mixed versions in one native resolution batch remain a boundary failure;
- new lifecycle definitions use v4 after Changeset B; historical events retain their recorded version and evaluator path.

`EvidenceRequirement` accepts an absent proof contract only for v2/v3 compatibility callers. Native v4 construction rejects absence. Historical events and reports are never translated into v4 proof decisions. A compatibility view exposes:

```text
proof_contract_version: legacy
proof_status: not_evaluated
legacy_satisfaction: satisfied | unsatisfied | unresolved
```

`legacy_satisfaction` reports only the outcome under the original schema and evaluator. It does not assert `proven` or `not_proven` under the new contract. Replay continues to use the recorded v2/v3 semantics and never invents expectations or re-executes historical evidence under v4 rules. The report schema may advance for new records, but old events keep their original schema and meaning.

#### 4. Determinism, provenance and replay

The v4 Need record persists:

- canonical proof expectations in stable order;
- derivation policy id/version;
- exact governed input refs with revision/checksum;
- canonical derivation-input fingerprint;
- proof-contract fingerprint.

Stable identity is computed from the canonical mappings, not Python object identity or current provider configuration. Replay reads the persisted Need and proof contract. It does not rederive them under a newer lifecycle policy. A re-derivation tool may compare fingerprints, but cannot mutate historical meaning.

### Native Need derivation ownership

Create one lifecycle-owned pure derivation component, provisionally `NativeContextNeedDeriver`, outside `ContextResolver` and QueryPlanning. Its placement should be a focused lifecycle/context module, called by `ConfiguredLifecycleRuntime._resolve_context` before planning.

Governed inputs are:

- versioned `StageDefinition` and its declared context requirements;
- `StageInstance` identity and scope;
- current `ImplementationUnit` and `ImplementationUnitSet` refs/checksums;
- governed `ImplementationUnitContext` facts already present in approved handoffs, initially `change_targets`, constraints and `validation_refs`;
- approved `SourceArtifact` and other upstream Artifact refs plus explicit governed references/Need associations;
- current canonical state revision and any typed unresolved gap refs.

ArtifactContract semantic requirements are optional inputs only when explicitly declared by a current or future versioned contract. Changeset B does not depend on creating an ArtifactContract semantic DSL. If concrete product cases later require richer ArtifactContract contribution, evolve that contract separately with round-trip and replay evidence.

`RoleProfile` may contribute preferences or capability constraints already authorized by the stage. It does not own Need meaning. Provider results, Ground Truth, benchmark labels, runtime ContextProfile, BM25/vector scores and planner output are forbidden derivation inputs.

Derivation output is a complete persisted v4 `ContextNeed` with proof expectations and fingerprints. New lifecycle definitions must declare typed native Need derivation inputs or fail with `native_context_need_derivation_unavailable`. Absence of an `ImplementationUnit` must no longer silently select v2 for newly authored lifecycle versions. Legacy lifecycle/config versions that expose only `context_need_kinds` continue to select the named v2 compatibility path.

This preserves the validity of #43: v2 was a valid incremental foundation. Changeset B is an explicit later migration, not a claim that #43 should have implemented v4.

### Acquisition fidelity

`QuerySignalGroup` is acquisition semantics because its contract distinguishes conjunction within a group and alternatives across plan groups. It must survive to the provider boundary or be reported as degraded. It ceases to be a Satisfaction authority after Changeset A.

Evolve `SearchIntent` to a versioned provider-neutral contract that also carries `signal_groups`. No nested query AST is required: the existing two-level group shape is sufficient. Signal provenance may accompany the request for audit and safe translation, but providers cannot promote planner inference to authority.

Add a small `SearchTranslationFidelity` result because `SearchIntent` describes requested meaning while fidelity describes adapter behavior. Per channel it records:

```text
translator id/version
status: exact | equivalent | partial | unsupported
preserved feature/group ids
degraded or unsupported feature/group ids
reason codes
translation fingerprint
```

The owner of required fidelity and allowed degradation is the effective retrieval execution policy at the acquisition boundary. When the ADR 0033 profile path is present, this is the resolved `ResolvedRetrievalProfile`; otherwise it is the equivalent versioned acquisition policy resolved before adapter invocation. It is not owned by the backend adapter, ContextNeed proof contract, ContextProfile or RequirementSatisfaction.

```text
Query/Acquisition intent
  -> ResolvedRetrievalProfile / effective retrieval execution policy
  -> required fidelity + allowed degradation
  -> adapter translation and fidelity report
```

That policy decides whether `partial` is permitted for high-recall acquisition or fails closed. The adapter only translates and reports what it preserved; it cannot relax the policy. The resolved policy and result are persisted with the provider attempt without introducing vendor-specific core fields.

- lexical adapters may translate typed signals and supported `all`/`any` groups exactly or equivalently; any intentional broadening is `partial`, not silent;
- dense serialization may preserve ordered values and type partitions while reporting conjunction, priority, required/protected and group semantics as partial/unsupported;
- hybrid resolution records each channel's fidelity independently, then performs the existing RRF over returned ranks. Fusion does not upgrade channel fidelity and does not repair semantic loss.

The exact backend DSL remains adapter-local. No Solr/OpenSearch/vector field enters a canonical contract.

### Canonical relationship generalization

Preserve the canonical relationship model and widen only evidence derivation. Language-specific extractors emit the existing neutral relationship shape with:

- canonical source and target identity;
- relation type such as `tests`/`tested_by`;
- witnessed import/reference location;
- executable use location and use kind;
- repository revision/checksum and extractor version;
- confidence derived from deterministic proof, not filenames.

Initial extractor coverage:

- JavaScript/TypeScript: static import, dynamic import, require, followed by call/instantiate/reference in executable test code;
- Python: import/from-import followed by call, construction, fixture/use or assertion path;
- Dart: import followed by executable symbol use;
- Java: import or resolved type/member reference followed by executable test use.

Negative cases are import without executable use, filename/path similarity, comments/strings and stale/unresolved symbols. `ContextResolver` continues to consume canonical relationships and corroborating witness refs only; it remains language-neutral.

### Query-quality hypotheses after decoupling

These findings do not belong to the foundation correction implementation:

| Hypothesis | Classification | Required evidence before change |
|---|---|---|
| subject, question and objective compete in one bounded planner pool | `CONTRACT CONTRADICTION` today because the pool also carries proof; after Changeset A it becomes a `QUERY-QUALITY HYPOTHESIS` | fixed proof contracts; recall/precision and per-role signal-survival measurements |
| multiword `semantic` signals become strict lexical phrases | `QUERY-QUALITY HYPOTHESIS` | controlled lexical and hybrid ablation over fixed Needs/corpora |
| priority is represented in both `weight` and the priority multiplier | `NEEDS EVIDENCE` / `QUERY-QUALITY HYPOTHESIS` | calibrated rank comparison and documented intended curve |
| `protected`/`required` changes lexical rank although docs call protection a slot policy | `CONTRACT CONTRADICTION` | product decision: retention only or retention plus preference; then focused tests |
| dense serialization ignores weight, priority, protected/required and groups | `CONTRACT CONTRADICTION` because loss is silent; whether dense must implement each feature is `NEEDS EVIDENCE` | Changeset C fidelity records plus retrieval evaluation by feature |

Do not tune budgets, ranking, aliases, BM25, embeddings, hybrid weights or RRF while Changesets A-C establish the ownership boundaries.

## Implementation changesets

### Changeset A — Need Satisfaction Contract

**Depends on:** none. **Can run in parallel with:** design/prototype work for C, but must land before B switches native creation.

**Primary files/symbols:**

- `src/agentsorch/context/resolution.py`: `ContextNeedSatisfactionRequirements`, new `EvidenceProofExpectation`, distinct candidate-specific `ProofEvidence` contract, `ContextResolutionRequirement`, `RequirementSatisfaction`, existing `EvidenceCoverage`/`CoverageReport` aggregation, `evaluate_need_evidence`, `evaluate_requirement_satisfaction`, grounding/proof helpers;
- `src/agentsorch/models.py`: `EvidenceRequirement` mapping;
- `src/agentsorch/lifecycle/configured.py`: `ContextNeed.resolution_requirement`;
- `docs/schemas/v4/context-need.schema.json` and report schema/upcast;
- contract and Resolver invariant tests.

**Risks:** accidentally treating eligibility or candidate cardinality as expectation coverage; changing v2/v3 replay; promoting `QueryMatchEvidence` or query similarity to proof; losing witnesses from one contributing candidate during Projection.

**Acceptance criteria:**

1. two v4 Needs with the same/equivalent QueryPlan and different proof expectations can reach different Satisfaction decisions over the same candidates;
2. one v4 Need evaluated over the same candidates has the same decision under different query expansions, aliases, budgets and sibling batching;
3. direct reference, observed identifier, governed association and canonical relationship proofs work when the corresponding planner signal is absent;
4. `proof_satisfaction_mode=all` requires every declared expectation, while `any` permits only the explicit alternatives;
5. multiple candidates can jointly cover one Need, and satisfying `minimum_relevant`/`target` alone cannot replace expectation coverage;
6. every contributing candidate, proof result and witness/support ref enters the Projection retention closure;
7. semantic evaluation emits provenance-bearing `ProofEvidence`; `QueryMatchEvidence`, dense-only relevance, rank and retrieval score do not become proof;
8. free-form prose without a governed evaluator is `inconclusive` and a required Need blocks execution;
9. proof expectation/composition/result/fingerprint round-trip and replay deterministically;
10. v2 and v3 fixtures remain readable under their recorded evaluation regime and compatibility views report `proof_status=not_evaluated` plus the original `legacy_satisfaction`, never a v4 proof decision.

**Does not change:** QueryPlanning, providers, ranking, fusion, relationship extraction or Projection policy.

### Changeset B — Native Need Derivation

**Depends on:** A.

**Primary files/symbols:**

- new focused lifecycle/context derivation module with `NativeContextNeedDeriver`;
- `src/agentsorch/lifecycle/configured.py`: `ConfiguredLifecycleRuntime._resolve_context`, lifecycle config parsing and version dispatch;
- StageDefinition/lifecycle configuration and canonical derivation docs; ArtifactContract changes are an optional evidence-backed follow-up, not a dependency;
- persistence/replay tests for v4 Need records.

**Risks:** inventing proof from free-form config or undocumented ArtifactContract meaning; deriving from mutable provider state; destabilizing Need ids across replay; silently migrating legacy histories.

**Acceptance criteria:**

1. scoped and unscoped newly authored lifecycle definitions derive persisted v4 Needs from declared governed inputs;
2. identical canonical inputs and policy versions produce identical Need ids/fingerprints;
3. input revision/checksum or proof-policy changes produce an auditable new derivation;
4. replay does not call the deriver or adopt newer policy;
5. missing native declarations fail explicitly rather than falling into v2;
6. legacy lifecycle versions and persisted v2/v3 histories stay on named compatibility paths, expose `proof_status=not_evaluated` when viewed through the new report, and never acquire retroactive proof expectations; mixed native batches fail closed.

**Does not change:** Resolver proof rules beyond A, provider acquisition, RRF, Projection or ContextProfile.

### Changeset C — Acquisition Fidelity

**Depends on:** A for final separation of proof from acquisition. Contract work may proceed in parallel with B.

**Primary files/symbols:**

- `src/agentsorch/knowledge/search.py`: versioned `SearchIntent`, `KnowledgeSearchProvider`, new `SearchTranslationFidelity`;
- `src/agentsorch/knowledge/backends/solr.py`, `opensearch.py`, vector adapters;
- `src/agentsorch/knowledge/embedding.py`;
- `src/agentsorch/context/resolution.py`: provider-result/report persistence only;
- provider contract/fidelity tests, including `test_provider_facing_acquisition_distinguishes_query_group_semantics`.

**Risks:** pretending broad OR is exact; forcing vector channels to claim Boolean fidelity they cannot provide; leaking backend DSL into core; treating fidelity as Satisfaction authority.

**Acceptance criteria:**

1. plans that differ only in material group semantics remain distinguishable at the provider boundary;
2. every adapter reports exact/equivalent/partial/unsupported per requested feature with stable reason codes;
3. lexical broadening and dense flattening are explicit and replayable;
4. `ResolvedRetrievalProfile` or the effective retrieval execution policy deterministically accepts/rejects partial fidelity before/after adapter reporting, and adapters cannot relax it;
5. hybrid reports both channel translations and unchanged RRF provenance;
6. provider fidelity cannot change RequirementSatisfaction for fixed Need proof and candidate evidence.

**Does not change:** ranking formulas, field boosts, embedding model/text policy, aliases, budgets, RRF constants or proof semantics.

### Changeset D — Canonical Relationship Generalization

#### D1 — Relationship extractor coverage

**Depends on:** frozen canonical `tests`/`tested_by` relation fixtures; independent from Changeset A and may run in parallel.

**Primary files/symbols:**

- `src/agentsorch/knowledge/repository/evidence.py`: replace the narrow `_derive_test_targets` implementation with language-specific derivation behind the existing canonical output;
- projection/index adapters only where required to preserve the existing canonical relation and witnesses;
- language fixture suites and normalization tests.

**Risks:** import-only false positives; language-specific fields escaping the extractor boundary; stale symbol resolution; witness loss during normalization.

**Acceptance criteria:**

1. JS/TS, Python, Dart and Java fixtures emit the same canonical relation semantics;
2. each positive has deterministic import/reference plus executable-use proof and revision provenance;
3. import-only, filename similarity, comments and unresolved symbols remain negative;
4. core relation and Resolver contracts contain no language-specific branches;
5. canonical relationship witness refs survive index/projection normalization.

#### D2 — Relationship-as-proof integration

**Depends on:** A and D1.

**Primary files/symbols:** `EvidenceProofExpectation`, `ProofEvidence`, Resolver relationship proof evaluation and Projection retention tests.

**Acceptance criteria:** a declared canonical-relationship expectation can be covered by one or more D1 relationship witnesses; the proof result records every contributing candidate/witness; those refs survive retention and post-Projection revalidation.

**Does not change:** ranking, query planning, fusion, language-neutral relation meaning or extractor syntax in Resolver.

### Changeset E — Query Quality Optimization

**Depends on:** A and C; begins only after fixed proof contracts and fidelity telemetry exist.

**Primary files/symbols:** planner strategies, lexical query compiler, dense serializer and controlled evaluation harness as justified by measured results.

**Risks:** benchmark overfitting; confusing recall with proof; changing several ranking variables at once; using Ground Truth at runtime.

**Acceptance criteria:** predeclared corpora/Needs, isolated ablations, fixed proof outcomes, retrieval recall/precision/latency reporting, and no regression to grounding or authority invariants.

**Does not change:** Need proof ownership, Resolver authority rules, Ground Truth boundary, Projection, canonical relationships or RRF unless a separate evidence-backed decision explicitly scopes it.

## Implementation order

| Horizon | Work |
|---|---|
| **NOW** | Changeset A contract/schema/reader design and invariant tests; retain this audit's provider-group xfail |
| **NEXT** | land A, then Changeset B native derivation and explicit version routing |
| **PARALLEL** | D1 extractor coverage after canonical fixtures freeze; after A contract freezes, C acquisition fidelity and D2 relationship-as-proof integration may proceed alongside B |
| **LATER** | Changeset E controlled query-quality evaluation and any evidence-backed tuning |
| **BLOCKED** | automatic deterministic Satisfaction for arbitrary free-form prose until a governed evaluator contract exists; claiming exact provider semantics where an adapter cannot preserve them |

## Components to preserve

- Projection v3 evidence identity, bounded retention, dependency closure and post-projection re-evaluation;
- backend-neutral RRF and its channel/rank provenance;
- normalization of identity, revision, checksum, capabilities, observations, relationships and query matches;
- grounding, self-grounding rejection, independent observation and authority/trust/currentness gates;
- canonical relationship contracts and corroborating witness retention;
- P6 follow-up preservation of protected/required signals and groups while adding bounded observed pivots;
- Ground Truth as evaluator-only data;
- ContextProfile outside this correction.

No contrary runtime evidence was found that requires removing these components. Their known limitations are explicit scope/coverage or acquisition-fidelity gaps, not evidence that their core contract is unsound.

## Final handoff classification

### Blockers resolved by this plan

- Need-level proof sufficiency has an explicit owner, flat `all|any` composition, cross-candidate aggregation and retention semantics;
- new native Need derivation has a lifecycle owner and explicit v2/v3/v4 compatibility boundary;
- provider-facing acquisition fidelity has a contract, policy owner and adapter-reporting responsibility.

These blockers are resolved at the architecture-decision/handoff level. Runtime delivery remains the responsibility of Changesets A-C.

### Preserve

- Resolver grounding and anti-self-grounding;
- EvidenceCandidate normalization;
- Projection v3 and post-Projection revalidation;
- RRF/fusion kernel;
- P6 follow-up;
- proof/support retention dependencies;
- replay discipline and historical schema meaning;
- canonical relationship model.

### Follow-ups

- query-quality evaluation and tuning only after A/C;
- D1 relationship extractor coverage and D2 proof integration;
- ArtifactContract semantic requirements only if a versioned contract and product evidence later justify them;
- governed semantic evaluator capability only when concrete product cases require deterministic semantic proof.

### Final verdict

**`CONTRACT_REFINEMENT_REQUIRED`**

The reviewed foundation remains reusable. The required correction is a versioned refinement of proof ownership, native Need derivation and acquisition fidelity, not a Context Resolution rewrite.
