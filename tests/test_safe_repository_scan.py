from __future__ import annotations

import os
from pathlib import Path

import pytest

from agentsorch.knowledge.repository import safe_scan as safe_repository_scan
from agentsorch.knowledge.repository.safe_scan import scan_repository_text


def _scan(root: Path, **overrides: int) -> safe_repository_scan.SafeScanResult:
    limits = {
        "max_files": 10,
        "max_file_bytes": 100,
        "max_total_bytes": 1_000,
        **overrides,
    }
    return scan_repository_text(
        root,
        include_patterns=("*.txt",),
        exclude_patterns=("excluded",),
        **limits,
    )


def test_safe_scan_reads_valid_regular_file(tmp_path: Path) -> None:
    (tmp_path / "valid.txt").write_text("valid evidence", encoding="utf-8")

    result = _scan(tmp_path)

    assert [(item.relative, item.content) for item in result.sources] == [
        ("valid.txt", "valid evidence")
    ]
    assert result.bytes_read == len(b"valid evidence")
    assert result.discovered_files == 1
    assert result.evaluated_files == 1
    assert result.unvisited_files == 0
    assert result.truncated is False


def test_safe_scan_preserves_include_and_exclude_filters(tmp_path: Path) -> None:
    (tmp_path / "ignored.py").write_text("ignored", encoding="utf-8")
    excluded = tmp_path / "excluded"
    excluded.mkdir()
    (excluded / "hidden.txt").write_text("hidden", encoding="utf-8")
    (tmp_path / "visible.txt").write_text("visible", encoding="utf-8")

    result = _scan(tmp_path)

    assert [item.relative for item in result.sources] == ["visible.txt"]
    assert result.skipped == {"excluded": 1, "not_included": 1}


def test_safe_scan_rejects_symlink(tmp_path: Path) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-secret.txt"
    outside.write_text("secret", encoding="utf-8")
    (tmp_path / "linked.txt").symlink_to(outside)

    result = _scan(tmp_path)

    assert result.sources == ()
    assert result.skipped["unsafe_path_or_symlink"] == 1


def test_safe_scan_rejects_parent_escape(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside.txt"
    outside.write_text("outside", encoding="utf-8")
    monkeypatch.setattr(
        safe_repository_scan,
        "_repository_paths",
        lambda workspace: ("../" + outside.name,),
    )

    result = _scan(tmp_path)

    assert result.sources == ()
    assert result.skipped["invalid_path"] == 1


def test_safe_scan_audits_per_file_limit(tmp_path: Path) -> None:
    (tmp_path / "large.txt").write_bytes(b"x" * 101)

    result = _scan(tmp_path, max_file_bytes=100)

    assert result.sources == ()
    assert result.skipped["max_file_bytes"] == 1
    assert result.truncation_reasons == ("max_file_bytes",)


def test_safe_scan_never_exceeds_total_byte_limit(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_bytes(b"a" * 60)
    (tmp_path / "b.txt").write_bytes(b"b" * 60)

    result = _scan(tmp_path, max_total_bytes=100)

    assert result.bytes_read == 60
    assert [item.relative for item in result.sources] == ["a.txt"]
    assert result.skipped["max_total_bytes"] == 1
    assert result.truncated is True


def test_safe_scan_audits_max_files_and_partial_coverage(tmp_path: Path) -> None:
    for name in ("a.txt", "b.txt", "c.txt"):
        (tmp_path / name).write_text(name, encoding="utf-8")

    result = _scan(tmp_path, max_files=1)

    assert [item.relative for item in result.sources] == ["a.txt"]
    assert result.discovered_files == 3
    assert result.evaluated_files == 2
    assert result.unvisited_files == 1
    assert result.eligible_files == 2
    assert result.skipped["max_files"] == 1
    assert result.audit_mapping()["truncated"] is True


def test_safe_scan_isolates_io_failure_and_keeps_other_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "b.txt").write_text("b", encoding="utf-8")
    original = safe_repository_scan._read_regular_file

    def fail_one(path: Path, *, limit: int) -> bytes | None:
        if path.name == "a.txt":
            raise OSError("simulated read error")
        return original(path, limit=limit)

    monkeypatch.setattr(safe_repository_scan, "_read_regular_file", fail_one)

    result = _scan(tmp_path)

    assert [item.relative for item in result.sources] == ["b.txt"]
    assert result.skipped["io_error"] == 1


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="platform has no O_NOFOLLOW")
def test_safe_reader_uses_no_follow_when_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "valid.txt"
    path.write_text("valid", encoding="utf-8")
    original_open = os.open
    flags_seen: list[int] = []

    def recording_open(target: Path, flags: int) -> int:
        flags_seen.append(flags)
        return original_open(target, flags)

    monkeypatch.setattr(os, "open", recording_open)

    _scan(tmp_path)

    assert flags_seen and flags_seen[0] & os.O_NOFOLLOW
