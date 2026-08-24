# Repository Knowledge Part 10 — full corpus artifacts

This directory contains bounded validation evidence for the complete Part 10
GitHub repository corpus catalog.

The catalog is versioned at `scripts/part10_local_validation/repository-corpus.json`.
Each run resolves every configured default branch to an exact remote SHA and stores
that run-level lock in `repository-corpus-lock.json`. Clean local clones are reused
only when they exactly match the resolved SHA. Missing, dirty, or divergent clones
are replaced by isolated temporary checkouts under `/tmp` and removed after the run.
AgentsOrchNext itself intentionally uses the current worktree revision under test.

Remote repositories with no commit are classified `EMPTY_NO_CORPUS`; they are part
of the 35-repository matrix but do not execute a rebuild. Materialization failures
remain explicit and blocking rather than disappearing from the report.

Only repositories whose forced rebuild succeeded and produced a matching `ready`
snapshot count as `CURRENT_RUN_VALIDATED`. Typed `unsafe_snapshot` failures with
incomplete removal detection are finalized as `EXPECTED_SAFETY_REJECTION`; stale
snapshots are never counted as current-run evidence.

`source-scan-coverage.json` records source-kind visibility using the same resolved
repository policy as the canonical indexer. Final coverage observations distinguish
not-included sources, read sources that produced no persisted path, and unvisited or
unsafe sources. Excluded sources remain visible in the scan evidence but are not
misreported as capability gaps.

All intermediate clones live outside the published artifact tree, so validation
workspaces cannot become input to the AgentsOrchNext repository corpus.

## Current checkpoint

The latest full-corpus run closed with:

- 35 repositories in the catalog;
- 34 materialized repositories;
- 33 `CURRENT_RUN_VALIDATED` repositories;
- one expected Sheffield safety rejection;
- one empty repository;
- 45,558 current validated documents;
- zero stale documents counted as current evidence;
- zero objective violations;
- `final_gate_ready=true`.

Deeper local gates subsequently passed for live Solr integration, same-revision
rebuild→sync determinism across five representative repositories, XLSX ingestion
and safe removal, corrupt-XLSX fail-closed preservation, and two-page textual PDF
ingestion.

`foundation-checkpoint.md` records those results and the intentionally retained
Benchmark 006 Projection v2 baseline. The benchmark remains red for retrieval and
false coverage and is explicitly deferred for comparison after Part 10.3 / Evidence
Projection v3; it is not represented as a retrieval-readiness PASS.
