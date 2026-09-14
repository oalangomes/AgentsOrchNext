from pathlib import Path

path = Path("src/agentsorch/knowledge/backends/qdrant_vector.py")
text = path.read_text(encoding="utf-8")
text = text.replace(
    "from agentsorch.context.resolution import EvidenceObservation\n",
    "from agentsorch.context.query.planning import QuerySignal\n"
    "from agentsorch.context.resolution import EvidenceObservation, QueryMatchEvidence\n",
    1,
)
old = '''        if sparse is None:\n            matched_terms: tuple[str, ...] = ()\n            matched_signals = ()\n            query_matches = ()\n'''
new = '''        if sparse is None:\n            matched_terms: tuple[str, ...] = ()\n            matched_signals = cast(tuple[QuerySignal, ...], ())\n            query_matches = cast(tuple[QueryMatchEvidence, ...], ())\n'''
assert old in text
path.write_text(text.replace(old, new, 1), encoding="utf-8")
