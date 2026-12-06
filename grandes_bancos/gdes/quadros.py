"""Quadros derivados da base: qualidade de crédito, carteira e guidance (dados prontos para Excel/HTML)."""
from __future__ import annotations

from . import extrair, guidance, mascara
from .periodo import deslocar, eh_trimestre, ordem

ORDEM_GRAFICO = ["bradesco", "itau", "santander", "bb", "cef", "nubank", "btg", "inter", "banrisul", "abc", "pagbank", "basa"]  # mesma ordem das legendas da planilha atual
NOMES = {"santander": "Santander Brasil", "bradesco": "Bradesco", "itau": "Itaú Unibanco", "bb": "Banco do Brasil", "cef": "Caixa",
         "nubank": "Nubank", "btg": "BTG Pactual", "inter": "Inter&Co", "banrisul": "Banrisul", "abc": "ABC Brasil",
         "pagbank": "PagBank", "basa": "Banco da Amazônia"}
CURTO = {"santander": "Santander", "bradesco": "Bradesco", "itau": "Itaú", "bb": "BB", "cef": "Caixa", "nubank": "Nubank", "btg": "BTG",
         "inter": "Inter", "banrisul": "Banrisul", "abc": "ABC",
         "pagbank": "PagBank", "basa": "Basa"}
GRANDES = ["santander", "bradesco", "itau", "bb", "cef"]   # seleção padrão do app; os demais entram com um clique
# Inter, Banrisul, ABC, PagBank e Banco da Amazônia estão em reserva (config/reserva): nomes e cores ficam aqui para a volta.

# Cor de cada banco, fonte única para o site, o painel estático, o Excel e o PowerPoint.
# claro/escuro: linhas, barras e rótulos de dados em cada tema. fundo: cabeçalho de tabela com texto branco;
# fundo_escuro, só quando o fundo some no tema escuro (o azul-marinho do BTG).
# BB: o amarelo da marca não sustenta texto branco, por isso o dourado no fundo. O ouro do BB e o laranja do Itaú não se
# separam por cor para daltônicos: por isso toda linha de gráfico termina com o nome do banco.
# Inter: o laranja da marca se confunde com o do Itaú, por isso o laranja queimado (mais escuro no claro, mais claro no
# escuro). Banrisul: azul-celeste, para não colar no azul da Caixa. ABC: ardósia, fora das cores dos outros.
# PagBank: verde-limão, longe do verde-floresta do Santander. Banco da Amazônia: castanho, porque o verde da marca já
# está tomado.
CORES = {
    "bradesco": {"claro": "#CC092F", "escuro": "#CC092F", "fundo": "#CC092F"},
    "itau": {"claro": "#FF6200", "escuro": "#FF6200", "fundo": "#FF6200"},
    "santander": {"claro": "#2E7D4F", "escuro": "#0f988a", "fundo": "#2E7D4F"},
    "bb": {"claro": "#A87F00", "escuro": "#a39419", "fundo": "#A87F00"},
    "cef": {"claro": "#005CA9", "escuro": "#4f8ae8", "fundo": "#005CA9"},
    "nubank": {"claro": "#8D0DE3", "escuro": "#B266F0", "fundo": "#8D0DE3"},
    "btg": {"claro": "#05132A", "escuro": "#6F8FC8", "fundo": "#05132A", "fundo_escuro": "#3D5A8F"},
    "inter": {"claro": "#C2410C", "escuro": "#F2965C", "fundo": "#C2410C"},
    "banrisul": {"claro": "#0093D0", "escuro": "#39B5EA", "fundo": "#0077A8"},
    "abc": {"claro": "#546E7A", "escuro": "#90A4AE", "fundo": "#546E7A"},
    "pagbank": {"claro": "#5C8A00", "escuro": "#A3D139", "fundo": "#5C8A00"},
    "basa": {"claro": "#8E5A2B", "escuro": "#C99A6B", "fundo": "#8E5A2B"},
}


def cor(banco: str, uso: str = "claro") -> str:
    """'#RRGGBB' do banco para o uso pedido (claro, escuro, fundo ou fundo_escuro, que cai no fundo quando não há)."""
    c = CORES[banco]
    return c.get(uso) or c["fundo"]

QUALIDADE = [
    ("npl90_total", "NPL Acima de 90 Dias — Total (%)", "pct1"),
    ("npl90_pf", "NPL Acima de 90 Dias — Pessoas Físicas (%)", "pct1"),
    ("npl90_mpme", "NPL Acima de 90 Dias — MPME (%)", "pct1"),
    ("npl90_grandes", "NPL Acima de 90 Dias — Grandes Empresas (%)", "pct1"),
    ("npl90_pj", "NPL Acima de 90 Dias — Pessoas Jurídicas (%)", "pct1"),
    ("npl90_agro", "NPL Acima de 90 Dias — Agronegócio (%)", "pct1"),
    ("npl90_imobiliario", "NPL Acima de 90 Dias — Imobiliário (%)", "pct1"),
    ("cobertura_npl90", "Cobertura: Provisão / NPL Acima de 90 Dias (%)", "pct0"),
    ("estagio3_carteira", "Estágio 3 / Carteira, Res. 4.966 (%)", "pct1"),
    ("cobertura_estagio3", "Provisão Estágio 3 / Carteira Estágio 3 (%)", "pct1"),
    ("cc_pb", "Custo de Crédito / Produto Bancário (%)", "pct1"),
    ("roe", "ROE: Lucro Anualizado / PL Final (%)", "pct1"),
]


def series(idx: dict, n: int = 8) -> tuple[list[str], dict]:
    """Últimos n trimestres e, por métrica, {banco: [valor por trimestre]}."""
    todos = sorted({p for b in idx for p in idx[b].get("lucro_liquido", {}) if eh_trimestre(p)}, key=ordem)[-n:]
    out = {}
    for chave, _, _ in QUALIDADE:
        out[chave] = {}
        for b in extrair.bancos():
            if chave in ("cc_pb", "roe"):
                vals = [(-mascara.coluna(idx[b], p)["cc_pb"] if chave == "cc_pb" and mascara.coluna(idx[b], p)["cc_pb"] is not None
                         else mascara.coluna(idx[b], p)[chave] if chave == "roe" else None) for p in todos]
            else:
                vals = [idx[b].get(chave, {}).get(p) for p in todos]
            if any(v is not None for v in vals):
                out[chave][b] = vals
    return todos, out


def tabela_guidance() -> dict:
    """{ano, linhas, bancos: {banco: {chave: {original, atual, revisado_em, nota}}}}"""
    cfg = guidance.config()
    out = {"ano": cfg["ano"], "linhas": cfg["linhas"], "bancos": {}}
    for banco, b in cfg["bancos"].items():
        out["bancos"][banco] = {}
        for chave, m in (b.get("metricas") or {}).items():
            fx = sorted(m["faixas"], key=lambda f: ordem(f["desde"]))
            out["bancos"][banco][chave] = {"original": fx[0], "atual": fx[-1], "nota": m.get("nota"),
                                           "revisado_em": fx[-1]["desde"] if len(fx) > 1 else None}
    return out


def checagens(base, idx: dict) -> dict:
    """Painel de confiança: revisões por banco e conferência do resultado antes de IR calculado x divulgado."""
    revs = extrair.revisoes(base)
    por_banco = {b: sum(1 for r in revs if r["banco"] == b) for b in extrair.bancos()}
    conf = {}
    for b in extrair.bancos():
        ult = mascara.ultimo(idx, b)
        calc = mascara.coluna(idx[b], ult)["resultado_antes_ir"]
        div = idx[b].get("resultado_antes_ir_divulgado", {}).get(ult)
        conf[b] = (calc, div, ult)
    return {"revisoes": por_banco, "resultado": conf, "itens": len({(r.banco, r.item) for r in base})}
