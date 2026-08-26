# Solr Repository Knowledge — human usage guide

This guide is for a person who wants to **run, inspect and use** the AgentsOrch
Repository Knowledge Solr backend without first understanding its internal
projection, ranking or snapshot implementation.

For the detailed technical contract, see
[`solr-knowledge-search.md`](solr-knowledge-search.md).

## What this feature is

AgentsOrch can index a repository into a local Solr collection and use that
projection as a persistent knowledge-search backend.

The practical flow is:

```text
repository
   ↓
AgentsOrch Repository Indexer
   ↓
canonical repository knowledge
   ↓
Solr Projection v3
   ↓
searchable Solr collection
   ↓
EvidenceCandidate[]
   ↓
Context Resolution
```

Solr is **not** the source of truth. The repository and canonical
`KnowledgeDocument` / `KnowledgeEvidence` model remain authoritative. Solr is a
rebuildable search projection.

That distinction matters operationally:

- it is safe to rebuild the projection from the repository;
- search scores are relevance signals, not architectural truth;
- Solr does not decide whether a ContextNeed is satisfied;
- lifecycle, authority and requirement satisfaction remain outside Solr.

## When to use Solr

Use the Solr backend when you want:

- persistent repository knowledge between runs;
- bounded lexical + structural search over a larger codebase;
- exact identifier and symbol retrieval;
- path, technical-role, route, import/dependency and relationship signals;
- typed documentation recall;
- revision-aware searches against an explicitly validated repository snapshot;
- diagnostics explaining which channels matched a candidate.

The default Context Resolution provider is still `local-semantic`. Solr is an
explicitly selected provider.

## Five-minute local setup

### 1. Install the project

From the AgentsOrchNext repository:

```bash
python3 -m pip install -e '.[dev]'
```

### 2. Start Solr

```bash
docker compose up -d --wait
```

The local Compose setup uses the pinned Solr image and the versioned configset
under `infra/solr/configset`.

### 3. Verify health and schema

```bash
agentsorch-solr health
agentsorch-solr bootstrap
```

`bootstrap` verifies that the collection exists and that its schema is
compatible with the current projection contract.

### 4. Index a repository

```bash
agentsorch-solr index \
  --workspace /path/to/repository \
  --repository owner/repository
```

`index` is safe for normal use: it performs an incremental synchronization when
a compatible previous snapshot exists and automatically uses a full rebuild
when no safe reusable state exists.

### 5. Search it

```bash
REVISION="$(git -C /path/to/repository rev-parse HEAD)"

agentsorch-solr search 'order history' \
  --repository owner/repository \
  --revision "$REVISION" \
  --limit 20
```

Search is revision-aware. AgentsOrch validates the requested revision against
the active repository snapshot before returning knowledge.

## The commands you will normally use

| Command | Human meaning | Typical use |
|---|---|---|
| `health` | Is the Solr collection reachable? | First check when Solr looks unavailable. |
| `bootstrap` | Is the collection/schema compatible? | After startup or configset changes. |
| `status` | What does AgentsOrch think about this repository and its current snapshot? | Before sync/rebuild or when revision state is unclear. |
| `inspect` | What is persisted and how is the repository knowledge distributed? | Human inspection and troubleshooting. |
| `dry-run` | What would indexing change without writing anything? | Safest preview before a meaningful sync. |
| `index` | Synchronize incrementally, rebuilding when required. | Normal day-to-day indexing. |
| `sync` | Alias for incremental indexing. | Same operational intent as `index`. |
| `rebuild` | Recreate the repository projection from canonical source. | Projection/schema migration or explicit recovery. |
| `search` | Search the active revision-aware snapshot. | Manual retrieval/debugging. |
| `reset` | Delete a repository projection, or all local projections when explicitly requested. | Local recovery/cleanup only. |
| `orchestrate` | Run a declarative multi-repository indexing manifest. | Managing a configured repository corpus. |

## Recommended human workflow

For one repository, the safest routine is:

```text
start Solr
   ↓
health/bootstrap
   ↓
status
   ↓
dry-run when you want to inspect the planned mutation
   ↓
index/sync
   ↓
inspect
   ↓
search using the current repository revision
```

Example:

```bash
REPO=/home/me/projects/example
REPOSITORY=owner/example
REVISION="$(git -C "$REPO" rev-parse HEAD)"

agentsorch-solr status \
  --workspace "$REPO" \
  --repository "$REPOSITORY"

agentsorch-solr dry-run \
  --workspace "$REPO" \
  --repository "$REPOSITORY"

agentsorch-solr index \
  --workspace "$REPO" \
  --repository "$REPOSITORY"

agentsorch-solr inspect \
  --workspace "$REPO" \
  --repository "$REPOSITORY"

agentsorch-solr search 'authentication policy' \
  --repository "$REPOSITORY" \
  --revision "$REVISION" \
  --limit 20
```

## Searching effectively

### Plain semantic search

```bash
agentsorch-solr search 'medication history' \
  --repository owner/repository \
  --revision "$REVISION" \
  --limit 20
```

This is useful when you know the concept but not the exact implementation name.

### Add a known exact identifier

```bash
agentsorch-solr search 'medication history' \
  --exact getUsageHistory \
  --repository owner/repository \
  --revision "$REVISION" \
  --limit 20
```

Exact terms can use identifier/symbol channels and are stronger than broad
semantic similarity when the identifier actually exists in the repository.

### Add a weak hint

```bash
agentsorch-solr search 'medication history' \
  --hint controller \
  --repository owner/repository \
  --revision "$REVISION" \
  --limit 20
```

Hints refine retrieval but are intentionally weaker than exact structural
evidence.

### Restrict by knowledge type

```bash
agentsorch-solr search 'medication history' \
  --repository owner/repository \
  --revision "$REVISION" \
  --knowledge-type code \
  --knowledge-type tests \
  --limit 20
```

Use knowledge-type filters when you genuinely want to constrain the returned
corpus. Do not use filters as a substitute for a good ContextNeed or query plan.

## Understanding a result as a human

A result can match through multiple channels, for example:

```text
content
exact identifier
symbol
path
technical role
route
import/dependency
relation target
documentation
```

The most useful mental model is:

```text
strong structural match
    > broad semantic similarity
```

but only when the query actually carries a structural signal that exists in the
repository.

A result being ranked first does **not** mean:

- it is the canonical architecture source;
- it satisfies the ContextNeed;
- it is safe to implement from that file alone;
- it outranks an authoritative source in governance terms.

Those decisions belong to Context Resolution and lifecycle governance.

## Why the revision is required

Each indexed repository has an active snapshot associated with a concrete
repository revision.

The search command therefore requires:

```text
repository + revision
```

If the working repository moves to a newer commit after indexing, a search with
the new revision can fail with `snapshot_revision_mismatch`.

That is expected safety behavior.

Fix it by synchronizing the repository:

```bash
agentsorch-solr sync \
  --workspace /path/to/repository \
  --repository owner/repository
```

Then search again using the current revision.

Do **not** bypass the mismatch by pretending that an older snapshot represents a
newer source revision.

## `index` vs `sync` vs `rebuild`

### Use `index` or `sync` normally

```bash
agentsorch-solr index --workspace ./repo --repository owner/repo
```

AgentsOrch compares the canonical corpus with the previous persisted state and
writes only the safe delta when possible.

### Use `rebuild` deliberately

```bash
agentsorch-solr rebuild --workspace ./repo --repository owner/repo
```

Use it when:

- the projection contract changed;
- a compatible previous snapshot does not exist;
- you intentionally want to regenerate the complete projection;
- troubleshooting proves that a full local reprojection is the correct action.

A rebuild is not a manual ranking reset. It reconstructs the search projection
from the canonical repository knowledge.

## Inspect before deleting anything

When state looks suspicious, prefer:

```bash
agentsorch-solr status --workspace ./repo --repository owner/repo
agentsorch-solr inspect --workspace ./repo --repository owner/repo
agentsorch-solr dry-run --workspace ./repo --repository owner/repo
```

before using `reset`.

To reset one local repository projection:

```bash
agentsorch-solr reset --repository owner/repository
```

To remove every local repository projection:

```bash
agentsorch-solr reset --all-repositories
```

To also remove the Docker volume:

```bash
docker compose down --volumes
```

`--all-repositories` and `down --volumes` are destructive to the local Solr
projection. They do not delete repository source code, but they do discard the
persisted search projection and require re-indexing.

## Using Solr through Context Resolution

To use the builtin Solr provider instead of relying on the default
`local-semantic` provider, select `solr-knowledge` declaratively:

```yaml
context_resolution:
  providers:
    - solr-knowledge

context_providers:
  solr-knowledge:
    adapter: knowledge-search
    enabled: true
    settings:
      backend: solr
      backend_settings:
        url: http://localhost:8983/solr
        collection: agentsorch-knowledge
        timeout_seconds: 10
```

The builtin provider already carries the default Projection v3 field and signal
weights. Override those settings only when you have an independently justified
configuration need.

There is no automatic fallback from Solr to LocalSemantic. A Solr failure stays
visible so that the runtime does not silently change retrieval semantics.

## Multiple repositories

For a configured corpus, use the declarative orchestration command rather than
writing shell loops around individual repositories:

```bash
agentsorch-solr orchestrate --manifest path/to/manifest.yaml --dry-run
agentsorch-solr orchestrate --manifest path/to/manifest.yaml
```

The manifest owns repository targets, purpose/collection mapping and bounded
concurrency. `--dry-run` plans the corpus operation without Solr writes.

## Common failures and what to do

| Error/category | What it usually means | Human action |
|---|---|---|
| `unavailable` / `timeout` | Solr cannot be reached in time. | Run `docker compose ps`, `agentsorch-solr health`, then inspect Solr logs. |
| `collection_missing` | The configured collection is not available. | Wait for Compose health or verify collection/configuration. |
| `schema_mismatch` | Local Solr schema/projection contract is incompatible. | Recreate the local projection/configset state; after configset changes a fresh volume may be appropriate. |
| `snapshot_missing` | No active repository snapshot exists. | Index or rebuild the repository. |
| `snapshot_revision_mismatch` | Search revision differs from the active snapshot. | Sync/re-index the current repository revision. |
| `index_stale` | Persisted projection is not current/compatible. | Inspect status and run the required sync/rebuild path. |
| `empty_index` | No usable knowledge records are available. | Confirm repository/index policy and index the repository. |
| `unsafe_snapshot` | Traversal/removal detection was incomplete, so AgentsOrch refused to publish a potentially destructive snapshot. | Fix the source/materialization problem. Do not bypass the safety check. |
| `index_update_failure` | Mutation/commit/validation failed. | Inspect the error and Solr logs; the lifecycle is designed to preserve/restore the previous valid state. |
| `not_found` | The index is valid but the query has no matches. | Improve the query/Need; do not treat it as an infrastructure failure. |

Useful infrastructure commands:

```bash
docker compose ps
docker compose logs solr
agentsorch-solr health
agentsorch-solr bootstrap
```

## Operational rules worth remembering

1. **Repository source remains the truth.** Solr is disposable and rebuildable.
2. **Use the real repository revision.** Revision mismatch is a safety feature.
3. **Prefer `status` / `inspect` / `dry-run` before destructive recovery.**
4. **Use `index`/`sync` for normal updates.** Reserve explicit rebuild/reset for justified cases.
5. **Do not edit Solr records manually to create semantic truth.** Derived fields are projection data.
6. **Do not interpret Solr score as authority or requirement satisfaction.**
7. **Do not tune weights around one benchmark/repository.** Query quality and ContextNeed semantics belong to their own architectural layers.
8. **Do not weaken `unsafe_snapshot`, revision or projection guards to make an operation succeed.** Fix the source of the incompatibility instead.

## What is intentionally not solved here

The Solr backend does not try to answer every context problem by itself.

In particular, it does not own:

- ContextNeed derivation;
- lifecycle semantics;
- authority/trust policy;
- final RequirementSatisfaction;
- repository-specific business/domain aliases;
- Graph/GraphRAG semantics;
- model/executor routing.

Projection v3 gives those layers richer, explainable repository evidence. It
does not replace them.

## Deeper references

Use this guide for normal human operation. Go deeper only when needed:

- [`solr-knowledge-search.md`](solr-knowledge-search.md) — backend, projection,
  ranking, diagnostics and safety contract;
- [`repository-indexing.md`](repository-indexing.md) — canonical repository
  indexing model;
- [`solr-collection-topology.md`](solr-collection-topology.md) — collection and
  topology choices;
- [`adr/0007-solr-knowledge-provider.md`](adr/0007-solr-knowledge-provider.md) —
  architectural decision for the Solr knowledge provider;
- [`adr/0027-canonical-lexical-evidence.md`](adr/0027-canonical-lexical-evidence.md)
  — canonical lexical evidence boundary.

## Short version

For normal local use:

```bash
docker compose up -d --wait
agentsorch-solr health
agentsorch-solr bootstrap
agentsorch-solr index --workspace /path/to/repo --repository owner/repo
REVISION="$(git -C /path/to/repo rev-parse HEAD)"
agentsorch-solr search 'what you need to know' \
  --repository owner/repo \
  --revision "$REVISION" \
  --limit 20
```

When something looks wrong:

```bash
agentsorch-solr status --workspace /path/to/repo --repository owner/repo
agentsorch-solr inspect --workspace /path/to/repo --repository owner/repo
agentsorch-solr dry-run --workspace /path/to/repo --repository owner/repo
```

That is the intended human operational surface. The rest of the architecture
exists to keep those operations safe, deterministic and governed.
