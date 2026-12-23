"""Página inicial: uma busca que abre o Snapshot da instituição; o resto fica no menu."""
from __future__ import annotations

from html import escape
from pathlib import Path

import streamlit as st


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
.st-key-home_rodape p, .st-key-home_rodape button p {margin:0; font-size:.78rem; line-height:1.4; color:var(--suave);}
/* Nome e botão na mesma linha de base: cada item ganha a mesma caixa, sem as margens padrão. */
.st-key-home_rodape > [data-testid="stElementContainer"] {height:1.5rem; display:flex; align-items:center;}
.st-key-home_rodape [data-testid="stMarkdownContainer"] {margin:0 !important;}
.st-key-home_rodape [data-testid="stButton"] {display:flex; align-items:center;}
.st-key-home_rodape button {min-height:0; height:auto; padding:0; border:0; background:none; box-shadow:none;}
.sobre-texto {font-size:1rem; line-height:1.6; color:#16202A; margin:0 0 .75rem;}
.sobre-nota {font-size:.82rem; color:#6B7782; margin:0;}
.sobre-assinatura {margin-top:1.4rem; padding-top:1.1rem; border-top:1px solid #E3E8EC; color:#16202A;}
.sobre-autor {margin:0 0 .9rem; font-size:1.05rem; font-weight:600 !important; letter-spacing:-.01em;}
.sobre-grupos {display:grid; grid-template-columns:2fr 1fr; gap:1rem 2rem;}
.sobre-grupo h4 {margin:0 0 .35rem; padding:0; font-size:.74rem; font-weight:500; color:#6B7782;}
.sobre-grupo ul {margin:0; padding:0; list-style:none; font-size:.86rem; line-height:1.55;}
.sobre-grupo li {margin:0; padding:0;}
.sobre-grupo--equipe ul {columns:2; column-gap:1.5rem;}
@media (max-width:560px) {.sobre-grupos {grid-template-columns:1fr;}}
@media (hover:hover) and (pointer:fine) {.st-key-home_rodape button:hover p {color:var(--tinta);}}
@media (prefers-reduced-motion:reduce) {.st-key-home_atalhos button, .st-key-home_campo [data-baseweb="select"] > div {transition:none;}}
</style>
"""


BASES = (
    ("IF.data", "principal", "trimestre"),
    ("COSIF 4060", "bloprudencial", "mes"),
    ("COSIF 4010", "cosif_4010", "mes"),
    ("SCR por porte", "scr_segmento", "mes"),
    ("Pagamentos", "spb_meios_pagamento", "trimestre_aaaamm"),
    ("Seguros", "susep", "mes"),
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
            if pasta == "susep":
                periodos = [json.loads((raiz / "data/bundled/susep/meta.json").read_text())["competencia_final"]]
            else:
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
SOBRE = (
    "O toma.conta começou como um teste: usar inteligência artificial para tratar um dado do Banco "
    "Central que pouco usávamos nas análises de crédito, a taxa de juros de cada instituição, produto a "
    "produto, apurada a cada dia útil. O dado é público, mas acompanhá-lo à mão exigiria baixar e tratar "
    "centenas de tabelas por mês no Excel.",
    "Partindo de um script que baixava essas tabelas, fui montando a ferramenta no meu tempo livre, com "
    "ajuda de LLMs e sem formação em programação. Depois vieram outras bases públicas do BC e da Susep: "
    "balanços, carteiras, estatísticas do sistema.",
    "O nome vem de tomar nota dos números dos balanços e tomar conta do que está ao nosso alcance e "
    "confiado ao nosso cuidado.",
    "A ideia é que perguntar saia barato, e responder também. Quem pede um número não deveria pensar duas "
    "vezes por causa do trabalho que ele dá, e quem responde deveria conseguir montá-lo e conferi-lo em minutos.",
    "Ainda pode haver erros e lacunas: use as informações com senso crítico. Sugestões e correções são "
    "muito bem-vindas.",
)
AUTOR = "Matheus Prates, CFA"
# Equipe em ordem alfabética; a liderança segue a ordem informada.
EQUIPE = tuple(sorted((
    "Leonardo Mariano", "Thiago Amaral", "Natalia Guimarães", "Mizael Alves",
    "Victor Lucena", "Jefferson Guimarães", "Lucas Machado",
)))
LIDERANCA = ("Paulo Amora", "Ana Paula Silva da Cruz", "Gabriel Guedes")
NOTA_TECNICA = "Feito em Python e Streamlit, com dados públicos do BC (IF.data, COSIF, SGS, SCR.data) e da Susep."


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


@st.dialog("Sobre o projeto", width="medium")
def _sobre(api) -> None:
    paragrafos = "".join(f'<p class="sobre-texto">{escape(p)}</p>' for p in SOBRE)
    st.html(f'{paragrafos}<p class="sobre-nota">{escape(NOTA_TECNICA)}</p>{html_assinatura()}')


def html_assinatura() -> str:
    def grupo(titulo: str, nomes, classe: str) -> str:
        itens = "".join(f"<li>{escape(n)}</li>" for n in nomes)
        return f'<div class="sobre-grupo {classe}"><h4>{escape(titulo)}</h4><ul>{itens}</ul></div>'

    return (f'<div class="sobre-assinatura"><p class="sobre-autor">{escape(AUTOR)}</p>'
            f'<div class="sobre-grupos">{grupo("Equipe de Crédito – IFs", EQUIPE, "sobre-grupo--equipe")}'
            f'{grupo("Liderança", LIDERANCA, "sobre-grupo--lideranca")}</div></div>')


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
        st.html('<h1 class="home-pergunta">Qual instituição financeira você quer analisar?</h1>')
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
        with st.container(horizontal=True, vertical_alignment="center", key="home_rodape"):
            st.markdown("Matheus Prates, CFA", width="content")
            if st.button("Sobre o projeto", key="home_sobre"):
                _sobre(api)
