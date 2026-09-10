# Exec plan — #120 backend-neutral bounded reranking

status: active
issue: #120
pr: #169
owner: ChatGPT coordinator / coder

## Goal

Establish a backend-neutral post-acquisition reranking boundary that can reorder only an already acquired bounded candidate set, with deterministic replay/fingerprints, explicit failure semantics, and no change to retrieval budgets, grounding, authority, selection, or satisfaction semantics.

## Authority and required reading

- `docs/document-authority.md`
- issue #120
- issue #115 and PR #125 retrieval configuration/candidate-acquisition boundary
- #119 fusion experiment only as a replay/fingerprint design precedent
- root `AGENTS.md` and `src/agentsorch/AGENTS.md`

## Boundary

### Starts with

A frozen ordered candidate set produced by candidate acquisition, normalized to the existing `EvidenceCandidate` contract, filtered to the authorized repository-source scope when applicable, and bounded by the existing provider candidate budget. Candidate identity, source/provenance, original rank/score, scoring payload, revision/checksum, and product-level reranking intent are preserved explicitly.

### Ends with

The exact same bounded `EvidenceCandidate` objects in an optionally changed order before the Resolver consumes them. `RerankResult` records reranked rank/score, scorer identity/version, candidate-set/input/output fingerprints, and configured/effective window for audit. The original `EvidenceCandidate.score` is not overwritten by the rerank score.

## Non-goals / forbidden expansion

- no real cross-encoder, embedding reranker, LLM reranker, or external rerank provider before scorer selection;
- no benchmark execution before scorer and experiment-protocol freeze;
- no fusion-strategy changes;
- no LTR or engine-native neural retrieval;
- no ContextNeed, QueryPlan, P6, Projection v3, Resolver authority/coverage/satisfaction, candidate-budget, or default changes;
- no KnowledgeSearchBackend calls from the reranking kernel or scorer registry;
- no ground-truth input in runtime contracts;
- no silent fallback.

## Frozen decisions

- reranking is post-acquisition and not owned by `KnowledgeSearchBackend`;
- `retrieval.reranking` is backend-neutral product intent and carries explicit scorer id/version, window and generic scalar parameters when enabled;
- no scorer/vendor/model default is invented by the product contract;
- scorer binding is resolved independently from backend capability declarations;
- missing scorer binding fails explicitly before candidate acquisition;
- the reranking window is bounded by the already bounded provider candidate set and cannot admit candidates;
- repository-source filtering remains authoritative before reranking, so reranking cannot reintroduce an out-of-scope result;
- the provider reorders the same `EvidenceCandidate` instances and does not replace their original retrieval score with the rerank score;
- stable tie order is rerank score descending, then original rank, then candidate identity;
- scorer failures and invalid scorer output fail explicitly;
- candidate-set identity is separate from scorer-specific input identity so controlled R0/R1 comparisons can prove the same acquired pool;
- wall-clock latency, timestamps, and provider cost are operational telemetry and do not participate in semantic replay fingerprints;
- scorer-facing query serialization is its own backend-neutral contract, not the dense embedding serializer;
- scoring-query serializer identity is `agentsorch.rerank-query`, version `1`;
- scoring query group order is `exact`, `reference`, `semantic`, `hint`;
- typed `QuerySignal` values are serialized before compatibility/legacy term tuples so structured planning intent is preserved;
- `reference` signals are preserved explicitly instead of being dropped by ad-hoc query concatenation;
- values are trimmed and deduplicated by exact value within each group; no case folding is applied, because code identifiers may be case-sensitive;
- the canonical scorer-facing query is compact JSON containing contract id, version, and grouped values;
- the scoring-query fingerprint is SHA-256 over that exact canonical text and is also covered by the existing `RerankInput` semantic fingerprint;
- the candidate-set fingerprint is not tied to scoring-query serializer identity, so changing query serialization cannot make an unchanged acquired pool look different.

## Affected contracts / files

- `src/agentsorch/knowledge/reranking.py`
- `src/agentsorch/knowledge/reranking_query.py`
- `src/agentsorch/knowledge/reranking_runtime.py`
- `src/agentsorch/knowledge/retrieval.py`
- `src/agentsorch/knowledge/search.py`
- `tests/test_reranking.py`
- `tests/test_reranking_query.py`
- `tests/test_reranking_integration.py`
- `tests/test_retrieval_reranking_boundary.py`
- benchmark/replay harness only after scorer and experiment protocol freeze

## Risks and failure modes

- allowing a scorer to acquire/admit candidates or modify K;
- letting scorer identity/config drift while treating runs as comparable;
- changing scoring-query construction without changing its recorded identity/fingerprint;
- using ground truth or benchmark labels in scoring input;
- losing original rank, score, source, revision, checksum, or provenance after reorder;
- unstable ties creating non-reproducible evidence;
- conflating rerank score with authority, grounding, coverage, selection, or requirement satisfaction;
- resolving scorer availability through Solr/OpenSearch/Qdrant capability declarations;
- reranking before repository-source filtering and thereby reintroducing unauthorized candidates;
- coupling the runtime contract to a concrete scorer, vendor, backend, dense embedding serialization, or #119 experimental branch internals.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | immutable bounded candidate input | bounded-window and invalid-order tests | `tests/test_reranking.py` | implemented |
| AC-02 | deterministic stable ordering | tie/replay tests | `tests/test_reranking.py` | implemented |
| AC-03 | preserve original candidate evidence | provenance preservation test | `tests/test_reranking.py` | implemented |
| AC-04 | no candidate admission | bounded-window identity-set test | `tests/test_reranking.py` | implemented |
| AC-05 | candidate-set and semantic-input fingerprints | round-trip/drift tests | `tests/test_reranking.py` | implemented |
| AC-06 | GT absent from runtime contract | unknown-field/field-shape test | `tests/test_reranking.py` | implemented |
| AC-07 | scorer identity/version explicit | mismatch + config round-trip tests | `tests/test_reranking.py`, `tests/test_reranking_integration.py` | implemented |
| AC-08 | scorer failure/invalid output fail closed | scorer failure/output tests | `tests/test_reranking.py` | implemented |
| AC-09 | backend-independent scorer/kernel contract | backend reranking bit independence + registry boundary | `tests/test_retrieval_reranking_boundary.py`, `src/agentsorch/knowledge/reranking_runtime.py` | implemented |
| AC-10 | product integration honors enabled/disabled semantics | provider integration, missing-scorer and original-score tests | `tests/test_reranking_integration.py` | implemented |
| AC-11 | versioned deterministic scoring-query protocol | group/reference/case/determinism tests + provider metadata assertion | `tests/test_reranking_query.py`, `tests/test_reranking_integration.py` | implemented |
| AC-12 | frozen R0/R1 controlled experiment | benchmark harness/evidence | pending | pending |

## Negative assertions

- no KnowledgeSearchBackend call from `RerankingKernel` or scorer registry;
- no candidate is created, admitted, or removed by reranking;
- no candidate budget is increased;
- no ground-truth field exists in `RerankInput`/`RerankCandidate`;
- no rerank score overwrites the original `EvidenceCandidate.score`;
- no rerank score changes authority, grounding, selection, coverage, or satisfaction semantics;
- no silent fallback on scorer error;
- no backend `reranking` capability bit authorizes or denies the post-acquisition stage;
- no real model/provider dependency in contract or integration tests;
- no dense/vector serializer dependency in the reranking query contract;
- no case-folding collapses potentially distinct code identifiers;
- no typed `reference` signal is lost before scorer invocation.

## Open questions

- select the concrete scorer implementation for the controlled experiment using reproducibility, portability, latency/cost, and backend-neutral adapter criteria;
- freeze the R0/R1 benchmark protocol around the already frozen acquisition pool, scorer identity/version, scoring-query serializer version, candidate window, and scorer parameters.

## Implementation notes

The implementation follows the deterministic capture/replay lessons proven by #119 without importing or subclassing the experimental fusion kernel. `RerankingKernel` and `RerankScorer` remain separate: the kernel owns bounded ordering semantics and output validation, while scorer implementations own only scoring of the supplied window.

The provider integration intentionally occurs after existing result normalization, repository-source filtering, and candidate-budget truncation but before Resolver consumption. This preserves the current authorization boundary while making reranking a pure post-acquisition ordering stage. Scorer availability is resolved before backend execution so an invalid enabled configuration fails without performing unnecessary retrieval.

`RerankQuerySerializer` freezes scorer-facing query construction independently from dense/vector embedding. It serializes typed signals first and retains compatibility tuples without collapsing case-sensitive identifiers. The exact serializer id/version and SHA-256 fingerprint are recorded in provider reranking metadata. The canonical query text itself is passed into `RerankInput`, so its semantic input fingerprint already invalidates replay comparability when the scorer-facing query changes without requiring a `RerankInput` schema bump.

The acquired candidate-set fingerprint remains independent from the scoring-query protocol. If the `RerankInput` schema evolves later, candidate-set identity should receive its own explicit schema/version rather than inherit unrelated scorer-input version changes.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

## Completion record

- final status: pending
- merged PR: pending
- residual risks: concrete scorer selection, controlled R0/R1 protocol and benchmark evidence remain pending
