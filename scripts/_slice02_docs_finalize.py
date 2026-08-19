from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def replace_once(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{path}: expected one match, got {count}: {old[:120]!r}")
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


plan = ROOT / "docs/exec-plans/issue-41-slice-02.md"
replace_once(plan, "status: in_progress", "status: complete")
final = r'''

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

### Final validation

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
'''
text = plan.read_text(encoding="utf-8")
if "## Final implementation evidence — 2026-08-18" not in text:
    plan.write_text(text.rstrip() + final.rstrip() + "\n", encoding="utf-8")

status = ROOT / "docs/current-status.md"
replace_once(
    status,
    "e o Slice 01 de New Project estao implementados, enquanto os proximos slices\nfuncionais permanecem pendentes.",
    "e os Slices 01 e 02 de New Project estao implementados. O recorte executavel\nagora termina em `technical-discovery` READY; Technical Discovery e os slices\nseguintes permanecem pendentes.",
)
marker = """- o primeiro estagio configurado de `new-project-v1` produz somente os dois
  artefatos configurados, valida propostas, executa gates-filhos e composite,
  aprova apenas sob PASS governado e libera `functional-design` pelo
  TransitionResolver;
"""
addition = marker + """- Slice 02 generaliza o mesmo `ConfiguredLifecycleRuntime` para uma boundary
  executavel explicita, produz FunctionalSpecification + BddSpecification com
  validacao independente e rastreabilidade multi-hop, aplica correction seletiva
  bounded sem recriar sibling valido e libera `technical-discovery` somente como
  READY;
- `Gap v1`, outcome-specific gates, TransitionDefinition v2/LifecycleDefinition
  v3, StageInstance v2 e CanonicalDemandState v5 tornam o loop
  `functional-design -> architecture_gap -> solution-definition` first-class,
  bounded e replayable sem rollback; Artifacts revisados e StageInstances
  revisitadas usam lineage/supersession explicita;
- Decisions organizacionais permanecem distintas de HumanInput/Gap e entram no
  CDS v5 por refs/eventos governados; Gap open/resolved e Decision/PendingAction
  preservam canonicalizacao/checksum/replay deterministico;
"""
replace_once(status, marker, addition)
replace_once(
    status,
    "O Slice 01 executa o primeiro estagio funcional por configuracao, com fakes\ndeterministicos e sem modelos ou providers reais. Os estagios posteriores\ncontinuam fora do recorte, e replay nao repete efeitos.",
    "O Slice 01 executa Solution Definition por configuracao. O Slice 02 estende o\nmesmo runtime configurado para Functional Design, incluindo correction seletiva,\nGap governado, Decision, revisao/supersession de Artifact, lifecycle revisit\nbounded e replay completo. O recorte para em `technical-discovery` READY;\nTechnical Discovery nao e executado, e replay nao repete efeitos.",
)

print("Slice 02 documentation closeout applied")
