"""Negative import-boundary proofs for FetchCore serving and legacy ingestion."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _run_fresh_python(code: str) -> None:
    """Evaluate import isolation in a fresh process, independent of pytest imports."""
    source = str(Path(__file__).resolve().parents[1] / "src")
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join(
            value for value in (source, os.environ.get("PYTHONPATH", "")) if value
        ),
    }
    result = subprocess.run(
        [sys.executable, "-c", code],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr


def test_fetchcore_serving_lookup_does_not_load_in_tree_ingestion_or_reranking() -> None:
    """The consumer backend registry must not initialize duplicate engines."""
    _run_fresh_python(
        """
import sys
from agentsorch.knowledge.search import get_knowledge_search_backend

backend = get_knowledge_search_backend("fetchcore-solr")
assert backend.backend_id == "fetchcore-solr"

for forbidden in (
    "agentsorch.knowledge.ingestion",
    "agentsorch.knowledge.reranking",
    "agentsorch.knowledge.reranking_query",
    "agentsorch.knowledge.reranking_runtime",
    "agentsorch.knowledge.backends.solr",
    "fetchcore",
):
    assert forbidden not in sys.modules, forbidden
"""
    )


def test_legacy_ingestion_facade_preserves_explicit_public_exports() -> None:
    """Existing clients can request the old ingestion symbols explicitly."""
    _run_fresh_python(
        """
import sys
import agentsorch.knowledge as knowledge

assert "agentsorch.knowledge.ingestion" not in sys.modules
for name in knowledge.__all__:
    value = getattr(knowledge, name)
    assert value is getattr(__import__("agentsorch.knowledge.ingestion", fromlist=[name]), name)

assert "agentsorch.knowledge.ingestion" in sys.modules
try:
    getattr(knowledge, "unknown_public_export")
except AttributeError:
    pass
else:
    raise AssertionError("unknown package export must fail closed")
"""
    )
