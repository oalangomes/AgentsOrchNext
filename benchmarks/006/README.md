# Benchmark 006 pré-Solr

Este harness é externo ao workspace pesquisado. A demanda, a configuração, o validator e o ground truth permanecem neste diretório; o NeuroTrack é montado em um worktree temporário e descartável no commit `74ce3244956a65baed61f1dae6f498cb2be4f3b7`.

Execute a partir da raiz do AgentsOrch:

```bash
bash benchmarks/006/run.sh
```

O script:

1. cria um worktree detached e confirma que ele começa limpo;
2. passa `--config-dir benchmarks/006/config` sem copiar fixtures para o NeuroTrack;
3. executa somente `--dry-run` com o código local da branch;
4. copia o run para `benchmarks/006/artifacts/<run-id>`;
5. valida query signals, ground truth de retrieval/coverage, GitHub, provenance até a view, conflitos, relationships, contaminação e ausência de chamada ao executor.

`artifacts/` é saída local e não deve ser versionado. O validator contém nomes do ground truth deliberadamente; nenhum deles é consumido pelo runtime.
