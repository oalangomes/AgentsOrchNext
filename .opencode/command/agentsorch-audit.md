---
description: Audit a diff against canonical architecture
agent: agentsorch-audit
---

Audit this scope without editing:

$ARGUMENTS

Reconstruct canonical ownership from the repository, inspect the diff and tests,
run safe validation when useful, and return the Architecture Guardian verdict.
Explicitly check duplicate canonical symbols, module/package shadowing, real
config-loader compatibility, placeholder tests, negative proof, replay/side
effects and unsupported IMPLEMENTED claims.
