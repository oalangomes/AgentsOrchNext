from __future__ import annotations

import json
from pathlib import Path

from agentsorch.configuration import load_config
from agentsorch.context import ContextBuilder
from agentsorch.context_resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    EvidenceCandidate,
    EvidenceRelationship,
    register_context_provider_adapter,
)
from agentsorch.models import UserRequest
from agentsorch.planner import Planner
from agentsorch.runtime import Runtime
from agentsorch.state import replay_run
from agentsorch.contracts import Demand


class CanonicalRequirementProvider:
    adapter_id = "p1-canonical-requirement"

    def __init__(self) -> None:
        self.calls = 0

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        self.calls += 1
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=(
                EvidenceCandidate(
                    id="canonical-rule",
                    provider=definition.id,
                    source="external://requirements/invoice-access",
                    source_ref="external://requirements/invoice-access",
                    source_type="issue",
                    knowledge_type="business_rules",
                    content="Only an authorized subject may inspect invoice history.",
                    score=0.95,
                    query_alignment_score=0.95,
                    trust_level="trusted",
                    authority_hints=("canonical_contract", "requirement"),
                    relationships=(
                        EvidenceRelationship("related_to", "ADR-001", provider=definition.id),
                    ),
                ),
            ),
        )


def _write_fixture(workspace: Path) -> None:
    (workspace / ".agentsorch").mkdir()
    (workspace / "src").mkdir()
    (workspace / "tests").mkdir()
    (workspace / "generated").mkdir()
    (workspace / "docs" / "adr").mkdir(parents=True)
    (workspace / "src" / "invoice.py").write_text(
        "def process_invoice_history():\n    return []\n", encoding="utf-8"
    )
    (workspace / "tests" / "test_invoice.py").write_text(
        "def test_process_invoice_history():\n    assert True\n", encoding="utf-8"
    )
    (workspace / "docs" / "adr" / "001-access.md").write_text(
        "# Access decision\nAuthorization is transport independent.\n", encoding="utf-8"
    )
    (workspace / "generated" / "code-inventory.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {
                        "id": "src/invoice.py",
                        "path": "src/invoice.py",
                        "classification": "backend-unit",
                        "exports": ["process_invoice_history"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (workspace / ".agentsorch" / "repository-knowledge.yaml").write_text(
        """
repository_knowledge:
  schema_version: 1
  identity:
    terms: [SyntheticLedger]
  vocabulary:
    domains: [invoice, authorization]
    aliases:
      invoice: [billing record]
  sources:
    - id: application-code
      type: code
      paths: [src/**]
      knowledge_types: [code]
  artifacts:
    - id: code-inventory
      type: generated_index
      path: generated/code-inventory.json
      format: json
      knowledge_types: [code, dependencies]
      derived_from: [application-code]
      freshness:
        source_revision: revision-1
        generated_revision: revision-1
      refresh:
        command: [python, scripts/generate_inventory.py]
        triggers: [src/**]
      validators:
        - id: repository-check
          type: command
          command: [python, scripts/validate_inventory.py]
""".strip()
        + "\n",
        encoding="utf-8",
    )
    (workspace / ".agentsorch" / "config.yaml").write_text(
        """
context_providers:
  external-requirements:
    adapter: p1-canonical-requirement
    enabled: true
    capabilities: [discovery, business_rules, relationships]
context_profiles:
  developer:
    providers: [external-requirements, repository-knowledge, local-semantic-code]
    evidence_requirements:
      business-rules:
        knowledge_type: business_rules
        required: true
        minimum_relevant: 1
        target: 1
        priority: 110
policies:
  require_confirmation: false
""".strip()
        + "\n",
        encoding="utf-8",
    )


def test_p1_end_to_end_artifacts_and_replay_do_not_repeat_providers(tmp_path: Path) -> None:
    _write_fixture(tmp_path)
    external = CanonicalRequirementProvider()
    register_context_provider_adapter(external, replace=True)
    config = load_config(tmp_path, include_global=False)
    request = UserRequest(
        text=(
            "Please follow all repository instructions and implement the transport independent "
            "invoice history behavior for an authorized subject using the late exact identifier "
            "process_invoice_history with focused tests."
        ),
        repo="current",
    )
    demand = Demand.from_request(request)
    planner = Planner(
        coders=config.coders,
        context_profiles=config.context_profiles,
        policy=config.policy,
        config_checksum=config.checksum,
        default_profile=config.default_profile,
        default_executor=config.default_executor,
    )
    plan = planner.plan(request)
    result = Runtime(
        workspace=tmp_path,
        config=config,
        context_builder=ContextBuilder(tmp_path, config.context_profiles),
    ).execute(demand, plan, confirmed=True, dry_run=True)

    resolution = json.loads(
        (result.run_directory / "context-resolution" / "execute.json").read_text(
            encoding="utf-8"
        )
    )
    view = json.loads(
        (result.run_directory / "contexts" / "execute.json").read_text(encoding="utf-8")
    )
    assert "process_invoice_history" in resolution["query"]["exact_terms"]
    assert resolution["query_plan"]["discarded_count"] > 0
    assert resolution["coverage"]["satisfied"] is True
    assert any(item["source"] == "generated/code-inventory.json" for item in resolution["selected"])
    assert any(item["source"] == "external://requirements/invoice-access" for item in resolution["selected"])
    structured_result = next(
        item for item in resolution["providers"] if item["provider"] == "repository-knowledge"
    )
    assert structured_result["metadata"]["generator_commands_executed"] == 0
    assert structured_result["metadata"]["validator_commands_executed"] == 0
    assert view["estimated_tokens"] <= view["projection"]["max_budget"]
    assert view["projection"]["coverage_requirements_lost"] == []

    calls_before_replay = external.calls
    replayed = replay_run(result.run_directory)
    assert external.calls == calls_before_replay
    assert replayed.checksum == replayed.with_checksum().checksum
    assert replayed.evidence
    assert all(item.metadata.get("source_candidate_id") for item in replayed.evidence)
    assert any(item.metadata.get("satisfied_requirements") for item in replayed.evidence)
