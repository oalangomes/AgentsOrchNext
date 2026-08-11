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
- discovery no `github-issues` pulado com `direct_reference_resolved`;
- `#1385` e `#1386` alcançadas por relationships reais;
- referências não resolvidas: zero;
- seis relationships seguidas;
- conteúdo compilado contém `grant`, `medications:read`, cursor, períodos
  30/180 e paginação 20/50;
- provider consultado: `github-issues`, com uma chamada direct inicial, seis
  fetches de relationship e zero chamadas de discovery;
- 21 evidências selecionadas, de sete issues (`#1385`, `#1386`, `#1387`,
  `#1389`, `#1390`, `#1391`, `#1393`);
- 11.844 caracteres, aproximadamente 2.954 tokens;
- relationships descartadas: 11 ciclos/já resolvidas, 5 cross-repo, 28 por
  profundidade máxima e 12 por tipo não permitido;
- Context Recall: `1.0` para o ground truth `#1385/#1386/#1387`;
- Context Precision: `0.4286`, acima do `0.3333` anterior, porque o discovery
  redundante deixou de adicionar duas issues; quatro issues relacionadas ainda
  são selecionadas pelo traversal governado.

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
- provider consultado: `github-issues`, com uma chamada de discovery e seis
  fetches de relationship;
- 24 evidências selecionadas, de nove issues (`#1385` a `#1393`);
- 14.183 caracteres, aproximadamente 3.538 tokens;
- seis relationships seguidas; descartes: 27 ciclos/já resolvidas, 11
  cross-repo, 15 por profundidade máxima e 31 por tipo não permitido;
- Context Recall: `1.0`;
- Context Precision: `0.3333`;

## Interpretação e risco residual

Os dois gates de compilação pré-executor passaram e o provider real demonstrou
direct fetch, supressão auditável de discovery redundante e discovery real no
Gate B. A precisão do Gate A melhorou sem tuning específico para NeuroTrack. A
precisão do Gate B continua baixa porque as dependências canônicas apontam para
outras issues de implementação que também permanecem elegíveis. Isso não
removeu regras críticas nem excedeu o budget atual, mas é um alvo explícito para
calibrar profiles/authority em benchmark futuro.

Context Escape Rate não foi declarado nesta rodada. Uma medição end-to-end com
executor continua necessária para atribuir essa métrica e resultado funcional
definitivos.
