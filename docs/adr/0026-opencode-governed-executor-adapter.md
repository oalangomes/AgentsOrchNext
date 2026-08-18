# ADR 0026: OpenCode as a governed executor adapter

## Status

Accepted.

## Context

AgentsOrch is moving from the transitional context-first executor path toward a
lifecycle-first execution contract.

The current repository still contains compatibility structures such as
`ExecutionPlan`, `PlanStep`, `CoderDefinition`, `CoderAdapter` and
`CoderInvocation`. They remain useful implementation/bootstrap mechanisms, but
`docs/document-authority.md` explicitly classifies `ExecutionPlan`, `PlanStep`
and related run-scoped structures as transitional and prevents them from
overriding the lifecycle-first target contracts.

The current canonical execution boundary is defined by ADR 0016 and ADR 0018:

```text
StageInstance
  -> ExecutionPolicy
  -> CapabilityBinding selection
  -> ExecutionContextEnvelope
  -> concrete executor/adapter
  -> ExecutionResult
  -> Artifact candidate / validation / gates / transition
```

`ExecutionContextEnvelope` is immutable and executor-independent. Executor,
provider, model and CLI-specific settings remain outside its semantic contract.
Executor output is operational evidence/proposal and never owns artifact
approval, gate outcome, stage outcome, transition or CanonicalDemandState.

OpenCode is a useful additional executor because it is an external coding CLI
with non-interactive execution, structured machine-readable output,
provider/model selection and a configurable permission system. It can in turn
use different model providers, including local or remote providers. That makes
it a strong proof that AgentsOrch lifecycle semantics can remain independent
from both the coder implementation and the underlying model provider.

However, OpenCode also has its own configuration discovery, project rules,
agents, skills, plugins, MCP configuration, permissions, sessions and other
runtime behaviors. If those are allowed to silently widen an AgentsOrch
execution, the adapter would create a hidden parallel source of instructions,
capabilities and authority.

The integration therefore needs an explicit architectural decision instead of
being treated as another command-line string in the legacy adapter registry.

## Decision

AgentsOrch adopts OpenCode as a **replaceable governed executor implementation**
reachable through organization-owned `CapabilityBinding`s behind the canonical
lifecycle execution boundary.

The following distinction is normative:

```text
CapabilityBinding != Executor != Adapter
```

A `CapabilityBinding` selects/configures an eligible executor implementation;
OpenCode is the executor implementation; the adapter translates the governed
execution contract into the OpenCode CLI surface.

OpenCode is not a lifecycle primitive, `CapabilityBinding`, ContextProvider,
model provider or source of governance authority.

The normative relationship is:

```text
ExecutionContextEnvelope
  + selected CapabilityBinding
  -> OpenCode LifecycleExecutor implementation
  -> OpenCode-specific CLI translation
  -> isolated OpenCode process
  -> structured OpenCode events
  -> normalized ExecutionResult
```

The lifecycle runtime must not depend on OpenCode-specific concepts.

## Canonical boundary

The OpenCode integration targets the lifecycle executor contract conceptually
expressed as:

```text
execute(ExecutionContextEnvelope) -> ExecutionResult
```

The concrete implementation may contain an `OpenCodeExecutor`,
`OpenCodeCliAdapter`, shared subprocess runner and result normalizer, but these
are implementation boundaries rather than new domain primitives.

The existing `PlanStep -> CoderAdapter -> CoderInvocation` path may remain for
compatibility while migration is incomplete. It must not become the semantic
source for lifecycle execution, and `GovernedLifecycleRuntime` must not be made
dependent on `PlanStep`, `CoderDefinition` or OpenCode-specific flags.

## Provider and model neutrality

The adapter integrates **OpenCode**, not Ollama, Anthropic, OpenAI, Gemini or
another provider.

Provider/model selection belongs to effective execution selection and binding
configuration. When a provider/model identifier is explicitly configured for
the selected OpenCode binding, the adapter may pass it through using the
OpenCode representation expected by the certified CLI version.

The adapter must not:

- create provider-specific executor adapters merely because OpenCode can use
  those providers;
- invent a default provider or model;
- infer provider/model identity from lifecycle semantics;
- add provider/model enums to the AgentsOrch core;
- treat a local model as a different lifecycle executor kind.

Conceptually:

```text
AgentsOrch executor = OpenCode
OpenCode provider/model = binding/runtime configuration
```

This preserves the distinction between executor and model intelligence.

## Configuration isolation

A governed execution must not silently inherit configuration that can widen
permissions, instructions, tools or context outside the selected binding and
envelope.

OpenCode configuration may come from multiple places depending on version and
platform, including user/global configuration, project configuration,
`.opencode` directories, agents, skills, plugins, commands, rules, MCP
configuration, inline configuration and managed configuration.

Therefore **configuration isolation is a compatibility requirement**, not an
optional hardening step.

The adapter must establish a certified configuration source set for the child
process and inject the effective execution configuration ephemerally. It must
not modify:

- user-global OpenCode configuration;
- repository-owned `opencode.json`/`opencode.jsonc`;
- repository `.opencode/` content;
- the user's persistent OpenCode profile merely to execute one AgentsOrch
  Execution.

Project/user configuration that is not part of the governed binding must not be
able to widen the effective permissions or add hidden instructions, plugins,
MCP servers, agents, skills or commands to the governed execution.

If the installed OpenCode version/platform cannot provide reliable isolation of
the configuration sources relevant to the claimed capability, the adapter must
fail closed and report that governed execution is unsupported in that
environment.

Binary availability and governed compatibility are therefore different states.

## Compatibility profile and doctor

OpenCode changes independently from AgentsOrch. Exact flags, configuration
precedence and supported permission keys are adapter compatibility details, not
permanent lifecycle semantics.

The adapter must maintain an explicit compatibility/profile check for the
features it relies on, including at least:

- non-interactive `run` execution;
- structured machine-readable output;
- configured workspace binding;
- non-argv prompt transport;
- configuration-source isolation required by this ADR;
- effective permission injection;
- model pass-through when requested;
- behavior needed for timeout/cancellation normalization.

Compatibility should prefer feature/capability detection where practical over a
single arbitrary minimum-version comparison.

`doctor executor opencode` must distinguish at least:

```text
installed/available
!=
governed_execution_supported
```

Doctor may inspect the executable/version and locally detectable CLI features.
It must not require model inference, provider authentication, model downloads or
network calls merely to report adapter compatibility.

A version may therefore be installed and usable interactively while still being
rejected for governed AgentsOrch execution.

## Prompt and context transport

The execution prompt is a projection of the immutable governed execution
contract; it is not a second policy source.

Governed OpenCode execution **must use a non-argv prompt transport**, such as
stdin or another certified mechanism that does not expose the full prompt in
process listings, invocation previews, shell history or equivalent operating
system metadata.

If the installed OpenCode version requires the execution message/context in
argv, the adapter must report:

```text
installed/available = true
governed_execution_supported = false
reason = safe_prompt_transport_unavailable
```

The adapter must not downgrade this requirement merely because raw prompt
material can be omitted from AgentsOrch receipts. The process invocation itself
is part of the execution boundary.

Regardless of transport, AgentsOrch preview, receipt and audit persistence must
not copy sensitive raw prompt material without explicit policy authorization,
and the adapter must not serialize hidden reasoning or secrets merely to make
the CLI invocation reproducible.

## Permissions and sandbox semantics

OpenCode permissions are an executor-level enforcement layer and may be used as
defense in depth. They are not the sole definition of the AgentsOrch security
boundary.

AgentsOrch effective permissions are derived before invocation from the
lifecycle/policy/binding/envelope path. The adapter translates only the granted
subset into OpenCode configuration.

The translation must be fail-closed:

```text
not explicitly granted
  -> denied or unavailable to the OpenCode execution
```

`ask` is not an acceptable unresolved authorization state for a headless
governed execution. Relevant tool permissions must be resolved to effective
allow/deny behavior before the child process starts.

### Read-only executions

A read-only binding may permit the minimum repository inspection tools needed by
the execution while denying at least:

- edits/writes;
- shell execution unless separately granted;
- external-directory access;
- direct web fetch/search unless separately granted;
- subagent/task delegation unless separately granted;
- interactive user questions that would block unattended execution.

### Workspace modification

Filesystem write permission does not automatically imply shell permission.

Conceptually:

```text
workspace edit capability
!=
shell execution capability
!=
direct network capability
!=
subagent capability
```

A binding may allow controlled workspace edits while continuing to deny shell,
web, external-directory and subagent tools.

If shell is granted in a future or explicit binding, its scope must follow the
selected execution policy and sandbox/runtime enforcement. `bash = allow` by
itself must not be treated as proof that writes are confined to the governed
workspace.

OpenCode permission configuration is therefore defense in depth around a
broader AgentsOrch/runtime sandbox guarantee, not a replacement for it.

## Workspace boundary

The child process executes with an explicit governed working directory.

The adapter must not silently expand the execution scope to a parent repository,
user home directory or arbitrary external path. OpenCode
`external_directory`-style access remains denied unless an explicit semantic
capability/binding grants the required scope.

Using the subprocess working directory is preferred over turning workspace
identity into lifecycle/vendor-specific configuration. CLI directory flags may
be used when required by the certified version or remote execution mode, but
they remain adapter details.

## Network semantics

Communication required for OpenCode to reach its configured model provider is
an environmental/executor transport prerequisite. It is not equivalent to
granting arbitrary web tools to the coding agent.

The following remain distinct:

```text
model-provider transport
!=
direct executor web/search capability
!=
governed external context-provider access
```

ADR 0025 remains authoritative for governed external context access. An
OpenCode execution may use a remote model while `webfetch`/`websearch` remain
denied, and it may request governed context through AgentsOrch while direct web
access remains denied.

## Sessions and process lifetime

The first governed OpenCode integration is stateless per AgentsOrch
`Execution`.

The adapter does not automatically use OpenCode continuation/session/server
features such as:

- continue previous session;
- resume by session id;
- attach to a long-running OpenCode server;
- share a session;
- reuse an arbitrary user session.

Any later session reuse requires a separate decision because persisted OpenCode
session state can introduce context not represented by the immutable
`ExecutionContextEnvelope`.

The subprocess runner remains responsible for bounded timeout and cancellation.
Process/session persistence must not be introduced merely as an optimization.

## Subagents, skills, plugins and MCP

OpenCode may expose agents, tasks, skills, plugins and MCP integrations, but they
are not automatically available to an AgentsOrch execution.

The initial binding denies or excludes those facilities unless a future explicit
CapabilityBinding grants a governed equivalent and the adapter can prove that
the facility preserves envelope scope, permissions, auditability and replay
semantics.

Repository/user OpenCode agents or plugins must never become hidden AgentsOrch
runtime agents merely because OpenCode discovered them locally.

## Reasoning and variants

OpenCode may expose provider-specific model variants or reasoning-related CLI
options. Those options are not automatically equivalent to the canonical or
transitional AgentsOrch `reasoning_effort` concept.

The adapter must not maintain an invented universal mapping such as:

```text
reasoning_effort=high
-> OpenCode variant=high
```

unless a later contract proves that equivalence for the selected binding/model
without promoting provider-specific semantics into the core.

Provider/model-specific opaque options may be added to binding/invocation
configuration in a future compatible contract, but they remain outside the
semantic `ExecutionContextEnvelope`.

## Structured result normalization

The adapter uses OpenCode machine-readable output when supported by the
certified version and normalizes it to canonical `ExecutionResult`.

Normalization must preserve, when reliably available:

- terminal status/exit code;
- final executor-visible result/message;
- bounded stderr/diagnostics;
- usage/token/cost metadata only when the OpenCode event contract provides
  reliable values;
- safe executor/version metadata needed for Receipt/audit.

Unknown additional OpenCode event types must not make the parser fail when they
can be safely ignored.

Internal model reasoning/thinking content is not required by the AgentsOrch
execution contract and must not be persisted or surfaced as an execution result
merely because the CLI emits it.

`ExecutionResult` remains distinct from governed artifacts:

```text
OpenCode output
  -> ExecutionResult
  -> Artifact candidate
  -> validation
  -> GateEvaluation
  -> approval / StageOutcome / Transition
```

OpenCode never approves its own work or decides lifecycle progression.

## Receipts and audit

Post-execution audit must record the selected binding and safe adapter metadata
needed to prove what was executed, including when applicable:

- envelope checksum/reference;
- OpenCode adapter/compatibility profile;
- executable version;
- selected provider/model identifier when policy permits persistence;
- effective capability/permission projection;
- timing, timeout/cancellation and exit status;
- result checksum and usage metadata when reliable.

Receipts must not persist raw secrets, hidden reasoning or sensitive prompt
content solely for debugging convenience.

## Relationship to ADR 0004

ADR 0004 captured the still-valid principle that concrete coder CLIs need
separate adapters and explicit unsupported-option behavior.

This ADR **supersedes ADR 0004 only for the canonical lifecycle execution
boundary**. `Invocation -> AdapterResult` and `PlanStep/CoderDefinition`
compatibility structures are no longer the target semantic model.

The reusable parts of ADR 0004 remain:

- per-executor translation;
- executable discovery/doctor behavior;
- bounded timeout/cancellation;
- explicit handling of unsupported executor options;
- adapter contract tests.

The lifecycle-first authority remains ADR 0016, ADR 0018 and the current
canonical contracts.

## Relationship to ADR 0016, ADR 0018 and ADR 0025

This ADR refines, but does not redefine, the existing contracts:

- ADR 0016 owns the immutable executor-independent
  `ExecutionContextEnvelope`;
- ADR 0018 owns organization-controlled `ExecutionPolicy` and the distinction
  between `CapabilityBinding`, executor and adapter;
- ADR 0025 owns governed dynamic context access and the distinction between
  external-provider access and direct executor network access.

OpenCode-specific implementation cannot weaken those decisions.

## Consequences

- AgentsOrch gains a provider/model-neutral OpenCode execution path without
  coupling lifecycle semantics to OpenCode;
- the same governed execution contract can be tested across proprietary, free
  or local model-backed coders;
- project/user OpenCode configuration cannot silently become organization
  policy in a governed execution;
- adapter compatibility becomes an explicit environment property rather than an
  assumption based only on the executable existing;
- safe non-argv prompt transport becomes part of compatibility rather than a
  best-effort privacy preference;
- OpenCode permissions can strengthen enforcement while remaining subordinate to
  AgentsOrch effective permissions and sandboxing;
- filesystem write, shell, network and subagent capabilities remain separable;
- provider communication does not imply arbitrary web access;
- OpenCode result events remain proposals/evidence rather than canonical truth;
- legacy CoderAdapter infrastructure can be reused or migrated incrementally
  without becoming lifecycle authority.

The cost is additional adapter complexity: configuration-source isolation,
compatibility detection, safe prompt transport, permission projection and
negative integration tests are required before OpenCode can be advertised as a
governed executor.

## Non-goals

This ADR does not:

- define a universal executor SDK;
- select OpenCode as the default executor;
- select a default model/provider;
- create an Ollama-specific lifecycle executor;
- define organization-specific provider routing;
- make OpenCode agents first-class AgentsOrch agents;
- enable OpenCode skills/plugins/MCP/subagents automatically;
- define a universal reasoning-effort mapping;
- authorize unrestricted shell or network access;
- require persistent OpenCode sessions or `serve` mode;
- alter ContextNeed, ContextResolver, ContextView or Knowledge Search;
- alter Artifact approval, GateEvaluation, StageOutcome or Transition semantics;
- change Benchmark 006 behavior;
- require a broad refactor of all existing executor adapters before OpenCode can
  be implemented.

## Required regression proof

An implementation derived from this ADR must prove at least:

1. OpenCode is selected through the existing execution-policy/binding path and
   the lifecycle remains OpenCode-neutral;
2. `CapabilityBinding`, OpenCode executor implementation and adapter remain
   distinct contracts/implementation boundaries;
3. `ExecutionContextEnvelope` reaches the executor without conversion to a
   `PlanStep` as the canonical semantic source;
4. OpenCode returns a normalized `ExecutionResult` and cannot directly mutate
   governed lifecycle state;
5. provider/model identifiers are pass-through configuration only when
   explicitly selected, with no silent default invented by AgentsOrch;
6. binary availability is distinguishable from governed compatibility;
7. unsupported configuration-isolation environments fail closed before model
   execution;
8. repository/user OpenCode configuration cannot widen effective permissions or
   inject hidden agents/plugins/MCP/tools into a governed execution;
9. a CLI version without non-argv prompt transport is available but not
   `governed_execution_supported`;
10. read-only execution cannot edit files or execute shell commands;
11. filesystem workspace-write does not implicitly grant shell execution;
12. external-directory access remains denied without an explicit grant;
13. direct web/search tools remain denied without an explicit grant;
14. subagent/task/skill/plugin behavior is unavailable by default;
15. headless execution contains no unresolved interactive `ask` permission path;
16. prompt/context transport does not leak raw content through process argv,
    AgentsOrch preview, receipt or audit persistence;
17. structured success, failure and unknown-event cases normalize safely;
18. hidden reasoning/thinking is not required or persisted as `ExecutionResult`;
19. timeout and cancellation preserve the shared runner semantics;
20. execution is stateless by default and does not reuse user sessions;
21. provider/model transport remains distinguishable from direct web tool access;
22. replay performs no OpenCode/provider side effects;
23. Codex, GitHub Copilot and other existing executor paths do not regress merely
    because OpenCode is added.
