# P7 bounded harness correction — 2026-08-25

Status: **READY TO RESUME**, not P7 closure.
Base head: `bc3f1ec5ff94c06caa6c926b9e40f24101548d83` on
`feat/repository-knowledge-projection-v3`.

Only `scripts/part10_local_validation/capture_solr.py`, its new regression
module and P7 handoff/evidence documentation changed. No corpus, Tier A rebuild,
Solr lifecycle operation or Benchmark 006 was executed. No commit/push was
performed by this correction.

## Compatibility and evidence

The harness now consumes the runtime projection version **and** runtime
`projection_contract_fingerprint(version)` for snapshots and knowledge records.
The inspected knowledge field list and representative samples retain the
fingerprint. A ready/current snapshot with missing or incompatible fingerprint
is invalid even when its version matches. Incompatible knowledge records emit
per-field violations plus an objective finding that blocks the existing final
gate; they do not change snapshot/rebuild classification.

`tests/test_corpus_validation_harness.py` supplies 20 parameterized regressions.
They run capture and finalization against a field-selecting in-memory Solr
response and inspect the generated JSON reports. Knowledge fixtures come from
the actual `RepositoryIndexer` and `SolrProjectionCompiler`; only transport is
stubbed. Tests prove compatible success, version/fingerprint rejection, dynamic
runtime-contract consumption, knowledge violations, unchanged current/stale/
safety/empty/materialization/rebuild-failure accounting and typed safety
requirements. The exec plan maps each requirement to its test and evidence.

This is harness proof, not persisted migration or real-corpus proof. The
historical `blocker-reproduction.json` and `gates.json` remain unchanged. AC-15
and AC-17 still need the remaining operational sequence.

## Validation results

Commands used the WSL project `.venv` (Python 3.12.3). Every executed gate below
exited zero; local output is retained under ignored `logs/harness-*.log`.

| Gate | Result |
|---|---|
| `pytest tests/test_corpus_validation_harness.py -q` | 20 passed; 0.81s |
| `git diff --check` | PASS |
| `ruff check src tests scripts/part10_local_validation/capture_solr.py` | PASS |
| `mypy src/agentsorch` | PASS; 74 source files |
| `pytest -q` | 894 passed, 2 skipped; 34.64s |
| `pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q` | 894 passed, 2 skipped; 85.62%; 139.10s |
| `python -m build` | PASS; sdist and wheel |
| `python scripts/verify_repository_guidance.py` | PASS |
| CI core-contract selection | 88 passed; 2.47s |
| CI packaged-defaults check | PASS |
| `python scripts/part10_local_validation/capture_solr.py --help` | PASS; runtime import works through the existing script entry point |

Coverage is unchanged from the previous gate evidence. The two skips are the
opt-in live Solr integration tests; no fresh live run was performed for this
harness-only correction. CI's separate live Solr job remains required for a
PR, and this local validation does not claim it ran. Full-suite offline fixture
tests are not execution of Benchmark 006 or the 35-repository corpus harness.

## Architecture Guardian REVIEW

### Verdict

**PASS** for the bounded harness correction, not for P7 closure.

### Scope reviewed

`capture_solr.py::projection_mismatches`, snapshot classification, knowledge
violations, inspected/sample fields; the new capture/finalize regressions and
P7 documentation. The unchanged `finalize_corpus.py` was traced through
`final_gate_ready`. P1–P6 were not reopened or deeply reaudited.

### Invariants checked

AG-03, AG-04, AG-09, AG-12, AG-16, AG-17, AG-19, AG-20.

The dependency direction is development harness -> runtime projection
contract. There is no copied field-layout contract, new canonical authority,
metadata workaround or production dependency on this tooling. Missing
fingerprints remain incompatible. Failed rebuilds return stale/no-snapshot
before projection checks, preventing stale promotion. Knowledge mismatches
remain observable and block finalization; safety/empty handling is untouched.

### Findings

None in this bounded diff. The historical literal-v2 blocker is resolved by
runtime-contract checks and durable positive/negative regressions.

### Missing regression proof

None for the authorized harness correction. Tier A determinism and the full
35-repository operational gate are deliberately outstanding; they cannot be
inferred from these tests and must precede P7 closure.

### Scope drift

None. Production source/schema/contracts, ranking, query mapping, Context
Resolver, RequirementSatisfaction, candidate budget and document policy are
unchanged. The pre-existing Windows-reported `run.sh` mode-only difference was
not edited. No P8, benchmark, real corpus or automatic resumption.

### Minimal next action

Await explicit operational resumption. Continue the remaining P7 sequence from
the exec plan only when requested; do not restart earlier implementation.
