"""Architecture regressions for the pre-Slice 03 package boundaries."""

from __future__ import annotations

import hashlib
import importlib
from pathlib import Path

import agentsorch
from agentsorch import context, lifecycle


ROOT = Path(__file__).parents[1]
PRODUCT_ROOT = ROOT / "src" / "agentsorch"
PUBLIC_API_SIZE_BEFORE_REFACTOR = 145
PUBLIC_API_SHA256_BEFORE_REFACTOR = (
    "768740eab8424caea0b872467dc8de16b3e9d395edb3d5a6b216592047036713"
)
LEGACY_CONTEXT_RESOLUTION_API = (
    "CapabilitySource",
    "ContextProvider",
    "ContextProviderDefinition",
    "ContextProviderError",
    "ContextProviderResult",
    "ContextQualityMetrics",
    "ContextQuery",
    "ContextReference",
    "ContextResolutionError",
    "ContextResolutionPolicy",
    "ContextResolutionReport",
    "ContextResolutionRequest",
    "ContextResolver",
    "CoverageReport",
    "CrossRepositoryPolicy",
    "EvidenceCandidate",
    "EvidenceCoverage",
    "EvidenceRelationship",
    "QueryIntentSupport",
    "RequirementSatisfaction",
    "RequirementSatisfactionMatrix",
    "ResolutionMode",
    "build_context_query",
    "build_query_terms",
    "detect_references",
    "evaluate_context_quality",
    "evaluate_requirement_satisfaction",
    "get_context_provider_adapter",
    "register_context_provider_adapter",
)


def _module_path(module_name: str) -> Path:
    module = importlib.import_module(module_name)
    assert module.__file__ is not None
    return Path(module.__file__).resolve().relative_to(PRODUCT_ROOT)


def test_public_api_export_set_and_facade_identity_are_preserved() -> None:
    exports = set(agentsorch.__all__)
    digest = hashlib.sha256("\n".join(sorted(exports)).encode()).hexdigest()

    assert len(agentsorch.__all__) == len(exports) == PUBLIC_API_SIZE_BEFORE_REFACTOR
    assert digest == PUBLIC_API_SHA256_BEFORE_REFACTOR
    assert agentsorch.StageDefinition is lifecycle.StageDefinition
    assert agentsorch.ContextView is context.ContextView


def test_domain_implementations_reside_under_their_owning_packages() -> None:
    expected_boundaries = {
        "agentsorch.lifecycle.definitions": "lifecycle",
        "agentsorch.lifecycle.configured": "lifecycle",
        "agentsorch.context.resolution": "context",
        "agentsorch.context.query.planning": "context",
        "agentsorch.context.providers.github_issues": "context",
        "agentsorch.execution.adapters": "execution",
        "agentsorch.execution.executors": "execution",
        "agentsorch.knowledge.ingestion": "knowledge",
        "agentsorch.knowledge.search": "knowledge",
        "agentsorch.knowledge.backends.local_semantic": "knowledge",
        "agentsorch.knowledge.backends.solr": "knowledge",
        "agentsorch.knowledge.repository.indexing": "knowledge",
    }

    for module_name, boundary in expected_boundaries.items():
        assert _module_path(module_name).parts[0] == boundary


def test_documented_legacy_context_resolution_facade_preserves_symbol_identity() -> None:
    legacy = importlib.import_module("agentsorch.context_resolution")
    current = importlib.import_module("agentsorch.context.resolution")

    assert tuple(legacy.__all__) == LEGACY_CONTEXT_RESOLUTION_API
    for symbol in LEGACY_CONTEXT_RESOLUTION_API:
        assert getattr(legacy, symbol) is getattr(current, symbol)
    assert legacy.ContextResolver.__module__ == "agentsorch.context.resolution"
    assert legacy.register_context_provider_adapter.__module__ == "agentsorch.context.resolution"


def test_flat_product_modules_cannot_reintroduce_removed_ownership_leaks() -> None:
    assert not tuple(PRODUCT_ROOT.glob("repository_*.py"))
    assert not tuple(PRODUCT_ROOT.rglob("lifecycle_slice*.py"))
    assert not tuple(PRODUCT_ROOT.rglob("*_benchmark.py"))


def test_generated_runtime_audit_directory_is_ignored() -> None:
    ignored = set((ROOT / ".agentsorch" / ".gitignore").read_text(encoding="utf-8").splitlines())

    assert "audit/" in ignored
