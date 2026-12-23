"""Autoatendimento do site público. Sem upload nem credenciais do GitHub no navegador."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import secrets
from threading import Lock
import time
from zoneinfo import ZoneInfo

import streamlit as st

from utils.ifdata_cache.diagnostics import max_period_from_metadata, normalize_period_reference
from utils.ifdata_cache.public_actions import GitHub, LINK, PublicError, confirmation
from utils.ifdata_cache.public_data import GROUPS, REPO, SOURCES
from utils.ifdata_cache.public_reader import actions_token, enabled, sync_public
from tabs import susep_update

OPERATIONS = {"publicar": "Publicação", "consultar": "Consulta", "restaurar": "Restauração"}
ZONE = ZoneInfo("America/Sao_Paulo")
LOGIN = "tc_public_auth"
RUN = "tc_public_run"
SEGUROS = "seguros"
LABELS = {
    "principal": "IF.data · Resumo", "capital": "Capital", "ativo": "Ativo", "passivo": "Passivo",
    "principal_individual": "Resumo individual", "dre": "DRE consolidada", "dre_individual": "DRE individual",
    "carteira_pf": "Carteira PF", "carteira_pj": "Carteira PJ", "carteira_instrumentos": "Instrumentos financeiros",
    "derived_metrics": "Indicadores consolidados", "derived_metrics_individual": "Indicadores individuais",
    "critical_screens": "Snapshot e Peers", "balancete_individual": "Balancetes individuais",
    "bloprudencial": "Balancetes prudenciais", "cosif_4010": "COSIF 4010",
    **{k: GROUPS[g][0] for g, k in SOURCES.items()},
}
PAYMENTS = {
    "nucleo_mensal": "Pagamentos mensais", "nucleo_trimestral": "Pagamentos trimestrais", "cartoes": "Cartões",
    "intercambio": "Intercâmbio", "portador": "Portadores", "desconto": "Desconto", "atm": "Caixas eletrônicos",
    "terminais": "Terminais", "estabelecimentos_credenciados": "Estabelecimentos credenciados",
    "infra_estabelecimentos": "Infraestrutura", "canais_servicos": "Serviços por canal",
    "canais_transacoes": "Transações por canal",
}
MONTHS = "jan fev mar abr mai jun jul ago set out nov dez".split()
FINANCE = ("principal", "bloprudencial", "balancete_individual", "cosif_4010")
EFFECTS = ("Snapshot, Peers e Rankings", "Balanço e DRE prudencial", "Balanço e DRE individual", "Explorador COSIF por instituição")


def display_period(value, source):
    value = str(value or "")
    if value == "…":
        return value
    if len(value) == 10 and source == SOURCES["taxas"]:
        try:
            return datetime.strptime(value, "%Y-%m-%d").strftime("%d/%m/%y")
        except ValueError:
            return "N/D"
    if source == SOURCES["pagamentos"] and len(value) == 5 and value.isdigit() and value[-1] in "1234":
        return f"{value[-1]}T{value[2:4]}"
    value = normalize_period_reference(value)
    if len(value) != 6 or not value.isdigit() or not 1 <= int(value[4:]) <= 12:
        return "N/D"
    m = int(value[4:])
    if source not in {*SOURCES.values(), "bloprudencial", "cosif_4010"} and m % 3 == 0:
        return f"{m // 3}T{value[2:4]}"
    return f"{MONTHS[m - 1]}/{value[2:4]}"


def _time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(ZONE).strftime("%d/%m/%Y às %Hh%M")


def _current(manager, key):
    try:
        cache = manager.get_cache(key)
        data, meta = cache.coherent_read_paths()
        if data.is_file() and meta.is_file():
            return display_period(max_period_from_metadata(json.loads(meta.read_bytes())), key)
    except (OSError, ValueError, RuntimeError, KeyError):
        pass
    return "N/D"


@st.cache_resource(show_spinner=False)
def _access():
    # A senha digitada não é mantida na sessão. A rotação invalida a sessão antiga.
    return Lock(), deque(), secrets.token_bytes(32)


def _valid(password):
    expiry, signature = st.session_state.get(LOGIN, (0, ""))
    return bool(password and time.time() < expiry and hmac.compare_digest(
        signature, hmac.new(_access()[2], password.encode(), hashlib.sha256).hexdigest()))


def _login(password):
    if _valid(password):
        return True
    st.session_state.pop(LOGIN, None)
    st.session_state.pop(RUN, None)
    if not password:
        st.caption("Esta instalação está em modo de consulta. A atualização pelo site ainda não foi habilitada.")
        return False
    with st.form("tc_login", clear_on_submit=True, border=False):
        left, right = st.columns([3, 1], vertical_alignment="bottom")
        entered = left.text_input("Senha de atualização", type="password", placeholder="Acesso do analista autorizado")
        clicked = right.form_submit_button("Entrar", type="primary", width="stretch")
    if clicked:
        lock, failures, salt = _access()
        with lock:
            now = time.time()
            while failures and failures[0] <= now - 60:
                failures.popleft()
            if len(failures) >= 8:
                st.warning("Muitas tentativas. Aguarde um minuto para tentar novamente.")
            elif hmac.compare_digest(password.encode(), entered.encode()):
                failures.clear()
                st.session_state[LOGIN] = now + 1800, hmac.new(salt, password.encode(), hashlib.sha256).hexdigest()
            else:
                failures.append(now)
                st.error("Senha incorreta.")
        if _valid(password):
            st.rerun()
    return False


def _logout():
    for key in (LOGIN, RUN, susep_update.PEDIDO):
        st.session_state.pop(key, None)


def _send(gh, group, approval=""):
    st.session_state[RUN] = gh.dispatch(group, approval)
    st.rerun()


def _others(manager, visible, label):
    with st.expander(label):
        rows = [{"Base": LABELS[k], "Em uso": _current(manager, k)} for k in LABELS if k not in visible]
        if SEGUROS not in visible:
            rows.append({"Base": susep_update.NOME, "Em uso": susep_update.em_uso()})
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption("As datas indicam a última competência em cada base. Grandes Bancos segue rotina própria.")


def _tables(manager, group, active):
    st.markdown("#### Dados em uso")
    if active:
        st.caption(f"Versão {active['sequence']} · publicada em {_time(active['published'])} · horário de Brasília")
    rows = [{"Fonte": LABELS[k], "Em uso": _current(manager, k), "Onde aparece": effect}
            for k, effect in zip(FINANCE, EFFECTS)] if group == "financeiro" else [
        {"Fonte": GROUPS[group][0], "Em uso": _current(manager, SOURCES[group]), "Onde aparece": GROUPS[group][1]}]
    st.dataframe(rows, hide_index=True, width="stretch")
    _others(manager, FINANCE if group == "financeiro" else (SOURCES[group],), "Consultar as demais bases")


def _review(report):
    from tabs.financial_update_panel import _money, KIND_LABELS
    st.warning("A atualização parou para revisão contábil. A equipe continua com a versão anterior.")
    for check in report["checks"]:
        if not check["blocked"]:
            continue
        st.write(f"{check['blocked']} pendência(s) · até 50 exibidas")
        rows = []
        for item in check["review"]:
            amount = item.get("total_brl")
            previous = item.get("previous_brl")
            if item["kind"] == "sumiu":
                previous, amount = amount, None
            rows.append({"Período": display_period(item.get("period") or check["month"], "bloprudencial"),
                         "Ocorrência": KIND_LABELS.get(item["kind"], "Revisão"), "Conta": item["account"] or "—",
                         "Descrição": item.get("name") or "—", "Documento": item["document"], "Anterior": _money(previous) if previous is not None else "—",
                         "Atual": _money(amount) if amount is not None and item["kind"] != "divergencia" else "—"})
        if rows:
            st.dataframe(rows, hide_index=True, width="stretch")
    st.caption("Encaminhe o comprovante ao responsável pelas regras contábeis. Refazer a consulta aplica as regras vigentes.")


def _impact(report):
    """Separar novas competências de correções em datas já divulgadas."""
    rows, dates, periods = [], [], []
    historical = False
    for item in report["changes"]:
        key = item["source"]
        before, after = (display_period(item[k], key) for k in ("before", "after"))
        revisions = item.get("revisions", [])
        historical |= bool(revisions or item.get("modified") or item.get("removed"))
        if before != after and after != "N/D":
            dates.append(after)
        if "added" in item:
            rows.append({"Base": LABELS[key], "Antes": before, "Prévia": after, "Incluídos": item["added"],
                         "Alterados": item["modified"], "Removidos": item["removed"]})
        for year, detail in item.get("years", {}).items():
            label = "SCR por UF · " + year
            historical |= bool(detail["revisions"])
            rows.append({"Base": label, "Antes": before, "Prévia": after, "Incluídos": detail["added"],
                         "Alterados": detail["modified"], "Removidos": detail["removed"]})
            periods.append({"Base": label, "Períodos novos": "—",
                            "Períodos revistos": ", ".join(display_period(p, key) for p in detail["revisions"]) or "—"})
        for name, delta in item.get("datasets", {key: item}).items():
            if delta.get("revisions") or delta.get("new_periods"):
                def fmt(kind):
                    source = "principal" if name in PAYMENTS and name != "nucleo_mensal" else key
                    return ", ".join(display_period(p, key if len(p) == 5 else source) for p in delta.get(kind, [])) or "—"
                periods.append({"Base": LABELS.get(name, PAYMENTS.get(name, name)),
                                "Períodos novos": fmt("new_periods"), "Períodos revistos": fmt("revisions")})
    return rows, periods, historical, next(iter(dates), "revisão" if historical else "atualização")


def _show_impact(report):
    rows, periods, historical, target = _impact(report)
    if report["status"] == "ready":
        if historical:
            st.warning("Há alterações em períodos já publicados. Confira as datas e os registros antes de decidir.")
        else:
            st.success("Prévia pronta para conferência. Os dados em uso continuam iguais.")
    if rows:
        by_name = {row["Base"]: row for row in periods}
        for row in rows:
            if historical:
                row["Períodos revistos"] = by_name.get(row["Base"], {}).get("Períodos revistos", "—")
            if row["Antes"] == row["Prévia"] and by_name.get(row["Base"], {}).get("Períodos novos", "—") != "—":
                row["Períodos novos"] = by_name[row["Base"]]["Períodos novos"]
        st.dataframe(rows, hide_index=True, width="stretch")
        if report["group"] == "scr":
            st.caption("A primeira linha resume as regiões. O detalhe por UF cobre os mesmos dados e deve ser lido em separado.")
        else:
            st.caption("As contagens incluem mudanças em valores e cadastros.")
    elif periods:
        st.dataframe(periods, hide_index=True, width="stretch")
    with st.expander("Totais por base e indicadores recalculados"):
        st.dataframe([{"Base": LABELS[c["source"]], "Antes": display_period(c["before"], c["source"]),
                       "Prévia": display_period(c["after"], c["source"]),
                       "Registros antes": c["rows_before"], "Registros depois": c["rows_after"]}
                      for c in report["changes"]], width="stretch", hide_index=True)
    return historical, target


@st.cache_resource(max_entries=4, ttl=300, show_spinner=False)
def _review_bytes(_gh, _run, sha):
    data = _gh.artifact(_run, "revisoes")
    if hashlib.sha256(data).hexdigest() != sha:
        raise PublicError("O Excel diverge da consulta. Gere outra prévia antes de publicar.")
    return data


def _result(gh, run, report, active):
    state, group = report["status"], report["group"]
    if report.get("excluded"):
        missing = ", ".join(display_period(p, SOURCES[group]) for p in sorted(report["excluded"]))
        st.info(f"Os dados de {missing} ficaram fora da prévia porque faltam informações de segmentos do SCR.")
    if run["conclusion"] != "success" or state == "blocked":
        st.error(report.get("message") if state == "blocked" else "O GitHub não confirmou a conclusão. Consulte o histórico.")
    elif state == "unchanged":
        st.success("Nenhuma alteração encontrada. A equipe continua usando a mesma versão.")
    elif state == "review":
        _review(report)
    elif state in ("published", "restored"):
        if state == "restored":
            st.caption("O GitHub restaurou o pacote anterior para todas as bases.")
        if (active and active["version"] == report["version"] and active["sha256"] == report["sha256"]
                and active["sequence"] == report["sequence"]):
            st.success(f"Versão {active['sequence']} em uso. O site conferiu e abriu o pacote publicado.")
        elif active and active["sequence"] > report["sequence"]:
            st.info("Já existe uma publicação mais recente em uso.")
        else:
            st.info("O GitHub confirmou a publicação. A leitura desta versão no site ainda está pendente.")
            if st.button("Conferir leitura no site"):
                sync_public.clear()
                st.rerun()
        st.link_button("Ver pacote no GitHub", f"https://github.com/{REPO}/releases/tag/{report['version']}")
    if state in ("ready", "published") and run["conclusion"] == "success":
        historical, target = _show_impact(report)
        if state == "ready":
            key = confirmation(run, report)
            outdated = ((active or {}).get("version") != report.get("previous")
                        or (active or {}).get("sequence", 0) + 1 != report["sequence"])
            expired = datetime.now(timezone.utc) - datetime.fromisoformat(report["created"]) > timedelta(hours=24)
            if outdated or expired:
                st.warning("Esta prévia venceu ou a base em uso mudou. Confira a publicação atual e faça uma nova consulta.")
                if st.button("Conferir versão atual"):
                    sync_public.clear()
                    st.rerun()
            else:
                if report.get("review_file"):
                    review = report["review_file"]
                    if review["partial"]:
                        st.warning("O Excel mostra uma amostra de até 10 mil registros nas tabelas " + ", ".join(review["partial"]))
                    st.download_button("Comparar registros no Excel", _review_bytes(gh, run, review["sha256"]),
                                       f"revisoes-{run['id']}.xlsx", icon=":material/download:", on_click="ignore",
                                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                checked = True
                if historical:
                    checked = st.checkbox("Conferi as alterações em períodos já publicados.", key="conferi_" + key)
                st.caption("A publicação disponibiliza os dados para todos os visitantes do site. A versão anterior fica guardada.")
                publish, keep = st.columns([3, 2])
                if publish.button(f"Publicar {target} no site", type="primary", key="publicar_" + key, disabled=not checked, width="stretch") and checked:
                    _send(gh, group, key)
                if keep.button("Manter versão atual", width="stretch"):
                    st.session_state.pop(RUN, None)
                    st.rerun()
    if report.get("checks"):
        total = sum(item["checks"] for item in report["checks"])
        n = f"{total:,}".replace(",", ".")
        warnings = sum(item["warnings"] for item in report["checks"])
        with st.expander(f"{n} conferências realizadas · {warnings} avisos"):
            for check in report["checks"]:
                st.write(f"{display_period(check['month'], 'bloprudencial')} · {check['institutions']} conglomerados · "
                         f"{check['checks']} conferências · {check['warnings']} avisos · {check['blocked']} pendências.")
                for label, count in check.get("warning_types", {}).items():
                    st.caption(f"{count} · {label}")
    st.download_button("Baixar comprovante", json.dumps({"pedido": run["id"], "horario": run["created_at"], **report},
                       ensure_ascii=False, indent=2), f"pedido-{run['id']}.json", mime="application/json", on_click="ignore")


def _track(gh, number, active):
    run = gh.run(number)
    event, _, code = run["display_title"].partition(" · ")
    operation = OPERATIONS.get(event, "Consulta")
    st.markdown("#### " + GROUPS.get(code, ("Banco Central",))[0])
    st.caption(f"{operation} · pedido {number} · {_time(run['created_at'])}")
    if run["status"] != "completed":
        st.info("Pedido em andamento. Você pode fechar a página e acompanhar pelo histórico.")
        @st.fragment(run_every=15)
        def poll():
            if time.time() >= st.session_state.get(LOGIN, (0,))[0]:
                st.rerun()
            try:
                if gh.run(number)["status"] == "completed":
                    if event in {"publicar", "restaurar"}:
                        sync_public.clear()
                    st.rerun()
            except Exception:
                st.caption("Não foi possível consultar o andamento agora.")
        poll()
    elif run["conclusion"] not in {"success", "failure"}:
        st.warning("A execução não foi concluída. Confira a versão em uso antes de repetir.")
    else:
        _result(gh, run, gh.artifact(run, "previa"), active)
    st.link_button("Detalhes no GitHub", f"https://github.com/{REPO}/actions/runs/{number}")
    return code if code in GROUPS else "financeiro"


def _history(gh):
    with st.expander("Histórico de consultas e publicações"):
        runs = gh.history()
        if not runs:
            st.caption("Ainda não há pedidos.")
            return
        by_id = {row["id"]: row for row in runs}
        def title(number):
            row = by_id[number]
            event, _, code = row["display_title"].partition(" · ")
            label = OPERATIONS.get(event, "Consulta")
            base = GROUPS.get(code, ("Banco Central",))[0]
            status = {"success": "Concluído", "failure": "Interrompido", "cancelled": "Cancelado"}.get(
                row["conclusion"], "Em andamento")
            return f"{_time(row['created_at'])} · {label} · {base} · {status} · {row['id']}"
        selected = st.selectbox("Pedidos recentes", list(by_id), format_func=title)
        if st.button("Abrir pedido"):
            st.session_state[RUN] = selected
            st.rerun()


def render(api):
    st.markdown("## Atualizar base")
    manager = api["get_cache_manager"]()
    snapshot = api.get("_official_read_snapshot")
    active = snapshot.manifest["metadata"].get("public") if snapshot else None
    if not enabled():
        st.info("Atualizações pausadas. Você está consultando a base de referência do site.")
        _tables(manager, "financeiro", None)
        return
    st.write("Escolha a base, consulte a fonte e confira o que muda.")
    password, token = api["_senha_admin_configurada"](), actions_token()
    opened = _login(password)
    group = "financeiro"
    if opened and token:
        client = GitHub(token)
        try:
            number = st.session_state.get(RUN)
            if number:
                try:
                    group = _track(client, number, active)
                finally:
                    if st.button("Voltar às bases", type="tertiary"):
                        st.session_state.pop(RUN, None)
                        st.rerun()
            else:
                left, right = st.columns([3, 1], vertical_alignment="bottom")
                group = left.selectbox("Base", [*GROUPS, SEGUROS], key="tc_base_group",
                                       format_func=lambda code: susep_update.NOME if code == SEGUROS else GROUPS[code][0])
                if group == SEGUROS:
                    susep_update.publico(client, right, lambda: not _valid(password))
                elif right.button("Consultar BCB", icon=":material/sync:", type="primary", width="stretch"):
                    _send(client, group)
            if group != SEGUROS:
                _history(client)
        except PublicError as exc:
            st.warning(str(exc))
            st.link_button("Abrir a automação no GitHub", LINK)
        except Exception:
            st.warning("O acompanhamento ficou indisponível. Abra o histórico no GitHub antes de repetir o pedido.")
            st.link_button("Abrir o histórico no GitHub", LINK)
    if not password or (opened and not token):
        st.link_button("Atualizar pelo GitHub", LINK)
        st.caption("Alternativa para quem tem acesso de escrita ao repositório. Selecione consultar na automação Atualizar base.")
    if opened:
        st.button("Encerrar acesso", type="tertiary", on_click=_logout)
    if group == SEGUROS:
        _others(manager, (SEGUROS,), "Consultar as bases do Banco Central")
    else:
        _tables(manager, group, active)
