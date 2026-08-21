# Exec plan — Repository indexing evolution 10.1/10.2: JS structure and identifier hygiene

status: complete-after-review-findings
branch: feat/repository-indexing-evolution-10-1-10-2
owner: implementation
date: 2026-08-20

## Goal

Harden canonical repository knowledge in two bounded ways: represent directly
observable top-level JavaScript/TypeScript variable declarations, and prevent
quoted text or comments from becoming exact content identifiers. The existing
source → indexer → `KnowledgeDocument` → backend projection path remains the
only indexing path.

## Authority and required reading

- `docs/document-authority.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`
- `docs/exec-plans/repository-indexing-evolution.md`
- `docs/exec-plans/repository-indexing-evolution-final-report.md`
- `docs/exec-plans/repository-indexing-evolution-9.4.1-canonical-evidence-payload.md`

This plan is a development handoff and does not supersede those sources.

## Boundary

### Starts with

- indexing contract v8 and Solr projection v2;
- JS/TS structural extraction for classes, functions and arrows;
- exact content identifiers derived from raw chunk content.

### Ends with

- indexing contract v9 and unchanged Solr projection v2;
- top-level simple `const`/`let`/`var` bindings represented structurally;
- exact content identifiers for Python, JS/TS and Java derived from lexical code
  with comments and quoted literals removed.

## Frozen decisions

- `const` is `constant`; `let` and `var` are `variable`; arrows remain `function`.
  JavaScript `const` requires an initializer. TypeScript `declare const/let/var`
  without an initializer is accepted only as directly observed declaration syntax.
- Multiple simple bindings in one declaration share one chunk; all are document
  symbols and the first source-order binding is the primary `SymbolEvidence`.
- Destructuring remains fail-closed and out of scope.
- `export default identifier` adds a file-level export fact only; expressions do
  not create identities. CommonJS observation is removed from this slice because
  brace depth alone cannot prove a top-level statement.
- Identifier-shaped object property names remain lexical identifiers. Quoted keys
  and all quoted values do not.
- JavaScript template text is masked, but identifiers/calls/references inside
  `${...}` remain observable code.
- Unsupported languages retain the prior raw-content behavior.
- No Solr field, schema, boost, query clause or projection-version change is made.

## Risks and failure modes

- overlapping declaration spans could duplicate content, IDs or logical chunk keys;
- a second variable pass could duplicate an existing arrow symbol or change its ID;
- divergent maskers could make calls/references disagree with exact identifiers;
- multiline declarations or malformed syntax could cause unbounded scanning;
- cleaning only `content_identifiers_exact` could leave the aggregate
  `identifiers_exact` contaminated;
- a semantic change without a fingerprint bump could leave a v8 snapshot reported
  as current.
- resetting lexical state at each chunk can promote prose inside a construct that
  began before the chunk;
- ambiguous `/` syntax can either leak regex text or hide division operands;
- brace-only depth can promote conditional or arrow-contained CommonJS writes.

## Acceptance evidence

| AC | Behavior to prove | Test/evidence | Status |
|---|---|---|---|
| 10.1-01 | exported constants become symbols and exports | structure/evidence golden A | passed |
| 10.1-02 | top-level const/let/var and multiple simple bindings are represented once | structure/indexing regressions | passed |
| 10.1-03 | exported arrow remains a function with stable logical identity | structure/indexing golden D | passed |
| 10.1-04 | default identifier exports do not invent symbols; CommonJS stays unobserved | structure golden E + conditional/arrow negatives | passed |
| 10.1-05 | large objects respect existing max-lines/overlap and uniqueness | indexing regression | passed |
| 10.1-06 | primary constant/variable evidence is coherent | evidence regression | passed |
| 10.2-01 | strings do not enter exact content identifiers | Solr golden A/B | passed |
| 10.2-02 | comments do not enter exact content identifiers | Solr golden C | passed |
| 10.2-03 | identifier property names remain and string keys do not | Solr golden F | passed |
| 10.2-04 | Python/Java masking and unsupported-language fallback remain deterministic | Solr language regressions | passed |
| 10.2-05 | symbols/path signals remain in aggregate identifiers | Solr mapper regression | passed |
| 10.2-06 | canonical payload/content remain lossless, legacy evidence remains readable | evidence/Solr regressions | passed |
| 10-C-01 | indexing contract advances to v9 and forces a rebuild | contract test + NeuroTrack dry-run | passed |
| 10-C-02 | Solr schema/projection remain v2 | Solr tests + real snapshot | passed |
| 10-R-01 | imports/references/calls/routes/events remain unchanged | focused/full suites | passed |
| 10-RF-01 | lexical state is derived from the full source and projected to chunk ranges | boundary regressions for JS/Python/Java + exact/relation/framework negatives | passed |
| 10-RF-02 | postfix division remains code and proven control-statement regex text is masked | regex/division lexical/relation regressions | passed |
| 10-RF-03 | CommonJS writes are not promoted without a deterministic top-level proof | conditional/arrow structure negatives | passed |

## Baseline evidence

Real workspace: `oalangomes/NeuroTrack_MS` at
`74ce3244956a65baed61f1dae6f498cb2be4f3b7`.

Persisted snapshot before implementation:

```text
document_count: 7163
corpus_checksum: e0020cd3cce03eaaae87f0ec2e31366786493812e789c51870ac88d14d19d628
indexing_fingerprint: sha256:854c2a88eaa998f88335d428c8e3303bc5691c585c1946714987ae4ac99be7f2
projection_version: 2
status: ready
```

Observed file baseline:

```text
medication.js:         1 document, 0 symbols, 0 exports
medicationMessages.js: 1 document, 0 symbols, 0 exports
prompt.js:             8 documents, 0 symbols, exports=(prompt,)
prompt.js exact content identifiers: 839
contaminants: adhd, an, are, empathetic, medication, neurocoach, specialized, you
```

Three in-memory full extractions produced 7,163 documents in `2984 ms`, `2948 ms`
and `3099 ms`; baseline median is `2984 ms`.

## Negative assertions

- no duplicate document, chunk ref or logical chunk key;
- no symbol named `default` and no symbol derived from an export expression;
- no destructuring bindings guessed;
- no string/comment-only identifier in supported-language exact fields;
- no `metadata.evidence` in new documents and no loss of legacy hydration;
- no Solr schema/ranking/query change and no Part 10.3 field;
- no dependency from canonical extraction onto Solr or development tooling.

## Validation

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

Real validation additionally requires an in-memory cardinality/performance
comparison, a zero-write dry-run, one canonical rebuild, direct Solr read-back of
the three target files and a subsequent up-to-date/no-op check. A regression above
2× and 1 second triggers investigation and explanation; it is not an automatic
failure when increased canonical corpus work remains bounded and justified.

## Explicit follow-ups

- destructuring bindings;
- CommonJS export observation with deterministic top-level-statement recognition,
  object/alias resolution, unbraced
  control flow and multiline expression bodies;
- all Part 10.3 Solr promotion fields, schema/ranking/query work;
- graph projection and SAP Commerce semantics.

## Implementation and validation results

The shared lexical helper now owns geometry-preserving masking for structure,
references, calls, framework projection and exact identifier extraction. Python
uses `tokenize`; JS/TS/Java use the common C-like scanner. Template text is
masked while nested `${...}` expressions remain code. During the real-corpus
validation, a top-level router regex in `scripts/check-swagger.js` exposed that
regex text also needed conservative masking to prevent a false multiline
declaration span; the bounded scanner now distinguishes the covered regex-literal
contexts from division without introducing a parser dependency.

Focused structure/indexing/evidence/relation/Solr/contract suites passed with
`168 passed`. The mandatory gates completed as follows:

```text
git diff --check                                      PASS
ruff check src tests                                  PASS
mypy src/agentsorch                                   PASS (56 source files)
pytest -q                                             PASS (719 passed, 1 skipped)
pytest --cov=agentsorch --cov-branch ... -q           PASS (84.91%)
python -m build                                       PASS (sdist + wheel)
python scripts/verify_repository_guidance.py          PASS
```

The post-change in-memory runs produced 9,540 documents in `4673 ms`, `4666 ms`
and `4729 ms`; median `4673 ms`. Relative to the 7,163-document, `2984 ms`
baseline this is 2,377 additional canonical documents (`+33.18%`) and a `1.57x`
runtime ratio (`+1689 ms`). The increase is explained by directly observable
source-symbol chunks replacing broader line chunks for the newly represented
JS bindings. It is bounded and does not meet the combined `>2x` and `>1s`
investigation threshold.

The zero-write NeuroTrack dry-run observed the old persisted fingerprint
`sha256:854c2a88eaa998f88335d428c8e3303bc5691c585c1946714987ae4ac99be7f2`
and computed
`sha256:158b170ef09b0ee65a6ba9757eccaba82bba4ef48b8f8d638c1e6f59780d76a2`
under indexing contract v9. It planned a full rebuild with
`reason=indexing_contract_changed`; projection version remained `2`.

The canonical rebuild completed in `191.41 s` wall time (`169555 ms` reported
operation duration), persisted 9,540 documents and checksum
`67197ce18eaab676eaaa80532023b8b2795f74a194e7b74029f7ff85bbacfd1b`,
and published a `ready` snapshot with the computed SHA-256 fingerprint and
projection version `2`. Direct Solr read-back proved:

```text
medicationMessages.js: 2 documents; symbols/exports =
  MEDICATION_MESSAGES_PREFIX, MEDICATION_MESSAGES; 13 exact content identifiers;
  no string-only medication/error contaminants.
prompt.js: 10 documents; 8 deterministic 160-line/20-overlap symbol segments;
  symbol/export = prompt; 120 exact content identifiers; none of
  adhd/an/are/empathetic/medication/neurocoach/specialized/you.
both files: canonical_payload.content == content for every document;
  no legacy metadata.evidence shadow in newly persisted documents.
```

A subsequent status returned `reason=up_to_date`, and the second dry-run was a
no-op with 9,540 unchanged documents and zero planned writes.

## Review-finding remediation

The review reopened this plan for three bounded corrections. The canonical
indexer now performs one backend-neutral lexical analysis from the beginning of
each full source and projects geometry-preserving masked content plus lexical
identifier observations onto every chunk range. `KnowledgeEvidence` consumes the
projected content for references, calls and framework validation; the Solr mapper
consumes projected identifiers from an explicit transient sidecar on
`RepositoryIndexResult` and fails closed for a supported-language document that
lacks this full-source proof. The sidecar is excluded from `to_mapping()` and
never enters `KnowledgeDocument.metadata` or `canonical_payload`.
Neither the backend nor a chunk-local scanner attempts to reconstruct missing
opening state.

General regressions deliberately start chunks inside JS template text, escaped
multiline strings and block comments, Java text blocks, and Python triple
strings. They prove that prose cannot become exact identifiers, imported
references, calls, Express/FastAPI/Spring routes or framework events, while code
inside `${...}` and code following a construct terminator remains observable.

Regex recognition now treats postfix `value++ / importedFn()` and
`value-- / User.findById(id)` as division and preserves the right-hand code. A
tracked control-parenthesis context recognizes a regex literal beginning the
statement after `if/for/while/switch/with/catch`; ambiguous contexts remain
unpromoted without adding a parser or dependency. CommonJS exports were removed
from this slice: tests prove that unbraced conditional assignments and multiline
arrow-expression assignments do not become file exports.

Renewed validation completed as follows:

```text
focused repository/Solr/CLI suites                   PASS (219 passed)
git diff --check                                      PASS
ruff check src tests                                  PASS
mypy src/agentsorch                                   PASS (56 source files)
pytest -q                                             PASS (729 passed, 1 skipped)
pytest --cov=agentsorch --cov-branch ... -q           PASS (85.08%)
python -m build                                       PASS (sdist + wheel)
python scripts/verify_repository_guidance.py          PASS
```

Three renewed NeuroTrack in-memory runs produced 9,540 documents in `5261 ms`,
`5397 ms` and `5313 ms`; median `5313 ms`. This is `1.14x` the prior Part 10
median (`+640 ms`) and `1.78x` the original 7,163-document baseline (`+2329 ms`),
so it remains below the combined investigation trigger. The explicit canonical
rebuild completed in `213.09 s` wall time (`190716 ms` operation duration), kept
the unchanged logical corpus checksum and published a new `ready` snapshot.

Contract identity remained intentionally stable: `INDEXING_CONTRACT_VERSION=9`,
fingerprint
`sha256:158b170ef09b0ee65a6ba9757eccaba82bba4ef48b8f8d638c1e6f59780d76a2`
and `SOLR_PROJECTION_VERSION=2`. Direct Solr read-back again proved two
`medicationMessages.js` documents with both constant exports and no contaminants,
and ten deterministic `prompt.js` documents with `prompt`, 120 exact identifiers
and none of the eight prose contaminants. Every target chunk had canonical
operational metadata only, `canonical_payload.content == content`, no
`metadata.evidence` and no `metadata.lexical_identifiers`. The final status and
dry-run were `up_to_date`/no-op with zero writes.

## Multi-repository local corpus validation

The final harness under `scripts/part10_local_validation/` ran from this
worktree with its `src` first on `PYTHONPATH`. The coherent artifact set at
`docs/validation/repository-knowledge-part10-local-corpus/` covers the run from
09:20:31 to 09:36:44 local time (`16m13s`). Both shared collections bootstrapped
as `ready` with Solr projection version `2`.

Ten canonical repositories were selected:

```text
oalangomes/agentsorch
oalangomes/AgentsOrchNext
oalangomes/docsNeurotrackAPP
oalangomes/ea-fc-sheffield-hub
oalangomes/neurotrack-app
oalangomes/NeuroTrack_Integrations
oalangomes/NeuroTrack_MS
oalangomes/NeuroTrack_Web
oalangomes/open-notebook
oalangomes/roboapostas
```

The current worktree won the `oalangomes/AgentsOrchNext` identity; the original
`/home/alangomes/projetos/GitHub/agentsorch-next` workspace was discarded as a
duplicate. The known NeuroTrack benchmark duplicate was not a top-level
candidate in this inventory, so no second writer was scheduled.

Seven forced rebuilds succeeded with indexing contract `9`, fingerprint
`sha256:158b170ef09b0ee65a6ba9757eccaba82bba4ef48b8f8d638c1e6f59780d76a2`
and projection version `2`:

| Repository | Collection | Documents | Duration |
|---|---|---:|---:|
| `oalangomes/agentsorch` | `agentsorch-knowledge` | 6,352 | 129,801 ms |
| `oalangomes/AgentsOrchNext` | `agentsorch-knowledge` | 3,840 | 81,157 ms |
| `oalangomes/docsNeurotrackAPP` | `agentsorch-neurotrack` | 2,480 | 55,083 ms |
| `oalangomes/neurotrack-app` | `agentsorch-neurotrack` | 1,077 | 26,298 ms |
| `oalangomes/NeuroTrack_Integrations` | `agentsorch-neurotrack` | 283 | 12,355 ms |
| `oalangomes/NeuroTrack_MS` | `agentsorch-neurotrack` | 9,538 | 167,930 ms |
| `oalangomes/roboapostas` | `agentsorch-knowledge` | 2,473 | 45,442 ms |

Three rebuilds failed and were deliberately retained without relaxing policy:

- `oalangomes/ea-fc-sheffield-hub`: `unsafe_snapshot`, blocked by `max_files`
  and `unsafe_path_or_symlink`; no active snapshot was changed;
- `oalangomes/NeuroTrack_Web`: `source_invalid`, partially overlapping
  `NeuroButton` spans;
- `oalangomes/open-notebook`: `source_invalid`, partially overlapping
  `convertReferencesToMarkdownLinks` spans.

The direct Solr capture inspected 32,088 currently persisted documents:
17,388 in `agentsorch-knowledge` and 14,700 in `agentsorch-neurotrack`. Observed
languages were Markdown 12,151, JavaScript 7,919, Python 7,004, JSON 2,005,
TypeScript 1,826, YAML 971, XML 85, unclassified 51, shell 49, properties 7,
Dockerfile 6, TOML 6, Makefile 4, Java 2, INI 1 and Kotlin 1.

Source-extension coverage observations are recorded without promotion to Part
10 defects. They include `.dart` in `neurotrack-app`; `.mjs`/`.mts`/`.cjs`
variants in several Node repositories; and non-source/binary/configuration
extensions such as `.png`, `.svg`, `.pdf`, `.csv`, `.css`, `.sql`, `.rego`,
`.rules`, `.puml`, `.example`, `.lock`, `.env`, `.gradle`, `.nix`, `.jinja`,
`.surrealql`, certificates and backup suffixes. The exact per-repository lists
are in `quality-findings.json` and `source-extension-inventory.json`; no Dart or
other language support was added.

Across the full capture there were zero objective violation occurrences: no
unexpected metadata, metadata evidence/lexical shadows, invalid canonical
payload, content mismatch, checksum-shape failure or projection-version
mismatch. The harness retained 138 representative samples, with a measured
maximum of two per `(repository, language)` and 12,000 content characters.

Direct bounded Solr reads revalidated the real NeuroTrack files:

```text
medication.js: 2 documents; constant/export=medication; 16 exact content identifiers.
medicationMessages.js: 2 documents; constants/exports=
  MEDICATION_MESSAGES_PREFIX, MEDICATION_MESSAGES; 13 exact identifiers;
  zero prose contaminants.
prompt.js: 10 documents; 8 prompt source-symbol segments; export=prompt;
  120 exact identifiers; zero of adhd/an/are/empathetic/medication/
  neurocoach/specialized/you.
all 14 documents: lossless content, unique IDs/chunk refs, projection v2,
  exactly five operational metadata keys, no metadata.evidence and no
  metadata.lexical_identifiers.
```

Final gates passed with `734 passed, 1 skipped`, branch coverage `85.09%`,
Ruff, mypy (56 source files), build, repository guidance and `git diff --check`.
Architecture Guardian AUDIT is `PASS` for AG-03, AG-04, AG-09, AG-12, AG-16,
AG-19 and AG-20; its complete record is in
`docs/validation/repository-knowledge-part10-local-corpus/architecture-guardian.md`.
The bounded artifacts total 1.9 MiB and contain no full Solr corpus dump.

## Completion record

- final status: review findings implemented and validated on 2026-08-21;
  multi-repository failures remain explicitly recorded as safety/coverage evidence
- Architecture Guardian AUDIT: PASS for AG-03, AG-04, AG-09, AG-12, AG-16,
  AG-19 and AG-20; no findings, missing regression proof or scope drift
- validation results: all automated gates and golden NeuroTrack checks passed;
  seven repository rebuilds passed and three failed as recorded above
- commit: this validation commit; immutable SHA reported in the final handoff
