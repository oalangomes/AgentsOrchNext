"""Governed local mutable source, staging, and promotion boundaries.

Local filesystem identities are adapter proofs, not universal workspace semantics.
External executors receive only disposable staging workspaces; the runtime observes
their changes and owns verification and promotion to the canonical target.
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Protocol, runtime_checkable

from agentsorch.contracts import ExecutionResult, content_checksum
from agentsorch.file_lock import ProcessFileLock
from agentsorch.lifecycle.definitions import ExecutionContextEnvelope


class MutablePolicyViolation(ValueError):
    """A denied operation, never an ordinary artifact correction."""


@runtime_checkable
class StagingWorkspaceExecutor(Protocol):
    """Executor that can be bound to a runtime-owned staging workspace."""

    def execute_in_workspace(
        self,
        envelope: ExecutionContextEnvelope,
        workspace: Path,
    ) -> ExecutionResult:
        """Execute one immutable Envelope in exactly the supplied workspace."""


def _identity(path: Path) -> str:
    stat = path.stat()
    if not path.is_dir():
        raise MutablePolicyViolation("resource_not_directory")
    return f"{stat.st_dev}:{stat.st_ino}"


def _path(value: str) -> str:
    path = PurePosixPath(value)
    if (
        not value
        or value == "."
        or path.is_absolute()
        or ".." in path.parts
        or "\\" in value
        or ":" in value
        or str(path) != value
    ):
        raise MutablePolicyViolation("invalid_relative_source_path")
    return value


def scope_contains(scopes: tuple[str, ...], path: str) -> bool:
    """Exact paths or explicit recursive directory scopes; no free-form globs."""
    _path(path)
    for scope in scopes:
        if scope == "**":
            return True
        prefix = scope.removesuffix("/**")
        _path(prefix)
        if "*" in prefix or "?" in prefix or "[" in prefix:
            raise MutablePolicyViolation("unsupported_source_scope")
        if path == prefix or (scope.endswith("/**") and path.startswith(prefix + "/")):
            return True
    return False


@dataclass(frozen=True)
class ResolvedMutableSource:
    """Verified local adapter coordinates used to compose Envelope v5."""

    source_ref: str
    workspace_ref: str
    base_revision: str
    read_scope: tuple[str, ...]
    write_scope: tuple[str, ...]
    isolation_ref: str | None = None


@dataclass(frozen=True)
class MutableSourceRequest:
    """Invocation input; resolved under the source lock before Envelope creation."""

    adapter: LocalMutableSource
    read_scope: tuple[str, ...]
    write_scope: tuple[str, ...]
    expected_base_revision: str | None = None
    secret_environment: tuple[str, ...] = ()


class LocalMutableSource:
    """Real source files with content-addressed change snapshots and OS locks."""

    def __init__(self, source: Path, workspace: Path | None = None) -> None:
        """Initialize the LocalMutableSource."""
        self.source = source.resolve(strict=True)
        self.workspace = (workspace or source).resolve(strict=True)
        self.source_identity = _identity(self.source)
        self.workspace_identity = _identity(self.workspace)
        self.source_ref = f"local-source://{self.source_identity}"
        self.workspace_ref = f"local-workspace://{self.workspace_identity}"
        isolated = self.source_identity != self.workspace_identity
        if isolated and (
            self.source in self.workspace.parents or self.workspace in self.source.parents
        ):
            raise MutablePolicyViolation("nested_workspace_is_not_isolation")
        self.isolation_ref = (
            f"local-isolation://{self.source_identity}/{self.workspace_identity}"
            if isolated
            else None
        )
        self.store = (
            self.source.parent / f".agentsorch-source-{self.source_identity.replace(':', '-')}"
        )
        self.mutations = 0

    def isolate(
        self,
        destination: Path,
        *,
        read_scope: tuple[str, ...] = ("**",),
    ) -> LocalMutableSource:
        """Create a scope-projected isolated mutable workspace."""

        manifest = self.manifest()
        destination.mkdir(parents=True)
        for relative in manifest:
            if not scope_contains(read_scope, relative):
                continue
            content = self.read_bytes(relative)
            if content_checksum(content.hex()) != manifest[relative]:
                raise MutablePolicyViolation("source_base_revision_changed")
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        if self.manifest() != manifest:
            raise MutablePolicyViolation("source_base_revision_changed")
        return LocalMutableSource(self.source, destination)

    @contextmanager
    def staging_workspace(
        self,
        *,
        read_scope: tuple[str, ...] = ("**",),
    ) -> Iterator[LocalMutableSource]:
        """Materialize and dispose one isolated scope-projected workspace."""

        self.store.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix="staging-", dir=self.store
        ) as directory:
            destination = Path(directory) / "workspace"
            yield self.isolate(destination, read_scope=read_scope)

    def verify_staging_boundary(self) -> None:
        """Reject writes that escaped the disposable staging workspace root."""

        if self.isolation_ref is None:
            raise MutablePolicyViolation("mutable_staging_isolation_missing")
        root = self.workspace.parent
        for path in root.iterdir():
            if path != self.workspace:
                raise MutablePolicyViolation("mutable_staging_path_escape")

    def verify_identity(self) -> None:
        """Verify that source and workspace identities remain stable."""
        if (
            _identity(self.source) != self.source_identity
            or _identity(self.workspace) != self.workspace_identity
        ):
            raise MutablePolicyViolation("mutable_resource_identity_changed")

    def manifest(self) -> dict[str, str]:
        """Return the current content-addressed workspace manifest."""
        self.verify_identity()
        files: dict[str, str] = {}
        for path in sorted(self.workspace.rglob("*")):
            if path.is_symlink():
                raise MutablePolicyViolation("source_symlink_not_permitted")
            if path.is_dir():
                continue
            if not path.is_file() or path.stat().st_nlink != 1:
                raise MutablePolicyViolation("source_alias_or_special_file_not_permitted")
            files[path.relative_to(self.workspace).as_posix()] = content_checksum(
                path.read_bytes().hex()
            )
        return files

    @property
    def revision(self) -> str:
        """Return the current workspace revision checksum."""
        return content_checksum(self.manifest())

    def resolve(
        self,
        *,
        read_scope: tuple[str, ...],
        write_scope: tuple[str, ...],
        base_revision: str | None = None,
    ) -> ResolvedMutableSource:
        """Resolve the requested value."""
        for scope in (*read_scope, *write_scope):
            scope_contains((scope,), "scope-probe")
        if not read_scope or not write_scope:
            raise MutablePolicyViolation("empty_mutable_scope")
        return ResolvedMutableSource(
            self.source_ref,
            self.workspace_ref,
            base_revision or self.revision,
            read_scope,
            write_scope,
            self.isolation_ref,
        )

    @contextmanager
    def locked(self, *, allow_isolated_parallel: bool) -> Iterator[None]:
        """Lock the mutable resource according to isolation policy."""
        self.verify_identity()
        if os.name != "posix":
            raise MutablePolicyViolation("safe_local_mutation_unavailable")
        # Host-wide namespace keyed by verified OS identity, independent of the
        # caller's Demand directory, source alias, mount locator or TMPDIR.
        locks = Path("/tmp/agentsorch-mutable-locks") / str(os.getuid()) / self.source_identity
        # All non-isolated scopes serialize conservatively. Base revision never
        # partitions locks: a revision change must not permit concurrent writes.
        with ProcessFileLock(locks / "source.lock", shared=allow_isolated_parallel):
            key = self.workspace_identity.replace(":", "-")
            with ProcessFileLock(locks / f"workspace-{key}.lock"):
                self.verify_identity()
                yield

    def verify(self, coordinates: ResolvedMutableSource) -> None:
        """Verify the addressed mutable resource."""
        actual = (self.source_ref, self.workspace_ref, self.isolation_ref)
        expected = (coordinates.source_ref, coordinates.workspace_ref, coordinates.isolation_ref)
        if actual != expected:
            raise MutablePolicyViolation("unverified_mutable_coordinates")
        if self.revision != coordinates.base_revision:
            raise MutablePolicyViolation("source_base_revision_changed")

    @contextmanager
    def _opened_file(self, path: str, *, write: bool) -> Iterator[int]:
        """Pin every directory and reject symlink/hardlink races before writing.

        This local adapter requires descriptor-relative no-follow IO. Other
        platforms need an equivalent adapter proof, not a lexical-path fallback.
        """
        parts = PurePosixPath(_path(path)).parts
        if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
            raise MutablePolicyViolation("safe_local_mutation_unavailable")
        directory = os.open(self.workspace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            info = os.fstat(directory)
            if f"{info.st_dev}:{info.st_ino}" != self.workspace_identity:
                raise MutablePolicyViolation("mutable_resource_identity_changed")
            for part in parts[:-1]:
                if write:
                    try:
                        os.mkdir(part, dir_fd=directory)
                    except FileExistsError:
                        pass
                child = os.open(
                    part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory
                )
                os.close(directory)
                directory = child
            flags = os.O_NOFOLLOW | (os.O_WRONLY | os.O_CREAT if write else os.O_RDONLY)
            descriptor = os.open(parts[-1], flags, 0o600, dir_fd=directory)
            try:
                info = os.fstat(descriptor)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise MutablePolicyViolation("source_alias_or_special_file_not_permitted")
                yield descriptor
            finally:
                os.close(descriptor)
        except OSError as exc:
            raise MutablePolicyViolation("unsafe_source_path") from exc
        finally:
            os.close(directory)

    def read(self, path: str) -> str:
        """Read the addressed value through the governed boundary."""
        with (
            self._opened_file(path, write=False) as descriptor,
            os.fdopen(os.dup(descriptor), "r", encoding="utf-8") as stream,
        ):
            return stream.read()

    def read_bytes(self, path: str) -> bytes:
        """Read bytes through the same pinned no-follow boundary."""

        with self._opened_file(path, write=False) as descriptor:
            chunks: list[bytes] = []
            while chunk := os.read(descriptor, 1024 * 1024):
                chunks.append(chunk)
            return b"".join(chunks)

    def write(self, path: str, content: str) -> None:
        """Write the addressed value through the governed boundary."""
        with self._opened_file(path, write=True) as descriptor:
            os.ftruncate(descriptor, 0)
            with os.fdopen(os.dup(descriptor), "w", encoding="utf-8") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        self.mutations += 1

    def change(
        self,
        *,
        before: dict[str, str],
        envelope: ExecutionContextEnvelope,
        allow_deletes: bool = True,
        canonical_workspace_ref: str | None = None,
        canonical_base_manifest: dict[str, str] | None = None,
    ) -> dict[str, object]:
        """Materialize verifiable change facts for governed mutations."""
        observed_after = self.manifest()
        touched = sorted(
            path
            for path in before.keys() | observed_after.keys()
            if before.get(path) != observed_after.get(path)
        )
        if not touched:
            raise MutablePolicyViolation("source_change_missing")
        if any(not scope_contains(envelope.write_scope, path) for path in touched):
            raise MutablePolicyViolation("write_scope_violation")
        deleted = sorted(path for path in touched if path not in observed_after)
        if deleted and not allow_deletes:
            raise MutablePolicyViolation("source_delete_or_rename_not_permitted")
        base_manifest = dict(canonical_base_manifest or before)
        if content_checksum(base_manifest) != envelope.base_revision:
            raise MutablePolicyViolation("source_base_revision_changed")
        if any(
            not scope_contains(envelope.read_scope, path)
            or base_manifest.get(path) != checksum
            for path, checksum in before.items()
        ):
            raise MutablePolicyViolation("staging_read_projection_invalid")
        result_manifest = dict(base_manifest)
        for path in touched:
            if path in observed_after:
                result_manifest[path] = observed_after[path]
            else:
                result_manifest.pop(path, None)
        revision = content_checksum(result_manifest)
        public_facts: dict[str, object] = {
            "source_ref": envelope.source_ref,
            "workspace_ref": envelope.workspace_ref,
            "canonical_workspace_ref": canonical_workspace_ref or envelope.workspace_ref,
            "base_revision": envelope.base_revision,
            "result_revision": revision,
            "touched_refs": touched,
            "file_checksums": {p: observed_after.get(p) for p in touched},
            "base_file_checksums": {p: base_manifest.get(p) for p in touched},
            "base_manifest_checksum": content_checksum(base_manifest),
            "result_manifest_checksum": content_checksum(result_manifest),
            "isolation_ref": envelope.isolation_ref,
        }
        snapshot_payload = {
            "schema_version": 2,
            "facts": public_facts,
            "base_manifest": base_manifest,
            "result_manifest": result_manifest,
        }
        checksum = content_checksum(snapshot_payload)
        snapshot = self.store / "changes" / checksum.removeprefix("sha256:")
        snapshot.mkdir(parents=True, exist_ok=True)
        for path in touched:
            if path in observed_after:
                target = snapshot / "files" / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(self.read_bytes(path))
        manifest = snapshot / "manifest.json"
        _write_json_atomic(manifest, snapshot_payload)
        return {
            **public_facts,
            "change_ref": manifest.as_uri(),
            "change_checksum": checksum,
        }

    def promote(self, facts: dict[str, object]) -> dict[str, object]:
        """Recover or apply one verified observed change exactly once.

        Deletes and renames are not representable by the current mutable policy,
        so promotion only atomically replaces or creates regular files. A durable
        prepared journal makes an interrupted multi-file promotion deterministic:
        every current file must still match either its before or after checksum,
        and re-entry rolls the same content-addressed snapshot forward.
        """

        if not self.verify_change(facts):
            raise MutablePolicyViolation("unverifiable_source_change")
        if facts.get("source_ref") != self.source_ref:
            raise MutablePolicyViolation("promotion_source_mismatch")
        if facts.get("canonical_workspace_ref") != self.workspace_ref:
            raise MutablePolicyViolation("promotion_workspace_mismatch")
        touched = _string_list(facts.get("touched_refs"), "promotion_touched_refs_invalid")
        snapshot = self._change_snapshot(facts)
        before = _checksum_mapping(
            snapshot.get("base_manifest"), "promotion_base_manifest_invalid"
        )
        after = _checksum_mapping(
            snapshot.get("result_manifest"), "promotion_result_manifest_invalid"
        )
        if any(path not in after for path in touched):
            raise MutablePolicyViolation("source_delete_or_rename_not_permitted")
        change_checksum = str(facts.get("change_checksum", ""))
        journal_path = (
            self.store
            / "promotions"
            / f"{change_checksum.removeprefix('sha256:')}.json"
        )
        expected_journal: dict[str, object] = {
            "schema_version": 1,
            "status": "prepared",
            "change_checksum": change_checksum,
            "change_ref": facts.get("change_ref"),
            "canonical_workspace_ref": self.workspace_ref,
            "base_revision": facts.get("base_revision"),
            "result_revision": facts.get("result_revision"),
            "touched_refs": list(touched),
        }
        if journal_path.is_file():
            journal = _read_json_object(journal_path)
            if any(
                journal.get(key) != value
                for key, value in expected_journal.items()
                if key != "status"
            ):
                raise MutablePolicyViolation("promotion_journal_mismatch")
        else:
            if self.revision != facts.get("base_revision"):
                raise MutablePolicyViolation("source_base_revision_changed")
            _write_json_atomic(journal_path, expected_journal)
            journal = expected_journal

        current = self.manifest()
        if journal.get("status") == "completed":
            if current != after:
                raise MutablePolicyViolation("completed_promotion_state_changed")
            return journal
        self._verify_recoverable_promotion(current=current, before=before, after=after)
        snapshot_directory = (
            self.store / "changes" / change_checksum.removeprefix("sha256:")
        )
        for relative in touched:
            expected = after[relative]
            if current.get(relative) == expected:
                continue
            staged = snapshot_directory / "files" / relative
            if not staged.is_file():
                raise MutablePolicyViolation("promotion_content_missing")
            self._replace_promoted_file(relative, staged.read_bytes())
            self.mutations += 1
            current = self.manifest()
            self._verify_recoverable_promotion(current=current, before=before, after=after)
        if current != after or self.revision != facts.get("result_revision"):
            raise MutablePolicyViolation("promotion_result_revision_mismatch")
        completed = {**expected_journal, "status": "completed"}
        _write_json_atomic(journal_path, completed)
        return completed

    @staticmethod
    def _verify_recoverable_promotion(
        *,
        current: dict[str, str],
        before: dict[str, str],
        after: dict[str, str],
    ) -> None:
        """Reject state that is neither the base nor a valid partial roll-forward."""

        if not set(before).issubset(after) or not set(before).issubset(current):
            raise MutablePolicyViolation("promotion_canonical_state_changed")
        if not set(current).issubset(after):
            raise MutablePolicyViolation("promotion_canonical_state_changed")
        for path, checksum in current.items():
            if checksum not in {before.get(path), after.get(path)}:
                raise MutablePolicyViolation("promotion_canonical_state_changed")

    def _replace_promoted_file(self, relative: str, content: bytes) -> None:
        """Atomically replace through pinned descriptor-relative parent directories."""

        parts = PurePosixPath(_path(relative)).parts
        if not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
            raise MutablePolicyViolation("safe_local_mutation_unavailable")
        parent = os.open(
            self.workspace, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
        )
        temporary = f".{parts[-1]}.{uuid.uuid4().hex}.tmp"
        try:
            root = os.fstat(parent)
            if f"{root.st_dev}:{root.st_ino}" != self.workspace_identity:
                raise MutablePolicyViolation("mutable_resource_identity_changed")
            for part in parts[:-1]:
                try:
                    os.mkdir(part, dir_fd=parent)
                except FileExistsError:
                    pass
                child = os.open(
                    part,
                    os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,
                    dir_fd=parent,
                )
                os.close(parent)
                parent = child
            target_before = _regular_entry_identity(parent, parts[-1])
            descriptor = os.open(
                temporary,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o600,
                dir_fd=parent,
            )
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            if _regular_entry_identity(parent, parts[-1]) != target_before:
                raise MutablePolicyViolation("promotion_target_changed")
            os.replace(
                temporary,
                parts[-1],
                src_dir_fd=parent,
                dst_dir_fd=parent,
            )
            os.fsync(parent)
        except OSError as exc:
            raise MutablePolicyViolation("unsafe_promotion_target") from exc
        finally:
            try:
                os.unlink(temporary, dir_fd=parent)
            except FileNotFoundError:
                pass
            finally:
                os.close(parent)

    def _change_snapshot(self, facts: dict[str, object]) -> dict[str, object]:
        """Load and authenticate the durable, complete operational change snapshot."""

        checksum = facts.get("change_checksum")
        if not isinstance(checksum, str) or not checksum.startswith("sha256:"):
            raise MutablePolicyViolation("change_snapshot_checksum_invalid")
        manifest = (
            self.store / "changes" / checksum.removeprefix("sha256:") / "manifest.json"
        )
        if facts.get("change_ref") != manifest.as_uri() or not manifest.is_file():
            raise MutablePolicyViolation("change_snapshot_ref_invalid")
        snapshot = _read_json_object(manifest)
        if snapshot.get("schema_version") != 2 or content_checksum(snapshot) != checksum:
            raise MutablePolicyViolation("change_snapshot_invalid")
        expected_facts = {
            key: value
            for key, value in facts.items()
            if key not in {"change_ref", "change_checksum"}
        }
        if snapshot.get("facts") != expected_facts:
            raise MutablePolicyViolation("change_snapshot_facts_mismatch")
        before = _checksum_mapping(
            snapshot.get("base_manifest"), "change_snapshot_base_manifest_invalid"
        )
        after = _checksum_mapping(
            snapshot.get("result_manifest"), "change_snapshot_result_manifest_invalid"
        )
        if facts.get("base_manifest_checksum") != content_checksum(before):
            raise MutablePolicyViolation("change_snapshot_base_checksum_mismatch")
        if facts.get("result_manifest_checksum") != content_checksum(after):
            raise MutablePolicyViolation("change_snapshot_result_checksum_mismatch")
        if facts.get("base_revision") != content_checksum(before):
            raise MutablePolicyViolation("change_snapshot_base_revision_mismatch")
        if facts.get("result_revision") != content_checksum(after):
            raise MutablePolicyViolation("change_snapshot_result_revision_mismatch")
        touched = _string_list(
            facts.get("touched_refs"), "change_snapshot_touched_refs_invalid"
        )
        expected_touched = tuple(
            sorted(
                path
                for path in before.keys() | after.keys()
                if before.get(path) != after.get(path)
            )
        )
        if touched != expected_touched:
            raise MutablePolicyViolation("change_snapshot_touched_refs_mismatch")
        if facts.get("file_checksums") != {
            path: after.get(path) for path in touched
        } or facts.get("base_file_checksums") != {
            path: before.get(path) for path in touched
        }:
            raise MutablePolicyViolation("change_snapshot_file_checksums_mismatch")
        return snapshot

    def verify_change(self, facts: dict[str, object]) -> bool:
        """Return whether persisted change facts remain verifiable."""
        try:
            snapshot = self._change_snapshot(facts)
            checksums = facts.get("file_checksums")
            if not isinstance(checksums, dict):
                return False
            checksum = str(facts["change_checksum"])
            directory = self.store / "changes" / checksum.removeprefix("sha256:")
            for path, digest in checksums.items():
                file = directory / "files" / _path(str(path))
                if digest is not None and (
                    not file.is_file()
                    or content_checksum(file.read_bytes().hex()) != digest
                ):
                    return False
            return bool(snapshot)
        except (KeyError, OSError, ValueError, TypeError, MutablePolicyViolation):
            return False


def _string_list(value: object, diagnostic: str) -> tuple[str, ...]:
    """Return validated unique governed relative paths."""

    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise MutablePolicyViolation(diagnostic)
    result = tuple(_path(item) for item in value)
    if len(result) != len(set(result)):
        raise MutablePolicyViolation(diagnostic)
    return result


def _regular_entry_identity(directory: int, name: str) -> tuple[int, int] | None:
    """Return one regular single-link entry identity without following links."""

    try:
        info = os.stat(name, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise MutablePolicyViolation("unsafe_promotion_target")
    return (info.st_dev, info.st_ino)


def _checksum_mapping(value: object, diagnostic: str) -> dict[str, str]:
    """Return a validated path-to-checksum manifest."""

    if not isinstance(value, dict):
        raise MutablePolicyViolation(diagnostic)
    result: dict[str, str] = {}
    for key, checksum in value.items():
        if not isinstance(key, str) or not isinstance(checksum, str):
            raise MutablePolicyViolation(diagnostic)
        result[_path(key)] = checksum
    return result


def _read_json_object(path: Path) -> dict[str, object]:
    """Read one strict JSON object used by the promotion journal."""

    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise MutablePolicyViolation("promotion_journal_invalid")
    return {str(key): item for key, item in value.items()}


def _write_json_atomic(path: Path, value: object) -> None:
    """Durably replace one local operational JSON record."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


class MutableCapabilities:
    """The fake receives operations, never authority to amend its contract."""

    def __init__(
        self,
        source: LocalMutableSource,
        envelope: ExecutionContextEnvelope,
        *,
        fenced_write: Callable[[Callable[[], None]], None],
        secret_values: tuple[str, ...] = (),
    ) -> None:
        """Initialize the MutableCapabilities."""
        self._source = source
        self._grants = frozenset(envelope.capability_grants)
        self._read_scope = envelope.read_scope
        self._write_scope = envelope.write_scope
        self._writable = envelope.effective_permissions.get("workspace_write") is True
        self._fenced_write = fenced_write
        self._secret_values = secret_values
        self._envelope = envelope
        self._expected_manifest = source.manifest()
        if content_checksum(self._expected_manifest) != envelope.base_revision:
            raise MutablePolicyViolation("source_base_revision_changed")
        self._before = dict(self._expected_manifest)
        self.change_facts: dict[str, object] = {}
        self.used: list[str] = []

    def _assert_expected_source(self) -> dict[str, str]:
        actual = self._source.manifest()
        if actual != self._expected_manifest:
            raise MutablePolicyViolation("mutable_source_state_changed")
        return actual

    @staticmethod
    def _content_checksum(content: str) -> str:
        return content_checksum(content.encode("utf-8").hex())

    def require(self, capability: str) -> None:
        """Require a capability grant before an operation."""
        if capability not in self._grants:
            raise MutablePolicyViolation("unauthorized_capability")
        self.used.append(capability)

    def read(self, path: str) -> str:
        """Read the addressed value through the governed boundary."""
        self.require("inspect-targeted-source")
        if not scope_contains(self._read_scope, path):
            raise MutablePolicyViolation("read_scope_violation")
        self._assert_expected_source()
        content = self._source.read(path)
        if self._content_checksum(content) != self._expected_manifest.get(path):
            raise MutablePolicyViolation("mutable_source_state_changed")
        self._assert_expected_source()
        return content

    def write(self, path: str, content: str) -> None:
        """Write the addressed value through the governed boundary."""
        self.require("code-editing")
        if not self._writable or not scope_contains(self._write_scope, path):
            raise MutablePolicyViolation("write_scope_violation")
        if any(value in content or value in path for value in self._secret_values):
            raise MutablePolicyViolation("secret_in_source_write")

        def write() -> None:
            self._assert_expected_source()
            expected_after = dict(self._expected_manifest)
            expected_after[path] = self._content_checksum(content)
            self._source.write(path, content)
            actual_after = self._source.manifest()
            if actual_after != expected_after:
                raise MutablePolicyViolation("mutable_source_state_changed")
            self._expected_manifest = expected_after

        self._fenced_write(write)

    def finish(self) -> dict[str, object]:
        """Finalize and verify governed mutation facts."""
        self._assert_expected_source()
        self.change_facts = self._source.change(before=self._before, envelope=self._envelope)
        expected_touched = sorted(
            path
            for path in self._before.keys() | self._expected_manifest.keys()
            if self._before.get(path) != self._expected_manifest.get(path)
        )
        if (
            self.change_facts.get("result_revision")
            != content_checksum(self._expected_manifest)
            or self.change_facts.get("touched_refs") != expected_touched
            or self.change_facts.get("file_checksums")
            != {path: self._expected_manifest.get(path) for path in expected_touched}
        ):
            raise MutablePolicyViolation("mutable_source_state_changed")
        self._assert_expected_source()
        return dict(self.change_facts)

    def failure_facts(self) -> tuple[dict[str, object], ...]:
        """Retain accepted governed writes without absorbing external drift."""
        touched = sorted(
            path
            for path in self._before.keys() | self._expected_manifest.keys()
            if self._before.get(path) != self._expected_manifest.get(path)
        )
        if not touched:
            return ()
        return (
            {
                "source_ref": self._envelope.source_ref,
                "workspace_ref": self._envelope.workspace_ref,
                "base_revision": self._envelope.base_revision,
                "result_revision": content_checksum(self._expected_manifest),
                "touched_refs": touched,
                "file_checksums": {
                    path: self._expected_manifest.get(path) for path in touched
                },
                "isolation_ref": self._envelope.isolation_ref,
            },
        )


@dataclass(frozen=True)
class FakeMutableOperation:
    """Describe one deterministic mutable fake operation."""
    capability: str
    path: str = ""
    content: str = ""


@dataclass
class DeterministicMutableFake:
    """A scripted coder with real capability-mediated writes; no CLI integration."""

    operations: tuple[FakeMutableOperation, ...]
    result: ExecutionResult = field(
        default_factory=lambda: ExecutionResult(status="succeeded", summary="source changed")
    )
    calls: int = 0
    envelopes: list[ExecutionContextEnvelope] = field(default_factory=list)
    on_enter: Callable[[], None] | None = None
    on_operation_complete: Callable[[FakeMutableOperation], None] | None = None
    result_factory: (
        Callable[[ExecutionContextEnvelope, dict[str, object]], ExecutionResult] | None
    ) = None

    def execute(self, envelope: ExecutionContextEnvelope) -> ExecutionResult:
        """Execute the configured operation."""
        raise MutablePolicyViolation("mutable_fake_requires_governed_capabilities")

    def execute_mutable(
        self, envelope: ExecutionContextEnvelope, capabilities: MutableCapabilities
    ) -> ExecutionResult:
        """Execute the deterministic fake through governed mutable capabilities."""
        self.calls += 1
        self.envelopes.append(envelope)
        if self.on_enter is not None:
            self.on_enter()
        for operation in self.operations:
            if operation.capability == "code-editing":
                capabilities.write(operation.path, operation.content)
            elif operation.capability == "inspect-targeted-source":
                capabilities.read(operation.path)
            else:
                capabilities.require(operation.capability)
            if self.on_operation_complete is not None:
                self.on_operation_complete(operation)
        facts = capabilities.finish()
        if self.result_factory is not None:
            return self.result_factory(envelope, facts)
        return self.result
