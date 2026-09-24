from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from agentsorch.knowledge.search import SearchIntent, SearchScope


def _load(name: str, relative: str):
    path = Path(__file__).resolve().parents[1] / "benchmarks" / "007" / relative
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


NORMALIZE = _load(
    "benchmark007_codebase_memory_normalize",
    "codebase_memory_normalize.py",
)
CLIENT = _load(
    "benchmark007_codebase_memory_mcp_client",
    "codebase_memory_mcp_client.py",
)


def test_cbm_normalization_deduplicates_nodes_before_k(tmp_path: Path) -> None:
    service_ref = (
        "src/modules/medicationUsage/services/medicationUsageHistoryService.js"
    )
    test_ref = (
        "src/modules/medicationUsage/tests/medicationUsageHistoryService.test.js"
    )
    service = tmp_path / service_ref
    test_file = tmp_path / test_ref
    service.parent.mkdir(parents=True)
    test_file.parent.mkdir(parents=True)
    service.write_text(
        "export class MedicationUsageHistoryService {\n"
        "  getUsageHistory() { return []; }\n"
        "}\n",
        encoding="utf-8",
    )
    test_file.write_text(
        "describe('getUsageHistory', () => {\n"
        "  it('returns history', () => {});\n"
        "});\n",
        encoding="utf-8",
    )
    scope = SearchScope(
        workspace=tmp_path,
        revision="74ce3244956a65baed61f1dae6f498cb2be4f3b7",
        repository="oalangomes/NeuroTrack_MS",
        knowledge_types=("code", "tests"),
        max_results=80,
    )
    payload = {
        "groups": [],
        "semantic": {
            "cols": ["qn", "label", "file", "score"],
            "rows": [
                [
                    "MedicationUsageHistoryService.getUsageHistory",
                    "Method",
                    service_ref,
                    0.91,
                ],
                ["MedicationUsageHistoryService", "Class", service_ref, 0.80],
                ["tests.getUsageHistory", "Function", test_ref, 0.75],
            ],
        },
    }

    results, stats = NORMALIZE.normalize_search_payload(
        payload,
        intent=SearchIntent(
            exact_terms=("getUsageHistory",),
            semantic_terms=("medication history",),
        ),
        scope=scope,
        raw_limit=320,
    )

    assert [item.source_ref for item in results] == [service_ref, test_ref]
    assert results[0].capabilities == ("implementation",)
    assert results[0].capability_sources == {
        "implementation": "provider_classification"
    }
    assert results[1].knowledge_type == "tests"
    assert stats["raw_nodes_observed"] == 3
    assert stats["duplicate_nodes_collapsed"] == 1
    assert stats["normalized_sources_before_cutoff"] == 2


def test_cbm_normalization_rejects_unsafe_sources(tmp_path: Path) -> None:
    scope = SearchScope(
        workspace=tmp_path,
        revision=None,
        repository="repo",
        knowledge_types=("code",),
        max_results=80,
    )
    payload = {
        "results": [
            {
                "id": 1,
                "label": "Function",
                "name": "bad",
                "file_path": "/etc/passwd",
                "score": 1.0,
            },
            {
                "id": 2,
                "label": "Function",
                "name": "bad2",
                "file_path": "../secret.py",
                "score": 0.9,
            },
        ]
    }

    results, stats = NORMALIZE.normalize_search_payload(
        payload,
        intent=SearchIntent(exact_terms=("history",)),
        scope=scope,
        raw_limit=320,
    )

    assert results == ()
    assert stats["raw_nodes_without_source"] == 2


def test_search_arguments_use_json_semantic_only() -> None:
    arguments = NORMALIZE._search_arguments(
        SearchIntent(
            exact_terms=("getUsageHistory", "MedicationUsageHistoryService"),
            semantic_terms=("medication history",),
        ),
        project="neurotrack",
        raw_limit=320,
    )

    assert arguments["project"] == "neurotrack"
    assert arguments["limit"] == 320
    assert arguments["semantic_limit"] == 320
    assert arguments["semantic_query"] == [
        "medication history",
        "getUsageHistory",
        "MedicationUsageHistoryService",
    ]
    assert arguments["format"] == "json"
    assert "name_pattern" not in arguments


def test_tool_payload_prefers_structured_content() -> None:
    payload = CLIENT._tool_payload(
        {
            "structuredContent": {"project": "neurotrack", "nodes": 12},
            "content": [{"type": "text", "text": '{"project":"wrong"}'}],
        }
    )
    assert payload == {"project": "neurotrack", "nodes": 12}


def test_repository_source_uses_structural_search_graph(tmp_path: Path) -> None:
    source_ref = (
        "src/modules/medicationUsage/controllers/medicationUsageController.js"
    )
    source = tmp_path / source_ref
    source.parent.mkdir(parents=True)
    source.write_text(
        "export const getMedicationHistory = async () => [];\n",
        encoding="utf-8",
    )
    scope = SearchScope(
        workspace=tmp_path,
        revision="74ce3244956a65baed61f1dae6f498cb2be4f3b7",
        repository="oalangomes/NeuroTrack_MS",
        knowledge_types=("code",),
        max_results=80,
        mode="repository_source",
        repository_paths=(source_ref,),
    )
    payload = {
        "cols": ["name", "label", "lines", "in", "out"],
        "groups": [
            {
                "qn_prefix": "src.modules.medicationUsage.controllers",
                "file": source_ref,
                "rows": [["getMedicationHistory", "Function", "1-1", 1, 2]],
            }
        ],
    }

    results, _stats = NORMALIZE.normalize_search_payload(
        payload,
        intent=SearchIntent(exact_terms=("getMedicationHistory",)),
        scope=scope,
        raw_limit=320,
    )
    arguments = NORMALIZE.search_argument_set(
        SearchIntent(exact_terms=("ignored-for-exact-source",)),
        scope=scope,
        project="repo-project",
        raw_limit=320,
    )

    assert results[0].source_ref == source_ref
    assert results[0].score == 1.0
    assert results[0].metadata["alignment_score_source"] == "repository_source_exact"
    assert results[0].line_start == 1
    assert results[0].line_end == 1
    assert arguments == [
        {
            "project": "repo-project",
            "file_pattern": source_ref,
            "limit": 1,
            "semantic_limit": 0,
            "format": "json",
        }
    ]
    assert "semantic_query" not in arguments[0]


def test_benchmark007_validator_loads_benchmark006_validator_by_path() -> None:
    module = _load(
        "benchmark007_validate_module",
        "validate.py",
    )

    loaded_path = Path(module.benchmark006_validate.__file__).resolve()
    expected_path = (
        Path(__file__).resolve().parents[1]
        / "benchmarks"
        / "006"
        / "native"
        / "validate.py"
    ).resolve()

    assert loaded_path == expected_path
    assert module.benchmark006_validate.validate is not module.validate


def test_bm25_arm_uses_same_planner_signals_without_semantic_query() -> None:
    scope = SearchScope(
        workspace=Path("."),
        revision=None,
        repository="repo",
        knowledge_types=("code", "tests"),
        max_results=80,
    )
    intent = SearchIntent(
        exact_terms=("get_medication_history",),
        semantic_terms=("existing services", "medication history"),
    )

    arguments = NORMALIZE.search_argument_set(
        intent,
        scope=scope,
        project="repo-project",
        raw_limit=320,
        arm="bm25",
    )

    assert arguments == [
        {
            "project": "repo-project",
            "query": "existing services medication history get_medication_history",
            "limit": 320,
            "max_output_tokens": 20000,
            "format": "json",
        }
    ]
    assert "semantic_query" not in arguments[0]


def test_trace_seed_uses_same_broad_bm25_query_as_search_arm() -> None:
    arguments = NORMALIZE.trace_seed_arguments(
        SearchIntent(
            exact_terms=("get_medication_history",),
            semantic_terms=("existing services",),
        ),
        project="repo-project",
        limit=80,
    )

    assert arguments == {
        "project": "repo-project",
        "query": "existing services get_medication_history",
        "limit": 80,
        "max_output_tokens": 20000,
        "format": "json",
    }


def test_trace_seed_selection_prioritizes_normalized_exact_identifier() -> None:
    payload = {
        "cols": ["qn", "label", "file", "score"],
        "rows": [
            ["repo.unrelated.First", "Function", "src/first.js", 1.0],
            [
                "repo.services.getMedicationHistory",
                "Function",
                "src/history.js",
                0.5,
            ],
            ["repo.unrelated.Second", "Function", "src/second.js", 0.4],
        ],
    }

    seeds = NORMALIZE.seed_qualified_names(
        payload,
        intent=SearchIntent(exact_terms=("get_medication_history",)),
        limit=2,
    )

    assert seeds == (
        "repo.services.getMedicationHistory",
        "repo.unrelated.First",
    )



def test_trace_seed_selection_handles_conceptual_identifier_tokens() -> None:
    payload = {
        "cols": ["qn", "label", "file", "rank"],
        "rows": [
            ["repo.misc.unrelated", "Function", "src/misc.js", -20.0],
            [
                "medicationUsageController.getUsageHistory",
                "Function",
                "src/modules/medicationUsage/controllers/medicationUsageController.js",
                -10.0,
            ],
            [
                "medicationUsageHistoryService.listMedicationUsages",
                "Function",
                "src/modules/medicationUsage/services/medicationUsageHistoryService.js",
                -5.0,
            ],
        ],
    }

    seeds = NORMALIZE.seed_qualified_names(
        payload,
        intent=SearchIntent(exact_terms=("get_medication_history",)),
        limit=2,
    )

    assert seeds == (
        "medicationUsageController.getUsageHistory",
        "medicationUsageHistoryService.listMedicationUsages",
    )

def test_trace_json_extracts_unique_qualified_names() -> None:
    payload = {
        "callees": {
            "cols": ["name", "hop", "test"],
            "groups": [
                {
                    "qn_prefix": "src.services.HistoryService",
                    "rows": [
                        ["loadHistory", 1, False],
                        ["loadHistory", 1, False],
                    ],
                }
            ],
        },
        "callers": {
            "cols": ["name", "hop", "test"],
            "groups": [
                {
                    "qn_prefix": "src.controllers.HistoryController",
                    "rows": [["getHistory", 1, False]],
                },
                {
                    "qn_prefix": "src.tests.HistoryServiceTest",
                    "rows": [["returnsHistory", 2, True]],
                },
            ],
        },
    }

    assert NORMALIZE.qualified_names_from_trace_payload(payload) == (
        "src.services.HistoryService.loadHistory",
        "src.controllers.HistoryController.getHistory",
        "src.tests.HistoryServiceTest.returnsHistory",
    )


def test_trace_resolution_builds_bounded_exact_qn_regex() -> None:
    arguments = NORMALIZE.trace_resolution_arguments(
        (
            "src.services.HistoryService.loadHistory",
            "src.controllers.HistoryController.getHistory",
        ),
        project="repo-project",
        limit=80,
    )

    assert arguments is not None
    assert arguments["project"] == "repo-project"
    assert arguments["limit"] == 80
    assert arguments["semantic_limit"] == 0
    assert arguments["format"] == "json"
    assert arguments["qn_pattern"].startswith("^(?:")
    assert "HistoryService" in arguments["qn_pattern"]
    assert "HistoryController" in arguments["qn_pattern"]


def test_semantic_tokens_match_cbm_native_identifier_tokenization() -> None:
    tokens = NORMALIZE.semantic_atomic_tokens(
        SearchIntent(
            exact_terms=("get_medication_history", "MedicationUsageHistoryService"),
            semantic_terms=("existing services",),
        )
    )

    assert tokens == (
        "get",
        "medication",
        "history",
        "usage",
        "service",
    )


def test_semantic_token_arm_uses_only_atomic_keywords() -> None:
    scope = SearchScope(
        workspace=Path("."),
        revision=None,
        repository="repo",
        knowledge_types=("code",),
        max_results=80,
    )
    arguments = NORMALIZE.search_argument_set(
        SearchIntent(
            exact_terms=("get_medication_history",),
            semantic_terms=("existing services",),
        ),
        scope=scope,
        project="repo-project",
        raw_limit=320,
        arm="semantic_tokens",
    )

    assert arguments == [
        {
            "project": "repo-project",
            "limit": 320,
            "semantic_limit": 320,
            "max_output_tokens": 20000,
            "format": "json",
            "semantic_query": [
                "get",
                "medication",
                "history",
            ],
        }
    ]
    assert all(" " not in token for token in arguments[0]["semantic_query"])


def test_semantic_rrf_arm_issues_one_native_query_per_atomic_token() -> None:
    scope = SearchScope(
        workspace=Path("."),
        revision=None,
        repository="repo",
        knowledge_types=("code",),
        max_results=80,
    )
    arguments = NORMALIZE.search_argument_set(
        SearchIntent(exact_terms=("get_medication_history",)),
        scope=scope,
        project="repo-project",
        raw_limit=80,
        arm="semantic_rrf",
    )

    assert [item["semantic_query"] for item in arguments] == [
        ["get"],
        ["medication"],
        ["history"],
    ]
    assert all(item["semantic_limit"] == 80 for item in arguments)
    assert all(item["max_output_tokens"] == 20000 for item in arguments)


def test_semantic_rrf_fusion_rewards_cross_query_recurrence() -> None:
    service = {
        "qn": "repo.HistoryService.getMedicationHistory",
        "label": "Function",
        "file": "src/historyService.js",
        "score": 0.7,
    }
    controller = {
        "qn": "repo.HistoryController.getMedicationHistory",
        "label": "Function",
        "file": "src/historyController.js",
        "score": 0.9,
    }
    unrelated = {
        "qn": "repo.Other.run",
        "label": "Function",
        "file": "src/other.js",
        "score": 0.95,
    }

    fused = NORMALIZE.rrf_fuse_search_payloads(
        [
            {"semantic": {"cols": ["qn", "label", "file", "score"], "rows": [
                [service["qn"], service["label"], service["file"], service["score"]],
                [unrelated["qn"], unrelated["label"], unrelated["file"], unrelated["score"]],
            ]}},
            {"semantic": {"cols": ["qn", "label", "file", "score"], "rows": [
                [controller["qn"], controller["label"], controller["file"], controller["score"]],
                [service["qn"], service["label"], service["file"], 0.6],
            ]}},
        ]
    )

    rows = fused["rows"]
    assert rows[0]["file"] == "src/historyService.js"
    assert rows[0]["rrf_rank"] == 1
    assert rows[0]["score"] == 1.0
    assert rows[0]["native_score"] == 0.7


def test_cbm_structural_alignment_is_separate_from_provider_score(tmp_path: Path) -> None:
    source_ref = (
        "src/modules/medicationUsage/services/medicationUsageHistoryService.js"
    )
    source = tmp_path / source_ref
    source.parent.mkdir(parents=True)
    source.write_text("export const listMedicationUsages = async () => [];\n", encoding="utf-8")
    scope = SearchScope(
        workspace=tmp_path,
        revision=None,
        repository="repo",
        knowledge_types=("code",),
        max_results=80,
    )
    payload = {
        "cols": ["qn", "label", "file", "score"],
        "rows": [
            [
                "medicationUsageHistoryService.listMedicationUsages",
                "Function",
                source_ref,
                0.10,
            ]
        ],
    }

    results, _stats = NORMALIZE.normalize_search_payload(
        payload,
        intent=SearchIntent(exact_terms=("get_medication_history",)),
        scope=scope,
        raw_limit=80,
        alignment_policy="intent_token_overlap",
    )

    assert results[0].score == 0.10
    assert results[0].query_alignment_score == 2 / 3
    assert results[0].metadata["provider_score_source"] == "cbm_score_clamped"
    assert results[0].metadata["alignment_score_source"] == "intent_token_overlap"


def test_semantic_cosine_normalization_preserves_native_score() -> None:
    payload = {
        "semantic": {
            "cols": ["qn", "label", "file", "score"],
            "rows": [
                ["repo.A", "Function", "src/a.py", -0.5],
                ["repo.B", "Function", "src/b.py", 0.5],
            ],
        }
    }

    normalized = NORMALIZE.normalize_semantic_cosine_payload(payload)
    rows = normalized["rows"]

    assert rows[0]["native_score"] == -0.5
    assert rows[0]["score"] == 0.25
    assert rows[1]["native_score"] == 0.5
    assert rows[1]["score"] == 0.75
