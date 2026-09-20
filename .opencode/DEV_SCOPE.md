# OpenCode bounded development scope

This policy answers one question only:

> When may the repository OpenCode IMPLEMENT agent edit AgentsOrchNext?

It is development tooling policy. It does not define AgentsOrch product/runtime
executor semantics, lifecycle policy, a `CapabilityBinding`, or organization
policy. ADR 0026 remains authoritative for governed OpenCode execution launched
by AgentsOrch.

## IMPLEMENT role

The OpenCode IMPLEMENT agent is primarily an **implementation executor**.

**Consume architecture; do not author it.**

It consumes architecture, task semantics and authority decisions established
upstream through authoritative issues, accepted ADRs/contracts, exec plans,
PRECHECK handoffs or explicit technical instructions. Its job is to turn those
decisions into scoped code, tests and executable evidence.

It may make normal local engineering decisions that do not change frozen
semantics, for example helper structure, internal naming, bounded refactors,
parsing strategy, fixtures and additional tests.

It must not silently become the architecture authority. If correct
implementation would require choosing or changing canonical ownership,
compatibility semantics, lifecycle meaning, persisted/public schema meaning,
security/capability policy, context authority or another frozen architectural
decision, it must stop and surface the exact unresolved decision.

The eligibility decision is semantic, not path-based. A small edit to a
high-authority contract can be higher risk than a large isolated adapter or test
change.

## Eligibility result

Before the first edit, classify the resolved task as exactly one of:

- `DIRECT` — OpenCode may implement the scoped task after ordinary repository
  discovery proportional to the change.
- `PRECHECKED` — OpenCode may implement architecture-sensitive work when an
  upstream decision/handoff has already frozen the required semantics and a
  separate discovery/PRECHECK reports no blocker for the implementation slice.
- `REVIEW_ONLY` — OpenCode must not implement when implementation would require
  it to choose, invent or materially reinterpret architecture or governance
  semantics.

When uncertain whether the required semantics are actually frozen, choose the
more restrictive class and surface the missing decision.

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

DIRECT does not waive normal issue scope, tests, negative assertions or AUDIT.

## PRECHECKED

PRECHECKED is the normal path for substantial implementation whose architecture
has already been decided upstream.

A task may be architecture-sensitive and still be PRECHECKED. The important
question is not whether the change touches canonical or persisted semantics; the
question is whether OpenCode must **decide what those semantics mean**.

Examples include:

- implementing a previously accepted ADR or technical-design slice behind an
  existing interface;
- adding a concrete executor/provider implementation behind a stable contract;
- implementing an explicitly approved canonical/public/persisted schema
  evolution when version, compatibility and authority semantics are already
  frozen;
- implementing an explicitly approved lifecycle/context/artifact semantic
  change when the exact authority boundary and negative invariants are already
  frozen;
- extending a feature with explicit ACs and an authoritative handoff that leaves
  only implementation choices;
- a localized runtime bug fix whose expected semantics are already established
  by canonical docs and tests.

Before IMPLEMENT starts, the handoff must identify:

1. the authoritative source that froze the intended semantics;
2. exact canonical symbols and owner files;
3. current consumer/runtime boundaries;
4. relevant loader/schema/bootstrap paths;
5. existing tests and minimum `AC -> test(s) -> evidence/file` proof;
6. invariants and negative side effects to protect;
7. compatibility/versioning behavior when public or persisted contracts evolve;
8. explicit confirmation that no material architecture decision remains for the
   coder.

Discovery/PRECHECK validates that handoff against the current repository. It
does not reopen already-approved design merely because another implementation
might be possible.

If the repository contradicts the handoff, a canonical owner cannot be located,
or a material semantic choice remains open, reclassify the task as
`REVIEW_ONLY` and report the exact gap.

## REVIEW_ONLY

OpenCode is read-only when successful implementation would require the coder to
choose or invent architecture rather than consume an approved decision.

Typical examples:

- deciding the owner or meaning of a new/redefined canonical domain primitive;
- choosing public/persisted schema version or compatibility semantics that are
  not already approved;
- designing lifecycle stage, gate, approval, outcome or transition meaning;
- deciding artifact authority, canonical-state promotion or approval semantics;
- resolving an undecided Demand/Run/Execution authority boundary;
- inventing persistence, event, replay or concurrency semantics;
- defining security, sandbox, permission or capability-authority policy;
- choosing ContextNeed, ContextView, Resolver, Projection or
  authority/currentness semantics;
- designing organization-wide lifecycle or executor-selection policy;
- choosing an irreversible migration strategy without an accepted migration
  contract;
- making an unresolved cross-repository architectural decision where the
  TechnicalChangeSet or contract boundary is not already approved;
- any task whose canonical owner or required semantics are missing,
  contradictory or still being designed.

For these tasks OpenCode may still be useful for:

`discover -> precheck -> audit`

but it must not self-authorize IMPLEMENT.

## Required eligibility report

At the beginning of `agentsorch-implement`, before editing, state:

```text
OpenCode implementation eligibility: DIRECT | PRECHECKED | REVIEW_ONLY
Reason:
Authoritative task/handoff:
Frozen semantic decisions:
Local implementation freedom:
Remaining architecture decisions:
Required evidence:
```

For `PRECHECKED`, identify the authoritative decision/handoff being consumed
and confirm that no material design choice remains.

For `REVIEW_ONLY`, stop before edits and return the smallest useful statement
of the unresolved architecture decision.

## Model policy

This file intentionally does not name or pin a model/provider.

OpenCode is expected to support replaceable developer-selected models, including
local or free models, as implementation executors. Model strength may affect
which task is practical, how much discovery is useful and how much independent
review is required, but it does not grant architecture authority.

Stronger reasoning/tool-calling models may be useful for discovery, PRECHECK and
AUDIT. Local or lower-cost coding models may implement DIRECT or PRECHECKED work
when the task/handoff is sufficiently bounded and they can reliably follow the
repository harness.

Model capability never turns an unresolved architecture decision into an
implementation decision.
