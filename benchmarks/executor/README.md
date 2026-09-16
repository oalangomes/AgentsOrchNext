# Governed benchmark executor

This directory owns the repository-level execution contract for controlled benchmarks on self-hosted GitHub Actions. It is development tooling, not AgentsOrch runtime behavior.

## Contract

A benchmark execution separates four identities:

```text
branch name        = human navigation only
PR label Benchmark = explicit capacity authorization
manifest           = scientific execution contract
repository SHA     = exact code identity
```

For PR-triggered runs, the manifest path is fixed to:

```text
.agentsorch/benchmark.yaml
```

The manifest is validated on a GitHub-hosted runner before any repository code is allowed to execute on the self-hosted runner. Fork PRs fail closed. The self-hosted stage checks out the exact validated head SHA and validates the manifest again.

A manual `workflow_dispatch` rerun requires an explicit full 40-character `repository_sha` plus a repository-relative manifest path. The workflow ref selects the trusted workflow definition; benchmark code and the manifest are checked out from the explicit benchmark SHA. This keeps deliberate reruns bound to the exact code identity even if a branch has moved since the original run.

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

Raw stdout/stderr and copied driver payload are stored beside `evidence.json` and uploaded as a workflow artifact. Important scientific promotion decisions must still be persisted in repository-controlled evidence; GitHub Actions artifact retention is not the durable source of truth.

## Current driver registry

| Driver | Corpus | Modes | Runtime |
|---|---|---|---|
| `006-native` | frozen NeuroTrack_MS revision | lexical, dense, hybrid | Solr; Ollama for dense/hybrid |
| `006-opensearch` | frozen NeuroTrack_MS revision | lexical, dense, hybrid | pinned isolated OpenSearch; Ollama for dense/hybrid |
| `006-qdrant` | frozen NeuroTrack_MS revision | dense, hybrid | pinned isolated Qdrant; Ollama |

Future studies such as typed graph expansion should add a new allowlisted driver while keeping `.github/workflows/benchmark.yml` generic.
