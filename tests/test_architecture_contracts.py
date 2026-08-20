from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, cast

import pytest
import yaml
from jsonschema import Draft202012Validator


ROOT = Path(__file__).parents[1]
SCHEMA_ROOT = ROOT / "docs" / "schemas"
SCHEMAS = SCHEMA_ROOT / "v1"
SCHEMAS_V2 = ROOT / "docs" / "schemas" / "v2"
SCHEMAS_V3 = ROOT / "docs" / "schemas" / "v3"
SCHEMAS_V4 = ROOT / "docs" / "schemas" / "v4"
SCHEMAS_V5 = ROOT / "docs" / "schemas" / "v5"
PACK = ROOT / "docs" / "reference-packs" / "new-project-v1"


def load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_json(path: Path) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads(path.read_text(encoding="utf-8")))


def validate(instance: Any, schema_name: str) -> None:
    version = int(str(instance.get("schema_version", 1))) if isinstance(instance, dict) else 1
    Draft202012Validator(
        load_json(SCHEMA_ROOT / f"v{version}" / schema_name)
    ).validate(instance)


def test_all_frozen_schemas_are_valid_draft_2020_12() -> None:
    schema_paths = sorted(SCHEMAS.glob("*.schema.json"))
    assert len(schema_paths) == 12
    for path in schema_paths:
        schema = load_json(path)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        Draft202012Validator.check_schema(schema)


def test_versioned_successor_schemas_are_valid_draft_2020_12() -> None:
    for path in sorted(SCHEMAS_V2.glob("*.schema.json")) + sorted(
        SCHEMAS_V3.glob("*.schema.json")
    ) + sorted(SCHEMAS_V4.glob("*.schema.json")) + sorted(
        SCHEMAS_V5.glob("*.schema.json")
    ):
        schema = load_json(path)
        assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
        Draft202012Validator.check_schema(schema)


def test_canonical_demand_state_v3_has_the_normative_statuses() -> None:
    schema = load_json(SCHEMAS_V3 / "canonical-demand-state.schema.json")
    native = schema["oneOf"][0]

    assert native["properties"]["status"]["enum"] == [
        "active",
        "completed",
        "failed",
        "cancelled",
    ]
    assert schema["$defs"]["stage_instance"]["properties"]["status"]["enum"] == [
        "pending",
        "ready",
        "running",
        "blocked",
        "completed",
        "failed",
        "cancelled",
    ]


def test_reference_pack_validates_and_all_references_resolve() -> None:
    lifecycle = load_yaml(PACK / "lifecycle.yaml")
    stages = load_yaml(PACK / "stages" / "stages.yaml")
    roles = load_yaml(PACK / "roles" / "roles.yaml")
    gates = load_yaml(PACK / "gates" / "gates.yaml")
    policies = load_yaml(PACK / "execution-policies" / "policies.yaml")
    bindings = load_yaml(PACK / "capability-bindings" / "bindings.yaml")

    validate(lifecycle, "lifecycle-definition.schema.json")
    for item in stages:
        validate(item, "stage-definition.schema.json")
    for item in roles:
        validate(item, "role-profile.schema.json")
    for item in gates:
        validate(item, "gate-definition.schema.json")
    for item in policies:
        validate(item, "execution-policy.schema.json")
    for item in bindings:
        validate(item, "capability-binding.schema.json")

    stage_ids = {item["id"] for item in stages}
    role_ids = {item["id"] for item in roles}
    role_refs = role_ids | {
        f"{item['id']}@{item['version']}" for item in roles if "version" in item
    }
    gate_ids = {item["id"] for item in gates}
    policy_ids = {item["id"] for item in policies}
    binding_ids = {item["id"] for item in bindings}

    assert set(lifecycle["stages"]) == stage_ids
    assert lifecycle["entry_stage"] in stage_ids
    for transition in lifecycle["transitions"]:
        assert transition["from"] in stage_ids
        assert transition["to"] in stage_ids | set(lifecycle["terminal_outcomes"])
    for stage in stages:
        assert stage["role_profile_ref"] in role_refs
        assert stage["execution_policy_ref"] in policy_ids
        assert set(stage["completion_gate_refs"]) <= gate_ids
    for policy in policies:
        assert set(policy["eligible_binding_refs"]) <= binding_ids
        assert set(policy.get("preferred_binding_refs", [])) <= set(
            policy["eligible_binding_refs"]
        )


def test_ten_organization_artifact_contracts_and_payloads_validate() -> None:
    contract_paths = sorted((PACK / "artifact-contracts").glob("*.yaml"))
    assert len(contract_paths) == 10
    fixture = load_yaml(PACK / "fixtures" / "complete-lifecycle.yaml")
    assert len(fixture["artifacts"]) == 10

    contract_ids: set[str] = set()
    for path in contract_paths:
        contract = load_yaml(path)
        validate(contract, "artifact-contract.schema.json")
        contract_ids.add(contract["id"])
        payload_schema = (path.parent / contract["payload_schema"]).resolve()
        assert payload_schema.is_relative_to(PACK / "artifacts")
        schema = load_json(payload_schema)
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(fixture["artifacts"][contract["id"]])

    assert contract_ids == set(fixture["artifacts"])


def test_complete_fixture_and_runtime_contract_examples_validate() -> None:
    fixture = load_yaml(PACK / "fixtures" / "complete-lifecycle.yaml")
    fixture_schema = load_json(PACK / "fixture.schema.json")
    Draft202012Validator.check_schema(fixture_schema)
    Draft202012Validator(fixture_schema).validate(fixture)
    validate(fixture["canonical_demand_state"], "canonical-demand-state.schema.json")
    validate(fixture["context_need"], "context-need.schema.json")
    validate(fixture["execution_context_envelope"], "execution-context-envelope.schema.json")
    validate(fixture["gate_evaluation"], "gate-evaluation.schema.json")


def test_markdown_relative_links_resolve() -> None:
    pattern = re.compile(r"(?<!!)\[[^]]+\]\(([^)]+)\)")
    broken: list[str] = []
    for document in sorted((ROOT / "docs").rglob("*.md")):
        for raw_target in pattern.findall(document.read_text(encoding="utf-8")):
            target = raw_target.strip().split(maxsplit=1)[0].strip("<>")
            if target.startswith(("http://", "https://", "mailto:", "#")):
                continue
            relative_path = target.split("#", 1)[0]
            if relative_path and not (document.parent / relative_path).resolve().exists():
                broken.append(f"{document.relative_to(ROOT)} -> {target}")
    assert broken == []


def test_adr_numbers_are_unique_and_gate_result_is_not_normative() -> None:
    adr_numbers = [path.name.split("-", 1)[0] for path in (ROOT / "docs" / "adr").glob("*.md")]
    assert len(adr_numbers) == len(set(adr_numbers))

    normative_roots = [
        ROOT / "docs" / "architecture.md",
        ROOT / "docs" / "canonical-vocabulary.md",
        ROOT / "docs" / "canonical-demand-state.md",
        ROOT / "docs" / "artifact-contract.md",
        ROOT / "docs" / "lifecycles" / "new-project-v1.md",
    ]
    for path in normative_roots:
        assert "GateResult" not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "policy_id, capability, expected_declared",
    [
        ("developer-default", "integration-tests", True),
        ("qa-default", "integration-tests", False),
    ],
)
def test_reference_policy_considers_capabilities_from_all_eligible_bindings(
    policy_id: str, capability: str, expected_declared: bool
) -> None:
    policies = {item["id"]: item for item in load_yaml(PACK / "execution-policies" / "policies.yaml")}
    bindings = {item["id"]: item for item in load_yaml(PACK / "capability-bindings" / "bindings.yaml")}
    eligible = [bindings[ref] for ref in policies[policy_id]["eligible_binding_refs"]]
    assert any(capability in binding["capabilities"] for binding in eligible) is expected_declared


def test_fixture_justifies_integration_tests_unavailable() -> None:
    fixture = load_yaml(PACK / "fixtures" / "complete-lifecycle.yaml")
    policies = {item["id"]: item for item in load_yaml(PACK / "execution-policies" / "policies.yaml")}
    bindings = {item["id"]: item for item in load_yaml(PACK / "capability-bindings" / "bindings.yaml")}
    availability = fixture["availability_metadata"]["bindings"]
    eligible_refs = policies["developer-default"]["eligible_binding_refs"]

    assert set(eligible_refs) <= set(availability)
    available_capabilities = {
        capability
        for binding_ref in eligible_refs
        if availability[binding_ref]["available"]
        for capability in bindings[binding_ref]["capabilities"]
    }
    assert "unit-tests" in available_capabilities
    assert "integration-tests" not in available_capabilities
    assert "integration-tests-unavailable" in fixture["artifacts"]["implementation-result"][
        "limitations"
    ]
    assert "integration-tests-unavailable" in fixture["artifacts"]["qa-assessment"][
        "known_limitations"
    ]
