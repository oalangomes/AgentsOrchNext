"""Negative import-boundary proofs for FetchCore serving and legacy ingestion."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def _run_fresh_python(code: str) -> None:
    """Evaluate import isolation in a fresh process, independent of pytest imports."""
    source = str(Path(__file__).resolve().parents[1] / "src")
    bootstrap = "import sys\nsys.path.insert(0, sys.argv[1])\n"
    result = subprocess.run(
        [sys.executable, "-I", "-c", bootstrap + code, source],
        check=False,
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stderr


def test_fetchcore_serving_lookup_does_not_load_in_tree_ingestion_or_reranking() -> None:
    """The consumer backend registry must not initialize duplicate engines."""
    _run_fresh_python(
        """
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from agentsorch.configuration import load_config
from agentsorch.knowledge.search import get_knowledge_search_backend

with TemporaryDirectory() as directory:
    config = load_config(Path(directory), include_global=False)
    backend_id = config.context_providers["solr-knowledge"].settings["backend"]

backend = get_knowledge_search_backend(backend_id)
assert backend.backend_id == "fetchcore-solr"

for forbidden in (
    "agentsorch.knowledge.ingestion",
    "agentsorch.knowledge.reranking",
    "agentsorch.knowledge.reranking_query",
    "agentsorch.knowledge.reranking_runtime",
    "agentsorch.knowledge.backends.solr",
    "fetchcore",
):
    assert not any(
        name == forbidden or name.startswith(forbidden + ".") for name in sys.modules
    ), forbidden
"""
    )


def test_legacy_ingestion_facade_preserves_explicit_public_exports() -> None:
    """Existing clients can request the old ingestion symbols explicitly."""
    _run_fresh_python(
        """
import sys
import agentsorch.knowledge as knowledge

assert knowledge.__all__ == ["IngestionResult", "KnowledgeError", "SolrKnowledgeIndexer"]
assert set(knowledge.__all__) <= set(dir(knowledge))
assert "agentsorch.knowledge.ingestion" not in sys.modules

from agentsorch.knowledge import *
from agentsorch.knowledge import ingestion

for name in knowledge.__all__:
    assert globals()[name] is getattr(ingestion, name)
    assert getattr(knowledge, name) is getattr(ingestion, name)

assert "agentsorch.knowledge.ingestion" in sys.modules
try:
    getattr(knowledge, "unknown_public_export")
except AttributeError:
    pass
else:
    raise AssertionError("unknown package export must fail closed")
"""
    )
