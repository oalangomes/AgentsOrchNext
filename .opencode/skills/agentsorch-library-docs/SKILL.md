---
name: agentsorch-library-docs
description: Use Context7 for current third-party library and framework documentation without treating external docs as AgentsOrch architecture authority.
compatibility: OpenCode development harness for AgentsOrchNext only.
---

# AgentsOrch external library documentation

Use Context7 only when the task depends on current behavior, syntax or examples
from an external library/framework/tool.

Typical uses:

- Python package APIs;
- CLI/library integration syntax;
- framework configuration;
- version-sensitive examples;
- migration guidance for third-party dependencies.

## Context7 workflow

When the Context7 MCP is connected:

1. resolve the library/project identity when needed;
2. query only the specific documentation required by the task;
3. prefer version-specific material when version changes semantics;
4. carry the relevant external constraint back into the repository task;
5. verify the repository's actual installed/configured version before assuming
   the external docs apply.

## Authority boundary

Context7 is **not** authority for AgentsOrch domain/lifecycle semantics.

For questions such as:

- what `ExecutionContextEnvelope` means;
- who owns Artifact approval;
- lifecycle/gate/transition semantics;
- ContextNeed/Resolver/Projection authority;
- persistence/replay/security invariants;

use repository-owned canonical documentation and source.

External documentation can explain how a dependency works. It cannot redefine
how AgentsOrch should work.

## Fallback

If Context7 is unavailable, use repository-pinned dependency metadata and
official upstream documentation when external verification is actually required.
Do not invent version-sensitive APIs from memory.
