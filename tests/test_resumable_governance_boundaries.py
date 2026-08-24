"""Architecture guards for resumable post-execution governance."""

from __future__ import annotations

import ast
import importlib.util
import sys
from pathlib import Path


ROOT = Path(__file__).parents[1]
PRODUCT = ROOT / "src" / "agentsorch" / "lifecycle"
_HARNESS_NAME = "_agentsorch_resumable_governance_boundary_harness"
_HARNESS_PATH = Path(__file__).with_name("test_technical_discovery_scoped_design.py")
_HARNESS_SPEC = importlib.util.spec_from_file_location(_HARNESS_NAME, _HARNESS_PATH)
assert _HARNESS_SPEC is not None and _HARNESS_SPEC.loader is not None
_HARNESS = importlib.util.module_from_spec(_HARNESS_SPEC)
sys.modules[_HARNESS_NAME] = _HARNESS
_HARNESS_SPEC.loader.exec_module(_HARNESS)

from agentsorch.lifecycle.state import DemandRepository  # noqa: E402


def _imported_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    result: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            result.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            result.update(alias.name for alias in node.names)
            if node.module:
                result.add(node.module)
    return result


def _string_constants(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def test_accepted_result_is_event_evidence_not_canonical_execution_state(
    tmp_path: Path,
) -> None:
    _HARNESS._through_technical(tmp_path)
    repository = DemandRepository(tmp_path, _HARNESS._demand().id)
    state = repository.current()
    technical = state.current_applicable_stage_instance("technical-discovery", "")
    event = next(
        item
        for item in repository.events.read_all()
        if item.type == "execution.recorded"
        and item.stage_instance_id == technical.id
    )
    assert "accepted_result" in event.payload

    execution_ref = next(
        item
        for item in state.execution_refs
        if item.get("id") == event.execution_id
    )
    assert "accepted_result" not in execution_ref
    assert "outputs" not in execution_ref

    replayed = repository.replay()
    assert replayed.to_mapping() == state.to_mapping()
    replayed_ref = next(
        item
        for item in replayed.execution_refs
        if item.get("id") == event.execution_id
    )
    assert "accepted_result" not in replayed_ref


def test_governance_recovery_keeps_provider_and_unit_boundaries() -> None:
    path = PRODUCT / "governance_recovery.py"
    imported = _imported_names(path)
    assert not {
        "ContextResolver",
        "ContextProviderDefinition",
        "EvidenceCandidate",
        "ImplementationUnit",
    } & imported
    assert not {
        "agentsorch.context",
        "agentsorch.context.resolution",
        "agentsorch.context.providers",
    } & imported

    constants = _string_constants(path)
    assert not {"technical-discovery", "implementation-design"} & constants


def test_recovery_modules_do_not_introduce_scheduler_vocabulary() -> None:
    for name in ("governance_recovery.py", "recovery.py", "execution_attempts.py"):
        constants = {value.lower() for value in _string_constants(PRODUCT / name)}
        assert "depends_on" not in constants
        assert "topological" not in constants
        assert "critical path" not in constants
