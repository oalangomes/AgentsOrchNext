# P7 operational resumption at 0768be9

Historical status: **SUPERSEDED BY P7 PASS / CLOSED**. This record describes the
operational run while it was still in progress. The completed evidence and final
governance verdict are in [README.md](README.md). P1–P6 remain closed. No P8 or
Benchmark 006.

## Scope and Architecture Guardian PRECHECK

Authority: issue #77 (AC-15 and AC-17), the active exec plan, the prior P7
evidence, `AGENTS.md`, `CODEX_RULES.md`, and the development Architecture Guardian.
The head under validation is `0768be9f66bdd718343c13816032e89e8abdefa8`.
The branch is behind `origin/main` only by the README change and its merge;
neither is relevant to this operational validation. No merge was performed.

PRECHECK: validate existing persistence, canonical reconstruction, bounded
diagnostics, and current/stale/safety/empty accounting; do not reimplement or
deeply reaudit P1–P6. Invariants at risk: AG-03/04/09/12/16/17/19/20. Stop for
canonical corruption, projection nondeterminism, snapshot safety regression,
stale/current contamination, or unexplained systemic document loss. No safety
or document-policy weakening is permitted.

## Isolation

- Code checkout: `/tmp/agentsorch-p7-0768be9.Laqp0e/checkout`, detached at the
  exact requested head, with the original repository remote identity.
- Runtime source is pinned via `PYTHONPATH` to that checkout; Python 3.12.3 is
  supplied by the existing project `.venv`.
- Disposable Solr: `agentsorch-p7-0768be9`, pinned `solr:9.10.1`, checked-in
  configset, separate storage. The original `agentsorch-next-solr-1` is stopped
  temporarily, with its `agentsorch-next_solr-data` volume untouched.
- Original totals before isolation: `agentsorch-knowledge=40990`,
  `agentsorch-neurotrack=16015` (all records, not current-run v3 evidence).
- The configured harness will run in the isolated checkout so its artifact
  publication cannot overwrite historical Part 10 evidence in this worktree.
- Tier A retains the foundation cohort: AgentsOrchNext, NeuroTrack_MS,
  neurotrack-app, Scripts-Sinistros, open-notebook. Revisions are locked by the
  existing materializer. This selection is validation data, not runtime rules.

## Completed gates

- Live Solr suite: `2 passed, 894 deselected in 136.18s`, isolated
  `agentsorch-p7-live` core.
- CI core-contract selection: `88 passed in 2.30s`.

## Tier A — PASS

| Repository | Documents | Added | Updated | Deleted | Canonical / projection unchanged |
|---|---:|---:|---:|---:|---|
| AgentsOrchNext | 4,664 | 0 | 0 | 0 | YES / YES |
| NeuroTrack_MS | 9,749 | 0 | 0 | 0 | YES / YES |
| neurotrack-app | 1,982 | 0 | 0 | 0 | YES / YES |
| Scripts-Sinistros | 926 | 0 | 0 | 0 | YES / YES |
| open-notebook | 4,798 | 0 | 0 | 0 | YES / YES |

Every sync returned `incremental` / `noop=true`. Evidence lives in `tier-a/`:
locked revisions, original CLI rebuild/sync results, and before/after audits.
Audits compare every stored projected record with recompilation from its
canonical payload (normalizing only Solr's `_version_` and omitted empty
fields), check snapshot count/corpus checksum, and compare digests over all
ordered canonical payload bytes and projected records before/after sync.

An initial independent source-observation comparison differed only in the
operational `indexed_at` field in all 4,664 AgentsOrchNext documents. Validation
paused to diagnose this. Repeating the source observation with its original
clock input produced byte-identical canonical payloads, without stripping any
payload field. The same explicit clock-input procedure was applied to the
other repositories. This was a validation-procedure correction, not canonical
corruption, a production fix, or a policy change. The raw first assertion is
retained in local logs; the final exact comparisons all pass.

Channel distributions are captured per repository. Canonical-derived exact,
symbol, relation, import, documentation and role fields are populated across
the cohort. Routes are present where supported canonical route evidence exists,
not synthesized for repositories without it. Read-only probes use sampled
canonical channel values, existing query signals/default boosts, and a fixed
80-result/80-diagnostic window. All diagnostic windows and per-channel detail
limits are honored. Broad analyzed-content recall can return candidates without
an exact structural match; it does not invent exact-channel evidence or
satisfaction. This is not benchmark execution or ranking tuning.

## Remaining execution

The unchanged configured 35-repository harness is running in the isolated
checkout. Temporary staging paths are `/tmp/agentsorch-part10-validation.gqzpuJ`
and `/tmp/agentsorch-part10-runtime.IMQtuc`; their resolved paths were checked.
Its own gates execute before materialization/rebuild. No full-corpus PASS is
claimed until capture, finalization and independent record inspection complete.

Local logs: `logs/resume-0768be9/`. Full-corpus accounting, final gates and
Architecture Guardian REVIEW remain pending. No operational result is inferred
from the normal suite or the historical corpus artifacts.
