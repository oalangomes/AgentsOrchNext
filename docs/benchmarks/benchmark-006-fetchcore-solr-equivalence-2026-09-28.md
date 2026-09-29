# Benchmark 006 — FetchCore Solr serving equivalence

Date: 2026-09-28 (America/Sao_Paulo)

Tracking: #326 / PR #328

## Hypothesis

The extracted FetchCore Solr serving path preserves the observable retrieval
behavior of the current internal AgentsOrch Solr path under the same frozen
Benchmark 006 controls.

Only the serving implementation changes:

```text
control:   backend=solr
treatment: backend=fetchcore-solr
```

Indexing remains on the same AgentsOrch-created Solr Projection v3 path for this
P6 serving-equivalence gate.

## Frozen controls

- corpus: `oalangomes/NeuroTrack_MS`
- revision: `74ce3244956a65baed61f1dae6f498cb2be4f3b7`
- corpus checksum: `f5f8bdf0512db7b4c932ce404ffa07f296e5036aa8b8fd7e10fad509cf5496e4`
- Projection: v3
- Projection fingerprint: `sha256:cfd4a63f85c8e4034bf17f0f82f08a47c717d52e75a9180ffb1eb6cad719e039`
- retrieval mode: hybrid
- fusion: RRF
- embedding provider: Ollama
- embedding model: `embeddinggemma`
- vector dimensions: 768
- per-provider K: 80
- global candidate budget: 100
- deterministic planner
- Ground Truth withheld until execution artifact completion

## Commands

Treatment:

```bash
OLLAMA_URL=http://172.21.32.1:11434 \
BENCHMARK_IMPLEMENTATION=fetchcore \
BENCHMARK_SOLR_RETRIEVAL_MODE=hybrid \
bash benchmarks/006/native/run.sh \
  ~/projetos/GitHub/NeuroTrack_MS \
  "$PWD/.venv/bin/python" \
  80
```

Control:

```bash
OLLAMA_URL=http://172.21.32.1:11434 \
BENCHMARK_IMPLEMENTATION=internal \
BENCHMARK_SOLR_RETRIEVAL_MODE=hybrid \
bash benchmarks/006/native/run.sh \
  ~/projetos/GitHub/NeuroTrack_MS \
  "$PWD/.venv/bin/python" \
  80
```

## Result

| Metric | Internal Solr | FetchCore Solr |
| --- | ---: | ---: |
| Initial GT | 3/3 | 3/3 |
| Final GT | 3/3 | 3/3 |
| False coverage | 0 | 0 |
| service rank | 14 | 14 |
| controller rank | 12 | 12 |
| test rank | 1 | 1 |

Observed retrieval behavior is identical for the frozen BM006 Ground Truth.

## Runtime provenance

The FetchCore execution artifact recorded:

```text
fetchcore_adapter=true
fetchcore_backend=solr
search_backend=fetchcore-solr
```

This confirms the treatment run crossed the FetchCore adapter/backend boundary;
it was not a metadata-only selector.

## Conclusion

**PASS — observed retrieval-behavior equivalence for Benchmark 006 under the
current frozen controls.**

This result does not claim byte-for-byte equality of complete execution
artifacts. Backend/provenance identity is expected to differ between the
control and treatment. The equivalence claim is bounded to the retrieval
contract measured here: Ground Truth recovery, ranks, false coverage, current
corpus/revision, Projection v3 identity and controlled retrieval settings.

Full FetchCore indexing equivalence remains a separate future experiment.
