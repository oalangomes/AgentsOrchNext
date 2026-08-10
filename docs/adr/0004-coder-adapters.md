# ADR 0004: Adapters por coder

## Status

Aceito.

## Implementacao

Completa. O contrato normalizado possui adapters para Codex, Claude, Gemini e
CLI generica, com doctor, opcoes por adapter, timeout, cancelamento e telemetria.

## Contexto

Codex CLI e outros coder CLIs possuem comandos, flags, modelos, niveis de
raciocinio, sandboxes e formatos de saida diferentes. Acoplar o runtime a uma
CLI impede evolucao e torna configuracao inconsistente.

## Decisao

Cada coder possui um adapter que implementa um contrato normalizado de
`Invocation -> AdapterResult`.

Modelo, reasoning, budget de contexto, sandbox, timeout e outras capacidades
sao configurados por adapter. O runtime valida a intencao comum; o adapter
traduz apenas opcoes suportadas pela ferramenta real.

Codex CLI sera o primeiro adapter e o unico necessario para validar o MVP.

## Consequencias

- novos coders nao alteram o nucleo do runtime;
- opcoes nao suportadas falham explicitamente;
- agentes declaram coders compativeis;
- testes de contrato podem ser compartilhados entre adapters;
- descoberta de executavel e diagnostico fazem parte do adapter;
- a expansao para outros coders ocorre somente depois da validacao do primeiro
  fluxo; Codex, Claude e Gemini hoje possuem adapters separados.
