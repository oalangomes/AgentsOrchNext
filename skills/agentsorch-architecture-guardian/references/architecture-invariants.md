# AgentsOrch Architecture Invariants

These invariants are review criteria for developing AgentsOrch itself. They are not runtime configuration and must not be imported by the product core.

## AG-01 — Context-first core

The central operational asset is governed state/context, not an agent prompt or agent catalog.

Canonical direction:

```text
Sources of truth
  -> Context Providers
  -> EvidenceCandidate[]
  -> Context Resolver
  -> Canonical Context State
  -> Context Profile / Projector
  -> bounded ContextView
  -> Executor
  -> Result
  -> State Reducer / replayable events
```

A change must not make `AgentDefinition` or an agent registry a required dependency of this path.

## AG-02 — Sources provide truth; providers normalize evidence

Providers retrieve and translate source material into a common evidence contract. A provider must not decide final truth, global authority, canonical state, or what the executor ultimately sees.

Final selection, authority/trust policy, deduplication, conflict handling, and global limits belong to governed resolution/composition layers.

## AG-03 — Authority beats convenience

A generated, summarized, structured, indexed, cached, or derived representation does not gain authority merely because it is easier to consume.

When equivalent representations compete, preserve the more authoritative/canonical source unless an explicit, validated equivalence contract safely permits replacement. Keep provenance either way.

## AG-04 — Provenance is first-class

Selected evidence must preserve enough provenance to explain where it came from, including source/reference identity and relevant revision/checksum/relationship metadata when available.

Derived artifacts must identify what they were derived from. Filename or directory location alone must never grant authority.

## AG-05 — Distinct artifacts keep distinct lifecycles

Do not collapse these concepts into one giant context object:

- Demand: what is wanted;
- ExecutionPlan: intended path;
- CanonicalContextState: what is known now;
- ContextProfile / ContextView: what this execution needs to see;
- Invocation: what/how to execute;
- Result: execution output;
- Events: what happened;
- Evidence: how the runtime knows;
- Receipt: what actually executed;
- Memory: what is intentionally worth surviving beyond the run.

## AG-06 — ContextProfile is a projection strategy, not an agent persona

Profiles describe information needs, budgets, projection, capabilities, and write constraints. They must not silently become domain-agent identities or behavior prompts.

## AG-07 — No builtin engineering/domain agents in the core MVP

The runtime must work with zero builtin engineering/domain agents. Repository-owned or future optional agents may exist as extension concepts, but the core execution path cannot depend on them.

Development-only Codex/OpenAI skills under `skills/` are tooling for building the repository and must not be registered into AgentsOrch runtime defaults.

## AG-08 — Executors remain interchangeable

Codex, GitHub Copilot, Claude, or future coder executors may differ in adapters, but core context/state semantics must not change based on executor identity.

Do not hide executor-specific policy inside Resolver, State, or Projector contracts.

## AG-09 — Retrieval is bounded, deterministic where promised, and diagnosable

Query planning, routing, ranking, limits, and fallback must expose enough audit data to explain selection and discard behavior.

Encounter order must not accidentally become relevance. Global limits must not silently turn lexicographic order into truth. Any bounded corpus boundary must be explicit in telemetry.

## AG-10 — Evidence requirements do not bypass relevance

Coverage requirements express information needs, not quotas that force irrelevant evidence into context.

A requirement can remain unsatisfied. The runtime must surface the gap instead of pretending low-quality evidence satisfies it.

Targeted retrieval must remain bounded and capability-aware, and final selection remains global Resolver policy.

## AG-11 — ContextView is bounded and projection loss is visible

The Projector decides what reaches the executor within explicit budgets. Required/canonical evidence must not disappear silently.

Compaction and truncation must preserve meaning and provenance, and projection telemetry must report omitted/truncated items and lost coverage requirements.

## AG-12 — Repository knowledge is repository-owned, not automatically trusted

Structured inventories, dependency maps, generated docs, contracts, or indexes may accelerate discovery, but their authority depends on explicit source policy and evidence evaluation.

Freshness states such as `fresh`, `stale`, `unknown`, `missing`, and `invalid` must reflect observable proof. Missing proof must never be upgraded to `fresh` merely because an expected checksum/revision was configured.

Refresh and validator command contracts may be planned/audited, but retrieval must not execute commands implicitly.

## AG-13 — Replay does not repeat effects

Replay reconstructs state from persisted artifacts/events. It must not rerun providers, network calls, executors, refresh generators, validators, or other external effects.

New semantic events require deterministic reducer behavior and regression coverage.

## AG-14 — Network and cross-repository access are governed

External calls and cross-repository traversal require explicit policy. Empty allowlists must not mean global access, and blocked calls must remain observable in artifacts.

No credential, token, or secret may be persisted in run artifacts or repository configuration.

## AG-15 — Runtime does not pretend to know benchmark ground truth

Precision, recall, Context Escape Rate, projection recall against labeled truth, and similar measures belong to offline evaluation unless the runtime genuinely has the labels as an explicit input.

Operational telemetry may measure counts, latency, budgets, coverage, and selection reasons without inventing truth labels.

## AG-16 — Benchmarks become general regressions, not product hints

When a benchmark reveals a failure, preserve the failure mode as a deterministic fixture/test whenever practical.

Do not hardcode benchmark-specific source names, issue numbers, domain answers, ranking exceptions, or aliases merely to improve a measured result. A regression should prove a general property.

## AG-17 — Missing information remains missing

The runtime may report unresolved references, missing evidence, stale artifacts, provider unavailability, or projection loss. It must not synthesize confidence or silently substitute a weaker source just to complete the pipeline.

## AG-18 — Configuration declares policy; it does not become a god object

Configuration should compose runtime behavior through typed contracts and defaults. Avoid accumulating unrelated orchestration, source truth, hidden behavior, or domain-specific decisions in one central configuration module/file.

## AG-19 — Development tooling stays outside product semantics

`AGENTS.md`, Codex rules, repository skills, review helpers, local scripts, and CI helpers may accelerate development of AgentsOrch. Their existence must not imply that AgentsOrch itself ships or requires those agents/skills.

When development tooling needs product context, it reads repository contracts; the product core must not import development tooling.

## AG-20 — Prefer explicit contract evolution over silent semantic drift

When a change alters persisted schemas, selection semantics, state events, authority/trust behavior, replay, or public CLI/runtime contracts, make the evolution explicit, additive/backward-compatible where promised, documented, and regression-tested.
