from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentsorch.context_resolution import ContextQuery, ContextResolutionRequest
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.models import PlanStep
from agentsorch.repository_knowledge import (
    evaluate_artifact_freshness,
    load_repository_knowledge,
    plan_refresh,
    safe_repository_path,
    validate_artifact_contracts,
)
from agentsorch.repository_knowledge_provider import RepositoryKnowledgeProvider
from agentsorch.context_resolution import ContextProviderDefinition
from agentsorch.schemas import validate


def _fixture(workspace: Path) -> None:
    (workspace / ".agentsorch").mkdir()
    (workspace / "src").mkdir()
    (workspace / "generated").mkdir()
    (workspace / "src" / "service.py").write_text(
        "def get_medication_history():\n    return []\n", encoding="utf-8"
    )
    (workspace / "generated" / "dependency-map.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {
                        "id": "src/service.py",
                        "path": "src/service.py",
                        "classification": "application-service",
                        "exports": ["get_medication_history"],
                    }
                ],
                "edges": [
                    {
                        "from": "src/service.py",
                        "to": "src/model.py",
                        "type": "depends_on",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (workspace / "generated" / "api.md").write_text(
        "Medication history API", encoding="utf-8"
    )
    (workspace / ".agentsorch" / "repository-knowledge.yaml").write_text(
        """
repository_knowledge:
  schema_version: 1
  identity:
    terms: [SyntheticBackend]
  vocabulary:
    domains: [medication, authorization]
    aliases:
      medication: [medicine]
    category_mappings:
      application-service: service
  sources:
    - id: application-code
      type: code
      paths: [src/**]
      knowledge_types: [code]
    - id: api-contract
      type: contract
      path: openapi.yaml
      knowledge_types: [contract]
  artifacts:
    - id: dependency-map
      type: generated_index
      path: generated/dependency-map.json
      format: json
      knowledge_types: [code, dependencies]
      derived_from: [application-code]
      freshness:
        source_revision: abc
        generated_revision: abc
      refresh:
        command: [python, scripts/build_dependency_map.py]
        triggers: [src/**]
      validators:
        - id: required
          type: required
        - id: valid-json
          type: json
        - id: repository-validator
          type: command
          command: [python, scripts/validate_dependency_map.py]
    - id: generated-api-docs
      type: generated_documentation
      path: generated/api.md
      knowledge_types: [documentation, contract]
      derived_from: [api-contract]
      freshness:
        source_revision: def
        generated_revision: abc
    - id: code-inventory
      type: generated_index
      path: generated/missing-inventory.json
      knowledge_types: [code]
      derived_from: [application-code]
      refresh:
        command: python scripts/build_inventory.py
        triggers: [src/**]
""".strip()
        + "\n",
        encoding="utf-8",
    )


def _request(workspace: Path) -> ContextResolutionRequest:
    demand = Demand(id="demand", goal="use get_medication_history")
    state = CanonicalContextState(
        run_id="run",
        demand_id="demand",
        plan_id="plan",
        plan_version=1,
        version=0,
        scope={},
    ).with_checksum()
    step = PlanStep(
        id="execute",
        objective="implement",
        profile="developer",
        executor="codex",
        max_context_tokens=1000,
        sandbox="read-only",
        timeout_seconds=10,
    )
    manifest = load_repository_knowledge(workspace, include_global=False)
    return ContextResolutionRequest(
        demand=demand,
        step=step,
        state=state,
        workspace=workspace,
        revision="abc",
        query=ContextQuery(exact_terms=("get_medication_history",)),
        knowledge_types=("code", "dependencies"),
        max_candidates=10,
        knowledge_manifest=manifest,
    )


def test_manifest_preserves_provenance_freshness_and_refresh_contracts(tmp_path: Path) -> None:
    _fixture(tmp_path)
    manifest = load_repository_knowledge(tmp_path, include_global=False)
    by_id = {item.id: item for item in manifest.artifacts}

    assert manifest.identity_terms == ("SyntheticBackend",)
    validate("repository-knowledge.schema.json", manifest.to_mapping())
    assert by_id["dependency-map"].derived_from == ("application-code",)
    assert evaluate_artifact_freshness(manifest, by_id["dependency-map"], tmp_path).status == "fresh"
    assert evaluate_artifact_freshness(manifest, by_id["generated-api-docs"], tmp_path).status == "stale"
    assert evaluate_artifact_freshness(manifest, by_id["code-inventory"], tmp_path).status == "missing"

    validation = validate_artifact_contracts(by_id["dependency-map"], tmp_path)
    assert [item.status for item in validation] == ["valid", "valid", "skipped"]
    refresh = plan_refresh(manifest, tmp_path, changed_paths=("src/service.py",))
    assert {item.artifact_id for item in refresh} == {"dependency-map", "code-inventory"}
    assert all(item.execution_allowed is False for item in refresh)


def test_structured_provider_emits_candidates_relationships_and_original_classification(
    tmp_path: Path,
) -> None:
    _fixture(tmp_path)
    request = _request(tmp_path)
    result = RepositoryKnowledgeProvider().resolve(
        ContextProviderDefinition(
            id="repository-knowledge",
            adapter="repository-knowledge",
            capabilities=("discovery", "structured", "code", "dependencies"),
        ),
        request,
    )

    assert result.status == "success"
    assert len(result.candidates) == 1
    candidate = result.candidates[0]
    assert candidate.source == "generated/dependency-map.json"
    assert candidate.metadata["original_classification"] == "application-service"
    assert candidate.metadata["derived_from"] == ["application-code"]
    assert {item.type for item in candidate.relationships} == {"depends_on", "derived_from"}
    consulted = result.metadata["artifacts_consulted"]
    assert isinstance(consulted, list)
    dependency_record = next(item for item in consulted if item["artifact_id"] == "dependency-map")
    assert dependency_record["status"] == "fresh"
    assert result.metadata["generator_commands_executed"] == 0


def test_manifest_merge_precedence_and_path_safety(tmp_path: Path) -> None:
    global_dir = tmp_path / "global"
    workspace = tmp_path / "repo"
    global_dir.mkdir()
    (workspace / ".agentsorch").mkdir(parents=True)
    (global_dir / "repository-knowledge.yaml").write_text(
        "repository_knowledge:\n  identity:\n    terms: [Global]\n  vocabulary:\n    domains: [global-domain]\n",
        encoding="utf-8",
    )
    (workspace / ".agentsorch" / "repository-knowledge.yaml").write_text(
        "repository_knowledge:\n  identity:\n    terms: [Repository]\n  vocabulary:\n    aliases:\n      term: [alias]\n",
        encoding="utf-8",
    )

    manifest = load_repository_knowledge(
        workspace, global_config_dir=global_dir, include_global=True
    )

    assert manifest.identity_terms == ("Repository",)
    assert manifest.vocabulary.domains == ("global-domain",)
    assert manifest.vocabulary.aliases == {"term": ("alias",)}
    with pytest.raises(ValueError, match="escapes workspace"):
        safe_repository_path(workspace, "../secret.txt")
