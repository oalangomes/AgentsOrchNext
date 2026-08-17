# ADR 0016: ExecutionContextEnvelope as immutable execution contract

## Status

Accepted.

## Context

After defining governed lifecycle semantics, RoleProfile v2, ArtifactContract, CanonicalDemandState and ContextNeed, AgentsOrch needs an explicit boundary between governed runtime semantics and concrete executors.

The current bootstrap ContextView still carries execution-oriented data such as objective, repository, constraints, expected outputs and instructions together with projected knowledge. That was appropriate for the context-first bootstrap, but the complete lifecycle requires a separate executor-independent contract for one concrete execution.

## Decision

AgentsOrch adopts `ExecutionContextEnvelope` as the immutable, executor-independent and auditable contract for one `Execution`.

The envelope combines:

- Demand/LifecycleInstance/StageInstance identity;
- RoleProfile reference;
- base CanonicalDemandState version/checksum;
- concrete work objective and effective scope;
- ImplementationUnit reference when applicable;
- exact input Artifact refs/versions;
- ContextView reference/checksum;
- effective permissions and execution constraints;
- effective context-access mode;
- semantic Capability grants;
- expected Artifact/result contracts;
- completion criteria;
- gap protocol;
- known context limitations/waivers;
- provenance and canonical checksum.

The following distinctions are normative:

```text
ContextView != ExecutionContextEnvelope
CompletionCriteria != Gate
CapabilityGrant != CapabilityBinding
ExecutionContextEnvelope != Executor configuration
```

A runnable envelope is created only after required ContextNeeds are satisfied or explicitly waived and required coverage is preserved in the final ContextView.

The envelope is immutable once the execution starts. Semantic changes create a new Execution/envelope. A pure infrastructure retry may reuse the same envelope when nothing governed changed.

The envelope binds to the exact CanonicalDemandState version/checksum used to compose it. Result application must therefore revalidate compatibility when the Demand advanced concurrently.

Executors receive effective permissions rather than the full Organization/Lifecycle/Stage/Profile policy hierarchy. Runtime-owned lifecycle routing and global policy remain outside the executor contract.

Capability grants remain semantic and may be resolved to scripts, skills, agents, tools or commands through `CapabilityBinding`.

Expected Artifact outputs reference `ArtifactContract`s and canonical semantic content. Presentation remains governed separately through `ArtifactRenderProfile`/`ArtifactRenderer` unless presentation is itself the explicit execution objective.

The executor may report structured Gaps according to the envelope gap protocol, but it does not decide lifecycle routing or transitions.

Secrets are referenced through secure handles/bindings and are not stored in plaintext in the envelope.

Executor/model/provider-specific choices such as Codex/Copilot/Gemini selection, model name, reasoning effort or CLI flags remain outside the semantic envelope and are applied by execution selection/binding and Adapter layers.

## ContextView migration

Execution-oriented fields currently carried by ContextView are migrated incrementally to ExecutionContextEnvelope. Compatibility duplication may temporarily remain, but the new semantic ownership is:

```text
ContextView
  -> projected knowledge/evidence/state context

ExecutionContextEnvelope
  -> objective/scope/permissions/constraints/outputs/completion/gap protocol
```

A big-bang ContextView rewrite is not required.

## Receipt relationship

The envelope is the pre-execution contract; Receipt is post-execution proof.

Receipt records the envelope checksum together with executor/model/options, timing and result metadata so audit can compare what was authorized with what occurred.

## Consequences

- lifecycle, state and policy remain independent of concrete coders/executors;
- the same semantic execution contract can be adapted to Codex, Copilot, Gemini or future mechanisms;
- strict-context Developer execution becomes enforceable rather than prompt-only guidance;
- Technical Lead and exploratory work can receive explicitly broader governed context-access modes;
- concurrent result application can be detected/revalidated against base state;
- executor output cannot silently become canonical state;
- ContextView can evolve toward a narrower knowledge-projection responsibility without discarding the proven bootstrap path.

## Non-goals

This ADR does not define final JSON schemas, executor selection algorithms, a secret manager, concrete CapabilityBinding resolution, adapter prompt formats or Gate evaluation semantics.

Those are implementation/refinement concerns built on this contract.
