# Codex IDE Slash Commands

Referencia baseada em:
<https://developers.openai.com/codex/ide/slash-commands>

## Comandos nativos do Codex

| Command | Description |
|---|---|
| `/auto-context` | Liga/desliga Auto Context para incluir contexto recente da IDE. |
| `/cloud` | Alterna para modo cloud (execucao remota). |
| `/cloud-environment` | Seleciona o ambiente cloud quando em modo cloud. |
| `/feedback` | Abre dialogo para envio de feedback com logs opcionais. |
| `/local` | Alterna para modo local no workspace atual. |
| `/review` | Inicia modo de code review para alteracoes locais/base branch. |
| `/status` | Mostra thread id, uso de contexto e limites. |

## Convencoes do AgentsOrch no chat

Os comandos abaixo nao fazem parte do registry nativo do Codex.
Eles sao uma convencao suportada pelo router exportado em `codex/skills/agentsorch-router`.

| Command | Description |
|---|---|
| `/agentsorch` | Mostra a ajuda curta do router do AgentsOrch e um resumo das acoes expostas. |
| `/agentsorch list` | Lista as skills/agentes exportados pelo runtime `codex/skills`. |
| `/agentsorch run <acao>` | Encaminha para a skill correspondente, priorizando MCP -> pipeline -> run-agent. |
