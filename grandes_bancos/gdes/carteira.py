"""Máscara de carteira de crédito: as mesmas linhas para todos os bancos (as da planilha manual).

Cada banco preenche os itens 'cm_*' na receita do seu YAML; aqui entram só as somas comuns.
"""
from __future__ import annotations

from . import mascara
from .periodo import deslocar

# (chave, rótulo, estilo, formato)
LINHAS = [
    ("cm_pf", "Pessoas Físicas", "forte", "bi1"),
    ("cm_cartao", "Cartão de Crédito", "recuo", "bi1"),
    ("cm_pessoal", "Crédito Pessoal", "recuo", "bi1"),
    ("cm_veiculos", "Veículos", "recuo", "bi1"),
    ("cm_consignado", "Consignado", "recuo", "bi1"),
    ("cm_imobiliario", "Crédito imobiliário", "recuo", "bi1"),
    ("cm_rural", "Crédito Rural", "recuo", "bi1"),
    ("cm_pf_outros", "Repasses BNDES e Outro", "recuo", "bi1"),
    ("cm_mpme", "Micro/Pequenas e Médias Emp.", "", "bi1"),
    ("cm_pf_pme", "Pessoas Físicas + PME", "forte", "bi1"),
    ("cm_grandes", "Grandes Empresas", "", "bi1"),
    ("cm_op_credito", "Operações de Crédito", "recuo", "bi1"),
    ("cm_gdes", "Gdes Empresas", "recuo2", "bi1"),
    ("cm_avais", "Avais e Fianças", "recuo2", "bi1"),
    ("cm_titulos", "Títulos Privados", "recuo", "bi1"),
    ("cm_outros", "Outros", "recuo", "bi1"),
    ("cm_total_brasil", "Carteira de Crédito Total (Brasil)", "forte", "bi1"),
    ("cm_exterior", "América Latina (Ex Brasil)", "", "bi1"),
    ("cm_total", "Carteira Crédito Total (Consol.)", "forte", "bi1"),
    (None, "", "sep", ""),
    ("pct_pf", "% PF", "it", "pct1"),
    ("pct_mpme", "% MPME", "it", "pct1"),
    ("pct_grandes", "% Grandes", "it", "pct1"),
    ("pct_exterior", "% Externo", "it", "pct1"),
    (None, "", "sep", ""),
    ("estagio3_carteira", "Estágio 3 / Carteira 4.966", "", "pct1"),
    ("cobertura_estagio3", "Provisão Estágio 3 / Estágio 3", "", "pct1"),
]
_BRUTOS = ["cm_pf", "cm_cartao", "cm_pessoal", "cm_veiculos", "cm_consignado", "cm_imobiliario", "cm_rural", "cm_pf_outros",
           "cm_mpme", "cm_gdes", "cm_avais", "cm_titulos", "cm_tvm_garantias", "cm_outros", "cm_exterior", "cm_reportado",
           "estagio3_carteira", "cobertura_estagio3"]


def coluna(itens: dict, periodo: str) -> dict:
    """Uma coluna da máscara de carteira (R$ bi). Linha sem divulgação fica None."""
    c = {k: itens.get(k, {}).get(periodo) for k in _BRUTOS}
    z = lambda v: v or 0.0
    for k in ("cm_pf_pme", "cm_op_credito", "cm_grandes", "cm_total_brasil", "cm_total", "dif_reportado",
              "pct_pf", "pct_mpme", "pct_grandes", "pct_exterior"):
        c[k] = None
    c["cm_total"] = c["cm_reportado"]
    if c["cm_pf"] is None:
        return c
    c["cm_pf_pme"] = c["cm_pf"] + z(c["cm_mpme"])
    if "cm_tvm_garantias" in itens:
        # O RI divulga o agregado mesmo em trimestres sem a abertura de avais.
        c["cm_grandes"] = mascara._soma(c["cm_gdes"], c["cm_tvm_garantias"])
        c["cm_op_credito"] = mascara._soma(c["cm_gdes"], c["cm_avais"])
    elif c["cm_gdes"] is not None:
        c["cm_op_credito"] = c["cm_gdes"] + z(c["cm_avais"])
        c["cm_grandes"] = c["cm_op_credito"] + z(c["cm_titulos"])
    if "cm_tvm_garantias" not in itens or c["cm_grandes"] is not None:
        c["cm_total_brasil"] = c["cm_pf_pme"] + z(c["cm_grandes"]) + z(c["cm_outros"])
        c["cm_total"] = c["cm_total_brasil"] + z(c["cm_exterior"])
        if c["cm_reportado"] is not None:
            c["dif_reportado"] = c["cm_total"] - c["cm_reportado"]
    t = c["cm_total"]
    if not t:
        return c
    c["pct_pf"], c["pct_mpme"] = c["cm_pf"] / t, (c["cm_mpme"] / t if c["cm_mpme"] is not None else None)
    c["pct_grandes"] = c["cm_grandes"] / t if c["cm_grandes"] is not None else None
    c["pct_exterior"] = c["cm_exterior"] / t if c["cm_exterior"] is not None else None
    return c


def trimestres(idx: dict, banco: str) -> list[str]:
    return mascara.trimestres(idx, banco, "cm_pf")


def resumo(idx: dict, bancos: list[str]) -> dict:
    """Como a aba 'Máscara' da planilha de carteira: por banco, último tri, anterior, um ano antes, YoY e QoQ."""
    out = {}
    for b in bancos:
        ts = trimestres(idx, b)
        if not ts:
            continue
        u = ts[-1]
        ps = [u, deslocar(u, -1), deslocar(u, -4)]
        cols = [coluna(idx[b], p) for p in ps]
        var = lambda a, d: None if a is None or not d else a / d - 1
        linhas = {}
        for chave, *_ in LINHAS:
            if chave:
                v = [c.get(chave) for c in cols]
                linhas[chave] = v + [var(v[0], v[2]), var(v[0], v[1])]
        out[b] = {"periodos": ps, "linhas": linhas, "dif": cols[0]["dif_reportado"]}
    return out


def por_banco(idx: dict, banco: str) -> tuple[list[str], dict]:
    """Como a aba de cada banco: todos os trimestres, do mais novo para o mais antigo."""
    ts = trimestres(idx, banco)[::-1]
    cols = {p: coluna(idx[banco], p) for p in ts}
    return ts, cols
