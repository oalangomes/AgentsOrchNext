# Benchmark 006 — LocalSemantic e Solr

Este harness é externo ao workspace pesquisado. A demanda, a configuração, o validator e o ground truth permanecem neste diretório; o NeuroTrack é montado em um worktree temporário e descartável no commit `74ce3244956a65baed61f1dae6f498cb2be4f3b7`.

Valide primeiro o plano do runner, sem criar worktree, consultar providers,
indexar, gerar artifacts ou executar o benchmark:

```bash
bash benchmarks/006/run.sh --dry-run --backend solr \
  /path/to/NeuroTrack_MS /path/to/python 80
```

O dry-run do runner é diferente do `agentsorch run --dry-run` interno: o
primeiro não executa nenhuma etapa; o segundo executa a resolução de contexto
sem chamar o executor e é usado pela medição oficial.

Para uma execução oficial Solr, suba antes o ambiente pinado e então execute:

```bash
docker compose up -d --wait
bash benchmarks/006/run.sh --backend solr \
  /path/to/NeuroTrack_MS /path/to/python 80
docker compose down --volumes
```

Para reproduzir o controle LocalSemantic:

```bash
bash benchmarks/006/run.sh --backend local-semantic \
  /path/to/NeuroTrack_MS /path/to/python 80
```

O segundo argumento é opcional e também pode ser informado por
`AGENTSORCH_PYTHON`; o default é `.venv/bin/python` deste checkout. O repositório
também pode ser informado por `NEUROTRACK_REPOSITORY`. Nenhum caminho de usuário
é embutido no harness.

O backend default é `solr` e também pode ser definido por
`BENCHMARK_BACKEND=solr|local-semantic`. O terceiro argumento é o candidate
budget e também pode ser informado por
`BENCHMARK_CANDIDATE_BUDGET`; o default atual é 80. O harness aplica esse valor
em `context_resolution.max_candidates_per_provider`, que chega ao backend como
`SearchScope.max_results`. Não há override duplicado de `max_matches`.

A baseline histórica K=60 permanece versionada em
`baselines/local-semantic-k60.json`. Para reproduzir esse controle com o código
atual, informe `60` no terceiro argumento. Novas execuções usam K=80 por padrão e
não alteram scoring ou ordering.

A baseline K=80 está registrada em `baselines/local-semantic-k80.json`, incluindo
os ranks pré-cutoff correlacionados pelo harness. Os JSONs de baseline são
sumários auditáveis; os artifacts completos continuam locais e ignorados pelo
Git.

No modo Solr, o runner valida bootstrap/schema v2 e executa full rebuild do
worktree detached antes da resolução. `SOLR_URL`, `SOLR_COLLECTION`,
`BENCHMARK_REPOSITORY_ID` e `BENCHMARK_DIAGNOSTIC_WINDOW` são configuráveis; a
janela diagnóstica default é 200 e não altera o output K=80.

O script:

1. cria um worktree detached e confirma que ele começa limpo;
2. passa `--config-dir benchmarks/006/config` sem copiar fixtures para o NeuroTrack;
3. no backend Solr, valida o core e reconstrói a projeção v2;
4. congela Demand/plan com a mesma repository identity usada na indexação;
5. executa somente `agentsorch run --dry-run` com o código local da branch;
6. copia o run para `benchmarks/006/artifacts/<backend>/<run-id>`;
7. registra o resultado do rebuild Solr junto ao artifact, quando aplicável;
8. correlaciona o ground truth externo com a ordenação genérica pré-cutoff e
   valida retrieval/coverage, GitHub, provenance até a view, conflitos,
   relationships, contaminação e ausência de chamada ao executor.

O gate de contexto pode permanecer `FAIL` quando o retrieval do backend estiver
incompleto. O validator separa `GOVERNANCE_SAFETY`, `CONTEXT_COMPLETENESS`,
`RETRIEVAL_MANDATORY_COVERAGE`, `CONTEXT_GATE`, `FALSE_COVERAGE`,
`RETRIEVAL_LIMIT` e `OPERATIONALLY_VALID`; ele não transforma ground truth em
sinal de runtime. Todos os ground truths conhecidos continuam nas métricas de
rank, Relevant@5/10/20 e Recall@80. O gate de cada requirement usa `ANY` source
permitido em `satisfying_sources`, preservando a semântica OR. Precision@K,
quando reportada, é explicitamente precisão contra o ground truth do benchmark,
não precisão absoluta do corpus. Apenas o controle LocalSemantic aceita uma
limitação obrigatória de retrieval conhecida como resultado operacional; no
Solr, o `CONTEXT_GATE` completo precisa passar.

`artifacts/` é saída local e não deve ser versionado. O validator contém nomes do ground truth deliberadamente; nenhum deles é consumido pelo runtime.
