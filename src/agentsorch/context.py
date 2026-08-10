"""Context-first projection for one governed execution step.

This module intentionally contains only local collection and state projection.
Semantic/graph providers are extension points for later milestones and are not
part of the bootstrap path.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.models import ContextProfileDefinition, ExecutionPlan, PlanStep


class ContextError(ValueError):
    pass


@dataclass(frozen=True)
class ContextItem:
    id: str
    knowledge_type: str
    source: str
    content: str
    title: str | None = None
    revision: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        data = asdict(self)
        return {key: value for key, value in data.items() if value not in (None, {}, ())}


@dataclass(frozen=True)
class ContextView:
    schema_version: int
    profile: str
    step_id: str
    demand_id: str
    plan_id: str
    plan_version: int
    state_version: int
    state_checksum: str
    objective: str
    repository: str
    items: tuple[ContextItem, ...]
    constraints: dict[str, object]
    expected_outputs: tuple[str, ...]
    evidence_refs: tuple[str, ...]
    estimated_tokens: int
    budget_usage: dict[str, int]
    truncated: bool
    checksum: str
    generated_at: str
    instructions: tuple[str, ...] = ()

    def to_mapping(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "profile": self.profile,
            "step_id": self.step_id,
            "demand_id": self.demand_id,
            "plan_id": self.plan_id,
            "plan_version": self.plan_version,
            "state_version": self.state_version,
            "state_checksum": self.state_checksum,
            "objective": self.objective,
            "repository": self.repository,
            "instructions": list(self.instructions),
            "items": [item.to_mapping() for item in self.items],
            "constraints": self.constraints,
            "expected_outputs": list(self.expected_outputs),
            "evidence_refs": list(self.evidence_refs),
            "estimated_tokens": self.estimated_tokens,
            "budget_usage": self.budget_usage,
            "truncated": self.truncated,
            "checksum": self.checksum,
            "generated_at": self.generated_at,
        }

    def render(self) -> str:
        return json.dumps(self.to_mapping(), ensure_ascii=False, indent=2) + "\n"


ProfileContextPack = ContextView


@dataclass(frozen=True)
class RunContext:
    plan_id: str
    repository: str
    request: str
    revision: str | None = None


class ContextProjector:
    """Select a bounded, role-specific view from local and canonical items."""

    def project(
        self,
        *,
        items: list[ContextItem],
        profile: ContextProfileDefinition,
        max_tokens: int,
    ) -> tuple[tuple[ContextItem, ...], int, bool, dict[str, int]]:
        included = set(profile.state_include)
        excluded = set(profile.state_exclude)
        filtered: list[ContextItem] = []
        for item in items:
            if item.knowledge_type in excluded:
                continue
            if bool(item.metadata.get("canonical_state")) and included:
                logical_name = str(item.metadata.get("state_field", item.knowledge_type))
                if logical_name not in included and item.knowledge_type not in included:
                    continue
            filtered.append(item)

        ordered = sorted(
            enumerate(filtered),
            key=lambda pair: (-profile.priorities.get(pair[1].knowledge_type, 0), pair[0]),
        )
        selected: list[ContextItem] = []
        budget_usage: dict[str, int] = {}
        total = 0
        truncated = False
        for _, item in ordered:
            if len(selected) >= profile.max_items:
                truncated = True
                break
            tokens = _estimate_tokens(item.content)
            category_cap = profile.category_budgets.get(item.knowledge_type)
            used = budget_usage.get(item.knowledge_type, 0)
            if category_cap is not None and used + tokens > category_cap:
                truncated = True
                continue
            if total + tokens > max_tokens:
                truncated = True
                continue
            selected.append(item)
            total += tokens
            budget_usage[item.knowledge_type] = used + tokens
        return tuple(selected), total, truncated, budget_usage


class ContextBuilder:
    def __init__(
        self,
        workspace: Path,
        profiles: dict[str, ContextProfileDefinition],
        *,
        projector: ContextProjector | None = None,
    ) -> None:
        self.workspace = workspace.resolve()
        self.profiles = profiles
        self.projector = projector or ContextProjector()

    def build(
        self,
        *,
        demand: Demand,
        step: PlanStep,
        plan: ExecutionPlan,
        state: CanonicalContextState,
    ) -> ContextView:
        profile = self.profiles.get(step.profile)
        if profile is None:
            raise ContextError(f"unknown context profile {step.profile!r}")
        items = self._collect(demand=demand, profile=profile, state=state)
        max_tokens = min(step.max_context_tokens, profile.max_input_tokens)
        selected, estimated_tokens, truncated, budget_usage = self.projector.project(
            items=items,
            profile=profile,
            max_tokens=max_tokens,
        )
        evidence_refs = tuple(
            sorted(
                {
                    str(item.metadata["evidence_id"])
                    for item in selected
                    if item.metadata.get("evidence_id")
                }
            )
        )
        constraints: dict[str, object] = {
            "allowed_write_paths": list(profile.allowed_write_paths),
            "max_input_tokens": max_tokens,
        }
        payload = {
            "profile": profile.id,
            "step_id": step.id,
            "demand_id": demand.id,
            "plan_id": plan.id,
            "plan_version": plan.version,
            "state_version": state.version,
            "state_checksum": state.checksum,
            "objective": step.objective,
            "repository": str(self.workspace),
            "instructions": list(profile.instructions),
            "items": [item.to_mapping() for item in selected],
            "constraints": constraints,
            "expected_outputs": list(profile.expected_outputs),
            "evidence_refs": list(evidence_refs),
            "estimated_tokens": estimated_tokens,
            "budget_usage": budget_usage,
            "truncated": truncated,
        }
        checksum = _checksum(payload)
        return ContextView(
            schema_version=1,
            profile=profile.id,
            step_id=step.id,
            demand_id=demand.id,
            plan_id=plan.id,
            plan_version=plan.version,
            state_version=state.version,
            state_checksum=state.checksum,
            objective=step.objective,
            repository=str(self.workspace),
            items=selected,
            constraints=constraints,
            expected_outputs=profile.expected_outputs,
            evidence_refs=evidence_refs,
            estimated_tokens=estimated_tokens,
            budget_usage=budget_usage,
            truncated=truncated,
            checksum=checksum,
            generated_at=datetime.now(UTC).isoformat(),
            instructions=profile.instructions,
        )

    def _collect(
        self,
        *,
        demand: Demand,
        profile: ContextProfileDefinition,
        state: CanonicalContextState,
    ) -> list[ContextItem]:
        items: list[ContextItem] = []
        collectors = set(profile.collectors)
        if "demand" in collectors:
            items.append(
                ContextItem(
                    id="demand",
                    knowledge_type="demand",
                    source="demand.json",
                    title="Current demand",
                    content=json.dumps(demand.to_mapping(), ensure_ascii=False, indent=2),
                )
            )
        if "repository" in collectors:
            items.extend(self._repository_items())
        if "target" in collectors:
            items.extend(self._target_items(demand.target))
        if "git_state" in collectors:
            item = self._git_state_item()
            if item is not None:
                items.append(item)
        if "tests" in collectors:
            item = self._tests_index_item(demand.target)
            if item is not None:
                items.append(item)
        items.extend(_state_items(state))
        return items

    def _repository_items(self) -> list[ContextItem]:
        items: list[ContextItem] = []
        for name in ("AGENTS.md", "README.md", "pyproject.toml"):
            path = self.workspace / name
            if path.is_file():
                items.append(_file_item(self.workspace, path, "repository", max_chars=12_000))
        return items

    def _target_items(self, target: str | None) -> list[ContextItem]:
        if not target:
            return []
        candidate = (self.workspace / target).resolve()
        try:
            candidate.relative_to(self.workspace)
        except ValueError:
            return []
        if candidate.is_file():
            return [_file_item(self.workspace, candidate, "code", max_chars=24_000)]
        needle = Path(target).name.lower()
        if not needle:
            return []
        matches = [
            path
            for path in self.workspace.rglob("*")
            if path.is_file()
            and needle in path.name.lower()
            and not _ignored(path.relative_to(self.workspace))
        ][:5]
        return [_file_item(self.workspace, path, "code", max_chars=8_000) for path in matches]

    def _git_state_item(self) -> ContextItem | None:
        try:
            completed = subprocess.run(
                ["git", "status", "--short", "--branch"],
                cwd=self.workspace,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if completed.returncode != 0:
            return None
        return ContextItem(
            id="git-state",
            knowledge_type="repository",
            source="git",
            title="Git state",
            content=completed.stdout.strip(),
        )

    def _tests_index_item(self, target: str | None) -> ContextItem | None:
        tests = self.workspace / "tests"
        if not tests.is_dir():
            return None
        needle = Path(target).stem.lower() if target else ""
        paths = [
            path.relative_to(self.workspace).as_posix()
            for path in tests.rglob("test*.py")
            if not needle or needle in path.name.lower()
        ][:30]
        if not paths:
            return None
        return ContextItem(
            id="tests-index",
            knowledge_type="tests",
            source="tests/",
            title="Relevant test files",
            content="\n".join(paths),
        )


def _state_items(state: CanonicalContextState) -> list[ContextItem]:
    items: list[ContextItem] = []

    def add(field_name: str, knowledge_type: str, value: object) -> None:
        if value in (None, [], (), {}, ""):
            return
        items.append(
            ContextItem(
                id=f"state:{field_name}",
                knowledge_type=knowledge_type,
                source=f"state/current.json#{field_name}",
                content=json.dumps(value, ensure_ascii=False, default=str, indent=2),
                metadata={"canonical_state": True, "state_field": field_name},
            )
        )

    add("relevant_files", "code", list(state.relevant_files))
    add("symbols", "code", list(state.symbols))
    add("business_rules", "business_rules", list(state.business_rules))
    add("decisions", "decisions", [item.to_mapping() for item in state.decisions])
    add("handoff", "handoff", [item.to_mapping() for item in state.handoffs])
    add("relevant_tests", "tests", list(state.relevant_tests))
    add("relationships", "relationships", list(state.relationships))
    for evidence in state.evidence:
        items.append(
            ContextItem(
                id=f"evidence:{evidence.id}",
                knowledge_type=evidence.kind,
                source=evidence.source,
                content=evidence.content,
                title=evidence.title,
                revision=evidence.revision,
                metadata={
                    "canonical_state": True,
                    "state_field": "evidence",
                    "evidence_id": evidence.id,
                    "trust_level": evidence.trust_level,
                },
            )
        )
    return items


def _file_item(workspace: Path, path: Path, knowledge_type: str, *, max_chars: int) -> ContextItem:
    relative = path.relative_to(workspace).as_posix()
    try:
        content = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        content = ""
    if len(content) > max_chars:
        content = content[:max_chars] + "\n...[truncated]"
    return ContextItem(
        id="file:" + relative,
        knowledge_type=knowledge_type,
        source=relative,
        title=relative,
        content=content,
        metadata={"checksum": _checksum(content)},
    )


def _ignored(path: Path) -> bool:
    return any(part in {".git", ".agentsorch", ".venv", "node_modules", "build", "dist"} for part in path.parts)


def _estimate_tokens(content: str) -> int:
    return max(1, len(content) // 4)


def _checksum(payload: object) -> str:
    rendered = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(rendered.encode("utf-8")).hexdigest()
