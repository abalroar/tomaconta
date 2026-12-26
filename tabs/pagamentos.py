"""Estatísticas do sistema de pagamentos (BCB, Olinda/MPV_DadosAbertos).

Três áreas e a metodologia, no mesmo desenho de Estat. Mensais de Crédito:
uma barra de controles, gráficos de linha em meia largura (dois por linha),
nome e valor na ponta da linha, eixo da direita só onde há diferença de ordem
de grandeza e o botão Exportar no canto. As séries saem de
``utils/spb_painel.py``; aqui só se escolhe o recorte e se desenha.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Callable, Mapping

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils import spb_painel as P
from utils.sgs_credit_analytics import (
    formatar_competencia,
    formatar_numero,
    line_figure,
    posicionar_rotulos_finais,
)
from utils.tc_design import css_datas_grafico, titulo_secao

CHAVE = "Pagamentos"
AREAS = ("Visão geral", "Cartões", "Canais", "Metodologia")
JANELAS = ("Desde 2019", "10A", "Máx.", "Datas")
FREQUENCIAS = ("Trimestral", "Mensal")
ABERTURAS = ("Por grupo", "Por instrumento")
DATASETS = ("nucleo_trimestral", "nucleo_mensal", "intercambio", "desconto", "cartoes",
            "canais_transacoes", "canais_servicos")
FONTE = "fonte: Banco Central do Brasil · Estatísticas de meios de pagamento (Olinda/MPV_DadosAbertos)"
AJUDA_FREQUENCIA = ("A base mensal traz Pix, TED, boleto e cheque, e sai antes. Cartões, convênios, "
                    "débito direto, saques e transferências intrabancárias só são publicados por trimestre.")
_MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro",
          "Outubro", "Novembro", "Dezembro"]
PLOTLY_CONFIG = {
    "displayModeBar": "hover", "displaylogo": False, "responsive": True, "locale": "pt-BR-tc",
    "toImageButtonOptions": {"format": "png", "scale": 2},
    "locales": {"pt-BR-tc": {"format": {
        "months": _MESES, "shortMonths": [m[:3].lower() for m in _MESES],
        "decimal": ",", "thousands": ".",
    }}},
}
MIME_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
CSS = Path(__file__).with_suffix(".css")


@dataclass
class Card:
    chave: str
    titulo: str
    unidade: str
    ajuda: str
    fig: go.Figure
    trimestral: bool = True


@dataclass
class Opcoes:
    janela: str = "Desde 2019"
    de: pd.Timestamp | None = None
    ate: pd.Timestamp | None = None
    frequencia: str = "Trimestral"
    abertura: str = "Por grupo"
    instrumentos: tuple[str, ...] = P.PADRAO_INSTRUMENTOS
    produto: str = "Transações financeiras"
    extras: dict = field(default_factory=dict)


# =============================================================================
# SÉRIES
# =============================================================================


def montar_series(bases: Mapping[str, pd.DataFrame]) -> dict[str, pd.DataFrame]:
    """Todas as séries da tela, sem recorte de janela. Fica em cache por publicação da base."""
    series: dict[str, pd.DataFrame] = {}
    for mensal, chave in ((False, "tri"), (True, "men")):
        largo = P.nucleo_largo(bases.get("nucleo_mensal" if mensal else "nucleo_trimestral"), mensal)
        series[f"nucleo_{chave}_quantidade"] = largo["quantidade"]
        series[f"nucleo_{chave}_valor"] = largo["valor"]
    series["mdr"] = P.taxa_por_funcao(bases.get("desconto"), "tx_media_desconto", "valor_desconto")
    series["intercambio"] = P.taxa_por_funcao(
        bases.get("intercambio"), "tarifa_intercambio_ponderada", "valor_transacoes")
    cartoes = bases.get("cartoes")
    series["cartoes_valor"] = P.cartoes_por_funcao(cartoes, "valor_transacoes_nacionais", 1e9)
    series["cartoes_ativos"] = P.cartoes_por_funcao(cartoes, "qtd_cartoes_ativos", 1e6)
    series["cartoes_emitidos"] = P.cartoes_por_funcao(cartoes, "qtd_cartoes_emitidos", 1e6)
    for produto in P.PRODUTOS_CANAL:
        for medida in ("quantidade", "valor"):
            series[f"canais|{produto}|{medida}"] = P.canais_por_grupo(
                bases.get("canais_transacoes"), produto, medida)
    for medida in ("quantidade", "valor"):
        series[f"operacoes_{medida}"] = P.operacoes_intrabancarias(bases.get("canais_servicos"), medida)
    return series


def _janela(wide: pd.DataFrame, op: Opcoes, mensal: bool = False) -> pd.DataFrame:
    if wide is None or wide.empty:
        return pd.DataFrame()
    if op.janela == "Datas" and op.de is not None and op.ate is not None:
        recorte = P.recortar(wide, op.de, op.ate)
    else:
        recorte = P.recortar(wide, P.inicio_da_janela(wide.index, op.janela, mensal), wide.index.max())
    return recorte.dropna(how="all", axis=1).dropna(how="all")


# =============================================================================
# GRÁFICOS
# =============================================================================


def _eixo_trimestral(fig: go.Figure) -> None:
    """Uma marca por ano, contada do último trimestre para trás, escrita como 2T26."""
    datas = sorted({pd.Timestamp(x) for trace in fig.data for x, y in zip(trace.x, trace.y) if pd.notna(y)})
    if not datas:
        return
    passo = 4 if len(datas) <= 48 else 8 if len(datas) <= 96 else 16
    marcas = datas[::-1][::passo][::-1]
    fig.update_xaxes(tickvals=marcas, ticktext=[P.rotulo_trimestre(d) for d in marcas], tickangle=0)


def _refazer_rotulos(fig: go.Figure, faixa: tuple[float, float] | None = None) -> None:
    """Reposiciona os rótulos de fim de linha depois de mudar margem ou escala.

    ``faixa`` fixa a escala do eixo da esquerda; o da direita mantém a sua. O
    rótulo da série do eixo da direita ganha "(dir.)": em meia largura o eixo não
    tem título e a legenda dá lugar aos rótulos, então é ali que o leitor descobre
    em que régua ler a linha.
    """
    grupos: dict[str, list] = {}
    for anotacao in fig.layout.annotations:
        yref = anotacao.yref or "y"
        texto = anotacao.text
        if yref == "y2" and "(dir.)" not in texto:
            texto = texto.replace("<br>", " (dir.)<br>", 1) if "<br>" in texto else f"{texto} (dir.)"
        grupos.setdefault(yref, []).append((anotacao.x, anotacao.y, texto, anotacao.font.color))
    fig.layout.annotations = ()
    lista = []
    for yref, pontos in grupos.items():
        eixo = fig.layout.yaxis if yref == "y" else fig.layout.yaxis2
        escala = faixa if faixa and yref == "y" else (tuple(eixo.range) if eixo.range else None)
        lista.append((pontos, yref, escala))
    posicionar_rotulos_finais(fig, lista)


def _figura(
    wide: pd.DataFrame, titulo: str, eixo: str, *, trimestral: bool = True, decimais: int = 1,
    sufixo: str = "", secundarias: tuple[str, ...] = (), eixo_direito: str = "",
    faixa: tuple[float, float] | None = None, formato: tuple[str, float] | None = None,
) -> go.Figure:
    # Plotly recebe os pontos do eixo. Os dois exportadores partem desta mesma unidade.
    if sufixo == "%" or eixo == "p.p.":
        wide = wide * 100
        if faixa is not None:
            faixa = (faixa[0] * 100, faixa[1] * 100)
        if formato is None:
            formato = ("0.0%", 0.01)
    fig = line_figure(
        wide, list(wide.columns), title=titulo, y_title=eixo, decimals=decimais, suffix=sufixo,
        compacto=True, secundarios=[s for s in secundarias if s in wide.columns],
        y_title_secundario=eixo_direito,
    )
    # O título fica fora do gráfico, no cabeçalho do card: a margem de cima só
    # precisa do respiro do primeiro rótulo, e a de baixo, da régua de datas.
    fig.update_layout(margin={"t": 14, "b": 36})
    _refazer_rotulos(fig, faixa)
    if trimestral:
        _eixo_trimestral(fig)
    fig.update_xaxes(hoverformat="%b/%y")
    meta = dict(fig.layout.meta) if isinstance(fig.layout.meta, dict) else {}
    meta.update({"chart_title": titulo, "source": FONTE})
    if trimestral:
        meta["formato_data"] = "trimestral"
    if faixa:
        meta["escala_pptx"] = faixa
    if formato:
        meta.update({"value_format": formato[0], "value_scale": formato[1]})
    fig.update_layout(meta=meta)
    return fig


def _marcar_quebra(fig: go.Figure, data: pd.Timestamp, texto: str) -> None:
    datas = [pd.Timestamp(x) for trace in fig.data for x in trace.x]
    if not datas or not (min(datas) < data <= max(datas)):
        return
    fig.add_shape(type="line", x0=data, x1=data, xref="x", y0=0, y1=1, yref="paper",
                  line={"color": "#9AA5AF", "width": 1, "dash": "dot"}, layer="below")
    fig.add_annotation(x=data, y=1, xref="x", yref="paper", text=texto, showarrow=False,
                       xanchor="left", yanchor="top", xshift=4, font={"size": 11, "color": "#66737F"})


def _rotulo_periodo(data, trimestral: bool) -> str:
    return P.rotulo_trimestre(data) if trimestral else formatar_competencia(data).lower()


# ---------------------------------------------------------------------------
# Visão geral
# ---------------------------------------------------------------------------


def _nucleo(series: Mapping[str, pd.DataFrame], op: Opcoes, medida: str) -> pd.DataFrame:
    mensal = op.frequencia == "Mensal"
    largo = series.get(f"nucleo_{'men' if mensal else 'tri'}_{medida}", pd.DataFrame())
    if largo.empty:
        return largo
    if mensal:
        # DOC e TEC acabaram em fev/24; na base mensal sobram os quatro instrumentos vivos.
        return P.sem_zeros_nas_pontas(largo.drop(columns=["DOC", "TEC"], errors="ignore"))
    if op.abertura == "Por grupo":
        return P.nucleo_por_grupo(largo)
    escolhidos = [c for c in P.ORDEM_INSTRUMENTO if c in op.instrumentos and c in largo.columns]
    return P.sem_zeros_nas_pontas(largo[escolhidos]) if escolhidos else pd.DataFrame()


def cards_visao_geral(series: Mapping[str, pd.DataFrame], op: Opcoes) -> list[Card]:
    mensal = op.frequencia == "Mensal"
    por = "por mês" if mensal else "por trimestre"
    grupos = op.abertura == "Por grupo" and not mensal
    detalhe = (" Os grupos reúnem cartões (crédito, débito e pré-pago), transferências entre bancos "
               "(TED, DOC e TEC) e cobranças (boleto, convênios e débito direto)." if grupos else "")
    cards = []
    for medida, titulo, eixo, unidade in (
        ("quantidade", "Quantidade de transações", "bi", f"bi {por}"),
        ("valor", "Valor movimentado", "R$ tri", f"R$ tri {por}"),
    ):
        wide = _janela(_nucleo(series, op, medida), op, mensal)
        if wide.empty:
            continue
        cards.append(Card(f"visao_{medida}", titulo, unidade,
                          f"O gráfico mostra o total {por} de cada instrumento.{detalhe} As linhas omitem os zeros "
                          "que o BC publica antes da criação do Pix e após o fim de DOC e TEC.",
                          _figura(wide, titulo, eixo, trimestral=not mensal), not mensal))
    for medida, titulo in (("quantidade", "Participação na quantidade"), ("valor", "Participação no valor")):
        wide = _janela(_nucleo(series, op, medida), op, mensal)
        if wide.empty:
            continue
        cards.append(Card(f"visao_part_{medida}", titulo, "% do total",
                          "A participação de cada instrumento é calculada sobre o total do gráfico em cada período.",
                          _figura(P.participacao(wide), titulo, "% do total", trimestral=not mensal,
                                  sufixo="%"), not mensal))
    return cards


def _ultima_data_comum(a: pd.DataFrame, b: pd.DataFrame, coluna: str) -> pd.Timestamp | None:
    if coluna not in a or coluna not in b:
        return None
    datas = a[coluna].dropna().index.intersection(b[coluna].dropna().index)
    return None if datas.empty else datas.max()


def conclusao_visao_geral(series: Mapping[str, pd.DataFrame], op: Opcoes | None = None) -> str:
    op = op or Opcoes()
    mensal = op.frequencia == "Mensal"
    qtd = _janela(_nucleo(series, op, "quantidade"), op, mensal)
    val = _janela(_nucleo(series, op, "valor"), op, mensal)
    participacoes = P.participacao(qtd)
    data = _ultima_data_comum(participacoes, val, "Pix")
    if data is None:
        return ""
    q, v = qtd.loc[data], val.loc[data]
    parte = participacoes.loc[data, "Pix"] * 100
    periodo = _rotulo_periodo(data, trimestral=not mensal)
    texto = (f"Em {periodo}, o Pix fez <b>{formatar_numero(q['Pix'], 1)}&nbsp;bi de "
             f"transações</b>, {formatar_numero(parte, 2)}% da seleção, e movimentou "
             f"R$&nbsp;{formatar_numero(v['Pix'], 1)}&nbsp;tri")
    if "Cartões" in q.index and pd.notna(q["Cartões"]):
        texto += f". Os cartões somaram {formatar_numero(q['Cartões'], 1)}&nbsp;bi de transações"
    return texto + "."


# ---------------------------------------------------------------------------
# Cartões
# ---------------------------------------------------------------------------


def cards_cartoes(series: Mapping[str, pd.DataFrame], op: Opcoes) -> list[Card]:
    cards = []
    mdr, inter = _janela(series.get("mdr"), op), _janela(series.get("intercambio"), op)
    topo = max([w.max().max() for w in (mdr, inter) if not w.empty] or [0])
    faixa = (0.0, float(topo) * 1.12) if topo else None
    ponderacao = ("Média de todas as combinações publicadas de bandeira, forma de captura e parcelas, "
                  "ponderada pelo valor das transações.")
    for chave, wide, titulo, ajuda in (
        ("mdr", mdr, "Taxa de desconto (MDR)",
         "Taxa cobrada do estabelecimento pelo credenciador. " + ponderacao),
        ("intercambio", inter, "Tarifa de intercâmbio",
         "Tarifa paga pelo credenciador ao emissor do cartão. " + ponderacao
         + " A escala é a mesma do MDR, ao lado."),
    ):
        if not wide.empty:
            cards.append(Card(chave, titulo, "% do valor", ajuda,
                              _figura(wide, titulo, "% do valor", decimais=2, sufixo="%", faixa=faixa,
                                      formato=("0.00%", 0.01))))
    if not mdr.empty and not inter.empty:
        diferenca = (mdr - inter).dropna(how="all").dropna(how="all", axis=1)
        if not diferenca.empty:
            cards.append(Card(
                "mdr_menos_intercambio", "MDR menos intercâmbio", "p.p.",
                "O que fica com o credenciador depois de pagar o emissor, antes da tarifa de bandeira. "
                "As duas taxas vêm de bases do BC com aberturas diferentes; leia como ordem de grandeza.",
                _figura(diferenca, "MDR menos intercâmbio", "p.p.", decimais=2, formato=('0.00" p.p."', 1.0)),
            ))
    for chave, titulo, eixo, unidade, ajuda in (
        ("cartoes_valor", "Valor transacionado no país", "R$ bi", "R$ bi por trimestre",
         "Compras com cartões emitidos no Brasil, por função."),
        ("cartoes_ativos", "Cartões ativos", "milhões", "milhões",
         "Cartões com ao menos uma transação nos últimos doze meses, segundo o critério do BC."),
        ("cartoes_emitidos", "Cartões emitidos", "milhões", "milhões",
         "Estoque de cartões emitidos e válidos no fim do trimestre."),
    ):
        wide = _janela(series.get(chave), op)
        if not wide.empty:
            cards.append(Card(chave, titulo, unidade, ajuda, _figura(wide, titulo, eixo)))
    return cards


def conclusao_cartoes(series: Mapping[str, pd.DataFrame], op: Opcoes | None = None) -> str:
    op = op or Opcoes()
    mdr, inter = _janela(series.get("mdr"), op), _janela(series.get("intercambio"), op)
    data = _ultima_data_comum(mdr, inter, "Crédito")
    if data is None:
        return ""
    m, i = mdr.loc[data, "Crédito"], inter.loc[data, "Crédito"]
    return (f"No {P.rotulo_trimestre(data)}, o MDR médio do cartão de crédito foi "
            f"<b>{formatar_numero(100 * m, 2)}%</b> e o intercâmbio, {formatar_numero(100 * i, 2)}%: "
            f"sobram {formatar_numero(100 * (m - i), 2)}&nbsp;p.p. ao credenciador, que ainda paga a bandeira.")


# ---------------------------------------------------------------------------
# Canais
# ---------------------------------------------------------------------------


def cards_canais(series: Mapping[str, pd.DataFrame], op: Opcoes) -> list[Card]:
    cards = []
    recorte = op.produto.lower() if op.produto != "Transações financeiras" else "transações financeiras"
    for medida, titulo in (("quantidade", "Participação na quantidade"), ("valor", "Participação no valor")):
        wide = _janela(series.get(f"canais|{op.produto}|{medida}"), op)
        if wide.empty:
            continue
        cards.append(Card(
            f"canais_{medida}", f"{titulo}, por canal", "% do total",
            f"Canal de acesso usado pelo cliente em {recorte}. Transações financeiras excluem consulta "
            "de saldo e operações sem movimentação de dinheiro. Outros reúne centrais de atendimento e "
            "postos de cooperativas.",
            _figura(P.participacao(wide), f"{titulo}, por canal", "% do total", sufixo="%"),
        ))
    origem = ("Tipos publicados pelo BC: crédito direto por relacionamento bancário; crédito direto, "
              "outros e transferências do governo; transferências entre clientes (book transfer); "
              "débito direto, com e sem relacionamento; boletos e arrecadações; cheques intrabancários.")
    quantidade = _janela(series.get("operacoes_quantidade"), op)
    if not quantidade.empty:
        fig = _figura(quantidade, "Operações intrabancárias, quantidade", "bi",
                      secundarias=(P.OPERACAO_EIXO_DIREITO,), eixo_direito="bi")
        _marcar_quebra(fig, P.QUEBRA_OPERACOES, "quebra na fonte")
        cards.append(Card(
            "operacoes_quantidade", "Operações intrabancárias, quantidade", "bi por trimestre",
            "Operações entre contas do mesmo banco. Crédito por relacionamento vai no eixo da direita: "
            "desde 2022 é uma ordem de grandeza maior que as outras. Do 4T21 para o 1T22 a série "
            "salta de 0,7 bi para 3,6 bi num trimestre, mudança na captação do BC e não movimento "
            "econômico. " + origem, fig))
    valor = _janela(series.get("operacoes_valor"), op)
    if not valor.empty:
        fig = _figura(valor, "Operações intrabancárias, valor", "R$ tri")
        _marcar_quebra(fig, P.QUEBRA_OPERACOES, "quebra na fonte")
        cards.append(Card("operacoes_valor", "Operações intrabancárias, valor", "R$ tri por trimestre",
                          "Valores na mesma ordem de grandeza, num eixo só. " + origem, fig))
    return cards


def conclusao_canais(series: Mapping[str, pd.DataFrame], op: Opcoes | None = None) -> str:
    op = op or Opcoes()
    qtd = P.participacao(_janela(series.get(f"canais|{op.produto}|quantidade"), op))
    val = P.participacao(_janela(series.get(f"canais|{op.produto}|valor"), op))
    data = _ultima_data_comum(qtd, val, "Celular")
    if data is None:
        return ""
    texto = (f"No {P.rotulo_trimestre(data)}, <b>{formatar_numero(100 * qtd.loc[data, 'Celular'], 1)}% "
             f"das operações em {op.produto}</b> passaram pelo celular, que respondeu por "
             f"{formatar_numero(100 * val.loc[data, 'Celular'], 1)}% do valor")
    if "Agências" in val.columns and pd.notna(val.loc[data, "Agências"]):
        texto += f". As agências concentraram {formatar_numero(100 * val.loc[data, 'Agências'], 1)}% do valor"
    return texto + "."


CONSTRUTORES: dict[str, Callable[[Mapping[str, pd.DataFrame], Opcoes], list[Card]]] = {
    "Visão geral": cards_visao_geral,
    "Cartões": cards_cartoes,
    "Canais": cards_canais,
}
CONCLUSOES = {"Visão geral": conclusao_visao_geral, "Cartões": conclusao_cartoes, "Canais": conclusao_canais}

METODOLOGIA = """
**Fonte.** Estatísticas de meios de pagamento do Banco Central, no serviço Olinda
(MPV_DadosAbertos). A visão geral usa as séries de instrumentos de pagamento, mensais e
trimestrais; Cartões usa as bases de taxa de desconto (DESCONTODA), intercâmbio (INTERCAMDA)
e quantidade de cartões e transações; Canais usa as transações por canal de acesso (TRANSOPADA)
e as operações intrabancárias (OPEINTRADA).

**Unidades.** Quantidades em bilhões de transações e valores em reais correntes (R\\$ bi ou
R\\$ tri), por trimestre ou por mês, como publicados. Participações dividem cada série pelo total
das séries do próprio gráfico.

**Início e fim das séries.** O BC publica zero para o Pix antes de nov/20, para o cartão
pré-pago antes de 2016 e para DOC e TEC depois de fev/24, quando foram extintos. A tela trata
esses zeros como ausência de dado.

**Grupos de instrumentos.** Cartões = crédito + débito + pré-pago. TED, DOC e TEC = transferências
entre bancos. Cobranças = boleto + convênios + débito direto. Intrabancárias = transferências
entre contas do mesmo banco.

**MDR e intercâmbio.** O BC publica as taxas por combinação de bandeira, forma de captura,
parcelas e, no intercâmbio, produto. A média de cada função pondera cada combinação pelo valor
das transações: a média simples dá o mesmo peso a combinações com poucas transações e
superestima a taxa (MDR do crédito no 1T26: 2,64% na média simples contra 2,13% ponderado).
A diferença entre MDR e intercâmbio aproxima a receita do credenciador antes da tarifa de
bandeira; as duas bases têm aberturas diferentes.

**Canais.** Transações financeiras excluem consulta de saldo e extrato e as operações não
financeiras. Outros = centrais de atendimento + postos de atendimento cooperativo.

**Operações intrabancárias.** Os dez tipos publicados viram seis grupos (ver o (i) do gráfico).
Crédito direto por relacionamento bancário salta de 0,7 bi para 3,6 bi de transações do 4T21
para o 1T22, mudança na captação e não movimento econômico; o gráfico marca a quebra.

**Fora da tela.** As bases de ATMs, terminais POS por UF, programas de recompensa e
estabelecimentos credenciados continuam no cache. Somadas por bandeira ou por UF elas contam
o mesmo estabelecimento ou terminal mais de uma vez, então ficam de fora até serem conferidas.
"""


# =============================================================================
# EXPORTAÇÃO
# =============================================================================


def pptx(cards: list[Card], titulo: str) -> bytes:
    from utils.sgs_credit_pptx_export import exportar_figuras_pptx

    blob, _ = exportar_figuras_pptx([c.fig for c in cards], titulo_deck=titulo)
    return blob


def excel(cards: list[Card]) -> bytes:
    """Uma aba por gráfico: séries nas linhas, períodos nas colunas."""
    buffer = BytesIO()
    usados: set[str] = set()
    with pd.ExcelWriter(buffer, engine="openpyxl") as escritor:
        for card in cards:
            linhas = {}
            for trace in card.fig.data:
                meta = trace.meta if isinstance(trace.meta, dict) else {}
                nome = meta.get("rotulo_limpo") or trace.name
                linhas[nome] = pd.Series(list(trace.y), index=pd.to_datetime(list(trace.x)),
                                         dtype="float64").dropna()
            quadro = pd.DataFrame(linhas).sort_index().T
            percentual = card.unidade.startswith("%")
            if percentual:
                quadro /= 100
            quadro.columns = [_rotulo_periodo(d, card.trimestral) for d in quadro.columns]
            quadro.index.name = f"{card.titulo} ({card.unidade})"
            base = re.sub(r"[:\\/?*\[\]]", " ", card.titulo).strip(" '") or "Série"
            nome_aba = base[:31].rstrip(" '")
            numero = 1
            while nome_aba.casefold() in usados:
                numero += 1
                sufixo = f" {numero}"
                nome_aba = base[:31 - len(sufixo)] + sufixo
            usados.add(nome_aba.casefold())
            quadro.to_excel(escritor, sheet_name=nome_aba)
            planilha = escritor.sheets[nome_aba]
            planilha.column_dimensions["A"].width = 34
            for linha in planilha.iter_rows(min_row=2, min_col=2):
                for celula in linha:
                    celula.number_format = "0.00%" if percentual else "#,##0.00"
    return buffer.getvalue()


def _exportar(area: str, cards: list[Card], todas: Callable[[], list[Card]]) -> None:
    titulo = "Estatísticas do sistema de pagamentos"
    with st.popover("Exportar", icon=":material/download:", type="tertiary"):
        st.download_button(
            "Gráficos desta área em PowerPoint", data=lambda: pptx(cards, f"{titulo} · {area}"),
            file_name=f"pagamentos_{area.lower().replace(' ', '_')}.pptx", mime=MIME_PPTX,
            icon=":material/slideshow:", on_click="ignore", key="spb_pptx_area", width="stretch",
            disabled=not cards)
        st.download_button(
            "Todas as áreas em PowerPoint", data=lambda: pptx(todas(), titulo),
            file_name="pagamentos_completo.pptx", mime=MIME_PPTX,
            icon=":material/slideshow:", on_click="ignore", key="spb_pptx_todas", width="stretch")
        st.download_button(
            "Séries desta área em Excel", data=lambda: excel(cards),
            file_name=f"pagamentos_{area.lower().replace(' ', '_')}.xlsx", mime=MIME_XLSX,
            icon=":material/table:", on_click="ignore", key="spb_excel_area", width="stretch",
            disabled=not cards)
        st.caption("Gráficos editáveis, com o recorte da tela.")


# =============================================================================
# PÁGINA
# =============================================================================


def _datas_da_area(series: Mapping[str, pd.DataFrame], area: str, op: Opcoes) -> list[pd.Timestamp]:
    if area == "Visão geral":
        chaves = [f"nucleo_{'men' if op.frequencia == 'Mensal' else 'tri'}_quantidade"]
    elif area == "Cartões":
        chaves = ["mdr", "intercambio", "cartoes_valor"]
    else:
        chaves = [f"canais|{op.produto}|quantidade", "operacoes_quantidade"]
    datas = set()
    for chave in chaves:
        wide = series.get(chave)
        if wide is not None and not wide.empty:
            datas.update(pd.Timestamp(d) for d in wide.dropna(how="all").index)
    return sorted(datas)


def _controles(series: Mapping[str, pd.DataFrame], area: str) -> Opcoes:
    op = Opcoes()
    with st.container(horizontal=True, vertical_alignment="bottom", key="spb_controles"):
        op.janela = st.segmented_control("Janela", JANELAS, default="Desde 2019", key="spb_janela") or JANELAS[0]
        if area == "Visão geral":
            op.frequencia = st.segmented_control(
                "Frequência", FREQUENCIAS, default="Trimestral", key="spb_frequencia",
                help=AJUDA_FREQUENCIA) or FREQUENCIAS[0]
            if op.frequencia == "Trimestral":
                op.abertura = st.segmented_control(
                    "Abertura", ABERTURAS, default="Por grupo", key="spb_abertura") or ABERTURAS[0]
                if op.abertura == "Por instrumento":
                    with st.popover("Instrumentos", icon=":material/tune:"):
                        op.instrumentos = tuple(st.multiselect(
                            "Instrumentos no gráfico", P.ORDEM_INSTRUMENTO, default=P.PADRAO_INSTRUMENTOS,
                            key="spb_instrumentos", placeholder="Escolha os instrumentos",
                            help="Com muitas linhas os rótulos se espremem; seis é um bom teto."))
        elif area == "Canais":
            op.produto = st.selectbox("Produto", tuple(P.PRODUTOS_CANAL), key="spb_produto", width=260)
        st.space("stretch")
        op.extras["slot_exportar"] = st.container(width="content")
    if op.janela == "Datas":
        datas = _datas_da_area(series, area, op)
        if datas:
            mensal = area == "Visão geral" and op.frequencia == "Mensal"
            rotulo = (lambda d: formatar_competencia(d).lower()) if mensal else P.rotulo_trimestre
            sufixo = f"{area}_{op.frequencia if area == 'Visão geral' else ''}"
            inicio = P.inicio_da_janela(datas, "Desde 2019", mensal)
            with st.container(horizontal=True, key="spb_datas"):
                op.de = st.selectbox("De", datas, index=datas.index(inicio), format_func=rotulo,
                                     key=f"spb_de_{sufixo}", width=120)
                depois = [d for d in datas if d >= op.de]
                op.ate = st.selectbox("Até", depois, index=len(depois) - 1, format_func=rotulo,
                                      key=f"spb_ate_{sufixo}", width=120)
    return op


def _grade(cards: list[Card]) -> None:
    for inicio in range(0, len(cards), 2):
        colunas = st.columns(2, gap="large")
        for coluna, card in zip(colunas, cards[inicio:inicio + 2]):
            with coluna:
                chave = f"spb_{card.chave}"
                titulo = titulo_secao(card.titulo, unidade=card.unidade, ajuda=card.ajuda)
                st.html(titulo + css_datas_grafico(card.fig, chave, trimestral=card.trimestral))
                card.fig.update_layout(title_text="")
                st.plotly_chart(card.fig, width="stretch", config=PLOTLY_CONFIG, key=chave)
                datas = [pd.Timestamp(x) for trace in card.fig.data
                         for x, y in zip(trace.x, trace.y) if pd.notna(y)]
                if datas:
                    st.caption(f"Dados até {_rotulo_periodo(max(datas), card.trimestral)}")


def _carregar_series(cache) -> tuple[dict[str, pd.DataFrame], list[str]]:
    bases = {}
    falhas = []
    for chave in DATASETS:
        try:
            resultado = cache.carregar() if chave == "nucleo_trimestral" else cache.carregar_dataset(chave)
        except Exception as exc:
            logging.getLogger(__name__).exception("Falha ao carregar %s", chave)
            falhas.append(f"{chave} ({type(exc).__name__})")
            continue
        if resultado.sucesso and resultado.dados is not None:
            bases[chave] = resultado.dados
        else:
            falhas.append(f"{chave} ({resultado.mensagem})")
    return montar_series(bases), falhas


def render(api) -> None:
    get_cache_manager = api["get_cache_manager"]
    revision_cache_data = api["revision_cache_data"]
    _cache_version_token = api["_cache_version_token"]

    from utils.header_navigation import rotulo_menu
    from utils.ui_help import render_module_help

    st.html(CSS)
    st.markdown(f"### {rotulo_menu(CHAVE)}")
    render_module_help(CHAVE)

    @revision_cache_data(ttl=1800, show_spinner="Carregando as estatísticas de pagamentos...")
    def _series(cache_token: str) -> tuple[dict[str, pd.DataFrame], list[str]]:
        manager = get_cache_manager()
        cache = manager.get_cache("spb_meios_pagamento") if manager else None
        if cache is None:
            return {}, ["cache de pagamentos indisponível"]
        return _carregar_series(cache)

    token = _cache_version_token("spb_meios_pagamento")
    series, falhas = _series(token)
    if falhas:
        st.warning("Falha ao carregar dados de pagamentos — " + ", ".join(falhas))
        _series.clear(token)
    if not series or all(w.empty for w in series.values()):
        if not falhas:
            st.warning("As estatísticas de pagamentos ainda não foram carregadas. Atualize a base em Atualizar Base.")
        return

    with st.container(key="spb_pagina"):
        area = st.segmented_control("Área", AREAS, default=AREAS[0], key="spb_area") or AREAS[0]
        if area == "Metodologia":
            with st.container(key="spb_metodologia"):
                st.markdown(METODOLOGIA)
            return
        op = _controles(series, area)
        conclusao = CONCLUSOES[area](series, op)
        if conclusao:
            st.html(f'<p class="spb-conclusao">{conclusao}</p>')
        cards = CONSTRUTORES[area](series, op)

        def todas() -> list[Card]:
            return [card for nome, construir in CONSTRUTORES.items() for card in construir(series, op)]

        with op.extras["slot_exportar"]:
            _exportar(area, cards, todas)
        if not cards:
            st.info("Nenhuma série tem dados na janela escolhida.")
            return
        _grade(cards)
