"""Architecture regressions for process-backed mutable staging and promotion."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from threading import Event

import pytest

from agentsorch.execution.adapters import (
    LIFECYCLE_EXECUTION_PERMISSIONS,
    CoderInvocation,
    CoderResult,
    LifecycleAdapterCompatibility,
    LifecycleProcessOptions,
    resolve_mutable_lifecycle_permissions,
)
from agentsorch.execution.lifecycle_process import ProcessBackedLifecycleExecutor
from agentsorch.execution.mutable import LocalMutableSource, MutablePolicyViolation, MutableSourceRequest
from agentsorch.lifecycle import ArtifactContract, ExecutionContextEnvelope
from agentsorch.lifecycle.configured import ConfiguredLifecycleRuntime
from agentsorch.lifecycle.execution_attempts import ExecutionAttemptStore
from agentsorch.lifecycle.state import DemandRepository
from agentsorch.models import CoderDefinition
from tests.test_scoped_mutable_execution import _assert_stop, _ready, _revise_handoff
from tests.test_technical_discovery_scoped_design import _demand, _source


@dataclass
class MutableSubprocessAdapter:
    """Deterministic local process adapter with explicit mutable compatibility."""

    canonical_workspace: Path
    mode: str = "success"
    on_run: Callable[[], None] | None = None
    adapter_id: str = "mutable-process-fixture"
    calls: int = 0
    workspaces: list[Path] = field(default_factory=list)
    canonical_untouched_before_return: list[bool] = field(default_factory=list)
    lifecycle_compatibility = LifecycleAdapterCompatibility(
        profile="test-mutable-staging-enforcement",
        governed_execution_supported=True,
        project_configuration_isolated=True,
        supported_permission_grants=("workspace_read", "workspace_write"),
        enforced_permission_denials=LIFECYCLE_EXECUTION_PERMISSIONS,
    )

    def build_lifecycle_invocation(
        self,
        definition: CoderDefinition,
        envelope: ExecutionContextEnvelope,
        *,
        prompt: str,
        workspace: Path,
        options: LifecycleProcessOptions,
    ) -> CoderInvocation:
        """Build a deterministic subprocess that edits only its current directory."""

        contract = envelope.expected_artifact_contracts[0]
        payload = {
            "status": "succeeded",
            "summary": "external mutable process completed",
            "outputs": {
                "changed_files": ["executor-claimed.py"],
                "artifacts": [
                    {
                        "contract_id": contract.id,
                        "contract_version": contract.version,
                        "payload": {
                            "unit_ref": envelope.scope_ref,
                            "change_refs": ["executor://untrusted-change"],
                            "validation_evidence_refs": [],
                            "limitations": [],
                        },
                        "provenance": {
                            "source_ref": "executor://untrusted-source",
                            "base_revision": "executor-chosen-base",
                        },
                    }
                ],
            },
        }
        statements = [
            "import json, os, pathlib, sys, time",
            "root = pathlib.Path.cwd()",
        ]
        if self.mode in {"success", "stale_state"}:
            statements += [
                "target = root / 'component/a/feature.py'",
                "target.parent.mkdir(parents=True, exist_ok=True)",
                "target.write_text('EXTERNAL = True\\n', encoding='utf-8')",
            ]
        elif self.mode == "out_of_scope":
            statements.append(
                "(root / 'outside.py').write_text('DENIED = True\\n', encoding='utf-8')"
            )
        elif self.mode == "traversal":
            statements.append(
                "(root.parent / 'escaped.py').write_text('ESCAPED = True\\n', encoding='utf-8')"
            )
        elif self.mode == "symlink":
            statements += [
                "target = root / 'component/a/link.py'",
                "target.parent.mkdir(parents=True, exist_ok=True)",
                "target.symlink_to('../../outside-target')",
            ]
        elif self.mode == "delete":
            statements.append("(root / 'component/a/existing.py').unlink()")
        elif self.mode == "rename":
            statements.append(
                "(root / 'component/a/existing.py').rename(root / 'component/a/renamed.py')"
            )
        elif self.mode == "timeout":
            statements.append("time.sleep(2)")
        if self.mode == "nonzero":
            statements.append("sys.exit(7)")
        elif self.mode == "malformed":
            statements.append("print('not-json')")
        else:
            statements.append(f"print({json.dumps(json.dumps(payload))})")
        return CoderInvocation(
            executor=definition.id,
            adapter=self.adapter_id,
            argv=(sys.executable, "-c", "; ".join(statements)),
            stdin=prompt,
            workspace=workspace,
            timeout_seconds=1 if self.mode == "timeout" else options.timeout_seconds,
            environment=dict(options.environment),
            cancel_file=options.cancel_file,
            inherit_ambient_environment=False,
            effective_permissions=resolve_mutable_lifecycle_permissions(envelope),
        )

    def run(self, invocation: CoderInvocation) -> CoderResult:
        """Run the process and capture whether canonical source was still untouched."""

        self.calls += 1
        self.workspaces.append(invocation.workspace)
        try:
            completed = subprocess.run(
                invocation.argv,
                cwd=invocation.workspace,
                input=invocation.stdin,
                capture_output=True,
                text=True,
                env=invocation.environment,
                timeout=invocation.timeout_seconds,
                check=False,
            )
            result = CoderResult(
                status="succeeded" if completed.returncode == 0 else "failed",
                returncode=completed.returncode,
                stdout=completed.stdout,
                stderr=completed.stderr,
                final_message=completed.stdout.strip(),
            )
        except subprocess.TimeoutExpired as exc:
            result = CoderResult(
                status="failed",
                returncode=None,
                stdout=str(exc.stdout or ""),
                stderr=str(exc.stderr or ""),
                final_message="timeout",
                timed_out=True,
            )
        self.canonical_untouched_before_return.append(
            not (self.canonical_workspace / "component/a/feature.py").exists()
        )
        if self.on_run is not None:
            self.on_run()
        if self.mode == "cancelled":
            return replace(result, status="cancelled", returncode=None, final_message="cancelled")
        return result


def _process_executor(tmp_path: Path, adapter: MutableSubprocessAdapter) -> ProcessBackedLifecycleExecutor:
    return ProcessBackedLifecycleExecutor(
        definition=CoderDefinition(
            id="mutable-process-fixture",
            adapter=adapter.adapter_id,
            command=sys.executable,
        ),
        adapter=adapter,
        workspace=(tmp_path / "unused-configured-workspace").resolve(),
        options=LifecycleProcessOptions(
            model="fixture-model",
            reasoning_effort="low",
            sandbox="workspace-write",
            timeout_seconds=10,
            environment={},
        ),
    )


def _run_external(
    runtime: ConfiguredLifecycleRuntime,
    resolver: object,
    source: LocalMutableSource,
    executor: ProcessBackedLifecycleExecutor,
    *,
    run_id: str = "external-mutable",
    read_scope: tuple[str, ...] = ("**",),
    expected_base_revision: str | None = None,
) -> object:
    repository = DemandRepository(runtime.workspace, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    return runtime.advance(
        demand=_demand(),
        sources=(_source(),),
        run_id=run_id,
        executor=executor,
        binding_availability={"fake-implementation": False, "governed-coder": True},
        context_resolver=resolver,  # type: ignore[arg-type]
        stage_instance_id=stage.id,
        mutable_source=MutableSourceRequest(
            source,
            read_scope,
            ("component/a/**",),
            expected_base_revision=expected_base_revision,
        ),
    )


def test_external_process_staging_change_becomes_proposal(tmp_path: Path) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    adapter = MutableSubprocessAdapter(source.workspace)
    result = _run_external(runtime, resolver, source, _process_executor(tmp_path, adapter))
    repository = DemandRepository(tmp_path, _demand().id)
    state = _assert_stop(repository)

    assert result.state == state
    assert adapter.calls == 1
    assert adapter.canonical_untouched_before_return == [True]
    assert adapter.workspaces[0] != source.workspace
    assert not adapter.workspaces[0].exists()
    assert (source.workspace / "component/a/feature.py").read_text(encoding="utf-8") == (
        "EXTERNAL = True\n"
    )
    event = next(e for e in reversed(repository.events.read_all()) if e.type == "execution.recorded")
    facts = event.payload["accepted_result"]["evidence"][0]
    assert facts["source_ref"] == source.source_ref
    assert facts["canonical_workspace_ref"] == source.workspace_ref
    assert facts["workspace_ref"] != source.workspace_ref
    assert facts["isolation_ref"]
    assert facts["touched_refs"] == ["component/a/feature.py"]
    assert facts["base_revision"]
    assert facts["change_checksum"]
    assert source.verify_change(facts)
    artifact = next(
        e.payload["artifact"]
        for e in reversed(repository.events.read_all())
        if e.type == "artifact.proposed"
    )
    assert artifact["payload"]["change_refs"] == [facts["change_ref"]]
    assert artifact["provenance"]["execution_ref"] == event.execution_id
    assert artifact["provenance"]["change_ref"] == facts["change_ref"]
    assert artifact["provenance"]["base_revision"] == facts["base_revision"]
    assert artifact["provenance"]["workspace_ref"] == facts["workspace_ref"]
    assert "base_manifest" not in facts
    assert "result_manifest" not in facts
    assert "base_manifest" not in artifact["provenance"]
    assert "result_manifest" not in artifact["provenance"]


def test_external_process_cannot_observe_file_outside_read_scope(tmp_path: Path) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    sentinel = source.workspace / "private/sentinel.txt"
    sentinel.parent.mkdir(parents=True)
    sentinel.write_text("NOT GOVERNED FOR READING\n", encoding="utf-8")
    adapter = MutableSubprocessAdapter(source.workspace)
    executor = _process_executor(tmp_path, adapter)
    original = adapter.build_lifecycle_invocation

    def scoped_invocation(*args: object, **kwargs: object) -> CoderInvocation:
        invocation = original(*args, **kwargs)  # type: ignore[arg-type]
        probe = "import pathlib, sys; sys.exit(23) if (pathlib.Path.cwd() / 'private/sentinel.txt').exists() else None; "
        return replace(
            invocation,
            argv=(invocation.argv[0], invocation.argv[1], probe + invocation.argv[2]),
        )

    adapter.build_lifecycle_invocation = scoped_invocation  # type: ignore[method-assign]
    _run_external(
        runtime,
        resolver,
        source,
        executor,
        read_scope=("component/a/**",),
    )

    assert adapter.calls == 1
    assert sentinel.read_text(encoding="utf-8") == "NOT GOVERNED FOR READING\n"
    repository = DemandRepository(tmp_path, _demand().id)
    state = _assert_stop(repository)
    stage = state.current_applicable_stage_instance("implementation", "A")
    event = next(
        item
        for item in reversed(repository.events.read_all())
        if item.type == "execution.recorded" and item.stage_instance_id == stage.id
    )
    facts = event.payload["accepted_result"]["evidence"][0]
    snapshot = json.loads(
        Path(str(facts["change_ref"]).removeprefix("file://")).read_text(
            encoding="utf-8"
        )
    )
    assert "private/sentinel.txt" in snapshot["base_manifest"]
    assert "private/sentinel.txt" in snapshot["result_manifest"]


@pytest.mark.parametrize("mode", ["out_of_scope", "traversal", "symlink", "delete", "rename"])
def test_observed_unsafe_staging_change_is_rejected_without_promotion(
    tmp_path: Path, mode: str
) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    existing = source.workspace / "component/a/existing.py"
    existing.parent.mkdir(parents=True, exist_ok=True)
    existing.write_text("ORIGINAL = True\n", encoding="utf-8")
    before = source.manifest()
    adapter = MutableSubprocessAdapter(source.workspace, mode=mode)

    _run_external(runtime, resolver, source, _process_executor(tmp_path, adapter))

    state = _assert_stop(DemandRepository(tmp_path, _demand().id), proposals=0)
    assert source.manifest() == before
    assert state.execution_refs[-1]["status"] == "policy_violation"
    assert not (source.workspace / "outside.py").exists()


@pytest.mark.parametrize("mode", ["nonzero", "timeout", "cancelled", "malformed"])
def test_unsuccessful_external_process_leaves_canonical_workspace_unchanged(
    tmp_path: Path, mode: str
) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    before = source.manifest()
    adapter = MutableSubprocessAdapter(source.workspace, mode=mode)

    _run_external(runtime, resolver, source, _process_executor(tmp_path, adapter))

    state = _assert_stop(DemandRepository(tmp_path, _demand().id), proposals=0)
    assert source.manifest() == before
    assert state.execution_refs[-1]["status"] == "failed"


def test_stale_handoff_rejects_external_result_before_promotion(tmp_path: Path) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    repository = DemandRepository(tmp_path, _demand().id)
    before = source.manifest()
    adapter = MutableSubprocessAdapter(
        source.workspace,
        mode="stale_state",
        on_run=lambda: _revise_handoff(runtime, repository),
    )

    with pytest.raises(MutablePolicyViolation, match="inputs_changed"):
        _run_external(runtime, resolver, source, _process_executor(tmp_path, adapter))

    assert source.manifest() == before
    _assert_stop(repository, proposals=0)


def test_stale_requested_base_rejects_before_process_invocation(tmp_path: Path) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    expected = source.revision
    drift = source.workspace / "component/a/drift.py"
    drift.parent.mkdir(parents=True, exist_ok=True)
    drift.write_text("DRIFT = True\n", encoding="utf-8")
    adapter = MutableSubprocessAdapter(source.workspace)

    with pytest.raises(MutablePolicyViolation, match="base_revision_changed"):
        _run_external(
            runtime,
            resolver,
            source,
            _process_executor(tmp_path, adapter),
            expected_base_revision=expected,
        )

    assert adapter.calls == 0
    assert not (source.workspace / "component/a/feature.py").exists()


def test_stale_canonical_state_rejects_result_application(tmp_path: Path) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    drift = source.workspace / "component/a/drift.py"
    drift.parent.mkdir(parents=True, exist_ok=True)
    adapter = MutableSubprocessAdapter(
        source.workspace,
        on_run=lambda: drift.write_text("DRIFT = True\n", encoding="utf-8"),
    )

    with pytest.raises(MutablePolicyViolation, match="base_revision_changed"):
        _run_external(runtime, resolver, source, _process_executor(tmp_path, adapter))

    repository = DemandRepository(tmp_path, _demand().id)
    assert adapter.calls == 1
    assert drift.read_text(encoding="utf-8") == "DRIFT = True\n"
    assert not (source.workspace / "component/a/feature.py").exists()
    _assert_stop(repository, proposals=0)


def test_adapter_missing_one_mutable_denial_fails_before_process(
    tmp_path: Path,
) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    adapter = MutableSubprocessAdapter(source.workspace)
    adapter.lifecycle_compatibility = LifecycleAdapterCompatibility(
        profile="missing-network-denial",
        governed_execution_supported=True,
        project_configuration_isolated=True,
        supported_permission_grants=("workspace_read", "workspace_write"),
        enforced_permission_denials=tuple(
            item for item in LIFECYCLE_EXECUTION_PERMISSIONS if item != "network"
        ),
    )
    before = source.manifest()

    _run_external(runtime, resolver, source, _process_executor(tmp_path, adapter))

    state = _assert_stop(DemandRepository(tmp_path, _demand().id), proposals=0)
    assert adapter.calls == 0
    assert source.manifest() == before
    assert state.execution_refs[-1]["status"] == "failed"


def test_runtime_observed_change_set_overrides_executor_claims(tmp_path: Path) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    adapter = MutableSubprocessAdapter(source.workspace)
    _run_external(runtime, resolver, source, _process_executor(tmp_path, adapter))
    repository = DemandRepository(tmp_path, _demand().id)
    event = next(
        item
        for item in reversed(repository.events.read_all())
        if item.type == "execution.recorded"
        and item.stage_instance_id
        == repository.current().current_applicable_stage_instance(
            "implementation", "A"
        ).id
    )
    accepted = event.payload["accepted_result"]

    assert "changed_files" not in accepted["outputs"]
    assert accepted["evidence"][0]["touched_refs"] == ["component/a/feature.py"]
    assert "executor-claimed.py" not in json.dumps(accepted)
    assert "executor://untrusted-source" not in json.dumps(accepted)


def test_concurrent_attempt_is_fenced_before_second_process_or_apply(
    tmp_path: Path,
) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    entered = Event()
    release = Event()
    second_started = Event()

    def hold_source_lock() -> None:
        entered.set()
        assert release.wait(10)

    adapter = MutableSubprocessAdapter(source.workspace, on_run=hold_source_lock)
    executor = _process_executor(tmp_path, adapter)

    def concurrent_attempt() -> object:
        second_started.set()
        return _run_external(
            runtime,
            resolver,
            source,
            executor,
            run_id="concurrent-external",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(_run_external, runtime, resolver, source, executor)
        assert entered.wait(10)
        second = pool.submit(concurrent_attempt)
        assert second_started.wait(10)
        assert not second.done()
        release.set()
        first.result(timeout=20)
        second.result(timeout=20)

    repository = DemandRepository(tmp_path, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    assert adapter.calls == 1
    assert source.mutations == 1
    assert sum(
        event.type == "execution.recorded" and event.stage_instance_id == stage.id
        for event in repository.events.read_all()
    ) == 1
    _assert_stop(repository)


def test_repeated_external_attempt_cannot_double_apply(tmp_path: Path) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    adapter = MutableSubprocessAdapter(source.workspace)
    executor = _process_executor(tmp_path, adapter)
    _run_external(runtime, resolver, source, executor)
    first_revision = source.revision
    first_mutations = source.mutations

    _run_external(runtime, resolver, source, executor, run_id="repeat-external")

    assert adapter.calls == 1
    assert source.revision == first_revision
    assert source.mutations == first_mutations
    _assert_stop(DemandRepository(tmp_path, _demand().id))


def test_crash_after_promotion_before_execution_event_recovers_without_rerun(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    adapter = MutableSubprocessAdapter(source.workspace)
    executor = _process_executor(tmp_path, adapter)
    original_append = DemandRepository._append_locked
    interrupted = False

    def interrupt_execution_event(
        repository: DemandRepository, **kwargs: object
    ) -> object:
        nonlocal interrupted
        if kwargs.get("event_type") == "execution.recorded" and not interrupted:
            interrupted = True
            raise RuntimeError("simulated crash before execution.recorded")
        return original_append(repository, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(DemandRepository, "_append_locked", interrupt_execution_event)
    with pytest.raises(RuntimeError, match="before execution.recorded"):
        _run_external(runtime, resolver, source, executor)

    repository = DemandRepository(tmp_path, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    attempt = ExecutionAttemptStore(repository.directory).latest(stage.id)
    assert interrupted
    assert adapter.calls == 1
    assert attempt is not None and attempt.accepted_result is not None
    assert not any(
        e.type == "execution.recorded" and e.stage_instance_id == stage.id
        for e in repository.events.read_all()
    )
    assert (source.workspace / "component/a/feature.py").read_text(encoding="utf-8") == (
        "EXTERNAL = True\n"
    )
    mutations = source.mutations
    assert attempt.expired(now="2100-01-01T00:00:00+00:00")

    monkeypatch.setattr(DemandRepository, "_append_locked", original_append)
    monkeypatch.setattr(
        "agentsorch.lifecycle.execution_attempts.utc_now",
        lambda: "2100-01-01T00:00:00+00:00",
    )
    _run_external(runtime, resolver, source, executor, run_id="mutable-recovery")
    _assert_stop(repository)
    assert adapter.calls == 1
    assert source.mutations == mutations
    assert sum(
        e.type == "execution.recorded" and e.stage_instance_id == stage.id
        for e in repository.events.read_all()
    ) == 1


def test_crash_during_promotion_recovers_staged_result_without_rerun(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    adapter = MutableSubprocessAdapter(source.workspace)
    executor = _process_executor(tmp_path, adapter)
    original_replace = source._replace_promoted_file
    interrupted = False

    def interrupt_after_atomic_replace(relative: str, content: bytes) -> None:
        nonlocal interrupted
        original_replace(relative, content)
        if not interrupted:
            interrupted = True
            raise RuntimeError("simulated crash during promotion")

    monkeypatch.setattr(source, "_replace_promoted_file", interrupt_after_atomic_replace)
    with pytest.raises(RuntimeError, match="during promotion"):
        _run_external(runtime, resolver, source, executor)

    repository = DemandRepository(tmp_path, _demand().id)
    stage = repository.current().current_applicable_stage_instance("implementation", "A")
    assert adapter.calls == 1
    assert interrupted
    assert not any(
        event.type == "execution.recorded" and event.stage_instance_id == stage.id
        for event in repository.events.read_all()
    )

    monkeypatch.setattr(source, "_replace_promoted_file", original_replace)
    mutations = source.mutations
    _run_external(runtime, resolver, source, executor, run_id="partial-promotion-recovery")

    assert adapter.calls == 1
    assert source.mutations == mutations
    assert sum(
        event.type == "execution.recorded" and event.stage_instance_id == stage.id
        for event in repository.events.read_all()
    ) == 1
    _assert_stop(repository)

    _run_external(runtime, resolver, source, executor, run_id="repeat-recovery")
    assert adapter.calls == 1
    assert source.mutations == mutations
    assert sum(
        e.type == "execution.recorded" and e.stage_instance_id == stage.id
        for e in repository.events.read_all()
    ) == 1


def test_replay_after_external_promotion_has_no_process_or_filesystem_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime, resolver, _, source = _ready(tmp_path)
    adapter = MutableSubprocessAdapter(source.workspace)
    _run_external(runtime, resolver, source, _process_executor(tmp_path, adapter))
    repository = DemandRepository(tmp_path, _demand().id)
    state = repository.current()
    before = {
        str(path): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in tmp_path.rglob("*")
        if path.is_file()
    }

    monkeypatch.setattr(adapter, "run", lambda *_: (_ for _ in ()).throw(AssertionError()))
    assert repository.replay().checksum == state.checksum
    after = {
        str(path): (path.read_bytes(), path.stat().st_mtime_ns)
        for path in tmp_path.rglob("*")
        if path.is_file()
    }
    assert adapter.calls == 1
    assert after == before


def test_interrupted_promotion_recovers_idempotently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "source"
    root.mkdir()
    for name in ("one.py", "two.py"):
        (root / name).write_text("BEFORE = True\n", encoding="utf-8")
    source = LocalMutableSource(root)
    coordinates = source.resolve(read_scope=("**",), write_scope=("**",))
    with source.staging_workspace() as staging:
        before = staging.manifest()
        (staging.workspace / "one.py").write_text("AFTER_ONE = True\n", encoding="utf-8")
        (staging.workspace / "two.py").write_text("AFTER_TWO = True\n", encoding="utf-8")
        staged = staging.resolve(
            read_scope=("**",), write_scope=("**",), base_revision=coordinates.base_revision
        )
        envelope = ExecutionContextEnvelope.create(
            execution_id="promotion-execution",
            demand_id="promotion-demand",
            lifecycle_instance_id="promotion-lifecycle",
            stage_instance_id="promotion-stage",
            run_id="promotion-run",
            base_state_version=1,
            base_state_checksum="sha256:state",
            objective="promote two files",
            capability_grants=("code-editing",),
            role_profile_ref="role://promotion-test",
            role_profile_version=1,
            context_view_ref="context-view://promotion-test",
            context_view_checksum="sha256:context-view",
            expected_artifact_contract=ArtifactContract(id="implementation-result", version=1),
            effective_permissions={"workspace_read": True, "workspace_write": True},
            scope_ref="unit",
            source_ref=staged.source_ref,
            workspace_ref=staged.workspace_ref,
            base_revision=staged.base_revision,
            read_scope=staged.read_scope,
            write_scope=staged.write_scope,
            isolation_ref=staged.isolation_ref,
        )
        facts = staging.change(
            before=before,
            envelope=envelope,
            allow_deletes=False,
            canonical_workspace_ref=source.workspace_ref,
            canonical_base_manifest=source.manifest(),
        )

    original = source._replace_promoted_file
    calls = 0

    def interrupt_after_first(path: str, content: bytes) -> None:
        nonlocal calls
        original(path, content)
        calls += 1
        if calls == 1:
            raise RuntimeError("simulated promotion interruption")

    monkeypatch.setattr(source, "_replace_promoted_file", interrupt_after_first)
    with pytest.raises(RuntimeError, match="interruption"):
        source.promote(facts)
    monkeypatch.setattr(source, "_replace_promoted_file", original)

    recovered = source.promote(facts)
    mutations = source.mutations
    repeated = source.promote(facts)
    assert recovered["status"] == repeated["status"] == "completed"
    assert source.mutations == mutations
    assert source.revision == facts["result_revision"]


def test_promotion_intermediate_directory_symlink_race_cannot_escape(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "source"
    target = root / "component/a/feature.py"
    target.parent.mkdir(parents=True)
    target.write_text("BEFORE = True\n", encoding="utf-8")
    outside = tmp_path / "outside"
    (outside / "a").mkdir(parents=True)
    outside_target = outside / "a/feature.py"
    outside_target.write_text("OUTSIDE = True\n", encoding="utf-8")
    source = LocalMutableSource(root)
    coordinates = source.resolve(read_scope=("**",), write_scope=("component/a/**",))
    with source.staging_workspace() as staging:
        before = staging.manifest()
        (staging.workspace / "component/a/feature.py").write_text(
            "AFTER = True\n", encoding="utf-8"
        )
        staged = staging.resolve(read_scope=("**",), write_scope=("component/a/**",))
        envelope = ExecutionContextEnvelope.create(
            execution_id="race-execution",
            demand_id="race-demand",
            lifecycle_instance_id="race-lifecycle",
            stage_instance_id="race-stage",
            run_id="race-run",
            base_state_version=1,
            base_state_checksum="sha256:state",
            objective="prove descriptor-relative promotion",
            capability_grants=("code-editing",),
            role_profile_ref="role://promotion-test",
            role_profile_version=1,
            context_view_ref="context-view://promotion-test",
            context_view_checksum="sha256:context-view",
            expected_artifact_contract=ArtifactContract(
                id="implementation-result", version=1
            ),
            effective_permissions={"workspace_read": True, "workspace_write": True},
            scope_ref="unit",
            source_ref=staged.source_ref,
            workspace_ref=staged.workspace_ref,
            base_revision=coordinates.base_revision,
            read_scope=staged.read_scope,
            write_scope=staged.write_scope,
            isolation_ref=staged.isolation_ref,
        )
        facts = staging.change(
            before=before,
            envelope=envelope,
            allow_deletes=False,
            canonical_workspace_ref=source.workspace_ref,
            canonical_base_manifest=source.manifest(),
        )

    original_replace = __import__("os").replace
    raced = False

    def race_replace(src: object, dst: object, *args: object, **kwargs: object) -> None:
        nonlocal raced
        if kwargs.get("src_dir_fd") is not None and not raced:
            raced = True
            (root / "component").rename(root / "component-pinned")
            (root / "component").symlink_to(outside, target_is_directory=True)
        original_replace(src, dst, *args, **kwargs)

    monkeypatch.setattr("agentsorch.execution.mutable.os.replace", race_replace)
    with pytest.raises(MutablePolicyViolation):
        source.promote(facts)

    assert raced
    assert outside_target.read_text(encoding="utf-8") == "OUTSIDE = True\n"
