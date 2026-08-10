"""Versioned JSON Schemas for public AgentsOrch contracts."""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA_VERSION = "1.0.0"
SCHEMA_BASE = "https://agentsorch.dev/schemas/v1"

_STRING_LIST = {
    "type": "array",
    "items": {"type": "string", "minLength": 1},
    "uniqueItems": True,
}

AGENT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/agent-definition.schema.json",
    "title": "AgentDefinition",
    "type": "object",
    "required": [
        "id",
        "type",
        "source_type",
        "source_ref",
        "capabilities",
        "accepts_context_profiles",
        "produces",
    ],
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "type": {
            "enum": [
                "ux",
                "configuration",
                "planning",
                "functional",
                "architecture",
                "developer",
                "qa",
                "security",
                "review",
            ]
        },
        "source_type": {"enum": ["builtin", "repo-owned", "adopted", "external"]},
        "source_ref": {"type": "string", "minLength": 1},
        "capabilities": _STRING_LIST,
        "accepts_context_profiles": _STRING_LIST,
        "produces": _STRING_LIST,
        "compatible_coders": _STRING_LIST,
        "trust_level": {"enum": ["trusted", "reviewed", "untrusted"]},
        "schema_version": {"const": 1},
        "version": {"type": "string", "minLength": 1},
        "checksum": {"type": ["string", "null"]},
        "visibility": {"type": "string", "minLength": 1},
        "binding": {"type": "object"},
    },
    "additionalProperties": False,
}

CONTEXT_PROFILE_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/context-profile.schema.json",
    "title": "ContextProfileDefinition",
    "type": "object",
    "required": ["target_agent_types"],
    "properties": {
        "target_agent_types": _STRING_LIST,
        "collectors": _STRING_LIST,
        "providers": _STRING_LIST,
        "knowledge_types": _STRING_LIST,
        "allowed_write_paths": _STRING_LIST,
        "expected_outputs": _STRING_LIST,
        "retrieval_filters": {"type": "object"},
        "state_projection": {
            "type": "object",
            "properties": {"include": _STRING_LIST, "exclude": _STRING_LIST},
            "additionalProperties": False,
        },
        "budget": {
            "type": "object",
            "additionalProperties": {"type": "integer", "minimum": 0},
        },
        "priorities": {
            "type": "object",
            "additionalProperties": {"type": "integer"},
        },
        "limits": {
            "type": "object",
            "properties": {
                "max_items": {"type": "integer", "minimum": 1},
                "max_input_tokens": {"type": "integer", "minimum": 1},
                "summarize_oversized": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
        "graph_retrieval": {
            "type": "object",
            "properties": {"max_depth": {"type": "integer", "minimum": 1}},
            "additionalProperties": False,
        },
    },
    "additionalProperties": False,
}

FLOW_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/flow.schema.json",
    "title": "FlowDefinition",
    "type": "object",
    "required": ["steps"],
    "properties": {
        "trigger": {
            "type": "object",
            "properties": {"intents": _STRING_LIST},
            "additionalProperties": False,
        },
        "defaults": {"type": "object"},
        "steps": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["id", "agent", "context_profile"],
                "properties": {
                    "id": {"type": "string", "minLength": 1},
                    "agent": {"type": "string", "minLength": 1},
                    "context_profile": {"type": "string", "minLength": 1},
                    "type": {"type": "string"},
                    "coder": {"type": "string", "minLength": 1},
                    "needs": _STRING_LIST,
                    "gates": _STRING_LIST,
                    "handoff": _STRING_LIST,
                    "retries": {"type": "integer", "minimum": 0},
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}

EXECUTION_PLAN_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/execution-plan.schema.json",
    "title": "ExecutionPlan",
    "type": "object",
    "required": ["id", "request", "flow", "steps"],
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "request": {
            "type": "object",
            "required": ["text"],
            "properties": {
                "text": {"type": "string", "minLength": 1},
                "intent": {"type": ["string", "null"]},
                "repo": {"type": "string"},
                "target": {"type": ["string", "null"]},
                "constraints": _STRING_LIST,
            },
            "additionalProperties": False,
        },
        "flow": {"type": "string", "minLength": 1},
        "requires_confirmation": {"type": "boolean"},
        "config_checksum": {"type": ["string", "null"]},
        "planning_evidence": {"type": "array", "items": {"type": "object"}},
        "version": {"type": "integer", "minimum": 1},
        "demand_id": {"type": ["string", "null"]},
        "parent_plan_id": {"type": ["string", "null"]},
        "replan_reason": {"type": ["string", "null"]},
        "replan_evidence_refs": _STRING_LIST,
        "steps": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["id", "agent", "context_profile", "needs"],
                "properties": {
                    "id": {"type": "string", "minLength": 1},
                    "agent": {"type": "string", "minLength": 1},
                    "context_profile": {"type": "string", "minLength": 1},
                    "coder": {"type": ["string", "null"]},
                    "needs": _STRING_LIST,
                    "gates": _STRING_LIST,
                    "handoff": _STRING_LIST,
                    "model": {"type": ["string", "null"]},
                    "reasoning_effort": {"type": ["string", "null"]},
                    "max_context_tokens": {"type": "integer", "minimum": 1},
                    "sandbox": {"type": "string", "minLength": 1},
                    "timeout_seconds": {"type": "integer", "minimum": 1},
                    "agent_checksum": {"type": ["string", "null"]},
                    "retries": {"type": "integer", "minimum": 0},
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}

CODER_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/coder-definition.schema.json",
    "title": "CoderDefinition",
    "type": "object",
    "required": ["adapter", "command"],
    "properties": {
        "adapter": {"type": "string", "minLength": 1},
        "command": {"type": "string", "minLength": 1},
        "default_model": {"type": ["string", "null"]},
        "defaults": {"type": "object"},
        "allowed_options": {
            "type": "object",
            "additionalProperties": _STRING_LIST,
        },
        "environment": {
            "type": "object",
            "additionalProperties": {"type": "string"},
        },
    },
    "additionalProperties": False,
}

POLICY_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/policy.schema.json",
    "title": "PolicyDefinition",
    "type": "object",
    "properties": {
        "require_confirmation": {"type": "boolean"},
        "max_steps": {"type": "integer", "minimum": 1},
        "max_context_tokens": {"type": "integer", "minimum": 1},
        "max_step_context_tokens": {"type": "integer", "minimum": 1},
        "max_timeout_seconds": {"type": "integer", "minimum": 1},
        "allowed_sandboxes": _STRING_LIST,
        "allow_network": {"type": "boolean"},
        "max_retries": {"type": "integer", "minimum": 0},
        "retry_backoff_seconds": {"type": "integer", "minimum": 0},
        "retention_days": {"type": "integer", "minimum": 1},
        "max_retained_runs": {"type": "integer", "minimum": 1},
        "allow_untrusted_agents": {"type": "boolean"},
        "max_parallel_steps": {"type": "integer", "minimum": 1},
        "allow_forks": {"type": "boolean"},
        "memory": {
            "type": "object",
            "properties": {
                "read": {"type": "boolean"},
                "write": {"enum": ["disabled", "explicit"]},
            },
            "additionalProperties": False,
        },
    },
    "additionalProperties": False,
}

REPOSITORY_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/repository.schema.json",
    "title": "RepositoryDefinition",
    "type": "object",
    "required": ["path"],
    "properties": {
        "path": {"type": "string", "minLength": 1},
        "role": {"type": "string", "minLength": 1},
        "trust_level": {"enum": ["trusted", "reviewed", "untrusted"]},
        "tags": _STRING_LIST,
    },
    "additionalProperties": False,
}

CONTEXT_PACK_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/profile-context-pack.schema.json",
    "title": "ProfileContextPack",
    "type": "object",
    "required": [
        "schema_version",
        "profile",
        "step_id",
        "agent",
        "repository",
        "request",
        "run_context",
        "items",
        "constraints",
        "checksum",
    ],
    "properties": {
        "schema_version": {"const": 1},
        "profile": {"type": "string", "minLength": 1},
        "step_id": {"type": "string", "minLength": 1},
        "agent": {"type": "string", "minLength": 1},
        "repository": {"type": "string", "minLength": 1},
        "request": {"type": "string", "minLength": 1},
        "run_context": {"type": "object"},
        "collectors": _STRING_LIST,
        "providers": _STRING_LIST,
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "knowledge_type", "source", "content"],
                "properties": {
                    "id": {"type": "string", "minLength": 1},
                    "knowledge_type": {"type": "string", "minLength": 1},
                    "source": {"type": "string", "minLength": 1},
                    "content": {"type": "string"},
                    "title": {"type": "string"},
                    "revision": {"type": "string"},
                    "metadata": {"type": "object"},
                },
                "additionalProperties": False,
            },
        },
        "constraints": {"type": "object"},
        "expected_outputs": _STRING_LIST,
        "estimated_tokens": {"type": "integer", "minimum": 0},
        "truncated": {"type": "boolean"},
        "checksum": {"type": "string", "minLength": 1},
        "cache_hit": {"type": "boolean"},
        "generated_at": {"type": "string", "format": "date-time"},
        "collector_metadata": {"type": "array", "items": {"type": "object"}},
        "state_version": {"type": "integer", "minimum": 0},
        "state_checksum": {"type": ["string", "null"]},
        "evidence_refs": _STRING_LIST,
        "budget_usage": {
            "type": "object",
            "additionalProperties": {"type": "integer", "minimum": 0},
        },
    },
    "additionalProperties": False,
}

RUN_RESULT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/run-result.schema.json",
    "title": "RunResult",
    "type": "object",
    "required": ["run_id", "plan_id", "status", "run_directory", "steps"],
    "properties": {
        "run_id": {"type": "string", "minLength": 1},
        "plan_id": {"type": "string", "minLength": 1},
        "status": {"enum": ["succeeded", "failed", "cancelled", "replan_requested"]},
        "run_directory": {"type": "string", "minLength": 1},
        "usage": {"type": "object", "additionalProperties": {"type": "integer"}},
        "steps": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "status", "agent", "context_checksum", "summary"],
                "properties": {
                    "id": {"type": "string"},
                    "status": {
                        "enum": [
                            "succeeded",
                            "failed",
                            "blocked",
                            "cancelled",
                            "replan_requested",
                        ]
                    },
                    "agent": {"type": "string"},
                    "context_checksum": {"type": "string"},
                    "summary": {"type": "string"},
                    "outputs": {"type": "object"},
                    "gates": {"type": "array", "items": {"type": "object"}},
                    "usage": {"type": "object"},
                    "attempts": {"type": "integer", "minimum": 1},
                    "error": {"type": "string"},
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}

DEMAND_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/demand.schema.json",
    "title": "Demand",
    "type": "object",
    "required": ["id", "goal", "repository"],
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "goal": {"type": "string", "minLength": 1},
        "repository": {"type": "string", "minLength": 1},
        "target": {"type": ["string", "null"]},
        "intent": {"type": ["string", "null"]},
        "constraints": _STRING_LIST,
        "created_at": {"type": "string"},
        "metadata": {"type": "object"},
    },
    "additionalProperties": False,
}

EVIDENCE_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/evidence.schema.json",
    "title": "Evidence",
    "type": "object",
    "required": ["id", "kind", "source", "content"],
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "kind": {"type": "string", "minLength": 1},
        "source": {"type": "string", "minLength": 1},
        "content": {"type": "string"},
        "revision": {"type": ["string", "null"]},
        "checksum": {"type": ["string", "null"]},
        "trust_level": {"enum": ["trusted", "reviewed", "untrusted"]},
        "title": {"type": ["string", "null"]},
        "selected_by": {"type": ["string", "null"]},
        "metadata": {"type": "object"},
    },
    "additionalProperties": False,
}

DECISION_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/decision.schema.json",
    "title": "Decision",
    "type": "object",
    "required": ["id", "statement", "made_by", "evidence_refs", "status", "created_at"],
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "statement": {"type": "string", "minLength": 1},
        "made_by": {"type": "string", "minLength": 1},
        "evidence_refs": _STRING_LIST,
        "status": {"type": "string", "minLength": 1},
        "created_at": {"type": "string"},
    },
    "additionalProperties": False,
}

HANDOFF_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/handoff.schema.json",
    "title": "Handoff",
    "type": "object",
    "required": [
        "id",
        "from_step",
        "to_step",
        "outputs",
        "evidence_refs",
        "state_version",
        "created_at",
    ],
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "from_step": {"type": "string", "minLength": 1},
        "to_step": {"type": "string", "minLength": 1},
        "outputs": {"type": "object"},
        "evidence_refs": _STRING_LIST,
        "state_version": {"type": "integer", "minimum": 0},
        "created_at": {"type": "string"},
    },
    "additionalProperties": False,
}

CONTEXT_STATE_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/canonical-context-state.schema.json",
    "title": "CanonicalContextState",
    "type": "object",
    "required": [
        "schema_version",
        "run_id",
        "demand_id",
        "plan_id",
        "plan_version",
        "version",
        "scope",
        "execution",
        "checksum",
    ],
    "properties": {
        "schema_version": {"const": 1},
        "run_id": {"type": "string", "minLength": 1},
        "demand_id": {"type": "string", "minLength": 1},
        "plan_id": {"type": "string", "minLength": 1},
        "plan_version": {"type": "integer", "minimum": 1},
        "version": {"type": "integer", "minimum": 0},
        "scope": {"type": "object"},
        "evidence": {"type": "array", "items": {"$ref": EVIDENCE_SCHEMA["$id"]}},
        "decisions": {"type": "array", "items": {"$ref": DECISION_SCHEMA["$id"]}},
        "handoffs": {"type": "array", "items": {"$ref": HANDOFF_SCHEMA["$id"]}},
        "relationships": {"type": "array", "items": {"type": "object"}},
        "relevant_files": _STRING_LIST,
        "symbols": _STRING_LIST,
        "business_rules": _STRING_LIST,
        "relevant_tests": _STRING_LIST,
        "execution": {"type": "object"},
        "updated_at": {"type": "string"},
        "checksum": {"type": "string", "minLength": 1},
    },
    "additionalProperties": False,
}

RUN_EVENT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/run-event.schema.json",
    "title": "RunEvent",
    "type": "object",
    "required": ["id", "sequence", "run_id", "type", "timestamp", "state_version", "data"],
    "properties": {
        "id": {"type": "string"},
        "sequence": {"type": "integer", "minimum": 1},
        "run_id": {"type": "string"},
        "type": {"type": "string"},
        "timestamp": {"type": "string"},
        "state_version": {"type": "integer", "minimum": 0},
        "data": {"type": "object"},
        "causation_id": {"type": ["string", "null"]},
        "correlation_id": {"type": ["string", "null"]},
    },
    "additionalProperties": False,
}

INVOCATION_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/invocation.schema.json",
    "title": "Invocation",
    "type": "object",
    "required": ["id", "run_id", "plan_id", "state_version", "step_id", "attempt"],
    "properties": {
        "id": {"type": "string"},
        "run_id": {"type": "string"},
        "plan_id": {"type": "string"},
        "plan_version": {"type": "integer", "minimum": 1},
        "state_version": {"type": "integer", "minimum": 0},
        "step_id": {"type": "string"},
        "attempt": {"type": "integer", "minimum": 1},
        "agent": {"type": "string"},
        "context_profile": {"type": "string"},
        "context_checksum": {"type": "string"},
        "coder": {"type": ["string", "null"]},
        "model": {"type": ["string", "null"]},
        "reasoning_effort": {"type": ["string", "null"]},
        "sandbox": {"type": "string"},
        "timeout_seconds": {"type": "integer", "minimum": 1},
        "argv": {"type": "array", "items": {"type": "string"}},
        "prompt_checksum": {"type": ["string", "null"]},
        "created_at": {"type": "string"},
    },
    "additionalProperties": False,
}

RECEIPT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/receipt.schema.json",
    "title": "Receipt",
    "type": "object",
    "required": ["id", "invocation_id", "run_id", "step_id", "status", "result_checksum"],
    "properties": {
        "id": {"type": "string"},
        "invocation_id": {"type": "string"},
        "run_id": {"type": "string"},
        "step_id": {"type": "string"},
        "attempt": {"type": "integer", "minimum": 1},
        "status": {"type": "string"},
        "state_before": {"type": "integer", "minimum": 0},
        "state_after": {"type": "integer", "minimum": 0},
        "context_checksum": {"type": "string"},
        "result_checksum": {"type": "string"},
        "source_revision": {"type": ["string", "null"]},
        "usage": {"type": "object"},
        "gates": {"type": "array", "items": {"type": "object"}},
        "created_at": {"type": "string"},
    },
    "additionalProperties": False,
}

AGENT_RESULT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/agent-result.schema.json",
    "title": "AgentResult",
    "type": "object",
    "required": ["status", "summary"],
    "properties": {
        "status": {"type": "string"},
        "summary": {"type": "string"},
        "outputs": {"type": "object"},
        "evidence": {"type": "array", "items": {"type": "object"}},
        "decisions": {"type": "array", "items": {"type": "object"}},
        "replan_requested": {"type": ["object", "null"]},
        "usage": {"type": "object", "additionalProperties": {"type": "integer"}},
    },
    "additionalProperties": False,
}

SEMANTIC_SEARCH_INTENT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/semantic-search-intent.schema.json",
    "title": "SemanticSearchIntent",
    "type": "object",
    "required": ["query", "top_k"],
    "properties": {
        "query": {"type": "string", "minLength": 1},
        "top_k": {"type": "integer", "minimum": 1},
        "knowledge_types": _STRING_LIST,
        "filters": {"type": "object"},
    },
    "additionalProperties": False,
}

GRAPH_QUERY_INTENT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/graph-query-intent.schema.json",
    "title": "GraphQueryIntent",
    "type": "object",
    "required": ["relationship", "subject", "direction", "depth"],
    "properties": {
        "relationship": {"type": "string", "minLength": 1},
        "subject": {"type": "string", "minLength": 1},
        "direction": {"type": "string", "minLength": 1},
        "depth": {"type": "integer", "minimum": 1},
        "limit": {"type": "integer", "minimum": 1},
        "relationship_types": _STRING_LIST,
        "filters": {"type": "object"},
    },
    "additionalProperties": False,
}

MEMORY_CANDIDATE_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/memory-candidate.schema.json",
    "title": "MemoryCandidate",
    "type": "object",
    "required": ["id", "statement", "source_run_id", "evidence_refs", "approved"],
    "properties": {
        "id": {"type": "string"},
        "statement": {"type": "string", "minLength": 1},
        "source_run_id": {"type": "string"},
        "evidence_refs": _STRING_LIST,
        "tags": _STRING_LIST,
        "trust_level": {"enum": ["trusted", "reviewed", "untrusted"]},
        "approved": {"type": "boolean"},
    },
    "additionalProperties": False,
}

CONFIG_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/configuration.schema.json",
    "title": "AgentsOrchConfiguration",
    "type": "object",
    "properties": {
        "agents": {"type": "array", "items": {"$ref": AGENT_SCHEMA["$id"]}},
        "coders": {
            "type": "object",
            "additionalProperties": {"$ref": CODER_SCHEMA["$id"]},
        },
        "context_profiles": {
            "type": "object",
            "additionalProperties": {"$ref": CONTEXT_PROFILE_SCHEMA["$id"]},
        },
        "flows": {
            "type": "object",
            "additionalProperties": {"$ref": FLOW_SCHEMA["$id"]},
        },
        "scripts": {"type": "object"},
        "gates": {"type": "object"},
        "providers": {"type": "object"},
        "repositories": {
            "type": "object",
            "additionalProperties": {"$ref": REPOSITORY_SCHEMA["$id"]},
        },
        "policies": {"$ref": POLICY_SCHEMA["$id"]},
        "ux": {"type": "object"},
        "planning": {"type": "object"},
        "context": {"type": "object"},
        "knowledge": {"type": "object"},
    },
    "additionalProperties": False,
}

SCHEMAS: dict[str, dict[str, object]] = {
    "agent-definition": AGENT_SCHEMA,
    "coder-definition": CODER_SCHEMA,
    "configuration": CONFIG_SCHEMA,
    "context-profile": CONTEXT_PROFILE_SCHEMA,
    "flow": FLOW_SCHEMA,
    "execution-plan": EXECUTION_PLAN_SCHEMA,
    "policy": POLICY_SCHEMA,
    "profile-context-pack": CONTEXT_PACK_SCHEMA,
    "repository": REPOSITORY_SCHEMA,
    "run-result": RUN_RESULT_SCHEMA,
    "demand": DEMAND_SCHEMA,
    "evidence": EVIDENCE_SCHEMA,
    "decision": DECISION_SCHEMA,
    "handoff": HANDOFF_SCHEMA,
    "canonical-context-state": CONTEXT_STATE_SCHEMA,
    "run-event": RUN_EVENT_SCHEMA,
    "invocation": INVOCATION_SCHEMA,
    "receipt": RECEIPT_SCHEMA,
    "agent-result": AGENT_RESULT_SCHEMA,
    "semantic-search-intent": SEMANTIC_SEARCH_INTENT_SCHEMA,
    "graph-query-intent": GRAPH_QUERY_INTENT_SCHEMA,
    "memory-candidate": MEMORY_CANDIDATE_SCHEMA,
}


def export_schemas(directory: Path) -> tuple[Path, ...]:
    directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for name, schema in SCHEMAS.items():
        path = directory / f"{name}.v1.schema.json"
        path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        paths.append(path)
    return tuple(paths)


def validate_configuration(payload: dict[str, object]) -> None:
    allowed = {
        "agents",
        "coders",
        "context_profiles",
        "flows",
        "scripts",
        "gates",
        "providers",
        "repositories",
        "policies",
        "ux",
        "planning",
        "context",
        "knowledge",
    }
    unexpected = sorted(set(payload) - allowed)
    if unexpected:
        raise ValueError(f"unknown configuration sections: {unexpected}")
    _validate_many(payload.get("agents", []), AGENT_SCHEMA, "agents")
    for section, schema in (
        ("coders", CODER_SCHEMA),
        ("context_profiles", CONTEXT_PROFILE_SCHEMA),
        ("flows", FLOW_SCHEMA),
        ("repositories", REPOSITORY_SCHEMA),
    ):
        values = payload.get(section, {})
        if not isinstance(values, dict):
            raise ValueError(f"configuration {section!r} must be a mapping")
        for item_id, value in values.items():
            _validate_one(value, schema, f"{section}.{item_id}")
    _validate_one(payload.get("policies", {}), POLICY_SCHEMA, "policies")


def _validate_many(value: object, schema: dict[str, object], label: str) -> None:
    if not isinstance(value, list):
        raise ValueError(f"configuration {label!r} must be a list")
    for index, item in enumerate(value):
        _validate_one(item, schema, f"{label}[{index}]")


def _validate_one(value: object, schema: dict[str, object], label: str) -> None:
    errors = sorted(
        Draft202012Validator(schema).iter_errors(value), key=lambda item: list(item.path)
    )
    if not errors:
        return
    error = errors[0]
    suffix = ".".join(str(item) for item in error.path)
    location = f"{label}.{suffix}" if suffix else label
    raise ValueError(f"invalid configuration at {location}: {error.message}")
