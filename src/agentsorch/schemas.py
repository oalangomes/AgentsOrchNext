"""JSON Schemas for the context-first public run artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA_VERSION = "1.5.0"
SCHEMA_BASE = "https://agentsorch.dev/schemas/v1"

_STRING_LIST = {"type": "array", "items": {"type": "string"}}
_CAPABILITY_SOURCE = {
    "enum": [
        "provider_declared",
        "provider_classification",
        "legacy_metadata",
        "inferred_compatibility",
    ]
}
_EVIDENCE_CANDIDATE_SCHEMA = {
    "type": "object",
    "properties": {
        "score": {"type": "number"},
        "query_alignment_score": {"type": "number", "minimum": 0, "maximum": 1},
        "capabilities": _STRING_LIST,
        "capability_sources": {
            "type": "object",
            "additionalProperties": _CAPABILITY_SOURCE,
        },
    },
}
_REQUIREMENT_SATISFACTION_SCHEMA = {
    "type": "object",
    "required": [
        "satisfied",
        "candidate_id",
        "source",
        "source_ref",
        "knowledge_type",
        "alignment_score",
        "alignment_source",
        "match_basis",
        "reasons",
    ],
    "properties": {
        "satisfied": {"const": True},
        "candidate_id": {"type": "string", "minLength": 1},
        "source": {"type": "string", "minLength": 1},
        "source_ref": {"type": "string", "minLength": 1},
        "knowledge_type": {"type": "string", "minLength": 1},
        "query_alignment_score": {"type": "number", "minimum": 0, "maximum": 1},
        "alignment_score": {"type": "number", "minimum": 0, "maximum": 1},
        "alignment_source": {"type": "string", "minLength": 1},
        "relevance_eligible": {"type": "boolean"},
        "grounded": {"type": "boolean"},
        "grounding_sources": _STRING_LIST,
        "grounding_reason": {"type": "string", "minLength": 1},
        "authority_eligible": {"type": "boolean"},
        "trust_eligible": {"type": "boolean"},
        "evidence_compatible": {"type": "boolean"},
        "capability_compatible": {"type": "boolean"},
        "matched_capabilities": _STRING_LIST,
        "matched_capability_sources": {
            "type": "object",
            "additionalProperties": _CAPABILITY_SOURCE,
        },
        "supporting_evidence_refs": {
            "type": "array",
            "items": {"type": "string", "minLength": 1},
            "uniqueItems": True,
        },
        "match_basis": _STRING_LIST,
        "reasons": _STRING_LIST,
        "query_support": {
            "type": "object",
            "required": [
                "applicable",
                "sufficient",
                "exact_structural_match",
                "protected_signals_total",
                "protected_signals_matched",
                "coverage_ratio",
                "matched_signals",
                "missing_signals",
                "reason",
            ],
            "properties": {
                "applicable": {"const": True},
                "sufficient": {"type": "boolean"},
                "exact_structural_match": {"type": "boolean"},
                "protected_signals_total": {"type": "integer", "minimum": 0},
                "protected_signals_matched": {"type": "integer", "minimum": 0},
                "coverage_ratio": {"type": "number", "minimum": 0, "maximum": 1},
                "structural_anchors_total": {"type": "integer", "minimum": 0},
                "structural_anchors_matched": {"type": "integer", "minimum": 0},
                "matched_signals": _STRING_LIST,
                "missing_signals": _STRING_LIST,
                "matched_structural_anchors": _STRING_LIST,
                "missing_structural_anchors": _STRING_LIST,
                "reason": {"type": "string", "minLength": 1},
            },
            "additionalProperties": False,
        },
    },
    "additionalProperties": False,
}

DEMAND_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/demand.schema.json",
    "title": "Demand",
    "type": "object",
    "required": ["schema_version", "id", "goal", "repository", "constraints"],
    "properties": {
        "schema_version": {"const": 1},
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

PLAN_STEP_SCHEMA: dict[str, object] = {
    "type": "object",
    "required": [
        "id",
        "objective",
        "profile",
        "executor",
        "max_context_tokens",
        "sandbox",
        "timeout_seconds",
        "needs",
    ],
    "properties": {
        "id": {"type": "string", "minLength": 1},
        "objective": {"type": "string", "minLength": 1},
        "profile": {"type": "string", "minLength": 1},
        "executor": {"type": "string", "minLength": 1},
        "needs": _STRING_LIST,
        "gates": _STRING_LIST,
        "model": {"type": ["string", "null"]},
        "reasoning_effort": {"type": ["string", "null"]},
        "max_context_tokens": {"type": "integer", "minimum": 1},
        "sandbox": {"type": "string", "minLength": 1},
        "timeout_seconds": {"type": "integer", "minimum": 1},
        "retries": {"type": "integer", "minimum": 0},
        "agent": {"type": ["string", "null"]},
        "agent_checksum": {"type": ["string", "null"]},
        "handoff": _STRING_LIST,
    },
    "additionalProperties": False,
}

EXECUTION_PLAN_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/execution-plan.schema.json",
    "title": "ExecutionPlan",
    "type": "object",
    "required": ["schema_version", "id", "demand_id", "version", "steps"],
    "properties": {
        "schema_version": {"const": 1},
        "id": {"type": "string", "minLength": 1},
        "demand_id": {"type": "string", "minLength": 1},
        "version": {"type": "integer", "minimum": 1},
        "requires_confirmation": {"type": "boolean"},
        "config_checksum": {"type": ["string", "null"]},
        "parent_plan_id": {"type": ["string", "null"]},
        "replan_reason": {"type": ["string", "null"]},
        "replan_evidence_refs": _STRING_LIST,
        "steps": {"type": "array", "minItems": 1, "items": PLAN_STEP_SCHEMA},
    },
    "additionalProperties": False,
}

STATE_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/canonical-context-state.schema.json",
    "title": "CanonicalContextState",
    "type": "object",
    "required": [
        "schema_version", "run_id", "demand_id", "plan_id", "plan_version", "version",
        "scope", "evidence", "decisions", "handoffs", "relationships", "relevant_files",
        "symbols", "business_rules", "relevant_tests", "execution", "updated_at", "checksum",
    ],
    "properties": {
        "schema_version": {"const": 1},
        "run_id": {"type": "string"},
        "demand_id": {"type": "string"},
        "plan_id": {"type": "string"},
        "plan_version": {"type": "integer", "minimum": 1},
        "version": {"type": "integer", "minimum": 0},
        "scope": {"type": "object"},
        "evidence": {"type": "array", "items": {"type": "object"}},
        "decisions": {"type": "array", "items": {"type": "object"}},
        "handoffs": {"type": "array", "items": {"type": "object"}},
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

CONTEXT_VIEW_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/context-view.schema.json",
    "title": "ContextView",
    "type": "object",
    "required": [
        "schema_version", "profile", "step_id", "demand_id", "plan_id", "plan_version",
        "state_version", "state_checksum", "objective", "repository", "items", "constraints",
        "expected_outputs", "evidence_refs", "estimated_tokens", "budget_usage", "truncated",
        "checksum", "generated_at",
    ],
    "properties": {
        "schema_version": {"enum": [1, 2]},
        "profile": {"type": "string", "minLength": 1},
        "step_id": {"type": "string", "minLength": 1},
        "demand_id": {"type": "string", "minLength": 1},
        "plan_id": {"type": "string", "minLength": 1},
        "plan_version": {"type": "integer", "minimum": 1},
        "state_version": {"type": "integer", "minimum": 0},
        "state_checksum": {"type": "string", "minLength": 1},
        "objective": {"type": "string", "minLength": 1},
        "repository": {"type": "string", "minLength": 1},
        "instructions": _STRING_LIST,
        "items": {"type": "array", "items": {"type": "object"}},
        "constraints": {"type": "object"},
        "expected_outputs": _STRING_LIST,
        "evidence_refs": _STRING_LIST,
        "estimated_tokens": {"type": "integer", "minimum": 0},
        "budget_usage": {"type": "object", "additionalProperties": {"type": "integer", "minimum": 0}},
        "truncated": {"type": "boolean"},
        "checksum": {"type": "string", "minLength": 1},
        "generated_at": {"type": "string"},
        "projection": {"type": "object"},
    },
    "additionalProperties": False,
}

CONTEXT_RESOLUTION_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/context-resolution.schema.json",
    "title": "ContextResolutionReport",
    "type": "object",
    "required": [
        "schema_version", "step_id", "request", "query", "query_plan", "references_detected", "queries",
        "providers", "candidates", "evaluations", "unresolved_references", "coverage", "selected", "discarded", "relationships_followed",
        "relationships_not_followed", "metrics", "telemetry", "generated_at",
        "conflicts",
    ],
    "properties": {
        "schema_version": {"const": 2},
        "step_id": {"type": "string", "minLength": 1},
        "request": {"type": "object"},
        "query": {
            "type": "object",
            "required": ["exact_terms", "semantic_terms", "references", "hints"],
            "properties": {
                "exact_terms": _STRING_LIST,
                "semantic_terms": _STRING_LIST,
                "references": {"type": "array", "items": {"type": "object"}},
                "hints": _STRING_LIST,
                "signals": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": [
                            "value", "type", "classification", "priority", "weight",
                            "origin", "source", "section", "signals", "derived_from",
                            "protected", "required"
                        ],
                        "properties": {
                            "value": {"type": "string", "minLength": 1},
                            "type": {"enum": ["exact", "semantic", "reference", "hint"]},
                            "classification": {"type": "string", "minLength": 1},
                            "priority": {"type": "integer", "minimum": 0, "maximum": 100},
                            "weight": {"type": "number", "minimum": 0, "maximum": 1},
                            "origin": {"type": "string", "minLength": 1},
                            "source": {"type": "string", "minLength": 1},
                            "section": {"type": "string", "minLength": 1},
                            "signals": _STRING_LIST,
                            "derived_from": {"type": ["string", "null"]},
                            "protected": {"type": "boolean"},
                            "required": {"type": "boolean"},
                        },
                        "additionalProperties": False,
                    },
                },
            },
            "additionalProperties": False,
        },
        "query_plan": {
            "oneOf": [
                {
                    "type": "object",
                    "required": [
                        "schema_version", "limit", "considered", "selected_count", "discarded_count"
                    ],
                    "properties": {
                        "schema_version": {"const": 1},
                        "limit": {"type": "integer", "minimum": 1},
                        "considered": {"type": "array", "items": {"type": "object"}},
                        "selected_count": {"type": "integer", "minimum": 0},
                        "discarded_count": {"type": "integer", "minimum": 0},
                        "protection": {"type": "object"},
                    },
                    "additionalProperties": False,
                },
                {"type": "object", "maxProperties": 0},
            ],
        },
        "references_detected": {"type": "array", "items": {"type": "object"}},
        "queries": _STRING_LIST,
        "providers": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["provider", "status", "candidates", "metadata", "duration_ms"],
                "properties": {
                    "provider": {"type": "string", "minLength": 1},
                    "status": {"type": "string", "minLength": 1},
                    "candidates": {
                        "type": "array",
                        "items": _EVIDENCE_CANDIDATE_SCHEMA,
                    },
                    "metadata": {"type": "object"},
                    "duration_ms": {"type": "integer", "minimum": 0},
                    "error": {"type": "string"},
                    "mode": {"enum": ["reference", "discovery", "targeted"]},
                },
                "additionalProperties": False,
            },
        },
        "candidates": {"type": "array", "items": _EVIDENCE_CANDIDATE_SCHEMA},
        "evaluations": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "candidate_id", "source_ref", "relevance", "relevance_eligible",
                    "reference_priority", "authority", "trust", "relationship_priority",
                    "penalties", "penalty_total", "excluded", "knowledge_type", "rank",
                    "reasons", "ordering",
                ],
                "properties": {
                    "candidate_id": {"type": "string", "minLength": 1},
                    "source_ref": {"type": "string", "minLength": 1},
                    "relevance": {"type": "number"},
                    "relevance_eligible": {"type": "boolean"},
                    "reference_priority": {"type": "integer", "minimum": 0},
                    "authority": {"type": "number"},
                    "trust": {"type": "integer", "minimum": 0},
                    "relationship_priority": {"type": "integer", "minimum": 0},
                    "penalties": {"type": "array", "items": {"type": "object"}},
                    "penalty_total": {"type": "number", "minimum": 0},
                    "excluded": {"type": "boolean"},
                    "knowledge_type": {"type": "string", "minLength": 1},
                    "rank": {"type": ["integer", "null"], "minimum": 1},
                    "reasons": _STRING_LIST,
                    "ordering": {"type": "object"},
                },
                "additionalProperties": False,
            },
        },
        "unresolved_references": {"type": "array", "items": {"type": "object"}},
        "coverage": {
            "type": "object",
            "required": ["requirements", "gaps", "targeted_passes", "satisfied"],
            "properties": {
                "requirements": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "satisfied_by": {
                                "type": "array",
                                "items": _REQUIREMENT_SATISFACTION_SCHEMA,
                            },
                            "rejected_by_reason": {
                                "type": "object",
                                "additionalProperties": {
                                    "type": "integer",
                                    "minimum": 0,
                                },
                            },
                        },
                    },
                },
                "gaps": _STRING_LIST,
                "targeted_passes": {"type": "array", "items": {"type": "object"}},
                "satisfied": {"type": "boolean"},
            },
            "additionalProperties": False,
        },
        "selected": {"type": "array", "items": _EVIDENCE_CANDIDATE_SCHEMA},
        "discarded": {"type": "array", "items": {"type": "object"}},
        "relationships_followed": {"type": "array", "items": {"type": "object"}},
        "relationships_not_followed": {"type": "array", "items": {"type": "object"}},
        "metrics": {"type": "object", "additionalProperties": {"type": "integer", "minimum": 0}},
        "telemetry": {"type": "object"},
        "conflicts": {"type": "array", "items": {"type": "object"}},
        "need_resolution": {"type": "object"},
        "generated_at": {"type": "string"},
    },
    "allOf": [
        {
            "if": {
                "required": ["query_plan"],
                "properties": {"query_plan": {"maxProperties": 0}},
            },
            "then": {"required": ["need_resolution"]},
        }
    ],
    "additionalProperties": False,
}

INVOCATION_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/invocation.schema.json",
    "title": "InvocationRecord",
    "type": "object",
    "required": [
        "id", "run_id", "plan_id", "plan_version", "state_version", "step_id", "attempt",
        "profile", "context_checksum", "executor", "sandbox", "timeout_seconds",
    ],
    "properties": {
        "id": {"type": "string"},
        "run_id": {"type": "string"},
        "plan_id": {"type": "string"},
        "plan_version": {"type": "integer"},
        "state_version": {"type": "integer"},
        "step_id": {"type": "string"},
        "attempt": {"type": "integer"},
        "profile": {"type": "string"},
        "context_checksum": {"type": "string"},
        "executor": {"type": "string"},
        "model": {"type": ["string", "null"]},
        "reasoning_effort": {"type": ["string", "null"]},
        "sandbox": {"type": "string"},
        "timeout_seconds": {"type": "integer"},
        "argv": _STRING_LIST,
        "prompt_checksum": {"type": ["string", "null"]},
        "agent_ref": {"type": ["string", "null"]},
        "created_at": {"type": "string"},
    },
    "additionalProperties": False,
}

RUN_RESULT_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/run-result.schema.json",
    "title": "RunResult",
    "type": "object",
    "required": ["schema_version", "run_id", "plan_id", "status", "run_directory", "usage", "steps"],
    "properties": {
        "schema_version": {"const": 1},
        "run_id": {"type": "string"},
        "plan_id": {"type": "string"},
        "status": {"enum": ["succeeded", "failed", "cancelled"]},
        "run_directory": {"type": "string"},
        "usage": {"type": "object", "additionalProperties": {"type": "integer"}},
        "steps": {"type": "array", "items": {"type": "object"}},
    },
    "additionalProperties": False,
}

REPOSITORY_KNOWLEDGE_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "$id": f"{SCHEMA_BASE}/repository-knowledge.schema.json",
    "title": "RepositoryKnowledgeManifest",
    "type": "object",
    "required": [
        "schema_version",
        "identity",
        "vocabulary",
        "sources",
        "artifacts",
        "metadata",
        "loaded_from",
    ],
    "properties": {
        "schema_version": {"const": 1},
        "identity": {
            "type": "object",
            "required": ["terms"],
            "properties": {"terms": _STRING_LIST},
            "additionalProperties": False,
        },
        "vocabulary": {"type": "object"},
        "sources": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "type", "paths"],
                "properties": {
                    "id": {"type": "string", "minLength": 1},
                    "type": {"type": "string", "minLength": 1},
                    "paths": _STRING_LIST,
                    "knowledge_types": _STRING_LIST,
                    "classification": {"type": "string"},
                    "metadata": {"type": "object"},
                },
                "additionalProperties": False,
            },
        },
        "artifacts": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["id", "type", "path", "format", "knowledge_types"],
                "properties": {
                    "id": {"type": "string", "minLength": 1},
                    "type": {"type": "string", "minLength": 1},
                    "path": {"type": "string", "minLength": 1},
                    "format": {"type": "string", "minLength": 1},
                    "knowledge_types": _STRING_LIST,
                    "derived_from": _STRING_LIST,
                    "classification": {"type": "string"},
                    "refresh": {"type": "object"},
                    "validators": {"type": "array", "items": {"type": "object"}},
                    "freshness": {"type": "object"},
                    "metadata": {"type": "object"},
                },
                "additionalProperties": False,
            },
        },
        "metadata": {"type": "object"},
        "loaded_from": _STRING_LIST,
    },
    "additionalProperties": False,
}

SCHEMAS: dict[str, dict[str, object]] = {
    "demand.schema.json": DEMAND_SCHEMA,
    "execution-plan.schema.json": EXECUTION_PLAN_SCHEMA,
    "canonical-context-state.schema.json": STATE_SCHEMA,
    "context-resolution.schema.json": CONTEXT_RESOLUTION_SCHEMA,
    "context-view.schema.json": CONTEXT_VIEW_SCHEMA,
    "invocation.schema.json": INVOCATION_SCHEMA,
    "run-result.schema.json": RUN_RESULT_SCHEMA,
    "repository-knowledge.schema.json": REPOSITORY_KNOWLEDGE_SCHEMA,
}


def validate(schema_name: str, payload: dict[str, object]) -> None:
    """Validate a payload against one registered AgentsOrch JSON schema."""

    try:
        schema = SCHEMAS[schema_name]
    except KeyError as exc:
        raise ValueError(f"unknown schema {schema_name!r}") from exc
    Draft202012Validator(schema).validate(payload)


def export_schemas(output: Path) -> None:
    """Export all registered AgentsOrch JSON schemas to one directory."""

    output.mkdir(parents=True, exist_ok=True)
    for filename, schema in SCHEMAS.items():
        (output / filename).write_text(
            json.dumps(schema, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
