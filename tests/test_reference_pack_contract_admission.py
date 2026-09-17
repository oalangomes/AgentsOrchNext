"""Reference-pack admission must honor canonical schemas before reader coercion."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
import yaml
from jsonschema import ValidationError

from agentsorch.lifecycle.configured import LifecycleConfigurationCatalog


ROOT = Path(__file__).parents[1]
PACK = ROOT / "docs" / "reference-packs" / "new-project-v1"
EXECUTABLE = (
    "solution-definition",
    "functional-design",
    "technical-discovery",
    "implementation-design",
)


def _copy_pack(tmp_path: Path) -> Path:
    target = tmp_path / "reference-pack"
    shutil.copytree(PACK, target)
    return target


def _yaml_list(path: Path) -> list[dict[str, object]]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(raw, list)
    assert all(isinstance(item, dict) for item in raw)
    return raw


def _write_yaml_list(path: Path, values: list[dict[str, object]]) -> None:
    path.write_text(
        yaml.safe_dump(values, sort_keys=False),
        encoding="utf-8",
    )


def _load(pack: Path) -> LifecycleConfigurationCatalog:
    return LifecycleConfigurationCatalog.from_reference_pack(
        pack,
        executable_stage_refs=EXECUTABLE,
    )


def test_current_reference_pack_remains_admissible() -> None:
    catalog = _load(PACK)
    assert catalog.lifecycle.id
    assert catalog.policies
    assert catalog.roles
    assert catalog.gates
    assert catalog.bindings


def test_execution_policy_string_schema_version_is_rejected_before_reader_coercion(
    tmp_path: Path,
) -> None:
    pack = _copy_pack(tmp_path)
    path = pack / "execution-policies" / "policies.yaml"
    values = _yaml_list(path)
    values[0]["schema_version"] = "2"
    _write_yaml_list(path, values)

    with pytest.raises(ValueError, match="schema_version must be a positive integer"):
        _load(pack)


def test_execution_policy_non_string_binding_ref_is_rejected_by_schema(
    tmp_path: Path,
) -> None:
    pack = _copy_pack(tmp_path)
    path = pack / "execution-policies" / "policies.yaml"
    values = _yaml_list(path)
    values[0]["eligible_binding_refs"] = [123]
    _write_yaml_list(path, values)

    with pytest.raises(ValidationError):
        _load(pack)


def test_execution_policy_unknown_field_is_rejected_by_schema(
    tmp_path: Path,
) -> None:
    pack = _copy_pack(tmp_path)
    path = pack / "execution-policies" / "policies.yaml"
    values = _yaml_list(path)
    values[0]["runtime_only_hint"] = "must-not-be-normalized"
    _write_yaml_list(path, values)

    with pytest.raises(ValidationError):
        _load(pack)


def test_role_profile_unknown_field_is_rejected_at_same_admission_boundary(
    tmp_path: Path,
) -> None:
    pack = _copy_pack(tmp_path)
    path = pack / "roles" / "roles.yaml"
    values = _yaml_list(path)
    values[0]["runtime_only_hint"] = "must-not-be-ignored"
    _write_yaml_list(path, values)

    with pytest.raises(ValidationError):
        _load(pack)
