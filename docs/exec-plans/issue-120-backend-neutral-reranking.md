# Exec plan — #120 backend-neutral bounded reranking

status: active — pre-experiment architecture gate passed with concerns
issue: #120
pr: #169
owner: ChatGPT coordinator / coder

## Goal

Establish and experimentally evaluate a backend-neutral post-acquisition reranking boundary over an already acquired bounded candidate set, with deterministic replay/fingerprints, explicit failure semantics, and no change to retrieval budgets, grounding, authority, selection, or satisfaction semantics.

#120 produces evidence. It does **not** promote a rerank score into the normative Resolver ranking contract.

## Authority and required reading

- `docs/document-authority.md`
- issue #120
- issue #115 / PR #125 neutral retrieval configuration and candidate-acquisition boundary, now merged into `main`
- #119 fusion experiment only as a replay/fingerprint design precedent
- #123 heterogeneous promotion benchmark as the downstream consumer
- `docs/validation/issue-120-reranking/architecture-guardian-pre-experiment.md`
- `docs/benchmarks/benchmark-120-reranking-protocol.md`
- root `AGENTS.md` and `src/agentsorch/AGENTS.md`

## Boundary

### Starts with

A frozen ordered candidate set produced by candidate acquisition, normalized to the existing `EvidenceCandidate` contract, filtered to the authorized repository-source scope when applicable, and bounded by the existing provider candidate budget. Candidate identity, source/provenance, original rank/score, scoring payload, revision/checksum, and reranking experiment intent are preserved explicitly.

### Experimental result

`RerankResult` contains the exact same bounded candidate identities in a possibly changed order and records reranked rank/score, scorer identity/version, candidate-set/input/output fingerprints, and configured/effective window for audit. Original provider-native score and provenance remain unchanged.

### Product boundary

Ordinary `KnowledgeSearchProvider` execution must not treat experimental reranking as a promoted Resolver ordering policy. While #120 is open, scorer resolution from the product path fails closed with `state=experimental_not_promoted` before acquisition. Controlled benchmark/replay code must explicitly opt in to an experimental scorer binding.

## Architecture Guardian decision

The pre-experiment review initially found a BLOCKER in the earlier provider integration:

```text
provider tuple reordered by reranker
        ↓
EvidenceCandidate.score preserved
        ↓
Resolver evaluates relevance from EvidenceCandidate.score
        ↓
Resolver applies its own normative ordering
```

Therefore tuple order alone is not a durable replacement for governed Resolver ranking. Overwriting `EvidenceCandidate.score`, `query_alignment_score`, authority or trust would silently repurpose existing semantics and is forbidden.

Minimal remediation applied:

- preserve the kernel/replay experiment;
- preserve provider-native score and all governance fields;
- do not change Resolver semantics;
- fail closed in ordinary product scorer resolution;
- allow explicit experimental scorer resolution only for controlled benchmark/replay.

Guardian verdict after remediation: `PASS WITH CONCERNS`.

## Non-goals / forbidden expansion

- no product promotion of reranking in #120;
- no new Resolver ranking dimension before evidence/promotion review;
- no real cross-encoder, embedding reranker, LLM reranker, or external rerank provider before scorer selection;
- no fusion-strategy changes;
- no LTR or engine-native neural retrieval;
- no ContextNeed, QueryPlan, P6, Projection v3, Resolver authority/coverage/satisfaction, candidate-budget, or default changes;
- no KnowledgeSearchBackend calls from the reranking kernel or scorer during replay;
- no ground-truth input in scorer/runtime contracts;
- no silent fallback;
- no tuning scorer/model/window/query serializer against target-corpus results before the primary R1 result.

## Frozen decisions

- reranking is post-acquisition and not owned by `KnowledgeSearchBackend`;
- `retrieval.reranking` remains a backend-neutral declarative contract, but enabled product execution is not promoted while #120 is experimental;
- no scorer/vendor/model default is invented by the product contract;
- controlled benchmark/replay scorer resolution requires explicit experimental opt-in;
- the reranking window cannot admit candidates or increase the acquisition budget;
- repository-source filtering remains authoritative before any candidate capture used by the experiment;
- original `EvidenceCandidate.score`, query alignment, authority hints, trust, grounding and satisfaction semantics are not replaced by rerank score;
- stable tie order is rerank score descending, then original rank, then candidate identity;
- scorer failures and invalid scorer output fail explicitly;
- candidate-set identity is separate from scorer choice so paired R0/R1 comparison can prove the same acquired pool;
- wall-clock latency, timestamps, machine/device observations and provider cost are operational telemetry and do not participate in semantic replay fingerprints;
- scorer-facing query serialization is its own backend-neutral contract, not the dense embedding serializer;
- scoring-query serializer identity is `agentsorch.rerank-query`, version `1`;
- scoring query group order is `exact`, `reference`, `semantic`, `hint`;
- typed `QuerySignal` values are serialized before compatibility/legacy term tuples;
- values are trimmed and deduplicated by exact value within each group; no case folding is applied;
- the canonical scorer-facing query is compact JSON and its SHA-256 fingerprint is recorded;
- AC-12 protocol identity is `reranking-r0-r1-v1`;
- acquisition is captured once and replayed into both arms;
- R0 is the exact captured order;
- R1 is the same capture through exactly one frozen scorer and `RerankingKernel`;
- R1 performs no candidate-acquisition backend I/O;
- experimental window rule is `min(80, captured_candidate_count)` or the lower externally frozen acquisition ceiling;
- 006/006A/006B/006C are the target corpus family where technically compatible;
- valid final classifications are `PROMISING`, `NEUTRAL`, `REGRESSION`, `INCONCLUSIVE`; invalid pairings are `INVALID` and do not count as treatment outcomes;
- no #120 outcome changes product defaults.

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
- `docs/validation/issue-120-reranking/architecture-guardian-pre-experiment.md`
- `docs/benchmarks/benchmark-120-reranking-protocol.md`
- benchmark/replay harness to be added after scorer selection manifest is frozen

## Risks and failure modes

- allowing a scorer to acquire/admit candidates or modify K;
- letting scorer identity/config drift while treating runs as comparable;
- changing scoring-query construction without changing its recorded identity/fingerprint;
- using ground truth or benchmark labels in scoring input;
- losing original rank, score, source, revision, checksum, or provenance after reorder;
- unstable ties creating non-reproducible evidence;
- conflating rerank score with provider-native relevance, authority, grounding, coverage, selection, or requirement satisfaction;
- relying on provider encounter order as an implicit global Resolver policy;
- resolving scorer availability through Solr/OpenSearch/Qdrant capability declarations;
- reranking before repository-source filtering and thereby reintroducing unauthorized candidates;
- coupling the runtime contract to a concrete scorer, vendor, backend, dense embedding serialization, or #119 experimental branch internals;
- changing `RERANK_INPUT_SCHEMA_VERSION` in a later experiment and accidentally changing candidate-set fingerprint identity even when the acquired candidate set is unchanged.

## Acceptance evidence

| AC | Behavior to prove | Test/evidence | Status |
|---|---|---|---|
| AC-01 | immutable bounded candidate input | `tests/test_reranking.py` bounded-window and invalid-order tests | implemented |
| AC-02 | deterministic stable ordering | `tests/test_reranking.py` tie/replay tests | implemented |
| AC-03 | preserve original candidate evidence | `tests/test_reranking.py` provenance preservation | implemented |
| AC-04 | no candidate admission | `tests/test_reranking.py` identity-set proof | implemented |
| AC-05 | candidate-set and semantic-input fingerprints | round-trip/drift tests | implemented |
| AC-06 | GT absent from scorer/runtime contract | unknown-field/field-shape tests | implemented |
| AC-07 | scorer identity/version explicit | mismatch + config round-trip tests | implemented |
| AC-08 | scorer failure/invalid output fail closed | scorer failure/output tests | implemented |
| AC-09 | backend-independent scorer/kernel contract | backend reranking bit independence + registry boundary | implemented |
| AC-10 | product does not silently promote experimental reranking | product provider fails before acquisition; disabled baseline unchanged; experimental registry requires explicit opt-in | implemented after Guardian remediation |
| AC-11 | versioned deterministic scoring-query protocol | group/reference/case/determinism tests | implemented |
| AC-12a | R0/R1 protocol frozen before scorer selection | `docs/benchmarks/benchmark-120-reranking-protocol.md` | implemented |
| AC-12b | one primary scorer selected and treatment manifest frozen | scorer evaluation/selection record | pending |
| AC-12c | paired replay harness validates candidate identity and no acquisition I/O | benchmark harness/tests | pending |
| AC-12d | heterogeneous controlled evidence | 006/006A/006B/006C where compatible | pending |
| AC-12e | aggregate decision | PROMISING / NEUTRAL / REGRESSION / INCONCLUSIVE | pending |

## Negative assertions

- no KnowledgeSearchBackend call from `RerankingKernel` or controlled scorer replay;
- no candidate is created, admitted, or removed by reranking;
- no candidate budget is increased;
- no ground-truth field exists in `RerankInput`/`RerankCandidate`;
- no rerank score overwrites original `EvidenceCandidate.score`;
- no rerank score changes `query_alignment_score`, authority, grounding, selection, coverage or satisfaction semantics;
- no silent fallback on scorer error;
- no backend `reranking` capability bit authorizes or denies the post-acquisition experiment;
- no ordinary product caller can resolve the experimental scorer without explicit benchmark/replay opt-in;
- no dense/vector serializer dependency in the reranking query contract;
- no case-folding collapses potentially distinct code identifiers;
- no typed `reference` signal is lost before scorer invocation;
- no benchmark result is used to retrofit a target-specific runtime ranking exception.

## Open questions

- select the concrete primary scorer using the already frozen criteria, without target-corpus tournament selection;
- implement the AC-12 capture/replay harness and scorer manifest;
- before any future `RerankInput` schema v2, separate candidate-set fingerprint versioning from scorer-input schema versioning;
- only if #120/#123 evidence justifies promotion: define an explicit Resolver composition contract for post-acquisition ordering across providers.

## Implementation notes

The implementation follows the deterministic capture/replay lessons proven by #119 without importing or subclassing the experimental fusion kernel. `RerankingKernel` and `RerankScorer` remain separate: the kernel owns bounded ordering semantics and output validation, while scorer implementations own only scoring of the supplied window.

`RerankQuerySerializer` freezes scorer-facing query construction independently from dense/vector embedding. It serializes typed signals first and retains compatibility tuples without collapsing case-sensitive identifiers. Its serializer id/version and SHA-256 fingerprint are part of experiment evidence.

The initial provider integration exposed an architectural mismatch: reordering a candidate tuple while preserving the provider-native score does not define a new normative Resolver order, because Resolver ranking intentionally uses the existing relevance/authority/trust contract. The implementation now gates scorer resolution so ordinary product execution cannot activate this experimental behavior. The dormant integration path is not a promoted product contract.

The AC-12 experiment therefore operates on frozen captured candidates outside candidate acquisition. It compares baseline order to scorer order without changing Resolver semantics. If that evidence is promising, #123 may consume it; product activation still requires an explicit later contract rather than reusing a benchmark mechanism as policy.

The acquired candidate-set fingerprint is scorer-independent, but currently includes `RERANK_INPUT_SCHEMA_VERSION`. Schema v1 is frozen for AC-12, so this does not invalidate the primary experiment. Before a later input schema evolution, candidate-set identity should receive its own explicit versioning.

## Validation

Repository CI was green on synchronized pre-Guardian HEAD `f9412d36eb8f323a6944067b947d4f09bb9a1119`. The Guardian remediation and frozen protocol must pass a fresh CI run before scorer selection begins.

Required gates:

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

- Architecture Guardian pre-experiment review: `PASS WITH CONCERNS`
- AC-12 protocol: frozen as `reranking-r0-r1-v1`
- primary scorer selection: pending
- controlled heterogeneous evidence: pending
- final status: pending
- merged PR: pending
- residual risks: scorer selection, capture/replay harness, heterogeneous evidence, candidate-set schema decoupling before any future v2, and any later product promotion contract
