"""Grandes Bancos: resultados trimestrais lidos dos sites de RI, lado a lado.

Única ponte entre o TomaConta e o módulo ``grandes_bancos``. O motor (leitura dos RIs, conferência,
base de safras) mora em ``grandes_bancos/gdes`` e roda fora do app, no workflow
``.github/workflows/grandes_bancos.yml``; esta tela só lê a base pronta em ``data/bundled/grandes_bancos``
(menos de 1 MB) e consulta, a cada hora, a listagem de arquivos dos sites de RI para saber se saiu
trimestre novo. Quando sai, dispara o robô sozinha (se houver token) e avisa na tela.

Ligar e desligar: ``TOMACONTA_GRANDES_BANCOS=0`` tira a tela do menu (ver docs/grandes_bancos.md).
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import time

import altair as alt
import pandas as pd
import requests
import streamlit as st

from grandes_bancos.gdes import carteira as CART
from grandes_bancos.gdes import conferir, exportar, extrair, fetch, quadros, saida_excel
from grandes_bancos.gdes import saida_html as H
from grandes_bancos.gdes import vistas as V
from grandes_bancos.gdes.periodo import deslocar, ordem

CHAVE = "Grandes Bancos"                  # chave do menu, dos links ?menu= e da ajuda
TITULO = "Comparativo Trimestral Grandes Bancos"
LEDE = ("Os números trimestrais dos maiores bancos, lidos dos próprios sites de relações com investidores "
        "e conferidos antes de entrar na base.")
REPO = os.environ.get("TOMACONTA_GDES_REPO", "abalroar/tomaconta")
RAMO = os.environ.get("TOMACONTA_GDES_RAMO", "main")
WORKFLOW = "grandes_bancos.yml"
TOKENS = ("GDES_ACTIONS_TOKEN", "GITHUB_PAT", "GH_TOKEN", "GITHUB_TOKEN")
INTERVALO_DISPARO = 6 * 3600          # o mesmo trimestre novo não dispara o robô mais de uma vez a cada 6 horas

SECOES = {
    "Visão geral": (),
    "Resultado": ("Máscara de resultado", "Rentabilidade e eficiência", "Capital e alavancagem"),
    "Crédito": ("Inadimplência", "Cobertura e estágio 3", "Custo de crédito"),
    "Carteira": ("Comparativo entre bancos", "Por banco", "Evolução"),
    "Guidance": (),
    "Fontes e atualização": (),
}

CSS = """
.gdes{font-family:inherit !important}
.gdes table,.gdes thead,.gdes tbody,.gdes tr,.gdes th,.gdes td{border:0 !important}
.gdes thead tr:last-child th{border-bottom:1px solid var(--line) !important}
.gdes table{margin:0 !important}
.gdes .rol.centro table{margin:0 auto !important}
.gdes.cab h4{font-size:1.05rem;font-weight:600;line-height:1.3;margin:0;padding:0}
.gdes.cab p{color:var(--muted);font-size:12.5px;margin:3px 0 0}
.gdes.cab em{color:var(--fg2);font-style:normal}
.gdes p.gt{font-size:13px;font-weight:600;margin:0 0 2px}
.gdes p.sec{font-size:14px;font-weight:600;margin:28px 0 6px !important}
.gdes p.txt{color:var(--fg2);font-size:13px;max-width:78ch;margin:0 0 6px !important}
.gdes p.txt a,.gdes.cab a{color:inherit}
.gdes ul.txt{color:var(--fg2);font-size:13px;max-width:78ch;margin:0 0 6px;padding-left:18px}
.gdes ul.txt li{margin:2px 0}
.st-key-gb_grade [data-testid="stHorizontalBlock"]{flex-wrap:wrap;row-gap:28px}
.st-key-gb_grade [data-testid="stColumn"]{min-width:min(100%,520px)}
.st-key-gb_exportar button{padding:2px 6px !important;min-height:0 !important}
.st-key-gb_exportar button p{font-size:13px !important}
.st-key-gb_robo button,.st-key-gb_robo a{padding:2px 6px !important;min-height:0 !important}
.st-key-gb_robo p{font-size:13px !important}
"""


# ---------------------------------------------------------------- estado que sobrevive à troca de tela
def _lembrar(chave: str, padrao):
    """Põe no session_state o último valor escolhido (ou o padrão) antes de criar o widget.
    O Streamlit apaga o estado de widget que some da tela; a cópia em _gb_mem_* volta com o usuário."""
    if chave not in st.session_state:
        st.session_state[chave] = st.session_state.get(f"_gb_mem_{chave}", padrao)


def _guardar(chave: str) -> None:
    st.session_state[f"_gb_mem_{chave}"] = st.session_state.get(chave)


def html(conteudo: str) -> None:
    st.markdown(f'<div class="gdes">{conteudo}</div>', unsafe_allow_html=True)


# ---------------------------------------------------------------- dados (só leitura da base pronta)
def _mtime() -> float:
    arq = extrair.OUT / "base.csv"
    return arq.stat().st_mtime if arq.exists() else 0.0


@st.cache_resource(show_spinner=False, max_entries=1)
def dados(mtime: float) -> V.Dados:
    return V.Dados(extrair.ler())


@st.cache_data(show_spinner=False, max_entries=1)
def erros(mtime: float) -> list[str]:
    arq = extrair.OUT / "erros.txt"
    return [e for e in arq.read_text().splitlines() if e.strip()] if arq.exists() else []


@st.cache_data(show_spinner=False, max_entries=1)
def situacao(mtime: float) -> dict:
    arq = extrair.OUT / "situacao.json"
    return json.loads(arq.read_text()) if arq.exists() else {"bancos": {}}


@st.cache_data(show_spinner=False, max_entries=1)
def base_excel(mtime: float) -> bytes:
    xls = io.BytesIO()
    saida_excel.gerar(dados(mtime).base, xls)
    return xls.getvalue()


def ultima_verificacao() -> dt.date | None:
    arq = extrair.OUT / "ultima_verificacao.txt"
    try:
        return dt.date.fromisoformat(arq.read_text().strip())
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- atualização: checagem no acesso e disparo do robô
@st.cache_data(ttl=3600, show_spinner=False)
def novidades(safras: dict) -> list[tuple[str, str, str]]:
    """Consulta a listagem de arquivos dos sites de RI (APIs JSON públicas, ~2 s para os 7 bancos).
    Devolve (banco, trimestre, data) dos trimestres já publicados que a base ainda não tem."""
    hoje, novos = dt.date.today(), []
    for banco, ultima in safras.items():
        try:
            docs = [d for ano in {hoje.year - 1, hoje.year} for d in fetch.listar(banco, ano)]
        except Exception:  # noqa: BLE001 — site fora do ar não derruba a tela
            continue
        principais = {"series", "release"} & {d["tipo"] for d in docs}
        achados = sorted({(d["periodo"], d["data"]) for d in docs
                          if d["tipo"] in principais and ordem(d["periodo"]) > ordem(ultima)}, key=lambda x: ordem(x[0]))
        if achados:
            novos.append((banco, *achados[-1]))
    return novos


def _token() -> str:
    for chave in TOKENS:
        try:
            valor = st.secrets.get(chave)
        except Exception:  # noqa: BLE001 — sem secrets.toml
            valor = None
        valor = str(valor or os.environ.get(chave) or "").strip()
        if valor:
            return valor
    return ""


def _cabecalhos(token: str) -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def disparar(motivo: str) -> tuple[bool, str]:
    """workflow_dispatch do robô. Precisa de token com permissão Actions: read and write no repositório."""
    token = _token()
    if not token:
        return False, "sem token do GitHub configurado"
    try:
        r = requests.post(f"https://api.github.com/repos/{REPO}/actions/workflows/{WORKFLOW}/dispatches",
                          headers=_cabecalhos(token), json={"ref": RAMO, "inputs": {"motivo": motivo[:120]}}, timeout=15)
    except requests.RequestException as exc:
        return False, f"GitHub fora do ar ({type(exc).__name__})"
    if r.status_code == 204:
        return True, "atualização disparada"
    if r.status_code in (401, 403, 404):
        return False, f"o token não pode disparar o workflow ({r.status_code}); precisa de Actions: read and write"
    return False, f"GitHub respondeu {r.status_code}"


@st.cache_resource(show_spinner=False)
def _disparos() -> dict:
    """Memória do processo: quando cada conjunto de novidades disparou o robô. Vale para todos os usuários."""
    return {}


def disparo_automatico(novos: list[tuple[str, str, str]]) -> str:
    """Trimestre novo publicado e fora da base: dispara o robô, no máximo uma vez a cada 6 horas por novidade."""
    if not novos or os.environ.get("TOMACONTA_GDES_AUTODISPARO", "1").strip().lower() in {"0", "false", "off", "nao", "não"}:
        return ""
    chave = tuple(sorted((b, t) for b, t, _ in novos))
    reg, agora = _disparos(), time.time()
    if chave in reg and agora - reg[chave][0] < INTERVALO_DISPARO:
        return reg[chave][1]
    ok, msg = disparar("novidade: " + ", ".join(f"{quadros.CURTO[b]} {t}" for b, t in chave))
    texto = ("a base está sendo atualizada e entra sozinha em cerca de 15 minutos" if ok
             else f"a atualização automática não rodou: {msg}")
    reg[chave] = (agora, texto)
    return texto


@st.cache_data(ttl=300, show_spinner=False)
def ultima_rodada() -> dict | None:
    """Última execução do robô no GitHub Actions (status, quando, link). None se a API não responder."""
    try:
        r = requests.get(f"https://api.github.com/repos/{REPO}/actions/workflows/{WORKFLOW}/runs",
                         headers=_cabecalhos(_token()), params={"per_page": 1}, timeout=10)
        runs = r.json().get("workflow_runs", []) if r.ok else []
    except (requests.RequestException, ValueError):
        return None
    if not runs:
        return None
    x = runs[0]
    return {"status": x.get("status"), "conclusao": x.get("conclusion"), "inicio": x.get("run_started_at") or x.get("created_at"),
            "url": x.get("html_url"), "evento": x.get("event")}


# ---------------------------------------------------------------- peças da tela
def cabecalho(D: V.Dados, v: V.Vista, exportar_ok: bool = True) -> None:
    """Título da vista com data-base e a última consulta aos sites, e os botões de exportação à direita."""
    meta = f"Dados até {D.ult}"
    verif = ultima_verificacao()
    if verif:
        meta += f"; base lida dos sites de RI em {verif:%d/%m/%Y}"
    novos = novidades({b: D.ultimo(b) for b in D.bancos})
    aviso = ""
    if novos:
        partes = [f"{quadros.CURTO[b]} publicou o {t} em {dt.date.fromisoformat(d):%d/%m}" for b, t, d in novos]
        estado = disparo_automatico(novos)
        aviso = "; ".join(partes) + (f": {estado}" if estado else ", ainda fora da base") + "."
    with st.container(horizontal=True, vertical_alignment="bottom", gap="medium", key="gb_cab"):
        st.markdown(f'<div class="gdes cab"><h4>{H.e(v.titulo)}</h4><p>{H.e(meta)}'
                    + (f"<br><em>{H.e(aviso)}</em>" if aviso else "") + "</p></div>",
                    unsafe_allow_html=True, width="stretch")
        if exportar_ok:
            with st.container(horizontal=True, horizontal_alignment="right", width="content", gap="small", key="gb_exportar"):
                nome = f"{v.chave}-{D.ult}"
                st.download_button("Excel", lambda: exportar.para_excel(v, "linha"), f"{nome}.xlsx", type="tertiary",
                                   on_click="ignore", icon=":material/download:", width="content",
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                   help="Tabela e gráficos nativos do Excel, dispostos como slide")
                st.download_button("PowerPoint", lambda: exportar.para_pptx(v, "linha"), f"{nome}.pptx", type="tertiary",
                                   on_click="ignore", icon=":material/download:", width="content",
                                   mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                                   help="Um slide com a tabela e outro com os gráficos, editáveis")
    st.write("")


def bancos_sel(D: V.Dados) -> V.Dados:
    """Só os bancos escolhidos nas pílulas (padrão: os cinco grandes). Lido antes de montar a vista,
    porque a exportação no cabeçalho já sai com a seleção."""
    nomes = st.session_state.get("gb_bancos") or st.session_state.get("_gb_mem_gb_bancos") \
        or [quadros.CURTO[b] for b in quadros.GRANDES]
    return D.com([b for b in D.bancos if quadros.CURTO[b] in nomes])


def escolher_bancos(D: V.Dados, disponiveis: list[str] | None = None) -> None:
    opcoes = [quadros.CURTO[b] for b in (disponiveis or D.bancos)]
    _lembrar("gb_bancos", [quadros.CURTO[b] for b in quadros.GRANDES])
    st.session_state["gb_bancos"] = [x for x in st.session_state["gb_bancos"] or [] if x in opcoes]
    st.pills("Bancos", opcoes, selection_mode="multi", key="gb_bancos", label_visibility="collapsed",
             on_change=_guardar, args=("gb_bancos",), width="content")


def com_carteira(D: V.Dados) -> list[str]:
    return [b for b in D.bancos if CART.trimestres(D.idx, b)]


def pendentes(mtime: float, bancos: list[str]) -> list[str]:
    """Bancos com número a conferir (âncora, identidade que não fecha, escala) no último trimestre."""
    sit = situacao(mtime)["bancos"]
    return [b for b in bancos if any(x["tipo"] != "salto" for x in sit.get(b, {}).get("a_conferir", []))]


def nota(mtime: float, v: V.Vista, bancos: list[str]) -> None:
    texto = v.nota
    pend = pendentes(mtime, bancos)
    if pend:
        texto += (" " if texto else "") + (f"Números a conferir no último trimestre de {', '.join(quadros.NOMES[b] for b in pend)}: "
                                           "ver Fontes e atualização.")
    if texto:
        html(H.nota(texto))


def tabela(v: V.Vista, largura: str = "centro") -> None:
    html(H.tabela_html(v.tabela, v.titulo, largura))


def _tema() -> tuple[dict, dict]:
    tema = "escuro" if getattr(getattr(st.context, "theme", None), "type", None) == "dark" else "claro"
    return H.CORES[tema], H.TINTA[tema]


def grafico(g: V.Graf, compacto: bool) -> alt.Chart:
    """Linha com o nome do banco e o último valor no fim de cada série."""
    cor_banco, tinta = _tema()
    linhas = [{"Trimestre": t, "Banco": quadros.CURTO[b], "valor": v, "Valor": V.texto(V.Cel(v, g.formato))}
              for b, vals in g.series for t, v in zip(g.categorias, vals) if v is not None]
    df = pd.DataFrame(linhas)
    pct = g.formato.startswith("pct")
    bancos = [quadros.CURTO[b] for b, _ in g.series]
    cor = alt.Color("Banco:N", scale=alt.Scale(domain=bancos, range=[cor_banco[b] for b, _ in g.series]), legend=None)
    x = alt.X("Trimestre:N", sort=g.categorias, title=None, axis=alt.Axis(labelAngle=0, domain=False, ticks=False, labelPadding=8))
    eixo = alt.Axis(format=".0%" if pct else (",.1f" if g.formato == "x1" else ",.0f"), tickCount=4, domain=False, ticks=False,
                    labelPadding=8, title=None)
    y = alt.Y("valor:Q", axis=eixo)
    linha = alt.Chart(df).mark_line(strokeWidth=1.75).encode(x=x, y=y, color=cor)
    alvo = alt.Chart(df).mark_point(size=180, opacity=0).encode(x=x, y=y, tooltip=["Banco", "Trimestre", "Valor"])
    pos = {t: i for i, t in enumerate(g.categorias)}
    fim = df.assign(i=df["Trimestre"].map(pos)).sort_values("i").groupby("Banco").tail(1).sort_values("valor")
    folga = (df["valor"].max() - min(df["valor"].min(), 0)) * (0.08 if compacto else 0.065)
    ys: list[float] = []
    for v in fim["valor"]:                       # afasta rótulos que colidiriam
        ys.append(v if not ys else max(v, ys[-1] + folga))
    ult = g.categorias[-1]
    fim = fim.assign(y=ys, rotulo=[f"{b} {v}" + ("" if t == ult else f" ({t})")
                                   for b, v, t in zip(fim["Banco"], fim["Valor"], fim["Trimestre"])])
    vals = [v for _, vs in g.series for v in vs if v is not None] + ys
    escala = alt.Scale(zero=min(vals) >= 0, nice=True)
    ponto = alt.Chart(fim).mark_point(size=30, filled=True, opacity=1).encode(x=x, y="valor:Q", color=cor)
    rotulo = alt.Chart(fim.assign(Trimestre=ult)).mark_text(align="left", dx=10, fontSize=12, fontWeight="bold").encode(
        x=x, y=alt.Y("y:Q", scale=escala), text="rotulo", color=cor)
    return ((linha + alvo + ponto + rotulo)
            .properties(height=250 if compacto else 300, padding={"right": 128, "left": 0, "top": 6, "bottom": 2})
            .configure(background="transparent",
                       locale=alt.Locale(number=alt.NumberLocale(decimal=",", thousands=".", grouping=[3], currency=["R$ ", ""])))
            .configure_view(strokeWidth=0)
            .configure_axis(gridColor=tinta["line"], labelColor=tinta["muted"], labelFontSize=12))


def graficos(v: V.Vista) -> None:
    """Um gráfico: largura toda. Dois a quatro: grade de duas colunas, que vira uma quando falta largura."""
    gs = v.graficos[:4]
    if not gs:
        return
    if len(gs) == 1:
        html(f'<p class="gt">{H.e(gs[0].titulo)}</p>')
        st.altair_chart(grafico(gs[0], False), width="stretch")
        return
    with st.container(key="gb_grade"):
        for i in range(0, len(gs), 2):
            for c, g in zip(st.columns(2, gap="large"), gs[i:i + 2]):
                with c:
                    html(f'<p class="gt">{H.e(g.titulo)}</p>')
                    st.altair_chart(grafico(g, True), width="stretch")


def escolher(D: V.Dados, catalogo: list, padrao: list[str], chave: str) -> list[str]:
    """Pílulas com os indicadores da vista; até quatro por vez."""
    rot = {c: r for c, r, *_ in catalogo}
    disponiveis = [c for c, *_ in catalogo if D.serie(c)[1]]
    k = f"gb_ind_{chave}"
    _lembrar(k, [c for c in padrao if c in disponiveis])
    st.session_state[k] = [c for c in st.session_state[k] or [] if c in disponiveis]
    sel = st.pills("Indicadores", disponiveis, selection_mode="multi", format_func=lambda c: rot[c], key=k,
                   label_visibility="collapsed", on_change=_guardar, args=(k,), width="content")
    sel = [c for c in disponiveis if c in (sel or [])] or [c for c in padrao if c in disponiveis][:1]
    if len(sel) > 4:
        html('<p class="txt">Até quatro indicadores por vez; mostrando os quatro primeiros.</p>')
    return sel[:4]


def pagina_indicadores(D: V.Dados, mtime: float, chave: str, titulo: str, catalogo: list, padrao: list[str], nota_txt: str) -> None:
    sel = (st.session_state.get(f"gb_ind_{chave}") or st.session_state.get(f"_gb_mem_gb_ind_{chave}") or padrao)[:4]
    v = V.indicadores(bancos_sel(D), chave, titulo, catalogo, sel, nota_txt)
    cabecalho(D, v)
    escolher_bancos(D, com_carteira(D) if chave == "carteira-evolucao" else None)
    sel = escolher(D, catalogo, padrao, chave)
    DS = bancos_sel(D)
    v = V.indicadores(DS, chave, titulo, catalogo, sel, nota_txt)
    st.write("")
    graficos(v)
    st.write("")
    tabela(v)
    nota(mtime, v, DS.bancos)


# ---------------------------------------------------------------- vistas
def visao_geral(D: V.Dados, mtime: float) -> None:
    DS = bancos_sel(D)
    v = V.visao_geral(DS)
    cabecalho(D, v)
    escolher_bancos(D)
    st.write("")
    tabela(v, "cheia")
    nota(mtime, v, DS.bancos)
    st.write("")
    graficos(v)


def _colunas(D: V.Dados, ate: str) -> list[str]:
    ano = ate[2:] if ate.startswith("4T") else f"{int(ate[2:]) - 1:02d}"
    return [ate, deslocar(ate, -1), deslocar(ate, -2)] + ([f"FY20{ano}"] if all(f"{q}T{ano}" in D.tris for q in (1, 2, 3, 4)) else [])


def resultado(D: V.Dados, mtime: float) -> None:
    tris = [t for t in D.tris[::-1] if ordem(t) <= ordem(D.ult) and deslocar(t, -2) in D.tris]
    _lembrar("gb_ate", tris[0])
    if st.session_state["gb_ate"] not in tris:
        st.session_state["gb_ate"] = tris[0]
    _lembrar("gb_visao", "Revisada")
    modo = st.session_state.get("gb_visao") or "Revisada"
    DS = bancos_sel(D)
    v = V.resultado(DS, _colunas(D, st.session_state["gb_ate"]), modo.lower())
    cabecalho(D, v)
    escolher_bancos(D)
    with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
        st.selectbox("Trimestre final", tris, format_func=lambda t: f"Até {t}", key="gb_ate", label_visibility="collapsed",
                     on_change=_guardar, args=("gb_ate",), width=150)
        st.segmented_control("Visão", ["Revisada", "Original"], key="gb_visao", label_visibility="collapsed",
                             on_change=_guardar, args=("gb_visao",), width="content")
        html(H.info("<b>Revisada:</b> todos os trimestres pela planilha de RI mais recente, já com as reapresentações.<br>"
                    "<b>Original:</b> cada trimestre como foi divulgado na época.", "O que são as visões revisada e original"))
    st.write("")
    tabela(v, "cheia")
    nota(mtime, v, DS.bancos)


def carteira_comparativo(D: V.Dados, mtime: float) -> None:
    DS = bancos_sel(D)
    v = V.carteira_comparativo(DS)
    cabecalho(D, v)
    escolher_bancos(D, com_carteira(D))
    st.write("")
    tabela(v, "cheia")
    nota(mtime, v, DS.bancos)


def carteira_banco(D: V.Dados, mtime: float) -> None:
    bs = com_carteira(D)
    opcoes = [quadros.CURTO[x] for x in bs]
    _lembrar("gb_banco_carteira", opcoes[0])
    escolhido = st.session_state.get("gb_banco_carteira") or opcoes[0]
    b = next((x for x in bs if quadros.CURTO[x] == escolhido), bs[0])
    v = V.carteira_banco(D, b)
    cabecalho(D, v)
    st.segmented_control("Banco", opcoes, key="gb_banco_carteira", label_visibility="collapsed",
                         on_change=_guardar, args=("gb_banco_carteira",))
    st.write("")
    tabela(v)
    nota(mtime, v, [b])


def guidance(D: V.Dados, mtime: float) -> None:
    v = V.guidance(D)
    cabecalho(D, v)
    tabela(v)
    nota(mtime, v, v.tabela.bancos or [])


def _situacao_bancos(D: V.Dados, mtime: float) -> None:
    """Uma linha por banco: último trimestre, data do arquivo, quanto foi lido e o que a conferência achou."""
    sit = situacao(mtime)["bancos"]
    if not sit:
        return
    linhas, detalhes = [], []
    for b in D.bancos:
        s = sit.get(b)
        if not s:
            continue
        datas = sorted(a["data"] for a in s.get("arquivos", []) if a.get("data"))
        ok = sum(x["ok"] for x in s["verificacoes"])
        tec = [x for x in s["a_conferir"] if x["tipo"] != "salto"] + [{"item": "", "motivo": f"sem resultado: {x}"} for x in s["sem_resultado"]]
        saltos = [x for x in s["a_conferir"] if x["tipo"] == "salto"]
        linhas.append(V.Linha(quadros.NOMES[b], [
            V.Cel(s["trimestre"] or "–", "txt"),
            V.Cel(dt.date.fromisoformat(datas[-1]).strftime("%d/%m/%Y") if datas else "–", "txt"),
            V.Cel(str(s["lidos"]), "txt"),
            V.Cel(f"{ok} de {len(s['verificacoes'])} fecham" if s["verificacoes"] else "–", "txt"),
            V.Cel(str(len(tec)) if tec else "nenhum", "txt"),
        ]))
        for x in tec:
            detalhes.append(f"{quadros.NOMES[b]}, {conferir.rotulo(x['item']) + ': ' if x['item'] else ''}{x['motivo']}")
        for x in saltos:
            detalhes.append(f"{quadros.NOMES[b]}, {conferir.rotulo(x['item'])}: {x['motivo']}. "
                            "Variação real não é erro; fica aqui só para olhar.")
        if s.get("agenda") and "atrasado" in s["agenda"]:
            detalhes.append(f"{quadros.NOMES[b]}: {s['agenda']}")
        if s.get("falha"):
            detalhes.append(f"{quadros.NOMES[b]}: {s['falha']}")
    html('<p class="sec">Situação por banco</p>')
    html(H.tabela_html(V.Tab("Banco", ["Último trimestre", "Arquivo de", "Números lidos", "Conferências", "A conferir"], linhas),
                       "Situação por banco"))
    html(H.nota("Conferências: contas que precisam fechar com números independentes (resultado antes de IR calculado × divulgado, "
                "ROE calculado × divulgado, soma dos segmentos × carteira total e as próprias de cada banco). A conferir: número achado "
                "pela âncora do histórico (a regra precisa de ajuste), conta que não fecha ou provável erro de escala."))
    if detalhes:
        html('<p class="sec">Pontos para olhar</p><ul class="txt">' + "".join(f"<li>{H.e(d)}</li>" for d in detalhes) + "</ul>")


def _atualizar_agora() -> None:
    ok, msg = disparar("botão Atualizar agora")
    st.session_state["_gb_disparo_manual"] = (ok, msg, time.time())
    ultima_rodada.clear()


def fontes(D: V.Dados, mtime: float) -> None:
    rodada = ultima_rodada()
    meta = f"Dados até {D.ult}"
    if rodada:
        quando = pd.Timestamp(rodada["inicio"]).tz_convert("America/Sao_Paulo") if rodada.get("inicio") else None
        estado = {"queued": "na fila", "in_progress": "rodando"}.get(rodada["status"]) or \
            {"success": "concluída", "failure": "com falha", "cancelled": "cancelada"}.get(rodada["conclusao"], rodada["conclusao"] or "")
        meta = (f"{H.e(meta)}; última rodada do robô: {estado}"
                + (f", iniciada em {quando:%d/%m/%Y às %H:%M}" if quando is not None else "")
                + (f' (<a href="{H.e(rodada["url"])}" target="_blank">detalhes</a>)' if rodada.get("url") else ""))
    else:
        meta = H.e(meta)
    with st.container(horizontal=True, vertical_alignment="bottom", gap="medium", key="gb_cab"):
        st.markdown(f'<div class="gdes cab"><h4>Fontes e atualização</h4><p>{meta}</p></div>', unsafe_allow_html=True, width="stretch")
        with st.container(horizontal=True, horizontal_alignment="right", width="content", key="gb_robo"):
            if _token():
                st.button("Atualizar agora", icon=":material/refresh:", type="tertiary", on_click=_atualizar_agora, key="gb_atualizar")
            else:
                st.link_button("Rodar o robô no GitHub", f"https://github.com/{REPO}/actions/workflows/{WORKFLOW}",
                               icon=":material/open_in_new:", type="tertiary")
    manual = st.session_state.get("_gb_disparo_manual")
    if manual and time.time() - manual[2] < 900:
        (st.success if manual[0] else st.warning)(
            "Robô disparado. A base nova entra sozinha em cerca de 15 minutos." if manual[0] else f"Não deu para disparar: {manual[1]}.")
    _situacao_bancos(D, mtime)
    html('<p class="sec">Como a base é atualizada</p><p class="txt">Um robô consulta a listagem de arquivos dos sites de RI. Na '
         'temporada de resultados (de 20 dias depois do fim do trimestre até o banco divulgar), roda em dia útil às 8h e às 20h30; '
         'no resto do ano, às segundas-feiras, para pegar arquivo republicado. Baixa o que for novo, lê, confere e publica a base. '
         'Esta tela também consulta os sites a cada hora e, se um banco publicou trimestre que a base ainda não tem, dispara o robô.</p>')
    html('<p class="sec">Base completa</p><p class="txt">Máscara, qualidade de crédito, carteira, guidance e a origem de cada número, '
         'numa planilha.</p>')
    with st.container(key="gb_exportar"):
        st.download_button("Baixar planilha", lambda: base_excel(mtime), f"grandes_bancos_{D.ult}.xlsx", type="tertiary",
                           on_click="ignore", icon=":material/download:", width="content",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    html('<p class="sec">Origem de cada número</p>')
    df = pd.DataFrame([r.__dict__ for r in D.base])
    c1, c2, _ = st.columns([1, 2, 5])
    fb = c1.selectbox("Banco", D.bancos, format_func=lambda b: quadros.CURTO[b], label_visibility="collapsed", key="gb_origem_banco")
    fi = c2.selectbox("Item", sorted(df[df["banco"] == fb]["item"].unique()), index=None, placeholder="Todos os itens",
                      label_visibility="collapsed", key="gb_origem_item")
    vis = df[(df["banco"] == fb) & ((df["item"] == fi) if fi else True)].drop(columns="banco")
    st.dataframe(vis, width="stretch", hide_index=True, height=360,
                 column_config={"valor": st.column_config.NumberColumn(format="%.4f"), "origem": st.column_config.TextColumn(width="large")})
    html(H.nota(f"Valor em R$ bi, fração ou unidades. Safra é o trimestre do arquivo de onde o número saiu. "
                f"Trimestres lidos: {H.trimestres_lidos(D.base)}."))
    if erros(mtime):
        html('<p class="sec">Regras sem resultado</p>' + "".join(f'<p class="txt">{H.e(x)}</p>' for x in erros(mtime)))


VISTAS = {
    "Visão geral": visao_geral,
    "Máscara de resultado": resultado,
    "Rentabilidade e eficiência": lambda D, m: pagina_indicadores(
        D, m, "rentabilidade", "Rentabilidade e eficiência", V.RENTABILIDADE, ["roe", "co_pb"],
        "Fonte: séries históricas e relatórios de resultado dos sites de RI. ROE: lucro do trimestre × 4 ÷ PL final. "
        "Custo operacional e produto bancário (PB) pelos critérios da máscara de resultado."),
    "Capital e alavancagem": lambda D, m: pagina_indicadores(
        D, m, "capital", "Capital e alavancagem", V.CAPITAL, ["cet1", "basileia"],
        "Fonte: séries históricas e relatórios de resultado. Bradesco e Itaú: CET1 do relatório de análise; Caixa: tabela de "
        "principais números."),
    "Inadimplência": lambda D, m: pagina_indicadores(
        D, m, "inadimplencia", "Inadimplência acima de 90 dias (% da carteira)", V.INADIMPLENCIA,
        ["npl90_total", "npl90_pf"], V.NOTA_CREDITO),
    "Cobertura e estágio 3": lambda D, m: pagina_indicadores(
        D, m, "cobertura", "Cobertura e estágio 3", V.COBERTURA, ["cobertura_npl90", "estagio3_carteira"],
        "Fonte: séries históricas e relatórios de resultado. Estágio 3 conforme a Resolução CMN 4.966."),
    "Custo de crédito": lambda D, m: pagina_indicadores(
        D, m, "custo", "Custo de crédito", V.CUSTO, ["cc_pb", "cc_carteira"],
        "Fonte: séries históricas e relatórios de resultado. Custo de crédito com sinal positivo; sobre a carteira, "
        "anualizado (trimestre × 4)."),
    "Comparativo entre bancos": carteira_comparativo,
    "Por banco": carteira_banco,
    "Evolução": lambda D, m: pagina_indicadores(
        D, m, "carteira-evolucao", "Carteira de crédito (R$ bi)", V.CARTEIRA, ["cm_total", "cm_pf"], V.NOTA_CARTEIRA),
    "Guidance": guidance,
    "Fontes e atualização": fontes,
}


def _navegar() -> str:
    """Seção e, quando houver, a vista dentro dela; as escolhas voltam com o usuário à tela."""
    _lembrar("gb_secao", "Visão geral")
    with st.container(horizontal=True, vertical_alignment="center", gap="medium", key="gb_nav"):
        secao = st.segmented_control("Seção", list(SECOES), key="gb_secao", label_visibility="collapsed",
                                     on_change=_guardar, args=("gb_secao",)) or "Visão geral"
        vistas = SECOES[secao]
        if not vistas:
            return secao
        k = f"gb_vista_{secao}"
        _lembrar(k, vistas[0])
        return st.selectbox("Vista", vistas, key=k, label_visibility="collapsed", on_change=_guardar, args=(k,),
                            width=240) or vistas[0]


def _ajuda() -> None:
    try:
        from utils.ui_help import render_module_help
        render_module_help(CHAVE, lede=LEDE)
    except (ImportError, KeyError, StopIteration):  # cópia antiga do catálogo em memória (deploy sem reboot)
        st.caption(LEDE)


def render() -> None:
    st.markdown(f"### {TITULO}")
    _ajuda()
    mtime = _mtime()
    if not mtime:
        st.warning("A base de grandes bancos ainda não foi gerada. Rode o robô (docs/grandes_bancos.md).")
        return
    _, tinta = _tema()
    tema = "escuro" if tinta is H.TINTA["escuro"] else "claro"
    st.markdown(f"<style>.gdes{{{H.variaveis(tema)}}}\n{H.TABELAS}\n{CSS}</style>", unsafe_allow_html=True)
    D = dados(mtime)
    vista = _navegar()
    st.write("")
    VISTAS[vista](D, mtime)
