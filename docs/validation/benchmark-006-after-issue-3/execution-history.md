# Benchmark 006 — execution history after Context Resolution V2

This ledger preserves the controlled Benchmark 006 executions used while validating
Projection v3, Context Resolution V2, provider governance, multi-Need budget
allocation, and P6 follow-up behavior.

The raw artifacts remain in the benchmark's local ignored artifact directories.
This file is the durable human-readable history of each controlled run and its
interpretation. Invalid runs are retained as diagnostic evidence but are not used
as A/B product measurements.

## Frozen corpus and benchmark controls

- repository: `oalangomes/NeuroTrack_MS`
- corpus revision: `74ce3244956a65baed61f1dae6f498cb2be4f3b7`
- corpus checksum: `f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4`
- Projection version: `3`
- Projection fingerprint: `sha256:f3e6b726fe32e2acfbd8834f2ad1bc216f08322067be45145b092802731c9462`
- candidate hard limit per provider: `80`
- request-global candidate hard limit: `100`
- max evidence: `30`
- max targeted passes: `1`
- executor called: `false` in every controlled context-only run

Ground truth:

1. `src/modules/medicationUsage/services/medicationUsageHistoryService.js`
2. `src/modules/medicationUsage/controllers/medicationUsageController.js`
3. `src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js`

## Summary

| Run | Arm | AgentsOrch commit | Measurement | Initial GT | Final GT | False coverage | Main finding |
|---|---|---|---|---:|---:|---:|---|
| `run_25b94e38025f` | A | `532525363fa1cebdc400ab5b371c392ec1150b17` | valid | n/a | 1/3 | 1 | Contemporary legacy/bootstrap control reproduced the historical baseline exactly |
| `benchmark006-native-da26e8275779` | first native attempt | `532525363fa1cebdc400ab5b371c392ec1150b17` | **invalid controlled comparison** | 0/3 | 0/3 | 1 | Lifecycle promoted all loaded provider definitions, causing local-provider budget starvation before Solr |
| `benchmark006-native-a07a1e716174` | B1 | `1152c6e4b465c0291a5872d181fbd2291a068c4e` | valid | 1/3 | 1/3 | 0 | Provider policy fixed; native fail-closed safety improved, but the first Need consumed Solr's cumulative provider budget |
| `benchmark006-native-90d1f86be66b` | B2 | `6c10bcd090b99422ae2667b628c5e24dad6bec4e` | valid | 1/3 | 1/3 | 1 | Need fairness worked, but speculative follow-up reservation truncated implementation discovery to 40 candidates |
| `benchmark006-native-eba86552f048` | B2.1 | `940a155bb55e96630d2d159af1e10a88153e06c1` | valid | **2/3** | **2/3** | **1** | Fair allocation recovered both service and test GT; remaining defect isolated to circular self-grounding |

## Arm A — contemporary legacy/bootstrap control

Run:

`run_25b94e38025f`

AgentsOrch commit:

`532525363fa1cebdc400ab5b371c392ec1150b17`

Outcome:

- controlled execution: valid
- Recall@80 / final GT recovery: `1/3`
- false coverage: `1`
- expected service: rank `102`, not returned
- expected controller: rank `194`, not returned
- expected test: rank `56`, returned
- false positive implementation satisfier:
  `src/modules/medicationReport/controllers/medicationReportController.js`
- targeted passes: `0`
- executor called: `false`

Interpretation:

This reproduced the historical Projection v3 baseline exactly and remains the
frozen Arm A control. It exercises the legacy/bootstrap compatibility path, not
the native persisted ContextNeed v3 path.

## Invalid first native execution — provider-policy bypass

Run:

`benchmark006-native-da26e8275779`

AgentsOrch commit:

`532525363fa1cebdc400ab5b371c392ec1150b17`

Runtime execution itself was valid and fail-closed, but the controlled comparison
was invalid.

Configured policy:

- `solr-knowledge`
- `repository-knowledge`
- `github-issues`

Actual provider composition incorrectly also included:

- `local-semantic-code`
- `local`

Observed budget consumption:

- `local-semantic-code`: 80 admitted
- `local`: 20 admitted
- request-global candidates: 100/100
- `repository-knowledge`: skipped after budget exhaustion
- `solr-knowledge`: skipped after budget exhaustion
- tests received no retrieval opportunity

Observed metrics:

- initial GT recovery: `0/3`
- final GT recovery: `0/3`
- false coverage: `1`

Classification:

- native runtime execution: valid
- controlled Arm A/B measurement: **invalid**
- reason: provider-policy bypass / budget starvation

This run is diagnostic evidence only and must never be used as the native product
score.

## Arm B1 — native path after provider-policy correction

Run:

`benchmark006-native-a07a1e716174`

AgentsOrch commit:

`1152c6e4b465c0291a5872d181fbd2291a068c4e`

Outcome:

- controlled measurement: valid
- initial GT recovery: `1/3`
- final GT recovery: `1/3`
- false coverage: `0`
- correct service recovered at rank `49`
- controller GT remained outside cutoff
- test received no useful Solr retrieval opportunity
- executor called: `false`

Provider behavior:

- implementation consumed `80/80` Solr candidates
- request-global usage became `80/100`
- repository-knowledge returned `manifest_not_configured`
- tests could not query Solr because the cumulative provider budget was already exhausted
- P6 could not make a useful Solr targeted call for the same reason

Interpretation:

Native Context Resolution V2 improved safety by eliminating false coverage, but
exposed a generic multi-Need scheduling problem: one required Need could
monopolize a useful provider before other required Needs got an initial
opportunity.

This finding motivated issue #86.

## Arm B2 — first need-aware allocator

Run:

`benchmark006-native-90d1f86be66b`

AgentsOrch commit:

`6c10bcd090b99422ae2667b628c5e24dad6bec4e`

Outcome:

- controlled measurement: valid
- initial GT recovery: `1/3`
- final GT recovery: `1/3`
- false coverage: `1`
- tests GT recovered at rank `8`
- implementation service GT at rank `49` was outside the 40-candidate initial lease
- executor called: `false`

Observed Solr allocation:

- implementation: 40 admitted
- tests: 20 admitted
- 20 provider candidate slots effectively protected for a hypothetical follow-up

Interpretation:

The allocator fixed required-Need starvation, but speculative follow-up
reservation reduced initial retrieval depth enough to remove valid implementation
evidence while leaving a false implementation satisfier available.

The lesson was architectural, not benchmark-specific: future targeted work must
not reserve candidate capacity before it is known to be needed.

## Arm B2.1 — required-Need fairness, follow-up residual only

Run:

`benchmark006-native-eba86552f048`

AgentsOrch commit:

`940a155bb55e96630d2d159af1e10a88153e06c1`

Outcome:

- classification: `valid`
- native runtime execution: `valid`
- controlled Arm A/B measurement: `valid`
- initial GT recovery: **`2/3`**
- final GT recovery: **`2/3`**
- false coverage: **`1`**
- product goal 3/3 with false coverage 0: not reached
- executor called: `false`
- inference configured/attempted: `false`

Recovered ground truth:

### Service

`src/modules/medicationUsage/services/medicationUsageHistoryService.js`

- implementation discovery
- Solr pre-cutoff rank: `49`
- returned: yes
- final recovered: yes
- selected as satisfying evidence: no

### Controller

`src/modules/medicationUsage/controllers/medicationUsageController.js`

- implementation discovery
- Solr pre-cutoff rank: `88`
- returned: no
- final recovered: no

### Test

`src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js`

- tests discovery
- Solr pre-cutoff rank: `8`
- returned: yes
- final recovered: yes
- selected as satisfying evidence: no

Observed Solr allocation:

- implementation: `53` admitted
- tests: `27` admitted
- provider cumulative: `80/80`
- request-global cumulative: `80/100`

The 53/27 split is an emergent result of the generic weighted allocator
(target/minimum-based required fairness); it is not a benchmark hardcode.

Provider policy remained clean:

- considered: `solr-knowledge`, `repository-knowledge`, `github-issues`
- unauthorized providers considered: none
- unauthorized providers called: none

### Remaining false coverage

Incorrect implementation satisfier:

`src/modules/medicationReport/controllers/medicationReportController.js`

Its satisfaction record reported:

- `grounded=true`
- grounding reason: `grounded_query_signal_observed`
- grounding source: the same medication report controller source
- matched structural anchor: `getUsageHistory`
- alignment: `0.8`
- capability: `implementation`

This isolates the next defect: an `observed_repository` signal can currently be
used to ground the same canonical source that originated that observation.

That is circular self-grounding:

```text
candidate A
  -> source-native symbol X is observed from A
  -> follow-up plan persists X as grounded observed_repository
  -> candidate A is reevaluated
  -> A contains X
  -> A grounds itself
  -> false satisfaction
```

Required next invariant:

> Repository observation may guide retrieval and corroboration, but a canonical
> source must not use an observation originating from that same canonical source
> as independent grounding for itself.

The comparison must be made at canonical source/evidence identity, not only
candidate/chunk id, so two chunks from one file cannot manufacture independence.

## Current experimental conclusion

The evolution is positive but incomplete:

```text
Arm A
1/3, FC1
  -> legacy false coverage

Arm B1
1/3, FC0
  -> native safety improved
  -> provider budget starvation discovered

Arm B2
1/3, FC1
  -> required fairness introduced
  -> speculative follow-up reservation caused truncation

Arm B2.1
2/3, FC1
  -> starvation fixed
  -> service + test GT recovered
  -> remaining false coverage isolated to circular self-grounding
```

Do not change candidate hard limits, ground truth, aliases, Query Planner,
ContextNeed fixture, provider policy, Projection, or grounding thresholds to make
this benchmark green.

The next controlled rerun should happen only after the circular self-grounding
defect is corrected generically. Arm C must wait until the deterministic native
baseline is stable.
