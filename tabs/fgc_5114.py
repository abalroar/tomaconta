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
from utils.tc_design import estimado, info, titulo_secao
from utils.ui_help import render_module_help

PLOTLY_CONFIG = {"displayModeBar": False, "displaylogo": False, "responsive": True}
COR_STATUS = {"N/D": "#939BA5", "A alocar": "#B3261E", "Monitorar": "#A15C00", "MA zero": "#5C6873"}
COR_VR, COR_PLA, COR_CR = "#1F6FC5", "#EC7000", "#00A383"

LEDE = ("A Res. CMN 5.114 limita quanto um banco pode depender de captação garantida pelo FGC. "
        "O painel estima o montante em títulos públicos federais. A alocação efetiva depende de comprovação.")
CONCEITOS = (
    ("VR", "Valor referenciado", "Depósitos e letras que o FGC garante."),
    ("PLA", "Patrimônio líquido ajustado", "Aproximado pelo PL contábil individual."),
    ("CR", "Captação relevante", "Tudo o que o banco capta, menos o interbancário."),
    ("MA TPF", "Montante a alocar", "A parte do excesso que precisa ficar em títulos públicos."),
)
REGRA = ("<b>MA TPF estimado.</b> O gatilho I exige VR acima de 6× o PLA e de 80% do CR. "
         "Na Res. 5.295, os gatilhos II (VR > 10× o PLA) e III (VR > AR) têm peso positivo desde jul/26. "
         "Vale o maior dos montantes aplicáveis. PL contábil e dez/23 são aproximações.")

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
Na tela, o VR estimado leva o marcador *e*.

**CR e PLA.** CR aproximado por e − a3. O PL contábil aproxima o PLA. A partir de jun/24 vale o maior entre o trimestre
e a média dos quatro trimestres **anteriores**. A média do CR exige os quatro; a do PLA usa os que
houver (um a quatro). A coluna (e) perde os instrumentos elegíveis a capital em mar/25 e o CR
herda essa quebra. As médias trimestrais aproximam a regra mensal da Res. BCB 102, art. 9º.

**Gatilhos.** I: VR > 6 × PLA e VR > 80% do CR. II: VR > 10 × PLA. III: VR > AR (só com AR reportado).
*A alocar* indica MA estimado positivo. *Monitorar* indica gatilho I acionado com MA zero.
Nenhum status atesta a alocação efetiva. N/D indica insumo necessário ausente.

**MA TPF.** Excedente = mín(5 × (VR − 0,8 × CR), VR − 6 × PLA). A base é o excedente de dez/23,
proxy de 30/11/2023. MA (i) = máx(excedente − f_n × base, 0) a partir de jun/24. No cenário com a
Res. 5.295 entram também f'_n × (VR − 10 × PLA) e f'_n × (VR − AR); f'_n é zero até jun/26.
Usa-se o maior montante. O fator dos gatilhos II e III é 5% a partir de julho de 2026.
As estimativas usam o semestre da data-base, com jun/24 como primeira observação para a regra
de julho de 2024. O painel não traz aprovações de incorporações e fusões pelo BCB, que podem
alterar o início do fator e a base da dedução (Res. CMN 4.222, art. 2º-B, § 3º).

**Conferência.** O cálculo reproduz o painel público de referência sobre as duas resoluções
(metodologia v1.1.0) em todos os valores de VR, excedente, MA TPF, e gatilhos das 352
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
    if positivas.empty:
        frase = f"{quando}, não há MA estimado positivo entre os casos calculáveis."
    else:
        nomes = [f"<b>{escape(r.nome)}</b>{_marca(r)}" for _, r in positivas.iterrows()]
        valores = [f"R$&nbsp;{_bi(r[ma_col])}" for _, r in positivas.iterrows()]
        verbo = "tem" if len(positivas) == 1 else "têm"
        frase = f"{quando}, {_lista(nomes)} {verbo} MA TPF estimado em {_lista(valores)}&nbsp;bi"
        frase += f" (<b>R$&nbsp;{_bi(positivas[ma_col].sum())}&nbsp;bi</b> no total)." if len(positivas) > 1 else "."
    faltantes = int(posicao[ma_col].isna().sum())
    if faltantes:
        frase += f" MA TPF N/D em {faltantes} de {len(posicao)} casos."
    if not monitorar.empty:
        nomes = [escape(n) for n in monitorar.nome]
        frase += (f" {_lista(nomes)} {'aciona' if len(nomes) == 1 else 'acionam'} o gatilho I, "
                  "mas ainda sem valor a alocar.")
    return f'<p class="fgc-conclusao">{frase}</p>'


# =============================================================================
# VISÃO GERAL
# =============================================================================


def _ordenar(posicao: pd.DataFrame, cenario: str) -> pd.DataFrame:
    return posicao.sort_values([f"ma_{cenario}", "vr_cr"], ascending=[False, False], na_position="last")


def _tabela(posicao: pd.DataFrame, cenario: str, data_base: str) -> str:
    com_ar = data_base >= F.INICIO_4010
    cab = [("Instituição", ""), ("VR", "Valor referenciado, R$ bi"), ("VR/PLA", "Limite: 6×"),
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
    fig.add_annotation(x=0, xref="paper", y=.8, text="80% do CR", showarrow=False, yanchor="top",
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
    fig.update_yaxes(range=[0, teto_y], tickformat=".0%", title_text="VR em % do CR")
    fig.update_layout(separators=",.")
    return fig


def _visao_geral(posicao: pd.DataFrame, cenario: str, data_base: str) -> None:
    # Gráfico e ranking lado a lado, na mesma altura; em tela estreita o ranking desce para baixo do gráfico.
    with st.container(horizontal=True, gap="large", key="fgc_lado_a_lado"):
        with st.container(key="fgc_lado_grafico"):
            st.html(titulo_secao(
                "Posição frente ao gatilho I",
                ajuda=("Cada ponto é uma instituição. Para a direita, mais VR por real de patrimônio; para cima, "
                       "mais VR em relação à captação. Quem cai na área sombreada, acima de 6× o PLA e de 80% do CR, "
                       "aciona o gatilho I."),
            ) + _legenda_status(posicao, cenario))
            _mostrar(_dispersao(posicao, cenario), "fgc_dispersao")
        with st.container(key="fgc_lado_tabela"):
            st.html(titulo_secao(
                "Ranking por montante estimado", unidade="R$ bi",
                ajuda=("Ordenado pelo MA TPF e, depois, pela razão VR/CR. Em negrito, as razões acima do limite: "
                       "6× o PLA, 80% do CR e 100% do AR."),
            ))
            st.html(_tabela(posicao, cenario, data_base))


# =============================================================================
# POR INSTITUIÇÃO
# =============================================================================

# (rótulo, campo, formato, destaque, ajuda); campo None abre um grupo.
TRILHA = (
    ("Valor referenciado", None, "", False, ""),
    ("VR estimado", "vr_estimado", "bi", False, "Depósitos a prazo + LCI + LCA do Passivo individual do IF.data (a4 + c1 + c2)."),
    ("VR reportado", "vr_reportado", "bi", False, "VR informado no balancete 4010 (conta 9.8.2.25), a partir de jun/26."),
    ("VR usado", "vr", "bi", True, "O reportado quando existe; senão, o estimado."),
    ("Captação relevante", None, "", False, ""),
    ("CR do trimestre", "cr", "bi", False, "Captações totais menos depósitos interfinanceiros (e − a3)."),
    ("Média dos 4 trimestres anteriores", "cr_media", "bi", False, "Só existe com os quatro trimestres anteriores."),
    ("CR efetivo", "cr_efetivo", "bi", True, "A partir de jun/24, o maior entre o trimestre e a média."),
    ("Patrimônio", None, "", False, ""),
    ("PLA do trimestre", "pla", "bi", False, "Patrimônio líquido do Passivo individual do IF.data."),
    ("Média dos trimestres anteriores", "pla_media", "bi", False, "Usa de um a quatro trimestres anteriores."),
    ("PLA efetivo", "pla_efetivo", "bi", True, "A partir de jun/24, o maior entre o trimestre e a média."),
    ("AR reportado", "ar", "bi", False, "Ativos de referência do balancete 4010 (3.8.2.20); entram no gatilho III."),
    ("Razões e gatilhos", None, "", False, ""),
    ("VR / PLA", "vr_pla", "x", False, "Limite de 6× no gatilho I e de 10× no gatilho II."),
    ("VR / CR", "vr_cr", "pct", False, "Limite de 80% no gatilho I."),
    ("VR / AR", "vr_ar", "pct", False, "Limite de 100% no gatilho III."),
    ("Gatilho I", "gatilho_i", "sim", False, "VR acima de 6× o PLA e de 80% do CR."),
    ("Gatilho II", "gatilho_ii", "sim", False, "VR acima de 10× o PLA (Res. 5.295)."),
    ("Gatilho III", "gatilho_iii", "sim", False, "VR acima do AR (Res. 5.295); só com AR reportado."),
    ("Montante a alocar", None, "", False, ""),
    ("VR excedente", "excedente", "bi", False, "O menor entre 5 × (VR − 80% do CR) e VR − 6× o PLA, quando o gatilho I dispara."),
    ("Base de dez/23", "base", "bi", False, "Excedente de dez/23, proxy de 30/11/2023. A fração f_n dele é dispensada."),
    ("f_n", "f_n", "fator", False, "Fator de transição do gatilho I: cai a cada semestre até zerar."),
    ("f'_n", "f_linha_n", "fator", False, "Fator dos gatilhos II e III: zero até jun/26, sobe a partir de jul/26."),
    ("MA TPF", "ma", "bi", True, "Excedente menos f_n × base, nunca negativo. No cenário 5.295 vale o maior dos montantes I, II e III."),
    ("Situação estimada", "status", "status", True, "A alocar indica MA estimado positivo. A alocação efetiva requer comprovação."),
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
        ("80% do CR efetivo", .8 * serie.cr_efetivo, COR_CR, "dash"),
    ):
        fig.add_trace(go.Scatter(x=x, y=valores / 1e9, name=rotulo_serie, mode="lines+markers",
                                 line=dict(color=cor, width=2, dash=tracejado), marker=dict(size=6),
                                 hovertemplate=f"{rotulo_serie}: R$ %{{y:,.2f}} bi<extra></extra>"))
    aplicar_estilo(fig, title="", y_title="", height=320, legenda=True)
    fig.update_layout(separators=",.", hovermode="x unified")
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
        return "MA TPF estimado N/D. Faltam insumos para o cenário selecionado."
    if grupo == "MA zero":
        limite = max(6 * ultimo.pla_efetivo, .8 * ultimo.cr_efetivo)
        folga = limite - ultimo.vr
        return (f"MA estimado zero. O VR de R$ {_bi(ultimo.vr)} bi{_marca(ultimo)} teria de passar de "
                f"R$ {_bi(limite)} bi para acionar o gatilho I, uma folga de <b>R$ {_bi(folga)} bi</b>.")
    if grupo == "Monitorar":
        # "Desde" conta a sequência contínua do gatilho I, que pode ter começado com MA positivo.
        desde = F.rotulo(serie.data_base.iloc[_inicio_sequencia(serie.gatilho_i.eq(True).tolist())])
        return (f"Aciona o gatilho I desde {desde}. MA estimado zero na data-base.")
    grupos = serie[f"status_{cenario}"].map(_grupo).tolist()
    desde = F.rotulo(serie.data_base.iloc[_inicio_sequencia([g == grupo for g in grupos])])
    return (f"MA estimado positivo desde {desde}. MA TPF de <b>R$ {_bi(ultimo[f'ma_{cenario}'])} bi</b> "
            f"em {F.rotulo(ultimo.data_base)}.")


def _por_instituicao(quadro: pd.DataFrame, posicao: pd.DataFrame, cenario: str, data_base: str) -> None:
    ordem = _ordenar(posicao, cenario).nome.tolist()
    nome = st.selectbox("Instituição", ordem, key="fgc_instituicao", width=280)
    serie = quadro[(quadro.nome == nome) & (quadro.data_base <= data_base)].sort_values("data_base")
    st.html(titulo_secao(f"{nome}: VR frente aos limites do gatilho I", unidade="R$ bi",
                         sub=_resumo_instituicao(serie, cenario)))
    _mostrar(_grafico_limites(serie), "fgc_limites")
    st.html(titulo_secao("Trilha do cálculo", ajuda=("Do insumo ao status, trimestre a trimestre. Passe o cursor "
                                                     "no (i) de cada linha para ver a regra. A série completa vai no Excel.")))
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
        st.caption("Slides para executivos, com tabelas e gráficos editáveis.")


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
