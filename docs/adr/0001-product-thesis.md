# ADR 0001: Product Thesis

## Status

Superseded by ADR 0009 (`0009-governed-engineering-lifecycle-product-thesis.md`).

This ADR is preserved as historical record of the initial local-first product thesis.

## Implementation

Complete for the local-first product loop. CLI, UX interpretation, planning,
typed context, coder execution, gates and audit are exercised end-to-end.

## Context

The previous AgentsOrch prototype proved valuable platform ideas, but grew into
too many responsibilities at once: runtime, Hub, quick install, packs, exports,
skills, docs, bootstrap, adoption, and multiple orchestration styles.

The next repository needs a smaller thesis.

## Decision

AgentsOrch is a UX-first control plane that routes human requests to governed
agent and coder executions.

The core product loop is:

```text
human request
  -> UX interpretation
  -> flow selection
  -> typed context packs
  -> coder/agent execution
  -> audit and result
```

The UX Agent owns intent interpretation and user-facing explanation. It does
not own policy. Policy remains declarative and versioned.

## Consequences

- The MVP starts with a single-repo flow.
- Hub compatibility is designed into contracts but not implemented first.
- Coder adapters are first-class because execution through Codex, Claude,
  Gemini, or other CLIs is central to the product.
- Context generation is deterministic where possible and script-backed.
- Multi-agent planning is supported, but must remain explicit and inspectable.

## Explicit Non-Goals

- Port the entire previous repository.
- Make every legacy feature available on day one.
- Hide planning decisions inside one large agent prompt.
- Use a single giant context dump for all agents.
