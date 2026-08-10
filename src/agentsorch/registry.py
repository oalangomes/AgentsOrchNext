"""Local canonical registry and discovery of repository-owned agents."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from pathlib import Path

from agentsorch.configuration import AgentsOrchConfig
from agentsorch.models import AgentDefinition


class RegistryError(ValueError):
    pass


class LocalRegistry:
    def __init__(self, config: AgentsOrchConfig, workspace: Path) -> None:
        self.config = config
        self.workspace = workspace.resolve()
        self.agents = {
            agent_id: self._with_checksum(agent) for agent_id, agent in config.agents.items()
        }

    def agent(self, agent_id: str) -> AgentDefinition:
        try:
            return self.agents[agent_id]
        except KeyError as exc:
            raise RegistryError(f"unknown agent {agent_id!r}") from exc

    def source_text(self, agent: AgentDefinition) -> str:
        if agent.source_ref.startswith("builtin://"):
            return _builtin_agent_instructions(agent.id)
        path = self._source_path(agent)
        if not path.is_file():
            raise RegistryError(f"agent source not found: {agent.source_ref}")
        return path.read_text(encoding="utf-8")

    def verify(self, agent_id: str, expected_checksum: str | None) -> None:
        current = self.agent(agent_id).checksum
        if expected_checksum and current != expected_checksum:
            raise RegistryError(
                f"agent drift detected for {agent_id!r}: "
                f"planned={expected_checksum} current={current}"
            )

    def discover_agents(self) -> tuple[AgentDefinition, ...]:
        discovered: list[AgentDefinition] = []
        patterns = (
            ".agentsorch/agents/*.md",
            ".github/agents/*.md",
            ".claude/agents/*.md",
            ".codex/skills/*/SKILL.md",
            "skills/*/SKILL.md",
        )
        existing_refs = {agent.source_ref for agent in self.agents.values()}
        for pattern in patterns:
            for path in sorted(self.workspace.glob(pattern)):
                source_ref = path.relative_to(self.workspace).as_posix()
                if source_ref in existing_refs:
                    continue
                agent_id = _slug(path.parent.name if path.name == "SKILL.md" else path.stem)
                discovered.append(
                    self._with_checksum(
                        AgentDefinition(
                            id=agent_id,
                            type="developer",
                            source_type="adopted",
                            source_ref=source_ref,
                            capabilities=("implementation",),
                            accepts_context_profiles=("developer",),
                            produces=("files_changed", "tests_run", "residual_risks"),
                            compatible_coders=("codex",),
                            trust_level="untrusted",
                        )
                    )
                )
        return tuple(discovered)

    def export_catalog(self, path: Path) -> Path:
        payload = {
            "schema_version": 1,
            "kind": "agentsorch-agent-catalog",
            "agents": [
                agent.to_mapping() for agent in sorted(self.agents.values(), key=lambda x: x.id)
            ],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        return path

    def import_catalog(self, path: Path) -> tuple[AgentDefinition, ...]:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise RegistryError(f"invalid catalog {path}: {exc}") from exc
        if not isinstance(payload, dict) or payload.get("kind") != "agentsorch-agent-catalog":
            raise RegistryError(f"invalid AgentsOrch catalog: {path}")
        raw_agents = payload.get("agents")
        if not isinstance(raw_agents, list):
            raise RegistryError("catalog agents must be a list")
        agents: list[AgentDefinition] = []
        for raw in raw_agents:
            if not isinstance(raw, dict):
                raise RegistryError("catalog agent must be a mapping")
            agent = AgentDefinition.from_mapping({str(key): value for key, value in raw.items()})
            if agent.trust_level == "untrusted" and not self.config.policy.allow_untrusted_agents:
                continue
            agents.append(agent)
        return tuple(agents)

    def _with_checksum(self, agent: AgentDefinition) -> AgentDefinition:
        content: bytes
        if agent.source_ref.startswith("builtin://"):
            content = _builtin_agent_instructions(agent.id).encode("utf-8")
        else:
            path = self._source_path(agent)
            if path.is_file():
                content = path.read_bytes()
            elif agent.checksum:
                return agent
            else:
                content = f"missing:{agent.source_ref}:{agent.version}".encode()
        checksum = "sha256:" + hashlib.sha256(content).hexdigest()
        if agent.checksum and agent.checksum != checksum:
            raise RegistryError(f"configured checksum does not match source for agent {agent.id!r}")
        return replace(agent, checksum=checksum)

    def _source_path(self, agent: AgentDefinition) -> Path:
        if agent.source_ref.startswith("repo://"):
            reference = agent.source_ref.removeprefix("repo://")
            repository_id, separator, relative = reference.partition("/")
            if not separator or repository_id not in self.config.repositories:
                raise RegistryError(f"unknown repository source: {agent.source_ref}")
            repository = self.config.repositories[repository_id]
            root = Path(repository.path).expanduser().resolve()
            resolved = (root / relative).resolve()
            try:
                resolved.relative_to(root)
            except ValueError as exc:
                raise RegistryError(f"agent source escapes repository: {agent.source_ref}") from exc
            return resolved
        path = Path(agent.source_ref)
        if not path.is_absolute():
            path = self.workspace / path
        resolved = path.resolve()
        try:
            resolved.relative_to(self.workspace)
        except ValueError as exc:
            raise RegistryError(
                f"agent source must remain in workspace: {agent.source_ref}"
            ) from exc
        return resolved


def _slug(value: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return normalized or "adopted-agent"


def _builtin_agent_instructions(agent_id: str) -> str:
    instructions = {
        "functional-analyst": (
            "Analyze the request and repository evidence. Produce concise functional notes, "
            "assumptions, and testable acceptance criteria. Do not modify files."
        ),
        "engineering-delivery": (
            "Implement the requested engineering change in the workspace. Follow repository "
            "instructions, keep scope narrow, and translate every acceptance criterion into "
            "positive, negative, boundary, and malformed-input checks when applicable. Run "
            "focused verification and report files changed, tests run, and residual risks."
        ),
        "qa-spec": (
            "Independently verify every acceptance criterion against the changed code, tests, "
            "and gate results. Treat missing evidence as a failure. Do not modify files. Return "
            "one JSON object whose outputs contain verification_notes, release_risk, and "
            "acceptance_status ('passed' or 'failed'). Request a replan when acceptance_status "
            "is failed."
        ),
        "configuration-advisor": (
            "Inspect repository evidence and propose the smallest declarative AgentsOrch "
            "configuration that satisfies the request. Never modify source-of-truth configuration."
        ),
        "functional-planner": (
            "Decompose requests into the minimum typed flow needed to establish requirements, "
            "implementation, and verification. Prefer existing agents and explicit handoffs."
        ),
        "architecture-planner": (
            "Review a proposed flow for architectural risk, missing dependencies, context profile "
            "fit, and verification. Keep the resulting flow explicit and minimal."
        ),
    }
    return instructions.get(agent_id, f"Execute the governed agent contract {agent_id}.")
