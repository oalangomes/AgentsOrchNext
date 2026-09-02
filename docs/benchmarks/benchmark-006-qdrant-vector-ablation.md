# Benchmark 006 — Qdrant vector retrieval ablation

This controlled experiment measures document representation quality for dense
retrieval. It does **not** define or test a new Projection version.

```text
Projection v3
      ↓
document embedding serializer mode
      ↓
EmbeddingGemma
      ↓
Qdrant
```

Every arm first compiles the same full Projection v3 record. The only
experimental variable is the document text serialized from that record and
sent to EmbeddingGemma:

| Mode | Ordered document fields |
|---|---|
| `raw` | raw `content`, without field framing |
| `path-content` | `path`, `filename`, `content` |
| `structural` | `path`, `filename`, `technical_role`, `symbols`, `symbol_types`, `identifiers`, `content` |
| `projection-v3` | the unchanged complete serializer used by the existing Qdrant arm |

`structural.identifiers` reads Projection v3's canonical
`identifiers_exact` values. The Projection schema, compiler, contract
fingerprint and output remain unchanged.

## Controls

The runner freezes the NeuroTrack_MS revision
`74ce3244956a65baed61f1dae6f498cb2be4f3b7`, corpus checksum
`f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4`,
Projection v3 fingerprint
`sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462`,
K=80, current provider policy, deterministic planning/follow-up,
`min_alignment=0.45`, ground truth and query serialization.

The mode is never consulted while serializing a query. Retrieval stays dense
vector-only: no lexical fallback, sparse retrieval, hybrid fusion or reranker;
`matched_terms`, `matched_signals` and `query_matches` stay empty.

Each mode uses its own Qdrant collection and artifact suffix. Snapshot
compatibility includes serializer version, mode and a fingerprint derived from
the version, mode and ordered field list. Reusing another mode's snapshot fails
closed and requires a rebuild.

## Metrics artifact

The existing frozen validator is unchanged. After it runs, the ablation runner
writes `ablation-retrieval.json` beside the normal execution and validation
artifacts. It contains mode, per-GT best ranks, Recall@5/10/20/40/80, MRR,
mean recovered GT rank, initial/final GT recovery, false coverage and final
ContextNeed statuses.

Ranks use `candidate_order_before_cutoff` whenever the backend emitted it and
fall back to returned order only when that diagnostic is unavailable. A
ground-truth source's metric rank is its best rank across the initial,
Need-scoped Qdrant discovery calls. This keeps Recall and MRR tied to the
unchanged initial query serialization rather than to downstream follow-up
queries. Missing GT contributes zero to recall/MRR and is excluded from the
mean recovered rank. Initial/final GT recovery are reported separately from
returned candidates before and after bounded follow-up.

## Running the four arms

```bash
bash benchmarks/006/native/run-qdrant-ablation.sh /path/to/NeuroTrack_MS raw
bash benchmarks/006/native/run-qdrant-ablation.sh /path/to/NeuroTrack_MS path-content
bash benchmarks/006/native/run-qdrant-ablation.sh /path/to/NeuroTrack_MS structural
bash benchmarks/006/native/run-qdrant-ablation.sh /path/to/NeuroTrack_MS projection-v3
```

The observed pre-ablation `projection-v3` baseline remains a reference, not a
tuning target: initial GT 3/3, final GT 3/3, false coverage 0, all GT in the
top 10, and both ContextNeeds unresolved because grounding was insufficient.


## Observed four-arm result

The controlled runs were completed against the frozen NeuroTrack_MS corpus and
all four validator outputs classified both native runtime execution and the
controlled measurement as `valid`.

| Mode | GT ranks (service/controller/test) | Recall@10 | Recall@20 | Recall@40 | Mean GT rank | Initial / final GT | FC |
|---|---|---:|---:|---:|---:|---:|---:|
| `raw` | 15 / 1 / 2 | 2/3 | 3/3 | 3/3 | 6.00 | 3/3 → 3/3 | 0 |
| `path-content` | 2 / 23 / 1 | 2/3 | 2/3 | 3/3 | 8.67 | 3/3 → 3/3 | 0 |
| `structural` | 1 / 33 / 1 | 2/3 | 2/3 | 3/3 | 11.67 | 2/3 → 2/3 | 0 |
| `projection-v3` | 7 / 5 / 2 | 3/3 | 3/3 | 3/3 | 4.67 | 3/3 → 3/3 | 0 |

On this corpus, raw code is already strong enough to recover all three GT by
top-20. The complete Projection v3 serializer is nevertheless the only arm with
all GT inside top-10 and has the best mean GT rank. Its worst GT rank is 7,
compared with 15 for raw, 23 for path+content and 33 for the partial structural
representation.

The effect is not monotonic with metadata quantity: partial structural
enrichment can rank two targets first while pushing another target deep into
the candidate list. The evidence therefore supports representation composition,
not a generic rule that adding metadata always improves dense retrieval.

MRR must be interpreted with the per-GT ranks and Recall@small-K. Structural has
the highest MRR because two targets are rank 1, but its third target is rank 33
and the governed execution recovers only 2/3 initially/finally.

All four arms still leave both required ContextNeeds unresolved with zero false
coverage. Dense retrieval quality and governed evidence satisfaction therefore
remain separate concerns.

Exact run identities, artifact hashes and the supplied archive digest are
preserved in
[`docs/validation/benchmark-006-qdrant-vector-ablation/`](../validation/benchmark-006-qdrant-vector-ablation/).
