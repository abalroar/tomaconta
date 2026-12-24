"""Grandes Bancos, seção Carteira por setor: exposição e ativos problemáticos por setor econômico (tabela CRB do Pilar 3).

O conteúdo vem de ``grandes_bancos/gdes/vistas_setor.py``; aqui ficam os controles e o desenho dos gráficos.
Cores IBBA: laranja, preto e tons de cinza, com passos próprios no tema escuro.
"""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

import tabs.grandes_bancos as T
from grandes_bancos.gdes import crb, exportar_setor, mascara, quadros, slides_setor
from grandes_bancos.gdes import saida_html as H
from grandes_bancos.gdes import vistas as V
from grandes_bancos.gdes import vistas_setor as W

FONTE = "tabela CRB do Pilar 3 de cada banco"
CSS = """
.gdes .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:14px 28px;margin:4px 0 10px;padding:14px 0;border-top:2px solid var(--fg);border-bottom:1px solid var(--line)}
.gdes .kpis div{min-width:0}
.gdes .kpis span{display:block;color:var(--muted);font-size:12.5px;line-height:1.35}
.gdes .kpis b{display:block;font-size:26px;font-weight:600;line-height:1.25;color:var(--fg);font-variant-numeric:proportional-nums}
.gdes .leg{display:flex;flex-wrap:wrap;gap:3px 16px;margin:-8px 0 6px 34px;color:var(--fg2);font-size:12px}
.gdes .leg i{display:inline-block;width:9px;height:9px;margin-right:6px;border-radius:1px}
.gdes p.sub{color:var(--muted);font-size:12px;margin:-2px 0 0 !important;max-width:90ch}
.gdes p.gt.av{margin-top:16px !important}
.gdes .txt table td{white-space:normal;text-align:left;vertical-align:top;min-width:110px;max-width:420px;padding:6px 14px 6px 0}
.gdes .txt table th{text-align:left;padding-left:0;padding-right:14px}
.gdes .txt table td:first-child{min-width:190px}
.st-key-gb_mini .gdes p.gt{font-weight:600}
.st-key-gb_mini [data-testid="stHorizontalBlock"]{flex-wrap:wrap;row-gap:22px}
.st-key-gb_mini [data-testid="stColumn"]{min-width:min(100%,250px)}
.st-key-gb_setor_graficos [data-testid="stHorizontalBlock"]{flex-wrap:wrap;row-gap:28px}
.st-key-gb_setor_graficos [data-testid="stColumn"]{min-width:min(100%,440px)}
"""


@st.cache_resource(show_spinner=False, max_entries=1)
def _dados(mtime: float) -> crb.Setores:
    return crb.Setores(crb.ler(), crb.ler_base_perimetro(), crb.ler_arquivos())


def dados() -> crb.Setores:
    return _dados(crb.arquivo().stat().st_mtime)


# ---------------------------------------------------------------- controles
def _escolhas(S: crb.Setores) -> tuple[list[str], str]:
    """Bancos e frequência já guardados. Lidos antes de montar a vista, porque a exportação sai com a mesma seleção."""
    T._lembrar("gb_crb_freq", "dezembro")
    freq = st.session_state["gb_crb_freq"] or "dezembro"
    disp = [b for b in crb.bancos() if freq == "dezembro" or crb.frequencia(b) == "trimestre"]
    T._lembrar("gb_crb_bancos", [quadros.CURTO[b] for b in crb.bancos()])
    nomes = st.session_state["gb_crb_bancos"] or []
    return [b for b in disp if quadros.CURTO[b] in nomes] or disp, freq


def _controles(freq: str, extra=None) -> None:
    disp = [quadros.CURTO[b] for b in crb.bancos() if freq == "dezembro" or crb.frequencia(b) == "trimestre"]
    with st.container(horizontal=True, vertical_alignment="center", gap="medium"):
        st.segmented_control("Frequência", list(W.FREQUENCIAS), format_func=W.FREQUENCIAS.get, key="gb_crb_freq", label_visibility="collapsed",
                             on_change=T._guardar, args=("gb_crb_freq",), width="content")
        todos = st.session_state["gb_crb_bancos"] or []
        visiveis = [x for x in disp if x in todos] or disp
        st.session_state["gb_crb_pilulas"] = visiveis
        st.pills("Bancos", disp, selection_mode="multi", key="gb_crb_pilulas", label_visibility="collapsed", on_change=_trocou_bancos, args=(disp,),
                 width="content")
        if extra:
            extra()


def _trocou_bancos(disp: list[str]) -> None:
    """A escolha vale para os bancos à mostra; os que só publicam em dezembro guardam a escolha deles."""
    sel = st.session_state.get("gb_crb_pilulas") or []
    fora = [x for x in st.session_state.get("gb_crb_bancos") or [] if x not in disp]
    st.session_state["gb_crb_bancos"] = [x for x in (quadros.CURTO[b] for b in crb.bancos()) if x in sel or x in fora]
    T._guardar("gb_crb_bancos")


def _abrir(D: V.Dados, p: W.Pagina, ate: str, tabelas=()) -> None:
    T.cabecalho(D, p, excel=lambda: exportar_setor.excel(p, tabelas), pptx=lambda: slides_setor.pptx(p, tabelas), fonte=FONTE, ate=ate)


# ---------------------------------------------------------------- gráficos
def _tema() -> tuple[int, dict]:
    _, tinta = T._tema()
    return (1 if tinta is H.TINTA["escuro"] else 0), tinta


def _eixo_x(q: W.Quadro, tinta: dict, campo: str = "i") -> alt.X:
    """Uma ou duas linhas sob cada barra: a data e, quando houver, o índice."""
    n = len(q.cats)
    rot = [[c, q.rodape[i]] if q.rodape else c for i, c in enumerate(q.cats)]
    expr = "[" + ",".join(str(r) if isinstance(r, list) else repr(r) for r in rot) + "][datum.value]"
    return alt.X(f"{campo}:Q", title=None, scale=alt.Scale(domain=[-.55, n - .45], nice=False, zero=False),
                 axis=alt.Axis(values=list(range(n)), labelExpr=expr, labelAngle=0, domain=False, ticks=False, labelPadding=7, grid=False,
                               labelOverlap=False, labelColor=tinta["fg2"], labelFontSize=11, labelLineHeight=15))


def _marcas(q: W.Quadro, topo: float, tinta: dict) -> list:
    if not q.quebras:
        return []
    # duas marcas próximas: a segunda desce uma linha, para um texto não cair sobre o outro
    linhas, ult, nivel = [], None, 0
    for i, t in sorted(q.quebras):
        nivel = nivel + 1 if ult is not None and (i - ult) / len(q.cats) < .3 else 0
        linhas.append({"i": i - .5, "y": topo * (1 - .05 * nivel), "t": t})
        ult = i
    d = pd.DataFrame(linhas)
    return [alt.Chart(d).mark_rule(strokeDash=[4, 3], color=tinta["muted"], strokeWidth=1).encode(x="i:Q"),
            alt.Chart(d).mark_text(align="right", baseline="top", dx=-4, dy=1, fontSize=10, color=tinta["muted"]).encode(x="i:Q", y=alt.Y("y:Q"), text="t")]


def _fmt(q: W.Quadro, topo: float) -> str:
    """Eixo com uma casa quando os passos são menores que 1; sem ela, duas marcas diferentes apareceriam como 3%."""
    pct = q.formato.startswith("pct")
    fino = topo * (100 if pct else 1) < 5
    return f".{int(fino)}%" if pct else f",.{int(fino)}f"


def _pilha(q: W.Quadro, altura: int) -> alt.Chart:
    """Barras empilhadas largas, número dentro de cada fatia, total em cima e legenda embaixo."""
    t, tinta = _tema()
    linhas = []
    for i, c in enumerate(q.cats):
        y = 0.0
        soma = sum(s.vals[i] or 0 for s in q.series)
        for s in q.series:
            v = s.vals[i]
            if v is None:
                continue
            linhas.append({"i": i, "x0": i - .39, "x1": i + .39, "Data": c, "Grupo": s.nome, "y0": y, "y1": y + v, "meio": y + v / 2, "v": v,
                           "rot": mascara.fmt(v, q.formato), "Valor": mascara.fmt(v, "pct1" if q.formato == "pct0" else "bi1"),
                           "Parte": mascara.fmt(v / soma, "pct1") if soma else "", "tinta": W.PALETA[s.cor][2 + t]})
            y += v
    df = pd.DataFrame(linhas)
    topo = df["y1"].max()
    pct = q.formato == "pct0"
    dom = [0, (1.07 if q.quebras else 1) if pct else topo * (1.13 if q.quebras or q.totais else 1.04)]
    nomes = [s.nome for s in q.series]
    cor = alt.Color("Grupo:N", sort=nomes, scale=alt.Scale(domain=nomes, range=[W.PALETA[s.cor][t] for s in q.series]), legend=None)
    y = alt.Y("y0:Q", title=None, scale=alt.Scale(domain=dom, nice=False),
              axis=alt.Axis(format=_fmt(q, topo), tickCount=5, domain=False, ticks=False, labelPadding=6))
    dica = ["Data", "Grupo", alt.Tooltip("Valor", title="Valor" if pct else "R$ bi")] + ([] if pct else [alt.Tooltip("Parte", title="% da barra")])
    camadas = [alt.Chart(df).mark_rect(stroke=tinta["bg"], strokeWidth=1.5).encode(x=_eixo_x(q, tinta, "x0"), x2="x1:Q", y=y,
                                                                                  y2="y1:Q", color=cor, tooltip=dica)]
    # o número só entra onde cabe: fatia alta o bastante e barra larga o bastante
    dentro = df[df["v"] >= dom[1] * .048]
    camadas.append(alt.Chart(dentro).mark_text(fontSize=11 if len(q.cats) <= 8 else 10, fontWeight="bold").encode(
        x="i:Q", y=alt.Y("meio:Q"), text="rot", color=alt.Color("tinta:N", scale=None)))
    if q.totais:
        tot = pd.DataFrame([{"i": i, "y": v, "rot": mascara.fmt(v, q.formato)} for i, v in enumerate(q.totais) if v is not None])
        if not tot.empty:
            camadas.append(alt.Chart(tot).mark_text(baseline="bottom", dy=-4, fontSize=12, fontWeight="bold", color=tinta["fg"]).encode(x="i:Q", y=alt.Y("y:Q"), text="rot"))
    camadas += _marcas(q, dom[1], tinta)
    return alt.layer(*camadas).resolve_scale(color="independent").properties(height=altura)


def _linhas(q: W.Quadro, altura: int) -> alt.Chart:
    """Uma linha por banco, com o nome e o número no fim; rótulos que colidiriam se afastam."""
    t, tinta = _tema()
    df = pd.DataFrame([{"i": i, "Data": q.cats[i], "Banco": s.nome, "v": v, "Valor": mascara.fmt(v, q.formato)}
                       for s in q.series for i, v in enumerate(s.vals) if v is not None])
    topo = max(df["v"].max() * 1.12, .01)
    nomes = [s.nome for s in q.series]
    cor = alt.Color("Banco:N", sort=nomes, scale=alt.Scale(domain=nomes, range=[W.PALETA[s.cor][t] for s in q.series]), legend=None)
    fim = df.sort_values("i").groupby("Banco").tail(1).sort_values("v")
    folga, ys = topo * 16 / max(altura - 60, 60), []
    for v in fim["v"]:
        ys.append(v if not ys else max(v, ys[-1] + folga))
    fim = fim.assign(y=ys, rot=[f"{b} {x}" for b, x in zip(fim["Banco"], fim["Valor"])])
    topo = max(topo, max(ys) + folga / 2)
    x = _eixo_x(q, tinta)
    y = alt.Y("v:Q", title=None, scale=alt.Scale(domain=[0, topo], nice=False), axis=alt.Axis(format=_fmt(q, topo), tickCount=5, domain=False, ticks=False, labelPadding=6))
    camadas = [alt.Chart(df).mark_line(strokeWidth=2.2).encode(x=x, y=y, color=cor),
               alt.Chart(df).mark_point(size=60, filled=True, opacity=1, stroke=tinta["bg"], strokeWidth=1.5).encode(x="i:Q", y="v:Q", color=cor),
               alt.Chart(df).mark_point(size=260, opacity=0).encode(x="i:Q", y="v:Q", tooltip=["Banco", "Data", "Valor"]),
               alt.Chart(fim).mark_text(align="left", dx=10, fontSize=12, fontWeight="bold", color=tinta["fg"]).encode(x="i:Q", y=alt.Y("y:Q"), text="rot")]
    return alt.layer(*camadas, *_marcas(q, topo, tinta)).properties(height=altura, padding={"left": 4, "top": 6, "right": 100, "bottom": 4})


def _barras(q: W.Quadro, altura: int) -> alt.Chart:
    t, tinta = _tema()
    s = q.series[0]
    df = pd.DataFrame([{"Banco": c, "v": v, "rot": mascara.fmt(v, q.formato)} for c, v in zip(q.cats, s.vals) if v is not None])
    y = alt.Y("Banco:N", sort=q.cats, title=None, axis=alt.Axis(domain=False, ticks=False, labelPadding=8, labelFontSize=12.5, labelColor=tinta["fg"]))
    x = alt.X("v:Q", title=None, axis=None, scale=alt.Scale(domain=[0, df["v"].max() * 1.15]))
    base = alt.Chart(df)
    return (base.mark_bar(size=24, color=W.PALETA[s.cor][t], cornerRadiusEnd=3).encode(x=x, y=y, tooltip=["Banco", alt.Tooltip("rot", title=s.nome)])
            + base.mark_text(align="left", dx=6, fontSize=12.5, fontWeight="bold", color=tinta["fg"]).encode(x=x, y=y, text="rot")).properties(height=min(altura, 20 + 46 * len(df)))


def _mini(exp: W.Quadro, prob: W.Quadro) -> alt.Chart:
    """Um setor: exposição em cima e problemáticos embaixo, cada parte com a própria régua e o número em cada barra."""
    t, tinta = _tema()
    n, linhas = len(exp.cats), []
    topo = max((v for v in exp.series[0].vals if v), default=1)
    ultimo = W.PALETA["preto"][t]
    for i, c in enumerate(exp.cats):
        v, p = exp.series[0].vals[i], prob.series[0].vals[i]
        if v is not None:
            linhas.append({"x0": i - .38, "x1": i + .38, "i": i, "y0": 1.0, "y1": 1.0 + v / topo, "cor": ultimo if i == n - 1 else W.PALETA["cinza_claro"][t],
                           "rot": mascara.fmt(v, "bi0" if topo >= 100 else "bi1"), "Data": c, "Medida": "Exposição", "Valor": f"R$ {mascara.fmt(v, 'bi1')} bi"})
        linhas.append({"x0": i - .38, "x1": i + .38, "i": i, "y0": 0.0, "y1": 0.0 if p is None else .62 * p / prob.maximo, "cor": W.PALETA["laranja"][t],
                       "rot": "N/D" if p is None else mascara.fmt(p, "pct1"), "Data": c, "Medida": "Problemáticos", "Valor": "N/D" if p is None else mascara.fmt(p, "pct1")})
    df = pd.DataFrame(linhas)
    y = alt.Y("y0:Q", axis=None, scale=alt.Scale(domain=[0, 2.18], nice=False))
    tam = 10.5 if n <= 6 else 9
    ch = [alt.Chart(df).mark_rect().encode(x=_eixo_x(exp, tinta, "x0"), x2="x1:Q", y=y, y2="y1:Q", color=alt.Color("cor:N", scale=None),
                                           tooltip=["Data", "Medida", "Valor"]),
          alt.Chart(df).mark_text(baseline="bottom", dy=-2, fontSize=tam, color=tinta["fg2"]).encode(x="i:Q", y=alt.Y("y1:Q"), text="rot")]
    if exp.quebras:
        d = pd.DataFrame([{"i": i - .5} for i, _ in exp.quebras])
        ch.append(alt.Chart(d).mark_rule(strokeDash=[3, 3], color=tinta["muted"], strokeWidth=1).encode(x="i:Q"))
    return alt.layer(*ch).properties(height=190)


def _desenhar(q: W.Quadro, altura: int = 340, reserva: bool = False) -> None:
    """`reserva`: guarda a linha da nota mesmo vazia, para o quadro ficar na altura do vizinho."""
    T.html(f'<p class="gt">{H.e(q.titulo)}</p>' + (f'<p class="sub">{H.e(q.nota) or "&nbsp;"}</p>' if q.nota or reserva else ""))
    ch = {"pilha": _pilha, "linhas": _linhas, "barras": _barras}[q.tipo](q, altura)
    t, tinta = _tema()
    st.altair_chart(T._configurar(ch, tinta), width="stretch")
    if len(q.series) > 1:                                  # em HTML para quebrar linha no celular
        T.html('<div class="leg">' + "".join(f'<span><i style="background:{W.PALETA[s.cor][t]}"></i>{H.e(s.nome)}</span>' for s in q.series) + "</div>")


def _graficos(p: W.Pagina, altura: int = 340, larguras=(1, 1)) -> None:
    if not p.quadros:
        return
    with st.container(key="gb_setor_graficos"):
        if len(p.quadros) == 1:
            _desenhar(p.quadros[0], altura)
            return
        for c, q in zip(st.columns(list(larguras), gap="large"), p.quadros):
            with c:
                _desenhar(q, altura, any(x.nota for x in p.quadros))


def _item(texto: str) -> str:
    """'Termo: explicação', com o termo em negrito."""
    termo, _, resto = texto.partition(": ")
    return f"<li><b>{H.e(termo)}:</b> {H.e(resto)}</li>"


def _nota(p: W.Pagina) -> None:
    T.html(H.nota(p.nota) + ('<p class="gt av">Ressalvas deste recorte</p><ul class="txt">' + "".join(map(_item, p.avisos)) + "</ul>" if p.avisos else ""))


def _kpis(p: W.Pagina) -> None:
    T.html('<div class="kpis">' + "".join(f"<div><span>{H.e(k.rotulo)}</span><b>{H.e(k.valor)}</b><span>{H.e(k.detalhe)}</span></div>" for k in p.kpis) + "</div>")


# ---------------------------------------------------------------- vistas
def comparativo(D: V.Dados, S: crb.Setores) -> None:
    bs, freq = _escolhas(S)
    p = W.comparativo(S, bs, freq)
    _abrir(D, p, V.data_base(S.comuns(bs, freq)[-1]))
    _controles(freq)
    st.write("")
    T.html(H.tabela_html(p.tabela, p.titulo, "cheia" if len(bs) > 1 else "centro"))
    _nota(p)


def panorama(D: V.Dados, S: crb.Setores) -> None:
    bs, freq = _escolhas(S)
    T._lembrar("gb_crb_medida", "R$ bi")
    p = W.panorama(S, bs, freq, st.session_state["gb_crb_medida"] == "% do total")
    _abrir(D, p, V.data_base(S.comuns(bs, freq)[-1]))
    _controles(freq, lambda: st.segmented_control("Medida", ["R$ bi", "% do total"], key="gb_crb_medida", label_visibility="collapsed",
                                                  on_change=T._guardar, args=("gb_crb_medida",), width="content"))
    _kpis(p)
    _graficos(p, 380)
    st.write("")
    T.html('<p class="gt">Setores, do maior para o menor</p>' + H.tabela_html(p.tabela, p.titulo, "cheia"))
    _nota(p)


def setor_a_setor(D: V.Dados, S: crb.Setores) -> None:
    bs, freq = _escolhas(S)
    p = W.setor_a_setor(S, bs, freq)
    _abrir(D, p, V.data_base(S.comuns(bs, freq)[-1]))
    _controles(freq)
    pares = list(zip(p.quadros[::2], p.quadros[1::2]))
    marcas = "; ".join(dict.fromkeys(t for _, t in pares[0][0].quebras))
    T.html('<p class="sub" style="margin-bottom:14px !important">As barras cinza e preta mostram a exposição em R$ bi. Nas barras laranja estão os ativos problemáticos, '
           'em % da exposição do setor.' + (f" A linha tracejada marca a mudança de regra ({H.e(marcas)})." if marcas else "") + "</p>")
    with st.container(key="gb_mini"):
        for i in range(0, len(pares), 3):
            for c, (a, b) in zip(st.columns(3, gap="large"), pares[i:i + 3]):
                with c:
                    T.html(f'<p class="gt">{H.e(a.titulo.split(":")[0])}</p>')
                    st.altair_chart(T._configurar(_mini(a, b), _tema()[1]), width="stretch")
    st.write("")
    T.html(H.tabela_html(p.tabela, p.titulo, "centro"))
    _nota(p)


def um_setor(D: V.Dados, S: crb.Setores) -> None:
    bs, freq = _escolhas(S)
    T._lembrar("gb_crb_setor", S.setores[0])
    p = W.por_setor(S, bs, freq, st.session_state["gb_crb_setor"])
    com = [b for b in bs if S.separa(b, st.session_state["gb_crb_setor"])] or bs
    _abrir(D, p, V.data_base(S.comuns(com, freq)[-1]))
    _controles(freq, lambda: st.selectbox("Setor", S.setores, format_func=S.nomes.get, key="gb_crb_setor", label_visibility="collapsed",
                                          on_change=T._guardar, args=("gb_crb_setor",), width=260))
    _graficos(p)
    if p.tabela:
        st.write("")
        T.html(H.tabela_html(p.tabela, p.titulo, "centro"))
    _nota(p)


def mapa(D: V.Dados, S: crb.Setores) -> None:
    bs, freq = _escolhas(S)
    T._lembrar("gb_crb_metrica", "exposicao")
    p = W.mapa(S, bs, freq, st.session_state["gb_crb_metrica"] or "exposicao")
    _abrir(D, p, V.data_base(S.comuns(bs, freq)[-1]))
    _controles(freq, lambda: st.segmented_control("Medida", list(W.METRICAS), format_func=W.METRICAS.get, key="gb_crb_metrica", label_visibility="collapsed",
                                                  on_change=T._guardar, args=("gb_crb_metrica",), width="content"))
    st.write("")
    T.html(H.tabela_html(p.tabela, p.titulo, "cheia" if len(bs) > 2 else "centro"))
    _nota(p)
    st.write("")
    _graficos(p, 340, (3, 2))


def um_banco(D: V.Dados, S: crb.Setores) -> None:
    opcoes = {quadros.CURTO[b]: b for b in crb.bancos()}
    T._lembrar("gb_crb_banco", next(iter(opcoes)))
    b = opcoes[st.session_state["gb_crb_banco"] or next(iter(opcoes))]
    p = W.por_banco(S, b)
    _abrir(D, p, V.data_base(S.tris(b)[-1]))
    st.segmented_control("Banco", list(opcoes), key="gb_crb_banco", label_visibility="collapsed", on_change=T._guardar, args=("gb_crb_banco",),
                         width="content")
    _graficos(p)
    st.write("")
    T.html(H.tabela_html(p.tabela, p.titulo, "centro"))
    _nota(p)


def o_que_entra(D: V.Dados, S: crb.Setores) -> None:
    bs, freq = _escolhas(S)
    p, tabelas = W.o_que_entra(S, bs, freq), W.extras(S, bs, freq)
    comp, conf, dep = (t for _, _, t in tabelas)
    _abrir(D, p, V.data_base(S.comuns(bs, freq)[-1]), tabelas)
    T.html(f'<div class="txt">{H.tabela_html(p.tabela, p.titulo)}</div>' + H.nota(p.nota))
    T.html('<p class="sec">Composição por banco</p>')
    _controles(freq)
    _graficos(p, 330)
    T.html(H.tabela_html(comp, "Composição em R$", "centro") + H.nota(
        "As cotas de fundos aparecem em ativos ponderados pelo risco, a única medida que o relatório traz para elas, e não devem ser somadas às outras linhas."))
    T.html('<p class="sec">Ressalvas da série</p><ul class="txt">' + "".join(map(_item, W.ressalvas())) + "</ul>")
    T.html('<p class="sec">Conferência com a CR1</p>' + H.tabela_html(conf, "Conferência com a CR1", "centro") + H.nota(
        "Um trimestre só entra na base quando os setores somam o total da CRB. A CR1 é outra tabela do mesmo relatório. No BB, o total de problemáticos das "
        "duas tabelas é diferente."))
    T.html(f'<p class="sec">De-para dos setores</p><div class="txt">{H.tabela_html(dep, "De-para dos setores")}</div>')
    T.html('<p class="sec">Arquivos</p><ul class="txt">' + "".join(
        f'<li>{H.e(b)}, {H.e(t)}: <a href="{H.e(u)}" target="_blank">{H.e(a)}</a></li>' for b, t, a, u in W.arquivos(S)) + "</ul>")


_TELAS = dict(zip(T.SECOES[T.SETOR], (comparativo, panorama, um_banco, um_setor, setor_a_setor, mapa, o_que_entra)))


def _abrir_tela(tela):
    def abre(D: V.Dados) -> None:
        if not crb.arquivo().exists():
            st.info("A base por setor ainda não foi carregada.")
            return
        st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)
        tela(D, dados())
    return abre


VISTAS = {nome: _abrir_tela(tela) for nome, tela in _TELAS.items()}
