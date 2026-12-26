"""Carteira 4.966 · Estágios: estágios da Res. 4.966 no balancete 4060, com escopo consistente.

O cálculo está em ``utils/estagios_4060.py`` e lê o 4060 prudencial já publicado em
``data/bundled/bloprudencial``. O índice divide os problemáticos (Estágio 3 mais problemáticos da
metodologia simplificada) pelo total classificado em estágios, os dois com o mesmo escopo.
"""
from __future__ import annotations

from html import escape
from io import BytesIO
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils import estagios_4060 as E
from utils.sgs_credit_analytics import aplicar_estilo, formatar_numero
from utils.tc_design import css_datas_grafico

PLOTLY_CONFIG = {"displayModeBar": False, "displaylogo": False, "responsive": True}
COR_CONGLOMERADO, COR_SISTEMA = "#1F6FC5", "#9AA5AE"
MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
LINHAS_RANKING = 25
NOTAS = """
**Escopo.** As contas de estágio (3.3.1 do Cosif) classificam todos os instrumentos sujeitos à perda
esperada da Res. CMN 4.966: crédito, aplicações interfinanceiras, títulos de dívida, outros ativos
financeiros, garantias prestadas e compromissos não canceláveis. Por isso, o índice divide o saldo
dos instrumentos problemáticos pelo total classificado em estágios.

**Metodologia simplificada.** S4 e S5 não abrem Estágio 1, 2 e 3. Eles classificam em não
problemáticos (3.3.1.40) e problemáticos (3.3.1.50), como prevê o art. 50 da Res. 4.966. Os
problemáticos da simplificada entram no índice junto com o Estágio 3. O Estágio 2 só existe na
metodologia completa, então a sua participação usa como base a parcela completa. Alguns
conglomerados usam as duas metodologias ao mesmo tempo (marcados como mista).

**Limitação.** Como o 4060 público vai até o 4º nível do Cosif, não é possível separar crédito de
títulos em cada estágio. Títulos ou garantias problemáticas elevam o saldo do Estágio 3 em relação
ao de crédito. Aplicações interfinanceiras e títulos públicos podem reduzir o índice em relação
ao calculado apenas sobre a carteira de crédito.

**Conferência.** Em jun/26, o Estágio 3 do 4060 ficou entre 0,94× e 1,14× dos ativos problemáticos
da tabela CR1 do Pilar 3 (mesmo conglomerado prudencial) em 10 dos 11 bancos da tabela abaixo, com exceção da Toyota.
"""


# =============================================================================
# DADOS E FORMATAÇÃO
# =============================================================================


@st.cache_data(show_spinner=False)
def _quadro(versao: float) -> pd.DataFrame:
    return E.carregar()


def _carregar() -> pd.DataFrame:
    return _quadro(E.ARQUIVO.stat().st_mtime)


def rotulo_mes(aaaamm: str) -> str:
    return f"{MESES[int(aaaamm[4:]) - 1]}/{aaaamm[2:4]}"


def nome_curto(nome: str) -> str:
    return nome.removesuffix(" - PRUDENCIAL").strip()


def _bi(valor) -> str:
    return "N/D" if valor is None or pd.isna(valor) else formatar_numero(valor / 1e9, 1)


def _pct(valor, casas: int = 1) -> str:
    return "N/D" if valor is None or pd.isna(valor) else formatar_numero(valor * 100, casas, "%")


def _pp(valor) -> str:
    if valor is None or pd.isna(valor):
        return "N/D"
    arredondado = round(float(valor) * 100, 1)
    if arredondado == 0:
        return "0,0"
    return formatar_numero(arredondado, 1) if arredondado < 0 else f"+{formatar_numero(arredondado, 1)}"


def _valor_grande(valor: float) -> str:
    if pd.isna(valor):
        return "N/D"
    return f"R$ {formatar_numero(valor / 1e12, 1)} tri" if valor >= 1e12 else f"R$ {_bi(valor)} bi"


# =============================================================================
# BLOCOS
# =============================================================================


def _frase(posicao: pd.DataFrame, mes: str) -> str:
    r = E.resumo(posicao)
    return (
        f'<p class="est-frase">Em <b>{rotulo_mes(mes)}</b>, {r["conglomerados"]} conglomerados prudenciais '
        f'classificaram <b>{_valor_grande(r["total"])}</b> em estágios. Os problemáticos somam '
        f'<b>{_valor_grande(r["problematicos"])}</b>, ou <b>{_pct(r["indice"])}</b> do total. '
        f'{r["simplificada"]} usam só a metodologia simplificada e {r["mista"]} usam as duas.</p>'
    )


def _tabela(posicao: pd.DataFrame, mes: str) -> str:
    linhas = []
    for nome, r in posicao.head(LINHAS_RANKING).iterrows():
        metodo = "" if r.metodologia == "Completa" else f'<span class="est-metodo">{r.metodologia.lower()}</span>'
        linhas.append(
            f'<tr><th scope="row">{escape(nome_curto(nome))}{metodo}</th>'
            f"<td>{_bi(r.total)}</td><td>{_bi(r.problematicos)}</td>"
            f'<td class="est-forte">{_pct(r.indice_problematicos)}</td>'
            f"<td>{_pp(r.var_12m)}</td><td>{_pct(r.indice_e2)}</td></tr>"
        )
    cab = "".join(f'<th scope="col">{c}</th>' for c in (
        "Conglomerado", "Total em estágios", "Problemáticos", "% problemáticos", "Δ 12 meses (p.p.)",
        "Estágio 2 (% da completa)"))
    return (
        '<div class="est-rolagem"><table class="est-tabela">'
        f"<caption>Maiores {LINHAS_RANKING} por total em estágios · {rotulo_mes(mes)} · R$ bi</caption>"
        f"<thead><tr>{cab}</tr></thead><tbody>{''.join(linhas)}</tbody></table></div>"
        f'<p class="est-nota">Problemáticos = Estágio 3 + problemáticos da metodologia simplificada. '
        f"O sistema inclui {len(posicao)} conglomerados.</p>"
    )


def _sistema(quadro: pd.DataFrame) -> pd.Series:
    soma = quadro.groupby("mes")[["problematicos", "total"]].sum()
    incompleto = quadro.problematicos.isna().groupby(quadro.mes).any()
    return (soma.problematicos / soma.total).mask(incompleto)


def _grafico(serie: pd.DataFrame, sistema: pd.Series, nome: str) -> go.Figure:
    fig = go.Figure()
    x_sis = [rotulo_mes(m) for m in sistema.index]
    fig.add_trace(go.Scatter(x=x_sis, y=sistema.values, name="Sistema", mode="lines",
                             line=dict(color=COR_SISTEMA, width=2, dash="dot"),
                             hovertemplate="Sistema: %{y:.2%}<extra></extra>"))
    fig.add_trace(go.Scatter(x=[rotulo_mes(m) for m in serie.mes], y=serie.indice_problematicos,
                             name=nome, mode="lines+markers", line=dict(color=COR_CONGLOMERADO, width=2),
                             marker=dict(size=6), hovertemplate=f"{escape(nome)}: %{{y:.2%}}<extra></extra>"))
    aplicar_estilo(fig, title="Problemáticos sobre o total em estágios", y_title="", height=320, legenda=False)
    fig.update_yaxes(tickformat=".1%", rangemode="tozero")
    # Um rótulo por trimestre: os meses todos não cabem no eixo.
    fig.update_xaxes(categoryorder="array", categoryarray=x_sis, tickmode="array",
                     tickvals=[r for r in x_sis if r[:3] in {"mar", "jun", "set", "dez"}])
    fig.update_layout(separators=",.", hovermode="x unified", title_text=None,
                      margin={"t": 12, "l": 56, "r": 16, "autoexpand": True},
                      hoverlabel={"bgcolor": "#FFFFFF", "bordercolor": "#D5DCE2",
                                  "font": {"family": "IBM Plex Sans, Arial, sans-serif", "size": 12,
                                           "color": "#26313B"}})
    return fig


def _legenda(nome: str) -> str:
    return (
        '<ul class="est-legenda" aria-label="Legenda do gráfico">'
        f'<li><span class="est-traco" style="--cor:{COR_CONGLOMERADO}"></span>{escape(nome)}</li>'
        f'<li><span class="est-traco est-pontilhado" style="--cor:{COR_SISTEMA}"></span>Sistema</li></ul>'
    )


def _historico(serie: pd.DataFrame) -> pd.DataFrame:
    """Contas e índices do conglomerado, com os meses nas colunas."""
    linhas = [
        ("Estágio 1", "e1", "bi"), ("Estágio 2", "e2", "bi"), ("Estágio 3", "e3", "bi"),
        ("Simplificada: não problemáticos", "simpl_nao_problematicos", "bi"),
        ("Simplificada: problemáticos", "simpl_problematicos", "bi"),
        ("Total em estágios", "total", "bi"), ("Problemáticos", "problematicos", "bi"),
        ("% problemáticos", "indice_problematicos", "pct"), ("Estágio 2 (% da completa)", "indice_e2", "pct"),
    ]
    linhas = [ln for ln in linhas if ln[2] == "pct" or serie[ln[1]].notna().any()]
    fmt = {"bi": _bi, "pct": _pct}
    dados = {rotulo_mes(r.mes): [fmt[tipo](r[campo]) for _, campo, tipo in linhas] for _, r in serie.iterrows()}
    return pd.DataFrame(dados, index=[rot for rot, _, _ in linhas])


def _historico_html(tabela: pd.DataFrame) -> str:
    destaques = {"Total em estágios", "% problemáticos"}
    cab = "".join(f'<th scope="col">{c}</th>' for c in tabela.columns)
    corpo = []
    for rotulo, valores in tabela.iterrows():
        classe = ' class="est-destaque"' if rotulo in destaques else ""
        celulas = "".join(f"<td>{escape(str(v))}</td>" for v in valores)
        corpo.append(f'<tr{classe}><th scope="row">{escape(rotulo)}</th>{celulas}</tr>')
    return ('<div class="est-rolagem"><table class="est-tabela est-historico"><caption>Por mês · R$ bi</caption>'
            f'<thead><tr><th scope="col"></th>{cab}</tr></thead><tbody>{"".join(corpo)}</tbody></table></div>')


def _serie(quadro: pd.DataFrame, mes: str, escolhido: str) -> pd.DataFrame:
    codigo = quadro.loc[quadro.mes.eq(mes) & quadro.conglomerado.eq(escolhido), "codigo"].item()
    return quadro[quadro.codigo.eq(codigo) & quadro.mes.le(mes)].sort_values("mes")


def _planilha(quadro: pd.DataFrame, mes: str, escolhido: str | None = None) -> bytes:
    colunas = {
        "conglomerado": "Conglomerado", "mes": "Mês", "metodologia": "Metodologia", "e1": "Estágio 1 (3311)",
        "e2": "Estágio 2 (3312)", "e3": "Estágio 3 (3313)", "simpl_nao_problematicos": "Simplificada não probl. (3314)",
        "simpl_problematicos": "Simplificada probl. (3315)", "total": "Total em estágios (3310)",
        "problematicos": "Problemáticos", "indice_problematicos": "% problemáticos",
        "indice_e2": "Estágio 2 / completa", "documento": "Documento",
    }
    posicao = E.posicao(quadro, mes).head(LINHAS_RANKING).reset_index()
    historico = _serie(quadro, mes, escolhido or posicao.conglomerado.iloc[0]).tail(12)
    posicao["var_12m"] *= 100
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as escritor:
        posicao[list(colunas) + ["var_12m"]].rename(columns={**colunas, "var_12m": "Δ 12 meses (p.p.)"}).to_excel(
            escritor, sheet_name=f"Posição {mes}", index=False)
        historico[list(colunas)].rename(columns=colunas).to_excel(
            escritor, sheet_name="Série mensal", index=False)
        pd.DataFrame({"Notas": [p.strip() for p in NOTAS.strip().split("\n\n")]}).to_excel(
            escritor, sheet_name="Notas", index=False)
        for aba in escritor.sheets.values():
            aba.freeze_panes = "B2"
            for coluna in aba.columns:
                aba.column_dimensions[coluna[0].column_letter].width = 20
                if coluna[0].value in {"% problemáticos", "Estágio 2 / completa", "Δ 12 meses (p.p.)"}:
                    for celula in coluna[1:]:
                        celula.number_format = '0.0" p.p."' if coluna[0].value == "Δ 12 meses (p.p.)" else "0.0%"
        escritor.sheets["Notas"].column_dimensions["A"].width = 120
    return buffer.getvalue()


def _conferencia() -> str:
    linhas = "".join(
        f'<tr><th scope="row">{escape(nome)}</th><td>{formatar_numero(e3, 0)}</td><td>{formatar_numero(cr1, 0)}</td>'
        f"<td>{formatar_numero(e3 / cr1, 2, '×')}</td></tr>"
        for nome, e3, cr1 in E.CONFERENCIA_CR1_JUN26
    )
    return ('<div class="est-rolagem"><table class="est-tabela est-conferencia">'
            "<caption>Estágio 3 do 4060 × problemáticos da CR1 · jun/26 · R$ mi</caption>"
            '<thead><tr><th scope="col">Conglomerado</th><th scope="col">4060</th><th scope="col">CR1</th>'
            f'<th scope="col">4060 ÷ CR1</th></tr></thead><tbody>{linhas}</tbody></table></div>')


# =============================================================================
# PÁGINA
# =============================================================================


def render() -> None:
    st.html(Path(__file__).with_suffix(".css"))
    try:
        quadro = _carregar()
    except FileNotFoundError:
        st.warning("O balancete 4060 prudencial está indisponível.")
        return
    meses = sorted(quadro.mes.unique(), reverse=True)
    with st.container(key="est_pagina"):
        st.caption(f"Estágios da Res. 4.966 no balancete Cosif 4060 · Mensal · Conglomerado prudencial · "
                   f"{rotulo_mes(meses[-1])} a {rotulo_mes(meses[0])}.")
        mes = st.selectbox("Mês", meses, format_func=rotulo_mes, key="est_mes", width=140)
        posicao = E.posicao(quadro, mes)
        st.html(_frase(posicao, mes))
        st.html(_tabela(posicao, mes))

        st.html('<h4 class="est-subtitulo">Por conglomerado</h4>')
        nomes = posicao.index.tolist()
        escolhido = st.selectbox("Conglomerado", nomes, format_func=nome_curto, key="est_conglomerado", width=320)
        serie = _serie(quadro, mes, escolhido)
        sistema = _sistema(quadro[quadro.mes <= mes])
        fig = _grafico(serie, sistema, nome_curto(escolhido))
        st.html('<h4 class="est-grafico-titulo">Problemáticos sobre o total em estágios</h4>'
                + _legenda(nome_curto(escolhido)) + css_datas_grafico(fig, "est_grafico"))
        st.plotly_chart(fig, config=PLOTLY_CONFIG, theme=None, key="est_grafico", width="stretch")
        st.html(_historico_html(_historico(serie.tail(12))))

        st.download_button(
            "Estágios em Excel", data=lambda: _planilha(quadro, mes, escolhido), file_name=f"estagios_4060_{mes}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            icon=":material/download:", on_click="ignore", key="est_excel")
        with st.expander("Escopo, metodologia e conferência"):
            st.markdown(NOTAS)
            st.html(_conferencia())
