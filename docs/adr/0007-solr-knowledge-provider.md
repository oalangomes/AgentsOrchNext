# ADR 0007: Solr como Knowledge Provider inicial

## Status

Aceito.

## Implementacao

Completa. Retrieval lexical/vetorial, filtros, collections por tipo, multi-hop
limitado e proveniencia estao implementados. A CLI separada tambem cobre
bootstrap, chunking, embeddings, indexacao e remocao de documentos obsoletos.

## Contexto

Context packs podem precisar de codigo, issues, documentacao, Confluence, CDP,
MCP e outros tipos de conhecimento. O mecanismo precisa combinar texto, tags,
filtros, semantica e relacoes sem obrigar um graph database no primeiro
produto.

## Decisao

Cada context profile declara necessidades, providers e politicas de retrieval.
O profile nao depende diretamente da tecnologia. O primeiro provider externo e
Solr.

Solr pode armazenar documentos, nos e relacoes e executar:

- busca lexical;
- filtros por tags, ACL, repo, revision, trust e knowledge type;
- busca vetorial quando um query vector estiver disponivel;
- expansao multi-hop limitada por `related_ids`;
- collections diferentes por schema, seguranca, embedding ou lifecycle.

Collections nao sao criadas por profile. Perfis compartilham conhecimento e
consultam collections diferentes por `knowledge_type`.

Codigo e Git do working tree continuam sendo lidos diretamente. Solr e usado
para descoberta, conhecimento historico/remoto e relacoes; itens recuperados
mantem source e revision.

## Consequencias

- AgentsOrch opera com um unico mecanismo inicial para RAG e relacoes;
- graph database permanece um provider futuro, nao uma dependencia obrigatoria;
- `max_depth`, `max_items` e filtros limitam explosao de travessias;
- ingestao, chunking e embeddings ficam fora do runtime de context pack;
- um indice desatualizado nao substitui o working tree como source of truth.
