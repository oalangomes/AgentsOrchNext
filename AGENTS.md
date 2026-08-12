# AGENTS.md - Normas para Agentes de Desenvolvimento

Este arquivo define as regras operacionais para agentes (Codex/Copilot/Jules)
neste repositorio usando AgentsOrch.

## Pre-requisito obrigatorio
- Se `config/agents.yaml` ou `config/settings.yaml` nao existir, rode `agentsorch init --stack python --format yaml` antes de qualquer comando.
- Execute `sync-with-main` antes de iniciar qualquer desenvolvimento.
- Se houver conflito, rode `resolve-conflicts` antes de continuar.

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
1. `agentsorch run-agent --name sync-with-main --input '{"branch":"main"}'`
2. Implementacao da tarefa
3. `agentsorch run-pipeline --config pipelines/ci.yaml --name ci`
4. `agentsorch run-agent --name finalize-and-pr`
5. `agentsorch run-agent --name ci-check`
6. `agentsorch run-agent --name merge-pr`

## Pipeline issue -> PR
- Pipeline padrao: `pipelines/issue-to-pr.yaml`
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
- Ajuste comandos em `config/settings.yaml`.
- Ajuste regras de PR em `config/pr_template_rules.yaml`.
- Ajuste regras de commit em `config/commitlint_rules.yaml`.
- Ajuste gates por branch em `config/ci_required_checks.yaml`.
- Ajuste aprovacao de PR por branch em `config/ci_required_checks.yaml` (`required_approving_reviews`).
- Aplique no GitHub: `agentsorch apply-branch-review-policy --base-ref main`.
- Ajuste policies em `policies/allow.rego`.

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
