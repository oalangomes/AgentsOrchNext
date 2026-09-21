---
description: Implement one eligible scoped AgentsOrchNext task
agent: agentsorch-implement
---

Implement only this scoped repository task:

$ARGUMENTS

Before classification or discovery, resolve any explicit GitHub issue/PR reference to the exact remote task and stop with `TASK_RESOLUTION_BLOCKED` if it cannot be read. Do not infer task content from branch names or repository-local `issue-*` files.

Consume the resolved task plus any authoritative ADR, exec plan, PRECHECK report
or technical handoff as the implementation contract. Do not reopen frozen
architecture merely because another implementation is possible.

Before editing, classify the resolved task with `.opencode/DEV_SCOPE.md` and
satisfy the Implementation Eligibility Gate plus the Contract Discovery Gate.
Continue for `DIRECT` or eligible `PRECHECKED` work, including
architecture-sensitive work whose semantics were already frozen upstream. Stop
without editing for `REVIEW_ONLY` when a material design decision still remains.

Implement the scoped behavior, make local engineering decisions only within the
frozen semantics, reuse current canonical contracts, avoid parallel domain types
and avoid Python module/package shadowing. Maintain
`AC -> test(s) -> evidence/file` proof, run repository validation, and finish
with the Architecture Guardian REVIEW/AUDIT before claiming completion.
