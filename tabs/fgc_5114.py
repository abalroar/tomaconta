"""FGC · Res. CMN 5.114 e 5.295: ranking, gatilhos e trilha de cálculo por instituição.

O cálculo está em ``utils/fgc_5114.py``; os insumos (IF.data Passivo individual e
AR/VR do 4010) ficam em ``data/bundled/fgc_5114/insumos.json`` e são atualizados por
``scripts/atualizar_fgc_5114.py``.
"""
from __future__ import annotations

from html import escape
from math import log10
from io import BytesIO
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils import fgc_5114 as F
from utils.sgs_credit_analytics import aplicar_estilo, formatar_numero
from utils.ui_help import render_module_help

PLOTLY_CONFIG = {"displayModeBar": False, "displaylogo": False, "responsive": True}
COR_STATUS = {"Desenquadrado": "#B3261E", "Monitorar": "#A15C00", "Enquadrado": "#5C6873"}
COR_VR, COR_PLA, COR_CR = "#1F6FC5", "#EC7000", "#00A383"
METODOLOGIA = """
**Perímetro.** Balancete individual por CNPJ base (Comunicado 36.763). Cada instituição de um
grupo entra separada. O universo são as 35 instituições do estudo de referência das resoluções;
cada uma entra na apuração a partir do trimestre em que passou a ser acompanhada.

**Insumos.** IF.data, Passivo das instituições individuais: depósitos interfinanceiros (a3), a prazo
(a4), LCI (c1), LCA (c2), captações (e) e patrimônio líquido. As contas são lidas pelo código, porque
o leiaute muda em mar/25 (o PL era a coluna *i* e passa a ser a *j*). A partir de jun/26, o balancete
4010 traz o VR (9.8.2.25) e o AR (3.8.2.20) reportados.

**VR.** Reportado no 4010 quando existe; antes de jun/26, ou quando a instituição não reporta,
VR estimado = a4 + c1 + c2. A troca de fonte em jun/26 muda o nível do VR de várias instituições.

**CR e PLA.** CR = e − a3; PLA = patrimônio líquido. A partir de jun/24 vale o maior entre o trimestre
e a média dos quatro trimestres **anteriores**. A média do CR exige os quatro; a do PLA usa os que
houver (um a quatro). A coluna (e) perde os instrumentos elegíveis a capital em mar/25 e o CR
herda essa quebra.

**Gatilhos.** I: VR > 6 × PLA e VR > 80% do CR. II: VR > 10 × PLA. III: VR > AR (só com AR reportado).
Só o gatilho I define o status.

**MA TPF.** Excedente = mín(5 × (VR − 0,8 × CR), VR − 6 × PLA). A base é o excedente de dez/23,
proxy de 30/11/2023. MA (i) = máx(excedente − f_n × base, 0) a partir de jun/24. No cenário com a
Res. 5.295 entram também f'_n × (VR − 10 × PLA) e f'_n × (VR − AR); f'_n é zero até jun/26.
Os fatores seguem o semestre que contém a data-base.

**Conferência.** O cálculo reproduz o painel público de referência sobre as duas resoluções
(metodologia v1.1.0) em todos os valores de VR, excedente, MA TPF, gatilhos e status das 352
combinações de instituição e data-base. CR e PLA efetivos diferem em seis casos, em que o IF.data
foi reenviado depois da coleta daquele painel. Esta tela também preenche trimestres que o painel não
gravou (Pine em jun/25 e Clássico em mar/26), o que pode mudar as médias seguintes dessas duas.

**Fora do escopo.** A contribuição adicional ao FGC (art. 3º) e as deduções de partes ligadas e
cessões do CR. O PLA é só o patrimônio líquido, sem os demais ajustes da Res. BCB 572.
"""


# =============================================================================
# DADOS
# =============================================================================


@st.cache_data(show_spinner=False)
def _apuracao(_versao: float) -> tuple[pd.DataFrame, dict]:
    insumos = F.carregar_insumos()
    return F.apurar(insumos), insumos.get("meta", {})


def _carregar() -> tuple[pd.DataFrame, dict]:
    return _apuracao(F.ARQUIVO.stat().st_mtime)


# =============================================================================
# FORMATAÇÃO
# =============================================================================


def _bi(valor) -> str:
    if valor is None or pd.isna(valor):
        return "—"
    return formatar_numero(valor / 1e9, 2)


def _vezes(valor) -> str:
    return "—" if valor is None or pd.isna(valor) else formatar_numero(valor, 1, "×")


def _pct(valor) -> str:
    return "—" if valor is None or pd.isna(valor) else formatar_numero(valor * 100, 0, "%")


def _status_html(texto: str) -> str:
    chave = texto.split(" (")[0]
    if chave == "Enquadrado":
        return '<span class="fgc-status fgc-ok">Enquadrado</span>'
    return (f'<span class="fgc-status" style="--cor:{COR_STATUS[chave]}">'
            f'<span class="fgc-ponto" aria-hidden="true"></span>{chave}</span>')


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


# =============================================================================
# BLOCOS
# =============================================================================


def _frase(posicao: pd.DataFrame, data_base: str, cenario: str) -> str:
    st_col, ma_col = f"status_{cenario}", f"ma_{cenario}"
    total = len(posicao)
    desenq = posicao[posicao[st_col].str.startswith("Desenquadrado")].sort_values(ma_col, ascending=False)
    monitorar = posicao[posicao[st_col].str.startswith("Monitorar")]
    estimados = int((posicao["vr_origem"] == "estimado").sum())
    partes = [f"Em <b>{F.rotulo(data_base)}</b>, "]
    if desenq.empty:
        partes.append(f"nenhuma das {total} instituições está desenquadrada")
    else:
        nomes = [f"{escape(r.nome)} ({_bi(r[ma_col])})" for _, r in desenq.iterrows()]
        lista = nomes[0] if len(nomes) == 1 else ", ".join(nomes[:-1]) + " e " + nomes[-1]
        partes.append(
            f"<b>{_plural(len(desenq), 'instituição', 'instituições')}</b> de {total} "
            f"{'está desenquadrada' if len(desenq) == 1 else 'estão desenquadradas'}, com MA TPF de "
            f"<b>R$ {_bi(desenq[ma_col].sum())} bi</b>: {lista}")
    if not monitorar.empty:
        partes.append(f". {_plural(len(monitorar), 'outra aciona', 'outras acionam')} o gatilho I sem MA a alocar")
    partes.append(". ")
    if data_base >= F.INICIO_4010:
        partes.append(f"VR do balancete 4010 para {total - estimados}; estimado pelo IF.data para {estimados}.")
    else:
        partes.append("Antes de jun/26 todo VR é estimado pelo IF.data (a4 + c1 + c2).")
    return f'<p class="fgc-frase">{"".join(partes)}</p>'


def _ordenar(posicao: pd.DataFrame, cenario: str) -> pd.DataFrame:
    return posicao.sort_values([f"ma_{cenario}", "vr_cr"], ascending=[False, False], na_position="last")


def _tabela(posicao: pd.DataFrame, cenario: str, data_base: str) -> str:
    com_ar = data_base >= F.INICIO_4010
    cab = ["Instituição", "VR", "VR/PLA", "VR/CR"] + (["VR/AR"] if com_ar else []) + ["MA TPF", "Status"]
    linhas = []
    for _, r in _ordenar(posicao, cenario).iterrows():
        origem = '<sup class="fgc-estimado" title="VR estimado pelo IF.data">e</sup>' if r.vr_origem == "estimado" else ""
        forte_pla = ' class="fgc-acima"' if r.vr_pla and r.vr_pla > 6 else ""
        forte_cr = ' class="fgc-acima"' if r.vr_cr and r.vr_cr > .8 else ""
        celulas = [f"<td>{_bi(r.vr)}{origem}</td>", f"<td{forte_pla}>{_vezes(r.vr_pla)}</td>",
                   f"<td{forte_cr}>{_pct(r.vr_cr)}</td>"]
        if com_ar:
            forte_ar = ' class="fgc-acima"' if r.vr_ar and r.vr_ar > 1 else ""
            celulas.append(f"<td{forte_ar}>{_pct(r.vr_ar)}</td>")
        ma = r[f"ma_{cenario}"]
        celulas.append(f"<td>{_bi(ma) if ma > 0 else '—'}</td>")
        celulas.append(f'<td class="fgc-col-status">{_status_html(r[f"status_{cenario}"])}</td>')
        linhas.append(f'<tr><th scope="row">{escape(r.nome)}</th>{"".join(celulas)}</tr>')
    cabecalho = "".join(f'<th scope="col">{c}</th>' for c in cab)
    return (
        '<div class="fgc-rolagem"><table class="fgc-tabela fgc-ranking">'
        f'<caption>Ranking por MA TPF · {F.rotulo(data_base)} · R$ bi</caption>'
        f"<thead><tr>{cabecalho}</tr></thead><tbody>{''.join(linhas)}</tbody></table></div>"
        '<p class="fgc-nota"><sup>e</sup> VR estimado pelo IF.data. Em negrito, as razões acima do limite: '
        "6× o PLA, 80% do CR e 100% do AR.</p>"
    )


def _mostrar(fig: go.Figure, chave: str, unidade: str = "", extra: str = "") -> None:
    """Título em HTML, na tipografia da página; o Plotly fica só com a área do gráfico."""
    sufixo = f'<span class="fgc-unidade">{escape(unidade)}</span>' if unidade else ""
    st.html(f'<h4 class="fgc-grafico-titulo">{escape(fig.layout.meta["chart_title"])}{sufixo}</h4>{extra}')
    fig.update_layout(title_text=None, margin={"t": 12, "l": 56, "r": 16, "autoexpand": True},
                      hoverlabel={"bgcolor": "#FFFFFF", "bordercolor": "#D5DCE2",
                                  "font": {"family": "IBM Plex Sans, Arial, sans-serif", "size": 12,
                                           "color": "#26313B"}})
    st.plotly_chart(fig, config=PLOTLY_CONFIG, theme=None, key=chave, width="stretch")


def _legenda_status(posicao: pd.DataFrame, cenario: str) -> str:
    grupos = posicao[f"status_{cenario}"].str.split(" (", regex=False).str[0].value_counts()
    itens = []
    for grupo in ("Desenquadrado", "Monitorar", "Enquadrado"):
        if grupo in grupos:
            cor = COR_STATUS[grupo] if grupo != "Enquadrado" else "#9AA5AE"
            itens.append(f'<li><span class="fgc-ponto" style="background:{cor}"></span>{grupo} ({grupos[grupo]})</li>')
    return f'<ul class="fgc-legenda" aria-label="Legenda do gráfico">{"".join(itens)}</ul>'


def _dispersao(posicao: pd.DataFrame, cenario: str, data_base: str) -> go.Figure:
    fig = go.Figure()
    quadro = posicao.dropna(subset=["vr_pla", "vr_cr"]).copy()
    quadro["grupo"] = quadro[f"status_{cenario}"].str.split(" (", regex=False).str[0]
    teto_y = max(1.1, float(quadro["vr_cr"].max()) * 1.08)
    teto_x = max(14.0, float(quadro["vr_pla"].max()) * 1.35)
    fig.add_shape(type="rect", x0=6, x1=teto_x, y0=.8, y1=teto_y, line_width=0,
                  fillcolor="rgba(179,38,30,0.05)", layer="below")
    for x, texto in ((6, "6× PLA"), (10, "10× PLA")):
        fig.add_vline(x=x, line=dict(color="#9AA5AE", width=1, dash="dot"))
        fig.add_annotation(x=x, y=teto_y, text=texto, showarrow=False, yanchor="top", xanchor="left",
                           xshift=4, font=dict(size=11, color="#5C6873"))
    fig.add_hline(y=.8, line=dict(color="#9AA5AE", width=1, dash="dot"))
    fig.add_annotation(x=0, xref="paper", y=.8, text="80% do CR", showarrow=False, yanchor="top",
                       xanchor="left", font=dict(size=11, color="#5C6873"))
    for grupo in ("Enquadrado", "Monitorar", "Desenquadrado"):
        parte = quadro[quadro["grupo"] == grupo].sort_values("vr_cr", ascending=False)
        if parte.empty:
            continue
        if grupo == "Enquadrado":
            rotular = set(parte[(parte.vr_pla > 8) | (parte.vr_cr > .75)].nome)
            posicoes = ["top left" if x > 12 else "middle right" for x in parte.vr_pla]
        else:
            rotular = set(parte.nome)
            # Os desenquadrados costumam ficar colados: alterna em cima, ao lado e embaixo.
            posicoes = [("top center", "middle right", "bottom center")[i % 3] for i in range(len(parte))]
        fig.add_trace(go.Scatter(
            x=parte.vr_pla, y=parte.vr_cr, mode="markers+text", name=grupo,
            text=[n if n in rotular else "" for n in parte.nome], textposition=posicoes,
            textfont=dict(size=11, color="#26313B"),
            marker=dict(size=10 if grupo != "Enquadrado" else 7,
                        color=COR_STATUS[grupo] if grupo != "Enquadrado" else "#9AA5AE",
                        line=dict(color="#FFFFFF", width=1.5)),
            customdata=parte[["nome", "vr"]].assign(vr=parte.vr / 1e9).values,
            hovertemplate="<b>%{customdata[0]}</b><br>VR/PLA %{x:.1f}×<br>VR/CR %{y:.0%}"
                          "<br>VR R$ %{customdata[1]:,.2f} bi<extra></extra>",
        ))
    aplicar_estilo(fig, title=f"Distância aos limites do gatilho I · {F.rotulo(data_base)}", y_title="",
                   height=420, legenda=False)
    fig.update_xaxes(type="log", range=[log10(.5), log10(teto_x)],
                     title_text="VR / PLA efetivo, escala log", tickvals=[1, 2, 4, 6, 10, 20],
                     ticktext=["1×", "2×", "4×", "6×", "10×", "20×"])
    fig.update_yaxes(range=[0, teto_y], tickformat=".0%", title_text="VR / CR efetivo")
    fig.update_layout(separators=",.")
    return fig


def _trilha(serie: pd.DataFrame, cenario: str) -> pd.DataFrame:
    """Passo a passo do cálculo, com as data-bases nas colunas."""
    ma = f"ma_{cenario}"
    linhas = [
        ("VR estimado (a4 + c1 + c2)", "vr_estimado", "bi"), ("VR reportado no 4010", "vr_reportado", "bi"),
        ("VR usado", "vr", "bi"), ("CR do trimestre (e − a3)", "cr", "bi"),
        ("Média do CR nos 4 trimestres anteriores", "cr_media", "bi"), ("CR efetivo", "cr_efetivo", "bi"),
        ("PLA do trimestre", "pla", "bi"), ("Média do PLA nos trimestres anteriores", "pla_media", "bi"),
        ("PLA efetivo", "pla_efetivo", "bi"), ("AR reportado no 4010", "ar", "bi"),
        ("VR / PLA", "vr_pla", "x"), ("VR / CR", "vr_cr", "pct"), ("VR / AR", "vr_ar", "pct"),
        ("Gatilho I (> 6× PLA e > 80% do CR)", "gatilho_i", "sim"), ("Gatilho II (> 10× PLA)", "gatilho_ii", "sim"),
        ("Gatilho III (> AR)", "gatilho_iii", "sim"), ("VR excedente", "excedente", "bi"),
        ("Base: excedente de dez/23", "base", "bi"), ("f_n", "f_n", "fator"), ("f'_n", "f_linha_n", "fator"),
        ("MA TPF", ma, "bi"), ("Status", f"status_{cenario}", "texto"),
    ]
    fmt = {"bi": _bi, "x": _vezes, "pct": _pct, "texto": lambda v: v.split(" (")[0],
           "fator": lambda v: formatar_numero(v, 3), "sim": lambda v: "—" if v is None or pd.isna(v) else ("Sim" if v else "Não")}
    tabela = {F.rotulo(r.data_base): [fmt[tipo](r[campo]) for _, campo, tipo in linhas] for _, r in serie.iterrows()}
    return pd.DataFrame(tabela, index=[rot for rot, _, _ in linhas])


def _trilha_html(trilha: pd.DataFrame) -> str:
    destaques = {"VR usado", "CR efetivo", "PLA efetivo", "MA TPF", "Status"}
    cab = "".join(f'<th scope="col">{c}</th>' for c in trilha.columns)
    corpo = []
    for rotulo_linha, valores in trilha.iterrows():
        classe = ' class="fgc-destaque"' if rotulo_linha in destaques else ""
        celulas = "".join(f"<td>{escape(str(v))}</td>" for v in valores)
        corpo.append(f'<tr{classe}><th scope="row">{escape(rotulo_linha)}</th>{celulas}</tr>')
    return (f'<div class="fgc-rolagem"><table class="fgc-tabela fgc-trilha"><caption>Trilha do cálculo · R$ bi</caption>'
            f'<thead><tr><th scope="col"></th>{cab}</tr></thead><tbody>{"".join(corpo)}</tbody></table></div>')


def _grafico_limites(serie: pd.DataFrame, nome: str) -> go.Figure:
    x = [F.rotulo(t) for t in serie.data_base]
    fig = go.Figure()
    for rotulo_serie, valores, cor, tracejado in (
        ("VR", serie.vr, COR_VR, None),
        ("6× PLA efetivo", 6 * serie.pla_efetivo, COR_PLA, "dash"),
        ("80% do CR efetivo", .8 * serie.cr_efetivo, COR_CR, "dash"),
    ):
        fig.add_trace(go.Scatter(x=x, y=valores / 1e9, name=rotulo_serie, mode="lines+markers",
                                 line=dict(color=cor, width=2, dash=tracejado), marker=dict(size=6),
                                 hovertemplate=f"{rotulo_serie}: R$ %{{y:,.2f}} bi<extra></extra>"))
    aplicar_estilo(fig, title=f"{nome}: VR e limites do gatilho I", y_title="", height=340, legenda=True)
    fig.update_layout(separators=",.", hovermode="x unified")
    return fig


def _planilha(quadro: pd.DataFrame, cenario: str, data_base: str) -> bytes:
    colunas = {
        "nome": "Instituição", "id_if": "CNPJ base", "data_base": "Data-base", "vr": "VR", "vr_origem": "Origem do VR",
        "vr_estimado": "VR estimado (a4+c1+c2)", "vr_reportado": "VR reportado (4010)", "ar": "AR (4010)",
        "cr": "CR do trimestre", "cr_media": "Média CR 4 tri anteriores", "cr_efetivo": "CR efetivo",
        "pla": "PLA do trimestre", "pla_media": "Média PLA tri anteriores", "pla_efetivo": "PLA efetivo",
        "vr_pla": "VR/PLA", "vr_cr": "VR/CR", "vr_ar": "VR/AR", "gatilho_i": "Gatilho I", "gatilho_ii": "Gatilho II",
        "gatilho_iii": "Gatilho III", "excedente": "VR excedente", "base": "Base (excedente dez/23)", "f_n": "f_n",
        "f_linha_n": "f'_n", "ma_5114": "MA TPF Res. 5.114", "ma_5295": "MA TPF Res. 5.114+5.295",
        "status_5114": "Status Res. 5.114", "status_5295": "Status Res. 5.114+5.295",
    }
    apuracao = quadro[list(colunas)].rename(columns=colunas)
    ranking = _ordenar(quadro[quadro.data_base == data_base], cenario)[list(colunas)].rename(columns=colunas)
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as escritor:
        ranking.to_excel(escritor, sheet_name=f"Ranking {F.anomes(data_base)}", index=False)
        apuracao.to_excel(escritor, sheet_name="Apuração completa", index=False)
        pd.DataFrame({"Metodologia": [p.strip() for p in METODOLOGIA.strip().split("\n\n")]}).to_excel(
            escritor, sheet_name="Metodologia", index=False)
        for aba in escritor.sheets.values():
            aba.freeze_panes = "B2"
            for coluna in aba.columns:
                aba.column_dimensions[coluna[0].column_letter].width = 18
                for celula in coluna[1:]:
                    if celula.data_type == "n":
                        celula.number_format = "#,##0.00"
        escritor.sheets["Metodologia"].column_dimensions["A"].width = 120
    return buffer.getvalue()


# =============================================================================
# PÁGINA
# =============================================================================


def render(get_cache_manager=None) -> None:
    st.html(Path(__file__).with_suffix(".css"))
    st.markdown("### FGC · Res. 5.114")
    render_module_help("FGC · Res. 5.114")
    quadro, meta = _carregar()
    if quadro.empty:
        st.warning("Os insumos do FGC estão indisponíveis.")
        return
    datas = sorted(quadro.data_base.unique(), reverse=True)
    with st.container(key="fgc_pagina"):
        with st.container(horizontal=True, vertical_alignment="bottom", key="fgc_controles"):
            data_base = st.selectbox("Data-base", datas, format_func=F.rotulo, key="fgc_data_base", width=140)
            rotulo_cenario = st.segmented_control(
                "Cenário", list(F.CENARIOS.values()), default=F.CENARIOS["5295"], key="fgc_cenario",
                help="Até jun/26 os fatores da Res. 5.295 são zero e os dois cenários coincidem.")
        cenario = next((k for k, v in F.CENARIOS.items() if v == rotulo_cenario), "5295")
        posicao = quadro[quadro.data_base == data_base]

        st.html(_frase(posicao, data_base, cenario))
        _mostrar(_dispersao(posicao, cenario, data_base), "fgc_dispersao",
                 extra=_legenda_status(posicao, cenario))
        st.html(_tabela(posicao, cenario, data_base))

        st.html('<h4 class="fgc-subtitulo">Por instituição</h4>')
        ordem = _ordenar(posicao, cenario).nome.tolist()
        nome = st.selectbox("Instituição", ordem, key="fgc_instituicao", width=280)
        serie = quadro[(quadro.nome == nome) & (quadro.data_base <= data_base)].sort_values("data_base")
        _mostrar(_grafico_limites(serie, nome), "fgc_limites", "R$ bi")
        # Oito trimestres cabem na largura; a série inteira vai para o Excel.
        st.html(_trilha_html(_trilha(serie.tail(8), cenario)))

        with st.container(horizontal=True, key="fgc_rodape"):
            st.download_button(
                "Apuração em Excel", data=lambda: _planilha(quadro, cenario, data_base),
                file_name=f"fgc_res5114_{F.anomes(data_base)}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                icon=":material/download:", on_click="ignore", key="fgc_excel")
            atualizado = F.data_coleta({"meta": meta})
            if atualizado:
                st.caption(f"Insumos atualizados em {atualizado:%d/%m/%Y}", width="content")
        with st.expander("Metodologia e conferência"):
            st.markdown(METODOLOGIA)
