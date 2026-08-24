# Repository corpus policy

Repository corpus semantics are generic AgentsOrchNext capabilities. They are not hardcoded for any repository identity.

`KnowledgeDocument` carries two independent canonical facts:

- `corpus_purpose`: why the source belongs to the knowledge corpus;
- `source_origin`: how the source was produced or obtained.

## Canonical values

`corpus_purpose` supports:

- `source-code`
- `engineering-docs`
- `product-docs`
- `mixed`
- `unknown`

`source_origin` supports:

- `authored`
- `generated`
- `runtime`
- `mirrored`
- `unknown`

The zero-configuration default for both is `unknown`. AgentsOrchNext does not infer these values from repository names and does not treat a path such as `docs/` as authoritative by itself.

## Repository-local configuration

A repository may declare its semantics through `.agentsorch/indexing.yaml`:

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

Rules use first-match precedence. Invalid values or malformed rules fail closed when policy is loaded.

## Purpose, origin, and selection are separate

Declaring:

```yaml
corpus:
  origin:
    - pattern: "docs/reference.md"
      value: generated
```

does **not** exclude `docs/reference.md`. `generated` is a source-origin fact, not a quality or trust judgment.

Selection remains explicit:

```yaml
selection:
  exclude:
    - "docs/runtime/**"
```

Existing global safety/default exclusions remain in force and repository-local policy can only add exclusions. The separate generated/cache/source-duplication evolution is responsible for refining broad generated-output hygiene; this contract does not silently re-enable currently excluded paths.

## Non-goals

Corpus purpose and source origin do not imply:

- authority;
- freshness;
- approval;
- trust;
- ranking priority;
- retrieval capability.

Those concerns belong to later governance/retrieval layers.

## Persistence

Purpose and origin are part of canonical `KnowledgeDocument` and therefore participate in canonical change detection and the indexing fingerprint.

They are stored losslessly inside the existing Solr `canonical_payload`. Solr projection version remains `2`; dedicated searchable fields and ranking behavior are intentionally deferred.
