# Exec plan — Repository indexing evolution 10.1/10.2: JS structure and identifier hygiene

status: revalidation-required
branch: feat/repository-indexing-evolution-10-1-10-2
owner: implementation
date: 2026-08-21

## Goal

Harden canonical repository knowledge in two bounded ways:

1. represent directly observable top-level JavaScript/TypeScript declarations;
2. prevent quoted text and comments from contaminating exact code identifiers.

The existing source → `RepositoryIndexer` → `KnowledgeDocument` → backend
projection path remains the only indexing path. Solr remains a rebuildable
projection rather than canonical truth.

## Authority

This plan does not supersede Parts 1–9.4.1 or their final report. In particular:

- `KnowledgeDocument` and `KnowledgeEvidence` remain backend-neutral contracts;
- semantic evidence remains top-level;
- `metadata` remains operational chunk/extractor metadata only;
- `metadata.evidence` remains removed from newly generated documents;
- Solr projection version remains `2`;
- Part 10.3 remains out of scope.

## Delivered Part 10.1 semantics

The branch represents simple top-level JS/TS bindings:

```text
const        -> constant
let / var    -> variable
direct arrow -> function
```

Supported bounded cases include:

- internal and exported `const`/`let`/`var`;
- multiple simple bindings in one statement;
- `let`/`var` without initializer;
- TypeScript `declare const/let/var` where directly observable;
- `export default identifier` as file-level export evidence;
- multiline scalar initializers such as template literals and escaped strings.

Multiple bindings sharing one statement share one structural chunk. The first
source-order binding is the primary `SymbolEvidence`; all bindings remain in the
document symbol lists.

Explicitly deferred:

- destructuring;
- CommonJS semantic promotion;
- complete JavaScript grammar;
- Dart/Flutter;
- `.mjs`/`.cjs`/`.mts` language expansion;
- Solr evidence fields/ranking from Part 10.3.

## Delivered Part 10.2 semantics

Lexical analysis is full-source and backend-neutral before chunk projection.

For Python, JS/TS and Java:

- quoted text and comments are excluded from exact content identifiers;
- JS template text is masked while `${...}` expressions remain observable code;
- multiline lexical state is preserved across chunk boundaries;
- Python uses `tokenize` and masks an unsafe error frontier through EOF;
- JS regex/division handling remains deliberately bounded rather than claiming a
  complete grammar.

`KnowledgeDocument.content` and `canonical_payload.content` remain lossless.

Lexical identifiers required by Solr projection are transported through a
non-serialized `RepositoryIndexResult` sidecar. They do **not** enter
`KnowledgeDocument.metadata` or canonical payloads.

## Contract version

```text
INDEXING_CONTRACT_VERSION = 9
SOLR_PROJECTION_VERSION   = 2
```

The fingerprint remains a derived SHA-256 value rather than a nominal `v9`
identifier.

## NeuroTrack baseline and earlier validation

The original real baseline used `oalangomes/NeuroTrack_MS` at
`74ce3244956a65baed61f1dae6f498cb2be4f3b7`:

```text
document_count: 7163
corpus_checksum: e0020cd3cce03eaaae87f0ec2e31366786493812e789c51870ac88d14d19d628
indexing_fingerprint: sha256:854c2a88eaa998f88335d428c8e3303bc5691c585c1946714987ae4ac99be7f2
projection_version: 2
```

Before Part 10:

```text
medication.js:          0 structural symbols
medicationMessages.js:  0 structural symbols
prompt.js:              prose contaminated exact identifiers
```

Earlier Part 10 validation established the intended golden behavior:

- `medicationMessages.js` exposes its exported constants structurally;
- `prompt.js` keeps full content while prose-only words are absent from exact
  identifier fields;
- contract v9 invalidates the old fingerprint;
- projection stays v2;
- new documents contain no `metadata.evidence` or
  `metadata.lexical_identifiers`.

Those golden behaviors remain required after every remediation.

## Review remediation already completed

Prior review findings were corrected before the multi-repository run:

- lexical state is derived from the complete source rather than each chunk;
- template/comment/string boundaries crossing chunks are tested;
- postfix division cases remain code;
- CommonJS was removed from this delivery rather than inferred heuristically;
- multiline JS scalar declarations preserve complete source-symbol ownership;
- malformed Python masks its unproven region through EOF;
- lexical projection state is transient rather than serialized into metadata.

The synthetic suite at that point passed with `734 passed, 1 skipped` and branch
coverage `85.09%`. Those results are historical evidence only; they do not replace
the required final run after the latest real-corpus remediation.

## Multi-repository corpus run — evidence that reopened the plan

A local run selected ten canonical repositories spanning Python, JavaScript,
TypeScript/React, documentation and mixed mobile/configuration content.

Seven forced rebuilds succeeded. Three failed:

1. `oalangomes/ea-fc-sheffield-hub`
   - `unsafe_snapshot` due to `max_files` and `unsafe_path_or_symlink`;
   - this is a legitimate safety refusal and must not be relaxed here.

2. `oalangomes/NeuroTrack_Web`
   - failed with a partially overlapping `NeuroButton` span;
   - real source proved a multiline TypeScript `interface` was consuming the
     following exported React `const` declaration.

3. `oalangomes/open-notebook`
   - failed with a partially overlapping `convertReferencesToMarkdownLinks`
     span;
   - real source proved the preceding multiline TypeScript function contained a
     callback-typed parameter with a nested `)`, causing the lightweight matcher
     to stop early and the old statement boundary to consume the next function.

The two TypeScript/TSX failures are branch defects revealed by external corpora,
not defects in those repositories.

## Superseded aggregate

The first corpus report stated `32,088` inspected documents and zero objective
violations. That aggregate is **superseded**.

Reason: after the two TypeScript rebuilds failed, the capture script read their
previously persisted Solr snapshots. Those stale projections contributed 6,045
historical documents to what was presented as current-v9 validation evidence.

No merge decision may use the old `32,088 / zero findings` aggregate.

## Latest structural remediation

The branch now keeps the chunker's partial-overlap rejection intact and fixes the
producers of unsafe spans instead.

### Type declarations

Multiline JS/TS class/interface/enum declarations now require a bounded, proven
terminator. The extractor tracks relevant delimiter depth and either:

- resolves a matching declaration body/semicolon; or
- fails closed when a later top-level declaration appears before the current
  declaration can be proven complete.

A real-world regression models `NeuroButtonProps` followed by the exported
`NeuroButton` React constant and proves non-overlapping source spans plus a
successful `RepositoryIndexer` pass.

### Multiline functions

Callable statement discovery now spans multiline signatures in a bounded manner
instead of treating the first newline after a regex match as the statement end.
A real-world regression models the open-notebook callback-typed parameter and
proves that `convertSourceReferences` ends before
`convertReferencesToMarkdownLinks` begins.

Complete JavaScript/TypeScript grammar remains a non-goal; unsupported ambiguous
forms must fail closed rather than weaken the overlap invariant.

## Documentation corpus policy

The corpus run showed that `docsNeurotrackAPP` is documentation-first. Markdown
therefore must not be interpreted as code structural quality.

The branch does **not** globally exclude `.md`. Engineering documentation such as
ADRs, exec plans, README files and lifecycle/architecture documentation remains
useful repository knowledge.

Instead:

- validation labels `docsNeurotrackAPP` as `documentation-corpus`;
- reports documents per source path overall and by `knowledge_type`;
- generated validation evidence is excluded specifically from AgentsOrchNext via
  `.agentsorch/indexing.yaml`:

```yaml
version: 1
selection:
  exclude:
    - "docs/validation/**"
```

## Corrected local corpus harness

`scripts/part10_local_validation/run.sh` now stages intermediate artifacts under
`/tmp` so the AgentsOrchNext rebuild cannot index the evidence being generated.
Only the final bounded artifact set is copied into
`docs/validation/repository-knowledge-part10-local-corpus/` after capture.

The capture script now classifies every repository as one of:

```text
CURRENT_RUN_VALIDATED
CURRENT_RUN_INVALID_SNAPSHOT
REBUILD_FAILED_STALE_SNAPSHOT
REBUILD_FAILED_NO_SNAPSHOT
```

Only `CURRENT_RUN_VALIDATED` repositories contribute documents, quality totals or
representative samples to the current run. Historical snapshots after a failed
rebuild are reported separately with their document count/fingerprint.

The new report also records:

- `corpus_role`;
- `knowledge_type` distribution;
- unique source paths;
- average/p95/max documents per source path;
- documents per source path by knowledge type;
- unique indexed source paths by extension;
- current-run rebuild failures separately from canonical-payload violations.

## Final acceptance requirements

Before this plan may return to `complete`, execute the updated harness from the
latest branch worktree and prove:

1. mandatory gates are green;
2. `NeuroTrack_Web` rebuilds successfully with no partial span overlap;
3. `open-notebook` rebuilds successfully with no partial span overlap;
4. Sheffield remains either safely refused for its real safety blockers or is
   separately made safe without weakening global policy;
5. stale snapshots contribute zero documents to current-run totals/samples;
6. AgentsOrchNext current corpus contains no `docs/validation/**` paths;
7. `docsNeurotrackAPP` is reported as `documentation-corpus` with explicit
   documentation cardinality metrics;
8. NeuroTrack golden files still satisfy structural and exact-identifier gates;
9. metadata contains only operational keys and no evidence/lexical shadow;
10. projection remains `2` and contract remains `9`;
11. no Part 10.3 field/schema/ranking work appears;
12. Architecture Guardian is rerun after the current corpus evidence exists.

Required commands remain:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
scripts/part10_local_validation/run.sh
```

## Architecture Guardian state

The previous `PASS` is superseded. Current status is `NEEDS_REVALIDATION` until
the corrected corpus harness runs and the resulting artifacts are reviewed.

The next audit must check `AG-03`, `AG-04`, `AG-09`, `AG-12`, `AG-16`, `AG-19`
and `AG-20` and must explicitly verify:

- metadata remains operational;
- evidence remains first-class;
- Solr remains rebuildable;
- the RepositoryIndexer remains backend-neutral;
- there is still only one indexing path;
- structural overlap safety was not weakened;
- generated validation artifacts are excluded without globally removing Markdown;
- stale snapshots are not presented as current validation evidence.

## Completion state

Not complete yet. Code remediation and deterministic validation tooling are in
the branch; the final local multi-repository rebuild/capture and renewed
Architecture Guardian audit are still required before merge readiness can be
claimed.
