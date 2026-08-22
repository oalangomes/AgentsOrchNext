# Repository Knowledge — corpus conformance gap matrix

This matrix records gaps observed against the connected real-repository corpus.
A gap is marked **resolved** only when the canonical implementation exists and has
regression coverage. Full local Solr corpus rebuild remains a separate integration gate.

| Gap | Status | Corpus evidence / scope |
|---|---|---|
| JavaDoc/JSDoc canonical symbol documentation | implemented — validation pending | Java Spring and TS/TSX real corpus |
| `.mjs` / `.cjs` JavaScript variants | pending | NeuroTrack_Integrations / NeuroTrack_MS |
| class-field arrow members | pending | legacy React/JS corpus |
| Groovy baseline | pending | Scripts-Sinistros / SAP Commerce scripts |
| source/corpus coverage diagnostics | pending | multi-language corpus |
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
