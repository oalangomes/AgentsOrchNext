# Exec plan — Repository indexing evolution 9.4.1: canonical evidence payload cleanup

status: validated
branch: feat/repository-indexing-evolution
owner: implementation
date: 2026-08-20

## Goal

Normalize canonical `KnowledgeDocument` serialization so typed repository evidence is stored exactly once while preserving backward-compatible hydration of payloads written before evidence became a first-class field.

Part 9.4 established the semantic contract for typed framework behavior. End-to-end inspection of a real NeuroTrack document persisted in Solr exposed a serialization inefficiency: the same `KnowledgeEvidence` mapping was present both as top-level `evidence` and as `metadata.evidence` inside `canonical_payload`.

This delivery removes that duplicate shadow from newly produced documents without changing repository semantics, search fields, Solr schema, ranking or projection version.

## Canonical target

New documents use:

```text
KnowledgeDocument
├── evidence                  ← canonical semantic evidence
└── metadata                  ← operational chunk/extractor metadata only
    ├── chunk_discriminator
    ├── chunk_strategy
    ├── source_checksum
    ├── source_size_bytes
    └── symbol_extractor
```

The canonical payload therefore has one semantic evidence tree:

```json
{
  "evidence": {
    "symbol": {},
    "structure": {},
    "behavior": {},
    "relations": {}
  },
  "metadata": {
    "chunk_discriminator": "...",
    "chunk_strategy": "source-symbol",
    "source_checksum": "sha256:...",
    "source_size_bytes": 19629,
    "symbol_extractor": "JavaScriptTypeScriptStructuralExtractor"
  }
}
```

## Compatibility contract

Backward compatibility is intentionally preserved.

Hydration order is:

```text
payload.evidence present?
        │
        ├── yes → hydrate first-class KnowledgeEvidence
        │
        └── no  → fallback to metadata.evidence
                         ↓
                    legacy payload
```

`KnowledgeDocument` also normalizes a legacy `metadata.evidence` shadow after hydration so old payloads do not propagate the duplicate representation when reserialized.

No facts are invented during migration. Missing evidence remains missing.

## Versioning

This is a canonical indexing-contract change because an unchanged repository revision now produces a different canonical payload.

```text
INDEXING_CONTRACT_VERSION: 7 → 8
SOLR_PROJECTION_VERSION:    2 → 2
```

Solr projection version remains `2` because:

- Solr fields are unchanged;
- collection schema is unchanged;
- query and ranking behavior are unchanged;
- only `canonical_payload` normalization changes.

## Acceptance evidence

| AC | Required proof | Result |
|---|---|---|
| 9.4.1-01 | New canonical document contains top-level `evidence` | passed |
| 9.4.1-02 | New canonical document does not contain `metadata.evidence` | passed |
| 9.4.1-03 | Typed imports/references/calls survive normalized serialization | passed |
| 9.4.1-04 | Legacy `metadata.evidence` remains hydratable | covered by compatibility implementation/focused gates |
| 9.4.1-05 | Contract v8 forces safe rebuild at unchanged Git revision | passed |
| 9.4.1-06 | Solr projection remains v2 | passed |
| 9.4.1-07 | Real Solr read-back preserves normalized evidence | passed |
| 9.4.1-08 | Corpus cardinality and checksum remain unchanged | passed |
| 9.4.1-09 | Focused tests/static gates remain green | reported passed |

## Validation evidence recorded

### In-memory canonical payload — passed

Real NeuroTrack `getById` document:

```text
has_top_level_evidence: True
has_metadata_evidence: False
payload_bytes: 5842
OK: canonical evidence normalized
```

The same document before cleanup measured:

```text
current_bytes: 9671
clean_bytes: 5842
saved_bytes: 3829
reduction_pct: 39.59
```

The `39.59%` figure is specific to this evidence-rich document and must not be extrapolated blindly to the entire corpus. It nevertheless proves the duplicate representation had material storage, transport and parsing cost.

### Contract v8 dry-run — passed

The real NeuroTrack repository remained at revision:

```text
74ce3244956a65baed61f1dae6f498cb2be4f3b7
```

The dry-run selected:

```text
mode: full_rebuild
noop: false
reason: indexing_contract_changed
added: 7163
updated: 0
deleted: 0
unchanged: 0
replace_repository: true
resulting_document_count: 7163
```

The dry-run snapshot still displayed the previously persisted v7 fingerprint because dry-run is intentionally non-mutating. The subsequent real rebuild persisted the new contract-v8 fingerprint.

### Real Solr rebuild — passed

Observed on 2026-08-20:

```text
real: 2m44.450s
mode: full_rebuild
reason: indexing_contract_changed
added: 7163
updated: 0
deleted: 0
unchanged: 0
indexing_duration_ms: 149106
duration_ms: 146031
```

Persisted snapshot:

```text
repository: oalangomes/NeuroTrack_MS
revision: 74ce3244956a65baed61f1dae6f498cb2be4f3b7
document_count: 7163
corpus_checksum: e0020cd3cce03eaaae87f0ec2e31366786493812e789c51870ac88d14d19d628
indexing_fingerprint: sha256:854c2a88eaa998f88335d428c8e3303bc5691c585c1946714987ae4ac99be7f2
projection_version: 2
status: ready
```

The corpus checksum and cardinality remained stable, proving this delivery changed canonical representation rather than repository knowledge identity/content.

### Real Solr read-back — passed

The persisted `getById` document was queried directly from Solr and its stored `canonical_payload` decoded.

Observed assertions:

```text
projection_version: 2
source_checksum_len: 71
canonical_payload_bytes: 5842
top_level_evidence: True
metadata_evidence: False
references: 3
calls: 4

PART 9.4.1 REAL SOLR PAYLOAD VALIDATED
```

This proves the normalized semantic evidence survived the complete path:

```text
source
  ↓
RepositoryIndexer
  ↓
KnowledgeDocument / contract v8
  ↓
SolrDocumentMapper
  ↓
Solr persistence
  ↓
direct Solr read-back
  ↓
normalized canonical_payload
```

### Checksum integrity — passed

A temporary display/rendering ambiguity initially made `source_checksum` appear as only `sha256`. Direct local and persisted-value length checks proved the real value remained the complete canonical checksum:

```text
prefix: sha256:
digest_len: 64
total_len: 71
```

No checksum defect existed and no checksum correction was required.

### Focused gates — passed

The focused tests and static gates run for the mapper/contract cleanup were reported green. Exact individual test counts are intentionally not reconstructed because only the successful gate result was retained in the validation exchange.

## Performance note

The canonical repository extraction itself remains only a few seconds on NeuroTrack. The real full-rebuild wall time is approximately `2m44s` for `7163` documents and is dominated by the complete Solr persistence/validation lifecycle rather than semantic extraction.

This is not treated as a blocker for Part 9.4.1 because full rebuild is exceptional and the normal unchanged/incremental lifecycle remains distinct. The measurement is retained as a baseline for larger future corpora, especially SAP Commerce repositories.

## Explicit non-goals

- new repository evidence semantics;
- route-to-handler inference;
- SAP Commerce semantic extraction;
- Graph/Neo4j projection;
- new Solr fields or schema changes;
- ranking/query changes;
- Solr full-rebuild optimization;
- Kafka/event-driven indexing transport.

## Validation conclusion

Part 9.4.1 is validated.

Canonical evidence is now first-class and single-copy for newly produced documents, legacy payloads remain readable, contract v8 safely invalidates the previous canonical representation, Solr projection v2 remains stable, and direct Solr read-back proves no loss of typed relation evidence.
