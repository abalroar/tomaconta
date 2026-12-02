# Balancetes COSIF de setembro de 2026

Os arquivos do BCB gerados em 30 de novembro de 2026 dão cobertura ao terceiro trimestre e retificam junho. Em setembro, há 1.744 CNPJs-base no documento 4010 e 165 conglomerados no documento 4060. O cadastro e os relatórios do IF.data têm junho de 2026 como última referência na consulta de 2 de dezembro. [Balancetes e Balanços Patrimoniais](https://www.bcb.gov.br/estabilidadefinanceira/balancetesbalancospatrimoniais) · [Catálogo IF.data](https://www3.bcb.gov.br/ifdata/rest/relatorios2025a2030)

## Período da DRE

O BCB informa que os grupos credores e devedores de resultado encerram em junho e dezembro. Em cada balancete mensal, o saldo de resultado acumula desde o início do semestre. O documento de setembro já incorpora julho, agosto e setembro. A DRE de janeiro a setembro soma, uma vez, o resultado do balancete de junho e o do balancete de setembro para a mesma identidade e o mesmo documento. O balanço usa os saldos patrimoniais da própria data. Para o PL do balancete antes do encerramento, incorpora-se o resultado da própria janela contábil. [Metodologia do BCB](https://dadosabertos.bcb.gov.br/dataset/ifs-balancetes) · [Lei nº 4.595/1964, art. 31](https://www.planalto.gov.br/ccivil_03/leis/l4595.htm)

| Data-base | Grupos 7 e 8 do balancete | Trimestre isolado | Acumulado no ano |
| --- | --- | --- | --- |
| Março | Jan–mar | Março | Março |
| Junho | Jan–jun | Junho menos março | Junho |
| Setembro | Jul–set | Setembro | Junho + setembro |
| Dezembro | Jul–dez | Dezembro menos setembro | Junho + dezembro |

A DRE individual usa o 4010 da pessoa jurídica e a prudencial usa o 4060 do conglomerado. O balanço prudencial prioriza o 4066 quando publicado. O Relatório 4 do IF.data é confrontado na janela do semestre correspondente. O capital regulatório e os dados de carteira dependentes do IF.data respeitam a data de publicação de cada relatório.

## Onde encontrar

- No app com menus por grupo, abra **Contábil e crédito → DRE (Ind. e Congl.)**. Escolha **Análise · Prudencial** ou **Análise · Individual**, selecione a instituição e set/26 e abra **Exportar → Excel** ou **PowerPoint**.
- Em **Instituições → Snapshot → Exportar**, o botão **Excel** e o **Exportar material de comitê** usam os trimestres COSIF mais recentes da instituição nas demonstrações. Os cartões e o arquivo **Exportar Snapshot** usam a competência do IF.data. O menu e os nomes dos arquivos informam as duas referências.
- Na versão web em matheusprat.es, abra **Instituições → Demonstrações**, escolha a instituição e o perímetro, e use **Exportar → Excel da análise** ou **PPTX**.

## Conciliação com os arquivos originais

| Itaú, em R$ | Jan–jun reemitido | Jul–set | Jan–set |
| --- | ---: | ---: | ---: |
| Itaú Unibanco S.A., individual 60701190 | 19.759.836.676,86 | 8.078.693.845,10 | 27.838.530.521,96 |
| Itaú, prudencial C0080099 | 24.670.305.939,70 | 12.192.176.430,35 | 36.862.482.370,05 |

Os ZIPs foram conferidos por SHA-256. O confronto das contas sintéticas em centavos com a DRE apresentada cobriu todo o universo de setembro. A maior diferença no lucro de nove meses foi R$ 0,01 no individual e R$ 0,06 no prudencial, dentro da tolerância de conciliação de R$ 1. O PL de fechamento foi confrontado com os grupos do próprio setembro. Quando só há um dos dois grupos de resultado, o saldo foi corroborado de forma independente pela equação patrimonial. Valores monetários na interface e nas exportações estão em R$ milhões.

O acumulado ficou disponível para 1.732 instituições individuais e 161 conglomerados. Entre as 12 individuais com N/D, sete têm documento de setembro e carecem do de junho. Outras cinco têm o documento de junho sem grupos de resultado. Quatro conglomerados carecem do 4060 de junho. O recibo identifica as instituições, as competências ausentes e os arquivos utilizados. Rubricas ausentes permanecem identificáveis no mapa de contas, e zeros reportados conservam seu valor. [Recibo da publicação](../../data/publicacoes/cosif/202609.json)

A comparação do junho reemitido com o junho usado anteriormente nas demonstrações identificou revisões do resultado superiores a R$ 1 em 16 instituições individuais e dois conglomerados presentes em setembro. As demonstrações usam a versão reemitida. Na classificação da DRE, 7.9.7 e 8.9.7 integram Participações nos Lucros com seus sinais contábeis. A conta 8.1.7.62 integra Despesas Administrativas. O mapa usa o totalizador ou suas filhas disponíveis e evita dupla contagem.

Para reproduzir o confronto, baixe os ZIPs indicados em `sources` no recibo e execute na raiz do projeto:

```sh
python scripts/validate_cosif_quarter.py data/publicacoes/cosif/202609.json /caminho/dos/zips
```
