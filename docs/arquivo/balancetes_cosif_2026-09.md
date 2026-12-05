# Balancetes COSIF de setembro de 2026

Os arquivos do BCB gerados em 30 de novembro de 2026 dão cobertura ao terceiro trimestre e retificam junho. Em setembro, há 1.744 CNPJs-base no documento 4010 e 165 conglomerados no documento 4060. Na consulta de 3 de dezembro, junho de 2026 seguia como última referência do cadastro e dos relatórios no catálogo do IF.data. [Balancetes e Balanços Patrimoniais](https://www.bcb.gov.br/estabilidadefinanceira/balancetesbalancospatrimoniais) · [Catálogo IF.data](https://www3.bcb.gov.br/ifdata/rest/relatorios2025a2030)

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

- No Toma Conta público, abra **Contábil e crédito → DRE (Ind. e Congl.)**, escolha **Análise · Prudencial** ou **Análise · Individual** e selecione a instituição e **set/26**. Consulte as abas **Balanço** e **DRE** ou abra **Exportar → Excel** ou **PowerPoint**. [Abrir a análise contábil](https://tomaconta.streamlit.app/?menu=DRE%20%28Ind.%20e%20Congl.%29)
- Em **Instituições → Snapshot → Exportar**, **Excel** entrega as demonstrações com fórmulas e **Exportar material de comitê** inclui os slides de Balanço e DRE. As demonstrações usam os trimestres COSIF mais recentes disponíveis para a instituição. Os cartões e o arquivo **Exportar Snapshot** usam a competência do IF.data. O menu identifica as duas referências. [Abrir o Snapshot](https://tomaconta.streamlit.app/?menu=Snapshot)
- Para consultar o saldo de uma conta no balancete original, abra **Contábil e crédito → Explorador COSIF**, escolha **Instituição individual · 4010** ou **Conglomerado prudencial · 4060** em **Base** e marque **set/26** em **Períodos**. [Abrir o Explorador COSIF](https://tomaconta.streamlit.app/?menu=Explorador%20COSIF)

## Conciliação com os arquivos originais

| Itaú, em R$ | Jan–jun reemitido | Jul–set | Jan–set |
| --- | ---: | ---: | ---: |
| Itaú Unibanco S.A., individual 60701190 | 19.759.836.676,86 | 8.078.693.845,10 | 27.838.530.521,96 |
| Itaú, prudencial C0080099 | 24.670.305.939,70 | 12.192.176.430,35 | 36.862.482.370,05 |

Os ZIPs foram conferidos por SHA-256. O confronto das contas sintéticas em centavos com a DRE apresentada cobriu todo o universo de setembro. A maior diferença no lucro de nove meses foi R$ 0,01 no individual e R$ 0,06 no prudencial, dentro da tolerância de conciliação de R$ 1. O PL de fechamento foi confrontado com os grupos do próprio setembro. Quando só há um dos dois grupos de resultado, o saldo foi corroborado de forma independente pela equação patrimonial. Valores monetários na interface e nas exportações estão em R$ milhões.

O acumulado ficou disponível para 1.732 instituições individuais e 161 conglomerados. Entre as 12 individuais com N/D, sete têm documento de setembro e carecem do de junho. Outras cinco têm o documento de junho sem grupos de resultado. Quatro conglomerados carecem do 4060 de junho. O recibo identifica as instituições, as competências ausentes e os arquivos utilizados. Rubricas ausentes permanecem identificáveis no mapa de contas, e zeros reportados conservam seu valor. [Recibo da publicação](../../data/publicacoes/cosif/202609.json)

A comparação do junho reemitido com o junho usado anteriormente nas demonstrações identificou revisões do resultado superiores a R$ 1 em 16 instituições individuais e dois conglomerados presentes em setembro. As demonstrações usam a versão reemitida. Na classificação da DRE, 7.9.7 e 8.9.7 integram Participações nos Lucros com seus sinais contábeis. A conta 8.1.7.62 integra Despesas Administrativas. O mapa usa o totalizador ou suas filhas disponíveis e evita dupla contagem.

O confronto foi feito com `scripts/validate_cosif_quarter.py`, que conferia o índice de demonstrações do site antigo (`web/`). O site passou para o repositório `abalroar/atlas-sfn` e o script saiu do TomaConta em 05/12/2026; a versão usada está no commit `baa20ad1`.
