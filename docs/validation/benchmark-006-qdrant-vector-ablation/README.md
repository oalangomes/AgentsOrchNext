# Benchmark 006 — Qdrant Projection v3 representation ablation evidence

This validation record preserves the observed four-arm execution of the controlled
Qdrant vector-only document-representation ablation introduced by issue #106 /
PR #109. It records exact run identities, frozen controls, retrieval metrics,
governed ContextNeed outcome, and SHA-256 identities for the supplied execution
artifacts.

## Frozen controls

| Control | Value |
|---|---|
| Repository | `oalangomes/NeuroTrack_MS` |
| Revision | `74ce3244956a65baed61f1dae6f498cb2be4f3b7` |
| Corpus checksum | `f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4` |
| Projection | `v3` |
| Projection fingerprint | `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462` |
| Embedding model | `embeddinggemma` |
| Vector dimensions | `768` |
| K | `80` |
| Minimum alignment | `0.45` |

All four validator outputs classify the native execution and the controlled
measurement as `valid`; false coverage is zero in every arm. Query serialization,
Resolver, ContextNeeds, P6, thresholds, provider policy, corpus and ground truth
remain frozen.

## Observed results

| Mode | Service rank | Controller rank | Test rank | Recall@5 | Recall@10 | Recall@20 | Recall@40 | Recall@80 | Mean GT rank | MRR | Initial / final GT | FC |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `raw` | 15 | 1 | 2 | 0.667 | 0.667 | 1.000 | 1.000 | 1.000 | 6.00 | 0.522 | 3/3 → 3/3 | 0 |
| `path-content` | 2 | 23 | 1 | 0.667 | 0.667 | 0.667 | 1.000 | 1.000 | 8.67 | 0.514 | 3/3 → 3/3 | 0 |
| `structural` | 1 | 33 | 1 | 0.667 | 0.667 | 0.667 | 1.000 | 1.000 | 11.67 | 0.677 | 2/3 → 2/3 | 0 |
| `projection-v3` | 7 | 5 | 2 | 0.667 | 1.000 | 1.000 | 1.000 | 1.000 | 4.67 | 0.281 | 3/3 → 3/3 | 0 |

The full `projection-v3` representation is the only arm with every ground-truth
source inside top-10 (`7 / 5 / 2`). Raw code remains strong on this corpus and
reaches 3/3 by top-20, while `path-content` and `structural` require top-40
for complete offline retrieval. The worst GT rank improves from 15 (`raw`),
23 (`path-content`) and 33 (`structural`) to 7 with the full Projection v3
representation.

The effect is **not monotonic with metadata quantity**: the partial
`structural` representation places two targets at rank 1 but pushes the
controller to rank 33 and the governed execution recovers only 2/3 initially
and finally. This supports the narrower conclusion that representation
composition matters; it does not support a claim that adding arbitrary metadata
always improves dense retrieval.

MRR alone is misleading for this goal: `structural` has the highest MRR because
two targets are rank 1, despite the third being rank 33 and missing governed
initial/final GT recovery. For context assembly, Recall@small-K, per-GT ranks,
mean rank and worst-rank behavior must be read alongside MRR.

## Governed ContextNeed outcome

All four arms leave both required ContextNeeds unresolved with
`coverage_status=gap` and `coverage_reason=no_evidence_found`. Rejections
remain dominated by `insufficient_grounding`; dense similarity still supplies
no fabricated lexical `QueryMatchEvidence`. This preserves the prior finding
that **retrieval quality and governed satisfaction are separate concerns**.

| Mode | Implementation rejections | Tests rejections |
|---|---|---|
| `raw` | `ineligible` 17, `insufficient_alignment` 10, `insufficient_grounding` 23 | `ineligible` 32, `insufficient_grounding` 18 |
| `path-content` | `ineligible` 18, `insufficient_alignment` 3, `insufficient_grounding` 35 | `ineligible` 38, `insufficient_grounding` 18 |
| `structural` | `ineligible` 16, `insufficient_alignment` 1, `insufficient_grounding` 36 | `ineligible` 37, `insufficient_grounding` 16 |
| `projection-v3` | `ineligible` 18, `insufficient_alignment` 3, `insufficient_grounding` 31 | `ineligible` 34, `insufficient_grounding` 18 |

## Run identities and artifact integrity

Source archive supplied for this validation: `qdrant.zip`, 2,168,498 bytes,
SHA-256
`71ee542f0a8a19419f41a04a113143223dbd35d6334f731781deeaf6e75645e7`.

The large raw `execution.json` files are not committed to Git. Their exact
sizes and digests are recorded in `manifest.json`, together with the
`validation.json`, `ablation-retrieval.json` and `qdrant-vector-index.json`
identities, so the supplied archive can be verified byte-for-byte without adding
approximately 50 MB of runtime dump to repository history.

| Mode | Run | Artifact directory | Serializer fingerprint |
|---|---|---|---|
| `raw` | `benchmark006-native-62e1c6049fff` | `benchmark006-native-62e1c6049fff-qdrant-ablation-raw` | `sha256:3abe611e4a10c8eefa3a53f75bcb866ba7c90297af4435e92d823b3f28822dd6` |
| `path-content` | `benchmark006-native-7df9fffb7f26` | `benchmark006-native-7df9fffb7f26-qdrant-ablation-path-content` | `sha256:e6afcdfffa875bbf9e8fe6924e9896004553f98a6bbb641fdb97d0e3ebfd41fe` |
| `structural` | `benchmark006-native-83f0a9179e5d` | `benchmark006-native-83f0a9179e5d-qdrant-ablation-structural` | `sha256:02236a0f8e5f0bee681664edbddf2df88b3bab6d45da5227678882326469d19b` |
| `projection-v3` | `benchmark006-native-ff39c4d0a32d` | `benchmark006-native-ff39c4d0a32d-qdrant-ablation-projection-v3` | `sha256:5f859289b8b3a594e924545edb1c3ae6178b77ea22cf3ff224d43c5ec7aeb43a` |

## Study conclusion

On this frozen NeuroTrack_MS corpus, EmbeddingGemma over raw code is already
capable of recovering all three known-correct sources by top-20. The complete
Projection v3 representation nevertheless provides the strongest **uniform**
retrieval: it is the only arm with all GT in top-10, has the best mean GT rank
(4.67), and reduces the worst GT rank to 7. Partial structural enrichment can be
worse than raw content, so the evidence supports Projection v3 as a useful
engineered representation, not a generic claim that “more metadata is better.”

The study does **not** establish that Projection v3 is universally superior
across repositories. Repeating the same frozen ablation on additional corpora is
required before generalizing beyond NeuroTrack_MS.
