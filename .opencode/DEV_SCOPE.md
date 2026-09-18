# OpenCode bounded development scope

This policy answers one question only:

> When may the repository OpenCode IMPLEMENT agent edit AgentsOrchNext?

It is development tooling policy. It does not define AgentsOrch product/runtime
executor semantics, lifecycle policy, a `CapabilityBinding`, or organization
policy. ADR 0026 remains authoritative for governed OpenCode execution launched
by AgentsOrch.

The decision is semantic, not path-based. A small edit to a high-authority
contract can be higher risk than a large isolated adapter or test change.

## Eligibility result

Before the first edit, classify the task as exactly one of:

- `DIRECT` — OpenCode may implement the scoped task after ordinary repository
  discovery proportional to the change.
- `PRECHECKED` — OpenCode may implement only after a separate
  `agentsorch-discover` / `agentsorch-precheck` handoff is available and
  reports no blocker for the proposed slice.
- `REVIEW_ONLY` — OpenCode must not implement the change. It may perform
  discovery, PRECHECK and AUDIT, then hand the implementation to an explicitly
  selected stronger implementation path or a human.

When uncertain between two classes, choose the more restrictive class.

## DIRECT

Good OpenCode implementation work is bounded and derives behavior from existing
contracts rather than defining new authority. Typical examples:

- documentation and repository-development tooling;
- deterministic tests for already-defined behavior;
- benchmark, experiment and evidence harness changes that do not alter product
  semantics;
- CI, lint, packaging and developer scripts;
- isolated bug fixes with a reproducible failure and an existing expected
  contract;
- internal refactors that preserve public/persisted semantics;
- adapters, providers or integrations implementing an already accepted contract
  without inventing new lifecycle/domain semantics;
- mechanical cleanup, formatting or narrow typing fixes with no semantic drift.

DIRECT does not waive normal issue scope, tests, negative assertions or AUDIT.

## PRECHECKED

Use this class for product/runtime code where the task is well specified and can
reuse current canonical contracts without changing their meaning.

Examples include:

- implementing a previously accepted ADR slice behind an existing interface;
- adding a new concrete executor/provider implementation behind a stable
  executor/provider contract;
- extending an existing feature with explicit ACs when no persisted/public
  schema, authority rule or lifecycle transition meaning changes;
- a localized runtime bug fix whose expected semantics are already established
  by canonical docs and tests.

Before IMPLEMENT starts, the handoff must identify:

1. exact canonical symbols and owner files;
2. current consumer/runtime boundaries;
3. relevant loader/schema/bootstrap paths;
4. existing tests and minimum AC -> test(s) -> evidence/file proof;
5. invariants and negative side effects to protect;
6. explicit confirmation that none of the REVIEW_ONLY semantics below are being
   created or evolved.

If PRECHECK finds ambiguity about authority or contract evolution, reclassify the
task as REVIEW_ONLY.

## REVIEW_ONLY

OpenCode is read-only for tasks that create, redefine or materially evolve
governance authority or cross-cutting product semantics, including:

- canonical domain primitives or their ownership;
- public/persisted contract or schema version semantics;
- lifecycle stage, gate, approval, outcome or transition meaning;
- artifact authority, canonical-state promotion or approval semantics;
- Demand/Run/Execution authority boundaries;
- persistence, event, replay or concurrency semantics;
- security, sandbox, permission or capability-authority boundaries;
- ContextNeed, ContextView, Resolver, Projection or authority/currentness
  semantics;
- organization-wide lifecycle or executor-selection policy;
- migrations or compatibility decisions with irreversible persisted impact;
- cross-repository architectural decisions where the TechnicalChangeSet or
  contract boundary is not already approved;
- any task whose canonical owner is missing, contradictory or still being
  designed.

For these tasks OpenCode may still be useful for:

`discover -> precheck -> audit`

but it must not self-authorize IMPLEMENT.

## Required eligibility report

At the beginning of `agentsorch-implement`, before editing, state:

```text
OpenCode implementation eligibility: DIRECT | PRECHECKED | REVIEW_ONLY
Reason:
Authoritative contracts:
Expected semantic changes:
Required handoff/evidence:
```

For `PRECHECKED`, identify the discovery/precheck evidence being consumed.

For `REVIEW_ONLY`, stop before edits and return the smallest useful handoff for
the implementation path that follows.

## Model policy

This file intentionally does not name or pin a model/provider.

Use OpenCode's developer-local model selection. Stronger reasoning/tool-calling
models are appropriate for discovery, PRECHECK and high-risk AUDIT; cheaper or
local models are appropriate for mechanical DIRECT work when they can reliably
follow the repository harness.

Model capability never changes a REVIEW_ONLY task into an implementation task.
