# Governed benchmark executor

This directory owns the repository-level execution contract for controlled benchmarks on self-hosted GitHub Actions. It is development tooling, not AgentsOrch runtime behavior.

## Contract

Dispatch the workflow manually from the repository's default branch. Supply
the full 40-character `repository_sha` and optionally a repository-relative
`manifest_path` (defaults to `.agentsorch/benchmark.yaml`). The hosted
preflight verifies that the requested SHA is reachable from the dispatched
default-branch revision before it checks out that exact SHA and validates the
manifest. The self-hosted job starts only after the preflight succeeds and
validates the same manifest again. This preserves exact-SHA reruns after the
default branch advances. To qualify unmerged benchmark code, use the local
executor CLI with the intended corpus and manifest.

The self-hosted job requires the frozen local corpus. Dense and hybrid modes
may additionally require a model served by local Ollama. PR events do not
trigger the benchmark workflow.

## Branch convention

Use branch names such as:

```text
benchmark/006-lexical
benchmark/006-dense
benchmark/006-hybrid
benchmark/006-opensearch-lexical
benchmark/006-opensearch-dense
benchmark/006-opensearch-hybrid
benchmark/006-qdrant-dense
benchmark/006-qdrant-hybrid
benchmark/graph-expansion-1hop
```

The convention is navigation only. Branch names never define benchmark semantics, comparability, budgets, corpus identity, retrieval mode, backend, or promotion state. Those remain manifest-owned through the selected allowlisted driver and parameters.

## No arbitrary command surface

The manifest cannot contain `command`, shell fragments, executable paths, environment injection, or arbitrary arguments. It selects an allowlisted driver registered in `core.py`.

Adding a new benchmark family therefore requires a reviewed driver registration rather than granting manifests general code-execution semantics.

## v1 manifest

Solr-backed Benchmark 006 example:

```yaml
schema_version: 1
benchmark_id: 006-hybrid
driver: 006-native
corpus:
  id: "006"
  repository: oalangomes/NeuroTrack_MS
  revision: "74ce3244956a65baed61f1dae6f498cb2be4f3b7"
parameters:
  retrieval_mode: hybrid
  candidate_budget: 80
```

OpenSearch-backed Benchmark 006 example:

```yaml
schema_version: 1
benchmark_id: 006-opensearch-dense
driver: 006-opensearch
corpus:
  id: "006"
  repository: oalangomes/NeuroTrack_MS
  revision: "74ce3244956a65baed61f1dae6f498cb2be4f3b7"
parameters:
  retrieval_mode: dense
  candidate_budget: 80
```

Qdrant-backed Benchmark 006 example:

```yaml
schema_version: 1
benchmark_id: 006-qdrant-dense
driver: 006-qdrant
corpus:
  id: "006"
  repository: oalangomes/NeuroTrack_MS
  revision: "74ce3244956a65baed61f1dae6f498cb2be4f3b7"
parameters:
  retrieval_mode: dense
  candidate_budget: 80
```

`006-native`, `006-opensearch`, and `006-qdrant` intentionally preserve the frozen Benchmark 006 constraints. Their candidate budget is fixed at 80 by the existing benchmark protocol. The OpenSearch driver supports lexical, dense, and hybrid; the Qdrant driver supports only dense and hybrid. The workflow provisions only the isolated pinned backend required by the selected driver. These driver-local restrictions are not global benchmark defaults.

## Execution identity

The executor canonicalizes the manifest and records:

```text
manifest_fingerprint = sha256(canonical manifest)
execution_identity   = sha256(repository SHA + manifest fingerprint)
```

Changing either the manifest semantics or the repository SHA creates a different execution identity.

## Runtime isolation

Runtime requirements are declared by the allowlisted driver rather than inferred from branch names. The generic executor may provision Solr, OpenSearch, or Qdrant and resolve the approved Ollama model depending on the selected driver/mode.

OpenSearch runs use the repository-pinned Compose image and an isolated Compose project, host port, index identity, and project-scoped volume for the GitHub run. Startup and teardown do not reuse developer OpenSearch state.

Qdrant runs use the repository-pinned Compose image and an isolated Compose project, host port, collection prefix and project-scoped volume for the GitHub run. Startup and teardown do not reuse or clean unrelated developer Qdrant state.

## Evidence

Every execution writes a `GovernedBenchmarkEvidence` envelope containing:

- benchmark and driver identities;
- exact repository SHA;
- manifest fingerprint;
- execution identity;
- frozen corpus identity;
- selected parameters and runtime requirements;
- start/end timestamps;
- driver return code;
- emitted result path, when valid;
- validation status when exposed by the driver;
- failure category;
- safe runner OS/architecture metadata;
- expected GitHub Actions artifact name.

The runner keeps raw stdout, stderr, driver output and `evidence.json` under
`${XDG_STATE_HOME:-$HOME/.local/state}/agentsorch/benchmark-executor/<run-id>/<attempt>`.
The public workflow publishes the status summary. Raw evidence is uploaded
as a workflow artifact only for private repositories. Persist scientific
promotion decisions in repository-controlled evidence.

## Current driver registry

| Driver | Corpus | Modes | Runtime |
|---|---|---|---|
| `006-native` | frozen NeuroTrack_MS revision | lexical, dense, hybrid | Solr; Ollama for dense/hybrid |
| `006-opensearch` | frozen NeuroTrack_MS revision | lexical, dense, hybrid | pinned isolated OpenSearch; Ollama for dense/hybrid |
| `006-qdrant` | frozen NeuroTrack_MS revision | dense, hybrid | pinned isolated Qdrant; Ollama |

Future studies such as typed graph expansion should add a new allowlisted driver while keeping `.github/workflows/benchmark.yml` generic.
