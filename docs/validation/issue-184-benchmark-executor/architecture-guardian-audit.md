# Architecture Guardian — Issue #184 REVIEW

Date: 2026-09-14  
Reviewed base: `29df60a0f1ee57145b4ce8c47e7f8f235be32c66`  
Reviewed branch: `feat/issue-184-governed-benchmark-executor`  
Mode: `REVIEW`

## Verdict

**PASS**

## Scope reviewed

Issue #184 introduces development-only governed benchmark execution on GitHub Actions:

- one reusable `.github/workflows/benchmark.yml` entry point;
- GitHub-hosted authorization/manifest preflight before self-hosted execution;
- exact repository-SHA binding for both PR-triggered and deliberate manual reruns;
- versioned YAML manifest schema;
- allowlisted benchmark driver registry;
- deterministic manifest and execution fingerprints;
- machine-readable evidence envelopes and workflow artifacts;
- first registered driver for the existing frozen Benchmark 006 native lexical/dense/hybrid harness;
- documented `benchmark/<study>-<mode>` branch convention as navigation only.

No product runtime code under `src/agentsorch/**` is changed.

## Invariants checked

- **AG-04 — Provenance is first-class**
- **AG-09 — Retrieval is bounded, deterministic where promised, and diagnosable**
- **AG-14 — Network and cross-repository access are governed**
- **AG-15 — Runtime does not pretend to know benchmark ground truth**
- **AG-16 — Benchmarks become general regressions, not product hints**
- **AG-19 — Development tooling stays outside product semantics**
- **AG-20 — Prefer explicit contract evolution over silent semantic drift**

## Findings

No BLOCKER, MAJOR or MINOR findings remain.

### Self-hosted trust boundary

The PR-triggered workflow performs authorization on `ubuntu-latest` before calling the repository's self-hosted runner router.

The preflight requires:

- event label exactly `Benchmark`;
- PR head repository exactly equal to `github.repository`;
- a full 40-character head SHA;
- a repository-relative YAML manifest path;
- schema-valid and allowlisted manifest semantics.

Fork PRs therefore fail before repository code is permitted to execute on the self-hosted runner. The self-hosted stage checks out the exact authorized SHA and validates the same manifest again.

The workflow does not inherit repository secrets into the benchmark router/execution path.

This preserves AG-14 and avoids treating branch names or manifest text as implicit execution authority.

### Deliberate rerun identity

The original PR implementation used `github.sha` for `workflow_dispatch`, which bound a manual run to the selected workflow ref but did not provide an explicit durable way to request an older exact benchmark commit after a branch moved.

The reviewed implementation now requires:

```text
workflow_dispatch.repository_sha = exact 40-character commit SHA
```

and validates the same SHA contract used by PR-triggered execution before checkout. The selected workflow ref determines the trusted workflow definition; benchmark code and the versioned manifest are loaded from the explicit benchmark SHA.

This closes the #184 exact-rerun acceptance gap and preserves AG-04/AG-09.

### Branch naming remains non-semantic

The executor README now documents the suggested convention:

```text
benchmark/<study>-<mode>
```

with concrete examples, while explicitly stating that branch names do not define corpus identity, budgets, retrieval mode, comparability, or promotion state. Those remain manifest-owned.

This prevents navigation conventions from silently becoming scientific configuration.

### No arbitrary manifest execution surface

`benchmarks/executor/manifest.schema.json` rejects undeclared properties, including `command`, executable path, environment injection, and arbitrary arguments.

`benchmarks/executor/core.py` maps a declared `driver` to a repository-owned `DriverSpec`; the driver chooses only reviewed script paths and runtime requirements. Unknown drivers fail closed.

The initial `006-native` constraints are driver-local frozen benchmark constraints, not global retrieval defaults.

This preserves AG-09, AG-16, AG-19, and AG-20.

### Reproducible execution identity

The executor records:

```text
manifest_fingerprint = sha256(canonical manifest)
execution_identity   = sha256(repository SHA + manifest fingerprint)
```

Changing code or manifest semantics necessarily creates a new execution identity. The evidence envelope preserves corpus identity, parameters, requirements, timestamps, validation status, failure category, and safe runner metadata.

This preserves AG-04 and AG-09.

### Benchmark/runtime isolation

The change adds repository benchmark tooling and CI only. It does not alter Resolver, QueryPlan, Projection, ContextView, retrieval defaults, Ground Truth semantics, or product configuration.

Ground Truth remains inside the existing Benchmark 006 evaluator path and is not introduced to runtime planning or retrieval.

This preserves AG-15 and AG-19.

## Regression proof

`tests/test_benchmark_executor.py` covers:

- valid frozen hybrid manifest planning;
- semantic manifest fingerprint stability;
- exact repository-SHA binding;
- rejection of arbitrary `command` surface;
- rejection of unregistered drivers;
- frozen corpus revision enforcement;
- frozen driver-local candidate budget enforcement;
- runtime requirement planning;
- machine-readable failed evidence when the required corpus is unavailable;
- workflow static guard for explicit manual SHA and absence of `secrets: inherit`.

The PR now contains 10 focused contract tests. Normal repository CI is the final pre-merge regression gate.

## Missing regression proof

The new GitHub Actions workflow cannot be triggered from the default branch until it is merged. The first post-merge smoke should deliberately apply the `Benchmark` label to a same-repository benchmark PR containing `.agentsorch/benchmark.yaml` and verify:

1. hosted preflight succeeds;
2. exact SHA/fingerprint are preserved into self-hosted execution;
3. the registered 006 driver produces `GovernedBenchmarkEvidence`;
4. the artifact uploads under the expected name;
5. a fork PR cannot reach the self-hosted execution job;
6. a deliberate manual rerun can target the exact prior benchmark SHA without relying on a moving branch ref.

This is operational proof, not an architectural blocker.

## Scope drift

None observed.

The implementation does not generalize benchmark science into a DSL, does not promote historical #120/#123 assumptions into global defaults, and does not implement Graph retrieval. A future Graph benchmark should add another allowlisted driver while reusing the same workflow and evidence contract.

## Minimal next action

With #181 cleanup merged, allow normal repository CI to complete on this current-main-based head. Then merge #184 and perform one governed 006 smoke using the new label/manifest path plus one exact-SHA manual rerun before onboarding the Graph benchmark.
