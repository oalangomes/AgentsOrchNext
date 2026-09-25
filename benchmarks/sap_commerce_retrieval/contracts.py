"""Scientific controls for SAP Commerce Knowledge & Retrieval Benchmark v1."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from collections.abc import Mapping
from typing import Any


BENCHMARK_ID = "sap-commerce-retrieval-v1"
GENERIC_ARM = "generic"
SAP_ARM = "sap-commerce-s0-s8"
CONTEXT_BUDGETS = frozenset({2048, 4096, 8192})
CANDIDATE_BUDGET = 80
RRF_K = 60
INDEX_MAX_FILES = 65_000
INDEX_MAX_FILE_BYTES = 1_000_000
INDEX_MAX_TOTAL_BYTES = 512_000_000
EMBEDDING_REQUEST_BATCH_SIZE = 32
EMBEDDING_TIMEOUT_SECONDS = 120
SAP_PACK_ID = "sap.commerce"
SAP_PACK_VERSION = "8"


class SapBenchmarkContractError(ValueError):
    """Raised when a benchmark run violates the frozen v1 scientific contract."""


@dataclass(frozen=True)
class SapBenchmarkArmControls:
    """Comparable runtime identity for one benchmark arm/scenario/budget."""

    arm: str
    corpus_repository: str
    corpus_revision: str
    source_corpus_checksum: str
    canonical_corpus_checksum: str
    backend: str
    retrieval_mode: str
    lexical_enabled: bool
    dense_enabled: bool
    hybrid_enabled: bool
    fusion_strategy: str
    rrf_k: int
    candidate_budget: int
    index_max_files: int
    index_max_file_bytes: int
    index_max_total_bytes: int
    embedding_provider: str
    embedding_model: str
    embedding_request_batch_size: int
    embedding_timeout_seconds: int
    embedding_serializer: str
    projection_version: str
    projection_fingerprint: str
    runtime_config_fingerprint: str
    context_budget: int
    reranking_enabled: bool
    inference_enabled: bool
    executor_enabled: bool
    active_knowledge_packs: tuple[tuple[str, str], ...]
    indexing_fingerprint: str

    def to_mapping(self) -> dict[str, object]:
        """Return deterministic evidence suitable for fingerprinting/comparison."""

        return {
            "arm": self.arm,
            "corpus_repository": self.corpus_repository,
            "corpus_revision": self.corpus_revision,
            "source_corpus_checksum": self.source_corpus_checksum,
            "canonical_corpus_checksum": self.canonical_corpus_checksum,
            "backend": self.backend,
            "retrieval_mode": self.retrieval_mode,
            "lexical_enabled": self.lexical_enabled,
            "dense_enabled": self.dense_enabled,
            "hybrid_enabled": self.hybrid_enabled,
            "fusion_strategy": self.fusion_strategy,
            "rrf_k": self.rrf_k,
            "candidate_budget": self.candidate_budget,
            "index_max_files": self.index_max_files,
            "index_max_file_bytes": self.index_max_file_bytes,
            "index_max_total_bytes": self.index_max_total_bytes,
            "embedding_provider": self.embedding_provider,
            "embedding_model": self.embedding_model,
            "embedding_request_batch_size": self.embedding_request_batch_size,
            "embedding_timeout_seconds": self.embedding_timeout_seconds,
            "embedding_serializer": self.embedding_serializer,
            "projection_version": self.projection_version,
            "projection_fingerprint": self.projection_fingerprint,
            "runtime_config_fingerprint": self.runtime_config_fingerprint,
            "context_budget": self.context_budget,
            "reranking_enabled": self.reranking_enabled,
            "inference_enabled": self.inference_enabled,
            "executor_enabled": self.executor_enabled,
            "active_knowledge_packs": [
                {"id": pack_id, "version": version}
                for pack_id, version in self.active_knowledge_packs
            ],
            "indexing_fingerprint": self.indexing_fingerprint,
        }


def controls_from_mapping(value: Mapping[str, Any]) -> SapBenchmarkArmControls:
    """Hydrate and strictly validate one arm control payload."""

    required = {
        "arm",
        "corpus_repository",
        "corpus_revision",
        "source_corpus_checksum",
        "canonical_corpus_checksum",
        "backend",
        "retrieval_mode",
        "lexical_enabled",
        "dense_enabled",
        "hybrid_enabled",
        "fusion_strategy",
        "rrf_k",
        "candidate_budget",
        "index_max_files",
        "index_max_file_bytes",
        "index_max_total_bytes",
        "embedding_provider",
        "embedding_model",
        "embedding_request_batch_size",
        "embedding_timeout_seconds",
        "embedding_serializer",
        "projection_version",
        "projection_fingerprint",
        "runtime_config_fingerprint",
        "context_budget",
        "reranking_enabled",
        "inference_enabled",
        "executor_enabled",
        "active_knowledge_packs",
        "indexing_fingerprint",
    }
    if set(value) != required:
        missing = sorted(required - set(value))
        extra = sorted(set(value) - required)
        raise SapBenchmarkContractError(
            f"arm controls shape mismatch: missing={missing}; extra={extra}"
        )

    packs = _packs(value["active_knowledge_packs"])
    controls = SapBenchmarkArmControls(
        arm=_text(value["arm"], "arm"),
        corpus_repository=_text(value["corpus_repository"], "corpus_repository"),
        corpus_revision=_sha(value["corpus_revision"], "corpus_revision"),
        source_corpus_checksum=_fingerprint_value(
            value["source_corpus_checksum"], "source_corpus_checksum", allow_bare=True
        ),
        canonical_corpus_checksum=_fingerprint_value(
            value["canonical_corpus_checksum"],
            "canonical_corpus_checksum",
            allow_bare=True,
        ),
        backend=_text(value["backend"], "backend"),
        retrieval_mode=_text(value["retrieval_mode"], "retrieval_mode"),
        lexical_enabled=_boolean(value["lexical_enabled"], "lexical_enabled"),
        dense_enabled=_boolean(value["dense_enabled"], "dense_enabled"),
        hybrid_enabled=_boolean(value["hybrid_enabled"], "hybrid_enabled"),
        fusion_strategy=_text(value["fusion_strategy"], "fusion_strategy"),
        rrf_k=_integer(value["rrf_k"], "rrf_k"),
        candidate_budget=_integer(value["candidate_budget"], "candidate_budget"),
        index_max_files=_integer(value["index_max_files"], "index_max_files"),
        index_max_file_bytes=_integer(value["index_max_file_bytes"], "index_max_file_bytes"),
        index_max_total_bytes=_integer(value["index_max_total_bytes"], "index_max_total_bytes"),
        embedding_provider=_text(value["embedding_provider"], "embedding_provider"),
        embedding_model=_text(value["embedding_model"], "embedding_model"),
        embedding_request_batch_size=_integer(
            value["embedding_request_batch_size"],
            "embedding_request_batch_size",
        ),
        embedding_timeout_seconds=_integer(
            value["embedding_timeout_seconds"],
            "embedding_timeout_seconds",
        ),
        embedding_serializer=_text(value["embedding_serializer"], "embedding_serializer"),
        projection_version=_text(value["projection_version"], "projection_version"),
        projection_fingerprint=_fingerprint_value(
            value["projection_fingerprint"], "projection_fingerprint"
        ),
        runtime_config_fingerprint=_fingerprint_value(
            value["runtime_config_fingerprint"], "runtime_config_fingerprint"
        ),
        context_budget=_integer(value["context_budget"], "context_budget"),
        reranking_enabled=_boolean(value["reranking_enabled"], "reranking_enabled"),
        inference_enabled=_boolean(value["inference_enabled"], "inference_enabled"),
        executor_enabled=_boolean(value["executor_enabled"], "executor_enabled"),
        active_knowledge_packs=packs,
        indexing_fingerprint=_fingerprint_value(
            value["indexing_fingerprint"], "indexing_fingerprint"
        ),
    )
    validate_arm_controls(controls)
    return controls


def validate_arm_controls(controls: SapBenchmarkArmControls) -> None:
    """Fail closed when an arm drifts from the frozen v1 experiment."""

    if controls.arm not in {GENERIC_ARM, SAP_ARM}:
        raise SapBenchmarkContractError(f"unsupported benchmark arm: {controls.arm!r}")
    if controls.retrieval_mode != "hybrid":
        raise SapBenchmarkContractError("v1 retrieval mode must be hybrid")
    if not (
        controls.lexical_enabled
        and controls.dense_enabled
        and controls.hybrid_enabled
    ):
        raise SapBenchmarkContractError("v1 requires lexical+dense+hybrid acquisition")
    if controls.fusion_strategy != "rrf" or controls.rrf_k != RRF_K:
        raise SapBenchmarkContractError(f"v1 requires RRF k={RRF_K}")
    if controls.candidate_budget != CANDIDATE_BUDGET:
        raise SapBenchmarkContractError(
            f"v1 freezes candidate budget at {CANDIDATE_BUDGET}"
        )
    expected_index_limits = (
        INDEX_MAX_FILES,
        INDEX_MAX_FILE_BYTES,
        INDEX_MAX_TOTAL_BYTES,
    )
    actual_index_limits = (
        controls.index_max_files,
        controls.index_max_file_bytes,
        controls.index_max_total_bytes,
    )
    if actual_index_limits != expected_index_limits:
        raise SapBenchmarkContractError(
            "v1 freezes large-corpus indexing limits at "
            f"{INDEX_MAX_FILES} files / {INDEX_MAX_FILE_BYTES} bytes per file / "
            f"{INDEX_MAX_TOTAL_BYTES} total bytes"
        )
    if controls.embedding_request_batch_size != EMBEDDING_REQUEST_BATCH_SIZE:
        raise SapBenchmarkContractError(
            f"v1 freezes embedding request batch size at {EMBEDDING_REQUEST_BATCH_SIZE}"
        )
    if controls.embedding_timeout_seconds != EMBEDDING_TIMEOUT_SECONDS:
        raise SapBenchmarkContractError(
            f"v1 freezes embedding timeout at {EMBEDDING_TIMEOUT_SECONDS}s"
        )
    if controls.context_budget not in CONTEXT_BUDGETS:
        raise SapBenchmarkContractError(
            f"unsupported v1 ContextView budget: {controls.context_budget}"
        )
    if controls.projection_version != "3":
        raise SapBenchmarkContractError("v1 requires Projection v3")
    if controls.reranking_enabled:
        raise SapBenchmarkContractError("v1 reranking must remain disabled")
    if controls.inference_enabled:
        raise SapBenchmarkContractError("v1 inference must remain disabled")
    if controls.executor_enabled:
        raise SapBenchmarkContractError("v1 executor must remain disabled")

    if controls.arm == GENERIC_ARM and controls.active_knowledge_packs:
        raise SapBenchmarkContractError("G0 must have an explicit empty pack set")
    if controls.arm == SAP_ARM and controls.active_knowledge_packs != (
        (SAP_PACK_ID, SAP_PACK_VERSION),
    ):
        raise SapBenchmarkContractError(
            "G1 must activate exactly sap.commerce@8 for the S0-S8 experiment"
        )


def compare_arm_controls(
    generic: SapBenchmarkArmControls,
    sap: SapBenchmarkArmControls,
) -> dict[str, object]:
    """Return a deterministic G0/G1 comparability verdict."""

    validate_arm_controls(generic)
    validate_arm_controls(sap)
    if generic.arm != GENERIC_ARM or sap.arm != SAP_ARM:
        raise SapBenchmarkContractError("comparison requires G0 generic then G1 SAP")

    ignored = {
        "arm",
        "active_knowledge_packs",
        "indexing_fingerprint",
        "canonical_corpus_checksum",
    }
    left = generic.to_mapping()
    right = sap.to_mapping()
    reasons: list[str] = []
    for key in sorted(set(left) - ignored):
        if left[key] != right[key]:
            reasons.append(f"control drift: {key}")

    if generic.indexing_fingerprint == sap.indexing_fingerprint:
        reasons.append("treatment did not change the indexing contract fingerprint")

    return {
        "status": "comparable" if not reasons else "not_comparable",
        "reasons": reasons,
        "generic_fingerprint": controls_fingerprint(generic),
        "sap_fingerprint": controls_fingerprint(sap),
        "allowed_arm_differences": [
            "arm",
            "active_knowledge_packs",
            "indexing_fingerprint",
            "canonical_corpus_checksum",
        ],
    }


def source_tree_checksum(tree_oid: str) -> str:
    """Bind source-corpus identity to a Git root tree, independent of indexing."""

    normalized = tree_oid.strip().lower()
    if len(normalized) != 40 or any(
        character not in "0123456789abcdef" for character in normalized
    ):
        raise SapBenchmarkContractError(
            "source tree oid must be a full lowercase Git SHA-1"
        )
    material = f"git-root-tree-v1\\0{normalized}\\n".encode("utf-8")
    return f"sha256:{hashlib.sha256(material).hexdigest()}"


def controls_fingerprint(controls: SapBenchmarkArmControls) -> str:
    """Return deterministic SHA-256 identity for one arm controls record."""

    encoded = json.dumps(
        controls.to_mapping(),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


def _packs(value: object) -> tuple[tuple[str, str], ...]:
    if not isinstance(value, list):
        raise SapBenchmarkContractError("active_knowledge_packs must be a list")
    packs: list[tuple[str, str]] = []
    for index, raw in enumerate(value):
        if not isinstance(raw, Mapping) or set(raw) != {"id", "version"}:
            raise SapBenchmarkContractError(
                f"active_knowledge_packs[{index}] must contain only id/version"
            )
        packs.append(
            (
                _text(raw["id"], f"active_knowledge_packs[{index}].id"),
                _text(raw["version"], f"active_knowledge_packs[{index}].version"),
            )
        )
    return tuple(packs)


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SapBenchmarkContractError(f"{field} must be a non-empty string")
    return value.strip()


def _integer(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise SapBenchmarkContractError(f"{field} must be a positive integer")
    return value


def _boolean(value: object, field: str) -> bool:
    if not isinstance(value, bool):
        raise SapBenchmarkContractError(f"{field} must be boolean")
    return value


def _sha(value: object, field: str) -> str:
    text = _text(value, field)
    if len(text) != 40 or any(char not in "0123456789abcdef" for char in text):
        raise SapBenchmarkContractError(f"{field} must be a full lowercase Git SHA")
    return text


def _fingerprint_value(
    value: object,
    field: str,
    *,
    allow_bare: bool = False,
) -> str:
    text = _text(value, field)
    payload = text.removeprefix("sha256:")
    if len(payload) != 64 or any(char not in "0123456789abcdef" for char in payload):
        raise SapBenchmarkContractError(f"{field} must be a SHA-256 fingerprint")
    if not allow_bare and not text.startswith("sha256:"):
        raise SapBenchmarkContractError(f"{field} must use sha256:<digest> form")
    return text
