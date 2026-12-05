"""Crédito por Porte (S1–S5): o painel "Credit by Bank Size" do IBBA Hub.

Mesma fonte (SCR.data no leiaute planilha, com a coluna ``sr``), mesmo grão e
as mesmas três abas: Visão geral, Explorar e Matriz. Os filtros valem para
as três. Os meses que chegam incompletos do BCB ficam fora da base e são
avisados no topo, em vez de aparecerem como queda da carteira.
"""

from __future__ import annotations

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
PLOTLY_CONFIG = {"displayModeBar": "hover", "displaylogo": False, "responsive": True}
MAXIMO_GRUPOS = 5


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
        "tomador": tomador, "produtos": produtos, "portes": portes,
        "grupos": grupos or A.AGRUPAMENTOS_PRONTOS["S1–S5 separados"],
        "inicio": pd.Timestamp(inicio), "fim": pd.Timestamp(fim),
    }


# =============================================================================
# GRÁFICOS
# =============================================================================


def _figura_linhas(quadro: pd.DataFrame, *, titulo: str, eixo: str, sufixo: str = "",
                   casas: int = 1, escala: float = 1.0, altura: int = 380) -> go.Figure:
    fig = go.Figure()
    for posicao, coluna in enumerate(quadro.columns):
        serie = quadro[coluna] * escala
        fig.add_trace(go.Scatter(
            x=serie.index, y=serie.values, name=str(coluna), mode="lines",
            line={"color": cor_de_linha(posicao), "width": 2.4, "dash": tracejado_de_linha(posicao)},
            hovertemplate=f"%{{y:,.{casas}f}}{sufixo}<extra>{coluna}</extra>",
        ))
    return aplicar_estilo(fig, title=titulo, y_title=eixo, height=altura, compacto=True)


def _figura_area(quadro: pd.DataFrame, *, titulo: str, eixo: str, escala: float, altura: int = 380) -> go.Figure:
    # Na área empilhada um mês ausente vira zero e desenha um vale até o eixo;
    # aqui a área liga os meses vizinhos, e as linhas mostram a lacuna.
    quadro = quadro.dropna(how="all")
    fig = go.Figure()
    for posicao, coluna in enumerate(quadro.columns):
        cor = cor_de_preenchimento(posicao)
        fig.add_trace(go.Scatter(
            x=quadro.index, y=quadro[coluna] * escala, name=str(coluna), mode="lines",
            stackgroup="carteira", line={"width": 0.6, "color": cor}, fillcolor=cor,
            hovertemplate="%{y:,.1f}<extra>" + str(coluna) + "</extra>",
        ))
    return aplicar_estilo(fig, title=titulo, y_title=eixo, height=altura, compacto=True)


def _figura_barras(quadro: pd.DataFrame, *, titulo: str, eixo: str, escala: float,
                   empilhar: bool = False, altura: int = 380) -> go.Figure:
    fig = go.Figure()
    for posicao, coluna in enumerate(quadro.columns):
        fig.add_trace(go.Bar(
            x=quadro.index, y=quadro[coluna] * escala, name=str(coluna),
            marker_color=cor_de_preenchimento(posicao),
            hovertemplate="%{y:,.1f}<extra>" + str(coluna) + "</extra>",
        ))
    fig.update_layout(barmode="relative" if empilhar else "group", bargap=0.25)
    return aplicar_estilo(fig, title=titulo, y_title=eixo, height=altura, compacto=True)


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


def _painel(total: Dict[str, pd.DataFrame], filtros: Dict) -> None:
    st.markdown("##### Panorama — escopo filtrado")
    recorte = A.recortar_periodo(total, filtros["inicio"], filtros["fim"])
    mes = A.ultimo_mes_valido(recorte["carteira"])
    if mes is None:
        st.info("Sem dados no recorte.")
        return
    serie = {chave: quadro["Total"] for chave, quadro in total.items()}
    anterior = mes - pd.DateOffset(months=1)

    def valor(chave, data=mes):
        return serie[chave].get(data)

    def faisca(chave):
        return recorte[chave]["Total"].dropna().round(4).tolist()

    cartoes = st.columns(5)
    cartoes[0].metric(f"Carteira · {formatar_competencia(mes)}", _reais(valor("carteira")),
                      chart_data=faisca("carteira"), border=True)
    for coluna, chave, rotulo in ((cartoes[1], "inadimplencia", "Inadimplência"),
                                  (cartoes[2], "ativo_problematico", "Ativo problemático")):
        delta = (valor(chave) or float("nan")) - (valor(chave, anterior) or float("nan"))
        coluna.metric(rotulo, _pct(valor(chave)), f"{_pp(delta)} m/m" if pd.notna(delta) else None,
                      delta_color="inverse", chart_data=faisca(chave), border=True)
    cartoes[3].metric(f"Adição no mês · vs {formatar_competencia(anterior)}",
                      _reais(valor("adicao_mes"), sinal=True),
                      chart_data=faisca("adicao_mes"), border=True)
    cartoes[4].metric(f"Crescimento a/a · vs {formatar_competencia(mes - pd.DateOffset(months=12))}",
                      _pct(valor("crescimento_aa"), 1, sinal=True),
                      chart_data=faisca("crescimento_aa"), border=True)


def _visao_geral(escopo: pd.DataFrame, filtros: Dict) -> Dict[str, pd.DataFrame]:
    grupos = filtros["grupos"]
    total = A.series_total(escopo)
    _painel(total, filtros)

    st.markdown("##### Os segmentos em perspectiva")
    st.caption("As séries seguem os grupos prudenciais definidos nos filtros.")
    series = A.recortar_periodo(A.series_por_grupo(escopo, grupos), filtros["inicio"], filtros["fim"])
    escopo_txt = _rotulo_escopo(filtros)
    col1, col2 = st.columns(2)
    with col1:
        _mostrar(_figura_area(series["carteira"], titulo=f"Carteira — área empilhada<br><sup>{escopo_txt}</sup>",
                              eixo="R$ bi", escala=1e-9), "porte_vg_area")
    with col2:
        _mostrar(_figura_linhas(series["participacao"],
                                titulo="Participação na carteira (%)<br><sup>peso de cada grupo no total dos grupos</sup>",
                                eixo="%", sufixo="%"), "porte_vg_part")
    col3, col4 = st.columns(2)
    with col3:
        _mostrar(_figura_linhas(series["inadimplencia"],
                                titulo="Inadimplência (%)<br><sup>carteira inadimplida ÷ carteira do grupo</sup>",
                                eixo="%", sufixo="%", casas=2), "porte_vg_inad")
    with col4:
        _mostrar(_figura_barras(series["adicao_12m"],
                                titulo="Adição de carteira — janela de 12 meses<br><sup>Δ carteira contra o mesmo mês do ano anterior</sup>",
                                eixo="R$ bi", escala=1e-9), "porte_vg_adicao")

    mes = A.ultimo_mes_valido(series["carteira"])
    if mes is not None:
        st.markdown(f"##### Destaques do mês — {formatar_competencia(mes)}, por produto, escopo filtrado (12 meses)")
        destaques = A.destaques_por_produto(escopo, mes)
        colunas = st.columns(3)
        blocos = (
            ("Maior crescimento a/a", destaques["crescimento_aa"], lambda v: _pct(v, 1, sinal=True)),
            ("Maior piora da inadimplência em 12 meses", destaques["piora_inadimplencia"], _pp),
            ("Maior adição de carteira em 12 meses", destaques["adicao_12m"], lambda v: _reais(v, sinal=True)),
        )
        for coluna, (titulo, valores, formato) in zip(colunas, blocos):
            with coluna.container(border=True):
                st.markdown(f"**{titulo}**")
                if valores.empty:
                    st.caption("Sem dados.")
                for posicao, (nome, valor) in enumerate(valores.items(), start=1):
                    st.markdown(f"{posicao}. {nome} — **{formato(valor)}**")
    return series


def _explorar(escopo: pd.DataFrame, filtros: Dict) -> Dict[str, pd.DataFrame]:
    st.markdown("##### Monte sua análise")
    col_dim, col_met, col_emp = st.columns([1.2, 2.2, 0.6], vertical_alignment="bottom")
    dimensao = col_dim.segmented_control(
        "Dimensão", tuple(A.DIMENSOES), default="Grupos prudenciais", key="porte_dimensao",
    ) or "Grupos prudenciais"
    metricas = {
        "Carteira": "carteira", "Inadimplência %": "inadimplencia",
        "Ativo problemático %": "ativo_problematico", "Adição R$": "adicao_mes", "Crescimento %": "crescimento_aa",
    }
    escolha = col_met.segmented_control("Métrica", tuple(metricas), default="Carteira", key="porte_metrica") or "Carteira"
    chave = metricas[escolha]
    pode_empilhar = chave in {"carteira", "adicao_mes"}
    empilhar = col_emp.toggle("Empilhar", key="porte_empilhar", disabled=not pode_empilhar) and pode_empilhar

    series = A.recortar_periodo(
        A.series_por_dimensao(escopo, dimensao, filtros["grupos"]), filtros["inicio"], filtros["fim"],
    )
    quadro = series[chave].dropna(axis=1, how="all")
    titulo = f"{escolha} por {dimensao.lower()}<br><sup>{_rotulo_escopo(filtros)} · métricas recalculadas sobre o agrupamento</sup>"
    if chave == "carteira":
        fig = (_figura_area(quadro, titulo=titulo, eixo="R$ bi", escala=1e-9) if empilhar
               else _figura_linhas(quadro, titulo=titulo, eixo="R$ bi", escala=1e-9))
    elif chave == "adicao_mes":
        fig = _figura_barras(quadro, titulo=titulo, eixo="R$ bi", escala=1e-9, empilhar=empilhar)
    else:
        fig = _figura_linhas(quadro, titulo=titulo, eixo="%", sufixo="%", casas=2)
    _mostrar(fig, "porte_explorar_principal")

    mes = A.ultimo_mes_valido(series["carteira"])
    if mes is None:
        return series
    st.markdown(f"##### Risco × crescimento — onde cada série está em {formatar_competencia(mes)}")
    leitura = A.leitura_por_serie(series, mes).dropna(subset=[A.METRICAS["carteira"]])
    bolhas = go.Figure()
    maior = leitura[A.METRICAS["carteira"]].max() or 1
    for posicao, (nome, linha) in enumerate(leitura.iterrows()):
        bolhas.add_trace(go.Scatter(
            x=[linha[A.METRICAS["crescimento_aa"]]], y=[linha[A.METRICAS["inadimplencia"]]],
            mode="markers+text", name=str(nome), text=[str(nome)], textposition="top center",
            marker={"size": 14 + 46 * (linha[A.METRICAS["carteira"]] / maior) ** 0.5,
                    "color": cor_de_linha(posicao), "opacity": 0.75, "line": {"width": 1, "color": "#FFFFFF"}},
            hovertemplate=(f"<b>{nome}</b><br>Crescimento a/a: %{{x:,.1f}}%<br>Inadimplência: %{{y:,.2f}}%"
                           f"<br>Carteira: {_reais(linha[A.METRICAS['carteira']])}<extra></extra>"),
        ))
    aplicar_estilo(bolhas, title="Inadimplência × crescimento a/a<br><sup>bolha = carteira</sup>",
                   y_title="Inadimplência (%)", height=420, legenda=False)
    bolhas.update_xaxes(title_text="Crescimento a/a da carteira (%)", tickformat=",.0f", zeroline=True)
    bolhas.update_layout(hovermode="closest")
    _mostrar(bolhas, "porte_explorar_bolhas")

    st.markdown("##### Última leitura por série · clique no cabeçalho para ordenar")
    tabela = leitura.copy()
    for coluna in (A.METRICAS["carteira"], A.METRICAS["adicao_mes"], A.METRICAS["adicao_12m"]):
        tabela[coluna] = tabela[coluna] / 1e9
    st.dataframe(
        tabela,
        width="stretch",
        column_config={
            A.METRICAS["carteira"]: st.column_config.NumberColumn("Carteira (R$ bi)", format="%.1f"),
            A.METRICAS["participacao"]: st.column_config.NumberColumn(format="%.1f%%"),
            A.METRICAS["inadimplencia"]: st.column_config.NumberColumn(format="%.2f%%"),
            A.METRICAS["ativo_problematico"]: st.column_config.NumberColumn(format="%.2f%%"),
            A.METRICAS["adicao_mes"]: st.column_config.NumberColumn("Adição no mês (R$ bi)", format="%.1f"),
            A.METRICAS["adicao_12m"]: st.column_config.NumberColumn("Adição em 12 meses (R$ bi)", format="%.1f"),
            A.METRICAS["crescimento_aa"]: st.column_config.NumberColumn(format="%.1f%%"),
        },
    )
    return series


def _matriz(dados_tomador: pd.DataFrame, filtros: Dict) -> Dict[str, pd.DataFrame]:
    st.markdown("##### Produto × faixa de renda ou porte · selecione uma célula para abrir o histórico")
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
        st.markdown(f"**{rotulo} — {escolha}** · {formatar_competencia(mes)}, segmentos: {'+'.join(segmentos)}")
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
        evento = st.dataframe(
            estilo, width="stretch", on_select="rerun", selection_mode="single-cell",
            key=f"porte_matriz_{cliente}_{chave}",
        )
        celulas = getattr(getattr(evento, "selection", None), "cells", None) or []
        if celulas:
            linha, coluna = celulas[0]
            linha = tabela.index[linha] if isinstance(linha, int) else linha
            _historico_celula(recorte, cliente, str(linha), str(coluna), escolha, chave)
    st.caption("“·” = sem dados no escopo. “Indisponível” = sem marcação de renda ou porte na fonte do BCB. "
               "A escala de cor exclui a linha e a coluna Total.")
    return tabelas


def _historico_celula(dados: pd.DataFrame, cliente: str, linha: str, coluna: str,
                      rotulo_metrica: str, chave: str) -> None:
    produtos = A.PRODUTOS_PF if cliente == "PF" else A.PRODUTOS_PJ
    faixas = A.FAIXAS_PF if cliente == "PF" else A.PORTES_PJ
    produto = next((p for p in produtos if A.rotulo_produto(p) == linha), None)
    faixa = next((f for f in faixas if A.rotulo_faixa(f) == coluna), None)
    series = A.historico_celula(dados, cliente=cliente, produto=produto, faixa=faixa)
    quadro = series[chave].rename(columns={"Total": f"{linha} · {coluna}"})
    if chave == "carteira":
        fig = _figura_linhas(quadro, titulo=f"Histórico — {linha} · {coluna}", eixo="R$ bi", escala=1e-9)
    else:
        fig = _figura_linhas(quadro, titulo=f"Histórico — {linha} · {coluna} ({rotulo_metrica})",
                             eixo="%", sufixo="%", casas=2)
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
    st.caption(
        f"Carteira de crédito do SFN por segmento prudencial (S1–S5), produto e faixa de renda ou porte · "
        f"dados até **{formatar_competencia(ultimo)}** · {dados['mes'].nunique()} meses"
    )
    incompletos = metadata.get("meses_incompletos") or {}
    if incompletos:
        lista = ", ".join(
            f"{formatar_competencia(pd.Timestamp(mes + '-01'))} (sem {', '.join(segs)})"
            for mes, segs in sorted(incompletos.items())
        )
        st.info(
            f"O BCB publicou meses incompletos no SCR.data: {lista}. Eles ficam fora da base até a "
            "republicação, para não aparecerem como queda da carteira.",
            icon=":material/info:",
        )

    filtros = _filtros(dados)
    segmentos = A.segmentos_dos_grupos(filtros["grupos"])
    dados_tomador = A.filtrar_escopo(dados, tomador=filtros["tomador"], produtos=filtros["produtos"],
                                     portes=filtros["portes"])
    escopo = dados_tomador[dados_tomador["sr"].isin(segmentos)]

    aba = st.segmented_control("Aba", ABAS, default=ABAS[0], key="porte_aba",
                               label_visibility="collapsed") or ABAS[0]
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
