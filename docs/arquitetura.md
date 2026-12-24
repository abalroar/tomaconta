# Arquitetura do toma.conta

Guia para quem vai manter ou avaliar o projeto: time de Tecnologia, cientista de dados ou
desenvolvedor. Descreve o código como ele está em dezembro de 2026. Os manuais operacionais
(publicação, autosserviço, AWS) estão listados em [README.md](README.md).

Em uma frase: o toma.conta é um aplicativo web em Python ([Streamlit](https://streamlit.io)) que
baixa dados públicos do Banco Central e da Susep, guarda cada base em arquivos Parquet e monta
telas, planilhas e slides a partir desses arquivos. Não há banco de dados relacional, não há
login de usuário final e não há modelo de IA dentro do app; a IA foi usada para escrever o código.

## 1. Visão geral

```text
 FONTES PÚBLICAS                    EXTRAÇÃO E VALIDAÇÃO              ARTEFATOS                    APP
 ─────────────────                  ────────────────────              ─────────                    ───
 Olinda (OData)  ─┐                 utils/ifdata_cache/*.py           data/cache/<base>/           app1.py
 SGS (REST)      ─┤                 (um módulo por base)              dados.parquet               + tabs/*.py
 ZIPs do BC/Susep─┼──►  tools/ e scripts/ (linha de comando)  ──►     metadata.json     ──►   telas, Excel,
 Endpoints dos   ─┤                 tela "Atualizar Base"             data/bundled/<base>/        PowerPoint
 sites do BC     ─┘                 serviço de atualização            GitHub Release (assets)
                                                                      armazenamento oficial
```

A regra que organiza tudo: **a extração pesada acontece fora da tela**. As telas leem arquivos
já materializados e só fazem consultas ao vivo em poucos casos (seção 7).

## 2. Como o repositório está organizado

| Caminho | O que é |
| --- | --- |
| `app1.py` | Ponto de entrada (`streamlit run app1.py`). Tem cerca de 26 mil linhas: configuração da página, carga de dados, navegação e um despacho `if/elif menu == "..."` com uma ramificação por tela. Várias telas ainda vivem aqui dentro. |
| `tabs/` | Telas já extraídas de `app1.py` em módulos próprios (por exemplo `about.py` é a home, `fgc_5114.py`, `seguros.py`, `cockpit.py`). Cada uma expõe `render(api)`, onde `api` é um dicionário de funções que o `app1.py` empresta. |
| `utils/` | Regras de negócio e de apresentação: cálculos, formatação, exportação para Excel e PowerPoint, navegação (`header_navigation.py`), padrão visual (`tc_design.py`). |
| `utils/ifdata_cache/` | A camada de dados. Um módulo por base (`principal.py`, `bloprudencial.py`, `scr_data.py`, `taxas_juros_historico.py`…), a classe comum `BaseCache` (`base.py`), o registro `CacheManager` (`manager.py`), a configuração de releases (`release_config.py`), o armazenamento oficial versionado (`official_store.py`) e o serviço de atualização (`update_*.py`, `durable_jobs.py`). |
| `grandes_bancos/` | Módulo separável da tela Grandes Bancos: motor que lê os sites de RI dos bancos (`gdes/`) e suas regras (`config/`). Não importa nada do resto do app; só `tabs/grandes_bancos.py` o importa. Ver `docs/grandes_bancos.md`. |
| `data_sources/` | Metadados do plano de contas COSIF. |
| `tools/` | Programas de linha de comando para operar as bases: `update_all.py` (atualiza tudo), `update_caches_cli.py` (uma base), `update_financial_analysis.py`, `refresh_cache_backend.py` (snapshot e rollback), `update_service_cli.py` (serviço de atualização), auditorias e `prune_caches.py`. |
| `scripts/` | Ingestões que não cabem no fluxo padrão: Susep (com robô próprio), FGC, COSIF 4010, concessões do BC e o check de unicidade do menu. |
| `data/bundled/` | Bases publicadas **dentro do Git**, uma pasta por base (`dados.parquet` + `metadata.json`). É o que o site usa sem precisar de rede. |
| `data/cache/` | Bases geradas na máquina (runtime). Ignorado pelo Git, com exceção do histórico de taxas de juros. |
| `data/cache_versions/` | Snapshots locais para rollback, criados por `refresh_cache_backend.py`. Não versionado. |
| `data/*.json` | Configurações editáveis: mapeamentos da DRE, grupos de peers, comentários de crédito, cadastro de reserva. |
| `tests/` | Cerca de 150 arquivos e 2.100 testes `pytest`. |
| `.github/workflows/atualizar-base.yml` | Consulta o BCB, prepara a prévia, publica e restaura o pacote do site público. |
| `.github/workflows/tests.yml` | CI: roda os testes em Python 3.11, um processo por vCPU, a cada pull request e na `main`. |
| `.github/workflows/imagem.yml` | CI: faz `docker build` quando muda o `Dockerfile`, o `.dockerignore` ou o `requirements.txt`. |
| `.github/workflows/grandes_bancos.yml` | Robô de grandes bancos: agenda própria, lê os RIs e publica `data/bundled/grandes_bancos/`. |
| `Dockerfile`, `docker-compose.yml` | Execução fora do Streamlit Cloud: o app e o processo de atualização no mesmo volume (ver `docs/aws.md`). |
| `.streamlit/config.toml` | Tema e opções do Streamlit. Os segredos ficam fora do repositório (seção 9). |
| `outputs/` | Entregáveis gerados (planilhas, decks). Não faz parte do app. |

### Como o Streamlit executa o código

Para quem vem de outro framework web, o ponto mais contraintuitivo: **a cada clique, o Streamlit
roda o script `app1.py` inteiro de novo**, de cima para baixo. Não há rotas nem controladores.

- O estado entre execuções fica em `st.session_state` (por exemplo `menu_atual`, a tela aberta).
- A navegação é só um valor: o cabeçalho (`utils/header_navigation.py`) troca `menu_atual`, e o
  `if/elif` de `app1.py` desenha a tela correspondente. O parâmetro `?menu=` na URL abre uma tela
  direto.
- Para não recalcular tudo a cada clique, as funções caras usam cache em memória (seção 8).
- Módulos importados ficam em memória entre execuções. Por isso, no Streamlit Cloud, um módulo
  alterado às vezes só entra depois de reiniciar o app; `app1.py` tem um helper
  (`_importar_atualizado`) que recarrega um módulo quando falta um nome novo.

## 3. API: o que é e quais o app usa

Uma **API** é um endereço na internet feito para ser lido por programas, não por pessoas. O
programa monta uma URL com parâmetros, faz uma requisição HTTP e recebe dados estruturados
(normalmente JSON). O toma.conta conversa com o BC de três formas, e vale separar:

1. **APIs documentadas**: o BC publica o contrato e promete estabilidade. Olinda e SGS.
2. **Arquivos para download**: ZIPs com CSV publicados em páginas do BC e da Susep. Não é API no
   sentido estrito; o programa baixa o arquivo inteiro e lê.
3. **Endpoints internos dos sites do BC**: URLs que o próprio site do BC chama por trás das
   páginas. Não são documentados para terceiros; o app imita o navegador (seção 6).

Nenhuma dessas fontes exige chave de acesso. Todas as requisições usam a biblioteca `requests`,
com tempo limite e novas tentativas em erros temporários (408, 429, 5xx).

### Mapa das bases

| Base (nome no código) | Fonte | Como chega | Periodicidade | Telas |
| --- | --- | --- | --- | --- |
| `principal`, `capital`, `ativo`, `passivo`, `dre`, `carteira_pf`, `carteira_pj`, `carteira_instrumentos` (+ versões `_individual`) | IF.data | Olinda `IFDATA` | trimestral | Snapshot, Rankings, Peers, Evolução, Scatter, DRE, Carteira 4.966 |
| `derived_metrics`, `critical_screens` | calculadas a partir das anteriores | processamento local | trimestral | Snapshot, Peers, Rankings |
| `bloprudencial` | COSIF 4060, conglomerados prudenciais | ZIP mensal | mensal | Explorador COSIF, Garantias, estágios |
| `cosif_4010`, `balancete_individual` | COSIF 4010, balancetes individuais | ZIP mensal por grupo | mensal | Explorador COSIF, Balanço e DRE individuais, FGC |
| `balancetes` | COSIF 4060/4066 | endpoint `informes/rest/balanco` | trimestral | análise prudencial |
| `taxas_juros_historico` | Taxas de juros por produto | Olinda `taxaJuros` | diária | Taxas de Juros por Produto |
| `spb_meios_pagamento` | Estatísticas de meios de pagamento | Olinda `MPV_DadosAbertos` | mensal/trimestral | Pagamentos |
| `mercado_imobiliario` | Mercado imobiliário | Olinda `MercadoImobiliario` | mensal | Estatísticas de crédito |
| `mercado_credito_sgs` | Séries de crédito, juros, inadimplência | SGS | mensal | Estatísticas de crédito |
| `scr_data`, `scr_segmento` | SCR.data | ZIP anual | mensal | Inadimplência, crédito por porte S1–S5 |
| `susep` | SES/Susep | ZIP (580 MB) lido por trechos, robô no GitHub Actions | mensal | Seguros |
| `fgc_5114` | IF.data + COSIF 4010 | script próprio | trimestral | FGC · Res. 5.114 |
| `grandes_bancos` | Sites de RI de 7 bancos (planilhas e PDFs) | APIs JSON da MZ Group e da Solutions IR, robô no GitHub Actions | trimestral | Grandes Bancos |

## 4. O que vem do Olinda

O Olinda (`https://olinda.bcb.gov.br/olinda/servico/...`) é a plataforma de dados abertos do BC.
Ele segue o padrão **OData**: cada serviço tem "entidades" e "funções", e a URL aceita parâmetros
de consulta padronizados.

| Parâmetro | Função | Exemplo |
| --- | --- | --- |
| `$filter` | filtra linhas no servidor | `InicioPeriodo ge '2026-09-19'` |
| `$select` | escolhe colunas | `InstituicaoFinanceira,TaxaJurosAoMes` |
| `$orderby` | ordena | `InicioPeriodo asc,Posicao asc` |
| `$top` / `$skip` | paginação (quantas linhas, a partir de qual) | `$top=10000&$skip=20000` |
| `$format` | formato da resposta | `json` |

Serviços usados:

- **`IFDATA/versao/v1`** (`utils/ifdata_cache/extractor.py`). A função `IfDataValores` recebe
  competência, tipo de instituição e número do relatório e devolve, numa chamada, todos os
  valores daquele relatório:

  ```text
  .../IFDATA/versao/v1/odata/IfDataValores(AnoMes=202606,TipoInstituicao=1,Relatorio='4')?$format=json&$top=500000
  ```

  Tipo 1 é conglomerado prudencial (padrão); tipo 3, instituição individual. Relatórios: 1 resumo, 2
  ativo, 3 passivo, 4 DRE, 5 capital, 11 e 13 carteiras PF e PJ, 16 instrumentos (Res. 4.966).
  O cadastro (nomes, códigos, segmentos) vem de entidades do mesmo serviço.
- **`taxaJuros/versao/v2`** (`utils/ifdata_cache/taxas_juros_historico.py`). Três entidades:
  `ConsultaDatas` (calendário de janelas publicadas), `ParametrosConsulta` (lista oficial de
  segmentos e produtos) e `ConsultaUnificada` (as taxas). Cada "janela" é a média ponderada das
  contratações de cinco dias úteis, por instituição e produto; sai uma janela por dia útil. A
  carga completa pede uma janela por vez (`InicioPeriodo eq '...'`); a atualização pela tela pede
  um intervalo (`InicioPeriodo ge '...'`) e pagina de 10 mil em 10 mil linhas. Cada janela é
  validada contra o calendário e a lista de produtos antes de ser gravada.
- **`MPV_DadosAbertos/versao/v1`** (`utils/ifdata_cache/spb_meios_pagamento.py`). Doze funções
  (transações por canal e instrumento, inclusive Pix). O parâmetro de período funciona como "a partir de", então uma
  chamada com data antiga traz o histórico inteiro de cada função.
- **`MercadoImobiliario/versao/v1`** (`utils/ifdata_cache/mercado_imobiliario.py`). Uma entidade
  com contratações, estoque e imóveis, baixada mês a mês com retomada.

## 5. O que vem do SGS e o que vem dos ZIPs

### SGS

O SGS (Sistema Gerenciador de Séries Temporais) é a API de séries do BC. Cada série tem um
código numérico, e a consulta é uma URL simples, sem OData:

```text
https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados?formato=json&dataInicial=01/01/2020&dataFinal=30/11/2026
```

A resposta é uma lista de pares `{data, valor}`. O catálogo das séries usadas (saldos e
concessões de crédito, juros médios, inadimplência, Selic) está em
`utils/sgs_credit_registry.py`; a busca, em `utils/sgs_credit_providers.py`; o cache, em
`utils/ifdata_cache/sgs_credit.py`.

### ZIPs dos documentos COSIF, do SCR.data e da Susep

Algumas bases só existem como arquivo. O fluxo é sempre o mesmo: baixar o ZIP, conferir a
integridade, ler o CSV de dentro sem extrair em disco, recortar as colunas usadas e gravar Parquet.

| Base | Endereço | Observação |
| --- | --- | --- |
| COSIF 4060 (BLOPRUDENCIAL) | `bcb.gov.br/content/estabilidadefinanceira/cosif/Conglomerados-prudenciais/{AAAAMM}BLOPRUDENCIAL.csv.zip` | Balancete dos conglomerados prudenciais, um arquivo por mês. A ingestão substitui o mês inteiro e não descarta linha malformada sem avisar (`bloprudencial_ingest.py`). |
| COSIF 4010 | `bcb.gov.br/content/estabilidadefinanceira/cosif/{grupo}/{AAAAMM}{SUFIXO}.csv.zip` | Balancetes individuais, um arquivo por mês e por grupo (bancos, cooperativas, consórcios…). Guarda o SHA-256 de cada ZIP (`cosif_4010.py`). |
| SCR.data | `bcb.gov.br/pda/desig/scrdata_{ANO}.zip` e `planilha_{ANO}.zip` | Um CSV por data-base dentro de cada ZIP anual. O segundo leiaute ainda traz o segmento prudencial S1–S5 (`scr_data.py`, `scr_segmento.py`). |
| Susep (SES) | `www2.susep.gov.br/download/estatisticas/BaseCompleta.zip` | 580 MB. `scripts/build_susep.py` busca só os trechos usados, sem baixar o arquivo inteiro, confere e grava o Parquet que o app lê. Cálculos em `utils/susep_seguros.py`; gráficos, tabelas e comentários descritos uma vez em `utils/seguros_setorial.py` e desenhados na tela, no PowerPoint (`utils/seguros_pptx.py`) e no Excel. |

## 6. O que imita chamadas dos sites do BC

Algumas informações aparecem em páginas do BC, mas não estão no Olinda nem no SGS. Nesses
casos o código chama as mesmas URLs que o JavaScript das páginas chama, com cabeçalhos de
navegador (`User-Agent`, `Referer`). Funciona, mas é a parte mais frágil do sistema: o BC pode
mudar esses endereços sem aviso. Por isso cada uma tem fallback ou mensagem de erro explícita.

| Uso | Endpoint | Código | Fallback |
| --- | --- | --- | --- |
| **Conselho e Diretoria**: lista de conglomerados e participantes | `www3.bcb.gov.br/informes/rest/conglomerados` | `carregar_conglomerados` em `app1.py` | `conglomerados.csv` local, depois o BLOPRUDENCIAL |
| **Conselho e Diretoria**: órgãos estatutários de cada CNPJ | `www3.bcb.gov.br/informes/rest/pessoasJuridicas` | `utils/pessoas_juridicas_api.py` (tenta GET e depois POST) | mensagem com o código HTTP |
| **Balanço, DRE e DMPL (Ind.)**: demonstrações financeiras publicadas (documento 9011) | `www3.bcb.gov.br/informes/rest/balanco/download/...` | `utils/cdsfn_live.py` | aviso na tela |
| Balancetes 4060/4066 | `www3.bcb.gov.br/informes/rest/balanco` | `utils/ifdata_cache/balancetes.py` | — |
| Arquivos que alimentam o site IF.data | `www3.bcb.gov.br/ifdata/rest/...` | `utils/ifdata_cache/ifdata_web.py` | Olinda `IFDATA` |

O último caso é uma alternativa ao Olinda: o site do IF.data baixa arquivos JSON com os valores
brutos, e `ifdata_web.py` lê esses mesmos arquivos. É ligado por `TOMACONTA_IFDATA_SOURCE=web` e
serve quando o Olinda fica para trás ou fora do ar.

## 7. O que é buscado na hora (retrieval)

"Retrieval" aqui quer dizer buscar dado sob demanda, no momento em que alguém usa a tela, em vez
de ler um arquivo já preparado. É o que torna uma tela dependente da rede e da disponibilidade
do BC.

| Situação | O que é buscado | Guardado por |
| --- | --- | --- |
| Conselho e Diretoria | conglomerados (1 h em memória) e órgãos estatutários (30 min) | memória |
| Balanço, DRE e DMPL (Ind.) | documento 9011 da instituição escolhida | — |
| Taxas de Juros: verificação | data da janela mais recente no BC (uma chamada leve ao `ConsultaDatas`) | 30 min em memória |
| Taxas de Juros: botão "Atualizar até…" | só as janelas posteriores ao histórico, para todos os produtos (~4 s para dois meses) | arquivo em `data/cache/taxas_juros_historico/recentes/` |
| Taxas de Juros sem histórico local | consulta filtrada por produto direto no Olinda | 30 min em memória |
| Primeira abertura sem a base em disco | download dos assets do GitHub Release | disco |
| Cockpit | carteiras salvas, lidas de um JSON num repositório GitHub (ou do disco, sem credencial) | — |

Todo o resto (IF.data, COSIF, SCR, SGS, SPB, Susep, FGC) é lido de Parquet já materializado.

## 8. O que fica em cache

Há três níveis, do mais durável ao mais efêmero.

**1. Disco (Parquet).** Cada base tem uma pasta com `dados.parquet` (os dados, em formato
colunar e comprimido) e `metadata.json` (competências cobertas, data de geração, total de linhas,
identidade da publicação). Bases grandes têm também dimensões (`dim_*.parquet`), áreas de
`staging` e `checkpoint.json` para retomar uma carga interrompida. Ao procurar uma base, o
`BaseCache` olha, em regra, nesta ordem:

1. armazenamento oficial versionado, quando `TOMACONTA_OFFICIAL_STORE_DIR` está definido
   (nesse modo não há download nem substituição silenciosa);
2. `data/cache/<base>/` (o que foi gerado na própria máquina);
3. `data/bundled/<base>/` (o que foi publicado no Git);
4. download dos assets do GitHub Release (`abalroar/tomaconta`, tag `v1.1-cache`).

As leituras de bases grandes são feitas com filtros do PyArrow (por produto, instituição,
período), para nunca carregar o arquivo inteiro na memória do servidor.

**2. Memória do processo.** As funções caras são decoradas com `st.cache_data` (ou o wrapper
`revision_cache_data`, que acrescenta a revisão publicada à chave). O resultado fica guardado
por argumentos e expira por TTL (de 5 min a 1 h, conforme a função). Quando o arquivo de origem
muda, um "token de versão" (assinatura do arquivo) entra nos argumentos e força o recálculo.
`st.cache_resource` guarda objetos compartilhados, como o `CacheManager`.

**3. Sessão.** `st.session_state` guarda o que vale só para o usuário atual: a tela aberta, as
instituições escolhidas e o dicionário `dados_periodos` carregado na abertura.

Os snapshots de `data/cache_versions/` não são cache de leitura: servem para voltar a uma versão
anterior das bases (`tools/refresh_cache_backend.py --restore-snapshot`).

## 9. Processos de atualização independentes

No [site público](atualizacao-publica.md), a aba envia um pedido de cada vez ao GitHub Actions. A consulta e a publicação são etapas separadas. O GitHub guarda o pacote e a referência ativa em uma branch dedicada.

Para a manutenção local, `tools/update_all.py`
roda as etapas abaixo em sequência, **cada uma em um processo separado** (a memória volta ao
sistema entre elas), com duas tentativas por etapa:

| Etapa | Comando | Bases |
| --- | --- | --- |
| Análise financeira | `tools/update_financial_analysis.py` | IF.data trimestral dos conglomerados, métricas derivadas e `critical_screens`, com validação antes de promover |
| Demais relatórios do IF.data | `update_caches_cli.py --tipo passivo …` | passivo, carteiras PF/PJ, versões individuais |
| Séries de crédito | `--tipo mercado_credito_sgs` | SGS |
| Mercado imobiliário | `--tipo mercado_imobiliario` | Olinda |
| Meios de pagamento | `--tipo spb_meios_pagamento` | Olinda |
| SCR.data | `--tipo scr_data` | ZIPs anuais |
| Crédito por porte | `--tipo scr_segmento` | ZIPs anuais |
| Taxas de juros | `--tipo taxas_juros_historico` (últimos 90 dias) | Olinda |
| Seguros | `scripts/build_susep.py` | ZIP da Susep |

Fora dessa sequência, com gatilho próprio:

- **COSIF 4060 e 4010**: tela Atualizar Base ou `scripts/ingest_cosif_4010.py`.
- **Susep no site público**: robô `atualizar_susep.yml`, em dias úteis ou pelo botão da tela Atualizar Base ([detalhes](atualizacao-publica.md#seguros-susep)).
- **FGC**: `scripts/atualizar_fgc_5114.py`, que relê o passivo individual do IF.data e o 4010.
- **Concessões do BC**: `scripts/extrair_concessoes_bc.py`.
- **Comentários de crédito, grupos de peers, base de adquirentes**: arquivos editados à mão em
  `data/`.
- **Taxas recentes**: o botão da própria tela (seção 7).
- **Grandes bancos**: workflow `grandes_bancos.yml`, com agenda própria, disparo pela tela quando
  ela vê trimestre novo nos sites e botão "Atualizar agora" (ver `docs/grandes_bancos.md`).

### Do processo ao site

Uma base atualizada precisa chegar ao servidor. Há três caminhos:

1. **Bundle no Git**: o Parquet vai para `data/bundled/`, entra por pull request e o Streamlit
   Cloud o lê depois do merge.
2. **GitHub Release**. Após a primeira publicação, o site usa a versão conferida indicada por `dados-tomaconta/ativa.json`. Consulte o [guia de operação](atualizacao-publica.md).
3. **Armazenamento oficial + serviço de atualização** (`docs/autosservico.md`): uma fila
   persistente, um worker separado do navegador, revisões imutáveis com hash e troca atômica de
   um ponteiro. Pensado para rodar num servidor próprio (`docs/aws.md`).

## 10. Segredos e variáveis de ambiente

Nenhuma fonte de dados exige credencial. Os segredos servem para **escrever** (publicar, salvar)
ou para **liberar telas de administração**. No Streamlit Cloud eles ficam em *Settings → Secrets*
e são lidos por `st.secrets`; no Docker, em `.env` (modelo em `.env.example`). O código aceita
os dois lugares; a ordem de preferência varia de variável para variável.

| Nome | Para quê | Sem ele |
| --- | --- | --- |
| `TOMACONTA_ADMIN_PASSWORD` | Acesso à tela de atualização | consulta de datas |
| `TOMACONTA_ACTIONS_TOKEN` | Disparo e leitura da automação pública do BCB | só pelo GitHub |
| `TOMACONTA_PUBLIC_UPDATES` | `0` pausa a integração do site e usa as fontes de referência | integração pública ativa |
| `GITHUB_PAT` (ou `GH_TOKEN`, `GITHUB_TOKEN`) | Publicar pela manutenção local ou salvar carteiras do Cockpit | o app só lê |
| `PEERS_GROUPS_ADMIN_KEY` | Publicar no GitHub um grupo de peers compartilhado (exige também o token do GitHub) | grupos valem só na sessão |
| `debug_mode` (só em `st.secrets`) | Liga o modo diagnóstico (também liga com `?debug=1` na URL) | diagnóstico oculto |
| `TOMACONTA_RELEASE_REPO`, `TOMACONTA_RELEASE_TAG`, `TOMACONTA_RAW_REPO` | De onde baixar e para onde publicar as bases (padrão `abalroar/tomaconta`, `v1.1-cache`) | usa o padrão |
| `TOMACONTA_SCR_RELEASE_TAG`, `TOMACONTA_COSIF_4010_RELEASE_TAG` | Tag própria para bases grandes | usa o padrão |
| `TOMACONTA_OFFICIAL_STORE_DIR` | Liga o armazenamento oficial versionado | modo atual (bundle + release) |
| `TOMACONTA_UPDATE_API_URL`, `TOMACONTA_UPDATE_API_TOKEN` | Faz a tela Atualizar Base enviar pedidos ao serviço de atualização | segue o modo do armazenamento configurado |
| `TOMACONTA_UPDATE_IDENTITIES_JSON` | No serviço: tokens aceitos e permissões de cada um (`read`, `update`, `publish`, `restore`) | o serviço não sobe |
| `TOMACONTA_IFDATA_SOURCE=web`, `TOMACONTA_IFDATA_WEB_DIR`, `TOMACONTA_IFDATA_REGISTRY_DIR` | Lê o IF.data pelos arquivos do site em vez do Olinda | usa o Olinda |
| `TOMACONTA_CARTEIRAS_REPO` | Repositório do JSON das carteiras do Cockpit | repositório padrão |
| `TOMACONTA_GRANDES_BANCOS` | `0` tira a tela Grandes Bancos do menu | ligada |
| `GDES_ACTIONS_TOKEN` (ou o token do GitHub acima, com Actions: read and write) | Disparar o robô de grandes bancos pela tela | só aviso e link |
| `GDES_OUT`, `GDES_RAW`, `TOMACONTA_GDES_AUTODISPARO`, `TOMACONTA_GDES_REPO` | Pastas e disparo do robô de grandes bancos (`docs/grandes_bancos.md`) | padrão do repositório |

## 11. Como contribuir sem quebrar

- Rodar os testes: `python -m pytest -q -n 4 tests` (`-n` vem do `pip install pytest-xdist`; não é preciso
  dividir a suíte à mão). O CI usa Python 3.11; compile os arquivos alterados com 3.11 antes do push (f-strings aceitas no 3.12 quebram no 3.11).
- Tela nova: preferir um módulo em `tabs/` com `render(api)` a crescer o `app1.py`, e incluir a
  chave em `MENU_*` (`app1.py`) e em `NAVIGATION_GROUPS` (`utils/header_navigation.py`). O teste
  `tests/test_header_navigation.py` confere que as duas listas batem.
- Base nova: subclasse de `BaseCache` em `utils/ifdata_cache/`, registro em `CACHES_INFO`
  (`manager.py`) e, se for atualizada em lote, uma etapa em `tools/update_all.py`.
- Leitura de base grande: sempre com filtro do PyArrow; os testes bloqueiam leitura integral.
