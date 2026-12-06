"""Página inicial: uma busca que abre o Snapshot da instituição; o resto fica no menu."""
from __future__ import annotations

from html import escape
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from utils.development_hours import EstimateCache, TZ_BR, load_config, parse_datetime
from utils.sgs_credit_analytics import ITAU_ORANGE

ROOT = Path(__file__).resolve().parents[1]

ABOUT_CSS = """
<style>
.st-key-home {gap:0; --tinta:#16202A; --suave:#6B7782; --regua:#E3E8EC; max-width:40rem;}
.home-pergunta {margin:14vh 0 1.6rem; font-size:clamp(2rem,5vw,3.1rem); line-height:1.05; font-weight:600;
  letter-spacing:-.035em; color:var(--tinta); text-wrap:balance;}
.st-key-home_campo [data-baseweb="select"] > div {min-height:3.25rem; border-radius:10px; border-color:#C9D1D8;
  font-size:1.05rem; box-shadow:0 1px 0 rgba(22,32,42,.04); transition:border-color .15s ease, box-shadow .15s ease;}
.st-key-home_campo [data-baseweb="select"] > div:focus-within {border-color:var(--tinta); box-shadow:0 0 0 3px rgba(22,32,42,.08);}
.st-key-home_atalhos {margin-top:.9rem; gap:.15rem 1.15rem; flex-wrap:wrap;}
.st-key-home_atalhos button {min-height:0; padding:.15rem 0; border:0; background:none; box-shadow:none;
  color:var(--suave); font-size:.9rem; transition:color .15s ease;}
.st-key-home_atalhos button p {font-size:.9rem;}
.st-key-home_atalhos button:focus-visible {outline:2px solid #1f77b4; outline-offset:3px;}
@media (hover:hover) and (pointer:fine) {.st-key-home_atalhos button:hover {color:var(--tinta); background:none;}}
.st-key-home ul.home-bases {margin:12vh 0 0; padding:0; list-style:none; display:flex; flex-wrap:wrap; gap:.2rem 1.3rem;
  font-size:.78rem; color:var(--suave); font-variant-numeric:tabular-nums; letter-spacing:.01em;}
.st-key-home ul.home-bases li {margin:0; padding:0;}
.home-bases b {font-weight:500; color:var(--tinta);}
.st-key-home_rodape {margin-top:.35rem; gap:.8rem; align-items:center;}
.st-key-home_rodape p, .st-key-home_rodape button p {font-size:.78rem; color:var(--suave);}
.st-key-home_rodape button {min-height:0; padding:0; border:0; background:none; box-shadow:none;}
@media (hover:hover) and (pointer:fine) {.st-key-home_rodape button:hover p {color:var(--tinta);}}
@media (prefers-reduced-motion:reduce) {.st-key-home_atalhos button, .st-key-home_campo [data-baseweb="select"] > div {transition:none;}}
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


# Atalhos para os maiores conglomerados: rótulo curto → nome no cache curado.
ATALHOS = (
    ("Itaú", "ITAU - PRUDENCIAL"), ("BB", "BB - PRUDENCIAL"), ("Caixa", "CAIXA ECONÔMICA FEDERAL - PRUDENCIAL"),
    ("Bradesco", "BRADESCO - PRUDENCIAL"), ("Santander", "SANTANDER - PRUDENCIAL"),
    ("BTG", "BTG PACTUAL - PRUDENCIAL"), ("Nubank", "NU PAGAMENTOS - PRUDENCIAL"), ("C6", "BANCO C6 - PRUDENCIAL"),
)
STACK = (
    ("Python e Streamlit", "Processamento e interface web"),
    ("Pandas, NumPy e PyArrow", "Cálculos, recortes e armazenamento Parquet"),
    ("Plotly", "Gráficos interativos"),
    ("openpyxl e python-pptx", "Planilhas e slides editáveis"),
    ("IF.data, COSIF, CDSFN, SGS, SCR.data e Susep", "Fontes oficiais"),
)


def html_bases(bases) -> str:
    if not bases:
        return ""
    itens = "".join(f"<li>{escape(r)} <b>{escape(c)}</b></li>" for r, c in bases)
    return f'<ul class="home-bases" aria-label="Última competência de cada base">{itens}</ul>'


def _abrir(api, banco: str) -> None:
    st.session_state["snapshot_banco"] = banco
    st.session_state.pop("home_busca", None)
    api["_nav_para_menu"]("Snapshot")


def _ao_escolher(api) -> None:
    banco = st.session_state.get("home_busca")
    if banco:
        _abrir(api, banco)


@st.dialog("Sobre o projeto", width="large")
def _sobre(api) -> None:
    render_investment(token=api["_obter_token_github"]()[0])
    rows = "".join(f"<tr><td><strong>{escape(c)}</strong></td><td>{escape(f)}</td></tr>" for c, f in STACK)
    st.markdown(f'<div class="stack-panel"><table><thead><tr><th>Componente</th><th>Função</th></tr></thead>'
                f"<tbody>{rows}</tbody></table></div>", unsafe_allow_html=True)


def _rotulo(api, nome: str) -> str:
    alias = (st.session_state.get("dict_aliases") or {}).get(nome)
    return alias or str(nome).replace(" - PRUDENCIAL", "")


def render(api):
    st.html(ABOUT_CSS)
    try:
        bancos = api["_get_peers_filters_context"](api["_cache_version_token"]("critical_screens")).get("bancos_todos", [])
    except Exception:  # cache curado ausente: a home continua de pé, só sem a busca
        bancos = []
    with st.container(key="home"):
        st.html('<h1 class="home-pergunta">Qual instituição você quer abrir?</h1>')
        with st.container(key="home_campo"):
            st.selectbox("Instituição", bancos, index=None, key="home_busca",
                         placeholder="Nome, sigla ou apelido", label_visibility="collapsed",
                         format_func=lambda nome: _rotulo(api, nome), on_change=_ao_escolher, args=(api,))
        disponiveis = set(bancos)
        with st.container(horizontal=True, key="home_atalhos"):
            for rotulo, nome in ATALHOS:
                if nome in disponiveis:
                    st.button(rotulo, key=f"home_atalho_{rotulo}", on_click=_abrir, args=(api, nome))
        st.html(html_bases(ultimas_bases()))
        with st.container(horizontal=True, key="home_rodape"):
            st.markdown("Matheus Prates, CFA", width="content")
            if st.button("Sobre o projeto", key="home_sobre"):
                _sobre(api)
