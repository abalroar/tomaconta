"""Séries da tela de pagamentos, prontas para os gráficos de linha do app.

Cada função recebe a base do Olinda (MPV_DadosAbertos) como o cache a guarda e
devolve um quadro largo: índice de datas (último mês do trimestre ou o mês) e
uma coluna por série, já na unidade do gráfico. Nada aqui desenha.

Três cuidados valem para todas:
- zero antes do primeiro dado e depois do último vira lacuna: o Pix não existia
  antes de nov/20 e DOC e TEC acabaram em fev/24, e o BC publica zero nesses
  períodos. Desenhado, o zero parece dado;
- os grupos somam as séries publicadas sem criar valor onde todas faltam;
- a participação divide pelo total das séries do próprio gráfico.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Sequence

import pandas as pd

from utils.spb_meios_pagamento_viz import SPB_INSTRUMENTOS_LABEL, media_ponderada_por_valor

# ---------------------------------------------------------------------------
# Datas
# ---------------------------------------------------------------------------


def data_do_trimestre(valor) -> pd.Timestamp:
    """``20262`` ou ``2026-06-30`` → 1º dia do último mês do trimestre (2026-06-01)."""
    texto = str(valor).strip()
    if len(texto) == 5 and texto.isdigit():
        return pd.Timestamp(year=int(texto[:4]), month=int(texto[4]) * 3, day=1)
    data = pd.Timestamp(texto)
    return pd.Timestamp(year=data.year, month=((data.month - 1) // 3 + 1) * 3, day=1)


def data_do_mes(valor) -> pd.Timestamp:
    """``202610`` → 2026-10-01."""
    texto = str(valor).strip()
    if len(texto) == 6 and texto.isdigit():
        return pd.Timestamp(year=int(texto[:4]), month=int(texto[4:]), day=1)
    data = pd.Timestamp(texto)
    return pd.Timestamp(year=data.year, month=data.month, day=1)


def rotulo_trimestre(data) -> str:
    """2026-06-01 → ``2T26``, como o mercado escreve."""
    data = pd.Timestamp(data)
    return f"{(data.month - 1) // 3 + 1}T{str(data.year)[-2:]}"


# ---------------------------------------------------------------------------
# Limpeza comum
# ---------------------------------------------------------------------------


def sem_zeros_nas_pontas(wide: pd.DataFrame) -> pd.DataFrame:
    """Zero antes do primeiro e depois do último valor positivo vira lacuna."""
    limpo = wide.astype("float64")
    for coluna in limpo.columns:
        serie = limpo[coluna]
        positivos = serie[serie.fillna(0) != 0].index
        if positivos.empty:
            limpo[coluna] = float("nan")
            continue
        fora = (limpo.index < positivos[0]) | (limpo.index > positivos[-1])
        limpo.loc[fora, coluna] = float("nan")
    return limpo.dropna(how="all")


def agrupar_colunas(wide: pd.DataFrame, grupos: Mapping[str, Sequence[str]]) -> pd.DataFrame:
    """Soma as colunas de cada grupo; período sem nenhuma delas fica sem valor."""
    partes = {}
    for nome, membros in grupos.items():
        presentes = [m for m in membros if m in wide.columns]
        if presentes:
            partes[nome] = wide[presentes].sum(axis=1, min_count=1)
    return pd.DataFrame(partes, index=wide.index)


def participacao(wide: pd.DataFrame) -> pd.DataFrame:
    """Fração de cada coluna no total do quadro, período a período."""
    total = wide.sum(axis=1, min_count=1)
    return wide.div(total.where(total != 0), axis=0)


def recortar(wide: pd.DataFrame, inicio, fim) -> pd.DataFrame:
    if wide.empty:
        return wide
    return wide[(wide.index >= pd.Timestamp(inicio)) & (wide.index <= pd.Timestamp(fim))]


def inicio_da_janela(datas: Iterable, janela: str, mensal: bool = False) -> pd.Timestamp:
    """Primeira data da janela nomeada, dentro das datas disponíveis."""
    datas = pd.DatetimeIndex(sorted(set(pd.to_datetime(list(datas)))))
    if datas.empty:
        return pd.Timestamp("1900-01-01")
    fim = datas.max()
    if janela == "Desde 2019":
        alvo = pd.Timestamp("2019-01-01")
    elif janela == "10A":
        alvo = fim - pd.DateOffset(months=120 - (1 if mensal else 3))
    else:  # "Máx."
        return datas.min()
    return datas[min(datas.searchsorted(alvo), len(datas) - 1)]


# ---------------------------------------------------------------------------
# Visão geral: instrumentos de pagamento
# ---------------------------------------------------------------------------

# Ordem fixa: a mesma cor para o mesmo instrumento em todos os gráficos. A posição
# escolhe a cor da paleta do app (laranja, preto, laranja escuro, cinza escuro, cinza):
# TED, DOC e TEC disputa o topo com o Pix no valor e fica no cinza escuro, longe do laranja.
GRUPOS_INSTRUMENTO: dict[str, tuple[str, ...]] = {
    "Pix": ("Pix",),
    "Cartões": ("Cartão de Crédito", "Cartão de Débito", "Cartão Pré-Pago"),
    "Cobranças": ("Boleto", "Convênios", "Débito Direto"),
    "TED, DOC e TEC": ("TED", "DOC", "TEC"),
    "Intrabancárias": ("Transferências Intrabancárias",),
    "Saques": ("Saques",),
    "Cheque": ("Cheque",),
}

ROTULO_INSTRUMENTO = {
    "Pix": "Pix", "TED": "TED", "Cartão de Crédito": "Cartão de crédito",
    "Cartão de Débito": "Cartão de débito", "Cartão Pré-Pago": "Cartão pré-pago",
    "Boleto": "Boleto", "Transferências Intrabancárias": "Intrabancárias",
    "Convênios": "Convênios", "Débito Direto": "Débito direto", "Saques": "Saques",
    "Cheque": "Cheque", "DOC": "DOC", "TEC": "TEC",
}
ORDEM_INSTRUMENTO = tuple(ROTULO_INSTRUMENTO.values())
# Sem escolha do usuário, o detalhe por instrumento abre com os seis maiores em quantidade.
PADRAO_INSTRUMENTOS = ("Pix", "Cartão de crédito", "Cartão de débito", "Cartão pré-pago",
                       "Débito direto", "Boleto")


def nucleo_largo(df: pd.DataFrame, mensal: bool) -> dict[str, pd.DataFrame]:
    """Quantidade (bi) e valor (R$ tri) por instrumento, nomes já em português de tela.

    A base publica quantidade em mil transações e valor em R$ milhão; as duas
    divisões por um milhão levam a bilhões e trilhões.
    """
    coluna_periodo = "ano_mes" if mensal else "trimestre"
    if df is None or df.empty or coluna_periodo not in df.columns:
        return {"quantidade": pd.DataFrame(), "valor": pd.DataFrame()}
    datas = df[coluna_periodo].map(data_do_mes if mensal else data_do_trimestre)
    saida = {}
    for prefixo, chave in (("quantidade_", "quantidade"), ("valor_", "valor")):
        colunas = {c: ROTULO_INSTRUMENTO[SPB_INSTRUMENTOS_LABEL[c[len(prefixo):]]]
                   for c in df.columns
                   if c.startswith(prefixo) and c[len(prefixo):] in SPB_INSTRUMENTOS_LABEL}
        largo = df[list(colunas)].rename(columns=colunas).apply(pd.to_numeric, errors="coerce")
        largo.index = pd.DatetimeIndex(datas)
        largo = largo.groupby(level=0).sum(min_count=1).sort_index() / 1e6
        saida[chave] = largo[[c for c in ORDEM_INSTRUMENTO if c in largo.columns]]
    return saida


def nucleo_por_grupo(largo: pd.DataFrame) -> pd.DataFrame:
    grupos = {nome: tuple(ROTULO_INSTRUMENTO[m] for m in membros)
              for nome, membros in GRUPOS_INSTRUMENTO.items()}
    return sem_zeros_nas_pontas(agrupar_colunas(largo, grupos))


# ---------------------------------------------------------------------------
# Cartões
# ---------------------------------------------------------------------------

FUNCOES = ("Crédito", "Débito", "Pré-pago")


def _normalizar_funcao(valor) -> str:
    texto = str(valor).strip()
    return "Pré-pago" if texto.lower().startswith("pré") else texto


def taxa_por_funcao(df: pd.DataFrame, taxa: str, peso: str) -> pd.DataFrame:
    """Taxa média por função do cartão, ponderada pelo valor (ver media_ponderada_por_valor)."""
    if df is None or df.empty or taxa not in df.columns:
        return pd.DataFrame()
    media = media_ponderada_por_valor(df, taxa, peso)
    media["data"] = media["trimestre"].map(data_do_trimestre)
    media["funcao_cartao"] = media["funcao_cartao"].map(_normalizar_funcao)
    largo = media.pivot_table(index="data", columns="funcao_cartao", values=taxa, aggfunc="mean")
    largo.index.name = None
    largo.columns.name = None
    # O Olinda fornece as taxas em pontos percentuais.
    return largo[[f for f in FUNCOES if f in largo.columns]].sort_index().astype("float64") / 100


def cartoes_por_funcao(df: pd.DataFrame, coluna: str, divisor: float) -> pd.DataFrame:
    """Soma de ``coluna`` por função do cartão, dividida por ``divisor``."""
    if df is None or df.empty or coluna not in df.columns:
        return pd.DataFrame()
    base = df.assign(
        data=df["trimestre"].map(data_do_trimestre),
        funcao=df["nome_funcao"].map(_normalizar_funcao),
        _v=pd.to_numeric(df[coluna], errors="coerce").astype("float64"),
    )
    largo = base.pivot_table(index="data", columns="funcao", values="_v", aggfunc="sum") / divisor
    largo.index.name = None
    largo.columns.name = None
    return sem_zeros_nas_pontas(largo[[f for f in FUNCOES if f in largo.columns]].sort_index())


# ---------------------------------------------------------------------------
# Canais de acesso
# ---------------------------------------------------------------------------

GRUPOS_CANAL: dict[str, tuple[str, ...]] = {
    "Celular": ("Telefone Celular",),
    "Internet banking": ("Internet Banking",),
    "Agências": ("Agências",),
    "ATM": ("ATM",),
    "Correspondentes": ("Correspondentes no País",),
    "Outros": ("Centrais de Atendimento", "Posto de Atendimento Cooperativo"),
}

# Recortes de produto do seletor. "Transações financeiras" deixa de fora consulta de
# saldo e as não financeiras, que não movimentam dinheiro.
PRODUTOS_CANAL: dict[str, tuple[str, ...] | None] = {
    "Transações financeiras": None,
    "Pix": ("Pix",),
    "Boletos e convênios": ("Boletos e Convênios",),
    "Transferências": ("Ordem de Transferência de Crédito",),
    "Saque": ("Saque", "Saques via Pix"),
}
NAO_FINANCEIRAS = ("Consulta Saldo/Extrato", "Outras não Financeiras")


def canais_por_grupo(df: pd.DataFrame, produto: str, medida: str) -> pd.DataFrame:
    """Quantidade (bi) ou valor (R$ tri) por grupo de canal, no recorte de produto."""
    if df is None or df.empty:
        return pd.DataFrame()
    filtro = PRODUTOS_CANAL[produto]
    base = df[~df["produto"].isin(NAO_FINANCEIRAS)] if filtro is None else df[df["produto"].isin(filtro)]
    coluna, divisor = ("qtd_transacoes", 1e9) if medida == "quantidade" else ("valor_transacoes", 1e12)
    base = base.assign(data=base["trimestre"].map(data_do_trimestre),
                       _v=pd.to_numeric(base[coluna], errors="coerce").astype("float64"))
    largo = base.pivot_table(index="data", columns="canal_acesso", values="_v", aggfunc="sum")
    largo.index.name = None
    return sem_zeros_nas_pontas(agrupar_colunas(largo / divisor, GRUPOS_CANAL))


GRUPOS_OPERACAO: dict[str, tuple[str, ...]] = {
    "Crédito relacionamento": ("Crédito direto/Relacionamento bancário",),
    "Crédito direto outros": ("Crédito direto/Outros", "Crédito direto/Transferências do Governo"),
    "Entre clientes": ("Transferências de clientes (book transfer)",),
    "Débito direto": ("Débito direto", "Débito direto/Relacionamento bancário"),
    "Boletos e arrecadações": ("Boletos", "Arrecadações governamentais", "Arrecadações não governamentais"),
    "Cheques": ("Cheques intrabancários",),
}
# Série que vai ao eixo da direita no gráfico de quantidade: uma ordem de grandeza
# acima das outras desde 2022.
OPERACAO_EIXO_DIREITO = "Crédito relacionamento"
# Entre o 4T21 e o 1T22 a série salta de 0,7 bi para 3,6 bi de transações num
# trimestre: mudança de captação na fonte, não movimento econômico.
QUEBRA_OPERACOES = pd.Timestamp("2022-03-01")


def operacoes_intrabancarias(df: pd.DataFrame, medida: str) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame()
    coluna, divisor = ("qtd_transacoes", 1e9) if medida == "quantidade" else ("valor_transacoes", 1e12)
    base = df.dropna(subset=["operacao"]).assign(
        data=df["trimestre"].map(data_do_trimestre),
        _v=pd.to_numeric(df[coluna], errors="coerce").astype("float64"),
    )
    largo = base.pivot_table(index="data", columns="operacao", values="_v", aggfunc="sum")
    largo.index.name = None
    return sem_zeros_nas_pontas(agrupar_colunas(largo / divisor, GRUPOS_OPERACAO))
