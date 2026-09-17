#!/usr/bin/env python3
"""Run one AC-12d corpus: one lexical acquisition, then persisted R0/R1 replays."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Mapping
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
NATIVE_ROOT = ROOT / "benchmarks" / "006" / "native"
BASE_CONFIG = ROOT / "benchmarks" / "006" / "config"
CAPTURE_ROOT = ROOT / "benchmarks" / "120" / "capture-replay"
MANIFEST = ROOT / "docs" / "benchmarks" / "benchmark-120-primary-scorer-manifest.json"
SCENARIOS = HERE / "scenarios.json"
PROVIDER = "solr-knowledge"
PROTOCOL = "reranking-r0-r1-v1"


class BenchmarkError(RuntimeError):
    """Fail-closed AC-12d benchmark error."""


def _args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--corpus", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    return parser.parse_args()


def _load_json(path: Path) -> dict[str, object]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise BenchmarkError(f"{path} must contain a JSON object")
    return value


def _mapping(value: object, field: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise BenchmarkError(f"{field} must be an object")
    return value


def _list(value: object, field: str) -> list[object]:
    if not isinstance(value, list):
        raise BenchmarkError(f"{field} must be a list")
    return value


def _string(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise BenchmarkError(f"{field} must be a non-empty string")
    return value


def _fingerprint(value: object) -> str:
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def _text_fingerprint(value: str) -> str:
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


def _run(
    args: list[str],
    *,
    env: Mapping[str, str],
    cwd: Path | None = None,
    capture: bool = False,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        args,
        cwd=cwd,
        env=dict(env),
        check=True,
        text=True,
        capture_output=capture,
    )


def _scenario(scenario_id: str) -> tuple[dict[str, object], dict[str, object]]:
    document = _load_json(SCENARIOS)
    if document.get("schema_version") != 1 or document.get("protocol") != PROTOCOL:
        raise BenchmarkError("AC-12d scenario manifest drifted")
    acquisition = dict(_mapping(document.get("acquisition"), "acquisition"))
    if acquisition != {
        "backend": "solr",
        "retrieval_mode": "lexical",
        "candidate_budget": 80,
        "diagnostic_window": 200,
    }:
        raise BenchmarkError("AC-12d acquisition contract drifted")
    matches = [
        item
        for item in _list(document.get("scenarios"), "scenarios")
        if isinstance(item, dict) and item.get("id") == scenario_id
    ]
    if len(matches) != 1:
        raise BenchmarkError(f"scenario {scenario_id!r} is not uniquely defined")
    scenario = dict(matches[0])
    if "ground_truth" in scenario:
        raise BenchmarkError("runtime scenario must not contain evaluation labels")
    return scenario, acquisition


def _context_fixture(scenario: Mapping[str, object]) -> dict[str, object]:
    needs: list[dict[str, object]] = []
    for index, raw in enumerate(_list(scenario.get("needs"), "scenario.needs")):
        need = _mapping(raw, f"needs[{index}]")
        role = _string(need.get("role"), f"needs[{index}].role")
        needs.append(
            {
                "id": _string(need.get("id"), f"needs[{index}].id"),
                "schema_version": 3,
                "kind": _string(need.get("kind"), f"needs[{index}].kind"),
                "requirement": "required",
                "semantics": {
                    "subject": _string(need.get("subject"), f"needs[{index}].subject"),
                    "question": _string(need.get("question"), f"needs[{index}].question"),
                    "objective": _string(need.get("objective"), f"needs[{index}].objective"),
                    "scope": {
                        "scope_ref": "$stage_instance",
                        "repository_refs": [],
                        "path_refs": [],
                    },
                    "satisfaction": {
                        "minimum_relevant": 1,
                        "target": 2 if role == "implementation" else 1,
                        "priority": 100 if role == "implementation" else 90,
                        "min_alignment_score": 0.45,
                        "required_capabilities": list(
                            _list(
                                need.get("required_capabilities", []),
                                f"needs[{index}].required_capabilities",
                            )
                        ),
                    },
                },
                "derivation": {
                    "owner": "benchmark-120-ac12d-fixture",
                    "source": f"AC-12d:{scenario['id']}",
                },
                "provenance": {
                    "derived_from": "frozen-demand",
                    "benchmark_role": role,
                },
            }
        )
    return {"schema_version": 1, "needs": needs}


def _backend_version(solr_url: str) -> str:
    url = solr_url.rstrip("/") + "/admin/info/system?wt=json"
    with urllib.request.urlopen(url, timeout=10) as response:
        payload = json.load(response)
    lucene = payload.get("lucene")
    if not isinstance(lucene, dict):
        raise BenchmarkError("Solr system response lacks lucene metadata")
    version = lucene.get("solr-spec-version") or lucene.get("solr-impl-version")
    return _string(version, "Solr version")


def _candidate(raw: Mapping[str, object], rank: int, mode: str) -> dict[str, object]:
    candidate_id = _string(raw.get("id"), "candidate.id")
    source = raw.get("source_ref") or raw.get("source")
    score = raw.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise BenchmarkError(f"candidate {candidate_id!r} lacks numeric score")
    content = _string(raw.get("content"), f"candidate {candidate_id}.content")
    revision = raw.get("revision")
    checksum = raw.get("checksum")
    if revision is not None and not isinstance(revision, str):
        raise BenchmarkError("candidate revision must be a string or null")
    if checksum is not None and not isinstance(checksum, str):
        raise BenchmarkError("candidate checksum must be a string or null")
    return {
        "candidate_id": candidate_id,
        "source": _string(source, f"candidate {candidate_id}.source"),
        "rank": rank,
        "score": float(score),
        "score_provenance": f"provider-native:{PROVIDER}:{mode}",
        "content": content,
        "revision": revision,
        "checksum": checksum,
    }


def _export_snapshots(
    *,
    scenario: Mapping[str, object],
    execution: Mapping[str, object],
    solr_index: Mapping[str, object],
    backend_version: str,
    output: Path,
) -> list[dict[str, object]]:
    identity = _mapping(execution.get("identity"), "execution.identity")
    controls = _mapping(execution.get("controls"), "execution.controls")
    revision = _string(scenario.get("revision"), "scenario.revision")
    if identity.get("corpus_revision") != revision:
        raise BenchmarkError("execution corpus revision drifted")
    if controls.get("max_candidates_per_provider") != 80:
        raise BenchmarkError("execution candidate budget drifted")
    index_snapshot = _mapping(solr_index.get("snapshot"), "solr_index.snapshot")
    if index_snapshot.get("snapshot_revision") != revision:
        raise BenchmarkError("Solr snapshot revision drifted")
    if index_snapshot.get("snapshot_status") != "ready":
        raise BenchmarkError("Solr snapshot is not ready")
    if index_snapshot.get("projection_version") != "3":
        raise BenchmarkError("Projection version drifted")
    projection_fingerprint = _string(
        index_snapshot.get("projection_fingerprint"), "projection_fingerprint"
    )
    corpus_checksum = _string(index_snapshot.get("corpus_checksum"), "corpus_checksum")

    passive = _mapping(execution.get("passive_observation"), "passive_observation")
    plans: dict[str, Mapping[str, object]] = {}
    for raw in _list(passive.get("initial_query_plans"), "initial_query_plans"):
        plan = _mapping(raw, "initial_query_plan")
        need_ref = _string(plan.get("context_need_ref"), "plan.context_need_ref")
        if need_ref in plans:
            raise BenchmarkError(f"duplicate initial QueryPlan for {need_ref}")
        plans[need_ref] = plan

    audits = _mapping(execution.get("production_audits"), "production_audits")
    resolution = _mapping(audits.get("context_resolution"), "context_resolution")
    report = _mapping(resolution.get("report"), "context_resolution.report")
    providers = _list(report.get("providers"), "context_resolution.report.providers")
    calls = _list(execution.get("provider_calls"), "provider_calls")
    demand = _string(scenario.get("demand"), "scenario.demand")
    p6_fingerprint = _fingerprint(
        {
            "follow_up_query_planning_inputs": passive.get("follow_up_query_planning_inputs", []),
            "follow_up_outcomes": passive.get("follow_up_outcomes", []),
        }
    )

    exported: list[dict[str, object]] = []
    for raw_need in _list(scenario.get("needs"), "scenario.needs"):
        need = _mapping(raw_need, "scenario need")
        need_id = _string(need.get("id"), "scenario need id")
        plan = plans.get(need_id)
        if plan is None:
            raise BenchmarkError(f"missing initial QueryPlan for {need_id}")

        selected: tuple[int, Mapping[str, object]] | None = None
        for ordinal, raw_provider in enumerate(providers):
            provider = _mapping(raw_provider, f"providers[{ordinal}]")
            metadata = _mapping(provider.get("metadata", {}), "provider.metadata")
            if (
                provider.get("provider") == PROVIDER
                and metadata.get("context_need_ref") == need_id
                and provider.get("mode") != "targeted"
                and provider.get("status") in {"found", "not_found"}
            ):
                selected = (ordinal, provider)
                break
        if selected is None:
            raise BenchmarkError(f"missing initial Solr provider result for {need_id}")

        ordinal, provider = selected
        if ordinal >= len(calls):
            raise BenchmarkError(f"missing provider call observation for {need_id}")
        observed = _mapping(calls[ordinal], "provider call observation")
        metadata = _mapping(provider.get("metadata", {}), "provider.metadata")
        mode = _string(provider.get("mode"), "provider.mode")
        if (
            observed.get("provider") != PROVIDER
            or observed.get("context_need_ref") != need_id
            or observed.get("mode") != mode
        ):
            raise BenchmarkError(f"provider call observation drifted for {need_id}")
        requested_max = observed.get("requested_max_candidates_best_evidence")
        if isinstance(requested_max, bool) or not isinstance(requested_max, int):
            raise BenchmarkError(f"provider call lacks max_candidates for {need_id}")
        raw_candidates = _list(provider.get("candidates", []), "provider.candidates")
        if len(raw_candidates) > requested_max:
            raise BenchmarkError(f"provider returned above top-k for {need_id}")
        if provider.get("status") == "not_found" and raw_candidates:
            raise BenchmarkError(f"not_found provider result contains candidates for {need_id}")

        query = _mapping(plan.get("query"), "plan.query")
        query_fields = {
            "exact_terms": list(_list(query.get("exact_terms", []), "query.exact_terms")),
            "semantic_terms": list(
                _list(query.get("semantic_terms", []), "query.semantic_terms")
            ),
            "hints": list(_list(query.get("hints", []), "query.hints")),
            "signals": list(_list(query.get("signals", []), "query.signals")),
        }
        candidates = [
            _candidate(_mapping(item, "candidate"), rank, mode)
            for rank, item in enumerate(raw_candidates, start=1)
        ]
        snapshot = {
            "scenario": {
                "scenario_id": f"{scenario['id']}:{need_id}:{PROVIDER}:{mode}:call-{ordinal}",
                "corpus_id": _string(scenario.get("repository"), "scenario.repository"),
                "corpus_revision": revision,
                "demand_fingerprint": _text_fingerprint(demand),
                "query_plan_fingerprint": _fingerprint(plan),
                "p6_trajectory_fingerprint": p6_fingerprint,
            },
            "acquisition": {
                "backend_id": "solr",
                "backend_version": backend_version,
                "retrieval_mode": "lexical",
                "retrieval_config_fingerprint": _string(
                    identity.get("temporary_config_checksum"), "temporary_config_checksum"
                ),
                "projection_id": "projection-v3",
                "projection_version": "3",
                "projection_fingerprint": projection_fingerprint,
                "candidate_budget": 80,
                "backend_top_k": requested_max,
                "embedding_identity": None,
            },
            "query": query_fields,
            "candidates": candidates,
        }
        need_dir = output / "needs" / need_id
        need_dir.mkdir(parents=True, exist_ok=True)
        (need_dir / "snapshot.json").write_text(
            json.dumps(snapshot, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        exported.append(
            {
                "need_id": need_id,
                "role": need.get("role"),
                "provider_result_ordinal": ordinal,
                "provider_status": provider.get("status"),
                "candidate_count": len(candidates),
                "backend_top_k": requested_max,
                "snapshot_path": str(need_dir / "snapshot.json"),
            }
        )

    source = output / "source"
    source.mkdir(parents=True, exist_ok=True)
    (source / "runtime-evidence.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "protocol": PROTOCOL,
                "scenario_id": scenario["id"],
                "repository": scenario["repository"],
                "revision": revision,
                "corpus_checksum": corpus_checksum,
                "projection_version": "3",
                "projection_fingerprint": projection_fingerprint,
                "acquisition_execution_count": 1,
                "ground_truth_available_to_runtime": False,
                "needs": exported,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return exported


def main() -> int:
    args = _args()
    scenario, acquisition = _scenario(args.scenario)
    corpus = args.corpus.resolve()
    if not (corpus / ".git").exists():
        raise BenchmarkError(f"corpus repository not found: {corpus}")
    revision = _string(scenario.get("revision"), "scenario.revision")
    actual = subprocess.run(
        ["git", "-C", str(corpus), "rev-parse", f"{revision}^{{commit}}"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()
    if actual != revision:
        raise BenchmarkError(f"frozen revision unavailable: {revision}")

    output = args.output.resolve()
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)

    temp_root = Path(tempfile.mkdtemp(prefix=f"agentsorch-ac12d-{args.scenario}-"))
    worktree = temp_root / "corpus"
    config_dir = temp_root / "config"
    agentsorch_home = temp_root / "agentsorch-home"
    native_output = temp_root / "native-output"
    demand_path = temp_root / "demand.txt"
    fixture_path = temp_root / "context-needs.json"
    solr_index_path = temp_root / "solr-index.json"
    worktree_added = False

    try:
        _run(
            ["git", "-C", str(corpus), "worktree", "add", "--detach", str(worktree), revision],
            env=os.environ,
        )
        worktree_added = True
        if subprocess.run(
            ["git", "-C", str(worktree), "status", "--short"],
            check=True,
            text=True,
            capture_output=True,
        ).stdout.strip():
            raise BenchmarkError("frozen worktree is not clean")

        demand = _string(scenario.get("demand"), "scenario.demand")
        demand_path.write_text(demand, encoding="utf-8")
        fixture_path.write_text(
            json.dumps(_context_fixture(scenario), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        env = dict(os.environ)
        env.update(
            {
                "BENCHMARK_CANDIDATE_BUDGET": str(acquisition["candidate_budget"]),
                "BENCHMARK_KNOWLEDGE_PROVIDER": PROVIDER,
                "BENCHMARK_DIAGNOSTIC_WINDOW": str(acquisition["diagnostic_window"]),
                "BENCHMARK_SOLR_RETRIEVAL_MODE": "lexical",
                "AGENTSORCH_HOME": str(agentsorch_home),
                "PYTHONPATH": f"{ROOT / 'src'}:{NATIVE_ROOT}",
            }
        )
        solr_url = _string(env.get("SOLR_URL"), "SOLR_URL")

        sys.path.insert(0, str(NATIVE_ROOT))
        import harness as native_harness  # type: ignore[import-not-found]

        config_path = native_harness.create_temporary_benchmark_config(BASE_CONFIG, config_dir)
        native_harness.configure_solr_retrieval_arm(
            config_path,
            mode="lexical",
            embedding_provider="ollama",
            embedding_model="embeddinggemma",
        )
        native_harness.assert_native_defaults()
        config = native_harness.load_native_config(worktree, config_dir)
        retrieval = config.context_providers[PROVIDER].settings.get("retrieval")
        if not isinstance(retrieval, dict):
            raise BenchmarkError("neutral retrieval config missing")
        dense = _mapping(retrieval.get("dense"), "retrieval.dense")
        hybrid = _mapping(retrieval.get("hybrid"), "retrieval.hybrid")
        if dense.get("enabled") is True or hybrid.get("enabled") is True:
            raise BenchmarkError("AC-12d acquisition must remain lexical")

        _run([sys.executable, "-m", "agentsorch.solr_cli", "bootstrap"], env=env)
        rebuild = _run(
            [
                sys.executable,
                "-m",
                "agentsorch.solr_cli",
                "rebuild",
                "--workspace",
                str(worktree),
                "--repository",
                _string(scenario.get("repository"), "scenario.repository"),
                "--revision",
                revision,
                "--config-dir",
                str(config_dir),
                "--context-provider",
                PROVIDER,
            ],
            env=env,
            capture=True,
        )
        solr_index_path.write_text(rebuild.stdout, encoding="utf-8")

        native_output.mkdir(parents=True)
        _run(
            [
                sys.executable,
                str(NATIVE_ROOT / "run.py"),
                "--workspace",
                str(worktree),
                "--agentsorch-root",
                str(ROOT),
                "--config-dir",
                str(config_dir),
                "--demand",
                str(demand_path),
                "--fixture",
                str(fixture_path),
                "--repository",
                _string(scenario.get("repository"), "scenario.repository"),
                "--solr-index",
                str(solr_index_path),
                "--output-dir",
                str(native_output),
                "--candidate-budget",
                "80",
            ],
            env=env,
        )

        execution = _load_json(native_output / "execution.json")
        solr_index = _load_json(solr_index_path)
        source_dir = output / "source"
        source_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(native_output / "execution.json", source_dir / "execution.json")
        shutil.copy2(solr_index_path, source_dir / "solr-index.json")
        (source_dir / "runtime-fixture.json").write_text(
            json.dumps(
                {
                    "scenario": scenario,
                    "acquisition": acquisition,
                    "context_needs": _context_fixture(scenario),
                },
                indent=2,
                sort_keys=True,
                ensure_ascii=False,
            )
            + "\n",
            encoding="utf-8",
        )

        exported = _export_snapshots(
            scenario=scenario,
            execution=execution,
            solr_index=solr_index,
            backend_version=_backend_version(solr_url),
            output=output,
        )

        for item in exported:
            need_id = _string(item.get("need_id"), "exported need id")
            need_dir = output / "needs" / need_id
            _run(
                [
                    sys.executable,
                    str(CAPTURE_ROOT / "capture.py"),
                    "--snapshot",
                    str(need_dir / "snapshot.json"),
                    "--manifest",
                    str(MANIFEST),
                    "--output",
                    str(need_dir / "capture.json"),
                ],
                env=env,
            )
            _run(
                [
                    sys.executable,
                    str(CAPTURE_ROOT / "replay.py"),
                    "--capture",
                    str(need_dir / "capture.json"),
                    "--manifest",
                    str(MANIFEST),
                    "--r0-output",
                    str(need_dir / "r0.json"),
                    "--r1-output",
                    str(need_dir / "r1.json"),
                    "--pair-output",
                    str(need_dir / "pair.json"),
                    "--device",
                    "cpu",
                ],
                env=env,
            )
            pair = _load_json(need_dir / "pair.json")
            if pair.get("status") != "VALID":
                raise BenchmarkError(f"invalid R0/R1 pair for {args.scenario}/{need_id}")

        print(
            json.dumps(
                {
                    "status": "REPLAY_COMPLETE",
                    "scenario": args.scenario,
                    "needs": len(exported),
                    "output": str(output),
                },
                sort_keys=True,
            )
        )
        return 0
    finally:
        if worktree_added:
            subprocess.run(
                ["git", "-C", str(corpus), "worktree", "remove", "--force", str(worktree)],
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        shutil.rmtree(temp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
