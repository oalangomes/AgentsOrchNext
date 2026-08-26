# Issue #77 — P7 resumed validation

Current operational status: **IN PROGRESS**, resumed at
`0768be9f66bdd718343c13816032e89e8abdefa8`. See
[operational-resumption.md](operational-resumption.md) for this run. P7 and
AC-15/AC-17 are not yet complete.

Previous handoff: **READY TO RESUME** after the bounded harness correction based
on `bc3f1ec5ff94c06caa6c926b9e40f24101548d83`. See
[harness-remediation.md](harness-remediation.md) for regression/gate evidence
and Architecture Guardian REVIEW. That harness-only correction did not resume
Tier A or the full corpus.

The historical blocked run below tested
`10bb1ec7c565b1b11110f776de493680e9f082bc`.

The exec plan owns the AC-15 / AC-17 handoff. The previous Part 10 corpus
artifacts remain historical v2 evidence and were not overwritten or relabeled
as a v3 run.

## Historical read-only blocker reproduction

Executed from the repository root with the project Python environment at the
historical head (not the corrected classifier):

```python
from agentsorch.knowledge.backends.solr import SOLR_PROJECTION_VERSION
from scripts.part10_local_validation.capture_solr import validation_state

state, reasons = validation_state(
    rebuild_exit_code=0,
    snapshot={
        "snapshot_status": "ready",
        "projection_version": SOLR_PROJECTION_VERSION,
        "snapshot_revision": "neutral-revision",
    },
    expected_revision="neutral-revision",
)
print(state, reasons)
```

Observed result at that head:

```text
CURRENT_RUN_INVALID_SNAPSHOT ['snapshot_projection_version_not_2']
```

`blocker-reproduction.json` records the inputs and result. This is a controlled
classifier input, not a record of persisted corruption. The old snapshot check in
`capture_solr.py:261` and document check at `capture_solr.py:519` both pin v2;
`run.sh` invokes that same capture module. That classifier could not prove
the configured v3 corpus gate. No harness correction was made during the
historical blocked run after the user's new-structural-problem stop condition.
The subsequent authorized correction requires **both** runtime version and
runtime fingerprint: the version-only input above now correctly fails with
`snapshot_projection_fingerprint_mismatch`. A complete compatible input is
covered by the new capture/finalize regression, not by rewriting this artifact.

## Historical evidence boundaries

- The polymorphic staged-reader fix is already committed in `10bb1ec`; it was
  not reapplied. Its focused regression is included in the normal suite.
- Prior corrected-source live evidence: `2 passed in 132.55s`.
- Prior real AgentsOrchNext rebuild: `4,644` documents, ready snapshot. This is
  carried-forward evidence, not a completed Tier A mutation-free sync proof.
- The disposable Solr container and `/tmp` clones from that interrupted run
  were absent after restart. The temporary empty container created during this
  resumption was removed when the new blocker was established.
- The original Solr service was restored with its original volume untouched:
  `agentsorch-knowledge` retained `40,990` total records and
  `agentsorch-neurotrack` retained `16,015`. These are old collection counts,
  **not** current-run v3 validated document totals.
- No new real rebuild or full corpus run occurred in this resumption; no
  current-run invalid snapshot, canonical corruption or unsafe activation was
  observed. The unexecuted corpus is not claimed as regression-free.
- No production, query, ranking, candidate-budget, Resolver, satisfaction,
  canonical-contract, Markdown or document-policy change was made.
- The pre-existing executable-bit-only change in `run.sh` was preserved.
- P8 and Benchmark 006 were not started.

## Historical Architecture Guardian REVIEW

Verdict: **BLOCK** for P7 closure.

Scope reviewed: the committed post-P6 polymorphic snapshot-reader hardening,
its focused regression, the configured corpus classifier, and this resumed
validation evidence. P1–P6 were not deeply reaudited or reopened.

Invariants checked: AG-02, AG-03, AG-04, AG-09, AG-12, AG-16, AG-17, AG-19,
AG-20.

Finding: **MAJOR / P7 BLOCKER** — `capture_solr.py::validation_state` and its
document loop use a literal-v2 compatibility test. A ready, matching-revision
runtime-v3 input is classified as current-invalid. This prevents trustworthy
AC-17 accounting and cannot be repaired by treating old v2 corpus metrics as
current evidence (AG-09, AG-12, AG-17, AG-20).

The already-committed polymorphic read retains the existing snapshot subtype
and indexing fingerprint; it does not invent canonical fields or bypass the
precommit record comparison. The original false negative failed closed; no
safety breach is claimed or observed.

Missing regression proof: runtime-compatible v3 positive classification,
incompatible/missing fingerprint negative classification, unchanged stale and
safety semantics, the remaining Tier A zero-mutation matrix, and the full
35-repository operational gate.

Scope drift: none. No new production change; no weakened safety/policy;
Benchmark 006 not run.

Minimal next action at that time: explicitly authorize the bounded harness compatibility
correction and classifier regressions, then resume the remaining operational
sequence. A green normal suite cannot close AC-15 or AC-17.

The harness correction is now authorized and complete as documented in
`harness-remediation.md`; operational resumption remains a separate action.
