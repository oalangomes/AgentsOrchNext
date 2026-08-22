# Architecture Guardian — Repository Knowledge Part 10.1/10.2

- mode: `AUDIT`
- status: `NEEDS_REVALIDATION`
- reviewed at: `2026-08-21`
- rules to recheck: `AG-03`, `AG-04`, `AG-09`, `AG-12`, `AG-16`, `AG-19`, `AG-20`

## Why the previous PASS is superseded

The first local multi-repository corpus run exposed two source-invalid failures
that were initially documented as external observations:

- `oalangomes/NeuroTrack_Web` failed on a partially overlapping `NeuroButton`
  span. The root cause was an incorrect multiline TypeScript `interface` span
  that consumed a following exported `const` declaration.
- `oalangomes/open-notebook` failed on a partially overlapping
  `convertReferencesToMarkdownLinks` span. Inspection of the real source showed
  a preceding multiline TypeScript function whose callback-typed parameter
  contains a nested `)`. The lightweight function matcher stopped at that inner
  parenthesis and its statement-boundary helper then consumed source from the
  following declaration.

Those are branch-level structural extraction defects revealed by external
corpora, not defects in the external repositories.

The same run also counted persisted documents from stale snapshots after those
rebuilds failed. The former `32,088 documents / zero findings` aggregate therefore
mixed current-v9 rebuilds with historical projections and cannot authorize merge.

## Remediation now present in the branch

- TypeScript class/interface/enum spans use a bounded, fail-closed multiline
  declaration terminator and stop rather than consuming a later top-level
  declaration.
- JS/TS callable statement discovery is bounded across multiline signatures so a
  nested callback parameter does not cause a function to consume the next
  declaration.
- Real-world regressions reproduce both the NeuroTrack Web interface/React case
  and the open-notebook callback-typed multiline function case without relaxing
  the chunker's partial-overlap invariant.
- `.agentsorch/indexing.yaml` excludes `docs/validation/**` for AgentsOrchNext;
  Markdown is not globally excluded.
- the validation harness stages artifacts under `/tmp`, labels
  `docsNeurotrackAPP` as `documentation-corpus`, and publishes only after corpus
  capture;
- stale snapshots from failed rebuilds are explicitly excluded from current-run
  document totals and representative samples;
- documents-per-source-path metrics are emitted overall and by knowledge type.

## Invariants that remain intentional

1. `KnowledgeDocument.metadata` remains operational only.
2. `KnowledgeEvidence` remains first-class canonical evidence.
3. Solr remains a rebuildable projection; projection version stays `2`.
4. `RepositoryIndexer` remains backend-neutral.
5. the chunker still rejects partially overlapping structural spans; production
   extractors must prove safe spans rather than weakening that guard.
6. Part 10.3 fields/ranking/schema changes remain out of scope.
7. Dart, MJS/CJS/MTS and other coverage observations are not implemented here.
8. documentation cardinality is measured separately from code structural quality;
   `.md` remains eligible repository knowledge unless repository policy excludes
   a specific generated path.

## Required next action

Run the corrected local corpus harness from the updated worktree, inspect the new
`CURRENT_RUN_VALIDATED`/stale classifications, confirm the two TypeScript/TSX
repositories rebuild successfully, and then repeat the Architecture Guardian
AUDIT. Only that new audit may restore `PASS` for this delivery.
