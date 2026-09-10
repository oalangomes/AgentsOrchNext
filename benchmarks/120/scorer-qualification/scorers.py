"""Experimental scorer adapters used only by benchmark #120 qualification.

This module deliberately lives outside ``src/agentsorch``. The adapters implement
``RerankScorer`` structurally, but they are never registered by the product
runtime and cannot acquire candidates.
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass

from agentsorch.knowledge.reranking import RerankCandidate, RerankScore


@dataclass(frozen=True)
class QualificationScorerSpec:
    """Frozen pre-qualification identity and operational parameters."""

    key: str
    scorer_id: str
    scorer_version: str
    model_id: str
    model_revision: str
    adapter_kind: str
    max_length: int
    batch_size: int
    instruction: str | None
    integration_complexity_rank: int

    def parameters(self) -> tuple[tuple[str, str | int | float | bool], ...]:
        values: list[tuple[str, str | int | float | bool]] = [
            ("batch_size", self.batch_size),
            ("max_length", self.max_length),
        ]
        if self.instruction is not None:
            values.append(("instruction", self.instruction))
        return tuple(values)


_QUERY_INSTRUCTION = (
    "Given the retrieval-signal JSON query, score whether the document contains "
    "implementation evidence useful for satisfying that query."
)


SCORER_SPECS: dict[str, QualificationScorerSpec] = {
    "qwen3-reranker-0.6b": QualificationScorerSpec(
        key="qwen3-reranker-0.6b",
        scorer_id="qwen3-reranker",
        scorer_version="0.6b-e61197e",
        model_id="Qwen/Qwen3-Reranker-0.6B",
        model_revision="e61197ed45024b0ed8a2d74b80b4d909f1255473",
        adapter_kind="causal_yes_no",
        max_length=2048,
        batch_size=8,
        instruction=_QUERY_INSTRUCTION,
        integration_complexity_rank=2,
    ),
    "bge-reranker-v2-m3": QualificationScorerSpec(
        key="bge-reranker-v2-m3",
        scorer_id="bge-reranker-v2-m3",
        scorer_version="953dc6f",
        model_id="BAAI/bge-reranker-v2-m3",
        model_revision="953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
        adapter_kind="sequence_classification",
        max_length=2048,
        batch_size=8,
        instruction=None,
        integration_complexity_rank=1,
    ),
}


def scorer_spec(key: str) -> QualificationScorerSpec:
    try:
        return SCORER_SPECS[key]
    except KeyError as exc:
        raise ValueError(f"unknown qualification scorer {key!r}") from exc


def load_scorer(key: str, *, device: str):
    """Load one pinned qualification scorer without product registration."""

    spec = scorer_spec(key)
    if spec.adapter_kind == "causal_yes_no":
        return QwenCausalYesNoScorer(spec, device=device)
    if spec.adapter_kind == "sequence_classification":
        return BgeSequenceClassificationScorer(spec, device=device)
    raise ValueError(f"unsupported qualification adapter {spec.adapter_kind!r}")


class _PinnedScorer:
    def __init__(self, spec: QualificationScorerSpec, *, device: str) -> None:
        self.spec = spec
        self.scorer_id = spec.scorer_id
        self.scorer_version = spec.scorer_version
        self.device = device

    def _check_parameters(
        self,
        parameters: tuple[tuple[str, str | int | float | bool], ...],
    ) -> None:
        if parameters != self.spec.parameters():
            raise ValueError(
                "qualification scorer parameters drifted from the frozen candidate spec"
            )


class BgeSequenceClassificationScorer(_PinnedScorer):
    """Pinned BGE encoder reranker using direct query-document logits."""

    def __init__(self, spec: QualificationScorerSpec, *, device: str) -> None:
        super().__init__(spec, device=device)
        self.torch = importlib.import_module("torch")
        transformers = importlib.import_module("transformers")
        self.tokenizer = transformers.AutoTokenizer.from_pretrained(
            spec.model_id,
            revision=spec.model_revision,
            trust_remote_code=False,
        )
        self.model = transformers.AutoModelForSequenceClassification.from_pretrained(
            spec.model_id,
            revision=spec.model_revision,
            trust_remote_code=False,
        ).to(device)
        self.model.eval()

    def score(
        self,
        *,
        query: str,
        candidates: tuple[RerankCandidate, ...],
        parameters: tuple[tuple[str, str | int | float | bool], ...],
    ) -> tuple[RerankScore, ...]:
        self._check_parameters(parameters)
        scores: list[float] = []
        with self.torch.no_grad():
            for offset in range(0, len(candidates), self.spec.batch_size):
                batch = candidates[offset : offset + self.spec.batch_size]
                pairs = [[query, item.scoring_payload] for item in batch]
                inputs = self.tokenizer(
                    pairs,
                    padding=True,
                    truncation=True,
                    return_tensors="pt",
                    max_length=self.spec.max_length,
                )
                inputs = {name: value.to(self.device) for name, value in inputs.items()}
                logits = self.model(**inputs, return_dict=True).logits.view(-1).float()
                scores.extend(float(value) for value in logits.detach().cpu().tolist())
        return tuple(
            RerankScore(candidate_id=item.candidate_id, score=score)
            for item, score in zip(candidates, scores, strict=True)
        )


class QwenCausalYesNoScorer(_PinnedScorer):
    """Pinned Qwen reranker following the upstream yes/no-logit scoring contract."""

    def __init__(self, spec: QualificationScorerSpec, *, device: str) -> None:
        super().__init__(spec, device=device)
        self.torch = importlib.import_module("torch")
        transformers = importlib.import_module("transformers")
        self.tokenizer = transformers.AutoTokenizer.from_pretrained(
            spec.model_id,
            revision=spec.model_revision,
            trust_remote_code=False,
            padding_side="left",
        )
        model_kwargs: dict[str, object] = {
            "revision": spec.model_revision,
            "trust_remote_code": False,
        }
        if device.startswith("cuda"):
            model_kwargs["torch_dtype"] = self.torch.float16
        self.model = transformers.AutoModelForCausalLM.from_pretrained(
            spec.model_id,
            **model_kwargs,
        ).to(device)
        self.model.eval()

        self.false_token_id = self.tokenizer.convert_tokens_to_ids("no")
        self.true_token_id = self.tokenizer.convert_tokens_to_ids("yes")
        if not isinstance(self.false_token_id, int) or not isinstance(self.true_token_id, int):
            raise RuntimeError("Qwen reranker yes/no token ids are unavailable")

        prefix = (
            '<|im_start|>system\nJudge whether the Document meets the requirements '
            'based on the Query and the Instruct provided. Note that the answer can '
            'only be "yes" or "no".<|im_end|>\n<|im_start|>user\n'
        )
        suffix = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        self.prefix_tokens = self.tokenizer.encode(prefix, add_special_tokens=False)
        self.suffix_tokens = self.tokenizer.encode(suffix, add_special_tokens=False)

    def score(
        self,
        *,
        query: str,
        candidates: tuple[RerankCandidate, ...],
        parameters: tuple[tuple[str, str | int | float | bool], ...],
    ) -> tuple[RerankScore, ...]:
        self._check_parameters(parameters)
        instruction = self.spec.instruction
        if instruction is None:
            raise RuntimeError("Qwen qualification scorer requires an instruction")

        scores: list[float] = []
        with self.torch.no_grad():
            for offset in range(0, len(candidates), self.spec.batch_size):
                batch = candidates[offset : offset + self.spec.batch_size]
                texts = [
                    "<Instruct>: {instruction}\n<Query>: {query}\n<Document>: {document}".format(
                        instruction=instruction,
                        query=query,
                        document=item.scoring_payload,
                    )
                    for item in batch
                ]
                available = self.spec.max_length - len(self.prefix_tokens) - len(
                    self.suffix_tokens
                )
                encoded = self.tokenizer(
                    texts,
                    padding=False,
                    truncation=True,
                    return_attention_mask=False,
                    max_length=available,
                    add_special_tokens=False,
                )
                for index, token_ids in enumerate(encoded["input_ids"]):
                    encoded["input_ids"][index] = (
                        self.prefix_tokens + token_ids + self.suffix_tokens
                    )
                padded = self.tokenizer.pad(
                    encoded,
                    padding=True,
                    return_tensors="pt",
                    max_length=self.spec.max_length,
                )
                padded = {name: value.to(self.device) for name, value in padded.items()}
                logits = self.model(**padded).logits[:, -1, :]
                false_scores = logits[:, self.false_token_id]
                true_scores = logits[:, self.true_token_id]
                binary = self.torch.stack([false_scores, true_scores], dim=1)
                probabilities = self.torch.nn.functional.log_softmax(binary, dim=1)[
                    :, 1
                ].exp()
                scores.extend(
                    float(value) for value in probabilities.detach().float().cpu().tolist()
                )
        return tuple(
            RerankScore(candidate_id=item.candidate_id, score=score)
            for item, score in zip(candidates, scores, strict=True)
        )
