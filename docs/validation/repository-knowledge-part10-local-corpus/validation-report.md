# Repository Knowledge Part 10 — Full corpus validation

- repositories in GitHub corpus catalog: 35
- repositories materialized for end-to-end validation: 34
- current-run validated repositories: 33
- expected safety rejections: 1
- empty/no-corpus repositories: 1
- materialization failures: 0
- unexpected rebuild failures: 0
- current-run invalid snapshots: 0
- current-run validated knowledge documents: 45558
- stale snapshot documents excluded from current totals: 0
- representative samples from current-run corpus: 329
- objective violation occurrences in current-run corpus: 0
- final gate ready: true
- current documents by collection: {'agentsorch-knowledge': 29435, 'agentsorch-neurotrack': 16123}

## Repository summary

| Repository | Materialization | Corpus role | Validation state | Docs | Stale excluded | Paths | Docs/path avg | Knowledge types |
|---|---|---|---|---:|---:|---:|---:|---|
| oalangomes/actions-runners | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 415 | 0 | 21 | 19.76 | {"code": 310, "documentation": 76, "configuration": 29} |
| oalangomes/agentsorch | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 6482 | 0 | 770 | 8.42 | {"code": 2905, "documentation": 1619, "tests": 1436, "configuration": 522} |
| oalangomes/AgentsOrchNext | CURRENT_WORKTREE | mixed-source | CURRENT_RUN_VALIDATED | 4421 | 0 | 429 | 10.31 | {"documentation": 1600, "code": 1566, "tests": 1005, "configuration": 250} |
| oalangomes/alan-portfolio | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 300 | 0 | 41 | 7.32 | {"configuration": 184, "code": 106, "documentation": 9, "tests": 1} |
| oalangomes/alangomessilva.github.io | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 1 | 0 | 1 | 1.0 | {"documentation": 1} |
| oalangomes/bjj-treino-app | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 8 | 0 | 4 | 2.0 | {"code": 6, "documentation": 1, "configuration": 1} |
| oalangomes/c4Gen | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 865 | 0 | 118 | 7.33 | {"code": 480, "configuration": 226, "documentation": 152, "tests": 7} |
| oalangomes/caverna-cortes | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 52 | 0 | 25 | 2.08 | {"code": 40, "documentation": 6, "configuration": 6} |
| oalangomes/cavernaBJJ | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 131 | 0 | 13 | 10.08 | {"code": 64, "configuration": 54, "documentation": 11, "tests": 2} |
| oalangomes/cotacao-frete-internacional | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 251 | 0 | 36 | 6.97 | {"configuration": 138, "code": 99, "documentation": 14} |
| oalangomes/cotacao.frete.api | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 117 | 0 | 55 | 2.13 | {"code": 80, "tests": 20, "configuration": 17} |
| oalangomes/default_node_repo | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 198 | 0 | 43 | 4.6 | {"documentation": 99, "configuration": 76, "code": 23} |
| oalangomes/docsNeurotrackAPP | LOCAL_REUSED | documentation-corpus | CURRENT_RUN_VALIDATED | 2484 | 0 | 177 | 14.03 | {"documentation": 2406, "code": 47, "configuration": 31} |
| oalangomes/ea-fc-sheffield-hub | TEMP_CLONE | mixed-source | EXPECTED_SAFETY_REJECTION | 0 | 0 | 0 | 0.0 | {} |
| oalangomes/flowgrammers-skills | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 7069 | 0 | 286 | 24.72 | {"documentation": 7009, "code": 59, "configuration": 1} |
| oalangomes/frontroboapostas | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 1 | 0 | 1 | 1.0 | {"documentation": 1} |
| oalangomes/LStech-actions-runners | EMPTY_NO_CORPUS | mixed-source | EMPTY_NO_CORPUS | 0 | 0 | 0 | 0.0 | {} |
| oalangomes/me_passa_a_cola | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 435 | 0 | 35 | 12.43 | {"documentation": 207, "code": 148, "configuration": 59, "tests": 21} |
| oalangomes/mockerGeneral | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 34 | 0 | 4 | 8.5 | {"configuration": 20, "code": 11, "documentation": 3} |
| oalangomes/neurotrack-app | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 1982 | 0 | 300 | 6.61 | {"code": 1020, "documentation": 667, "configuration": 195, "tests": 100} |
| oalangomes/NeuroTrack_Integrations | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 319 | 0 | 57 | 5.6 | {"configuration": 259, "code": 32, "documentation": 25, "tests": 3} |
| oalangomes/NeuroTrack_MS | LOCAL_REUSED | mixed-source | CURRENT_RUN_VALIDATED | 9620 | 0 | 894 | 10.76 | {"code": 4141, "documentation": 3269, "tests": 1788, "configuration": 422} |
| oalangomes/NeuroTrack_Web | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 1443 | 0 | 208 | 6.94 | {"code": 862, "documentation": 372, "tests": 126, "configuration": 83} |
| oalangomes/Neurotrackmobile | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 275 | 0 | 32 | 8.59 | {"configuration": 165, "code": 99, "documentation": 11} |
| oalangomes/O-Sangue-Prospero | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 35 | 0 | 22 | 1.59 | {"documentation": 30, "configuration": 5} |
| oalangomes/oalangomes | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 8 | 0 | 2 | 4.0 | {"documentation": 5, "configuration": 3} |
| oalangomes/open-notebook | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 4798 | 0 | 410 | 11.7 | {"documentation": 2858, "code": 1661, "configuration": 174, "tests": 105} |
| oalangomes/outfit-store | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 251 | 0 | 49 | 5.12 | {"code": 141, "configuration": 98, "documentation": 12} |
| oalangomes/poc-api-ecomm | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 20 | 0 | 7 | 2.86 | {"configuration": 15, "code": 2, "tests": 2, "documentation": 1} |
| oalangomes/ponto-inteligente-api | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 125 | 0 | 58 | 2.16 | {"code": 80, "configuration": 21, "tests": 20, "documentation": 4} |
| oalangomes/raiz-ou-nutella-api | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 1 | 0 | 1 | 1.0 | {"documentation": 1} |
| oalangomes/roboapostas | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 2451 | 0 | 243 | 10.09 | {"code": 1818, "documentation": 328, "configuration": 284, "tests": 21} |
| oalangomes/Scripts-Sinistros | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 926 | 0 | 55 | 16.84 | {"documentation": 642, "code": 283, "configuration": 1} |
| oalangomes/springstudy | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 1 | 0 | 1 | 1.0 | {"documentation": 1} |
| oalangomes/Teste-Amaro- | TEMP_CLONE | mixed-source | CURRENT_RUN_VALIDATED | 39 | 0 | 16 | 2.44 | {"code": 22, "configuration": 15, "tests": 2} |

## Interpretation

The GitHub corpus catalog is the authority for repository cardinality. Each run
resolves the configured default branch to an exact remote SHA and stores that
resolution in `repository-corpus-lock.json`. Clean local clones are reused only
when their HEAD matches the resolved SHA; otherwise an isolated temporary checkout
is materialized under `/tmp`. AgentsOrchNext itself intentionally uses the current
worktree revision under test.

`CURRENT_RUN_VALIDATED` requires a successful forced rebuild plus a matching ready
snapshot. `EXPECTED_SAFETY_REJECTION` is a passing safety observation only when the
rebuild reports typed `unsafe_snapshot` metadata with incomplete removal detection.
`EMPTY_NO_CORPUS` means the remote default branch has no commit and is not a rebuild
failure. Materialization and unexpected rebuild failures remain blocking.

Only current-run validated repositories contribute documents and representative
samples. Stale snapshots are never counted as evidence for the current branch.
