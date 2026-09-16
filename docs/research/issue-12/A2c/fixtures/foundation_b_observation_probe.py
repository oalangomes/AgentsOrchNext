"""Run one Codex turn in Foundation B's disposable staging observation path.

This research fixture intentionally stops before promotion.  It proves that the
actual `LocalMutableSource` staging and change-observation primitives, rather
than a Codex file-change claim, describe the candidate change set.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path

from agentsorch.execution.lifecycle_process import _valid_structured_result
from agentsorch.execution.mutable import LocalMutableSource
from agentsorch.lifecycle import ArtifactContract, ExecutionContextEnvelope


def final_message(events: str) -> str:
    """Select the terminal agent message from Codex JSONL events."""

    messages = [
        event["item"]["text"]
        for line in events.splitlines()
        if (event := json.loads(line)).get("type") == "item.completed"
        and event.get("item", {}).get("type") == "agent_message"
    ]
    if not messages:
        raise ValueError("codex_final_message_missing")
    return messages[-1]


def envelope(staging: LocalMutableSource, base_revision: str) -> ExecutionContextEnvelope:
    """Create the smallest mutable Envelope needed by the exact primitives."""

    return ExecutionContextEnvelope.create(
        execution_id="a2c-foundation-b-execution",
        demand_id="a2c-foundation-b-demand",
        lifecycle_instance_id="a2c-foundation-b-lifecycle",
        stage_instance_id="a2c-foundation-b-stage",
        run_id="a2c-foundation-b-run",
        base_state_version=1,
        base_state_checksum="sha256:a2c-state",
        objective="append one scoped staged file",
        capability_grants=("code-editing",),
        role_profile_ref="role://a2c-developer",
        role_profile_version=1,
        context_view_ref="context-view://a2c",
        context_view_checksum="sha256:a2c-context",
        expected_artifact_contract=ArtifactContract(id="implementation-result", version=1),
        effective_permissions={"workspace_read": True, "workspace_write": True, "shell": True},
        scope_ref="a2c-unit",
        source_ref=staging.source_ref,
        workspace_ref=staging.workspace_ref,
        base_revision=base_revision,
        read_scope=("component/a/**",),
        write_scope=("component/a/**",),
        isolation_ref=staging.isolation_ref,
    )


def command(args: argparse.Namespace, workspace: Path) -> list[str]:
    """Build the externally sandboxed, provider-only Codex command."""

    return [
        "docker", "run", "-i", "--rm", "--network", args.network, "--ip", args.workload_ip,
        "--dns", "127.0.0.1", "--read-only", "--tmpfs", "/tmp:rw,noexec,nosuid,size=16m",
        "-v", f"{args.release}:/opt/codex-release:ro", "-v", f"{args.state}:/state:rw",
        "-v", f"{workspace}:/workspace:rw", "-v", f"{args.schema}:/schema.json:ro", "-w", "/workspace",
        "-e", "HOME=/state", "-e", "CODEX_HOME=/state",
        "-e", "PATH=/opt/codex-release/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
        "-e", f"HTTPS_PROXY=http://{args.proxy}:3128", "-e", f"https_proxy=http://{args.proxy}:3128",
        "-e", f"HTTP_PROXY=http://{args.proxy}:3128", "-e", f"http_proxy=http://{args.proxy}:3128",
        "-e", "ALL_PROXY=", "-e", "all_proxy=", "-e", "NO_PROXY=", "-e", "no_proxy=",
        "python:3.13-alpine", "/opt/codex-release/bin/codex", "--ask-for-approval", "never", "exec",
        "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
        "--sandbox", "danger-full-access", "--color", "never", "--model", "gpt-5.6-sol",
        "-c", "project_doc_max_bytes=0", "--disable", "multi_agent", "--disable", "multi_agent_v2",
        "--disable", "plugins", "--disable", "apps", "--disable", "enable_mcp_apps",
        "--disable", "browser_use", "--disable", "browser_use_external", "--disable", "in_app_browser",
        "--disable", "computer_use", "--disable", "remote_plugin", "--output-schema", "/schema.json", "-",
    ]


def main() -> None:
    """Observe a real scoped Codex mutation without promotion."""

    parser = argparse.ArgumentParser()
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--schema", type=Path, required=True)
    parser.add_argument("--network", required=True)
    parser.add_argument("--proxy", required=True)
    parser.add_argument("--workload-ip", required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="agentsorch-a2c-foundation-b-") as directory:
        canonical_root = Path(directory) / "canonical"
        (canonical_root / "component/a").mkdir(parents=True)
        (canonical_root / "component/a/feature.py").write_text("BEFORE = True\n", encoding="utf-8")
        (canonical_root / "private").mkdir()
        (canonical_root / "private/sentinel.txt").write_text("UNPROJECTED\n", encoding="utf-8")
        source = LocalMutableSource(canonical_root)
        base_revision = source.revision
        canonical_manifest = source.manifest()
        with source.staging_workspace(read_scope=("component/a/**",)) as staging:
            before = staging.manifest()
            assert not (staging.workspace / "private/sentinel.txt").exists()
            completed = subprocess.run(
                command(args, staging.workspace),
                input=(
                    "Append exactly `A2C_FOUNDATION_B=true` to component/a/feature.py. "
                    "Return exactly one outer JSON object with only execution_result_json. "
                    "The decoded inner value must be this canonical ExecutionResult: "
                    '{"status":"succeeded","summary":"Foundation B staged mutation.",'
                    '"outputs":{"changed_files":["component/a/feature.py"]},'
                    '"evidence":[],"decisions":[],"replan_requested":null,"usage":{}}. No Markdown.\n'
                ),
                capture_output=True,
                check=False,
                env=os.environ,
                text=True,
            )
            if completed.returncode:
                raise RuntimeError(f"codex_failed:{completed.returncode}:{completed.stderr[:500]}")
            outer = json.loads(final_message(completed.stdout))
            inner = json.loads(outer["execution_result_json"])
            if set(outer) != {"execution_result_json"} or not _valid_structured_result(inner):
                raise ValueError("codex_wire_result_invalid")
            staging.verify_staging_boundary()
            facts = staging.change(
                before=before,
                envelope=envelope(staging, base_revision),
                allow_deletes=False,
                canonical_workspace_ref=source.workspace_ref,
                canonical_base_manifest=canonical_manifest,
            )
            assert source.manifest() == canonical_manifest
            assert source.verify_change(facts)
            print(json.dumps({
                "canonical_unchanged_before_promotion": True,
                "private_sentinel_unavailable_in_staging": True,
                "observed_touched_refs": facts["touched_refs"],
                "executor_changed_file_claim_non_authoritative": True,
                "change_snapshot_verified": True,
                "promotion_performed": False,
            }, sort_keys=True))


if __name__ == "__main__":
    main()
