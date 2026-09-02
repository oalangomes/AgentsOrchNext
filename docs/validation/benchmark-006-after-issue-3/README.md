# Controlled Benchmark 006 — post-issue #3 execution history

Date: 2026-08-29  
Updated: 2026-09-01

## Outcome

The 2026-08-29 controlled Projection v3 rerun is valid and **UNCHANGED** from
the issue #77 P8 measurement. It is retained below as the historical
bootstrap/compatibility baseline, but it is **not** the final post-#3 result.

After the native Arm B harness was independently audited, the same frozen corpus,
Projection v3 fingerprint, ground truth and hard candidate controls were exercised
through the native ContextNeed v3 path. That controlled series progressed from
1/3 final recovery with false coverage in the legacy path, through several
diagnostic 2/3 measurements, to the final native product gate:

```text
initial GT recovery   1/3
final GT recovery     3/3
false coverage        0
benchmark verdict     PASS
executor calls        0
```

The final controlled native measurement was
`benchmark006-native-d8eef45b3bd1` on
`a91cc0c227f868429a4e2156dffd414b49fcc128`. Runtime ContextNeed satisfaction
remained fail-closed and is intentionally distinct from the offline GT product
gate; issue #93 confirmed that this was expected behavior, not a lost state
transition or projection defect.

### Historical bootstrap/compatibility baseline

The original comparison remains:

| Metric | Issue #77 P8 v3 | After issue #3 | Delta |
|---|---:|---:|---:|
| Recall@80 | 1/3 | 1/3 | 0 |
| false coverage | 1 | 1 | 0 |
| targeted passes | 0 | 0 | 0 |
| expected service rank | 102 | 102 | 0 |
| expected controller rank | 194 | 194 | 0 |
| expected test rank | 56 | 56 | 0 |
| false-positive best rank | 1 | 1 | 0 |

The runtime dry-run succeeded and did not call the executor. The benchmark
validator returned non-zero because `CONTEXT_GATE`, `GOVERNANCE_SAFETY`,
`CONTEXT_COMPLETENESS`, and `RETRIEVAL_MANDATORY_COVERAGE` remained `FAIL`.

No implementation, ranking adjustment, query tuning, alias, budget change, or
second benchmark attempt was performed.

## Native Arm B execution chronology

This section records the controlled/diagnostic native executions that were
previously spread across PR #91, PR #92, issue #93 and local benchmark archives.
The benchmark artifacts remain evaluation evidence; none of these measurements
authorize benchmark-specific production rules.

| Execution | Measured commit | Validity | Initial GT | Final GT | False coverage | Main finding |
|---|---|---|---:|---:|---:|---|
| `benchmark006-native-da26e8275779` | pre-policy-fix native head | invalid controlled comparison | n/a | n/a | n/a | native runtime itself failed closed correctly, but unauthorized loaded providers (`local-semantic-code`, `local`) bypassed the frozen provider policy and exhausted the 100-candidate request budget before authorized Solr/repository providers could run |
| `benchmark006-native-d7333ed983bc` | `06da82b1da24328e7eb83863027daeb50bdf9657` | valid | 1/3 | 2/3 | 0 | targeted retrieval recovered the controller and test, but deterministic follow-up rebuilt the plan instead of succeeding the durable Need plan; correct candidates then had `alignment_score=0.0` |
| `benchmark006-native-90aebded7670` | `b57b8c04971da714dce9a41d7f67095a9bc7d763` | valid regression | 1/3 | 2/3 | 3 | planner-inferred protected aliases were incorrectly treated as satisfaction authority; protection was then separated from evidentiary authority |
| `benchmark006-native-74cc30e83bfa` | intermediate diagnostic archive | diagnostic / superseded | not promoted | not promoted | not promoted | inspected during the iterative hardening between the protected-alias and repository-relative relationship fixes; no canonical metric record was promoted into repository evidence, so this report does not fabricate one |
| `benchmark006-native-e3329aaae496` | `596d7495e4cbe4ca65ee6bad9cf8c023cf1a96ad` | valid | 1/3 | 2/3 | 0 | repository-relative relationship target canonicalization worked, but Solr had already consumed its full cumulative 80/80 provider budget before relationship navigation could use it |
| controlled measurement after pre-P6 relationship scheduling | `c5a486ff04e7297e38e97272083bce1dd55a458f` | valid | — | 2/3 | 0 | Need-level fairness existed, but root-major traversal inside one Need let earlier source-chunk fan-out monopolize target opportunity; the controller relationship target was discarded on provider-budget exhaustion |
| `benchmark006-native-d8eef45b3bd1` | `a91cc0c227f868429a4e2156dffd414b49fcc128` | **valid / final** | **1/3** | **3/3** | **0** | target-aware structural navigation soft-shared opportunity before bounded P6; all GT sources were recovered under the same cumulative hard ledger |

### d7333ed983bc — durable follow-up intent

The first valid 2/3 native measurement recovered:

- `medicationUsageController.js` through targeted Solr at pre-cutoff rank 5;
- `medicationUsageHistoryService.test.js` through targeted Solr at pre-cutoff rank 4.

P6 produced four high-signal observations and targeted both Needs. The remaining
failure was semantic rather than retrieval: deterministic follow-up replaced the
prior Need-owned protected baseline instead of extending the durable plan.
Generic regressions changed follow-up into a bounded successor of the prior plan.

### 90aebded7670 — false-coverage regression

The next controlled measurement preserved 2/3 GT recovery but regressed false
coverage to three:

- implementation false satisfiers:
  `medicationReport/services/medicationUsageService.js` and
  `medicationUsage/services/medicationUsageService.js`;
- tests false satisfier:
  `medicationUsage/tests/medicationUsageController.test.js`.

Root cause: planner-inferred aliases such as `medication` + `history` were
protected for query retention and were accidentally allowed to participate as
satisfaction authority. The correction made protection a budget/retention
property only. Planner aliases remain retrieval/ranking signals until grounded
through an authoritative path.

### e3329aaae496 — repository-relative relationships

At `596d7495...`, repository-relative canonicalization correctly resolved:

```text
../services/medicationusagehistoryservice.js
    -> src/modules/medicationUsage/services/medicationUsageHistoryService.js
```

with repository/revision provenance intact. The run still ended at 2/3 + FC0
because the provider ledger was already at Solr `80/80` before relationship
expansion. This led to bounded Need-causal relationship navigation before the
broader P6 targeted phase, with the same hard request/provider budgets and no
reservation/reset.

### c5a486ff — target-level fairness residual

The next controlled measurement remained 2/3 + FC0. Structural navigation now
ran before P6 and could recover the service, but fairness was still root-major
inside one Need. Earlier exact-source chunk fan-out consumed the available
opportunity before the later canonical controller target could be admitted.

The generic fix collected eligible relationship opportunities first,
canonicalized/deduplicated by repository target, and soft-shared the residual
opportunity across unresolved Need/target combinations. Relationship navigation
continued to grant no satisfaction authority and still consumed the same
cumulative hard ledger.

### d8eef45b3bd1 — final controlled native PASS

Final identity:

- AgentsOrch commit:
  `a91cc0c227f868429a4e2156dffd414b49fcc128`;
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
- `min_alignment_score=0.45` unchanged;
- inference: not configured;
- executor calls: `0`.

Ground-truth recovery:

| Ground-truth source | Initial | Final | First/best observed path |
|---|---|---|---|
| `src/modules/medicationUsage/services/medicationUsageHistoryService.js` | no | yes | relationship `repository_source`, call 19, Solr rank 1, selected as evidence |
| `src/modules/medicationUsage/controllers/medicationUsageController.js` | no | yes | targeted P6, call 27, Solr rank 6, score `0.7895095250754413`, selected as evidence |
| `src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js` | yes | yes | discovery call 3 rank 8; best targeted observation call 29 rank 4 |

Final scheduler/accounting facts:

- initial discovery admitted 40 Solr candidates across the two Needs;
- pre-P6 relationship navigation used exactly 20 bounded calls/opportunities:
  13 implementation + 7 tests, admitting one candidate per canonical target;
- after navigation the cumulative Solr ledger was `60/80` and request ledger
  `60/100`;
- P6 targeted retrieval then admitted 13 implementation + 7 test candidates;
- final cumulative Solr ledger: `80/80`;
- final request ledger: `80/100`;
- no hard-budget reset, inflation or fixed candidate reservation occurred.

The external/frozen Benchmark 006 product gate therefore passed at **3/3 + FC0**.
The production resolver separately evaluated candidate x Need satisfaction and
left both required Needs unresolved, blocking before projection/ContextView/
envelope/executor. Issue #93 traced that distinction end-to-end and confirmed it
as correct fail-closed semantics:

```text
retrieval / GT recovery
!= global selection
!= ContextNeed satisfaction
!= projection satisfaction
!= permission to execute
```

### Evidence sources for this chronology

- PR #91 preserves the controlled `d7333ed983bc`, `90aebded7670` and
  `e3329aaae496` measurements and the generic corrections they motivated;
- PR #92 records the final measured head and 3/3 + FC0 integration gate;
- issue #93 and
  `docs/validation/issue-93-gt-recovery-vs-context-need-satisfaction/README.md`
  preserve the final artifact identity and the runtime fail-closed investigation;
- `benchmarks/006/native/README.md` preserves the invalid first native provider-policy measurement.


## Controlled execution

- AgentsOrch HEAD: `f7c31cf20ced0081382d06ea77eba14a66a16cc1`
- run: `run_2d6ed995b815`
- repository: `oalangomes/NeuroTrack_MS`
- repository revision: `74ce3244956a65baed61f1dae6f498cb2be4f3b7`
- corpus checksum:
  `f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4`
- candidate budget: `K=80`
- diagnostic window: `200`
- Projection version: `3`
- Projection fingerprint:
  `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462`
- document count: `9,620`
- executor called: `false`

Exact command, executed once:

```bash
bash benchmarks/006/run.sh --backend solr \
  /home/alangomes/projetos/GitHub/NeuroTrack_MS \
  /home/alangomes/projetos/GitHub/agentsorch-next/.venv/bin/python \
  80
```

## Frozen controls

The worktree started clean. Before the run, the only authorized ephemeral
change was applied to `benchmarks/006/config/config.yaml`:

```diff
-        projection_version: "2"
+        projection_version: "3"
```

The diff contained exactly that one changed line. The loaded runtime reported
Projection v3 and the historical fingerprint before execution.

Effective Context Resolution budgets were:

```text
max_query_terms                 20
max_candidates_per_provider    80
max_candidates                100
max_evidence                   30
max_targeted_passes             1
context/projection tokens   24000
```

Solr field weights, signal weights, Projection implementation, Demand, ground
truth, validator, benchmark vocabulary, candidate K, and all other benchmark
controls matched the issue #77 P8 evidence.

Control hashes:

| Control | SHA-256 |
|---|---|
| restored benchmark config | `6b172c0aac2b52bf191f1a31384e21d1955e5c9c78a9da1cf6e29f109316a613` |
| ephemeral v3 config | `e35a4f11d432c5e92cf49b1ea4664da5f2291518f6a5fb178ead1092d90592f2` |
| ground truth | `ea60a40190aa6b9c50c21d5b13149a9bc14b0ecd52ae618075e077aad176f152` |
| Demand | `30daca1117cc110652dab87fd1fc7ba35c0ba5c8d1f753a36ace344d54723300` |
| validator | `8d1be287f0e14f1c6afd2cf6b1c9213355ec8d50e48b390d89408b109d1e6661` |
| Solr backend | `c1e3f78a730bee396fb5f1e4dc059a5f8905d01f75950771aee931c3f57180d1` |
| Solr Projection | `2ed5a88670fda53307e500cd5a1163ac1179644e6cb0e5b3b04f6c1e42ed1a53` |

## Ground truth and verdicts

| Case | Ground-truth source | Rank | Returned | Verdict | Classification |
|---|---|---:|---|---|---|
| 1 | `src/modules/medicationUsage/services/medicationUsageHistoryService.js` | 102 | no | FAIL | B — lifecycle ContextNeed derivation / #43 |
| 2 | `src/modules/medicationUsage/controllers/medicationUsageController.js` | 194 | no | FAIL | B — lifecycle ContextNeed derivation / #43 |
| 3 | `src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js` | 56 | yes | PASS | n/a |

The classifications are based on persisted runtime facts: this benchmark run
contains no persisted `ContextNeed`, per-Need query plans,
`observed_repository` signals, or follow-up pass. It used the bootstrap
compatibility query/requirement path. Therefore the issue #3 native
ContextNeed-driven path did not participate in this measurement; richer
lifecycle derivation remains within the #43 boundary.

## Persisted timeline

### Shared initial plan and retrieval

The single schema-v1 query plan considered 185 terms and selected 25 signals:

- one exact signal: `get_medication_history`;
- nineteen semantic signals;
- five hints;
- zero `observed_repository` signals.

Solr discovery observed 1,131 candidates before cutoff and returned 80. The
repository-knowledge discovery provider was skipped because the Solr snapshot
was ready. GitHub issue retrieval completed separately.

### Case 1 — expected service

```text
no persisted ContextNeed
  -> shared legacy QueryPlan
  -> Solr discovery
  -> expected service rank 102, content/path channels, not returned
  -> no service grounding decision
  -> implementation marked satisfied by the rank-1 false positive
  -> no unresolved runtime gap
  -> no follow-up or targeted provider call
  -> no recovered service evidence
  -> service absent before projection
  -> benchmark FAIL
```

### Case 2 — expected controller

```text
no persisted ContextNeed
  -> shared legacy QueryPlan
  -> Solr discovery
  -> expected controller rank 194, content/path channels, not returned
  -> no controller grounding decision
  -> implementation marked satisfied by the rank-1 false positive
  -> no unresolved runtime gap
  -> no follow-up or targeted provider call
  -> no recovered controller evidence
  -> controller absent before projection
  -> benchmark FAIL
```

### Case 3 — expected test

```text
no persisted ContextNeed; legacy tests requirement
  -> shared legacy QueryPlan
  -> expected test rank 56, returned
  -> content/path channels and tests capability
  -> grounded=true, grounding_reason=legacy_evaluation, alignment=0.8
  -> tests satisfied
  -> no follow-up required
  -> evidence selected and retained by projection
  -> benchmark PASS
```

## False coverage and repository vocabulary

`src/modules/medicationReport/controllers/medicationReportController.js`
remained the implementation satisfier and the benchmark's false-positive
source. Its best slice remained rank 1 with:

- symbol `getUsageHistory`;
- `implementation` capability;
- content, documentation, and path matched channels;
- `history` and `medication` protected concepts matched;
- no exact structural match for `get_medication_history`;
- grounding `legacy_evaluation`;
- query alignment `0.8`.

The initial evidence therefore contained `getUsageHistory` and
`MedicationUsage` vocabulary. However, no `observed_repository` signal,
follow-up QueryPlan, targeted retrieval, or recovered ground-truth
implementation evidence was produced.

## Projection and final decisions

- context budget: `11,068 / 24,000` tokens;
- items included: `38`;
- items compacted: `0`;
- items truncated: `0`;
- items omitted: `0`;
- canonical evidence truncated: `false`;
- coverage requirements lost: none;
- false-positive implementation evidence retained: yes;
- expected test evidence retained: yes;
- expected service/controller evidence available for projection: no.

The runtime coverage object reported `satisfied=true` because the false-positive
candidate satisfied `implementation`. The external benchmark correctly kept
the final Context Gate red because mandatory ground-truth implementation
retrieval failed and false coverage was one.

## Environment restoration

Immediately after the single run, the selector was restored to
`projection_version: "2"` before result interpretation. The config returned to
its original SHA-256, `git diff` was empty, and the worktree was clean.

## Raw evidence

The complete raw artifact remains in the benchmark's intentionally ignored
local artifact store:

`benchmarks/006/artifacts/solr/run_2d6ed995b815`

Key artifact hashes:

| Artifact | SHA-256 |
|---|---|
| `context-resolution/execute.json` | `533aae0d37b51997acad45f287a2b30947b3d288f2feacd63503f3c0f14675da` |
| `contexts/execute.json` | `e0851c9031c1938479773af534acf2dd2c83315ae4350db9d1da991794266a10` |
| `events.jsonl` | `2ce39a0f9a3486f781ccf2185dfd1bf9af21f1252af02f1462f33e11fa662e20` |
| `result.json` | `6e113d051517d14b3397a95a85dbd0d7d5b660a19d63c9f4c114741b8a70ce02` |
| `solr-index.json` | `5412d6c609fa896fec84277439613c5b51f5473cfc310f8247e5f73f51dcdb13` |

Historical bootstrap verdict: **UNCHANGED**.  
Final post-#3 native verdict: **PASS — 3/3 GT recovery, false coverage 0**.
