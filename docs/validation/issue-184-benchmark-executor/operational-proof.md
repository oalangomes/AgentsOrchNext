# Issue #184 — Governed benchmark executor operational proof

Date: 2026-09-15  
Status: **IN PROGRESS — self-hosted runner unavailable/queued before execution**

## Scope

Post-merge operational proof for Issue #184 / PR #195. This proof exercises the merged generic benchmark executor without changing its security or scientific contracts.

## Merged implementation identity

- Issue: `#184`
- Implementation PR: `#195`
- Merge commit on `main`: `4ecda9f5f9f95f5b6a52d7ed43c3af2e87cbab8d`
- Operational proof PR: `#208`
- Proof branch: `benchmark/006-hybrid`

## Governed PR proof

The `Benchmark` label was applied to PR #208 while its exact head SHA was:

```text
f579e7ce3addfabe5b2aec77588c999cd1abdb06
```

GitHub Actions run:

```text
34977990997
```

Hosted preflight job:

```text
104410576214
```

The hosted preflight completed successfully and proved:

- event label: `Benchmark`;
- head repository: `oalangomes/AgentsOrchNext`;
- authorized repository SHA: `f579e7ce3addfabe5b2aec77588c999cd1abdb06`;
- exact detached checkout at that SHA;
- manifest path: `.agentsorch/benchmark.yaml`;
- manifest schema/driver policy validation succeeded.

Resolved execution plan:

```text
benchmark_id: 006-hybrid
driver: 006-native
repository_sha: f579e7ce3addfabe5b2aec77588c999cd1abdb06
manifest_fingerprint: sha256:49b05a02d82b559cbe34c45ede8b641d92c61a53ffa61e0fa99bca38decfaf90
execution_identity: sha256:4b86fcbe5e7fcf75a65b236c6264b3475dbdf6b04e14e23fc0f439edfef1fd4a
corpus.id: 006
corpus.repository: oalangomes/NeuroTrack_MS
corpus.revision: 74ce3244956a65baed61f1dae6f498cb2be4f3b7
retrieval_mode: hybrid
candidate_budget: 80
requires_solr: true
requires_ollama: true
ollama_model: embeddinggemma
```

The hosted job ran with minimal token permissions (`contents: read`, `pull-requests: read`).

## Runner routing status

The next job is:

```text
104410661972 — Route benchmark runner / Route runner
```

At the time of this evidence update it is queued and has not started any step.

The repository's normal CI for the same PR is simultaneously queued at its own `Route runner` job. A successful CI run for PR #195 earlier on 2026-09-15 used the same routing contract on runner `AlanGomes-PC-agentsorchnext-3`. Therefore the current queue is classified as an external self-hosted-runner availability condition, not evidence of a #184 regression.

No benchmark code has executed on self-hosted infrastructure yet in this proof.

## Trust-boundary proof

A live fork execution is intentionally not required for this proof because the workflow/event contract provides a fail-closed boundary without exposing a self-hosted machine to untrusted code:

1. PR authorization runs on `ubuntu-latest`.
2. The preflight requires the event label to be exactly `Benchmark`.
3. It compares `github.event.pull_request.head.repo.full_name` with `github.repository`.
4. A mismatch exits before runner routing.
5. `route-runner` has `needs: preflight`.
6. `execute` has `needs: [preflight, route-runner]`.
7. Therefore a fork/untrusted origin cannot reach either self-hosted routing or benchmark-code execution after a failed preflight.
8. The workflow does not use `secrets: inherit`.

This proof will be finalized after the governed self-hosted run completes.

## Pending operational checks

- self-hosted runner routing completes;
- self-hosted manifest/SHA revalidation succeeds;
- `006-native` hybrid driver completes;
- `GovernedBenchmarkEvidence` is valid and successful;
- `failure_category` is absent/null on success;
- evidence artifact exists;
- Job Summary matches the evidence envelope;
- exact-SHA `workflow_dispatch` rerun targets the historical SHA above after this branch has moved;
- rerun preserves the same semantic manifest fingerprint and execution identity;
- final classification is recorded.

## Interim classification

- **BLOCKER:** none demonstrated in #184 implementation.
- **CONCERN:** current self-hosted runner availability prevents completion of the live end-to-end proof.
- **NON-BLOCKING:** the operational-proof branch will move as evidence is committed; the authorized benchmark SHA above remains the experiment code identity.
- **READY:** not yet; operational closure requires self-hosted execution, artifact/evidence validation, and exact-SHA manual replay.
