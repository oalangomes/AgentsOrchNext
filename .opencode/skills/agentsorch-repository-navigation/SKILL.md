---
name: agentsorch-repository-navigation
description: Navigate AgentsOrchNext with targeted semantic and structural tools before broad file reads.
compatibility: OpenCode development harness for AgentsOrchNext only.
---

# AgentsOrch repository navigation

Use the narrowest tool that answers the question.

## Preferred order

1. **Serena** for exact symbols, definitions, references and semantic navigation.
2. **Graphify** for architecture, dependency paths, communities and blast radius when a current graph is available.
3. **ast-grep** for structural code patterns.
4. **ripgrep / grep** for literal lookup.
5. Read source files only after the candidate area is narrowed.

Treat source files and canonical repository docs as final evidence.

## Serena

When the Serena MCP is available:

- activate the current repository/project if it is not already active;
- use symbol/reference queries before scanning entire modules;
- retrieve only the bodies needed to prove the current claim;
- prefer references/callers when estimating impact.

The project-level OpenCode config starts Serena with `--project-from-cwd`.
If Serena is unavailable, do not block the task; fall back to repository tools.

## Graphify

When `graphify-out/graph.json` exists and is current, prefer targeted queries such as:

```bash
graphify query "What depends on <symbol>?"
graphify query "What is the path between <A> and <B>?"
```

Do not treat a stale graph as stronger evidence than source.

## Scope discipline

Avoid broad recursive reads when a symbol/reference/graph query can identify the
relevant files first. Do not infer current architecture solely from old docs,
historical implementations or graph output when canonical/current source says
otherwise.
