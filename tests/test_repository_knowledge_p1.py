from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest

from agentsorch.knowledge.repository import knowledge_provider as repository_knowledge_provider
from agentsorch.context.resolution import (
    ContextProviderDefinition,
    ContextQuery,
    ContextResolutionRequest,
)
from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.models import PlanStep
from agentsorch.knowledge.repository.knowledge import (
    KnowledgeArtifact,
    KnowledgeSource,
    RepositoryKnowledgeManifest,
    ValidationOutcome,
    ValidationStatus,
    ValidatorContract,
    aggregate_artifact_validation,
    evaluate_artifact_freshness,
    load_repository_knowledge,
    plan_refresh,
    safe_repository_path,
    validate_artifact_contracts,
)
from agentsorch.knowledge.repository.knowledge_provider import RepositoryKnowledgeProvider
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
    assert candidate.metadata["artifact_validation"] == "unknown"
    assert candidate.trust_level == "reviewed"
    assert {item.type for item in candidate.relationships} == {"depends_on", "derived_from"}
    consulted = result.metadata["artifacts_consulted"]
    assert isinstance(consulted, list)
    dependency_record = next(item for item in consulted if item["artifact_id"] == "dependency-map")
    assert dependency_record["status"] == "fresh"
    assert dependency_record["validation_status"] == "unknown"
    assert dependency_record["evidence_eligibility"] == "eligible"
    assert [item["status"] for item in dependency_record["validation"]] == [
        "valid",
        "valid",
        "skipped",
    ]
    assert result.metadata["generator_commands_executed"] == 0


def test_structured_provider_propagates_aggregate_validation_and_full_outcomes(
    tmp_path: Path,
) -> None:
    artifact_path = tmp_path / "generated" / "inventory.json"
    artifact_path.parent.mkdir()
    artifact_path.write_text(
        '{"items":[{"id":"service","exports":["shared_symbol"]}]}',
        encoding="utf-8",
    )
    artifact = KnowledgeArtifact(
        id="inventory",
        type="generated_index",
        path="generated/inventory.json",
        format="json",
        knowledge_types=("code",),
        validators=(ValidatorContract("valid-json", "json"),),
        freshness={"source_revision": "r1", "generated_revision": "r1"},
    )
    manifest = RepositoryKnowledgeManifest(artifacts=(artifact,))
    request = replace(
        _request_for_manifest(tmp_path, manifest),
        query=ContextQuery(exact_terms=("shared_symbol",)),
    )

    result = RepositoryKnowledgeProvider().resolve(
        ContextProviderDefinition(
            id="repository-knowledge",
            adapter="repository-knowledge",
            capabilities=("discovery", "structured", "code"),
        ),
        request,
    )

    assert result.status == "success"
    assert result.candidates[0].metadata["artifact_freshness"] == "fresh"
    assert result.candidates[0].metadata["artifact_validation"] == "valid"
    assert result.candidates[0].trust_level == "trusted"
    consulted = result.metadata["artifacts_consulted"]
    assert isinstance(consulted, list)
    assert consulted[0]["validation_status"] == "valid"
    assert consulted[0]["evidence_eligibility"] == "eligible"
    assert consulted[0]["validation"] == [
        {
            "artifact_id": "inventory",
            "validator_id": "valid-json",
            "status": "valid",
            "reason": "valid_json",
            "command_executed": False,
            "required": True,
        }
    ]

    unknown_freshness_manifest = RepositoryKnowledgeManifest(
        artifacts=(replace(artifact, freshness={}),)
    )
    unknown_freshness = RepositoryKnowledgeProvider().resolve(
        ContextProviderDefinition(
            id="repository-knowledge",
            adapter="repository-knowledge",
            capabilities=("discovery", "structured", "code"),
        ),
        replace(request, knowledge_manifest=unknown_freshness_manifest),
    )

    assert unknown_freshness.candidates[0].metadata["artifact_freshness"] == "unknown"
    assert unknown_freshness.candidates[0].metadata["artifact_validation"] == "valid"
    assert unknown_freshness.candidates[0].trust_level == "reviewed"


def test_structured_provider_blocks_fresh_artifact_with_invalid_validation(
    tmp_path: Path,
) -> None:
    artifact_path = tmp_path / "generated" / "inventory.json"
    artifact_path.parent.mkdir()
    artifact_path.write_text("not-json", encoding="utf-8")
    artifact = KnowledgeArtifact(
        id="inventory",
        type="generated_index",
        path="generated/inventory.json",
        format="json",
        knowledge_types=("code",),
        validators=(ValidatorContract("valid-json", "json"),),
        freshness={"source_revision": "r1", "generated_revision": "r1"},
    )
    manifest = RepositoryKnowledgeManifest(artifacts=(artifact,))

    result = RepositoryKnowledgeProvider().resolve(
        ContextProviderDefinition(
            id="repository-knowledge",
            adapter="repository-knowledge",
            capabilities=("discovery", "structured", "code"),
        ),
        _request_for_manifest(tmp_path, manifest),
    )

    assert result.status == "not_found"
    assert result.candidates == ()
    consulted = result.metadata["artifacts_consulted"]
    assert isinstance(consulted, list)
    assert consulted[0]["status"] == "fresh"
    assert consulted[0]["validation_status"] == "invalid"
    assert consulted[0]["evidence_eligibility"] == "blocked"
    assert consulted[0]["evidence_exclusion_reason"] == "artifact_validation_invalid"
    assert consulted[0]["validation"][0]["reason"] == "invalid_json"


def test_structured_provider_blocks_fresh_artifact_with_required_validation_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    artifact_path = tmp_path / "generated" / "inventory.json"
    artifact_path.parent.mkdir()
    artifact_path.write_text(
        '{"items":[{"id":"service","exports":["shared_symbol"]}]}',
        encoding="utf-8",
    )
    artifact = KnowledgeArtifact(
        id="inventory",
        type="generated_index",
        path="generated/inventory.json",
        format="json",
        knowledge_types=("code",),
        validators=(ValidatorContract("required-input", "required"),),
        freshness={"source_revision": "r1", "generated_revision": "r1"},
    )
    manifest = RepositoryKnowledgeManifest(artifacts=(artifact,))
    missing = ValidationOutcome(
        artifact.id,
        "required-input",
        "missing",
        "required_validation_input_missing",
        required=True,
    )
    monkeypatch.setattr(
        repository_knowledge_provider,
        "validate_artifact_contracts",
        lambda candidate, workspace: (missing,),
    )

    result = RepositoryKnowledgeProvider().resolve(
        ContextProviderDefinition(
            id="repository-knowledge",
            adapter="repository-knowledge",
            capabilities=("discovery", "structured", "code"),
        ),
        _request_for_manifest(tmp_path, manifest),
    )

    assert result.status == "not_found"
    assert result.candidates == ()
    consulted = result.metadata["artifacts_consulted"]
    assert isinstance(consulted, list)
    assert consulted[0]["status"] == "fresh"
    assert consulted[0]["validation_status"] == "missing"
    assert consulted[0]["evidence_eligibility"] == "blocked"
    assert consulted[0]["evidence_exclusion_reason"] == "artifact_validation_missing"
    assert consulted[0]["validation"] == [missing.to_mapping()]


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


def test_source_checksum_requires_observable_sources(tmp_path: Path) -> None:
    source_path = tmp_path / "src" / "service.py"
    source_path.parent.mkdir()
    source_path.write_text("def process_record():\n    return None\n", encoding="utf-8")
    artifact_path = tmp_path / "generated" / "inventory.json"
    artifact_path.parent.mkdir()
    artifact_path.write_text('{"items": []}', encoding="utf-8")
    source = KnowledgeSource("application-code", "code", ("src/**/*.py",))
    artifact = KnowledgeArtifact(
        id="inventory",
        type="generated_index",
        path="generated/inventory.json",
        format="json",
        knowledge_types=("code",),
        derived_from=(source.id,),
    )
    manifest = RepositoryKnowledgeManifest(sources=(source,), artifacts=(artifact,))
    digest = hashlib.sha256()
    digest.update(b"src/service.py")
    digest.update(source_path.read_bytes())
    matching_checksum = "sha256:" + digest.hexdigest()

    fresh = evaluate_artifact_freshness(
        manifest,
        replace(artifact, freshness={"source_checksum": matching_checksum}),
        tmp_path,
    )
    stale = evaluate_artifact_freshness(
        manifest,
        replace(artifact, freshness={"source_checksum": "sha256:" + "0" * 64}),
        tmp_path,
    )
    source_path.unlink()
    unknown = evaluate_artifact_freshness(
        manifest,
        replace(artifact, freshness={"source_checksum": matching_checksum}),
        tmp_path,
    )

    assert fresh.status == "fresh"
    assert fresh.reasons == ("deterministic_freshness_match",)
    assert stale.status == "stale"
    assert stale.reasons == ("source_checksum_changed",)
    assert unknown.status == "unknown"
    assert unknown.reasons == ("source_checksum_unavailable",)


def test_artifact_validation_aggregation_is_conservative() -> None:
    def outcome(
        status: ValidationStatus,
        *,
        required: bool = True,
    ) -> ValidationOutcome:
        return ValidationOutcome(
            "artifact",
            f"validator-{status}",
            status,
            f"reason-{status}",
            required=required,
        )

    assert aggregate_artifact_validation(()) == "unknown"
    assert aggregate_artifact_validation((outcome("valid"),)) == "valid"
    assert aggregate_artifact_validation((outcome("valid"), outcome("invalid"))) == "invalid"
    assert aggregate_artifact_validation((outcome("valid"), outcome("missing"))) == "missing"
    assert (
        aggregate_artifact_validation((outcome("valid"), outcome("missing", required=False)))
        == "unknown"
    )
    assert aggregate_artifact_validation((outcome("valid"), outcome("unavailable"))) == "unknown"
    assert aggregate_artifact_validation((outcome("valid"), outcome("skipped"))) == "unknown"


def test_json_and_schema_validators_have_distinct_semantics(tmp_path: Path) -> None:
    artifact_path = tmp_path / "generated" / "inventory.json"
    artifact_path.parent.mkdir()
    artifact_path.write_text('{"items": []}', encoding="utf-8")
    artifact = KnowledgeArtifact(
        id="inventory",
        type="generated_index",
        path="generated/inventory.json",
        format="json",
        knowledge_types=("code",),
        validators=(
            ValidatorContract("valid-json", "json"),
            ValidatorContract("inventory-schema", "schema", schema="schemas/inventory.json"),
        ),
    )

    valid_json = validate_artifact_contracts(artifact, tmp_path)

    assert [(item.status, item.reason) for item in valid_json] == [
        ("valid", "valid_json"),
        ("unavailable", "schema_validation_not_implemented"),
    ]
    assert aggregate_artifact_validation(valid_json) == "unknown"

    artifact_path.write_text("not-json", encoding="utf-8")
    invalid_json = validate_artifact_contracts(artifact, tmp_path)

    assert [(item.status, item.reason) for item in invalid_json] == [
        ("invalid", "invalid_json"),
        ("unavailable", "schema_validation_not_implemented"),
    ]
    assert aggregate_artifact_validation(invalid_json) == "invalid"


def test_structured_provider_parses_jsonl_in_order_and_marks_invalid_lines(
    tmp_path: Path,
) -> None:
    artifact_path = tmp_path / "generated" / "modules.jsonl"
    artifact_path.parent.mkdir()
    artifact_path.write_text(
        '{"id":"module-a","exports":["shared_symbol"]}\n'
        "\n"
        '{"id":"module-b","imports":["shared_symbol"]}\n',
        encoding="utf-8",
    )
    artifact = KnowledgeArtifact(
        id="module-index",
        type="generated_index",
        path="generated/modules.jsonl",
        format="jsonl",
        knowledge_types=("code",),
        freshness={"source_revision": "r1", "generated_revision": "r1"},
    )
    manifest = RepositoryKnowledgeManifest(artifacts=(artifact,))
    request = replace(
        _request_for_manifest(tmp_path, manifest),
        query=ContextQuery(exact_terms=("shared_symbol",)),
    )
    definition = ContextProviderDefinition(
        id="repository-knowledge",
        adapter="repository-knowledge",
        capabilities=("discovery", "structured", "code"),
    )
    provider = RepositoryKnowledgeProvider()

    result = provider.resolve(definition, request)

    assert result.status == "success"
    assert all(item.metadata["artifact_validation"] == "unknown" for item in result.candidates)
    assert all(item.trust_level == "reviewed" for item in result.candidates)
    assert [item.metadata["entry_id"] for item in result.candidates] == [
        "module-a",
        "module-b",
    ]
    artifact_path.write_text(
        '{"id":"module-a","exports":["shared_symbol"]}\nnot-json\n',
        encoding="utf-8",
    )

    invalid = provider.resolve(definition, request)

    assert invalid.status == "not_found"
    assert invalid.candidates == ()
    consulted = invalid.metadata["artifacts_consulted"]
    assert isinstance(consulted, list)
    assert consulted[0]["status"] == "invalid"
    assert consulted[0]["reasons"] == ["structured_artifact_unreadable"]


def _request_for_manifest(
    workspace: Path,
    manifest: RepositoryKnowledgeManifest,
) -> ContextResolutionRequest:
    base = _request(workspace)
    return replace(base, knowledge_manifest=manifest, knowledge_types=("code",))
