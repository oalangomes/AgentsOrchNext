# Exec plan — Repository indexing evolution 8.1: Git-backed source

status: implemented, awaiting validation
branch: feat/repository-indexing-evolution
owner: implementation

## Goal

Allow canonical repository indexing from Git remotes without requiring a developer checkout, while preserving the existing source → policy → indexer → projection architecture and the Git history needed by incremental discovery.

## Architecture

```text
Git remote
   ↓
GitRepositorySourceProvider
   ↓
persistent bare mirror cache
   ↓ fetch --prune
exact ref → commit SHA
   ↓
temporary detached worktree
   ↓
MaterializedRepository
   ↓
existing repository policy/runtime/indexer
   ↓
existing Solr projection lifecycle
```

`RepositoryIndexer` remains unaware of GitHub, authentication, clone/fetch, mirror storage or temporary worktrees.

## Contract

- provider id is `git`;
- orchestration manifests use `source.url` for Git sources and keep `source.path` for `local-workspace`;
- repository identity can be explicit or derived from common Git remote URL shapes;
- full bare mirrors are cached under `~/.agentsorch/repositories/git` by default;
- `AGENTSORCH_REPOSITORY_CACHE` overrides the repository-cache root;
- each materialization fetches/prunes the cached mirror before resolving the requested branch/revision;
- exact commit SHA is resolved before indexing and exposed as `MaterializedRepository.revision`;
- indexing runs in a detached temporary worktree and the worktree is removed after the source context closes;
- the mirror preserves historical commits so Part 2 can diff the previous indexed SHA against the current SHA without forcing a shallow-clone full scan;
- explicit `revision` pins an older commit even after the remote branch advances;
- Git runs non-interactively with `GIT_TERMINAL_PROMPT=0`;
- authentication is ambient Git authentication (credential helper, SSH agent, injected runtime environment); HTTP credentials are rejected when embedded in the manifest URL;
- source references do not expose the remote URL or credentials; they use `git:<repository>@<sha>`;
- the Part 8 scheduler registers the Git provider by default and otherwise keeps the same failure-isolation and collection scheduling behavior;
- no Solr schema, projection-version or indexing-contract bump is introduced because acquisition does not change canonical corpus semantics for the same repository revision/policy.

## Example

```yaml
version: 1
max_concurrency: 4

purposes:
  neurotrack:
    projection:
      backend: solr
      collection: agentsorch-neurotrack

repositories:
  - name: neurotrack-api
    purpose: neurotrack
    repository: oalangomes/neurotrack-api
    branch: main
    source:
      provider: git
      url: https://github.com/oalangomes/neurotrack-api.git
```

For private repositories, the URL remains credential-free. The executing environment must already be able to run the equivalent Git fetch using its credential helper or SSH agent.

## Validation gate

8.1 is accepted only after proving:

1. focused Git-source and orchestration regression tests pass;
2. Ruff passes on new/modified source and tests;
3. strict mypy passes on new/modified source modules;
4. first materialization creates one mirror and an exact temporary worktree;
5. a later remote commit reuses the same mirror and preserves the previous commit for Git delta;
6. a pinned historical revision materializes the requested old commit after the branch advances;
7. a real GitHub repository can be orchestrated with `--dry-run` using the ambient Git authentication;
8. repeated dry-run reuses the cached mirror and leaves the Solr snapshot unchanged.
