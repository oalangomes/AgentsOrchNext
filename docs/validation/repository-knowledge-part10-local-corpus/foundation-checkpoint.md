# Repository Knowledge Part 10 — foundation checkpoint

Status: **ready for pull-request review**  
Recorded: **2026-08-24**  
Scope: **Part 10.1 / 10.2 repository-knowledge foundation**

This checkpoint records the validated boundary that is intended to merge before
SAP Commerce domain specialization and before Part 10.3 / Evidence Projection v3.
It does **not** claim that Projection v2 retrieval is sufficient; Benchmark 006 is
kept as an explicit baseline for the next projection phase.

## Frozen architectural boundary

- canonical indexing contract: `21`
- Solr projection version: `2`
- `KnowledgeDocument` remains backend-neutral
- `KnowledgeEvidence` remains first-class canonical semantic evidence
- `metadata` remains operational chunk/extractor metadata only
- Solr remains a rebuildable projection of canonical repository knowledge
- document ingestion remains opt-in and separate from text-source policy
- Part 10.3 ranking/schema/evidence-projection changes remain out of this merge
- SAP Commerce specialization must consume canonical typed evidence rather than
  introduce SAP-specific semantic fields in operational metadata

## Full repository corpus gate

The current bounded corpus catalog contains 35 repositories.

- catalog repositories: `35`
- materialized for E2E: `34`
- `CURRENT_RUN_VALIDATED`: `33`
- `EXPECTED_SAFETY_REJECTION`: `1`
- `EMPTY_NO_CORPUS`: `1`
- materialization failures: `0`
- unexpected rebuild failures: `0`
- current invalid snapshots: `0`
- current validated documents: `45,558`
- stale snapshot documents counted as current: `0`
- representative samples: `329`
- objective violation occurrences: `0`
- `final_gate_ready`: `true`

Persisted collection totals for the run:

- `agentsorch-knowledge`: `29,435`
- `agentsorch-neurotrack`: `16,123`

The Sheffield corpus remains an intentional safety stress case. Its scan stops on
`max_files`, leaves unvisited sources explicit, and is classified
`EXPECTED_SAFETY_REJECTION` instead of accepting a partial snapshot.

Coverage diagnostics were normalized against the canonical safe-scan source-kind
rules. The prior false positives for dotfiles, `Dockerfile`, and `Makefile` were
removed without rebuilding the corpus. Remaining read-without-persisted-path
observations are diagnostic only and do not block the gate.

The real `NeuroTrack_Integrations` corpus now includes `.mts` as TypeScript; the
repository moved from 317 to 319 persisted documents and `.mts` disappeared from
`source_kinds_not_included`. `.cts` is covered by the same configured TypeScript
module-extension path and synthetic regression tests.

## Deep persistence and safety gates

### Solr integration

The explicit Solr integration test suite passed against a live Solr instance.

### Same-revision rebuild → sync determinism

After a rebuild on the same workspace/revision/collection, the following corpora
produced a no-op incremental sync with zero added/updated/deleted documents:

| repository | unchanged | noop |
| --- | ---: | --- |
| `oalangomes/AgentsOrchNext` | 4,422 | `true` |
| `oalangomes/NeuroTrack_MS` | 9,620 | `true` |
| `oalangomes/neurotrack-app` | 1,868 | `true` |
| `oalangomes/Scripts-Sinistros` | 926 | `true` |
| `oalangomes/open-notebook` | 4,832 | `true` |

`neurotrack-app` had one dirty submodule path (`tools/flutter`) in the local
working tree. It was re-evaluated but produced no canonical document mutation.

### XLSX ingestion and removal safety

An opt-in document corpus proved the following end to end through Solr:

1. a valid XLSX produced one persisted `repository_document`;
2. a real committed XLSX removal forced a safe full scan and deleted exactly one
   persisted document;
3. restoring the valid XLSX re-added exactly one document;
4. replacing the file with invalid XLSX bytes caused `unsafe_snapshot` with
   `document:invalid_document`, `removal_detection_complete=false`, and
   `scan_traversal_complete=true`;
5. the previous valid Solr snapshot and its one persisted document were preserved.

This proves that an unreadable document is not interpreted as a removed document.

### PDF ingestion

A two-page textual PDF produced two persisted documents, one per textual page.
During the same healthy observation the previously preserved XLSX evidence was
legitimately removed, leaving a ready snapshot with `document_count=2`.

Scanned/image-only and encrypted PDF cases remain fail-closed by design; OCR is
not part of this foundation.

## Benchmark 006 — Projection v2 baseline

Benchmark 006 was executed against `oalangomes/NeuroTrack_MS` at the pinned
baseline with the Solr backend and candidate budget `80`.

The run intentionally remains a **known failing retrieval baseline**:

- process exit: `1`
- ground-truth recall at 80: `0.3333333333333333`
- implementation retrieval: `FAIL`
- tests retrieval: `PASS`
- false coverage: `1`
- executor called: `false`
- selected canonical GitHub issues: `1385`, `1386`, `1387`
- contamination: none
- false slice conflicts: `0`

The implementation requirement was incorrectly satisfied by
`src/modules/medicationReport/controllers/medicationReportController.js` while the
allowed implementation sources under `medicationUsage` were not returned in the
final candidate set. Because false coverage is part of the benchmark governance
checks, this run must **not** be represented as retrieval/governance PASS.

This checkpoint keeps that failure unchanged instead of tuning Projection v2 to
make the benchmark green. The baseline will be rerun after Part 10.3 / Evidence
Projection v3 and SAP Commerce domain work so the architectural effect can be
measured without overfitting this delivery.

## Merge boundary

This pull request is intended to merge the repository-knowledge foundation only.
After merge, subsequent work should branch from the frozen foundation:

```text
main (Part 10.1/10.2 foundation)
  |
  +-- Part 10.3 / Evidence Projection v3
  |
  +-- SAP Commerce repository knowledge specialization
```

Projection v3 must remain generic. SAP-specific extractors and knowledge packs may
produce richer canonical typed evidence, but must not make the canonical contract
or Solr projection SAP-specific.

## Remaining pull-request gates

Before merge:

- GitHub Actions / repository CI must be green for the final PR head;
- the final Architecture Guardian audit must be performed against the final PR
  head and may then replace `READY_FOR_FINAL_AUDIT` with `PASS`.

The 35-repository corpus does not need to be rebuilt solely because this markdown
checkpoint was added; `docs/validation/**` is excluded from AgentsOrchNext's own
repository indexing input.
