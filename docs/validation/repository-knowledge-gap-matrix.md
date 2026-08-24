# Repository Knowledge — corpus conformance gap matrix

Date: 2026-08-24
Branch: `feat/repository-indexing-evolution-10-1-10-2`

This matrix records the refreshed source-conformance sweep against all repositories
accessible through the connected GitHub account. It supersedes the earlier matrix
that still listed Dart, Groovy, HTML, Shell, Next.js routes, manifests and Python
docstrings as pending.

A capability is marked **covered** only when the current branch contains the
canonical implementation and regression coverage. This source-conformance sweep
is deliberately distinct from the persisted multi-repository Solr integration
run: the previous `32,088` aggregate remains superseded because stale snapshots
were included after failed rebuilds. A fresh execution of
`scripts/part10_local_validation/run.sh` is still required for persisted-corpus
merge readiness.

## Branch baseline

```text
main:                           070ea637732684013dca2cf521ef86eba302093d
branch relation to main:       ahead 163 / behind 0
INDEXING_CONTRACT_VERSION:     20
SOLR_PROJECTION_VERSION:       2
accessible repositories:      35
empty/no-corpus repositories:  5
non-empty repositories:       30
source-conformance covered:    29
intentional safety stress:     1
```

The branch now selects `.mjs`, `.cjs`, `.groovy`, `.dart`, `.sh`, `.html` and
`.htm` in addition to the earlier source/config/document extensions. The default
structural registry contains Python, JavaScript, TypeScript, Java, Groovy and Dart.
Shell and HTML add their typed semantics through specialized repository indexer
layers. PDF/XLSX use a separate opt-in document-source policy.

## Refreshed capability matrix

| Capability / previous gap | Refreshed status | Canonical behavior now present |
|---|---|---|
| JavaDoc/JSDoc canonical symbol documentation | **COVERED** | typed `DocumentationEvidence`; summary/params/returns/throws/deprecated; original text stays lossless in source content |
| Python docstrings as typed documentation | **COVERED** | module/class/function/method docstrings; Google-style and reST fields are normalized into typed documentation evidence |
| `.mjs` / `.cjs` JavaScript variants | **COVERED** | selected by default and reuse canonical JavaScript lexical/structural pipeline |
| class-field arrow members | **COVERED** | direct class-body arrow fields are nested method evidence without creating duplicate chunks |
| Groovy baseline | **COVERED — baseline** | package/import, class/interface/enum/trait, constructors/methods, script functions and simple top-level variables |
| Dart/Flutter source baseline | **COVERED — Dart syntax baseline** | imports, top-level functions, class/mixin/enum, constructors, methods and getters; Flutter-specific semantics remain separate |
| source/corpus coverage diagnostics | **COVERED** | discovered/eligible/read/unvisited source kinds and structural-understanding telemetry |
| documentation-corpus purpose / origin policy | **COVERED** | backend-neutral `corpus_purpose` and `source_origin`; generated origin does not implicitly remove content |
| generated/cache/source duplication diagnostics | **COVERED** | unique-source checksum diagnostics plus bounded generated/cache/output/extracted/mirror/runtime path signals |
| Next.js route semantics | **COVERED — Pages Router API** | `pages/api/**` filesystem routes become `framework=nextjs`, `resolution=framework_convention` |
| `package.json` semantics | **COVERED** | Node package identity, scripts, dependencies/scopes, engines, entrypoints, workspaces and package manager |
| `pom.xml` semantics | **COVERED** | Maven coordinates, parent, dependencies/management, modules, properties, plugins/executions and constraints |
| shell structural knowledge | **COVERED — baseline** | functions, variables/exports, static `source` imports and typed shell-command calls |
| HTML source policy/extraction | **COVERED — baseline** | stable DOM containers, static resources, navigation/form references and simple inline-event calls |
| PDF knowledge source | **COVERED — opt-in** | bounded `pypdf` page extraction; encrypted/non-text-only pages fail closed; OCR is intentionally disabled |
| XLSX knowledge source | **COVERED — opt-in** | bounded read-only worksheet ranges with cell coordinates; formulas/macros are never executed |
| Kotlin/Go/Rust/C#/Ruby/PHP/Swift/Scala structural packs | **TEXTUAL-ONLY / DEMAND-DRIVEN** | files are selectable, but no rich structural extractor is registered yet |

## 35-repository source-conformance rerun

Legend:

- **COVERED** — primary repository corpus has a current canonical path.
- **COVERED / BOUNDED** — supported baseline with explicitly deferred framework/domain semantics.
- **SAFETY STRESS** — intentional fail-closed behavior is itself the expected gate.
- **EMPTY** — repository has no usable corpus and is not treated as a failure.

| # | Repository | Corpus / stress profile | Refreshed result |
|---:|---|---|---|
| 1 | `Teste-Amaro-` | legacy Java/Maven + dirty historical files | **COVERED** — Java + Maven semantics; unsafe/non-included artifacts remain outside canonical source |
| 2 | `springstudy` | empty repository | **EMPTY** |
| 3 | `ponto-inteligente-api` | legacy Java/Spring/Maven + JavaDoc | **COVERED** — Java structure, Spring MVC routes, Maven manifest and JavaDoc evidence |
| 4 | `raiz-ou-nutella-api` | empty repository | **EMPTY** |
| 5 | `cotacao-frete-internacional` | legacy React/JS class components | **COVERED** — prior class-field-arrow gap is now represented as nested method evidence |
| 6 | `cotacao.frete.api` | Java/Maven | **COVERED** — Java + Maven manifest semantics |
| 7 | `roboapostas` | Node/JavaScript | **COVERED** — JS structure/lexical evidence + Node manifest semantics |
| 8 | `frontroboapostas` | empty repository | **EMPTY** |
| 9 | `outfit-store` | Next.js/TS/TSX | **COVERED / BOUNDED** — TS/TSX + package manifest + Pages Router API route convention |
| 10 | `alan-portfolio` | legacy React/TSX, regex, arrows, JSX | **COVERED** — remains a strong JS/TS lexical and structural regression corpus |
| 11 | `alangomessilva.github.io` | empty repository | **EMPTY** |
| 12 | `oalangomes` | profile/Markdown documentation | **COVERED** — legitimate documentation corpus |
| 13 | `poc-api-ecomm` | Java/Maven | **COVERED** — Java + Maven manifest semantics |
| 14 | `NeuroTrack_MS` | large Node/JS corpus, prompts/config, `.cjs` | **COVERED** — primary JS golden corpus; `.cjs` is now selected; exact identifiers remain lexical-code only |
| 15 | `docsNeurotrackAPP` | documentation-first/MkDocs | **COVERED / BOUNDED** — documentation remains first-class; purpose/origin policy prevents treating cardinality as code quality |
| 16 | `bjj-treino-app` | static HTML + JavaScript | **COVERED** — prior invisible `index.html` gap is closed by HTML selection/extraction |
| 17 | `cavernaBJJ` | JS/JSON plus PDF/XLSX assets | **COVERED / BOUNDED** — code/text covered; PDF/XLSX capability exists under explicit document-indexing opt-in |
| 18 | `me_passa_a_cola` | JS + Markdown/prompts/JSON | **COVERED** — mixed code/document corpus; corpus origin/purpose can distinguish authored/generated material |
| 19 | `mockerGeneral` | legacy CommonJS/Express + tracked `node_modules` | **COVERED** — Express route/hygiene gate; `node_modules` remains a permanent safety exclusion |
| 20 | `c4Gen` | mixed code/docs + generated/extracted trees | **COVERED / BOUNDED** — duplication/origin diagnostics now expose generated or mirrored corpus pressure |
| 21 | `agentsorch` | Python + engineering documentation | **COVERED** — Python structure + typed docstrings + docs corpus |
| 22 | `Scripts-Sinistros` | Groovy/SAP Commerce scripts | **COVERED / BOUNDED** — prior invisible `.groovy` gap is closed by a conservative Groovy structural baseline |
| 23 | `neurotrack-app` | Flutter/Dart | **COVERED / BOUNDED** — prior invisible `.dart` gap is closed; Flutter widget/navigation semantics are not inferred |
| 24 | `default_node_repo` | minimal Node/config scaffold | **COVERED** — useful low-information manifest/config gate |
| 25 | `caverna-cortes` | Python + Docker + duplicated source/output patterns | **COVERED** — Python plus source-duplication/path diagnostics |
| 26 | `O-Sangue-Prospero` | Markdown/prompts | **COVERED** — documentation corpus, not structural-code corpus |
| 27 | `Neurotrackmobile` | React Native/JS + cache-like paths | **COVERED / BOUNDED** — JS covered; cache/output path diagnostics expose repository hygiene without silently deleting source |
| 28 | `open-notebook` | Python + TS/TSX + JSDoc | **COVERED** — structural-span regression fixed; JSDoc and Python docstrings now typed evidence |
| 29 | `NeuroTrack_Web` | modern TSX | **COVERED** — multiline type/function span regression remains a blocking corpus gate |
| 30 | `flowgrammers-skills` | Markdown + shell + HTML | **COVERED / BOUNDED** — all three primary source families now have an indexing path |
| 31 | `ea-fc-sheffield-hub` | large mixed corpus + unsafe/symlink/max-files stress | **SAFETY STRESS** — prior `unsafe_snapshot` refusal remains correct; do not weaken global limits to make this repository pass |
| 32 | `actions-runners` | Python + shell + embedded/generated HTML | **COVERED / BOUNDED** — Python and shell structural paths are available; generated/output diagnostics remain important |
| 33 | `LStech-actions-runners` | empty repository | **EMPTY** |
| 34 | `NeuroTrack_Integrations` | Node/TS monorepo + `.mjs` tooling | **COVERED** — prior `.mjs` invisibility is closed; Node package semantics are canonical |
| 35 | `AgentsOrchNext` | Python + docs/config + validation artifacts | **COVERED** — canonical self-hosting corpus; repository-local policy excludes `docs/validation/**` from self-indexing |

## Remaining real gaps after the rerun

These are now the meaningful open edges rather than the gaps from the previous matrix.

| Remaining gap | Impact / evidence | Priority |
|---|---|---|
| `.mts` / `.cts` TypeScript module variants | sibling gap to the now-covered `.mjs/.cjs`; not in default selection | **medium / cheap** |
| Next.js App Router route semantics (`app/**/route.*`) | Pages Router API is covered; App Router conventions are not yet modeled | **medium** |
| Flutter-specific framework semantics | Dart syntax is covered, but widgets/routes/providers are not promoted as framework behavior | **medium; demand-driven** |
| SAP Commerce-specific Groovy semantics | Groovy structure is covered, but platform concepts such as FlexibleSearch/model/service conventions are not inferred | **medium/high for SAP corpus** |
| CommonJS semantic export promotion | `.cjs` is indexed as JavaScript, but `module.exports` remains deliberately outside typed exports | **medium** |
| Kotlin/Go/Rust/C#/Ruby/PHP/Swift/Scala rich structure | source is selectable but structurally textual-only | **demand-driven** |
| HTML embedded script/style semantic parsing | HTML keeps embedded script/style opaque by design | **low unless corpus demands it** |
| OCR for scanned PDFs | text PDFs are supported; image-only PDF pages fail closed | **separate document capability** |
| SAP Commerce XML/Impex domain semantics | XML is configuration/text knowledge; no SAP-specific `items.xml`/Impex semantic pack exists | **future SAP pack** |

## Rerun verdict

### Source-conformance: PASS with bounded remaining gaps

The previous high-priority blind spots are no longer current gaps: JavaDoc/JSDoc,
Python docstrings, `.mjs/.cjs`, class-field arrows, Groovy, Dart, Shell, HTML,
Next.js Pages API, package.json, pom.xml and PDF/XLSX all have explicit current
implementations.

The 35-repository inventory resolves to:

```text
29  non-empty repositories with a canonical coverage path
 1  intentional safety-stress repository (ea-fc-sheffield-hub)
 5  empty/no-corpus repositories
--
35  total
```

This does **not** convert the old persisted Solr corpus report into valid evidence.
The old local report remains superseded and a corrected all-repository/local-corpus
run must produce current-run-only snapshots before merge readiness is claimed.

## Validation layers

1. **Canonical/source conformance — refreshed here.**
   - all 35 accessible repositories classified;
   - current source families mapped to current branch capabilities;
   - remaining structural/framework/domain gaps explicitly bounded.
2. **Branch regression suite — CI rerun requested.**
   - the previous recorded suite (`734 passed, 1 skipped`) predates several of the
     newly added capabilities and is historical evidence only;
   - do not mark current CI green until the rerun completes on the current branch.
3. **Persisted Solr multi-repository corpus — pending fresh local run.**
   - execute `scripts/part10_local_validation/run.sh` from the latest worktree;
   - only `CURRENT_RUN_VALIDATED` repositories may contribute documents/samples;
   - Sheffield may remain a legitimate safety refusal.

## Resolution protocol

For every future gap:

1. preserve backend-neutral canonical knowledge;
2. add deterministic/fail-closed extraction;
3. use real repository examples where available;
4. add regression coverage;
5. bump the indexing contract when canonical semantics change;
6. keep Solr projection version unchanged unless the Solr projection itself changes;
7. repeat the connected-corpus conformance sweep;
8. update this matrix only from observed current behavior.
