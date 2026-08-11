"""Portable local lexical retrieval with semantic classification."""

from __future__ import annotations

import fnmatch
import hashlib
import re
import subprocess
import time
from pathlib import Path
from collections.abc import Iterable

from agentsorch.context_resolution import (
    ContextProviderDefinition,
    ContextProviderResult,
    ContextResolutionRequest,
    EvidenceCandidate,
)


class LocalSemanticCodeProvider:
    """Deterministic local provider adapted from SemanticSearchExtractor ideas."""

    adapter_id = "local-semantic-code"

    def resolve(
        self,
        definition: ContextProviderDefinition,
        request: ContextResolutionRequest,
    ) -> ContextProviderResult:
        started = time.monotonic()
        settings = definition.settings
        expanded_terms = _expand_terms(request.query_terms, settings)
        files = tuple(_eligible_files(request.workspace, settings))
        max_matches = _positive_int(settings.get("max_matches", request.max_candidates), "max_matches")
        context_lines = _non_negative_int(settings.get("context_lines", 1), "context_lines")
        candidates: list[EvidenceCandidate] = []
        scanned = 0
        for path in files:
            if len(candidates) >= max_matches:
                break
            scanned += 1
            found = _search_file(
                workspace=request.workspace,
                path=path,
                terms=expanded_terms,
                definition=definition,
                revision=request.revision,
                settings=settings,
                context_lines=context_lines,
                limit=max_matches - len(candidates),
            )
            if request.knowledge_types:
                allowed = set(request.knowledge_types)
                found = [item for item in found if item.knowledge_type in allowed]
            candidates.extend(found)
        duration_ms = int((time.monotonic() - started) * 1000)
        return ContextProviderResult(
            provider=definition.id,
            status="success",
            candidates=tuple(candidates),
            metadata={
                "adapter": self.adapter_id,
                "query_terms": list(expanded_terms),
                "files_scanned": scanned,
                "files_eligible": len(files),
                "portable_search": "python",
            },
            duration_ms=duration_ms,
        )


def _search_file(
    *,
    workspace: Path,
    path: Path,
    terms: tuple[str, ...],
    definition: ContextProviderDefinition,
    revision: str | None,
    settings: dict[str, object],
    context_lines: int,
    limit: int,
) -> list[EvidenceCandidate]:
    try:
        content = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    relative = path.relative_to(workspace).as_posix()
    lines = content.splitlines()
    lowered_path = relative.casefold()
    path_terms = tuple(term for term in terms if term.casefold() in lowered_path)
    filename_only_emitted = False
    results: list[EvidenceCandidate] = []
    for index, line in enumerate(lines):
        if len(results) >= limit:
            break
        lowered_line = line.casefold()
        line_terms = tuple(term for term in terms if term.casefold() in lowered_line)
        if line_terms:
            matched_terms = tuple(_unique([*line_terms, *path_terms]))
        elif path_terms and not filename_only_emitted:
            matched_terms = path_terms
            filename_only_emitted = True
        else:
            continue
        start_index = max(0, index - context_lines)
        end_index = min(len(lines), index + context_lines + 1)
        slice_content = _redact("\n".join(lines[start_index:end_index]).strip())
        categories = _categorize(
            relative=relative,
            line=line,
            slice_content=slice_content,
            settings=settings,
        )
        semantic_types = _unique(
            str(item.get("semantic_type"))
            for item in categories
            if item.get("semantic_type")
        )
        symbols = _symbols(relative, line)
        reasons = [f"lexical:{term}" for term in matched_terms]
        filename_matches = [
            term for term in matched_terms if term.casefold() in Path(relative).name.casefold()
        ]
        if filename_matches:
            reasons.extend(f"filename:{term}" for term in filename_matches)
        for item in categories:
            reason = item.get("reason")
            if reason:
                reasons.append(str(reason))
        score = _score(
            matched_terms=matched_terms,
            filename_matches=tuple(filename_matches),
            categories=categories,
            symbols=symbols,
        )
        knowledge_type = _knowledge_type(relative, settings)
        checksum = "sha256:" + hashlib.sha256(slice_content.encode("utf-8")).hexdigest()
        candidate_id = hashlib.sha256(
            f"{definition.id}:{relative}:{start_index + 1}:{end_index}:{checksum}".encode()
        ).hexdigest()[:20]
        results.append(
            EvidenceCandidate(
                id=f"candidate_{candidate_id}",
                provider=definition.id,
                source=relative,
                knowledge_type=knowledge_type,
                content=slice_content,
                score=score,
                query_terms=matched_terms,
                selection_reasons=tuple(_unique(reasons)),
                line_start=start_index + 1,
                line_end=end_index,
                revision=revision,
                checksum=checksum,
                trust_level="reviewed",
                metadata={
                    "categories": categories,
                    "semantic_types": semantic_types,
                    "symbols": symbols,
                    "matched_line": index + 1,
                },
            )
        )
    return results


def _eligible_files(workspace: Path, settings: dict[str, object]) -> Iterable[Path]:
    patterns = _strings(
        settings.get("file_patterns", ["*.py", "*.md", "*.json", "*.yaml", "*.yml", "*.toml"])
    )
    excludes = _strings(
        settings.get(
            "exclude_dirs",
            [".git", ".agentsorch", ".venv", "venv", "node_modules", "build", "dist", "__pycache__"],
        )
    )
    max_files = _positive_int(settings.get("max_files_scanned", 800), "max_files_scanned")
    max_file_bytes = _positive_int(settings.get("max_file_bytes", 1_000_000), "max_file_bytes")
    yielded = 0
    for path in _repository_files(workspace):
        if yielded >= max_files:
            return
        try:
            relative = path.relative_to(workspace).as_posix()
            size = path.stat().st_size
        except OSError:
            continue
        if _excluded(relative, excludes):
            continue
        if not _matches_file(relative, patterns):
            continue
        if size > max_file_bytes:
            continue
        yielded += 1
        yield path


def _repository_files(workspace: Path) -> Iterable[Path]:
    try:
        completed = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
            cwd=workspace,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        completed = None
    if completed is not None and completed.returncode == 0:
        for raw in completed.stdout.splitlines():
            path = (workspace / raw).resolve()
            try:
                path.relative_to(workspace)
            except ValueError:
                continue
            if path.is_file() and not path.is_symlink():
                yield path
        return
    for path in sorted(workspace.rglob("*")):
        if path.is_file() and not path.is_symlink():
            yield path


def _expand_terms(terms: tuple[str, ...], settings: dict[str, object]) -> tuple[str, ...]:
    raw_aliases = settings.get("query_aliases", {})
    aliases = raw_aliases if isinstance(raw_aliases, dict) else {}
    expanded: list[str] = []
    for term in terms:
        expanded.append(term)
        raw = aliases.get(term.casefold(), [])
        if isinstance(raw, str):
            expanded.append(raw)
        elif isinstance(raw, list):
            expanded.extend(str(item) for item in raw)
    max_terms = _positive_int(settings.get("max_expanded_query_terms", 32), "max_expanded_query_terms")
    return tuple(_unique(expanded)[:max_terms])


def _categorize(
    *, relative: str, line: str, slice_content: str, settings: dict[str, object]
) -> list[dict[str, object]]:
    categories: list[dict[str, object]] = []
    for raw_rule in _mappings(settings.get("categorization_rules", [])):
        pattern = str(raw_rule.get("pattern", "")).strip()
        if not pattern:
            continue
        file_pattern = str(raw_rule.get("file_pattern", "")).strip()
        if file_pattern and not re.search(file_pattern, relative, re.IGNORECASE):
            continue
        target = relative if raw_rule.get("scope") == "file" else f"{relative}\n{line}\n{slice_content}"
        try:
            matched = re.search(pattern, target, re.IGNORECASE) is not None
        except re.error:
            continue
        if matched:
            categories.append(
                {
                    "name": str(raw_rule.get("name", "rule")),
                    "confidence": _float_value(raw_rule.get("confidence", 0.8)),
                    "semantic_type": str(raw_rule.get("semantic_type", "reference")),
                    "reason": f"rule:{raw_rule.get('name', 'rule')}",
                }
            )
    stem = Path(relative).stem
    for raw_role in _mappings(settings.get("technical_roles", [])):
        token = str(raw_role.get("token", "")).strip()
        if token and token.casefold() in stem.casefold():
            categories.append(
                {
                    "name": f"role_{raw_role.get('role', token)}",
                    "confidence": _float_value(raw_role.get("confidence", 0.8)),
                    "semantic_type": "role",
                    "reason": f"technical_role:{raw_role.get('role', token)}",
                }
            )
    haystack = f"{relative}\n{slice_content}".casefold()
    for raw_segment in _mappings(settings.get("product_segments", [])):
        tokens = _strings(raw_segment.get("token", []))
        if any(token.casefold() in haystack for token in tokens):
            domain = str(raw_segment.get("domain", "domain"))
            categories.append(
                {
                    "name": f"product_{domain}",
                    "confidence": _float_value(raw_segment.get("confidence", 0.8)),
                    "semantic_type": "domain",
                    "reason": f"product_segment:{domain}",
                }
            )
    return categories


def _knowledge_type(relative: str, settings: dict[str, object]) -> str:
    for raw_rule in _mappings(settings.get("knowledge_type_rules", [])):
        pattern = str(raw_rule.get("pattern", "")).strip()
        if pattern and fnmatch.fnmatch(relative, pattern):
            return str(raw_rule.get("knowledge_type", "code"))
    return str(settings.get("default_knowledge_type", "code"))


def _score(
    *,
    matched_terms: tuple[str, ...],
    filename_matches: tuple[str, ...],
    categories: list[dict[str, object]],
    symbols: list[str],
) -> float:
    score = 0.45 + min(0.18, 0.04 * max(0, len(matched_terms) - 1))
    if filename_matches:
        score += 0.20
    if symbols:
        score += 0.08
    if categories:
        best = max(_float_value(item.get("confidence", 0.0)) for item in categories)
        score += min(0.12, best * 0.12)
    return min(score, 1.0)


def _symbols(relative: str, line: str) -> list[str]:
    symbols: list[str] = []
    patterns = (
        r"\b(?:class|def|function|interface|enum)\s+([A-Za-z_][A-Za-z0-9_]*)",
        r"\b([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:lambda|async\s+function)",
    )
    for pattern in patterns:
        symbols.extend(re.findall(pattern, line))
    stem = Path(relative).stem
    if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", stem):
        symbols.append(stem)
    return _unique(symbols)


def _excluded(relative: str, excludes: list[str]) -> bool:
    parts = relative.split("/")
    for exclude in excludes:
        if (
            exclude in parts
            or fnmatch.fnmatch(relative, exclude)
            or fnmatch.fnmatch(relative, f"**/{exclude}/**")
        ):
            return True
    return False


def _matches_file(relative: str, patterns: list[str]) -> bool:
    name = Path(relative).name
    return any(fnmatch.fnmatch(name, pattern) or fnmatch.fnmatch(relative, pattern) for pattern in patterns)


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(item) for item in value if str(item).strip()]
    return []


def _mappings(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    result: list[dict[str, object]] = []
    for item in value:
        if isinstance(item, dict):
            result.append({str(key): nested for key, nested in item.items()})
    return result


def _float_value(value: object) -> float:
    return float(str(value))


_SECRET_PATTERNS = (
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s]+"),
    re.compile(r"(?i)((?:api[_-]?key|token|secret|password)\s*[:=]\s*)[^\s,;]+"),
    re.compile(r"(\b(?:ghp|github_pat)_)[A-Za-z0-9_]+\b"),
)


def _redact(value: str) -> str:
    result = value
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub(r"\1[REDACTED]", result)
    return result


def _positive_int(value: object, name: str) -> int:
    parsed = int(str(value))
    if parsed < 1:
        raise ValueError(f"{name} must be positive")
    return parsed


def _non_negative_int(value: object, name: str) -> int:
    parsed = int(str(value))
    if parsed < 0:
        raise ValueError(f"{name} must be non-negative")
    return parsed


def _unique(values: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(str(item) for item in values if str(item).strip()))
