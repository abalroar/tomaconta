"""Cálculos da tela Crédito por Porte (S1–S5), no desenho do IBBA Financials Hub.

Toda métrica é recalculada sobre a soma do recorte, nunca como média de
percentuais: inadimplência = carteira inadimplida arrastada ÷ carteira ativa,
ativo problemático = ativo problemático ÷ carteira ativa. Valores em R$
correntes.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

import pandas as pd

SEGMENTOS = ("S1", "S2", "S3", "S4", "S5")

Grupos = List[Tuple[str, List[str]]]

AGRUPAMENTOS_PRONTOS: Dict[str, Grupos] = {
    "S1–S5 separados": [(seg, [seg]) for seg in SEGMENTOS],
    "S1 vs demais": [("S1", ["S1"]), ("Demais", ["S2", "S3", "S4", "S5"])],
    "S1+S2 vs S3+S4+S5": [("S1+S2", ["S1", "S2"]), ("S3+S4+S5", ["S3", "S4", "S5"])],
}

TOMADORES = {"Todos": ("PF", "PJ"), "Pessoa física": ("PF",), "Pessoa jurídica": ("PJ",)}

PRODUTOS_PF = (
    "Cartão de crédito",
    "Empréstimo com consignação em folha",
    "Empréstimo sem consignação em folha",
    "Veículos",
    "Habitacional",
    "Rural e agroindustrial",
    "Outros créditos",
)
PRODUTOS_PJ = (
    "Habitacional",
    "Rural e agroindustrial",
    "Capital de giro",
    "Cheque especial e conta garantida",
    "Comércio exterior",
    "Financiamento de infraestrutura/desenvolvimento/projeto e outros créditos",
    "Investimento",
    "Operações com recebíveis",
    "Outros créditos",
)
ROTULO_PRODUTO = {
    "Empréstimo com consignação em folha": "Consignado",
    "Empréstimo sem consignação em folha": "Pessoal sem consignação",
    "Rural e agroindustrial": "Rural e agro",
    "Cheque especial e conta garantida": "Cheque especial e conta garantida",
    "Financiamento de infraestrutura/desenvolvimento/projeto e outros créditos": "Infraestrutura e projetos",
    "Operações com recebíveis": "Recebíveis",
}

FAIXAS_PF = (
    "Sem rendimento",
    "Até 1 salário mínimo",
    "Mais de 1 a 2 salários mínimos",
    "Mais de 2 a 3 salários mínimos",
    "Mais de 3 a 5 salários mínimos",
    "Mais de 5 a 10 salários mínimos",
    "Mais de 10 a 20 salários mínimos",
    "Acima de 20 salários mínimos",
    "Indisponível",
)
PORTES_PJ = ("Micro", "Pequeno", "Médio", "Grande", "Indisponível")
ROTULO_FAIXA = {
    "Sem rendimento": "Sem rendimento",
    "Até 1 salário mínimo": "Até 1 SM",
    "Mais de 1 a 2 salários mínimos": "1–2 SM",
    "Mais de 2 a 3 salários mínimos": "2–3 SM",
    "Mais de 3 a 5 salários mínimos": "3–5 SM",
    "Mais de 5 a 10 salários mínimos": "5–10 SM",
    "Mais de 10 a 20 salários mínimos": "10–20 SM",
    "Acima de 20 salários mínimos": "Acima de 20 SM",
}

DIMENSOES = {"Grupos prudenciais": "sr", "Produto": "modalidade", "Faixa de renda ou porte": "porte"}

METRICAS = {
    "carteira": "Carteira",
    "inadimplencia": "Inadimplência (%)",
    "ativo_problematico": "Ativo problemático (%)",
    "adicao_mes": "Adição no mês (R$)",
    "adicao_12m": "Adição em 12 meses (R$)",
    "crescimento_aa": "Crescimento a/a (%)",
    "participacao": "Participação (%)",
}


def rotulo_produto(nome: str) -> str:
    return ROTULO_PRODUTO.get(nome, nome)


def rotulo_faixa(nome: str) -> str:
    return ROTULO_FAIXA.get(nome, nome)


def preparar(dados: pd.DataFrame) -> pd.DataFrame:
    """Converte ``data_base`` em data (primeiro dia do mês)."""
    quadro = dados.copy()
    quadro["mes"] = pd.to_datetime(quadro["data_base"].astype(str) + "-01")
    return quadro


def meses_completos(dados: pd.DataFrame) -> pd.DatetimeIndex:
    """Calendário mensal contínuo; meses ausentes na fonte viram lacuna."""
    if dados.empty:
        return pd.DatetimeIndex([])
    return pd.date_range(dados["mes"].min(), dados["mes"].max(), freq="MS")


def filtrar_escopo(
    dados: pd.DataFrame,
    *,
    tomador: str = "Todos",
    produtos: Optional[Iterable[str]] = None,
    portes: Optional[Iterable[str]] = None,
    segmentos: Optional[Iterable[str]] = None,
) -> pd.DataFrame:
    """Recorte de tomador, produto, faixa/porte e segmentos. Vazio = todos."""
    mascara = dados["cliente"].isin(TOMADORES[tomador])
    produtos = list(produtos or [])
    portes = list(portes or [])
    if produtos:
        mascara &= dados["modalidade"].isin(produtos)
    if portes:
        mascara &= dados["porte"].isin(portes)
    if segmentos is not None:
        mascara &= dados["sr"].isin(list(segmentos))
    return dados[mascara]


def segmentos_dos_grupos(grupos: Grupos) -> List[str]:
    return [seg for seg in SEGMENTOS if any(seg in membros for _, membros in grupos)]


def _somas(dados: pd.DataFrame, chave: Optional[str], calendario: pd.DatetimeIndex) -> Dict[str, pd.DataFrame]:
    colunas = ["carteira_ativa", "carteira_inadimplida_arrastada", "ativo_problematico"]
    if chave is None:
        base = dados.groupby("mes")[colunas].sum(min_count=1)
        return {coluna: base[[coluna]].rename(columns={coluna: "Total"}).reindex(calendario) for coluna in colunas}
    base = dados.groupby(["mes", chave])[colunas].sum(min_count=1)
    return {coluna: base[coluna].unstack(chave).reindex(calendario) for coluna in colunas}


def metricas_de_somas(carteira: pd.DataFrame, inad: pd.DataFrame, ativo: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    """Todas as métricas a partir das três somas, no calendário contínuo."""
    total = carteira.sum(axis=1, min_count=1)
    denominador = carteira.where(carteira > 0)
    return {
        "carteira": carteira,
        "inadimplencia": inad.div(denominador) * 100,
        "ativo_problematico": ativo.div(denominador) * 100,
        "adicao_mes": carteira.diff(1),
        "adicao_12m": carteira.diff(12),
        "crescimento_aa": (carteira.div(denominador.shift(12)) - 1) * 100,
        "participacao": carteira.div(total.where(total > 0), axis=0) * 100,
    }


def series_por_grupo(dados: pd.DataFrame, grupos: Grupos) -> Dict[str, pd.DataFrame]:
    """Uma coluna por grupo prudencial; um segmento pode estar em mais de um grupo."""
    calendario = meses_completos(dados)
    por_segmento = _somas(dados, "sr", calendario)
    somas = {}
    for coluna, quadro in por_segmento.items():
        somas[coluna] = pd.DataFrame({
            nome: quadro.reindex(columns=membros).sum(axis=1, min_count=1)
            for nome, membros in grupos
        }, index=calendario)
    return metricas_de_somas(
        somas["carteira_ativa"], somas["carteira_inadimplida_arrastada"], somas["ativo_problematico"],
    )


def series_por_dimensao(dados: pd.DataFrame, dimensao: str, grupos: Grupos) -> Dict[str, pd.DataFrame]:
    """Séries do Explorar: grupos prudenciais, produto ou faixa/porte."""
    if DIMENSOES[dimensao] == "sr":
        return series_por_grupo(dados, grupos)
    chave = DIMENSOES[dimensao]
    somas = _somas(dados, chave, meses_completos(dados))
    ordem = (
        [p for p in (*PRODUTOS_PF, *PRODUTOS_PJ) if p in somas["carteira_ativa"].columns]
        if chave == "modalidade"
        else [p for p in (*FAIXAS_PF, *PORTES_PJ) if p in somas["carteira_ativa"].columns]
    )
    ordem = list(dict.fromkeys(ordem))
    rotulo = rotulo_produto if chave == "modalidade" else rotulo_faixa
    somas = {k: v.reindex(columns=ordem).rename(columns=rotulo) for k, v in somas.items()}
    return metricas_de_somas(
        somas["carteira_ativa"], somas["carteira_inadimplida_arrastada"], somas["ativo_problematico"],
    )


def series_total(dados: pd.DataFrame) -> Dict[str, pd.DataFrame]:
    somas = _somas(dados, None, meses_completos(dados))
    return metricas_de_somas(
        somas["carteira_ativa"], somas["carteira_inadimplida_arrastada"], somas["ativo_problematico"],
    )


def recortar_periodo(series: Mapping[str, pd.DataFrame], inicio, fim) -> Dict[str, pd.DataFrame]:
    return {nome: quadro.loc[pd.Timestamp(inicio):pd.Timestamp(fim)] for nome, quadro in series.items()}


def ultimo_mes_valido(quadro: pd.DataFrame) -> Optional[pd.Timestamp]:
    validos = quadro.dropna(how="all")
    return validos.index.max() if not validos.empty else None


def destaques_por_produto(dados: pd.DataFrame, mes: pd.Timestamp, n: int = 4) -> Dict[str, pd.Series]:
    """Os três rankings de "Destaques do mês", por produto no recorte."""
    series = series_por_dimensao(dados, "Produto", [])
    if mes not in series["carteira"].index:
        return {"crescimento_aa": pd.Series(dtype=float), "piora_inadimplencia": pd.Series(dtype=float),
                "adicao_12m": pd.Series(dtype=float)}
    piora = series["inadimplencia"] - series["inadimplencia"].shift(12)
    return {
        "crescimento_aa": series["crescimento_aa"].loc[mes].dropna().sort_values(ascending=False).head(n),
        "piora_inadimplencia": piora.loc[mes].dropna().sort_values(ascending=False).head(n),
        "adicao_12m": series["adicao_12m"].loc[mes].dropna().sort_values(ascending=False).head(n),
    }


def leitura_por_serie(series: Mapping[str, pd.DataFrame], mes: pd.Timestamp) -> pd.DataFrame:
    """Tabela "Última leitura por série" no mês final do período."""
    linhas = {}
    for chave in ("carteira", "participacao", "inadimplencia", "ativo_problematico",
                  "adicao_mes", "adicao_12m", "crescimento_aa"):
        quadro = series[chave]
        linhas[METRICAS[chave]] = quadro.loc[mes] if mes in quadro.index else pd.Series(dtype=float)
    tabela = pd.DataFrame(linhas)
    tabela.index.name = "Série"
    return tabela


def posicao_mensal(series: Mapping[str, pd.DataFrame], mes: pd.Timestamp) -> pd.DataFrame:
    """Foto em R$ bi, % e p.p. As referências são meses de calendário, inclusive fora da janela exibida."""
    leitura = leitura_por_serie(series, mes)
    carteira = leitura[METRICAS["carteira"]]
    mes_anterior = mes - pd.DateOffset(months=1)
    base = series["carteira"].reindex([mes_anterior]).iloc[0]
    npl = series["inadimplencia"]
    return pd.DataFrame({
        "Carteira (R$ bi)": carteira / 1e9,
        "Carteira mês (%)": (carteira.div(base.where(base > 0)) - 1) * 100,
        "Carteira 12m (%)": leitura[METRICAS["crescimento_aa"]],
        "Inadimplência (%)": leitura[METRICAS["inadimplencia"]],
        "Inad. mês (p.p.)": npl.reindex([mes]).iloc[0] - npl.reindex([mes_anterior]).iloc[0],
        "Inad. 12m (p.p.)": npl.reindex([mes]).iloc[0] - npl.reindex([mes - pd.DateOffset(months=12)]).iloc[0],
        "Participação (%)": leitura[METRICAS["participacao"]],
        "Ativo problemático (%)": leitura[METRICAS["ativo_problematico"]],
        "Adição no mês (R$ bi)": leitura[METRICAS["adicao_mes"]] / 1e9,
        "Adição em 12 meses (R$ bi)": leitura[METRICAS["adicao_12m"]] / 1e9,
    }).rename_axis("Série")


def matriz(
    dados: pd.DataFrame,
    *,
    cliente: str,
    metrica: str,
    mes: pd.Timestamp,
) -> pd.DataFrame:
    """Produto × faixa de renda (PF) ou porte (PJ), com linha e coluna Total."""
    recorte = dados[dados["cliente"] == cliente]
    produtos = PRODUTOS_PF if cliente == "PF" else PRODUTOS_PJ
    colunas = FAIXAS_PF if cliente == "PF" else PORTES_PJ
    mes_base = mes - pd.DateOffset(months=12)

    def somas(quadro: pd.DataFrame, data) -> pd.DataFrame:
        return quadro[quadro["mes"] == data]

    atual = somas(recorte, mes)
    anterior = somas(recorte, mes_base)
    resultado = pd.DataFrame(index=[*produtos, "Total"], columns=[*colunas, "Total"], dtype=float)
    for produto in resultado.index:
        for coluna in resultado.columns:
            filtro_atual = atual
            filtro_anterior = anterior
            if produto != "Total":
                filtro_atual = filtro_atual[filtro_atual["modalidade"] == produto]
                filtro_anterior = filtro_anterior[filtro_anterior["modalidade"] == produto]
            if coluna != "Total":
                filtro_atual = filtro_atual[filtro_atual["porte"] == coluna]
                filtro_anterior = filtro_anterior[filtro_anterior["porte"] == coluna]
            resultado.loc[produto, coluna] = _valor_celula(filtro_atual, filtro_anterior, metrica)
    resultado.index = [rotulo_produto(p) for p in resultado.index]
    resultado.columns = [rotulo_faixa(c) for c in resultado.columns]
    return resultado


def _valor_celula(atual: pd.DataFrame, anterior: pd.DataFrame, metrica: str) -> float:
    carteira = atual["carteira_ativa"].sum(min_count=1)
    if metrica == "carteira":
        return carteira
    if pd.isna(carteira) or carteira < 0:
        return float("nan")
    if metrica == "inadimplencia":
        return atual["carteira_inadimplida_arrastada"].sum(min_count=1) / carteira * 100 if carteira else float("nan")
    if metrica == "ativo_problematico":
        return atual["ativo_problematico"].sum(min_count=1) / carteira * 100 if carteira else float("nan")
    if metrica == "crescimento_aa":
        base = anterior["carteira_ativa"].sum()
        return (carteira / base - 1) * 100 if base > 0 else float("nan")
    raise ValueError(f"Métrica sem matriz: {metrica}")


def historico_celula(dados: pd.DataFrame, *, cliente: str, produto: Optional[str],
                     faixa: Optional[str]) -> Dict[str, pd.DataFrame]:
    """Série completa de uma célula da matriz (``None`` = Total)."""
    recorte = dados[dados["cliente"] == cliente]
    if produto:
        recorte = recorte[recorte["modalidade"] == produto]
    if faixa:
        recorte = recorte[recorte["porte"] == faixa]
    return series_total(recorte)


def para_planilha(series: Mapping[str, pd.DataFrame], chaves: Sequence[str]) -> Dict[str, pd.DataFrame]:
    """Períodos nas colunas e séries nas linhas, uma aba por métrica."""
    abas = {}
    for chave in chaves:
        quadro = series[chave].copy()
        quadro.index = quadro.index.strftime("%m/%Y")
        abas[nome_de_aba(METRICAS[chave])] = quadro.T
    return abas


def nome_de_aba(nome: str) -> str:
    """Nome válido de aba do Excel: sem []:*?/\\ e com até 31 caracteres."""
    for caractere in "[]:*?/\\":
        nome = nome.replace(caractere, "-")
    return nome[:31]
