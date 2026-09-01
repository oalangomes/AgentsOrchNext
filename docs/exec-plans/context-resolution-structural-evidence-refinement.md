# Exec plan — Context Resolution structural evidence and refinement rounds

status: active
issue: #3 residual architectural defects
pr: pending
owner: Codex

## Goal

Finish the generic Context Resolution V2 defects exposed after B2/B2.2 by
preserving provider-neutral structural evidence, evaluating observed query
branches with explicit grouping semantics, interpreting a targeted pass as one
request-wide refinement round, and keeping refinement live inside the existing
request/provider hard candidate caps.

## Authority and required reading

- issue #3 and the active user handoff;
- `docs/document-authority.md`;
- `docs/adr/0007-solr-knowledge-provider.md`;
- `docs/adr/0008-governed-state-and-context.md`;
- `docs/adr/0027-canonical-lexical-evidence.md`;
- `docs/adr/0030-optional-neo4j-relationship-graph-provider.md`;
- `docs/context-resolution.md`;
- `docs/context-provider-development.md`;
- `docs/exec-plans/issue-3-context-resolution-v2.md`;
- `docs/exec-plans/context-resolution-need-aware-budget-b2.md`;
- Architecture Guardian invariants `AG-02`, `AG-03`, `AG-04`, `AG-09`,
  `AG-10`, `AG-13`, `AG-16`, `AG-17`, and `AG-20`.

## Boundary

### Starts with

`codex/issue-3-internal-inference` at merge commit
`c5ba223a81d464b8399a6cec2d553b1058211fab`, containing B2/B2.1/B2.2 and
current `origin/main`. P6 observes only `EvidenceCandidate.metadata["symbols"]`,
flat plans aggregate independent observations conjunctively, the global pass
counter is consumed per Need, and initial opportunities may consume all hard
candidate capacity.

### Ends with

The same Resolver and Knowledge Search boundary carry typed structural
observations, relationships, query-match evidence and bounded diagnostics;
persisted v2 query plans describe alternative/conjunctive signal groups;
targeted passes are request-wide rounds; and a deterministic staged allocator
keeps follow-up possible without changing hard candidate caps. Legacy plans,
disabled follow-up and replay remain compatible and effect-free.

## Non-goals / forbidden expansion

- no Benchmark 006, NeuroTrack, corpus or ground-truth change or execution;
- no provider boost, Solr ranking, `min_alignment_score`, K or candidate-cap
  change;
- no fixed candidate reservation or benchmark-derived allocation split;
- no Neo4j implementation, Cypher, Graph DB dependency or ADR 0030 delivery;
- no lifecycle derivation of `requested_identifiers` inside the Resolver;
- no relationship/navigation evidence promoted automatically to satisfaction;
- no weakening of canonical-source self-grounding rejection;
- no new context engine or Resolver-to-Solr coupling.

## Frozen decisions

- `EvidenceCandidate` remains the universal provider output.
- Structural observations, relationships, query matches and backend-native
  diagnostics remain distinct responsibilities.
- ADR 0027 canonical Repository Knowledge is the source of source-proven lexical
  facts; backend projection fields are transport, not a new source of truth.
- `ContextQueryPlan` v1 remains readable with its historical flat semantics.
  Explicit grouping is a v2 contract because v1 cannot represent it losslessly.
- Plan-level groups are alternative branches; signals inside a group declare
  `all` or `any` combination explicitly. Legacy plans do not receive invented
  groups during read.
- `max_targeted_passes=N` means at most N request-wide refinement rounds. Each
  eligible unresolved Need may receive at most one attempt in each round.
- Observed/planning/inference/candidate/provider budgets remain cumulative for
  the request; no Need or round resets them.
- `max_candidates_per_provider=80`, `max_candidates=100` and
  `min_alignment_score=0.45` remain unchanged.
- `requested_identifiers` ownership remains lifecycle/ContextNeed derivation;
  planner consumes it, Resolver/provider do not invent it.

## Progressive/staged candidate strategy

When typed follow-up is enabled and at least one refinement round is configured,
initial retrieval receives a deterministic **stage window** rather than the
entire hard residual. For a hard limit `H` and `R` configured refinement rounds,
the initial stage window is `ceil(H / (R + 1))`; the same calculation is applied
independently to the request cap and each provider cap. This is an equal
opportunity across configured stages, not a fixed candidate reservation.

The existing need-aware allocator divides only that initial window among
eligible Needs. It accounts actual admitted candidates, so unused opportunity is
released immediately to other initial Needs and remains available to refinement.
After initial work, each refinement round may use the complete residual hard
capacity. `_ResolutionBudget` remains the sole admission ledger and never
resets. Telemetry records the derived window, used/released capacity, hard
residual, round/Need opportunities and the precise exhaustion reason.

This strategy is provider-neutral because it uses only configured hard limits,
configured round count and eligible Need weights. It contains no backend,
knowledge type, repository, rank or benchmark constant.

## Affected contracts / files

- `src/agentsorch/context/resolution.py`;
- `src/agentsorch/context/query/strategies.py` and durability readers where
  grouping is persisted;
- `src/agentsorch/knowledge/search.py`;
- `src/agentsorch/knowledge/backends/solr.py`;
- `src/agentsorch/knowledge/backends/local_semantic.py` only for neutral
  contract parity, without changing retrieval behavior;
- `docs/schemas/v2/context-query-plan.schema.json` and schema indexes;
- semantic regression modules under `tests/`;
- `docs/context-resolution.md`, `docs/context-provider-development.md`, and
  `docs/current-status.md` only for implemented/proven behavior.

## Risks and failure modes

- projection fields become authority instead of transport from canonical facts;
- paths/imports/dependencies/relationships are flattened into exact identifiers;
- query-match evidence or diagnostics silently satisfies a Need;
- an observation loses canonical `source_ref`, allowing sibling-chunk
  self-grounding;
- alternative branches still dilute one another or conjunctive groups become
  accidental ORs;
- v1 plans are silently upcast with semantics they never recorded;
- one Need consumes multiple rounds before another Need receives the same round;
- initial and refinement ledgers reset or hard caps are exceeded;
- staged windows prevent bootstrap retrieval when follow-up is disabled;
- replay invokes planner, allocator or provider work.

## Acceptance evidence

| AC | Behavior to prove | Test(s) | Evidence/file | Status |
|---|---|---|---|---|
| AC-01 | symbol observation remains usable | semantic structural-evidence regression | `tests/test_structural_evidence_contracts.py` | passed |
| AC-02 | canonical non-symbol identifier becomes an observed repository signal | lexical observation regression | `tests/test_structural_evidence_contracts.py` | passed |
| AC-03 | comments/documentation prose never becomes structural identifier evidence | canonical lexical mapping negative test | `tests/test_structural_evidence_contracts.py` | passed |
| AC-04 | arbitrary metadata cannot manufacture strong observations | provider metadata negative test | `tests/test_structural_evidence_contracts.py` + P6 | passed |
| AC-05 | observation preserves canonical source, slice, revision/checksum and provenance | round-trip/mapping test | `tests/test_structural_evidence_contracts.py` | passed |
| AC-06 | same canonical source cannot self-ground | candidate x Need regression | `tests/test_context_resolution_issue03.py` + P6 | passed |
| AC-07 | sibling chunks of one canonical source remain non-independent | sibling-chunk regression | `tests/test_context_resolution_issue03.py` | passed |
| AC-08 | source A observation may lead to independent source B | independent-source regression | `tests/test_context_resolution_issue03.py` | passed |
| AC-09 | relationships remain distinct from observations | contract round-trip test | `tests/test_structural_evidence_contracts.py` | passed |
| AC-10 | navigation relationship alone cannot satisfy a Need | satisfaction negative test | `tests/test_requirement_satisfaction.py` | passed |
| AC-11 | Resolver policy contains no Solr field vocabulary | source-boundary assertion | `tests/test_structural_evidence_contracts.py` | passed |
| AC-12 | query-match evidence explains structural match without authority | match-evidence regression | `tests/test_structural_evidence_contracts.py` | passed |
| AC-13 | compatible backend swap preserves semantic evidence contract | backend replacement test | `tests/test_knowledge_search.py` | passed |
| AC-14 | alternative observed branches do not dilute a strong branch | grouped alignment test | `tests/test_query_signal_group_alignment.py` | passed |
| AC-15 | conjunctive group requires coherent joint support | grouped alignment negative test | `tests/test_query_signal_group_alignment.py` | passed |
| AC-16 | persisted/replayed plans preserve grouping deterministically | v1/v2 schema, durability and replay tests | group alignment + P6 replay suites | passed |
| AC-17 | one configured pass refines multiple unresolved Needs in one round | multi-Need follow-up test | `tests/test_issue03_p6_evidence_followup.py` | passed |
| AC-18 | observation/planning/inference limits remain request-global | cumulative-bound tests | `tests/test_issue03_p6_evidence_followup.py` | passed |
| AC-19 | staged allocation leaves a follow-up opportunity under hard caps | staged allocator test | `tests/test_issue03_p6_evidence_followup.py` | passed |
| AC-20 | provider hard candidate cap remains exact | cap-bound test | P5/P6 budget suites | passed |
| AC-21 | request hard candidate cap remains exact | cap-bound test | P5/P6 budget suites | passed |
| AC-22 | no budget reset occurs across Needs or rounds | cumulative ledger test | P5/P6 budget suites | passed |
| AC-23 | disabled follow-up preserves bootstrap compatibility | compatibility regression | bootstrap + P5 suites | passed |
| AC-24 | false-coverage and self-grounding regressions remain green | focused existing suites | P5/P6 tests | passed |
| AC-25 | replay performs zero provider/planner/inference/allocator effects | replay spy regression | P6 durability/replay suite | passed |
| AC-26 | repository-relative targets canonicalize from the origin source | relative/current/multi-level/separator regressions | `tests/test_repository_relationship_navigation.py` | passed |
| AC-27 | invalid/escaping targets fail closed without provider effects | negative navigation regressions | `tests/test_repository_relationship_navigation.py` | passed |
| AC-28 | repository navigation remains depth/node/cycle/policy bounded | traversal boundary regressions | `tests/test_repository_relationship_navigation.py` | passed |
| AC-29 | navigation recovers evidence without granting Need satisfaction | satisfaction/provenance regression | `tests/test_repository_relationship_navigation.py` | passed |
| AC-30 | repository/revision/path scope crosses a neutral capable-provider boundary | provider and backend contract regressions | `tests/test_knowledge_search.py`, `tests/test_local_semantic.py`, `tests/test_solr_query_channels.py` | passed |
| AC-31 | providers without capability are not invoked and native budgets do not reset | capability/budget negative regressions | `tests/test_repository_relationship_navigation.py`, `tests/test_context_resolution_issue03.py` | passed |

## Negative assertions

- no provider/planner/inference call after invalid or unpersisted plan;
- no query match, diagnostics or navigation edge grants authority/satisfaction;
- no same-source or sibling-slice independent grounding;
- no Solr field name in Resolver observation/alignment policy;
- no candidate/provider/request budget increase or reset;
- no v1 semantic upcast and no replay side effect;
- no benchmark/domain vocabulary in core or architectural regressions.

## Open questions

none

## Implementation notes

Architecture Guardian PRECHECK verdict: `PASS WITH CONCERNS`. Four MAJOR risks
must be closed by explicit contracts/tests: provider-boundary semantic loss,
lossless query grouping/versioning, request-wide round scheduling, and staged
initial capacity. Same-source rejection is a blocking invariant throughout.

Implementation closed all four concerns. The staged allocator was additionally
reviewed against large first-Need responses: refinement residual is soft-shared
inside each request-wide round, and observation capacity is accounted per round
across Needs rather than per Need.

Repository-relative relationship navigation adds an explicit
`RepositorySourceReference` and `repository_source` provider mode rather than
overloading external `ContextReference`/`detect_references()`. Canonicalization,
authorization, revision/path validation, traversal bounds, causal provenance
and audit remain Resolver-owned. LocalSemantic and Solr consume the same exact
repository-path scope; neither relationship association nor exact retrieval
grants requirement satisfaction.

## Validation

```bash
git diff --check
.venv/bin/ruff check src tests
.venv/bin/mypy src/agentsorch
.venv/bin/pytest -q --ignore=tests/test_benchmark_006.py
.venv/bin/pytest --cov=agentsorch --cov-branch --cov-report=term -q \
  --ignore=tests/test_benchmark_006.py
.venv/bin/python -m build
.venv/bin/python scripts/verify_repository_guidance.py
```

Benchmark 006 is explicitly excluded.

## Completion record

- final status: complete; 1,123 passed, 2 skipped, branch coverage 84.99%
- commits: local implementation commit recorded in the final handoff
- Architecture Guardian REVIEW: PASS; no remaining findings
- Benchmark 006: NOT RUN
- residual risks: the controlled benchmark remains the next offline validation;
  no benchmark result is claimed by this implementation record
