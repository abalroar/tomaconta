"""Crédito por Porte (S1–S5): o painel "Credit by Bank Size" do IBBA Hub.

Mesma fonte (SCR.data no leiaute planilha, com a coluna ``sr``), mesmo grão e
as mesmas três abas: Visão geral, Explorar e Matriz. Os filtros valem para
as três. Os meses que chegam incompletos do BCB ficam fora da base e são
avisados no topo, em vez de aparecerem como queda da carteira.
"""

from __future__ import annotations

from html import escape
from io import BytesIO
from pathlib import Path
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
PERIODOS = ("12M", "24M", "36M", "5A", "No ano", "Máx.", "Datas")
FONTE = (
    "O SCR.data do Banco Central informa o segmento prudencial na coluna sr do leiaute planilha. "
    "Os saldos são expressos em reais correntes. A inadimplência divide a carteira inadimplida "
    "arrastada pela carteira ativa do recorte. O índice de ativos problemáticos usa o mesmo "
    "denominador e inclui reestruturações e outras exposições de maior risco. "
    "As variações usam o mês de calendário anterior ou o mesmo mês do ano anterior. "
    "Em jul/26, a carteira dos segmentos S1 a S5 correspondia a 94,7% da carteira ativa "
    "do SCR.data v2 consultada em Estatísticas Crédito BC. Nos 77 meses válidos de jan/20 "
    "a jul/26, essa proporção variou de 92,7% a 96,2%."
)
URL_FONTE = "https://www.bcb.gov.br/estabilidadefinanceira/scrdata"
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
        return "N/D"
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
        return "N/D"
    texto = formatar_numero(valor, casas, "%")
    return f"+{texto}" if sinal and valor > 0 else texto


def _pp(valor: float) -> str:
    if valor is None or pd.isna(valor):
        return "N/D"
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
        inicio = pd.Timestamp(year=fim.year, month=1, day=1)
    else:
        anos = {"12M": 1, "24M": 2, "36M": 3, "5A": 5}[escolha]
        inicio = fim - pd.DateOffset(months=12 * anos - 1)
    return meses[meses.searchsorted(inicio)], fim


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
            grupo = [m for m in A.SEGMENTOS if m in membros]
            if grupo not in [existente for _, existente in grupos]:
                grupos.append(("+".join(grupo), grupo))
    return grupos


def _filtros(dados: pd.DataFrame) -> Dict:
    meses = pd.DatetimeIndex(sorted(dados["mes"].unique()))
    with st.container(key="porte_filtros", horizontal=True, vertical_alignment="bottom"):
        tomador = st.radio(
            "Tomador", tuple(A.TOMADORES), horizontal=True, key="porte_tomador", width="content",
            format_func={"Todos": "Todos", "Pessoa física": "PF", "Pessoa jurídica": "PJ"}.get,
        )
        periodo = st.radio("Período", PERIODOS, index=PERIODOS.index("36M"), horizontal=True,
                           key="porte_periodo", width="content")
        clientes = A.TOMADORES[tomador]
        with st.popover("Mais filtros", icon=":material/tune:"):
            opcoes_produto = list(dict.fromkeys(
                [*(A.PRODUTOS_PF if "PF" in clientes else ()), *(A.PRODUTOS_PJ if "PJ" in clientes else ())]
            ))
            produtos = st.multiselect(
                "Produto", opcoes_produto, format_func=A.rotulo_produto,
                placeholder="Todos os produtos", key=f"porte_produtos_{tomador}",
            )
            opcoes_porte = list(dict.fromkeys(
                [*(A.FAIXAS_PF if "PF" in clientes else ()), *(A.PORTES_PJ if "PJ" in clientes else ())]
            ))
            portes = st.multiselect(
                "Faixa de renda ou porte do tomador", opcoes_porte, format_func=A.rotulo_faixa,
                placeholder="Todas as faixas", key=f"porte_portes_{tomador}",
                help="Indisponível identifica exposições sem marcação de renda ou porte no SCR.",
            )
            agrupamento = st.selectbox(
                "Agrupamento prudencial", (*A.AGRUPAMENTOS_PRONTOS, "Personalizado"), key="porte_agrupamento",
            )
            grupos = (_grupos_personalizados() if agrupamento == "Personalizado"
                      else A.AGRUPAMENTOS_PRONTOS[agrupamento])
    inicio, fim = _intervalo(meses, "36M" if periodo == "Datas" else periodo)
    if periodo == "Datas":
        with st.container(horizontal=True, key="porte_datas"):
            inicio = st.selectbox("De", meses, index=meses.get_loc(inicio),
                                  format_func=formatar_competencia, key="porte_inicio", width=150)
            fim = st.selectbox("Até", meses, index=len(meses) - 1,
                               format_func=formatar_competencia, key="porte_fim", width=150)
    return {
        "tomador": tomador, "produtos": produtos, "portes": portes, "agrupamento": agrupamento,
        "grupos": grupos, "inicio": pd.Timestamp(inicio), "fim": pd.Timestamp(fim),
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
        folga = pd.Timedelta(days=15 if inicio == fim else 3)
        fig.update_xaxes(range=[inicio - folga, fim + folga], type="date")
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
        isolados = serie.notna() & serie.shift().isna() & serie.shift(-1).isna()
        fig.add_trace(go.Scatter(
            x=serie.index, y=serie.values, name=str(coluna), mode="lines+markers" if isolados.any() else "lines",
            marker={"size": isolados.astype(int) * 6, "color": _cor(coluna, posicao)},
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
                x=trecho.index, y=trecho[coluna] * escala, name=str(coluna),
                mode="lines+markers" if len(trecho) == 1 else "lines", marker={"color": cor, "size": 6},
                stackgroup=f"trecho{numero}", legendgroup=str(coluna), showlegend=numero == 0,
                line={"width": 0.6, "color": cor}, fillcolor=cor,
                hovertemplate=_hover(prefixo, casas, sufixo, coluna),
            ))
    return _estilo(fig, titulo=titulo, eixo=eixo, meses=quadro.index, excluidos=excluidos,
                   compacto=compacto, altura=altura)


def _mostrar(fig: go.Figure, chave: str) -> None:
    # O título em HTML acompanha a largura da coluna inclusive no celular.
    st.html(f'<h4 class="porte-grafico-titulo">{escape(fig.layout.meta["chart_title"])}</h4>')
    fig.update_layout(title_text=None, margin_t=12, margin_l=52, margin_r=16,
                      margin_b=48, margin_autoexpand=True)
    st.plotly_chart(fig, config=PLOTLY_CONFIG, theme=None, key=chave, width="stretch")


# =============================================================================
# ABAS
# =============================================================================


def _resumo_filtros(filtros: Dict) -> str:
    partes = [
        "Todos os tomadores" if filtros["tomador"] == "Todos" else filtros["tomador"],
        f"{formatar_competencia(filtros['inicio'])} a {formatar_competencia(filtros['fim'])}",
    ]
    if filtros["agrupamento"] != "S1–S5 separados":
        partes.append(" / ".join(nome for nome, _ in filtros["grupos"]))
    if filtros["produtos"]:
        partes.append(", ".join(map(A.rotulo_produto, filtros["produtos"])))
    if filtros["portes"]:
        partes.append(", ".join(map(A.rotulo_faixa, filtros["portes"])))
    return "  |  ".join(partes)


def _resumo_mensal(total: Dict[str, pd.DataFrame], mes: pd.Timestamp) -> pd.DataFrame:
    """Resumo numérico da tela e da planilha. Referências mensais exatas, inclusive com lacunas."""
    chaves = ["carteira", "inadimplencia", "ativo_problematico", "adicao_mes", "crescimento_aa"]
    atual = pd.Series({chave: total[chave]["Total"].get(mes, float("nan")) for chave in chaves})
    resumo = pd.DataFrame({"Valor": atual})
    for meses, coluna in [(1, "Variação no mês"), (12, "Variação em 12 meses")]:
        anterior = mes - pd.DateOffset(months=meses)
        base = pd.Series({chave: total[chave]["Total"].get(anterior, float("nan")) for chave in chaves})
        variacao = atual - base
        variacao["carteira"] = (atual["carteira"] / base["carteira"] - 1) * 100 if base["carteira"] > 0 else float("nan")
        resumo[coluna] = variacao
    resumo.loc["carteira", "Valor"] /= 1e9
    resumo.loc["adicao_mes"] /= 1e9
    resumo["Unidade do valor"] = ["R$ bi", "%", "%", "R$ bi", "%"]
    resumo["Unidade da variação"] = ["%", "p.p.", "p.p.", "R$ bi", "p.p."]
    resumo.index = pd.Index(["Carteira ativa", "Inadimplência", "Ativo problemático",
                             "Adição no mês", "Crescimento em 12 meses"], name="Indicador")
    return resumo


def _painel(resumo: pd.DataFrame, mes: pd.Timestamp) -> None:
    # Uma régua comum permite comparar nível e variação sem cinco gráficos sem eixo.
    def numero(valor, unidade, sinal=False):
        if pd.isna(valor):
            return "N/D"
        if unidade == "R$ bi":
            prefixo = "+" if sinal and valor > 0 else ("-" if valor < 0 else "")
            return prefixo + "R$ " + formatar_numero(abs(valor), 1, " bi")
        if unidade == "p.p.":
            return _pp(valor)
        return _pct(valor, 1 if sinal else 2, sinal=sinal)

    itens = []
    for rotulo, item in resumo.iterrows():
        nivel = numero(item["Valor"], item["Unidade do valor"], sinal=rotulo in ("Adição no mês", "Crescimento em 12 meses"))
        comparacoes = []
        for coluna, periodo in (("Variação no mês", "Δ mês"), ("Variação em 12 meses", "Δ 12m")):
            valor = item[coluna]
            classe = ""
            if rotulo in ("Inadimplência", "Ativo problemático") and pd.notna(valor):
                classe = " sobe" if valor > 0 else (" cai" if valor < 0 else "")
            comparacoes.append(f'<dd class="porte-var{classe}"><span>{periodo}</span> '
                               f'{numero(valor, item["Unidade da variação"], True)}</dd>')
        itens.append(f'<div><dt>{rotulo}</dt><dd class="porte-valor">{nivel}</dd>{"".join(comparacoes)}</div>')
    st.html(f'<section class="porte-posicao"><h4>Posição em {formatar_competencia(mes)}</h4>'
            f'<dl class="porte-regua">{"".join(itens)}</dl></section>')


def _html_destaques(blocos) -> str:
    partes = []
    for titulo, valores, formato in blocos:
        linhas = "".join(
            f'<tr><th scope="row">{escape(str(nome))}</th><td>{escape(formato(valor))}</td></tr>'
            for nome, valor in valores.items()
        )
        corpo = (f'<table><caption>{escape(titulo)}</caption><tbody>{linhas}</tbody></table>' if linhas else
                 f'<div><h5>{escape(titulo)}</h5><p>Sem base de comparação.</p></div>')
        partes.append(f'<div>{corpo}</div>')
    return f'<div class="porte-rankings">{"".join(partes)}</div>'


def _visao_geral(escopo: pd.DataFrame, filtros: Dict, mes: pd.Timestamp) -> Dict[str, pd.DataFrame]:
    resumo = _resumo_mensal(A.series_total(escopo), mes)
    _painel(resumo, mes)
    series = A.recortar_periodo(A.series_por_grupo(escopo, filtros["grupos"]), filtros["inicio"], filtros["fim"])
    excluidos = filtros["excluidos"]
    col1, col2 = st.columns(2, gap="medium")
    with col1:
        figura_carteira = _figura_linhas if filtros["sobrepostos"] else _figura_area
        _mostrar(figura_carteira(series["carteira"], titulo="Carteira por grupo prudencial",
                                 eixo="R$ bi", escala=1e-9, prefixo="R$ ", sufixo=" bi", excluidos=excluidos),
                 "porte_vg_area")
    with col2:
        _mostrar(_figura_area(series["participacao"], titulo="Participação na carteira dos grupos",
                              eixo="%", sufixo="%", excluidos=excluidos), "porte_vg_part")
    col3, col4 = st.columns(2, gap="medium")
    with col3:
        _mostrar(_figura_linhas(series["inadimplencia"], titulo="Inadimplência por grupo prudencial",
                                eixo="%", sufixo="%", casas=2, excluidos=excluidos), "porte_vg_inad")
    with col4:
        _mostrar(_figura_linhas(series["adicao_12m"], titulo="Adição de carteira em 12 meses",
                                eixo="R$ bi", escala=1e-9, prefixo="R$ ", sufixo=" bi", excluidos=excluidos),
                 "porte_vg_adicao")
    lacunas = [formatar_competencia(m) for m in excluidos if filtros["inicio"] <= m <= filtros["fim"]]
    if lacunas:
        st.caption(f"As faixas cinzas marcam publicações incompletas do BCB ({', '.join(lacunas)}).")
    st.markdown(f"#### Maiores variações por produto nos 12 meses até {formatar_competencia(mes)}")
    destaques = A.destaques_por_produto(escopo, mes)
    # Uma melhora geral não deve aparecer sob o rótulo de piora.
    blocos = (
        ("Crescimento da carteira", destaques["crescimento_aa"], lambda v: _pct(v, 1, sinal=True)),
        ("Variação da inadimplência", destaques["piora_inadimplencia"], _pp),
        ("Adição de carteira", destaques["adicao_12m"], lambda v: _reais(v, sinal=True)),
    )
    st.html(_html_destaques(blocos))
    abas = {"Posição do mês": resumo}
    abas.update(A.para_planilha(series, tuple(A.METRICAS)))
    abas["Destaques por produto"] = pd.DataFrame([
        (titulo, nome, valor, unidade) for (titulo, valores, _), unidade in zip(blocos, ("%", "p.p.", "R$"))
        for nome, valor in valores.items()
    ], columns=["Indicador", "Produto", "Valor", "Unidade"]).set_index("Indicador")
    return abas


def _explorar(escopo: pd.DataFrame, filtros: Dict, mes: pd.Timestamp) -> tuple[dict, dict]:
    rotulos = {"Grupos prudenciais": "Segmento", "Produto": "Produto", "Faixa de renda ou porte": "Renda ou porte"}
    dimensao = st.radio("Comparar por", tuple(A.DIMENSOES), horizontal=True, key="porte_dimensao",
                        format_func=rotulos.get, width="content")
    historico = A.series_por_dimensao(escopo, dimensao, filtros["grupos"])
    series = A.recortar_periodo(historico, filtros["inicio"], filtros["fim"])
    leitura = A.posicao_mensal(historico, mes).dropna(subset=["Carteira (R$ bi)"])
    leitura.index.name = rotulos[dimensao]
    st.markdown(f"#### Posição por {rotulos[dimensao].lower()} em {formatar_competencia(mes)}")
    duas_casas = {"Inadimplência (%)", "Ativo problemático (%)", "Inad. mês (p.p.)", "Inad. 12m (p.p.)"}
    formatos = {col: "{:,.2f}" if col in duas_casas else "{:,.1f}" for col in leitura}
    st.dataframe(
        leitura.style.format(formatos, na_rep="N/D", decimal=",", thousands="."),
        width="stretch", placeholder="N/D",
        column_config={"_index": st.column_config.Column(leitura.index.name, pinned=True,
                       width=115 if dimensao == "Grupos prudenciais" else 205)},
        key="porte_explorar_leitura",
    )
    metricas = {"Carteira": "carteira", "Inadimplência": "inadimplencia", "Ativo problemático": "ativo_problematico",
                "Adição no mês": "adicao_mes", "Crescimento em 12m": "crescimento_aa"}
    with st.container(horizontal=True, vertical_alignment="bottom", key="porte_serie_controles"):
        escolha = st.selectbox("Indicador do histórico", tuple(metricas), key="porte_metrica", width=230)
        chave = metricas[escolha]
        pode_empilhar = chave == "carteira" and not (dimensao == "Grupos prudenciais" and filtros["sobrepostos"])
        empilhar = st.toggle("Empilhar carteiras", key="porte_empilhar", disabled=not pode_empilhar) and pode_empilhar

    quadro = series[chave].dropna(axis=1, how="all")
    comum = {"titulo": f"{escolha} por {rotulos[dimensao].lower()}", "excluidos": filtros["excluidos"], "compacto": False}
    if quadro.empty:
        st.info("Sem base de comparação para este indicador no período selecionado.")
    elif chave in ("carteira", "adicao_mes"):
        figura = _figura_area if empilhar else _figura_linhas
        _mostrar(figura(quadro, eixo="R$ bi", escala=1e-9, prefixo="R$ ", sufixo=" bi", **comum),
                 "porte_explorar_principal")
    else:
        _mostrar(_figura_linhas(quadro, eixo="%", sufixo="%", casas=1 if chave == "crescimento_aa" else 2,
                                **comum), "porte_explorar_principal")
    _risco_crescimento(leitura, A.series_total(escopo), mes)
    abas = {"Posição por série": leitura, **A.para_planilha(series, tuple(A.METRICAS))}
    return abas, {"Dimensão": rotulos[dimensao], "Indicador do histórico": escolha}


def _risco_crescimento(leitura: pd.DataFrame, total: Dict[str, pd.DataFrame], mes: pd.Timestamp) -> None:
    validos = leitura.dropna(subset=["Carteira 12m (%)", "Inadimplência (%)"])
    if validos.empty:
        st.info("A comparação entre risco e crescimento exige saldo no mesmo mês do ano anterior.")
        return
    bolhas = go.Figure()
    maior = validos["Carteira (R$ bi)"].max()
    rotular = len(validos) <= 6 and max(map(len, validos.index)) <= 16
    for posicao, (nome, linha) in enumerate(leitura.iterrows()):
        if nome not in validos.index:
            continue
        carteira = linha["Carteira (R$ bi)"]
        bolhas.add_trace(go.Scatter(
            x=[linha["Carteira 12m (%)"]], y=[linha["Inadimplência (%)"]],
            mode="markers+text" if rotular else "markers", name=str(nome),
            text=[str(nome)] if rotular else None, textposition="top center",
            marker={"size": 14 + 42 * (carteira / maior) ** 0.5 if maior > 0 else 14,
                    "color": _cor(nome, posicao), "opacity": 0.85, "line": {"width": 1, "color": "#FFFFFF"}},
            hovertemplate=(f"<b>{escape(str(nome))}</b><br>Crescimento em 12m: %{{x:,.1f}}%"
                           f"<br>Inadimplência: %{{y:,.2f}}%<br>Carteira: {_reais(carteira * 1e9)}<extra></extra>"),
        ))
    aplicar_estilo(bolhas, title=f"Risco e crescimento em {formatar_competencia(mes)}",
                   y_title="Inadimplência (%)", height=350, legenda=False)
    bolhas.update_xaxes(title_text="Crescimento da carteira em 12 meses (%)", tickmode="auto", tickvals=None,
                        ticktext=None, tickformat=",.2~f", ticksuffix="%", zeroline=True)
    bolhas.update_yaxes(ticksuffix="%")
    bolhas.update_layout(hovermode="closest", font={"family": FONTE_GRAFICO})
    crescimento = total["crescimento_aa"]["Total"].get(mes)
    inadimplencia = total["inadimplencia"]["Total"].get(mes)
    referencia = {"dash": "dot", "color": "#667582", "width": 1.2}
    if pd.notna(crescimento):
        bolhas.add_vline(x=crescimento, line=referencia)
    if pd.notna(inadimplencia):
        bolhas.add_hline(y=inadimplencia, line=referencia)
    _mostrar(bolhas, "porte_explorar_bolhas")
    st.caption(f"O tamanho das bolhas indica a carteira. As linhas marcam o recorte total, com "
               f"{_pct(crescimento, 1, sinal=True)} de crescimento e {_pct(inadimplencia)} de inadimplência.")


def _matriz(escopo: pd.DataFrame, filtros: Dict) -> tuple[dict, dict, Optional[pd.Timestamp]]:
    from matplotlib.colors import LinearSegmentedColormap

    metricas = {"Inadimplência (%)": "inadimplencia", "Ativo problemático (%)": "ativo_problematico",
                "Carteira (R$ bi)": "carteira", "Crescimento em 12m (%)": "crescimento_aa"}
    opcoes = A.segmentos_dos_grupos(filtros["grupos"])
    with st.container(horizontal=True, vertical_alignment="bottom", key="porte_matriz_controles"):
        escolha = st.selectbox("Indicador da matriz", tuple(metricas), key="porte_matriz_metrica", width=230)
        segmentos = st.pills("Segmentos da matriz", opcoes, selection_mode="multi", default=opcoes,
                             key="porte_matriz_segmentos_" + "_".join(opcoes))
    if not segmentos:
        st.info("Selecione pelo menos um segmento para consultar a matriz.")
        return {}, {}, None
    recorte = escopo[escopo["sr"].isin(segmentos)]
    no_periodo = recorte["mes"].between(filtros["inicio"], filtros["fim"]) & recorte["carteira_ativa"].notna()
    mes = recorte.loc[no_periodo, "mes"].max()
    if pd.isna(mes):
        st.info("Sem dados para os segmentos e o período selecionados.")
        return {}, {}, None
    chave = metricas[escolha]
    abas = {}
    contexto = {"Indicador da matriz": escolha, "Segmentos da matriz": ", ".join(segmentos)}
    escala = LinearSegmentedColormap.from_list("carteira", ["#f5f8fa", "#9bbcd2"])
    st.caption("Selecione uma célula para consultar o histórico. A cor compara os valores dentro de cada tabela. "
               "N/D indica ausência de dado ou de base para o cálculo.")
    for cliente in A.TOMADORES[filtros["tomador"]]:
        rotulo = "Pessoa física" if cliente == "PF" else "Pessoa jurídica"
        st.markdown(f"#### {rotulo} · {formatar_competencia(mes)}")
        if not (no_periodo & recorte["cliente"].eq(cliente) & recorte["mes"].eq(mes)).any():
            st.caption(f"Sem observações de {rotulo.lower()} nesta competência e seleção.")
            continue
        tabela = A.matriz(recorte, cliente=cliente, metrica=chave, mes=mes)
        if filtros["produtos"]:
            produtos = {A.rotulo_produto(p) for p in filtros["produtos"]}
            tabela = tabela.loc[[p for p in tabela.index if p in produtos or p == "Total"]]
        if filtros["portes"]:
            faixas = {A.rotulo_faixa(f) for f in filtros["portes"]}
            tabela = tabela[[f for f in tabela.columns if f in faixas or f == "Total"]]
        if chave == "carteira":
            tabela = tabela / 1e9
        tabela.index.name = "Produto"
        abas[f"Matriz {cliente}"] = tabela
        miolo = pd.IndexSlice[tabela.index[:-1], tabela.columns[:-1]]
        casas = 2 if chave in ("inadimplencia", "ativo_problematico") else 1
        sufixo = "" if chave == "carteira" else "%"
        estilo = tabela.style.format(lambda v: formatar_numero(v, casas, sufixo), na_rep="N/D")
        if tabela.iloc[:-1, :-1].notna().any().any():
            estilo = estilo.background_gradient(cmap=escala, subset=miolo, axis=None, text_color_threshold=0)
        estilo = (estilo.map(lambda v: "color:#667582;background-color:#f4f6f8" if pd.isna(v) else "")
                  .set_properties(subset=pd.IndexSlice[["Total"], :], **{"font-weight": "600"})
                  .set_properties(subset=pd.IndexSlice[:, ["Total"]], **{"font-weight": "600"}))
        larguras = {"_index": st.column_config.Column("Produto", width=185, pinned=True)}
        larguras.update({c: st.column_config.Column(width=110) for c in tabela.columns})
        evento = st.dataframe(
            estilo, width="stretch", on_select="rerun", selection_mode="single-cell",
            column_config=larguras, placeholder="N/D", key=f"porte_matriz_{cliente}_{chave}",
        )
        celulas = getattr(getattr(evento, "selection", None), "cells", None) or []
        if celulas:
            posicao, coluna = celulas[0]
            if coluna not in tabela.columns or not 0 <= posicao < len(tabela):
                continue
            produto = tabela.index[posicao]
            quadro = _historico_celula(recorte, cliente, produto, coluna, escolha, chave, filtros)
            abas[f"Histórico {cliente}"] = quadro.T
            contexto[f"Célula {cliente}"] = f"{produto} / {coluna}"
    return abas, contexto, mes


def _historico_celula(dados: pd.DataFrame, cliente: str, linha: str, coluna: str,
                      rotulo_metrica: str, chave: str, filtros: Dict) -> pd.DataFrame:
    produtos = A.PRODUTOS_PF if cliente == "PF" else A.PRODUTOS_PJ
    faixas = A.FAIXAS_PF if cliente == "PF" else A.PORTES_PJ
    produto = next((p for p in produtos if A.rotulo_produto(p) == linha), None)
    faixa = next((f for f in faixas if A.rotulo_faixa(f) == coluna), None)
    series = A.historico_celula(dados, cliente=cliente, produto=produto, faixa=faixa)
    quadro = A.recortar_periodo(series, filtros["inicio"], filtros["fim"])[chave].copy()
    quadro.columns = pd.Index([f"{linha} / {coluna}"], name="Produto / faixa")
    titulo = f"{linha} / {coluna} · {rotulo_metrica}"
    if chave == "carteira":
        quadro /= 1e9
    if quadro.dropna().empty:
        st.info("Sem observações para esta célula no período selecionado.")
    else:
        monetario = chave == "carteira"
        fig = _figura_linhas(quadro, titulo=titulo, eixo="R$ bi" if monetario else "%",
                             prefixo="R$ " if monetario else "", sufixo=" bi" if monetario else "%",
                             casas=1 if monetario else 2, compacto=False, excluidos=filtros["excluidos"])
        _mostrar(fig, f"porte_hist_{cliente}")
    quadro.index = quadro.index.strftime("%m/%Y")
    return quadro


# =============================================================================
# EXPORTAÇÃO
# =============================================================================


def _planilha(abas: Mapping[str, pd.DataFrame], contexto: Mapping[str, str]) -> bytes:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as escritor:
        for nome, quadro in abas.items():
            quadro.to_excel(escritor, sheet_name=A.nome_de_aba(nome))
            aba = escritor.sheets[A.nome_de_aba(nome)]
            aba.freeze_panes = "B2"
            aba.column_dimensions["A"].width = min(48, max(17, max(map(len, map(str, quadro.index)), default=0) + 3))
            for indice, coluna in enumerate(quadro.columns, start=2):
                largura = max(16, len(str(coluna)) + 3)
                if pd.api.types.is_string_dtype(quadro[coluna].dtype):
                    largura = max(largura, max(map(len, quadro[coluna].dropna().astype(str)), default=0) + 2)
                aba.column_dimensions[get_column_letter(indice)].width = min(48, largura)
            for linha in aba.iter_rows(min_row=2, min_col=2):
                for celula in linha:
                    if celula.data_type == "n":
                        celula.number_format = "#,##0.00"
        pd.DataFrame(contexto.items(), columns=["Campo", "Seleção e metodologia"]).to_excel(
            escritor, sheet_name="Metodologia", index=False)
        notas = escritor.sheets["Metodologia"]
        notas.column_dimensions["A"].width = 30
        notas.column_dimensions["B"].width = 92
        for celula in notas["B"][1:]:
            celula.alignment = Alignment(wrap_text=True, vertical="top")
        for aba in escritor.sheets.values():
            for celula in aba[1]:
                celula.fill = PatternFill("solid", fgColor="E9F0F5")
                celula.font = Font(bold=True, color="263946")
    return buffer.getvalue()


def render_credito_porte(get_cache_manager=None) -> None:
    dados, metadata = _carregar(get_cache_manager)
    if dados is None:
        st.markdown(f"### {TITULO}")
        st.warning("A base mensal de crédito por porte está indisponível. Tente novamente após a próxima publicação.")
        if st.query_params.get("debug") == "1":
            st.code(".venv/bin/python tools/update_caches_cli.py --tipo scr_segmento --modo overwrite", language="bash")
            st.caption(metadata.get("mensagem") or "Cache indisponível.")
        return
    _render_consulta(dados, metadata)


@st.fragment
def _render_consulta(dados: pd.DataFrame, metadata: Mapping) -> None:
    st.html(Path(__file__).with_suffix(".css"))
    with st.container(key="porte_pagina"):
        st.markdown(f"### {TITULO}")
        incompletos = metadata.get("meses_incompletos") or {}
        excluidos = sorted(pd.Timestamp(mes + "-01") for mes in incompletos)
        lista = ", ".join(f"{formatar_competencia(pd.Timestamp(mes + '-01'))} ({', '.join(segs)})"
                          for mes, segs in sorted(incompletos.items()))
        detalhe = f"Publicações incompletas por segmento: {lista}." if lista else ""
        cobertura = f"SCR.data / BCB  |  Base mensal até {formatar_competencia(dados['mes'].max())}"
        if excluidos:
            cobertura += "  |  " + ("1 mês excluído" if len(excluidos) == 1 else f"{len(excluidos)} meses excluídos")
        st.caption(cobertura, help=detalhe or None)
        with st.container(horizontal=True, vertical_alignment="center", key="porte_navegar"):
            aba = st.radio("Visão", ABAS, horizontal=True, key="porte_aba",
                           label_visibility="collapsed", width="content")
            with st.container(width="content", key="porte_baixar"):
                exportar = st.empty()
        filtros = _filtros(dados)
        filtros["excluidos"] = excluidos
        grupos = filtros["grupos"]
        segmentos = A.segmentos_dos_grupos(grupos)
        filtros["sobrepostos"] = sum(len(membros) for _, membros in grupos) > len(segmentos)
        if filtros["inicio"] > filtros["fim"]:
            st.warning("A competência final deve ser igual ou posterior à inicial. Ajuste o intervalo.")
            return
        if not segmentos:
            st.info("Escolha pelo menos um segmento em Mais filtros.")
            return
        st.caption(_resumo_filtros(filtros))
        escopo = A.filtrar_escopo(dados, tomador=filtros["tomador"], produtos=filtros["produtos"],
                                   portes=filtros["portes"], segmentos=segmentos)
        no_periodo = escopo["mes"].between(filtros["inicio"], filtros["fim"]) & escopo["carteira_ativa"].notna()
        mes = escopo.loc[no_periodo, "mes"].max()
        if pd.isna(mes):
            st.info("Sem observações para essa combinação. Ajuste o período, o produto ou a faixa em Mais filtros.")
            return
        if filtros["sobrepostos"]:
            st.caption("Há segmentos em mais de um grupo. A participação por grupo usa a soma dos grupos, com repetição. "
                       "O total do recorte conta cada segmento uma vez.")
        contexto_aba = {}
        if aba == "Visão geral":
            abas = _visao_geral(escopo, filtros, mes)
        elif aba == "Explorar":
            abas, contexto_aba = _explorar(escopo, filtros, mes)
        else:
            abas, contexto_aba, mes = _matriz(escopo, filtros)

        with st.expander("Fonte, cobertura e critérios"):
            st.markdown(FONTE)
            st.write(f"{dados['mes'].nunique()} competências válidas entre "
                     f"{formatar_competencia(dados['mes'].min())} e {formatar_competencia(dados['mes'].max())}.")
            if lista:
                st.write(detalhe + " Esses meses ficam em branco. As faixas cinzas nos gráficos identificam "
                         "as lacunas dentro do período. Uma variação depende de dados nas duas competências.")
            st.markdown(f"[Consultar o SCR.data no Banco Central]({URL_FONTE})")
        if abas:
            contexto = {
                "Visão": aba, "Tomador": filtros["tomador"], "De": formatar_competencia(filtros["inicio"]),
                "Até": formatar_competencia(filtros["fim"]), "Posição": formatar_competencia(mes),
                "Produtos": ", ".join(map(A.rotulo_produto, filtros["produtos"])) or "Todos",
                "Faixas ou portes": ", ".join(map(A.rotulo_faixa, filtros["portes"])) or "Todas",
                "Grupos prudenciais": " / ".join(f"{nome} ({', '.join(membros)})" for nome, membros in grupos),
                "Participação por grupo": "Carteira do grupo dividida pela soma das carteiras dos grupos. "
                                          "Segmentos em mais de um grupo entram em cada grupo.",
                **contexto_aba, "Fonte": URL_FONTE, "Publicação da base": metadata.get("publication_id", ""),
                "Meses excluídos": lista or "Nenhum", "Critérios": FONTE,
                "Unidades": "Séries monetárias em R$ correntes. Posição por série em R$ bi, % e p.p. "
                            "Na matriz e no histórico da célula vale a unidade do indicador selecionado.",
                "Células em branco": "Dado ou referência indisponível. Zero corresponde a um valor observado.",
            }
            slug = {"Visão geral": "visao_geral", "Explorar": "explorar", "Matriz": "matriz"}[aba]
            exportar.download_button(
                "Excel", data=lambda: _planilha(abas, contexto), help="Baixar o recorte exibido em Excel",
                file_name=f"credito_por_porte_{slug}_{mes:%Y-%m}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                icon=":material/download:", on_click="ignore", key=f"porte_export_{aba}",
            )
