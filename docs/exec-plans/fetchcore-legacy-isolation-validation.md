# Exec plan — FetchCore legacy isolation and CI recovery

- status: active
- issue: #329
- PR: #335

## Goal and boundary

Finish validating the compatibility isolation in PR #335 before certification
of OpenCode (#33, #302), the remainder of the Context Resolution review (#315),
the Product Gate protocol (#12), and the unmeasured smoke. The published
starting point was `d1145fad19737e6c6ab32055e2c4f0a14a2d05a8` on
`main@3eee822bbc9c10da3089f6e779af88fef01286e6`.

Authority comes from [ADR 0008](../adr/0008-governed-state-and-context.md),
[ADR 0009](../adr/0009-governed-engineering-lifecycle-product-thesis.md), the
[extraction boundary](../architecture/standalone-retrieval-extraction-boundary.md)
and the [consumer adapter contract](../architecture/fetchcore-consumer-adapter.md).
This slice preserves retrieval selection, evidence normalization, Resolver and
RequirementSatisfaction semantics, historical selectors and compatibility APIs.
Physical retirement follows the separate
[inventory](../architecture/fetchcore-internal-retirement-inventory.md).

## CI incident

| Job | Result | Observed cause | Correction or evidence needed |
| --- | --- | --- | --- |
| Route runner, [attempt 1](https://github.com/oalangomes/AgentsOrchNext/actions/runs/38997464553/attempts/1) | Cancelled | GitHub reported the 24-hour queue limit. The job had no assigned runner. | Target the existing self-hosted labels directly. |
| Fast feedback, [attempt 2](https://github.com/oalangomes/AgentsOrchNext/actions/runs/38997464553/job/121871587326) | Failed | Ruff C408 in the OpenCode test fixture, reproduced on `main`. | Keep the equivalent dictionary literal. |
| Classify, Full tests and package, PR validation, [hosted run](https://github.com/oalangomes/AgentsOrchNext/actions/runs/40409024708) | Failed to start | GitHub reported failed payments or a spending limit. The annotation does not distinguish which. | Use the local pool for the full workflow. |
| Classify, Route runner, Fast feedback, lifecycle-golden-qa-core, Solr, OpenSearch, [local run](https://github.com/oalangomes/AgentsOrchNext/actions/runs/40409909815) | Passed | Three runner identities completed assigned jobs. | Repeat against the new PR head. |
| lifecycle-core, lifecycle-recovery, lifecycle-golden-implementation, local run | Failed | GitHub reported lost runner communication. No test step was marked failed, per-job log downloads returned HTTP 404, and the local runner journals had no retained entries. | Qualify a stable runner. Host shutdown, CPU/memory starvation and network loss are unconfirmed as underlying causes. |
| lifecycle-golden-qa-routing, lifecycle-golden-qa-upstream, lifecycle-golden-qa-recovery, lifecycle-golden-scoped-mutable, context-retrieval, repository, knowledge-backends, core-runtime and Qdrant, local run | Cancelled | No runner assigned. The jobs timed out in the queue after 24 hours. | Restore matching capacity. |
| Aggregate coverage and Build package, local run | Skipped | Their shard dependency did not succeed. | Run both on the new head. |
| Full tests and package, PR validation, local run | Cancelled | Neither was assigned a runner. Both timed out in the queue. | Run the gates on the new head. |
| Documentation / dev-tooling lint, local run | Skipped by design | Runtime/CI changes selected the full path. | Keep impact-based gate selection. |

GitHub listed zero repository runners on 2026-12-15. RunnerOps 0.7.0 found
nine local on-demand entries with `registration_not_found`. Each saved
registration ID returned HTTP 404 in GitHub. The autoscale timer was enabled
and active, with no queued work at inspection. Its effective policy has local
provisioning and ephemeral runners disabled. Local idle status does not
establish that any of these registrations can accept a job.

The reusable route job always returned `[self-hosted, linux, local-runner]` for
this workflow, even for `self-skip` or unavailable capacity. It also needed
one of those runners before it could execute. Direct job labels remove the
bootstrap dependency and the unused manual runner-mode input for core CI.
The other workflows using the reusable router keep their existing contract.
The remedy for zero eligible runners remains a valid online runner with all
three labels. The workflow retains its shard partition, coverage and
integration gates and adds no hosted capacity or parallelism.

## Review of the original 14 files

| File | Finding and verification |
| --- | --- |
| `.github/workflows/agentsorch-ci-python.yml` | Every validation job is local. Docker projects include run, attempt and backend. Failed port lookup now stops the start step. Package defaults are checked from the built wheel. |
| `docs/architecture/fetchcore-consumer-adapter.md` | Describes the late-bound consumer and the experimental scorer gate. |
| `docs/architecture/fetchcore-internal-retirement-inventory.md` | Records the legacy dependencies, ownership and removal gates. |
| `docs/current-status.md` | Describes the isolated slice and makes CI qualification explicit. |
| `src/agentsorch/context/resolution.py` | The two added local annotations reproduce and resolve Mypy errors on the base. Evaluation expressions and serialization are identical. |
| `src/agentsorch/knowledge/__init__.py` | Keeps the ordered `__all__`, explicit/star imports, class identity and name discovery via `dir()`. |
| `src/agentsorch/knowledge/search.py` | Resolves the scorer only for explicit reranking. Rejects unpromoted scorers before acquisition and keeps candidate evidence normalization and reranking error translation. |
| `tests/test_benchmark_006_fetchcore_equivalence.py` | All three cases failed on the base because the dynamic module was missing from `sys.modules` during dataclass decoration. The fixture registers it temporarily. Tests preserve both historical selections and prove invalid selection leaves the file intact. |
| `tests/test_configuration_registry.py` | Base test expected an older executor catalog. The expectation now matches the shipped OpenCode definition and still checks the default executor. |
| `tests/test_executors.py` | The base had the same stale expectation. The test also pins the shipped OpenCode adapter name. |
| `tests/test_fetchcore_consumer_import_boundary.py` | Uses Python isolated mode, the checkout source path and a clean temporary repository configuration. It verifies the configured `fetchcore-solr` selection, public facade and forbidden imports. |
| `tests/test_issue03_p1_contracts.py` | Base regression expected the older diagnostic. The v2 lossless round-trip and v3 rejection assertions remain. |
| `tests/test_opencode_lifecycle_adapter.py` | Equivalent fixture literal repairs the reproduced Ruff violation. Governed OpenCode runtime code is outside the diff. |
| `tests/test_reranking_integration.py` | Test-only scorer binding exercises deferred application. Tests check fail-closed acquisition and preservation of evidence after reordering. |

The baseline check reproduced one Ruff error, two Mypy assignments and six
pytest failures. These compatibility and validation corrections are retained
because removing them makes the required full validation fail against the
current base. They are covered by the existing validation commit.

## Guardian and acceptance evidence

PRECHECK focused on AG-02, AG-04, AG-08, AG-09, AG-13, AG-16, AG-17,
AG-19 and AG-20. Failure modes include accidental engine imports, altered
export identity, acquiring evidence before an experimental scorer is rejected,
and rewriting a historical selector or a governed proof contract.

| AC | Evidence | Result |
| --- | --- | --- |
| Builtin FetchCore selection leaves legacy engines and external FetchCore unloaded | `test_fetchcore_consumer_import_boundary.py` and `test_fetchcore_adapter.py` | 26 focused tests passed across the requested four modules |
| Legacy public exports remain discoverable and retain identity | Isolated child checks `dir()`, `__all__`, star import and actual class objects | Passed |
| Experimental reranking fails before acquisition | `test_reranking_integration.py` verifies zero backend/scorer calls and unchanged evidence on the positive test binding | Passed in the focused run |
| Preserve historical selectors and governed proof semantics | Selector tests, Resolver AST comparison after removing the two annotations, RequirementSatisfaction tests | Passed |
| Local pre-push harness | Ruff, Mypy, exact partition check and 1,103 passing tests, five skips and one expected failure | Passed |
| Build and installed defaults | Build creates sdist and wheel. The seven defaults are present when imported from the installed wheel. | Passed |
| Real backend integrations | Solr 9.10.1 (3 passed), OpenSearch 3.8.0 (1 passed), Qdrant 1.19.0 (1 passed). Separate Compose projects, volumes and dynamic loopback ports. | Passed |
| Full suite and aggregate coverage | Local reproduction of all 12 workflow shards using branch coverage | Result recorded against the candidate commit in [PR #335](https://github.com/oalangomes/AgentsOrchNext/pull/335) |
| Required remote checks | GitHub Actions on the updated PR head | Requires matching runner capacity. See [PR checks](https://github.com/oalangomes/AgentsOrchNext/pull/335/checks). |

Guardian REVIEW/AUDIT verdict for the code boundary: **PASS**. There are no
open architecture findings within this slice. Both isolated import checks
detect the old behavior on the base. The Resolver AST differs solely in two
type annotations, and Benchmark 006 source and fixtures have no diff.
The gate script was also checked to reject a skipped result for every required
job. Live CI and runner attestation remain operational acceptance evidence.

## Completion gate

P3 starts after the PR's required checks complete successfully on its head and
the architecture review is recorded. Keep the PR available for human review
and merge. Product Gate certification, protocol and smoke have their own
evidence gates and receive no readiness credit from this slice.
