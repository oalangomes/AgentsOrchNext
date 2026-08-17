# CODEX_RULES.md - Guia de Conduta para Agentes de IA

Este guia detalha as regras operacionais para agentes de desenvolvimento
neste repositorio com AgentsOrch.

## Como navegar
- `AGENTS.md`: checklist rapido e fluxo entre agentes.
- `CODEX_RULES.md`: regra detalhada, excecoes e criterios de entrega.
- `.agentsorch/config.yaml`: configuracao corrente do produto.
- `pyproject.toml`: comandos e configuracao dos quality gates Python.

## Bootstrap automatico
- Antes de comandos do produto, verifique se `.agentsorch/config.yaml` existe.
- Se faltar, execute `agentsorch init`. Nao use flags ou agentes auxiliares que nao existam na CLI instalada.

## Requisitos de testes e qualidade
- Build padrao detectado: `python3 -m build`.
- Teste padrao detectado: `pytest -q`.
- Lint padrao detectado: `ruff check .`.
- Cobertura padrao detectada: `pytest --cov -q`.
- Typecheck padrao detectado: `mypy .`.
- Mantenha os quality gates configurados em `pyproject.toml` e na branch sempre verdes no PR.
- Sempre adicionar/ajustar testes para comportamento alterado.
- Evite PR com somente ruido de geracao automatica de cobertura/badges.

## 1) Testes e cobertura
- Nenhuma entrega vai para merge sem validacao automatizada da mudanca.
- Cobertura deve ser monitorada e nao pode regredir sem justificativa tecnica.

## 2) Seguranca de dados
- Nunca persistir entrada de usuario sem validacao/sanitizacao.
- Nunca expor tokens, secrets ou chaves em logs, codigo ou PR.

## 3) Arquitetura e padroes
- Respeitar convencoes de pasta e separacao por camadas/modulos do projeto.
- Evitar acoplamento desnecessario e side effects fora do escopo.

## 4) Qualidade de codigo
- Corrigir erros de lint/typecheck antes de abrir PR.
- Evitar duplicacao e seguir principio de mudancas pequenas e reversiveis.

## 5) Estrutura de pastas
- Novos arquivos devem seguir o padrao existente de organizacao.
- Scripts de automacao devem ficar em locais previstos (`scripts/`, `src/utils/`, etc).

## 6) Clareza de requisito
- Se o requisito estiver ambiguo, pare e confirme antes de implementar.

## 7) Planejamento previo
- Antes de mudancas grandes, publicar plano curto: escopo, riscos, testes e rollback.

## 8) Leitura de documentacao
- Ler docs locais e contratos existentes antes de alterar interface publica.

## 9) Atualizacao de documentacao
- Mudou endpoint/comportamento/cobertura: atualize docs relevantes no mesmo PR.

## 10) Commits e Pull Requests
- Seguir convencao de commits do repositorio.
- Seguir template/checklist de PR definido em `.github/PULL_REQUEST_TEMPLATE.md`.
- PR deve referenciar issue quando aplicavel (`Closes #<numero>`).

## Regra de CI/CD
- Verifique sincronismo com `origin/main`, rode os gates locais, revise o diff e confirme os checks do GitHub.
- Nomes como `sync-with-main`, `finalize-and-pr`, `ci-check`, `merge-pr` e `discussion-resolver` documentam automacoes legadas; so os use se estiverem efetivamente instalados no ambiente.

## Estado governado
- Nao altere planos persistidos in-place; gere uma nova versao.
- Nao grave estado de runtime em memory externa automaticamente.
- Novos eventos semanticos devem possuir reducer deterministico e teste de replay.
