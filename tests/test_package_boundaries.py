"""Architecture regressions for context and Slice 03 package boundaries."""

from __future__ import annotations

import ast
import hashlib
import importlib
from pathlib import Path

import agentsorch
from agentsorch import context, lifecycle


ROOT = Path(__file__).parents[1]
PRODUCT_ROOT = ROOT / "src" / "agentsorch"
PUBLIC_API_SIZE_WITH_REPOSITORY_SOURCE_NAVIGATION = 170
PUBLIC_API_SHA256_WITH_REPOSITORY_SOURCE_NAVIGATION = (
    "09cfb383ec5105a61385a89d79bf470efc91cb1d78f8899a260f17431a958def"
)
LEGACY_CONTEXT_RESOLUTION_API = (
    "BootstrapContextResolutionAdapter",
    "CapabilitySource",
    "ContextProvider",
    "ContextProviderDefinition",
    "ContextProviderError",
    "ContextProviderResult",
    "ContextQualityMetrics",
    "ContextQuery",
    "ContextReference",
    "ContextRequirementDefaults",
    "ContextResolutionError",
    "ContextResolutionInput",
    "ContextResolutionPolicy",
    "ContextResolutionReport",
    "ContextResolutionRequest",
    "ContextResolutionRequirement",
    "ContextResolver",
    "CoverageReport",
    "CrossRepositoryPolicy",
    "EvidenceCandidate",
    "EvidenceCoverage",
    "EvidenceRelationship",
    "QueryIntentSupport",
    "RepositorySourceReference",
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

    assert (
        len(agentsorch.__all__)
        == len(exports)
        == PUBLIC_API_SIZE_WITH_REPOSITORY_SOURCE_NAVIGATION
    )
    assert digest == PUBLIC_API_SHA256_WITH_REPOSITORY_SOURCE_NAVIGATION
    assert agentsorch.StageDefinition is lifecycle.StageDefinition
    assert agentsorch.ContextView is context.ContextView
    assert agentsorch.ContextProjectionPolicy is context.ContextProjectionPolicy


def test_domain_implementations_reside_under_their_owning_packages() -> None:
    expected_boundaries = {
        "agentsorch.lifecycle.definitions": "lifecycle",
        "agentsorch.lifecycle.configured": "lifecycle",
        "agentsorch.lifecycle.recovery": "lifecycle",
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


def _imported_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.ImportFrom, ast.Import)):
            imported.update(alias.name for alias in node.names)
    return imported


def _string_constants(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }


def test_configured_context_path_and_provider_backends_keep_dependency_direction() -> None:
    configured = _imported_names(PRODUCT_ROOT / "lifecycle" / "configured.py")
    assert not {
        "CanonicalContextState",
        "ContextProfileDefinition",
        "ExecutionPlan",
        "PlanStep",
    } & configured

    context_imports = _imported_names(PRODUCT_ROOT / "context" / "resolution.py")
    assert not {
        "ConfiguredLifecycleRuntime",
        "ImplementationUnit",
        "StageDefinition",
    } & context_imports

    forbidden_provider_semantics = {
        "LifecycleDefinition",
        "StageOutcome",
        "Transition",
        "ImplementationUnit",
    }
    provider_paths = (
        PRODUCT_ROOT / "context" / "providers" / "github_issues.py",
        PRODUCT_ROOT / "knowledge" / "search.py",
        PRODUCT_ROOT / "knowledge" / "backends" / "local_semantic.py",
        PRODUCT_ROOT / "knowledge" / "backends" / "solr.py",
    )
    assert all(
        not forbidden_provider_semantics & _imported_names(path)
        for path in provider_paths
    )

    configured_path = PRODUCT_ROOT / "lifecycle" / "configured.py"
    configured_tree = ast.parse(configured_path.read_text(encoding="utf-8"))
    configured_attributes = {
        node.attr for node in ast.walk(configured_tree) if isinstance(node, ast.Attribute)
    }
    assert "fan_out_by" in configured_attributes
    configured_constants = _string_constants(configured_path)
    assert "implementation_units" in configured_constants
    assert not {"technical-discovery", "implementation-design"} & configured_constants

    recovery_path = PRODUCT_ROOT / "lifecycle" / "recovery.py"
    recovery_constants = _string_constants(recovery_path)
    assert not {"technical-discovery", "implementation-design"} & recovery_constants
    assert not {
        "ContextResolver",
        "ContextProviderDefinition",
        "EvidenceCandidate",
        "ImplementationUnit",
    } & _imported_names(recovery_path)
