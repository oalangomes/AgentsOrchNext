# Relatório de execução — benchmark SAP Commerce / Ollama

Data da consolidação: 2026-09-28  
Repositório: `oalangomes/AgentsOrchNext`  
PR: [#300 — bench(sap): add governed paired Solr G0/G1 development driver](https://github.com/oalangomes/AgentsOrchNext/pull/300)

## 1. Resumo executivo

O benchmark governado completo não foi executado até retrieval/comparability porque nenhum caminho de GPU disponível passou integralmente pelo preflight obrigatório.

Foram comprovados dois defeitos independentes:

1. **Ollama Windows:** o blocker original foi reproduzido exatamente sob carga normal sustentada. O request 208 da fase `500 × 32` falhou com HTTP 400 em `/tokenize`, `dial tcp 127.0.0.1:<porta>` e `connectex`. A captura de rede mostrou esgotamento/conflito da faixa dinâmica TCP do Windows: apenas 1.000 portas (`10000–10999`), 725 conexões em `TIME_WAIT` e 600 linhas envolvendo a porta interna `10358` do runner.
2. **Ollama Linux no WSL com ROCm/ROCDXG:** requests normais foram acelerados pela RX 7800 XT, mas inputs grandes travaram o runner. O erro recorrente foi `GpuMemory: Failed to evict allocation before destroy`, seguido de timeout e HTTP 400 quando o cliente cancelou o request. O comportamento ocorreu com 100% das camadas na GPU e com offload parcial.

O Ollama Linux/WSL em CPU passou todo o protocolo de stress, incluindo 152k, 426k, aproximadamente 1 MiB e 200 requests posteriores. Entretanto, CPU-only foi considerado operacionalmente inviável para a indexação completa do corpus.

Conclusão operacional: **Windows Ollama e WSL/ROCDXG não são ambientes confiáveis para este benchmark com GPU. O próximo ambiente recomendado é Linux nativo/bare-metal com ROCm.**

## 2. Identidade da execução

| Campo | Valor |
|---|---|
| Branch | `feat/issue-290-sap-paired-driver` |
| Repository SHA | `3a5de30c343de06e90b6cf1e64c96ee89de804a4` |
| PR head SHA | `3a5de30c343de06e90b6cf1e64c96ee89de804a4` |
| Base | `main` |
| Estado do PR | `OPEN` |
| Corpus | `oalangomes/sapcomm` |
| Corpus revision | `e16c79ad3179a7286b014d8dde8fe53a134caffa` |
| Corpus checksum | `bcb4196e42873f0e9de20c6d126ee792795957749bb9ee863835d0f4324ea301` |
| Benchmark id | `sap-commerce-retrieval-v1-dev-smoke` |
| Driver | `sap-commerce-retrieval-v1` |
| Manifest fingerprint | `sha256:931726c36a7090f43a13141cfa3a5624b15a7047c368d4274a099b2baef0d462` |
| Execution identity | `sha256:d5845dd40133af47bac51000920112a2951ac34094f7111ee58d3712615a3dd1` |
| Projection fingerprint | `sha256:cfd4a63f85c8e4034bf17f0f82f08a47c717d52e75a9180ffb1eb6cad719e039` |

O plano governado foi revalidado sem executar o benchmark. Evidência: [`benchmark-plan.json`](benchmark-plan.json).

## 3. Controles científicos preservados

Os controles congelados do PR #300 permaneceram inalterados:

| Controle | Valor |
|---|---|
| Modelo de embedding | `embeddinggemma` |
| Digest do modelo | `85462619ee721b466c5927d109d4cb765861907d5417b9109caebc4e614679f1` |
| Dimensão | `768` |
| Request batch | `32` |
| Timeout governado | `120 s` |
| Retrieval | `hybrid` |
| Candidate budget | `80` |
| Fusion | `RRF`, `k=60` |
| Projection | `v3` |
| Solr | duas instâncias isoladas, G0/G1 |
| G0 | KnowledgePack explicitamente desabilitado |
| G1 | `sap.commerce@8` explicitamente habilitado |
| Ground Truth | nenhuma alteração |

Os ensaios com timeout de `180 s` foram diagnósticos posteriores e estão marcados como **não comparáveis** ao timeout governado de `120 s`.

## 4. Ambiente WSL2

### 4.1 Snapshot final

| Item | Valor observado |
|---|---|
| Distribuição | Ubuntu 24.04.3 LTS (Noble Numbat) |
| Arquitetura | `x86_64` |
| Kernel | `6.18.33.2-microsoft-standard-WSL2` |
| WSL | `2.7.14.0` |
| systemd | ativo/running |
| CPU exposta ao WSL | 8 CPUs |
| Memória | 19 GiB |
| Swap | 8 GiB |
| GPU | AMD Radeon RX 7800 XT, `gfx1101`, 60 CUs |
| Driver Windows observado ao final | `32.0.31041.1004`, 2026-08-16 |
| Interface GPU no WSL | `/dev/dxg` |
| Interfaces ausentes | `/dev/kfd`, `/dev/dri` |

O ambiente inicial usava kernel WSL `6.6.87.2` e driver AMD antigo (`31.0.22030.2`, 2023). Após atualização/reboot, o WSL passou a expor a RX 7800 XT ao runtime ROCDXG.

### 4.2 Stack GPU instalado no WSL

| Componente | Versão |
|---|---|
| ROCm | `7.2.1.70201-81~24.04` |
| HIP runtime | `7.2.53211.70201-81~24.04` |
| `rocminfo` | `1.0.0.70201-81~24.04` |
| ROCDXG | `1.2.2` |
| Ollama Linux | `0.34.4` |
| Add-on Ollama ROCm | `rocm_v7_2` |

O `rocminfo` detectou a RX 7800 XT como agente GPU `gfx1101`, com `KERNEL_DISPATCH`. O serviço Ollama permaneceu limitado a `127.0.0.1:11434` e não reutilizou o servidor Windows.

Artefatos de instalação:

- [`rocm-install.log`](../sap-linux-wsl/gpu-setup/rocm-install.log)
- [`wsl-rocm.conf`](../sap-linux-wsl/gpu-setup/wsl-rocm.conf)
- [`identity.txt`](../sap-linux-wsl/evidence/identity.txt)

## 5. Validação funcional do Ollama Linux

Antes dos testes de carga foram validados:

- `ollama --version`: `0.34.4`;
- `ollama list`: `embeddinggemma:latest` presente;
- `/api/tags`: modelo/digest corretos;
- `/api/ps`;
- `/api/embed`: HTTP 200;
- dimensão: `768`;
- bind: somente `127.0.0.1:11434`.

Antes da instalação ROCm, o Ollama reportava `id=cpu`, `total_vram=0` e `100% CPU`. Após ROCm/ROCDXG, os logs registraram `ROCm0`, RX 7800 XT, `25/25` camadas offloaded e o mesmo modelo integralmente em VRAM.

## 6. Matriz de stress

| Ambiente/condição | Timeout | Resultado | Evidência principal |
|---|---:|---|---|
| WSL Linux, CPU-only, protocolo completo | 120 s | **PASS** | A 500×32, B 152k/426k/~1 MiB e C 200×32 passaram |
| WSL Linux, ROCm 100% GPU, protocolo completo | 120 s | **FAIL** | A passou; B-152k expirou; `GpuMemory` falhou |
| WSL Linux, ROCm 100% GPU, 152k isolado | 180 s | **FAIL** | timeout; HTTP 400 em 3m; mesmo erro `GpuMemory` |
| WSL Linux, Vulkan forçado | — | **INAPTO** | nenhum dispositivo Vulkan; fallback para 100% CPU |
| WSL Linux, ROCm parcial 12/25 | 180 s | **FAIL** | `21% CPU / 79% GPU`; timeout em 180,095 s; mesmo erro `GpuMemory` |
| Windows Ollama, 152k isolado | 180 s | **PASS** | HTTP 200 em 7,166 s |
| Windows Ollama, protocolo completo | 180 s | **FAIL-FAST** | request 208 da fase A: HTTP 400 `/tokenize` + `connectex` |

### 6.1 WSL Linux CPU-only

O protocolo completo passou com zero retries:

| Fase | Resultado |
|---|---|
| A — 500 requests × 32 | 16.000 inputs; 497,048 s; média 0,994 s/request |
| B — 152k | 5,617 s |
| B — 426k | 3,500 s |
| B — ~1 MiB/request | 84,868 s |
| C — 200 requests × 32 | 6.400 inputs; 205,141 s; média 1,025 s/request |

Não houve HTTP 400, `/tokenize`, `dial tcp`, `connectex` ou erro de conexão.

Evidências:

- [`stress-result.json`](../sap-linux-wsl/stress-cpu/stress-result.json)
- [`stdout.log`](../sap-linux-wsl/stress-cpu/stdout.log)
- [`stderr.log`](../sap-linux-wsl/stress-cpu/stderr.log)

### 6.2 WSL Linux ROCm, 100% GPU

O modelo foi carregado integralmente na RX 7800 XT (`25/25` camadas; `size_vram=681417113`).

- A — 500×32: passou em 182,679 s, média 0,365 s/request;
- B — 152k: timeout em 120 s;
- runner: `GpuMemory: Failed to evict allocation before destroy`;
- servidor: HTTP 400 após o cancelamento no limite de 2 minutos;
- B-426k, B-~1 MiB e C não foram executados devido ao fail-fast.

Evidências:

- [`stress-result.json`](../sap-linux-wsl/stress-gpu/stress-result.json)
- [`marker-scan.log`](../sap-linux-wsl/stress-gpu/marker-scan.log)
- [`ollama-journal.log`](../sap-linux-wsl/stress-gpu/ollama-journal.log)

### 6.3 WSL Linux ROCm, timeout diagnóstico de 180 s

Uma tentativa isolada de 152k, ainda com 100% GPU, expirou novamente. O servidor registrou HTTP 400 exatamente em `3m0s`, após o cliente cancelar, e o runner repetiu `Failed to evict allocation before destroy`.

Evidências:

- [`result.json`](../sap-linux-wsl/stress-gpu-timeout-180s/result.json)
- [`marker-scan.log`](../sap-linux-wsl/stress-gpu-timeout-180s/marker-scan.log)

### 6.4 Incidente de configuração de timeout

Durante o diagnóstico, “180 min” foi inicialmente interpretado literalmente como 180 minutos, quando a intenção era 180 segundos. A chamada foi cancelada manualmente após 27m46s; não foi tratada como resultado comparável. Ela também registrou o mesmo erro `GpuMemory` e deixou o runner sem responder a requests pequenos até o restart do serviço.

Os artefatos foram preservados para auditoria em [`stress-gpu-timeout-misconfigured-180m`](../sap-linux-wsl/stress-gpu-timeout-misconfigured-180m/).

### 6.5 Vulkan no WSL

O backend `vulkan` foi forçado com `OLLAMA_LLM_LIBRARY=vulkan`. O loader e `libggml-vulkan.so` estavam presentes, e o usuário `ollama` pertencia aos grupos `video` e `render`. Mesmo assim, nenhum dispositivo Vulkan foi descoberto no WSL; o Ollama carregou o modelo em `100% CPU`. O payload grande não foi executado nessa condição.

O override temporário foi removido após a qualificação. O arquivo-fonte permanece em [`wsl-vulkan-test.conf`](../sap-linux-wsl/gpu-setup/wsl-vulkan-test.conf).

### 6.6 ROCm parcial — 12/25 camadas

O request curto confirmou offload real:

- comando do runner: `-ngl 12`;
- camadas: `12/25` na GPU;
- `ollama ps`: `21% CPU / 79% GPU`;
- VRAM do modelo: `568286248` bytes;
- embedding curto: 768 dimensões.

O payload de 152k expirou em `180,094664 s`. O runner repetiu `Failed to evict allocation before destroy`, e o servidor registrou HTTP 400 em `3m0s`. Portanto, reduzir o offload não eliminou a falha ROCDXG.

Evidências:

- [`result.json`](../sap-linux-wsl/stress-gpu-partial-12-timeout-180s/result.json)
- [`marker-scan.log`](../sap-linux-wsl/stress-gpu-partial-12-timeout-180s/marker-scan.log)
- [`ollama-journal.log`](../sap-linux-wsl/stress-gpu-partial-12-timeout-180s/ollama-journal.log)

## 7. Comparação com Ollama Windows

### 7.1 Identidade

| Item | Valor |
|---|---|
| Endpoint | `http://172.21.32.1:11434` |
| Versão | `0.34.1` |
| Modelo | `embeddinggemma:latest` |
| Digest | igual ao Linux/WSL |
| Dimensão | 768 |
| GPU | modelo integralmente em VRAM (`size_vram == size`) |

Nenhuma configuração, instalação ou restart do Ollama Windows foi realizado.

### 7.2 Payload isolado de 152k

O payload isolado passou:

- HTTP 200;
- 32 embeddings de 768 dimensões;
- 156.140 bytes por request;
- 7,166 s;
- zero retries.

Evidência: [`result.json`](../sap-windows-ollama-timeout-180s/result.json).

### 7.3 Stress completo e reprodução do blocker

Na sequência completa, a fase A falhou antes de chegar aos payloads grandes:

- requests 1–207 passaram;
- request `A-500x32-0208` falhou;
- duração até a falha: 71,351 s;
- erro: HTTP 400 em `POST http://127.0.0.1:10358/tokenize`;
- detalhe: `dial tcp 127.0.0.1:10358: connectex`;
- retries: 0;
- teste encerrado imediatamente.

O processo `ollama.exe serve` permaneceu ativo. A inspeção TCP imediatamente após a falha mostrou:

| Evidência de rede | Valor |
|---|---:|
| Faixa dinâmica IPv4 TCP | `10000–10999` |
| Quantidade de portas dinâmicas | 1.000 |
| Conexões Windows em `TIME_WAIT` | 725 |
| Linhas `TIME_WAIT` envolvendo a porta 10358 | 600 |
| Listener em 10358 | presente |

Isso explica por que aumentar o timeout não resolve: a falha é de disponibilidade/reutilização de socket local no runtime Windows, não de duração de inferência.

Evidências:

- [`stress-result.json`](../sap-windows-ollama-stress-180s/stress-result.json)
- [`stderr.log`](../sap-windows-ollama-stress-180s/stderr.log)
- [`marker-scan.log`](../sap-windows-ollama-stress-180s/marker-scan.log)
- [`windows-dynamic-port-range.txt`](../sap-windows-ollama-stress-180s/windows-dynamic-port-range.txt)
- [`windows-port-10358.txt`](../sap-windows-ollama-stress-180s/windows-port-10358.txt)
- [`windows-tcp-state-counts.txt`](../sap-windows-ollama-stress-180s/windows-tcp-state-counts.txt)

## 8. Solr e execução governada

### 8.1 Solr isolado

Foram provisionadas duas instâncias `solr:9.10.1` em projeto Compose isolado `agentsorch-sap-linux-wsl`:

| Braço | Porta | Collection |
|---|---:|---|
| G0 | 28987 | `agentsorch-sap-linux-wsl-g0` |
| G1 | 28988 | `agentsorch-sap-linux-wsl-g1` |

Ambas ficaram `healthy` e responderam ao admin ping. Nenhum container/volume de outro projeto foi removido. Após a tentativa interrompida, somente os recursos do projeto isolado foram removidos. No snapshot final não existem containers Solr desse projeto.

Configuração preservada em [`solr.env`](../sap-linux-wsl/solr.env).

### 8.2 Tentativas governadas

1. Uma tentativa anterior usando o Ollama Windows falhou durante `SolrKnowledgeIndex.full_rebuild`, no caminho de embedding do braço em indexação, com o blocker original em `127.0.0.1:10251/tokenize`. O executor não produziu envelope final de sucesso.
2. A tentativa com Ollama Linux/WSL CPU foi iniciada no HEAD atual e permaneceu vários minutos em aquisição/scan. Ela foi interrompida por decisão explícita de migrar a execução para GPU antes de assumir o custo completo de indexação. Não havia documentos úteis em G0/G1 no ponto da interrupção e nenhum envelope final foi emitido.
3. As condições WSL GPU não avançaram ao benchmark porque o preflight de 152k falhou. Isso evitou criar índices caros sob uma configuração já comprovadamente instável.

Evidência da falha governada Windows: [`stderr.log`](../sap-local/d5845dd40133af47bac51000920112a2951ac34094f7111ee58d3712615a3dd1/stderr.log).

## 9. G0/G1, comparabilidade e validação

| Item | Resultado |
|---|---|
| Plano/manifest governado | **válido** |
| Dois Solr isolados | **validados operacionalmente** |
| G0 indexing completo | **não concluído** |
| G1 indexing completo | **não iniciado/concluído** |
| G0/G1 retrieval | **não executado** |
| Comparability | **não calculada** |
| Validation result do benchmark | **não disponível** |
| Alteração de Ground Truth | **nenhuma** |

Não há resultado científico G0/G1 publicável. A ausência de comparability não deve ser interpretada como empate ou falha do KnowledgePack; a execução foi bloqueada antes dessa etapa.

## 10. Conclusões

### 10.1 Sobre o blocker Windows

O blocker foi reproduzido de forma determinística sob carga sustentada e está associado ao caminho interno Windows `Ollama -> runner /tokenize` e à pressão sobre uma faixa dinâmica TCP limitada. Aumentar o timeout de request não corrige esse problema.

### 10.2 Sobre Ollama Linux no WSL

- Em CPU, o runtime Linux eliminou o blocker `/tokenize/connectex` e passou o stress completo.
- Em GPU, o WSL/ROCDXG introduziu um blocker diferente e repetível de gerenciamento de memória.
- Vulkan não expôs uma GPU utilizável no ambiente atual.
- Offload parcial ROCm não resolveu o travamento.

Portanto, a conclusão não é que WSL não suporta GPU em geral. A conclusão comprovada é que **esta combinação WSL2 + RX 7800 XT + ROCm 7.2.1 + ROCDXG 1.2.2 + Ollama 0.34.4 não é confiável para os inputs e o padrão de carga deste benchmark**.

### 10.3 Próximo ambiente recomendado

Executar o mesmo protocolo em Linux nativo/bare-metal, com:

- driver AMD Linux e ROCm suportados para a RX 7800 XT;
- dispositivos `/dev/kfd` e `/dev/dri` nativos;
- Ollama Linux e add-on ROCm;
- stress completo antes de Solr/indexação;
- timeout governado restaurado para 120 s na execução comparável;
- mesmos SHA, corpus, modelo, batch, candidate budget, RRF, Projection e Ground Truth.

## 11. Integridade e alterações realizadas

- Nenhum commit foi criado.
- Nenhuma mudança arquitetural ou de código do produto foi feita para deixar o benchmark verde.
- Nenhuma configuração do Ollama Windows foi alterada.
- As mudanças de ambiente ficaram restritas ao WSL: Ollama Linux, ROCm/ROCDXG, add-on ROCm e overrides systemd.
- Scripts e evidências experimentais foram gravados somente em `.artifacts/`.
- Alterações rastreadas já presentes em `.gitignore` e `.serena/project.yml` não foram incorporadas ao experimento nem modificadas para este relatório.

## 12. Resultado final do objetivo

Os critérios A e B originais não foram alcançados literalmente:

- A não foi concluído porque o benchmark Linux/WSL não avançou até retrieval/comparability em uma condição GPU viável.
- B não foi concluído porque o problema observado no WSL GPU foi diferente do `/tokenize/connectex` do Windows.

Entretanto, a execução produziu uma conclusão causal mais precisa:

1. o blocker `/tokenize -> 127.0.0.1:<ephemeral> -> connectex` foi reproduzido no Ollama Windows e acompanhado por evidência de pressão/esgotamento da faixa dinâmica de portas;
2. o mesmo blocker não apareceu no Ollama Linux/WSL CPU;
3. o caminho WSL GPU/ROCDXG falhou por um defeito independente de memória;
4. Linux nativo é o próximo ambiente necessário para obter GPU e manter o desenho científico do benchmark.
