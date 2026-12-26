"""Página Streamlit do mercado de crédito agregado (SGS/BCB).

A largura do card acompanha o que ele desenha. Barra empilhada ocupa a linha
inteira, porque a fatia precisa de altura para caber o rótulo. Gráfico de
linhas próximas — inadimplência, taxas, situação das famílias — vai a dois por
linha: esticado pela tela toda, o gráfico perde sensibilidade vertical e as
séries se colam. O nome de cada série continua na ponta da linha nos dois casos.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from contextvars import ContextVar
from html import escape
from hashlib import sha256
import json

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from utils.header_navigation import rotulo_menu

from utils.concessoes_ajustadas_bc import MODALIDADES_SGS, concessoes_das_tabelas

from utils.sgs_credit_analytics import (
    TAMANHO_ROTULO_BARRA_PX,
    _valid_trace_dates,
    bar_line_figure,
    defasagem_mensal,
    fator_12m,
    coverage_ratio,
    derive_credit_totals,
    formatar_competencia,
    line_figure,
    real_yoy,
    shares,
    stacked_figure,
    sum_columns,
    to_wide,
    correlacao_por_defasagem,
    ipca_12m,
    melhor_defasagem,
    yoy_pp,
)
from tabs.comentario_credito import render_comentario
from utils.sgs_credit_registry import SGS_SERIES
from utils.tc_design import css_datas_grafico
from utils.ui_help import render_module_help
from utils.credito_bc_glossario import (
    SGS_ROWS, SGS_READING, SCR_SECTIONS, SCR_SOURCES,
    secoes_glossario_deck, texto_criterios,
)


TITLE = "Estatísticas Crédito BC"
SUBTITLE = "Estatísticas do Banco Central · SGS, SCR.data e Mercado Imobiliário"
MAIN_SECTIONS = (
    "Concessões",
    "Crédito SFN",
    "Tabela Mensal",
    "Situação dos Agentes",
    "Inadimplência e Provisionamento",
    "Taxas de Juros e Spread",
    "Liquidez e solvência",
    "Mercado Imobiliário",
    "Glossário",
)
CREDIT_SUBSECTIONS = (
    "Estoque de Crédito Total",
    "Por Tomador",
    "Por Produto",
    "Consignado",
    "Por Tipo de Empresa",
    "Por Controle",
    "Por Porte (S1–S5)",
    "Ciclo macro",
)
# Vem do SCR.data no leiaute planilha, com calendário e controles próprios.
SUBSECAO_PORTE = "Por Porte (S1–S5)"
NPL_SUBSECTIONS = (
    "Pré Inad e Inad",
    "Cobertura e Provisionamento",
    "Inad por Faixa de Renda",
)

PLOTLY_CONFIG = {"displayModeBar": "hover", "displaylogo": False, "responsive": True}
_EXPORT_FIGURES: ContextVar[list[go.Figure] | None] = ContextVar(
    "sgs_credit_export_figures", default=None
)
# Em modo silencioso as funções de render montam as figuras e não desenham
# nada. É como o deck completo reúne as cinco abas de Crédito SFN sem que o
# usuário precise abrir uma por uma.
_SILENCIOSO: ContextVar[bool] = ContextVar("sgs_credit_silencioso", default=False)

# Ordem das abas no deck completo: a mesma da tela, área por área e submenu
# por submenu. A chave é a do comentário em data/comentarios_credito_bc.json.
SECOES_DECK = (
    ("Concessões", "concessoes", "_render_concessoes"),
    ("Crédito SFN · Estoque de Crédito Total", "credito_estoque", "_render_credit_stock"),
    ("Crédito SFN · Por Tomador", "credito_tomador", "_render_credit_borrower"),
    ("Crédito SFN · Por Produto", "credito_produto", "_render_credit_product"),
    ("Crédito SFN · Consignado", "credito_consignado", "_render_credit_consignado"),
    ("Crédito SFN · Por Tipo de Empresa", "credito_empresa", "_render_credit_company"),
    ("Crédito SFN · Por Controle", "credito_controle", "_render_credit_control"),
    ("Crédito SFN · Ciclo macro", "credito_ciclo", "_render_credit_ciclo"),
    ("Situação dos Agentes", "situacao", "_render_situation"),
    ("Inadimplência · Pré-inadimplência e inadimplência", "npl_pre_inad", "_render_npl_pre"),
    ("Inadimplência · Cobertura e provisionamento", "npl_cobertura", "_render_npl_cobertura"),
    ("Inadimplência · Inadimplência por faixa de renda", "npl_faixa_renda", None),
    ("Taxas de Juros e Spread", "taxas", "_render_rates"),
    ("Liquidez e solvência", "liquidez_solvencia", "_render_liquidez_solvencia"),
)
SECOES_CREDITO_DECK = tuple(
    (titulo.split(" · ")[-1], chave)
    for titulo, chave, _ in SECOES_DECK
    if titulo.startswith("Crédito SFN")
)


def _available(wide: pd.DataFrame, aliases: Sequence[str]) -> bool:
    return bool(set(aliases).intersection(wide.columns))


def _competencia_do_card(fig: go.Figure) -> pd.Timestamp | None:
    """Última competência com dado efetivamente desenhado neste card."""
    datas = _valid_trace_dates(fig)
    return max(datas) if datas else None


# O título do card vai numa caixa de uma linha, sem as margens que o Streamlit
# põe num heading: com elas o bloco do título ficava mais alto que o botão "i"
# ao lado e os dois nunca alinhavam, por mais que a coluna centralizasse.
_ESTILO_SECAO = """
<style>
div[data-testid="stMarkdownContainer"] h4 { font-size: 1.42rem; }
div[data-testid="stMarkdownContainer"] h5 { font-size: 1.18rem; }
div[data-testid="stMarkdownContainer"] .titulo-card {
  margin: 0;
  padding: 0;
  font-size: 1.18rem;
  font-weight: 600;
  line-height: 1.35;
  color: #1A1715;
}
</style>
"""


def _chart(fig: go.Figure, key: str) -> None:
    if _SILENCIOSO.get():
        colecionador = _EXPORT_FIGURES.get()
        if colecionador is not None and fig.data:
            fig.update_layout(meta={**(fig.layout.meta or {}), "chart_key": key})
            colecionador.append(fig)
        return
    meta = fig.layout.meta if isinstance(fig.layout.meta, dict) else {}
    raw_title = meta.get("chart_title") or getattr(fig.layout.title, "text", None)
    title = (
        raw_title.strip()
        if isinstance(raw_title, str)
        and raw_title.strip()
        and raw_title.strip().lower() != "undefined"
        else "Gráfico"
    )
    source_aliases = meta.get("source_aliases", [])
    title_column, info_column = st.columns(
        [0.955, 0.045], vertical_alignment="center"
    )
    with title_column:
        st.markdown(
            f"<div class='titulo-card'>{escape(title)}</div>",
            unsafe_allow_html=True,
        )
    with info_column:
        with st.popover("i", help="Séries do BCB usadas neste gráfico"):
            if meta.get("source_provider") == "Olinda/MercadoImobiliario":
                from utils.mercado_imobiliario import METHODOLOGY_URL
                st.markdown("**BCB · Olinda/MercadoImobiliario**")
                st.caption(meta.get("source_note") or "Valor mensal publicado pelo BCB.")
                st.markdown(f"[Metodologia do BCB]({METHODOLOGY_URL})")
                st.caption("Códigos das séries utilizadas:")
                st.code("\n".join(meta.get("source_codes", [])), language=None)
            else:
                if meta.get("source_provider") == "BC/TabelasCredito":
                    st.markdown(meta["source_footer"])
                    st.caption(meta["source_note"])
                    st.markdown("**Séries correspondentes no SGS**")
                else:
                    st.markdown("**Séries BCB/SGS**")
                if source_aliases:
                    for alias in source_aliases:
                        spec = SGS_SERIES[alias]
                        name = spec.official_name
                        if spec.metadata_url:
                            st.markdown(f"- **SGS {spec.code}**: [{name}]({spec.metadata_url})")
                        else:
                            st.markdown(f"- **{spec.label}**: {name}")
                        unit = {"brl_million": "R$ milhões", "pct": "%", "pct_month": "% ao mês", "pct_year": "% ao ano", "pp": "pontos percentuais", "months": "meses", "multiple": "vezes"}.get(spec.unit, spec.unit)
                        frequency = {"monthly": "mensal", "quarterly": "trimestral", "daily": "diária"}.get(spec.frequency, spec.frequency)
                        st.caption(f"Unidade: {unit} · Frequência da fonte: {frequency}.")
                        if spec.note:
                            st.caption(spec.note)
                else:
                    st.caption("Indicador derivado das séries exibidas no card.")
            if meta.get("source_footer") and meta.get("source_provider") != "BC/TabelasCredito":
                st.caption(f"Fonte: {meta['source_footer']}")
            st.caption("Consulte o conceito da série antes de cruzá-la com IFData ou SCR.data.")
    if not fig.data:
        st.info("Séries deste card ainda não estão disponíveis no cache.")
        return
    collector = _EXPORT_FIGURES.get()
    if collector is not None:
        collector.append(fig)
    # O tema Plotly do app converte ``title=None`` no texto literal
    # ``undefined``. Uma string vazia remove o título interno com segurança;
    # o título visível do card permanece no cabeçalho acima do gráfico.
    fig.update_layout(title_text="")
    if fig.layout.showlegend:
        # Na tela a legenda pode ocupar várias linhas. Preserve as margens do PPTX.
        fig = go.Figure(fig)
        fig.update_layout(margin_autoexpand=True, margin_b=8, xaxis_automargin=True,
                          legend=dict(yref="container", y=0, yanchor="bottom"))
    if fig.layout.xaxis.tickvals is not None and (css := css_datas_grafico(fig, key)):
        st.html(css)
    st.plotly_chart(fig, width="stretch", config=PLOTLY_CONFIG, key=key)
    # A competência real deste card, e não a do seletor: séries diferentes
    # fecham em meses diferentes e dois cards vizinhos podiam terminar em
    # jun/26 e jul/26 sem nada dizer isso.
    competencia = _competencia_do_card(fig)
    if competencia is not None:
        # A fonte fica no (i) do card; o rodapé diz só até quando vai a série.
        st.caption(f"Dados até {formatar_competencia(competencia)}")


def _leitura(
    chave: str, wide: pd.DataFrame, aliases: Sequence[str] | None = None
) -> None:
    """Card de leitura dos dados, com a competência do cache para conferência.

    ``aliases`` restringe a competência às séries que a página desenha. Sem
    isso, uma página cujas séries fecham antes do resto do cache — como
    comprometimento de renda — seria marcada como desatualizada sem estar.
    """
    if _SILENCIOSO.get():
        return
    quadro = wide
    if aliases:
        colunas = [alias for alias in aliases if alias in wide.columns]
        if colunas:
            quadro = wide[colunas].dropna(how="all")
    datas = pd.DatetimeIndex(quadro.index).dropna()
    base = datas.max().strftime("%Y-%m") if len(datas) else None
    render_comentario(chave, data_base_cache=base)


def _cards_em_grade(cards: Sequence[tuple[go.Figure, str]], colunas: int = 2) -> None:
    """Distribui cards em linhas de ``colunas``.

    Largura total é boa para barra empilhada, onde a fatia precisa de altura,
    e ruim para linhas próximas: esticado pela tela inteira, o gráfico perde
    sensibilidade vertical e as séries se colam. Os cards de inadimplência
    voltam a dois por linha, mantendo o nome de cada série na ponta da linha.
    """
    if _SILENCIOSO.get():
        for figura, chave in cards:
            _chart(figura, chave)
        return
    for inicio in range(0, len(cards), colunas):
        faixa = cards[inicio:inicio + colunas]
        grade = st.columns(colunas)
        for coluna, (figura, chave) in zip(grade, faixa):
            with coluna:
                _chart(figura, chave)


def _competencias_por_fonte(wide: pd.DataFrame) -> dict[str, pd.Timestamp]:
    """Última competência de cada bloco de séries do cache SGS."""
    resultado: dict[str, pd.Timestamp] = {}
    for rotulo, colunas in {
        "crédito, taxas e inadimplência": [
            c for c in wide.columns
            if c.startswith(("saldo_", "concessoes_", "taxa_", "spread_", "inad_", "pre_inad_", "provisao_"))
        ],
        "endividamento das famílias": [
            c for c in wide.columns
            if c.startswith(("comprometimento_", "endividamento_"))
        ],
    }.items():
        if not colunas:
            continue
        validos = wide[colunas].dropna(how="all")
        if not validos.empty:
            resultado[rotulo] = pd.Timestamp(validos.index[-1])
    return resultado


def _period_filter(wide: pd.DataFrame) -> pd.DataFrame:
    if wide.empty:
        return wide
    # CDI e Selic podem trazer o mês corrente antes das séries de crédito. A
    # janela acompanha a última competência fechada das séries analíticas.
    analytical_columns = [
        column for column in wide.columns if column not in {"cdi_aa", "selic_aa"}
    ]
    analytical = wide[analytical_columns].dropna(how="all") if analytical_columns else wide
    periods = pd.DatetimeIndex(analytical.index).dropna().sort_values().unique()
    if periods.empty:
        periods = pd.DatetimeIndex(wide.index).dropna().sort_values().unique()
    latest = pd.Timestamp(periods[-1])
    target_start = latest - pd.DateOffset(months=11)
    default_start_period = pd.Timestamp(
        periods[min(int(periods.searchsorted(target_start, side="left")), len(periods) - 1)]
    )
    start_options = [pd.Timestamp(period) for period in reversed(periods)]
    start_column, end_column = st.columns(2)
    with start_column:
        start = st.selectbox(
            "Período inicial",
            start_options,
            index=start_options.index(default_start_period),
            format_func=formatar_competencia,
            key="sgs_credit_period_start",
        )
    end_options: list[str | pd.Timestamp] = [
        "Mais recente",
        *[pd.Timestamp(period) for period in reversed(periods) if period >= start],
    ]
    stored_end = st.session_state.get("sgs_credit_period_end")
    if stored_end != "Mais recente" and stored_end not in end_options:
        st.session_state["sgs_credit_period_end"] = "Mais recente"
    with end_column:
        end = st.selectbox(
            "Período final",
            end_options,
            index=0,
            format_func=lambda value: value if isinstance(value, str) else formatar_competencia(value),
            key="sgs_credit_period_end",
            help=(
                "Mais recente usa a última competência fechada das séries de crédito. "
                "Cada card mostra no rodapé a competência que ele efetivamente alcança."
            ),
        )
    filtered = _filter_period_range(
        wide,
        pd.Timestamp(start),
        latest if end == "Mais recente" else pd.Timestamp(end),
    )
    return filtered


def _period_filter_silencioso(wide: pd.DataFrame) -> pd.DataFrame:
    """Mesma janela do seletor, sem desenhar o seletor de novo.

    O deck é montado antes das abas e não pode duplicar os controles.
    """
    if wide.empty:
        return wide
    analiticas = [c for c in wide.columns if c not in {"cdi_aa", "selic_aa"}]
    periodos = pd.DatetimeIndex(
        (wide[analiticas] if analiticas else wide).dropna(how="all").index
    ).dropna().sort_values().unique()
    if not len(periodos):
        return wide
    fim = pd.Timestamp(periodos[-1])
    guardado = st.session_state.get("sgs_credit_period_start")
    inicio = pd.Timestamp(guardado) if guardado is not None else pd.Timestamp(
        periodos[min(
            int(periodos.searchsorted(fim - pd.DateOffset(months=11), side="left")),
            len(periodos) - 1,
        )]
    )
    guardado_fim = st.session_state.get("sgs_credit_period_end")
    if guardado_fim is not None and not isinstance(guardado_fim, str):
        fim = pd.Timestamp(guardado_fim)
    return _filter_period_range(wide, inicio, fim)


class _HistoriaCompartilhada(pd.DataFrame):
    """História completa que viaja em ``attrs`` por referência.

    O pandas faz deepcopy de ``attrs`` a cada operação derivada, até em
    ``df[col]``. Quem lê a história não a altera: usa ``.copy()`` antes.
    """

    def __deepcopy__(self, memo=None):
        return self


def _filter_period_range(
    wide: pd.DataFrame,
    start: pd.Timestamp,
    end: pd.Timestamp | None,
) -> pd.DataFrame:
    """Recorta a exibição e mantém a história completa para cálculos defasados."""
    mask = wide.index >= start
    if end is not None:
        mask &= wide.index <= end
    filtered = wide.loc[mask].copy()
    filtered.attrs["full_history"] = wide.attrs.get("full_history", wide)
    return filtered


def _real_growth_frame(wide: pd.DataFrame, aliases: Sequence[str]) -> pd.DataFrame:
    history = wide.attrs.get("full_history", wide)
    if "ipca_mensal" not in history.columns:
        return pd.DataFrame(index=wide.index)
    inflacao = ipca_12m(history["ipca_mensal"])
    result = pd.DataFrame(index=history.index)
    for alias in aliases:
        if alias in history.columns:
            result[alias] = real_yoy(history[alias], ipca_12m_pct=inflacao)
        elif alias in wide.columns:
            result.loc[wide.index, alias] = real_yoy(wide[alias], ipca_12m_pct=inflacao)
    result.attrs["source_aliases"] = [
        *[alias for alias in aliases if alias in SGS_SERIES],
        "ipca_mensal",
    ]
    return result.reindex(wide.index)


def _yoy_pp_frame(wide: pd.DataFrame, aliases: Sequence[str]) -> pd.DataFrame:
    history = wide.attrs.get("full_history", wide)
    result = pd.DataFrame(index=history.index)
    for alias in aliases:
        if alias in history.columns:
            result[alias] = yoy_pp(history[alias])
    result.attrs["source_aliases"] = [alias for alias in aliases if alias in SGS_SERIES]
    return result.reindex(wide.index)


def _render_concessoes(wide: pd.DataFrame) -> None:
    _leitura("concessoes", wide)
    ajustadas, fonte = concessoes_das_tabelas(wide)
    por_tomador = line_figure(
        ajustadas, ["concessoes_sa_total", "concessoes_sa_pf", "concessoes_sa_pj"],
        title="Concessões ajustadas por tomador", y_title="R$ bi", compacto=True,
    )
    por_recurso = line_figure(
        ajustadas, ["concessoes_sa_livre", "concessoes_sa_direcionado"],
        title="Concessões ajustadas por origem dos recursos", y_title="R$ bi", compacto=True,
    )
    components = [
        "concessoes_sa_livre_pj",
        "concessoes_sa_direcionado_pj",
        "concessoes_sa_livre_pf",
        "concessoes_sa_direcionado_pf",
    ]
    por_abertura = stacked_figure(
        ajustadas, components, title="Concessões ajustadas por tomador e origem dos recursos",
        y_title="R$ bi", rotular_todos=True, tamanho_rotulo=TAMANHO_ROTULO_BARRA_PX,
    )
    for figura in (por_tomador, por_recurso, por_abertura):
        figura.update_layout(meta={**figura.layout.meta, **fonte})
    _cards_em_grade([(por_tomador, "sgs_concessoes_sa_tomador"), (por_recurso, "sgs_concessoes_sa_origem")])
    _chart(por_abertura, "sgs_concessoes_sa")

    produtos = wide.reindex(columns=MODALIDADES_SGS).dropna(how="all").div(1000)
    por_modalidade = line_figure(
        produtos, MODALIDADES_SGS, title="Concessões livres ajustadas por modalidade", y_title="R$ bi",
        labels=dict(zip(MODALIDADES_SGS, ("Capital de giro PJ", "Veículos PF", "Cartão à vista PF"))),
    )
    fonte_produtos = "BC · SGS 28169, 28170 e 28171"
    por_modalidade.update_layout(meta={
        **por_modalidade.layout.meta, "source": fonte_produtos, "source_footer": fonte_produtos,
        "preservar_lacunas": True,
    })
    _chart(por_modalidade, "sgs_concessoes_sa_modalidades")

    if not _SILENCIOSO.get():
        st.markdown("#### Concessões sem ajuste sazonal e prazos")
    cards = [
        ("Concessões PJ — recursos livres", "concessoes_livre_pj", "prazo_livre_pj"),
        ("Concessões PJ — recursos direcionados", "concessoes_direcionado_pj", "prazo_direcionado_pj"),
        ("Consignado total", "concessoes_livre_pf_consignado", "prazo_livre_pf_consignado"),
        ("Crédito pessoal não consignado", "concessoes_livre_pf_nao_consignado", "prazo_livre_pf_nao_consignado"),
        ("Veículos", "concessoes_livre_pf_veiculos", "prazo_livre_pf_veiculos"),
        ("Cartão de crédito", "concessoes_livre_pf_cartao", "prazo_livre_pf_cartao_parcelado"),
        ("Crédito imobiliário", "concessoes_direcionado_pf_imobiliario", "prazo_direcionado_pf_imobiliario"),
    ]
    for title, volume, term in cards:
        _chart(
            bar_line_figure(wide, bar_alias=volume, line_alias=term, title=title),
            f"sgs_concessoes_{volume}",
        )


def _peso_mercado_de_capitais(wide: pd.DataFrame) -> pd.DataFrame:
    """Títulos de dívida sobre o crédito ampliado: o papel do mercado de capitais no financiamento privado."""
    quadro = pd.DataFrame(index=wide.index)
    if {"credito_ampliado_empresas_titulos", "credito_ampliado_empresas"} <= set(wide.columns):
        quadro["titulos_empresas"] = (
            wide["credito_ampliado_empresas_titulos"] / wide["credito_ampliado_empresas"] * 100.0
        )
    partes = ["credito_ampliado_privado_titulos_privados", "credito_ampliado_privado_securitizados"]
    if {*partes, "credito_ampliado_privado"} <= set(wide.columns):
        quadro["titulos_privado"] = (
            (wide[partes[0]] + wide[partes[1]]) / wide["credito_ampliado_privado"] * 100.0
        )
    quadro = quadro.dropna(how="all")
    quadro.attrs["source_aliases"] = [
        "credito_ampliado_empresas_titulos", "credito_ampliado_empresas", *partes, "credito_ampliado_privado",
    ]
    return quadro


def _render_credit_stock(wide: pd.DataFrame) -> None:
    _leitura("credito_estoque", wide)
    expanded = [
        "credito_ampliado_emprestimos",
        "credito_ampliado_titulos",
        "credito_ampliado_divida_externa",
    ]
    _chart(
        stacked_figure(
            wide,
            expanded,
            title="Composição do saldo de crédito ampliado",
            y_title="R$ bi",
            scale=0.001,
            total=wide.get("credito_ampliado_total"),
        ),
        "sgs_credito_ampliado",
    )
    # Sem o governo geral: o crédito ampliado a empresas e famílias mostra o peso do mercado de capitais.
    privado = [
        "credito_ampliado_privado_emprestimos",
        "credito_ampliado_privado_titulos_privados",
        "credito_ampliado_privado_securitizados",
        "credito_ampliado_privado_divida_externa",
    ]
    if _available(wide, privado):
        _chart(
            stacked_figure(
                wide,
                privado,
                title="Crédito ampliado a empresas e famílias (sem governo)",
                y_title="R$ bi",
                scale=0.001,
                total=wide.get("credito_ampliado_privado"),
            ),
            "sgs_credito_ampliado_privado",
        )
    capitais = _peso_mercado_de_capitais(wide)
    if not capitais.empty:
        _chart(
            line_figure(
                capitais,
                list(capitais.columns),
                title="Peso dos títulos no crédito ampliado",
                y_title="% do crédito ampliado",
                suffix="%",
                labels={
                    "titulos_empresas": "Empresas (títulos / total)",
                    "titulos_privado": "Empresas e famílias (privados + securitizados)",
                },
            ),
            "sgs_credito_ampliado_capitais",
        )
    components = ["saldo_livre_pj", "saldo_livre_pf", "saldo_direcionado_pj", "saldo_direcionado_pf"]
    _chart(
        stacked_figure(
            wide,
            components,
            title="Estoque de crédito total do SFN",
            y_title="R$ bi",
            scale=0.001,
            total=wide.get("saldo_sfn_total_derivado"),
        ),
        "sgs_credito_sfn",
    )
    if _available(wide, ["credito_pib"]):
        # Série do BC (SGS 20622): saldo do SFN sobre o PIB acumulado em 12 meses a preços correntes.
        _chart(
            line_figure(
                wide,
                ["credito_pib"],
                title="Crédito do SFN em relação ao PIB",
                y_title="% do PIB",
                suffix="%",
                labels={"credito_pib": "Saldo de crédito / PIB"},
            ),
            "sgs_credito_pib",
        )
    growth = _real_growth_frame(wide, expanded + ["credito_ampliado_total"])
    _chart(
        line_figure(
            growth,
            expanded + ["credito_ampliado_total"],
            title="Ritmo de evolução do estoque de crédito",
            y_title="Δ real em 12 meses (%)",
            suffix="%",
        ),
        "sgs_credito_ampliado_real",
    )


def _render_credit_borrower(wide: pd.DataFrame) -> None:
    _leitura("credito_tomador", wide)
    components = ["saldo_livre_pf", "saldo_direcionado_pf", "saldo_livre_pj", "saldo_direcionado_pj"]
    _chart(
        stacked_figure(
            wide,
            components,
            title="Evolução do saldo de crédito por tipo de tomador",
            y_title="R$ bi",
            scale=0.001,
            total=wide.get("saldo_sfn_total_derivado"),
        ),
        "sgs_tomador_saldo",
    )
    pf = _real_growth_frame(wide, ["saldo_livre_pf", "saldo_direcionado_pf", "saldo_pf_total"])
    _chart(
        line_figure(
            pf,
            ["saldo_livre_pf", "saldo_direcionado_pf", "saldo_pf_total"],
            title="Crescimento da carteira PF total",
            y_title="Δ real em 12 meses (%)",
            suffix="%",
        ),
        "sgs_tomador_pf_growth",
    )
    # Barra à esquerda, linha à direita na fileira de baixo: a coluna esquerda
    # do slide fica com os dois empilhados, a direita com os dois de linha.
    participation = shares(wide, components, wide.get("saldo_sfn_total_derivado"))
    _chart(
        stacked_figure(
            participation,
            components,
            title="Participação do tipo de tomador",
            y_title="% do crédito total",
            total=pd.Series(100.0, index=participation.index),
            percent=True,
        ),
        "sgs_tomador_participacao",
    )
    pj = _real_growth_frame(wide, ["saldo_livre_pj", "saldo_direcionado_pj", "saldo_pj_total"])
    _chart(
        line_figure(
            pj,
            ["saldo_livre_pj", "saldo_direcionado_pj", "saldo_pj_total"],
            title="Crescimento da carteira PJ total",
            y_title="Δ real em 12 meses (%)",
            suffix="%",
        ),
        "sgs_tomador_pj_growth",
    )


def _mix_with_residual(
    wide: pd.DataFrame,
    aliases: Sequence[str],
    *,
    total_alias: str,
    residual_alias: str,
) -> pd.DataFrame:
    result = wide.copy()
    if total_alias in result.columns:
        named = sum_columns(result, aliases)
        result[residual_alias] = (result[total_alias] - named).where(lambda value: value >= 0)
    mixed = shares(result, [*aliases, residual_alias], result.get(total_alias))
    mixed.attrs["source_aliases"] = [*aliases, total_alias]
    return mixed


def _render_credit_product(wide: pd.DataFrame) -> None:
    _leitura("credito_produto", wide)
    pf_products = [
        "saldo_livre_pf_cheque",
        "saldo_livre_pf_pessoal_nao_consignado",
        "saldo_livre_pf_consignado",
        "saldo_livre_pf_veiculos",
        "saldo_livre_pf_cartao_total",
        "saldo_direcionado_pf_rural",
        "saldo_direcionado_pf_imobiliario",
        "saldo_direcionado_pf_bndes",
        "saldo_direcionado_pf_microcredito",
    ]
    pf_mix = _mix_with_residual(
        wide, pf_products, total_alias="saldo_pf_total", residual_alias="outros_pf_derivado"
    )
    pj_products = [
        "saldo_livre_pj_duplicatas",
        "saldo_livre_pj_capital_giro",
        "saldo_livre_pj_conta_garantida",
        "saldo_livre_pj_aquisicao_bens",
        "saldo_livre_pj_acc",
        "saldo_livre_pj_exportacao",
        "saldo_direcionado_pj_rural",
        "saldo_direcionado_pj_imobiliario",
        "saldo_direcionado_pj_bndes",
    ]
    pj_mix = _mix_with_residual(
        wide, pj_products, total_alias="saldo_pj_total", residual_alias="outros_pj_derivado"
    )
    labels = {"outros_pf_derivado": "Outros", "outros_pj_derivado": "Outros"}
    _chart(
        stacked_figure(
            pf_mix,
            [*pf_products, "outros_pf_derivado"],
            title="Mix da carteira PF",
            y_title="% da carteira PF",
            labels=labels,
            total=pd.Series(100.0, index=pf_mix.index),
            percent=True,
        ),
        "sgs_mix_pf",
    )
    _chart(
        stacked_figure(
            pj_mix,
            [*pj_products, "outros_pj_derivado"],
            title="Mix da carteira PJ",
            y_title="% da carteira PJ",
            labels=labels,
            total=pd.Series(100.0, index=pj_mix.index),
            percent=True,
        ),
        "sgs_mix_pj",
    )

    growth_pf = _real_growth_frame(wide, pf_products)
    _chart(
        line_figure(
            growth_pf,
            pf_products,
            title="Crescimento por produto PF",
            y_title="Δ real em 12 meses (%)",
            suffix="%",
        ),
        "sgs_produto_pf_growth",
    )
    growth_pj = _real_growth_frame(wide, pj_products)
    _chart(
        line_figure(
            growth_pj,
            pj_products,
            title="Crescimento por produto PJ",
            y_title="Δ real em 12 meses (%)",
            suffix="%",
        ),
        "sgs_produto_pj_growth",
    )

    card_aliases = [
        "saldo_livre_pf_cartao_rotativo",
        "saldo_livre_pf_cartao_parcelado",
        "saldo_livre_pf_cartao_vista",
    ]
    card_growth = _real_growth_frame(wide, card_aliases)
    _chart(
        line_figure(
            card_growth,
            card_aliases,
            title="Crescimento do estoque de cartão",
            y_title="Δ real em 12 meses (%)",
            suffix="%",
        ),
        "sgs_cartao_growth",
    )

    history = wide.attrs.get("full_history", wide)
    directed = pd.DataFrame(index=history.index)
    for product, aliases in {
        "rural_total_derivado": ["saldo_direcionado_pf_rural", "saldo_direcionado_pj_rural"],
        "imobiliario_total_derivado": ["saldo_direcionado_pf_imobiliario", "saldo_direcionado_pj_imobiliario"],
        "bndes_total_derivado": ["saldo_direcionado_pf_bndes", "saldo_direcionado_pj_bndes"],
    }.items():
        directed[product] = sum_columns(history, aliases)
    if "ipca_mensal" in history:
        inflacao = ipca_12m(history["ipca_mensal"])
        directed_growth = directed.apply(lambda values: real_yoy(values, ipca_12m_pct=inflacao)).reindex(wide.index)
        directed_growth.attrs["source_aliases"] = [
            "saldo_direcionado_pf_rural", "saldo_direcionado_pj_rural",
            "saldo_direcionado_pf_imobiliario", "saldo_direcionado_pj_imobiliario",
            "saldo_direcionado_pf_bndes", "saldo_direcionado_pj_bndes", "ipca_mensal",
        ]
    else:
        directed_growth = pd.DataFrame(index=wide.index)
    _chart(
        line_figure(
            directed_growth,
            list(directed.columns),
            title="Produtos direcionados PF + PJ",
            y_title="Δ real em 12 meses (%)",
            labels={
                "rural_total_derivado": "Rural total",
                "imobiliario_total_derivado": "Imobiliário total",
                "bndes_total_derivado": "BNDES total",
            },
            suffix="%",
        ),
        "sgs_direcionados_growth",
    )


# Privado, público e INSS lado a lado em cada métrica, com o total como
# referência tracejada: o quinteto de referência do acompanhamento mensal.
CONSIGNADO_TIPOS = ("privado", "publico", "inss")


def _aliases_consignado(prefixo: str, com_total: bool = True) -> list[str]:
    aliases = [f"{prefixo}_{tipo}" for tipo in CONSIGNADO_TIPOS]
    return [*aliases, prefixo] if com_total else aliases


def _render_credit_consignado(wide: pd.DataFrame) -> None:
    saldo = _aliases_consignado("saldo_livre_pf_consignado")
    _leitura("credito_consignado", wide, saldo)
    total = "saldo_livre_pf_consignado"
    rotulo_total = {total: "Total"}
    _chart(
        stacked_figure(
            wide,
            _aliases_consignado(total, com_total=False),
            title="Saldo do consignado por convênio",
            y_title="R$ bi",
            scale=0.001,
            total=wide.get(total),
        ),
        "sgs_consignado_saldo",
    )

    crescimento = _real_growth_frame(wide, saldo)
    concessoes = _aliases_consignado("concessoes_livre_pf_consignado")
    concessoes_bi = wide.reindex(columns=concessoes).div(1000)
    concessoes_bi.attrs["source_aliases"] = concessoes
    _cards_em_grade([
        (
            line_figure(
                crescimento, saldo,
                title="Crescimento do saldo",
                y_title="Δ real em 12 meses (%)",
                labels=rotulo_total,
                suffix="%",
                destaques=_aliases_consignado(total, com_total=False),
                compacto=True,
            ),
            "sgs_consignado_crescimento",
        ),
        (
            line_figure(
                concessoes_bi, concessoes,
                title="Concessões mensais",
                y_title="R$ bi",
                labels={"concessoes_livre_pf_consignado": "Total"},
                destaques=_aliases_consignado("concessoes_livre_pf_consignado", com_total=False),
                compacto=True,
            ),
            "sgs_consignado_concessoes",
        ),
    ])

    cards = [
        ("Inadimplência (>90 dias)", "inad_livre_pf_consignado", "% da carteira", "sgs_consignado_inad"),
        ("Atraso de 15 a 90 dias", "pre_inad_livre_pf_consignado", "% da carteira", "sgs_consignado_pre_inad"),
        ("Taxa média de juros", "taxa_pf_consignado", "% a.a.", "sgs_consignado_taxa"),
    ]
    _cards_em_grade([
        (
            line_figure(
                wide, _aliases_consignado(prefixo),
                title=titulo,
                y_title=eixo,
                labels={prefixo: "Total"},
                suffix="%",
                destaques=_aliases_consignado(prefixo, com_total=False),
                compacto=True,
            ),
            chave,
        )
        for titulo, prefixo, eixo, chave in cards
    ])


# Em variação de 12 meses, desde 2011, a inadimplência PF responde melhor à Selic de 7 meses antes
# e a PJ à de 11 (ver ``diagnostico_defasagens``). O padrão da tela fica em 9, entre as duas.
CICLO_DEFASAGENS = (0, 6, 9, 12)
CICLO_DEFASAGEM_PADRAO = 9
CICLO_HORIZONTES = {"5 anos": 60, "10 anos": 120, "Desde 2011": None, "Período selecionado": 0}
CICLO_HORIZONTE_PADRAO = "5 anos"


def _rotulo_defasado(nome: str, meses: int) -> str:
    return nome if meses == 0 else f"{nome} de {meses} meses antes"


def _defasada(historia: pd.DataFrame, alias: str, meses: int, indice: pd.Index) -> pd.Series:
    """Série deslocada no calendário: o valor de t-``meses`` aparece em t."""
    if alias not in historia.columns:
        return pd.Series(index=indice, dtype=float)
    return defasagem_mensal(historia[alias], meses, indice)


def _janela_ciclo(wide: pd.DataFrame, horizonte: str) -> pd.DataFrame:
    """Ciclos de juros pedem anos de história; a janela da área fica como opção."""
    historia = wide.attrs.get("full_history", wide)
    meses = CICLO_HORIZONTES.get(horizonte, 0)
    if meses == 0 or wide.empty:
        quadro = wide.copy()
    else:
        fim = pd.Timestamp(wide.index.max())
        quadro = historia.loc[:fim] if meses is None else historia.loc[fim - pd.DateOffset(months=meses - 1):fim]
        quadro = quadro.copy()
    quadro.attrs["full_history"] = historia
    return quadro


def _eixo_anual(fig: go.Figure, indice: pd.Index) -> go.Figure:
    """Anos inteiros no eixo: em card de meia largura, a régua mensal encavala."""
    datas = pd.DatetimeIndex(indice).dropna()
    if len(datas) <= 24:
        return fig
    anos = sorted({data.year for data in datas if data.month == 1})
    passo = 1 if len(anos) <= 6 else 2
    marcas = [pd.Timestamp(year=ano, month=1, day=1) for ano in anos[::passo]]
    fig.update_xaxes(tickmode="array", tickvals=marcas, ticktext=[str(m.year) for m in marcas], tickangle=0)
    return fig


def _macro_ciclo(historia: pd.DataFrame) -> pd.DataFrame:
    """Variáveis macro do ciclo já no formato dos gráficos (IPCA em 12 meses, renda real em 12 meses)."""
    macro = pd.DataFrame(index=historia.index)
    for alias in ("selic_aa", "desocupacao"):
        if alias in historia.columns:
            macro[alias] = pd.to_numeric(historia[alias], errors="coerce")
    if "ipca_mensal" in historia.columns:
        macro["ipca_12m"] = ipca_12m(historia["ipca_mensal"])
    comprometimento = sum_columns(historia, ["comprometimento_juros", "comprometimento_amortizacao"])
    if comprometimento.notna().any():
        macro["comprometimento_total"] = comprometimento
    if "renda_familias_real" in historia.columns:
        renda = pd.to_numeric(historia["renda_familias_real"], errors="coerce")
        # A RNDBF já vem deflacionada pelo IPCA: a variação nominal da série é a real.
        macro["renda_real_12m"] = (fator_12m(renda) - 1.0) * 100.0
    return macro


# (rótulo, série de crédito, variável macro). Correlação entre as variações em 12 meses.
PARES_DEFASAGEM = (
    ("Inadimplência PF × Selic", "inad_pf", "selic_aa"),
    ("Inadimplência PJ × Selic", "inad_pj", "selic_aa"),
    ("Inadimplência PF × comprometimento de renda", "inad_pf", "comprometimento_total"),
    ("Inadimplência PF × IPCA em 12 meses", "inad_pf", "ipca_12m"),
    ("Inadimplência PJ × IPCA em 12 meses", "inad_pj", "ipca_12m"),
    ("Inadimplência PF × desocupação", "inad_pf", "desocupacao"),
    ("Inadimplência PF × renda real das famílias", "inad_pf", "renda_real_12m"),
    ("Crédito PF real × Selic", "credito_pf_real", "selic_aa"),
)
DEFASAGENS_TABELA = (0, 3, 6, 9, 12, 15, 18, 21, 24)


def diagnostico_defasagens(historia: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por par: r em cada defasagem da tabela, a melhor de 0 a 24 meses e a amostra."""
    macro = _macro_ciclo(historia)
    respostas = pd.DataFrame(index=historia.index)
    for alias in ("inad_pf", "inad_pj"):
        if alias in historia.columns:
            respostas[alias] = pd.to_numeric(historia[alias], errors="coerce")
    if {"saldo_pf_total", "ipca_mensal"}.issubset(historia.columns):
        respostas["credito_pf_real"] = real_yoy(historia["saldo_pf_total"], ipca_12m_pct=macro["ipca_12m"])
    linhas = []
    for rotulo, resposta, causa in PARES_DEFASAGEM:
        if resposta not in respostas.columns or causa not in macro.columns:
            continue
        tabela = correlacao_por_defasagem(respostas[resposta], macro[causa])
        melhor, r_melhor = melhor_defasagem(tabela)
        linha = {"par": rotulo, **{k: tabela.loc[k, "r"] for k in DEFASAGENS_TABELA},
                 "melhor": melhor, "r_melhor": r_melhor,
                 "n": int(tabela.loc[melhor, "n"]) if melhor is not None else 0}
        linhas.append(linha)
    return pd.DataFrame(linhas).set_index("par") if linhas else pd.DataFrame()


def _r(valor: float) -> str:
    if valor is None or pd.isna(valor):
        return "—"
    texto = f"{valor:+.2f}".replace(".", ",")
    return texto.replace("-", "−")


def _diagnostico_html(tabela: pd.DataFrame, desde: str) -> str:
    cab = "".join(f'<th scope="col">{k}m</th>' for k in DEFASAGENS_TABELA)
    corpo = []
    for par, linha in tabela.iterrows():
        celulas = []
        for k in DEFASAGENS_TABELA:
            # Destaca a defasagem da tabela mais próxima da melhor (a busca vai de mês em mês).
            perto = linha["melhor"] is not None and abs(k - linha["melhor"]) <= 1
            classe = ' class="ciclo-forte"' if perto else ""
            celulas.append(f"<td{classe}>{_r(linha[k])}</td>")
        melhor = "—" if linha["melhor"] is None or pd.isna(linha["melhor"]) else f'{int(linha["melhor"])} meses'
        celulas.append(f'<td class="ciclo-melhor">{melhor}</td><td class="ciclo-melhor">{_r(linha["r_melhor"])}</td>')
        corpo.append(f'<tr><th scope="row">{escape(par)}</th>{"".join(celulas)}</tr>')
    return (
        "<style>"
        ".ciclo-rolagem{overflow-x:auto;-webkit-overflow-scrolling:touch;margin-top:.5rem}"
        ".ciclo-tabela{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:.86rem;color:#26313B;min-width:860px}"
        ".ciclo-tabela caption{caption-side:top;text-align:left;padding:0 0 .5rem;font-size:.95rem;font-weight:600;color:#26313B}"
        ".ciclo-tabela thead th{font-size:.76rem;font-weight:500;color:#5C6873;text-align:right;padding:.3rem .5rem;border:0;border-bottom:1px solid #C9D1D8;vertical-align:bottom}"
        ".ciclo-tabela td,.ciclo-tabela tbody th{padding:.4rem .5rem;border:0;border-bottom:1px solid #EEF1F4}"
        ".ciclo-tabela thead th:first-child,.ciclo-tabela tbody th{text-align:left;padding-left:0;font-weight:500;white-space:nowrap}"
        ".ciclo-tabela td{text-align:right;white-space:nowrap;color:#5C6873}"
        ".ciclo-tabela td.ciclo-forte{color:#26313B;font-weight:600}"
        ".ciclo-tabela td.ciclo-melhor{color:#26313B;font-weight:600}"
        ".ciclo-tabela th.ciclo-sep,.ciclo-tabela td.ciclo-melhor:nth-last-child(2){border-left:1px solid #E3E8EC}"
        ".ciclo-nota{font-size:.8rem;color:#5C6873;margin:.35rem 0 0;max-width:62rem}"
        "</style>"
        '<div class="ciclo-rolagem"><table class="ciclo-tabela">'
        f"<caption>Correlação por defasagem da variável macro · desde {escape(desde)}</caption>"
        f'<thead><tr><th scope="col">Par</th>{cab}<th scope="col" class="ciclo-sep">Melhor (0 a 24m)</th>'
        f'<th scope="col">r</th></tr></thead><tbody>{"".join(corpo)}</tbody></table></div>'
        '<p class="ciclo-nota">Correlação entre a variação em 12 meses da série de crédito e a da variável macro '
        "k meses antes, com a série inteira. A busca vai de 0 a 24 meses, mês a mês; em negrito, a defasagem "
        "mais próxima da melhor. Correlação simples não isola causas: a desocupação sai com sinal trocado porque "
        "em 2022–23 ela caía enquanto a Selic alta elevava a inadimplência.</p>"
    )


def _render_credit_ciclo(wide: pd.DataFrame) -> None:
    _leitura("credito_ciclo", wide, ["inad_pf", "inad_pj", "saldo_pf_total", "saldo_pj_total"])
    if _SILENCIOSO.get():
        meses, horizonte = CICLO_DEFASAGEM_PADRAO, CICLO_HORIZONTE_PADRAO
    else:
        coluna_defasagem, coluna_horizonte = st.columns(2)
        with coluna_defasagem:
            meses = st.segmented_control(
                "Defasagem das variáveis macro",
                CICLO_DEFASAGENS,
                default=CICLO_DEFASAGEM_PADRAO,
                format_func=lambda valor: "Sem defasagem" if valor == 0 else f"{valor} meses",
                key="sgs_ciclo_defasagem",
                help=(
                    "Desloca Selic, desocupação, IPCA, comprometimento e renda para a frente no tempo: "
                    "com 9 meses, o ponto de out/26 mostra a Selic de jan/26. A tabela abaixo dos "
                    "gráficos mostra a defasagem de maior correlação de cada par."
                ),
            )
        with coluna_horizonte:
            horizonte = st.segmented_control(
                "Horizonte",
                tuple(CICLO_HORIZONTES),
                default=CICLO_HORIZONTE_PADRAO,
                key="sgs_ciclo_horizonte",
            )
        meses = CICLO_DEFASAGEM_PADRAO if meses is None else int(meses)
        horizonte = horizonte or CICLO_HORIZONTE_PADRAO

    quadro = _janela_ciclo(wide, horizonte)
    historia = quadro.attrs["full_history"]
    macro = _macro_ciclo(historia)
    selic = _defasada(macro, "selic_aa", meses, quadro.index)
    desocupacao = _defasada(macro, "desocupacao", meses, quadro.index)
    ipca = _defasada(macro, "ipca_12m", meses, quadro.index)
    comprometimento = _defasada(macro, "comprometimento_total", meses, quadro.index)
    renda = _defasada(macro, "renda_real_12m", meses, quadro.index)
    rotulo_selic = _rotulo_defasado("Selic", meses)
    rotulo_desocupacao = _rotulo_defasado("Desocupação", meses)
    crescimento = _real_growth_frame(quadro, ["saldo_pf_total", "saldo_pj_total"])

    def montar(colunas: Mapping[str, pd.Series], fontes: Sequence[str]) -> pd.DataFrame:
        frame = pd.DataFrame(dict(colunas), index=quadro.index)
        frame.attrs["source_aliases"] = list(fontes)
        return frame

    cards = [
        (
            "Inadimplência PF × Selic",
            montar({"inad_pf": quadro.get("inad_pf"), "selic_defasada": selic}, ["inad_pf", "selic_aa"]),
            ["inad_pf"], ["selic_defasada"], "% da carteira", "% a.a.",
            {"inad_pf": "Inadimplência PF", "selic_defasada": rotulo_selic},
            "sgs_ciclo_inad_pf_selic",
        ),
        (
            "Inadimplência PJ × Selic",
            montar({"inad_pj": quadro.get("inad_pj"), "selic_defasada": selic}, ["inad_pj", "selic_aa"]),
            ["inad_pj"], ["selic_defasada"], "% da carteira", "% a.a.",
            {"inad_pj": "Inadimplência PJ", "selic_defasada": rotulo_selic},
            "sgs_ciclo_inad_pj_selic",
        ),
        (
            "Crédito real × Selic",
            montar(
                {"saldo_pf_total": crescimento.get("saldo_pf_total"),
                 "saldo_pj_total": crescimento.get("saldo_pj_total"),
                 "selic_defasada": selic},
                ["saldo_pf_total", "saldo_pj_total", "ipca_mensal", "selic_aa"],
            ),
            ["saldo_pf_total", "saldo_pj_total"], ["selic_defasada"], "Δ real em 12 meses (%)", "% a.a.",
            {"saldo_pf_total": "Crédito PF", "saldo_pj_total": "Crédito PJ", "selic_defasada": rotulo_selic},
            "sgs_ciclo_credito_selic",
        ),
        (
            "Inadimplência PF × desocupação",
            montar({"inad_pf": quadro.get("inad_pf"), "desocupacao_defasada": desocupacao},
                   ["inad_pf", "desocupacao"]),
            ["inad_pf"], ["desocupacao_defasada"], "% da carteira", "% da força de trabalho",
            {"inad_pf": "Inadimplência PF", "desocupacao_defasada": rotulo_desocupacao},
            "sgs_ciclo_inad_pf_desocupacao",
        ),
        (
            "Inadimplência PF × comprometimento de renda",
            montar({"inad_pf": quadro.get("inad_pf"), "comprometimento_defasado": comprometimento},
                   ["inad_pf", "comprometimento_juros", "comprometimento_amortizacao"]),
            ["inad_pf"], ["comprometimento_defasado"], "% da carteira", "% da renda",
            {"inad_pf": "Inadimplência PF",
             "comprometimento_defasado": _rotulo_defasado("Serviço da dívida", meses)},
            "sgs_ciclo_inad_pf_comprometimento",
        ),
        (
            "Inadimplência PF × IPCA",
            montar({"inad_pf": quadro.get("inad_pf"), "ipca_defasado": ipca}, ["inad_pf", "ipca_mensal"]),
            ["inad_pf"], ["ipca_defasado"], "% da carteira", "% em 12 meses",
            {"inad_pf": "Inadimplência PF", "ipca_defasado": _rotulo_defasado("IPCA em 12 meses", meses)},
            "sgs_ciclo_inad_pf_ipca",
        ),
        (
            # Mesma unidade dos dois lados (variação real em 12 meses): um eixo só.
            "Crédito PF real × renda real das famílias",
            montar({"saldo_pf_total": crescimento.get("saldo_pf_total"), "renda_defasada": renda},
                   ["saldo_pf_total", "ipca_mensal", "renda_familias_real"]),
            ["saldo_pf_total", "renda_defasada"], [], "Δ real em 12 meses (%)", "",
            {"saldo_pf_total": "Crédito PF",
             "renda_defasada": _rotulo_defasado("Renda das famílias", meses)},
            "sgs_ciclo_credito_renda",
        ),
    ]
    _cards_em_grade([
        (
            _eixo_anual(line_figure(
                frame,
                [*principais, *secundarias],
                title=titulo,
                y_title=eixo,
                labels=rotulos,
                destaques=principais,
                suffix="%",
                compacto=True,
                secundarios=secundarias,
                y_title_secundario=eixo_secundario,
            ), quadro.index),
            chave,
        )
        for titulo, frame, principais, secundarias, eixo, eixo_secundario, rotulos, chave in cards
    ])
    if not _SILENCIOSO.get():
        tabela = diagnostico_defasagens(historia)
        if not tabela.empty:
            desde = formatar_competencia(pd.Timestamp(historia.index.min()).strftime("%Y-%m"))
            st.html(_diagnostico_html(tabela, desde))


def _render_credit_company(wide: pd.DataFrame) -> None:
    _leitura("credito_empresa", wide)
    aliases = ["saldo_pj_mpme", "saldo_pj_grande"]
    total = sum_columns(wide, aliases)
    _chart(
        stacked_figure(
            wide,
            aliases,
            title="Saldo da carteira PJ por tipo de empresa",
            y_title="R$ bi",
            scale=0.001,
            total=total,
        ),
        "sgs_empresa_saldo",
    )
    participation = shares(wide, aliases, total)
    _chart(
        stacked_figure(
            participation,
            aliases,
            title="Participação por tipo de empresa",
            y_title="% do crédito PJ",
            total=pd.Series(100.0, index=participation.index),
            percent=True,
        ),
        "sgs_empresa_share",
    )
    growth_source = wide.attrs.get("full_history", wide).copy()
    growth_source["saldo_pj_porte_total_derivado"] = sum_columns(growth_source, aliases)
    growth = _real_growth_frame(
        growth_source, ["saldo_pj_mpme", "saldo_pj_grande", "saldo_pj_porte_total_derivado"]
    ).reindex(wide.index)
    _chart(
        line_figure(
            growth,
            ["saldo_pj_mpme", "saldo_pj_grande", "saldo_pj_porte_total_derivado"],
            title="Ritmo de crescimento por tipo de empresa",
            y_title="Δ real em 12 meses (%)",
            labels={"saldo_pj_porte_total_derivado": "PJ total"},
            suffix="%",
        ),
        "sgs_empresa_growth",
    )


def _render_credit_control(wide: pd.DataFrame) -> None:
    _leitura("credito_controle", wide)
    aliases = ["saldo_controle_publico", "saldo_controle_privado_nacional", "saldo_controle_estrangeiro"]
    total = sum_columns(wide, aliases)
    participation = shares(wide, aliases, total)
    _chart(
        stacked_figure(
            participation,
            aliases,
            title="Mix do saldo de crédito SFN por controle",
            y_title="% do crédito total",
            total=pd.Series(100.0, index=participation.index),
            percent=True,
        ),
        "sgs_controle_share",
    )
    source = wide.attrs.get("full_history", wide).copy()
    source["saldo_controle_total_derivado"] = sum_columns(source, aliases)
    growth = _real_growth_frame(
        source, [*aliases, "saldo_controle_total_derivado"]
    ).reindex(wide.index)
    _chart(
        line_figure(
            growth,
            [*aliases, "saldo_controle_total_derivado"],
            title="Ritmo de crescimento por controle",
            y_title="Δ real em 12 meses (%)",
            labels={"saldo_controle_total_derivado": "Total SFN"},
            suffix="%",
        ),
        "sgs_controle_growth",
    )


def _render_npl_pre(wide: pd.DataFrame) -> None:
    """Cards de pré-inadimplência e inadimplência, sem o seletor de sub-aba."""
    _render_npl_cards(wide, "Pré Inad e Inad")


def _render_npl_cobertura(wide: pd.DataFrame) -> None:
    _render_npl_cards(wide, "Cobertura e Provisionamento")


def _figuras_da_secao(chave_render: str, wide: pd.DataFrame) -> list[go.Figure]:
    """Monta as figuras de uma aba sem desenhar nada na tela."""
    figuras: list[go.Figure] = []
    token_silencio = _SILENCIOSO.set(True)
    token_figuras = _EXPORT_FIGURES.set(figuras)
    try:
        globals()[chave_render](wide)
    finally:
        _EXPORT_FIGURES.reset(token_figuras)
        _SILENCIOSO.reset(token_silencio)
    return figuras


def _figuras_faixa_de_renda(
    get_cache_manager, *, inicio: pd.Timestamp | None = None,
    fim: pd.Timestamp | None = None,
    modalidade_regiao: str | None = None,
) -> list[go.Figure]:
    """Painéis por faixa de renda e a visão regional, do cache do SCR.data.

    O deck leva todas as modalidades PF disponíveis, e não só as quatro que a
    tela abre por padrão. O mapa fica de fora: coroplético não existe como
    gráfico nativo do Office. A mesma métrica vai como barra por UF.
    """
    from tabs import scr_inadimplencia as scr_spec
    from tabs.scr_inadimplencia_view import (
        carregar_competencias_scr,
        figura_painel,
        figura_por_regiao,
        figura_por_uf,
    )
    from utils import scr_data_query as scr_q

    manager = get_cache_manager() if get_cache_manager else None
    cache = manager.get_cache("scr_data") if manager else None
    if cache is None:
        return []
    periodos = carregar_competencias_scr(cache)
    fim = pd.Timestamp(fim).to_period("M").to_timestamp() if fim is not None else pd.Timestamp(f"{periodos[-1]}-01")
    inicio = (pd.Timestamp(inicio).to_period("M").to_timestamp() if inicio is not None
              else fim - pd.DateOffset(months=scr_spec.JANELA_PADRAO_MESES - 1))
    base = cache.carregar_detalhe(anos=list(range(inicio.year, fim.year + 1)))
    base = scr_q.filtrar(
        base,
        data_base_inicial=inicio.strftime("%Y-%m"),
        data_base_final=fim.strftime("%Y-%m"),
    )
    if base.empty:
        return []
    data_base = str(base["data_base"].astype(str).max())
    metrica = scr_q.METRICA_PADRAO
    rotulo = scr_q.METRICAS[metrica].rotulo
    quebra = scr_spec.QUEBRAS_POR_KEY["renda"]
    cliente = quebra.exige_cliente

    presentes = base["modalidade_bcb"].astype(str).unique().tolist()
    modalidades = scr_spec.modalidades_bcb_disponiveis(cliente, presentes=presentes)
    paineis = scr_spec.construir_paineis(
        base, produtos=modalidades, nivel_produto="modalidade_bcb",
        quebra="renda", metrica=metrica, cliente=cliente,
        faixas=scr_spec.faixas_padrao("renda"), incluir_total=True,
    )
    quebras_serie = scr_spec._quebras(base, metrica)
    figuras = [
        figura_painel(
            painel, quebra,
            quebras_serie=quebras_serie, rotulo_metrica=rotulo,
        )
        for painel in paineis
    ]

    if modalidades:
        modalidade_geo = modalidade_regiao or modalidades[0]
        if modalidade_geo not in presentes:
            raise ValueError(f"Sem dados regionais de {modalidade_geo} no período selecionado.")
        regiao = scr_q.filtrar(base, modalidade_bcb=modalidade_geo)
        geo = scr_spec.construir_por_regiao(
            regiao, metrica=metrica, data_base=data_base, nivel="uf"
        )
        figuras.append(figura_por_uf(geo["mapa"], rotulo))
        figuras.append(figura_por_regiao(
            geo, rotulo_metrica=rotulo,
            titulo=f"{modalidade_geo} por região",
        ))
    return [figura for figura in figuras if figura.data]


def _intervalo_figuras(figuras: Sequence[go.Figure]) -> tuple[str, str]:
    datas = [data for figura in figuras for data in _valid_trace_dates(figura)]
    return ((formatar_competencia(min(datas)), formatar_competencia(max(datas)))
            if datas else ("N/D", "N/D"))


def _deck_completo(
    wide: pd.DataFrame, get_cache_manager, *,
    metadata: Mapping | None = None,
    modalidade_regiao: str | None = None,
    imobiliario_options: Mapping | None = None,
    progresso: Callable[[float, str], None] | None = None,
) -> tuple[bytes, dict]:
    from utils.comentarios_credito import carregar, comentario
    from utils.sgs_credit_pptx_export import exportar_deck_secoes_pptx

    datas = pd.DatetimeIndex(wide.index).dropna()
    if not len(datas):
        raise ValueError("Não há dados no período selecionado.")
    inicio, fim = datas.min(), datas.max()
    documento = carregar()
    secoes, cobertura = [], []
    for posicao, (titulo, chave, render) in enumerate(SECOES_DECK):
        if progresso:
            progresso(posicao / (len(SECOES_DECK) + 1), f"Preparando {titulo}")
        erro = ""
        try:
            figuras = (_figuras_da_secao(render, wide) if render else
                       _figuras_faixa_de_renda(get_cache_manager, inicio=inicio, fim=fim,
                                               modalidade_regiao=modalidade_regiao))
            figuras = [fig for fig in figuras if any(
                pd.to_numeric(pd.Series(trace.y), errors="coerce").notna().any()
                for trace in fig.data if getattr(trace, "y", None) is not None
            )]
        except Exception as exc:  # A falha fica visível na seção e na cobertura.
            figuras, erro = [], str(exc)
        de, ate = _intervalo_figuras(figuras)
        cobertura.append({
            "Seção": titulo, "Situação": "Incluída" if figuras else ("Falha" if erro else "Sem dados"),
            "Gráficos": len(figuras), "De": de, "Até": ate, "erro": erro,
        })
        if not figuras:
            motivo = ("Não foi possível preparar os gráficos desta seção. Gere o arquivo novamente."
                      if erro else "Sem dados disponíveis para os gráficos desta seção no período selecionado.")
            secoes.append((titulo, (motivo, "Fonte: Banco Central do Brasil"), []))
            continue
        leitura = comentario(chave, documento=documento)
        secoes.append((
            titulo,
            (leitura.texto, "Fontes: " + " · ".join(leitura.fontes)
             + (f" · Leitura referente a {leitura.data_base}" if leitura.data_base else ""))
            if leitura is not None and not leitura.vazio else None,
            figuras,
        ))
    from tabs.mercado_imobiliario import load_frame, deck_sections, glossary_section
    imob_frame, imob_metadata, imob_error = load_frame(get_cache_manager)
    # A janela móvel termina na última observação de cada série; preserva os históricos.
    imob_options = dict(imobiliario_options or {"uf": "br", "months": 12})
    imob_sections, imob_coverage = deck_sections(imob_frame, **imob_options)
    secoes.extend(imob_sections)
    cobertura.extend(imob_coverage)
    if imob_error:
        for item in imob_coverage:
            item["erro"] = imob_error
    if not any(item["Gráficos"] for item in cobertura):
        raise ValueError("Nenhuma seção possui gráficos disponíveis no período selecionado.")
    fonte = str((metadata or {}).get("fonte") or "BCData/SGS")
    historia = wide.attrs.get("full_history", wide)
    ultima = pd.DatetimeIndex(historia.index).max()
    glossario = secoes_glossario_deck(ultima.strftime("%m/%Y"), fonte)
    secoes.extend(glossario)
    secoes.append(glossary_section())
    completo = all(item["Situação"] == "Incluída" for item in cobertura)
    if progresso:
        progresso(len(SECOES_DECK) / (len(SECOES_DECK) + 1), "Montando gráficos editáveis e glossário")
    blob, meta = exportar_deck_secoes_pptx(
        secoes,
        titulo_deck=rotulo_menu(TITLE) if completo else f"{rotulo_menu(TITLE)} · exportação parcial",
        subtitulo_capa=(f"Tabelas de crédito, SGS e SCR.data · janela até {formatar_competencia(fim)} "
                        f"· início em {formatar_competencia(inicio)} · Mercado Imobiliário: {imob_options.get('uf', 'br').upper()}, competências por gráfico"),
        rodape_capa="Banco Central do Brasil · Tabelas de crédito, BCData/SGS, SCR.data e Olinda/MercadoImobiliario",
    )
    meta.update(cobertura=cobertura, completo=completo, secoes_glossario=len(glossario) + 1,
                periodo_inicial=inicio.strftime("%Y-%m"), periodo_final=fim.strftime("%Y-%m"),
                modalidade_regiao=modalidade_regiao, imobiliario_options=imob_options)
    if progresso:
        progresso(1.0, "Arquivo pronto")
    return blob, meta


def _assinatura_deck(
    wide: pd.DataFrame, get_cache_manager, metadata: Mapping | None = None,
    modalidade_regiao: str | None = None,
    imobiliario_options: Mapping | None = None,
) -> str:
    """Identifica os insumos do arquivo, inclusive revisões na mesma competência."""
    from utils.comentarios_credito import carregar

    resumo = sha256()
    for frame in (wide, wide.attrs.get("full_history", wide)):
        resumo.update(repr(tuple(frame.columns)).encode("utf-8"))
        resumo.update(pd.util.hash_pandas_object(frame, index=True).values.tobytes())
    contexto = {"comentarios": carregar(), "sgs": metadata or {}, "modalidade_regiao": modalidade_regiao,
                "imobiliario_options": imobiliario_options or {"uf": "br", "months": 12}}
    try:
        manager = get_cache_manager() if get_cache_manager else None
        cache = manager.get_cache("scr_data") if manager else None
        contexto["scr"] = (
            {key: value for key, value in cache.get_info().items() if key != "idade_horas"}
            if cache else None
        )
    except Exception as exc:
        contexto["scr"] = {"indisponivel": type(exc).__name__}
    try:
        manager_imob = get_cache_manager() if get_cache_manager else None
        cache_imob = manager_imob.get_cache("mercado_imobiliario") if manager_imob else None
        contexto["mercado_imobiliario"] = (
            sha256(cache_imob.arquivo_metadata.read_bytes()).hexdigest() if cache_imob and cache_imob.arquivo_metadata.exists() else None
        )
    except Exception as exc:
        contexto["mercado_imobiliario"] = {"indisponivel": type(exc).__name__}
    resumo.update(json.dumps(contexto, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8"))
    return resumo.hexdigest()


def _botao_deck_completo(
    wide: pd.DataFrame, get_cache_manager, *, metadata: Mapping | None = None,
    imobiliario_options: Mapping | None = None,
) -> None:
    """A geração começa por pedido, com cobertura e opção de tentar novamente."""
    datas = pd.DatetimeIndex(wide.index).dropna()
    if not len(datas):
        st.info("Selecione um período com dados para gerar o arquivo.")
        return
    from tabs import scr_inadimplencia as scr_spec

    st.markdown("**Arquivo completo**")
    if not st.toggle("Usar o período das séries SGS", value=True, key="sgs_deck_periodo_tela"):
        historia = wide.attrs.get("full_history", wide)
        analiticas = [c for c in historia.columns if c not in {"cdi_aa", "selic_aa"}]
        historico_util = historia[analiticas] if analiticas else historia
        periodos = list(pd.DatetimeIndex(historico_util.dropna(how="all").index).sort_values().unique())
        if not periodos:
            st.info("Sem períodos disponíveis para o arquivo.")
            return
        inicios = list(reversed(periodos))
        inicio_padrao = datas.min() if datas.min() in inicios else inicios[-1]
        inicio = st.selectbox("Início do arquivo", inicios, index=inicios.index(inicio_padrao),
                              format_func=formatar_competencia, key="sgs_deck_period_start")
        fins = [p for p in reversed(periodos) if p >= inicio]
        if st.session_state.get("sgs_deck_period_end") not in fins:
            st.session_state["sgs_deck_period_end"] = datas.max() if datas.max() in fins else fins[0]
        fim = st.selectbox("Fim do arquivo", fins, format_func=formatar_competencia,
                          key="sgs_deck_period_end")
        wide = _filter_period_range(historia, pd.Timestamp(inicio), pd.Timestamp(fim))
        datas = pd.DatetimeIndex(wide.index).dropna()
    opcoes_regiao = [*scr_spec.MODALIDADES_BCB_PF, *scr_spec.MODALIDADES_BCB_PJ]
    regiao_tela = st.session_state.get("scr_regiao_modalidade")
    regiao_padrao = regiao_tela if regiao_tela in opcoes_regiao else opcoes_regiao[0]
    modalidade_regiao = st.selectbox(
        "Modalidade da visão regional", opcoes_regiao, index=opcoes_regiao.index(regiao_padrao),
        key="sgs_deck_modalidade_regiao",
    )
    st.caption(
        f"Período: {formatar_competencia(datas.min())} a {formatar_competencia(datas.max())}. "
        "Inclui as seções SGS, inadimplência PF por renda em todas as modalidades, "
        f"visão regional de {modalidade_regiao}, Mercado Imobiliário e glossário. "
        "O SCR respeita o mesmo período. Mercado Imobiliário usa seu próprio recorte, com competências indicadas por gráfico."
    )
    st.caption("Mercado Imobiliário: " + str((imobiliario_options or {}).get("uf", "br")).upper()
               + " · " + (f"últimos {(imobiliario_options or {}).get('months', 12)} meses de cada série"
                            if (imobiliario_options or {}).get("months", 12) else "intervalo selecionado ou série completa"))
    chave = _assinatura_deck(wide, get_cache_manager, metadata, modalidade_regiao, imobiliario_options)
    memo = st.session_state.setdefault("_deck_completo_memo", {})
    if memo.get("chave") != chave:
        memo.clear()
        memo["chave"] = chave
    rotulo = "Gerar novamente" if memo.get("valor") else ("Tentar novamente" if memo.get("erro") else "Gerar PPTX completo")
    if st.button(rotulo, key="sgs_gerar_deck_completo", width="stretch"):
        memo.pop("valor", None)
        memo.pop("erro", None)
        barra = st.progress(0, text="Preparando exportação")
        try:
            memo["valor"] = _deck_completo(
                wide, get_cache_manager, metadata=metadata, modalidade_regiao=modalidade_regiao,
                imobiliario_options=imobiliario_options,
                progresso=lambda valor, texto: barra.progress(valor, text=texto),
            )
            # A primeira exportação pode ter instalado o SCR usado no arquivo.
            memo["chave"] = _assinatura_deck(
                wide, get_cache_manager, metadata, modalidade_regiao, imobiliario_options,
            )
        except Exception as exc:
            memo["erro"] = str(exc)
        finally:
            barra.empty()
    if memo.get("erro"):
        st.error(f"Não foi possível gerar o arquivo: {memo['erro']}")
    if not memo.get("valor"):
        return
    blob, meta = memo["valor"]
    if not meta["completo"]:
        ausentes = [item["Seção"] for item in meta["cobertura"] if item["Situação"] != "Incluída"]
        st.warning("Arquivo parcial. Seções indisponíveis: " + "; ".join(ausentes))
    qualificacao = "completo" if meta["completo"] else "parcial"
    st.download_button(
        f"Baixar deck {qualificacao} ({meta['paineis']} gráficos, {meta['slides']} slides)",
        data=blob,
        file_name=f"estatisticas_credito_bc_{qualificacao}.pptx",
        mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        key="sgs_deck_completo", width="stretch",
        help="Gráficos e textos editáveis, na ordem das seções do aplicativo.",
    )
    with st.expander("Conferir conteúdo do arquivo"):
        st.dataframe(pd.DataFrame(meta["cobertura"]).drop(columns="erro"), hide_index=True, width="stretch")
        st.caption(f"Glossário: {meta['secoes_glossario']} slides. Mapas são apresentados como barras editáveis por UF.")
        for item in meta["cobertura"]:
            if item["erro"]:
                st.caption(f"{item['Seção']}: {item['erro']}")

def _credit_subsection_control() -> str:
    return st.segmented_control(
        "Visão do crédito",
        CREDIT_SUBSECTIONS,
        default=None if "sgs_credit_subsection" in st.session_state else CREDIT_SUBSECTIONS[0],
        key="sgs_credit_subsection",
    ) or CREDIT_SUBSECTIONS[0]


def _porte_selecionado(selected: str) -> bool:
    return selected == "Crédito SFN" and st.session_state.get("sgs_credit_subsection") == SUBSECAO_PORTE


def _render_credit(wide: pd.DataFrame, selected: str | None = None) -> None:
    if selected is None:
        selected = _credit_subsection_control()
    if selected == "Por Tomador":
        _render_credit_borrower(wide)
    elif selected == "Por Produto":
        _render_credit_product(wide)
    elif selected == "Consignado":
        _render_credit_consignado(wide)
    elif selected == "Por Tipo de Empresa":
        _render_credit_company(wide)
    elif selected == "Por Controle":
        _render_credit_control(wide)
    elif selected == "Ciclo macro":
        _render_credit_ciclo(wide)
    else:
        _render_credit_stock(wide)


def _render_tabela_mensal(wide: pd.DataFrame) -> None:
    """Produtos nas linhas e meses nas colunas, uma métrica por vez."""
    from utils import tabela_mensal_credito as T

    historia = wide.attrs.get("full_history", wide)
    ultimo = T.ultimo_mes(historia)
    if ultimo is None:
        st.info("A base SGS não tem saldo de crédito para montar a tabela.")
        return
    meses = T.escolher_meses(wide.index, ultimo)
    if not meses:
        st.info("O período selecionado não tem mês com saldo de crédito publicado.")
        return
    visao = st.segmented_control(
        "Visão", ["Foto do mês", "Série mensal"], default="Foto do mês", key="sgs_tabela_mensal_visao",
        help="Foto do mês: um mês, com todas as métricas nas colunas. Série mensal: uma métrica, com os meses nas colunas.",
    ) or "Foto do mês"
    foto = T.montar_foto(historia, meses[-1])
    if visao == "Foto do mês":
        st.markdown(T.html_foto(foto), unsafe_allow_html=True)
        st.caption(f"{T.NOTA_FOTO} Fonte: {T.FONTE}.")
    else:
        chave = st.segmented_control(
            "Métrica", [m.chave for m in T.METRICAS], default="saldo",
            format_func=lambda c: T.POR_CHAVE[c].rotulo, key="sgs_tabela_mensal_metrica",
        ) or "saldo"
        tabela = T.montar(historia, chave, meses)
        st.markdown(T.html(tabela), unsafe_allow_html=True)
        janela = "" if len(meses) == len([m for m in wide.index if m <= ultimo]) else (
            " Janela longa: dezembros anteriores mais os últimos 13 meses."
        )
        st.caption(f"{tabela.metrica.nota}{janela} Fonte: {T.FONTE}. Séries não dessazonalizadas.")
    coluna_excel, coluna_ppt, _ = st.columns([0.3, 0.3, 0.4])
    with coluna_excel:
        st.download_button(
            "Baixar em Excel",
            data=T.excel(historia, meses),
            file_name=f"tabela_mensal_credito_{meses[-1]:%Y%m}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="sgs_tabela_mensal_excel",
            help="A foto do mês e uma aba por métrica, com os meses nas colunas e a variação em 12 meses no fim.",
            width="stretch",
        )
    with coluna_ppt:
        st.download_button(
            "Baixar a foto em PowerPoint",
            data=T.pptx_foto(foto),
            file_name=f"foto_credito_{meses[-1]:%Y%m}.pptx",
            mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            key="sgs_tabela_mensal_pptx",
            help="Tabela editável, com PF e PJ quebrados em páginas.",
            width="stretch",
        )


def _render_liquidez_solvencia(wide: pd.DataFrame) -> None:
    from tabs.liquidez_solvencia import PERIMETROS, render

    _leitura("liquidez_solvencia", wide, tuple(PERIMETROS))
    render(wide, silencioso=_SILENCIOSO.get(), cards_em_grade=_cards_em_grade)


def _render_situation(wide: pd.DataFrame) -> None:
    _leitura(
        "situacao",
        wide,
        ["comprometimento_juros", "comprometimento_amortizacao", "endividamento_renda"],
    )
    commitment = wide.copy()
    if {"comprometimento_juros", "comprometimento_amortizacao"}.issubset(commitment.columns):
        commitment["comprometimento_total_derivado"] = sum_columns(
            commitment, ["comprometimento_juros", "comprometimento_amortizacao"]
        )
    employment = wide[[column for column in ["desocupacao"] if column in wide.columns]].copy()
    employment_change = _yoy_pp_frame(wide, ["desocupacao"])
    if "desocupacao" in employment_change:
        employment["retomada_emprego_derivada"] = employment_change["desocupacao"]
    employment.attrs["source_aliases"] = ["desocupacao"]
    _cards_em_grade([
        (
            line_figure(
                commitment,
                [
                    "comprometimento_amortizacao",
                    "comprometimento_juros",
                    "comprometimento_total_derivado",
                    "comprometimento_servico_ex_habitacional",
                    "endividamento_renda",
                ],
                title="Comprometimento de renda das famílias",
                y_title="% da renda",
                labels={"comprometimento_total_derivado": "Comprometimento total"},
                suffix="%",
                compacto=True,
                # Endividamento roda a 49,8% da renda e achatava as demais
                # séries, entre 5% e 29%, na base do gráfico.
                secundarios=["endividamento_renda"],
                y_title_secundario="% da renda",
            ),
            "sgs_comprometimento",
        ),
        (
            line_figure(
                employment,
                ["desocupacao", "retomada_emprego_derivada"],
                title="Taxa de desocupação e velocidade de retomada do emprego",
                y_title="% / variação em 12 meses (p.p.)",
                suffix="%",
                pp_aliases=["retomada_emprego_derivada"],
                labels={"retomada_emprego_derivada": "Variação da desocupação em 12 meses"},
                compacto=True,
            ),
            "sgs_emprego",
        ),
    ])


AVISO_QUEBRA_4966 = (
    "**Quebra em jan/25.** Até 2024, a Res. 2.682 levava à baixa a prejuízo por volta de 360 dias de atraso. "
    "Com a Res. 4.966, cada banco define quando baixa, e alguns passaram a manter a operação por até cerca de "
    "540 dias. A dívida vencida fica mais tempo na carteira: a inadimplência acima de 90 dias e a provisão sobem "
    "sem piora equivalente do crédito. Compare 2025 em diante com cautela contra 2024."
)


def _render_npl(wide: pd.DataFrame, get_cache_manager=None) -> None:
    # Sessões abertas antes da mudança do nome da visão SCR.
    if st.session_state.get("sgs_npl_subsection") == "Inadimplência SCR":
        st.session_state["sgs_npl_subsection"] = "Inad por Faixa de Renda"
    selected = st.segmented_control(
        "Visão de inadimplência",
        NPL_SUBSECTIONS,
        default=None if "sgs_npl_subsection" in st.session_state else NPL_SUBSECTIONS[0],
        key="sgs_npl_subsection",
    ) or NPL_SUBSECTIONS[0]
    st.info(AVISO_QUEBRA_4966, icon=":material/timeline:")
    if selected == "Inad por Faixa de Renda":
        if get_cache_manager is None:
            st.error("Gerenciador do cache SCR.data indisponível.")
            return
        from tabs.scr_inadimplencia_view import render_scr_inadimplencia

        render_scr_inadimplencia(get_cache_manager)
        return
    _render_npl_cards(_period_filter(wide), selected)


def _render_npl_cards(wide: pd.DataFrame, selected: str) -> None:
    """Cards de uma sub-aba de inadimplência, sem o seletor.

    Separado do render para que o deck completo monte as duas sub-abas sem
    passar pelo controle de tela.
    """
    if selected == "Cobertura e Provisionamento":
        _leitura("npl_cobertura", wide)
        provision = ["provisao_sfn", "provisao_publico", "provisao_privado_nacional", "provisao_estrangeiro"]
        coverage = pd.DataFrame(index=wide.index)
        pairs = {
            "cobertura_sfn_derivada": ("provisao_sfn", "inad_total"),
            "cobertura_publico_derivada": ("provisao_publico", "inad_publico"),
            "cobertura_privado_nacional_derivada": ("provisao_privado_nacional", "inad_privado_nacional"),
            "cobertura_estrangeiro_derivada": ("provisao_estrangeiro", "inad_estrangeiro"),
        }
        for alias, (provision_alias, npl_alias) in pairs.items():
            if {provision_alias, npl_alias}.issubset(wide.columns):
                coverage[alias] = coverage_ratio(wide[provision_alias], wide[npl_alias])
        coverage.attrs["source_aliases"] = [item for pair in pairs.values() for item in pair]
        _cards_em_grade([
            (
                line_figure(
                    wide, provision,
                    title="Nível de provisão",
                    y_title="% da carteira total",
                    suffix="%",
                    compacto=True,
                ),
                "sgs_provisao",
            ),
            (
                line_figure(
                    coverage, list(pairs),
                    title="Nível de cobertura (>90 dias)",
                    y_title="% da carteira inadimplente",
                    labels={
                        "cobertura_sfn_derivada": "SFN",
                        "cobertura_publico_derivada": "Público",
                        "cobertura_privado_nacional_derivada": "Privado nacional",
                        "cobertura_estrangeiro_derivada": "Estrangeiro",
                    },
                    suffix="%",
                    compacto=True,
                ),
                "sgs_cobertura",
            ),
        ])
        return

    _leitura("npl_pre_inad", wide)
    por_tomador = line_figure(
        wide, ["inad_total", "inad_pf", "inad_pj"], title="Inadimplência acima de 90 dias por tomador",
        labels={"inad_total": "SFN"}, y_title="% da carteira", suffix="%", compacto=True,
    )
    por_origem = line_figure(
        wide, ["inad_total", "inad_livre_total", "inad_direcionado_total"],
        title="Inadimplência acima de 90 dias por origem dos recursos",
        labels={"inad_total": "SFN", "inad_livre_total": "Livre", "inad_direcionado_total": "Direcionado"},
        y_title="% da carteira", suffix="%", compacto=True,
    )
    no_direcionado = line_figure(
        wide, ["inad_direcionado_total", "inad_direcionado_pf", "inad_direcionado_pj"],
        title="Inadimplência acima de 90 dias no crédito direcionado",
        labels={"inad_direcionado_total": "Total", "inad_direcionado_pf": "PF", "inad_direcionado_pj": "PJ"},
        y_title="% da carteira", suffix="%", compacto=True,
    )
    for figura in (por_tomador, por_origem, no_direcionado):
        figura.update_layout(meta={**figura.layout.meta, "source": "Banco Central · SGS", "source_footer": "Banco Central · SGS"})
    _cards_em_grade([(por_tomador, "sgs_inad_tomador"), (por_origem, "sgs_inad_origem")])
    aggregate = [
        "pre_inad_livre_pf", "inad_livre_pf", "pre_inad_livre_pj",
        "inad_livre_pj", "pre_inad_livre_total", "inad_livre_total",
    ]
    pf_pre = [
        "pre_inad_livre_pf_nao_consignado", "pre_inad_livre_pf_cheque",
        "pre_inad_livre_pf_cartao_total", "pre_inad_livre_pf_cartao_rotativo",
        "pre_inad_livre_pf_cartao_parcelado", "pre_inad_livre_pf_veiculos",
        "pre_inad_livre_pf_consignado", "pre_inad_direcionado_pf_imobiliario",
    ]
    pj_pre = [
        "pre_inad_livre_pj_conta_garantida", "pre_inad_livre_pj_capital_giro",
        "pre_inad_livre_pj_duplicatas",
    ]
    pf_npl = [
        "inad_livre_pf_nao_consignado", "inad_livre_pf_cheque", "inad_livre_pf_cartao_total",
        "inad_livre_pf_cartao_rotativo", "inad_livre_pf_cartao_parcelado", "inad_livre_pf_veiculos",
        "inad_livre_pf_consignado", "inad_direcionado_pf_imobiliario",
    ]
    pj_npl = [
        "inad_livre_pj_conta_garantida", "inad_livre_pj_capital_giro",
        "inad_livre_pj_duplicatas",
    ]
    # Primeiro o panorama; depois as pré-inadimplências juntas (PF, PJ) e as
    # inadimplências juntas (PF, PJ). O leitor compara pré com pré e inad com
    # inad sem atravessar a página.
    cards = [
        (
            line_figure(
                wide, aggregate,
                title="Pré-inadimplência (15–90d) e inadimplência (>90d) — recursos livres",
                y_title="% da carteira", suffix="%", compacto=True,
            ),
            "sgs_npl_aggregate",
        ),
        (no_direcionado, "sgs_inad_direcionado"),
    ]
    _cards_em_grade(cards)
    _cards_em_grade([
        (
            line_figure(
                wide, pf_pre, title="Produtos PF — pré-inadimplência",
                y_title="% da carteira", suffix="%", compacto=True,
            ),
            "sgs_npl_pf_pre",
        ),
        (
            line_figure(
                wide, pj_pre, title="Produtos PJ — pré-inadimplência",
                y_title="% da carteira", suffix="%", compacto=True,
            ),
            "sgs_npl_pj_pre",
        ),
        (
            line_figure(
                wide, pf_npl, title="Produtos PF — inadimplência",
                y_title="% da carteira", suffix="%", compacto=True,
            ),
            "sgs_npl_pf_inad",
        ),
        (
            line_figure(
                wide, pj_npl, title="Produtos PJ — inadimplência",
                y_title="% da carteira", suffix="%", compacto=True,
                # Desconto de recebíveis roda a 1% enquanto capital de giro
                # roda a 4%: no eixo único ele fica colado na base.
                secundarios=["inad_livre_pj_duplicatas"],
                y_title_secundario="% da carteira",
            ),
            "sgs_npl_pj_inad",
        ),
    ])


def _render_rates(wide: pd.DataFrame) -> None:
    # O benchmark CDI pode entrar no mês corrente antes das taxas de crédito.
    # O card termina na última competência publicada das taxas principais.
    referencias = [
        column for column in ("taxa_pf_livre", "taxa_pj_livre")
        if column in wide.columns
    ]
    if referencias:
        validas = wide[referencias].dropna(how="all")
        if not validas.empty:
            wide = wide.loc[wide.index <= validas.index.max()].copy()
    _leitura("taxas", wide)
    # Cartão rotativo roda a ~450% a.a. e imobiliário a ~11%: no mesmo eixo
    # linear, metade das séries vira uma linha reta colada na base. Os cards
    # são separados por ordem de grandeza da taxa.
    cards = [
        (
            "Taxa média PF — crédito com garantia",
            ["taxa_pf_imobiliario", "taxa_pf_veiculos", "taxa_pf_consignado"],
        ),
        (
            "Taxa média PF — crédito sem garantia",
            ["taxa_pf_cartao_total", "taxa_pf_nao_consignado", "taxa_pf_cheque"],
        ),
        ("Cartão — taxa média e parcelado", ["taxa_pf_cartao_total", "taxa_pf_cartao_parcelado"]),
        ("Cartão — rotativo", ["taxa_pf_cartao_rotativo"]),
        ("Taxa média PJ", ["taxa_pj_conta_garantida", "taxa_pj_capital_giro", "taxa_pj_duplicatas"]),
        ("Taxa e spread agregados", ["taxa_pf_livre", "spread_pf_livre", "taxa_pj_livre", "spread_pj_livre", "cdi_aa"]),
    ]
    aliases_yoy = ["taxa_pf_livre", "spread_pf_livre", "taxa_pj_livre", "spread_pj_livre"]
    cards.append(
        (
            "Ritmo de crescimento da taxa média e do spread médio",
            aliases_yoy,
        )
    )
    grade = [
        (
            line_figure(
                _yoy_pp_frame(wide, aliases) if title.startswith("Ritmo") else wide,
                aliases,
                title=title,
                y_title=("variação em 12 meses (p.p.)" if title.startswith("Ritmo")
                         else "% a.a. / p.p." if any(a.startswith("spread_") for a in aliases) else "% a.a."),
                pp_aliases=[a for a in aliases if a.startswith("spread_")],
                suffix="" if title.startswith("Ritmo") else "%",
                compacto=True,
            ),
            f"sgs_rates_{posicao}",
        )
        for posicao, (title, aliases) in enumerate(cards)
    ]
    _cards_em_grade(grade)


def _render_glossary(frame: pd.DataFrame, metadata: Mapping | None) -> None:
    st.markdown("#### Glossário e metodologia")
    glossary_section = st.segmented_control(
        "Conteúdo do glossário",
        ("Indicadores SGS", "SCR.data", "Mercado Imobiliário"),
        default="Indicadores SGS",
        key="sgs_credit_glossary_section",
    )
    if glossary_section == "Mercado Imobiliário":
        from tabs.mercado_imobiliario import GLOSSARY
        from utils.mercado_imobiliario import SOURCE_URL, METHODOLOGY_URL
        st.markdown(GLOSSARY)
        st.markdown(f"[Página do BCB]({SOURCE_URL}) · [Metodologia]({METHODOLOGY_URL})")
        return
    if glossary_section == "SCR.data":
        st.markdown(SCR_SECTIONS[0][0])
        st.markdown(SCR_SECTIONS[0][1])
        st.markdown(SCR_SECTIONS[1][0])
        st.markdown(SCR_SECTIONS[1][1])
        st.markdown(SCR_SECTIONS[2][0])
        st.markdown(SCR_SECTIONS[2][1])
        st.markdown(SCR_SOURCES)
        return

    rows = SGS_ROWS
    st.dataframe(
        pd.DataFrame(rows, columns=["Indicador", "Definição / fórmula", "Unidade"]),
        hide_index=True,
        width="stretch",
    )

    st.markdown("##### Leitura dos gráficos")
    st.markdown(SGS_READING)

    latest = pd.to_datetime(frame["data"], errors="coerce").max()
    latest_label = latest.strftime("%m/%Y") if pd.notna(latest) else "N/D"
    source = (metadata or {}).get("fonte") or "BCData/SGS"
    st.markdown("##### Fontes, cache e critérios de leitura")
    st.markdown(texto_criterios(latest_label, source))


@st.cache_data(ttl=3600, show_spinner=False)
def _competencia_publicada_no_bcb() -> str | None:
    """Última competência que o BCB já publicou, para comparar com o cache.

    Consulta leve, de uma série só, em uma tentativa. Sem resposta, levanta exceção
    para a falha não ficar guardada por uma hora.
    """
    from utils.consulta_externa import PRAZO_TELA
    from utils.ifdata_cache.sgs_credit import ultima_competencia_publicada
    from utils.sgs_credit_providers import BCBSGSProvider

    publicada = ultima_competencia_publicada(provider=BCBSGSProvider(timeout=PRAZO_TELA, max_attempts=1))
    if publicada is None:
        raise RuntimeError("SGS sem resposta")
    return publicada


def _aviso_de_defasagem(wide: pd.DataFrame) -> None:
    cache_ate = pd.DatetimeIndex(wide.index).max() if len(wide.index) else None
    if cache_ate is None:
        return
    from utils.consulta_externa import consultar

    publicada = consultar("sgs_competencia", _competencia_publicada_no_bcb)
    if not publicada:
        return
    publicada_ts = pd.Timestamp(f"{publicada}-01")
    if publicada_ts.to_period("M") > pd.Timestamp(cache_ate).to_period("M"):
        st.warning(
            f"O Banco Central já publicou **{formatar_competencia(publicada_ts)}**; "
            f"o cache desta seção está em **{formatar_competencia(cache_ate)}**. "
            "Rode a atualização em *Atualizar Base* para trazer o mês novo.",
            icon=":material/update:",
        )


def render_mercado_credito(cache, *, get_cache_manager=None) -> None:
    st.markdown(_ESTILO_SECAO, unsafe_allow_html=True)
    st.markdown(f"### {rotulo_menu(TITLE)}")
    render_module_help(TITLE)
    # Um link antigo (?menu=Crédito por Porte) já grava a área na sessão; passar também
    # o padrão faria o Streamlit avisar do conflito.
    padrao_area = None if "sgs_credit_main_section" in st.session_state else {
        "liquidez": "Liquidez e solvência", "porte": "Crédito SFN"}.get(st.query_params.get("area"), MAIN_SECTIONS[0])
    selected = st.segmented_control(
        "Área", MAIN_SECTIONS, default=padrao_area, key="sgs_credit_main_section",
    ) or MAIN_SECTIONS[0]
    if st.query_params.get("area") == "porte" and not st.session_state.get("_porte_area_aplicada"):
        st.session_state["_porte_area_aplicada"] = True
        st.session_state.setdefault("sgs_credit_subsection", SUBSECAO_PORTE)
    porte = _porte_selecionado(selected)
    from types import SimpleNamespace
    result = cache.carregar() if cache is not None else SimpleNamespace(sucesso=False, dados=None, metadata={}, mensagem="Cache SGS não registrado")
    sgs_available = result.sucesso and result.dados is not None and not result.dados.empty
    if not sgs_available and selected != "Mercado Imobiliário":
        st.warning("O cache SGS ainda não foi materializado ou publicado.")
        st.code(
            ".venv/bin/python tools/update_caches_cli.py --tipo mercado_credito_sgs --modo overwrite",
            language="bash",
        )
        if result.mensagem:
            st.caption(result.mensagem)
        return

    full_wide = _HistoriaCompartilhada(
        derive_credit_totals(to_wide(result.dados)) if sgs_available else None
    )

    # As duas fontes da seção têm calendários diferentes, e dentro do próprio
    # SGS o bloco de endividamento das famílias sai depois do de crédito.
    competencias = _competencias_por_fonte(full_wide)
    mostrar_competencias_credito = selected not in ("Mercado Imobiliário", "Liquidez e solvência") and not porte
    if competencias and mostrar_competencias_credito:
        st.caption(
            "Dados até "
            + "; ".join(
                f"**{formatar_competencia(data)}** ({rotulo})"
                for rotulo, data in competencias.items()
            )
        )
    if sgs_available and mostrar_competencias_credito:
        _aviso_de_defasagem(full_wide)

    # Os dois downloads ficam num popover: dois botões primários no topo
    # competiam com o conteúdo e ocupavam uma faixa inteira da página.
    _, coluna_export = st.columns([0.82, 0.18])
    with coluna_export:
        with st.popover("Exportar", width="stretch"):
            export_slot = st.container()
            deck_slot = st.container()
    figuras: list[go.Figure] = []
    imobiliario_context = None
    token = _EXPORT_FIGURES.set(figuras)
    try:
        if selected == "Mercado Imobiliário":
            from tabs.mercado_imobiliario import render as render_imobiliario
            imobiliario_context = render_imobiliario(get_cache_manager)
        elif selected == "Crédito SFN":
            subsecao = _credit_subsection_control()
            if subsecao == SUBSECAO_PORTE:
                from tabs.credito_porte import render_credito_porte
                render_credito_porte(get_cache_manager, export_slot=export_slot,
                                     registrar_figura=figuras.append)
            else:
                _render_credit(_period_filter(full_wide), subsecao)
        elif selected == "Tabela Mensal":
            _render_tabela_mensal(_period_filter(full_wide))
        elif selected == "Situação dos Agentes":
            _render_situation(_period_filter(full_wide))
        elif selected == "Inadimplência e Provisionamento":
            _render_npl(full_wide, get_cache_manager)
        elif selected == "Taxas de Juros e Spread":
            _render_rates(_period_filter(full_wide))
        elif selected == "Liquidez e solvência":
            _render_liquidez_solvencia(_period_filter(full_wide))
        elif selected == "Glossário":
            _render_glossary(result.dados, result.metadata)
        else:
            _render_concessoes(_period_filter(full_wide))
    finally:
        _EXPORT_FIGURES.reset(token)

    with deck_slot:
        if sgs_available:
            _botao_deck_completo(
                _period_filter_silencioso(full_wide), get_cache_manager, metadata=result.metadata,
                imobiliario_options=imobiliario_context["options"] if imobiliario_context else None,
            )
    if imobiliario_context:
        from tabs.mercado_imobiliario import render_download
        with export_slot:
            render_download(imobiliario_context)

    if figuras:
        from utils.sgs_credit_pptx_export import exportar_figuras_pptx

        detalhe = ""
        if selected == "Crédito SFN":
            detalhe = str(st.session_state.get("sgs_credit_subsection") or "")
        elif selected == "Inadimplência e Provisionamento":
            detalhe = str(st.session_state.get("sgs_npl_subsection") or "")
        elif selected == "Mercado Imobiliário":
            detalhe = str(st.session_state.get("imob_section") or "")
        pagina = " · ".join(item for item in (selected, detalhe) if item)
        blob, meta_export = exportar_figuras_pptx(
            figuras,
            titulo_deck=f"{rotulo_menu(TITLE)} · {pagina}",
        )
        with export_slot:
            st.download_button(
                f"Baixar {meta_export['paineis']} gráficos desta aba em PPTX",
                data=blob,
                file_name="estatisticas_credito_bc.pptx",
                mime=(
                    "application/vnd.openxmlformats-officedocument."
                    "presentationml.presentation"
                ),
                key=f"sgs_pptx_{selected}_{detalhe}",
                width="stretch",
                help=(
                    "Gráficos Office nativos e editáveis, "
                    f"até {meta_export['paineis_por_slide']} por slide."
                ),
            )
