# Architecture Guardian — Issue #77 Phase 8 PRECHECK

Date: 2026-08-26

## Verdict

`PASS WITH CONCERNS` for a measurement-only Projection v2 × v3 comparison.

## Scope reviewed

The permitted path is the frozen Benchmark 006 repository and Demand through
canonical Repository Knowledge, the selected Solr projection arm, bounded Solr
retrieval diagnostics, Resolver coverage evaluation, ContextView projection and
the dry-run executor boundary. The only experimental variable may be Solr
Projection v2 versus v3.

No production contract or runtime behavior is authorized to change.

## Affected contracts and runtime stages

- canonical `KnowledgeDocument` / `KnowledgeEvidence` input;
- rebuildable Solr Projection v2 or v3 record;
- bounded `EvidenceCandidate[]` ordering and matched-channel diagnostics;
- Resolver-owned requirement satisfaction and false coverage;
- bounded ContextView;
- executor boundary, which must remain uncalled.

## Invariants checked

- AG-09 — bounded, deterministic and diagnosable retrieval;
- AG-10 — coverage must not bypass relevance;
- AG-11 — projection loss remains visible;
- AG-13 — the dry-run must not repeat or introduce executor effects;
- AG-15 — benchmark ground truth remains offline-only;
- AG-16 — benchmark evidence must not become product hints;
- AG-19 — measurement tooling stays outside product semantics;
- AG-20 — no silent contract evolution.

## Invariants at risk

- treating the diagnostic window of 200 as a candidate-budget increase over 80;
- allowing Projection v3 to use different Demand, query mapping, ranking,
  ground truth, validator or coverage semantics from v2;
- interpreting provider score or channel presence as authority or satisfaction;
- hiding `medicationReportController.js` by weakening false-coverage checks;
- calling an executor during what must remain a retrieval/context measurement;
- responding to a miss with repository-, domain- or benchmark-specific rules.

## Likely failure modes

1. the arm still points at Projection v2 and produces a mislabeled comparison;
2. v3 admits more high-scoring noise without moving expected sources inside K=80;
3. richer documentation or structural channels strengthen the known false positive;
4. a false satisfaction prevents the Resolver from attempting targeted retrieval;
5. the measurement target is missed and implementation work leaks into P8.

## Minimum regression proof required

1. same NeuroTrack revision, Demand, K=80, query mapping, ranking configuration,
   ground truth, validator and diagnostic window in both arms;
2. ready snapshots identify Projection v2 and v3 explicitly;
3. raw candidate ordering, ranks, matched channels, coverage and result artifacts
   are retained for both runs;
4. all three expected sources and `medicationReportController.js` are inspected;
5. `executor_called=false`, no contamination and no lost coverage are recorded;
6. pre/post hashes prove production code and benchmark controls are unchanged.

## Explicit non-expansion

Do not tune ranking, change query mapping, raise candidate budget, alter ground
truth or validator semantics, weaken false coverage, add domain/repository rules,
close issue #77, or perform any post-measurement implementation iteration.

