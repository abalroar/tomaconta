# Transcrição do grafo do time de tecnologia (nov/26)

Fonte: 30 fotos de tela do arquivo `dados_externos_tomaconta (1).html` (10 telas distintas; cada tela
aparece em 3 fotos com recortes diferentes). Cabeçalho comum: "Repositório: abalroar/tomaconta ·
Atualização: Nov/2026". Transcrição fiel, inclusive dos pontos errados; a avaliação está em
`parecer.html`, nesta pasta. Trechos ilegíveis nas fotos estão marcados como tal.

## Tela 1. Capa

"Inventário oficial de dados — Dados Externos Tomaconta". Três números em destaque:

- 6 Origens e Provedores Oficiais
- 138 Séries Mapeadas (SGS/BCB)
- 12 Entidades SPB/Meios Pgto.

## Tela 2. Pipeline

1. **Extração.** OData v4 (IF.data, Juros, SPB, Imobiliário); REST (SGS, Informes/CDSFN);
   raspagem de ZIPs (SCR.data, BLOPRUDENCIAL, COSIF 4010).
2. **Normalização.** Nomes, CNPJ base, c15 (conglomerado), c33 (individual), escalas,
   anualizações (ROE, Basileia).
3. **Staging Parquet.** `data/cache/`, `data/bundled/`, SHA-256 em `metadata.json`.
4. **Fallback multinível.** Cache local → GitHub Release `v1.1-cache` → raw do repositório.

## Tela 3. Catálogo de provedores

1. **BCB Olinda:** IF.data (relatórios 1 a 16), Taxas de Juros diárias, Mercado Imobiliário,
   Meios de Pagamento.
2. **BCB SGS:** 138 séries.
3. **BCB Dados Abertos e COSIF:** SCR.data (documento 3040, arquivos anuais), BLOPRUDENCIAL
   (mensal), COSIF 4010.
4. **BCB Informes/CDSFN:** `/pessoasJuridicas` e `/balanco`.
5. **IBGE:** malhas de 5.571 municípios e 27 UFs; localidades.
6. **GitHub Releases:** `v1.1-cache`, SHA-256.

Entidades SPB listadas (12): MeiosdePagamentosTrimestralDA, MeiosdePagamentosMensalDA,
Quantidadeetransacoesdecartoes, INTERCAMDA, DESCONTODA, PORTADORDA, ESTATATMDA, INFRTERMDA,
EstabCredTransDA, InfraEstabDA, CanaisTransacoesDA, CanaisServicosDA.

Séries SGS visíveis: 433, 4189, 4392, 24369, 20540, 20541, 20542, 20543, 20551, 20555, 20565,
20567, 20570, 20573, 20574, 20579, 20581, 20587, 20588, 20589, 20590, 20593, 20594, 28183,
28184, 28188, 28192, 2007, 12106, 12150, concessões sazonalmente ajustadas (borradas na foto,
na faixa 24439 a 24447), 20884, 20886, 20892, 20896, 20914 (prazo médio), 21003, 21006, 21034,
21035, 21040, 21042, 21048, 21049, 21082, 21085, 21086, 21087, 21093, 21094, 21112, 21113,
21129, 21151, 21132, 21133, 21145, 13645, 13666, 13667, 13672, 13673, 13678, 13679, 20718,
20719, 20725, 20726, 20740, 20741, 20742, 20747, 20749, 20774, 22022, 22023, 22024, 20787,
20809, 29033, 29035, 29036, 29037.

## Tela 4. Grafo em 3 níveis

- **Nível 1 (origens):** 1 SGS; 2 Olinda; 3 Dados Abertos (ZIP/CSV); 4 Informes/CDSFN;
  5 IBGE Serviços Geo; 6 GitHub Releases.
- **Nível 2 (domínios):** Saldos e Estoques (43 séries); Concessões com Ajuste Sazonal (31);
  Inadimplência >90d e Atrasos (41: NPL, 15–90d, provisões); Taxas, Spreads e Famílias (19);
  12 Entidades SPB (Olinda MPV); Demonstrativos COSIF e IF.data (Rel. 1–16, BLOPRUDENCIAL, 4010).
- **Arestas:** SGS → os quatro domínios SGS; Olinda → Taxas, SPB, Demonstrativos; Dados
  Abertos → Demonstrativos; Informes → Demonstrativos; IBGE → Demonstrativos; GitHub
  (tracejado) → Saldos.
- Os quatro domínios SGS somam 134, não 138.

## Tela 5. Matriz técnica (12 linhas; filtros Todas, OData BCB, REST API, Arquivos PDA, IBGE Geo)

| Base | Protocolo / endereço | Periodicidade | Telas |
| --- | --- | --- | --- |
| IF.data | OData v4 | trimestral | Snapshot, Cockpit, Rankings, Peers, DRE, Carteira 4.966 |
| Taxas de Juros Diárias | `taxaJuros/versao/v2/odata/` | diária (5 dias) | (ilegível) |
| Mercado Imobiliário | OData v1 | mensal | Mercado Imobiliário, Atlas SFN |
| MPV_DadosAbertos | OData v1 | mensal/trimestral | (ilegível) |
| SGS | REST `api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados` | (ilegível) | Estatísticas Crédito BC, Cockpit, Macro |
| SCR.data | `www.bcb.gov.br/pda/desig/scrdata_{ano}.zip` | mensal | SCR Inadimplência, Atlas SFN |
| BLOPRUDENCIAL | `.../cosif/Conglomerados-prudenciais/` | mensal | Garantias de Arranjo, Peer Adquirentes |
| COSIF 4010 | `.../estabilidadefinanceira/cosif/` | mensal | Contas COSIF, FGC/FGCoop |
| Informes Pessoas Jurídicas | `www3.bcb.gov.br/informes/rest/pessoasJuridicas` | contínua | Conselho e Diretoria |
| CDSFN | `informes/rest/balanco//download` | semestral | Balanço, DRE e DMPL Individual |
| IBGE Malhas | `servicodados.ibge.gov.br/api/v4/malhas/paises/BR` | anual | Rede de Agências, Mapas |
| IBGE Localidades | `api/v1/localidades/municipios` | (ilegível) | Conciliação Geográfica de Agências |

## Tela 6. IF.data

Base `olinda.bcb.gov.br/olinda/servico/IFDATA/versao/v1/odata`. Filtros: Ano, Trimestre,
TipoInstituicao (1 = Prudencial, 2 = Individual). Chaves c15 e c33. Relatórios: 1 e 5 (Resumo e
Capital); 2 e 3 (Ativo e Passivo); 4 (DRE); 11, 13 e 16 (Carteiras e Res. 4.966).

## Tela 7. Taxas, Mercado Imobiliário e Meios de Pagamento

- TaxaJuros v2: `TaxasJurosDiariaPorInicioPeriodo` (ConsultaDatas, Parametros); operações como
  cheque especial, rotativo, consignado, capital de giro, desconto.
- MercadoImobiliario v1: Brasil e 27 UFs, mensal desde 2014, exclui BNDU; SFH, SFI, FGTS.
- MPV_DadosAbertos v1: `/{Entidade}`, ingestão por sentinela única.

## Tela 8. SGS e SCR.data

- SGS: catálogo em `utils/sgs_credit_registry.py`, 138 séries ativas, ajuste sazonal pelas
  tabelas 2 a 5 do BC; exemplos de macro, saldos, inadimplência (21082) e famílias (29037, 29033).
- SCR.data: `scrdata_{ano}.zip` desde jul/2012, Parquet particionado, grão data-base × UF ×
  segmento × cliente × porte × modalidade × submodalidade. "Atlas": 9 faixas de renda PF,
  5 portes PJ, 27 UFs.

## Tela 9. BLOPRUDENCIAL, COSIF 4010 e Informes

- BLOPRUDENCIAL `{AAAAMM}BLOPRUDENCIAL.csv.zip`: contas 1.3.6.16, 1.3.6.15, 4.4.1.60, 4.9.9.01;
  Stone, PagBank, Mercado Pago, CloudWalk, SumUp.
- COSIF 4010: balancetes individuais (bancos, cooperativas, consórcios); FGC AR 3822000003 e
  VR 9822500002.
- Informes/CDSFN: BP, DRE, DRA, DFC, DMPL.

## Tela 10. IBGE e GitHub

- IBGE malhas v4 `?intrarregiao=municipio`; 12.818 agências em 2.885 municípios;
  `representative_point`; módulo Rede de Agências.
- GitHub Release `v1.1-cache`: Parquet de fallback.
