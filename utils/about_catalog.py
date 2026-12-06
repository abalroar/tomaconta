"""Catálogo da página inicial, alinhado às telas publicadas no menu."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Module:
    label: str
    description: str


MODULES = (
    Module("Estatísticas Crédito BC", "Concessões, saldos, inadimplência, taxas, liquidez e crédito por porte S1–S5, do SGS e do SCR.data."),
    Module("Cockpit", "Uma linha por banco da sua carteira, com as métricas do Snapshot e a tendência em 12 meses."),
    Module("Snapshot", "Os principais indicadores de uma instituição, com variações e qualidade dos dados."),
    Module("Rankings", "Instituições ordenadas por indicador e período, com filtros e exportação."),
    Module("Tabela de Peers", "Bancos e períodos lado a lado, com variação trimestral ou anual e grupos salvos."),
    Module("Evolução", "Séries por instituição, com gráfico e tabela editáveis no mesmo slide."),
    Module("Scatter Plot", "Dois indicadores cruzados, com tamanho de bolha e filtro por instituição."),
    Module("Conselho e Diretoria", "Composição dos órgãos por conglomerado e instituição participante."),
    Module("Taxas de Juros por Produto", "Taxas PF e PJ por modalidade e instituição, na janela escolhida."),
    Module("DRE (Ind. e Congl.)", "DRE gerencial, prudencial e individual, cada uma no calendário da sua fonte."),
    Module("Balanço, DRE e DMPL (Ind.)", "Demonstrações individuais do CDSFN: balanço, resultado e mutações do PL."),
    Module("Carteira 4.966", "Carteira, estágios, ativos problemáticos, provisões e coberturas por instituição."),
    Module("Explorador COSIF", "Contas dos documentos 4010, 4060 e 4066, incluindo contribuições ao FGC."),
    Module("FGC · Res. 5.114", "Valor referenciado, captação e patrimônio de referência: limites das Resoluções 5.114 e 5.295."),
    Module("Pagamentos", "Pix, cartões, canais, tarifas e MDR, do Banco Central."),
    Module("Peer Adquirentes", "Stone, PagBank, Mercado Pago, CloudWalk, SumUp, Cielo e Fiserv no conglomerado prudencial."),
    Module("Garantias de Arranjo", "Obrigações em arranjos de pagamento e títulos dados em garantia, mês a mês."),
    Module("Glossário", "Definições, fórmulas, fontes, unidades e perímetros de cada indicador."),
)

STACK = (
    ("Python e Streamlit", "Processamento e interface web"),
    ("Pandas, NumPy e PyArrow", "Cálculos, recortes e armazenamento Parquet"),
    ("Plotly e Matplotlib", "Gráficos interativos e exportações visuais"),
    ("openpyxl e XlsxWriter", "Planilhas e tabelas Excel"),
    ("python-pptx e OOXML", "Slides, tabelas e gráficos editáveis"),
    ("Requests", "Consultas às APIs oficiais e ao GitHub"),
    ("IF.data, COSIF e CDSFN", "Dados de instituições e demonstrações do BCB"),
    ("SGS, SCR.data e Pagamentos", "Crédito agregado, juros e meios de pagamento do BCB"),
)
