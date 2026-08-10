"""Optional, policy-governed reusable memory built from successful runs."""

from __future__ import annotations

import json
import re
from pathlib import Path

from agentsorch.context import ContextItem
from agentsorch.contracts import CanonicalContextState, MemoryCandidate, stable_id
from agentsorch.models import ContextProfileDefinition


class LocalMemoryProvider:
    provider_id = "memory"

    def __init__(self, root: Path) -> None:
        self.root = root
        self.candidates_path = root / "candidates.jsonl"
        self.approved_path = root / "approved.jsonl"
        self.root.mkdir(parents=True, exist_ok=True)

    def extract(self, state: CanonicalContextState) -> tuple[MemoryCandidate, ...]:
        if str(state.execution.get("run_status")) != "succeeded":
            raise ValueError("memory candidates can only be extracted from successful runs")
        candidates = [
            MemoryCandidate(
                id=stable_id(
                    "memory",
                    {"run": state.run_id, "decision": decision.id, "statement": decision.statement},
                ),
                statement=decision.statement,
                source_run_id=state.run_id,
                evidence_refs=decision.evidence_refs,
                tags=("decision",),
            )
            for decision in state.decisions
        ]
        existing = {item.id for item in self.candidates()}
        self._append(self.candidates_path, [item for item in candidates if item.id not in existing])
        return tuple(candidates)

    def candidates(self) -> tuple[MemoryCandidate, ...]:
        return self._read(self.candidates_path)

    def approved(self) -> tuple[MemoryCandidate, ...]:
        return self._read(self.approved_path)

    def approve(self, candidate_id: str) -> MemoryCandidate:
        candidate = next((item for item in self.candidates() if item.id == candidate_id), None)
        if candidate is None:
            raise ValueError(f"unknown memory candidate {candidate_id!r}")
        approved = MemoryCandidate(
            id=candidate.id,
            statement=candidate.statement,
            source_run_id=candidate.source_run_id,
            evidence_refs=candidate.evidence_refs,
            tags=candidate.tags,
            trust_level="reviewed",
            approved=True,
        )
        if approved.id not in {item.id for item in self.approved()}:
            self._append(self.approved_path, [approved])
        return approved

    def search(
        self,
        *,
        query: str,
        profile: ContextProfileDefinition,
        scope: dict[str, object],
        limit: int,
    ) -> tuple[ContextItem, ...]:
        del profile, scope
        terms = {term.lower() for term in re.findall(r"[A-Za-zÀ-ÿ0-9_]{3,}", query)}
        ranked = sorted(
            self.approved(),
            key=lambda item: -sum(term in item.statement.lower() for term in terms),
        )
        return tuple(
            ContextItem(
                id=f"memory:{item.id}",
                knowledge_type="memory",
                source=f"memory://local/{item.id}",
                content=item.statement,
                revision=item.id,
                metadata={
                    "evidence_refs": list(item.evidence_refs),
                    "source_run_id": item.source_run_id,
                    "trust_level": item.trust_level,
                },
            )
            for item in ranked[:limit]
            if not terms or any(term in item.statement.lower() for term in terms)
        )

    @staticmethod
    def _append(path: Path, items: list[MemoryCandidate]) -> None:
        if not items:
            return
        with path.open("a", encoding="utf-8") as stream:
            for item in items:
                stream.write(json.dumps(item.to_mapping(), ensure_ascii=False) + "\n")

    @staticmethod
    def _read(path: Path) -> tuple[MemoryCandidate, ...]:
        if not path.is_file():
            return ()
        items: list[MemoryCandidate] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            raw = json.loads(line)
            if not isinstance(raw, dict):
                continue
            items.append(
                MemoryCandidate(
                    id=str(raw["id"]),
                    statement=str(raw["statement"]),
                    source_run_id=str(raw["source_run_id"]),
                    evidence_refs=tuple(str(item) for item in raw.get("evidence_refs", [])),
                    tags=tuple(str(item) for item in raw.get("tags", [])),
                    trust_level=str(raw.get("trust_level", "reviewed")),
                    approved=bool(raw.get("approved", False)),
                )
            )
        return tuple(items)
