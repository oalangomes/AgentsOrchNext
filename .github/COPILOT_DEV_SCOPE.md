# GitHub Copilot bounded development scope

This policy answers one question only:

> When may the repository GitHub Copilot development harness edit AgentsOrchNext?

It is **development tooling policy**. It does not define AgentsOrch product/runtime
executor semantics, lifecycle policy, a `CapabilityBinding`, an organization
policy, or the authority of any external coding tool.

This file is the Copilot executor-specific development capability policy. Shared
repository architecture and engineering rules remain owned by `AGENTS.md`,
`CODEX_RULES.md`, `docs/document-authority.md` and the canonical Architecture
Guardian. Other coding harnesses may have different eligibility profiles behind
the same shared repository rules.

The decision is semantic, not path-based. A small edit to a high-authority
contract can be higher risk than a large isolated adapter or test change.

## Eligibility result

Before the first edit, classify the task as exactly one of:

- `DIRECT` — Copilot may implement the scoped task after
  ordinary repository discovery proportional to the change.
- `PRECHECKED` — implementation may start only after a separate canonical
  discovery/PRECHECK handoff exists and reports no blocker for the proposed slice.
- `REVIEW_ONLY` — the Copilot harness must not implement the change. It may
  perform discovery, PRECHECK and AUDIT, then hand implementation to an
  explicitly selected stronger implementation path or a human.

When uncertain between two classes, choose the more restrictive class.

## DIRECT

Good DIRECT work is bounded and derives behavior from existing contracts rather
than defining new authority. Typical examples:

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

DIRECT does not waive issue scope, tests, negative assertions or AUDIT.

## PRECHECKED

Use this class for product/runtime code where the task is well specified and
the intended semantics are already frozen by an authoritative issue, accepted
ADR/decision, or equivalent explicit architecture handoff.

PRECHECKED may include a sensitive contract evolution when the coding harness is
only implementing an already-approved semantic decision rather than choosing the
meaning itself. In that case the handoff must freeze the new semantics,
compatibility/versioning behavior, negative invariants and experimental scope.

Examples include:

- implementing a previously accepted ADR slice behind an existing interface;
- adding a new concrete executor/provider implementation behind a stable
  executor/provider contract;
- extending an existing feature with explicit ACs and frozen semantics;
- a localized runtime bug fix whose expected semantics are already established
  by canonical docs and tests;
- implementing an explicitly approved persisted/public schema evolution when
  the version transition, compatibility guarantees and negative invariants are
  already decided and PRECHECK confirms there is no remaining design choice;
- implementing an explicitly approved ContextNeed/ContextView/Resolver/
  Projection semantic change when the architecture handoff defines the exact
  authority boundary and PRECHECK confirms the coder is not inventing policy.

Before IMPLEMENT starts, the handoff must identify:

1. exact canonical symbols and owner files;
2. current consumer/runtime boundaries;
3. relevant loader/schema/bootstrap paths;
4. existing tests and minimum `AC -> test(s) -> evidence/file` proof;
5. invariants and negative side effects to protect;
6. explicit confirmation that none of the REVIEW_ONLY semantics below are being
   created or evolved.

For sensitive contract evolution, PRECHECK must explicitly state that the
implementation is consuming a frozen decision and identify its source.

If PRECHECK finds any remaining choice about authority, compatibility, schema
meaning, lifecycle semantics or contract evolution, reclassify the task as
REVIEW_ONLY.

## REVIEW_ONLY

The Copilot harness is read-only when it would need to **choose or invent**
governance authority or cross-cutting product semantics rather than implement an
already-approved decision.

REVIEW_ONLY includes:

- a new/redefined canonical domain primitive whose ownership or meaning is not
  already approved;
- public/persisted schema evolution whose version transition or compatibility
  semantics are still undecided;
- lifecycle stage, gate, approval, outcome or transition meaning still being
  designed;
- artifact authority, canonical-state promotion or approval semantics still
  being decided;
- unresolved Demand/Run/Execution authority boundaries;
- persistence, event, replay or concurrency semantics without an approved
  contract and negative invariants;
- security, sandbox, permission or capability-authority policy still requiring
  a design decision;
- ContextNeed, ContextView, Resolver, Projection or authority/currentness
  changes whose exact semantic treatment has not been frozen by an authoritative
  handoff;
- organization-wide lifecycle or executor-selection policy design;
- migrations or compatibility decisions with irreversible persisted impact when
  the migration contract is not already accepted;
- cross-repository architectural decisions where the TechnicalChangeSet or
  contract boundary is not already approved;
- any task whose canonical owner is missing, contradictory or still being
  designed.

For these tasks Copilot may still perform:

`discover -> precheck -> audit`

but it must not self-authorize IMPLEMENT.

## Required eligibility report

At the beginning of IMPLEMENT, before editing, state:

```text
Implementation eligibility: DIRECT | PRECHECKED | REVIEW_ONLY
Reason:
Authoritative contracts:
Expected semantic changes:
Required handoff/evidence:
```

For PRECHECKED, identify the discovery/precheck evidence being consumed.

For REVIEW_ONLY, stop before edits and return the smallest useful handoff for the
implementation path that follows.

## Model / executor policy

This file intentionally does not pin a model or model provider.

Use developer-local model selection. Stronger reasoning/tool-calling models are
appropriate for discovery, PRECHECK and high-risk AUDIT; cheaper or local models
are appropriate for mechanical DIRECT work when they can reliably follow the
repository harness.

**Model capability never changes a REVIEW_ONLY task into an implementation task.**

Changing model does not change task authority. Copilot eligibility is defined by
this repository profile and the established task contract, not merely by the
ability of a selected model to edit files.

## Development/runtime separation

This policy and executor-native development files must never be imported into
`src/agentsorch`, registered as product agents/skills/executors, or treated as
runtime lifecycle policy.

AgentsOrch runtime executor governance remains defined by canonical product
contracts and ADRs, independently of whichever development harness edits this
repository.
