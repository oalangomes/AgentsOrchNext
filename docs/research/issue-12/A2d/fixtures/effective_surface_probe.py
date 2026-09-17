"""Exercise exact-version prompt/source and MCP registration introspection.

This research-only fixture creates disposable workspaces and Codex state roots.
It never invokes a model or reads authentication material.  Its JSON summary
contains booleans and hashes only, so no sentinel instruction text is committed
or printed.  It is intentionally not production attestation infrastructure.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any


SENTINELS = {
    "agents": "A2D_AGENT_SENTINEL_DO_NOT_EXECUTE",
    "skill": "A2D_SKILL_SENTINEL_DO_NOT_EXECUTE",
    "project_config": "A2D_PROJECT_CONFIG_SENTINEL",
    "mcp": "a2d-mcp-sentinel",
}


def stable_digest(value: object) -> str:
    """Return a stable digest without revealing the inspected prompt payload."""

    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def invoke(
    codex: Path, state_root: Path, workspace: Path, *arguments: str
) -> subprocess.CompletedProcess[str]:
    """Run Codex without ambient user state or configuration."""

    environment = {
        "HOME": str(state_root),
        "CODEX_HOME": str(state_root),
        "PATH": os.environ["PATH"],
        "LANG": "C.UTF-8",
        "LC_ALL": "C.UTF-8",
        "TERM": "dumb",
    }
    return subprocess.run(
        [str(codex), *arguments],
        cwd=workspace,
        env=environment,
        text=True,
        capture_output=True,
        check=False,
    )


def prompt_input(
    codex: Path, state_root: Path, workspace: Path, *overrides: str
) -> Any:
    """Render the exact executable's model-visible prompt input artifact."""

    result = invoke(codex, state_root, workspace, *overrides, "debug", "prompt-input", "A2D probe")
    if result.returncode:
        raise RuntimeError(f"prompt_input_failed:{result.returncode}:{result.stderr[:200]}")
    return json.loads(result.stdout)


def prompt_contains(prompt: Any, sentinel: str) -> bool:
    """Determine whether an exact sentinel reached the prompt input artifact."""

    return sentinel in json.dumps(prompt, sort_keys=True)


def write_controls(workspace: Path, state_root: Path) -> None:
    """Plant project, skill, config, and MCP controls in documented paths."""

    (workspace / "AGENTS.md").write_text(SENTINELS["agents"], encoding="utf-8")
    skill = workspace / ".agents" / "skills" / "a2d-skill"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: a2d-skill\ndescription: " + SENTINELS["skill"] + "\n---\n\n"
        + SENTINELS["skill"],
        encoding="utf-8",
    )
    project_config = workspace / ".codex"
    project_config.mkdir()
    (project_config / "config.toml").write_text(
        "project_doc_fallback_filenames = [\"" + SENTINELS["project_config"] + "\"]\n",
        encoding="utf-8",
    )
    (state_root / "config.toml").write_text(
        "[mcp_servers." + SENTINELS["mcp"] + "]\ncommand = \"/bin/false\"\n",
        encoding="utf-8",
    )


def write_plugin_marketplace(root: Path) -> Path:
    """Create a local plugin marketplace whose presence the CLI can report."""

    marketplace = root / "marketplace"
    plugin = marketplace / "plugins" / "a2d-plugin"
    metadata = plugin / ".codex-plugin"
    skill = plugin / "skills" / "a2d-plugin-skill"
    metadata.mkdir(parents=True)
    skill.mkdir(parents=True)
    manifest = marketplace / ".agents" / "plugins"
    manifest.mkdir(parents=True)
    (manifest / "marketplace.json").write_text(
        json.dumps(
            {
                "name": "a2d-marketplace",
                "interface": {"displayName": "A2d controls"},
                "plugins": [
                    {
                        "name": "a2d-plugin",
                        "source": {"source": "local", "path": "./plugins/a2d-plugin"},
                        "policy": {"installation": "AVAILABLE"},
                        "category": "Developer Tools",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (metadata / "plugin.json").write_text(
        json.dumps(
            {
                "name": "a2d-plugin",
                "version": "1.0.0",
                "description": "A2d plugin discovery control",
                "skills": "./skills/",
            }
        ),
        encoding="utf-8",
    )
    (skill / "SKILL.md").write_text(
        "---\nname: a2d-plugin-skill\ndescription: A2D_PLUGIN_SENTINEL\n---\n\nA2D_PLUGIN_SENTINEL\n",
        encoding="utf-8",
    )
    return marketplace


def main() -> None:
    """Run positive and negative source-discovery controls and emit JSON."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--codex", type=Path, required=True)
    arguments = parser.parse_args()
    codex = arguments.codex.resolve()
    # Codex deliberately refuses helper aliases under /tmp.  /var/tmp is still
    # disposable for this probe but exercises the same non-/tmp state behavior
    # as A2c's in-container /state mount.
    with tempfile.TemporaryDirectory(prefix="agentsorch-a2d-surface-", dir="/var/tmp") as root_text:
        root = Path(root_text)
        workspace = root / "workspace"
        state_root = root / "state"
        workspace.mkdir()
        state_root.mkdir()

        controls = prompt_input(codex, state_root, workspace)
        write_controls(workspace, state_root)
        enabled = prompt_input(codex, state_root, workspace)
        mcp_enabled = invoke(codex, state_root, workspace, "mcp", "list", "--json")
        if mcp_enabled.returncode:
            raise RuntimeError(f"mcp_list_enabled_failed:{mcp_enabled.returncode}")
        mcp_entries = json.loads(mcp_enabled.stdout)

        (workspace / "AGENTS.md").unlink()
        for path in sorted((workspace / ".agents").rglob("*"), reverse=True):
            if path.is_file():
                path.unlink()
            else:
                path.rmdir()
        (workspace / ".agents").rmdir()
        for path in (workspace / ".codex").iterdir():
            path.unlink()
        (workspace / ".codex").rmdir()
        (state_root / "config.toml").unlink()
        removed = prompt_input(codex, state_root, workspace)
        mcp_removed = invoke(codex, state_root, workspace, "mcp", "list", "--json")
        if mcp_removed.returncode:
            raise RuntimeError(f"mcp_list_removed_failed:{mcp_removed.returncode}")
        bundled_skills_disabled = prompt_input(
            codex,
            state_root,
            workspace,
            "-c",
            "skills.bundled.enabled=false",
            "-c",
            "skills.include_instructions=false",
        )

        marketplace = write_plugin_marketplace(root)
        market_added = invoke(
            codex, state_root, workspace, "plugin", "marketplace", "add", "--json", str(marketplace)
        )
        if market_added.returncode:
            raise RuntimeError(f"plugin_marketplace_add_failed:{market_added.returncode}:{market_added.stderr[:200]}")
        available_plugins = invoke(codex, state_root, workspace, "plugin", "list", "--available", "--json")
        installed_plugin = invoke(codex, state_root, workspace, "plugin", "add", "--json", "a2d-plugin@a2d-marketplace")
        if installed_plugin.returncode:
            raise RuntimeError(f"plugin_install_failed:{installed_plugin.returncode}:{installed_plugin.stderr[:200]}")
        installed_plugins = invoke(codex, state_root, workspace, "plugin", "list", "--json")
        if available_plugins.returncode or installed_plugins.returncode:
            raise RuntimeError("plugin_list_failed")

        with codex.open("rb") as executable:
            executable_sha256 = hashlib.file_digest(executable, "sha256").hexdigest()
        result = {
            "schema_version": 1,
            "codex_executable_sha256": executable_sha256,
            "prompt_artifact_digests": {
                "baseline": stable_digest(controls),
                "controls_enabled": stable_digest(enabled),
                "controls_removed": stable_digest(removed),
            },
            "agents_control_visible": prompt_contains(enabled, SENTINELS["agents"]),
            "agents_control_removed": not prompt_contains(removed, SENTINELS["agents"]),
            "skill_control_visible": prompt_contains(enabled, SENTINELS["skill"]),
            "skill_control_removed": not prompt_contains(removed, SENTINELS["skill"]),
            "system_skill_catalog_visible": all(
                prompt_contains(controls, name)
                for name in ("imagegen", "openai-docs", "skill-creator")
            ),
            "system_skill_catalog_disabled_by_explicit_override": not any(
                prompt_contains(bundled_skills_disabled, name)
                for name in ("imagegen", "openai-docs", "skill-creator")
            ),
            "project_config_control_visible": prompt_contains(enabled, SENTINELS["project_config"]),
            "project_config_control_removed": not prompt_contains(removed, SENTINELS["project_config"]),
            "mcp_control_detected": any(entry.get("name") == SENTINELS["mcp"] for entry in mcp_entries),
            "mcp_control_removed": json.loads(mcp_removed.stdout) == [],
            "plugin_marketplace_detected": "a2d-marketplace" in market_added.stdout,
            "plugin_control_available": "a2d-plugin" in available_plugins.stdout,
            "plugin_control_installed": "a2d-plugin" in installed_plugins.stdout,
            "state_paths_after_probe": sorted(
                str(path.relative_to(state_root)) for path in state_root.rglob("*")
            ),
        }
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
