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
| `benchmark006-native-89f63ac4d594` | B2.2 | `45ade2203ed394dc8a72b6991a429f21fe89a711` | valid | **2/3** | **2/3** | **0** | Self-grounding rejection worked; source-level recovery remained 2/3, but useful implementation evidence fell outside the 53-candidate lease and correct test evidence remained ungrounded |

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

## Arm B2.2 — observed_repository self-grounding rejected

Run:

`benchmark006-native-89f63ac4d594`

AgentsOrch commit:

`45ade2203ed394dc8a72b6991a429f21fe89a711`

Outcome:

- classification: `valid`
- native runtime execution: `valid`
- controlled Arm A/B measurement: `valid`
- initial GT source recovery: **`2/3`**
- final GT source recovery: **`2/3`**
- false coverage: **`0`**
- implementation requirement: `gap`
- tests requirement: `gap`
- selected evidence: `0`
- product goal 3/3 with false coverage 0: not reached
- executor called: `false`
- inference configured/attempted: `false`

This is the first valid native run after the generic self-grounding correction.
The correction behaved as intended: the previous false implementation satisfier
was no longer allowed to ground itself through an `observed_repository` signal
originating from the same canonical source.

### Ground-truth source recovery versus useful evidence recovery

The source-level benchmark metric remained 2/3, but the raw artifact shows an
important granularity distinction.

#### Implementation service

`src/modules/medicationUsage/services/medicationUsageHistoryService.js`

The source appeared in implementation discovery:

- best returned source-level rank: `49`
- returned: yes
- final source recovered: yes
- selected as evidence: no

However, the admitted rank-49 slice did not carry usable implementation
authority for this Need:

- query alignment: `0.0`
- capability compatible: `false` for the implementation evaluation
- grounding: `false`
- grounding reason: `no_need_specific_evidence_support`

A second slice from the same canonical source containing the actual
`listMedicationUsages` implementation was visible in the diagnostic ordering
at pre-cutoff rank `74`, but it was outside the implementation allocator lease
of `53` admitted Solr candidates.

Therefore this run distinguishes:

```text
GT source discovered                  yes
useful GT implementation slice admitted no
```

The 2/3 source-level recovery metric must not be interpreted as 2/3 usable
satisfying evidence.

#### Controller

`src/modules/medicationUsage/controllers/medicationUsageController.js`

- best implementation pre-cutoff rank: `88`
- returned: no
- final source recovered: no

This source contains the independent `getUsageHistory` implementation but was
outside the admitted implementation window.

#### Test

`src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js`

The correct test evidence was genuinely admitted:

- first useful slice pre-cutoff rank: `8`
- another slice pre-cutoff rank: `17`
- returned: yes
- evidence compatibility: `true`
- capability compatibility: `true`
- relevance eligible: `true`
- best query alignment: `0.8`
- grounding: `false`
- grounding reason: `no_need_specific_evidence_support`
- rejection reason: `insufficient_grounding`

Unlike the implementation service case, this is not merely a source-granularity
retrieval miss: correct, aligned test evidence reached the Resolver but still
had no legitimate grounding authority.

### Self-grounding correction verified

The previous false satisfier:

`src/modules/medicationReport/controllers/medicationReportController.js`

was reevaluated after follow-up and rejected with:

- `grounded=false`
- grounding reason: `observed_repository_self_grounding_rejected`
- requirement satisfaction: false

False coverage therefore fell from `1` to `0` without changing aliases,
ranking, Query Planner, ContextNeed, Projection, providers, budgets, or
RequirementSatisfaction thresholds.

### P6 observations and liveness

The single global follow-up pass was consumed by the implementation Need.
The persisted deterministic follow-up plan added four grounded
`observed_repository` signals:

- `createMedication`
  from `src/modules/medication/controllers/medicationController.js`
- `buildGenerateSuggestionPrompt`
  from `src/modules/ai/utils/promptBuilder.js`
- `generateMedicationInsights`
  from `src/modules/medication/services/medicationInsightService.js`
- `getUsageHistory`
  from `src/modules/medicationReport/controllers/medicationReportController.js`

The desired source-native implementation symbol `listMedicationUsages` was
not available to observation because its useful slice was outside the
implementation lease.

After the two initial Solr calls:

- implementation: `53` admitted
- tests: `27` admitted
- Solr cumulative provider budget: `80/80`
- request-global candidate budget: `80/100`

The follow-up reevaluated existing evidence first and correctly remained
unresolved after rejecting self-grounding. It then required targeted retrieval,
but Solr had no remaining provider candidate budget. The only targeted provider
attempt recorded was `repository-knowledge`, which was skipped with
`manifest_not_configured`.

The global P6 budget reported:

- pass limit: `1`
- passes used: `1`
- observed signals used: `4`
- planning signals used: `8 / 16`
- inference attempts: `0`

Both Needs ended with stop reason `targeted_pass_budget_exhausted`; tests never
received an independent P6 pass.

### Interpretation

This run is positive for governance and negative for product completeness.

It proves:

1. circular `observed_repository` self-grounding is fixed generically;
2. false coverage can fall to zero while the runtime remains fail-closed;
3. source-level GT recovery is too coarse to explain Need satisfaction by
   itself;
4. the implementation allocator admitted the GT file but not its useful
   implementation slice;
5. correct test evidence was admitted and aligned but remained ungrounded;
6. P6 reached reevaluation correctly, but its independent-corroboration path had
   no residual Solr provider budget and the tests Need received no pass.

Do not tune ranking, aliases, candidate hard limits, Query Planner, ContextNeed,
provider policy, Projection, or RequirementSatisfaction thresholds from this
run. The next work is causal investigation of evidence granularity, grounding
authority, and P6 liveness.

## Causal investigation after Arm B2.2

This investigation uses the raw artifacts from
`benchmark006-native-89f63ac4d594`, the frozen NeuroTrack revision, the
current Context Resolution V2 implementation at
`45ade2203ed394dc8a72b6991a429f21fe89a711`, Issue #3 contracts, and the
current Slice 03/#43 boundary. No benchmark rerun, tuning, budget change, or
production change was performed.

### I1 — source recovery versus satisfier-bearing evidence

The native `2/3` metric is source-level recovery and must not be interpreted
as two useful satisfying evidences.

Implementation service:

- source `medicationUsageHistoryService.js` appeared twice in the diagnostic
  ordering;
- rank `49` was admitted, but it was the import/header slice, with
  `query_alignment=0.0`, no symbols, and no proven implementation capability;
- rank `74` contained the actual `listMedicationUsages` implementation with
  stronger alignment, but was outside the implementation lease of `53`;
- therefore the GT source was discovered while its satisfier-bearing slice was
  not admitted.

Tests:

- the correct test source was admitted at ranks `8` and `17`;
- the rank-8 slice had `knowledge_type=tests`, compatible test evidence,
  relevance eligibility, and alignment `0.8`;
- it still failed exclusively at grounding with
  `no_need_specific_evidence_support`.

Conclusion: implementation and tests are failing at different layers. Source
recovery is useful as a retrieval metric but is insufficient to explain Need
satisfaction.

### I2 — grounding authority and lifecycle ownership

The current native grounding channels are:

1. governed reusable evidence;
2. compatible relationship;
3. explicit reference resolution;
4. independently grounded query signal observation;
5. requested identifier observed in the candidate.

Semantic overlap and retrieval membership are intentionally not grounding;
existing regression tests explicitly preserve that invariant.

The lifecycle-created initial planning inputs in B2.2 contained:

- `requested_identifiers=[]`;
- `explicit_references=[]`;
- `allowed_governed_context_refs=[]`;
- no observed signals.

`QueryPlanningInput` has a first-class `requested_identifiers` contract, but
`ConfiguredLifecycleRuntime` currently has no producer for that field. It
builds the input from Need semantics, governed reusable context, and
`scope.path_refs` only.

Issue #3 explicitly models query planning as consuming ContextNeed plus allowed
governed context plus explicit references/identifiers. Issue #43 owns richer
ContextNeed derivation by Stage/scope/state/contracts, but its current contract
does not yet close the requested-identifier producer boundary.

Important: populating `get_medication_history` as a requested identifier would
not by itself solve the tests Need, because the correct test evidence does not
contain that identifier. Tests still require a legitimate grounding path such
as governed reuse, a compatible relationship, an independently observed
repository fact, an explicit reference, or another explicitly approved
provider-independent structural grounding rule.

Classification: missing initial identifier authority remains a B/D ownership
boundary, not something the benchmark harness should synthesize.

### I3 — P6 query effectiveness versus provider liveness

The persisted implementation follow-up plan is valid and deterministic. It
contains four exact, grounded `observed_repository` signals:

- `createMedication`;
- `buildGenerateSuggestionPrompt`;
- `generateMedicationInsights`;
- `getUsageHistory`.

The exact `getUsageHistory` observation originated from
`medicationReportController.js`; self-grounding for that canonical source is
now correctly rejected.

Independent corroboration exists in the frozen corpus:
`medicationUsageController.js` also defines `getUsageHistory` and imports /
uses `listMedicationUsages`.

The Solr backend maps exact signals strongly to structural fields such as
`content_identifiers_exact` and `symbols`, and existing structural-ranking
tests prove exact symbol/identifier matches outrank shallow prose. Therefore the
persisted follow-up query has a plausible generic route to the independent
controller.

However, B2.2 cannot empirically prove the resulting targeted rank because Solr
was already at its request-global per-provider hard limit:

- implementation initial: `53`;
- tests initial: `27`;
- Solr cumulative: `80/80`;
- global request candidates: `80/100`.

The follow-up had no Solr candidate capacity. The only recorded targeted
provider attempt was `repository-knowledge`, skipped as
`manifest_not_configured`.

An exact live replay of the persisted follow-up query against the same Solr
snapshot is the only remaining empirical sub-check. It must be diagnostic only
and must not feed candidates back into satisfaction or alter frozen budgets.

### I4 — global follow-up-pass semantics

The current behavior is deliberate, not accidental.

`_FollowUpBudget` is request-global and documents its allocations as shared
cumulatively by every Need. A pass is consumed inside one Need's follow-up
loop before planning. Existing regression
`test_global_pass_budget_is_allocated_deterministically_across_needs`
explicitly asserts that with two unresolved Needs and
`max_targeted_passes=1`, the first Need receives the single follow-up and the
second ends with `targeted_pass_budget_exhausted`.

Therefore B2.2's behavior:

- implementation consumes pass 1;
- tests receives no follow-up;

matches the current product contract/tests.

Issue #3 requires bounded follow-up for still-unmet Needs but does not
unambiguously define whether a “pass” is a request-wide round over all unmet
Needs or one Need-local follow-up attempt. Changing this is therefore an
architecture/policy decision, not a benchmark bugfix.

### Additional liveness finding — observed vocabulary is narrower than the Issue #3 design

Current `_follow_up_planning_input(...)` inspects only
`candidate.metadata["symbols"]`.

It does not currently admit other source-native facts contemplated by Issue #3
for bounded follow-up, such as generic identifiers, relation targets, technical
roles, paths, or references.

This matters directly for the tests Need:

- the correct test slices have `symbols=[]`;
- their source content contains `service.listMedicationUsages`;
- no new repository observation can be produced from those correct test
  candidates by the current P6 observation function;
- even with another follow-up pass, the tests Need has no current
  evidence-grounded observation path from those candidates.

This is a generic Context Resolution V2 completeness/liveness finding, not
benchmark vocabulary tuning.

### Combined classification

The run exposes several independent facts rather than one remaining defect:

- **A / retrieval effectiveness:** the satisfier-bearing implementation slice
  ranked `74`, outside the `53` initial lease;
- **B / lifecycle derivation boundary:** the public lifecycle currently has no
  producer for `QueryPlanningInput.requested_identifiers`;
- **D / Context Resolution liveness:** P6 observation is symbols-only and cannot
  progress from the correct test evidence;
- **D / budget interaction candidate:** a valid follow-up plan can require the
  same provider after initial work has consumed its cumulative hard limit;
- **design decision, not confirmed defect:** one request-global follow-up pass
  is intentionally consumed by the first unresolved Need.

Ground truth remains coherent and the B2.2 harness is valid, so C and E are not
the primary explanations.

No new Arm B should be run until the architectural ownership of the B/D
findings is decided. Arm C remains out of scope.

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

Arm B2.2
2/3 source recovery, FC0
  -> circular self-grounding fixed
  -> useful implementation slice remained outside allocation
  -> correct test evidence admitted but ungrounded
  -> P6 independent corroboration blocked by exhausted Solr provider budget
```

Do not change candidate hard limits, ground truth, aliases, Query Planner,
ContextNeed fixture, provider policy, Projection, or grounding thresholds to make
this benchmark green.

The circular self-grounding defect is now corrected generically. Do not run
another tuning-oriented Arm B yet. First complete causal investigation of:

1. source recovery versus satisfier-bearing evidence recovery;
2. the legitimate grounding authority expected for correctly retrieved evidence;
3. P6 liveness when corroboration is required after initial provider capacity is
   consumed.

Arm C must wait until the deterministic native baseline is understood and
stable.
