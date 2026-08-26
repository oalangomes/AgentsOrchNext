# Issue #77 — final Architecture Guardian AUDIT

Date: 2026-08-26  
Audited head: `8679383594c194f931a68a6003a46fd942d6b750`  
Mode: final issue-level governance audit after P8 measurement  
Verdict: **PASS**

## Scope reviewed

- issue #77 acceptance criteria and frozen scope;
- ADR 0009, ADR 0027 and the canonical repository-indexing, Solr-search,
  ContextNeed and Context Resolution contracts;
- P1–P7 implementation, tests and committed validation evidence;
- the frozen Projection v2 baseline and comparable Projection v3 P8 artifacts;
- query-plan inputs, projected records, matched channels, candidate ordering,
  coverage diagnostics and the known false-positive
  `medicationReportController.js`;
- the boundary with issue #3, Context Resolution V2.

The raw P8 artifacts were hash-verified against
`evidence-manifest.json`. Corpus, Tier A and Benchmark 006 were not rerun. The
audit made no production, ranking, query-mapping, budget, ground-truth,
validator or coverage-rule change.

## Invariants checked

| Invariant | Result | Evidence |
|---|---|---|
| AG-02/AG-03 — canonical governance and original-source authority remain outside the projection | PASS | Projection v3 is a deterministic, reconstructible view with preserved `canonical_payload`; Solr does not decide satisfaction. |
| AG-04 — architectural separation | PASS | Compiler, query mapping, provider retrieval and Resolver coverage remain separate; issue #77 did not modify Context Resolution or lifecycle code. |
| AG-09/AG-10 — provider results are evidence and executor output is not governance | PASS | P8 ran executor-free and `executor_called=false`; provider capability remains evidence consumed by the Resolver. |
| AG-11/AG-12 — resolved views are derived and compatibility is explicit | PASS | Projection version/fingerprint validation, lossless hydration, atomic activation and rollback evidence passed in P1/P6/P7. |
| AG-15/AG-16 — no benchmark or repository-specific shortcut | PASS | Production diff contains no NeuroTrack, medication, Benchmark 006 or ground-truth rule; ranking fixtures and channel mappings are generic. |
| AG-17/AG-19 — diagnostics remain bounded and operational evidence cannot silently become authority | PASS | Matched-channel diagnostics are bounded; metadata does not fabricate canonical facts or satisfaction. |
| AG-20 — tests prove the architecture boundary | PASS | Neutral projection, analyzer, query-channel, structural-ranking, round-trip, migration and negative tests, together with the phase evidence map, cover AC-01–AC-20; P7 corpus evidence remains green. |

## P8 limitation classification

P8 remains objectively red: both arms returned Recall@80 1/3,
implementation retrieval `FAIL`, tests retrieval `PASS` and false coverage 1.
The correct service/controller/test ranks changed from 91/183/51 to
102/194/56, while the known false positive moved from rank 8 to rank 1 after
gaining the legitimate v3 documentation channel. These changes are material,
but they do not reveal a Projection v3 contract defect.

The frozen query plan supplied the new snake_case exact anchor
`get_medication_history`. That identifier does not exist in the indexed
repository. The correct controller and the false-positive controller both
carry the canonical JavaScript symbol `getUsageHistory`; Projection v3 exposes
that symbol and their other canonical evidence without inventing an alias or a
ground-truth preference. Because the query does not carry a repository-native
identifier/reference signal that distinguishes the desired reuse path, the
expected sources match only broad content/path evidence. The false candidate's
real medication-history JSDoc correctly activates the documentation channel.

Coverage then accepts the false candidate through
`protected_concepts_covered` plus provider-classified implementation capability
despite the missing exact structural anchor, so no targeted resolution pass is
requested. This behavior predates issue #77 and is owned by Resolver/query-plan
semantics. Correcting it inside Projection v3 would require inventing a naming
alias, architectural preference or satisfaction rule at the storage/retrieval
layer, violating the frozen scope and genericity constraints.

Remaining ownership is therefore **ContextNeed / Context Resolution V2**,
tracked by issue #3, with lifecycle semantics contributing to derivation of the
needed architectural signals. Benchmark 006 must be rerun E2E after that work;
its current red result is not a reason to weaken its controls.

## Findings

No residual issue #77 finding.

## Missing regression proof

None for the Projection v3 delivery. Issue #3 must add proof for Need-driven
query derivation, unresolved required-Need behavior and satisfaction/targeted
resolution, then rerun Benchmark 006 E2E.

## Scope drift

None. The issue #77 branch did not implement ContextNeed/lifecycle semantics,
change the existing query planner, add domain-specific rules, tune after P8 or
alter benchmark controls.

## Minimal next action

Merge and close issue #77 with the P8 target explicitly preserved as **NOT
ACHIEVED**. Continue the remaining work under issue #3 and rerun Benchmark 006
E2E only after that dependency is implemented and independently audited.
