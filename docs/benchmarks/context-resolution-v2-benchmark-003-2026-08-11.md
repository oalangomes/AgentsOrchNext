# Context Resolution V2 — Benchmark 003

Data: 11 de agosto de 2026.

## Escopo

Validação manual pré-executor do `ContextResolver` contra o repositório real
privado `oalangomes/NeuroTrack_MS`, usando o provider read-only
`github-issues`, autenticação externa via `gh`, rede de contexto explicitamente
habilitada e traversal limitado aos tipos `depends_on` e `blocked_by`.

Nenhum token, header HTTP ou conteúdo bruto de resposta foi persistido. Codex e
Copilot não foram invocados nesta medição.

## Gate A — referência explícita

Entrada:

```text
Implemente get_medication_history conforme #1387.
```

Resultado antes do executor:

- `#1387` resolvida por fetch direto;
- `#1385` e `#1386` alcançadas por relationships reais;
- referências não resolvidas: zero;
- seis relationships seguidas;
- conteúdo compilado contém `grant`, `medications:read`, cursor, períodos
  30/180 e paginação 20/50;
- Context Recall: `1.0` para o ground truth `#1385/#1386/#1387`;
- Context Precision: `0.3333` por incluir seis issues relacionadas adicionais.

## Gate B — discovery sem ID

Entrada sem número de issue:

```text
Implemente uma capability read-only get_medication_history para external
assistants com autorização governada, paginação e limites de período.
```

Resultado antes do executor:

- busca real e restrita ao repositório encontrou `#1387`;
- traversal alcançou `#1385` e `#1386`;
- referências não resolvidas: zero;
- o contexto contém todos os marcadores críticos do Gate A;
- Context Recall: `1.0`;
- Context Precision: `0.3333`;
- Context Escape Rate offline: `0.0` sem fontes adicionais do executor.

## Interpretação e risco residual

Os dois gates de compilação pré-executor passaram e o provider real demonstrou
discovery além do fake client. A precisão ainda é baixa porque as dependências
canônicas apontam para outras issues de implementação que também permanecem
elegíveis. Isso não removeu regras críticas nem excedeu o budget atual, mas é um
alvo explícito para calibrar profiles/authority em benchmark futuro.

O `0.0` de escape é uma métrica offline com conjunto de fontes descobertas pelo
executor vazio; não substitui uma execução funcional comparativa. Uma medição
end-to-end com executor continua necessária para atribuir Context Escape Rate e
resultado funcional definitivos.
