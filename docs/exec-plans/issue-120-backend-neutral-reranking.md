# Exec plan — #120 backend-neutral bounded reranking

status: active
issue: #120
pr: pending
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

A frozen ordered candidate set produced by candidate acquisition, with stable candidate identity, source/provenance, original rank/score, scoring payload, revision/checksum, and product-level reranking intent from #115.

### Ends with

A deterministic backend-neutral reranking result over a bounded window that preserves candidate identity and original evidence while making reranked rank/score, scorer identity, and input/output fingerprints auditable.

## Non-goals / forbidden expansion

- no real cross-encoder, embedding reranker, LLM reranker, or external rerank provider in the foundation slice;
- no benchmark execution before contract/scorer/protocol freeze;
- no fusion-strategy changes;
- no LTR or engine-native neural retrieval;
- no ContextNeed, QueryPlan, P6, Projection v3, Resolver authority/coverage/satisfaction, candidate-budget, or default changes;
- no KnowledgeSearchBackend calls from the reranking kernel;
- no ground-truth input in runtime contracts;
- no silent fallback.

## Frozen decisions

- reranking is post-acquisition and not owned by `KnowledgeSearchBackend`;
- `retrieval.reranking.enabled` remains backend-neutral product intent;
- the reranking window is bounded by the captured candidate set and cannot admit candidates;
- stable tie order is rerank score descending, then original rank, then candidate identity;
- scorer failures and invalid scorer output fail explicitly;
- candidate-set identity is separate from scorer-specific input identity so controlled R0/R1 comparisons can prove the same acquired pool;
- wall-clock latency, timestamps, and provider cost are operational telemetry and do not participate in semantic replay fingerprints.

## Affected contracts / files

- `src/agentsorch/knowledge/reranking.py`
- `tests/test_reranking.py`
- later integration slice: `src/agentsorch/knowledge/search.py` and neutral retrieval validation boundary only when the kernel contract is accepted
- benchmark/replay harness only after scorer and experiment protocol freeze

## Risks and failure modes

- accepting `reranking.enabled=true` before an actual post-acquisition stage exists, producing a silent no-op;
- allowing a scorer to acquire/admit candidates or modify K;
- letting scorer identity/config drift while treating runs as comparable;
- using ground truth or benchmark labels in scoring input;
- losing original rank, score, source, revision, checksum, or provenance after reorder;
- unstable ties creating non-reproducible evidence;
- conflating rerank score with authority, grounding, coverage, or requirement satisfaction;
- coupling the runtime contract to Solr/OpenSearch/Qdrant or to #119 experimental branch internals.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | immutable bounded candidate input | bounded-window and invalid-order tests | `tests/test_reranking.py` | implemented |
| AC-02 | deterministic stable ordering | tie/replay tests | `tests/test_reranking.py` | implemented |
| AC-03 | preserve original candidate evidence | provenance preservation test | `tests/test_reranking.py` | implemented |
| AC-04 | no candidate admission | bounded-window identity-set test | `tests/test_reranking.py` | implemented |
| AC-05 | candidate-set and semantic-input fingerprints | round-trip/drift tests | `tests/test_reranking.py` | implemented |
| AC-06 | GT absent from runtime contract | unknown-field/field-shape test | `tests/test_reranking.py` | implemented |
| AC-07 | scorer identity/version explicit | mismatch test | `tests/test_reranking.py` | implemented |
| AC-08 | scorer failure/invalid output fail closed | scorer failure/output tests | `tests/test_reranking.py` | implemented |
| AC-09 | backend-independent scorer/kernel contract | runtime module has no backend dependency | `src/agentsorch/knowledge/reranking.py` | implemented structurally |
| AC-10 | product integration honors enabled/disabled semantics | provider integration tests | pending | pending |
| AC-11 | frozen R0/R1 controlled experiment | benchmark harness/evidence | pending | pending |

## Negative assertions

- no KnowledgeSearchBackend call from `RerankingKernel`;
- no candidate is created, admitted, or removed by reranking;
- no candidate budget is increased;
- no ground-truth field exists in `RerankInput`/`RerankCandidate`;
- no rerank score changes authority, grounding, selection, coverage, or satisfaction;
- no silent fallback on scorer error;
- no real model/provider dependency in contract tests.

## Open questions

- scorer implementation to use in the controlled experiment remains intentionally unfrozen until the neutral contract and protocol are reviewed;
- the exact integration point in `KnowledgeSearchProvider` will be fixed only after this foundation slice passes review, so the temporary #115 fail-closed guard is not removed prematurely.

## Implementation notes

The initial implementation follows the deterministic capture/replay lessons proven by #119 without importing or subclassing the experimental fusion kernel. `RerankingKernel` and `RerankScorer` remain separate: the kernel owns bounded ordering semantics and output validation, while scorer implementations own only scoring of the supplied window.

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
- residual risks: integration/scorer/benchmark slices remain pending
