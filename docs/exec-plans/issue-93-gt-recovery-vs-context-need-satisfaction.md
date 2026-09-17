# Exec plan — #93 GT recovery vs ContextNeed satisfaction

status: completed
issue: #93
pr: pending
owner: Context Resolution / configured lifecycle

## Goal

Determine whether the controlled Benchmark 006 Native result at
`a91cc0c227f868429a4e2156dffd414b49fcc128` is a contract-consistent
fail-closed outcome or a resolver/projection/lifecycle inconsistency, and make
the conclusion durable without tuning the benchmark.

## Authority and required reading

- `docs/document-authority.md`
- `docs/adr/0008-governed-state-and-context.md`
- `docs/adr/0016-execution-context-envelope.md`
- `docs/context-need.md`
- `docs/context-resolution.md`
- `docs/execution-context-envelope.md`
- `docs/canonical-demand-state.md`
- `docs/lifecycle-definition.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`

## Boundary

### Starts with

The valid controlled native run `benchmark006-native-d8eef45b3bd1`, whose
offline validator recovered all three ground-truth sources with zero false
coverage while the runtime left both required Needs unresolved.

### Ends with

An evidence-backed classification of that state, an explicit documentation
boundary between retrieval/global selection and Need satisfaction, and a
generic lifecycle regression proving the same semantic result.

## Non-goals / forbidden expansion

- change candidate evaluation, satisfaction, projection or lifecycle policy;
- change Benchmark 006 corpus, ground truth, thresholds, caps or harness;
- add benchmark/domain-specific runtime vocabulary or aliases;
- make lifecycle state mirror an offline quality metric.

## Frozen decisions

- Offline ground truth is not a runtime authority (`AG-15`).
- Candidate retrieval, global evidence selection, resolution satisfaction and
  post-projection satisfaction remain distinct decisions.
- Required unresolved Needs block before projection, ContextView, envelope and
  executor (`docs/execution-context-envelope.md`).

## Affected contracts / files

- `docs/context-need.md`
- `docs/context-resolution.md`
- `docs/current-status.md`
- `docs/validation/issue-93-gt-recovery-vs-context-need-satisfaction/README.md`
- `tests/test_issue03_p7_lifecycle_integration.py`

## Risks and failure modes

- treating a benchmark label as runtime grounding;
- treating globally selected diagnostic evidence as a Need satisfier;
- running projection despite required resolution gaps;
- weakening grounding/alignment merely to make the lifecycle green;
- adding a regression coupled to NeuroTrack or Benchmark 006 identities.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | Trace candidate x Need decisions and rejection reasons from the measured run | artifact inspection + focused assertions | validation report | passed |
| AC-02 | Trace resolution, projection boundary, canonical state and stage blocker | generic lifecycle regression | `test_retrieved_and_selected_evidence_without_need_grounding_blocks_before_projection` | passed |
| AC-03 | Prove the result is generic and not benchmark-derived | shipment-status fixture with no benchmark vocabulary | lifecycle regression | passed |
| AC-04 | Document retrieval/selection != satisfaction != projection permission | documentation review | canonical and implementation docs | passed |

## Negative assertions

- no ContextProjector call for an unresolved required Need;
- no ContextView, ExecutionContextEnvelope or executor call;
- no StageOutcome or Transition;
- no benchmark control or runtime behavior change.

## Open questions

none

## Implementation notes

The measured run is evidence for the investigation, not a source of runtime
policy. The regression uses generic shipment-status evidence and asserts the
existing fail-closed path.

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

## Completion record

- final status: complete — measured behavior classified as correct fail-closed behavior
- merged PR: pending
- residual risks: none within issue scope; richer upstream Need derivation remains outside this investigation
- focused lifecycle integration: `29 passed`
- full suite: `1140 passed, 2 skipped`
- branch coverage: `85.09%` (`1140 passed, 2 skipped`)
- `git diff --check`, Ruff, mypy, build and repository guidance: passed
- Architecture Guardian: `PASS`
