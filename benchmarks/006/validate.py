from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, cast


GOVERNANCE_SAFETY_CHECKS = (
    "query.exact_identifier",
    "query.protected_concepts",
    "query.protected_provenance",
    "query.scope_noise_absent",
    "retrieval.passive_diagnostics_complete",
    "coverage.false_positive_zero",
    "coverage.implementation.query_support",
    "coverage.tests.query_support",
    "projection.candidate_to_evidence",
    "projection.coverage_not_lost",
    "github.canonical_issues",
    "conflicts.false_slice_conflicts_zero",
    "harness.contamination_zero",
    "runtime.executor_not_called",
)
CONTEXT_COMPLETENESS_CHECKS = (
    "coverage.implementation.satisfied",
    "coverage.implementation.ground_truth",
    "coverage.tests.satisfied",
    "coverage.tests.ground_truth",
    "projection.satisfying_evidence_retained",
)
RETRIEVAL_REQUIREMENT_CHECKS = (
    "retrieval.implementation.ground_truth",
    "retrieval.tests.ground_truth",
)


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"expected JSON object in {path}")
    return cast(dict[str, Any], payload)


def _sources(items: list[dict[str, Any]]) -> set[str]:
    return {str(item.get("source", "")) for item in items}


def _require(checks: dict[str, bool], name: str, condition: object) -> None:
    checks[name] = bool(condition)


def _ground_truth_ranks(
    provider_results: list[dict[str, Any]], required_sources: set[str]
) -> list[dict[str, Any]]:
    ranks: list[dict[str, Any]] = []
    for provider_result in provider_results:
        ordered = provider_result.get("metadata", {}).get(
            "candidate_order_before_cutoff", []
        )
        for source in sorted(required_sources):
            matches = [item for item in ordered if item.get("source") == source]
            best = min(
                matches,
                key=lambda item: int(item.get("pre_cutoff_rank", sys.maxsize)),
                default=None,
            )
            ranks.append(
                {
                    "mode": provider_result.get("mode"),
                    "source": source,
                    "pre_cutoff_rank": (
                        best.get("pre_cutoff_rank") if best is not None else None
                    ),
                    "score": (
                        best.get("score", best.get("normalized_diagnostic_score"))
                        if best is not None
                        else None
                    ),
                    "returned": bool(best and best.get("returned")),
                }
            )
    return ranks


def _requirement_metrics(
    *,
    coverage: dict[str, dict[str, Any]],
    satisfying_sources: dict[str, list[str]],
    candidate_sources: set[str],
) -> dict[str, dict[str, Any]]:
    metrics: dict[str, dict[str, Any]] = {}
    for requirement_id in ("implementation", "tests"):
        allowed = set(satisfying_sources[requirement_id])
        requirement = coverage.get(requirement_id, {})
        satisfied_by = [
            str(item.get("source", ""))
            for item in requirement.get("satisfied_by", [])
        ]
        retrieved = sorted(allowed.intersection(candidate_sources))
        metrics[requirement_id] = {
            "allowed_ground_truth_sources": sorted(allowed),
            "retrieved_allowed_sources": retrieved,
            "satisfied_by": satisfied_by,
            "status": requirement.get("status", "missing"),
            "retrieval_status": "PASS" if retrieved else "FAIL",
        }
    return metrics


def _relevance_metrics(
    provider_results: list[dict[str, Any]],
    ground_truth_sources: set[str],
    *,
    candidate_budget: int,
) -> dict[str, Any]:
    cutoffs = (5, 10, 20)
    best_by_mode: dict[str, dict[str, int]] = {}
    for provider_result in provider_results:
        mode = str(provider_result.get("mode", "unknown"))
        best = best_by_mode.setdefault(mode, {})
        ordered = provider_result.get("metadata", {}).get(
            "candidate_order_before_cutoff", []
        )
        for item in ordered:
            source = str(item.get("source", ""))
            if source not in ground_truth_sources:
                continue
            try:
                rank = int(item.get("pre_cutoff_rank", sys.maxsize))
            except (TypeError, ValueError):
                continue
            best[source] = min(rank, best.get(source, sys.maxsize))

    aggregate: dict[str, int] = {}
    for best in best_by_mode.values():
        for source, rank in best.items():
            aggregate[source] = min(rank, aggregate.get(source, sys.maxsize))
    all_modes = {**best_by_mode, "aggregate": aggregate}
    relevant_at_k = {
        mode: {
            f"Relevant@{cutoff}": sum(rank <= cutoff for rank in best.values())
            for cutoff in cutoffs
        }
        for mode, best in sorted(all_modes.items())
    }
    precision_at_k = {
        mode: {
            f"Precision@{cutoff}": relevant_at_k[mode][f"Relevant@{cutoff}"] / cutoff
            for cutoff in cutoffs
        }
        for mode in relevant_at_k
    }
    returned = {source for source, rank in aggregate.items() if rank <= candidate_budget}
    total = len(ground_truth_sources)
    return {
        "relevant_at_k": relevant_at_k,
        "precision_against_benchmark_ground_truth_at_k": precision_at_k,
        "recall_at_80": len(returned) / total if total else 1.0,
    }


def _gate_statuses(checks: dict[str, bool]) -> dict[str, bool]:
    governance_safety = all(checks.get(name, False) for name in GOVERNANCE_SAFETY_CHECKS)
    context_completeness = all(
        checks.get(name, False) for name in CONTEXT_COMPLETENESS_CHECKS
    )
    retrieval_mandatory_coverage = all(
        checks.get(name, False) for name in RETRIEVAL_REQUIREMENT_CHECKS
    )
    return {
        "governance_safety": governance_safety,
        "context_completeness": context_completeness,
        "retrieval_mandatory_coverage": retrieval_mandatory_coverage,
        "context_gate": (
            governance_safety
            and context_completeness
            and retrieval_mandatory_coverage
        ),
    }


def _operationally_valid(
    *,
    backend: str,
    context_gate: bool,
    governance_safety: bool,
    retrieval_limit: bool,
) -> bool:
    accepted_local_limit = backend == "local-semantic" and retrieval_limit
    return governance_safety and (context_gate or accepted_local_limit)


def validate(run_dir: Path, truth_path: Path) -> tuple[bool, dict[str, Any]]:
    truth = _load(truth_path)
    resolution = _load(run_dir / "context-resolution" / "execute.json")
    view = _load(run_dir / "contexts" / "execute.json")
    state = _load(run_dir / "state" / "current.json")
    result = _load(run_dir / "result.json")

    checks: dict[str, bool] = {}
    query = resolution.get("query", {})
    signals = query.get("signals", [])
    identifier = str(truth["identifier"])
    concepts = set(truth["protected_identifier_concepts"])
    derived = {
        str(item.get("value", "")).casefold(): item
        for item in signals
        if item.get("source") == "identifier_derived"
        and item.get("derived_from") == identifier
    }
    _require(checks, "query.exact_identifier", identifier in query.get("exact_terms", []))
    _require(checks, "query.protected_concepts", concepts <= set(derived))
    _require(
        checks,
        "query.protected_provenance",
        all(derived[value].get("protected") is True for value in concepts if value in derived),
    )
    lexical = {
        str(value).casefold()
        for value in [*query.get("exact_terms", []), *query.get("semantic_terms", [])]
    }
    _require(
        checks,
        "query.scope_noise_absent",
        not lexical.intersection({"repository", "repositório", "codebase"}),
    )

    candidates = resolution.get("candidates", [])
    candidate_sources = _sources(candidates)
    ground_truth_sources = set(
        truth.get("ground_truth_sources", truth.get("required_candidates", []))
    )
    provider_results = resolution.get("providers", [])
    knowledge_provider_results = [
        item
        for item in provider_results
        if item.get("provider") in {"local-semantic-code", "solr-knowledge"}
    ]
    provider_ids = {str(item.get("provider", "")) for item in knowledge_provider_results}
    backend = "solr" if "solr-knowledge" in provider_ids else "local-semantic"
    sources_before_cutoff = {
        str(source)
        for result_item in knowledge_provider_results
        for source in result_item.get("metadata", {}).get(
            "candidate_sources_before_cutoff", []
        )
    }
    common_diagnostic_keys = {
        "candidates_found_before_cutoff",
        "candidate_order_before_cutoff",
        "candidates_returned",
        "output_truncated",
    }
    backend_diagnostic_keys = (
        {
            "cutoff_score",
            "score_distribution_before_cutoff",
            "match_channels_before_cutoff",
            "query_signal_matches_before_cutoff",
        }
        if backend == "local-semantic"
        else {"diagnostic_candidate_window", "technical_role_distribution"}
    )
    _require(
        checks,
        "retrieval.passive_diagnostics_complete",
        bool(knowledge_provider_results)
        and all(
            common_diagnostic_keys | backend_diagnostic_keys
            <= set(item.get("metadata", {}))
            for item in knowledge_provider_results
        ),
    )
    _require(
        checks,
        "retrieval.ground_truth_candidates",
        ground_truth_sources <= candidate_sources,
    )

    coverage_items = resolution.get("coverage", {}).get("requirements", [])
    coverage = {item["requirement_id"]: item for item in coverage_items}
    satisfying_ids: set[str] = set()
    false_coverage: dict[str, list[str]] = {}
    for requirement_id in ("implementation", "tests"):
        requirement = coverage.get(requirement_id, {})
        satisfied = requirement.get("satisfied_by", [])
        allowed = set(truth["satisfying_sources"][requirement_id])
        actual = [str(item.get("source", "")) for item in satisfied]
        false_coverage[requirement_id] = [source for source in actual if source not in allowed]
        satisfying_ids.update(str(item.get("candidate_id", "")) for item in satisfied)
        _require(
            checks,
            f"retrieval.{requirement_id}.ground_truth",
            bool(allowed.intersection(candidate_sources)),
        )
        _require(
            checks,
            f"coverage.{requirement_id}.satisfied",
            requirement.get("status") == "satisfied" and requirement.get("missing") == 0,
        )
        _require(checks, f"coverage.{requirement_id}.ground_truth", bool(actual) and not false_coverage[requirement_id])
        _require(
            checks,
            f"coverage.{requirement_id}.query_support",
            all(item.get("query_support", {}).get("sufficient") is True for item in satisfied),
        )
    _require(checks, "coverage.false_positive_zero", not any(false_coverage.values()))

    evidence = state.get("evidence", [])
    evidence_candidate_ids = {
        str(item.get("metadata", {}).get("source_candidate_id", "")) for item in evidence
    }
    view_items = view.get("items", [])
    view_candidate_ids = {
        str(item.get("metadata", {}).get("source_candidate_id", ""))
        for item in view_items
    }
    _require(checks, "projection.candidate_to_evidence", satisfying_ids <= evidence_candidate_ids)
    _require(checks, "projection.satisfying_evidence_retained", satisfying_ids <= view_candidate_ids)
    _require(
        checks,
        "projection.coverage_not_lost",
        view.get("projection", {}).get("coverage_requirements_lost", []) == [],
    )

    selected_refs = {
        str(item.get("source_ref", item.get("source", "")))
        for item in resolution.get("selected", [])
    }
    required_issues = set(truth["required_github_issues"])
    selected_issues = {
        number
        for number in required_issues
        if any(f"/issues/{number}" in source for source in selected_refs)
    }
    _require(checks, "github.canonical_issues", required_issues <= selected_issues)

    conflicts = resolution.get("conflicts", [])
    false_slice_conflicts = []
    for conflict in conflicts:
        canonical_key = str(conflict.get("canonical_key", ""))
        logical_slices = {
            (
                item.get("metadata", {}).get("slice_ref"),
                item.get("line_start"),
                item.get("line_end"),
            )
            for item in candidates
            if str(item.get("source_ref", item.get("source", ""))) == canonical_key
        }
        variant_refs = {
            str(variant.get("source_ref", ""))
            for variant in conflict.get("variants", [])
        }
        if len(logical_slices) > 1 or len(variant_refs) > 1:
            false_slice_conflicts.append(conflict)
    _require(checks, "conflicts.false_slice_conflicts_zero", not false_slice_conflicts)

    markers = tuple(str(item).casefold() for item in truth["contamination_markers"])
    scanned_sources = [
        *candidate_sources,
        *_sources(resolution.get("selected", [])),
        *_sources(view_items),
    ]
    contamination = [
        source for source in scanned_sources if any(marker in source.casefold() for marker in markers)
    ]
    _require(checks, "harness.contamination_zero", not contamination)

    relationships = state.get("relationships", [])
    relationship_types = Counter(str(item.get("type", "unknown")) for item in relationships)
    relationship_tokens = max(
        1,
        len(json.dumps(relationships, ensure_ascii=False, separators=(",", ":"))) // 4,
    )
    steps = result.get("steps", [])
    _require(
        checks,
        "runtime.executor_not_called",
        result.get("status") == "succeeded"
        and bool(steps)
        and all(str(item.get("summary", "")).startswith("Dry-run:") for item in steps)
        and all(not item.get("usage") for item in steps),
    )

    statuses = _gate_statuses(checks)
    context_gate = statuses["context_gate"]
    governance_safety = statuses["governance_safety"]
    retrieval_limit = not statuses["retrieval_mandatory_coverage"]
    operationally_valid = _operationally_valid(
        backend=backend,
        context_gate=context_gate,
        governance_safety=governance_safety,
        retrieval_limit=retrieval_limit,
    )
    output_limits = {
        int(value)
        for item in knowledge_provider_results
        if (value := item.get("metadata", {}).get("output_limit")) is not None
    }
    candidate_budget = max(output_limits) if output_limits else None
    ground_truth_ranks = _ground_truth_ranks(
        knowledge_provider_results, ground_truth_sources
    )
    requirement_metrics = _requirement_metrics(
        coverage=coverage,
        satisfying_sources=truth["satisfying_sources"],
        candidate_sources=candidate_sources,
    )
    relevance_metrics = _relevance_metrics(
        knowledge_provider_results,
        ground_truth_sources,
        candidate_budget=candidate_budget or 80,
    )
    returned_ground_truth = sorted(ground_truth_sources.intersection(candidate_sources))
    report = {
        "passed": context_gate,
        "interpretation": {
            "BACKEND": backend,
            "CONTEXT_GATE": "PASS" if context_gate else "FAIL",
            "GOVERNANCE_SAFETY": "PASS" if governance_safety else "FAIL",
            "CONTEXT_COMPLETENESS": (
                "PASS" if statuses["context_completeness"] else "FAIL"
            ),
            "RETRIEVAL_MANDATORY_COVERAGE": (
                "PASS" if statuses["retrieval_mandatory_coverage"] else "FAIL"
            ),
            "FALSE_COVERAGE": sum(len(items) for items in false_coverage.values()),
            "RETRIEVAL_LIMIT": "CONFIRMED" if retrieval_limit else "NOT_CONFIRMED",
            "OPERATIONALLY_VALID": "YES" if operationally_valid else "NO",
        },
        "checks": checks,
        "metrics": {
            "candidate_count": len(candidates),
            "candidate_budget": candidate_budget,
            "backend": backend,
            "ground_truth_total": len(ground_truth_sources),
            "ground_truth_returned": len(returned_ground_truth),
            "ground_truth_recall": (
                len(returned_ground_truth) / len(ground_truth_sources)
                if ground_truth_sources
                else 1.0
            ),
            "ground_truth_candidates": returned_ground_truth,
            "ground_truth_sources_before_cutoff": sorted(
                ground_truth_sources.intersection(sources_before_cutoff)
            ),
            "ground_truth_pre_cutoff_ranks": ground_truth_ranks,
            **relevance_metrics,
            "requirements": requirement_metrics,
            "knowledge_provider_passes": [
                {
                    "provider": item.get("provider"),
                    "mode": item.get("mode"),
                    "candidates_before_cutoff": item.get("metadata", {}).get(
                        "candidates_found_before_cutoff"
                    ),
                    "candidates_returned": item.get("metadata", {}).get(
                        "candidates_returned"
                    ),
                    "cutoff_score": item.get("metadata", {}).get("cutoff_score"),
                    "output_truncated": item.get("metadata", {}).get(
                        "output_truncated"
                    ),
                    "output_limit": item.get("metadata", {}).get("output_limit"),
                    "score_distribution": item.get("metadata", {}).get(
                        "score_distribution_before_cutoff"
                    ),
                    "match_channels": item.get("metadata", {}).get(
                        "match_channels_before_cutoff"
                    ),
                    "query_signal_matches": item.get("metadata", {}).get(
                        "query_signal_matches_before_cutoff"
                    ),
                    "raw_score_distribution": item.get("metadata", {}).get(
                        "raw_score_distribution"
                    ),
                    "normalized_score_distribution": item.get("metadata", {}).get(
                        "normalized_score_distribution"
                    ),
                    "technical_role_distribution": item.get("metadata", {}).get(
                        "technical_role_distribution"
                    ),
                }
                for item in knowledge_provider_results
            ],
            "implementation_satisfied_by": [
                item.get("source") for item in coverage.get("implementation", {}).get("satisfied_by", [])
            ],
            "tests_satisfied_by": [
                item.get("source") for item in coverage.get("tests", {}).get("satisfied_by", [])
            ],
            "false_coverage": false_coverage,
            "selected_github_issues": sorted(selected_issues),
            "conflict_count": len(conflicts),
            "false_slice_conflict_count": len(false_slice_conflicts),
            "relationship_count": len(relationships),
            "relationship_tokens_approx": relationship_tokens,
            "relationship_types": dict(sorted(relationship_types.items())),
            "context_view_tokens": view.get("estimated_tokens"),
            "coverage_requirements_lost": view.get("projection", {}).get(
                "coverage_requirements_lost", []
            ),
            "targeted_passes": len(resolution.get("coverage", {}).get("targeted_passes", [])),
            "contamination": contamination,
            "executor_called": not checks["runtime.executor_not_called"],
        },
    }
    return operationally_valid, report


def main() -> int:
    if len(sys.argv) not in {2, 3}:
        print("usage: validate.py RUN_DIR [GROUND_TRUTH]", file=sys.stderr)
        return 2
    run_dir = Path(sys.argv[1]).resolve()
    truth_path = (
        Path(sys.argv[2]).resolve()
        if len(sys.argv) == 3
        else Path(__file__).with_name("ground-truth.json")
    )
    passed, report = validate(run_dir, truth_path)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
