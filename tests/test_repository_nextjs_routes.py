from __future__ import annotations

from pathlib import Path

from agentsorch.knowledge.repository.framework import (
    FrameworkEvidence,
    RouteEvidence,
    extract_framework_evidence,
)
from agentsorch.knowledge.repository.indexing import RepositoryIndexConfig, RepositoryIndexer
from agentsorch.knowledge.repository.structure import default_structural_symbol_extractors


def test_next_pages_api_dynamic_route_is_derived_from_module_provenance() -> None:
    content = (
        "export default function handler(req, res) {\n"
        "  res.status(200).json({ slug: req.query.slug });\n"
        "}\n"
    )

    evidence = extract_framework_evidence(
        "typescript",
        content,
        (),
        source_symbol="apps.web.pages.api.post.[...slug].handler",
        line_start=27,
    )

    assert evidence == FrameworkEvidence(
        routes=(
            RouteEvidence(
                source_symbol="apps.web.pages.api.post.[...slug]",
                http_method=None,
                path="/api/post/[...slug]",
                framework="nextjs",
                mechanism="pages-api-filesystem",
                line=None,
                resolution="framework_convention",
            ),
        )
    )


def test_next_pages_api_index_maps_to_api_root_without_inventing_http_method() -> None:
    evidence = extract_framework_evidence(
        "javascript",
        "export default function handler(req, res) { res.end('ok'); }\n",
        (),
        source_symbol="pages.api.index.handler",
        line_start=1,
    )

    assert evidence.routes == (
        RouteEvidence(
            source_symbol="pages.api.index",
            http_method=None,
            path="/api",
            framework="nextjs",
            mechanism="pages-api-filesystem",
            line=None,
            resolution="framework_convention",
        ),
    )


def test_next_pages_api_semantics_fail_closed_outside_pages_api() -> None:
    evidence = extract_framework_evidence(
        "typescript",
        "export default function handler() {}\n",
        (),
        source_symbol="pages.dashboard.handler",
        line_start=1,
    )

    assert evidence == FrameworkEvidence()


def test_next_pages_api_module_resolution_ignores_comment_declarations() -> None:
    content = """/*
function users() {}
*/
export default (req, res) => res.status(200).json({ ok: true });
"""

    evidence = extract_framework_evidence(
        "typescript",
        content,
        (),
        source_symbol="pages.api.users",
        line_start=1,
    )

    assert evidence.routes == (
        RouteEvidence(
            source_symbol="pages.api.users",
            http_method=None,
            path="/api/users",
            framework="nextjs",
            mechanism="pages-api-filesystem",
            line=None,
            resolution="framework_convention",
        ),
    )


def test_repository_indexer_persists_next_pages_api_route_for_src_pages(tmp_path: Path) -> None:
    route_dir = tmp_path / "src" / "pages" / "api" / "users"
    route_dir.mkdir(parents=True)
    source = route_dir / "[id].ts"
    source.write_text(
        """import type { NextApiRequest, NextApiResponse } from 'next';

export default function handler(req: NextApiRequest, res: NextApiResponse) {
  res.status(200).json({ id: req.query.id });
}
""",
        encoding="utf-8",
    )

    indexer = RepositoryIndexer(
        RepositoryIndexConfig(
            repository="acme/next-app",
            branch="main",
            revision="next-pages-api-regression",
        ),
        symbol_extractors=default_structural_symbol_extractors(),
    )
    result = indexer.index(tmp_path)

    documents = [item for item in result.documents if item.path == "src/pages/api/users/[id].ts"]
    assert documents
    routes = {
        route
        for document in documents
        for route in document.evidence.behavior.routes
        if route.framework == "nextjs"
    }
    assert routes == {
        RouteEvidence(
            source_symbol="pages.api.users.[id]",
            http_method=None,
            path="/api/users/[id]",
            framework="nextjs",
            mechanism="pages-api-filesystem",
            line=None,
            resolution="framework_convention",
        )
    }
    assert result.changes.removal_detection_complete is True
