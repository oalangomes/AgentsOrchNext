from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from agentsorch.configuration import load_config
from agentsorch.registry import LocalRegistry, RegistryError


def test_repository_configuration_overrides_builtin_agent_and_coder(tmp_path: Path) -> None:
    config_dir = tmp_path / ".agentsorch"
    config_dir.mkdir()
    (config_dir / "agents.yaml").write_text(
        yaml.safe_dump(
            {
                "agents": [
                    {
                        "id": "engineering-delivery",
                        "source_type": "repo-owned",
                        "source_ref": ".agentsorch/agents/delivery.md",
                        "trust_level": "reviewed",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (config_dir / "coders.yaml").write_text(
        yaml.safe_dump({"coders": {"codex": {"command": "/opt/codex"}}}),
        encoding="utf-8",
    )

    config = load_config(tmp_path, include_global=False)

    assert config.agents["engineering-delivery"].source_type == "repo-owned"
    assert config.agents["engineering-delivery"].capabilities == (
        "implementation",
        "test-coverage",
    )
    assert config.coders["codex"].command == "/opt/codex"
    assert config.checksum.startswith("sha256:")


def test_registry_detects_agent_source_drift(tmp_path: Path) -> None:
    agent_dir = tmp_path / ".agentsorch" / "agents"
    agent_dir.mkdir(parents=True)
    source = agent_dir / "delivery.md"
    source.write_text("version one", encoding="utf-8")
    (tmp_path / ".agentsorch" / "agents.yaml").write_text(
        yaml.safe_dump(
            {
                "agents": [
                    {
                        "id": "repo-delivery",
                        "type": "developer",
                        "source_type": "repo-owned",
                        "source_ref": ".agentsorch/agents/delivery.md",
                        "capabilities": ["implementation"],
                        "accepts_context_profiles": ["developer"],
                        "produces": ["files_changed"],
                        "compatible_coders": ["codex"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    config = load_config(tmp_path, include_global=False)
    registry = LocalRegistry(config, tmp_path)
    checksum = registry.agent("repo-delivery").checksum

    source.write_text("version two", encoding="utf-8")
    refreshed = LocalRegistry(config, tmp_path)

    with pytest.raises(RegistryError, match="drift detected"):
        refreshed.verify("repo-delivery", checksum)


def test_registry_discovers_unregistered_repository_agents(tmp_path: Path) -> None:
    directory = tmp_path / ".github" / "agents"
    directory.mkdir(parents=True)
    (directory / "Security Review.md").write_text("Review security.", encoding="utf-8")
    registry = LocalRegistry(load_config(tmp_path, include_global=False), tmp_path)

    discovered = registry.discover_agents()

    assert len(discovered) == 1
    assert discovered[0].id == "security-review"
    assert discovered[0].source_type == "adopted"
    assert discovered[0].trust_level == "untrusted"
    assert discovered[0].checksum is not None


def test_registry_discovers_repository_skills_by_directory_name(tmp_path: Path) -> None:
    directory = tmp_path / "skills" / "security-review"
    directory.mkdir(parents=True)
    (directory / "SKILL.md").write_text("Review security.", encoding="utf-8")
    registry = LocalRegistry(load_config(tmp_path, include_global=False), tmp_path)

    discovered = registry.discover_agents()

    assert len(discovered) == 1
    assert discovered[0].id == "security-review"
    assert discovered[0].source_ref == "skills/security-review/SKILL.md"


def test_configuration_schema_rejects_unknown_sections(tmp_path: Path) -> None:
    directory = tmp_path / ".agentsorch"
    directory.mkdir()
    (directory / "config.yaml").write_text("surprise: true\n", encoding="utf-8")

    with pytest.raises(ValueError, match="unknown configuration sections"):
        load_config(tmp_path, include_global=False)


def test_registry_resolves_authorized_cross_repository_source(tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir()
    (shared / "agent.md").write_text("Shared agent instructions.", encoding="utf-8")
    consumer = tmp_path / "consumer"
    config_dir = consumer / ".agentsorch"
    config_dir.mkdir(parents=True)
    (config_dir / "config.yaml").write_text(
        yaml.safe_dump(
            {
                "repositories": {"shared": {"path": str(shared), "trust_level": "reviewed"}},
                "agents": [
                    {
                        "id": "shared-reviewer",
                        "type": "review",
                        "source_type": "external",
                        "source_ref": "repo://shared/agent.md",
                        "capabilities": ["review"],
                        "accepts_context_profiles": ["review"],
                        "produces": ["findings"],
                        "trust_level": "reviewed",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    registry = LocalRegistry(load_config(consumer, include_global=False), consumer)

    assert registry.source_text(registry.agent("shared-reviewer")) == "Shared agent instructions."
