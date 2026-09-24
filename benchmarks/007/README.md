# Benchmark 007 — Codebase Memory MCP external code-intelligence evaluation

Issue: #305

Benchmark 007 evaluates DeusData/codebase-memory-mcp as an external
code-intelligence acquisition system behind the existing KnowledgeSearchBackend
contract. It reuses the frozen Benchmark 006 runtime controls while changing
the repository representation and candidate-acquisition implementation.

## Research question

Can Codebase Memory recover the frozen NeuroTrack_MS ground-truth sources with
the same governed ContextNeed / QueryPlan / Resolver path using a search_graph
MCP treatment?

The first slice is search-only:

    ContextNeed
      -> deterministic QueryPlan
      -> KnowledgeSearchProvider
      -> benchmark-local CodebaseMemoryBackend
      -> MCP stdio
      -> search_graph
      -> graph nodes
      -> canonical repository-file normalization
      -> K=80
      -> normal AgentsOrch Resolver / follow-up

trace_path, query_graph, get_code_snippet, graph expansion, production
registration, and replacement decisions are out of scope.

## Frozen controls inherited from Benchmark 006

- NeuroTrack_MS revision 74ce3244956a65baed61f1dae6f498cb2be4f3b7
- same demand.txt and ContextNeed v3 fixture
- same three ground-truth repository sources
- K=80 after graph-node to repository-file normalization
- same deterministic initial/follow-up planning budgets
- same Resolver, lifecycle stop and false-coverage validation
- ground truth unavailable to runtime

The run creates a detached worktree at the frozen corpus revision and isolates
CBM_CACHE_DIR under the benchmark temp directory. CBM_ALLOWED_ROOT is set to
that worktree.

## Methodology boundary

This is not a pure retrieval-engine ablation against Solr/OpenSearch/Qdrant.
Those Benchmark 006 arms consume AgentsOrch Projection v3. Codebase Memory owns
its own Tree-sitter/Hybrid-LSP knowledge graph and indexing pipeline. Projection
v3 identity is retained only as a frozen Benchmark 006 harness control; Codebase
Memory does not consume Projection v3.

Interpret the result as a system-level code-intelligence comparison.

## Prerequisites and run

Install codebase-memory-mcp separately and make the executable available on
PATH, or set CODEBASE_MEMORY_BINARY to an explicit executable. The benchmark
does not run the Codebase Memory installer and adds no production dependency.

    cd ~/projetos/GitHub/AgentsOrchNext
    CODEBASE_MEMORY_BINARY=codebase-memory-mcp \
      bash benchmarks/007/run.sh \
      ~/projetos/GitHub/NeuroTrack_MS \
      .venv/bin/python \
      80

Optional memory cap:

    CBM_MEM_BUDGET_MB=4096 \
      bash benchmarks/007/run.sh ~/projetos/GitHub/NeuroTrack_MS

## Artifacts

Each successful run writes execution.json, validation.json, cbm-telemetry.json,
retrieval-arm.json, and benchmark006-control-snapshot.json under
benchmarks/007/artifacts/<run-id>-cbm-search/.

Telemetry records Codebase Memory version/project identity, isolated cache and
allowed-root identity, indexing duration/result, MCP tool-call durations, raw
nodes observed, duplicate graph nodes collapsed, normalized sources before
cutoff, and returned candidates.

## Candidate normalization

search_graph returns graph nodes while AgentsOrch compares repository sources.
Benchmark 007 deduplicates by canonical relative file path before applying K=80.

Candidate content is hydrated from the frozen worktree only after Codebase
Memory selects the node; this is not an additional retrieval channel.

For governed repository_source follow-up, the adapter still calls only
search_graph, using the requested repository path as file_pattern. The normal
AgentsOrch exact/case-folded repository-source filter remains authoritative
after normalization.

Test paths are classified as tests; non-test source-code paths are classified
as code with the implementation capability. Classification is deterministic
and independent of ground truth.

## P1 retrieval arms

Issue #307 adds two explicit follow-up treatments without rewriting the frozen
semantic S0 evidence.

### BM25

Run the same deterministic planner signals through Codebase Memory's native
BM25/FTS5 `search_graph(query=...)` path:

    BENCHMARK_CODEBASE_MEMORY_ARM=bm25 \
    CODEBASE_MEMORY_BINARY=codebase-memory-mcp \
      bash benchmarks/007/run.sh \
      ~/projetos/GitHub/NeuroTrack_MS \
      .venv/bin/python \
      80

Codebase Memory tokenizes the query and joins its tokens with OR internally.
No semantic_query, benchmark-specific vocabulary, reranker, or graph traversal
is added.

### trace_path

Use deterministic BM25 seed discovery and then expand callers/callees with
`trace_path`:

    BENCHMARK_CODEBASE_MEMORY_ARM=trace \
    CODEBASE_MEMORY_BINARY=codebase-memory-mcp \
      bash benchmarks/007/run.sh \
      ~/projetos/GitHub/NeuroTrack_MS \
      .venv/bin/python \
      80

The graph arm is bounded to four seed symbols, depth two, and 80 trace rows.
Tests are included because the frozen benchmark has an explicit required tests
ContextNeed. Traced qualified names are resolved back to canonical repository
sources through `search_graph(qn_pattern=...)`.

The seed comes from the existing planner identifier/query evidence, never from
Ground Truth.

### Arm identity

`BENCHMARK_CODEBASE_MEMORY_ARM` accepts:

- `semantic` — the original S0 multi-keyword min-cosine treatment;
- `bm25` — native BM25/FTS5 search;
- `trace` — BM25 seed plus trace_path graph expansion.

Artifacts are written to arm-specific directories ending in
`-cbm-semantic`, `-cbm-bm25`, or `-cbm-trace`.

## Promotion rule

These slices produce evidence only. Productionization should follow only after
operational behavior, version pinning, security/provenance requirements, and
repeated corpora are evaluated. A later `query_graph` arm should be added only
if the bounded trace_path treatment leaves a structural hypothesis unresolved.


### query_graph multi-hop

Issue #309 adds a bounded Cypher arm that discovers seed symbols through BM25,
then traverses the Codebase Memory CALLS graph up to two hops in both inbound
and outbound directions:

    BENCHMARK_CODEBASE_MEMORY_ARM=query_graph \
    CODEBASE_MEMORY_BINARY=codebase-memory-mcp \
      bash benchmarks/007/run.sh \
      ~/projetos/GitHub/NeuroTrack_MS \
      .venv/bin/python \
      80

This arm is limited to four BM25-discovered seed symbols, CALLS depth 1..2, and
80 visible Cypher rows per query. Ground Truth is never used to construct the
seed or Cypher expression.

### search_code graph-ranked grep

Issue #311 adds a `search_code` arm that derives its pattern from the existing
SearchIntent, preferring an exact identifier when one is present:

    BENCHMARK_CODEBASE_MEMORY_ARM=search_code \
    CODEBASE_MEMORY_BINARY=codebase-memory-mcp \
      bash benchmarks/007/run.sh \
      ~/projetos/GitHub/NeuroTrack_MS \
      .venv/bin/python \
      80

The arm requests compact JSON, keeps only Codebase Memory's ranked graph-node
results, and disables raw grep and directory diagnostic rows as acquisition
candidates. Ground Truth is not used to construct the search pattern.

### Native enrichment

Issue #313 keeps BM25 acquisition fixed and changes only the candidate content
representation by using Codebase Memory `get_code_snippet` plus
`get_file_outline` for a bounded prefix:

    BENCHMARK_CODEBASE_MEMORY_ARM=enrich \
    CODEBASE_MEMORY_BINARY=codebase-memory-mcp \
      bash benchmarks/007/run.sh \
      ~/projetos/GitHub/NeuroTrack_MS \
      .venv/bin/python \
      80

The candidate identities, file sources, ranking source and K boundary remain
those of the BM25 acquisition. Snippet and outline calls may enrich content
used by the Resolver but may not add a new candidate source. The arm therefore
measures grounding/context representation rather than retrieval recall.
