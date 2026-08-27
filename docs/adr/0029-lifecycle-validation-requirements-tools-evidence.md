# ADR 0029 — Lifecycle Validation Requirements, Tools and Evidence

## Status

**Proposed — REVISIT REQUIRED BEFORE IMPLEMENTATION.**

This ADR preserves an architectural direction only. It is not implementation authority yet. Before production implementation, it must be revisited against the then-current lifecycle, Gate, CapabilityBinding, Execution, Artifact/Evidence and QA/Delivery contracts. The revisit may accept, amend, split or supersede this proposal.

## Context

ADR 0017 already defines the governed progression boundary:

```text
GateDefinition -> GateEvaluation -> StageOutcome -> TransitionResolver -> Transition
```

ADR 0023 already defines configurable QA/Delivery validation and preserves distinct validation states such as `PASS`, `FAIL`, `UNAVAILABLE` and `NOT_APPLICABLE`.

What is not explicit yet is the runtime boundary between: (1) what must be proven, (2) which concrete mechanism performs the validation, (3) which durable evidence is produced, and (4) which Gate consumes that evidence.

Without this boundary, future work may drift toward lifecycle definitions containing shell commands, coder/provider-specific validation logic, QA hardcoding, boolean results without provenance, or new lifecycle executors that incorrectly gain lifecycle authority.

## Decision

AgentsOrch should evolve toward the following explicit separation:

```text
ValidationRequirement
        ↓
ValidationTool
        ↓
ValidationEvidence
        ↓
GateEvaluation
```

The lifecycle/stage owns the requirement. A ValidationTool performs a bounded validation capability and produces evidence. Evidence records what was actually checked and observed. A Gate determines whether that evidence satisfies configured lifecycle policy.

### Core invariant

```text
check executed != requirement satisfied != lifecycle may transition
```

No ValidationTool may directly mark a Gate PASS, choose a StageOutcome, select a Transition, approve an Artifact, mutate CanonicalDemandState, or declare lifecycle completion.

## ValidationRequirement

A `ValidationRequirement` is a provider/tool-independent proposition that must be evidenced for governed work.

Examples:

```text
build-valid
unit-tests-valid
contract-valid
architecture-rules-valid
security-policy-valid
delivery-readiness-valid
```

A requirement is not a command. For example, `build-valid` is not `mvn verify`, `ant all` or `npm run build`.

Applicability/classification may express semantics equivalent to required, conditional-required, advisory or deferred/scheduled where appropriate, but exact vocabulary must be reconciled with existing Gate/QA contracts during revisit. This ADR does not authorize a competing classification model.

## ValidationTool

A `ValidationTool` is a bounded capability implementation that can produce one or more evidence kinds.

Examples:

```text
SapCommerceBuildTool
MavenBuildTool
NpmBuildTool
JUnitTool
KarateContractTool
SonarQualityTool
ArchUnitTool
PolicyTool
CustomCommandTool
```

The normative abstraction is the capability/evidence provided, not the vendor or command.

```text
build-valid -> SapCommerceBuildTool
build-valid -> MavenBuildTool
build-valid -> NpmBuildTool
```

This ADR intentionally prefers `ValidationTool` over a new universal `LifecycleExecutor` concept.

> An execution/coder performs work. A ValidationTool performs a bounded proof/check and returns evidence.

Existing `Executor`, `CapabilityBinding` and adapter contracts must be reused or minimally evolved where semantically compatible. Do not create a parallel generic execution platform for validation.

## ValidationEvidence

A ValidationTool returns normalized, auditable evidence rather than only a boolean.

Candidate semantics include:

```text
evidence identity
requirement/capability kind
tool identity/version
input/change/workspace revision refs
status
execution/result diagnostics
artifact/report refs
provenance/causation
digest/checksum where applicable
```

Evidence must preserve meaningful distinctions such as `PASS`, `FAIL`, `UNAVAILABLE`, `NOT_APPLICABLE`, policy-denied and execution-failed where applicable. A waiver/override never rewrites failed or missing evidence as PASS.

Exact persisted schema is deferred to revisit.

## Gate ownership remains unchanged

```text
Lifecycle/Stage configuration
        ↓
ValidationRequirement[]
        ↓
effective capability/tool resolution
        ↓
ValidationTool invocation
        ↓
ValidationEvidence[]
        ↓
GateDefinition / GateEvaluation
        ↓
StageOutcome
        ↓
TransitionResolver
```

ADR 0017 remains authoritative for Gate, StageOutcome and Transition semantics. ADR 0029 complements ADR 0017; it does not supersede it.

## Change-aware and capability-aware applicability

Validation execution should avoid irrelevant expensive checks without weakening policy.

```text
governed change/scope + requirement + available capabilities + policy
        ↓
effective applicable validations
```

`NOT_APPLICABLE`, unavailable capability, policy denial, execution failure and failed evidence must not collapse into an ambiguous `SKIPPED`.

## Validation profiles

Reusable profiles such as `fast`, `pr` and `full` may be configuration conveniences for local/coder/CI execution. They are not universal lifecycle semantics and do not own lifecycle authority.

## Coding-agent completion

Agent stop/completion hooks are an adapter surface, not the core model.

```text
Coding Agent requests completion
        ↓
agent-specific hook/adapter
        ↓
validation runtime
        ↓
evidence
        ↓
BLOCK -> agent continues/corrects
PASS  -> caller may allow completion
```

The same validation runtime may be called by lifecycle runtime, CI, developer CLI, coding-agent hooks or other governed automation. Copilot, Codex, Claude, OpenCode or any specific coder must not become part of validation semantics.

## Relationship with QA and Delivery

ADR 0023 remains authoritative for `new-project-v1` QA and Delivery Readiness.

Validation tools/evidence may become reusable mechanisms underneath those stages. Deterministic validation evidence is an input to QA/Delivery governance, not a replacement for qualitative assessment, policy, approvals, risks, limitations or stage semantics.

## Relationship with Engineering Harness

The Engineering Harness from ADR 0017 proves AgentsOrch runtime/lifecycle invariants.

ValidationTools prove properties of a governed work product/delivery.

```text
Engineering Harness -> proves AgentsOrch behaves correctly
ValidationTool       -> produces evidence required by a lifecycle
```

These concepts must not be merged.

## Candidate contracts for revisit

Working names only:

```text
ValidationRequirement
ValidationToolDefinition / ValidationTool
ValidationToolBinding
ValidationEvidence
ValidationInvocation / ValidationResult
```

Before implementation, determine whether these require new first-class entities, extensions of `CapabilityBinding` / `Execution` / `Receipt`, reuse of existing Artifact/Evidence contracts, or configuration-only abstractions. Prefer minimal compatible evolution over taxonomy growth.

## Consequences

Positive:

- lifecycle can require proof without embedding implementation commands;
- SAP Commerce, Java/Spring, Node/Next and future stacks can satisfy the same semantic requirements with different tools;
- deterministic evidence can be reused across lifecycle, CI and coding-agent completion;
- tool/execution failure remains separate from requirement satisfaction;
- coding agents cannot gain lifecycle authority merely by claiming tests passed;
- organization policy stays tool/provider independent.

Trade-offs:

- adds a resolution boundary between semantic requirement and concrete capability;
- evidence persistence/freshness/staleness require explicit semantics;
- change-aware applicability can hide skips if diagnostics are weak;
- existing Execution/Receipt contracts may need careful evolution.

## Non-goals

This ADR does not implement validation tools now, define universal test suites, embed SAP/Java/Node commands in core, create a new CI platform, create a new coder executor taxonomy, replace existing quality tools, replace QA/Delivery, replace the Engineering Harness, define final schemas, or require model-assisted validation.

## Revisit gate

**Mandatory before implementation.**

The revisit must answer at minimum:

1. Which lifecycle issue/slice first needs this capability?
2. Can `ValidationRequirement` reuse existing GateDefinition/policy semantics without duplication?
3. Is `ValidationEvidence` a new entity, an Artifact/evidence specialization, or an extension/reference of existing Receipt/result contracts?
4. How does tool resolution reuse `CapabilityBinding` without creating another executor taxonomy?
5. Which evidence is persisted versus externally referenced?
6. How are evidence freshness, workspace revision and change scope bound?
7. How are `UNAVAILABLE`, `NOT_APPLICABLE`, policy-denied and execution-failed represented distinctly?
8. How do waiver/approval semantics preserve the original evidence result?
9. Can lifecycle, CI and agent stop hooks use the same mechanism without caller coupling?
10. Which parts of existing external validation-harness experiments should be extracted versus used only as reference?

### Recommended revisit trigger

Revisit after the current lifecycle/context foundation is stable enough that QA/Delivery implementation is being actively refined, or earlier if a concrete slice requires deterministic external delivery validation.

> **Do not add `ValidationTool` as a canonical runtime taxonomy merely because this ADR exists.**
