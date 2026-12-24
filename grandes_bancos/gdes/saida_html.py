"""Tabelas e gráficos em HTML, usados pelo app (app.py) e pelo retrato estático data/bundled/grandes_bancos/painel.html.

Desenho: uma família tipográfica embutida, fundo branco, sem caixas, sombras ou cor de interface.
Hierarquia por corpo, peso, recuo e espaço. Cor só onde identifica o banco: linhas e rótulos dos gráficos e o
cabeçalho com o nome do banco; positivo e negativo se distinguem pelo sinal. Itálico só nas notas de rodapé.
"""
from __future__ import annotations

import base64
import datetime as dt
import html
from pathlib import Path

from . import carteira, extrair, mascara, quadros
from .periodo import eh_trimestre, ordem

CORES = {tema: {b: quadros.cor(b, tema) for b in quadros.CORES} for tema in ("claro", "escuro")}   # fonte: quadros.CORES
TINTA = {"claro": {"bg": "#ffffff", "fg": "#16181d", "fg2": "#5b616e", "muted": "#6c717b", "line": "#e3e5e9", "hover": "#f5f6f7"},
         "escuro": {"bg": "#111317", "fg": "#e9ebef", "fg2": "#aab0bb", "muted": "#8a909c", "line": "#2a2e36", "hover": "#191c22"}}
FAMILIA = '"Source Sans 3","Source Sans",sans-serif'   # "Source Sans" é o nome da mesma fonte dentro do Streamlit
_FONTES = Path(__file__).parent / "fontes"


def variaveis(tema: str) -> str:
    return ";".join([f"--{k}:{v}" for k, v in TINTA[tema].items()] + [f"--c-{b}:{c}" for b, c in CORES[tema].items()]
                    + [f"--f-{b}:{quadros.cor(b, 'fundo_escuro' if tema == 'escuro' else 'fundo')}" for b in quadros.CORES])


def fonte_embutida() -> str:
    """@font-face com a Source Sans 3 (OFL) em base64: a página abre igual offline, por file://."""
    faces = []
    for estilo in ("normal", "italic"):
        b64 = base64.b64encode((_FONTES / f"source-sans-3-latin-wght-{estilo}.woff2").read_bytes()).decode()
        faces.append(f'@font-face{{font-family:"Source Sans 3";font-style:{estilo};font-weight:200 900;font-display:swap;'
                     f'src:url(data:font/woff2;base64,{b64}) format("woff2")}}')
    return "".join(faces)


# Tudo preso a .gdes, para valer igual dentro do Streamlit e na página estática
TABELAS = """
.gdes{color:var(--fg);font-family:%s;font-size:13px;line-height:1.4;font-variant-numeric:tabular-nums lining-nums}
.gdes ::selection{background:var(--fg);color:var(--bg)}
.gdes .rol{overflow-x:auto;scrollbar-width:thin;scrollbar-color:var(--line) transparent}
.gdes .rol:focus-visible{outline:2px solid var(--fg);outline-offset:4px}
.gdes table{border-collapse:collapse;margin:0;width:auto}
.gdes th,.gdes td{padding:3px 5px;line-height:1.35;text-align:right;white-space:nowrap;border:0;font-weight:400;font-size:13px;color:var(--fg);background:none}
.gdes th:first-child,.gdes td:first-child{text-align:left;padding-left:0;padding-right:20px;position:sticky;left:0;background:var(--bg);z-index:1}
.gdes thead th{color:var(--muted);font-size:12px;padding-bottom:6px;border-bottom:1px solid var(--line)}
.gdes thead tr.bk th{color:var(--fg);font-size:13px;font-weight:600;text-align:left;border-bottom:0;padding-bottom:1px}
.gdes thead tr th.banco{color:#fff;font-weight:700;font-size:13px;text-align:center;padding:4px 8px;border-bottom:0}
.gdes thead tr.bk th.banco{padding:4px 8px}
.gdes thead tr.bk + tr th{padding-top:5px}
.gdes .rol.cheia table{width:100%%}
.gdes .rol.centro table{margin:0 auto}
.gdes table.cen td:not(:first-child){text-align:center}
.gdes .rol.cheia table.cen{table-layout:fixed;min-width:720px}
.gdes .info{position:relative;display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;border-radius:50%%;
 border:1px solid var(--muted);color:var(--muted);font-size:11px;font-weight:600;font-style:normal;line-height:1;cursor:help;user-select:none}
.gdes .info:focus-visible{outline:2px solid var(--fg);outline-offset:2px}
.gdes .info .tip{display:none;position:absolute;top:calc(100%% + 8px);left:-8px;z-index:20;width:max-content;max-width:min(320px,80vw);
 padding:8px 10px;background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:4px;font-size:12.5px;font-weight:400;
 line-height:1.45;text-align:left;white-space:normal;box-shadow:0 4px 14px rgba(0,0,0,.08)}
.gdes .info .tip b{font-weight:600}
.gdes .info:hover .tip,.gdes .info:focus .tip,.gdes .info:focus-within .tip{display:block}
.gdes td.gap,.gdes th.gap{padding:0;width:16px;min-width:16px}
.gdes table.ar th,.gdes table.ar td{padding-left:9px;padding-right:9px}
.gdes table.ar th:first-child,.gdes table.ar td:first-child{padding-left:0;padding-right:22px}
.gdes table.ap th,.gdes table.ap td{padding-left:3px;padding-right:3px}
.gdes table.ap th:first-child,.gdes table.ap td:first-child{padding-left:0;padding-right:16px}
.gdes table.ap td.gap,.gdes table.ap th.gap{padding:0;width:12px;min-width:12px}
.gdes tr.sep td{height:14px;padding:0}
.gdes td.bar,.gdes th.bar{text-align:left;min-width:158px;padding-left:22px}
.gdes td.bar span{display:inline-block;width:50px;text-align:right;margin-right:7px}
.gdes td.bar i{display:inline-block;height:11px;vertical-align:-1px;border-radius:0 2px 2px 0;background:var(--b-cinza,#757575)}
.gdes td.bar i.laranja{background:#EC7000}
.gdes td.bar i.preto{background:var(--fg)}
.gdes td.tom{text-align:center}
.gdes tr.forte td{font-weight:600}
.gdes td.r1,.gdes table.ar td.r1,.gdes table.ap td.r1{padding-left:14px}
.gdes td.r2,.gdes table.ar td.r2,.gdes table.ap td.r2{padding-left:28px}
.gdes tr.pc td{color:var(--fg2);font-size:12px}
.gdes td.na,.gdes tr.pc td.na{color:var(--muted)}
.gdes tr.grp td{font-weight:600;padding-top:16px}
.gdes tr.grp:first-child td{padding-top:4px}
.gdes .old{color:var(--muted);text-decoration:line-through;margin-right:6px}
.gdes .rev{color:var(--fg2);font-size:12px;margin-left:6px}
.gdes p.nota{color:var(--muted);font-style:italic;font-size:12px;line-height:1.5;max-width:80ch;margin:10px 0 0;text-wrap:pretty}
@media (hover:hover) and (pointer:fine){.gdes tbody tr:not(.sep):not(.grp):hover td{background:var(--hover)}}
@media (max-width:640px){.gdes th:first-child,.gdes td:first-child{white-space:normal;min-width:124px;max-width:150px;padding-right:10px}}
""" % FAMILIA

NOTAS = {
    "resultado": "Fonte: séries históricas e relatórios de resultado publicados nos sites de RI de cada banco. Trimestres anteriores "
                 "conforme a reapresentação mais recente. ROE: lucro do trimestre × 4 ÷ PL final; no ano, lucro ÷ PL. Índices sobre "
                 "carteira anualizam o fluxo do trimestre. FY soma os quatro trimestres e usa os saldos de dezembro. Caixa: carteira "
                 "classificada (critério Bacen); Serviços + Outras traz só serviços e tarifas; custo operacional por diferença até o "
                 "resultado operacional divulgado.",
    "credito": "Fonte dos gráficos e da tabela: séries históricas (Itaú e BB), rótulos do gráfico de inadimplência do release (Bradesco "
               "e Santander) e tabela de principais números (Caixa, em que PF e PJ são recursos livres). Critério de atraso de cada "
               "banco. No Santander, MPME é PMEs e Grandes Empresas é Atacado.",
    "carteira": "Fonte: séries históricas e relatórios de resultado; cada banco no último trimestre que divulgou; n.a. quando o banco "
                "não abre a linha. O total fecha com a carteira ampliada reportada. Santander: PF inclui a parcela PF da financeira e "
                "a parcela PJ vai em Outros; avais e títulos ficam dentro de PMEs e Grandes. Itaú: títulos privados dentro de MPME e "
                "Grandes; avais são as garantias financeiras prestadas a grandes empresas. BB: rural é o agro PF, MPME inclui agro PJ, "
                "grandes empresas por diferença. Caixa: imobiliário e agro inteiros em PF, carteira comercial PF em Outro, PJ comercial "
                "e infraestrutura em Grandes.",
    "guidance": "Fonte: apresentações e relatórios de resultado. Riscado é o guidance original, seguido do vigente e do trimestre da "
                "revisão. Santander Brasil e Caixa não divulgam guidance.",
}
FORA_CREDITO = {"roe"}                                           # ROE fica só na máscara de resultado
FORA_CARTEIRA = {"estagio3_carteira", "cobertura_estagio3"}      # já estão na tabela de qualidade de crédito
_MES = {"1": "mar", "2": "jun", "3": "set", "4": "dez"}

e = html.escape


def data_base(tri: str) -> str:
    """'3T26' -> 'set/26'."""
    return f"{_MES[tri[0]]}/{tri[2:]}"


def nota(texto: str) -> str:
    return f'<p class="nota">{e(texto)}</p>'


def _rol(tabela: str, rotulo: str, largura: str = "") -> str:
    """Tabela larga rola dentro do próprio bloco; o bloco recebe foco para rolar pelo teclado.
    largura: "cheia" (ocupa a página) ou "centro" (tabela menor, centralizada)."""
    classe = f"rol {largura}".strip()
    return f'<div class="{classe}" role="region" aria-label="{e(rotulo)}" tabindex="0">{tabela}</div>'


def th_banco(b: str, texto: str | None = None, colspan: int = 1) -> str:
    """Célula de cabeçalho com o nome do banco: fundo na cor do banco, texto branco."""
    span = f' colspan="{colspan}"' if colspan > 1 else ""
    return f'<th class="banco"{span} style="background:var(--f-{b})">{e(texto or quadros.NOMES[b])}</th>'


def _banco(b: str, colspan: int = 1) -> str:
    return '<th class="gap"></th>' + th_banco(b, colspan=colspan)


def info(texto_html: str, rotulo: str = "Explicação") -> str:
    """Ícone "i" com explicação que abre no hover e no toque (foco)."""
    return (f'<span class="info" tabindex="0" role="button" aria-label="{e(rotulo)}">i'
            f'<span class="tip" role="tooltip">{texto_html}</span></span>')


def _td(v, formato: str, vazio: str = "–") -> str:
    return f'<td class="na">{vazio}</td>' if v is None else f"<td>{mascara.fmt(v, formato)}</td>"


def _var(v) -> str:
    return '<td class="na">–</td>' if v is None else f'<td>{"+" if v >= 0 else "−"}{mascara.fmt(abs(v), "pct1")}</td>'


def _abre_linha(rotulo: str, estilo: str) -> str:
    """forte = total; recuo/recuo2 = sublinha; pct = percentual do total (menor e cinza), com recuo; mix = idem, sem recuo."""
    trc = ' class="forte"' if estilo == "forte" else ' class="pc"' if estilo in ("pct", "mix") else ""
    tdc = ' class="r1"' if estilo == "recuo" else ' class="r2"' if estilo in ("recuo2", "pct") else ""
    return f"<tr{trc}><td{tdc}>{e(rotulo)}</td>"


def _sem_sep_sobrando(linhas: list) -> list:
    out = []
    for l in linhas:
        if l[0] is None and (not out or out[-1][0] is None):
            continue
        out.append(l)
    return out[:-1] if out and out[-1][0] is None else out


def _tabela_mascara(dados, colunas, bancos=None):
    bs = bancos or extrair.bancos()
    h = ['<table><thead><tr class="bk"><th></th>'] + [_banco(b, len(colunas)) for b in bs]
    h.append("</tr><tr><th>R$ bi</th>" + "".join('<th class="gap"></th>' + "".join(f"<th>{c}</th>" for c in colunas) for _ in bs) + "</tr></thead><tbody>")
    for chave, rotulo, formato, estilo in mascara.LINHAS:
        if chave is None:
            h.append('<tr class="sep"><td></td></tr>')
            continue
        h.append(_abre_linha(rotulo, "pct" if estilo == "recuo2" else estilo))
        for b in bs:
            h.append('<td class="gap"></td>' + "".join(_td(dados[b][c].get(chave), formato) for c in colunas))
        h.append("</tr>")
    h.append("</tbody></table>")
    return _rol("".join(h), "Resultado gerencial por banco", "cheia")


def _tabela_indicador(tris, serie, formato, bancos=None):
    """Um indicador: bancos nas linhas, trimestres nas colunas."""
    h = ['<table class="ar"><thead><tr><th></th>' + "".join(f"<th>{t}</th>" for t in tris) + "</tr></thead><tbody>"]
    for b in bancos or extrair.bancos():
        if b in serie:
            h.append(f"<tr><td>{e(quadros.NOMES[b])}</td>" + "".join(_td(v, formato) for v in serie[b]) + "</tr>")
    h.append("</tbody></table>")
    return _rol("".join(h), "Indicador por banco e trimestre")


def _tabela_qualidade(tris, ser, bancos=None):
    """Todos os indicadores de crédito, um bloco por indicador."""
    h = ['<table class="ar"><thead><tr><th></th>' + "".join(f"<th>{t}</th>" for t in tris) + "</tr></thead><tbody>"]
    for chave, rotulo, formato in quadros.QUALIDADE:
        if chave in FORA_CREDITO or not ser.get(chave):
            continue
        h.append(f'<tr class="grp"><td colspan="{len(tris) + 1}">{e(rotulo)}</td></tr>')
        for b in bancos or extrair.bancos():
            if b in ser[chave]:
                h.append(f'<tr><td class="r1">{e(quadros.NOMES[b])}</td>' + "".join(_td(v, formato) for v in ser[chave][b]) + "</tr>")
    h.append("</tbody></table>")
    return _rol("".join(h), "Qualidade de crédito por banco e trimestre", "centro")


def _linhas_carteira() -> list:
    return _sem_sep_sobrando([l for l in carteira.LINHAS if l[0] not in FORA_CARTEIRA])


def _tabela_carteira(res, bancos=None):
    """Resumo da máscara de carteira: por banco, último trimestre, anterior, um ano antes, YoY e QoQ."""
    bs = [b for b in (bancos or extrair.bancos()) if b in res]
    h = ['<table class="ap"><thead><tr class="bk"><th></th>'] + [_banco(b, 5) for b in bs]   # 25 colunas: célula mais justa
    h.append("</tr><tr><th>R$ bi</th>" + "".join('<th class="gap"></th>' + "".join(f"<th>{x}</th>" for x in res[b]["periodos"]) + "<th>YoY</th><th>QoQ</th>" for b in bs) + "</tr></thead><tbody>")
    for chave, rotulo, estilo, formato in _linhas_carteira():
        if chave is None:
            h.append('<tr class="sep"><td></td></tr>')
            continue
        h.append(_abre_linha(rotulo, "mix" if estilo == "it" else estilo))
        for b in bs:
            v = res[b]["linhas"][chave]
            h.append('<td class="gap"></td>' + "".join(_td(x, formato, "n.a.") for x in v[:3]))
            h.append((_var(v[3]) + _var(v[4])) if formato == "bi1" else "<td></td><td></td>")
        h.append("</tr>")
    h.append("</tbody></table>")
    return _rol("".join(h), "Carteira de crédito por banco", "cheia")


def _tabela_carteira_banco(ts, cols):
    """Um banco: todos os trimestres, do mais novo para o mais antigo."""
    h = ['<table class="ar"><thead><tr><th>R$ bi</th>' + "".join(f"<th>{x}</th>" for x in ts) + "</tr></thead><tbody>"]
    for chave, rotulo, estilo, formato in _linhas_carteira():
        if chave is None:
            h.append('<tr class="sep"><td></td></tr>')
            continue
        h.append(_abre_linha(rotulo, "mix" if estilo == "it" else estilo) + "".join(_td(cols[x].get(chave), formato, "n.a.") for x in ts) + "</tr>")
    h.append("</tbody></table>")
    return _rol("".join(h), "Carteira de crédito do banco por trimestre")


def _faixa(f, un):
    suf = "%" if un == "pct" else ""
    n = lambda x: f"{x:.1f}".replace(".", ",").replace(",0", "").replace("-", "−") + suf
    return f'{n(f["min"])} a {n(f["max"])}'


def _tabela_guidance(g, bancos=None):
    bs = [b for b in ["itau", "bradesco", "bb"] if not bancos or b in bancos]   # quem divulga guidance
    h = ['<table class="ar dir"><thead><tr class="bk"><th></th>'] + [_banco(b) for b in bs]
    h.append("</tr></thead><tbody>")
    for l in g["linhas"]:
        h.append(f'<tr><td{" class=r1" if l.get("recuo") else ""}>{e(l["rotulo"])}</td>')
        for b in bs:
            m = g["bancos"][b].get(l["chave"])
            if not m:
                h.append('<td class="gap"></td><td class="na">–</td>')
                continue
            cel = _faixa(m["atual"], l["un"])
            if m["revisado_em"]:
                cel = f'<span class="old">{_faixa(m["original"], l["un"])}</span>{cel}<span class="rev">rev. {m["revisado_em"]}</span>'
            h.append(f'<td class="gap"></td><td>{cel}</td>')
        h.append("</tr>")
    h.append("</tbody></table>")
    return _rol("".join(h), "Guidance por banco", "centro")


def trimestres_lidos(base) -> str:
    """'Santander, Bradesco, Itaú e BB, 4T25 a 3T26; Caixa, 4T25 a 2T26'."""
    grupos: dict = {}
    for b in extrair.bancos():
        s = sorted({r.safra for r in base if r.banco == b and eh_trimestre(r.safra)}, key=ordem)
        if s:
            grupos.setdefault(f"{s[0]} a {s[-1]}", []).append(quadros.CURTO[b])
    junta = lambda ns: ns[0] if len(ns) == 1 else ", ".join(ns[:-1]) + " e " + ns[-1]
    return "; ".join(f"{junta(ns)}, {faixa}" for faixa, ns in grupos.items())


def tabela_html(t, rotulo: str = "Tabela", largura: str = "") -> str:
    """Desenha uma vistas.Tab: grupos de bancos (se houver), cabeçalho de colunas e linhas com o estilo de cada uma.
    Grupo ou coluna que é um banco (t.bancos) leva o fundo na cor do banco."""
    from .vistas import texto

    n = len(t.colunas)
    classe = "ap" if n > 16 else "ar" if not t.grupos else ""
    classe += " dir" if t.alinhar_grupos == "dir" else ""
    classe += " cen" if t.bancos and not t.grupos else ""     # cada coluna é um banco: valor centrado sob o nome
    h = [f'<table class="{classe.strip()}"><thead>']
    inicios = set()
    if t.grupos:
        h.append('<tr class="bk"><th></th>')
        col = 0
        for i, (nome, k) in enumerate(t.grupos):
            inicios.add(col)
            b = t.bancos[i] if i < len(t.bancos) else None
            h.append('<th class="gap"></th>' + (th_banco(b, nome, k) if b else f'<th colspan="{k}">{e(nome)}</th>'))
            col += k
        h.append("</tr>")
    com_barra = {j for l in t.linhas for j, c in enumerate(l.cels) if c is not None and c.barra}
    def th_col(j, c):
        b = t.bancos[j] if not t.grupos and j < len(t.bancos) else None
        return th_banco(b, c) if b else f'<th class="bar">{e(c)}</th>' if j in com_barra else f"<th>{e(c)}</th>"
    h.append(f"<tr><th>{e(t.canto)}</th>" + "".join(('<th class="gap"></th>' if j in inicios else "") + th_col(j, c) for j, c in enumerate(t.colunas)) + "</tr></thead><tbody>")
    total = 1 + n + len(inicios)
    for l in t.linhas:
        if l.estilo == "sep":
            h.append('<tr class="sep"><td></td></tr>')
            continue
        if l.estilo == "grp":
            h.append(f'<tr class="grp"><td colspan="{total}">{e(l.rotulo)}</td></tr>')
            continue
        h.append(_abre_linha(l.rotulo, l.estilo))
        for j in range(n):
            c = l.cels[j] if j < len(l.cels) else None
            gap = '<td class="gap"></td>' if j in inicios else ""
            if c is not None and c.html:
                h.append(f"{gap}<td>{c.html}</td>")
                continue
            s = texto(c, t.vazio)
            if c is None or c.v is None:
                h.append(f'{gap}<td class="na">{e(s)}</td>')
            elif j in com_barra:
                barra = f'<i class="{c.barra[1]}" style="width:{max(1, round(c.barra[0] * 84))}px"></i>' if c.barra else ""
                h.append(f'{gap}<td class="bar"><span>{e(s)}</span>{barra}</td>')
            elif c.tom is not None:
                h.append(f'{gap}<td class="tom" style="background:rgba(236,112,0,{0.06 + 0.64 * c.tom:.2f})">{e(s)}</td>')
            else:
                h.append(f"{gap}<td>{e(s)}</td>")
        h.append("</tr>")
    h.append("</tbody></table>")
    return _rol("".join(h), rotulo, largura)


# ---------------------------------------------------------------- retrato estático
PAGINA = """
*{box-sizing:border-box}
html{color-scheme:light}
body{margin:0;background:var(--bg)}
.pg{max-width:1440px;margin:0 auto;padding-block:40px 80px;padding-left:max(16px,env(safe-area-inset-left,0px));padding-right:max(16px,env(safe-area-inset-right,0px))}
.pg h1{font-size:20px;font-weight:600;line-height:1.25;margin:0;letter-spacing:-.005em}
.pg h2{font-size:15px;font-weight:600;line-height:1.3;margin:0 0 12px;text-wrap:balance}
.pg section{margin-top:56px;min-width:0}
.pg h1+section{margin-top:28px}
.pg .par{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,440px),1fr));gap:44px 56px;margin-top:56px}
.pg .par section{margin-top:0}
.pg svg{display:block;width:100%;height:auto;max-width:640px;overflow:visible}
.pg svg text{font-size:12px;fill:var(--muted)}
.pg svg .n{fill:var(--fg2)}
.pg svg .v{fill:var(--fg);font-weight:700}
.pg svg .g{stroke:var(--line);stroke-width:1}
.pg svg path{fill:none;stroke-width:1.75;stroke-linejoin:round;stroke-linecap:round}
.pg .gm{display:none}
@media (max-width:640px){.pg .gd{display:none}.pg .gm{display:block}}
.pg p.fim{margin-top:56px}
"""


def _grafico(titulo, tris, ser, formato, compacto=False):
    """Linhas com o nome do banco e o último valor no fim de cada uma. Duas medidas: larga e de celular."""
    W, H, L, R, T, B = (350, 230, 28, 118, 8, 22) if compacto else (600, 250, 34, 150, 8, 24)
    bancos = [b for b in quadros.ORDEM_GRAFICO if b in ser]
    vals = [v for b in bancos for v in ser[b] if v is not None]
    if not vals:
        return ""
    vmax = max(vals) * 100
    passo = next(p for p in (0.5, 1, 2, 5, 10, 20, 25, 50, 100) if vmax / p <= 4.2)
    topo = passo * -(-vmax // passo)
    n = len(tris)
    X = lambda i: L + (W - L - R) * i / (n - 1)
    Y = lambda v: T + (H - T - B) * (1 - v * 100 / topo)
    s = [f'<svg class="{"gm" if compacto else "gd"}" viewBox="0 0 {W} {H}" role="img" aria-label="{e(titulo)}">']
    k = 0
    while k * passo <= topo + 1e-9:
        y = Y(k * passo / 100)
        s.append(f'<line class="g" x1="{L}" x2="{W - R}" y1="{y:.1f}" y2="{y:.1f}"/><text x="{L - 6}" y="{y + 4:.1f}" text-anchor="end">{k * passo:g}%</text>')
        k += 1
    for i, t in enumerate(tris):
        if not compacto or i % 2 == (n - 1) % 2:   # no celular, um rótulo sim e um não, terminando no último trimestre
            s.append(f'<text x="{X(i):.1f}" y="{H - 5}" text-anchor="middle">{t}</text>')
    fins = []
    for b in bancos:
        d, ant, ultimo = "", False, None
        for i, v in enumerate(ser[b]):
            if v is None:
                ant = False
                continue
            d += f'{"L" if ant else "M"}{X(i):.1f} {Y(v):.1f}'
            ant, ultimo = True, (i, v)
        i, v = ultimo
        s.append(f'<path d="{d}" style="stroke:var(--c-{b})"/><circle cx="{X(i):.1f}" cy="{Y(v):.1f}" r="2.5" style="fill:var(--c-{b})"/>')
        fins.append([Y(v), quadros.CURTO[b], mascara.fmt(v, formato), "" if i == n - 1 else f" ({tris[i]})", b])
    fins.sort()
    for i in range(1, len(fins)):                      # afasta rótulos que colidiriam
        fins[i][0] = max(fins[i][0], fins[i - 1][0] + 13)
    exc = max(fins[-1][0] - (H - B), 0)
    for y, nome, valor, quando, b in fins:
        s.append(f'<text x="{W - R + 10}" y="{y - exc + 4:.1f}"><tspan class="n">{e(nome)}</tspan> '
                 f'<tspan class="v" style="fill:var(--c-{b})">{valor}</tspan>{quando}</text>')
    s.append("</svg>")
    return "".join(s)


def gerar(base, erros=None):
    idx = extrair.visao(base)
    colunas = mascara.colunas_padrao(idx)
    ult = colunas[0]
    tris, ser = quadros.series(idx)
    g = quadros.tabela_guidance()
    gs = quadros.GRANDES                      # o retrato estático compara os cinco grandes; Nubank e BTG ficam no app
    ser = {k: {b: v for b, v in d.items() if b in gs} for k, d in ser.items()}
    res = carteira.resumo(idx, gs)
    atrasados = [b for b in gs if mascara.ultimo(idx, b) != ult]
    defasagem = "".join(f" {quadros.NOMES[b]} divulgou até o {mascara.ultimo(idx, b)}." for b in atrasados)
    bases_cart = sorted({r["periodos"][0] for r in res.values()}, key=ordem)
    base_cart = data_base(bases_cart[-1]) + "".join(
        f" ({quadros.NOMES[b]}: {data_base(res[b]['periodos'][0])})" for b in res if res[b]["periodos"][0] != bases_cart[-1])
    faixa = f"{tris[0]} a {tris[-1]}"
    t_npl = f"NPL Acima de 90 Dias (% da Carteira) – {faixa}"
    t_cc = f"Custo de Crédito / Produto Bancário (%) – {faixa}"
    falhas = (" Regras sem resultado nesta rodada: " + "; ".join(erros) + ".") if erros else ""
    corpo = f"""<title>Grandes Bancos</title>
<meta name="claude:viewport-fit-sides" content="cover">
<style>{fonte_embutida()}
:root{{{variaveis("claro")}}}
{PAGINA}{TABELAS}</style>
<div class="gdes pg">
<h1>Grandes Bancos</h1>
<section><h2>Resultado Gerencial (R$ bi) – {ult}</h2>
{_tabela_mascara(mascara.montar(base, colunas, "revisada"), colunas, gs)}
{nota(NOTAS["resultado"] + defasagem)}</section>
<div class="par">
<section><h2>{e(t_npl)}</h2>{_grafico(t_npl, tris, ser["npl90_total"], "pct1")}{_grafico(t_npl, tris, ser["npl90_total"], "pct1", True)}</section>
<section><h2>{e(t_cc)}</h2>{_grafico(t_cc, tris, ser["cc_pb"], "pct1")}{_grafico(t_cc, tris, ser["cc_pb"], "pct1", True)}</section>
</div>
<section><h2>Qualidade de Crédito por Segmento (%) – {faixa}</h2>
{_tabela_qualidade(tris, ser, gs)}
{nota(NOTAS["credito"])}</section>
<section><h2>Carteira de Crédito (R$ bi) – {e(base_cart)}</h2>
{_tabela_carteira(res, gs)}
{nota(NOTAS["carteira"])}</section>
<section><h2>Guidance {g["ano"]} (Variação Anual em % ou R$ bi)</h2>
{_tabela_guidance(g)}
{nota(NOTAS["guidance"])}</section>
<p class="nota fim">{e(f"Gerado em {dt.date.today():%d/%m/%Y}. Trimestres lidos: {trimestres_lidos(base)}.{falhas}")}</p>
</div>"""
    extrair.OUT.mkdir(parents=True, exist_ok=True)
    (extrair.OUT / "painel.corpo.html").write_text(corpo)
    completo = f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"></head><body>{corpo}</body></html>'
    destino = extrair.OUT / "painel.html"
    destino.write_text(completo)
    return destino
