from __future__ import annotations

import json
from pathlib import Path

from agentsorch.knowledge.repository.evidence import KnowledgeEvidence
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.manifest import (
    ManifestConstraintEvidence,
    ManifestDependencyEvidence,
    ManifestEntryPointEvidence,
    ManifestEvidence,
    ManifestScriptEvidence,
    extract_manifest_evidence,
)
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def test_package_json_extracts_typed_node_manifest_semantics() -> None:
    content = json.dumps(
        {
            "name": "@acme/web",
            "version": "2.4.0",
            "description": "Acme web application",
            "private": True,
            "type": "module",
            "packageManager": "pnpm@10.15.0",
            "main": "dist/index.js",
            "types": "dist/index.d.ts",
            "engines": {"node": ">=22", "pnpm": ">=10"},
            "workspaces": ["apps/*", "packages/*"],
            "scripts": {
                "build": "next build",
                "test": "vitest run",
            },
            "dependencies": {
                "next": "^15.5.0",
                "react": "^19.1.0",
            },
            "devDependencies": {"vitest": "^3.2.0"},
            "peerDependencies": {"react-dom": "^19.1.0"},
            "optionalDependencies": {"sharp": "^0.34.0"},
        }
    )

    evidence = extract_manifest_evidence("apps/web/package.json", content)

    assert evidence == ManifestEvidence(
        ecosystem="node",
        name="@acme/web",
        version="2.4.0",
        description="Acme web application",
        private=True,
        module_type="module",
        package_manager="pnpm@10.15.0",
        entrypoints=(
            ManifestEntryPointEvidence(kind="main", target="dist/index.js"),
            ManifestEntryPointEvidence(kind="types", target="dist/index.d.ts"),
        ),
        runtime_constraints=(
            ManifestConstraintEvidence(name="node", requirement=">=22"),
            ManifestConstraintEvidence(name="pnpm", requirement=">=10"),
        ),
        workspaces=("apps/*", "packages/*"),
        scripts=(
            ManifestScriptEvidence(name="build", command="next build"),
            ManifestScriptEvidence(name="test", command="vitest run"),
        ),
        dependencies=(
            ManifestDependencyEvidence(
                name="vitest",
                requirement="^3.2.0",
                scope="development",
            ),
            ManifestDependencyEvidence(
                name="sharp",
                requirement="^0.34.0",
                scope="optional",
            ),
            ManifestDependencyEvidence(
                name="react-dom",
                requirement="^19.1.0",
                scope="peer",
            ),
            ManifestDependencyEvidence(
                name="next",
                requirement="^15.5.0",
                scope="runtime",
            ),
            ManifestDependencyEvidence(
                name="react",
                requirement="^19.1.0",
                scope="runtime",
            ),
        ),
    )


def test_manifest_mapping_round_trip_is_lossless() -> None:
    manifest = ManifestEvidence(
        ecosystem="node",
        name="@acme/shared",
        version="1.0.0",
        package_manager="npm@11.5.2",
        runtime_constraints=(
            ManifestConstraintEvidence(name="node", requirement=">=20"),
        ),
        workspaces=("packages/*",),
        scripts=(ManifestScriptEvidence(name="lint", command="ruff check ."),),
        dependencies=(
            ManifestDependencyEvidence(
                name="typescript",
                requirement="^5.9.0",
                scope="development",
            ),
        ),
    )
    evidence = KnowledgeEvidence(manifest=manifest)

    restored = KnowledgeEvidence.from_mapping(evidence.to_mapping())

    assert restored == evidence


def test_package_json_manifest_fails_closed_for_invalid_or_unrelated_json() -> None:
    assert extract_manifest_evidence("config.json", '{"name": "not-a-package"}') is None
    assert extract_manifest_evidence("package.json", "{invalid") is None
    assert extract_manifest_evidence("package.json", "[]") is None


def test_package_json_supports_workspace_packages_shape() -> None:
    evidence = extract_manifest_evidence(
        "package.json",
        json.dumps({"name": "root", "workspaces": {"packages": ["apps/*", "libs/*"]}}),
    )

    assert evidence is not None
    assert evidence.workspaces == ("apps/*", "libs/*")


def test_repository_indexer_persists_package_manifest_on_structural_json_chunks(
    tmp_path: Path,
) -> None:
    package = tmp_path / "package.json"
    package.write_text(
        json.dumps(
            {
                "name": "agentsorch-fixture",
                "version": "1.2.3",
                "private": True,
                "packageManager": "pnpm@10.15.0",
                "engines": {"node": ">=22"},
                "workspaces": ["apps/*"],
                "scripts": {"test": "vitest run", "build": "tsc -b"},
                "dependencies": {"express": "^5.1.0"},
                "devDependencies": {"typescript": "^5.9.0"},
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    indexer = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/node-repo",
            branch="main",
            revision="package-manifest-regression",
        ),
        symbol_extractors=default_structural_symbol_extractors(),
    )
    result = indexer.index(tmp_path)

    documents = [item for item in result.documents if item.path == "package.json"]
    assert documents
    assert {item.metadata["chunk_strategy"] for item in documents} == {"json-key", "json-object"}
    assert all(item.evidence.manifest is not None for item in documents)
    assert all(item.evidence.manifest.name == "agentsorch-fixture" for item in documents)
    assert all(item.evidence.manifest.version == "1.2.3" for item in documents)
    assert all(
        item.evidence.relations.dependencies == ("express", "typescript")
        for item in documents
    )
    manifest = documents[0].evidence.manifest
    assert manifest is not None
    assert manifest.scripts == (
        ManifestScriptEvidence(name="build", command="tsc -b"),
        ManifestScriptEvidence(name="test", command="vitest run"),
    )
    assert manifest.dependencies == (
        ManifestDependencyEvidence(
            name="typescript",
            requirement="^5.9.0",
            scope="development",
        ),
        ManifestDependencyEvidence(
            name="express",
            requirement="^5.1.0",
            scope="runtime",
        ),
    )
    assert result.changes.removal_detection_complete is True
