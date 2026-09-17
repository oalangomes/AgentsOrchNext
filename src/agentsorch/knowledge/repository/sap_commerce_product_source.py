"""Local SAP Commerce product-baseline materialization.

The provider treats an installed/extracted SAP Commerce distribution as a
versioned knowledge source independent from project Git. It never mutates or
copies the distribution and excludes ``hybris/bin/custom`` from the product
source checksum by construction.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
import re
import stat
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from agentsorch.knowledge.repository.indexing import DEFAULT_INCLUDE_PATTERNS
from agentsorch.knowledge.repository.sources import (
    MaterializedRepository,
    RepositorySourceRequest,
)


SAP_COMMERCE_PRODUCT_PROVIDER_ID = "sap-commerce-product"
SAP_COMMERCE_PRODUCT_REVISION_SCHEME = "sap-commerce-version"
SAP_COMMERCE_PRODUCT_EXTRA_INCLUDE_PATTERNS = (
    "*.impex",
    "*.zul",
    "*.jsp",
    "*.jspf",
    "*.tag",
    "*.css",
)
SAP_COMMERCE_PRODUCT_SOURCE_PATTERNS = tuple(
    dict.fromkeys((*DEFAULT_INCLUDE_PATTERNS, *SAP_COMMERCE_PRODUCT_EXTRA_INCLUDE_PATTERNS))
)

_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class SapCommerceProductBaselineSourceError(ValueError):
    """Raised when a SAP Commerce product baseline cannot be proven safely."""


class SapCommerceProductBaselineSourceProvider:
    """Expose a local SAP Commerce product distribution as a versioned source."""

    provider_id = SAP_COMMERCE_PRODUCT_PROVIDER_ID

    @contextmanager
    def materialize(
        self,
        request: RepositorySourceRequest,
    ) -> Iterator[MaterializedRepository]:
        """Yield a proven read-only SAP Commerce product baseline workspace."""

        if request.branch is not None:
            raise SapCommerceProductBaselineSourceError(
                "SAP Commerce product baselines do not have Git branches"
            )
        version = _product_version(request.revision)
        workspace = Path(request.source).expanduser().resolve(strict=True)
        if not workspace.is_dir():
            raise SapCommerceProductBaselineSourceError(
                f"SAP Commerce product source is not a directory: {request.source}"
            )
        platform = workspace / "hybris" / "bin" / "platform"
        if not platform.is_dir():
            raise SapCommerceProductBaselineSourceError(
                "SAP Commerce product source must contain hybris/bin/platform"
            )

        source_checksum = sap_commerce_product_source_checksum(workspace)
        repository = request.repository or f"sap-commerce/{version}"
        yield MaterializedRepository(
            workspace=workspace,
            repository=repository,
            branch=None,
            revision=version,
            provider=self.provider_id,
            source_ref=f"sap-commerce://{version}",
            revision_scheme=SAP_COMMERCE_PRODUCT_REVISION_SCHEME,
            source_checksum=source_checksum,
        )


def sap_commerce_product_source_checksum(workspace: Path) -> str:
    """Hash every source kind the baseline indexer may admit outside project custom."""

    root = workspace.resolve(strict=True)
    bin_root = root / "hybris" / "bin"
    if not bin_root.is_dir():
        raise SapCommerceProductBaselineSourceError(
            "SAP Commerce product source must contain hybris/bin"
        )

    digest = hashlib.sha256()
    eligible = 0
    for current, raw_dirnames, raw_filenames in os.walk(
        bin_root,
        topdown=True,
        followlinks=False,
    ):
        current_path = Path(current)
        dirnames = sorted(raw_dirnames)
        filenames = sorted(raw_filenames)

        if current_path == bin_root:
            dirnames = [name for name in dirnames if name.casefold() != "custom"]

        for name in dirnames:
            candidate = current_path / name
            if candidate.is_symlink():
                relative = candidate.relative_to(root).as_posix()
                raise SapCommerceProductBaselineSourceError(
                    "SAP Commerce product source contains a symlinked source directory: "
                    f"{relative}"
                )
        raw_dirnames[:] = dirnames

        for name in filenames:
            path = current_path / name
            try:
                relative = path.relative_to(root).as_posix()
            except ValueError as exc:
                raise SapCommerceProductBaselineSourceError(
                    "SAP Commerce product source escaped its workspace"
                ) from exc
            if _is_custom_path(relative) or not _matches_source(relative):
                continue
            if path.is_symlink():
                raise SapCommerceProductBaselineSourceError(
                    f"SAP Commerce product source contains a symlinked source file: {relative}"
                )
            try:
                stat_result = path.stat(follow_symlinks=False)
            except OSError as exc:
                raise SapCommerceProductBaselineSourceError(
                    f"unable to stat SAP Commerce product source: {relative}"
                ) from exc
            if not stat.S_ISREG(stat_result.st_mode):
                continue
            digest.update(relative.encode("utf-8"))
            digest.update(b"\0")
            digest.update(str(stat_result.st_size).encode("ascii"))
            digest.update(b"\0")
            try:
                with path.open("rb") as handle:
                    while True:
                        chunk = handle.read(128 * 1024)
                        if not chunk:
                            break
                        digest.update(chunk)
            except OSError as exc:
                raise SapCommerceProductBaselineSourceError(
                    f"unable to read SAP Commerce product source: {relative}"
                ) from exc
            digest.update(b"\0")
            eligible += 1

    if eligible == 0:
        raise SapCommerceProductBaselineSourceError(
            "SAP Commerce product source contains no eligible baseline source files"
        )
    return "sha256:" + digest.hexdigest()


def _product_version(value: str | None) -> str:
    if value is None or not value.strip():
        raise SapCommerceProductBaselineSourceError(
            "SAP Commerce product baseline requires revision=<commerce suite version>"
        )
    version = value.strip()
    if _VERSION_RE.fullmatch(version) is None:
        raise SapCommerceProductBaselineSourceError(
            f"invalid SAP Commerce product version: {version!r}"
        )
    return version


def _is_custom_path(relative: str) -> bool:
    normalized = relative.casefold()
    return normalized == "hybris/bin/custom" or normalized.startswith("hybris/bin/custom/")


def _matches_source(relative: str) -> bool:
    name = Path(relative).name
    return any(
        fnmatch.fnmatch(name, pattern) or fnmatch.fnmatch(relative, pattern)
        for pattern in SAP_COMMERCE_PRODUCT_SOURCE_PATTERNS
    )
