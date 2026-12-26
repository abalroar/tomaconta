"""Linguagem visual comum das abas: título, frase de contexto, ajuda (i) e marcador de estimativa.

Regras (dez/26):
- títulos em sentence case; hierarquia por peso, tamanho e cor, nunca por caixa-alta;
- uma frase de contexto em linguagem simples; fonte e metodologia ficam atrás do (i);
- dado oficial do BC não leva marcador; estimativa do app leva um "e" discreto em sobrescrito,
  explicado uma única vez no rodapé global;
- tabelas compactas: largura ajustada ao conteúdo, texto à esquerda e números à direita.
"""
from __future__ import annotations

import re
from html import escape

DESIGN_CSS = """
<style>
:root {
  --tc-tinta: #1D2733; --tc-texto: #3A4651; --tc-suave: #66737F; --tc-fraco: #66737F;
  --tc-regua: #E6EAEE; --tc-regua-forte: #C9D1D8; --tc-fundo: #F7F9FA; --tc-alerta: #B3261E;
}
/* Frase de contexto: uma linha, tom calmo, largura de leitura. */
.stMain .tc-lede {
  margin: -.35rem 0 .2rem; max-width: 52rem; font-size: .98rem; line-height: 1.55;
  color: var(--tc-texto); text-wrap: pretty;
}
.stMain .tc-lede b { font-weight: 600; color: var(--tc-tinta); }
.st-key-tc_cabecalho { align-items: center; column-gap: .75rem; margin-bottom: .35rem; }
.st-key-tc_cabecalho [data-testid="stCaptionContainer"] p {
  font-size: .98rem !important; line-height: 1.55; color: var(--tc-texto) !important; max-width: 52rem;
}
.st-key-tc_cabecalho [data-testid="stPopover"] button {
  min-height: 28px !important; padding: 0 .4rem !important; color: var(--tc-suave);
}
.st-key-tc_cabecalho [data-testid="stPopover"] button p { font-size: .82rem !important; font-weight: 400 !important; }

/* Ajuda (i): ícone discreto com dica no foco ou na passagem do cursor. */
.tc-info {
  position: relative; display: inline-flex; align-items: center; justify-content: center;
  width: 1rem; height: 1rem; margin-left: .35rem; border-radius: 50%; vertical-align: .08em;
  border: 1px solid var(--tc-regua-forte); color: var(--tc-suave); background: #fff;
  font: italic 600 .62rem/1 Georgia, serif; cursor: help; flex: none;
}
.tc-info:hover, .tc-info:focus-visible { color: var(--tc-tinta); border-color: var(--tc-suave); }
.tc-info:focus-visible { outline: 2px solid #1f77b4; outline-offset: 2px; }
/* Amplia a área de toque sem deslocar os títulos ou as linhas da tabela. */
@media (any-pointer: coarse) {
  .tc-info::before { content: ""; position: absolute; width: 2rem; height: 2rem; }
}
.tc-info::after {
  content: attr(data-tip); position: absolute; z-index: 30; left: 50%; top: calc(100% + 8px);
  transform: translateX(-50%) translateY(-2px); width: max-content; max-width: 19rem;
  padding: .55rem .7rem; border-radius: 8px; background: #1F2A35; color: #F4F6F8;
  font: normal 400 .8rem/1.45 "IBM Plex Sans", system-ui, sans-serif; text-align: left;
  white-space: normal; letter-spacing: 0; text-transform: none;
  box-shadow: 0 6px 24px rgba(16, 24, 32, .18);
  opacity: 0; pointer-events: none; transition: opacity .14s ease, transform .14s ease;
}
.tc-info:is(:hover, :focus-visible)::after { opacity: 1; transform: translateX(-50%) translateY(0); }
.tc-info.tc-info-esq::after { left: 0; transform: translateY(-2px); }
.tc-info.tc-info-esq:is(:hover, :focus)::after { transform: none; }
/* Um toque pode dar foco sem ativar :hover nem :focus-visible. */
@media (hover: none) { .tc-info:focus::after { opacity: 1; } }
@media (prefers-reduced-motion: reduce) { .tc-info::after { transition: none; } }

/* Estimativa do app: "e" em sobrescrito; dado oficial não leva marcador. */
.tc-est { color: var(--tc-fraco); font-size: .68em; font-weight: 500; margin-left: .12em; cursor: help; }

/* Título de seção: peso e cor, sem caixa-alta. */
.stMain h4.tc-secao {
  display: flex; align-items: center; font-size: 1rem; font-weight: 600; line-height: 1.35;
  margin: 0; padding: 0; color: var(--tc-tinta); letter-spacing: -.005em;
}
/* A dica termina junto ao título e cabe na coluna mesmo quando o texto quebra. */
.tc-secao:has(.tc-info-esq) {
  position: relative; width: fit-content; min-width: min(19rem, 100%); max-width: 100%;
}
.tc-secao .tc-info-esq { position: static; }
.tc-secao .tc-info-esq::after { left: auto; right: 0; max-width: min(19rem, 100%); }
.tc-secao .tc-unidade { font-weight: 400; color: var(--tc-suave); margin-left: .45rem; font-size: .88rem; }
.tc-sub { margin: .15rem 0 0; font-size: .86rem; color: var(--tc-suave); line-height: 1.45; max-width: 48rem; }

/* Números em destaque. */
.tc-kpis { display: flex; flex-wrap: wrap; gap: 2.4rem; margin: .4rem 0 .2rem; }
.tc-kpi { display: flex; flex-direction: column; gap: .1rem; min-width: 7rem; }
.tc-kpi-valor { font-size: 1.9rem; font-weight: 500; line-height: 1.1; color: var(--tc-tinta);
  font-variant-numeric: tabular-nums; letter-spacing: -.02em; }
.tc-kpi-valor.tc-alerta { color: var(--tc-alerta); }
.tc-kpi-rotulo { font-size: .82rem; color: var(--tc-suave); }

/* Rodapé global. */
.tc-rodape {
  display: flex; flex-wrap: wrap; justify-content: center; gap: .25rem 1.1rem;
  margin: 2.5rem 0 .5rem; padding-top: 1rem; border-top: 1px solid var(--tc-regua);
  font-size: .76rem; color: var(--tc-fraco); text-align: center;
}
.tc-rodape .tc-est { font-size: .8em; }
</style>
"""


def info(texto: str, *, esquerda: bool = False) -> str:
    """Ícone (i) com a explicação no foco/hover; acessível por teclado e leitor de tela."""
    classe = "tc-info tc-info-esq" if esquerda else "tc-info"
    t = escape(texto, quote=True)
    return f'<span class="{classe}" tabindex="0" role="note" aria-label="{t}" data-tip="{t}">i</span>'


def estimado(dica: str = "O app marca as estimativas com “e”. Os dados publicados pelo BC aparecem sem marcador.") -> str:
    return f'<sup class="tc-est" title="{escape(dica, quote=True)}">e</sup>'


def titulo_secao(texto: str, *, ajuda: str = "", unidade: str = "", sub: str = "") -> str:
    """HTML de um título de seção em sentence case, com unidade discreta e ajuda opcional."""
    html = f'<h4 class="tc-secao">{escape(texto)}'
    if unidade:
        html += f'<span class="tc-unidade">{escape(unidade)}</span>'
    if ajuda:
        html += info(ajuda, esquerda=True)
    html += "</h4>"
    if sub:
        html += f'<p class="tc-sub">{sub}</p>'
    return html


def css_datas_grafico(fig, chave: str, *, trimestral: bool = False, margem_extra: int = 0) -> str:
    """Espaça as datas na tela sem alterar as marcas do Plotly ou a exportação."""
    if not fig.data:
        return ""
    layout = fig.layout
    eixo_x = layout.xaxis
    datas = eixo_x.tickvals
    if datas is None:
        # O FGC usa categorias igualmente espaçadas.
        datas = range(len(fig.data[0].x))
    if len(datas) < 2:
        return ""
    if eixo_x.tickvals is not None and eixo_x.categoryarray is not None:
        # Estágios 4060 mostra só os trimestres, em uma série mensal.
        datas = [eixo_x.categoryarray.index(data) for data in datas]
        inicio, fim = 0, len(eixo_x.categoryarray) - 1
    else:
        inicio, fim = eixo_x.range or (datas[0], datas[-1])
    margens = (layout.margin.l or 0) + (layout.margin.r or 0) + margem_extra
    # Largura de 3T26 ou Out/26 em Arial 12 px, com folga entre os rótulos.
    espaco = 34 if trimestral else 46
    if eixo_x.tickvals is None:
        espaco = 52  # A linha com marcadores do FGC tem folga nas duas extremidades.
    # O Streamlit substitui acentos e espaços da chave por hífens na classe CSS.
    seletor = ".st-key-" + re.sub(r"[^A-Za-z0-9_-]", "-", chave)
    container = f'{seletor} [data-testid="stPlotlyChart"] {{container: tc-grafico / inline-size}}'
    eixo = f"{seletor} .xaxislayer-above"

    def abaixo_do_limite(intervalo, regra: str) -> str:
        limite = margens + espaco * ((fim - inicio) / intervalo)
        return f"@container tc-grafico (width < {limite:.1f}px) {{{regra}}}"

    # Com dois eixos verticais pode faltar espaço até para as pontas.
    regras = [abaixo_do_limite(
        datas[-1] - datas[0],
        f"{eixo} .xtick:first-child text {{text-anchor:end}}"
        f"{eixo} .xtick:last-child text {{text-anchor:start}}",
    )]
    indices = list(range(len(datas)))
    while len(indices) > 2:
        intervalo = min(datas[b] - datas[a] for a, b in zip(indices, indices[1:]))
        # Alterna a partir da última data. Com quatro marcas, ainda cabe testar uma intermediária.
        manter = [0, indices[1], indices[-1]] if len(indices) == 4 else [0, *reversed(indices[-1:1:-2])]
        ocultar = ",".join(f":nth-child({i + 1})" for i in indices if i not in manter)
        regra = f"{eixo} .xtick:is({ocultar}):not(:last-child) {{visibility:hidden}}"
        regras.append(abaixo_do_limite(intervalo, regra))
        indices = manter
    return "<style>" + container + "".join(regras) + "</style>"


def kpis(itens: list[tuple[str, str, bool]]) -> str:
    """Faixa de números em destaque: (valor, rótulo, alerta)."""
    blocos = "".join(
        f'<div class="tc-kpi"><span class="tc-kpi-valor{" tc-alerta" if alerta else ""}">{valor}</span>'
        f'<span class="tc-kpi-rotulo">{rotulo}</span></div>'
        for valor, rotulo, alerta in itens
    )
    return f'<div class="tc-kpis">{blocos}</div>'


def rodape_global(atualizacao: str = "") -> str:
    partes = ["Uso interno, não oficial", "Dados públicos do Banco Central e das fontes indicadas no (i) de cada tela",
              f'O {estimado()} distingue as estimativas do app dos dados publicados']
    if atualizacao:
        partes.append(escape(atualizacao))
    return '<footer class="tc-rodape">' + "".join(f"<span>{p}</span>" for p in partes) + "</footer>"
