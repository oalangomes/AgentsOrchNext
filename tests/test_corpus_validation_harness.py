from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from agentsorch.knowledge.backends import solr_projection
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer


def _load_script(name: str) -> ModuleType:
    path = Path(__file__).resolve().parents[1] / "scripts" / "part10_local_validation"
    spec = importlib.util.spec_from_file_location(name, path / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


capture = _load_script("capture_solr")
finalize = _load_script("finalize_corpus")


def _snapshot() -> dict[str, Any]:
    version = solr_projection.SOLR_PROJECTION_VERSION
    return {
        "snapshot_status": "ready",
        "snapshot_revision": "rev-a",
        "projection_version": version,
        "projection_fingerprint": solr_projection.projection_contract_fingerprint(version),
        "document_count": 1,
        "canonical_payload": json.dumps({"indexing_fingerprint": "canonical-contract"}),
    }


@pytest.fixture
def projected_record(tmp_path: Path) -> dict[str, Any]:
    source = tmp_path / "source"
    source.mkdir()
    (source / "neutral.py").write_text("def neutral_value():\n    return 1\n", encoding="utf-8")
    result = RepositoryIndexer(
        RepositoryIndexConfig(repository="example/current", revision="rev-a")
    ).index(source)
    assert len(result.documents) == 1
    return solr_projection.SolrProjectionCompiler().compile(result.documents[0]).to_solr()


def _run_capture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    snapshots: dict[str, dict[str, Any] | None],
    exit_codes: dict[str, int],
    records: dict[str, list[dict[str, Any]]],
) -> tuple[Path, list[str]]:
    inventory = tmp_path / "inventory.json"
    inventory.write_text(
        json.dumps(
            {
                "repositories": [
                    {
                        "repository": repository,
                        "collection": "neutral-knowledge",
                        "revision": "rev-a",
                    }
                    for repository in snapshots
                ]
            }
        ),
        encoding="utf-8",
    )
    results = tmp_path / "rebuild-results.tsv"
    results.write_text(
        "repository\texit_code\n"
        + "".join(f"{repository}\t{exit_code}\n" for repository, exit_code in exit_codes.items()),
        encoding="utf-8",
    )
    out = tmp_path / "captured"
    knowledge_reads: list[str] = []

    def request_json(
        base: str,
        collection: str,
        params: list[tuple[str, str]],
    ) -> dict[str, Any]:
        assert base == "http://fixture.invalid/solr"
        assert collection == "neutral-knowledge"
        filters = [value for key, value in params if key == "fq"]
        prefix = "{!term f=repository}"
        repository = next(
            value.removeprefix(prefix) for value in filters if value.startswith(prefix)
        )
        if "record_kind:snapshot" in filters:
            snapshot = snapshots[repository]
            docs = [copy.deepcopy(snapshot)] if snapshot is not None else []
        else:
            assert "record_kind:knowledge" in filters
            knowledge_reads.append(repository)
            docs = copy.deepcopy(records.get(repository, []))
        # Model Solr's field selection, not just the query string: omitting the
        # fingerprint from fl must make an otherwise valid capture fail.
        fields = dict(params)["fl"]
        if fields != "*":
            docs = [
                {key: value for key, value in doc.items() if key in fields.split(",")}
                for doc in docs
            ]
        return {"response": {"numFound": len(docs), "docs": docs}}

    monkeypatch.setattr(capture, "request_json", request_json)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "capture_solr",
            "--solr",
            "http://fixture.invalid/solr",
            "--inventory",
            str(inventory),
            "--rebuild-results",
            str(results),
            "--out",
            str(out),
        ],
    )
    capture.main()
    return out, knowledge_reads


def _run_finalize(
    out: Path,
    monkeypatch: pytest.MonkeyPatch,
    materializations: dict[str, str],
) -> tuple[dict[str, Any], dict[str, Any]]:
    catalog = out / "catalog.json"
    materialization = out / "materialization.json"
    catalog.write_text(
        json.dumps(
            {"repositories": [{"repository": repository} for repository in materializations]}
        ),
        encoding="utf-8",
    )
    materialization.write_text(
        json.dumps(
            {
                "repositories": [
                    {"repository": repository, "materialization_state": state}
                    for repository, state in materializations.items()
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "finalize_corpus",
            "--catalog",
            str(catalog),
            "--materialization",
            str(materialization),
            "--out",
            str(out),
        ],
    )
    finalize.main()
    return (
        json.loads((out / "corpus-summary.json").read_text(encoding="utf-8")),
        json.loads((out / "quality-findings.json").read_text(encoding="utf-8")),
    )


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        (None, None, None),
        ("projection_version", "incompatible-version", "snapshot_projection_version_mismatch"),
        ("projection_version", None, "snapshot_projection_version_mismatch"),
        ("projection_fingerprint", None, "snapshot_projection_fingerprint_mismatch"),
        (
            "projection_fingerprint",
            "incompatible-fingerprint",
            "snapshot_projection_fingerprint_mismatch",
        ),
        ("snapshot_status", "building", "snapshot_not_ready"),
        ("snapshot_revision", "other-revision", "snapshot_revision_mismatch"),
    ],
)
def test_snapshot_requires_runtime_projection_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    projected_record: dict[str, Any],
    field: str | None,
    value: str | None,
    reason: str | None,
) -> None:
    snapshot = _snapshot()
    if field is not None:
        if value is None:
            snapshot.pop(field)
        else:
            snapshot[field] = value
    original = copy.deepcopy(snapshot)
    out, reads = _run_capture(
        tmp_path,
        monkeypatch,
        {"example/current": snapshot},
        {"example/current": 0},
        {"example/current": [projected_record]},
    )
    summaries, quality = _run_finalize(out, monkeypatch, {"example/current": "LOCAL_REUSED"})
    assert snapshot == original
    assert quality["final_gate_ready"] is (reason is None)
    assert quality["current_invalid_snapshot_count"] == int(reason is not None)
    if reason is None:
        assert summaries["example/current"]["validation_state"] == "CURRENT_RUN_VALIDATED"
        assert summaries["example/current"]["violations"] == {}
        assert reads == ["example/current"]
        samples = json.loads((out / "representative-samples.json").read_text(encoding="utf-8"))
        assert samples[0]["projection_fingerprint"] == projected_record["projection_fingerprint"]
    else:
        assert summaries["example/current"]["validation_state"] == "CURRENT_RUN_INVALID_SNAPSHOT"
        assert summaries["example/current"]["documents"] == 0
        assert quality["objective_findings"][0]["reasons"] == [reason]
        assert reads == []


def test_projection_expectations_follow_runtime_not_a_numeric_pin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    predecessor = _snapshot()
    future_version = f"{solr_projection.SOLR_PROJECTION_VERSION}-future-contract"
    monkeypatch.setattr(solr_projection, "SOLR_PROJECTION_VERSION", future_version)
    assert capture.projection_mismatches(predecessor) == [
        "projection_version",
        "projection_fingerprint",
    ]
    assert capture.projection_mismatches(_snapshot()) == []
    # A contract revision can also change without changing the public version.
    monkeypatch.setattr(
        solr_projection, "projection_contract_fingerprint", lambda version: "new-fp"
    )
    assert capture.projection_mismatches(
        {
            **predecessor,
            "projection_version": future_version,
        }
    ) == ["projection_fingerprint"]
    assert capture.projection_mismatches(_snapshot()) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"projection_version": "incompatible-version"},
        {"projection_version": None},
        {"projection_fingerprint": None},
        {"projection_fingerprint": "incompatible-fingerprint"},
        {"projection_version": "incompatible-version", "projection_fingerprint": None},
    ],
)
def test_incompatible_knowledge_projection_is_a_blocking_violation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    projected_record: dict[str, Any],
    changes: dict[str, str | None],
) -> None:
    for field, value in changes.items():
        if value is None:
            projected_record.pop(field)
        else:
            projected_record[field] = value
    before = copy.deepcopy(projected_record)
    out, reads = _run_capture(
        tmp_path,
        monkeypatch,
        {"example/current": _snapshot()},
        {"example/current": 0},
        {"example/current": [projected_record]},
    )
    summaries, quality = _run_finalize(out, monkeypatch, {"example/current": "LOCAL_REUSED"})
    assert reads == ["example/current"]
    assert projected_record == before  # capture must not mutate canonical payload or source record
    assert summaries["example/current"]["validation_state"] == "CURRENT_RUN_VALIDATED"
    assert summaries["example/current"]["violations"] == {
        f"unexpected_{field}": 1 for field in changes
    }
    assert quality["objective_findings"] == [
        {
            "repository": "example/current",
            "document_id": projected_record["id"],
            "path": "neutral.py",
            "finding": "incompatible_knowledge_projection",
            "fields": list(changes),
        }
    ]
    assert quality["final_gate_ready"] is False
    assert quality["unexpected_rebuild_failure_count"] == 0
    assert quality["current_invalid_snapshot_count"] == 0


@pytest.mark.parametrize("has_predecessor", [False, True])
@pytest.mark.parametrize("unexpected_failures", [False, True])
def test_current_stale_safety_empty_and_failure_accounting_is_preserved(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    projected_record: dict[str, Any],
    has_predecessor: bool,
    unexpected_failures: bool,
) -> None:
    stale = _snapshot()
    stale.update(projection_version="historical-contract", document_count=7)
    stale.pop("projection_fingerprint")
    snapshots = {
        "example/current": _snapshot(),
        "example/safety": stale if has_predecessor else None,
    }
    exits = {"example/current": 0, "example/safety": 1}
    materializations = {
        "example/current": "LOCAL_REUSED",
        "example/safety": "LOCAL_REUSED",
        "example/empty": "EMPTY_NO_CORPUS",
    }
    expected = {
        "example/current": "CURRENT_RUN_VALIDATED",
        "example/safety": "EXPECTED_SAFETY_REJECTION",
        "example/empty": "EMPTY_NO_CORPUS",
    }
    if unexpected_failures:
        snapshots.update({"example/stale": stale, "example/failed": None, "example/missing": None})
        exits.update({"example/stale": 1, "example/failed": 1, "example/missing": 0})
        materializations.update(
            {
                "example/stale": "LOCAL_REUSED",
                "example/failed": "LOCAL_REUSED",
                "example/missing": "LOCAL_REUSED",
                "example/unavailable": "MATERIALIZATION_FAILED",
            }
        )
        expected.update(
            {
                "example/stale": "REBUILD_FAILED_STALE_SNAPSHOT",
                "example/failed": "REBUILD_FAILED_NO_SNAPSHOT",
                "example/missing": "CURRENT_RUN_INVALID_SNAPSHOT",
                "example/unavailable": "MATERIALIZATION_FAILED",
            }
        )
    out, reads = _run_capture(
        tmp_path,
        monkeypatch,
        snapshots,
        exits,
        {"example/current": [projected_record]},
    )
    logs = out / "logs" / "rebuild"
    logs.mkdir(parents=True)
    (logs / "example_safety.json").write_text(
        "unsafe_snapshot metadata="
        + json.dumps(
            {
                "blockers": ["scan_incomplete"],
                "removal_detection_complete": False,
                "scan_traversal_complete": False,
            }
        ),
        encoding="utf-8",
    )
    summaries, quality = _run_finalize(out, monkeypatch, materializations)
    assert {repo: item["validation_state"] for repo, item in summaries.items()} == expected
    assert reads == ["example/current"]
    assert quality["current_validated_repository_count"] == 1
    assert quality["current_invalid_snapshot_count"] == int(unexpected_failures)
    assert quality["unexpected_rebuild_failure_count"] == (2 if unexpected_failures else 0)
    assert quality["expected_safety_rejection_count"] == 1
    assert quality["empty_repository_count"] == 1
    assert quality["materialization_failure_count"] == int(unexpected_failures)
    assert quality["final_gate_ready"] is (not unexpected_failures)
    assert sum(item["documents"] for item in summaries.values()) == 1
    assert summaries["example/safety"]["stale_snapshot_documents"] == (7 if has_predecessor else 0)
    if unexpected_failures:
        assert summaries["example/stale"]["stale_snapshot_fingerprint"] == "canonical-contract"
        assert quality["objective_findings"] == [
            {
                "repository": "example/missing",
                "finding": "current_run_snapshot_invalid",
                "reasons": ["successful_rebuild_without_snapshot"],
            }
        ]


@pytest.mark.parametrize(
    "changes",
    [
        {"blockers": []},
        {"removal_detection_complete": True},
        {"scan_traversal_complete": True},
    ],
)
def test_safety_rejection_still_requires_typed_incomplete_observation(
    tmp_path: Path,
    changes: dict[str, Any],
) -> None:
    log = tmp_path / "rebuild.json"
    metadata = {
        "blockers": ["scan_incomplete"],
        "removal_detection_complete": False,
        "scan_traversal_complete": False,
        **changes,
    }
    log.write_text("unsafe_snapshot metadata=" + json.dumps(metadata), encoding="utf-8")
    assert finalize.safety_rejection(log) is None
