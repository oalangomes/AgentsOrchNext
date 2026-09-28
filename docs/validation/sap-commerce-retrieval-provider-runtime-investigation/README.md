# SAP Commerce retrieval provider/runtime investigation — closure

Date: 2026-09-28  
Repository: `oalangomes/AgentsOrchNext`  
PR: #300  
Benchmark: `sap-commerce-retrieval-v1-dev-smoke`  
Driver: `sap-commerce-retrieval-v1`

## Status

**INVESTIGATION CLOSED**

Final operational classification:

```text
BLOCKED_BY_PROVIDER_RUNTIME
```

This is **not** a `FAIL_RETRIEVAL`, `FAIL_SAP_PACK`, `FAIL_PROJECTION` or
`FAIL_SOLR` result.

The governed SAP benchmark did not reach paired G0/G1 retrieval/comparability,
so this investigation does **not** establish whether `sap.commerce@8` improves,
regresses or is neutral versus generic repository indexing.

## Scope of the investigation

The investigation was opened after the governed SAP Commerce development smoke
failed during embedding materialization before retrieval/comparability. The
goal was to determine whether the failure belonged to AgentsOrch retrieval,
the SAP corpus/Projection, Solr orchestration, or the external embedding
runtime.

No product behavior was changed to force a green benchmark. Ground Truth,
retrieval semantics, Projection, RRF, candidate budget and KnowledgePack
treatment remained frozen.

## Frozen scientific controls

The following controls remained unchanged for comparable benchmark execution:

| Control | Frozen value |
| --- | --- |
| Embedding model | `embeddinggemma` |
| Model digest | `85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1` |
| Dimensions | `768` |
| Embedding request batch | `32` |
| Governed timeout | `120 s` |
| Retrieval | `hybrid` |
| Candidate budget | `80` |
| Fusion | `RRF`, `k=60` |
| Projection | `v3` |
| G0 | explicit generic-only KnowledgePack set |
| G1 | explicit `sap.commerce@8` |
| Ground Truth | unchanged |
| Solr | isolated G0/G1 instances |

Diagnostic runs using `180 s` were not treated as comparable benchmark
executions.

## Frozen execution identity

| Field | Value |
| --- | --- |
| Branch | `feat/issue-290-sap-paired-driver` |
| Investigated repository SHA | `3a5de30c343de06e90b6cf1e64c96ee89de804a4` |
| Corpus | `oalangomes/sapcomm` |
| Corpus revision | `e16c79ad3179a7286b014d8dde8fe53a134caffa` |
| Corpus checksum | `bcb4196e42873f0e9de20c6d126ee792795957749bb9ee863835d0f4324ea301` |
| Manifest fingerprint | `sha256:931726c36a7090f43a13141cfa3a5624b15a7047c368d4274a099b2baef0d462` |
| Execution identity | `sha256:d5845dd40133af47bac51000920112a2951ac34094f7111ee58d3712615a3dd1` |
| Projection fingerprint | `sha256:cfd4a63f85c8e4034bf17f0f82f08a47c717d52e75a9180ffb1eb6cad719e039` |

## Evidence matrix

### 1. Ollama Windows — sustained embedding failure reproduced

Environment:

- endpoint observed from WSL: `http://172.21.32.1:11434`;
- Ollama Windows: `0.34.1`;
- `embeddinggemma:latest`, same digest and 768 dimensions;
- model loaded fully in VRAM.

An isolated 152k-character payload passed, demonstrating that one large input
alone was not sufficient to explain the original failure.

The complete sustained stress failed in phase A before the large-payload phase:

- requests 1–207 passed;
- request `A-500x32-0208` failed;
- failure after 71.351 s;
- HTTP 400 from the Ollama server;
- internal path: `POST http://127.0.0.1:10358/tokenize`;
- `dial tcp 127.0.0.1:10358: connectex`;
- zero retries in the diagnostic client.

Immediate Windows TCP inspection observed:

- dynamic IPv4 TCP range `10000–10999` — 1,000 ports;
- 725 connections in `TIME_WAIT`;
- 600 `TIME_WAIT` rows involving the internal runner port `10358`;
- listener on `10358` remained present.

Conclusion: increasing request timeout does not address this failure class. The
observed failure is associated with local socket availability/reuse in the
Windows Ollama/runner path.

### 2. Ollama Linux in WSL — CPU-only passed the full stress protocol

Environment:

- Ubuntu 24.04.3 LTS under WSL2;
- Ollama Linux `0.34.4`;
- local endpoint `http://127.0.0.1:11434`;
- `embeddinggemma`, 768 dimensions;
- CPU-only for this qualification.

The complete protocol passed with zero retries:

| Phase | Result |
| --- | --- |
| A — 500 × 32 | 16,000 inputs; 497.048 s; mean 0.994 s/request |
| B — 152k | PASS in 5.617 s |
| B — 426k | PASS in 3.500 s |
| B — approximately 1 MiB/request | PASS in 84.868 s |
| C — 200 × 32 post-large | 6,400 inputs; 205.141 s; mean 1.025 s/request |

No `/tokenize`, `dial tcp`, `connectex`, HTTP 400 or connection failure was
observed.

Conclusion: the original Windows `/tokenize/connectex` blocker was not
reproduced by the Linux Ollama runtime under CPU execution.

### 3. Ollama Linux in WSL — RX 7800 XT / ROCm path failed differently

Qualified WSL GPU stack:

- AMD Radeon RX 7800 XT, `gfx1101`;
- ROCm `7.2.1`;
- HIP runtime `7.2.53211.70201-81~24.04`;
- ROCDXG `1.2.2`;
- Ollama Linux `0.34.4`;
- ROCm add-on `rocm_v7_2`;
- GPU exposed through `/dev/dxg`;
- no native `/dev/kfd` or `/dev/dri`.

Short requests confirmed real GPU execution: `25/25` layers were offloaded and
the model resided in VRAM.

The stress result was different from Windows:

- phase A (500 × 32) passed in 182.679 s, mean 0.365 s/request;
- B-152k timed out at the governed 120 s;
- runner repeatedly reported
  `GpuMemory: Failed to evict allocation before destroy`;
- the server returned HTTP 400 after client cancellation;
- B-426k, approximately 1 MiB and post-large C were not executed due to
  fail-fast.

A diagnostic 180 s 152k run failed again with the same `GpuMemory` condition.
Partial ROCm offload (`12/25` layers, observed as `21% CPU / 79% GPU`) also
timed out around 180 s with the same failure.

Forcing Vulkan did not expose a usable WSL GPU and fell back to CPU, so it did
not qualify as a GPU benchmark path.

Conclusion: this exact combination —

```text
WSL2
+ RX 7800 XT
+ ROCm 7.2.1
+ ROCDXG 1.2.2
+ Ollama 0.34.4
```

— is not qualified for this benchmark workload. This does not establish that
WSL GPU execution is generally unsupported.

## AgentsOrch boundary isolated

The failure was reproduced without the downstream retrieval path. The
investigation therefore did not produce evidence implicating:

- Solr persistence;
- RRF;
- Resolver;
- RequirementSatisfaction;
- ContextProjector;
- paired G0/G1 orchestration;
- the SAP KnowledgePack treatment itself.

The SAP corpus/Projection path also produced real high-volume input successfully
up to the external embedding boundary. The operational blocker is therefore
recorded at the embedding provider/runtime boundary.

## Governed benchmark status

| Item | Result |
| --- | --- |
| Governed manifest/plan | valid |
| Isolated G0/G1 Solr provisioning | operationally validated |
| G0 complete indexing | not completed |
| G1 complete indexing | not completed |
| G0/G1 retrieval | not executed |
| Comparability | not calculated |
| Benchmark validation result | unavailable |
| Ground Truth mutation | none |

There is **no publishable G0/G1 scientific result**.

Absence of comparability must not be interpreted as a tie, regression, failure
or success of `sap.commerce@8`.

## Decision

The operational investigation inside AgentsOrch ends here.

Do not add Ollama/Windows- or WSL/ROCDXG-specific workarounds to AgentsOrch core
to force this benchmark green. In particular, this investigation does not
justify benchmark-specific:

- retry inflation;
- artificial pacing;
- Windows registry/port tuning;
- provider-specific sleeps;
- timeout drift;
- Projection changes;
- RRF/candidate-budget changes;
- Ground Truth changes.

The existing bounded transient retry remains generic resilience; it is not a
solution to sustained provider/runtime failure.

## Retrieval extraction boundary

Heavy retrieval-engine evolution inside AgentsOrch is frozen pending the
planned product separation.

AgentsOrch retains the governed workflow boundary:

```text
ContextNeed
  -> QueryPlan
  -> Retrieval Provider Contract
  -> Candidates
  -> Resolver
  -> Projection
  -> ContextView
```

The following are candidates for extraction into the future retrieval product:

- corpus acquisition/index lifecycle;
- embedding provider/runtime adapters;
- embedding materialization;
- request budgeting/batching and backpressure;
- checkpoint/resume/cache;
- provider health and runtime evidence;
- lexical/dense/hybrid/RRF execution;
- backend operational adapters;
- retrieval benchmark harness/evidence.

The extraction itself is a **next phase** and is explicitly out of scope for
this closure record.

## Future resumption of #300

If the SAP comparison is resumed before or after extraction, the recommended
next execution environment is native/bare-metal Linux with a supported AMD
Linux/ROCm path and native `/dev/kfd` / `/dev/dri`.

Before running expensive G0/G1 indexing, that environment must pass the same
stress protocol. The comparable benchmark run must restore and preserve:

- the exact repository/corpus revision and checksum;
- `embeddinggemma` identity;
- 32-item request batch;
- governed 120 s timeout;
- candidate budget 80;
- RRF `k=60`;
- Projection v3/fingerprint;
- unchanged Ground Truth;
- explicit G0 OFF / G1 `sap.commerce@8` treatment.

PR #300 should be preserved as the governed benchmark/harness and may become an
acceptance benchmark for the extracted retrieval product.

## Closure summary

```text
INVESTIGATION CLOSED

Original Windows blocker:
  reproduced and isolated at external Ollama Windows runtime

Linux/WSL CPU:
  qualified by full stress protocol

Linux/WSL GPU:
  not qualified; independent ROCDXG/GpuMemory blocker

AgentsOrch retrieval:
  no failure conclusion

sap.commerce@8 treatment:
  no scientific conclusion

G0/G1 comparability:
  not observed

Next phase:
  retrieval product boundary/extraction
```
