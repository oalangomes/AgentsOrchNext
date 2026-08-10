"""Deterministic, profile-specific context pack generation."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol, cast

import yaml

from agentsorch.cache import PersistentCache
from agentsorch.contracts import (
    CanonicalContextState,
    Evidence,
    GraphQueryIntent,
    SemanticSearchIntent,
)
from agentsorch.models import (
    ContextProfileDefinition,
    ExecutionPlan,
    PlanStep,
    ScriptDefinition,
    UserRequest,
)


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
class RunContext:
    plan_id: str
    flow: str
    repository: str
    revision: str | None
    request: str
    intent: str | None
    target: str | None
    config_checksum: str | None

    def to_mapping(self) -> dict[str, object]:
        return {key: value for key, value in asdict(self).items() if value is not None}


@dataclass(frozen=True)
class ProfileContextPack:
    schema_version: int
    profile: str
    step_id: str
    agent: str
    repository: str
    request: str
    run_context: RunContext
    collectors: tuple[str, ...]
    providers: tuple[str, ...]
    items: tuple[ContextItem, ...]
    allowed_write_paths: tuple[str, ...]
    expected_outputs: tuple[str, ...]
    max_input_tokens: int
    estimated_tokens: int
    truncated: bool
    checksum: str
    cache_hit: bool = False
    generated_at: str = ""
    collector_metadata: tuple[dict[str, object], ...] = ()
    state_version: int = 0
    state_checksum: str | None = None
    evidence_refs: tuple[str, ...] = ()
    budget_usage: dict[str, int] = field(default_factory=dict)

    def to_mapping(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "profile": self.profile,
            "step_id": self.step_id,
            "agent": self.agent,
            "repository": self.repository,
            "request": self.request,
            "run_context": self.run_context.to_mapping(),
            "collectors": list(self.collectors),
            "providers": list(self.providers),
            "items": [item.to_mapping() for item in self.items],
            "constraints": {
                "allowed_write_paths": list(self.allowed_write_paths),
                "max_input_tokens": self.max_input_tokens,
            },
            "expected_outputs": list(self.expected_outputs),
            "estimated_tokens": self.estimated_tokens,
            "truncated": self.truncated,
            "checksum": self.checksum,
            "cache_hit": self.cache_hit,
            "generated_at": self.generated_at,
            "collector_metadata": list(self.collector_metadata),
            "state_version": self.state_version,
            "state_checksum": self.state_checksum,
            "evidence_refs": list(self.evidence_refs),
            "budget_usage": self.budget_usage,
        }

    def render(self) -> str:
        return yaml.safe_dump(self.to_mapping(), sort_keys=False, allow_unicode=True)

    @classmethod
    def from_mapping(
        cls, data: dict[str, object], *, cache_hit: bool = False
    ) -> ProfileContextPack:
        raw_context = _mapping_value(data.get("run_context"), "run_context")
        raw_constraints = _mapping_value(data.get("constraints"), "constraints")
        raw_items = data.get("items", [])
        if not isinstance(raw_items, list):
            raise ContextError("cached context items must be a list")
        items: list[ContextItem] = []
        for raw in raw_items:
            item = _mapping_value(raw, "context item")
            items.append(
                ContextItem(
                    id=str(item["id"]),
                    knowledge_type=str(item["knowledge_type"]),
                    source=str(item["source"]),
                    content=str(item["content"]),
                    title=str(item["title"]) if item.get("title") is not None else None,
                    revision=str(item["revision"]) if item.get("revision") is not None else None,
                    metadata=_mapping_value(item.get("metadata", {}), "metadata"),
                )
            )
        run_context = RunContext(
            plan_id=str(raw_context["plan_id"]),
            flow=str(raw_context["flow"]),
            repository=str(raw_context["repository"]),
            revision=(
                str(raw_context["revision"]) if raw_context.get("revision") is not None else None
            ),
            request=str(raw_context["request"]),
            intent=str(raw_context["intent"]) if raw_context.get("intent") is not None else None,
            target=str(raw_context["target"]) if raw_context.get("target") is not None else None,
            config_checksum=(
                str(raw_context["config_checksum"])
                if raw_context.get("config_checksum") is not None
                else None
            ),
        )
        return cls(
            schema_version=int(str(data.get("schema_version", 1))),
            profile=str(data["profile"]),
            step_id=str(data["step_id"]),
            agent=str(data["agent"]),
            repository=str(data["repository"]),
            request=str(data["request"]),
            run_context=run_context,
            collectors=_string_values(data.get("collectors")),
            providers=_string_values(data.get("providers")),
            items=tuple(items),
            allowed_write_paths=_string_values(raw_constraints.get("allowed_write_paths")),
            expected_outputs=_string_values(data.get("expected_outputs")),
            max_input_tokens=int(str(raw_constraints.get("max_input_tokens", 1))),
            estimated_tokens=int(str(data.get("estimated_tokens", 0))),
            truncated=bool(data.get("truncated", False)),
            checksum=str(data["checksum"]),
            cache_hit=cache_hit,
            generated_at=str(data.get("generated_at", "")),
            collector_metadata=tuple(
                _mapping_value(item, "collector metadata")
                for item in _list_value(data.get("collector_metadata", []), "collector_metadata")
            ),
            state_version=int(str(data.get("state_version", 0))),
            state_checksum=(
                str(data["state_checksum"]) if data.get("state_checksum") is not None else None
            ),
            evidence_refs=_string_values(data.get("evidence_refs")),
            budget_usage={
                str(key): int(str(value))
                for key, value in _mapping_value(
                    data.get("budget_usage", {}), "budget_usage"
                ).items()
            },
        )


class ContextProjector:
    """Build the minimum role-specific view from retrieved and canonical evidence."""

    def project(
        self,
        *,
        items: list[ContextItem],
        profile: ContextProfileDefinition,
        query: str,
        max_tokens: int,
    ) -> tuple[tuple[ContextItem, ...], int, bool, dict[str, int]]:
        included = set(profile.state_include)
        excluded = set(profile.state_exclude)
        filtered = [
            item
            for item in items
            if not bool(item.metadata.get("canonical_state"))
            or (
                item.knowledge_type not in excluded
                and (not included or item.knowledge_type in included or item.id in included)
            )
        ]
        ranked = sorted(
            enumerate(filtered),
            key=lambda pair: (-profile.priorities.get(pair[1].knowledge_type, 0), pair[0]),
        )
        ordered = [item for _, item in ranked]
        if profile.summarize_oversized:
            ordered = _summarize_oversized_items(ordered, query=query, max_tokens=max_tokens)
        return _fit_profile_budget(
            ordered,
            max_items=profile.max_items,
            max_tokens=max_tokens,
            category_budgets=profile.category_budgets,
        )


class KnowledgeProvider(Protocol):
    provider_id: str

    def search(
        self,
        *,
        query: str,
        profile: ContextProfileDefinition,
        scope: dict[str, object],
        limit: int,
    ) -> tuple[ContextItem, ...]: ...


class SolrKnowledgeProvider:
    """Solr-backed lexical/vector-ready retrieval with bounded relation expansion."""

    def __init__(self, provider_id: str, config: dict[str, object]) -> None:
        self.provider_id = provider_id
        self.endpoint = str(config.get("endpoint", "")).rstrip("/")
        if not self.endpoint:
            raise ContextError(f"Solr provider {provider_id!r} requires endpoint")
        raw_collections = config.get("collections", {})
        if not isinstance(raw_collections, dict):
            raise ContextError(f"Solr provider {provider_id!r} collections must be a mapping")
        self.collections = {
            str(key): str(value) for key, value in raw_collections.items() if str(value)
        }
        self.default_collection = str(config.get("collection", "knowledge"))
        self.timeout_seconds = _config_int(config, "timeout_seconds", 10)
        self.text_field = str(config.get("text_field", "content"))
        self.vector_field = str(config.get("vector_field", "content_vector"))
        self.query_vector = _float_tuple(config.get("query_vector"))
        self.max_relation_items = _config_int(config, "max_relation_items", 100)
        self.filters = _mapping_value(config.get("filters", {}), "Solr filters")
        self.embedding = _mapping_value(config.get("embedding", {}), "Solr embedding")

    def search(
        self,
        *,
        query: str,
        profile: ContextProfileDefinition,
        scope: dict[str, object] | None = None,
        limit: int,
    ) -> tuple[ContextItem, ...]:
        scope = scope or {}
        filters = _expand_filter_values({**self.filters, **profile.retrieval_filters}, scope)
        intent = SemanticSearchIntent(
            query=query,
            top_k=limit,
            knowledge_types=profile.knowledge_types,
            filters=filters,
        )
        found = {item.id: item for item in self.semantic_search(intent, scope=scope)}
        frontier = {
            relation
            for item in found.values()
            for relation in _string_values(item.metadata.get("related_ids"))
        }
        if frontier and profile.max_depth > 1 and len(found) < limit:
            graph_items = self.graph_query(
                GraphQueryIntent(
                    relationship="related",
                    subject=next(iter(frontier)),
                    direction="outgoing",
                    depth=profile.max_depth - 1,
                    filters={
                        **filters,
                        "seed_ids": sorted(frontier),
                        "knowledge_types": list(profile.knowledge_types),
                        "limit": limit - len(found),
                    },
                ),
                scope=scope,
            )
            for item in graph_items:
                found.setdefault(item.id, item)
        return tuple(found.values())[:limit]

    def semantic_search(
        self, intent: SemanticSearchIntent, *, scope: dict[str, object]
    ) -> tuple[ContextItem, ...]:
        del scope
        collections = self._collections_for_types(intent.knowledge_types)
        found: dict[str, ContextItem] = {}
        per_collection = max(1, intent.top_k // max(1, len(collections)))
        for collection in collections:
            for item in self._query_collection(
                collection=collection,
                query=intent.query,
                knowledge_types=intent.knowledge_types,
                filters=intent.filters,
                limit=per_collection,
            ):
                found.setdefault(item.id, item)
        return tuple(found.values())[: intent.top_k]

    def graph_query(
        self, intent: GraphQueryIntent, *, scope: dict[str, object]
    ) -> tuple[ContextItem, ...]:
        del scope
        raw_seeds = intent.filters.get("seed_ids", [intent.subject])
        frontier = set(_string_values(raw_seeds))
        knowledge_types = _string_values(intent.filters.get("knowledge_types", []))
        collections = self._collections_for_types(knowledge_types)
        limit = int(str(intent.filters.get("limit", self.max_relation_items)))
        filters = {
            key: value
            for key, value in intent.filters.items()
            if key not in {"seed_ids", "knowledge_types", "limit"}
        }
        found: dict[str, ContextItem] = {}
        depth = 1
        while frontier and depth <= intent.depth and len(found) < limit:
            ids = tuple(sorted(frontier - found.keys()))[: self.max_relation_items]
            if not ids:
                break
            frontier = set()
            for collection in collections:
                for item in self._query_ids(collection, ids, limit - len(found), filters=filters):
                    if item.id in found:
                        continue
                    found[item.id] = item
                    frontier.update(_string_values(item.metadata.get("related_ids")))
                    if len(found) >= limit:
                        break
            depth += 1
        return tuple(found.values())[:limit]

    def _collections_for(self, profile: ContextProfileDefinition) -> tuple[str, ...]:
        return self._collections_for_types(profile.knowledge_types)

    def _collections_for_types(self, knowledge_types: tuple[str, ...]) -> tuple[str, ...]:
        selected = {
            self.collections.get(knowledge_type, self.default_collection)
            for knowledge_type in knowledge_types
        }
        return tuple(sorted(selected or {self.default_collection}))

    def _query_collection(
        self,
        *,
        collection: str,
        query: str,
        knowledge_types: tuple[str, ...],
        filters: dict[str, object],
        limit: int,
    ) -> tuple[ContextItem, ...]:
        escaped = _escape_solr_query(query)
        q = f"{self.text_field}:({escaped})" if escaped else "*:*"
        query_vector = self.query_vector or self._embed_query(query)
        if query_vector:
            vector = ",".join(str(value) for value in query_vector)
            q = f"{{!knn f={self.vector_field} topK={limit}}}[{vector}]"
        filter_queries = _solr_filter_queries(filters)
        if knowledge_types:
            values = " OR ".join(_escape_solr_filter(value) for value in knowledge_types)
            filter_queries.insert(0, f"knowledge_type:({values})")
        params: dict[str, object] = {
            "q": q,
            "rows": limit,
            "wt": "json",
            "fl": (
                "id,title,content,source_uri,source_type,knowledge_type,revision,"
                "checksum,tags,acl,repository,trust_level,related_ids,score"
            ),
            "fq": filter_queries,
        }
        return self._request(collection, params)

    def _query_ids(
        self,
        collection: str,
        ids: tuple[str, ...],
        limit: int,
        *,
        filters: dict[str, object],
    ) -> tuple[ContextItem, ...]:
        if not ids or limit <= 0:
            return ()
        params: dict[str, object] = {
            "q": "{!terms f=id}" + ",".join(ids),
            "rows": min(limit, len(ids)),
            "wt": "json",
            "fl": (
                "id,title,content,source_uri,source_type,knowledge_type,revision,"
                "checksum,tags,acl,repository,trust_level,related_ids,score"
            ),
            "fq": _solr_filter_queries(filters),
        }
        return self._request(collection, params)

    def _request(self, collection: str, params: dict[str, object]) -> tuple[ContextItem, ...]:
        url = (
            f"{self.endpoint}/{urllib.parse.quote(collection)}/select?"
            f"{urllib.parse.urlencode(params, doseq=True)}"
        )
        request = urllib.request.Request(url, headers={"Accept": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise ContextError(f"Solr provider {self.provider_id!r} failed: {exc}") from exc
        docs = payload.get("response", {}).get("docs", [])
        if not isinstance(docs, list):
            raise ContextError(f"Solr provider {self.provider_id!r} returned invalid docs")
        items: list[ContextItem] = []
        for raw_doc in docs:
            if not isinstance(raw_doc, dict):
                continue
            doc = {str(key): value for key, value in raw_doc.items()}
            item_id = str(doc.get("id", "")).strip()
            if not item_id:
                continue
            content = str(doc.get("content", doc.get("title", "")))
            metadata = {
                key: value
                for key, value in doc.items()
                if key not in {"id", "title", "content", "source_uri", "knowledge_type", "revision"}
            }
            items.append(
                ContextItem(
                    id=item_id,
                    knowledge_type=str(doc.get("knowledge_type", "knowledge")),
                    source=str(doc.get("source_uri", f"solr://{collection}/{item_id}")),
                    title=str(doc["title"]) if doc.get("title") is not None else None,
                    content=content,
                    revision=str(doc["revision"]) if doc.get("revision") is not None else None,
                    metadata=metadata,
                )
            )
        return tuple(items)

    def _embed_query(self, query: str) -> tuple[float, ...]:
        if not self.embedding:
            return ()
        endpoint = str(self.embedding.get("endpoint", "")).strip()
        model = str(self.embedding.get("model", "")).strip()
        if not endpoint or not model:
            raise ContextError("Solr embedding requires endpoint and model")
        headers = {"Accept": "application/json", "Content-Type": "application/json"}
        api_key_env = str(self.embedding.get("api_key_env", "")).strip()
        if api_key_env:
            api_key = os.environ.get(api_key_env)
            if not api_key:
                raise ContextError(
                    f"embedding credential environment variable is missing: {api_key_env}"
                )
            headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(
            endpoint,
            data=json.dumps({"input": query, "model": model}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                payload = json.loads(response.read().decode("utf-8"))
            vector = payload["data"][0]["embedding"]
        except (
            KeyError,
            IndexError,
            TypeError,
            urllib.error.URLError,
            json.JSONDecodeError,
        ) as exc:
            raise ContextError(f"embedding query failed: {exc}") from exc
        return _float_tuple(vector)


class ContextBuilder:
    def __init__(
        self,
        *,
        workspace: Path,
        profiles: dict[str, ContextProfileDefinition],
        scripts: dict[str, ScriptDefinition] | None = None,
        providers: dict[str, KnowledgeProvider] | None = None,
        cache: PersistentCache | None = None,
        projector: ContextProjector | None = None,
    ) -> None:
        self.workspace = workspace.resolve()
        self.profiles = profiles
        self.scripts = scripts or {}
        self.providers = providers or {}
        self.cache = cache
        self.projector = projector or ContextProjector()

    def build(
        self,
        *,
        request: UserRequest,
        step: PlanStep,
        plan: ExecutionPlan,
        previous_results: dict[str, dict[str, object]] | None = None,
        state: CanonicalContextState | None = None,
    ) -> ProfileContextPack:
        profile = self.profiles.get(step.context_profile)
        if profile is None:
            raise ContextError(f"unknown context profile {step.context_profile!r}")
        previous_results = previous_results or {}
        cache_key = self._cache_key(request, step, plan, previous_results, state)
        if self.cache:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return ProfileContextPack.from_mapping(cached, cache_hit=True)
        items: list[ContextItem] = []

        if state is not None:
            items.extend(_state_context_items(state, profile))

        for collector in profile.collectors:
            if collector.startswith("script:"):
                items.extend(self._script_collector(collector.removeprefix("script:")))
            else:
                items.extend(
                    self._builtin_collector(
                        collector=collector,
                        request=request,
                        step=step,
                        plan=plan,
                        previous_results=previous_results,
                    )
                )

        for provider_id in profile.providers:
            if provider_id == "local":
                continue
            provider = self.providers.get(provider_id)
            if provider is None:
                raise ContextError(
                    f"context profile {profile.id!r} references unknown provider {provider_id!r}"
                )
            items.extend(
                provider.search(
                    query=request.text,
                    profile=profile,
                    scope={
                        "repository": request.repo
                        if request.repo != "current"
                        else self.workspace.name,
                        "revision": self._revision(),
                        "target": request.target,
                    },
                    limit=profile.max_items,
                )
            )

        deduplicated = _deduplicate([_sanitize_item(item) for item in items])
        selected, estimated_tokens, truncated, budget_usage = self.projector.project(
            items=deduplicated,
            profile=profile,
            query=request.text,
            max_tokens=min(profile.max_input_tokens, step.max_context_tokens),
        )
        selected_evidence = tuple(
            Evidence.from_context_item(item, selected_by=step.id) for item in selected
        )
        checksum_payload = {
            "profile": profile.id,
            "step": step.id,
            "request": request.text,
            "items": [item.to_mapping() for item in selected],
            "state_version": state.version if state else 0,
            "evidence_refs": [item.id for item in selected_evidence],
        }
        checksum = (
            "sha256:"
            + hashlib.sha256(
                json.dumps(checksum_payload, sort_keys=True, default=str).encode("utf-8")
            ).hexdigest()
        )
        revision = self._revision()
        run_context = RunContext(
            plan_id=plan.id,
            flow=plan.flow,
            repository=str(self.workspace),
            revision=revision or None,
            request=request.text,
            intent=request.intent,
            target=request.target,
            config_checksum=plan.config_checksum,
        )
        pack = ProfileContextPack(
            schema_version=1,
            profile=profile.id,
            step_id=step.id,
            agent=step.agent,
            repository=str(self.workspace),
            request=request.text,
            run_context=run_context,
            collectors=profile.collectors,
            providers=profile.providers,
            items=selected,
            allowed_write_paths=profile.allowed_write_paths,
            expected_outputs=profile.expected_outputs,
            max_input_tokens=min(profile.max_input_tokens, step.max_context_tokens),
            estimated_tokens=estimated_tokens,
            truncated=truncated,
            checksum=checksum,
            generated_at=datetime.now(UTC).isoformat(),
            collector_metadata=tuple(
                {
                    "id": collector,
                    "kind": "script" if collector.startswith("script:") else "builtin",
                    "version": 1,
                    "read_only": True,
                }
                for collector in profile.collectors
            ),
            state_version=state.version if state else 0,
            state_checksum=state.checksum if state else None,
            evidence_refs=tuple(item.id for item in selected_evidence),
            budget_usage=budget_usage,
        )
        if self.cache:
            self.cache.put(cache_key, pack.to_mapping())
        return pack

    def _revision(self) -> str | None:
        revision = self._run_readonly(("git", "rev-parse", "HEAD"), allow_failure=True).strip()
        return revision or None

    def _cache_key(
        self,
        request: UserRequest,
        step: PlanStep,
        plan: ExecutionPlan,
        previous_results: dict[str, dict[str, object]],
        state: CanonicalContextState | None,
    ) -> str:
        payload = {
            "workspace": str(self.workspace),
            "workspace_fingerprint": _workspace_fingerprint(self.workspace),
            "request": asdict(request),
            "step": step.to_mapping(),
            "plan": plan.id,
            "config": plan.config_checksum,
            "previous_results": previous_results,
            "state_checksum": state.checksum if state else None,
        }
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()

    def _builtin_collector(
        self,
        *,
        collector: str,
        request: UserRequest,
        step: PlanStep,
        plan: ExecutionPlan,
        previous_results: dict[str, dict[str, object]],
    ) -> list[ContextItem]:
        handlers: dict[str, Callable[[], list[ContextItem]]] = {
            "request_summary": lambda: [
                ContextItem(
                    id="request",
                    knowledge_type="request",
                    source="agentsorch://request",
                    title="User request",
                    content=request.text,
                    metadata={
                        "intent": request.intent,
                        "target": request.target,
                        "constraints": list(request.constraints),
                    },
                )
            ],
            "repo_summary": self._repo_summary,
            "target_files": lambda: self._target_files(request),
            "command_inventory": self._command_inventory,
            "dependency_manifest": self._dependency_manifests,
            "docs_index": self._docs_index,
            "business_rules": self._business_rules,
            "git_state": self._git_state,
            "execution_plan": lambda: [
                ContextItem(
                    id="execution-plan",
                    knowledge_type="plan",
                    source="agentsorch://execution-plan",
                    content=yaml.safe_dump(
                        {
                            "plan_id": plan.id,
                            "plan_version": plan.version,
                            "flow": plan.flow,
                            "current_step": step.id,
                            "depends_on": list(step.needs),
                            "expected_next": [
                                candidate.id
                                for candidate in plan.steps
                                if step.id in candidate.needs
                            ],
                            "required_gates": list(step.gates),
                        },
                        sort_keys=False,
                    ),
                )
            ],
            "changed_files": lambda: self._previous_result_items(previous_results, "files_changed"),
            "changed_file_contents": lambda: self._changed_file_contents(previous_results),
            "test_results": lambda: self._previous_result_items(previous_results, "tests_run"),
            "gate_results": lambda: self._previous_result_items(previous_results, "gate_results"),
        }
        handler = handlers.get(collector)
        if handler is None:
            raise ContextError(f"unknown builtin context collector {collector!r}")
        return handler()

    def _repo_summary(self) -> list[ContextItem]:
        files = self._tracked_files()[:300]
        top_levels = sorted({path.parts[0] for path in files if path.parts})
        revision = self._run_readonly(("git", "rev-parse", "HEAD"), allow_failure=True).strip()
        content = yaml.safe_dump(
            {
                "file_count_sampled": len(files),
                "top_level_entries": top_levels,
                "revision": revision or None,
            },
            sort_keys=False,
        )
        return [
            ContextItem(
                id="repo-summary",
                knowledge_type="repository",
                source="repo://summary",
                content=content,
                revision=revision or None,
            )
        ]

    def _target_files(self, request: UserRequest) -> list[ContextItem]:
        files = self._tracked_files()
        explicit = _path_candidates(request.text)
        identifiers = _identifier_candidates(request.text)
        selected: list[Path] = []
        for path in files:
            relative = path.as_posix()
            if any(candidate in relative for candidate in explicit):
                selected.append(path)
        for identifier in identifiers[:6]:
            output = self._run_readonly(
                ("rg", "-l", "--fixed-strings", identifier, "."), allow_failure=True
            )
            for line in output.splitlines():
                candidate = Path(line.removeprefix("./"))
                if candidate in files and candidate not in selected:
                    selected.append(candidate)
        items: list[ContextItem] = []
        for path in selected[:12]:
            absolute = self.workspace / path
            try:
                content = absolute.read_text(encoding="utf-8", errors="replace")[:8_000]
            except OSError:
                continue
            items.append(
                ContextItem(
                    id=f"file:{path.as_posix()}",
                    knowledge_type="code",
                    source=path.as_posix(),
                    title=path.name,
                    content=content,
                    revision=_file_checksum(absolute),
                )
            )
        return items

    def _command_inventory(self) -> list[ContextItem]:
        candidates = ("pyproject.toml", "package.json", "Makefile", "justfile", "tox.ini")
        items: list[ContextItem] = []
        for name in candidates:
            path = self.workspace / name
            if path.is_file():
                items.append(
                    ContextItem(
                        id=f"commands:{name}",
                        knowledge_type="commands",
                        source=name,
                        content=path.read_text(encoding="utf-8", errors="replace")[:6_000],
                        revision=_file_checksum(path),
                    )
                )
        if self.scripts:
            content = yaml.safe_dump(
                {
                    script_id: {
                        "command": list(script.command),
                        "timeout_seconds": script.timeout_seconds,
                        "read_only": script.read_only,
                    }
                    for script_id, script in self.scripts.items()
                },
                sort_keys=False,
            )
            items.append(
                ContextItem(
                    id="registered-scripts",
                    knowledge_type="commands",
                    source="agentsorch://scripts",
                    content=content,
                )
            )
        return items

    def _dependency_manifests(self) -> list[ContextItem]:
        names = (
            "pyproject.toml",
            "requirements.txt",
            "package.json",
            "package-lock.json",
            "Cargo.toml",
            "go.mod",
        )
        items: list[ContextItem] = []
        for name in names:
            path = self.workspace / name
            if not path.is_file():
                continue
            items.append(
                ContextItem(
                    id=f"dependencies:{name}",
                    knowledge_type="dependencies",
                    source=name,
                    content=path.read_text(encoding="utf-8", errors="replace")[:6_000],
                    revision=_file_checksum(path),
                )
            )
        return items

    def _docs_index(self) -> list[ContextItem]:
        paths = [path for path in self._tracked_files() if path.suffix.lower() == ".md"][:100]
        return (
            [
                ContextItem(
                    id="docs-index",
                    knowledge_type="documentation",
                    source="repo://docs-index",
                    content="\n".join(path.as_posix() for path in paths),
                )
            ]
            if paths
            else []
        )

    def _business_rules(self) -> list[ContextItem]:
        keywords = ("requirement", "business", "domain", "rule", "spec", "adr")
        paths = [
            path
            for path in self._tracked_files()
            if path.suffix.lower() in {".md", ".yaml", ".yml"}
            and any(keyword in path.as_posix().lower() for keyword in keywords)
        ]
        items: list[ContextItem] = []
        for path in paths[:12]:
            absolute = self.workspace / path
            items.append(
                ContextItem(
                    id=f"business:{path.as_posix()}",
                    knowledge_type="business_rules",
                    source=path.as_posix(),
                    content=absolute.read_text(encoding="utf-8", errors="replace")[:5_000],
                    revision=_file_checksum(absolute),
                )
            )
        return items

    def _git_state(self) -> list[ContextItem]:
        status = self._run_readonly(("git", "status", "--short"), allow_failure=True)
        branch = self._run_readonly(("git", "branch", "--show-current"), allow_failure=True).strip()
        return [
            ContextItem(
                id="git-state",
                knowledge_type="repository",
                source="git://working-tree",
                content=yaml.safe_dump(
                    {"branch": branch or None, "status": status.splitlines()}, sort_keys=False
                ),
            )
        ]

    def _previous_result_items(
        self, previous_results: dict[str, dict[str, object]], key: str
    ) -> list[ContextItem]:
        items: list[ContextItem] = []
        for step_id, result in previous_results.items():
            if key not in result:
                continue
            items.append(
                ContextItem(
                    id=f"handoff:{step_id}:{key}",
                    knowledge_type="handoff",
                    source=f"agentsorch://steps/{step_id}",
                    content=yaml.safe_dump({key: result[key]}, sort_keys=False),
                )
            )
        return items

    def _changed_file_contents(
        self, previous_results: dict[str, dict[str, object]]
    ) -> list[ContextItem]:
        items: list[ContextItem] = []
        seen: set[str] = set()
        for result in previous_results.values():
            changed_files = result.get("files_changed", [])
            if not isinstance(changed_files, list | tuple):
                continue
            for raw_path in changed_files:
                relative = str(raw_path)
                if not relative or relative in seen:
                    continue
                seen.add(relative)
                candidate = (self.workspace / relative).resolve()
                try:
                    candidate.relative_to(self.workspace)
                except ValueError:
                    continue
                if not candidate.is_file():
                    continue
                try:
                    content = candidate.read_text(encoding="utf-8", errors="replace")[:12_000]
                except OSError:
                    continue
                knowledge_type = "tests" if relative.startswith(("test", "spec")) else "code"
                items.append(
                    ContextItem(
                        id=f"changed-file:{relative}",
                        knowledge_type=knowledge_type,
                        source=relative,
                        title=candidate.name,
                        content=content,
                        revision=_file_checksum(candidate),
                        metadata={"changed": True},
                    )
                )
        return items

    def _script_collector(self, script_id: str) -> list[ContextItem]:
        script = self.scripts.get(script_id)
        if script is None:
            raise ContextError(f"unknown context collector script {script_id!r}")
        if not script.read_only:
            raise ContextError(f"context collector script {script_id!r} must be read-only")
        output = self._run_readonly(
            script.command, timeout_seconds=script.timeout_seconds, allow_failure=False
        )
        return [
            ContextItem(
                id=f"script:{script_id}",
                knowledge_type="script_output",
                source=f"script://{script_id}",
                content=output[:12_000],
                metadata={"command": list(script.command)},
            )
        ]

    def _tracked_files(self) -> list[Path]:
        output = self._run_readonly(
            ("git", "ls-files", "--cached", "--others", "--exclude-standard"),
            allow_failure=True,
        )
        if output.strip():
            return [Path(line) for line in output.splitlines() if line.strip()]
        ignored = {".git", ".venv", "node_modules", ".agentsorch", "__pycache__"}
        return [
            path.relative_to(self.workspace)
            for path in sorted(self.workspace.rglob("*"))
            if path.is_file() and not any(part in ignored for part in path.parts)
        ][:1_000]

    def _run_readonly(
        self,
        argv: tuple[str, ...],
        *,
        timeout_seconds: int = 15,
        allow_failure: bool,
    ) -> str:
        try:
            completed = subprocess.run(
                list(argv),
                cwd=self.workspace,
                capture_output=True,
                text=True,
                timeout=timeout_seconds,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            if allow_failure:
                return ""
            raise ContextError(f"collector command failed: {argv[0]}: {exc}") from exc
        if completed.returncode != 0 and not allow_failure:
            raise ContextError(
                f"collector command failed ({completed.returncode}): {' '.join(argv)}: "
                f"{completed.stderr.strip()}"
            )
        return completed.stdout


def build_knowledge_providers(
    definitions: dict[str, dict[str, object]],
    *,
    workspace: Path | None = None,
    allow_memory: bool = True,
) -> dict[str, KnowledgeProvider]:
    providers: dict[str, KnowledgeProvider] = {}
    for provider_id, config in definitions.items():
        adapter = str(config.get("adapter", ""))
        if adapter == "solr":
            providers[provider_id] = SolrKnowledgeProvider(provider_id, config)
        elif adapter == "local-graph":
            from agentsorch.retrieval import InMemoryGraphProvider

            try:
                providers[provider_id] = InMemoryGraphProvider.from_config(provider_id, config)
            except ValueError as exc:
                raise ContextError(str(exc)) from exc
        elif adapter == "local-memory":
            if not allow_memory:
                continue
            if workspace is None:
                raise ContextError("local-memory provider requires a workspace")
            from agentsorch.memory import LocalMemoryProvider

            providers[provider_id] = LocalMemoryProvider(workspace / ".agentsorch" / "memory")
        else:
            raise ContextError(f"unsupported context provider adapter {adapter!r}")
    return providers


def _fit_budget(
    items: list[ContextItem], *, max_items: int, max_tokens: int
) -> tuple[tuple[ContextItem, ...], int, bool]:
    selected: list[ContextItem] = []
    tokens = 0
    truncated = False
    for item in items:
        item_tokens = _estimate_tokens(item.content)
        if len(selected) >= max_items or tokens + item_tokens > max_tokens:
            truncated = True
            continue
        selected.append(item)
        tokens += item_tokens
    return tuple(selected), tokens, truncated


def _fit_profile_budget(
    items: list[ContextItem],
    *,
    max_items: int,
    max_tokens: int,
    category_budgets: dict[str, int],
) -> tuple[tuple[ContextItem, ...], int, bool, dict[str, int]]:
    reserved = category_budgets.get("reserve", 0) + category_budgets.get("instructions", 0)
    content_limit = max(1, max_tokens - min(max_tokens - 1, reserved))
    selected: list[ContextItem] = []
    usage: dict[str, int] = {}
    total = 0
    truncated = False
    for item in items:
        category = _budget_category(item.knowledge_type)
        item_tokens = _estimate_tokens(item.content)
        category_limit = category_budgets.get(category)
        if len(selected) >= max_items or total + item_tokens > content_limit:
            truncated = True
            continue
        if category_limit is not None and usage.get(category, 0) + item_tokens > category_limit:
            truncated = True
            continue
        selected.append(item)
        total += item_tokens
        usage[category] = usage.get(category, 0) + item_tokens
    if reserved:
        usage["reserved"] = reserved
    return tuple(selected), total, truncated, usage


def _budget_category(knowledge_type: str) -> str:
    aliases = {
        "request": "demand",
        "business_rules": "rules",
        "documentation": "docs",
        "repository": "code",
        "dependencies": "code",
        "commands": "tools",
        "plan": "execution",
        "handoff": "handoffs",
    }
    return aliases.get(knowledge_type, knowledge_type)


def _state_context_items(
    state: CanonicalContextState, profile: ContextProfileDefinition
) -> list[ContextItem]:
    items = [
        ContextItem(
            id=f"state:{evidence.id}",
            knowledge_type=evidence.kind,
            source=evidence.source,
            content=evidence.content,
            title=evidence.title,
            revision=evidence.revision,
            metadata={
                **evidence.metadata,
                "evidence_id": evidence.id,
                "trust_level": evidence.trust_level,
                "state_version": state.version,
                "canonical_state": True,
            },
        )
        for evidence in state.evidence
    ]
    if state.decisions:
        items.append(
            ContextItem(
                id="state:decisions",
                knowledge_type="decisions",
                source="agentsorch://state/decisions",
                content=yaml.safe_dump(
                    [decision.to_mapping() for decision in state.decisions], sort_keys=False
                ),
                metadata={"state_version": state.version, "canonical_state": True},
            )
        )
    if state.handoffs:
        items.append(
            ContextItem(
                id="state:handoffs",
                knowledge_type="handoff",
                source="agentsorch://state/handoffs",
                content=yaml.safe_dump(
                    [handoff.to_mapping() for handoff in state.handoffs], sort_keys=False
                ),
                metadata={"state_version": state.version, "canonical_state": True},
            )
        )
    state_lists = (
        ("relevant_files", state.relevant_files),
        ("symbols", state.symbols),
        ("business_rules", state.business_rules),
        ("relevant_tests", state.relevant_tests),
    )
    for knowledge_type, values in state_lists:
        if values:
            items.append(
                ContextItem(
                    id=f"state:{knowledge_type}",
                    knowledge_type=knowledge_type,
                    source=f"agentsorch://state/{knowledge_type}",
                    content=yaml.safe_dump(list(values), sort_keys=False),
                    metadata={"state_version": state.version, "canonical_state": True},
                )
            )
    return items


def _summarize_oversized_items(
    items: list[ContextItem], *, query: str, max_tokens: int
) -> list[ContextItem]:
    if not items:
        return items
    per_item_tokens = max(256, max_tokens // min(len(items), 8))
    query_terms = {term.lower() for term in re.findall(r"[A-Za-zÀ-ÿ_][A-Za-zÀ-ÿ0-9_-]{2,}", query)}
    summarized: list[ContextItem] = []
    for item in items:
        if _estimate_tokens(item.content) <= per_item_tokens:
            summarized.append(item)
            continue
        max_chars = per_item_tokens * 4
        lines = item.content.splitlines()
        relevant = [
            line
            for line in lines
            if query_terms and any(term in line.lower() for term in query_terms)
        ]
        head = lines[:30]
        tail = lines[-15:] if len(lines) > 45 else []
        selected_lines: list[str] = []
        for line in [*head, *relevant[:40], *tail]:
            if line not in selected_lines:
                selected_lines.append(line)
        content = "\n".join(selected_lines)
        if len(content) > max_chars:
            content = content[: max_chars - 18] + "\n...[summarized]"
        metadata = dict(item.metadata)
        metadata.update(
            {
                "summarized": True,
                "original_checksum": "sha256:"
                + hashlib.sha256(item.content.encode("utf-8")).hexdigest(),
                "original_estimated_tokens": _estimate_tokens(item.content),
                "summary_strategy": "extractive-query-aware-v1",
            }
        )
        summarized.append(
            ContextItem(
                id=item.id,
                knowledge_type=item.knowledge_type,
                source=item.source,
                content=content,
                title=item.title,
                revision=item.revision,
                metadata=metadata,
            )
        )
    return summarized


def _estimate_tokens(value: str) -> int:
    return max(1, (len(value) + 3) // 4)


def _deduplicate(items: list[ContextItem]) -> list[ContextItem]:
    seen: set[tuple[str, str]] = set()
    result: list[ContextItem] = []
    for item in items:
        key = (item.id, item.revision or hashlib.sha256(item.content.encode()).hexdigest())
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def _path_candidates(text: str) -> tuple[str, ...]:
    return tuple(
        token.strip("`'\".,:;()[]{}") for token in text.split() if "/" in token or "." in token
    )


def _identifier_candidates(text: str) -> tuple[str, ...]:
    ignored = {
        "adicionar",
        "implementar",
        "cobrir",
        "classe",
        "testes",
        "para",
        "com",
        "uma",
        "the",
        "tests",
        "class",
    }
    candidates = re.findall(r"\b[A-Za-z_][A-Za-z0-9_]{2,}\b", text)
    return tuple(value for value in candidates if value.lower() not in ignored)


def _file_checksum(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def _escape_solr_query(value: str) -> str:
    return re.sub(r'([+\-!(){}\[\]^"~*?:\\/]|&&|\|\|)', r"\\\1", value).strip()


def _escape_solr_filter(value: object) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _solr_filter_queries(filters: dict[str, object]) -> list[str]:
    queries: list[str] = []
    for field_name, raw_value in sorted(filters.items()):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", field_name):
            raise ContextError(f"invalid Solr filter field {field_name!r}")
        values = raw_value if isinstance(raw_value, list | tuple) else [raw_value]
        normalized = [value for value in values if value is not None and str(value) != ""]
        if not normalized:
            continue
        rendered = " OR ".join(_escape_solr_filter(value) for value in normalized)
        queries.append(f"{field_name}:({rendered})")
    return queries


def _expand_filter_values(
    filters: dict[str, object], scope: dict[str, object]
) -> dict[str, object]:
    def expand(value: object) -> object:
        if isinstance(value, str):
            expanded = value
            for key, replacement in scope.items():
                expanded = expanded.replace(
                    f"${{{key}}}", "" if replacement is None else str(replacement)
                )
            return expanded
        if isinstance(value, list):
            return [expand(item) for item in value]
        return value

    return {field: expand(value) for field, value in filters.items()}


def _float_tuple(value: object) -> tuple[float, ...]:
    if not isinstance(value, list | tuple):
        return ()
    try:
        return tuple(float(item) for item in value)
    except (TypeError, ValueError) as exc:
        raise ContextError("Solr query_vector must contain numbers") from exc


def _string_values(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list | tuple):
        return tuple(str(item) for item in value if str(item))
    return ()


def _mapping_value(value: object, name: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ContextError(f"{name} must be a mapping")
    return {str(key): item for key, item in value.items()}


def _list_value(value: object, name: str) -> list[object]:
    if not isinstance(value, list):
        raise ContextError(f"{name} must be a list")
    return value


def _workspace_fingerprint(workspace: Path) -> str:
    material: list[bytes] = []
    commands = (
        ("git", "rev-parse", "HEAD"),
        ("git", "diff", "--binary", "HEAD"),
        ("git", "ls-files", "--others", "--exclude-standard"),
    )
    outputs: list[str] = []
    for command in commands:
        try:
            completed = subprocess.run(
                list(command),
                cwd=workspace,
                capture_output=True,
                text=True,
                timeout=20,
                check=False,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired):
            outputs = []
            break
        if completed.returncode != 0:
            outputs = []
            break
        outputs.append(completed.stdout)
    if outputs:
        untracked = [
            relative
            for relative in outputs[-1].splitlines()
            if not relative.startswith((".agentsorch/cache/", ".agentsorch/runs/"))
        ]
        material.extend(output.encode("utf-8") for output in outputs[:-1])
        material.append("\n".join(untracked).encode("utf-8"))
        for relative in untracked:
            path = (workspace / relative).resolve()
            try:
                path.relative_to(workspace)
                material.append(path.read_bytes())
            except (ValueError, OSError):
                continue
    else:
        ignored = {".git", ".venv", ".agentsorch", "__pycache__", "node_modules"}
        for path in sorted(workspace.rglob("*")):
            if not path.is_file() or any(part in ignored for part in path.parts):
                continue
            material.append(path.relative_to(workspace).as_posix().encode("utf-8"))
            try:
                material.append(path.read_bytes())
            except OSError:
                continue
    digest = hashlib.sha256()
    for part in material:
        digest.update(part)
        digest.update(b"\0")
    return digest.hexdigest()


def _config_int(config: dict[str, object], key: str, default: int) -> int:
    value = config.get(key, default)
    try:
        result = int(cast(int | str, value))
    except (TypeError, ValueError) as exc:
        raise ContextError(f"Solr {key} must be a positive integer") from exc
    if result <= 0:
        raise ContextError(f"Solr {key} must be a positive integer")
    return result


_SECRET_PATTERNS = (
    re.compile(r"(?i)(api[_-]?key|token|secret|password)(\s*[:=]\s*)([^\s,;]+)"),
    re.compile(r"\b(?:sk|ghp|github_pat)_[A-Za-z0-9_-]{12,}\b"),
)


def _sanitize_item(item: ContextItem) -> ContextItem:
    content = item.content
    for pattern in _SECRET_PATTERNS:
        if pattern.groups >= 3:
            content = pattern.sub(r"\1\2[REDACTED]", content)
        else:
            content = pattern.sub("[REDACTED]", content)
    if content == item.content:
        return item
    return ContextItem(
        id=item.id,
        knowledge_type=item.knowledge_type,
        source=item.source,
        content=content,
        title=item.title,
        revision=item.revision,
        metadata=item.metadata,
    )
