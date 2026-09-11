#!/usr/bin/env python3
"""Generate the #123 hybrid-acquisition rerank runner from the frozen #120 harness.

The generated runner intentionally reuses the already-validated AC-12d acquisition/capture/replay
implementation and changes only the acquisition arm from lexical to Solr hybrid (dense + lexical,
RRF k=60). The source AC-12d runner remains untouched.
"""

from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "benchmarks" / "120" / "ac12d" / "run_scenario.py"
TARGET = ROOT / "benchmarks" / "120" / "ac12d" / "run_scenario_hybrid_generated.py"


def replace_exact(text: str, old: str, new: str, *, expected: int = 1) -> str:
    count = text.count(old)
    if count != expected:
        raise SystemExit(
            f"frozen AC-12d source drifted for replacement: expected={expected}, actual={count}, fragment={old!r}"
        )
    return text.replace(old, new)


def main() -> int:
    text = SOURCE.read_text(encoding="utf-8")

    text = replace_exact(
        text,
        '"""Run one AC-12d corpus: one lexical acquisition, then persisted R0/R1 replays."""',
        '"""Run one #123 corpus: one hybrid acquisition, then persisted H0/H1 rerank replays."""',
    )
    text = replace_exact(
        text,
        '    acquisition = dict(_mapping(document.get("acquisition"), "acquisition"))\n',
        '    acquisition = dict(_mapping(document.get("acquisition"), "acquisition"))\n'
        '    # #123 changes only acquisition mode; corpus/Need/GT/budgets remain frozen.\n'
        '    acquisition["retrieval_mode"] = "hybrid"\n',
    )
    text = replace_exact(
        text,
        '"retrieval_mode": "lexical"',
        '"retrieval_mode": "hybrid"',
        expected=2,
    )
    text = replace_exact(
        text,
        '"BENCHMARK_SOLR_RETRIEVAL_MODE": "lexical"',
        '"BENCHMARK_SOLR_RETRIEVAL_MODE": "hybrid"',
    )
    text = replace_exact(text, '            mode="lexical",', '            mode="hybrid",')
    text = replace_exact(
        text,
        '        if dense.get("enabled") is True or hybrid.get("enabled") is True:\n'
        '            raise BenchmarkError("AC-12d acquisition must remain lexical")\n',
        '        if dense.get("enabled") is not True or hybrid.get("enabled") is not True:\n'
        '            raise BenchmarkError("#123 acquisition must enable both dense and hybrid")\n'
        '        if hybrid.get("strategy") != "rrf":\n'
        '            raise BenchmarkError("#123 hybrid acquisition must use frozen RRF strategy")\n',
    )
    text = replace_exact(
        text,
        '    corpus_checksum = _string(index_snapshot.get("corpus_checksum"), "corpus_checksum")\n',
        '    corpus_checksum = _string(index_snapshot.get("corpus_checksum"), "corpus_checksum")\n'
        '    embedding_provider = _string(index_snapshot.get("embedding_provider"), "embedding_provider")\n'
        '    embedding_model = _string(index_snapshot.get("embedding_model"), "embedding_model")\n'
        '    vector_dimensions = index_snapshot.get("vector_dimensions")\n'
        '    if vector_dimensions != 768:\n'
        '        raise BenchmarkError(f"hybrid vector dimensions drifted: {vector_dimensions!r}")\n'
        '    embedding_serializer_mode = _string(\n'
        '        index_snapshot.get("embedding_serializer_mode"), "embedding_serializer_mode"\n'
        '    )\n'
        '    embedding_serializer_version = _string(\n'
        '        index_snapshot.get("embedding_serializer_version"), "embedding_serializer_version"\n'
        '    )\n'
        '    embedding_serializer_fingerprint = _string(\n'
        '        index_snapshot.get("embedding_serializer_fingerprint"),\n'
        '        "embedding_serializer_fingerprint",\n'
        '    )\n'
        '    embedding_identity = _fingerprint(\n'
        '        {\n'
        '            "provider": embedding_provider,\n'
        '            "model": embedding_model,\n'
        '            "dimensions": vector_dimensions,\n'
        '            "serializer_mode": embedding_serializer_mode,\n'
        '            "serializer_version": embedding_serializer_version,\n'
        '            "serializer_fingerprint": embedding_serializer_fingerprint,\n'
        '        }\n'
        '    )\n',
    )
    text = replace_exact(
        text,
        '                "embedding_identity": None,',
        '                "embedding_identity": embedding_identity,',
    )
    text = text.replace("AC-12d acquisition contract drifted", "#123 hybrid acquisition contract drifted")

    TARGET.write_text(text, encoding="utf-8")
    print(TARGET)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
