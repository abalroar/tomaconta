"""Exporta os cards Plotly do módulo SGS como gráficos Office nativos."""

from __future__ import annotations

import re
from datetime import date
from types import SimpleNamespace
from typing import Any, Sequence

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from .scr_pptx_export import exportar_deck_por_secao, exportar_paineis_pptx
from .sgs_credit_analytics import ITAU_MID_GRAY, PALETA_LINHA, PALETA_PREENCHIMENTO, escala_de_eixo

FORMATO_PP = '0.0" p.p."'


def _meta(fig: Any) -> dict:
    return fig.layout.meta if isinstance(fig.layout.meta, dict) else {}


def _titulo(fig: Any) -> str:
    candidato = _meta(fig).get("chart_title")
    if isinstance(candidato, str) and candidato.strip():
        return candidato.strip()
    texto = getattr(getattr(fig.layout, "title", None), "text", None)
    if isinstance(texto, str) and texto.strip() and texto.strip().lower() != "undefined":
        return texto.strip()
    return "Gráfico"


def _cor_trace(trace: Any, posicao: int, *, empilhado: bool) -> str:
    linha = getattr(getattr(trace, "line", None), "color", None)
    marcador = getattr(getattr(trace, "marker", None), "color", None)
    cor = linha or marcador
    if isinstance(cor, str) and cor.startswith("#"):
        return cor
    paleta = PALETA_PREENCHIMENTO if empilhado else PALETA_LINHA
    return paleta[posicao % len(paleta)]


def _formato_e_escala(fig: Any) -> tuple[str, float]:
    meta = _meta(fig)
    formato_explicito = meta.get("value_format")
    escala_explicita = meta.get("value_scale")
    if isinstance(formato_explicito, str) and escala_explicita is not None:
        return formato_explicito, float(escala_explicita)
    eixo_y = getattr(fig.layout, "yaxis", None)
    titulo_y = str(getattr(getattr(eixo_y, "title", None), "text", None) or "")
    texto = titulo_y.lower()
    casas = meta.get("decimais", 1)
    numero = "0" + ("." + "0" * casas if casas else "")
    if "p.p." in texto and "%" not in texto:
        return numero + '" p.p."', 1.0
    if "%" in texto or "percent" in texto:
        return numero + "%", 0.01
    if texto == "x":
        return numero + '"x"', 1.0
    return "#,##" + numero, 1.0


def _categoria(valor, diaria: bool) -> str:
    # Só datas e textos ISO têm calendário inequívoco. Um número passado a
    # Timestamp vira nanossegundos desde 1970 e "Jan/24" pode virar dia 24.
    if isinstance(valor, (date, np.datetime64)) or (
        isinstance(valor, str) and re.fullmatch(r"\d{4}-\d{2}(?:-\d{2})?", valor)
    ):
        return pd.Timestamp(valor).strftime("%Y-%m-%d" if diaria else "%Y-%m")
    return str(valor)


def _serie_destacada(traces, ordem, unidade):
    """Só separa uma linha se o recorte realmente comprimir as demais."""
    if len(traces) < 3:
        return None
    for i, trace in enumerate(traces):
        alias = trace.meta.get("series_alias") if isinstance(trace.meta, dict) else None
        if alias not in {"saldo_livre_pf_consignado_privado", "inad_livre_pf_cartao_rotativo", "Pix"}:
            continue
        if alias == "Pix" and unidade != "bi":
            continue
        serie = pd.Series(trace.y).dropna()
        demais = pd.Series([x for outro in traces if outro is not trace for x in outro.y]).dropna()
        if len(serie) < 2 or demais.empty or serie.min() < 0:
            continue
        pico = demais.abs().max()
        # Séries em patamares separados ou uma série que cresce uma ordem de grandeza.
        if pico > 0 and (serie.min() > 3 * pico or serie.max() > 10 * pico):
            return ordem[i]
    return None


def _tipo_grafico(fig: Any, tipos: set[str]) -> str:
    """Tipo do gráfico exportado, na ordem: o que a figura declara, depois o
    que os traces mostram.

    A dedução por tipo de trace sozinha errava em todo empilhado: o rótulo do
    total era uma série invisível de texto, então a figura chegava aqui como
    "barra + ponto" e caía no ramo de linhas. Hoje o total é anotação, e a
    figura ainda pode declarar o tipo explicitamente.
    """
    declarado = _meta(fig).get("tipo_grafico")
    if isinstance(declarado, str) and declarado:
        return declarado
    if tipos == {"bar"}:
        return "column_stacked"
    return "line"


def figura_para_painel(fig: Any, *, perfil: str | None = None) -> Any:
    """Converte traces Plotly em uma especificação aceita pelo exportador."""
    formato, escala = _formato_e_escala(fig)
    meta = _meta(fig)
    competencias = meta.get("competencias_por_rotulo")
    if meta.get("tipo_grafico") == "bubble":
        return SimpleNamespace(
            tipo_grafico="bubble", titulo=_titulo(fig), subtitulo=meta["subtitulo"],
            fonte=meta["source"],
            bolhas=[(t.name, float(t.x[0]), float(t.y[0]), t.meta["carteira_bi"], t.marker.color)
                    for t in fig.data],
        )
    linhas: list[dict[str, Any]] = []
    ordem: list[str] = []
    ordem_categorias: list[str] = []
    cores: dict[str, str] = {}
    tipos: set[str] = set()
    secundarias: list[str] = []
    taxas = perfil == "taxas"
    formato_data = meta.get("formato_data")
    horizontal = taxas and bool(fig.data) and all(
        getattr(trace, "type", None) == "bar"
        and getattr(trace, "orientation", None) == "h"
        for trace in fig.data
    )
    cores_categorias: dict[str, str] = {}

    traces = [
        trace for trace in fig.data
        if getattr(trace, "x", None) is not None and getattr(trace, "y", None) is not None
    ]
    empilhado = {str(getattr(t, "type", "scatter")) for t in traces} == {"bar"}
    formatos_series = {}
    em_pp = [isinstance(t.meta, dict) and t.meta.get("em_pp", False) for t in traces]
    misto = any(em_pp) and not all(em_pp)
    if misto:
        # Um eixo misto usa a mesma escala visual para 20% e 2 p.p.
        formato, escala = "0.0", 1.0

    for posicao, trace in enumerate(traces):
        meta_trace = trace.meta if isinstance(trace.meta, dict) else {}
        # O nome do trace pode trazer marcação HTML, usada para tingir o item
        # da legenda no navegador. No deck vale o texto limpo.
        nome = str(
            meta_trace.get("rotulo_limpo")
            or getattr(trace, "name", None)
            or f"Série {posicao + 1}"
        )
        if nome in ordem:
            nome = f"{nome} ({posicao + 1})"
        ordem.append(nome)
        if misto:
            formatos_series[nome] = FORMATO_PP if em_pp[posicao] else '0.0"%"'
        cores[nome] = _cor_trace(trace, posicao, empilhado=empilhado)
        tipos.add(str(getattr(trace, "type", "scatter")))
        if meta_trace.get("eixo") == "secundario" or (not taxas and
            getattr(trace, "yaxis", None) == "y2"
        ):
            secundarias.append(nome)
        pontos = zip(trace.y, trace.x) if horizontal else zip(trace.x, trace.y)
        for data, valor in pontos:
            numero = pd.to_numeric(valor, errors="coerce")
            if horizontal:
                categoria = str(data)
                cores_categorias[categoria] = cores[nome]
            elif competencias:
                categoria = competencias[data]
            else:
                categoria = _categoria(data, taxas and formato_data == "diaria")
            if categoria not in ordem_categorias:
                ordem_categorias.append(categoria)
            linhas.append({
                "data_base": categoria,
                "serie": "Taxa" if horizontal else nome,
                "valor": None if pd.isna(numero) else float(numero) * escala,
                "denominador": pd.NA,
            })

    tipo_grafico = _tipo_grafico(fig, tipos)
    temporal = not horizontal and bool(ordem_categorias) and all(
        re.fullmatch(r"\d{4}-\d{2}(?:-\d{2})?", item) for item in ordem_categorias
    )
    if temporal:
        ordem_categorias.sort()
    if horizontal:
        tipo_grafico = "bar_horizontal"
        ordem = ["Taxa"]
        categorias_eixo = getattr(fig.layout.yaxis, "categoryarray", None)
        if categorias_eixo is not None:
            ordenadas = [str(item) for item in categorias_eixo if str(item) in ordem_categorias]
            ordem_categorias = ordenadas + [item for item in ordem_categorias if item not in ordenadas]
    if tipo_grafico == "column_line" and not secundarias:
        tipo_grafico = "line"
    if tipo_grafico == "line" and not taxas and not secundarias and not any(em_pp):
        destacada = _serie_destacada(traces, ordem, fig.layout.yaxis.title.text)
        if destacada:
            secundarias.append(destacada)

    series = pd.DataFrame(linhas)
    if temporal and not taxas and not competencias and not meta.get("preservar_lacunas"):
        # Limite da publicação de cada painel. Meses vazios entre dois dados
        # continuam na planilha e interrompem a linha.
        validas = series.loc[series.valor.notna(), "data_base"]
        if not validas.empty:
            inicio, fim = validas.min(), validas.max()
            ordem_categorias = [c for c in ordem_categorias if inicio <= c <= fim]
    formato_primario = meta.get("formato_primario") or formato
    if temporal and tipo_grafico == "line" and formato in ("#,##0.0", "0.0%"):
        # Com o Pix à direita, a régua de boletos, TED e cheques vai de 0 a
        # 0,40 bi. Uma casa faz 0,35 e 0,40 aparecerem como 0,4 no PowerPoint.
        if secundarias and formato_primario == "#,##0.0":
            esquerda = series.loc[~series.serie.isin(secundarias), "valor"].dropna()
            if 0 < esquerda.abs().max() < 1:
                formato_primario = "#,##0.00"
        # Uma série pequena, como cheques em bilhões, pode terminar em 0,006.
        # Evita publicar 0,0 para um saldo diferente de zero.
        for nome, valor in series.groupby("serie").valor.last().dropna().items():
            exibido = abs(valor) * (100 if formato == "0.0%" else 1)
            if 0 < exibido < 0.05:
                formatos_series[nome] = formato.replace(".0", ".000" if exibido < 0.01 else ".00")

    fonte = str(
        meta.get("source") or "fonte: Banco Central do Brasil · BCData/SGS"
    )
    titulo_y = getattr(getattr(fig.layout, "yaxis", None), "title", None)
    subtitulo = meta.get("subtitulo") or getattr(titulo_y, "text", None) or "Série mensal"
    if tipo_grafico == "column_line":
        subtitulo = (
            f"{meta.get('titulo_eixo_primario', subtitulo)} · "
            f"{meta.get('titulo_eixo_secundario', 'eixo direito')} à direita"
        )
    elif secundarias:
        unidade_direita = meta.get("titulo_eixo_secundario")
        direita = ", ".join(secundarias)
        if unidade_direita and unidade_direita != subtitulo:
            direita += f" ({unidade_direita})"
        subtitulo = f"{subtitulo} · {direita} à direita"
    return SimpleNamespace(
        titulo=_titulo(fig),
        subtitulo=str(subtitulo),
        fonte=fonte,
        produto=_titulo(fig),
        series=series,
        ordem_series=ordem,
        ordem_categorias=ordem_categorias,
        cores=cores or {"Série": ITAU_MID_GRAY},
        tracejadas=[],
        metrica="sgs",
        carteira_final_rs_mil=0.0,
        formato_numero=str(formato_primario),
        formatos_series=formatos_series,
        formato_secundario=str(meta.get("formato_secundario") or formato),
        series_secundarias=secundarias,
        tipo_grafico=tipo_grafico,
        rotular_todos_pontos=bool(meta.get("label_all_points", False)),
        estilo_taxas=taxas,
        preservar_lacunas=temporal or taxas or bool(meta.get("preservar_lacunas")),
        mostrar_fonte_compacta=bool(meta.get("source_footer")) or meta.get("source_provider") == "Olinda/MercadoImobiliario",
        formato_data=formato_data,
        meses_nativos=temporal and not taxas and formato_data != "trimestral",
        escala_pptx=tuple(limite * escala for limite in meta["escala_pptx"]) if "escala_pptx" in meta else None,
        cores_categorias=cores_categorias,
        inverter_categorias=horizontal and fig.layout.yaxis.autorange == "reversed",
    )


def _paineis_taxas(fig: Any) -> list[Any]:
    """Separa facetas declaradas pelo caller, sem tratá-las como eixos duplos."""
    if not _meta(fig).get("separar_paineis"):
        return [figura_para_painel(fig, perfil="taxas")]
    grupos: dict[tuple[str, str], list[Any]] = {}
    for trace in fig.data:
        chave = (getattr(trace, "xaxis", None) or "x", getattr(trace, "yaxis", None) or "y")
        grupos.setdefault(chave, []).append(trace)
    paineis = []
    eixos = [getattr(fig.layout, "yaxis" + (eixo_y[1:] if eixo_y != "y" else "")) for _, eixo_y in grupos]
    escala_compartilhada = None
    if any(eixo.matches for eixo in eixos):
        _, escala = _formato_e_escala(fig)
        valores = pd.to_numeric(pd.Series([valor for trace in fig.data for valor in trace.y]), errors="coerce").dropna()
        if not valores.empty:
            escala_compartilhada = escala_de_eixo((valores * escala).tolist())
    for traces in grupos.values():
        meta = dict(_meta(fig))
        nomes = ", ".join(str(trace.name or "Instituição") for trace in traces)
        meta["chart_title"] = f"{_titulo(fig)} · {nomes}"
        separada = go.Figure(data=traces)
        separada.update_layout(meta=meta, yaxis_title=fig.layout.yaxis.title.text)
        painel = figura_para_painel(separada, perfil="taxas")
        painel.escala_pptx = escala_compartilhada
        paineis.append(painel)
    return paineis


def exportar_figuras_pptx(
    figuras: Sequence[Any], *, titulo_deck: str, perfil: str | None = None,
) -> tuple[bytes, dict[str, Any]]:
    """Gera gráficos nativos; ``perfil='taxas'`` habilita datas diárias e facetas.

    Taxas usa uma lâmina por figura e até quatro facetas por lâmina. Metadados
    ``source``, ``subtitulo``, ``formato_data`` e ``separar_paineis`` pertencem
    à figura, permitindo exportar os recortes atuais sem consultar dados.
    """
    if perfil not in {None, "taxas"}:
        raise ValueError(f"perfil de exportação desconhecido: {perfil}")
    if perfil == "taxas":
        paineis, blocos = [], []
        for fig in figuras:
            if not getattr(fig, "data", None):
                continue
            grupo = _paineis_taxas(fig)
            paineis.extend(grupo)
            blocos.extend(min(4, len(grupo) - inicio) for inicio in range(0, len(grupo), 4))
        if not paineis:
            raise ValueError("nenhum gráfico com dados para exportar")
        return exportar_paineis_pptx(paineis, titulo_deck=titulo_deck, blocos_por_slide=blocos)
    paineis = [figura_para_painel(fig) for fig in figuras if getattr(fig, "data", None)]
    if not paineis:
        raise ValueError("nenhum gráfico com dados para exportar")
    # Na Matriz há só uma série. Em Produtos a legenda das bolhas e as
    # linhas por produto dividem a largura e podem usar toda a altura.
    if len(paineis) <= 2 and _meta(figuras[0]).get("competencias_por_rotulo"):
        return exportar_paineis_pptx(paineis, titulo_deck=titulo_deck, blocos_por_slide=[len(paineis)])
    return exportar_paineis_pptx(paineis, titulo_deck=titulo_deck)


def exportar_deck_secoes_pptx(
    secoes: Sequence[tuple[str, tuple[str, str] | None, Sequence[Any]]],
    *,
    titulo_deck: str,
    subtitulo_capa: str = "",
    rodape_capa: str = "",
) -> tuple[bytes, dict[str, Any]]:
    """Deck contínuo de várias abas: a leitura de cada uma e depois os gráficos.

    ``secoes`` chega como ``(titulo, (texto, fontes) | None, figuras)`` na ordem
    em que as abas aparecem na tela.
    """
    convertidas = [
        (
            titulo,
            leitura,
            [figura_para_painel(fig) for fig in figuras if getattr(fig, "data", None)],
        )
        for titulo, leitura, figuras in secoes
    ]
    convertidas = [
        item for item in convertidas
        if item[2] or (item[1] and any(str(texto or "").strip() for texto in item[1]))
    ]
    if not convertidas:
        raise ValueError("nenhum gráfico com dados para exportar")
    return exportar_deck_por_secao(
        convertidas,
        titulo_deck=titulo_deck,
        subtitulo_capa=subtitulo_capa,
        rodape_capa=rodape_capa,
    )
