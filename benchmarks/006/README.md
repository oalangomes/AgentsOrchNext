# Benchmark 006 pré-Solr

Este harness é externo ao workspace pesquisado. A demanda, a configuração, o validator e o ground truth permanecem neste diretório; o NeuroTrack é montado em um worktree temporário e descartável no commit `74ce3244956a65baed61f1dae6f498cb2be4f3b7`.

Execute a partir da raiz do AgentsOrch:

```bash
bash benchmarks/006/run.sh /path/to/NeuroTrack_MS /path/to/python
```

O segundo argumento é opcional e também pode ser informado por
`AGENTSORCH_PYTHON`; o default é `.venv/bin/python` deste checkout. O repositório
também pode ser informado por `NEUROTRACK_REPOSITORY`. Nenhum caminho de usuário
é embutido no harness.

A configuração externa fixa `max_matches: 60`, o valor da baseline versionada,
para que alterações locais não mudem o experimento; o harness não eleva o limite.

O script:

1. cria um worktree detached e confirma que ele começa limpo;
2. passa `--config-dir benchmarks/006/config` sem copiar fixtures para o NeuroTrack;
3. executa somente `--dry-run` com o código local da branch;
4. copia o run para `benchmarks/006/artifacts/<run-id>`;
5. valida query signals, ground truth de retrieval/coverage, GitHub, provenance até a view, conflitos, relationships, contaminação e ausência de chamada ao executor.

O gate de contexto pré-Solr pode permanecer `FAIL` quando o retrieval de
implementation for incompleto. O validator retorna sucesso operacional quando
a governança está correta, false coverage é zero e a limitação do LocalSemantic
está confirmada; esses estados aparecem separadamente em `interpretation`.

`artifacts/` é saída local e não deve ser versionado. O validator contém nomes do ground truth deliberadamente; nenhum deles é consumido pelo runtime.
