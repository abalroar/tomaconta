"""Seguros: prêmios, sinistralidade e balanço das seguradoras (SES/Susep).

Os recortes vêm de ``utils/susep_seguros.py``; os parquets em ``data/bundled/susep`` são
gerados fora do app por ``scripts/build_susep.py`` a partir da BaseCompleta.zip da Susep.
"""
from __future__ import annotations

import re
from html import escape
from io import BytesIO
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from utils.header_navigation import rotulo_menu

from utils import susep_seguros as S
from utils.sgs_credit_analytics import aplicar_estilo, formatar_numero
from utils.ui_help import render_module_help

VISOES = ("Mercado", "Grupos e companhias")
PLOTLY_CONFIG = {"displayModeBar": False, "displaylogo": False, "responsive": True}
# Mesma paleta categórica de Crédito por porte (validada para daltonismo); a ordem segue o tamanho.
CORES = ("#1F6FC5", "#EC7000", "#00A383", "#6A4CE2", "#C99000")
COR_TOTAL = "#26313B"
URL_FONTE = "https://www2.susep.gov.br/menuestatistica/ses/principal.aspx"
FONTE = (
    "Sistema de Estatísticas da Susep (SES), base completa. Prêmio emitido e sinistro ocorrido seguem o "
    "conceito em vigor desde dez/13 e excluem VGBL e demais planos de acumulação, mostrados à parte. "
    "Sinistralidade = sinistro ocorrido / prêmio ganho. Ficam fora aceitações e sucursais no exterior e EFPC. "
    "O lucro em 12 meses desacumula a DRE, publicada acumulada no ano. Valores em reais correntes. "
    "A Susep revisa meses anteriores; a base é reconstruída inteira a cada atualização."
)


# =============================================================================
# DADOS E FORMATAÇÃO
# =============================================================================


@st.cache_data(show_spinner=False)
def _dados(versao: float) -> dict:
    return S.carregar()


def _carregar() -> dict | None:
    meta = S.PASTA / "meta.json"
    if not meta.exists():
        return None
    return _dados(meta.stat().st_mtime)


def _bi(valor, casas: int = 1) -> str:
    return "N/D" if valor is None or pd.isna(valor) else formatar_numero(valor / 1e9, casas)


def _pct(valor, casas: int = 1, sinal: bool = False) -> str:
    if valor is None or pd.isna(valor):
        return "N/D"
    texto = formatar_numero(abs(valor) * 100 if sinal else valor * 100, casas, "%")
    if sinal:
        texto = ("+" if valor > 0 else "−" if valor < 0 else "") + texto
    return texto


def _pp(valor) -> str:
    if valor is None or pd.isna(valor):
        return "N/D"
    return ("+" if valor > 0 else "−" if valor < 0 else "") + formatar_numero(abs(valor) * 100, 1, " p.p.")


_GRAFIAS = {"BBMAPFRE": "BB Mapfre", "TALANX": "Talanx (Yelum e HDI)"}


def nome_companhia(nome: str) -> str:
    """'BRASILPREV SEGUROS E PREVIDÊNCIA S/A(dados a partir de Junho/2002)' → 'Brasilprev Seguros e Previdência'."""
    texto = re.sub(r"\(.*?\)", "", str(nome)).strip()
    texto = re.sub(r"[\s,-]*\b(S\.?\s?/?A\.?|SA)\s*$", "", texto, flags=re.IGNORECASE).strip()
    palavras = []
    for palavra in texto.split():
        if palavra.upper() in {"DE", "DO", "DA", "E", "DOS", "DAS"} and palavras:
            palavras.append(palavra.lower())
        elif palavra.isupper() and len(palavra) <= 3 and palavra not in {"VIDA", "CIA"}:
            palavras.append(palavra)  # siglas como BTG, XP, BB
        else:
            palavras.append(palavra.capitalize())
    return " ".join(palavras)


def nome_grupo_economico(nome: str) -> str:
    texto = re.sub(r"\b(S\.?\s?/?A\.?|AG)\s*$", "", str(nome).strip(), flags=re.IGNORECASE).strip()
    return _GRAFIAS.get(texto.upper(), nome_companhia(texto))


# =============================================================================
# BLOCOS
# =============================================================================


def _frase(totais: dict, fim: int) -> str:
    variacao = totais["variacao"]
    sentido = "a mais" if variacao >= 0 else "a menos"
    sin, sin_ant = totais["sinistralidade"], totais["sinistralidade_anterior"]
    acc = totais["acumulacao_variacao"]
    return (
        f'<p class="seg-frase">Nos 12 meses até <b>{S.competencia(fim)}</b>, as seguradoras emitiram '
        f"<b>R$ {_bi(totais['premio'])} bi</b> em prêmios de risco, {_pct(abs(variacao))} {sentido} que um ano antes. "
        f"A sinistralidade ficou em <b>{_pct(sin)}</b> ({_pct(sin_ant)} nos 12 meses anteriores). "
        f"Os planos de acumulação, como o VGBL, somaram R$ {_bi(totais['acumulacao'])} bi, "
        f"{'alta' if acc >= 0 else 'queda'} de {_pct(abs(acc))}.</p>"
    )


def _tabela(cabecalho: list[str], linhas: list[list[str]], legenda: str, *, total: list[str] | None = None,
            primeira_coluna_larga: bool = False) -> str:
    cab = "".join(f'<th scope="col">{escape(c)}</th>' for c in cabecalho)
    corpo = "".join(f'<tr><th scope="row">{escape(l[0])}</th>{"".join(f"<td>{v}</td>" for v in l[1:])}</tr>'
                    for l in linhas)
    if total:
        corpo += f'<tr class="seg-total"><th scope="row">{escape(total[0])}</th>{"".join(f"<td>{v}</td>" for v in total[1:])}</tr>'
    classe = "seg-tabela seg-larga" if primeira_coluna_larga else "seg-tabela"
    return (f'<div class="seg-rolagem"><table class="{classe}"><caption>{escape(legenda)}</caption>'
            f"<thead><tr>{cab}</tr></thead><tbody>{corpo}</tbody></table></div>")


def _classe_sinistro(delta) -> str:
    if delta is None or pd.isna(delta) or abs(delta) < .01:
        return ""
    return "seg-piora" if delta > 0 else "seg-melhora"


def _tabela_ramos(grupos: pd.DataFrame, fim: int) -> str:
    linhas = []
    for nome, r in grupos.iterrows():
        delta = r.delta_sinistralidade
        linhas.append([nome, _bi(r.premio), _pct(r.participacao), _pct(r.variacao, sinal=True), _pct(r.sinistralidade),
                       f'<span class="{_classe_sinistro(delta)}">{_pp(delta)}</span>'])
    total = linhas.pop()
    return _tabela(["Grupo de ramos", "Prêmio (R$ bi)", "Part.", "Var. 12M", "Sinistralidade", "Var. sinistr."],
                   linhas, f"Por grupo de ramos · 12 meses até {S.competencia(fim)}", total=total)


def _linhas(quadro: pd.DataFrame, titulo: str, *, escala: float = 1.0, formato: str, sufixo: str = "") -> go.Figure:
    fig = go.Figure()
    for i, coluna in enumerate(quadro.columns):
        total = coluna == "Total"
        fig.add_trace(go.Scatter(
            x=quadro.index, y=quadro[coluna] * escala, name=coluna, mode="lines",
            line=dict(color=COR_TOTAL if total else CORES[i % len(CORES)], width=2.4 if total else 2,
                      dash="dot" if total else None),
            hovertemplate=f"{coluna}: %{{y:{formato}}}{sufixo}<extra></extra>",
        ))
    aplicar_estilo(fig, title=titulo, y_title="", height=320, legenda=False)
    fig.update_layout(title_text=None, separators=",.", hovermode="x unified",
                      margin={"t": 8, "l": 44, "r": 12, "b": 30, "autoexpand": True})
    fig.update_xaxes(tickformat="%Y", dtick="M12", showgrid=False)
    return fig


def _mostrar(fig: go.Figure, titulo: str, unidade: str, chave: str) -> None:
    st.html(f'<h4 class="seg-grafico-titulo">{escape(titulo)}<span class="seg-unidade">{escape(unidade)}</span></h4>')
    st.plotly_chart(fig, config=PLOTLY_CONFIG, theme=None, key=chave, width="stretch")


def _legenda(nomes: list[str], com_total: bool) -> str:
    itens = [f'<li><span class="seg-amostra" style="background:{CORES[i % len(CORES)]}"></span>{escape(n)}</li>'
             for i, n in enumerate(nomes)]
    if com_total:
        itens.append(f'<li><span class="seg-amostra seg-amostra-total" style="border-color:{COR_TOTAL}"></span>Mercado (sinistralidade)</li>')
    return f'<ul class="seg-legenda">{"".join(itens)}</ul>'


def _mercado(dados: dict, fim: int) -> dict[str, pd.DataFrame]:
    mercado, ramos = dados["seg_mercado_ramo_mensal"], dados["dim_ramos"]
    totais = S.totais_12m(mercado, fim)
    grupos = S.mercado_por_grupo(mercado, ramos, fim).head(10).copy()
    grupos.loc["Total"] = {**totais, "participacao": 1.0}
    grupos["delta_sinistralidade"] = grupos.sinistralidade - grupos.pop("sinistralidade_anterior")
    grupos = grupos[["premio", "participacao", "variacao", "sinistralidade", "delta_sinistralidade"]]
    st.html(_frase(totais, fim))
    st.html(_tabela_ramos(grupos, fim)
            + '<p class="seg-nota">A tabela mostra os dez maiores grupos de ramos e inclui os demais no total.</p>')

    # Três maiores grupos: concentram quase três quartos do prêmio e mantêm o gráfico legível.
    principais = grupos.drop(index="Total").head(3).index.tolist()
    serie = S.serie_12m(mercado, ramos, principais)
    serie["premio"] = serie["premio"][principais]
    st.html(_legenda(principais, com_total=True))
    with st.container(horizontal=True, key="seg_graficos"):
        with st.container():
            _mostrar(_linhas(serie["premio"], "Prêmio emitido em 12 meses", escala=1e-9, formato=",.1f",
                             sufixo=" bi"), "Prêmio emitido em 12 meses", "R$ bi", "seg_premio")
        with st.container():
            _mostrar(_linhas(serie["sinistralidade"], "Sinistralidade em 12 meses", escala=100, formato=",.1f",
                             sufixo="%"), "Sinistralidade em 12 meses", "%", "seg_sinistro")

    anual = S.anual_por_grupo(mercado, ramos, fim)
    anual = pd.concat([anual.drop(index="Total").head(10), anual.loc[["Total"]]])
    anual.columns = [c if not c.startswith("12M") else f"12M até {S.competencia(fim)}" for c in anual.columns]
    corpo = [[nome, *[_bi(v) for v in linha]] for nome, linha in anual.drop(index="Total").iterrows()]
    total = ["Total", *[_bi(v) for v in anual.loc["Total"]]]
    st.html(_tabela(["Grupo de ramos", *anual.columns], corpo, "Prêmio emitido por ano · R$ bi", total=total))
    return {"Grupos de ramos 12M": grupos, "Prêmio anual": anual,
            "Prêmio 12M mensal": serie["premio"], "Sinistralidade 12M": serie["sinistralidade"]}


def _empresas(dados: dict, fim: int) -> dict[str, pd.DataFrame]:
    grupos = S.ranking_grupos(dados["seg_cia_grupo_mensal"], dados["dim_cias"], fim)
    linhas = [[nome_grupo_economico(nome), _bi(r.premio), _pct(r.participacao), _pct(r.variacao, sinal=True),
               _pct(r.sinistralidade)] for nome, r in grupos.iterrows()]
    st.html(_tabela(["Grupo econômico", "Prêmio (R$ bi)", "Part.", "Var. 12M", "Sinistralidade"], linhas,
                    f"Maiores grupos por prêmio de risco · 12 meses até {S.competencia(fim)}")
            + '<p class="seg-nota">O ranking exclui o VGBL e identifica pelo nome as companhias sem grupo econômico.</p>')
    balanco = S.ranking_balanco(dados["balanco_cia_mensal"], dados["dim_cias"], fim).drop(columns="cobertura_cmr")
    linhas = [[nome_companhia(r.companhia), _bi(r.ativo), _bi(r.provisoes), _bi(r.pl, 2), _bi(r.lucro_12m, 2)]
              for _, r in balanco.iterrows()]
    st.html(_tabela(["Companhia", "Ativo", "Provisões técnicas", "PL", "Lucro 12M"], linhas,
                    f"Maiores companhias por ativo · {S.competencia(fim)} · R$ bi", primeira_coluna_larga=True)
            + '<p class="seg-nota">As provisões técnicas incluem as de previdência e capitalização, '
              "o que explica o peso das empresas de previdência aberta.</p>")
    return {"Grupos econômicos 12M": grupos, "Companhias por ativo": balanco}


def _planilha(abas: dict[str, pd.DataFrame], fim: int) -> bytes:
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as escritor:
        for nome, quadro in abas.items():
            if "delta_sinistralidade" in quadro:
                quadro = quadro.rename(columns={"delta_sinistralidade": "Variação sinistralidade (p.p.)"})
                quadro["Variação sinistralidade (p.p.)"] *= 100
            quadro.to_excel(escritor, sheet_name=nome[:31])
            aba = escritor.sheets[nome[:31]]
            aba.freeze_panes = "B2"
            for coluna in aba.columns:
                aba.column_dimensions[coluna[0].column_letter].width = 20
                campo = coluna[0].value
                percentual = campo in {"participacao", "variacao", "sinistralidade"} or nome == "Sinistralidade 12M"
                formato = "0.0%" if percentual else "#,##0"
                if campo == "Variação sinistralidade (p.p.)":
                    formato = '0.0" p.p."'
                for celula in coluna[1:]:
                    if celula.data_type == "n":
                        celula.number_format = formato
        pd.DataFrame({"Fonte e critérios": [FONTE, URL_FONTE, f"Última competência: {S.competencia(fim)}"]}).to_excel(
            escritor, sheet_name="Metodologia", index=False)
        escritor.sheets["Metodologia"].column_dimensions["A"].width = 120
    return buffer.getvalue()


# =============================================================================
# PÁGINA
# =============================================================================


def render() -> None:
    st.html(Path(__file__).with_suffix(".css"))
    st.markdown(f"### {rotulo_menu('Seguros')}")
    render_module_help("Seguros")
    dados = _carregar()
    if dados is None:
        st.warning("A base da Susep está indisponível.")
        return
    fim = int(dados["meta"]["competencia_final"])
    with st.container(key="seg_pagina"):
        with st.container(horizontal=True, vertical_alignment="center", key="seg_navegar"):
            visao = st.radio("Visão", VISOES, horizontal=True, key="seg_aba", label_visibility="collapsed",
                             width="content")
            st.caption(f"Dados até {S.competencia(fim)}", width="content")
        abas = _mercado(dados, fim) if visao == "Mercado" else _empresas(dados, fim)
        st.download_button(
            "Seguros em Excel", data=lambda: _planilha(abas, fim),
            file_name=f"seguros_susep_{fim}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            icon=":material/download:", on_click="ignore", key=f"seg_excel_{visao}")
        with st.expander("Metodologia", icon=":material/menu_book:"):
            st.markdown(FONTE)
            st.markdown(f"[Abrir o SES na Susep]({URL_FONTE})")
