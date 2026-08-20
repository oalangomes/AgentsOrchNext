# Exec plan — Package boundaries pre-Slice 03

status: completed
issue: user-requested structural refactor
pr: pending
owner: Codex

## Goal

Make the existing Lifecycle, Context, Knowledge and Execution ownership boundaries
physical without changing runtime behavior, canonical contracts, persistence,
checksums, retrieval, executor behavior or CLI behavior.

## Authority and required reading

- `docs/document-authority.md`
- `docs/architecture.md`
- `docs/current-status.md`
- `docs/adr/0008-governed-state-and-context.md`
- `docs/context-resolution.md`
- `docs/context-packs.md`
- `docs/runtime-and-coder-adapters.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`

## Boundary

### Starts with

`origin/main` at `6279fb9`, including PR #66 and its StageDefinition v1
`fan_out_by`/`join` round-trip correction. Baseline: `677 passed, 1 skipped`.

### Ends with

The same runtime and public API arranged under explicit Lifecycle, Context,
Knowledge and Execution packages, with benchmark tooling and generated audit logs
outside versioned product source.

## Non-goals / forbidden expansion

- No Slice 03 implementation.
- No schema, schema version, canonical mapping or checksum change.
- No lifecycle, context, retrieval, indexing, Solr, adapter, executor or persistence change.
- No decomposition of the configured lifecycle runtime or vendor adapters.
- No movement of transitional bootstrap surfaces without explicit ownership.

## Frozen decisions

- `agentsorch.lifecycle` and `agentsorch.context` remain importable facades.
- The root `agentsorch.__all__` set remains exactly the captured 145-symbol set.
- `solr_cli.py` and both console script names remain unchanged.
- The offline LocalSemantic evaluator is shared benchmark tooling and moves to
  `benchmarks/tools/`, because repository evidence shows Benchmark 004 and tests
  consume it; it is not exclusive to Benchmark 006.
- `.agentsorch/audit/*.jsonl` are generated execution logs, not fixtures.

## Migration map

| Current path | Target path | Ownership / status |
|---|---|---|
| `lifecycle.py` | `lifecycle/definitions.py` | Lifecycle public facade |
| `lifecycle_canonical.py` | `lifecycle/canonical.py` | Lifecycle internal/canonical |
| `lifecycle_state.py` | `lifecycle/state.py` | Lifecycle persistence |
| `lifecycle_runtime.py` | `lifecycle/runtime.py` | Lifecycle runtime |
| `lifecycle_slice01.py` | `lifecycle/configured.py` | Configured lifecycle runtime |
| `context.py` | `context/models.py` | Context public facade |
| `context_ranking.py` | `context/ranking.py` | Context governance |
| `context_resolution.py` | `context/resolution.py` | Provider-independent resolver |
| `query_planning.py` | `context/query/planning.py` | Context query planning |
| `query_translation.py` | `context/query/translation.py` | Context query translation |
| `retrieval.py` | `context/retrieval.py` | Context retrieval contracts |
| `github_issues.py` | `context/providers/github_issues.py` | Context provider |
| `adapters.py` | `execution/adapters.py` | Execution adapter |
| `executors.py` | `execution/executors.py` | Execution implementation |
| `knowledge.py` | `knowledge/ingestion.py` | Knowledge ingestion |
| `knowledge_search.py` | `knowledge/search.py` | Knowledge search contract |
| `local_semantic.py` | `knowledge/backends/local_semantic.py` | Knowledge backend |
| `solr.py` | `knowledge/backends/solr.py` | Knowledge backend |
| `repository_calls.py` | `knowledge/repository/calls.py` | Repository knowledge |
| `repository_evidence.py` | `knowledge/repository/evidence.py` | Repository knowledge |
| `repository_framework.py` | `knowledge/repository/framework.py` | Repository knowledge |
| `repository_git_source.py` | `knowledge/repository/git_source.py` | Repository knowledge |
| `repository_imports.py` | `knowledge/repository/imports.py` | Repository knowledge |
| `repository_incremental.py` | `knowledge/repository/incremental.py` | Repository knowledge |
| `repository_incremental_persistence.py` | `knowledge/repository/incremental_persistence.py` | Repository knowledge |
| `repository_index_contract.py` | `knowledge/repository/index_contract.py` | Repository knowledge |
| `repository_index_operations.py` | `knowledge/repository/index_operations.py` | Repository knowledge |
| `repository_index_policy.py` | `knowledge/repository/index_policy.py` | Repository knowledge |
| `repository_indexing.py` | `knowledge/repository/indexing.py` | Repository knowledge |
| `repository_knowledge.py` | `knowledge/repository/knowledge.py` | Repository knowledge |
| `repository_knowledge_chunking.py` | `knowledge/repository/knowledge_chunking.py` | Repository knowledge |
| `repository_knowledge_provider.py` | `knowledge/repository/knowledge_provider.py` | Repository knowledge |
| `repository_orchestration.py` | `knowledge/repository/orchestration.py` | Repository knowledge |
| `repository_orchestration_manifest.py` | `knowledge/repository/orchestration_manifest.py` | Repository knowledge |
| `repository_references.py` | `knowledge/repository/references.py` | Repository knowledge |
| `repository_sources.py` | `knowledge/repository/sources.py` | Repository knowledge |
| `repository_structure.py` | `knowledge/repository/structure.py` | Repository knowledge |
| `safe_repository_scan.py` | `knowledge/repository/safe_scan.py` | Repository knowledge |
| `local_semantic_benchmark.py` | `benchmarks/tools/local_semantic_benchmark.py` | Development benchmark tooling |

All static imports, delayed local imports, tests, active tooling paths and the
offline benchmark module command are affected. No target module is loaded through
dynamic `importlib`; the only inventoried dynamic import is the optional external
`argostranslate.translate` dependency.

## Risks and failure modes

- Import cycles or changed symbol identity caused by package facades.
- Old module paths surviving in delayed imports or source-reading tests.
- Mypy/coverage exclusions no longer following moved source.
- Recursive package discovery or package data omitting new packages/defaults.
- Replay/checksum/retrieval behavior changing despite import-only diffs.
- Development benchmark code leaking back into product source.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Public API export set is unchanged. | package-boundary regression | `tests/test_package_boundaries.py` | verified |
| AC-02 | Lifecycle and Context public facades import. | package-boundary regression | `tests/test_package_boundaries.py` | verified |
| AC-03 | Canonical lifecycle mappings/checksums remain stable. | lifecycle canonical suites | existing lifecycle tests | verified |
| AC-04 | Replay remains deterministic and effect-free. | replay suites | existing lifecycle/context tests | verified |
| AC-05 | Context resolution behavior remains stable. | context resolution suites | existing context tests | verified |
| AC-06 | Repository indexing output remains stable. | repository suites | existing repository tests | verified |
| AC-07 | LocalSemantic behavior remains stable. | LocalSemantic suites | existing local semantic tests | verified |
| AC-08 | Solr contracts and projection remain stable. | Solr suites | existing Solr tests | verified |
| AC-09 | Adapters and executors remain stable. | execution suites | existing adapter/executor tests | verified |
| AC-10 | Main and Solr CLIs remain stable. | CLI suites and smoke tests | existing CLI tests | verified |
| AC-11 | Physical boundaries cannot regress to flat modules. | package-boundary regression | `tests/test_package_boundaries.py` | verified |
| AC-12 | Generated audit logs are not tracked. | repository inspection | `.agentsorch/.gitignore` | verified |
| AC-13 | Distribution contains packages and defaults. | build/install inspection | build artifact | verified |

## Negative assertions

- No schema or reference-pack diff.
- No replay executor/provider/network call.
- No Slice 03 module, behavior or vocabulary.
- No benchmark evaluator under `src/agentsorch`.
- No new root `repository_*.py` or `lifecycle_slice*.py` module.

## Open questions

none

## Implementation notes

Update only active path references. Historical plans and benchmark reports remain
historical unless they contain a currently executable command affected by the move.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python3 -m build
python3 scripts/verify_repository_guidance.py
```

## Completion record

- final status: Architecture Guardian REVIEW `PASS`; all local gates passed
- merged PR: pending
- residual risks: CI remains the merge authority; no known local residual risk
