# Repository Knowledge — corpus conformance gap matrix

This matrix records gaps observed against the connected real-repository corpus.
A gap is marked **resolved** only when the canonical implementation exists and has
regression coverage. Full local Solr corpus rebuild remains a separate integration gate.

| Gap | Status | Corpus evidence / scope |
|---|---|---|
| JavaDoc/JSDoc canonical symbol documentation | implemented — validation pending | Java Spring and TS/TSX real corpus |
| `.mjs` / `.cjs` JavaScript variants | implemented — validation pending | NeuroTrack_Integrations / NeuroTrack_MS |
| class-field arrow members | implemented — validation pending | legacy React/JS corpus |
| Groovy baseline | pending | Scripts-Sinistros / SAP Commerce scripts |
| source/corpus coverage diagnostics | implemented — validation pending | multi-language corpus; source visibility vs structural capability |
| documentation-corpus purpose / generated-doc policy | pending | docsNeurotrackAPP, c4Gen, AgentsOrch docs |
| Dart/Flutter structural support | pending | neurotrack-app |
| generated/cache/source duplication diagnostics | pending | c4Gen, Neurotrackmobile, caverna-cortes |
| Next.js route semantics | pending | outfit-store |
| `package.json` semantics | pending | Node/JS/TS repositories |
| `pom.xml` semantics | pending | Java/Maven repositories |
| Python docstrings as typed documentation | pending | Python repositories |
| shell structural knowledge | pending | actions-runners, flowgrammers-skills |
| HTML source policy/extraction | pending | bjj-treino-app, flowgrammers-skills |
| PDF/XLSX knowledge source | pending | documentation/assets repositories |
| Kotlin/Go/Rust/etc. structural packs | demand-driven | currently low corpus pressure |

## Resolution protocol

For every gap:

1. preserve backend-neutral canonical knowledge;
2. add deterministic/fail-closed extraction;
3. use real repository examples where available;
4. add regression coverage;
5. bump the indexing contract when canonical semantics change;
6. keep Solr projection version unchanged unless the Solr projection itself changes;
7. update this matrix after review.

## Gap 1 — JavaDoc/JSDoc canonical documentation

Implementation adds typed documentation evidence associated with an observed source
symbol while retaining the original comment text only in source content. Supported
constructs in this slice are JavaDoc and JSDoc for Java, JavaScript and TypeScript.
The canonical indexing contract moves from 9 to 10; Solr projection remains 2.

The implementation is committed. It remains `validation pending` until the repository
suite/local corpus gate is executed or equivalent CI evidence is available.

## Gap 2 — `.mjs` / `.cjs` JavaScript variants

Default repository selection now includes `.mjs` and `.cjs`, and language detection maps
both extensions to canonical `javascript`. They therefore reuse the existing JavaScript
structural, lexical and documentation pipeline instead of introducing extension-specific
parsers.

This evolution does not add CommonJS export inference: `.cjs` content is observable as
JavaScript, but `module.exports` remains outside typed `structure.exports` in this slice.

`INDEXING_CONTRACT_VERSION` remains 10 for this delivery because the canonical evidence
shape is unchanged. The default `RepositoryIndexConfig.include_patterns` change is already
part of the indexing fingerprint, so a default-configured corpus receives a new
fingerprint. Solr projection remains 2.

The implementation is committed with regression coverage. It remains `validation pending`
until the full repository suite/local corpus gate is executed or equivalent CI evidence is
available.

## Gap 3 — class-field arrow members

JavaScript/TypeScript class fields whose initializer is a directly observable arrow
function are now promoted to nested `method` evidence at direct class-body depth. Scalar
fields remain properties/text only, and arrows nested inside ordinary methods/callbacks are
not promoted.

Class-field methods are added to `SourceStructure.symbols` but not `chunk_symbols`, so the
class keeps ownership of the structural chunk. Existing `behavior.methods`, call/reference
scoping and JSDoc association therefore reuse the same canonical path without new backend
logic or extra KnowledgeDocument chunks.

The real legacy React `CadastroLancamentos` corpus case proves `submit`, `atualizar` and
`handleChange` while excluding `state` and nested callbacks. Because this adds canonical
method evidence for already-indexable source, `INDEXING_CONTRACT_VERSION` moves from 10 to
11. Solr projection remains 2.

The implementation is committed with regression coverage and direct real-source proof. It
remains `validation pending` until the full repository suite/local corpus gate is executed
or equivalent CI evidence is available.

## Gap 4 — source/corpus coverage diagnostics

Repository indexing telemetry now separates source visibility from structural understanding.
Safe-scan coverage records discovered/eligible/read/unvisited files by source kind and keeps
`not_included` separate from intentional `excluded` files. Index telemetry then reports
implementation-like files with registered structural capability, implementation indexed as
text only, files producing symbol chunks, selected sources producing no documents, and
per-language distributions.

This is observational telemetry only: canonical knowledge, chunk identities, selection
policy, indexing contract 12 and Solr projection remain unchanged. The implementation is
committed with regression coverage and remains `validation pending` until the full local
corpus/Solr gate is executed.
