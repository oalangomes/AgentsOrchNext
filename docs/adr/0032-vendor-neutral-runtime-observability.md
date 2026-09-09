# ADR 0032: Vendor-neutral runtime observability

## Status

Proposed.

Tracking issue: #128.

Parent epic: #127.

## Context

AgentsOrch is a governed runtime for configurable engineering lifecycles. Its
authoritative path is lifecycle-first and stateful:

```text
Demand
  -> LifecycleInstance
  -> StageInstance
  -> ContextNeed[]
  -> Context Resolution
  -> ContextView
  -> ExecutionContextEnvelope
  -> Execution
  -> Artifact / Evidence / Gap proposals
  -> Validation / GateEvaluation
  -> StageOutcome / Transition
  -> Domain Events
  -> CanonicalDemandState
```

The runtime already preserves auditability through persisted Demand events,
artifacts, receipts, checksums, provenance and deterministic replay. Those
records explain what governed facts were accepted and why state changed.

That does not answer all operational questions.

As the runtime expands across mutable executions, multiple providers,
heterogeneous retrieval backends, bounded context resolution, scoped stages and
future QA/Delivery slices, operators also need to understand questions such as:

- where latency is spent inside a Run;
- which stage or resolution step is failing operationally;
- how often required ContextNeeds remain unresolved;
- how often reuse avoids retrieval;
- which providers are slow, unavailable or exhausting budgets;
- how much evidence enters and leaves projection;
- where required projection coverage is lost;
- how long executor calls take;
- which executor/binding/model is associated with a concrete invocation;
- where retries, timeouts and cancellations occur;
- which gates or lifecycle stages are frequently blocked;
- whether runtime performance regressed after a release.

These are observability questions. They are not canonical-state questions.

Without an explicit boundary, future implementation can drift in several unsafe
directions:

- storing operational telemetry inside CanonicalDemandState;
- treating Grafana, Datadog or another observability backend as a runtime dependency;
- deriving lifecycle decisions from dashboard/query results;
- duplicating Domain Events as a second authoritative event stream;
- putting OpenTelemetry or backend-specific observability types into canonical contracts;
- exporting raw prompts, context, source code or HumanInput content;
- creating provider-specific metric names that make backends non-replaceable;
- opening one trace for the lifetime of a Demand, even when that Demand may
  span days or weeks;
- replaying historical telemetry as if providers/executors had executed again.

AgentsOrch therefore needs a deliberate observability architecture before
instrumentation becomes widespread.

## Decision

AgentsOrch will support **vendor-neutral, non-authoritative runtime
observability** through an infrastructure-only telemetry boundary.

Observability is explicitly separate from governed audit/state:

```text
                          Governed Runtime
                                |
                 +--------------+--------------+
                 |                             |
                 v                             v
       Domain Events / Audit              Telemetry
                 |                             |
                 v                             v
       CanonicalDemandState          infrastructure boundary
                                               |
                                      +--------+--------+
                                      |                 |
                                     Noop          OpenTelemetry
                                                        |
                                                       OTLP
                                                        |
                                          +-------------+-------------+
                                          |             |             |
                                       Datadog       Grafana       other backend
```

The core invariant is:

```text
observable fact != governed authority
```

Telemetry may describe a runtime decision or operation. It never makes that
decision authoritative.

### 1. Observability is not canonical state or audit

The following distinctions are normative:

```text
Observability != Domain Event
Observability != Audit Record
Observability != Receipt
Observability != CanonicalDemandState
```

Domain Events remain the replayable record of governed state changes. Artifacts,
receipts, evidence, provenance and checksums remain the durable explanation of
accepted execution/state facts.

Telemetry is operational data. It may be sampled, aggregated, retained for a
different period, exported externally or unavailable without changing the
semantic truth of a Demand.

Telemetry therefore cannot:

- satisfy a ContextNeed;
- grant evidence authority/trust;
- approve an Artifact;
- create or resolve a Gap;
- decide a GateEvaluation;
- choose a StageOutcome;
- select/apply a Transition;
- select an executor/provider/binding;
- expand permissions;
- mutate CanonicalDemandState;
- become input to deterministic replay.

A dashboard, monitor, observability-backend query, OTel collector result or metric threshold
has no lifecycle authority merely because it exists.

If a future organization needs a compliance control whose absence must block
work, that control belongs in governed policy/audit/validation semantics, not in
this observability channel.

### 2. Telemetry boundary

AgentsOrch will introduce a small internal infrastructure boundary, currently
named `TelemetrySink`.

The name is implementation-level, not a new canonical lifecycle primitive.

Conceptually:

```text
runtime/application boundary
        |
        v
TelemetrySink
  |- span / trace operation
  |- counter
  `- histogram
```

The interface must be intentionally small and typed enough to support:

- span lifecycle;
- safe attributes;
- counters;
- histograms;
- error/status recording;
- correlation context.

It must not expose vendor SDK types to lifecycle, context, state, provider or
executor contracts.

The default implementation is a no-op sink. With observability disabled, no
external telemetry client/exporter is created and no network export is
attempted.

The sink is not persisted into Demand state and is not serialized into
ExecutionContextEnvelope, Artifact, ContextView or Domain Events.

### 3. OpenTelemetry is the first implementation

OpenTelemetry is selected as the first telemetry implementation because it
provides a vendor-neutral traces/metrics model and OTLP export path.

The intended implementation shape is:

```text
AgentsOrch
  -> TelemetrySink
     -> OpenTelemetry adapter
        -> OTLP
           -> collector / backend
```

OpenTelemetry is an implementation dependency behind the telemetry boundary,
not part of canonical lifecycle/context/execution semantics.

Where practical, OpenTelemetry SDK/exporter packages should remain optional so
the base runtime can operate without observability dependencies installed.

The runtime may use an in-memory/console exporter for deterministic tests and
local development.

### 4. OTLP is the preferred external export protocol

OTLP is the preferred external export path.

Backend-specific SDKs are not the default integration strategy.

For the free/self-hosted reference environment, OTLP is routed through Grafana
Alloy or an OpenTelemetry Collector to signal-specific storage:

```text
AgentsOrch
  -> OpenTelemetry
     -> OTLP
        -> Grafana Alloy / OpenTelemetry Collector
             |- traces  -> Tempo
             `- metrics -> Prometheus / Mimir

Grafana
  |- queries Tempo for traces
  `- queries Prometheus / Mimir for metrics
```

Managed backends remain alternate OTLP destinations:

```text
AgentsOrch -> OpenTelemetry -> OTLP -> Grafana Cloud
AgentsOrch -> OpenTelemetry -> OTLP -> Datadog
AgentsOrch -> OpenTelemetry -> OTLP -> other compatible backend
```

The self-hosted Grafana reference stack is therefore not modeled as a single
"single Grafana backend" for every signal. Tempo is the trace store; metrics use
Prometheus or Mimir; Grafana is the visualization/query layer; Alloy or an OTel
Collector handles ingestion/routing.

Changing the external backend or storage composition must not require changing
lifecycle, ContextNeed, Context Resolver, projection, Envelope, gate, state or
replay semantics.

A direct backend-specific integration may be added only if a later ADR proves
that OTLP cannot satisfy a required operational capability. Such an adapter
still cannot gain canonical authority.

### 5. Grafana OSS stack, Grafana Cloud and Datadog are supported targets, not runtime dependencies

The **Grafana OSS observability stack** is the preferred free/self-hosted
reference environment for this epic:

```text
AgentsOrch
  -> OpenTelemetry
     -> OTLP
        -> Grafana Alloy / OpenTelemetry Collector
             |- traces  -> Tempo
             `- metrics -> Prometheus / Mimir
                                |
                                +----+
                                     |
Grafana <-----------------------------+
  `---------------------------------> Tempo
```

The exact self-hosted metric store may be Prometheus for a smaller local setup
or Mimir when a scalable Grafana-native metrics backend is justified. That
choice is operational and does not change AgentsOrch telemetry semantics.

**Grafana Cloud** is a managed OTLP-compatible alternative using the same
AgentsOrch semantic conventions.

**Datadog** remains an additional supported external/commercial backend through
the same OpenTelemetry/OTLP boundary.

Backend-specific concerns remain outside core semantics:

- backend credentials/API keys where applicable;
- Grafana Alloy, OpenTelemetry Collector, Tempo, Prometheus/Mimir or Datadog
  Agent/Collector deployment;
- dashboard definitions;
- monitor/alert definitions;
- backend-specific service/environment tags;
- retention/query configuration.

No Grafana Cloud, Grafana OSS component or Datadog credential, API key or
secret is stored in Demand state, artifacts, receipts or repository-owned
canonical configuration.

The base runtime must remain functional when any observability target is absent,
disabled, unreachable or replaced.

### 6. Trace lifetime follows Run, not Demand

A `Demand` is long-lived and may survive many attempts, pauses, human inputs,
revisions and executions.

A `Run` is one attempt/session to advance that Demand.

Therefore the default tracing model is:

```text
Trace = Run
```

Conceptually:

```text
agentsorch.run
  |
  +-- lifecycle.advance
  |
  +-- stage
  |
  +-- context.need
  |     |
  |     +-- context.resolve
  |     +-- provider.search
  |     +-- context.satisfaction
  |     `-- context.project
  |
  +-- execution.prepare
  +-- executor.invoke
  +-- artifact.validate
  +-- gate.evaluate
  +-- transition.resolve
  `-- state.commit
```

A Demand or LifecycleInstance correlates multiple traces through safe
attributes/links. They are not represented as one indefinitely open trace.

Execution is a concrete child operation and retains its own identity.

### 7. Correlation uses existing AgentsOrch identities

Where available, traces/spans may carry safe correlation attributes for:

- Demand id;
- LifecycleInstance id;
- Run id;
- StageInstance id;
- Execution id;
- ContextView id/checksum;
- provider/binding/executor identity;
- normalized operation/outcome/failure category.

These identifiers do not gain authority through telemetry.

High-cardinality identifiers are appropriate for trace correlation where
needed, but must not be copied blindly into metrics labels.

### 8. Semantic conventions are AgentsOrch-owned and vendor-neutral

Telemetry names are stable product/runtime vocabulary, not backend vocabulary.

Preferred namespace:

```text
agentsorch.*
```

Examples:

```text
agentsorch.run
agentsorch.lifecycle.advance
agentsorch.stage
agentsorch.context.need
agentsorch.context.resolve
agentsorch.context.provider
agentsorch.context.project
agentsorch.execution
agentsorch.validation
agentsorch.gate
agentsorch.transition
agentsorch.state.commit
agentsorch.replay
```

Provider/executor identity belongs in attributes:

```text
provider.type = solr
provider.type = opensearch
provider.type = qdrant

executor.type = codex-cli
executor.type = copilot-cli
executor.type = opencode-cli
```

The contract must not require names such as:

```text
datadog.solr.query.time
datadog.codex.tokens
```

because those names encode replaceable implementations into product telemetry
semantics.

### 9. Context and retrieval telemetry remains non-authoritative

Observability may report bounded operational facts such as:

- number of ContextNeeds;
- ContextNeed status;
- reuse versus provider resolution;
- provider call duration/status;
- candidate counts;
- selected evidence counts;
- request/provider budget usage;
- exhaustion category;
- projection input/output counts;
- projection budget;
- required/optional projection loss;
- bounded follow-up rounds/calls.

It must not convert those observations into runtime authority.

In particular:

- retrieval score does not become evidence authority;
- vector similarity does not become lexical grounding;
- a telemetry counter does not satisfy a ContextNeed;
- offline benchmark ground truth does not become a runtime telemetry label unless
  it was explicitly provided as an evaluation input outside normal runtime.

This preserves ADR 0027, ADR 0030 and the current Context Resolver distinction
between retrieval, admissibility, satisfaction and projection.

### 10. Executor telemetry remains outside Envelope semantics

The ExecutionContextEnvelope remains executor-independent.

Telemetry may report operational invocation metadata already available at the
binding/invocation/receipt boundary, for example:

- binding/executor implementation identity;
- model identity where explicitly configured/observed;
- duration;
- status;
- timeout/cancellation;
- retry count;
- trustworthy input/output token usage when provided by the adapter;
- cost only when an approved policy or provider result can explain how it was
  calculated.

These fields do not move into the semantic Envelope merely because they are
useful for telemetry.

### 11. Privacy and content minimization are default-deny

Observability must not export raw governed content by default.

The default deny set includes:

- model prompt/input body;
- ContextView content;
- source code/document body;
- HumanInput content;
- Artifact payload;
- SourceArtifact payload;
- full ExecutionContextEnvelope payload;
- secrets, credentials, authorization headers or tokens;
- raw environment values;
- connection strings containing credentials.

Safe references/digests/counts are preferred:

```text
context_view.id
context_view.checksum
context.item_count
context.token_count
evidence.count
projection.coverage_lost_count
```

If a future debugging mode allows richer payload capture, it requires an
explicit opt-in design with redaction, classification and retention semantics.
That behavior is outside this ADR.

### 12. Metric cardinality is bounded

Metrics are intended for aggregation and alerting.

Therefore dimensions must be low/bounded-cardinality by default, such as:

- lifecycle/stage definition ref where bounded;
- role/capability kind;
- provider type;
- executor/binding type;
- status/failure category;
- resolution strategy;
- ContextNeed kind where organization configuration bounds the set.

The following are not default metric labels:

- Demand id;
- Run id;
- StageInstance id;
- Execution id;
- arbitrary source path;
- query text;
- symbol text;
- repository file names;
- user-provided strings.

Those values may appear in traces where correlation/debugging requires them and
privacy policy permits.

### 13. Failure semantics

Observability must remain operationally visible without becoming lifecycle
authority.

There are two different failure moments:

#### Configuration/bootstrap failure

An explicitly enabled invalid observability configuration may fail typed
configuration validation before a Run starts. Invalid configuration must not be
silently interpreted as a different backend.

#### Live export failure

After runtime execution begins, exporter/backend/network failure:

- does not mutate CanonicalDemandState;
- does not change ContextNeed satisfaction;
- does not change Artifact/Gate/StageOutcome/Transition semantics;
- does not trigger provider/executor retries on behalf of observability;
- does not roll back a successful governed state transition.

The telemetry subsystem should expose its degraded/export failure through safe
diagnostics/logging where possible.

Telemetry code itself must be isolated so adapter/exporter exceptions do not
escape into governed runtime decisions.

### 14. Replay semantics

ADR 0024/AG-13 remain authoritative: replay repeats no external effects.

Replay does not:

- call telemetry backends to recreate old traces;
- synthesize provider/executor spans from historical events as though those
  operations just ran;
- rerun OTel exporters for historical runtime actions.

A replay invocation may emit a new operational trace/span describing the replay
operation itself:

```text
agentsorch.replay
```

That trace must be distinguishable from the historical Run(s) reconstructed by
replay and must not imply that original effects were repeated.

### 15. Domain Events are not repurposed as the telemetry transport

AgentsOrch does not replace telemetry instrumentation with:

```text
DemandEvent -> external observability backend
```

as the mandatory architecture.

Domain Events and telemetry have different retention, sampling and authority
semantics.

The event stream may be analyzed offline by separate tooling, but this ADR does
not make external observability delivery part of event persistence or state
reduction.

Instrumentation is applied at stable runtime boundaries and may correlate to
domain-event IDs/sequence where useful.

### 16. Instrument stable boundaries, not every function

Instrumentation should concentrate on semantically meaningful runtime
boundaries:

- Run;
- Stage;
- ContextNeed derivation/resolution;
- context provider calls;
- projection/coverage;
- execution;
- validation;
- GateEvaluation;
- Transition;
- state/event commit;
- replay operation.

The implementation should prefer wrappers/decorators around replaceable
provider/executor boundaries where that avoids duplicating instrumentation in
every concrete backend.

For example:

```text
Context Resolver
      |
      v
ObservedContextProvider
      |
      v
Solr / OpenSearch / Qdrant / ...
```

and:

```text
Lifecycle runtime
      |
      v
ObservedLifecycleExecutor
      |
      v
Codex / Copilot / OpenCode / ...
```

The exact wrapper names are implementation details. The invariant is that
provider/executor replacement must not require a new telemetry semantic model.

### 17. Configuration is infrastructure configuration

The exact persisted/human configuration shape is intentionally not frozen by
this ADR.

The following semantics are required:

```text
observability disabled
  -> no external exporter/client
  -> no network export
  -> runtime behavior unchanged

observability enabled
  -> select telemetry implementation/export path
  -> validate config
  -> emit bounded telemetry
```

OpenTelemetry standard environment variables should be reused where practical
instead of duplicating every exporter setting into AgentsOrch-owned product
configuration.

Credentials remain external secret/environment concerns.

### 18. Logs are not required for the first slice

The first implementation focuses on:

- traces;
- metrics.

Structured log correlation may be added later using the same correlation and
privacy rules.

This avoids coupling the initial architecture to one logging pipeline while
still enabling operational tracing and metrics.

## Implementation plan

Implementation is incremental and tracked under epic #127.

### Slice 1 — infrastructure boundary and semantic conventions

Issue #129.

- introduce the internal telemetry boundary;
- add no-op default;
- define provider-neutral span/metric names and attributes;
- centralize safe attribute handling;
- prove disabled-path behavioral parity.

### Slice 2 — OpenTelemetry / OTLP

Issue #130.

- implement OpenTelemetry traces/metrics adapter;
- support bounded export lifecycle and sampling;
- support OTLP;
- use deterministic in-memory/local exporters for tests;
- keep Datadog absent from core runtime code.

### Slice 3 — lifecycle instrumentation

Issue #131.

- instrument Run/Stage/Context/Execution/Gate/Transition/state boundaries;
- correlate using existing runtime identities;
- preserve replay semantics.

### Slice 4 — context/retrieval/executor telemetry

Issue #132.

- expose reuse, provider, budget, projection and executor operational facts;
- use provider/executor identity as attributes;
- preserve retrieval/satisfaction/authority distinctions.

### Slice 5 — Grafana OSS stack, Grafana Cloud and Datadog

Issue #133.

- provide a free/self-hosted reference path using Grafana + Tempo +
  Prometheus/Mimir with Alloy or an OpenTelemetry Collector;
- configure the same OTLP semantic signals for Grafana Cloud and Datadog;
- provide dashboards/monitoring guidance;
- prove that changing or removing any backend requires no governed-runtime
  semantic change.

### Slice 6 — promotion/safety gate

Issue #134.

- prove enabled/disabled semantic parity;
- prove exporter failure isolation;
- prove privacy deny rules;
- review metric cardinality;
- measure overhead;
- prove replay behavior.

## Required regression proof

Before the epic can be considered implemented:

1. base runtime works with observability disabled;
2. disabled mode performs zero external export calls;
3. enabled versus disabled telemetry produces identical governed state for
   deterministic fixtures;
4. exporter/backend failure cannot alter Demand state/events/outcomes;
5. telemetry cannot cause provider/executor invocation;
6. telemetry cannot satisfy ContextNeed or Gate policy;
7. Run traces correlate Stage/Context/Execution/Gate/Transition operations;
8. required unresolved ContextNeed paths show zero executor invocation;
9. replay performs zero provider/executor effects and no synthetic historical
   telemetry replay;
10. sensitive/raw content is absent from default telemetry;
11. secrets/credentials are absent from telemetry and Demand artifacts;
12. metric dimensions pass cardinality review;
13. provider replacement does not require new metric names;
14. executor replacement does not require new metric names;
15. Grafana OSS, Grafana Cloud and Datadog targets can each be disabled/replaced without governed-runtime semantic changes;
16. telemetry overhead is measured and documented;
17. no benchmark-specific ground truth or vocabulary leaks into production
    telemetry.

## Alternatives considered

### Integrate backend-specific Grafana/Datadog SDKs directly throughout the runtime

Rejected.

It would couple the runtime to one backend, encourage vendor-specific names and make observability replacement unnecessarily invasive. Grafana OSS components, Grafana Cloud and Datadog remain supported targets through the OpenTelemetry/OTLP boundary.

### Use OpenTelemetry APIs directly in every runtime component

Not selected as the primary architecture.

OpenTelemetry is vendor-neutral, but spreading its API/types through lifecycle,
context, state and executor boundaries still creates infrastructure coupling
and makes no-op/testing/failure isolation harder to govern. A small internal
telemetry boundary keeps the core independent while allowing the OTel adapter to
remain thin.

### Treat Domain Events as the observability stream

Rejected as the mandatory approach.

Domain Events are authoritative/replayable governed facts. Observability has
different sampling, retention, aggregation and failure semantics. Collapsing the
two would either weaken event guarantees or make telemetry availability part of
state mutation.

### One trace per Demand

Rejected.

Demand is long-lived and may pause/resume across many Runs. A Run is the natural
bounded operational trace, with Demand/LifecycleInstance used for correlation.

### Make telemetry export failure block lifecycle execution

Rejected for observability.

If an organization requires mandatory proof/recording before work may proceed,
that requirement belongs to governed audit/compliance/validation policy. A
telemetry backend outage must not silently become lifecycle policy.

### Make observability a Capability/CapabilityBinding

Rejected.

Telemetry is infrastructure around execution, not work requested by a
Stage/Role and not an executor-selectable semantic capability. Modeling it as a
Capability would blur the lifecycle boundary and risk telemetry gaining
execution authority.

## Consequences

Positive:

- runtime behavior becomes diagnosable across lifecycle/context/execution
  boundaries;
- Grafana OSS, Grafana Cloud and Datadog can be used without any of them becoming part of product semantics;
- OTLP keeps the external backend replaceable;
- Run-scoped traces align with existing Demand/Run/Execution distinctions;
- ContextNeed reuse, provider latency, projection loss and executor behavior
  become operationally measurable;
- telemetry can evolve alongside #44-#46 and #113-#123 without changing those
  semantics;
- observability failures cannot corrupt governed state;
- privacy/cardinality rules are established before broad instrumentation.

Costs:

- another infrastructure boundary and optional dependency set must be
  maintained;
- semantic conventions require governance/version discipline;
- high-cardinality traces and metrics require different attribute policies;
- instrumentation adds runtime overhead that must be measured;
- Grafana OSS components (Grafana, Tempo, Prometheus/Mimir and Alloy), Grafana Cloud, Datadog and collector deployment remain operational concerns outside the base runtime;
- dashboards are useful operational artifacts but are not canonical truth.

## Explicit non-goals

This ADR does not:

- implement telemetry code;
- change lifecycle #44-#46 semantics;
- change retrieval #113-#123 semantics;
- change ContextNeed satisfaction;
- change Projection v3;
- change Gate/StageOutcome/Transition authority;
- replace Domain Events, audit records or receipts;
- make OpenTelemetry, Grafana OSS components, Grafana Cloud or Datadog mandatory base-runtime dependencies;
- define a universal logging platform;
- export raw prompts/source/context by default;
- introduce telemetry-driven executor/provider routing;
- make observability-backend evaluations canonical runtime gates;
- move offline benchmark ground truth into production runtime telemetry.
