"""Página inicial: catálogo atual e estimativa automática de desenvolvimento."""
from __future__ import annotations

from html import escape
from pathlib import Path
from urllib.parse import urlencode

import plotly.graph_objects as go
import streamlit as st

from utils.about_catalog import MODULES, STACK
from utils.development_hours import EstimateCache, TZ_BR, load_config, parse_datetime
from utils.sgs_credit_analytics import ITAU_ORANGE

ROOT = Path(__file__).resolve().parents[1]

ABOUT_CSS = """
<style>
.st-key-about_content {gap: 0; --tinta:#1F2A33; --suave:#5C6873; --regua:#E3E8EC;}
.home-sobrelinha {margin:2.2rem 0 .9rem; font-size:.78rem; font-weight:500; letter-spacing:.06em; text-transform:uppercase; color:var(--suave);}
.home-titulo {margin:0; max-width:21ch; font-size:clamp(1.9rem,4.2vw,2.7rem); line-height:1.12; font-weight:600; letter-spacing:-.025em; color:var(--tinta); text-wrap:balance;}
.home-lede {margin:1rem 0 0; max-width:60ch; font-size:1.05rem; line-height:1.6; color:#3A4651; text-wrap:pretty;}
.home-bases {display:flex; flex-wrap:wrap; gap:.3rem 1.4rem; margin:1.4rem 0 2.4rem; padding:0; font-size:.84rem; color:var(--suave); font-variant-numeric:tabular-nums; list-style:none;}
.home-bases li {margin:0; padding:0;}
.home-bases li:first-child {color:#8A96A1;}
.home-bases b {font-weight:600; color:var(--tinta);}
.home-bloco {display:grid; grid-template-columns:minmax(9rem,13rem) 1fr; gap:1.5rem; padding:1.4rem 0 1.5rem; border-top:1px solid var(--regua);}
.home-bloco h2 {margin:.15rem 0 0; padding:0; font-size:.78rem; font-weight:600; letter-spacing:.06em; text-transform:uppercase; color:var(--suave); line-height:1.4;}
.home-lista {display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:.35rem 2.5rem; list-style:none; margin:0; padding:0;}
.home-lista li {margin:0; padding:0;}
.home-lista a {display:block; padding:.55rem 0 .6rem; text-decoration:none; color:inherit; border-radius:4px;}
.home-nome {display:inline-flex; align-items:center; gap:.4rem; font-size:.98rem; font-weight:500; color:var(--tinta); transition:color .16s ease;}
.home-nome::after {content:"→"; font-size:.9em; opacity:0; transform:translateX(-4px); transition:opacity .16s ease, transform .2s cubic-bezier(.2,.7,.2,1);}
.home-desc {display:block; margin-top:.15rem; font-size:.86rem; line-height:1.45; color:var(--suave);}
.home-lista a:focus-visible {outline:2px solid #1f77b4; outline-offset:4px;}
@media (hover:hover) and (pointer:fine) {
  .home-lista a:hover .home-nome {color:#1f6fc5;}
  .home-lista a:hover .home-nome::after {opacity:1; transform:none;}
}
@media (prefers-reduced-motion:reduce) {.home-nome, .home-nome::after {transition:none;}}
.home-rodape {margin:1.2rem 0 0; padding-top:1.1rem; border-top:1px solid var(--regua); font-size:.8rem; color:var(--suave);}
@media (max-width:760px) {
  .home-bloco {grid-template-columns:1fr; gap:.4rem;}
  .home-lista {grid-template-columns:1fr;}
  .home-bases {margin-bottom:1.6rem;}
}
.dev-hours-summary {display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); border-block:1px solid #E3E8EC;}
.dev-hours-item {padding:12px 14px 12px 0;}
.dev-hours-label {font-size:.8rem; color:#5C6873; line-height:1.35; margin-bottom:4px;}
.dev-hours-value {font-size:1.25rem; font-weight:600; color:#1F2A33; white-space:nowrap; font-variant-numeric:tabular-nums;}
@media(max-width:700px) {.dev-hours-summary {grid-template-columns:repeat(2,minmax(0,1fr));}}
</style>
"""


def format_hours(value):
    if value is None:
        return "—"
    return f"{value:,.1f}".replace(",", "~").replace(".", ",").replace("~", ".") + " h"


def format_date(value, *, time=False):
    date = parse_datetime(value)
    if date is None:
        return "—"
    if len(str(value)) == 10 and not time:
        return date.strftime("%d/%m/%Y")
    return date.astimezone(TZ_BR).strftime("%d/%m/%Y %H:%M" if time else "%d/%m/%Y")


def summary_html(snapshot):
    snapshot = snapshot or {}
    items = (
        ("Total estimado", format_hours(snapshot.get("total_horas"))),
        ("Horas entre commits", format_hours(snapshot.get("horas_base_commits"))),
        ("Overhead de sessão", format_hours(snapshot.get("horas_overhead"))),
        ("Sessões de trabalho", str(snapshot.get("total_sessoes", "—"))),
        ("Sessão média", format_hours(snapshot.get("sessao_media_horas"))),
    )
    return '<div class="dev-hours-summary" role="group" aria-label="Resumo da estimativa">' + "".join(
        f'<div class="dev-hours-item {"dev-hours-total" if index == 0 else ""}"><div class="dev-hours-label">{escape(label)}</div><div class="dev-hours-value">{escape(value)}</div></div>'
        for index, (label, value) in enumerate(items)
    ) + "</div>"


def weekly_figure(snapshot):
    rows = snapshot.get("esforco_semanal", [])
    dates = [row["semana_inicio"] for row in rows]
    tooltips = [
        f"Semana de {format_date(row['semana_inicio'])}<br>{row['sessoes']} sessões · Total: {format_hours(row['total_horas'])}<br>Entre commits: {format_hours(row['horas_commits'])}<br>Overhead: {format_hours(row['horas_overhead'])}"
        for row in rows
    ]
    fig = go.Figure()
    for name, column, color in (("Horas entre commits", "horas_commits", "#222222"), ("Overhead de sessão", "horas_overhead", ITAU_ORANGE)):
        fig.add_bar(name=name, x=dates, y=[row[column] for row in rows], marker_color=color, customdata=tooltips, hovertemplate="%{customdata}<extra></extra>")
    tick_rows = rows[::max(1, (len(rows) + 7) // 8)]
    fig.update_layout(
        template="plotly_white", barmode="stack", height=290, separators=",.",
        margin=dict(l=12, r=12, t=40, b=15), font=dict(family="Calibri, Arial, sans-serif", color="#333", size=12),
        legend=dict(orientation="h", x=0, y=1.15, traceorder="normal"),
        xaxis=dict(title=None, type="date", tickvals=[row["semana_inicio"] for row in tick_rows], ticktext=[row["label_semana"] for row in tick_rows], fixedrange=True),
        yaxis=dict(title="Horas estimadas", rangemode="tozero", fixedrange=True, gridcolor="#ededed"),
        bargap=.2,
    )
    return fig


@st.cache_resource(show_spinner=False)
def _estimate_cache():
    return EstimateCache(ROOT / "data/dev_hours_cache.json", ROOT / "data/cache/development_hours/estimate.json")


def render_investment(*, cache=None, token=None, config=None):
    cache = cache or _estimate_cache()
    config = config or load_config(ROOT / "data/dev_hours_config.json")
    initial = cache.status(config, token)

    @st.fragment(run_every="3s" if initial.refreshing else "60s")
    def investment():
        status = cache.status(config, token)
        if initial.refreshing != status.refreshing:
            st.rerun()
        snapshot = status.snapshot or {}
        st.markdown("#### Horas de desenvolvimento")
        view = st.segmented_control("Visualização da estimativa", ("Resumo", "Por semana"), default="Resumo", key="about_hours_view", selection_mode="single", label_visibility="collapsed") or "Resumo"
        if view == "Resumo":
            st.markdown(summary_html(snapshot), unsafe_allow_html=True)
        elif snapshot.get("esforco_semanal"):
            st.plotly_chart(weekly_figure(snapshot), width="stretch", config={"displayModeBar": False}, key="about_hours_weekly")
            st.caption(f"Total estimado: {format_hours(snapshot.get('total_horas'))}")
        else:
            st.caption("O histórico semanal será exibido após a consulta automática.")
        if snapshot:
            st.caption(
                f"{format_date(snapshot.get('primeiro_commit'))} a {format_date(snapshot.get('ultimo_commit'))} · "
                f"{snapshot.get('total_commits', '—'):,} commits únicos".replace(",", ".")
                + f" · cálculo em {format_date(snapshot.get('calculado_em'), time=True)}"
            )
        if status.refreshing:
            st.caption("Atualizando o histórico do GitHub em segundo plano. O último cálculo permanece disponível.")
        elif status.error:
            st.caption(f"{status.error} O último cálculo foi mantido. Nova tentativa automática em 15 minutos enquanto esta página estiver aberta, ou no próximo acesso após esse prazo.")
        else:
            st.caption("Atualização automática a cada 24 horas, ao acessar esta página ou enquanto ela permanecer aberta.")
        with st.expander("Metodologia e fontes", expanded=False):
            parameters = snapshot.get("parametros") or config
            st.markdown(
                f"Commits separados por até **{parameters['limiar_sessao_min']} minutos** pertencem à mesma sessão. "
                f"Somamos o intervalo entre o primeiro e o último commit de cada sessão e **{parameters['overhead_sessao_min']} minutos de overhead** por sessão. "
                "Uma sessão com um único commit contribui apenas com o overhead."
            )
            st.caption("Esta é uma estimativa por atividade no GitHub. Commits não registram toda a duração do trabalho; o overhead é uma hipótese para leitura, preparação, revisão e testes.")
            st.caption(
                "Usamos as datas de autoria e uma linha do tempo conjunta dos repositórios. "
                + ("Commits de merge são incluídos. " if parameters["incluir_merges"] else "Commits de merge são excluídos pelo número de pais. ")
                + "Duplicatas são removidas pelo SHA ou pela combinação de data e mensagem. Cada sessão é atribuída à semana em que começou; semanas sem atividade aparecem com zero."
            )
            sources = snapshot.get("fontes", [])
            if sources:
                for source in sources:
                    repo = source["repositorio"]
                    aliases = [name for name in source["nomes_consultados"] if name.casefold() != repo.casefold()]
                    suffix = f" · nome anterior: {', '.join(aliases)}" if aliases else ""
                    st.markdown(f"[{repo}](https://github.com/{repo}) · {source['commits_considerados']:,} commits considerados".replace(",", ".") + suffix)
                st.caption(f"{snapshot.get('commits_duplicados', 0):,} commits repetidos entre históricos foram desconsiderados.".replace(",", "."))
            else:
                st.caption("Repositórios: " + ", ".join(config["repositorios"]))
            interval = snapshot.get("faixa_estimativa_horas")
            if interval:
                st.caption(f"Sensibilidade do overhead: {format_hours(interval['min'])} sem overhead; {format_hours(interval['max'])} com {max(60, parameters['overhead_sessao_min'])} min por sessão. Essa faixa é um cenário de cálculo, sem interpretação de intervalo estatístico.")
            st.caption("O cálculo só é substituído após a consulta completa. Falhas de rede ou limites de API preservam o resultado e sua data. A atualização em execução é salva no cache local do servidor.")

    investment()


BASES = (
    ("IF.data", "principal", "trimestre"),
    ("COSIF 4060", "bloprudencial", "mes"),
    ("COSIF 4010", "cosif_4010", "mes"),
    ("SCR por porte", "scr_segmento", "mes"),
    ("Pagamentos", "spb_meios_pagamento", "trimestre_aaaamm"),
)
_MESES = ("Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez")


def _competencia(periodo: str, formato: str) -> tuple[int, int] | None:
    texto = str(periodo).replace("-", "")
    try:
        if formato == "trimestre":
            trimestre, ano = texto.split("/")
            return int(ano), int(trimestre) * 3
        return int(texto[:4]), int(texto[4:6])
    except (ValueError, IndexError):
        return None


def ultimas_bases(raiz: Path = ROOT) -> list[tuple[str, str]]:
    """Última competência de cada base publicada, lida dos manifestos (sem abrir os dados)."""
    import json

    linhas = []
    for rotulo, pasta, formato in BASES:
        try:
            periodos = json.loads((raiz / "data/bundled" / pasta / "metadata.json").read_text())["periodos"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        datas = [d for d in (_competencia(p, formato) for p in periodos) if d]
        if not datas:
            continue
        ano, mes = max(datas)
        texto = (f"{mes // 3}T{str(ano)[-2:]}" if formato.startswith("trimestre")
                 else f"{_MESES[mes - 1]}/{str(ano)[-2:]}")
        linhas.append((rotulo, texto))
    return linhas


# Atalhos para áreas dentro de uma tela, exibidos logo depois dela.
ATALHOS = {
    "Estatísticas Crédito BC": (
        ("Crédito por porte (S1–S5)", {"menu": "Crédito por Porte (S1–S5)"},
         "Carteira, participação, crescimento e inadimplência dos segmentos prudenciais."),
        ("Liquidez e solvência", {"menu": "Estatísticas Crédito BC", "area": "liquidez"},
         "Liquidez do sistema bancário, LCR e NSFR do S1 e Basileia do SFN."),
    ),
}


def _item(rotulo: str, parametros: dict, descricao: str) -> str:
    return (f'<li><a href="?{urlencode(parametros)}" target="_self">'
            f'<span class="home-nome">{escape(rotulo)}</span>'
            f'<span class="home-desc">{escape(descricao)}</span></a></li>')


def html_inicio(bases=None) -> str:
    from utils.header_navigation import NAVIGATION_GROUPS

    descricoes = {module.label: module.description for module in MODULES}
    blocos = []
    for grupo, rotulos in NAVIGATION_GROUPS:
        itens = "".join(
            _item(rotulo, {"menu": rotulo}, descricoes[rotulo])
            + "".join(_item(*atalho) for atalho in ATALHOS.get(rotulo, ()))
            for rotulo in rotulos if rotulo in descricoes
        )
        if itens:
            blocos.append(f'<section class="home-bloco"><h2>{escape(grupo)}</h2><ul class="home-lista">{itens}</ul></section>')
    bases = ultimas_bases() if bases is None else bases
    faixa = ("<ul class=\"home-bases\" aria-label=\"Última competência de cada base\"><li>Bases publicadas</li>"
             + "".join(f"<li>{escape(r)} <b>{escape(c)}</b></li>" for r, c in bases) + "</ul>") if bases else ""
    return (
        '<p class="home-sobrelinha">Dados oficiais do Banco Central</p>'
        '<h1 class="home-titulo">Bancos, crédito e pagamentos no Brasil, numa consulta só.</h1>'
        '<p class="home-lede">O <b>toma.conta</b> reúne IF.data, COSIF, SCR.data, SGS e as estatísticas de pagamentos. '
        'Cada tela guarda o recorte escolhido e exporta para Excel e PowerPoint com a fonte e a competência.</p>'
        + faixa + "".join(blocos)
    )


def render(api):
    st.html(ABOUT_CSS)
    with st.container(key="about_content"):
        st.html(html_inicio())
        with st.expander("Sobre o projeto", expanded=False):
            render_investment(token=api["_obter_token_github"]()[0])
            rows = "".join(f"<tr><td><strong>{escape(component)}</strong></td><td>{escape(function)}</td></tr>" for component, function in STACK)
            st.markdown(f'<div class="stack-panel"><table><thead><tr><th>Componente</th><th>Função</th></tr></thead><tbody>{rows}</tbody></table></div>', unsafe_allow_html=True)
        st.html('<p class="home-rodape">Desenvolvido por Matheus Prates, CFA · Ferramenta aberta para análise de instituições financeiras brasileiras.</p>')
