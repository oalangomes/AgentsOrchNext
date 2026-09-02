# Architecture Guardian REVIEW/AUDIT — Issue #104

Date: 2026-09-02

## Verdict

PASS

## Scope reviewed

Backend-neutral ownership of Projection v3 compilation, canonical hydration and
shared search semantics; Solr compatibility facades; separate Solr/OpenSearch
settings, transports, persistence lifecycles, query dialects and telemetry; new
contract tests, live architecture/status documentation and frozen Benchmark 006
reruns.

The traced runtime boundary was:

```text
repository source
  -> RepositoryIndexer / canonical KnowledgeDocument + KnowledgeEvidence
  -> backend-neutral Projection v3
  -> Solr or OpenSearch persistence/query dialect
  -> provider-neutral SearchResult evidence
  -> Context Resolver / P6 unchanged
```

## Invariants checked

- AG-02 — sources provide truth; providers normalize evidence;
- AG-03 — authority beats convenience;
- AG-04 — provenance is first-class;
- AG-09 — retrieval is bounded, deterministic where promised and diagnosable;
- AG-12 — Repository Knowledge remains repository-owned, not automatically trusted;
- AG-16 — benchmarks become general regressions, not product hints;
- AG-20 — explicit contract evolution prevents silent semantic drift.

## Findings

No remaining findings.

During review, moved private Solr helper/constants were found to need a broader
compatibility surface than the imports currently used by OpenSearch. The final
diff restores every moved historical helper/constant name as an alias or thin
wrapper to the neutral owner. No implementation was copied back into the Solr
backend.

## Evidence by invariant

| Invariant | Evidence | Result |
|---|---|---|
| AG-02 / AG-03 | `projection.py` remains a deterministic derived view of canonical `KnowledgeDocument`; `projection_semantics.py` emits provider evidence but contains no authority, satisfaction or Resolver decision | PASS |
| AG-04 | structural observations retain canonical source/chunk/revision/checksum provenance; query-match provenance is explicit and remains backend-distinct | PASS |
| AG-09 | original monotonic score envelope, query channels, candidate/output bounds and diagnostic truncation limits moved intact; full and benchmark suites pass | PASS |
| AG-12 | canonical payload and source provenance remain authoritative; Solr/OpenSearch records remain rebuildable and repository-source filtering stays collision-safe | PASS |
| AG-16 | runtime diff contains no Benchmark 006, NeuroTrack, issue or medication vocabulary; fixtures are behavior-named and neutral | PASS |
| AG-20 | version `3`, exact field set, canonical payload and frozen fingerprint are asserted; compatibility aliases preserve class identity and serialization shape | PASS |

## Missing regression proof

None for Issue #104. The contract suite, legacy focused suites, complete suite,
branch coverage and fresh frozen Benchmark 006 runs cover the changed ownership
boundary and the required negative assertions.

## Scope drift

None. No Resolver/P6, authority, satisfaction, provider ID, benchmark control,
ranking weight, threshold, budget, executor, lifecycle or persisted-contract
semantics changed.

## Minimal next action

Complete the final repository gates and hand off the uncommitted branch diff for
human review.
