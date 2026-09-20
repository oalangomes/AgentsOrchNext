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

## IMPLEMENT role

The Copilot IMPLEMENT agent is primarily an **implementation executor**.

It consumes architecture, task semantics and authority decisions established
upstream through authoritative issues, accepted ADRs/contracts, exec plans,
PRECHECK handoffs or explicit technical instructions. Its primary job is to turn
those decisions into scoped code, tests and executable evidence.

It may make normal local engineering decisions that preserve frozen semantics,
including helper structure, internal naming, bounded refactors, parsing or
algorithm choices, fixtures and additional tests.

It must not silently become architecture authority. If correct implementation
would require choosing or changing canonical ownership, compatibility semantics,
lifecycle meaning, persisted/public schema meaning, security/capability policy,
context authority or another frozen architectural decision, it must stop and
surface the exact unresolved decision.

The decision is semantic, not path-based. A small edit to a high-authority
contract can be higher risk than a large isolated adapter or test change.

## Eligibility result

Before the first edit, classify the task as exactly one of:

- `DIRECT` — Copilot may implement the scoped task after
  ordinary repository discovery proportional to the change.
- `PRECHECKED` — implementation may start after an authoritative technical
  decision/handoff has frozen the required semantics and a separate canonical
  discovery/PRECHECK reports no blocker for the proposed slice.
- `REVIEW_ONLY` — the Copilot harness must not implement when implementation
  would require the coder to choose, invent or materially reinterpret
  architecture or governance semantics. It may perform discovery, PRECHECK and
  AUDIT, then return the unresolved decision upstream.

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

Use this class for substantial implementation where the task is well specified
and the intended semantics are already frozen by an authoritative issue,
accepted ADR/decision, exec plan, PRECHECK handoff or equivalent explicit
technical handoff.

PRECHECKED is the normal path for architecture-sensitive implementation when
Copilot is consuming an approved decision rather than choosing what the
architecture means.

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
6. compatibility/versioning behavior when public or persisted contracts evolve;
7. explicit confirmation that no material architecture decision remains for the
   coder.

For sensitive contract evolution, PRECHECK must explicitly state that the
implementation is consuming a frozen decision, identify its source and confirm
that the coder is only choosing local implementation details.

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
Authoritative task/handoff:
Frozen semantic decisions:
Local implementation freedom:
Remaining architecture decisions:
Required evidence:
```

For PRECHECKED, identify the authoritative decision/handoff being consumed and
confirm that no material design choice remains.

For REVIEW_ONLY, stop before edits and return the smallest useful statement of
the unresolved architecture decision.

## Model / executor policy

This file intentionally does not pin a model or model provider.

Use developer-local model selection. Copilot CLI is expected to support
replaceable local, free or hosted models as implementation executors.

Stronger reasoning/tool-calling models may be useful for discovery, PRECHECK and
high-risk AUDIT. Local or lower-cost coding models may implement DIRECT or
PRECHECKED work when the task/handoff is sufficiently bounded and they can
reliably follow the repository harness.

**Model capability never turns an unresolved architecture decision into an
implementation decision.**

Changing model does not change task authority. Copilot eligibility is defined by
this repository profile and the established task/handoff contract, not merely by
the ability of a selected model to edit files.

## Development/runtime separation

This policy and executor-native development files must never be imported into
`src/agentsorch`, registered as product agents/skills/executors, or treated as
runtime lifecycle policy.

AgentsOrch runtime executor governance remains defined by canonical product
contracts and ADRs, independently of whichever development harness edits this
repository.
