# Exec plan — Issue #41: Slice 02 Functional Design + BDD + upstream gap loop

status: complete
issue: #41
branch: feat/issue-41-slice-02
owner: implementation

## Goal

Extend the canonical configuration-driven lifecycle runtime from Slice 01 so the
same Demand can execute `functional-design`, produce independently governed
FunctionalSpecification and BddSpecification artifacts, correct only invalid
outputs, materialize a first-class architecture Gap, take a bounded configured
upstream lifecycle loop without rollback, revisit StageDefinitions as new
StageInstances, and replay the complete history deterministically.

The Slice ends when a governed Functional Design completion releases
`technical-discovery` as READY. Technical Discovery itself is not executed.

## Authority

Read in this order before implementation:

1. `docs/document-authority.md`
2. ADR 0017 — Gates, loops and Engineering Harness
3. ADR 0018 — new-project-v1 and ExecutionPolicy
4. ADR 0019 — Slice 01 Solution Definition
5. ADR 0020 — Functional Design reference pack
6. `docs/lifecycle-definition.md`
7. `docs/artifact-contract.md`
8. `docs/canonical-demand-state.md`
9. `docs/context-need.md`
10. `docs/gates-loops-engineering-harness.md`
11. `docs/lifecycles/new-project-v1.md`
12. Issue #41 plus the 2026-08-18 post-Slice-01 normative addendum
13. current reference pack and versioned schemas

Historical docs may explain provenance but cannot override the authority order.

## Starting point — capabilities inherited from Slice 01

The implementation MUST reuse rather than duplicate:

- admission-before-lifecycle creation;
- Demand-scoped event stream, reducer, optimistic state versioning and replay;
- canonical ContextNeed -> EvidenceRequirement -> ContextResolver ->
  RequirementSatisfaction -> ContextProjector path;
- reuse-before-retrieval behavior;
- PendingAction / HumanInput resume semantics;
- exact RoleProfile materialization;
- ExecutionPolicy / CapabilityBinding selection outside the Envelope;
- executor-independent ExecutionContextEnvelope v4;
- multiple expected ArtifactContracts;
- generic Artifact proposal, schema validation, GateEvaluation and approval;
- executor claims having zero governance authority;
- configured per-StageInstance correction counter across Runs;
- TransitionResolver as the only routing authority.

The current runtime intentionally executes only its configured Slice-01 entry
boundary. Slice 02 generalizes this same runtime; it does not add a second
semantic lifecycle engine.

## Slice boundary

### Starts with

A Demand whose Solution Definition has produced approved ProductBreakdown and
HighLevelSolution and released a READY `functional-design` StageInstance.

The Harness may enter through the complete Slice-01 path when proving full-loop
causality.

### Ends with

Either:

1. `functional-design` completes through `functional-ready PASS`, FS/BDD become
   approved, StageOutcome `completed` is recorded, and `technical-discovery`
   becomes READY; or
2. Functional Design produces a governed architecture Gap whose configured
   outcome gate passes and the bounded lifecycle transition revisits Solution
   Definition as a new StageInstance.

The runtime may then execute the revisited Solution Definition and create a new
current Functional Design StageInstance so the upstream loop is actually proven.
It must never execute Technical Discovery in this Slice.

## Explicit non-goals

- Technical Discovery execution.
- ImplementationUnit discovery or scoped gaps.
- fan-out/join.
- Developer mutable workspace.
- QA/Delivery execution.
- real provider/model behavior.
- generic policy DSL.
- arbitrary loop expressions.
- general workflow/DAG scheduler.
- organization-specific FS/BDD domain classes in core.
- Gherkin as a universal core contract.

## Frozen semantic decisions

### 1. Functional Specification and BDD remain organization Artifacts

Core runtime remains artifact-type agnostic.

The reference pack uses:

- `functional-specification@1`;
- `bdd-specification@1`.

The concrete Artifact revision is distinct from ArtifactContract version.

### 2. StageDefinition v4

Current v3 cannot losslessly represent outcome-specific gates.

StageDefinition v4 is defined as v3 semantics plus:

```yaml
outcome_gate_refs:
  architecture_gap:
    - architecture-gap-valid
```

Invariants:

- keys are members of `allowed_outcomes`;
- `completed` remains governed by `completion_gate_refs`;
- non-completed semantic outcomes use `outcome_gate_refs`;
- configured outcome gate refs must exist;
- `needs_revision` and `blocked` remain invalid StageOutcomes;
- v1/v2/v3 readers and mappings remain unchanged/lossless.

Reference Functional Design target:

```yaml
schema_version: 4
id: functional-design
role_profile_ref: functional@2
execution_policy_ref: functional-default
required_inputs:
  - product-breakdown@1
  - high-level-solution@1
outputs:
  - functional-specification@1
  - bdd-specification@1
output_contracts:
  - {contract_ref: functional-specification@1, cardinality: singleton}
  - {contract_ref: bdd-specification@1, cardinality: singleton}
completion_gate_refs:
  - functional-ready
outcome_gate_refs:
  architecture_gap:
    - architecture-gap-valid
allowed_outcomes:
  - completed
  - architecture_gap
max_correction_attempts: 2
context_need_kinds:
  - domain-rules
```

The concrete context delta may be adjusted only if the reference artifact
contracts prove another kind is actually required. RoleProfile preferences must
not automatically become required ContextNeeds.

### 3. GateDefinition must govern Gap without pretending Gap is Artifact

The current GateDefinition kinds do not represent first-class Gap evaluation.
Evolve the contract minimally and losslessly, preferably GateDefinition v2,
with a generic `gap` evaluation kind or equivalent explicit generic mechanism.

`architecture-gap-valid` must evaluate a canonical Gap and its governed
evidence. It must not use an Artifact-shaped fake Gap.

The reference completion tree is:

```text
functional-specification-valid
bdd-specification-valid
required-functional-context-satisfied
functional-traceability-valid
        ↓ ALL
functional-ready
```

The architecture outcome path is separate:

```text
Gap(type=architecture_gap)
        ↓
architecture-gap-valid PASS
        ↓
StageOutcome architecture_gap
```

A failed or incomplete `functional-ready` does not prevent the separately
governed architecture-gap outcome from being valid.

### 4. TransitionDefinition v2 / LifecycleDefinition v3

The current TransitionDefinition cannot carry bounded-loop policy.

TransitionDefinition v2 adds at least:

```yaml
max_uses: 2
scope_strategy: unscoped
```

for the Functional Design architecture-gap transition.

Invariants:

- `max_uses` is positive when present;
- use count belongs to one TransitionDefinition within one LifecycleInstance;
- changing Run never resets it;
- scope strategy is explicit and generic;
- the third attempted application when max_uses=2 creates no Transition and
  blocks the current StageInstance with `lifecycle_loop_limit_exceeded`;
- limit exhaustion never fabricates a PASS, outcome or destination.

LifecycleDefinition v3 preserves v2 Entry semantics and accepts the versioned
transition policy without weakening existing transition completeness checks.

### 5. StageInstance v2 and current applicability

Current StageInstance lacks scope and revisit lineage.

StageInstance v2 carries at least:

- `scope_ref` (empty/unscoped is valid here);
- `supersedes_stage_instance_ref` or an equivalent explicit lineage ref;
- existing lifecycle/stage/visit/status identity.

Semantic applicability key:

```text
(stage_ref, scope_ref)
```

A lifecycle revisit creates a new StageInstance. It never changes an old
completed StageInstance back to READY.

The current applicable StageInstance is deterministically derived from lineage:
for a given applicability key there must be exactly one history node that is not
superseded by a later node. Timestamp, tuple order and "last element" are not
canonical authority.

### 6. Artifact revision and supersession

ArtifactContract version and concrete Artifact revision are distinct.

The Slice must add the minimum versioned Artifact runtime/state semantics needed
to represent:

- concrete artifact revision/version;
- immutable old revisions;
- `supersedes_artifact_ref` / `supersedes` lineage;
- `superseded` historical status;
- deterministic current applicable revision.

Example:

```text
BDD revision 1 — invalid/validated history retained
    ↓ correction
BDD revision 2 — supersedes revision 1
```

Do not overwrite payload/status history. Do not infer current from array order.

### 7. Selective correction

The existing Stage correction count and limit are retained.

Initial execution may expect FS + BDD. A correction execution must be allowed to
expect only the invalid/stale Artifact subset.

Example:

```text
FS r1 valid/current
BDD r1 invalid
→ functional-ready NEEDS_REVISION
→ correction execution expects BDD only
→ BDD r2 valid, supersedes BDD r1
→ current stage set = FS r1 + BDD r2
```

Stage output cardinality is evaluated against the current applicable Artifact
set across StageInstance Executions, not against the outputs of each individual
correction Execution.

FS r1 may be preserved only if the governed inputs relevant to it did not
materially change. A lifecycle revisit/upstream Artifact change invalidates any
blind reuse assumption and requires new evaluation/production according to the
current context.

No Artifact approval, StageOutcome or Transition occurs while the Stage remains
in local correction.

### 8. Gap v1

Create one generic first-class versioned Gap primitive; no dict/string-only gap.

Minimum shape:

```text
id
type
origin_stage_instance_ref
affected_scope_refs[]
evidence_refs[]
status
provenance/causation
```

Rules:

- `affected_scope_refs=[]` is valid for an unscoped architecture gap;
- status supports at least `open` and `resolved`;
- resolved Gap remains in history;
- executor output may only propose a Gap candidate/evidence;
- runtime validation/canonicalization creates the governed Gap;
- `ExecutionResult.stage_outcome=architecture_gap` alone has no authority.

Add explicit Demand events and state refs for Gap creation/resolution rather
than embedding Gap payload into StageOutcome.

### 9. Decision is reused

`Decision` already exists as a canonical concept. Do not add another Decision
class with divergent semantics.

When Functional Design encounters a genuinely new organizational choice:

```text
Decision absent
→ PendingAction(type=human_decision)
→ Stage BLOCKED
```

Human resolution records the proper Decision and re-evaluates the same Stage.
Free text produced by an executor does not become an accepted Decision merely by
being present.

This Slice only needs enough deterministic Harness behavior to prove the
conceptual distinction; it does not need an LLM capable of detecting every
implicit choice in prose.

### 10. CanonicalDemandState v5

CDS v4 does not losslessly represent Slice-02 history. Introduce v5 only for the
new semantics, preserving all v4 governed facts/readers.

Expected additions include:

- `gap_refs`;
- `decision_refs` when operationally relevant;
- transition-use counters/refs;
- StageInstance lineage/current-applicability facts;
- Artifact revision/supersession refs.

Avoid embedding Artifact payloads, Gap evidence content, ContextViews or
transcripts in CDS.

### 11. Traceability across governed upstream Artifacts

The Slice-01 traceability evaluator currently validates current candidates and
SourceArtifacts. Slice 02 must extend the same generic evaluator so it can
resolve approved/current upstream Artifact content from governed stores/state.

Reference chain:

```text
RequirementGathering.requirements[].id
→ ProductBreakdown.items[].id
→ FunctionalSpecification.rules[].requirement_refs
→ BddSpecification.scenarios[].rule_ref
```

For this pack, `FunctionalSpecification.rules[].requirement_refs` is interpreted
as ProductBreakdown item references for the multi-hop chain even though the
field name is historical. Do not introduce a new FS contract version merely to
rename the field in this Slice.

FunctionalSpecification and BddSpecification remain contract identity `@1`;
their ArtifactContract configuration may use the existing traceability-capable
ArtifactContract schema version.

Broken refs at any hop prevent `functional-ready PASS`.

Only governed approved/current upstream input Artifacts are eligible as
Functional Design inputs.

### 12. One runtime path

Do not create a semantic `lifecycle_slice02.py` engine parallel to
`ConfiguredLifecycleRuntime`.

Generalize the current runtime around a generic executable-stage boundary.
Conceptually:

```text
Slice 01 boundary: [entry stage]
Slice 02 boundary: [entry stage, next configured functional stage]
```

The runtime selects the current applicable StageInstance from governed state and
configured transition history, not from hardcoded stage IDs.

The implementation must support this loop using the same path:

```text
Solution Definition SI-1
→ Functional Design SI-1
→ architecture Gap
→ Solution Definition SI-2
→ Functional Design SI-2
```

After Functional Design completes, Technical Discovery becomes READY and is not
executed by this Slice boundary.

## Reference-pack changes required

### RoleProfile

Promote the functional role to the exact versioned RoleProfile contract used by
the canonical runtime, e.g. `functional@2`, with explicit discovery defaults
and positive budget. Its context_need_kinds remain preferences, not required
Needs by themselves.

### ArtifactContracts

Keep identities:

- `functional-specification@1`
- `bdd-specification@1`

Add configured multi-hop traceability using the existing generic ArtifactContract
traceability schema where sufficient.

### Gates

Add/refine:

- `functional-specification-valid`
- `bdd-specification-valid`
- `required-functional-context-satisfied`
- `functional-traceability-valid`
- `functional-ready` composite ALL over those children
- `architecture-gap-valid` as a Gap/outcome gate

### Lifecycle transition

Functional Design architecture-gap transition becomes explicitly bounded:

```yaml
from: functional-design
outcome: architecture_gap
to: solution-definition
max_uses: 2
scope_strategy: unscoped
```

Later stages remain structural reference-pack data only; do not execute or
prematurely refine their runtime behavior in #41.

## Implementation phases

### Phase A — canonical contracts first

1. StageDefinition v4 + schema/reader/negative compatibility tests.
2. Gap v1 + schema/reader.
3. GateDefinition evolution for Gap evaluation.
4. TransitionDefinition v2 + LifecycleDefinition v3.
5. StageInstance v2 lineage/scope.
6. Artifact revision/supersession representation.
7. CDS v5 strict state schema/readers/replay projection.

No runtime loop implementation before the new contracts can represent it
losslessly.

### Phase B — generic runtime mechanics

1. Generalize executable-stage boundary/current applicable stage selection.
2. Resolve governed approved input Artifact instances/content.
3. Evaluate outcome-specific gate sets.
4. Add selective correction/current Artifact-set mechanics.
5. Add Artifact supersession events/reducer semantics.
6. Add Gap proposal -> validation -> canonicalization -> outcome gate.
7. Add transition use counting and loop-limit blocking.
8. Create revisited StageInstances with lineage.
9. Reuse solution-definition through the same generic path on upstream loop.

### Phase C — reference pack

1. Functional RoleProfile exact version.
2. Functional StageDefinition v4.
3. FS/BDD traceability configuration.
4. Functional child/composite gates.
5. architecture-gap-valid.
6. bounded lifecycle transition.

### Phase D — Engineering Harness

Prove every AC and negative assertion deterministically with fake executor/provider
boundaries only where intelligence is irrelevant.

## AC -> required proof

| AC | Required deterministic proof |
|---|---|
| AC-01 | FS and BDD are independent Artifacts in one Functional Design StageInstance. |
| AC-02 | Valid/invalid FS and BDD use the real pack schemas. |
| AC-03 | RG -> PB -> FS -> BDD multi-hop succeeds; each independently broken hop blocks completion. |
| AC-04 | ContextNeed, HumanInput, Decision/PendingAction and Gap follow distinct event/state paths. |
| AC-05 | BDD-only correction reuses unchanged valid FS and does not execute/recreate FS. |
| AC-06 | initial + exactly two automatic corrections; third correction execution absent and Stage blocked. |
| AC-07 | revised BDD gets new revision/id, supersedes old BDD, old revision remains auditable/current selection deterministic. |
| AC-08 | governed Gap v1 contains required fields; executor outcome string alone creates no Gap. |
| AC-09 | completed uses completion gates; architecture_gap uses configured outcome gate; no NEEDS_REVISION/BLOCKED StageOutcome. |
| AC-10 | no architecture_gap StageOutcome/Transition before `architecture-gap-valid PASS`. |
| AC-11 | loop transition uses count survives Runs; uses 1/2 apply, third attempt blocks with no transition. |
| AC-12 | upstream loop creates new StageInstances and artifacts; old SI/Artifact/Gap/Gates/Outcomes/Transitions remain. |
| AC-13 | current applicable SI follows explicit lineage for `(stage_ref, scope_ref)`, not timestamps/array order. |
| AC-14 | FS/BDD approve only on completed path; gap path does not artificially approve incomplete functional outputs. |
| AC-15 | NEEDS_REVISION, architecture_gap and BLOCKED produce observably distinct event histories. |
| AC-16 | replay reconstructs current/superseded artifacts, current/historical stages, gaps, counters, causation and checksum with zero effects. |
| AC-17 | alternate vocabulary/configuration proves no `functional-design` routing branch in core. |

## Golden Harness minimum

1. happy path FS+BDD -> approved -> Technical Discovery READY;
2. invalid FS only;
3. invalid BDD with valid FS preserved;
4. correction execution #1;
5. correction execution #2;
6. third correction absent + deterministic block;
7. BDD supersession/current revision;
8. unresolved required functional ContextNeed;
9. RG->PB broken hop;
10. PB->FS broken hop;
11. FS->BDD broken hop;
12. undefined organizational choice -> PendingAction human_decision, no invented Decision;
13. valid first-class architecture Gap;
14. executor outcome claim without governed Gap -> no outcome/transition;
15. gap outcome gate must PASS;
16. loop transition use #1;
17. loop transition use #2 across a different Run;
18. third loop attempt blocked;
19. Solution Definition SI-2 supersedes SI-1 as current applicable;
20. Functional Design SI-2 supersedes SI-1 as current applicable;
21. no artificial FS/BDD approval on gap path;
22. current SI selection immune to timestamp/array reordering;
23. current Artifact selection immune to array reordering;
24. replay full loop with zero provider/executor/HumanInput effects;
25. v1-v4 compatibility readers remain valid while new contract versions round-trip strictly;
26. alternate configuration with different stage/artifact/gate vocabulary follows same runtime path.

## Negative assertions

- No correction Execution may require all original Stage outputs when only an
  explicitly invalid subset needs correction.
- No current Artifact is chosen by last-write/array order alone.
- No current StageInstance is chosen by timestamp/array order alone.
- No old Artifact payload/status is overwritten by revision.
- No completed historical StageInstance is reopened in place.
- No executor-provided `stage_outcome` creates a semantic outcome by itself.
- No unvalidated Gap enters canonical state.
- No outcome gate may substitute for completion gates or vice versa.
- No transition use counter resets on Run change.
- No third bounded loop transition is written.
- No gap path approves incomplete FS/BDD merely to permit routing.
- No unapproved upstream PB/HLS is consumed as canonical Functional Design input.
- No missing behavior becomes an accepted Decision because an executor wrote text.
- No reference-pack IDs appear in generic routing/state algorithms.
- Replay invokes no executor, ContextProvider, HumanInput handling, validator with
  side effects or external action.

## Contract compatibility checklist

For every evolved contract:

- preserve old schema file unchanged;
- old reader remains green;
- old object cannot silently carry new-version-only fields;
- new reader round-trips all new semantic fields;
- malformed nested records fail strict schema validation;
- no empty-string placeholder is used for semantically inapplicable data;
- no automatic lossy upcast is claimed without a proof fixture.

Expected next versions for this Slice are per-contract, not a global generation:

- StageDefinition v4;
- GateDefinition next version only if needed for Gap kind;
- TransitionDefinition v2;
- LifecycleDefinition v3;
- StageInstance v2;
- Gap v1;
- Artifact runtime/ref next version only where revision lineage cannot fit;
- CanonicalDemandState v5.

## Architecture Guardian PRECHECK

Verdict: `PASS WITH CONCERNS`.

### Invariants at risk

- AG-01 context-first core;
- AG-03 authority beats convenience;
- AG-04 provenance/causation first-class;
- AG-05 distinct concepts remain distinct;
- AG-10 governed evidence requirements;
- AG-13 replay has no effects;
- AG-17 missing information remains missing;
- AG-18 configuration does not become a god object;
- AG-20 explicit lossless contract evolution.

### Primary concerns

1. **Parallel runtime risk** — easiest implementation is a new Slice-02 runtime;
   forbidden. Generalize the existing canonical configured runtime.
2. **Artifact version conflation** — current contract version must not be reused
   as concrete Artifact revision.
3. **Selective correction shortcut** — current per-execution cardinality logic
   cannot simply be reused for BDD-only correction.
4. **Traceability scope** — current evaluator cannot stop at current candidates;
   it must resolve governed approved upstream Artifacts.
5. **Gap/Artifact conflation** — do not serialize Gap as a fake Artifact.
6. **Outcome gate conflation** — completion gate and architecture-gap gate are
   separate authorities.
7. **Loop/current selection shortcut** — no timestamp/last-array-item authority.
8. **Unbounded loop risk** — transition use counters must be replayable and
   Demand/Lifecycle scoped.
9. **Future-slice drift** — do not execute Technical Discovery or implement
   generic scoped-gap/fan-out mechanics.

A final Architecture Guardian REVIEW is mandatory against the complete diff.

## Validation

At minimum run:

```bash
git diff --check
ruff check src tests
mypy src/agentsorch
pytest -q
pytest --cov=agentsorch --cov-branch --cov-report=term-missing -q
python -m build
python scripts/verify_repository_guidance.py
```

Additionally run focused suites for lifecycle contracts, canonical readers,
context resolution, Slice 01 regressions and the new Slice 02 Harness.

No #41 AC may be skipped, xfailed, TODO or represented by placeholder evidence.
Coverage must not regress from the post-#52 baseline without an explicit
justification unrelated to AC implementation.

## Completion rule

Only mark this plan `complete` and use `Closes #41` when:

- AC-01 through AC-17 are individually `verified`;
- PR body contains `AC -> test(s) -> evidence/file`;
- all contract evolution is lossless/versioned;
- all old Slice-01 regressions remain green;
- full loop and replay Harness are deterministic;
- no blocker/major remains in final Architecture Guardian review;
- Technical Discovery remains READY-only and unexecuted.

## Final implementation evidence — 2026-08-18

### Delivered contract evolution

- `StageDefinition v4`: lossless v3 + `outcome_gate_refs`.
- `GateDefinition v2`: generic first-class Gap evaluation without Artifact impersonation.
- `TransitionDefinition v2` / `LifecycleDefinition v3`: bounded loop policy with
  `max_uses` and explicit `scope_strategy` while preserving historical readers.
- `StageInstance v2`: explicit unscoped applicability and revisit lineage through
  `supersedes_stage_instance_ref`.
- Artifact runtime revisions: concrete `artifact_revision` and immutable
  `supersedes_artifact_ref`, independent of ArtifactContract version.
- `Gap v1`: open/resolved lifecycle, governed evidence, provenance/causation and
  checksum recomputed on status changes.
- `CanonicalDemandState v5`: Gap refs, Decision refs, transition-use counters and
  Stage/Artifact lineage/current-applicability semantics, preserving v4 readers.
- CDS schema version is persisted as an aggregate event fact and replay no longer
  infers state contract version from LifecycleDefinition version.

### Delivered runtime semantics

The existing `ConfiguredLifecycleRuntime` is the only configured lifecycle engine.
Slice 02 opts into the executable boundary `solution-definition` +
`functional-design`; Slice 01 keeps its entry-only boundary. No Slice-02 runtime,
resolver, projector, gate engine, transition engine or replay path was added.

Functional Design now proves:

- current approved PB/HLS input selection;
- independently governed FS and BDD;
- multi-hop `Requirement -> PB item -> Functional rule -> BDD scenario` traceability;
- output-selective correction, including BDD-only correction without recreating FS;
- immutable Artifact supersession/revisions;
- first-class governed `architecture_gap` with a separate outcome gate;
- explicit Decision/PendingAction semantics for organizational choices;
- bounded upstream loop with `max_uses=2` across Runs;
- new revisited StageInstances instead of reopening history;
- deterministic current Stage/Artifact resolution from lineage rather than array
  order or timestamps;
- replay of revisions, Gaps, Decisions, counters and lineage with zero
  provider/executor effects;
- successful boundary stops with `technical-discovery` READY and never executes it.

### Acceptance matrix

| AC | Status | Engineering Harness evidence |
|---|---|---|
| AC-01 multiple Artifacts | verified | `test_happy_path_releases_technical_discovery_without_executing_it` |
| AC-02 real schemas | verified | happy path + `test_structurally_invalid_functional_specification_needs_revision_and_cannot_complete` + BDD correction scenario |
| AC-03 multi-hop traceability | verified | `test_broken_multi_hop_traceability_prevents_completion`, `test_bdd_broken_rule_hop_prevents_completion` |
| AC-04 no invented behavior/choice | verified | `test_functional_context_need_blocks_before_second_execution_when_domain_rules_missing`, `test_decision_candidate_blocks_until_explicit_governed_decision` |
| AC-05 selective correction | verified | `test_bdd_only_correction_preserves_valid_fs_and_supersedes_bdd` |
| AC-06 correction bound=2 | verified | `test_correction_bound_blocks_third_correction_without_execution` |
| AC-07 Artifact supersession | verified | BDD selective correction + `test_revisit_creates_new_stage_and_artifact_revisions_without_rollback` |
| AC-08 Gap first-class | verified | `test_architecture_gap_is_first_class_and_does_not_approve_partial_outputs`, malformed/ungoverned evidence guardrails |
| AC-09 outcome-specific gates | verified | happy completed path + first-class gap path + executor-outcome negative |
| AC-10 governed architecture gap | verified | first-class gap, malformed gap and ungoverned evidence tests |
| AC-11 transition max_uses=2 | verified | `test_transition_max_uses_is_lifecycle_scoped_across_runs` |
| AC-12 no rollback / causal loop | verified | `test_revisit_creates_new_stage_and_artifact_revisions_without_rollback` |
| AC-13 current applicable StageInstance | verified | revisit test reverses StageInstance array and retains same current lineage |
| AC-14 Artifact approval | verified | happy path approves current FS/BDD; gap path proves no artificial approval |
| AC-15 distinct outcomes | verified | correction, gap and ContextNeed BLOCKED scenarios produce distinct histories |
| AC-16 deterministic replay | verified | full-loop replay + Gap-resolution replay + Decision/PendingAction replay |
| AC-17 no hardcode | verified | `test_core_has_no_slice02_reference_pack_routing_vocabulary` |

Harness files:

- `tests/test_lifecycle_slice02.py`
- `tests/test_lifecycle_slice02_guardrails.py`
- `tests/test_lifecycle_slice02_replay_contracts.py`

### Final Architecture Guardian REVIEW

Verdict: `PASS`.

- Blockers: 0.
- Majors: 0.
- AG-01/03/04/05: one generic configured runtime; Gap, Artifact, Decision,
  PendingAction, StageOutcome and GateEvaluation remain distinct.
- AG-10/17: missing domain knowledge blocks as ContextNeed; Gap evidence and
  Decision evidence must be governed rather than trusted from executor text.
- AG-13: replay reconstructs current/historical StageInstances, Artifact
  revisions, Gaps, Decisions and transition/correction counters without external
  effects.
- AG-18: reference-pack vocabulary is absent from generic core routing/state code.
- AG-20: every semantic addition is versioned and predecessor readers remain
  supported; CDS schema version is an explicit replay fact.

Residual scope, not debt for #41: scoped Gap strategies beyond `unscoped`,
Technical Discovery execution, ImplementationUnit fan-out/join and real model or
provider behavior remain later slices by design.

### Historical validation before final type-parity hardening

Verified in GitHub Actions on the final semantic implementation before this docs
closeout:

```text
ruff check src tests                                      PASS
mypy src/agentsorch                                       PASS
pytest Slice 02 suites                                    22 passed
pytest --cov=agentsorch --cov-branch -q                   427 passed, 1 skipped
branch coverage                                           85.05%
python -m build                                           PASS
python scripts/verify_repository_guidance.py              PASS
git diff --check                                          PASS
```

The single skipped test is `tests/test_solr_integration.py:29`, which requires
`AGENTSORCH_SOLR_INTEGRATION=1` and a running local Solr service. It is an existing
optional integration boundary; no Slice 02 AC is skipped, xfailed, TODO or
placeholder-backed.

### Completion decision

AC-01 through AC-17 are `verified`. Slice 01 regressions remain green. There is
no blocker/major in the final Architecture Guardian review. The implementation
stops at Technical Discovery READY and does not execute Slice 03. Issue #41 may
be closed by the PR.

## Final review remediation — contract hardening

The final independent review found contract gaps not exercised by the prior happy-path canonical validation. This remediation makes the following guarantees explicit:

- `PendingAction(human_decision)` is a native CDS v5 shape, distinct from `human_input`;
- an accepted Decision for the current StageInstance is materialized into the next ECE as an effective governed constraint, while the Decision ref remains audit provenance;
- blank governed Decisions are rejected before any state mutation;
- `scope_strategy: unscoped` rejects scoped Gap candidates before canonical Gap creation/outcome routing;
- CDS v5 Artifact refs require StageInstance lineage, concrete revision and supersession field;
- CDS v5 Gap refs retain the Gap v1 schema version;
- multiple current StageInstance heads are a fail-closed applicability conflict, not equivalent to absence;
- Gap resolution causation must reference governed evidence/state.

Regression evidence lives in `tests/test_lifecycle_slice02_review_regressions.py`.


## Independent review hardening — review 3

The post-implementation external-style review identified rollout/concurrency and
fail-closed gaps not exercised by the original Harness. This remediation adds:

- explicit evented CDS v4 -> v5 / pinned lifecycle v2 -> v3 migration for a same
  persisted Demand, restricted to unexecuted changed StageDefinitions;
- one-event optimistic human Decision resolution;
- strict Stage/Artifact lineage admission;
- raw lifecycle schema validation before transformation and strict scope policy;
- Gap evidence sufficiency bound to configured satisfied ContextNeed kinds;
- ambiguous simultaneous semantic outcomes block instead of relying on code order;
- runtime/schema parity for unique Gap and Decision evidence refs;
- generic composite aggregation dispatch for all/any/at_least.

Final verification is supplied by the review3 regression suite and full CI.


## Final delta hardening — PendingAction JSON type parity

The final adversarial review found one remaining Python/JSON boundary mismatch: the CDS v5 reducer validated `PendingAction` string fields through `str(...)`, so non-string Python values could pass admission even though the canonical JSON Schema requires strings. The final hardening rejects non-canonical runtime types before event persistence and proves that rejected mutations leave both the event stream and semantic checksum unchanged. It also proves that an accepted canonical `PendingAction` projects to a CDS v5 document accepted by the canonical schema.

AC-17 is additionally backed by the behavioral alternate-vocabulary execution in `tests/test_lifecycle_slice02_final_review.py`, not only by a static vocabulary scan.

### Final validation — latest hardening

```text
ruff check src tests                                      PASS
mypy src/agentsorch                                       PASS — 31 source files
pytest --cov=agentsorch --cov-branch -q                   557 passed, 1 skipped in 129.17s (0:02:09)
branch coverage                                           85.22%
python -m build                                           PASS
python scripts/verify_repository_guidance.py              PASS
core canonical contract tests                             PASS
```

The standard PR workflows on the published final head remain the merge authority; exact head SHA and final CI status are recorded in PR #62.
