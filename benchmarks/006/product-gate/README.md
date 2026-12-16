# Benchmark 006 Product Gate preflight

The [Product Gate protocol][protocol] compares A (Direct OpenCode) with B
(AgentsOrch governed lifecycle using the same OpenCode Developer identity).
Arm B uses one frozen FetchCore configuration. The historical Context/Retrieval
Gate still has its own execution and results in the parent and `native/`
directories.

## Run the read-only audit

Install the repository development extras with `python -m pip install -e '.[dev]'`.
The audit reads Git metadata and working-tree contents in Python, including
linked worktrees. It hashes the resolved executable and reads local evidence.
It starts zero subprocesses, applies no Git filters and makes no provider or
retrieval calls.

```bash
python benchmarks/006/product-gate/preflight.py \
  --repository /path/to/NeuroTrack_MS \
  --executor-freeze /path/to/executor-freeze.json \
  --reviewed-evidence /path/to/reviewed-evidence.json \
  --json
```

Omit `--json` for a human-readable report. Omit the evidence arguments to
inventory the remaining blockers. For the checkout cleanliness check, store
the manifest, reviewed evidence and audit exports outside the audited checkout.
The target Git object database must contain the baseline from the benchmark
ground truth. A later runner must materialize that exact revision for both arms.

## Freeze manifest v1

The [JSON Schema](executor-freeze.schema.json) is exclusive to this benchmark.
`DRAFT` can record partial facts such as the local executable path and hash.
`FROZEN` requires both Developer identities, all four binding refs, the exact
AgentsOrch and target revisions, the direct baseline mode, and a timestamp
after the evidence was observed. Supply the independently reviewed evidence
file whose bytes match a `sha256:…` entry in `evidence_refs`. A schema-valid
`FROZEN` declaration still needs to pass the evidence checks.

| Control | Meaning |
| --- | --- |
| Executor | Definition ID, family, registered adapter and certified compatibility profile. OpenCode is the Developer family selected for this Product Gate. |
| Installed binary | Command, canonical absolute path, observed version and SHA-256. A default command can resolve through PATH. A command override must be absolute. |
| Model and options | Explicit `provider_model`, supported options, stdin transport and a hash of reviewed behavior-affecting configuration. The configuration hash excludes credentials, prompt contents and the separately recorded permission partition. |
| Budget | Positive `timeout_seconds` and `max_context_tokens` are comparable experimental controls. Evidence must show how the harness applied the budget. The preflight does not infer a native provider token cap. |
| Treatment permissions | Both arms record every effective permission. `permission_differences` maps exactly the differing keys to their experimental rationale. All other Developer identity fields must match. |
| Provenance | AgentsOrch HEAD, target ground-truth baseline, stage binding refs, timestamp and content-addressed evidence. |

The Product Gate v1 OpenCode surface accepts `sandbox` as an executor option.
The shipped governed adapter does not consume `variant` or `reasoning_effort`
for this path, so proposed freezes with either option are rejected. The model
is supplied explicitly by the operator.

## Reviewed host evidence

The schema's `reviewed_evidence` definition describes the evidence index.
Pass it only after an operator has reviewed the original doctor and direct
smoke receipts and the applied model, options, budget and permissions. The
preflight matches the host name, revisions, observation time, doctor version
and profile, and direct smoke controls. The executable is checked again
locally. The evidence hash binds the supplied file to the manifest. Review
establishes the provenance of the observations.

For Technical Discovery, Implementation Design, Implementation and QA, the
index records the observed availability of each policy-eligible binding and
the selected binding. It refers to the canonical AgentsOrch receipt, Envelope
and ExecutionResult exported under the run layout below. Provide the SHA-256
of each file in the corresponding stage evidence.

```text
evidence-directory/
  reviewed-evidence.json
  run-export/
    receipts/<execution-id>.json
    executions/<execution-id>.json
    results/<execution-id>.json
```

Preflight re-evaluates selection with the shipped lifecycle catalog and
correlates the canonical audit files, process terminal facts, executor,
adapter, and observed permission partition. Implementation also requires
the scoped mutable Envelope at the target baseline and the same governed
Developer identity as the freeze. Dictionary entries, binding declarations
and an adapter's presence cannot satisfy process evidence on their own.

## Result contract

The process exits `0` when the executor preflight is `READY` and `1` when
blocked. JSON schema version **3** replaces the executor-specific v2 checks
with selected-executor diagnostics:

- `FOUNDATION_BLOCKER` takes precedence for unavailable runtime contracts,
  unenforceable governed options, or an unproven selected process-backed
  lifecycle path.
- `BENCHMARK_ONLY_GAP` covers missing or invalid benchmark inputs, local binary
  identity, or divergent/unattested experimental controls.
- `READY` requires all preflight checks to pass. The #12 protocol also requires
  its frozen FetchCore configuration and evaluator before measurement.

Stage entries report the generic seam, the verified process path and
`selected_executor_ready` independently. Legacy LocalSemantic/Solr capability
inspections appear as informational `retrieval_diagnostics` in JSON. Their
outcomes do not affect the A/B executor preflight.

See the [#302 exec plan](../../../docs/exec-plans/issue-302-executor-freeze.md)
for the initial local audit and remaining certification work.

[protocol]: https://github.com/oalangomes/AgentsOrchNext/issues/12#issuecomment-6028183298
