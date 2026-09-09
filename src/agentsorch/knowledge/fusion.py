"""Backend-neutral fusion contracts and deterministic ranking kernel."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Literal, Mapping


DEFAULT_RRF_K = 60
FUSION_NORMALIZATION_IDENTITY = "projection-v3-channel-scores-v1"
FusionStrategyId = Literal["rrf"]


class FusionConfigurationError(ValueError):
    """Fail-closed error for invalid or unsupported fusion requests."""


@dataclass(frozen=True)
class FusionChannelSignal:
    """One candidate's participation in one retrieval channel."""

    rank: int
    normalized_score: float
    raw_score: float | None = None

    def __post_init__(self) -> None:
        if self.rank < 1:
            raise FusionConfigurationError("fusion channel rank must be positive")


@dataclass(frozen=True)
class FusionCandidate:
    """Backend-neutral candidate with explicit per-channel participation."""

    candidate_id: str
    source: str
    lexical: FusionChannelSignal | None = None
    dense: FusionChannelSignal | None = None

    def __post_init__(self) -> None:
        if not self.candidate_id:
            raise FusionConfigurationError("fusion candidate_id must not be empty")
        if self.lexical is None and self.dense is None:
            raise FusionConfigurationError(
                "fusion candidate must participate in at least one channel"
            )


@dataclass(frozen=True)
class FusionInput:
    """Bounded channel candidate set supplied to a fusion strategy."""

    candidates: tuple[FusionCandidate, ...]
    max_results: int
    normalization_identity: str = FUSION_NORMALIZATION_IDENTITY

    def __post_init__(self) -> None:
        if self.max_results < 1:
            raise FusionConfigurationError("fusion max_results must be positive")
        if not self.normalization_identity:
            raise FusionConfigurationError(
                "fusion normalization_identity must not be empty"
            )
        ids = [candidate.candidate_id for candidate in self.candidates]
        if len(ids) != len(set(ids)):
            raise FusionConfigurationError("fusion candidate_id values must be unique")

    @property
    def fingerprint(self) -> str:
        """Return a canonical fingerprint independent from backend iteration order."""

        payload = {
            "schema_version": 1,
            "max_results": self.max_results,
            "normalization_identity": self.normalization_identity,
            "candidates": [
                _candidate_fingerprint_mapping(candidate)
                for candidate in sorted(
                    self.candidates,
                    key=lambda item: item.candidate_id,
                )
            ],
        }
        encoded = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        return f"sha256:{hashlib.sha256(encoded).hexdigest()}"


@dataclass(frozen=True)
class FusionRequest:
    """Strategy selection over one immutable fusion input."""

    input: FusionInput
    strategy: FusionStrategyId = "rrf"
    parameters: Mapping[str, object] | None = None


@dataclass(frozen=True)
class FusedCandidate:
    """Deterministic ranking result preserving channel provenance."""

    candidate_id: str
    source: str
    lexical_rank: int | None
    dense_rank: int | None
    lexical_normalized_score: float | None
    dense_normalized_score: float | None
    lexical_raw_score: float | None
    dense_raw_score: float | None
    fused_score: float
    normalized_score: float
    fused_rank: int
    lexical_contribution: float
    dense_contribution: float
    returned: bool


@dataclass(frozen=True)
class FusionResult:
    """Pure fusion output tied to its immutable input identity."""

    candidates: tuple[FusedCandidate, ...]
    strategy: FusionStrategyId
    parameters: Mapping[str, object]
    input_fingerprint: str
    normalization_identity: str


class FusionKernel:
    """Pure backend-neutral fusion kernel with deterministic semantics."""

    def fuse(self, request: FusionRequest) -> FusionResult:
        if request.strategy != "rrf":
            raise FusionConfigurationError(
                f"unsupported fusion strategy: {request.strategy!r}"
            )
        parameters = dict(request.parameters or {})
        unknown = sorted(set(parameters) - {"k"})
        if unknown:
            raise FusionConfigurationError(
                f"unsupported RRF parameters: {unknown}"
            )
        raw_k = parameters.get("k", DEFAULT_RRF_K)
        if isinstance(raw_k, bool) or not isinstance(raw_k, int) or raw_k < 1:
            raise FusionConfigurationError("RRF k must be a positive integer")
        k = raw_k

        ranked: list[
            tuple[float, int, str, FusionCandidate, float, float]
        ] = []
        for candidate in request.input.candidates:
            lexical_contribution = (
                0.0
                if candidate.lexical is None
                else 1.0 / (k + candidate.lexical.rank)
            )
            dense_contribution = (
                0.0
                if candidate.dense is None
                else 1.0 / (k + candidate.dense.rank)
            )
            score = lexical_contribution + dense_contribution
            best_channel_rank = min(
                candidate.lexical.rank if candidate.lexical is not None else 10**9,
                candidate.dense.rank if candidate.dense is not None else 10**9,
            )
            ranked.append(
                (
                    score,
                    best_channel_rank,
                    candidate.candidate_id,
                    candidate,
                    lexical_contribution,
                    dense_contribution,
                )
            )

        ranked.sort(key=lambda item: (-item[0], item[1], item[2]))
        maximum_rrf_score = 2.0 / (k + 1)
        fused: list[FusedCandidate] = []
        for fused_rank, (
            score,
            _best_channel_rank,
            _candidate_id,
            candidate,
            lexical_contribution,
            dense_contribution,
        ) in enumerate(ranked, start=1):
            fused.append(
                FusedCandidate(
                    candidate_id=candidate.candidate_id,
                    source=candidate.source,
                    lexical_rank=(
                        None if candidate.lexical is None else candidate.lexical.rank
                    ),
                    dense_rank=(
                        None if candidate.dense is None else candidate.dense.rank
                    ),
                    lexical_normalized_score=(
                        None
                        if candidate.lexical is None
                        else candidate.lexical.normalized_score
                    ),
                    dense_normalized_score=(
                        None
                        if candidate.dense is None
                        else candidate.dense.normalized_score
                    ),
                    lexical_raw_score=(
                        None if candidate.lexical is None else candidate.lexical.raw_score
                    ),
                    dense_raw_score=(
                        None if candidate.dense is None else candidate.dense.raw_score
                    ),
                    fused_score=score,
                    normalized_score=_clamp(score / maximum_rrf_score),
                    fused_rank=fused_rank,
                    lexical_contribution=lexical_contribution,
                    dense_contribution=dense_contribution,
                    returned=fused_rank <= request.input.max_results,
                )
            )

        return FusionResult(
            candidates=tuple(fused),
            strategy="rrf",
            parameters={"k": k},
            input_fingerprint=request.input.fingerprint,
            normalization_identity=request.input.normalization_identity,
        )


def _candidate_fingerprint_mapping(candidate: FusionCandidate) -> dict[str, object]:
    return {
        "candidate_id": candidate.candidate_id,
        "source": candidate.source,
        "lexical": _channel_fingerprint_mapping(candidate.lexical),
        "dense": _channel_fingerprint_mapping(candidate.dense),
    }


def _channel_fingerprint_mapping(
    signal: FusionChannelSignal | None,
) -> dict[str, object] | None:
    if signal is None:
        return None
    # raw_score is deliberately diagnostic-only and does not affect replay identity.
    return {
        "rank": signal.rank,
        "normalized_score": signal.normalized_score,
    }


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))
