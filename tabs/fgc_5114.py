"""FGC · Res. CMN 5.114 e 5.295: montante estimado e a trilha por instituição.

Tela-modelo do padrão visual de dez/26 (ver ``utils/tc_design.py``): contexto em linguagem
simples, conceitos antes da conclusão, sub-abas para o detalhe e a metodologia numa sub-aba
própria. O cálculo está em ``utils/fgc_5114.py``; os insumos ficam em
``data/bundled/fgc_5114/insumos.json`` e são atualizados por ``scripts/atualizar_fgc_5114.py``.
"""
from __future__ import annotations

from html import escape
from io import BytesIO
from math import log10
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from utils import fgc_5114 as F
from utils.sgs_credit_analytics import aplicar_estilo, formatar_numero
from utils.tc_design import css_datas_grafico, estimado, info, titulo_secao
from utils.ui_help import render_module_help

PLOTLY_CONFIG = {"displayModeBar": False, "displaylogo": False, "responsive": True}
COR_STATUS = {"N/D": "#939BA5", "A alocar": "#B3261E", "Monitorar": "#A15C00", "MA zero": "#5C6873"}
COR_VR, COR_PLA, COR_CR = "#1F6FC5", "#EC7000", "#00A383"

LEDE = ("O painel estima quanto o banco deve manter em títulos públicos federais com base na captação "
        "garantida pelo FGC.  \n"
        "Leonardo Mariano Picca idealizou e desenvolveu o [painel original](https://dashboard-resolucao-5114.vercel.app/ranking).")
CONCEITOS = (
    ("VR", "Valor de referência", "Inclui depósitos e letras com garantia do FGC."),
    ("PLA", "Patrimônio líquido ajustado", "A estimativa usa o PL contábil individual."),
    ("CR", "Captações de referência", "Excluem os depósitos interfinanceiros."),
    ("MA TPF", "Montante a alocar", "É a parcela do excedente a manter em títulos públicos."),
)
REGRA = ("O gatilho I exige que o VR supere 6× o PLA e 80% das CR. Na Res. 5.295, os gatilhos II "
         "(VR > 10× o PLA) e III (VR > AR) têm peso positivo desde jul/26. O <b>MA TPF estimado</b> "
         "é o maior valor aplicável, com o PL contábil e o excedente de dez/23 como aproximações.")

METODOLOGIA = """
**Perímetro.** A apuração usa o balancete individual por CNPJ base (Comunicado 36.763), inclusive
nos conglomerados. Cada uma das 35 instituições do estudo de referência entra no cálculo no
primeiro trimestre de acompanhamento.

**Insumos.** O Passivo individual do IF.data informa os depósitos interfinanceiros (a3) e a prazo
(a4), LCI (c1), LCA (c2), captações (e) e patrimônio líquido. O painel identifica as contas pelo
código porque o leiaute mudou em mar/25, quando o PL passou da coluna *i* para a *j*. Desde jun/26,
o balancete 4010 traz o VR (9.8.2.25) e o AR (3.8.2.20) reportados.

**VR.** Antes de jun/26 ou quando falta o VR no 4010, o painel soma a4, c1 e c2 e marca a
estimativa com *e*. A adoção do VR reportado em jun/26 altera a série de várias instituições.

**CR e PLA.** As estimativas usam e − a3 para as CR e o PL contábil para o PLA.
Desde jun/24, vale o maior valor entre o trimestre e a média dos quatro trimestres **anteriores**.
A média das CR exige os quatro, enquanto a do PLA usa os disponíveis (um a quatro).
Em mar/25, a coluna (e) deixou de incluir instrumentos elegíveis a capital, o que afeta a série das CR.
As médias trimestrais aproximam a regra mensal da Res. BCB 102, art. 9º.

**Gatilhos.** O cálculo considera I (VR > 6 × PLA e VR > 80% das CR), II (VR > 10 × PLA) e
III (VR > AR, se informado). *A alocar* indica MA estimado positivo, sem informar quanto o banco
já aplicou. Se o gatilho I estiver ativo com MA zero, aparece *Monitorar*. N/D indica falta de dados.

**MA TPF.** No gatilho I, o excedente é mín(5 × (VR − 0,8 × CR), VR − 6 × PLA).
O excedente de dez/23 aproxima a base de 30/11/2023. Desde jun/24, MA (i) = máx(excedente − f_n × base, 0).
No cenário da Res. 5.295, o painel compara esse montante com f'_n × (VR − 10 × PLA) e
f'_n × (VR − AR) e usa o maior dos três. O fator f'_n passou de zero para
5% em jul/26. Os fatores seguem o semestre da data-base, com jun/24 como primeira observação para
a regra de julho de 2024. O painel não considera aprovações de incorporações e fusões pelo BCB,
que podem alterar o início do fator e a base da dedução (Res. CMN 4.222, art. 2º-B, § 3º).

**Conferência.** O VR, o excedente, o MA TPF e os gatilhos coincidem com os do painel original
(metodologia v1.1.0) nas 352 combinações de instituição e data-base. Os valores efetivos de CR e PLA
diferem em seis casos de reenvio ao IF.data após a coleta. Esta série inclui dois trimestres
ausentes no original (Pine em jun/25 e Clássico em mar/26), o que pode alterar as médias seguintes.

**Fora do escopo.** O cálculo não inclui a contribuição adicional ao FGC (art. 3º), as deduções
por partes ligadas e cessões nas CR nem os demais ajustes do PLA previstos na Res. BCB 572.
"""


# =============================================================================
# DADOS
# =============================================================================


@st.cache_data(show_spinner=False)
def _apuracao(versao: float) -> tuple[pd.DataFrame, dict]:
    insumos = F.carregar_insumos()
    return F.apurar(insumos), insumos.get("meta", {})


def _carregar() -> tuple[pd.DataFrame, dict]:
    return _apuracao(F.ARQUIVO.stat().st_mtime)


# =============================================================================
# FORMATAÇÃO
# =============================================================================


_bi = F.em_bilhoes


def _vezes(valor) -> str:
    return "N/D" if valor is None or pd.isna(valor) else formatar_numero(valor, 1, "×")


def _pct(valor) -> str:
    return "N/D" if valor is None or pd.isna(valor) else formatar_numero(valor * 100, 0, "%")


def _grupo(texto: str) -> str:
    return texto.split(" (")[0]


def _status_html(texto: str) -> str:
    chave = _grupo(texto)
    if chave == "MA zero":
        return '<span class="fgc-status fgc-ok">MA zero</span>'
    return (f'<span class="fgc-status" style="--cor:{COR_STATUS[chave]}">'
            f'<span class="fgc-ponto" aria-hidden="true"></span>{chave}</span>')


def _lista(itens: list[str]) -> str:
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def _marca(r) -> str:
    return estimado("VR estimado pelo IF.data") if r.vr_origem == "estimado" else ""


# =============================================================================
# CABEÇALHO E CONCLUSÃO
# =============================================================================


def _conceitos() -> str:
    itens = "".join(
        f'<div class="fgc-conceito"><dt><abbr title="{escape(nome)}">{sigla}</abbr></dt>'
        f"<dd><span>{escape(nome)}</span>{escape(texto)}</dd></div>"
        for sigla, nome, texto in CONCEITOS
    )
    return f'<dl class="fgc-conceitos">{itens}</dl><p class="fgc-regra">{REGRA}</p>'


def _conclusao(posicao: pd.DataFrame, data_base: str, cenario: str) -> str:
    st_col, ma_col = f"status_{cenario}", f"ma_{cenario}"
    positivas = posicao[posicao[st_col].str.startswith("A alocar")].sort_values(ma_col, ascending=False)
    monitorar = posicao[posicao[st_col].str.startswith("Monitorar")]
    quando = f"Em {F.rotulo(data_base)}"
    faltantes = int(posicao[ma_col].isna().sum())
    if faltantes == len(posicao):
        frase = f"{quando}, faltam dados para estimar o MA TPF em todos os casos (N/D)."
    elif positivas.empty:
        frase = f"{quando}, nenhuma instituição com dados disponíveis tem MA TPF estimado positivo."
    else:
        total = f"R$&nbsp;{_bi(positivas[ma_col].sum())}&nbsp;bi"
        if len(positivas) == 1:
            r = positivas.iloc[0]
            frase = f"{quando}, o MA TPF estimado para <b>{escape(r.nome)}</b>{_marca(r)} é de {total}."
        else:
            itens = [f"<b>{escape(r.nome)}</b>{_marca(r)} (R$&nbsp;{_bi(r[ma_col])}&nbsp;bi)"
                     for _, r in positivas.iterrows()]
            frase = f"{quando}, o MA TPF estimado soma <b>{total}</b> para {_lista(itens)}."
    if 0 < faltantes < len(posicao):
        frase += f" Faltam dados em {faltantes} dos {len(posicao)} casos (N/D)."
    if not monitorar.empty:
        nomes = [escape(n) for n in monitorar.nome]
        frase += f" {_lista(nomes)} {'aciona' if len(nomes) == 1 else 'acionam'} o gatilho I com MA TPF estimado em zero."
    return f'<p class="fgc-conclusao">{frase}</p>'


# =============================================================================
# VISÃO GERAL
# =============================================================================


def _ordenar(posicao: pd.DataFrame, cenario: str) -> pd.DataFrame:
    return posicao.sort_values([f"ma_{cenario}", "vr_cr"], ascending=[False, False], na_position="last")


def _tabela(posicao: pd.DataFrame, cenario: str, data_base: str) -> str:
    com_ar = data_base >= F.INICIO_4010
    cab = [("Instituição", ""), ("VR", "Valor de referência, R$ bi"), ("VR/PLA", "Limite: 6×"),
           ("VR/CR", "Limite: 80%")] + ([("VR/AR", "Limite: 100% (gatilho III)")] if com_ar else []) + [
           ("MA TPF", "Montante estimado, R$ bi"), ("Status", "")]
    linhas = []
    for _, r in _ordenar(posicao, cenario).iterrows():
        acima = lambda cond: ' class="fgc-acima"' if cond else ""  # noqa: E731
        celulas = [f"<td>{_bi(r.vr)}{_marca(r)}</td>",
                   f"<td{acima(r.vr_pla and r.vr_pla > 6)}>{_vezes(r.vr_pla)}</td>",
                   f"<td{acima(r.vr_cr and r.vr_cr > .8)}>{_pct(r.vr_cr)}</td>"]
        if com_ar:
            celulas.append(f"<td{acima(r.vr_ar and r.vr_ar > 1)}>{_pct(r.vr_ar)}</td>")
        ma = r[f"ma_{cenario}"]
        celulas.append(f"<td>{_bi(ma)}</td>")
        celulas.append(f'<td class="fgc-col-status">{_status_html(r[f"status_{cenario}"])}</td>')
        linhas.append(f'<tr><th scope="row">{escape(r.nome)}</th>{"".join(celulas)}</tr>')
    cabecalho = "".join(f'<th scope="col" title="{d}">{c}</th>' if d else f'<th scope="col">{c}</th>' for c, d in cab)
    return (
        '<div class="fgc-cartao"><table class="fgc-tabela fgc-ranking">'
        f"<thead><tr>{cabecalho}</tr></thead><tbody>{''.join(linhas)}</tbody></table></div>"
    )


def _mostrar(fig: go.Figure, chave: str) -> None:
    fig.update_layout(title_text=None, margin={"t": 12, "l": 72, "r": 16, "b": 48, "autoexpand": True},
                      hoverlabel={"bgcolor": "#FFFFFF", "bordercolor": "#D5DCE2",
                                  "font": {"family": "IBM Plex Sans, Arial, sans-serif", "size": 12,
                                           "color": "#26313B"}})
    if chave == "fgc_limites" and (css := css_datas_grafico(fig, chave)):
        st.html(css)
    st.plotly_chart(fig, config=PLOTLY_CONFIG, theme=None, key=chave, width="stretch")


def _legenda_status(posicao: pd.DataFrame, cenario: str) -> str:
    grupos = posicao[f"status_{cenario}"].map(_grupo).value_counts()
    itens = []
    for grupo in ("A alocar", "Monitorar", "MA zero", "N/D"):
        if grupo in grupos:
            cor = COR_STATUS[grupo] if grupo != "MA zero" else "#9AA5AE"
            itens.append(f'<li><span class="fgc-ponto" style="background:{cor}"></span>{grupo} ({grupos[grupo]})</li>')
    return f'<ul class="fgc-legenda" aria-label="Legenda do gráfico">{"".join(itens)}</ul>'


def _dispersao(posicao: pd.DataFrame, cenario: str) -> go.Figure:
    fig = go.Figure()
    quadro = posicao.dropna(subset=["vr_pla", "vr_cr"]).copy()
    quadro["grupo"] = quadro[f"status_{cenario}"].map(_grupo)
    teto_y = max(1.1, float(quadro["vr_cr"].max()) * 1.08)
    teto_x = max(14.0, float(quadro["vr_pla"].max()) * 1.35)
    fig.add_shape(type="rect", x0=6, x1=teto_x, y0=.8, y1=teto_y, line_width=0,
                  fillcolor="rgba(179,38,30,0.05)", layer="below")
    for x, texto in ((6, "6× PLA"), (10, "10× PLA")):
        fig.add_vline(x=x, line=dict(color="#9AA5AE", width=1, dash="dot"))
        fig.add_annotation(x=x, y=teto_y, text=texto, showarrow=False, yanchor="top", xanchor="left",
                           xshift=4, font=dict(size=11, color="#5C6873"))
    fig.add_hline(y=.8, line=dict(color="#9AA5AE", width=1, dash="dot"))
    fig.add_annotation(x=0, xref="paper", y=.8, text="80% das CR", showarrow=False, yanchor="top",
                       xanchor="left", font=dict(size=11, color="#5C6873"))
    for grupo in ("MA zero", "Monitorar", "A alocar", "N/D"):
        parte = quadro[quadro["grupo"] == grupo].sort_values("vr_cr", ascending=False)
        if parte.empty:
            continue
        if grupo == "MA zero":
            rotular = set(parte[(parte.vr_pla > 8) | (parte.vr_cr > .75)].nome)
            posicoes = ["top left" if x > 12 else "middle right" for x in parte.vr_pla]
        else:
            rotular = set(parte.nome)
            # Os pontos costumam ficar colados: alterna em cima, ao lado e embaixo.
            posicoes = [("top center", "middle right", "bottom center")[i % 3] for i in range(len(parte))]
        fig.add_trace(go.Scatter(
            x=parte.vr_pla, y=parte.vr_cr, mode="markers+text", name=grupo,
            text=[n if n in rotular else "" for n in parte.nome], textposition=posicoes,
            textfont=dict(size=11, color="#26313B"),
            marker=dict(size=10 if grupo != "MA zero" else 7,
                        color=COR_STATUS[grupo] if grupo != "MA zero" else "#9AA5AE",
                        line=dict(color="#FFFFFF", width=1.5)),
            customdata=parte[["nome", "vr"]].assign(vr=parte.vr / 1e9).values,
            hovertemplate="<b>%{customdata[0]}</b><br>VR/PLA %{x:.1f}×<br>VR/CR %{y:.0%}"
                          "<br>VR R$ %{customdata[1]:,.2f} bi<extra></extra>",
        ))
    aplicar_estilo(fig, title="", y_title="", height=420, legenda=False)
    fig.update_xaxes(type="log", range=[log10(.5), log10(teto_x)],
                     title_text="VR em vezes o PLA (escala log)", tickvals=[1, 2, 4, 6, 10, 20],
                     ticktext=["1×", "2×", "4×", "6×", "10×", "20×"])
    fig.update_yaxes(range=[0, teto_y], tickformat=".0%", title_text="VR em % das CR")
    fig.update_layout(separators=",.")
    return fig


def _visao_geral(posicao: pd.DataFrame, cenario: str, data_base: str) -> None:
    # Gráfico e ranking lado a lado, na mesma altura; em tela estreita o ranking desce para baixo do gráfico.
    with st.container(horizontal=True, gap="large", key="fgc_lado_a_lado"):
        with st.container(key="fgc_lado_grafico"):
            st.html(titulo_secao(
                "Posição frente ao gatilho I",
                ajuda=("Cada ponto mostra as razões VR/PLA (eixo horizontal) e VR/CR (vertical) de uma instituição. "
                       "Na área sombreada, o VR supera os dois limites do gatilho I (6× o PLA e 80% das CR)."),
            ) + _legenda_status(posicao, cenario))
            _mostrar(_dispersao(posicao, cenario), "fgc_dispersao")
        with st.container(key="fgc_lado_tabela"):
            st.html(titulo_secao(
                "Ranking por montante estimado", unidade="R$ bi",
                ajuda=("O ranking usa o MA TPF e, em caso de empate, a razão VR/CR. "
                       "O negrito indica valores acima dos limites (6× o PLA, 80% das CR e 100% do AR)."),
            ))
            st.html(_tabela(posicao, cenario, data_base))


# =============================================================================
# POR INSTITUIÇÃO
# =============================================================================

# (rótulo, campo, formato, destaque, ajuda); campo None abre um grupo.
TRILHA = (
    ("Valor de referência", None, "", False, ""),
    ("VR estimado", "vr_estimado", "bi", False, "O cálculo soma depósitos a prazo, LCI e LCA do IF.data (a4 + c1 + c2)."),
    ("VR reportado", "vr_reportado", "bi", False, "Desde jun/26, o painel busca o VR na conta 9.8.2.25 do 4010."),
    ("VR usado", "vr", "bi", True, "Na falta do VR reportado, vale a estimativa."),
    ("Captações de referência", None, "", False, ""),
    ("CR do trimestre", "cr", "bi", False, "O cálculo exclui os depósitos interfinanceiros das captações (e − a3)."),
    ("Média dos 4 trimestres anteriores", "cr_media", "bi", False, "A média exige os quatro trimestres anteriores."),
    ("CR efetivas", "cr_efetivo", "bi", True, "Desde jun/24, vale o maior valor entre o trimestre e a média."),
    ("Patrimônio", None, "", False, ""),
    ("PLA do trimestre", "pla", "bi", False, "A estimativa usa o PL do Passivo individual do IF.data."),
    ("Média dos trimestres anteriores", "pla_media", "bi", False, "Usa de um a quatro trimestres anteriores."),
    ("PLA efetivo", "pla_efetivo", "bi", True, "Desde jun/24, vale o maior entre o PLA trimestral e a média."),
    ("AR reportado", "ar", "bi", False, "O gatilho III usa os ativos de referência do balancete 4010 (3.8.2.20)."),
    ("Razões e gatilhos", None, "", False, ""),
    ("VR / PLA", "vr_pla", "x", False, "Os limites são 6× (gatilho I) e 10× (gatilho II)."),
    ("VR / CR", "vr_cr", "pct", False, "O limite do gatilho I é 80%."),
    ("VR / AR", "vr_ar", "pct", False, "O limite do gatilho III é 100%."),
    ("Gatilho I", "gatilho_i", "sim", False, "O VR supera 6× o PLA e 80% das CR."),
    ("Gatilho II", "gatilho_ii", "sim", False, "O VR supera 10× o PLA (Res. 5.295)."),
    ("Gatilho III", "gatilho_iii", "sim", False, "O VR supera o AR informado pela instituição (Res. 5.295)."),
    ("Montante a alocar", None, "", False, ""),
    ("VR excedente", "excedente", "bi", False, "No gatilho I, vale o menor entre 5 × (VR − 0,8 × CR) e VR − 6 × PLA."),
    ("Base de dez/23", "base", "bi", False, "O excedente de dez/23 aproxima a base de 30/11/2023 para a dedução."),
    ("f_n", "f_n", "fator", False, "O fator do gatilho I diminui a cada semestre até zerar."),
    ("f'_n", "f_linha_n", "fator", False, "O fator dos gatilhos II e III saiu de zero em jul/26."),
    ("MA TPF", "ma", "bi", True, "Deduz-se f_n × base do excedente, com piso zero. No cenário 5.295, vale o maior dos montantes I, II e III."),
    ("Situação estimada", "status", "status", True, "“A alocar” indica MA estimado positivo, sem informar quanto o banco já aplicou."),
)


def _trilha_html(serie: pd.DataFrame, cenario: str) -> str:
    fmt = {"bi": _bi, "x": _vezes, "pct": _pct, "fator": lambda v: formatar_numero(v, 3),
           "status": _grupo,
           "sim": lambda v: "N/D" if v is None or pd.isna(v) else ("Sim" if v else "Não")}
    colunas = [F.rotulo(t) for t in serie.data_base]
    ncol = len(colunas) + 1
    corpo = []
    for rotulo, campo, tipo, destaque, ajuda in TRILHA:
        if campo is None:
            corpo.append(f'<tr class="fgc-grupo"><th scope="rowgroup" colspan="{ncol}">{rotulo}</th></tr>')
            continue
        coluna = {"ma": f"ma_{cenario}", "status": f"status_{cenario}"}.get(campo, campo)
        valores = [escape(str(fmt[tipo](v))) for v in serie[coluna]]
        if tipo == "status":
            cor = COR_STATUS
            valores = [f'<span style="color:{cor[v]}">{v}</span>' if v in cor else v for v in valores]
        celulas = "".join(f"<td>{v}</td>" for v in valores)
        rot = escape(rotulo) + (info(ajuda, esquerda=True) if ajuda else "")
        classe = ' class="fgc-destaque"' if destaque else ""
        corpo.append(f'<tr{classe}><th scope="row">{rot}</th>{celulas}</tr>')
    cab = "".join(f'<th scope="col">{c}</th>' for c in colunas)
    return (f'<div class="fgc-rolagem fgc-rolagem-trilha"><table class="fgc-tabela fgc-trilha">'
            f'<thead><tr><th scope="col"><span class="fgc-unidade-tab">R$ bi</span></th>{cab}</tr></thead>'
            f'<tbody>{"".join(corpo)}</tbody></table></div>')


def _grafico_limites(serie: pd.DataFrame) -> go.Figure:
    x = [F.rotulo(t) for t in serie.data_base]
    fig = go.Figure()
    for rotulo_serie, valores, cor, tracejado in (
        ("VR", serie.vr, COR_VR, None),
        ("6× PLA efetivo", 6 * serie.pla_efetivo, COR_PLA, "dash"),
        ("80% das CR efetivas", .8 * serie.cr_efetivo, COR_CR, "dash"),
    ):
        fig.add_trace(go.Scatter(x=x, y=valores / 1e9, name=rotulo_serie, mode="lines+markers",
                                 line=dict(color=cor, width=2, dash=tracejado), marker=dict(size=6),
                                 hovertemplate=f"{rotulo_serie}: R$ %{{y:,.2f}} bi<extra></extra>"))
    aplicar_estilo(fig, title="", y_title="", height=320, legenda=True)
    # Ao girar o celular, a legenda muda de altura. Reserve espaço para as datas acima dela.
    fig.update_layout(separators=",.", hovermode="x unified", xaxis_automargin=True,
                      legend={"yref": "container", "y": 0, "yanchor": "bottom"})
    return fig


def _inicio_sequencia(marcas: list[bool]) -> int:
    """Índice onde começa a sequência final de valores verdadeiros."""
    inicio = len(marcas) - 1
    while inicio > 0 and marcas[inicio - 1]:
        inicio -= 1
    return inicio


def _resumo_instituicao(serie: pd.DataFrame, cenario: str) -> str:
    ultimo = serie.iloc[-1]
    grupo = _grupo(ultimo[f"status_{cenario}"])
    if grupo == "N/D":
        return "Faltam dados para estimar o MA TPF neste cenário (N/D)."
    if grupo == "MA zero":
        limite = max(6 * ultimo.pla_efetivo, .8 * ultimo.cr_efetivo)
        folga = limite - ultimo.vr
        return (f"O MA TPF estimado é zero e o VR de R$ {_bi(ultimo.vr)} bi{_marca(ultimo)} deixa uma folga de "
                f"<b>R$ {_bi(folga)} bi</b> até o limite de R$ {_bi(limite)} bi do gatilho I.")
    if grupo == "Monitorar":
        # "Desde" conta a sequência contínua do gatilho I, que pode ter começado com MA positivo.
        desde = F.rotulo(serie.data_base.iloc[_inicio_sequencia(serie.gatilho_i.eq(True).tolist())])
        return f"A instituição supera os limites do gatilho I desde {desde} e tem MA TPF estimado em zero na data-base."
    grupos = serie[f"status_{cenario}"].map(_grupo).tolist()
    desde = F.rotulo(serie.data_base.iloc[_inicio_sequencia([g == grupo for g in grupos])])
    periodo = F.rotulo(ultimo.data_base)
    historico = f", positivo desde {desde}," if desde != periodo else ""
    return f"Em {periodo}, o MA TPF estimado{historico} é de <b>R$ {_bi(ultimo[f'ma_{cenario}'])} bi</b>."


def _por_instituicao(quadro: pd.DataFrame, posicao: pd.DataFrame, cenario: str, data_base: str) -> None:
    ordem = _ordenar(posicao, cenario).nome.tolist()
    nome = st.selectbox("Instituição", ordem, key="fgc_instituicao", width=280)
    serie = quadro[(quadro.nome == nome) & (quadro.data_base <= data_base)].sort_values("data_base")
    st.html(titulo_secao(f"{nome}: VR frente aos limites do gatilho I", unidade="R$ bi",
                         sub=_resumo_instituicao(serie, cenario)))
    _mostrar(_grafico_limites(serie), "fgc_limites")
    st.html(titulo_secao("Trilha do cálculo", ajuda=("O (i) de cada linha mostra a regra de cálculo. "
                                                     "O Excel traz a série trimestral completa.")))
    # Oito trimestres cabem na largura; a série inteira vai para o Excel.
    st.html(_trilha_html(serie.tail(8), cenario))


# =============================================================================
# EXPORTAÇÃO
# =============================================================================


def _planilha(quadro: pd.DataFrame, cenario: str, data_base: str) -> bytes:
    colunas = {
        "nome": "Instituição", "id_if": "CNPJ base", "data_base": "Data-base", "vr": "VR", "vr_origem": "Origem do VR",
        "vr_estimado": "VR estimado (a4+c1+c2)", "vr_reportado": "VR reportado (4010)", "ar": "AR (4010)",
        "cr": "CR do trimestre", "cr_media": "Média CR 4 tri anteriores", "cr_efetivo": "CR efetivo",
        "pla_origem": "Origem do PLA", "ar_origem": "Origem do AR", "base_origem": "Origem da base",
        "ma_i": "Estimativa I", "ma_ii": "Estimativa II", "ma_iii": "Estimativa III",
        "pla": "PLA do trimestre", "pla_media": "Média PLA tri anteriores", "pla_efetivo": "PLA efetivo",
        "vr_pla": "VR/PLA", "vr_cr": "VR/CR", "vr_ar": "VR/AR", "gatilho_i": "Gatilho I", "gatilho_ii": "Gatilho II",
        "gatilho_iii": "Gatilho III", "excedente": "VR excedente", "base": "Base (excedente dez/23)", "f_n": "f_n",
        "f_linha_n": "f'_n", "ma_5114": "MA TPF estimado 5.114", "ma_5295": "MA TPF estimado 5.114+5.295",
        "status_5114": "Status Res. 5.114", "status_5295": "Status Res. 5.114+5.295",
    }
    quadro = quadro.loc[quadro.data_base <= data_base].copy()
    for campo in ("status_5114", "status_5295"):
        quadro[campo] = quadro[campo].mask(quadro[campo].eq("N/D"))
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
                        celula.number_format = "0.0%" if coluna[0].value in {"VR/CR", "VR/AR", "f_n", "f'_n"} else "#,##0.00"
        escritor.sheets["Metodologia"].column_dimensions["A"].width = 120
    return buffer.getvalue()


def _apresentacao(quadro: pd.DataFrame, cenario: str, data_base: str) -> bytes:
    from utils.fgc_5114_pptx import gerar_apresentacao
    return gerar_apresentacao(quadro, cenario, data_base)


def _exportar(quadro: pd.DataFrame, cenario: str, data_base: str) -> None:
    with st.popover("Exportar", icon=":material/download:", type="tertiary"):
        st.download_button(
            "Apuração em Excel", data=lambda: _planilha(quadro, cenario, data_base),
            file_name=f"fgc_res5114_{F.anomes(data_base)}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            icon=":material/table:", on_click="ignore", key="fgc_excel", width="stretch")
        st.download_button(
            "Apresentação em PowerPoint", data=lambda: _apresentacao(quadro, cenario, data_base),
            file_name=f"fgc_res5114_{F.anomes(data_base)}.pptx",
            mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            icon=":material/slideshow:", on_click="ignore", key="fgc_pptx", width="stretch")
        st.caption("As tabelas e os gráficos dos slides são editáveis.")


# =============================================================================
# PÁGINA
# =============================================================================


def render(get_cache_manager=None) -> None:
    st.html(Path(__file__).with_suffix(".css"))
    st.markdown("### FGC · Res. 5.114")
    render_module_help("FGC · Res. 5.114", lede=LEDE)
    quadro, meta = _carregar()
    if quadro.empty:
        st.warning("Os insumos do FGC estão indisponíveis.")
        return
    datas = sorted(quadro.data_base.unique(), reverse=True)
    with st.container(key="fgc_pagina"):
        st.html(_conceitos())
        with st.container(horizontal=True, vertical_alignment="bottom", key="fgc_controles"):
            data_base = st.selectbox("Data-base", datas, format_func=F.rotulo, key="fgc_data_base", width=140)
            rotulo_cenario = st.segmented_control(
                "Cenário", list(F.CENARIOS.values()), default=F.CENARIOS["5295"], key="fgc_cenario",
                help="Até jun/26 os fatores da Res. 5.295 são zero e os dois cenários coincidem.")
            cenario = next((k for k, v in F.CENARIOS.items() if v == rotulo_cenario), "5295")
            st.space("stretch")
            _exportar(quadro, cenario, data_base)
        posicao = quadro[quadro.data_base == data_base]
        st.html(_conclusao(posicao, data_base, cenario))

        geral, instituicao, metodologia = st.tabs(["Visão geral", "Por instituição", "Metodologia"])
        with geral:
            _visao_geral(posicao, cenario, data_base)
        with instituicao:
            _por_instituicao(quadro, posicao, cenario, data_base)
        with metodologia:
            st.markdown(METODOLOGIA)
            atualizado = F.data_coleta({"meta": meta})
            if atualizado:
                st.caption(f"Insumos atualizados em {atualizado:%d/%m/%Y}.")
