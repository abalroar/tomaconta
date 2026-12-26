"""Crédito por porte prudencial (S1–S5), subaba de Crédito SFN.

Fonte: SCR.data no leiaute planilha, com a coluna ``sr``. A página abre com uma
frase sobre o mês, uma tabela por segmento e quatro gráficos de linha pequenos.
"Produtos e faixas" compara linhas e faixas de tomador; "Matriz" cruza produto
e faixa num mês. Os filtros valem para as três visões. Os meses que o BCB
publicou incompletos ficam fora da base e aparecem como interrupção da linha.
"""

from __future__ import annotations

from html import escape
from io import BytesIO
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Sequence

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils import scr_segmento_analise as A
from utils.sgs_credit_analytics import (
    aplicar_estilo,
    cor_de_linha,
    formatar_competencia,
    formatar_numero,
    passo_eixo_mensal,
    tracejado_de_linha,
)
from utils.tc_design import css_datas_grafico

TITULO = "Crédito por porte (S1–S5)"
VISOES = ("Segmentos", "Produtos e faixas", "Matriz")
JANELAS = ("12M", "36M", "5A", "Máx.", "Datas")
TOMADOR_CURTO = {"Todos": "Todos", "Pessoa física": "PF", "Pessoa jurídica": "PJ"}
FONTE = (
    "O SCR.data do Banco Central informa o segmento prudencial na coluna sr do leiaute planilha. "
    "Os saldos são expressos em reais correntes. A inadimplência divide a carteira inadimplida "
    "arrastada pela carteira ativa do recorte. O índice de ativos problemáticos usa o mesmo "
    "denominador e inclui reestruturações e outras exposições de maior risco. "
    "As variações usam o mês de calendário anterior ou o mesmo mês do ano anterior. "
    "Em jul/26, a carteira dos segmentos S1 a S5 correspondia a 94,7% da carteira ativa "
    "do SCR.data v2 consultada nas demais telas de Crédito SFN. Nos 79 meses de jan/20 "
    "a jul/26, essa proporção variou de 92,7% a 96,2%."
)
URL_FONTE = "https://www.bcb.gov.br/estabilidadefinanceira/scrdata"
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

# Uma cor por segmento, igual em todos os gráficos e na tabela. Paleta conferida no
# validador de daltonismo (deutan/protan/tritan, ΔE ≥ 11,8 entre vizinhos). O S5 fica
# abaixo de 3:1 sobre o branco: a tabela ao lado repete os valores.
CORES_SEGMENTO = {"S1": "#1F6FC5", "S2": "#EC7000", "S3": "#00A383", "S4": "#6A4CE2", "S5": "#C99000"}
COR_TOTAL = "#26313B"
LARGURA_LINHA = 2.0
# Largura útil aproximada da área de plotagem numa tela de 1440 px.
LARGURA_COMPACTA_PX, LARGURA_CHEIA_PX = 560, 1180
AVISO_MES_EXCLUIDO = "mês excluído: publicação incompleta do BCB"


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
    prefixo = "−" if valor < 0 else ("+" if sinal else "")
    return f"{prefixo}R$ {texto}"


def _pct(valor: float, casas: int = 2, *, sinal: bool = False) -> str:
    if valor is None or pd.isna(valor):
        return "N/D"
    texto = formatar_numero(abs(valor) if sinal else valor, casas, "%")
    if not sinal:
        return texto
    return ("+" if valor > 0 else "−" if valor < 0 else "") + texto


def _pp(valor: float, casas: int = 2) -> str:
    if valor is None or pd.isna(valor):
        return "N/D"
    if round(valor, casas) == 0:
        return formatar_numero(0, casas, " p.p.")
    return ("+" if valor > 0 else "−") + formatar_numero(abs(valor), casas, " p.p.")


def _bi(valor: float) -> str:
    return "N/D" if valor is None or pd.isna(valor) else formatar_numero(valor, 1)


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
        tomador = st.segmented_control(
            "Tomador", tuple(A.TOMADORES), default="Todos", key="porte_tomador",
            format_func=TOMADOR_CURTO.get,
        ) or "Todos"
        periodo = st.segmented_control("Janela", JANELAS, default="36M", key="porte_periodo") or "36M"
        clientes = A.TOMADORES[tomador]
        with st.popover("Filtros", icon=":material/tune:"):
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


def _cor(nome, posicao: int) -> str:
    if str(nome) in CORES_SEGMENTO:
        return CORES_SEGMENTO[str(nome)]
    if str(nome) == "Total":
        return COR_TOTAL
    return cor_de_linha(posicao)


def _ticks(meses: Sequence[pd.Timestamp], compacto: bool) -> tuple[list[pd.Timestamp], list[str]]:
    """Rótulos do eixo contados a partir do último mês. Gráfico de meia largura usa o
    passo de uma série com o dobro de meses: 36 meses saem de 6 em 6."""
    meses = sorted(pd.DatetimeIndex(meses).dropna().unique())
    if not meses:
        return [], []
    passo = passo_eixo_mensal(len(meses) * (2 if compacto else 1))
    escolhidos = meses[::-1][::passo][::-1]
    return escolhidos, [formatar_competencia(m) for m in escolhidos]


def _figura(quadro: pd.DataFrame, *, titulo: str, sufixo: str = "", prefixo: str = "", casas: int = 1,
            escala: float = 1.0, compacto: bool = True, altura: int = 250, zero: bool = False,
            tracejar: bool = False) -> go.Figure:
    """Linhas finas, sem legenda própria (a legenda é única, acima dos gráficos).
    Um mês sem dado interrompe a linha; ponto isolado ganha marcador."""
    fig = go.Figure()
    meses = [formatar_competencia(m) for m in quadro.index]
    for posicao, coluna in enumerate(quadro.columns):
        serie = quadro[coluna] * escala
        isolados = serie.notna() & serie.shift().isna() & serie.shift(-1).isna()
        cor = _cor(coluna, posicao)
        fig.add_trace(go.Scatter(
            x=meses, y=serie.values, name=str(coluna),
            mode="lines+markers" if isolados.any() else "lines",
            marker={"size": isolados.astype(int) * 7, "color": cor},
            line={"color": cor, "width": LARGURA_LINHA,
                  "dash": tracejado_de_linha(posicao) if tracejar else "solid"},
            hovertemplate=f"{prefixo}%{{y:,.{casas}f}}{sufixo}<extra>{escape(str(coluna))}</extra>",
        ))
    aplicar_estilo(fig, title=titulo, y_title="", height=altura, legenda=False, compacto=compacto)
    # O gráfico na tela já está em pontos percentuais ou bilhões. No Office,
    # o formato percentual multiplica a fração por 100 uma única vez.
    percentual = sufixo == "%"
    unidade = "%" if percentual else (prefixo + sufixo.strip()).strip()
    formato = ("0" if percentual else "#,##0") + ("." + "0" * casas if casas else "")
    fig.update_layout(meta={
        **fig.layout.meta,
        "competencias_por_rotulo": dict(zip(meses, quadro.index.strftime("%Y-%m"))),
        "subtitulo": " · ".join(filter(None, [unidade, f"{meses[0]} a {meses[-1]}" if meses else ""])),
        "value_format": formato + ("%" if percentual else ""),
        "value_scale": 0.01 if percentual else 1.0,
        "source": "Fonte: Banco Central do Brasil · SCR.data",
    })
    _, rotulos = _ticks(quadro.index, compacto)
    # Séries e eixo usam as mesmas categorias em português, inclusive nos meses sem valor.
    # Marcas externas inserem traços antes dos rótulos e deslocam a contagem do CSS responsivo.
    fig.update_xaxes(type="category", categoryorder="array", categoryarray=meses, automargin=True,
                     tickmode="array", tickvals=rotulos, ticktext=rotulos, tickangle=0, showgrid=False, ticks="")
    fig.update_yaxes(ticksuffix=sufixo.strip() if sufixo.strip() == "%" else "", tickprefix="",
                     zeroline=zero, zerolinecolor="#9AA5AF", zerolinewidth=1, gridcolor="#EEF1F4")
    fig.update_layout(title_text=None, margin={"t": 8, "l": 44, "r": 12, "b": 30, "autoexpand": True},
                      hoverlabel={"bgcolor": "#FFFFFF", "bordercolor": "#D5DCE2",
                                  "font": {"family": "IBM Plex Sans, Arial, sans-serif", "size": 12,
                                           "color": "#26313B"}})
    if meses:
        # O hover unificado busca o ponto mais próximo de cada série; num mês excluído pegaria o
        # vizinho. O raio fica abaixo da distância entre dois meses.
        largura = LARGURA_COMPACTA_PX if compacto else LARGURA_CHEIA_PX
        fig.update_layout(hoverdistance=max(2, int(0.45 * largura / len(meses))))
    return fig


def _mostrar(fig: go.Figure, chave: str, *, unidade: str = "",
             registrar: Optional[Callable[[go.Figure], None]] = None) -> None:
    titulo = fig.layout.meta["chart_title"]
    sufixo = f'<span class="porte-unidade">{escape(unidade)}</span>' if unidade else ""
    css = css_datas_grafico(fig, chave) if fig.layout.xaxis.type == "category" else ""
    st.html(f'<h4 class="porte-grafico-titulo">{escape(titulo)}{sufixo}</h4>' + css)
    st.plotly_chart(fig, config=PLOTLY_CONFIG, theme=None, key=chave, width="stretch")
    if registrar is not None:
        registrar(fig)


def _legenda(nomes: Sequence[str]) -> str:
    itens = "".join(
        f'<li><span class="porte-amostra" style="background:{_cor(nome, posicao)}"></span>{escape(str(nome))}</li>'
        for posicao, nome in enumerate(nomes)
    )
    return f'<ul class="porte-legenda" aria-label="Legenda dos gráficos">{itens}</ul>'


# =============================================================================
# SEGMENTOS
# =============================================================================


def _descricao_recorte(filtros: Dict) -> str:
    quem = {"Todos": "", "Pessoa física": " a pessoas físicas", "Pessoa jurídica": " a pessoas jurídicas"}
    texto = quem[filtros["tomador"]]
    if filtros["produtos"]:
        texto += " em " + ", ".join(A.rotulo_produto(p).lower() for p in filtros["produtos"])
    if filtros["portes"]:
        texto += " (" + ", ".join(map(A.rotulo_faixa, filtros["portes"])) + ")"
    return texto


def _resumo_mensal(total: Dict[str, pd.DataFrame], mes: pd.Timestamp) -> pd.DataFrame:
    """Resumo numérico da frase de abertura e da planilha. Referências mensais exatas."""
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


def _frase(resumo: pd.DataFrame, mes: pd.Timestamp, filtros: Dict, grupos: A.Grupos) -> str:
    carteira = resumo.loc["Carteira ativa"]
    inad = resumo.loc["Inadimplência"]
    problema = resumo.loc["Ativo problemático"]
    segmentos = A.segmentos_dos_grupos(grupos)
    quem = "dos segmentos " + (f"{segmentos[0]} a {segmentos[-1]}" if segmentos == list(A.SEGMENTOS)
                              else ", ".join(segmentos))
    partes = [
        f'Em {formatar_competencia(mes)}, a carteira ativa {quem}{escape(_descricao_recorte(filtros))} '
        f'somava <b>R$ {formatar_numero(carteira["Valor"], 1)} bi</b>'
    ]
    if pd.notna(carteira["Variação em 12 meses"]):
        partes[0] += f', {_pct(carteira["Variação em 12 meses"], 1, sinal=True)} em 12 meses'
    partes[0] += "."
    if pd.notna(inad["Valor"]):
        detalhe = []
        if pd.notna(inad["Variação em 12 meses"]):
            detalhe.append(f'<span class="{_classe(inad["Variação em 12 meses"])}">'
                           f'{_pp(inad["Variação em 12 meses"])}</span> em 12 meses')
        if pd.notna(inad["Variação no mês"]):
            detalhe.append(f'{_pp(inad["Variação no mês"])} no mês')
        texto = f'A inadimplência foi de <b>{_pct(inad["Valor"])}</b>'
        if detalhe:
            texto += " (" + " e ".join(detalhe) + ")"
        if pd.notna(problema["Valor"]):
            texto += f', enquanto os ativos problemáticos representaram <b>{_pct(problema["Valor"])}</b> da carteira'
        partes.append(texto + ".")
    return f'<p class="porte-frase">{" ".join(partes)}</p>'


def _classe(variacao_risco: float) -> str:
    if pd.isna(variacao_risco) or round(variacao_risco, 2) == 0:
        return "porte-neutro"
    return "porte-piora" if variacao_risco > 0 else "porte-melhora"


def _tabela_segmentos(posicao: pd.DataFrame, total: pd.Series, mes: pd.Timestamp) -> str:
    """Tabela de abertura: grupos nas linhas, posição do mês nas colunas, total por último."""
    def linha(nome, dados, *, cor: Optional[str], classe: str = "") -> str:
        amostra = (f'<span class="porte-amostra" style="background:{cor}"></span>' if cor else "")
        celulas = [
            _bi(dados.get("Carteira (R$ bi)")),
            _pct(dados.get("Participação (%)"), 1),
            _pct(dados.get("Carteira 12m (%)"), 1, sinal=True),
            _pct(dados.get("Inadimplência (%)")),
            f'<span class="{_classe(dados.get("Inad. mês (p.p.)"))}">{_pp(dados.get("Inad. mês (p.p.)"))}</span>',
            f'<span class="{_classe(dados.get("Inad. 12m (p.p.)"))}">{_pp(dados.get("Inad. 12m (p.p.)"))}</span>',
            _pct(dados.get("Ativo problemático (%)")),
        ]
        tds = "".join(f'<td{" class=separa" if i in (3, 6) else ""}>{c}</td>' for i, c in enumerate(celulas))
        return f'<tr class="{classe}"><th scope="row">{amostra}{escape(str(nome))}</th>{tds}</tr>'

    corpo = "".join(linha(nome, dados, cor=_cor(nome, posicao)) for posicao, (nome, dados) in enumerate(posicao.iterrows()))
    corpo += linha("Total do recorte", total, cor=None, classe="porte-total")
    return (
        '<div class="porte-tabela-rolagem"><table class="porte-tabela">'
        f'<caption>Posição em {formatar_competencia(mes)}</caption>'
        '<thead><tr><th rowspan="2" scope="col">Segmento</th>'
        '<th colspan="3" scope="colgroup">Carteira ativa</th>'
        '<th colspan="3" scope="colgroup" class="separa">Inadimplência</th>'
        '<th rowspan="2" scope="col" class="separa">Ativo<br>problemático</th></tr>'
        '<tr><th scope="col">R$ bi</th><th scope="col">Part.</th><th scope="col">12 meses</th>'
        '<th scope="col" class="separa">Taxa</th><th scope="col">Δ mês</th><th scope="col">Δ 12 meses</th></tr>'
        f'</thead><tbody>{corpo}</tbody></table></div>'
    )


def _linha_total(total: Dict[str, pd.DataFrame], mes: pd.Timestamp) -> pd.Series:
    posicao = A.posicao_mensal({chave: quadro for chave, quadro in total.items()}, mes)
    linha = posicao.loc["Total"] if "Total" in posicao.index else pd.Series(dtype=float)
    linha["Participação (%)"] = 100.0 if pd.notna(linha.get("Carteira (R$ bi)")) else float("nan")
    return linha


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


def _lacunas(filtros: Dict) -> List[str]:
    return [formatar_competencia(m) for m in filtros["excluidos"] if filtros["inicio"] <= m <= filtros["fim"]]


def _visao_segmentos(escopo: pd.DataFrame, filtros: Dict, mes: pd.Timestamp,
                     registrar=None) -> Dict[str, pd.DataFrame]:
    total = A.series_total(escopo)
    resumo = _resumo_mensal(total, mes)
    st.html(_frase(resumo, mes, filtros, filtros["grupos"]))
    historico = A.series_por_grupo(escopo, filtros["grupos"])
    posicao = A.posicao_mensal(historico, mes)
    st.html(_tabela_segmentos(posicao, _linha_total(total, mes), mes))

    series = A.recortar_periodo(historico, filtros["inicio"], filtros["fim"])
    st.html(_legenda(list(series["participacao"].columns)))
    graficos = (
        ("participacao", "Participação na carteira", "%", "%", 1, False),
        ("crescimento_aa", "Crescimento da carteira em 12 meses", "%", "%", 1, True),
        ("inadimplencia", "Inadimplência", "%", "%", 2, False),
        ("ativo_problematico", "Ativo problemático", "%", "%", 2, False),
    )
    for linha in (graficos[:2], graficos[2:]):
        colunas = st.columns(2, gap="large")
        for coluna, (chave, titulo, unidade, sufixo, casas, zero) in zip(colunas, linha):
            with coluna:
                fig = _figura(series[chave], titulo=titulo, sufixo=sufixo, casas=casas, zero=zero,
                              tracejar=filtros["sobrepostos"])
                _mostrar(fig, f"porte_seg_{chave}", unidade=unidade, registrar=registrar)
    lacunas = _lacunas(filtros)
    if lacunas:
        st.caption(f"As linhas se interrompem em {', '.join(lacunas)}: o BCB publicou esses meses sem "
                   "todos os segmentos, e eles ficam fora da base.")
    if filtros["sobrepostos"]:
        st.caption("Há segmentos em mais de um grupo. A participação usa a soma dos grupos, com repetição; "
                   "o total do recorte conta cada segmento uma vez.")

    st.html(f'<h4 class="porte-subtitulo">Produtos que mais mudaram nos 12 meses até {formatar_competencia(mes)}</h4>')
    destaques = A.destaques_por_produto(escopo, mes)
    blocos = (
        ("Crescimento da carteira", destaques["crescimento_aa"], lambda v: _pct(v, 1, sinal=True)),
        ("Alta da inadimplência", destaques["piora_inadimplencia"], _pp),
        ("Adição de carteira", destaques["adicao_12m"], lambda v: _reais(v, sinal=True)),
    )
    st.html(_html_destaques(blocos))
    abas = {"Posição do mês": resumo, "Posição por segmento": posicao}
    abas.update(A.para_planilha(series, tuple(A.METRICAS)))
    abas["Destaques por produto"] = pd.DataFrame([
        (titulo, nome, valor, unidade) for (titulo, valores, _), unidade in zip(blocos, ("%", "p.p.", "R$"))
        for nome, valor in valores.items()
    ], columns=["Indicador", "Produto", "Valor", "Unidade"]).set_index("Indicador")
    return abas


# =============================================================================
# PRODUTOS E FAIXAS
# =============================================================================


def _explorar(escopo: pd.DataFrame, filtros: Dict, mes: pd.Timestamp, registrar=None) -> tuple[dict, dict]:
    rotulos = {"Grupos prudenciais": "Segmento", "Produto": "Produto", "Faixa de renda ou porte": "Renda ou porte"}
    with st.container(horizontal=True, vertical_alignment="bottom", key="porte_serie_controles"):
        dimensao = st.segmented_control("Comparar por", tuple(A.DIMENSOES), default="Produto",
                                        key="porte_dimensao", format_func=rotulos.get) or "Produto"
        metricas = {"Carteira": "carteira", "Inadimplência": "inadimplencia",
                    "Ativo problemático": "ativo_problematico", "Crescimento em 12 meses": "crescimento_aa",
                    "Participação": "participacao"}
        escolha = st.selectbox("Indicador do gráfico", tuple(metricas), key="porte_metrica", width=230)
    historico = A.series_por_dimensao(escopo, dimensao, filtros["grupos"])
    series = A.recortar_periodo(historico, filtros["inicio"], filtros["fim"])
    leitura = A.posicao_mensal(historico, mes).dropna(subset=["Carteira (R$ bi)"])
    leitura = leitura.sort_values("Carteira (R$ bi)", ascending=False) if dimensao == "Produto" else leitura
    leitura.index.name = rotulos[dimensao]
    st.html(f'<h4 class="porte-subtitulo">Posição por {rotulos[dimensao].lower()} em {formatar_competencia(mes)}</h4>')
    colunas = ["Carteira (R$ bi)", "Participação (%)", "Carteira 12m (%)", "Inadimplência (%)",
               "Inad. mês (p.p.)", "Inad. 12m (p.p.)", "Ativo problemático (%)", "Adição em 12 meses (R$ bi)"]
    tabela = leitura[[c for c in colunas if c in leitura.columns]]
    duas_casas = {"Inadimplência (%)", "Ativo problemático (%)", "Inad. mês (p.p.)", "Inad. 12m (p.p.)"}
    formatos = {col: "{:,.2f}" if col in duas_casas else "{:,.1f}" for col in tabela}
    st.dataframe(
        tabela.style.format(formatos, na_rep="N/D", decimal=",", thousands="."),
        width="stretch", placeholder="N/D",
        column_config={"_index": st.column_config.Column(tabela.index.name, pinned=True,
                       width=115 if dimensao == "Grupos prudenciais" else 215)},
        key="porte_explorar_leitura",
    )
    chave = metricas[escolha]
    quadro = series[chave].dropna(axis=1, how="all")
    if quadro.empty:
        st.info("Sem base de comparação para este indicador no período selecionado.")
    else:
        if chave == "carteira":
            # As maiores linhas primeiro: a ordem da legenda acompanha o tamanho.
            quadro = quadro[quadro.iloc[-1].sort_values(ascending=False).index]
        st.html(_legenda(list(quadro.columns)))
        monetario = chave == "carteira"
        fig = _figura(quadro, titulo=f"{escolha} por {rotulos[dimensao].lower()}",
                      prefixo="R$ " if monetario else "", sufixo=" bi" if monetario else "%",
                      escala=1e-9 if monetario else 1.0,
                      casas=1 if chave in ("carteira", "crescimento_aa", "participacao") else 2,
                      compacto=False, altura=340, zero=chave == "crescimento_aa", tracejar=dimensao != "Grupos prudenciais")
        _mostrar(fig, "porte_explorar_principal", unidade="R$ bi" if monetario else "%", registrar=registrar)
    lacunas = _lacunas(filtros)
    if lacunas:
        st.caption(f"Linhas interrompidas em {', '.join(lacunas)}: publicação incompleta do BCB.")
    _risco_crescimento(leitura, A.series_total(escopo), mes, registrar=registrar)
    abas = {"Posição por série": leitura, **A.para_planilha(series, tuple(A.METRICAS))}
    return abas, {"Dimensão": rotulos[dimensao], "Indicador do gráfico": escolha}


def _risco_crescimento(leitura: pd.DataFrame, total: Dict[str, pd.DataFrame], mes: pd.Timestamp,
                       registrar=None) -> None:
    validos = leitura.dropna(subset=["Carteira 12m (%)", "Inadimplência (%)"])
    if validos.empty:
        st.info("A comparação entre risco e crescimento exige saldo no mesmo mês do ano anterior.")
        return
    bolhas = go.Figure()
    maior = validos["Carteira (R$ bi)"].max()
    rotular = len(validos) <= 8 and max(map(len, validos.index)) <= 24
    for posicao, (nome, linha) in enumerate(leitura.iterrows()):
        if nome not in validos.index:
            continue
        carteira = linha["Carteira (R$ bi)"]
        bolhas.add_trace(go.Scatter(
            x=[linha["Carteira 12m (%)"]], y=[linha["Inadimplência (%)"]],
            meta={"carteira_bi": float(carteira)},
            mode="markers+text" if rotular else "markers", name=str(nome),
            text=[str(nome)] if rotular else None, textposition="top center",
            textfont={"size": 11, "color": "#4A5763"},
            marker={"size": 10 + 38 * (carteira / maior) ** 0.5 if maior > 0 else 10,
                    "color": _cor(nome, posicao), "opacity": 0.8, "line": {"width": 2, "color": "#FFFFFF"}},
            hovertemplate=(f"<b>{escape(str(nome))}</b><br>Crescimento em 12 meses: %{{x:,.1f}}%"
                           f"<br>Inadimplência: %{{y:,.2f}}%<br>Carteira: {_reais(carteira * 1e9)}<extra></extra>"),
        ))
    aplicar_estilo(bolhas, title=f"Risco e crescimento em {formatar_competencia(mes)}",
                   y_title="Inadimplência (%)", height=340, legenda=False)
    bolhas.update_layout(meta={
        **bolhas.layout.meta, "tipo_grafico": "bubble",
        "subtitulo": "Crescimento em 12 meses (X) · Inadimplência (Y) · Carteira em R$ bi (área)",
        "source": "Fonte: Banco Central do Brasil · SCR.data",
    })
    bolhas.update_xaxes(title_text="Crescimento da carteira em 12 meses (%)", tickmode="auto", tickvals=None,
                        ticktext=None, tickformat=",.2~f", ticksuffix="%", zeroline=True,
                        zerolinecolor="#C9D1D8")
    bolhas.update_yaxes(ticksuffix="%", gridcolor="#EEF1F4")
    bolhas.update_layout(hovermode="closest", title_text=None,
                         margin={"t": 8, "l": 56, "r": 16, "b": 44, "autoexpand": True})
    crescimento = total["crescimento_aa"]["Total"].get(mes)
    inadimplencia = total["inadimplencia"]["Total"].get(mes)
    referencia = {"dash": "dot", "color": "#8794A0", "width": 1}
    if pd.notna(crescimento):
        bolhas.add_vline(x=crescimento, line=referencia)
    if pd.notna(inadimplencia):
        bolhas.add_hline(y=inadimplencia, line=referencia)
    _mostrar(bolhas, "porte_explorar_bolhas", registrar=registrar)
    st.caption(f"O tamanho da bolha indica a carteira. As linhas pontilhadas marcam o total do recorte: "
               f"{_pct(crescimento, 1, sinal=True)} de crescimento e {_pct(inadimplencia)} de inadimplência.")


# =============================================================================
# MATRIZ
# =============================================================================


def _matriz(escopo: pd.DataFrame, filtros: Dict, registrar=None) -> tuple[dict, dict, Optional[pd.Timestamp]]:
    from matplotlib.colors import LinearSegmentedColormap

    metricas = {"Inadimplência (%)": "inadimplencia", "Ativo problemático (%)": "ativo_problematico",
                "Carteira (R$ bi)": "carteira", "Crescimento em 12 meses (%)": "crescimento_aa"}
    opcoes = A.segmentos_dos_grupos(filtros["grupos"])
    with st.container(horizontal=True, vertical_alignment="bottom", key="porte_matriz_controles"):
        escolha = st.selectbox("Indicador da matriz", tuple(metricas), key="porte_matriz_metrica", width=240)
        segmentos = st.pills("Segmentos", opcoes, selection_mode="multi", default=opcoes,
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
    escala = LinearSegmentedColormap.from_list("carteira", ["#F7F9FB", "#A9C4DB"])
    for cliente in A.TOMADORES[filtros["tomador"]]:
        rotulo = "Pessoa física, por faixa de renda" if cliente == "PF" else "Pessoa jurídica, por porte"
        st.html(f'<h4 class="porte-subtitulo">{rotulo} · {formatar_competencia(mes)}</h4>')
        if not (no_periodo & recorte["cliente"].eq(cliente) & recorte["mes"].eq(mes)).any():
            st.caption("Sem observações nesta competência e seleção.")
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
        estilo = (estilo.map(lambda v: "color:#8794A0" if pd.isna(v) else "")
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
            quadro = _historico_celula(recorte, cliente, produto, coluna, escolha, chave, filtros, registrar)
            abas[f"Histórico {cliente}"] = quadro.T
            contexto[f"Célula {cliente}"] = f"{produto} / {coluna}"
    st.caption("Selecione uma célula para ver o histórico. A cor compara os valores dentro de cada tabela; "
               "N/D indica ausência de dado ou de base para o cálculo.")
    return abas, contexto, mes


def _historico_celula(dados: pd.DataFrame, cliente: str, linha: str, coluna: str,
                      rotulo_metrica: str, chave: str, filtros: Dict, registrar=None) -> pd.DataFrame:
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
        fig = _figura(quadro, titulo=titulo, prefixo="R$ " if monetario else "",
                      sufixo=" bi" if monetario else "%", casas=1 if monetario else 2,
                      compacto=False, altura=300)
        _mostrar(fig, f"porte_hist_{cliente}", registrar=registrar)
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


def render_credito_porte(get_cache_manager=None, *, export_slot=None,
                         registrar_figura: Optional[Callable[[go.Figure], None]] = None) -> None:
    """Desenha a subaba. ``export_slot`` recebe o botão de Excel (o popover Exportar da
    página); ``registrar_figura`` leva os gráficos para o PPTX da página."""
    dados, metadata = _carregar(get_cache_manager)
    if dados is None:
        st.warning("A base mensal de crédito por porte está indisponível. Tente novamente após a próxima publicação.")
        if st.query_params.get("debug") == "1":
            st.code(".venv/bin/python tools/update_caches_cli.py --tipo scr_segmento --modo overwrite", language="bash")
            st.caption(metadata.get("mensagem") or "Cache indisponível.")
        return
    _render_consulta(dados, metadata, export_slot, registrar_figura)


def _render_consulta(dados: pd.DataFrame, metadata: Mapping, export_slot=None, registrar=None) -> None:
    st.html(Path(__file__).with_suffix(".css"))
    with st.container(key="porte_pagina"):
        incompletos = metadata.get("meses_incompletos") or {}
        excluidos = sorted(pd.Timestamp(mes + "-01") for mes in incompletos)
        lista = ", ".join(f"{formatar_competencia(pd.Timestamp(mes + '-01'))} ({', '.join(segs)})"
                          for mes, segs in sorted(incompletos.items()))
        detalhe = f"Publicações incompletas por segmento: {lista}." if lista else ""
        cobertura = f"SCR.data · mensal até {formatar_competencia(dados['mes'].max())}"
        if excluidos:
            cobertura += " · " + ("1 mês excluído" if len(excluidos) == 1 else f"{len(excluidos)} meses excluídos")
        with st.container(horizontal=True, vertical_alignment="center", key="porte_navegar"):
            visao = st.radio("Visão", VISOES, horizontal=True, key="porte_aba",
                             label_visibility="collapsed", width="content")
            st.caption(cobertura, help=detalhe or None, width="content")
        filtros = _filtros(dados)
        filtros["excluidos"] = excluidos
        grupos = filtros["grupos"]
        segmentos = A.segmentos_dos_grupos(grupos)
        filtros["sobrepostos"] = sum(len(membros) for _, membros in grupos) > len(segmentos)
        if filtros["inicio"] > filtros["fim"]:
            st.warning("A competência final deve ser igual ou posterior à inicial. Ajuste o intervalo.")
            return
        if not segmentos:
            st.info("Escolha pelo menos um segmento em Filtros.")
            return
        escopo = A.filtrar_escopo(dados, tomador=filtros["tomador"], produtos=filtros["produtos"],
                                   portes=filtros["portes"], segmentos=segmentos)
        no_periodo = escopo["mes"].between(filtros["inicio"], filtros["fim"]) & escopo["carteira_ativa"].notna()
        mes = escopo.loc[no_periodo, "mes"].max()
        if pd.isna(mes):
            st.info("Sem observações para essa combinação. Ajuste a janela, o produto ou a faixa em Filtros.")
            return
        contexto_visao = {}
        if visao == "Segmentos":
            abas = _visao_segmentos(escopo, filtros, mes, registrar)
        elif visao == "Produtos e faixas":
            abas, contexto_visao = _explorar(escopo, filtros, mes, registrar)
        else:
            abas, contexto_visao, mes = _matriz(escopo, filtros, registrar)

        with st.expander("Metodologia", icon=":material/menu_book:"):
            st.markdown(FONTE)
            st.write(f"{dados['mes'].nunique()} competências válidas entre "
                     f"{formatar_competencia(dados['mes'].min())} e {formatar_competencia(dados['mes'].max())}.")
            if lista:
                st.write(detalhe + " Esses meses ficam em branco. Uma variação depende de dados nas duas competências.")
            st.markdown(f"[Consultar o SCR.data no Banco Central]({URL_FONTE})")
        if abas:
            contexto = {
                "Visão": visao, "Tomador": filtros["tomador"], "De": formatar_competencia(filtros["inicio"]),
                "Até": formatar_competencia(filtros["fim"]), "Posição": formatar_competencia(mes),
                "Produtos": ", ".join(map(A.rotulo_produto, filtros["produtos"])) or "Todos",
                "Faixas ou portes": ", ".join(map(A.rotulo_faixa, filtros["portes"])) or "Todas",
                "Grupos prudenciais": " / ".join(f"{nome} ({', '.join(membros)})" for nome, membros in grupos),
                "Participação por grupo": "Carteira do grupo dividida pela soma das carteiras dos grupos. "
                                          "Segmentos em mais de um grupo entram em cada grupo.",
                **contexto_visao, "Fonte": URL_FONTE, "Publicação da base": metadata.get("publication_id", ""),
                "Meses excluídos": lista or "Nenhum", "Critérios": FONTE,
                "Unidades": "Séries monetárias em R$ correntes. Posição por série em R$ bi, % e p.p. "
                            "Na matriz e no histórico da célula vale a unidade do indicador selecionado.",
                "Células em branco": "Dado ou referência indisponível. Zero corresponde a um valor observado.",
            }
            slug = {"Segmentos": "segmentos", "Produtos e faixas": "produtos", "Matriz": "matriz"}[visao]
            destino = export_slot if export_slot is not None else st.container(key="porte_baixar")
            with destino:
                st.download_button(
                    "Crédito por porte em Excel", data=lambda: _planilha(abas, contexto),
                    help="O recorte exibido, com a metodologia numa aba própria",
                    file_name=f"credito_por_porte_{slug}_{mes:%Y-%m}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    icon=":material/download:", on_click="ignore", key=f"porte_export_{visao}",
                    width="stretch",
                )
