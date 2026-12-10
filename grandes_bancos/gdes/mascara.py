"""Máscara de resultado: mesmas linhas e mesmas contas para todos os bancos, a partir da base longa."""
from __future__ import annotations

from collections import defaultdict

from .periodo import eh_trimestre, ordem

FLUXOS = ["margem_financeira", "servicos_outras_seguros", "custo_credito", "custo_operacional", "lucro_liquido",
          "resultado_antes_ir_divulgado", "margem_clientes", "margem_mercado",
          "pb_divulgado", "mo_divulgada"]   # para quem não abre a receita em MF e serviços (BTG: receita por área, já líquida de PDD)
ESTOQUES = ["ativo_total", "carteira_ampliada", "pl", "cet1", "basileia", "funcionarios", "agencias"]

# (chave, rótulo, formato, estilo)  formato: bi0 = R$ bi sem casa (apresentado em R$ bi), bi1, pct1, x1, int
LINHAS = [
    ("ativo_total", "Ativo Total", "bi0", ""),
    ("carteira_ampliada", "Carteira Crédito Ampliada", "bi0", ""),
    ("pl", "PL", "bi0", ""),
    ("roe", "ROE", "pct1", ""),
    (None, "", "", "sep"),
    ("produto_bancario", "Produto Bancário", "bi1", "forte"),
    ("margem_financeira", "Margem Financeira", "bi1", "recuo"),
    ("mf_pb", "Margem Financeira (%)", "pct0", "recuo2"),
    ("servicos_outras_seguros", "Serviços + Outras + Seguros", "bi1", "recuo"),
    ("serv_pb", "Serviços + Outras + Seguros (%)", "pct0", "recuo2"),
    ("custo_credito", "Custo Crédito", "bi1", ""),
    ("margem_operacional", "Margem Operacional", "bi1", ""),
    ("custo_operacional", "Custo Operacional", "bi1", ""),
    ("resultado_antes_ir", "Resultado Gerencial Antes de IR", "bi1", ""),
    ("lucro_liquido", "Lucro Líquido Gerencial", "bi1", ""),
    (None, "", "", "sep"),
    ("mf_carteira", "Margem Fin. / Carteira Crédito", "pct1", ""),
    ("pb_carteira", "PB / Carteira Crédito", "pct1", ""),
    ("cc_carteira", "Custo Crédito / Carteira Crédito", "pct1", ""),
    ("mo_carteira", "Margem Operacional / Carteira Crédito", "pct1", ""),
    (None, "", "", "sep"),
    ("cc_mf", "Custo Crédito / Margem Fin.", "pct1", ""),
    ("cc_pb", "Custo Crédito / PB", "pct1", ""),
    ("co_pb", "Custo Operacional / PB", "pct1", ""),
    (None, "", "", "sep"),
    ("cet1", "CET1", "pct1", ""),
    ("basileia", "Basileia", "pct1", ""),
    ("ativo_pl", "Ativo Total / PL (x)", "x1", ""),
    ("credito_pl", "Crédito / PL (x)", "x1", ""),
    ("funcionarios", "Funcionários", "int", ""),
    ("agencias", "Agências Físicas (Brasil)", "int", ""),
]


def _div(a, b):
    return None if a is None or b in (None, 0) else a / b


def _soma(*xs):
    return None if any(x is None for x in xs) else sum(xs)


def coluna(itens: dict, periodo: str) -> dict:
    """Uma coluna da máscara. periodo = '2T26' (fluxos anualizados x4 nos índices) ou 'FY2025'."""
    if periodo.startswith("FY"):
        ano = periodo[-2:]
        tris = [f"{q}T{ano}" for q in (1, 2, 3, 4)]
        g = lambda k: (_soma(*[itens.get(k, {}).get(t) for t in tris]) if k in FLUXOS else itens.get(k, {}).get(tris[-1]))
        anual = 1
    else:
        g = lambda k: itens.get(k, {}).get(periodo)
        anual = 4
    c = {k: g(k) for k in FLUXOS + ESTOQUES}
    c["produto_bancario"] = _soma(c["margem_financeira"], c["servicos_outras_seguros"])
    if c["produto_bancario"] is None:
        c["produto_bancario"] = c["pb_divulgado"]
    c["margem_operacional"] = _soma(c["produto_bancario"], c["custo_credito"])
    if c["margem_operacional"] is None:
        c["margem_operacional"] = c["mo_divulgada"]
    c["resultado_antes_ir"] = _soma(c["margem_operacional"], c["custo_operacional"])
    pb, cart, pl = c["produto_bancario"], c["carteira_ampliada"], c["pl"]
    an = lambda v: None if v is None else v * anual
    c["roe"] = _div(an(c["lucro_liquido"]), pl)
    c["mf_pb"], c["serv_pb"] = _div(c["margem_financeira"], pb), _div(c["servicos_outras_seguros"], pb)
    c["mf_carteira"], c["pb_carteira"] = _div(an(c["margem_financeira"]), cart), _div(an(pb), cart)
    c["cc_carteira"], c["mo_carteira"] = _div(an(c["custo_credito"]), cart), _div(an(c["margem_operacional"]), cart)
    c["cc_mf"], c["cc_pb"] = _div(c["custo_credito"], c["margem_financeira"]), _div(c["custo_credito"], pb)
    c["co_pb"] = _div(c["custo_operacional"], pb)
    c["ativo_pl"], c["credito_pl"] = _div(c["ativo_total"], pl), _div(cart, pl)
    return c


def trimestres(idx: dict, banco: str, item: str = "lucro_liquido") -> list[str]:
    return sorted((p for p in idx[banco].get(item, {}) if eh_trimestre(p)), key=ordem)


def colunas_padrao(idx: dict) -> list[str]:
    """Últimos 3 trimestres já divulgados pela maioria dos bancos + último ano fechado (como no print:
    2T26 1T26 4T25 FY2025). Quem ainda não divulgou o trimestre mais novo (a Caixa sai semanas depois) fica com '–'."""
    cont: dict = defaultdict(int)
    for b in idx:
        for t in trimestres(idx, b):
            cont[t] += 1
    comuns = {t for t, n in cont.items() if n > len(idx) / 2}
    ult = sorted(comuns, key=ordem)[-3:][::-1]
    anos = sorted({p[2:] for p in comuns if p.startswith("4T")})
    return ult + ([f"FY20{anos[-1]}"] if anos else [])


def ultimo(idx: dict, banco: str) -> str | None:
    """Último trimestre divulgado pelo banco."""
    t = trimestres(idx, banco)
    return t[-1] if t else None


def montar(base, colunas: list[str], modo: str = "revisada") -> dict:
    """{banco: {coluna: {linha: valor}}}.
    modo 'revisada': tudo com os números da planilha mais recente (trimestres antigos reapresentados).
    modo 'original': cada trimestre como foi divulgado na época (o que estava na planilha manual)."""
    from . import extrair

    cache: dict = {}

    def vis(safra):
        if safra not in cache:
            cache[safra] = extrair.visao(base, safra)
        return cache[safra]

    out: dict = {}
    for banco in extrair.bancos():
        # safras do acervo (arquivos antigos do painel de crédito) não contam: o modo original começa no `inicio`
        sfs = sorted({r.safra for r in base if r.banco == banco and eh_trimestre(r.safra) and not extrair.historica(r.safra)},
                     key=ordem)
        primeira = sfs[0] if sfs else None   # pela base, não por data/cache/grandes_bancos/raw: o app roda sem os arquivos brutos
        for c in colunas:
            if modo == "revisada":
                safra = None
            else:
                safra = f"4T{c[-2:]}" if c.startswith("FY") else c
                if primeira and ordem(safra) < ordem(primeira):
                    safra = primeira
            col = coluna(vis(safra).get(banco, {}), c)
            if safra is not None:  # o que a safra da época não trazia, completa com a mais recente
                atual = coluna(vis(None).get(banco, {}), c)
                col = {k: (atual.get(k) if v is None else v) for k, v in col.items()}
            out.setdefault(banco, {})[c] = col
    return out


def fmt(v, formato: str) -> str:
    if v is None:
        return "–"
    br = lambda s: s.replace(",", "§").replace(".", ",").replace("§", ".").replace("-", "−")   # sinal de menos tipográfico
    if formato == "bi0":
        return br(f"{v:,.0f}")
    if formato == "bi1":
        return br(f"{v:,.1f}")
    if formato == "pct1":
        return br(f"{v * 100:.1f}") + "%"
    if formato == "pct0":
        return br(f"{v * 100:.0f}") + "%"
    if formato == "x1":
        return br(f"{v:.1f}")
    if formato == "int":
        return br(f"{v:,.0f}")
    return str(v)
