"""Context-first projection for one governed execution step.

This module intentionally contains only local collection and state projection.
Semantic/graph providers are extension points for later milestones and are not
part of the bootstrap path.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path

from agentsorch.contracts import CanonicalContextState, Demand
from agentsorch.models import (
    ContextProfileDefinition,
    EvidenceRequirement,
    ExecutionPlan,
    PlanStep,
)


class ContextError(ValueError):
    """Represent invalid or unavailable context construction state."""

    pass


@dataclass(frozen=True)
class ContextItem:
    """Represent one bounded context item eligible for projection."""

    id: str
    knowledge_type: str
    source: str
    content: str
    title: str | None = None
    revision: str | None = None
    metadata: dict[str, object] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping for this context item."""

        data = asdict(self)
        return {key: value for key, value in data.items() if value not in (None, {}, ())}


@dataclass(frozen=True)
class ContextView:
    """Represent the bounded governed context delivered to one execution step."""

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
    projection: dict[str, object] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping for the bounded context view."""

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
            "projection": self.projection,
        }

    def render(self) -> str:
        """Render the context view as deterministic formatted JSON."""

        return json.dumps(self.to_mapping(), ensure_ascii=False, indent=2) + "\n"


ProfileContextPack = ContextView


@dataclass(frozen=True)
class RunContext:
    """Carry the minimal run identity used while building execution context."""

    plan_id: str
    repository: str
    request: str
    revision: str | None = None


@dataclass(frozen=True)
class ContextProjection:
    """Represent one bounded projection result with audit telemetry."""

    items: tuple[ContextItem, ...]
    estimated_tokens: int
    truncated: bool
    budget_usage: dict[str, int]
    telemetry: dict[str, object]


@dataclass(frozen=True)
class ProjectionRetentionDependency:
    """Require neutral item identities to survive with one retained anchor."""

    anchor_item_id: str
    required_item_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        anchor = self.anchor_item_id.strip()
        if not anchor:
            raise ValueError("projection retention dependency anchor is required")
        required = tuple(
            sorted(
                {
                    item.strip()
                    for item in self.required_item_ids
                    if item.strip() and item.strip() != anchor
                }
            )
        )
        if not required:
            raise ValueError("projection retention dependency requires another item")
        object.__setattr__(self, "anchor_item_id", anchor)
        object.__setattr__(self, "required_item_ids", required)

    def to_mapping(self) -> dict[str, object]:
        """Return deterministic audit data without satisfaction semantics."""

        return {
            "anchor_item_id": self.anchor_item_id,
            "required_item_ids": list(self.required_item_ids),
        }


@dataclass(frozen=True)
class ContextProjectionPolicy:
    """Context-owned projection limits, independent of bootstrap profiles."""

    max_items: int = 40
    max_input_tokens: int = 24_000
    state_include: tuple[str, ...] = ()
    state_exclude: tuple[str, ...] = ()
    category_budgets: dict[str, int] = field(default_factory=dict)
    priorities: dict[str, int] = field(default_factory=dict)
    evidence_requirements: tuple[EvidenceRequirement, ...] = ()


@dataclass(frozen=True)
class ProjectionRecallMetrics:
    """Summarize offline recall of resolver-selected evidence after projection."""

    selected_total: int
    projected_total: int
    projected_selected: int
    recall: float

    def to_mapping(self) -> dict[str, object]:
        """Return a serializable mapping for the projection recall metrics."""

        return asdict(self)


def evaluate_projection_recall(
    selected_evidence_refs: tuple[str, ...],
    view: ContextView,
) -> ProjectionRecallMetrics:
    """Offline metric; callers provide resolver-selected benchmark truth."""

    selected = set(selected_evidence_refs)
    projected = set(view.evidence_refs)
    retained = selected.intersection(projected)
    return ProjectionRecallMetrics(
        selected_total=len(selected),
        projected_total=len(projected),
        projected_selected=len(retained),
        recall=len(retained) / len(selected) if selected else 1.0,
    )


class ContextProjector:
    """Select a bounded, role-specific view from local and canonical items."""

    def project(
        self,
        *,
        items: list[ContextItem],
        profile: ContextProfileDefinition,
        max_tokens: int,
        retention_dependencies: tuple[ProjectionRetentionDependency, ...] = (),
    ) -> tuple[tuple[ContextItem, ...], int, bool, dict[str, int]]:
        """Compatibility surface for callers that predate composition telemetry."""

        result = self.compose(
            items=items,
            profile=profile,
            max_tokens=max_tokens,
            retention_dependencies=retention_dependencies,
        )
        return result.items, result.estimated_tokens, result.truncated, result.budget_usage

    def compose(
        self,
        *,
        items: list[ContextItem],
        profile: ContextProfileDefinition | ContextProjectionPolicy,
        max_tokens: int,
        retention_dependencies: tuple[ProjectionRetentionDependency, ...] = (),
    ) -> ContextProjection:
        """Compose a deterministic bounded projection with retention telemetry."""

        dependency_index = _projection_retention_index(retention_dependencies)
        included = set(profile.state_include)
        excluded = set(profile.state_exclude)
        filtered: list[ContextItem] = []
        actions: list[dict[str, object]] = []
        for item in items:
            if item.knowledge_type in excluded:
                actions.append(_projection_action(item, "omitted", "profile_excluded"))
                continue
            if bool(item.metadata.get("canonical_state")) and included:
                logical_name = str(item.metadata.get("state_field", item.knowledge_type))
                if logical_name not in included and item.knowledge_type not in included:
                    actions.append(_projection_action(item, "omitted", "state_projection"))
                    continue
            filtered.append(item)

        filtered_ids = {item.id for item in filtered}
        protected_ids = {
            item_id
            for anchor_id in sorted(dependency_index)
            if anchor_id in filtered_ids
            for item_id in _projection_retention_closure(anchor_id, dependency_index)
            if item_id in filtered_ids
        }
        compacted, compaction_actions = _compact_equivalent_items(
            filtered,
            protected_item_ids=protected_ids,
        )
        actions.extend(compaction_actions)
        ordered = sorted(compacted, key=lambda item: _composition_order(item, profile))
        item_by_id = {item.id: item for item in ordered}
        selected: list[ContextItem] = []
        budget_usage: dict[str, int] = {}
        total = 0
        deferred: list[tuple[ContextItem, str]] = []
        selected_ids: set[str] = set()

        required_order: list[ContextItem] = []
        for requirement in sorted(
            profile.evidence_requirements, key=lambda item: (-item.priority, item.id)
        ):
            matches = [
                item for item in ordered if _item_matches_requirement(item, requirement)
            ]
            for anchor in matches[: requirement.minimum_relevant]:
                required_order.extend(
                    item_by_id[item_id]
                    for item_id in _projection_retention_closure(
                        anchor.id, dependency_index
                    )
                    if item_id in item_by_id
                )
        required_order = list({item.id: item for item in required_order}.values())
        required_ids = {item.id for item in required_order}

        def include_item(item: ContextItem, *, allow_reallocation: bool) -> bool:
            nonlocal total
            if item.id in selected_ids:
                return True
            if len(selected) >= profile.max_items:
                deferred.append((item, "max_items"))
                return False
            prepared = _compact_structured_item(item)
            tokens = _estimate_tokens(prepared.content)
            category_cap = profile.category_budgets.get(item.knowledge_type)
            used = budget_usage.get(item.knowledge_type, 0)
            if (
                not allow_reallocation
                and category_cap is not None
                and used + tokens > category_cap
            ):
                deferred.append((item, "category_target"))
                return False
            if total + tokens > max_tokens:
                available = max_tokens - total
                if available <= 0:
                    deferred.append((item, "global_budget"))
                    return False
                prepared = _truncate_item(prepared, available)
                tokens = _estimate_tokens(prepared.content)
                if tokens > available or not prepared.content.strip():
                    deferred.append((item, "global_budget"))
                    return False
                actions.append(_projection_action(item, "truncated", "global_budget"))
            selected.append(prepared)
            selected_ids.add(item.id)
            total += tokens
            budget_usage[item.knowledge_type] = used + tokens
            action = "compacted" if prepared.content != item.content else "included"
            reason = (
                "dynamic_budget_reallocation"
                if allow_reallocation and category_cap is not None and used + tokens > category_cap
                else "selected"
            )
            actions.append(_projection_action(item, action, reason, tokens=tokens))
            return True

        def include_with_dependencies(
            item: ContextItem, *, allow_reallocation: bool
        ) -> None:
            for item_id in _projection_retention_closure(item.id, dependency_index):
                dependency = item_by_id.get(item_id)
                if dependency is not None:
                    include_item(dependency, allow_reallocation=allow_reallocation)

        for item in required_order:
            include_with_dependencies(item, allow_reallocation=True)
        for item in ordered:
            if item.id not in required_ids:
                include_with_dependencies(item, allow_reallocation=False)

        first_deferred = list(deferred)
        deferred.clear()
        for item, _ in first_deferred:
            include_item(item, allow_reallocation=True)
        for item, reason in deferred:
            actions.append(_projection_action(item, "omitted", reason))

        truncated_ids = {
            str(action.get("item_id", ""))
            for action in actions
            if action.get("action") == "truncated"
        }
        complete_selected_ids = selected_ids - truncated_ids
        closure_lost: list[dict[str, object]] = []
        incomplete_anchors: set[str] = set()
        for anchor_id in sorted(dependency_index):
            if anchor_id not in selected_ids:
                continue
            required_ids_for_anchor = set(
                _projection_retention_closure(anchor_id, dependency_index)
            ) - {anchor_id}
            missing = sorted(required_ids_for_anchor - complete_selected_ids)
            if missing:
                incomplete_anchors.add(anchor_id)
                closure_lost.append(
                    {
                        "anchor_item_id": anchor_id,
                        "missing_required_item_ids": missing,
                    }
                )

        selected_for_coverage = tuple(
            item for item in selected if item.id not in incomplete_anchors
        )

        coverage_lost = [
            requirement.id
            for requirement in profile.evidence_requirements
            if requirement.required
            and sum(_item_matches_requirement(item, requirement) for item in items)
            >= requirement.minimum_relevant
            and sum(
                _item_matches_requirement(item, requirement)
                for item in selected_for_coverage
            )
            < requirement.minimum_relevant
        ]
        truncated = any(item["action"] in {"truncated", "omitted"} for item in actions)
        telemetry: dict[str, object] = {
            "max_budget": max_tokens,
            "used_budget": total,
            "unused_budget": max(0, max_tokens - total),
            "budget_by_knowledge_type": budget_usage,
            "items_included": sum(item["action"] == "included" for item in actions),
            "items_compacted": sum(item["action"] == "compacted" for item in actions),
            "items_truncated": sum(item["action"] == "truncated" for item in actions),
            "items_omitted": sum(item["action"] == "omitted" for item in actions),
            "actions": actions,
            "canonical_evidence_truncated": any(
                item["action"] == "truncated" and item.get("canonical") for item in actions
            ),
            "coverage_requirements_lost": coverage_lost,
            "retention_dependencies": [
                {
                    "anchor_item_id": anchor_id,
                    "required_item_ids": list(dependency_index[anchor_id]),
                }
                for anchor_id in sorted(dependency_index)
            ],
            "retention_dependency_closure_lost": closure_lost,
            "source_derived_compaction_performed": any(
                item.get("reason") == "source_derived_compaction" for item in actions
            ),
            "dynamic_budget_reallocation": any(
                item.get("reason") == "dynamic_budget_reallocation" for item in actions
            ),
        }
        return ContextProjection(
            items=tuple(selected),
            estimated_tokens=total,
            truncated=truncated,
            budget_usage=budget_usage,
            telemetry=telemetry,
        )


class ContextBuilder:
    """Build governed ContextViews from canonical state and local evidence."""

    def __init__(
        self,
        workspace: Path,
        profiles: dict[str, ContextProfileDefinition],
        *,
        projector: ContextProjector | None = None,
    ) -> None:
        """Initialize context building for one workspace and profile catalog."""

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
        """Build and project the governed ContextView for one plan step."""

        profile = self.profiles.get(step.profile)
        if profile is None:
            raise ContextError(f"unknown context profile {step.profile!r}")
        items = self._collect(demand=demand, profile=profile, state=state)
        max_tokens = min(step.max_context_tokens, profile.max_input_tokens)
        projection = self.projector.compose(
            items=items,
            profile=profile,
            max_tokens=max_tokens,
        )
        selected = projection.items
        estimated_tokens = projection.estimated_tokens
        truncated = projection.truncated
        budget_usage = projection.budget_usage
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
            "projection": projection.telemetry,
        }
        checksum = _checksum(payload)
        return ContextView(
            schema_version=2,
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
            projection=projection.telemetry,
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
                    **evidence.metadata,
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


def _composition_order(
    item: ContextItem, profile: ContextProfileDefinition | ContextProjectionPolicy
) -> tuple[float | int | str, ...]:
    evaluation = item.metadata.get("evaluation", {})
    evaluated = evaluation if isinstance(evaluation, dict) else {}
    requirement_priority = max(
        (
            requirement.priority
            for requirement in profile.evidence_requirements
            if _item_matches_requirement(item, requirement)
        ),
        default=0,
    )
    return (
        -requirement_priority,
        -int(bool(item.metadata.get("exact_reference", False))),
        -float(str(evaluated.get("authority", 0.0))),
        -float(str(evaluated.get("relevance", item.metadata.get("score", 0.0)))),
        -profile.priorities.get(item.knowledge_type, 0),
        item.source.casefold(),
        item.id,
    )


def _item_matches_requirement(item: ContextItem, requirement: EvidenceRequirement) -> bool:
    satisfied = item.metadata.get("satisfied_requirements")
    if isinstance(satisfied, (list, tuple)):
        return requirement.id in {str(value) for value in satisfied}
    return False


def _compact_equivalent_items(
    items: list[ContextItem],
    *,
    protected_item_ids: set[str] | None = None,
) -> tuple[list[ContextItem], list[dict[str, object]]]:
    protected = protected_item_ids or set()
    groups: dict[str, list[ContextItem]] = {}
    for item in items:
        identity = str(item.metadata.get("knowledge_identity", "")).strip()
        if not identity:
            normalized = " ".join(item.content.casefold().split())
            identity = (
                "content:" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()
                if normalized
                else f"item:{item.id}"
            )
        groups.setdefault(identity, []).append(item)
    result: list[ContextItem] = []
    actions: list[dict[str, object]] = []
    for identity in sorted(groups):
        group = groups[identity]
        ordered = sorted(group, key=_equivalent_item_order)
        retained_items = [item for item in ordered if item.id in protected]
        if ordered[0].id not in protected:
            retained_items.append(ordered[0])
        retained_items.sort(key=_equivalent_item_order)
        retained_ids = {item.id for item in retained_items}
        retained = retained_items[0]
        if len(retained_items) < len(ordered):
            provenance = [
                {
                    "id": item.id,
                    "source": item.source,
                    "source_ref": item.metadata.get("source_ref", item.source),
                    "derived_from": item.metadata.get("derived_from", []),
                }
                for item in ordered
            ]
            retained = replace(
                retained,
                metadata={**retained.metadata, "compacted_representations": provenance},
            )
            retained_items = [
                retained if item.id == retained.id else item
                for item in retained_items
            ]
            for omitted in ordered:
                if omitted.id in retained_ids:
                    continue
                actions.append(
                    _projection_action(
                        omitted,
                        "omitted",
                        "source_derived_compaction",
                        retained_as=retained.id,
                    )
                )
        result.extend(retained_items)
    return result, actions


def _projection_retention_index(
    dependencies: tuple[ProjectionRetentionDependency, ...],
) -> dict[str, tuple[str, ...]]:
    """Merge duplicate neutral dependency edges deterministically."""

    merged: dict[str, set[str]] = {}
    for dependency in dependencies:
        merged.setdefault(dependency.anchor_item_id, set()).update(
            dependency.required_item_ids
        )
    return {
        anchor_id: tuple(sorted(required_ids))
        for anchor_id, required_ids in sorted(merged.items())
    }


def _projection_retention_closure(
    anchor_id: str,
    dependency_index: dict[str, tuple[str, ...]],
) -> tuple[str, ...]:
    """Return a deterministic, cycle-safe pre-order closure including the anchor."""

    closure: list[str] = []
    visited: set[str] = set()

    def visit(item_id: str) -> None:
        if item_id in visited:
            return
        visited.add(item_id)
        closure.append(item_id)
        for required_id in dependency_index.get(item_id, ()):
            visit(required_id)

    visit(anchor_id)
    return tuple(closure)


def _equivalent_item_order(
    item: ContextItem,
) -> tuple[float | int | str, ...]:
    evaluation = item.metadata.get("evaluation", {})
    evaluated = evaluation if isinstance(evaluation, dict) else {}
    authority = float(str(evaluated.get("authority", 0.0)))
    canonical_source = bool(
        item.metadata.get("canonical_source")
        or item.metadata.get("source_of_truth")
    )
    trust = int(
        str(
            evaluated.get(
                "trust",
                {"trusted": 3, "reviewed": 2, "untrusted": 0}.get(
                    str(item.metadata.get("trust_level", "")),
                    1,
                ),
            )
        )
    )
    freshness = {
        "fresh": 4,
        "unknown": 3,
        "stale": 2,
        "invalid": 1,
        "missing": 0,
    }.get(str(item.metadata.get("artifact_freshness", "unknown")), 3)
    validation = {
        "valid": 4,
        "unknown": 3,
        "skipped": 2,
        "unavailable": 2,
        "invalid": 1,
        "missing": 0,
    }.get(str(item.metadata.get("artifact_validation", "unknown")), 3)
    derived = bool(item.metadata.get("artifact_id") or item.metadata.get("derived_from"))
    structured = bool(item.metadata.get("structured"))
    satisfied = item.metadata.get("satisfied_requirements", [])
    satisfaction_count = len(satisfied) if isinstance(satisfied, (list, tuple)) else 0
    return (
        -satisfaction_count,
        -authority,
        -int(canonical_source),
        -trust,
        -freshness,
        -validation,
        int(derived),
        -int(structured),
        -int(bool(item.content)),
        item.id,
    )


def _compact_structured_item(item: ContextItem) -> ContextItem:
    if not bool(item.metadata.get("structured")):
        return item
    try:
        payload = json.loads(item.content)
    except (json.JSONDecodeError, TypeError):
        return item
    if not isinstance(payload, dict):
        return item
    preferred = (
        "id",
        "path",
        "name",
        "module",
        "classification",
        "category",
        "exports",
        "dependencies",
        "consumers",
        "imports",
        "source_ref",
    )
    compacted = {key: payload[key] for key in preferred if key in payload}
    if not compacted or len(compacted) == len(payload):
        return item
    return replace(
        item,
        content=json.dumps(compacted, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        metadata={**item.metadata, "structured_fields_omitted": len(payload) - len(compacted)},
    )


def _truncate_item(item: ContextItem, available_tokens: int) -> ContextItem:
    max_chars = max(0, available_tokens * 4)
    if len(item.content) <= max_chars:
        return item
    lines = item.content.splitlines()
    query_terms_value = item.metadata.get("query_terms", [])
    query_terms = (
        [str(value).casefold() for value in query_terms_value]
        if isinstance(query_terms_value, (list, tuple))
        else []
    )
    ranked = sorted(
        enumerate(lines),
        key=lambda pair: (
            -sum(term in pair[1].casefold() for term in query_terms),
            pair[0],
        ),
    )
    chosen: list[tuple[int, str]] = []
    used = 0
    for index, line in ranked:
        cost = len(line) + 1
        if used + cost > max_chars:
            continue
        chosen.append((index, line))
        used += cost
        if used >= max_chars:
            break
    content = "\n".join(line for _, line in sorted(chosen))
    return replace(
        item,
        content=content,
        metadata={
            **item.metadata,
            "projection_truncated": True,
            "original_estimated_tokens": _estimate_tokens(item.content),
        },
    )


def _projection_action(
    item: ContextItem,
    action: str,
    reason: str,
    **details: object,
) -> dict[str, object]:
    evaluation = item.metadata.get("evaluation", {})
    evaluated = evaluation if isinstance(evaluation, dict) else {}
    return {
        "item_id": item.id,
        "source": item.source,
        "knowledge_type": item.knowledge_type,
        "action": action,
        "reason": reason,
        "canonical": bool(item.metadata.get("canonical_state"))
        and float(str(evaluated.get("authority", 0.0))) > 0,
        **details,
    }


def _checksum(payload: object) -> str:
    rendered = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(rendered.encode("utf-8")).hexdigest()
