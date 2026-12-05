"""Crédito por Porte (S1–S5): o painel "Credit by Bank Size" do IBBA Hub.

Mesma fonte (SCR.data no leiaute planilha, com a coluna ``sr``), mesmo grão e
as mesmas três abas: Visão geral, Explorar e Matriz. Os filtros valem para
as três. Os meses que chegam incompletos do BCB ficam fora da base e são
avisados no topo, em vez de aparecerem como queda da carteira.
"""

from __future__ import annotations

from html import escape
from io import BytesIO
from typing import Dict, List, Mapping, Optional, Sequence

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils import scr_segmento_analise as A
from utils.sgs_credit_analytics import (
    aplicar_estilo,
    cor_de_linha,
    cor_de_preenchimento,
    formatar_competencia,
    formatar_numero,
    passo_eixo_mensal,
    tracejado_de_linha,
)

TITULO = "Crédito por Porte (S1–S5)"
ABAS = ("Visão geral", "Explorar", "Matriz")
PERIODOS = ("12M", "24M", "36M", "5A", "No ano", "Máx.")
FONTE = (
    "Fonte: SCR.data / Banco Central do Brasil (leiaute planilha, coluna sr); cálculos próprios. "
    "Inadimplência = carteira inadimplida arrastada ÷ carteira ativa. Ativo problemático é o conceito "
    "mais amplo do BCB: soma reestruturações e exposições de maior risco à inadimplência. As métricas "
    "são sempre recalculadas sobre o agrupamento filtrado, nunca como média de percentuais. Valores em "
    "R$ correntes. A soma de S1 a S5 equivale a 93%–96% da carteira total do SCR.data v2 (Estatísticas "
    "Crédito BC) em todos os meses desde 2020."
)
# Meses em português para o cabeçalho do hover ("%b/%y" vira "Jun/25", igual aos rótulos do eixo).
_MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro",
          "Outubro", "Novembro", "Dezembro"]
PLOTLY_CONFIG = {
    "displayModeBar": False, "displaylogo": False, "responsive": True, "locale": "pt-BR-tc",
    "locales": {"pt-BR-tc": {"format": {
        "months": _MESES, "shortMonths": [m[:3] for m in _MESES],
        "decimal": ",", "thousands": ".",
    }}},
}
MAXIMO_GRUPOS = 5

# Uma cor por segmento, a mesma em todos os gráficos da aba. Alterna tom e claridade
# para separar vizinhos: laranja, preto, laranja claro, cinza e bege. Grupos com mais de
# um segmento (ex.: "Demais") e as outras dimensões seguem a paleta por posição.
CORES_SEGMENTO = {"S1": "#EC7000", "S2": "#141414", "S3": "#F7B267", "S4": "#757575", "S5": "#C8B497"}
# Laranja claro e bege ficam abaixo de 3:1 sobre o branco; como linha, compensam na espessura.
SEGMENTOS_CLAROS = {"S3", "S5"}
FONTE_GRAFICO = "IBM Plex Sans, Arial, sans-serif"
COR_FAIXA_EXCLUIDA = "#EFEFEF"
AVISO_MES_EXCLUIDO = "mês excluído: publicação incompleta do BCB"
# Largura útil aproximada da área de plotagem numa tela de 1440 px.
LARGURA_COMPACTA_PX, LARGURA_CHEIA_PX = 560, 1180


# =============================================================================
# FORMATAÇÃO
# =============================================================================


def _reais(valor: float, *, sinal: bool = False) -> str:
    if valor is None or pd.isna(valor):
        return "—"
    absoluto = abs(valor)
    if absoluto >= 1e12:
        texto = formatar_numero(absoluto / 1e12, 2, " tri")
    elif absoluto >= 1e9:
        texto = formatar_numero(absoluto / 1e9, 1, " bi")
    else:
        texto = formatar_numero(absoluto / 1e6, 1, " mi")
    prefixo = "-" if valor < 0 else ("+" if sinal else "")
    return f"{prefixo}R$ {texto}"


def _pct(valor: float, casas: int = 2, *, sinal: bool = False) -> str:
    if valor is None or pd.isna(valor):
        return "—"
    texto = formatar_numero(valor, casas, "%")
    return f"+{texto}" if sinal and valor > 0 else texto


def _pp(valor: float) -> str:
    if valor is None or pd.isna(valor):
        return "—"
    return ("+" if valor > 0 else "") + formatar_numero(valor, 2, " p.p.")


# =============================================================================
# DADOS
# =============================================================================


@st.cache_data(show_spinner=False, max_entries=2)
def _preparar(dados: pd.DataFrame) -> pd.DataFrame:
    return A.preparar(dados)


def _carregar(get_cache_manager) -> tuple[Optional[pd.DataFrame], Mapping]:
    manager = get_cache_manager() if get_cache_manager else None
    cache = manager.get_cache("scr_segmento") if manager else None
    if cache is None:
        return None, {}
    resultado = cache.carregar()
    if not resultado.sucesso or resultado.dados is None or resultado.dados.empty:
        return None, {"mensagem": resultado.mensagem}
    return _preparar(resultado.dados), resultado.metadata or {}


# =============================================================================
# FILTROS
# =============================================================================


def _intervalo(meses: pd.DatetimeIndex, escolha: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    fim = meses.max()
    if escolha == "Máx.":
        return meses.min(), fim
    if escolha == "No ano":
        return max(meses.min(), pd.Timestamp(year=fim.year, month=1, day=1)), fim
    anos = {"12M": 1, "24M": 2, "36M": 3, "5A": 5}[escolha]
    return max(meses.min(), fim - pd.DateOffset(months=12 * anos - 1)), fim


def _grupos_personalizados() -> A.Grupos:
    quantidade = st.number_input("Número de grupos", 1, MAXIMO_GRUPOS, 2, key="porte_qtd_grupos")
    grupos: A.Grupos = []
    padrao = [["S1"], ["S2", "S3", "S4", "S5"], ["S3"], ["S4"], ["S5"]]
    for indice in range(int(quantidade)):
        membros = st.pills(
            f"Grupo {indice + 1}", A.SEGMENTOS, selection_mode="multi",
            default=padrao[indice], key=f"porte_grupo_{indice}",
        )
        if membros:
            grupos.append(("+".join(m for m in A.SEGMENTOS if m in membros), list(membros)))
    return grupos


def _filtros(dados: pd.DataFrame) -> Dict:
    meses = pd.DatetimeIndex(sorted(dados["mes"].unique()))
    rotulos = {mes: formatar_competencia(mes) for mes in meses}
    with st.container(border=True):
        st.markdown("**Filtros** · valem para as três abas")
        col_tomador, col_escopo, col_grupos = st.columns([1, 1, 1.25], gap="large")
        with col_tomador:
            tomador = st.segmented_control(
                "Tomador", tuple(A.TOMADORES), default="Todos", key="porte_tomador",
            ) or "Todos"
            periodo = st.segmented_control(
                "Período", PERIODOS, default="36M", key="porte_periodo",
            ) or "36M"
            inicio_padrao, fim_padrao = _intervalo(meses, periodo)
            col_ini, col_fim = st.columns(2)
            inicio = col_ini.selectbox(
                "De", list(meses), index=list(meses).index(inicio_padrao),
                format_func=rotulos.get, key=f"porte_inicio_{periodo}",
            )
            fim = col_fim.selectbox(
                "Até", list(meses), index=list(meses).index(fim_padrao),
                format_func=rotulos.get, key=f"porte_fim_{periodo}",
            )
        with col_escopo:
            clientes = A.TOMADORES[tomador]
            opcoes_produto = list(dict.fromkeys(
                [*(A.PRODUTOS_PF if "PF" in clientes else ()), *(A.PRODUTOS_PJ if "PJ" in clientes else ())]
            ))
            produtos = st.multiselect(
                "Produto", opcoes_produto, format_func=A.rotulo_produto,
                placeholder="Todos", key=f"porte_produtos_{tomador}",
            )
            opcoes_porte = list(dict.fromkeys(
                [*(A.FAIXAS_PF if "PF" in clientes else ()), *(A.PORTES_PJ if "PJ" in clientes else ())]
            ))
            portes = st.multiselect(
                "Faixa de renda (PF) ou porte (PJ)", opcoes_porte, format_func=A.rotulo_faixa,
                placeholder="Todas", key=f"porte_portes_{tomador}",
            )
            st.caption(
                "“Indisponível” = exposições sem a marcação de renda (PF) ou porte (PJ) na fonte do BCB."
            )
        with col_grupos:
            agrupamento = st.segmented_control(
                "Segmentos prudenciais · cada grupo vira uma série nos gráficos",
                (*A.AGRUPAMENTOS_PRONTOS, "Personalizado"),
                default="S1–S5 separados", key="porte_agrupamento",
            ) or "S1–S5 separados"
            grupos = (
                _grupos_personalizados() if agrupamento == "Personalizado"
                else A.AGRUPAMENTOS_PRONTOS[agrupamento]
            )
    if inicio > fim:
        inicio, fim = fim, inicio
    return {
        "tomador": tomador, "produtos": produtos, "portes": portes, "agrupamento": agrupamento,
        "grupos": grupos or A.AGRUPAMENTOS_PRONTOS["S1–S5 separados"],
        "inicio": pd.Timestamp(inicio), "fim": pd.Timestamp(fim),
    }


# =============================================================================
# GRÁFICOS
# =============================================================================


def _cor(nome, posicao: int, *, preenchimento: bool = False) -> str:
    if str(nome) in CORES_SEGMENTO:
        return CORES_SEGMENTO[str(nome)]
    return cor_de_preenchimento(posicao) if preenchimento else cor_de_linha(posicao)


def _largura(nome) -> float:
    return 3.2 if str(nome) in SEGMENTOS_CLAROS else 2.4


def _ticks(meses: Sequence[pd.Timestamp], compacto: bool) -> tuple[list[pd.Timestamp], list[str]]:
    """Rótulos do eixo de datas contados a partir do último mês. Gráfico de meia largura
    usa o passo de uma série com o dobro de meses: 36 meses saem de 6 em 6."""
    meses = sorted(pd.DatetimeIndex(meses).dropna().unique())
    if not meses:
        return [], []
    passo = passo_eixo_mensal(len(meses) * (2 if compacto else 1))
    escolhidos = meses[::-1][::passo][::-1]
    return escolhidos, [formatar_competencia(m) for m in escolhidos]


def _estilo(fig: go.Figure, *, titulo: str, eixo: str, meses: Sequence[pd.Timestamp],
            excluidos: Sequence[pd.Timestamp] = (), compacto: bool = True, altura: int = 380) -> go.Figure:
    """Estilo comum da seção mais o que é só desta aba: fonte do app, legenda S1→S5,
    régua por largura e os meses excluídos como faixa cinza com hover próprio."""
    aplicar_estilo(fig, title=titulo, y_title=eixo, height=altura, compacto=compacto)
    valores, rotulos = _ticks(meses, compacto)
    fig.update_xaxes(tickmode="array", tickvals=valores, ticktext=rotulos, tickangle=0, hoverformat="%b/%y")
    fig.update_layout(font={"family": FONTE_GRAFICO}, hoverlabel={"font": {"family": FONTE_GRAFICO}},
                      legend={"traceorder": "normal"})
    if len(meses):
        # O hover unificado busca o ponto mais próximo de cada série; num mês excluído ele pegaria o
        # vizinho e mostraria um valor que não existe. O raio de busca fica abaixo da distância entre
        # dois meses (largura estimada do gráfico: meia tela ou tela cheia).
        largura = LARGURA_COMPACTA_PX if compacto else LARGURA_CHEIA_PX
        fig.update_layout(hoverdistance=max(2, int(0.45 * largura / max(len(meses), 1))))
        inicio, fim = min(meses), max(meses)
        dentro = [m for m in excluidos if inicio <= m <= fim]
        for mes in dentro:
            fig.add_vrect(x0=mes - pd.Timedelta(days=15), x1=mes + pd.Timedelta(days=15),
                          fillcolor=COR_FAIXA_EXCLUIDA, line_width=0, layer="below")
        if dentro:
            # Forma não tem hover: um ponto invisível num eixo oculto leva o aviso ao hover do mês.
            fig.add_trace(go.Scatter(
                x=dentro, y=[0.5] * len(dentro), yaxis="y2", mode="markers", marker={"opacity": 0},
                name="Mês excluído", showlegend=False, hovertemplate=AVISO_MES_EXCLUIDO + "<extra></extra>",
            ))
            fig.update_layout(yaxis2={"overlaying": "y", "range": [0, 1], "visible": False, "fixedrange": True})
    return fig


def _hover(prefixo: str, casas: int, sufixo: str, nome) -> str:
    return f"{prefixo}%{{y:,.{casas}f}}{sufixo}<extra>{nome}</extra>"


def _figura_linhas(quadro: pd.DataFrame, *, titulo: str, eixo: str, prefixo: str = "", sufixo: str = "",
                   casas: int = 1, escala: float = 1.0, altura: int = 380,
                   excluidos: Sequence[pd.Timestamp] = (), compacto: bool = True) -> go.Figure:
    fig = go.Figure()
    for posicao, coluna in enumerate(quadro.columns):
        serie = quadro[coluna] * escala
        fig.add_trace(go.Scatter(
            x=serie.index, y=serie.values, name=str(coluna), mode="lines",
            line={"color": _cor(coluna, posicao), "width": _largura(coluna), "dash": tracejado_de_linha(posicao)},
            hovertemplate=_hover(prefixo, casas, sufixo, coluna),
        ))
    return _estilo(fig, titulo=titulo, eixo=eixo, meses=quadro.index, excluidos=excluidos,
                   compacto=compacto, altura=altura)


def _trechos(quadro: pd.DataFrame) -> List[pd.DataFrame]:
    """Partes contínuas da série: o mês sem nenhum dado separa um trecho do outro."""
    validos = quadro.notna().any(axis=1)
    rotulo = (validos != validos.shift()).cumsum()
    return [quadro[validos & (rotulo == r)] for r in rotulo[validos].unique()]


def _figura_area(quadro: pd.DataFrame, *, titulo: str, eixo: str, escala: float = 1.0, prefixo: str = "",
                 sufixo: str = "", casas: int = 1, altura: int = 380,
                 excluidos: Sequence[pd.Timestamp] = (), compacto: bool = True) -> go.Figure:
    # A área empilhada não quebra sozinha num mês vazio (liga os vizinhos ou desce a zero).
    # Cada trecho contínuo vira uma pilha própria, e a legenda agrupa os trechos do mesmo segmento.
    fig = go.Figure()
    for numero, trecho in enumerate(_trechos(quadro)):
        for posicao, coluna in enumerate(quadro.columns):
            cor = _cor(coluna, posicao, preenchimento=True)
            fig.add_trace(go.Scatter(
                x=trecho.index, y=trecho[coluna] * escala, name=str(coluna), mode="lines",
                stackgroup=f"trecho{numero}", legendgroup=str(coluna), showlegend=numero == 0,
                line={"width": 0.6, "color": cor}, fillcolor=cor,
                hovertemplate=_hover(prefixo, casas, sufixo, coluna),
            ))
    return _estilo(fig, titulo=titulo, eixo=eixo, meses=quadro.index, excluidos=excluidos,
                   compacto=compacto, altura=altura)


def _mostrar(fig: go.Figure, chave: str) -> None:
    st.plotly_chart(fig, config=PLOTLY_CONFIG, key=chave, width="stretch")


# =============================================================================
# ABAS
# =============================================================================


def _rotulo_escopo(filtros: Dict) -> str:
    return (
        f"{formatar_competencia(filtros['inicio'])} → {formatar_competencia(filtros['fim'])} · "
        f"{filtros['tomador']}"
    )


def _resumo_filtros(filtros: Dict) -> None:
    """Uma linha com os filtros ativos: o bloco de filtros sai da tela ao rolar."""
    partes = [filtros["tomador"], f"{formatar_competencia(filtros['inicio'])} → {formatar_competencia(filtros['fim'])}",
              filtros.get("agrupamento", "")]
    if filtros["produtos"]:
        partes.append(", ".join(A.rotulo_produto(p) for p in filtros["produtos"]))
    if filtros["portes"]:
        partes.append(", ".join(A.rotulo_faixa(p) for p in filtros["portes"]))
    st.caption("Filtros: " + " · ".join(p for p in partes if p))


def _painel(total: Dict[str, pd.DataFrame], filtros: Dict) -> None:
    recorte = A.recortar_periodo(total, filtros["inicio"], filtros["fim"])
    mes = A.ultimo_mes_valido(recorte["carteira"])
    if mes is None:
        st.info("Sem dados no recorte.")
        return
    serie = {chave: quadro["Total"] for chave, quadro in total.items()}
    anterior = mes - pd.DateOffset(months=1)
    contra = f"vs {formatar_competencia(anterior)}"

    def valor(chave, data=mes):
        numero = serie[chave].get(data)
        return None if numero is None or pd.isna(numero) else float(numero)

    def faisca(chave):
        return recorte[chave]["Total"].dropna().round(4).tolist()

    def delta(chave, formato):
        atual, antes = valor(chave), valor(chave, anterior)
        if atual is None or antes is None:
            return "sem o mês anterior"
        return f"{formato(atual, antes)} {contra}"

    # Todos os cartões têm delta, para ficarem da mesma altura. Carteira e adição em cinza:
    # crescer não é bom nem ruim por si. Inadimplência e ativo problemático: alta em vermelho.
    cartoes = (
        (f"Carteira · {formatar_competencia(mes)}", _reais(valor("carteira")),
         delta("carteira", lambda a, b: _pct((a / b - 1) * 100, 1, sinal=True) if b else "—"), "off", "carteira"),
        ("Inadimplência", _pct(valor("inadimplencia")),
         delta("inadimplencia", lambda a, b: _pp(a - b)), "inverse", "inadimplencia"),
        ("Ativo problemático", _pct(valor("ativo_problematico")),
         delta("ativo_problematico", lambda a, b: _pp(a - b)), "inverse", "ativo_problematico"),
        ("Adição no mês", _reais(valor("adicao_mes"), sinal=True),
         delta("adicao_mes", lambda a, b: _reais(a - b, sinal=True)), "off", "adicao_mes"),
        ("Crescimento a/a", _pct(valor("crescimento_aa"), 1, sinal=True),
         delta("crescimento_aa", lambda a, b: _pp(a - b)), "off", "crescimento_aa"),
    )
    for coluna, (rotulo, numero, variacao, cor, chave) in zip(st.columns(5), cartoes):
        coluna.metric(rotulo, numero, variacao, delta_color=cor,
                      delta_arrow="off" if variacao == "sem o mês anterior" else "auto",
                      chart_data=faisca(chave), border=True)


DESTAQUES_CSS = """
<style>
.tc-dest-grade { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1.75rem; }
.tc-dest-tit { font-weight: 600; font-size: .9rem; margin-bottom: .25rem; white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis; }
.tc-dest table { width: 100%; border-collapse: collapse; table-layout: fixed; font-size: .88rem;
  font-variant-numeric: tabular-nums; }
.tc-dest td { height: 30px; border-bottom: 1px solid #E6E6E6; padding: 0 .35rem; white-space: nowrap;
  overflow: hidden; text-overflow: ellipsis; }
.tc-dest td.pos { width: 1.6rem; color: #6F6F6F; padding-left: 0; }
.tc-dest td.val { width: 7.5rem; text-align: right; font-weight: 600; padding-right: 0; }
@media (max-width: 760px) { .tc-dest-grade { grid-template-columns: 1fr; } }
</style>
"""


def _html_destaques(blocos, linhas: int = 4) -> str:
    """Três tabelas de mesma altura: posição, produto e valor alinhado à direita."""
    partes = []
    for titulo, valores, formato in blocos:
        itens = list(valores.items())[:linhas]
        corpo = "".join(
            f'<tr><td class="pos">{i}</td><td>{escape(str(nome))}</td><td class="val">{escape(formato(v))}</td></tr>'
            for i, (nome, v) in enumerate(itens, start=1)
        )
        corpo += '<tr><td class="pos"></td><td>—</td><td class="val"></td></tr>' * (linhas - len(itens))
        partes.append(f'<div class="tc-dest"><div class="tc-dest-tit">{escape(titulo)}</div>'
                      f"<table>{corpo}</table></div>")
    return DESTAQUES_CSS + f'<div class="tc-dest-grade">{"".join(partes)}</div>'


def _visao_geral(escopo: pd.DataFrame, filtros: Dict) -> Dict[str, pd.DataFrame]:
    st.markdown("##### Panorama")
    _resumo_filtros(filtros)
    grupos = filtros["grupos"]
    total = A.series_total(escopo)
    _painel(total, filtros)

    series = A.recortar_periodo(A.series_por_grupo(escopo, grupos), filtros["inicio"], filtros["fim"])
    excluidos = filtros["excluidos"]
    col1, col2 = st.columns(2)
    with col1:
        _mostrar(_figura_area(series["carteira"], titulo="Carteira por grupo prudencial (R$ bi)"
                              "<br><sup>área empilhada</sup>",
                              eixo="R$ bi", escala=1e-9, prefixo="R$ ", sufixo=" bi", excluidos=excluidos),
                 "porte_vg_area")
    with col2:
        _mostrar(_figura_area(series["participacao"], titulo="Peso de cada grupo na carteira (%)"
                              "<br><sup>área 100% · participação no total dos grupos</sup>",
                              eixo="%", sufixo="%", excluidos=excluidos), "porte_vg_part")
    col3, col4 = st.columns(2)
    with col3:
        _mostrar(_figura_linhas(series["inadimplencia"], titulo="Inadimplência por grupo prudencial (%)"
                                "<br><sup>linhas · carteira inadimplida ÷ carteira do grupo</sup>",
                                eixo="%", sufixo="%", casas=2, excluidos=excluidos), "porte_vg_inad")
    with col4:
        # Linhas e não barras: S4 fica negativo em parte do período e S1 é 5 a 20 vezes os demais;
        # 5 séries × 36 meses de barras agrupadas não se leem.
        _mostrar(_figura_linhas(series["adicao_12m"], titulo="Adição de carteira em 12 meses (R$ bi)"
                                "<br><sup>linhas · carteira menos a do mesmo mês do ano anterior; "
                                "sem dado também 12 meses depois de um mês excluído</sup>",
                                eixo="R$ bi", escala=1e-9, prefixo="R$ ", sufixo=" bi", excluidos=excluidos),
                 "porte_vg_adicao")

    mes = A.ultimo_mes_valido(series["carteira"])
    if mes is not None:
        st.markdown(f"##### Destaques por produto · {formatar_competencia(mes)}")
        destaques = A.destaques_por_produto(escopo, mes)
        st.html(_html_destaques((
            ("Maior crescimento a/a", destaques["crescimento_aa"], lambda v: _pct(v, 1, sinal=True)),
            ("Maior piora da inadimplência em 12 meses", destaques["piora_inadimplencia"], _pp),
            ("Maior adição de carteira em 12 meses", destaques["adicao_12m"], lambda v: _reais(v, sinal=True)),
        )))
    return series


def _formato_br(casas: int, sufixo: str = ""):
    return lambda v: "—" if v is None or pd.isna(v) else formatar_numero(v, casas, sufixo)


def _explorar(escopo: pd.DataFrame, filtros: Dict) -> Dict[str, pd.DataFrame]:
    st.markdown("##### Monte sua análise")
    _resumo_filtros(filtros)
    col_dim, col_met, col_emp = st.columns([1.25, 2.25, 0.5], vertical_alignment="bottom")
    rotulos_dimensao = {"Grupos prudenciais": "Segmento", "Faixa de renda ou porte": "Renda ou porte"}
    dimensao = col_dim.segmented_control(
        "Dimensão", tuple(A.DIMENSOES), default="Grupos prudenciais", key="porte_dimensao",
        format_func=lambda d: rotulos_dimensao.get(d, d),
    ) or "Grupos prudenciais"
    # Rótulos curtos para os cinco caberem numa linha; a unidade vai no título e no eixo.
    metricas = {
        "Carteira": "carteira", "Inadimplência": "inadimplencia",
        "Ativo probl.": "ativo_problematico", "Adição": "adicao_mes", "Crescimento": "crescimento_aa",
    }
    escolha = col_met.segmented_control("Métrica", tuple(metricas), default="Carteira", key="porte_metrica") or "Carteira"
    chave = metricas[escolha]
    # Só a carteira empilha: percentuais não se somam e a adição muda de sinal.
    pode_empilhar = chave == "carteira"
    empilhar = col_emp.toggle("Empilhar", key="porte_empilhar", disabled=not pode_empilhar,
                              help="Só para a carteira: percentuais não se somam e a adição "
                                   "fica negativa em alguns meses.") and pode_empilhar

    series = A.recortar_periodo(
        A.series_por_dimensao(escopo, dimensao, filtros["grupos"]), filtros["inicio"], filtros["fim"],
    )
    quadro = series[chave].dropna(axis=1, how="all")
    nome = A.METRICAS[chave].replace(" (R$)", " (R$ bi)") if chave != "carteira" else "Carteira (R$ bi)"
    titulo = f"{nome} por {dimensao.lower()}<br><sup>métricas recalculadas sobre o agrupamento</sup>"
    comum = {"titulo": titulo, "excluidos": filtros["excluidos"], "compacto": False}
    if chave == "carteira":
        fig = (_figura_area(quadro, eixo="R$ bi", escala=1e-9, prefixo="R$ ", sufixo=" bi", **comum) if empilhar
               else _figura_linhas(quadro, eixo="R$ bi", escala=1e-9, prefixo="R$ ", sufixo=" bi", **comum))
    elif chave == "adicao_mes":
        fig = _figura_linhas(quadro, eixo="R$ bi", escala=1e-9, prefixo="R$ ", sufixo=" bi", **comum)
    else:
        fig = _figura_linhas(quadro, eixo="%", sufixo="%", casas=1 if chave == "crescimento_aa" else 2, **comum)
    _mostrar(fig, "porte_explorar_principal")

    mes = A.ultimo_mes_valido(series["carteira"])
    if mes is None:
        return series
    st.markdown(f"##### Risco × crescimento em {formatar_competencia(mes)}")
    leitura = A.leitura_por_serie(series, mes).dropna(subset=[A.METRICAS["carteira"]])
    bolhas = go.Figure()
    maior = leitura[A.METRICAS["carteira"]].max() or 1
    for posicao, (nome_serie, linha) in enumerate(leitura.iterrows()):
        bolhas.add_trace(go.Scatter(
            x=[linha[A.METRICAS["crescimento_aa"]]], y=[linha[A.METRICAS["inadimplencia"]]],
            mode="markers+text", name=str(nome_serie), text=[str(nome_serie)], textposition="top center",
            marker={"size": 14 + 46 * (linha[A.METRICAS["carteira"]] / maior) ** 0.5,
                    "color": _cor(nome_serie, posicao), "opacity": 0.8, "line": {"width": 1, "color": "#FFFFFF"}},
            hovertemplate=(f"<b>{escape(str(nome_serie))}</b><br>Crescimento a/a: %{{x:,.1f}}%"
                           f"<br>Inadimplência: %{{y:,.2f}}%<br>Carteira: {_reais(linha[A.METRICAS['carteira']])}"
                           "<extra></extra>"),
        ))
    aplicar_estilo(bolhas, title="Inadimplência × crescimento a/a<br><sup>bolha = carteira · linhas tracejadas = "
                   "total do escopo filtrado</sup>", y_title="Inadimplência (%)", height=420, legenda=False)
    # O estilo comum monta régua de datas; aqui o eixo X é numérico e volta ao automático.
    bolhas.update_xaxes(title_text="Crescimento a/a da carteira (%)", tickmode="auto", tickvals=None,
                        ticktext=None, tickformat=",.0f", ticksuffix="%", zeroline=True)
    bolhas.update_yaxes(ticksuffix="%")
    bolhas.update_layout(hovermode="closest", font={"family": FONTE_GRAFICO},
                         hoverlabel={"font": {"family": FONTE_GRAFICO}})
    total = A.series_total(escopo)
    referencia = {chave_total: total[chave_total]["Total"].get(mes) for chave_total in ("inadimplencia", "crescimento_aa")}
    linha_ref = {"dash": "dot", "color": "#9A9A9A", "width": 1.2}
    if pd.notna(referencia["crescimento_aa"]):
        bolhas.add_vline(x=referencia["crescimento_aa"], line=linha_ref, annotation_text=(
            f"total: {_pct(referencia['crescimento_aa'], 1, sinal=True)} a/a"), annotation_position="top",
            annotation_font={"size": 11, "color": "#6F6F6F"})
    if pd.notna(referencia["inadimplencia"]):
        bolhas.add_hline(y=referencia["inadimplencia"], line=linha_ref, annotation_text=(
            f"total: {_pct(referencia['inadimplencia'])} de inadimplência"), annotation_position="top left",
            annotation_font={"size": 11, "color": "#6F6F6F"})
    _mostrar(bolhas, "porte_explorar_bolhas")

    st.markdown("##### Última leitura por série · clique no cabeçalho para ordenar")
    tabela = leitura.copy()
    for coluna in (A.METRICAS["carteira"], A.METRICAS["adicao_mes"], A.METRICAS["adicao_12m"]):
        tabela[coluna] = tabela[coluna] / 1e9
    # Styler formata no padrão brasileiro e mantém os números por baixo, para a ordenação.
    formatos = {
        A.METRICAS["carteira"]: _formato_br(1), A.METRICAS["participacao"]: _formato_br(1, "%"),
        A.METRICAS["inadimplencia"]: _formato_br(2, "%"), A.METRICAS["ativo_problematico"]: _formato_br(2, "%"),
        A.METRICAS["adicao_mes"]: _formato_br(1), A.METRICAS["adicao_12m"]: _formato_br(1),
        A.METRICAS["crescimento_aa"]: _formato_br(1, "%"),
    }
    st.dataframe(
        tabela.style.format({c: f for c, f in formatos.items() if c in tabela.columns}),
        width="stretch",
        column_config={
            A.METRICAS["carteira"]: st.column_config.Column("Carteira (R$ bi)"),
            A.METRICAS["adicao_mes"]: st.column_config.Column("Adição no mês (R$ bi)"),
            A.METRICAS["adicao_12m"]: st.column_config.Column("Adição em 12 meses (R$ bi)"),
        },
    )
    return series


def _matriz(dados_tomador: pd.DataFrame, filtros: Dict) -> Dict[str, pd.DataFrame]:
    st.markdown("##### Produto × faixa de renda ou porte")
    _resumo_filtros(filtros)
    col_met, col_seg = st.columns([1.4, 1])
    metricas = {"Inadimplência %": "inadimplencia", "Ativo problemático %": "ativo_problematico",
                "Carteira": "carteira", "Crescimento a/a %": "crescimento_aa"}
    escolha = col_met.segmented_control("Métrica", tuple(metricas), default="Inadimplência %",
                                        key="porte_matriz_metrica") or "Inadimplência %"
    chave = metricas[escolha]
    padrao = A.segmentos_dos_grupos(filtros["grupos"])
    segmentos = col_seg.pills("Segmentos no escopo", A.SEGMENTOS, selection_mode="multi",
                              default=padrao, key="porte_matriz_segmentos") or list(A.SEGMENTOS)
    recorte = dados_tomador[dados_tomador["sr"].isin(segmentos)]
    recorte = recorte[recorte["mes"] <= filtros["fim"]]
    mes = recorte["mes"].max() if not recorte.empty else None
    if mes is None or pd.isna(mes):
        st.info("Sem dados no recorte.")
        return {}

    clientes = A.TOMADORES[filtros["tomador"]]
    tabelas = {}
    for cliente in clientes:
        rotulo = "Pessoa física (PF)" if cliente == "PF" else "Pessoa jurídica (PJ)"
        st.markdown(f"**{rotulo} — {escolha}** · {formatar_competencia(mes)}, segmentos: {'+'.join(segmentos)} · "
                    "clique numa célula para ver o histórico")
        tabela = A.matriz(recorte, cliente=cliente, metrica=chave, mes=mes)
        if chave == "carteira":
            tabela = tabela / 1e9
        tabelas[cliente] = tabela
        miolo = pd.IndexSlice[tabela.index[:-1], tabela.columns[:-1]]
        formato = "{:,.1f}" if chave == "carteira" else "{:,.1f}%"
        estilo = (
            tabela.style
            .format(lambda v, f=formato: "·" if pd.isna(v) else f.format(v).replace(",", "X").replace(".", ",").replace("X", "."))
            .background_gradient(cmap="Oranges", subset=miolo, axis=None)
            .set_properties(subset=pd.IndexSlice[["Total"], :], **{"font-weight": "600"})
            .set_properties(subset=pd.IndexSlice[:, ["Total"]], **{"font-weight": "600"})
        )
        # Colunas de faixa ou porte com a mesma largura; a do produto, mais larga. O rótulo
        # mais longo encurta para caber nos 104 px.
        larguras = {"_index": st.column_config.Column(width=210)}
        curtos = {"Sem rendimento": "Sem renda"}
        larguras.update({str(c): st.column_config.Column(curtos.get(str(c)), width=104) for c in tabela.columns})
        evento = st.dataframe(
            estilo, width="content", on_select="rerun", selection_mode="single-cell",
            column_config=larguras, key=f"porte_matriz_{cliente}_{chave}",
        )
        celulas = getattr(getattr(evento, "selection", None), "cells", None) or []
        if celulas:
            linha, coluna = celulas[0]
            linha = tabela.index[linha] if isinstance(linha, int) else linha
            _historico_celula(recorte, cliente, str(linha), str(coluna), escolha, chave, filtros["excluidos"])
    st.caption("“·” = sem dados no escopo. “Indisponível” = sem marcação de renda ou porte na fonte do BCB. "
               "A escala de cor é independente em cada tabela (PF e PJ): vai do menor ao maior valor da própria "
               "tabela, sem a linha e a coluna Total.")
    return tabelas


def _historico_celula(dados: pd.DataFrame, cliente: str, linha: str, coluna: str,
                      rotulo_metrica: str, chave: str, excluidos: Sequence[pd.Timestamp] = ()) -> None:
    produtos = A.PRODUTOS_PF if cliente == "PF" else A.PRODUTOS_PJ
    faixas = A.FAIXAS_PF if cliente == "PF" else A.PORTES_PJ
    produto = next((p for p in produtos if A.rotulo_produto(p) == linha), None)
    faixa = next((f for f in faixas if A.rotulo_faixa(f) == coluna), None)
    series = A.historico_celula(dados, cliente=cliente, produto=produto, faixa=faixa)
    quadro = series[chave].rename(columns={"Total": f"{linha} · {coluna}"})
    if chave == "carteira":
        fig = _figura_linhas(quadro, titulo=f"Histórico — {linha} · {coluna}", eixo="R$ bi", escala=1e-9,
                             prefixo="R$ ", sufixo=" bi", compacto=False, excluidos=excluidos)
    else:
        fig = _figura_linhas(quadro, titulo=f"Histórico — {linha} · {coluna} ({rotulo_metrica})",
                             eixo="%", sufixo="%", casas=2, compacto=False, excluidos=excluidos)
    st.markdown(f"**Histórico da célula selecionada:** {linha} · {coluna}")
    _mostrar(fig, f"porte_hist_{cliente}")


# =============================================================================
# EXPORTAÇÃO
# =============================================================================


def _planilha(abas: Mapping[str, pd.DataFrame]) -> bytes:
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as escritor:
        for nome, quadro in abas.items():
            quadro.to_excel(escritor, sheet_name=A.nome_de_aba(nome))
        pd.DataFrame({"Nota": [FONTE]}).to_excel(escritor, sheet_name="Metodologia", index=False)
    return buffer.getvalue()


# =============================================================================
# ENTRADA
# =============================================================================


def render_credito_porte(get_cache_manager=None) -> None:
    dados, metadata = _carregar(get_cache_manager)
    cabecalho, exportar = st.columns([0.8, 0.2], vertical_alignment="bottom")
    cabecalho.markdown(f"### {TITULO}")
    if dados is None:
        st.warning("A base do SCR.data por segmento ainda não foi materializada ou publicada.")
        st.code(".venv/bin/python tools/update_caches_cli.py --tipo scr_segmento --modo overwrite", language="bash")
        if metadata.get("mensagem"):
            st.caption(metadata["mensagem"])
        return

    ultimo = dados["mes"].max()
    incompletos = metadata.get("meses_incompletos") or {}
    excluidos = sorted(pd.Timestamp(mes + "-01") for mes in incompletos)
    resumo = (
        f"Carteira de crédito do SFN por segmento prudencial (S1–S5), produto e faixa de renda ou porte · "
        f"dados até **{formatar_competencia(ultimo)}** · {dados['mes'].nunique()} meses"
    )
    detalhe = None
    if incompletos:
        rotulo = "1 mês excluído" if len(incompletos) == 1 else f"{len(incompletos)} meses excluídos"
        resumo += f" · {rotulo}"
        lista = ", ".join(
            f"{formatar_competencia(pd.Timestamp(mes + '-01'))} (sem {', '.join(segs)})"
            for mes, segs in sorted(incompletos.items())
        )
        detalhe = (f"O BCB publicou meses incompletos no SCR.data: {lista}. Eles ficam fora da base até a "
                   "republicação, para não aparecerem como queda da carteira. Nos gráficos, aparecem como "
                   "lacuna com faixa cinza.")
    st.caption(resumo, help=detalhe)

    # As visões ficam acima dos filtros, como subabas: a escolha não depende deles.
    aba = st.segmented_control("Aba", ABAS, default=ABAS[0], key="porte_aba",
                               label_visibility="collapsed") or ABAS[0]
    filtros = _filtros(dados)
    filtros["excluidos"] = excluidos
    segmentos = A.segmentos_dos_grupos(filtros["grupos"])
    dados_tomador = A.filtrar_escopo(dados, tomador=filtros["tomador"], produtos=filtros["produtos"],
                                     portes=filtros["portes"])
    escopo = dados_tomador[dados_tomador["sr"].isin(segmentos)]

    if aba == "Visão geral":
        series = _visao_geral(escopo, filtros)
        abas = A.para_planilha(series, ("carteira", "participacao", "inadimplencia", "ativo_problematico", "adicao_12m"))
    elif aba == "Explorar":
        series = _explorar(escopo, filtros)
        abas = A.para_planilha(series, ("carteira", "inadimplencia", "ativo_problematico", "adicao_mes", "crescimento_aa"))
    else:
        tabelas = _matriz(dados_tomador, filtros)
        abas = {f"Matriz {cliente}": tabela for cliente, tabela in tabelas.items()}

    with exportar:
        if abas:
            st.download_button(
                "Exportar visão atual", data=_planilha(abas),
                file_name=f"credito_por_porte_{aba.lower().replace(' ', '_')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                width="stretch", key=f"porte_export_{aba}",
            )
    st.caption(FONTE)
