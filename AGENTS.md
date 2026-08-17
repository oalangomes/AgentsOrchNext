# AGENTS.md - Normas para Agentes de Desenvolvimento

Este arquivo define as regras operacionais para agentes (Codex/Copilot/Jules)
neste repositorio usando AgentsOrch.

## Pre-requisito obrigatorio
- Se `.agentsorch/config.yaml` nao existir, rode `agentsorch init` antes de comandos do produto.
- Antes de desenvolver, atualize as referencias remotas e confirme que a branch nao esta atras de `origin/main` (`git fetch origin` e `git rev-list --left-right --count origin/main...HEAD`).
- Se houver conflito com `main`, resolva-o explicitamente antes de continuar. Nao presuma que agentes auxiliares legados estejam instalados.

## 10 mandamentos para agentes de dev
Detalhamento operacional em `CODEX_RULES.md`.
1. Respeitar quality gates (teste, lint, typecheck e cobertura) configurados no repositorio.
2. Nunca inserir dados de usuario sem validacao/sanitizacao.
3. Seguir arquitetura, convencoes e padroes de pasta ja existentes.
4. Evitar debito tecnico e alteracoes fora do escopo da demanda.
5. Preferir mudancas pequenas, testaveis e com rollback simples.
6. Se o requisito estiver ambiguo, perguntar antes de implementar.
7. Declarar um plano curto antes de execucoes grandes ou de risco.
8. Ler a documentacao e configuracoes do projeto antes de atuar.
9. Atualizar docs/artefatos quando endpoint, comportamento ou cobertura mudarem.
10. Seguir padrao de commit e PR (template + checklist) definido no repositorio.

## Fluxo recomendado
1. Verificar sincronismo com `origin/main` por Git.
2. Implementar a tarefa em mudancas pequenas.
3. Executar os quality gates declarados em `pyproject.toml` e na protecao da branch.
4. Revisar diff, documentacao e checklist do PR.
5. Publicar/mesclar somente quando explicitamente autorizado e com checks verdes.

## Issue -> PR
- O PR deve referenciar a issue (`Closes #<numero>`).

## Modo de execucao
- Default: nao interativo.
- Interativo quando necessario: `AGENTSORCH_INTERACTIVE=true`.

## Stack detectada pelo init
- Stack principal: `python`
- Build: `python3 -m build`
- Test: `pytest -q`
- Lint: `ruff check .`
- Coverage: `pytest --cov -q`
- Typecheck: `mypy .`

## Personalizacao por projeto
- Configuracao corrente do produto fica em `.agentsorch/config.yaml`.
- Quality gates Python ficam em `pyproject.toml`; regras remotas ficam na protecao de branch do GitHub.
- Arquivos `config/*.yaml`, `pipelines/*.yaml`, `policies/*.rego` e comandos `run-agent`/`run-pipeline` pertencem ao modelo legado e nao sao pre-requisitos do nucleo atual.

## Contratos do novo nucleo
- Configuracao de runtime do produto fica em `.agentsorch/`.
- Preserve Demand, planos versionados, eventos, snapshots e receipts auditaveis.
- Context packs continuam tipados por perfil e devem respeitar budgets e evidence refs.

## Architecture Guardian - somente desenvolvimento
- Para precheck ou review arquitetural do proprio AgentsOrch, use explicitamente `$agentsorch-architecture-guardian`.
- A skill fica em `skills/agentsorch-architecture-guardian/` e revisa mudancas contra os invariantes context-first do projeto.
- Ela e ferramenta de desenvolvimento para Codex/OpenAI; nao e agente builtin do produto, `AgentDefinition`, ContextProfile, provider, executor ou entrada de registry.
- Nunca integre essa skill em `src/agentsorch`, defaults de runtime, instalacao do produto ou catalogo de agentes para torna-la executavel pelo AgentsOrch.
- Por padrao o Guardian revisa e desafia; implementacao continua responsabilidade do coder, salvo pedido explicito posterior.
