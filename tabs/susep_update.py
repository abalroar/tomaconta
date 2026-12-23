"""Seguros (Susep) na tela Atualizar Base.

No site público, o botão aciona o robô ``atualizar_susep.yml``; na instalação local, a leitura roda aqui mesmo. Nos dois
casos quem lê, confere e grava é ``scripts/build_susep.py``.
"""
from __future__ import annotations

from datetime import datetime
from email.utils import parsedate_to_datetime
import json
from zoneinfo import ZoneInfo

import streamlit as st

from scripts import build_susep as B
from utils.ifdata_cache.public_actions import LINK_SUSEP, PublicError
from utils.seguros_setorial import texto
from utils.susep_seguros import mes_curto

NOME = "Seguros (Susep)"
PEDIDO = "tc_susep_run"
_ZONA = ZoneInfo("America/Sao_Paulo")


def meta() -> dict:
    try:
        return json.loads((B.SAIDA / "meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def em_uso() -> str:
    fim = meta().get("competencia_final")
    return mes_curto(int(fim)) if fim else "N/D"


@st.cache_data(ttl=600, show_spinner="Consultando o site da Susep…")
def _site(etag: str) -> dict:
    return B.verificar()


def _quando(iso: str) -> str:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(_ZONA).strftime("%d/%m/%Y às %Hh%M")


def _situacao() -> dict | None:
    """Mostra a base em uso ao lado do site da Susep. Devolve None se o site não responder."""
    base = meta()
    try:
        estado = _site(base.get("etag", ""))
    except B.ErroSusep as exc:
        st.warning(f"{exc} A base em uso continua disponível.")
        estado = None
    uso = em_uso()
    if estado:
        publicado = parsedate_to_datetime(estado["site"]["publicado"]).astimezone(_ZONA).strftime("%d/%m/%Y")
        novo = mes_curto(estado["site"]["competencia"])
        if estado["mes_novo"]:
            st.info(f"A Susep publicou {novo}. A base em uso vai até {uso}.")
        elif estado["arquivo_novo"]:
            st.info(f"{uso} é o último mês publicado. A Susep regravou o arquivo em {publicado}, e pode haver revisão de meses anteriores.")
        else:
            st.success(f"Em dia. {uso} é o último mês publicado pela Susep.")
    st.dataframe([{"Fonte": NOME, "Em uso": uso, "No site da Susep": novo if estado else "N/D",
                   "Arquivo publicado em": publicado if estado else "N/D", "Onde aparece": "Seguros"}],
                 hide_index=True, width="stretch")
    return estado


def _mudancas() -> None:
    base = meta()
    if not base.get("gerado_em"):
        return
    antes, fim = base.get("competencia_anterior"), int(base["competencia_final"])
    avanco = f" Avançou de {mes_curto(int(antes))} para {mes_curto(fim)}." if antes and int(antes) != fim else ""
    st.caption(f"Última carga em {_quando(base['gerado_em'])}.{avanco} {base['companhias_ultimo_mes']} companhias no último mês.")
    if base.get("revisoes"):
        with st.expander(f"A Susep revisou {len(base['revisoes'])} ano(s) fechado(s)"):
            st.dataframe([{"Ano": str(r["ano"]), "Prêmio emitido antes (R$ bi)": texto(r["antes"] / 1e9, "1"),
                           "Depois (R$ bi)": texto(r["depois"] / 1e9, "1"),
                           "Variação": texto(r["depois"] / r["antes"] - 1, "+1%")} for r in base["revisoes"]],
                         hide_index=True, width="stretch")


REGRA = ("A base nova só entra se passar na conferência: meses completos, balanço do mercado fechado e anos encerrados "
         "sem mudança acima de 2%. Se não passar, a atual é mantida.")
ACEITAR = "Aceitar a revisão dos anos encerrados"


# =============================================================================
# SITE PÚBLICO
# =============================================================================


def publico(gh, botao, vence) -> None:
    """``botao`` é o espaço ao lado da lista de bases; ``vence()`` informa se a senha expirou."""
    estado = _situacao()
    pedido = st.session_state.get(PEDIDO)
    run = gh.susep_run(pedido)
    andamento = bool(run) and run["status"] != "completed"
    falhou = bool(run) and not andamento and run["conclusion"] != "success"
    aceitar = False
    if andamento:
        st.info(f"Atualização em andamento desde {_quando(run['created_at'])}. Você pode fechar a página.")

        @st.fragment(run_every=10)
        def acompanhar():
            if vence():
                st.rerun()
            try:
                if gh.susep_run(run["id"])["status"] == "completed":
                    _site.clear()
                    st.rerun()
            except PublicError:
                st.caption("Não foi possível consultar o andamento agora.")

        acompanhar()
    elif falhou:
        motivo = gh.motivo(run)
        st.error(f"A última atualização, de {_quando(run['created_at'])}, não foi concluída. "
                 + (motivo or "A base em uso foi mantida."))
        if "mudou" in motivo:
            aceitar = st.checkbox(ACEITAR, key="tc_susep_aceitar")
    elif run and estado and estado["mes_novo"] and pedido == run["id"]:
        st.info("A base foi conferida e publicada. O site leva alguns instantes para abrir a versão nova.")
        if st.button("Conferir agora"):
            _site.clear()
            st.rerun()
    elif run:
        st.caption(f"Última verificação da rotina automática: {_quando(run['created_at'])}, concluída.")
    if botao.button("Atualizar seguros", icon=":material/sync:", type="primary", width="stretch", disabled=andamento):
        st.session_state[PEDIDO] = gh.susep_start(aceitar)
        st.rerun()
    _mudancas()
    st.caption(f"{REGRA} A rotina também confere o site da Susep sozinha, em dias úteis às 9h.")
    st.link_button("Detalhes no GitHub", run["html_url"] if run and run.get("html_url") else LINK_SUSEP)


# =============================================================================
# INSTALAÇÃO LOCAL
# =============================================================================


def local() -> None:
    st.markdown(f"### {NOME}")
    _situacao()
    recado = st.session_state.pop("tc_susep_recado", None)
    if recado:
        st.success(recado)
    aceitar = st.session_state.get("tc_susep_revisao", False) and st.checkbox(ACEITAR, key="tc_susep_aceitar")
    if st.button("Atualizar seguros", icon=":material/sync:", type="primary", key="tc_susep_local"):
        with st.status("Lendo a base da Susep…") as andamento:
            try:
                fim = B.atualizar(aceitar_revisao=aceitar, avisar=st.write)
            except B.ErroSusep as exc:
                andamento.update(label="A base em uso foi mantida", state="error")
                st.session_state["tc_susep_revisao"] = "mudou" in str(exc)
                st.error(str(exc))
                return
        st.session_state["tc_susep_revisao"] = False
        _site.clear()
        st.session_state["tc_susep_recado"] = (f"Base atualizada até {mes_curto(fim['competencia'])}." if fim["status"] == "atualizada"
                                               else "Os números da Susep são os mesmos da base em uso.")
        st.rerun()
    _mudancas()
    st.caption(f"{REGRA} A carga local vale só para esta instalação; no site público, a base chega pelo GitHub.")
