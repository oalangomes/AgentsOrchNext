"""Codebase Memory search_graph normalization for Benchmark 007."""

from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path

from agentsorch.knowledge.search import SearchIntent, SearchResult, SearchScope


def normalize_search_payload(
    payload: dict[str, object],
    *,
    intent: SearchIntent,
    scope: SearchScope,
    raw_limit: int,
    alignment_policy: str = "native_score",
) -> tuple[tuple[SearchResult, ...], dict[str, object]]:
    """Normalize CBM graph rows to file-level SearchResults and apply K after dedupe."""
    raw_rows = list(_candidate_rows(payload))
    ranked = sorted(
        enumerate(raw_rows),
        key=lambda item: (-_row_score(item[1]), item[0]),
    )
    allowed_types = set(scope.knowledge_types)
    best_by_source: dict[str, SearchResult] = {}
    rows_without_source = 0
    duplicate_nodes = 0

    for rank, (_original_index, row) in enumerate(ranked[:raw_limit], start=1):
        source_ref = _canonical_source_ref(row)
        if source_ref is None:
            rows_without_source += 1
            continue
        knowledge_type = _knowledge_type(source_ref)
        if allowed_types and knowledge_type not in allowed_types:
            continue
        candidate = _result_from_row(
            row,
            rank=rank,
            raw_count=max(1, len(ranked)),
            source_ref=source_ref,
            knowledge_type=knowledge_type,
            intent=intent,
            scope=scope,
            alignment_policy=alignment_policy,
        )
        previous = best_by_source.get(source_ref)
        if previous is not None:
            duplicate_nodes += 1
            if candidate.score <= previous.score:
                continue
        best_by_source[source_ref] = candidate

    normalized = sorted(
        best_by_source.values(),
        key=lambda item: (-item.score, item.source_ref, item.id),
    )
    returned = tuple(normalized[: scope.max_results])
    return returned, {
        "raw_nodes_observed": len(raw_rows),
        "raw_nodes_considered": min(len(ranked), raw_limit),
        "raw_nodes_without_source": rows_without_source,
        "duplicate_nodes_collapsed": duplicate_nodes,
        "normalized_sources_before_cutoff": len(normalized),
        "candidates_returned": len(returned),
        "output_truncated": len(normalized) > scope.max_results,
    }


def _candidate_rows(value: object) -> tuple[dict[str, object], ...]:
    rows: list[dict[str, object]] = []

    def visit(item: object) -> None:
        if isinstance(item, list):
            for child in item:
                visit(child)
            return
        if not isinstance(item, dict):
            return
        normalized = {str(key): child for key, child in item.items()}
        _append_grouped_search_rows(normalized, rows)
        columns = normalized.get("cols")
        table_rows = normalized.get("rows")
        if (
            isinstance(columns, list)
            and columns
            and all(isinstance(column, str) for column in columns)
            and isinstance(table_rows, list)
        ):
            for table_row in table_rows:
                decoded = _decode_table_row(columns, table_row)
                if decoded is not None and _looks_like_search_row(decoded):
                    rows.append(decoded)
            return
        if _looks_like_search_row(normalized):
            rows.append(normalized)
            return
        for key, child in normalized.items():
            if key != "groups":
                visit(child)

    visit(value)
    return tuple(rows)


def _append_grouped_search_rows(
    payload: dict[str, object],
    rows: list[dict[str, object]],
) -> None:
    columns = payload.get("cols")
    groups = payload.get("groups")
    if (
        not isinstance(columns, list)
        or not columns
        or not all(isinstance(column, str) for column in columns)
        or not isinstance(groups, list)
    ):
        return
    for group in groups:
        if not isinstance(group, dict):
            continue
        file_path = group.get("file")
        prefix = group.get("qn_prefix")
        table_rows = group.get("rows")
        if not isinstance(file_path, str) or not isinstance(table_rows, list):
            continue
        for table_row in table_rows:
            decoded = _decode_table_row(columns, table_row)
            if decoded is None:
                continue
            decoded["file"] = file_path
            name = decoded.get("name")
            if isinstance(name, str) and name:
                decoded["qn"] = (
                    f"{prefix}.{name}" if isinstance(prefix, str) and prefix else name
                )
            _decode_lines(decoded)
            if _looks_like_search_row(decoded):
                rows.append(decoded)


def _decode_table_row(
    columns: list[object],
    table_row: object,
) -> dict[str, object] | None:
    if not isinstance(table_row, list):
        return None
    return {
        str(column): table_row[index]
        for index, column in enumerate(columns)
        if isinstance(column, str) and index < len(table_row)
    }


def _decode_lines(row: dict[str, object]) -> None:
    value = row.get("lines")
    if not isinstance(value, str):
        return
    match = re.fullmatch(r"(\d+)(?:-(\d+))?", value.strip())
    if match is None:
        return
    row["start_line"] = int(match.group(1))
    row["end_line"] = int(match.group(2) or match.group(1))


def _looks_like_search_row(row: dict[str, object]) -> bool:
    source_keys = {"file", "file_path", "path", "source", "source_ref"}
    identity_keys = {"qn", "name", "qualified_name", "label", "node_id", "id"}
    return bool(source_keys & row.keys()) and bool(identity_keys & row.keys())


def _canonical_source_ref(row: dict[str, object]) -> str | None:
    for key in ("file", "file_path", "path", "source_ref", "source"):
        value = row.get(key)
        if not isinstance(value, str):
            continue
        candidate = value.strip().replace("\\", "/")
        if not candidate or candidate.startswith("<"):
            continue
        while candidate.startswith("./"):
            candidate = candidate[2:]
        if candidate.startswith("/") or candidate == ".." or candidate.startswith("../"):
            continue
        return candidate
    return None


def _result_from_row(
    row: dict[str, object],
    *,
    rank: int,
    raw_count: int,
    source_ref: str,
    knowledge_type: str,
    intent: SearchIntent,
    scope: SearchScope,
    alignment_policy: str,
) -> SearchResult:
    repository_source_exact = (
        scope.mode == "repository_source"
        and source_ref.casefold()
        in {item.casefold() for item in scope.repository_paths}
    )
    if repository_source_exact:
        score, score_source = 1.0, "repository_source_exact"
        query_alignment_score = 1.0
        alignment_source = "repository_source_exact"
    else:
        score, score_source = _alignment_score(row, rank=rank, raw_count=raw_count)
        if alignment_policy == "intent_token_overlap":
            query_alignment_score = _intent_token_alignment(
                intent,
                row=row,
                source_ref=source_ref,
            )
            alignment_source = "intent_token_overlap"
        elif alignment_policy == "native_score":
            query_alignment_score = score
            alignment_source = score_source
        else:
            raise ValueError(f"unsupported CBM alignment policy: {alignment_policy!r}")
    capabilities = (
        ("implementation",)
        if knowledge_type == "code" and _is_implementation_source(source_ref)
        else ()
    )
    capability_sources = {
        capability: "provider_classification" for capability in capabilities
    }
    line_start = _optional_positive_int(row.get("start_line"))
    line_end = _optional_positive_int(row.get("end_line"))
    if line_start is not None and line_end is not None and line_end < line_start:
        line_end = line_start
    content_override = row.get("content_override")
    if isinstance(content_override, str) and content_override.strip():
        content = content_override.strip()
    else:
        content = _source_excerpt(
            scope.workspace,
            source_ref,
            line_start=line_start,
            line_end=line_end,
            fallback=_fallback_content(row),
        )
    checksum = "sha256:" + hashlib.sha256(content.encode("utf-8")).hexdigest()
    identity = str(
        row.get("node_id")
        or row.get("id")
        or row.get("qualified_name")
        or row.get("qn")
        or f"{source_ref}:{rank}"
    )
    candidate_id = hashlib.sha256(
        f"{scope.result_namespace}:{identity}:{source_ref}".encode("utf-8")
    ).hexdigest()[:20]
    matched_terms = tuple(
        term for term in intent.terms if term.casefold() in content.casefold()
    )
    return SearchResult(
        id=f"cbm_{candidate_id}",
        source=source_ref,
        source_ref=source_ref,
        knowledge_type=knowledge_type,
        content=content,
        score=score,
        query_alignment_score=query_alignment_score,
        capabilities=capabilities,
        capability_sources=capability_sources,
        matched_terms=matched_terms,
        reasons=(
            (
                "codebase_memory_search_graph",
                "codebase_memory_native_enrichment",
            )
            if isinstance(content_override, str) and content_override.strip()
            else ("codebase_memory_search_graph",)
        ),
        line_start=line_start,
        line_end=line_end,
        revision=scope.revision,
        checksum=checksum,
        trust_level="reviewed",
        metadata={
            "cbm_node_id": row.get("node_id", row.get("id")),
            "cbm_label": row.get("label"),
            "cbm_name": row.get("name"),
            "cbm_qualified_name": row.get("qualified_name", row.get("qn")),
            "cbm_score": row.get("score"),
            "provider_score_source": score_source,
            "alignment_score_source": alignment_source,
            "raw_row": row,
        },
    )


def search_argument_set(
    intent: SearchIntent,
    *,
    scope: SearchScope,
    project: str,
    raw_limit: int,
    arm: str = "semantic",
) -> list[dict[str, object]]:
    if scope.mode == "repository_source" and scope.repository_paths:
        return [
            _repository_source_arguments(project=project, source_ref=source_ref)
            for source_ref in scope.repository_paths[: scope.max_results]
        ]
    if arm in {"bm25", "trace"}:
        return [_bm25_arguments(intent, project=project, raw_limit=raw_limit)]
    if arm == "semantic_tokens":
        return [_semantic_token_arguments(intent, project=project, raw_limit=raw_limit)]
    if arm == "semantic_rrf":
        return _semantic_rrf_arguments(intent, project=project, raw_limit=raw_limit)
    if arm != "semantic":
        raise ValueError(f"unsupported Codebase Memory benchmark arm: {arm!r}")
    return [_search_arguments(intent, project=project, raw_limit=raw_limit)]


def _repository_source_arguments(
    *,
    project: str,
    source_ref: str,
) -> dict[str, object]:
    return {
        "project": project,
        "file_pattern": source_ref.replace("\\", "/"),
        "limit": 1,
        "semantic_limit": 0,
        "format": "json",
    }


def _bm25_arguments(
    intent: SearchIntent,
    *,
    project: str,
    raw_limit: int,
) -> dict[str, object]:
    terms = _unique(
        [
            *intent.semantic_terms,
            *intent.exact_terms,
            *(signal.value for signal in intent.signals),
        ]
    )[:16]
    query = " ".join(terms).strip()
    if not query:
        query = "*"
    return {
        "project": project,
        "query": query,
        "limit": raw_limit,
        "max_output_tokens": 20000,
        "format": "json",
    }


def search_rows_from_payload(payload: object) -> tuple[dict[str, object], ...]:
    return tuple(dict(row) for row in _candidate_rows(payload))


def enriched_search_payload(
    payload: object,
    *,
    content_by_qn: dict[str, str],
) -> dict[str, object]:
    rows: list[dict[str, object]] = []
    for row in _candidate_rows(payload):
        enriched = dict(row)
        qn = enriched.get("qualified_name", enriched.get("qn"))
        if isinstance(qn, str):
            content = content_by_qn.get(qn)
            if isinstance(content, str) and content.strip():
                enriched["content_override"] = content.strip()
        rows.append(enriched)
    return {"rows": rows}


def _identifier_variants(value: str) -> tuple[str, ...]:
    expanded = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", value.strip())
    tokens = [
        token.casefold()
        for token in re.split(r"[^A-Za-z0-9]+", expanded)
        if token
    ]
    if not tokens:
        return ()
    snake = "_".join(tokens)
    kebab = "-".join(tokens)
    lower_camel = tokens[0] + "".join(token.capitalize() for token in tokens[1:])
    pascal = "".join(token.capitalize() for token in tokens)
    return tuple(_unique([value.strip(), snake, lower_camel, pascal, kebab]))


def search_code_arguments(
    intent: SearchIntent,
    *,
    project: str,
    result_limit: int,
) -> dict[str, object]:
    exact = _unique(intent.exact_terms)
    semantic = _unique(intent.semantic_terms)
    signals = _unique([signal.value for signal in intent.signals])
    exact_value = next((item for item in exact if item.strip()), "")
    variants = _identifier_variants(exact_value) if exact_value else ()
    if variants:
        token_patterns: list[str] = []
        for token in _identifier_tokens(exact_value):
            if not token:
                continue
            head = token[0]
            if head.isalpha():
                token_patterns.append(
                    f"[{head.casefold()}{head.upper()}]{re.escape(token[1:])}"
                )
            else:
                token_patterns.append(re.escape(token))
        pattern_parts = [
            *[re.escape(item) for item in variants],
            *token_patterns,
        ]
        pattern = "|".join(_unique(pattern_parts))
        use_regex = True
    else:
        pattern = next(
            (item for item in [*semantic, *signals] if item.strip()),
            "",
        )
        pattern = pattern or "*"
        use_regex = False
    return {
        "project": project,
        "pattern": pattern,
        "regex": use_regex,
        "mode": "compact",
        "result_limit": result_limit,
        "raw_limit": 0,
        "directory_limit": 0,
        "max_output_tokens": 20000,
        "format": "json",
    }


def trace_seed_arguments(
    intent: SearchIntent,
    *,
    project: str,
    limit: int,
) -> dict[str, object]:
    return _bm25_arguments(
        intent,
        project=project,
        raw_limit=limit,
    )


def qualified_names_from_search_payload(payload: object) -> tuple[str, ...]:
    found: list[str] = []
    seen: set[str] = set()
    for row in _candidate_rows(payload):
        value = row.get("qualified_name", row.get("qn"))
        if not isinstance(value, str):
            continue
        qn = value.strip()
        folded = qn.casefold()
        if not qn or folded in seen:
            continue
        seen.add(folded)
        found.append(qn)
    return tuple(found)


def _identifier_tokens(value: str) -> tuple[str, ...]:
    expanded = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", value)
    return tuple(
        token.casefold()
        for token in re.split(r"[^A-Za-z0-9]+", expanded)
        if len(token) >= 2
    )


def seed_qualified_names(
    payload: object,
    *,
    intent: SearchIntent,
    limit: int,
) -> tuple[str, ...]:
    exact_targets = [
        re.sub(r"[^a-z0-9]+", "", term.casefold())
        for term in _unique(intent.exact_terms)
        if term.strip()
    ]
    seed_tokens: list[str] = []
    seen_tokens: set[str] = set()
    token_sources = (
        intent.exact_terms
        if any(item.strip() for item in intent.exact_terms)
        else (*intent.semantic_terms, *(signal.value for signal in intent.signals))
    )
    for value in token_sources:
        for token in _identifier_tokens(str(value)):
            if token in seen_tokens:
                continue
            seen_tokens.add(token)
            seed_tokens.append(token)

    ranked: list[tuple[int, int, int, str]] = []
    seen_qns: set[str] = set()
    for position, row in enumerate(_candidate_rows(payload)):
        value = row.get("qualified_name", row.get("qn"))
        if not isinstance(value, str) or not value.strip():
            continue
        qn = value.strip()
        folded = qn.casefold()
        if folded in seen_qns:
            continue
        seen_qns.add(folded)
        file_path = row.get("file", row.get("file_path", ""))
        candidate_text = f"{qn} {file_path if isinstance(file_path, str) else ''}"
        candidate_tokens = set(_identifier_tokens(candidate_text))
        normalized = re.sub(r"[^a-z0-9]+", "", candidate_text.casefold())
        exact_match = int(
            bool(exact_targets)
            and any(target and target in normalized for target in exact_targets)
        )
        token_overlap = sum(1 for token in seed_tokens if token in candidate_tokens)
        ranked.append((-exact_match, -token_overlap, position, qn))

    ranked.sort()
    return tuple(item[3] for item in ranked[:limit])


def qualified_names_from_trace_payload(payload: object) -> tuple[str, ...]:
    found: list[str] = []
    seen: set[str] = set()

    def add_leg(leg: object) -> None:
        if not isinstance(leg, dict):
            return
        columns = leg.get("cols")
        groups = leg.get("groups")
        if not isinstance(columns, list) or not isinstance(groups, list):
            return
        for group in groups:
            if not isinstance(group, dict):
                continue
            prefix = group.get("qn_prefix")
            rows = group.get("rows")
            if not isinstance(rows, list):
                continue
            for row in rows:
                decoded = _decode_table_row(columns, row)
                if decoded is None:
                    continue
                name = decoded.get("name")
                if not isinstance(name, str) or not name.strip():
                    continue
                qn = (
                    f"{prefix}.{name}"
                    if isinstance(prefix, str) and prefix
                    else name
                )
                folded = qn.casefold()
                if folded in seen:
                    continue
                seen.add(folded)
                found.append(qn)

    if isinstance(payload, dict):
        add_leg(payload.get("callees"))
        add_leg(payload.get("callers"))
    return tuple(found)


def query_graph_arguments(
    qualified_names: tuple[str, ...],
    *,
    project: str,
    max_rows: int,
    depth: int = 2,
) -> list[dict[str, object]]:
    bounded_depth = max(1, min(depth, 2))
    relation = ":CALLS" if bounded_depth == 1 else f":CALLS*1..{bounded_depth}"
    arguments: list[dict[str, object]] = []
    for qualified_name in qualified_names:
        escaped = qualified_name.replace("\\", "\\\\").replace("'", "\\'")
        for direction in ("outbound", "inbound"):
            if direction == "outbound":
                where = f"a.qualified_name = '{escaped}'"
            else:
                where = f"b.qualified_name = '{escaped}'"
            query = (
                f"MATCH (a)-[{relation}]->(b) WHERE {where} "
                "RETURN a.qualified_name, a.file_path, a.start_line, "
                "b.qualified_name, b.file_path, b.start_line "
                f"LIMIT {max_rows}"
            )
            arguments.append(
                {
                    "project": project,
                    "query": query,
                    "max_rows": max_rows,
                    "max_output_tokens": 20000,
                    "format": "json",
                }
            )
    return arguments


def search_payload_from_query_graph(payloads: list[dict[str, object]]) -> dict[str, object]:
    rows: list[dict[str, object]] = []
    for payload in payloads:
        table_rows = payload.get("rows")
        if not isinstance(table_rows, list):
            continue
        for table_row in table_rows:
            if not isinstance(table_row, list) or len(table_row) < 6:
                continue
            for offset in (0, 3):
                qn = table_row[offset]
                file_path = table_row[offset + 1]
                line = table_row[offset + 2]
                if not isinstance(qn, str) or not isinstance(file_path, str):
                    continue
                row: dict[str, object] = {
                    "qn": qn,
                    "file": file_path,
                    "score": 1.0,
                }
                parsed_line = _optional_positive_int(line)
                if parsed_line is not None:
                    row["start_line"] = parsed_line
                rows.append(row)
    return {"rows": rows}


def trace_resolution_arguments(
    qualified_names: tuple[str, ...],
    *,
    project: str,
    limit: int,
) -> dict[str, object] | None:
    selected = [item for item in qualified_names if item.strip()][:limit]
    if not selected:
        return None
    pattern = "^(?:" + "|".join(re.escape(item) for item in selected) + ")$"
    return {
        "project": project,
        "qn_pattern": pattern,
        "limit": limit,
        "semantic_limit": 0,
        "max_output_tokens": 20000,
        "format": "json",
    }


def semantic_atomic_tokens(intent: SearchIntent, *, limit: int = 8) -> tuple[str, ...]:
    exact_values = [item for item in intent.exact_terms if item.strip()]
    values = (
        exact_values
        if exact_values
        else [
            *intent.semantic_terms,
            *(signal.value for signal in intent.signals),
        ]
    )
    found: list[str] = []
    seen: set[str] = set()
    for value in values:
        expanded = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(value))
        for token in re.split(r"[^A-Za-z0-9]+", expanded):
            atomic = token.casefold().strip()
            if len(atomic) < 2 or atomic in seen:
                continue
            seen.add(atomic)
            found.append(atomic)
            if len(found) >= limit:
                return tuple(found)
    return tuple(found)


def normalize_semantic_cosine_payload(payload: object) -> dict[str, object]:
    rows: list[dict[str, object]] = []
    for row in _candidate_rows(payload):
        normalized = dict(row)
        value = normalized.get("score")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            native = float(value)
            if math.isfinite(native):
                normalized["native_score"] = native
                normalized["score"] = max(0.0, min(1.0, (native + 1.0) / 2.0))
        rows.append(normalized)
    return {"rows": rows}


def _semantic_rrf_arguments(
    intent: SearchIntent,
    *,
    project: str,
    raw_limit: int,
) -> list[dict[str, object]]:
    tokens = semantic_atomic_tokens(intent)
    return [
        {
            "project": project,
            "limit": raw_limit,
            "semantic_limit": raw_limit,
            "max_output_tokens": 20000,
            "format": "json",
            "semantic_query": [token],
        }
        for token in tokens
    ]


def rrf_fuse_search_payloads(
    payloads: list[dict[str, object]],
    *,
    k: int = 60,
) -> dict[str, object]:
    fused: dict[str, dict[str, object]] = {}
    for payload in payloads:
        for rank, row in enumerate(_candidate_rows(payload), start=1):
            source = _canonical_source_ref(row) or ""
            qn = str(row.get("qualified_name", row.get("qn", ""))).strip()
            name = str(row.get("name", "")).strip()
            identity = f"{source}|{qn or name}".casefold()
            if not identity.strip("|"):
                continue
            contribution = 1.0 / (k + rank)
            native_score = row.get("score")
            current = fused.get(identity)
            if current is None:
                current = {
                    "row": dict(row),
                    "rrf_score_raw": 0.0,
                    "native_score": (
                        float(native_score)
                        if isinstance(native_score, (int, float))
                        and not isinstance(native_score, bool)
                        and math.isfinite(float(native_score))
                        else None
                    ),
                }
                fused[identity] = current
            current["rrf_score_raw"] = float(current["rrf_score_raw"]) + contribution
            if (
                isinstance(native_score, (int, float))
                and not isinstance(native_score, bool)
                and math.isfinite(float(native_score))
            ):
                previous = current.get("native_score")
                if previous is None or float(native_score) > float(previous):
                    current["native_score"] = float(native_score)

    ordered = sorted(
        fused.values(),
        key=lambda item: (
            -float(item["rrf_score_raw"]),
            str(item["row"].get("file", item["row"].get("file_path", ""))),
            str(item["row"].get("qualified_name", item["row"].get("qn", ""))),
        ),
    )
    max_rrf = max((float(item["rrf_score_raw"]) for item in ordered), default=1.0)
    rows: list[dict[str, object]] = []
    for rank, item in enumerate(ordered, start=1):
        row = dict(item["row"])
        row["native_score"] = item.get("native_score")
        row["rrf_score_raw"] = item["rrf_score_raw"]
        row["rrf_rank"] = rank
        row["score"] = float(item["rrf_score_raw"]) / max_rrf if max_rrf > 0 else 0.0
        rows.append(row)
    return {"rows": rows}


def _semantic_token_arguments(
    intent: SearchIntent,
    *,
    project: str,
    raw_limit: int,
) -> dict[str, object]:
    tokens = semantic_atomic_tokens(intent)
    arguments: dict[str, object] = {
        "project": project,
        "limit": raw_limit,
        "semantic_limit": raw_limit,
        "max_output_tokens": 20000,
        "format": "json",
    }
    if tokens:
        arguments["semantic_query"] = list(tokens)
    else:
        arguments["name_pattern"] = ".*"
    return arguments


def _search_arguments(
    intent: SearchIntent,
    *,
    project: str,
    raw_limit: int,
) -> dict[str, object]:
    semantic_terms = _unique(
        [
            *intent.semantic_terms,
            *intent.exact_terms,
            *(signal.value for signal in intent.signals),
        ]
    )[:16]
    exact_terms = [item for item in _unique(intent.exact_terms) if item.strip()][:8]
    arguments: dict[str, object] = {
        "project": project,
        "limit": raw_limit,
        "semantic_limit": raw_limit,
        "format": "json",
    }
    if semantic_terms:
        # Keep P0 semantic-only. Adding name_pattern would make search_graph emit
        # an independently ranked structural page and change the treatment.
        arguments["semantic_query"] = semantic_terms
    elif exact_terms:
        pattern = "|".join(re.escape(item) for item in exact_terms)
        arguments["name_pattern"] = f".*(?:{pattern}).*"
    else:
        arguments["name_pattern"] = ".*"
    return arguments


def _intent_token_alignment(
    intent: SearchIntent,
    *,
    row: dict[str, object],
    source_ref: str,
) -> float:
    exact_values = [item for item in intent.exact_terms if item.strip()]
    values = (
        exact_values
        if exact_values
        else [
            *intent.semantic_terms,
            *(signal.value for signal in intent.signals),
        ]
    )
    query_tokens: list[str] = []
    seen: set[str] = set()
    for value in values:
        for token in _identifier_tokens(str(value)):
            if token in seen:
                continue
            seen.add(token)
            query_tokens.append(token)
    if not query_tokens:
        return 0.0

    identity = " ".join(
        str(value)
        for value in (
            row.get("qualified_name", row.get("qn", "")),
            row.get("name", ""),
            source_ref,
        )
        if value
    )
    candidate_tokens = set(_identifier_tokens(identity))
    matched = sum(1 for token in query_tokens if token in candidate_tokens)
    return matched / len(query_tokens)


def _alignment_score(
    row: dict[str, object],
    *,
    rank: int,
    raw_count: int,
) -> tuple[float, str]:
    if "rrf_score_raw" in row:
        value = row.get("score")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            score = float(value)
            if math.isfinite(score):
                return max(0.0, min(1.0, score)), "rrf_normalized"
    value = row.get("score")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        score = float(value)
        if math.isfinite(score):
            return max(0.0, min(1.0, score)), "cbm_score_clamped"
    proxy = 1.0 - ((rank - 1) / max(1, raw_count))
    return max(0.0, min(1.0, proxy)), "stable_rank_proxy"


def _row_score(row: dict[str, object]) -> float:
    value = row.get("score")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        score = float(value)
        return score if math.isfinite(score) else 0.0
    return 0.0


def _knowledge_type(path: str) -> str:
    lowered = path.casefold()
    name = Path(path).name.casefold()
    if (
        "/test/" in lowered
        or "/tests/" in lowered
        or "/__tests__/" in lowered
        or ".test." in name
        or ".spec." in name
        or name.startswith("test_")
        or name.endswith("_test.py")
    ):
        return "tests"
    return "code"


def _is_implementation_source(path: str) -> bool:
    extension = Path(path).suffix.casefold()
    return extension in {
        ".c",
        ".cc",
        ".cpp",
        ".cs",
        ".dart",
        ".go",
        ".groovy",
        ".java",
        ".js",
        ".jsx",
        ".kt",
        ".kts",
        ".php",
        ".py",
        ".rb",
        ".rs",
        ".scala",
        ".swift",
        ".ts",
        ".tsx",
    } and _knowledge_type(path) == "code"


def _source_excerpt(
    workspace: Path,
    source_ref: str,
    *,
    line_start: int | None,
    line_end: int | None,
    fallback: str,
) -> str:
    root = workspace.resolve()
    path = (root / source_ref).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return fallback
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return fallback
    if not lines:
        return fallback
    start = max(1, line_start or 1)
    end = max(start, line_end or min(len(lines), start + 79))
    end = min(len(lines), min(end, start + 79))
    selected = "\n".join(lines[start - 1 : end]).strip()
    return selected or fallback


def _fallback_content(row: dict[str, object]) -> str:
    parts = [
        str(row.get(key, "")).strip()
        for key in ("label", "name", "qualified_name", "qn", "file", "file_path")
        if str(row.get(key, "")).strip()
    ]
    return " | ".join(parts) or "Codebase Memory search result"


def _optional_positive_int(value: object) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _unique(values: list[str] | tuple[str, ...]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for value in values:
        item = str(value).strip()
        folded = item.casefold()
        if not item or folded in seen:
            continue
        seen.add(folded)
        found.append(item)
    return found
