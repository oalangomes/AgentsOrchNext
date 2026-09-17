# Issue #77 — Phase 8 measurement-only result

Date: 2026-08-26

## Outcome

Projection v3 did **not** reach the Benchmark 006 target and did **not** show a
generic retrieval improvement over the frozen Projection v2 baseline. Per the
Phase 8 stop condition, no ranking, query mapping, candidate budget, benchmark
control, coverage rule or production code was changed after the result.

The comparable arm used the same NeuroTrack revision, Demand, ground truth,
validator, K=80, diagnostic window 200, query/ranking configuration and
executor-free dry-run. The arm selector alone changed from Projection v2 to v3
for execution and was restored afterward.

## Final report

| Required field | Result |
|---|---|
| v2 baseline | Recall@80 1/3; implementation FAIL; tests PASS; false coverage 1 |
| v3 result | Recall@80 1/3; implementation FAIL; tests PASS; false coverage 1 |
| delta | recall 0; implementation unchanged; tests unchanged; false coverage 0 |
| target achieved | **NO** |
| generic retrieval improvement observed | **NO** |
| remaining limitation | expected implementation sources match only broad content/path signals and remain outside K=80; the false positive gains documentation relevance and is accepted without the exact structural anchor |
| production code changed | **NO** |
| benchmark controls changed | **NO** |
| executor called | **NO** |

## Comparable measurements

| Metric | Projection v2 | Projection v3 | Delta |
|---|---:|---:|---:|
| candidate budget | 80 | 80 | 0 |
| candidates before cutoff | 1,119 | 1,131 | +12 |
| candidates returned by Solr | 80 | 80 | 0 |
| Recall@80 | 0.3333333333333333 | 0.3333333333333333 | 0 |
| ground truth returned | 1/3 | 1/3 | 0 |
| implementation retrieval | FAIL | FAIL | unchanged |
| tests retrieval | PASS | PASS | unchanged |
| false coverage | 1 | 1 | 0 |
| targeted passes | 0 | 0 | 0 |
| executor called | false | false | unchanged |

Both arms retained the test source and missed both allowed implementation
sources. Both satisfied implementation incorrectly with
`src/modules/medicationReport/controllers/medicationReportController.js`.

## Ground-truth ranks and matched channels

Positive rank delta means a worse rank.

| Expected source | v2 rank | v3 rank | Delta | v2 channels | v3 channels | Returned v2/v3 |
|---|---:|---:|---:|---|---|---|
| `medicationUsageHistoryService.js` | 91 | 102 | +11 | content, path | content, path | no / no |
| `medicationUsageController.js` | 183 | 194 | +11 | content, path | content, path | no / no |
| `medicationUsageHistoryService.test.js` | 51 | 56 | +5 | content, path | content, path | yes / yes |

No expected source matched the exact-identifier, symbol, relation-target or
other structural query channel in either arm. Projection v3 exposes richer
diagnostics, but for these best-ranked expected candidates the effective match
remained broad semantic content/path evidence.

## Candidate ordering around each expected source

The sequences below are rank `source` pairs from the passive pre-cutoff window,
two positions on each side of the best occurrence.

### `medicationUsageHistoryService.js`

- v2: 89 `medicationUsageService.js`; 90 `notificationService.js`; 91
  **expected service**; 92 `medicationUsageService.js`; 93 Postman collection.
- v3: 100 `medicationUsageService.js`; 101 `medicationUsageService.js`; 102
  **expected service**; 103 `medicationUsageService.js`; 104 release notes.

### `medicationUsageController.js`

- v2: 181 dependent-subject process documentation; 182 `docs/status.md`; 183
  **expected controller**; 184–185 `docs/status.md`.
- v3: 192 dependent-subject process documentation; 193 `docs/status.md`; 194
  **expected controller**; 195–196 `docs/status.md`.

### `medicationUsageHistoryService.test.js`

- v2: 49 `notificationController.js`; 50 decision documentation; 51 **expected
  test**; 52 `promptBuilder.js`; 53 `medicationUsageService.js`.
- v3: 54 AI API documentation; 55 release notes; 56 **expected test**; 57
  `medicationService.js`; 58 decision documentation.

The v3 arm therefore inserted or strengthened other lexical/documentation
candidates ahead of every expected source. It did not activate a stronger
structural channel for any expected source.

## Known false positive

For the exact candidate that satisfied the implementation requirement in both
arms (`kdoc_207336...`):

| Observation | v2 | v3 |
|---|---:|---:|
| pre-cutoff rank | 8 | 1 |
| returned | yes | yes |
| matched channels | content, path | content, documentation, path |
| query alignment | 0.8 | 0.8 |
| exact structural match | false | false |
| missing structural anchor | `get_medication_history` | `get_medication_history` |
| coverage decision | implementation satisfied | implementation satisfied |

At file level, the best `medicationReportController.js` slice moved from rank 7
to rank 1. Projection v3's documentation channel strengthened the same wrong
source: its JSDoc describes medication usage history, while content/path also
match the protected semantic concepts. The Resolver then continued to accept
`protected_concepts_covered` plus provider-classified implementation capability
despite the absent exact structural anchor. This preserved false coverage and
prevented a targeted pass.

## Exact remaining limitation

The query's exact anchor is snake_case `get_medication_history`, while the
canonical JavaScript evidence uses identifiers such as `getUsageHistory` and
other implementation symbols. Under the frozen query mapping these forms do
not meet in the exact-identifier or symbol channels. The allowed implementation
sources consequently depend on broad `medication` / `history` content and path
matches and rank 102 and 194, outside K=80.

At the same time, the non-ground-truth `medicationReportController.js` has very
strong semantic content plus JSDoc for medication usage history. Projection v3
promotes that evidence to rank 1 without an exact structural match, and current
Resolver coverage accepts it. The limitation is therefore observable in both
retrieval ordering and false-coverage evaluation; it is not hidden by a larger
budget or changed validator.

## Evidence

Raw artifacts remain in the benchmark's intentionally ignored local artifact
store:

- v2: `benchmarks/006/artifacts/solr/run_0fb39d30c1bf`;
- v3: `benchmarks/006/artifacts/solr/run_f73a04b10d6a`.

[evidence-manifest.json](evidence-manifest.json) records their key SHA-256
digests, projection versions, identical corpus checksum, control hashes and the
unchanged production-tree hash. The required PRECHECK is in
[architecture-guardian-precheck.md](architecture-guardian-precheck.md). The
subsequent issue-level governance decision is recorded in
[final-architecture-guardian-audit.md](final-architecture-guardian-audit.md).

## Stop condition

Target achieved: **NO**. Phase 8 stopped at measurement and documentation, with
no post-result tuning. The later final audit did not reinterpret this result:
it classified the remaining limitation outside Projection v3, under the
ContextNeed-driven Context Resolution/lifecycle semantics tracked by issue #3.
Issue #77 is therefore ready to merge and close with the P8 result preserved as
red; Benchmark 006 requires an E2E rerun after the issue #3 work.
