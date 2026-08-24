# Architecture Guardian — Repository Knowledge Part 10.1/10.2

- mode: `AUDIT`
- status: `READY_FOR_FINAL_AUDIT`
- evidence updated at: `2026-08-24`
- rules to recheck before merge: `AG-03`, `AG-04`, `AG-09`, `AG-12`, `AG-16`, `AG-19`, `AG-20`

This file no longer represents the superseded first multi-repository run. The
corrected full-corpus validation has now been executed and the previously exposed
structural and stale-snapshot defects are covered by current evidence. A final
Architecture Guardian rule audit against the final PR head is still required
before this status may become `PASS`.

## Superseded findings and remediation

The first local multi-repository corpus run exposed two source-invalid failures:

- `oalangomes/NeuroTrack_Web` failed on a partially overlapping `NeuroButton`
  span caused by an incorrect multiline TypeScript `interface` span;
- `oalangomes/open-notebook` failed on a partially overlapping
  `convertReferencesToMarkdownLinks` span caused by a preceding multiline
  TypeScript function consuming the following declaration.

That run also mixed stale persisted snapshots into aggregate current-run totals.
Those defects invalidated the former aggregate and required revalidation.

The branch now contains bounded fail-closed declaration/callable span resolution,
real-corpus regressions for both failures, explicit stale-snapshot exclusion, and
runtime validation isolation outside the indexed AgentsOrchNext worktree.

## Current full-corpus evidence

The corrected 35-repository validation completed with:

- catalog repositories: `35`
- materialized: `34`
- `CURRENT_RUN_VALIDATED`: `33`
- `EXPECTED_SAFETY_REJECTION`: `1`
- `EMPTY_NO_CORPUS`: `1`
- current validated documents: `45,558`
- materialization failures: `0`
- unexpected rebuild failures: `0`
- invalid current snapshots: `0`
- stale documents counted as current: `0`
- objective violation occurrences: `0`
- `final_gate_ready=true`

Both repositories that originally exposed overlapping-span defects now rebuild
successfully. Sheffield remains intentionally fail-closed on `max_files`; its
unvisited sources remain explicit and no partial snapshot is accepted.

Coverage diagnostics now use the same source-kind normalization as safe scan.
False dotfile/Dockerfile/Makefile read-without-index observations were removed as a
reporting defect without changing persisted corpus evidence.

`NeuroTrack_Integrations` also proves `.mts` coverage in the real corpus. `.mts`
no longer appears as not included and the repository gained the expected
TypeScript documents. `.cts` follows the same configured TypeScript module path
and is covered by synthetic regression tests.

## Additional persistence and safety evidence

Beyond the full-corpus harness, the branch has current local evidence for:

- live Solr integration tests: PASS;
- same-revision rebuild→sync determinism across AgentsOrchNext, NeuroTrack_MS,
  neurotrack-app, Scripts-Sinistros, and open-notebook: PASS with zero document
  mutations on the immediate sync;
- opt-in XLSX ingestion: PASS;
- legitimate XLSX removal after complete observation: PASS;
- invalid XLSX extraction: fail-closed with `document:invalid_document`, preserving
  the previous valid Solr snapshot and persisted evidence;
- textual PDF ingestion: PASS, producing one canonical document per textual page.

These results are summarized in `foundation-checkpoint.md`.

## Projection v2 benchmark boundary

Benchmark 006 was executed with the Solr backend as a pre-Projection-v3 baseline.
It remains red and must not be represented as retrieval/governance PASS:

- recall at candidate budget 80: `0.3333333333333333`;
- implementation retrieval: FAIL;
- tests retrieval: PASS;
- false coverage: `1`;
- executor called: `false`.

The false implementation satisfaction is intentionally retained as a known
Projection v2 / retrieval-coverage baseline for comparison after Part 10.3.
This PR does not tune ranking or weaken the benchmark to manufacture a PASS.

## Invariants that remain intentional

1. `KnowledgeDocument.metadata` remains operational only.
2. `KnowledgeEvidence` remains first-class canonical evidence.
3. Solr remains a rebuildable projection; projection version stays `2` in this PR.
4. `RepositoryIndexer` remains backend-neutral.
5. the chunker still rejects partially overlapping structural spans; producers
   must prove safe spans rather than weakening that guard.
6. Part 10.3 evidence projection/ranking/schema changes remain out of scope.
7. `.mts`/`.cts`, Dart and Groovy baseline coverage do not imply Flutter- or
   SAP-Commerce-specific semantics.
8. CommonJS semantic export promotion remains deferred.
9. documentation cardinality is measured separately from code structural quality;
   `.md` remains eligible repository knowledge unless repository policy excludes a
   specific generated path.
10. PDF/XLSX ingestion remains opt-in and separate from default text-source policy.

## Required next action

Perform the final Architecture Guardian rule audit against the final PR head and
confirm repository CI. If those checks pass, this delivery may move from
`READY_FOR_FINAL_AUDIT` to `PASS` and merge as the Part 10.1/10.2 foundation.

Part 10.3 / Evidence Projection v3 and SAP Commerce specialization should then
branch from that frozen foundation rather than extend this PR.
