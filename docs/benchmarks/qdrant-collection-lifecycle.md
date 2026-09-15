# Qdrant benchmark collection lifecycle

Qdrant benchmark collections are scoped by two deterministic identities:

- the configured collection prefix, such as `agentsorch-vector` or an ablation-specific prefix;
- the repository-derived alias owned by that prefix.

Concrete generations that belong to another repository, another benchmark prefix, or an unrelated collection are not part of the cleanup scope.

## Inspect

Always inspect the exact scope first:

```bash
python -m agentsorch.qdrant_cli \
  --collection agentsorch-vector \
  collections \
  --repository oalangomes/NeuroTrack_MS
```

The result separates:

- the active collection referenced by the repository alias;
- all collections owned by the selected prefix/repository scope;
- orphaned generations eligible for cleanup.

## Dry-run cleanup

`cleanup` is non-destructive by default:

```bash
python -m agentsorch.qdrant_cli \
  --collection agentsorch-vector \
  cleanup \
  --repository oalangomes/NeuroTrack_MS
```

The command reports `planned_deletions` and performs no DELETE requests.

## Apply cleanup

Deletion requires the explicit `--apply` flag:

```bash
python -m agentsorch.qdrant_cli \
  --collection agentsorch-vector \
  cleanup \
  --repository oalangomes/NeuroTrack_MS \
  --apply
```

The store rechecks the active alias before each deletion. A generation that becomes active during cleanup is not deleted.

Cleanup is idempotent: rerunning it after all orphaned generations are removed produces an empty deletion set.

## Ablation and alternate benchmark prefixes

Ablation runs use their own collection prefixes and must be inspected/cleaned under those prefixes explicitly. Cleanup does not cross from `agentsorch-vector` into `agentsorch-vector-ablation-*` or any other prefix.

This lifecycle tooling does not change Benchmark 006 retrieval configuration, corpus controls, Ground Truth, Projection v3, embedding identity, RRF, Resolver or P6 semantics. Evidence artifacts are persisted outside Qdrant collection lifetime and remain the scientific record.
