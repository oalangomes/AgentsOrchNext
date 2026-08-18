# Exec plan — Issue #40: Slice 01 Entry admission + Solution Definition

status: complete
issue: #40
pr: #52 — ready for merge
owner: Codex

## Goal

Prove the first functional, configuration-driven lifecycle slice: a governed
SourceArtifact is admitted before any lifecycle/stage creation; the admitted
Demand reaches its configured first StageInstance; derived ContextNeeds are
resolved/projected before an immutable executor-independent envelope; generic
policy and artifact mechanics produce, validate, gate, approve and transition
configured outputs; replay reconstructs the same state without effects.

This document is the authoritative final execution record for #40. Detailed
intermediate Architecture Guardian reviews from the remediation rounds remain
available in git history; this version consolidates their final decisions and
evidence so historical superseded verdicts cannot be mistaken for current
status.

## Authority and required reading

- `docs/document-authority.md`
- `docs/adr/0018-new-project-v1-and-execution-policy.md`
- `docs/adr/0019-new-project-slice-01-solution-definition.md`
- `docs/lifecycle-definition.md`
- `docs/context-need.md`
- `docs/role-profile-v2.md`
- `docs/execution-context-envelope.md`
- `docs/artifact-contract.md`
- `docs/canonical-demand-state.md`
- `docs/gates-loops-engineering-harness.md`
- `docs/lifecycles/new-project-v1.md`
- `docs/lifecycles/new-project-v1-slice-01-solution-definition.md`
- `docs/schemas/v1/`, `docs/schemas/v2/`, `docs/schemas/v3/`, `docs/schemas/v4/`
- `docs/reference-packs/new-project-v1/`

## Boundary

### Starts with

Slice 0 / #38: Demand-keyed canonical state, versioned lifecycle/stage
contracts, deterministic replay, synthetic lifecycle execution and reference
pack structural validation are available.

### Ends with

The generic runtime executes a configured lifecycle entry and configured
multi-output first Stage through admitted source, governed context, binding
selection, proposals, validation, child/composite gates, approval, completed
StageOutcome and TransitionResolver release of `functional-design` as READY.

The Slice ends there. Functional Design is not executed by #40.

## Non-goals / forbidden expansion

- Functional Design execution, BDD, Technical Discovery, fan-out/join and
  lifecycle backward loops.
- Selective per-artifact correction/supersession (Slice 02).
- First-class Gap routing and `outcome_gate_refs` behavior from later slices.
- A workflow/DAG engine or lifecycle-specific runtime registry.
- Real provider/model/LLM execution, source mutation, publication or an
  approval framework beyond current contract mechanics.
- Domain classes or core branches that name reference-pack artifacts, roles,
  stages or lifecycle IDs.

## Frozen decisions and invariants

- Entry is lifecycle admission, not a Stage. Admission failure is auditable but
  creates no LifecycleInstance, StageInstance, envelope, execution or proposal.
- SourceArtifact remains authoritative; content is not duplicated into
  CanonicalDemandState and media type is never inferred from a filename.
- Historical SourceArtifact checksums remain valid through checksum version 1;
  new auditable source fields are covered by checksum version 2.
- ContextNeed evolves EvidenceRequirement, RequirementSatisfaction,
  ContextResolver and ContextProjector instead of creating a parallel context
  system.
- ContextNeed is a governed knowledge delta, not every RoleProfile preference.
- Required ContextNeed satisfaction must survive ContextProjector coverage.
- ContextNeed preserves the canonical minimum alignment threshold rather than
  weakening EvidenceRequirement semantics.
- HumanInput is factual evidence, not Approval, Decision or GateOutcome.
- An insufficient HumanInput leaves its ContextNeed unresolved, PendingAction
  open and Stage blocked. It must not create a false `stage.ready` audit event.
- `stage.ready(reason=block_resolved)` may occur only after the relevant Need is
  satisfied and PendingAction is resolved.
- RoleProfile is a versioned organizational function; execution binding is
  selected only by organization-owned ExecutionPolicy.
- ExecutionContextEnvelope is immutable and executor-independent. ECE v4
  preserves v3 multi-output/context semantics and separates required input
  contract refs from concrete governed input refs.
- ECE v4 keeps strict expected ArtifactContract shapes and requires canonical
  `id@positive-version` input contract references.
- Artifact validation, GateEvaluation, approval, StageOutcome and Transition
  are distinct. Executor-reported PASS/outcome/target has no governance
  authority.
- `NEEDS_REVISION` is a GateEvaluation/local correction condition, not a
  StageOutcome or transition.
- `BLOCKED` is an operational StageInstance state, not a StageOutcome.
- Correction is bounded by StageDefinition policy and counted per StageInstance
  across Runs. Initial execution does not consume a correction attempt.
- Replay reconstructs state without invoking providers, projectors, human
  actions, validators with effects or executors.
- Core behavior is configuration-driven and vocabulary-neutral.

## Contract evolution used by Slice 01

- LifecycleDefinition v2 — explicit entry source requirements.
- StageDefinition v2 — output cardinality and correction policy.
- StageDefinition v3 — v2 plus configured context requirements; v2 rejects
  v3-only `context_need_kinds`.
- RoleProfile v2 — exact profile version, discovery defaults and positive
  projection budget.
- ContextNeed v2 — canonical statuses, lifecycle/stage scope, derivation,
  evidence refs and provenance.
- ArtifactContract v2 — typed traceability rules.
- GateEvaluation v3 — context/composite evaluations without fabricated
  artifact/report identifiers.
- ExecutionContextEnvelope v3 — exact RoleProfile/ContextView and multiple
  expected output contracts.
- ExecutionContextEnvelope v4 — v3 plus required input contract refs separated
  from concrete input instance refs, while retaining strict predecessor fields.
- CanonicalDemandState v4 — strict Slice 01 operational references.
- SourceArtifact checksum v1/v2 compatibility — historical and new source
  shapes remain distinguishable and tampering remains detectable.

## Acceptance evidence

| AC | Behavior proved | Key deterministic evidence | Status |
|---|---|---|---|
| AC-01 | Admission precedes lifecycle/stage creation and failure has zero execution effects. | `test_entry_admission_is_configured_and_failure_creates_no_lifecycle_effects`; admission policy negatives | verified |
| AC-02 | Contract evolution is lossless/strict at every published boundary. | StageDefinition v2/v3 round-trip; historical SourceArtifact checksum; strict CDS v4; `test_execution_context_envelope_v4_keeps_strict_contract_shapes` | verified |
| AC-03 | RequirementGathering remains SourceArtifact input-only. | `test_reference_pack_solution_definition_uses_source_as_input_only` | verified |
| AC-04 | ContextNeed uses the existing resolver/satisfaction/projector path and preserves governed evidence thresholds. | reuse/unresolved/delta tests; `test_context_need_preserves_canonical_minimum_alignment` | verified |
| AC-05 | Canonical ContextNeed statuses round-trip losslessly. | `test_context_need_statuses_are_lossless` | verified |
| AC-06 | Exact RoleProfile version and envelope facts are auditable. | happy path + ECE v4 contract/audit regressions | verified |
| AC-07 | Projection coverage loss blocks before envelope/execution using valid configuration. | real projector budget-loss test + zero-budget rejection | verified |
| AC-08 | HumanInput resumes same Demand/Lifecycle/Stage with correct audit ordering. | existing human resume tests + both HumanInput ordering tests in `test_lifecycle_slice01_hardening.py` | verified |
| AC-09 | ExecutionPolicy governs preferred/fallback/required-unavailable binding. | policy selection regressions | verified |
| AC-10 | Configured multi-output proposals validate against real contracts/schemas. | missing/undeclared/wrong-version/duplicate/invalid-output tests | verified |
| AC-11 | Traceability is driven by typed governed targets/relations. | broken/malformed/wrong-version target regressions | verified |
| AC-12 | Child GateEvaluations and composite ALL semantics are deterministic/auditable. | composite precedence/configuration tests | verified |
| AC-13 | `validated != approved`; only governed terminal PASS approves artifacts. | happy + negative output/gate tests | verified |
| AC-14 | NEEDS_REVISION and BLOCKED do not create forbidden StageOutcome/transition. | invalid artifact/context/binding tests + reference-pack assertions | verified |
| AC-15 | Exactly two corrections are allowed per StageInstance across Runs. | `test_correction_limit_is_stage_scoped_across_runs` | verified |
| AC-16 | Only governed completed work releases `functional-design` READY. | happy path + malicious executor + second-advance boundary test | verified |
| AC-17 | Replay preserves semantic state/checksum and repeats no effects. | replay isolation snapshots governed refs/counters/event count | verified |
| AC-18 | Alternate configuration follows the same core path with no reference-pack hardcode. | alternate configuration + vocabulary-neutral static regression | verified |

## Negative assertions

- Admission failure creates no LifecycleInstance, StageInstance, envelope,
  execution, Artifact proposal, approval, outcome, transition or executor call.
- Required unresolved or projection-insufficient context creates no runnable
  envelope/execution/proposal/approval/outcome/transition.
- Already sufficient governed knowledge avoids unnecessary provider calls.
- Blank or non-empty-but-insufficient HumanInput does not unblock the Stage.
- Insufficient HumanInput does not emit `stage.ready` or `block_resolved`.
- HumanInput with alignment below the governed EvidenceRequirement threshold
  does not satisfy a required ContextNeed merely because its knowledge type
  matches.
- Required binding unavailable creates no executor call or proposal.
- Invalid, missing, undeclared, wrong-version or duplicate output cannot be
  approved and cannot create a StageOutcome/transition.
- ECE v4 rejects arbitrary/malformed expected ArtifactContract objects and
  malformed required input contract refs.
- NEEDS_REVISION creates no StageOutcome/transition; third correction creates
  no executor call.
- BLOCKED never implies a semantic StageOutcome or lifecycle cancellation.
- Malicious executor governance claims have no authority.
- Replay creates no external side effect or new governed fact.

## Remediation history

All review rounds are resolved. Detailed superseded review text remains in git
history; this summary is the current authoritative status.

### Round 1 — resolved

Closed foundational Slice 01 issues around admission-before-aggregate,
versioned contracts, canonical ContextResolver/ContextProjector integration,
generic configuration, HumanInput provenance, traceability, future-stage
boundary, GateEvaluation semantics, causation and replay.

### Round 2 — resolved

Closed canonical resolver reuse, governed knowledge-delta derivation, strict CDS
v4 records, semantic StageOutcomes, GateEvaluation v3 round-trip, real projection
coverage, exact traceability targets and stronger replay isolation.

### Round 3 — resolved

Closed PendingAction/HumanInput consistency, StageDefinition v2 lossy boundary,
SourceArtifact checksum backward compatibility, RoleProfile budget/schema
parity and precise CDS v3/v4 compatibility wording.

### Round 4 — resolved

Closed the final audit/contract loopholes found in the last review:

1. insufficient HumanInput no longer records a false
   `stage.ready(reason=block_resolved)` before reevaluation;
2. sufficient HumanInput proves ordering
   `ContextNeed satisfied -> PendingAction resolved -> Stage ready -> Execution`;
3. ECE v4 retains strict ArtifactContract validation and canonical required
   input contract refs instead of weakening v3 fields;
4. ContextNeed -> EvidenceRequirement preserves `min_alignment_score=0.45`
   instead of neutralizing the existing satisfaction threshold;
5. runtime/status documentation identifies ECE v4 as the active Slice 01
   envelope while preserving v3 as a readable predecessor.

Regression file: `tests/test_lifecycle_slice01_hardening.py`.

## Final Architecture Guardian review

### Verdict

`PASS`

### Invariants checked

AG-01, AG-03 through AG-06, AG-08, AG-10, AG-11, AG-13, AG-17, AG-18 and
AG-20.

### Final findings

No remaining blocking or major architectural finding is known inside the #40
boundary. The final hardening specifically proves that event history does not
claim a resolved blocker before factual satisfaction, that ContextNeed does not
weaken canonical alignment semantics, and that ECE v4 is a strict semantic
successor for the fields inherited from v3.

### Scope drift

None. No Functional Design execution, later-stage behavior, selective
per-artifact correction, real provider/model policy, organization-specific
runtime branch or development tooling dependency was introduced.

## Validation

Final branch validation before this documentation-only completion update:

```text
ruff check src tests                                      PASS
mypy src/agentsorch                                       PASS
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
                                                         405 passed, 1 skipped
                                                         85.09% coverage
python -m build                                           PASS
package defaults verification                             PASS
Ubuntu core CI                                            PASS
Windows core contract CI                                  PASS
Solr integration                                          PASS
Repository guidance guardrails                            PASS
```

This final Exec Plan edit is documentation-only; required GitHub Actions for its
head must also be green before merge.

## Completion record

- final status: complete
- PR: #52
- merged PR: pending
- AC-01 through AC-18: verified
- blocker/major findings: none known within Slice 01
- residual scope: later lifecycle stages, selective artifact correction,
  providers/models and later delivery mechanics remain explicitly out of scope
- merge condition: required GitHub Actions green on the final head
