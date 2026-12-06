"""Estágios da Res. CMN 4.966 no balancete 4060 (conglomerado prudencial).

As contas 3.3.1 classificam por estágio todos os instrumentos sujeitos à perda esperada:
crédito, aplicações interfinanceiras, títulos de dívida, outros ativos financeiros e
exposições fora do balanço (garantias prestadas e compromissos não canceláveis). Por isso
o índice consistente divide os problemáticos pelo total classificado (3.3.1), e não pela
carteira de crédito, que tem outro escopo.

- 3311 Estágio 1, 3312 Estágio 2, 3313 Estágio 3 (metodologia completa);
- 3314 não problemáticos e 3315 problemáticos (metodologia simplificada, art. 50, usada por S4 e S5);
- 3310 = soma das cinco (conferido em todas as linhas publicadas).

O arquivo público vai até o 4º nível, então não separa crédito de títulos dentro de cada estágio.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ARQUIVO = Path(__file__).resolve().parents[1] / "data" / "bundled" / "bloprudencial" / "dados.parquet"
CONTAS = {
    "3310000003": "total", "3311000002": "e1", "3312000001": "e2", "3313000000": "e3",
    "3314000009": "simpl_nao_problematicos", "3315000008": "simpl_problematicos",
}

# Conferência com o Pilar 3 (tabela CR1, coluna "a": exposições problemáticas), mesmo perímetro
# prudencial, em 30/06/2026, única data-base com todos os comparadores. R$ milhões.
CONFERENCIA_CR1_JUN26 = (
    ("Banco do Brasil", 117_264, 109_880), ("Bradesco", 85_999, 80_719), ("Santander", 51_638, 54_821),
    ("Nubank", 23_781, 24_049), ("BTG Pactual", 16_389, 15_090), ("Votorantim (BV)", 9_438, 8_280),
    ("Volkswagen", 4_143, 4_143), ("ABC Brasil", 1_650, 1_538), ("Agibank", 1_368, 1_378),
    ("Banco GM", 398, 367), ("Toyota", 143, 56),
)


def carregar(caminho: Path | None = None) -> pd.DataFrame:
    """Uma linha por conglomerado × mês, com as seis contas em colunas."""
    bruto = pd.read_parquet(caminho or ARQUIVO, columns=["DATA_BASE", "DOCUMENTO", "NOME_CONGL", "CONTA", "SALDO"],
                            filters=[("CONTA", "in", list(CONTAS))])
    # Em jun e dez o semestral (4066) repete o mensal (4060): fica o 4060, e o 4066 só onde ele faltar.
    bruto = (bruto.sort_values("DOCUMENTO")
             .drop_duplicates(["NOME_CONGL", "DATA_BASE", "CONTA"], keep="first"))
    quadro = (bruto.assign(conta=bruto.CONTA.map(CONTAS))
              .pivot_table(index=["NOME_CONGL", "DATA_BASE"], columns="conta", values="SALDO", aggfunc="sum")
              .reindex(columns=list(CONTAS.values())).fillna(0.0).reset_index())
    quadro = quadro[quadro.total > 0].rename(columns={"NOME_CONGL": "conglomerado", "DATA_BASE": "mes"})
    return derivar(quadro)


def derivar(quadro: pd.DataFrame) -> pd.DataFrame:
    saida = quadro.copy()
    completa = saida[["e1", "e2", "e3"]].sum(axis=1)
    simplificada = saida[["simpl_nao_problematicos", "simpl_problematicos"]].sum(axis=1)
    saida["metodologia"] = "Completa"
    saida.loc[(completa == 0) & (simplificada > 0), "metodologia"] = "Simplificada"
    saida.loc[(completa > 0) & (simplificada > 0), "metodologia"] = "Mista"
    saida["problematicos"] = saida.e3 + saida.simpl_problematicos
    saida["indice_problematicos"] = saida.problematicos / saida.total
    # Estágio 2 só existe na metodologia completa: o índice usa a parcela completa como base.
    saida["indice_e2"] = (saida.e2 / completa).where(completa > 0)
    return saida


def posicao(quadro: pd.DataFrame, mes: str) -> pd.DataFrame:
    """Posição no mês, com a variação em 12 meses do índice de problemáticos (p.p.)."""
    atual = quadro[quadro.mes == mes].set_index("conglomerado")
    anterior_mes = f"{int(mes[:4]) - 1}{mes[4:]}"
    anterior = quadro[quadro.mes == anterior_mes].set_index("conglomerado")["indice_problematicos"]
    atual = atual.assign(var_12m=atual.indice_problematicos - anterior.reindex(atual.index))
    return atual.sort_values("total", ascending=False)


def resumo(posicao_mes: pd.DataFrame) -> dict:
    total = posicao_mes.total.sum()
    return {
        "conglomerados": len(posicao_mes), "total": total,
        "problematicos": posicao_mes.problematicos.sum(),
        "indice": posicao_mes.problematicos.sum() / total if total else None,
        "simplificada": int((posicao_mes.metodologia == "Simplificada").sum()),
        "mista": int((posicao_mes.metodologia == "Mista").sum()),
    }
