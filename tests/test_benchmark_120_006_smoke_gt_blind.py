from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SMOKE_ROOT = ROOT / "benchmarks" / "120" / "006-smoke"


def test_execution_only_smoke_never_invokes_native_quality_phase() -> None:
    sources = "\n".join(
        (SMOKE_ROOT / name).read_text(encoding="utf-8")
        for name in (
            "acquire-solr-lexical.sh",
            "run-smoke.sh",
            "exporter.py",
            "export_snapshot.py",
            "validate_smoke.py",
        )
    )
    assert "ground-truth.json" not in sources
    assert "native/validate.py" not in sources
    assert "run-solr-lexical.sh" not in sources
    assert '"$NATIVE_ROOT/run.py"' in sources
