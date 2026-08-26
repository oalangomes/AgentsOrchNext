# Exec plan — Repository indexing evolution 10.2.5: corpus purpose and source origin

status: implemented — validation pending

## Problem

`knowledge_type=documentation` is not enough to explain why a document belongs to a repository corpus or how it was produced. Treating all Markdown or all generated material as equivalent creates retrieval and governance ambiguity, while hardcoding repository identities would make the indexer non-portable.

## Scope

Add backend-neutral canonical `corpus_purpose` and `source_origin` facts, resolved from generic repository-local policy. No repository identity is encoded in the core.

## Canonical values

`corpus_purpose`:

- `source-code`
- `engineering-docs`
- `product-docs`
- `mixed`
- `unknown`

`source_origin`:

- `authored`
- `generated`
- `runtime`
- `mirrored`
- `unknown`

Without explicit policy both values are `unknown`; the indexer does not infer purpose, origin, authority, freshness, or trust from repository names.

## Repository policy

`.agentsorch/indexing.yaml` version 1 gains an optional backward-compatible `corpus` section with defaults and first-match path rules for purpose and origin.

Example:

```yaml
version: 1
corpus:
  default_purpose: mixed
  default_origin: authored
  purpose:
    - pattern: "src/**"
      value: source-code
    - pattern: "docs/**"
      value: engineering-docs
  origin:
    - pattern: "docs/runtime/**"
      value: runtime
    - pattern: "docs/generated-reference.md"
      value: generated
```

The resolved corpus policy is part of `RepositoryIndexConfig`, so policy changes participate in the existing indexing fingerprint.

## Selection boundary

`source_origin=generated` is descriptive metadata, not an automatic exclusion. Selection remains an independent policy concern under `selection.include` and `selection.exclude`.

Existing default path exclusions are unchanged in this slice. In particular, the broad default `generated` path exclusion is not relaxed here; assessing generated/cache/source duplication and whether selected generated knowledge should be re-enabled belongs to the separate generated/cache/source-duplication gap.

## Contract

The new facts are canonical `KnowledgeDocument` fields and therefore bump `INDEXING_CONTRACT_VERSION` from 12 to 13.

Solr projection remains version 2. `corpus_purpose` and `source_origin` are persisted losslessly through the existing `canonical_payload`; no dedicated Solr fields, filters, boosts, or ranking behavior are introduced.

Legacy canonical payloads that do not contain the new fields hydrate both as `unknown`.

## Invariants

- no repository-specific hardcoding;
- no purpose/origin guessing from repository identity;
- no authority/freshness/trust inference;
- no automatic ranking boost or penalty;
- no automatic exclusion caused by `source_origin`;
- policy values and rule shapes fail closed;
- current selection defaults remain unchanged;
- Solr projection stays 2.

## Validation

Regression coverage proves:

- missing policy leaves purpose and origin as `unknown`;
- repository-local path rules assign purpose/origin deterministically;
- `generated` origin remains indexable when the path is otherwise selected;
- selection exclusion remains independent from origin;
- invalid values fail closed;
- corpus policy changes the indexing fingerprint;
- Solr canonical-payload round-trip preserves the fields;
- legacy canonical payloads hydrate as `unknown`;
- indexing contract is 13 while Solr projection remains 2.

Full multi-repository/local Solr corpus validation remains a separate integration gate.
