# Repository Knowledge Part 10 — local corpus artifacts

> **Status: superseded pending a fresh corpus run.**
>
> The first multi-repository run was valuable because it exposed two real
> TypeScript/TSX structural-span defects and a stale-snapshot accounting flaw.
> Its persisted JSON/log artifacts are retained as historical evidence, but its
> aggregate `32,088` document count and `zero findings` statement are **not**
> authority for the current branch. Run `scripts/part10_local_validation/run.sh`
> again after pulling the latest branch to replace this directory with a clean,
> current-run-only evidence set.

The corrected harness stages every intermediate artifact outside the repository
workspace under `/tmp` and publishes only final bounded evidence here. This path
is also excluded by `.agentsorch/indexing.yaml`, preventing validation evidence
from becoming input to the AgentsOrchNext repository corpus.

On the next run:

- only forced rebuilds that succeed and produce a matching `ready` projection-v2
  snapshot count as current validation evidence;
- stale snapshots left behind by failed rebuilds are reported separately and do
  not contribute documents or representative samples;
- documentation-first repositories such as `docsNeurotrackAPP` are labeled
  `documentation-corpus` and measured independently from code quality;
- Markdown remains supported repository knowledge and is **not** globally
  excluded;
- documents-per-source-path metrics are emitted globally and by knowledge type;
- coverage gaps such as Dart remain observations, not automatic Part 10 defects.

The directory intentionally contains bounded samples rather than a full copy of
the Solr corpus.
