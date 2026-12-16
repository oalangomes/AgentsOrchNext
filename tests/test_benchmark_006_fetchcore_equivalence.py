from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]
HARNESS_PATH = ROOT / "benchmarks" / "006" / "native" / "harness.py"


def _load_harness(monkeypatch: pytest.MonkeyPatch):
    spec = importlib.util.spec_from_file_location("benchmark006_native_harness", HARNESS_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    return module


def _config(tmp_path: Path) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "context_providers": {
                    "solr-knowledge": {
                        "adapter": "knowledge-search",
                        "settings": {
                            "backend": "solr",
                            "backend_settings": {"projection_version": "3"},
                        },
                    }
                }
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    return path


def test_fetchcore_selector_changes_only_backend_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness = _load_harness(monkeypatch)
    path = _config(tmp_path)
    before = yaml.safe_load(path.read_text(encoding="utf-8"))

    harness.configure_retrieval_implementation(path, implementation="fetchcore")

    after = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert after["context_providers"]["solr-knowledge"]["settings"]["backend"] == "fetchcore-solr"

    expected = before
    expected["context_providers"]["solr-knowledge"]["settings"]["backend"] = "fetchcore-solr"
    assert after == expected


def test_internal_selector_preserves_internal_backend(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness = _load_harness(monkeypatch)
    path = _config(tmp_path)

    harness.configure_retrieval_implementation(path, implementation="internal")

    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert payload["context_providers"]["solr-knowledge"]["settings"]["backend"] == "solr"


def test_invalid_selector_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness = _load_harness(monkeypatch)
    path = _config(tmp_path)
    before = path.read_bytes()

    with pytest.raises(ValueError, match="BENCHMARK_IMPLEMENTATION"):
        harness.configure_retrieval_implementation(path, implementation="other")
    assert path.read_bytes() == before
