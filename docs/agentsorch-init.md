# AgentsOrch - Instrucoes de Integracao

Stack detectada: python
Stacks detectadas: python
Workflows CI gerados: `.github/workflows/agentsorch-ci-python.yml`, `.github/workflows/agentsorch-ci.yml`
Arquivo `.gitignore` gerado com defaults por stack.

## Como o AgentsOrch resolve comandos
- `config/settings.yaml` (automation) tem prioridade.
- Variaveis de ambiente `AGENTSORCH_*_COMMAND` sobrescrevem o settings.
- Se nada for definido, sao usados os defaults da stack.

## Scripts recomendados por linguagem

### Node.js (package.json)
Adicione scripts para acionar o AgentsOrch diretamente:

```json
{
  "scripts": {
    "agentsorch:ci": "agentsorch run-pipeline --config pipelines/ci.yaml",
    "agentsorch:build": "agentsorch run-agent --name build",
    "agentsorch:test": "agentsorch run-agent --name test",
    "agentsorch:lint": "agentsorch run-agent --name lint",
    "agentsorch:coverage": "agentsorch run-agent --name coverage",
    "agentsorch:issue-to-pr": "agentsorch run-pipeline --config pipelines/issue-to-pr.yaml"
  }
}
```
A ideia eh sempre chamar o AgentsOrch via scripts do projeto.

Opcional: usando npm
```bash
npm pkg set scripts.agentsorch:ci="agentsorch run-pipeline --config pipelines/ci.yaml"
npm pkg set scripts.agentsorch:issue-to-pr="agentsorch run-pipeline --config pipelines/issue-to-pr.yaml"
```

### Python (detectado)
Sugestao para Makefile:

```makefile
agentsorch-ci:
	agentsorch run-pipeline --config pipelines/ci.yaml
agentsorch-issue-to-pr:
	agentsorch run-pipeline --config pipelines/issue-to-pr.yaml
```

Tooling Python detectado: pip
```bash
agentsorch run-pipeline --config pipelines/ci.yaml
```

### Java

### Go
```makefile
agentsorch-ci:
	agentsorch run-pipeline --config pipelines/ci.yaml
agentsorch-issue-to-pr:
	agentsorch run-pipeline --config pipelines/issue-to-pr.yaml
```

### Flutter
```makefile
agentsorch-ci:
	agentsorch run-pipeline --config pipelines/ci.yaml
agentsorch-issue-to-pr:
	agentsorch run-pipeline --config pipelines/issue-to-pr.yaml
```

## Novo nucleo local

O runtime deste repositorio usa `.agentsorch/` para configuracao, cache e runs.
Cada run separa Demand, planos, estado canonico, events, context views,
invocations, resultados e receipts conforme o ADR 0008.

## Defaults detectados
- build: `python3 -m build`
- test: `pytest -q`
- lint: `ruff check .`
- coverage: `pytest --cov -q`
- typecheck: `mypy .`

## Personalizacao por projeto
Edite `config/settings.yaml` para definir comandos por linguagem:
```yaml
automation:
  build_command: "python3 -m build"
  test_command: "pytest -q"
  lint_command: "ruff check ."
  coverage_command: "pytest --cov -q"
  typecheck_command: "mypy ."
```

Variaveis equivalentes:
- `AGENTSORCH_BUILD_COMMAND`
- `AGENTSORCH_TEST_COMMAND`
- `AGENTSORCH_LINT_COMMAND`
- `AGENTSORCH_COVERAGE_COMMAND`
- `AGENTSORCH_TYPECHECK_COMMAND`

Obs: `config/settings.yaml` eh carregado automaticamente como default do repositorio.

## Aprovação de PR por branch (configurável)
Defina no `config/ci_required_checks.yaml`:
```yaml
default:
  required_approving_reviews: 1
branch_targets:
  main:
    required_approving_reviews: 0  # solo dev
```
Aplicar no GitHub:
```bash
agentsorch apply-branch-review-policy --base-ref main
```

## Preferencias de agente (estilo plataforma)
O init tambem gera `config/agent_preferences.yaml` para personalizar como agentes de IA devem atuar.
Exemplo:
```yaml
profile: balanced
communication:
  language: pt-BR
  tone: direct
  verbosity: concise
llm:
  engine_priority:
    - gemini
    - deepseek
```

## Configs nativas do Codex (OpenAI)
Tambem sao gerados:
- `.codex/config.toml` (security/sandbox/approval)
- `codex/rules/default.rules` (rules por prefixo de comando)
- `docs/codex-ide-slash-commands.md` (referencia dos slash commands da IDE)

## Exemplos de testes por linguagem

### Node.js
```yaml
tests:
  modes:
    smoke: "npm run test:smoke"
    unit: "npm run test:unit"
    integration: "npm run test:integration"
    e2e: "npm run test:e2e"
    slow: "npm run test:slow"
    coverage: "npm run coverage"
    regression: "npm test"
    release: "npm run test:release"
    docker_smoke: "npm run test:docker-smoke"
    matrix: "npm run test:matrix"
    split: "npm run test:split"
```

### Python
```yaml
tests:
  modes:
    smoke: "pytest -q --tb=short --disable-warnings tests/unit/test_utils/test_package_smoke.py"
    unit: "pytest -q --tb=short --disable-warnings tests/unit -m 'not slow and not release'"
    integration: "pytest -q --tb=short --disable-warnings tests/integration"
    e2e: "pytest -q tests/e2e"
    slow: "pytest -q -m slow"
    coverage: "pytest --cov -q --cov-report=term-missing --cov-report=xml:coverage.xml"
    regression: "pytest -q --tb=short --disable-warnings"
    release: "pytest -q --tb=short --disable-warnings -m 'not slow'"
```

### Java (Maven)
```yaml
tests:
  modes:
    unit: "mvn test -Dtest=*UnitTest"
    integration: "mvn test -Dtest=*IT"
    e2e: "mvn test -Dtest=*E2E"
```

### Java (Gradle)
```yaml
tests:
  modes:
    unit: "./gradlew test"
    integration: "./gradlew integrationTest"
    e2e: "./gradlew e2eTest"
```

### Go
```yaml
tests:
  modes:
    unit: "go test ./..."
    integration: "go test ./... -run Integration"
    e2e: "go test ./... -run E2E"
```

### Flutter
```yaml
tests:
  modes:
    unit: "flutter test"
    integration: "flutter test integration_test"
```
