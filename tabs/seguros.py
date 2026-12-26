"""Seguros: o setorial da Susep na tela, com o mesmo conteúdo do PowerPoint e do Excel.

``utils/susep_seguros.py`` calcula, ``utils/seguros_setorial.py`` descreve gráficos, tabelas e comentários, e aqui
eles são desenhados. A base em ``data/bundled/susep`` vem de ``scripts/build_susep.py`` e é atualizada pela tela de
atualização ou pela rotina automática.
"""
from __future__ import annotations

from html import escape
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

from utils import seguros_setorial as Q
from utils import susep_seguros as S
from utils.header_navigation import rotulo_menu
from utils.tc_design import css_datas_grafico
from utils.ui_help import render_module_help

VISOES = ("Destaques", "Mercado", "Participação", "Ramos", "Companhia", "Resseguradoras")
RECORTES = {"Por ramo": Q.tabela_participacao, "Variação em um ano": Q.tabela_variacao,
            "Composição da carteira": Q.tabela_composicao, "Previdência": Q.tabela_previdencia}
RECORTES_FIXOS = {"Concentração": Q.tabela_concentracao, "Modelos de negócio": Q.tabela_modelos}
PLOTLY_CONFIG = {"displayModeBar": False, "displaylogo": False, "responsive": True}
MIME_PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
URL_FONTE = "https://www2.susep.gov.br/menuestatistica/ses/principal.aspx"
FONTE = f"""
**Fonte.** Sistema de Estatísticas da Susep (SES), base completa. A Susep revisa meses anteriores, por isso a base é refeita
inteira a cada atualização. Valores em reais correntes.

**Prêmios emitidos (PE).** Prêmio emitido de risco mais prêmio em regime de capitalização. O VGBL entra em previdência.

**Índices por ramo.** Σ sinistros, comissões ou resseguro ÷ Σ prêmios ganhos (PG) do período.
Mg Seguros = PG − sinistros ± resseguro − comissões.

**Índices das seguradoras.** Vêm da DRE das companhias de seguros e previdência aberta. Combinado = despesas ÷ PG; combinado
ampliado = despesas ÷ (PG + resultado financeiro). O PG dos ramos deixa de fora os seguros em regime de
capitalização e as coberturas de risco da previdência, que entram na DRE. Por isso a sinistralidade das seguradoras fica um pouco
abaixo da soma dos ramos.

**Concentração.** Participação dos 5 e dos 10 maiores grupos em PE e HHI, a soma dos quadrados das participações (0 a 10.000).

**Modelos de negócio.** O grupo entra no bloco que passa de {S.CORTE_MODELO:.0%} dos seus prêmios: automóvel, pessoas ou danos
exceto auto. Sem bloco acima do corte, é diversificado. A classificação sai dos números do período, sem lista manual.

**Retrocessão.** Prêmio que a resseguradora repassa a outra companhia. A Susep informa quem recebeu, não quem cedeu.

**ROE\\*.** {S.NOTA_ROE.removeprefix("* ")}

**Acumulado do ano.** Compara-se sempre com o mesmo período do ano anterior. Só o ROE é anualizado.

**Grupos econômicos.** Seguem o cadastro mais recente da Susep, aplicado a toda a série. Companhia sem grupo aparece com o
próprio nome.

**Destaques.** São regras fixas sobre os números da base, sem texto escrito por inteligência artificial.
"""


# =============================================================================
# DADOS
# =============================================================================


@st.cache_resource(show_spinner=False, max_entries=2)
def _dados(versao: str) -> dict:
    return S.carregar()


@st.cache_resource(show_spinner=False, max_entries=80)
def _montar(funcao: str, versao: str, *argumentos):
    """Gráfico, tabela ou quadro já descrito. Só leitura: a mesma cópia serve a todas as sessões."""
    dados = _dados(versao)
    if funcao == "ficha":
        return S.ficha(dados, *argumentos)
    return getattr(Q, funcao)(dados, *argumentos)


@st.cache_data(show_spinner=False, max_entries=6)
def _arquivo(tipo: str, versao: str, coenti: str = "") -> bytes:
    dados = _dados(versao)
    if tipo == "pptx":
        from utils import seguros_pptx
        return seguros_pptx.gerar_companhia(dados, coenti) if coenti else seguros_pptx.gerar(dados)
    itens = Q.conteudo_companhia(S.ficha(dados, coenti)) if coenti else Q.conteudo(dados)
    return Q.planilha(itens, Q.fonte(dados))


# =============================================================================
# DESENHO
# =============================================================================

# Distância do rótulo ao ponto, em pixels.
_DESLOCA = {"t": (0, 11), "b": (0, -11), "l": (-22, 0), "r": (22, 0), "ctr": (0, 0), "outEnd": (0, 9), "inEnd": (0, -9)}


def figura(g: Q.Grafico, altura: int = 330) -> go.Figure:
    """O gráfico descrito em Q, com a mesma posição de linhas, rótulos e caixas do PowerPoint."""
    fig = go.Figure()
    n = len(g.categorias)
    colunas = [s for s in g.series if s.tipo == "coluna"]
    largura = .62 if g.empilhado or len(colunas) == 1 else .8 / max(len(colunas), 1)
    for s in g.series:
        visiveis = [v is not None and (s.rotular is None or i in s.rotular) for i, v in enumerate(s.valores)]
        rotulos = [Q.texto(v, s.fmt) for v in s.valores]
        eixo = "y" if s.eixo == 1 else "y2"
        dica = [f"<b>{c}</b><br>{escape(s.nome)}: {r}" for c, r in zip(g.categorias, rotulos)]
        comum = dict(name=s.nome, showlegend=s.legenda and len(g.series) > 1, yaxis=eixo, customdata=dica,
                     hovertemplate="%{customdata}<extra></extra>")
        cores = [f"#{s.cor_negativo if s.cor_negativo and v is not None and v < 0 else s.cor_rotulo}" for v in s.valores]
        texto = [(f"<b>{r}</b>" if s.negrito else r) if ok else "" for r, ok in zip(rotulos, visiveis)]
        if s.tipo == "coluna":
            desvio = 0 if g.empilhado or len(colunas) == 1 else (colunas.index(s) - (len(colunas) - 1) / 2) * largura
            x = [i + desvio for i in range(n)]
            fora = s.posicao(0) == "outEnd"
            fig.add_bar(x=x, y=s.valores, width=largura, marker_color=f"#{s.cor}", text=None if s.caixa else texto, textangle=0,
                        textposition="outside" if fora else "inside", insidetextanchor="middle", constraintext="none",
                        cliponaxis=False, textfont=dict(color=cores, size=11), **comum)
        else:
            x = list(range(n))
            modo = "+".join(m for m, usar in (("lines", s.traco != "nenhum"), ("markers", s.marcador)) if usar) or "none"
            fig.add_scatter(x=x, y=s.valores, mode=modo, cliponaxis=False,
                            line=dict(color=f"#{s.cor}", width=s.espessura, dash="4px,3px" if s.traco == "tracejado" else None),
                            marker=dict(color=f"#{s.cor}", size=6), **comum)
        if s.caixa or s.tipo != "coluna":  # rótulo de linha vai como anotação: o texto do Plotly encosta no traço
            for i, v in enumerate(s.valores):
                if visiveis[i]:
                    dx, dy = _DESLOCA[s.posicao(i)]
                    base = v / 2 if s.tipo == "coluna" and s.posicao(i) == "ctr" else v
                    fig.add_annotation(x=x[i], y=base, yref=eixo, text=texto[i], showarrow=False, xshift=dx,
                                       yshift=dy * (1.2 if s.caixa else 1), bgcolor=f"#{s.caixa}" if s.caixa else None,
                                       borderpad=2 if s.caixa else 0, font=dict(color=cores[i], size=11))
    minimo, maximo, passo, ultimo = g.eixo
    marcas = []
    while g.mostrar_eixo and minimo + passo * len(marcas) <= ultimo * 1.0001:
        marcas.append(minimo + passo * len(marcas))
    salto = 2 if g.inclinar else 1
    base = dict(showgrid=False, zeroline=False, fixedrange=True, tickfont=dict(size=11, color=f"#{Q.GRAFITE}"))
    fig.update_layout(
        height=altura, barmode="stack" if g.empilhado else "overlay", bargap=.3, hovermode="closest", hoverdistance=30,
        font=dict(family="Arial, sans-serif", size=11, color=f"#{Q.PRETO}"), plot_bgcolor="white", paper_bgcolor="white",
        margin=dict(l=8, r=8, t=10, b=8),
        legend=dict(orientation="h", x=.5, xanchor="center", yref="container", y=0, yanchor="bottom",
                    font=dict(size=11, color=f"#{Q.GRAFITE}"), itemclick=False, itemdoubleclick=False, traceorder="normal"),
        hoverlabel=dict(bgcolor="white", font=dict(family="Arial, sans-serif", size=12, color=f"#{Q.PRETO}")),
        xaxis=dict(**base, automargin=True, range=[-.6, n - .4], tickvals=list(range(0, n, salto)), ticktext=g.categorias[::salto],
                   tickangle=-45 if g.inclinar else 0, showline=True, linecolor=f"#{Q.NEVOA}"),
        yaxis=dict(**base, range=[minimo, maximo], visible=g.mostrar_eixo, tickvals=marcas,
                   ticktext=[Q.texto(m, g.fmt_eixo) for m in marcas], automargin=True),
        yaxis2=dict(range=list(g.eixo2 or (0, 1)), overlaying="y", visible=False, fixedrange=True))
    return fig


def _marcado(texto: str) -> str:
    saida = ""
    for t, negrito, sublinhado in Q.pedacos(texto):
        t = escape(t)
        saida += f"<b>{t}</b>" if negrito else f"<u>{t}</u>" if sublinhado else t
    return saida


def html_quadro(q: Q.Quadro) -> str:
    itens = "".join(f'<li class="seg-n{i.nivel}{" seg-ok" if i.marca else ""}">{_marcado(i.texto)}</li>' for i in q.itens)
    return f'<fieldset class="seg-quadro"><legend>{escape(q.titulo)}</legend><ul>{itens}</ul></fieldset>'


def html_tabela(t: Q.Tabela, *, titulo: bool = True) -> str:
    """A tabela descrita em Q: cabeçalho e total escuros, mapa de calor e negativos na mesma regra do PowerPoint."""
    grupos = any(c.grupo for c in t.colunas)
    cima, baixo, j = "", "", 0
    while j < len(t.colunas):
        c = t.colunas[j]
        divisa = ' class="seg-divisa"' if c.divisa else ""
        if grupos and c.grupo:
            fim = j
            while fim + 1 < len(t.colunas) and t.colunas[fim + 1].grupo == c.grupo and not t.colunas[fim + 1].divisa:
                fim += 1
            cima += f'<th scope="colgroup" colspan="{fim - j + 1}"{divisa}>{escape(c.grupo)}</th>'
            for k in range(j, fim + 1):
                baixo += f'<th scope="col"{divisa if k == j else ""}>{escape(t.colunas[k].rotulo)}</th>'
            j = fim + 1
            continue
        esquerda = " seg-esq" if c.esquerda else ""
        cima += f'<th scope="col"{" rowspan=2" if grupos else ""} class="{"seg-divisa" if c.divisa else ""}{esquerda}">{escape(c.rotulo)}</th>'
        j += 1
    maximos = {j: Q.maximo_calor(t, j) for j, c in enumerate(t.colunas) if c.calor}
    corpo = ""
    for linha in t.linhas:
        celulas = ""
        for j, (c, v) in enumerate(zip(t.colunas, linha.valores)):
            texto, cor, forte = Q.celula_formatada(t, linha, c, v)
            fundo = Q.calor(v, maximos[j]) if c.calor and linha.estilo != "total" else None
            estilo = (f"background:#{fundo};" if fundo else "") + (f"color:#{cor};" if cor != Q.PRETO else "")
            classes = " ".join(filter(None, ("seg-esq" if c.esquerda else "", "seg-divisa" if c.divisa else "", "seg-forte" if forte else "")))
            dica = f' title="{escape(linha.dica, quote=True)}"' if linha.dica and c.esquerda and c.fmt == "texto" and t.colunas[0].rotulo == "#" else ""
            celulas += f'<td class="{classes}"{f" style={chr(34)}{estilo}{chr(34)}" if estilo else ""}{dica}>{escape(texto)}</td>'
        corpo += f'<tr class="{" ".join(f"seg-{e}" for e in linha.estilo.split())}">{celulas}</tr>'
    notas = "".join(f'<p class="seg-nota">{escape(n)}</p>' for n in t.notas)
    legenda = f"<caption>{escape(t.titulo)}</caption>" if titulo else f'<caption class="seg-oculto">{escape(t.titulo)}</caption>'
    return (f'<div class="seg-rolagem"><table class="seg-tabela">{legenda}<thead><tr>{cima}</tr>'
            f'{f"<tr>{baixo}</tr>" if grupos else ""}</thead><tbody>{corpo}</tbody></table></div>{notas}')


def _grafico(g: Q.Grafico, altura: int = 330) -> None:
    if g.titulo:
        st.html(f'<h4 class="seg-grafico-titulo">{escape(g.titulo)}</h4>')
    fig = figura(g, altura)
    chave = f"seg_fig_{g.chave}"
    if g.chave.startswith(("pg_tri_", "ind_tri_")) and (css := css_datas_grafico(fig, chave)):
        st.html(css)
    st.plotly_chart(fig, config=PLOTLY_CONFIG, theme=None, key=chave, width="stretch")
    if g.nota:
        st.html(f'<p class="seg-nota">{escape(g.nota)}</p>')


def _escolher(rotulo: str, opcoes: list[str], padrao: str, chave: str) -> str:
    """Botões de escolha única; desmarcar volta ao padrão."""
    return st.segmented_control(rotulo, opcoes, default=padrao, key=chave) or padrao


def _lado_a_lado(chave: str, *graficos: Q.Grafico) -> None:
    with st.container(horizontal=True, key=f"seg_par_{chave}"):
        for g in graficos:
            with st.container():
                _grafico(g)


# =============================================================================
# VISÕES
# =============================================================================


def _destaques(v: str, dados: dict) -> None:
    st.html(f'<div class="seg-quadros">{html_quadro(_montar("destaques_setor", v))}{html_quadro(_montar("destaques_ramos", v))}</div>'
            f'<p class="seg-nota">{escape(S.NOTA_ROE)}</p>')


def _mercado(v: str, dados: dict) -> None:
    _lado_a_lado("receitas", _montar("grafico_receitas", v), _montar("grafico_previdencia", v))
    _lado_a_lado("premios", _montar("grafico_premios", v), _montar("grafico_demais", v))
    st.html('<div class="seg-definicoes">' + "".join(f"<p><b>{escape(a)}:</b> {escape(b)}</p>" for a, b in Q.NOTAS_RAMOS) + "</div>")
    _lado_a_lado("indices", _montar("grafico_indices", v), _montar("grafico_resultado", v))
    _lado_a_lado("balanco", _montar("grafico_ativos", v), _montar("grafico_pla_cmr", v))


def _participacao(v: str, dados: dict) -> None:
    periodos = {p.rotulo: p for p in Q.periodos_participacao(dados)}
    with st.container(horizontal=True, key="seg_filtros_part"):
        recorte = _escolher("Tabela", [*RECORTES, *RECORTES_FIXOS], "Por ramo", "seg_recorte")
        if recorte in RECORTES_FIXOS:  # comparam sempre o acumulado do ano com o mesmo período do ano anterior
            periodos = {}
    if not periodos:
        if recorte == "Concentração":
            _grafico(_montar("grafico_concentracao", v), 280)
        st.html(html_tabela(_montar(RECORTES_FIXOS[recorte].__name__, v)))
        return
    with st.container(key="seg_filtro_periodo"):
        periodo = _escolher("Período", list(periodos), list(periodos)[-1], "seg_periodo")
    st.html(html_tabela(_montar(RECORTES[recorte].__name__, v, periodos[periodo])))


def _ramos(v: str, dados: dict) -> None:
    modo = _escolher("Período", ["Anual", "Trimestral", "Resumo do trimestre"], "Trimestral", "seg_modo_ramos")
    if modo == "Resumo do trimestre":
        st.html(html_tabela(_montar("tabela_resumo_trimestral", v)))
        return
    st.html('<div class="seg-definicoes">' + "".join(f"<p><b>{escape(a)}</b> = {escape(b)}</p>" for a, b in Q.DEFINICOES) + "</div>")
    for i, trio in enumerate(Q.TRIOS):
        with st.container(horizontal=True, key=f"seg_ramos_{i}"):
            for ramo in trio:
                with st.container(border=True):
                    cima, baixo = _montar("graficos_ramo", v, ramo, modo == "Trimestral")
                    _grafico(cima, 230)
                    _grafico(baixo, 230)
                    st.html(f'<p class="seg-descricao">{escape(S.DESCRICAO[ramo])}</p>')


def _companhia(v: str, dados: dict) -> str:
    ativas = S.companhias_ativas(dados)
    nomes = {r.coenti: f"{S.nome_companhia(r.noenti)} ({r.coenti})" for r in ativas.itertuples()}
    # Abre na maior em prêmios ganhos; a lista segue por ativo e aceita busca por nome ou código.
    maior = ativas.premios_ganhos.fillna(0).argmax()
    coenti = st.selectbox("Companhia", list(nomes), index=int(maior), format_func=nomes.get, key="seg_companhia", width=460)
    ficha = _montar("ficha", v, coenti)
    fim = ficha.periodos[-1].fim
    atraso = f" O último balanço entregue é de {S.mes_curto(fim)}." if fim < dados["fim"] else ""
    st.caption(f"Grupo econômico: {ficha.grupo}.{atraso}")
    quadro = _escolher("Quadro", ["Desempenho", "Balanço", "Demonstração de resultado"], "Desempenho", "seg_quadro")
    if quadro == "Desempenho":
        _grafico(Q.grafico_companhia(ficha), 340)
        tabelas = [Q.tabela_desempenho(ficha)]
    elif quadro == "Balanço":
        tabelas = [Q.tabela_balanco(ficha), Q.tabela_indicadores_balanco(ficha)]
    else:
        tabelas = [Q.tabela_dre(ficha), Q.tabela_indicadores_dre(ficha)]
    st.html("".join(html_tabela(x, titulo=False) for x in tabelas))
    return coenti


def _resseguradoras(v: str, dados: dict) -> None:
    st.html(html_tabela(_montar("tabela_resseguradoras", v)) + html_tabela(_montar("tabela_cessoes", v))
            + html_tabela(_montar("tabela_retrocessao", v)) + html_tabela(_montar("tabela_retrocessionarias", v)))


# =============================================================================
# PÁGINA
# =============================================================================


def render() -> None:
    st.html(Path(__file__).with_suffix(".css"))
    st.markdown(f"### {rotulo_menu('Seguros')}")
    render_module_help("Seguros")
    meta = S.PASTA / "meta.json"
    if not meta.exists():
        st.warning("A base da Susep está indisponível.")
        return
    versao = meta.read_text(encoding="utf-8")
    dados = _dados(versao)
    fim = dados["fim"]
    desenhar = {"Destaques": _destaques, "Mercado": _mercado, "Participação": _participacao, "Ramos": _ramos,
                "Companhia": _companhia, "Resseguradoras": _resseguradoras}
    with st.container(key="seg_pagina"):
        with st.container(horizontal=True, vertical_alignment="center", key="seg_navegar"):
            visao = st.radio("Visão", VISOES, horizontal=True, key="seg_aba", label_visibility="collapsed", width="content")
            with st.container(horizontal=True, vertical_alignment="center", width="content", key="seg_baixar"):
                st.caption(f"Dados até {S.mes_curto(fim)}", width="content")
                topo = st.empty()
        coenti = desenhar[visao](versao, dados) or ""
        nome = f"ficha_{coenti}_{fim}" if coenti else f"setorial_seguros_{fim}"
        with topo.container(horizontal=True, width="content"):
            st.download_button("Ficha em PowerPoint" if coenti else "Setorial em PowerPoint",
                               data=lambda: _arquivo("pptx", versao, coenti), file_name=f"{nome}.pptx", mime=MIME_PPTX,
                               icon=":material/download:", on_click="ignore", key=f"seg_pptx_{coenti or 'setor'}")
            st.download_button("Excel", data=lambda: _arquivo("xlsx", versao, coenti), file_name=f"{nome}.xlsx", mime=MIME_XLSX,
                               icon=":material/download:", on_click="ignore", key=f"seg_xlsx_{coenti or 'setor'}")
        with st.expander("Metodologia", icon=":material/menu_book:"):
            st.markdown(FONTE)
            st.markdown(f"[Abrir o SES na Susep]({URL_FONTE})")
