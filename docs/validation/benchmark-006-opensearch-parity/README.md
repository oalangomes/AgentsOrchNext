# Benchmark 006 — OpenSearch Projection v3 parity

Date: 2026-09-02

## Outcome

OpenSearch reproduced the final controlled Benchmark 006 Native product result
previously established with Solr:

```text
initial GT recovery   1/3
final GT recovery     3/3
false coverage        0
benchmark verdict     PASS
executor calls        0
```

This is the first controlled evidence in this repository that the Benchmark 006
outcome is reproducible across two persistent search engines while preserving
the same Projection v3 + Context Resolution V2 contract.

The result does **not** establish that Solr and OpenSearch have identical ranking
or performance. It establishes backend substitutability for this frozen benchmark
under the same product controls.

## Frozen controls

Both OpenSearch executions used the frozen Benchmark 006 Native corpus and
controls:

- corpus: `oalangomes/NeuroTrack_MS`;
- corpus revision:
  `74ce3244956a65baed61f1dae6f498cb2be4f3b7`;
- corpus checksum:
  `f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4`;
- Projection version: `3`;
- Projection fingerprint:
  `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462`;
- `max_candidates_per_provider=80`;
- `max_candidates=100`;
- `max_evidence=30`;
- `max_targeted_passes=1`;
- deterministic initial/follow-up planning;
- inference not configured;
- executor calls: `0`.

The frozen provider ID remains `solr-knowledge` in the benchmark artifact for
controlled compatibility, but the execution metadata records
`backend=opensearch` and OpenSearch-native score metadata. Long-term provider
and Projection naming cleanup is tracked in #104.

## Execution chronology

| Execution | AgentsOrch commit | Initial GT | Final GT | False coverage | Verdict | Main finding |
|---|---|---:|---:|---:|---|---|
| `benchmark006-native-b7bac185457a-opensearch` | `316ed71c7280870435a6bb9fafa84fda851e68d0` | 1/3 | 2/3 | 0 | valid / parity fail | OpenSearch indexed and retrieved the corpus correctly, but `repository_source` path lookup was case-sensitive because the adapter filtered the unnormalized `path` keyword field |
| `benchmark006-native-328158342a95-opensearch` | `ad0427d254b3dfc320e7b795b5a8af209fca9961` | 1/3 | **3/3** | **0** | **valid / PASS** | restoring case-insensitive repository-source lookup parity recovered the same structural navigation path used by the final Solr 3/3 run |

## First execution — valid 2/3 diagnostic

Artifact:

```text
benchmark006-native-b7bac185457a-opensearch
```

Identity:

- AgentsOrch commit:
  `316ed71c7280870435a6bb9fafa84fda851e68d0`;
- indexed documents: `9,620`;
- OpenSearch full rebuild: `5,426 ms`;
- Projection v3 fingerprint matched the frozen Solr baseline.

Measured result:

```text
initial GT recovery   1/3
final GT recovery     2/3
false coverage        0
classification        valid
```

Ground truth:

| Ground-truth source | Initial | Final | Best observed path |
|---|---|---|---|
| `src/modules/medicationUsage/services/medicationUsageHistoryService.js` | no | no | discovery call 0, pre-cutoff rank 60, not returned |
| `src/modules/medicationUsage/controllers/medicationUsageController.js` | no | yes | targeted call 27, rank 6 |
| `src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js` | yes | yes | discovery call 3 rank 9; best targeted call 29 rank 3 |

### Root cause

The service miss was initially visible as a discovery ranking miss, but ranking
was not the final cause.

The frozen relationship scheduler later reached the canonical repository target
that the final Solr run also uses:

```text
src/modules/medicationUsage/services/medicationusagehistoryservice.js
```

The actual indexed source is:

```text
src/modules/medicationUsage/services/medicationUsageHistoryService.js
```

The first OpenSearch adapter version mapped `path` as an unnormalized keyword
and compiled `repository_source` lookup as a `terms` filter against that
field. The canonical relationship target had already been case-folded, so the
backend rejected the mixed-case real path before the existing
exact/case-insensitive provider-side post-filter could run.

The same artifact showed this failure pattern across multiple mixed-case
relationship targets. The defect therefore represented a generic backend
contract violation, not benchmark-specific ranking tuning.

## Generic parity fix

Commits:

- `c09d0dfe6c8956a08a539cda53b3101e3a70da48`
  — preserve case-insensitive repository source lookup;
- `ad0427d254b3dfc320e7b795b5a8af209fca9961`
  — regression coverage for repository path casefold parity.

The fix changed only the OpenSearch adapter lookup behavior:

```text
canonical repository target
    -> casefolded path_text retrieval
    -> existing exact/case-insensitive collision-safe post-filter
```

It did not change:

- Projection v3;
- ContextNeed;
- QueryPlanning;
- ContextResolver;
- P6/follow-up semantics;
- alignment thresholds;
- provider/request budgets;
- benchmark vocabulary;
- ground truth.

## Second execution — final 3/3 PASS

Artifact:

```text
benchmark006-native-328158342a95-opensearch
```

Identity:

- AgentsOrch commit:
  `ad0427d254b3dfc320e7b795b5a8af209fca9961`;
- indexed documents: `9,620`;
- OpenSearch full rebuild: `7,247 ms`;
- same corpus revision/checksum and Projection v3 fingerprint as the first run.

Measured result:

```text
initial GT recovery   1/3
final GT recovery     3/3
false coverage        0
classification        valid
product goal          PASS
```

Ground-truth recovery:

| Ground-truth source | Initial | Final | First/best observed path |
|---|---|---|---|
| `src/modules/medicationUsage/services/medicationUsageHistoryService.js` | no | yes | relationship `repository_source`, call 19, rank 1, selected as evidence |
| `src/modules/medicationUsage/controllers/medicationUsageController.js` | no | yes | targeted call 27, rank 6, selected as evidence |
| `src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js` | yes | yes | discovery call 3 rank 9; best targeted call 29 rank 3 |

Provider/request ledger:

```text
initial discovery
  implementation  26
  tests           14
  cumulative      40

pre-P6 relationship navigation
  20 x 1
  cumulative      60

targeted retrieval
  implementation  13
  tests            7

final provider ledger  80/80
final request ledger   80/100
```

This matches the control shape documented by the final Solr Benchmark 006 run:
40 discovery admissions, 20 bounded structural-navigation opportunities, and 20
targeted admissions under the same hard provider ledger.

## Solr vs OpenSearch controlled result

| Metric | Solr final | OpenSearch final |
|---|---:|---:|
| Initial GT recovery | 1/3 | 1/3 |
| Final GT recovery | **3/3** | **3/3** |
| False coverage | **0** | **0** |
| Projection | v3 | v3 |
| Provider cap | 80 | 80 |
| Request cap | 100 | 100 |
| Max targeted passes | 1 | 1 |
| Planner | deterministic | deterministic |
| Inference | none | none |
| Executor calls | 0 | 0 |

Ranks and native backend scores are not expected to be identical and are not
treated as interchangeable values.

## Architectural conclusion

Benchmark 006 no longer supports an interpretation that its final 3/3 + FC0
result depends on Solr-specific behavior.

A stronger, bounded conclusion is now supported:

> For the frozen Benchmark 006 corpus and controls, the same Projection v3 +
> Context Resolution V2 strategy reproduces the product goal across both Solr
> and OpenSearch once each backend honors the same repository-source lookup
> contract.

This is evidence for the intended architecture:

```text
KnowledgeDocument
    -> Projection v3
        -> KnowledgeSearchBackend
            -> Solr
            -> OpenSearch
        -> SearchResult / EvidenceCandidate
            -> Context Resolution V2
                -> structural navigation
                -> bounded deterministic follow-up
```

The next useful validation step is a heterogeneous corpus/benchmark rather than
additional Benchmark 006 tuning. Backend-neutral naming and ownership cleanup is
tracked separately in #104.
