# Architecture Guardian — Repository Knowledge Part 10.1/10.2

- mode: `AUDIT`
- status: `PASS`
- reviewed at: `2026-08-21`
- rules checked: `AG-03`, `AG-04`, `AG-09`, `AG-12`, `AG-16`, `AG-19`, `AG-20`

## Authority read

- `AGENTS.md`
- `CODEX_RULES.md`
- `docs/document-authority.md`
- closest `src/`, `tests/` and `docs/` subtree instructions
- `docs/exec-plans/repository-indexing-evolution-10.1-10.2-js-identifier-hardening.md`
- `skills/agentsorch-architecture-guardian/SKILL.md`
- `skills/agentsorch-architecture-guardian/references/architecture-invariants.md`

## Affected primitives and boundaries

- `RepositoryIndexResult` carries a non-serialized, backend-neutral lexical
  observation sidecar during projection.
- `KnowledgeDocument` and `KnowledgeEvidence` retain their canonical shapes.
- `RepositoryIndexer` remains backend-neutral; Solr consumes the transient
  observation explicitly at the projection boundary.
- JS/TS structural spans reuse full-source lexical observations; Python masks an
  unsafe tokenization frontier through EOF.
- Solr remains a rebuildable projection with indexing contract `9` and
  projection version `2`.

## Audit findings

No architecture finding was identified.

| Rule | Result | Evidence |
|---|---|---|
| AG-03 | PASS | Malformed Python and ambiguous/overlapping source cases fail closed; no unsafe state is persisted as canonical evidence. |
| AG-04 | PASS | Full-source masking, span termination and Solr mapping are separated; the mapper receives an explicit sidecar rather than semantic metadata. |
| AG-09 | PASS | Required source/chunk/provenance fields remain present; full corpus capture found zero malformed canonical payloads or checksums. |
| AG-12 | PASS | Rebuild and incremental paths share `RepositoryIndexResult`; no second indexing path or benchmark shortcut was introduced. |
| AG-16 | PASS | New regressions cover metadata absence, multiline spans, ownership, malformed Python and full-source Solr projection. |
| AG-19 | PASS | The repository indexer has no Solr import/reference; only the backend adapter consumes projection observations. |
| AG-20 | PASS | No user-approval or governance semantic was introduced or collapsed by this indexing-only slice. |

## Explicit boundary checks

1. Metadata remains operational: all 32,088 inspected documents used only
   `chunk_discriminator`, `chunk_strategy`, `source_checksum`,
   `source_size_bytes` and `symbol_extractor`.
2. Evidence remains first-class at `canonical_payload.evidence`; neither
   `metadata.evidence` nor `metadata.lexical_identifiers` was observed.
3. Solr remains rebuildable projection; both collections bootstrapped at
   projection version `2`, and successful snapshots are `ready`.
4. `RepositoryIndexer` contains no dependency on Solr.
5. No second indexing path was introduced; full and incremental stores consume
   the same result sidecar.
6. No Part 10.3 field, schema, ranking or query change is present.
7. Language coverage gaps are inventory observations only; no repository-name,
   benchmark or Dart special case entered production code.

## Missing regression proof

None for the approved Part 10.1/10.2 findings. Complete JavaScript grammar and
ambiguous regex parsing remain explicit non-goals without a parser. Two external
repositories exposed partially overlapping source spans and were rejected
fail-closed; those observations are retained as follow-up evidence rather than
silently weakening the overlap invariant.

## Scope drift

None. Part 10.3, CommonJS enrichment, destructuring and new language support were
not implemented.

## Required next action

None before this commit. External repository coverage and partial-span overlap
observations may be triaged in future bounded slices.

## Decision-log entries

- Keep lexical identifiers transient in `RepositoryIndexResult` and exclude the
  sidecar from canonical serialization.
- Preserve fail-closed behavior when full-source lexical proof is unavailable.
- Record external rebuild failures without relaxing scanner or overlap safety.

## Explicit uncertainties

- Lightweight JS regex recognition proves only the deterministic contexts
  covered by regression tests; it is not a complete grammar.
- Coverage observations do not establish that every unindexed extension should
  become a supported language.
