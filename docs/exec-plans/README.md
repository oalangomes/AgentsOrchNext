# Execution plans for repository development

Exec plans are versioned development coordination artifacts for material issues/PRs. They help Codex and other coding agents resume work from a stable, reviewable handoff instead of reconstructing architectural intent from chat history.

They are **not normative product contracts**. Authority remains defined by `docs/document-authority.md`.

## When to create one

Create an exec plan when work is architectural, multi-step, spans multiple contracts, has meaningful negative invariants, or is likely to require multiple coding/review sessions.

Small isolated fixes do not need one.

## Lifecycle

1. Copy `TEMPLATE.md` to a descriptive file, for example `issue-40-slice-01.md`.
2. Mark it `status: active` while implementation/review is ongoing.
3. Keep decisions, affected contracts, forbidden scope and AC evidence current in the same PR/branch.
4. After merge, mark it `status: completed` and retain it as development history, or archive it in a future repository convention. Do not delete useful rationale merely because the issue closed.

## Required properties

An active plan must state:

- issue/PR scope;
- normative sources and their authority;
- exact start/end boundary;
- explicit non-goals;
- frozen decisions relevant to implementation;
- risks/failure modes;
- AC -> test -> evidence mapping;
- unresolved questions (or `none`);
- validation commands.

## Handoff rule

The next coding/review session should read, in order:

1. root/subtree `AGENTS.md`;
2. the issue;
3. this exec plan;
4. referenced normative contracts.

The plan must not copy entire architecture documents. Link/cite the authoritative files and record only task-specific implications.
