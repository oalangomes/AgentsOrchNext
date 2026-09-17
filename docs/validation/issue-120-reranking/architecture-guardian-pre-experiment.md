# Architecture Guardian — #120 pre-experiment review

## Verdict

`PASS WITH CONCERNS`

The backend-neutral reranking kernel, replay/fingerprint contracts and scorer-facing query serialization are suitable to proceed to a controlled experiment **after** the product path was changed to fail closed for unpromoted reranking.

The review initially found one BLOCKER in the provider integration: `KnowledgeSearchProvider` could reorder `EvidenceCandidate` values while deliberately preserving `EvidenceCandidate.score`, but the normative Resolver subsequently evaluates and sorts candidates using that original provider-native score. Treating provider tuple order as durable product reranking would therefore be misleading and, where admission slices by encounter order, could also make an implicit ordering side effect influence bounded admission.

The minimal remediation is now explicit: ordinary product/runtime scorer resolution does not activate experimental reranking. `get_rerank_scorer(...)` fails closed unless controlled benchmark/replay code explicitly passes `allow_experimental=True`. No Resolver ranking, authority, grounding, satisfaction or default behavior was changed.

## Scope reviewed

- issue #120 and draft PR #169;
- `src/agentsorch/knowledge/reranking.py`;
- `src/agentsorch/knowledge/reranking_query.py`;
- `src/agentsorch/knowledge/reranking_runtime.py`;
- `src/agentsorch/knowledge/retrieval.py`;
- `src/agentsorch/knowledge/search.py`;
- `src/agentsorch/context/ranking.py`;
- relevant Resolver admission/ranking behavior in `src/agentsorch/context/resolution.py`;
- reranking unit/integration/query-protocol tests;
- issue #123 as the downstream promotion gate.

## Invariants checked

- AG-02 — Sources provide truth; providers normalize evidence.
- AG-03 — Authority beats convenience.
- AG-04 — Provenance is first-class.
- AG-09 — Retrieval is bounded, deterministic where promised, and diagnosable.
- AG-10 — Evidence requirements do not bypass relevance.
- AG-13 — Replay does not repeat effects.
- AG-15 — Runtime does not pretend to know benchmark ground truth.
- AG-16 — Benchmarks become general regressions, not product hints.
- AG-17 — Missing information remains missing.
- AG-18 — Configuration declares policy; it does not become a god object.
- AG-19 — Development tooling stays outside product semantics.
- AG-20 — Prefer explicit contract evolution over silent semantic drift.

## Findings

### G-120-01 — BLOCKER, remediated

**Evidence**

- `src/agentsorch/knowledge/reranking_runtime.py::apply_reranking` preserves the original `EvidenceCandidate` objects and their provider-native score while returning a changed tuple order.
- `src/agentsorch/context/ranking.py::evaluate_candidate` maps `candidate.score` to `CandidateEvaluation.relevance` and uses it for relevance eligibility.
- `src/agentsorch/context/ranking.py::evaluation_ordering_key` sorts normative Resolver ranking by reference priority, authority, relationship priority, original relevance, trust, penalties and stable source identity.
- `_ResolutionBudget.admit_result` slices `result.candidates` by encounter order, so an ungoverned provider-local ordering signal must not silently become a product admission policy.

**Threatened invariants**: AG-02, AG-03, AG-09, AG-10, AG-20.

**Why it matters**

A reranker result must not be represented as if it already changed final governed selection when the Resolver still owns normative ordering. Overwriting `EvidenceCandidate.score`, `query_alignment_score`, authority or trust would be worse: those fields have existing semantics and would let a reranker alter relevance eligibility, satisfaction or authority.

**Minimal correction applied**

- no Resolver semantics changed;
- no canonical provider-native score changed;
- product/runtime scorer resolution now fails closed with `state=experimental_not_promoted`;
- benchmark/replay code must explicitly opt into the experimental scorer binding;
- disabled reranking remains the exact product baseline.

### G-120-02 — MINOR, open concern

The dormant provider integration code remains present behind the fail-closed experimental scorer gate. This is acceptable for the #120 experiment because it cannot execute in ordinary product runtime, but it must not be presented as a promoted Resolver ordering contract. If #123 later recommends reranking, promotion needs an explicit design for how a post-acquisition ordering signal composes with Resolver ranking across providers without repurposing provider-native relevance, alignment, authority or trust.

**Threatened invariant**: AG-20.

**Minimal correction**: keep the code gated and document it as dormant/experimental; do not activate it as a product path in #120.

### G-120-03 — MINOR, open concern

`candidate_set_fingerprint` is semantically scorer-independent but currently includes `RERANK_INPUT_SCHEMA_VERSION`. This does not invalidate the frozen #120 experiment as long as schema v1 is held fixed, but a later scorer-input-only schema evolution should not change the identity of an otherwise identical acquired candidate pool.

**Threatened invariant**: AG-20.

**Minimal correction**: before any rerank input schema v2, introduce a candidate-set-specific schema/version or otherwise freeze candidate-set fingerprint semantics independently.

## Missing regression proof

Before #120 can close, AC-12 must provide controlled R0/R1 evidence that proves:

- R0 and R1 consume byte/semantically identical captured candidate sets;
- R1 performs no candidate-acquisition backend calls;
- scorer input contains no GT labels;
- candidate identity, source, revision, checksum and original retrieval score/provenance are preserved;
- output ordering and scorer telemetry are deterministic for the frozen scorer/configuration;
- latency/cost are measured outside semantic fingerprints;
- the experiment does not claim changed Resolver satisfaction, grounding or authority semantics;
- results are reported across the compatible heterogeneous corpus family rather than promoted from benchmark 006 alone.

## Scope drift

No new Resolver ranking policy, authority rule, satisfaction rule, backend-specific reranking implementation, fusion strategy, LTR behavior, retrieval budget increase or default-enabled behavior is authorized by this review.

The Architecture Guardian itself remains development-only and is not imported or registered in AgentsOrch runtime.

## Minimal next action

Freeze the AC-12 R0/R1 replay protocol, then select exactly one experimental scorer using predeclared criteria. Only after scorer identity/configuration is bound may the controlled benchmark execute. The result may be `PROMISING`, `NEUTRAL`, `REGRESSION`, or `INCONCLUSIVE`; none of those outcomes automatically promotes product runtime behavior.
