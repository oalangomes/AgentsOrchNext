# Issue #184 — Governed benchmark executor operational proof

Date: 2026-09-15  
Status: **COMPLETE — operational proof passed**

## Scope

Post-merge operational proof for Issue #184 / PR #195 using the merged generic benchmark executor without changing its security or scientific contracts.

## Identities

- Issue: `#184`
- Implementation PR: `#195`
- Merge commit: `4ecda9f5f9f95f5b6a52d7ed43c3af2e87cbab8d`
- Operational proof PR: `#208`
- Authorized benchmark SHA: `f579e7ce3addfabe5b2aec77588c999cd1abdb06`
- Manifest: `.agentsorch/benchmark.yaml`
- Manifest fingerprint: `sha256:49b05a02d82b559cbe34c45ede8b641d92c61a53ffa61e0fa99bca38decfaf90`
- Execution identity: `sha256:4b86fcbe5e7fcf75a65b236c6264b3475dbdf6b04e14e23fc0f439edfef1fd4a`
- Corpus: `oalangomes/NeuroTrack_MS`
- Corpus revision: `74ce3244956a65baed61f1dae6f498cb2be4f3b7`
- Driver: `006-native`
- Retrieval: `hybrid`, candidate budget `80`
- Runtime: Solr + Ollama `embeddinggemma`

## Governed PR execution

Run `34977990997` authorized and executed the exact SHA above. The first self-hosted attempt failed closed because the required Ollama runtime was unavailable. After Ollama became available, the same governed run was re-executed with no change to SHA or manifest and completed successfully.

Successful execute job: `104472094253`.

Passed steps included exact-SHA checkout, self-hosted manifest revalidation, Ollama/model validation, Docker resolution, isolated Solr startup, allowlisted driver execution, evidence/summary publication, artifact upload, and Solr teardown.

Artifact:

```text
benchmark-006-hybrid-34977990997
artifact_id: 10408317409
digest: sha256:686fa474d9d599a5732eb448446cd67570674e54a8f3550cf0a4880a7117c49c
```

Evidence:

```text
kind: GovernedBenchmarkEvidence
status: success
driver_return_code: 0
failure_category: null
repository_sha: f579e7ce3addfabe5b2aec77588c999cd1abdb06
manifest_fingerprint: sha256:49b05a02d82b559cbe34c45ede8b641d92c61a53ffa61e0fa99bca38decfaf90
execution_identity: sha256:4b86fcbe5e7fcf75a65b236c6264b3475dbdf6b04e14e23fc0f439edfef1fd4a
```

## Exact-SHA manual replay

Manual `workflow_dispatch` run `35005337354` targeted the same historical SHA and `.agentsorch/benchmark.yaml` while the trusted workflow was loaded from `main`.

The replay recalculated the same manifest fingerprint and execution identity, checked out the requested historical SHA in detached HEAD, and completed successfully through Ollama, Docker, isolated Solr, driver execution, evidence, artifact upload, and teardown.

Replay artifact:

```text
benchmark-006-hybrid-35005337354
artifact_id: 10412385013
digest: sha256:26274dd47772cc3c2d0f7d7721e59b405c741cb319e7f4f03bcec35431c89ae9
```

This proves that branch movement is not benchmark identity: the execution is bound to the exact repository SHA plus the versioned manifest.

## Benchmark 006 result

Frozen hybrid arm:

```text
backend: solr
retrieval_mode: hybrid
dense_enabled: true
hybrid_enabled: true
embedding_provider: ollama
embedding_model: embeddinggemma
fusion_strategy: rrf
candidate_budget: 80
```

Validation:

```text
classification: valid
native_runtime_execution: valid
controlled_arm_a_b_measurement: valid
Initial GT recovery: 3/3
Final GT recovery after bounded follow-up: 3/3
False coverage: 0
Product goal (3/3 with FC=0): true
```

Initial recovered ground truth:

```text
rank 12 — src/modules/medicationUsage/controllers/medicationUsageController.js
rank 14 — src/modules/medicationUsage/services/medicationUsageHistoryService.js
rank  1 — src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js
```

Historical Arm A recorded by the validation artifact:

```text
historical_recall_at_80: 1/3
final_gt_recovery: 1/3
false_coverage: 1
```

The two successful governed runs produced byte-identical `payload/validation.json` files:

```text
sha256:e5be4c074b27f3dad545a2c234837dbafffc1b0701da9ba5e093c5eb9cdafc66
```

The Solr snapshot indexed `9,620` documents from the frozen NeuroTrack_MS revision using `embeddinggemma`, 768-dimensional vectors, and Projection v3.

## Interpretation boundary

This proves reproducible governed execution and the frozen Benchmark 006 retrieval result for this hybrid arm. It does not establish a universal product default or superiority over every backend/configuration. The benchmark measures context-resolution/retrieval ground-truth recovery; executor work is intentionally outside this measurement boundary.

## Trust boundary

The workflow remains fail-closed: PR authorization is hosted, the `Benchmark` label and same-repository origin are checked before self-hosted routing, the exact full SHA is validated, the manifest/driver policy is checked before capacity use and revalidated self-hosted, and execution depends on successful preflight and routing.

## Final classification

- **BLOCKER:** none.
- **CONCERN:** none remaining for #184 acceptance.
- **NON-BLOCKING:** the initial unavailable-Ollama attempt demonstrates fail-closed runtime dependency handling and did not change scientific identity.
- **READY TO MERGE:** yes.

## Acceptance closure

- exact authorized SHA: **PASS**
- fingerprint and execution identity: **PASS**
- frozen corpus/runtime requirements: **PASS**
- successful evidence with no failure category: **PASS**
- evidence artifact and Job Summary: **PASS**
- exact-SHA manual replay with same execution identity: **PASS**
- byte-identical benchmark validation across successful executions: **PASS**
- fail-closed trust boundary: **PASS**

Issue #184 operational proof is complete.
