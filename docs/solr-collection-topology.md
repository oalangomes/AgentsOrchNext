# Solr collection topology by purpose

AgentsOrch uses Solr collections as operational or knowledge-domain boundaries, not as repository boundaries.

## Default topology

| Purpose | Collection | Notes |
| --- | --- | --- |
| Shared repository knowledge | `agentsorch-knowledge` | Default collection. Multiple repositories coexist and are isolated logically by repository identity, branch, revision and snapshot metadata. |
| CI / integration validation | `agentsorch-ci` | Disposable validation projection used by CI. It must not share state with the normal development knowledge projection. |
| Future specialized domains | configurable | Separate collections are appropriate when schema lifecycle, retention, security, ownership or query behavior materially differ. |

A repository does **not** require its own collection. Repository identity remains a structural filter inside a collection.

## Configuration contract

The collection is selected with `SOLR_COLLECTION` or the provider `backend_settings.collection` value.

The root `compose.yaml` uses the same contract and defaults to `agentsorch-knowledge`:

```bash
# normal local knowledge projection
SOLR_COLLECTION=agentsorch-knowledge docker compose up -d --wait

# isolated CI-style projection
SOLR_PORT=18983 SOLR_COLLECTION=agentsorch-ci docker compose up -d --wait
```

The CLI reads the same collection selection:

```bash
SOLR_COLLECTION=agentsorch-ci agentsorch-solr bootstrap
```

## Boundary rule

Create a separate collection for a **purpose or operational boundary**, not merely because the source repository changes.

Good reasons to separate include:

- CI versus persistent development/runtime knowledge;
- materially different schema/configset lifecycle;
- independent retention or rebuild policy;
- security or tenancy isolation;
- specialized query/ranking behavior;
- separate operational ownership or SLOs.

The default multi-repository knowledge collection remains the preferred model when those boundaries do not exist.
