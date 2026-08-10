# AgentsOrch

AgentsOrch e uma camada de experiencia e governanca que transforma demandas
humanas de engenharia em execucoes auditaveis por agentes e coder CLIs.

A tese do produto e intencionalmente pequena:

```text
demanda do usuario
  -> UX Agent
  -> Demand + ExecutionPlan
  -> estado canonico + projecao por perfil
  -> agente tipado + context pack
  -> coder adapter
  -> eventos/reducer + resultado/receipt auditavel
```

Este repositorio parte dos aprendizados do prototipo anterior sem copiar todo o
seu escopo. O primeiro objetivo e provar o fluxo local com UX Agent, planner,
context packs, runtime e Codex CLI. Os contratos nascem compativeis com Hub,
mas o Hub completo entra depois que o nucleo estiver confiavel.

## Conceitos centrais

- **UX Agent**: entende a demanda e escolhe/configura o flow adequado.
- **Flow**: template declarativo, com um ou varios agentes.
- **AgentDefinition**: contrato tipado de agente, independente de classe Python
  ou local de implementacao.
- **ProfileContextPack**: contexto pequeno e rastreavel para perfis como
  functional, architecture, developer e QA.
- **Planner**: transforma demanda, flow e contratos em um ExecutionPlan.
- **CoderAdapter**: traduz uma invocacao governada para Codex CLI ou outro coder.
- **Runtime**: executa o plano com policies, budgets, gates e auditoria.
- **CanonicalContextState**: conhecimento versionado da run, reconstruivel por eventos.
- **ContextProjector**: gera a visao minima que cada perfil precisa receber.

## Estado atual

O nucleo local funciona end-to-end: interpreta demanda por regras ou LLM, gera
um plano tipado, constroi context packs, chama Codex CLI, executa gates e grava
auditoria. Consulte
[Estado atual](docs/current-status.md) antes de avaliar capacidades.

## CLI implementada

```bash
agentsorch ask "adicionar testes focados para o servico de pagamentos" \
  --constraint "alterar somente testes"
agentsorch plan "implementar login social"
agentsorch run .agentsorch/runs/run_123/plan.yaml
agentsorch context build "entender PaymentService" --profile developer
agentsorch configure suggest "configurar quality gates"
agentsorch plan "implementar login social" --planning-mode assisted
agentsorch knowledge ingest --provider knowledge-search --confirmed
agentsorch schemas export --output schemas/generated
agentsorch runs replay run_123
agentsorch runs resume run_123 --confirmed
agentsorch runs compare run_codex run_claude
agentsorch runs drift run_123
agentsorch runs merge run_codex run_claude run_merged
agentsorch executors list
agentsorch executors run test --input '{"command":["python3","-m","pytest","-q"]}'
```

## Inicio rapido

```bash
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -e . --no-build-isolation
.venv/bin/agentsorch doctor coder codex
.venv/bin/agentsorch plan "cobrir testes da classe PaymentService"
.venv/bin/agentsorch ask "cobrir testes da classe PaymentService" \
  --execute --confirmed --reasoning-effort low
```

Configuracao do repositorio e opcional. `agentsorch init` cria somente
`.agentsorch/config.yaml` e `.agentsorch/.gitignore`; defaults builtin permitem
planejar e executar sem scaffolding amplo.

Adapters nativos existem para Codex, Claude e Gemini CLI. Cada adapter traduz
somente opcoes suportadas e falha explicitamente para configuracoes sem
equivalente. Context packs possuem cache persistente e o provider Solr inclui
retrieval lexical/vetorial, filtros, multi-hop e pipeline de ingestao separado.

## Documentacao

O [indice da documentacao](docs/index.md) consolida a definicao do produto,
arquitetura, configuracao, context packs, adapters, estrategia de Hub,
reaproveitamento do prototipo e roadmap.

## Desenvolvimento

```bash
python3 -m pytest -q
python3 -m mypy src tests
PYTHONPATH=src python3 -m agentsorch.cli plan \
  "cobrir testes da classe X" --intent tests
```
