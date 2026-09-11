"""Architecture tests for benchmark #120 persisted capture/replay harness."""

from __future__ import annotations

import ast
import copy
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from agentsorch.knowledge.reranking import RerankScore, RerankingExecutionError


ROOT = Path(__file__).resolve().parents[1]
CAPTURE_REPLAY_DIR = ROOT / "benchmarks" / "120" / "capture-replay"
QUALIFICATION_DIR = ROOT / "benchmarks" / "120" / "scorer-qualification"
HARNESS_PATH = CAPTURE_REPLAY_DIR / "harness.py"
REPLAY_PATH = CAPTURE_REPLAY_DIR / "replay.py"
SCORERS_PATH = QUALIFICATION_DIR / "scorers.py"
FIXTURE_PATH = CAPTURE_REPLAY_DIR / "fixtures" / "synthetic-acquisition.json"
MANIFEST_PATH = ROOT / "docs" / "benchmarks" / "benchmark-120-primary-scorer-manifest.json"


def _load_harness() -> ModuleType:
    spec = importlib.util.spec_from_file_location("benchmark_120_capture_replay", HARNESS_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fixture() -> dict[str, object]:
    value = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


def _manifest() -> dict[str, object]:
    value = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    assert isinstance(value, dict)
    return value


class ReverseFrozenScorer:
    """Deterministic scorer matching the frozen BGE identity for structural tests."""

    scorer_id = "bge-reranker-v2-m3"
    scorer_version = "953dc6f"

    def score(self, *, query, candidates, parameters):
        assert query
        assert parameters == (("batch_size", 8), ("max_length", 2048))
        return tuple(
            RerankScore(candidate_id=candidate.candidate_id, score=float(candidate.original_rank))
            for candidate in candidates
        )


class ExplodingFrozenScorer:
    """Scorer that proves replay never silently falls back to R0."""

    scorer_id = "bge-reranker-v2-m3"
    scorer_version = "953dc6f"

    def score(self, *, query, candidates, parameters):
        raise RuntimeError("synthetic scorer failure")


class NeverCalledScorer:
    """Scorer used to prove empty captures do not invoke R1 scoring."""

    scorer_id = "bge-reranker-v2-m3"
    scorer_version = "953dc6f"

    def score(self, *, query, candidates, parameters):
        raise AssertionError("empty capture must not invoke scorer")


def test_capture_replay_produces_valid_pair_from_exact_same_pool() -> None:
    harness = _load_harness()
    capture = harness.capture_snapshot(_fixture(), _manifest())
    r0 = harness.build_r0(capture)
    r1 = harness.run_r1(capture, _manifest(), ReverseFrozenScorer())
    pair = harness.validate_pair(capture, _manifest(), r0, r1)

    assert pair["status"] == "VALID"
    assert pair["candidate_set_fingerprint"] == capture["candidate_set_fingerprint"]
    assert r0["candidate_set_fingerprint"] == r1["candidate_set_fingerprint"]
    assert [candidate["candidate_id"] for candidate in r0["candidates"]] == [
        "candidate-1",
        "candidate-2",
        "candidate-3",
        "candidate-4",
    ]
    assert [candidate["candidate_id"] for candidate in r1["candidates"]] == [
        "candidate-4",
        "candidate-3",
        "candidate-2",
        "candidate-1",
    ]
    assert all(pair["gates"].values())


def test_repeated_r1_replays_have_identical_semantic_fingerprints() -> None:
    harness = _load_harness()
    capture = harness.capture_snapshot(_fixture(), _manifest())

    first = harness.run_r1(capture, _manifest(), ReverseFrozenScorer())
    second = harness.run_r1(capture, _manifest(), ReverseFrozenScorer())

    assert first["input_fingerprint"] == second["input_fingerprint"]
    assert first["output_fingerprint"] == second["output_fingerprint"]
    assert first["semantic_fingerprint"] == second["semantic_fingerprint"]


def test_capture_tampering_is_rejected_before_replay() -> None:
    harness = _load_harness()
    capture = harness.capture_snapshot(_fixture(), _manifest())
    tampered = copy.deepcopy(capture)
    tampered["candidates"][0]["original_score"] = 999.0

    with pytest.raises(harness.CaptureReplayError, match="capture fingerprint"):
        harness.validate_capture(tampered)


def test_ground_truth_like_fields_are_rejected_from_capture_input() -> None:
    harness = _load_harness()
    snapshot = _fixture()
    snapshot["ground_truth"] = {"candidate-1": True}

    with pytest.raises(harness.CaptureReplayError, match="forbidden Ground-Truth"):
        harness.capture_snapshot(snapshot, _manifest())


def test_scorer_failure_is_explicit_and_never_falls_back_to_r0() -> None:
    harness = _load_harness()
    capture = harness.capture_snapshot(_fixture(), _manifest())

    with pytest.raises(RerankingExecutionError, match="scorer execution failed"):
        harness.run_r1(capture, _manifest(), ExplodingFrozenScorer())


def test_empty_capture_is_valid_and_does_not_invoke_scorer() -> None:
    harness = _load_harness()
    snapshot = _fixture()
    snapshot["candidates"] = []
    capture = harness.capture_snapshot(snapshot, _manifest())

    r0 = harness.build_r0(capture)
    r1 = harness.run_r1(capture, _manifest(), NeverCalledScorer())
    pair = harness.validate_pair(capture, _manifest(), r0, r1)

    assert r0["status"] == "NO_CANDIDATES"
    assert r1["status"] == "NOT_APPLICABLE"
    assert r1["scorer_invoked"] is False
    assert pair["status"] == "VALID"


def test_zero_candidate_replay_cli_does_not_require_ml_runtime(tmp_path: Path) -> None:
    harness = _load_harness()
    snapshot = _fixture()
    snapshot["candidates"] = []
    capture = harness.capture_snapshot(snapshot, _manifest())

    capture_path = tmp_path / "capture.json"
    manifest_path = tmp_path / "manifest.json"
    r0_path = tmp_path / "r0.json"
    r1_path = tmp_path / "r1.json"
    pair_path = tmp_path / "pair.json"
    harness.write_json(capture_path, capture)
    harness.write_json(manifest_path, _manifest())

    completed = subprocess.run(
        [
            sys.executable,
            str(REPLAY_PATH),
            "--capture",
            str(capture_path),
            "--manifest",
            str(manifest_path),
            "--r0-output",
            str(r0_path),
            "--r1-output",
            str(r1_path),
            "--pair-output",
            str(pair_path),
            "--device",
            "cpu",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    assert completed.stdout.strip() == "VALID"
    r1 = json.loads(r1_path.read_text(encoding="utf-8"))
    assert r1["status"] == "NOT_APPLICABLE"
    assert r1["scorer_invoked"] is False


def test_capture_rejects_candidate_pool_larger_than_frozen_budget() -> None:
    harness = _load_harness()
    snapshot = _fixture()
    acquisition = snapshot["acquisition"]
    assert isinstance(acquisition, dict)
    acquisition["candidate_budget"] = 2

    with pytest.raises(harness.CaptureReplayError, match="exceeds candidate_budget"):
        harness.capture_snapshot(snapshot, _manifest())


def test_manifest_drift_is_rejected_before_scoring() -> None:
    harness = _load_harness()
    manifest = _manifest()
    selected = manifest["selected_scorer"]
    assert isinstance(selected, dict)
    selected["scorer_version"] = "drifted"
    capture_manifest = _manifest()
    capture = harness.capture_snapshot(_fixture(), capture_manifest)

    with pytest.raises(harness.CaptureReplayError, match="capture scorer version differs"):
        harness.run_r1(capture, manifest, ReverseFrozenScorer())


def test_replay_harness_and_frozen_adapter_have_no_acquisition_imports() -> None:
    forbidden_prefixes = (
        "agentsorch.knowledge.search",
        "agentsorch.knowledge.repository",
        "agentsorch.knowledge.solr",
        "agentsorch.knowledge.opensearch",
        "agentsorch.knowledge.qdrant",
    )
    for path in (HARNESS_PATH, REPLAY_PATH, SCORERS_PATH):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        imports: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append(node.module)
        assert not any(
            imported.startswith(prefix)
            for imported in imports
            for prefix in forbidden_prefixes
        )


def test_r0_preserves_original_candidate_evidence_exactly() -> None:
    harness = _load_harness()
    capture = harness.capture_snapshot(_fixture(), _manifest())
    r0 = harness.build_r0(capture)

    assert r0["candidates"] == capture["candidates"]
    assert r0["scorer_invoked"] is False


def test_structural_smoke_persists_valid_pair(tmp_path: Path) -> None:
    smoke = CAPTURE_REPLAY_DIR / "structural_smoke.py"
    completed = subprocess.run(
        [sys.executable, str(smoke), "--output-dir", str(tmp_path)],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    )

    assert completed.stdout.strip() == "VALID"
    pair = json.loads((tmp_path / "pair-validity.json").read_text(encoding="utf-8"))
    first = json.loads((tmp_path / "r1.json").read_text(encoding="utf-8"))
    second = json.loads((tmp_path / "r1-replay-2.json").read_text(encoding="utf-8"))
    assert pair["status"] == "VALID"
    assert first["output_fingerprint"] == second["output_fingerprint"]
    assert first["semantic_fingerprint"] == second["semantic_fingerprint"]


def test_pair_validation_recomputes_r1_integrity() -> None:
    harness = _load_harness()
    capture = harness.capture_snapshot(_fixture(), _manifest())
    r0 = harness.build_r0(capture)
    r1 = harness.run_r1(capture, _manifest(), ReverseFrozenScorer())
    tampered = copy.deepcopy(r1)
    tampered["candidates"][0]["reranked_rank"] = 99

    pair = harness.validate_pair(capture, _manifest(), r0, tampered)

    assert pair["status"] == "INVALID"
    assert pair["gates"]["V0_r1_integrity"] is False


def test_pair_validation_recomputes_r0_integrity() -> None:
    harness = _load_harness()
    capture = harness.capture_snapshot(_fixture(), _manifest())
    r0 = harness.build_r0(capture)
    r1 = harness.run_r1(capture, _manifest(), ReverseFrozenScorer())
    tampered = copy.deepcopy(r0)
    tampered["scorer_invoked"] = True

    pair = harness.validate_pair(capture, _manifest(), tampered, r1)

    assert pair["status"] == "INVALID"
    assert pair["gates"]["V0_r0_integrity"] is False
