"""Vistas: o conteúdo de cada página do app, descrito uma vez só (tabela + até quatro gráficos).

A mesma descrição alimenta três saídas: a página (HTML e Altair), o Excel e o PowerPoint (exportar.py).
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from functools import lru_cache

from . import carteira, extrair, mascara, quadros, setorial
from .periodo import deslocar, eh_trimestre, ordem


@dataclass
class Cel:
    v: float | str | None
    f: str = "bi1"            # bi0 bi1 pct1 pct0 x1 int | var (variação com sinal) | txt
    html: str | None = None   # versão rica só para a página (ex.: guidance riscado)


@dataclass
class Linha:
    rotulo: str
    cels: list[Cel] = field(default_factory=list)
    estilo: str = ""          # "", forte, recuo, recuo2, pct, mix, grp (rótulo de bloco), sep


@dataclass
class Tab:
    canto: str                             # texto do canto superior esquerdo (unidade)
    colunas: list[str]                     # rótulo de cada coluna de dado
    linhas: list[Linha]
    grupos: list[tuple[str, int]] = field(default_factory=list)   # (nome do banco, nº de colunas); vazio = sem grupos
    vazio: str = "–"
    alinhar_grupos: str = "esq"            # "dir" quando cada grupo tem uma coluna só
    bancos: list[str | None] = field(default_factory=list)   # chave do banco de cada grupo (ou de cada coluna, se não há grupos)


@dataclass
class Graf:
    titulo: str                            # com unidade entre parênteses: "ROE (%)"
    categorias: list[str]                  # trimestres
    series: list[tuple[str, list]]         # (chave do banco, valores)
    formato: str = "pct1"


@dataclass
class Vista:
    chave: str                             # nome curto, usado no arquivo exportado
    titulo: str                            # título da página: "Resultado Gerencial (R$ bi) – 3T26"
    tabela: Tab | None = None
    graficos: list[Graf] = field(default_factory=list)
    nota: str = ""
    linhas_por_slide: int = 0              # tabela mais longa que isto vira mais de um slide; 0 = sempre um só


# ---------------------------------------------------------------- indicadores disponíveis
# (chave, rótulo, formato, unidade, sinal)
RENTABILIDADE = [
    ("lucro_liquido", "Lucro líquido gerencial", "bi1", "R$ bi", 1),
    ("roe", "ROE", "pct1", "%", 1),
    ("produto_bancario", "Produto bancário", "bi1", "R$ bi", 1),
    ("margem_financeira", "Margem financeira", "bi1", "R$ bi", 1),
    ("servicos_outras_seguros", "Serviços + Outras + Seguros", "bi1", "R$ bi", 1),
    ("resultado_antes_ir", "Resultado antes de IR", "bi1", "R$ bi", 1),
    ("co_pb", "Custo operacional / PB", "pct1", "%", -1),
    ("pb_carteira", "Produto bancário / carteira, anualizado", "pct1", "%", 1),
]
CAPITAL = [
    ("cet1", "CET1", "pct1", "%", 1),
    ("basileia", "Basileia", "pct1", "%", 1),
    ("ativo_pl", "Ativo total / PL", "x1", "x", 1),
    ("credito_pl", "Carteira / PL", "x1", "x", 1),
]
INADIMPLENCIA = [
    ("npl90_total", "Total", "pct1", "%", 1),
    ("npl90_pf", "Pessoas físicas", "pct1", "%", 1),
    ("npl90_mpme", "MPME", "pct1", "%", 1),
    ("npl90_grandes", "Grandes empresas", "pct1", "%", 1),
    ("npl90_pj", "Pessoas jurídicas", "pct1", "%", 1),
    ("npl90_agro", "Agronegócio", "pct1", "%", 1),
    ("npl90_imobiliario", "Imobiliário", "pct1", "%", 1),
]
COBERTURA = [
    ("cobertura_npl90", "Provisão / NPL acima de 90 dias", "pct0", "%", 1),
    ("estagio3_carteira", "Estágio 3 / carteira", "pct1", "%", 1),
    ("cobertura_estagio3", "Provisão do estágio 3 / carteira em estágio 3", "pct1", "%", 1),
]
CUSTO = [
    ("cc_pb", "Custo de crédito / produto bancário", "pct1", "%", -1),
    ("cc_carteira", "Custo de crédito / carteira, anualizado", "pct1", "%", -1),
    ("cc_mf", "Custo de crédito / margem financeira", "pct1", "%", -1),
]
CARTEIRA = [
    ("cm_total", "Carteira total", "bi0", "R$ bi", 1),
    ("cm_pf", "Pessoas físicas", "bi0", "R$ bi", 1),
    ("cm_mpme", "Micro, pequenas e médias", "bi0", "R$ bi", 1),
    ("cm_grandes", "Grandes empresas", "bi0", "R$ bi", 1),
    ("cm_imobiliario", "Crédito imobiliário", "bi0", "R$ bi", 1),
    ("cm_consignado", "Consignado", "bi0", "R$ bi", 1),
    ("cm_cartao", "Cartão de crédito", "bi0", "R$ bi", 1),
    ("cm_veiculos", "Veículos", "bi0", "R$ bi", 1),
]
_MES = {"1": "mar", "2": "jun", "3": "set", "4": "dez"}


def texto(c: Cel, vazio: str = "") -> str:
    """Valor da célula como aparece na página (formato brasileiro)."""
    if c is None or c.v is None or c.v == "":
        return vazio if c is None or c.v is None else ""
    if c.f == "txt":
        return str(c.v)
    if c.f == "var":
        return ("+" if c.v >= 0 else "−") + mascara.fmt(abs(c.v), "pct1")
    return mascara.fmt(c.v, c.f)


def n_barras(n_graficos: int) -> int:
    """Trimestres num gráfico de barras com rótulo em toda barra: 4 quando o gráfico tem a largura toda, 3 na grade de quatro."""
    return 4 if n_graficos <= 2 else 3


def data_base(tri: str) -> str:
    return f"{_MES[tri[0]]}/{tri[2:]}"


class Dados:
    """Acesso único aos números: máscara, carteira ou item bruto, por banco e trimestre."""

    def __init__(self, base):
        self.base = base
        self.idx = extrair.visao(base)
        self.bancos = extrair.bancos()
        self.padrao = mascara.colunas_padrao(self.idx)
        self.ult = self.padrao[0]
        conta: dict[str, int] = {}
        for b in self.idx:
            for p in self.idx[b].get("lucro_liquido", {}):
                if eh_trimestre(p):
                    conta[p] = conta.get(p, 0) + 1
        # trimestres que pelo menos metade dos bancos tem: o histórico longo do BTG (desde 2011) e do Nubank não estica os eixos
        self.tris = sorted((p for p, n in conta.items() if n >= len(self.idx) / 2), key=ordem)
        self._m: dict = {}
        self._c: dict = {}

    def ultimo(self, b: str) -> str:
        return mascara.ultimo(self.idx, b)

    def valor(self, b: str, p: str, chave: str, sinal: int = 1):
        if chave.startswith("cm_"):
            k = (b, p)
            if k not in self._c:
                self._c[k] = carteira.coluna(self.idx[b], p)
            v = self._c[k].get(chave)
        else:
            k = (b, p)
            if k not in self._m:
                self._m[k] = mascara.coluna(self.idx[b], p)
            v = self._m[k].get(chave)
            if v is None and chave not in self._m[k]:
                v = self.idx[b].get(chave, {}).get(p)
        return None if v is None else sinal * v

    def com(self, bancos: list[str]) -> "Dados":
        """Os mesmos números, só com os bancos escolhidos no app (na ordem de sempre)."""
        d = copy.copy(self)
        d.bancos = [b for b in self.bancos if b in bancos] or list(self.bancos)
        return d

    def serie(self, chave: str, sinal: int = 1, n: int = 8) -> tuple[list[str], list[tuple[str, list]]]:
        tris = self.tris[-n:]
        out = []
        for b in quadros.ORDEM_GRAFICO:
            if b in self.idx and b in self.bancos:
                vals = [self.valor(b, p, chave, sinal) for p in tris]
                if any(v is not None for v in vals):
                    out.append((b, vals))
        return tris, out

    def defasados(self) -> str:
        """Quem ainda não divulgou o trimestre mais novo e, para quem não segue o padrão dos grandes bancos, o que muda."""
        return ("".join(f" {quadros.NOMES[b]} divulgou até o {self.ultimo(b)}." for b in self.bancos if self.ultimo(b) != self.ult)
                + "".join(" " + NOTAS_BANCO[b] for b in self.bancos if b in NOTAS_BANCO))


# ---------------------------------------------------------------- vistas
def visao_geral(d: Dados) -> Vista:
    """Página de entrada: os números que abrem qualquer conversa, um banco por coluna."""
    def col(b):
        u = d.ultimo(b)
        return u, deslocar(u, -1), deslocar(u, -4)

    def linha(rotulo, f, fn, estilo=""):
        return Linha(rotulo, [Cel(fn(b, *col(b)), f) for b in d.bancos], estilo)

    var = lambda a, c: None if a is None or not c else a / c - 1
    linhas = [
        linha("Lucro Líquido (R$ bi)", "bi1", lambda b, u, a, y: d.valor(b, u, "lucro_liquido"), "forte"),
        linha("Variação no Trimestre", "var", lambda b, u, a, y: var(d.valor(b, u, "lucro_liquido"), d.valor(b, a, "lucro_liquido")), "pct"),
        linha("ROE", "pct1", lambda b, u, a, y: d.valor(b, u, "roe")),
        linha("Produto Bancário (R$ bi)", "bi1", lambda b, u, a, y: d.valor(b, u, "produto_bancario")),
        linha("Custo de Crédito / PB", "pct1", lambda b, u, a, y: d.valor(b, u, "cc_pb", -1)),
        linha("Custo Operacional / PB", "pct1", lambda b, u, a, y: d.valor(b, u, "co_pb", -1)),
        Linha("", estilo="sep"),
        linha("Carteira de Crédito (R$ bi)", "bi0", lambda b, u, a, y: d.valor(b, u, "carteira_ampliada"), "forte"),
        linha("Variação em 12 Meses", "var", lambda b, u, a, y: var(d.valor(b, u, "carteira_ampliada"), d.valor(b, y, "carteira_ampliada")), "pct"),
        linha("NPL Acima de 90 Dias", "pct1", lambda b, u, a, y: d.valor(b, u, "npl90_total")),
        linha("Provisão / NPL Acima de 90 Dias", "pct0", lambda b, u, a, y: d.valor(b, u, "cobertura_npl90")),
        linha("Estágio 3 / Carteira", "pct1", lambda b, u, a, y: d.valor(b, u, "estagio3_carteira")),
        Linha("", estilo="sep"),
        linha("CET1", "pct1", lambda b, u, a, y: d.valor(b, u, "cet1")),
        linha("Basileia", "pct1", lambda b, u, a, y: d.valor(b, u, "basileia")),
    ]
    cols = [quadros.NOMES[b] + ("" if d.ultimo(b) == d.ult else f" ({d.ultimo(b)})") for b in d.bancos]
    tris, lucro = d.serie("lucro_liquido")
    _, roe = d.serie("roe")
    _, cart = d.serie("carteira_ampliada")
    _, npl = d.serie("npl90_total")
    return Vista("visao-geral", f"Principais indicadores – {d.ult}", Tab("", cols, linhas, bancos=list(d.bancos)),
                 [Graf("Lucro líquido gerencial (R$ bi)", tris, lucro, "bi1"), Graf("ROE (%)", tris, roe, "pct1"),
                  Graf("Carteira de crédito (R$ bi)", tris, cart, "bi0"), Graf("NPL acima de 90 dias (%)", tris, npl, "pct1")],
                 "Fonte: séries históricas e relatórios de resultado dos sites de RI de cada banco. ROE: lucro do trimestre × 4 ÷ PL final. "
                 "Custos sobre o produto bancário (PB) do trimestre." + d.defasados())


def resultado(d: Dados, colunas: list[str], modo: str = "revisada") -> Vista:
    dados = mascara.montar(d.base, colunas, modo)
    linhas = []
    for chave, rotulo, formato, estilo in mascara.LINHAS:
        if chave is None:
            linhas.append(Linha("", estilo="sep"))
            continue
        linhas.append(Linha(rotulo, [Cel(dados[b][c].get(chave), formato) for b in d.bancos for c in colunas],
                            "pct" if estilo == "recuo2" else estilo))
    visao = "" if modo == "revisada" else ", como divulgado na época"
    return Vista("resultado", f"Resultado gerencial (R$ bi) – {colunas[0]}{visao}",
                 Tab("R$ bi", [c for _ in d.bancos for c in colunas], linhas, [(quadros.NOMES[b], len(colunas)) for b in d.bancos],
                     bancos=list(d.bancos), vazio="N/D"),
                 nota="Fonte: séries históricas e relatórios de resultado dos sites de RI. ROE: lucro do trimestre × 4 ÷ PL final; no ano, lucro ÷ PL. "
                      "Índices sobre carteira anualizam o fluxo do trimestre. FY soma os quatro trimestres e usa os saldos de dezembro. Caixa: "
                      "carteira classificada (critério Bacen); Serviços + Outras traz só serviços e tarifas; custo operacional por diferença até "
                      "o resultado operacional divulgado." + d.defasados())


def indicadores(d: Dados, chave: str, titulo: str, catalogo: list, escolhidos: list[str], nota: str, prefixo: str = "") -> Vista:
    """Um a quatro indicadores ao longo dos trimestres: um gráfico por indicador e uma tabela com um bloco por indicador."""
    grafs, linhas, tris = [], [], d.tris[-8:]
    for ch, rotulo, formato, unidade, sinal in catalogo:
        if ch not in escolhidos:
            continue
        tris, ser = d.serie(ch, sinal)
        if not ser:
            continue
        nome = f"{prefixo}{rotulo}" if prefixo else rotulo
        grafs.append(Graf(f"{nome} ({unidade})", tris, ser, formato))
        linhas.append(Linha(f"{nome} ({unidade})", estilo="grp"))
        for b in d.bancos:
            vals = dict(ser).get(b)
            if vals:
                linhas.append(Linha(quadros.NOMES[b], [Cel(v, formato) for v in vals], "recuo"))
    return Vista(chave, f"{titulo} – {tris[0]} a {tris[-1]}", Tab("", tris, linhas), grafs[:4], nota + d.defasados())


def carteira_comparativo(d: Dados) -> Vista:
    res = carteira.resumo(d.idx, d.bancos)
    bs = [b for b in d.bancos if b in res]
    linhas = []
    for chave, rotulo, estilo, formato in _linhas_carteira():
        if chave is None:
            linhas.append(Linha("", estilo="sep"))
            continue
        cels = []
        for b in bs:
            v = res[b]["linhas"][chave]
            cels += [Cel(v[0], formato), Cel(v[3], "var") if formato == "bi1" else Cel("", "txt"), Cel(v[4], "var") if formato == "bi1" else Cel("", "txt")]
        linhas.append(Linha(rotulo, cels, "mix" if estilo == "it" else estilo))
    bases = sorted({res[b]["periodos"][0] for b in bs}, key=ordem)
    quando = data_base(bases[-1]) + "".join(f" ({quadros.NOMES[b]}: {data_base(res[b]['periodos'][0])})" for b in bs if res[b]["periodos"][0] != bases[-1])
    return Vista("carteira", f"Carteira de crédito (R$ bi) – {quando}",
                 Tab("R$ bi", [c for b in bs for c in (res[b]["periodos"][0], "YoY", "QoQ")], linhas, [(quadros.NOMES[b], 3) for b in bs], vazio="N/D",
                     bancos=bs),
                 nota=NOTA_CARTEIRA + "".join(" " + NOTAS_BANCO[b] for b in bs if b in NOTAS_BANCO))


def carteira_banco(d: Dados, banco: str) -> Vista:
    ts, cols = carteira.por_banco(d.idx, banco)
    ts = ts[:8]
    linhas = []
    for chave, rotulo, estilo, formato in _linhas_carteira():
        linhas.append(Linha("", estilo="sep") if chave is None else
                      Linha(rotulo, [Cel(cols[t].get(chave), formato) for t in ts], "mix" if estilo == "it" else estilo))
    return Vista(f"carteira-{banco}", f"Carteira de crédito, {quadros.NOMES[banco]} (R$ bi) – {ts[-1]} a {ts[0]}",
                 Tab("R$ bi", ts, linhas, vazio="N/D"), nota=NOTA_CARTEIRA + (" " + NOTAS_BANCO[banco] if banco in NOTAS_BANCO else ""))


NOTA_SETOR = ("Fonte: IF.data (Banco Central), Relatório 12: crédito a pessoas jurídicas pela atividade econômica do tomador. Não inclui "
              "pessoas físicas, avais, fianças e títulos privados, por isso difere da carteira ampliada dos bancos. Outros setores reúne "
              "serviços como saúde, telecomunicações e atividades financeiras, que o relatório não separa.")
PERIMETROS = {setorial.PRUDENCIAL: "Conglomerado prudencial", setorial.FINANCEIRO: "Conglomerado financeiro"}
_ROTULOS_SETOR = [(k, r, "recuo") for k, _, r in setorial.SETORES] + [
    (k, r, "forte" if k == "total" else "recuo") for k, _, r in setorial.TOTAIS]


def _pp(dif: float) -> str:
    """Diferença entre dois percentuais, em pontos percentuais: 0,012 → '+1,2 p.p.'."""
    n = round(dif * 100, 1)
    return f"{'+' if n > 0 else '−' if n < 0 else ''}{abs(n):.1f} p.p.".replace(".", ",", 1)


def setor_comparativo(d: Dados, s: setorial.Setor) -> Vista:
    """Quem empresta para quem: saldo, peso na carteira PJ e variação em um ano, por setor e banco; embaixo, os vencidos."""
    per = setorial.PRUDENCIAL
    tri = s.trimestres(per)[-1]
    antes = deslocar(tri, -4)
    bs = [b for b in d.bancos if s.saldo(per, b, tri, "total") is not None]
    linhas = []
    for k, rotulo, estilo in _ROTULOS_SETOR:
        cels = []
        for b in bs:
            v, a = s.saldo(per, b, tri, k), s.saldo(per, b, antes, k)
            cels += [Cel(v, "bi1"), Cel(mascara._div(v, s.saldo(per, b, tri, "total")), "pct1"),
                     Cel(None if v is None or not a or a < .5 else v / a - 1, "var")]
        if any(c.v and c.v >= .05 for c in cels[::3]):
            linhas.append(Linha(rotulo, cels, estilo))
    linhas += [Linha("", estilo="sep"), Linha("Vencidos há 15 dias ou mais (% da carteira do setor)", estilo="grp")]
    for k, _, rotulo in setorial.SETORES:
        cels = []
        for b in bs:
            v, a = s.vencido(per, b, tri, k), s.vencido(per, b, antes, k)
            cels += [Cel(v, "pct1"), Cel("", "txt"), Cel(None if v is None or a is None else _pp(v - a), "txt")]
        linhas.append(Linha(rotulo, cels, "recuo"))
    return Vista("carteira-setor", f"Carteira PJ por setor econômico (R$ bi) – {data_base(tri)}",
                 Tab("R$ bi", [c for _ in bs for c in (tri, "% PJ", "YoY")], linhas, [(quadros.NOMES[b], 3) for b in bs], vazio="N/D", bancos=bs),
                 nota=NOTA_SETOR + " Conglomerado prudencial. YoY: variação do saldo e, nos vencidos, diferença em p.p. A do saldo não aparece quando a base é menor que R$ 500 milhões.",
                 linhas_por_slide=16)


def setor_banco(d: Dados, s: setorial.Setor, banco: str, per: str = setorial.PRUDENCIAL, n: int = 8) -> Vista:
    """Um banco no tempo, dentro de um perímetro só. No financeiro, um ponto por ano, no mesmo trimestre do
    último dado, para comparar com o prudencial sem efeito sazonal."""
    tris = s.trimestres(per, banco)
    mesmo = s.trimestres(setorial.PRUDENCIAL)[-1][:2]
    tris = (tris[-n:] if per == setorial.PRUDENCIAL else [t for t in tris if t.startswith(mesmo)])[::-1]
    linhas = [Linha(r, [Cel(s.saldo(per, banco, t, k), "bi1") for t in tris], estilo) for k, r, estilo in _ROTULOS_SETOR]
    linhas = [l for l in linhas if any(c.v and c.v >= .05 for c in l.cels)]
    linhas += [Linha("", estilo="sep"), Linha("Participação na carteira PJ", estilo="grp")]
    linhas += [Linha(r, [Cel(mascara._div(s.saldo(per, banco, t, k), s.saldo(per, banco, t, "total")), "pct1") for t in tris], "recuo")
               for k, _, r in setorial.SETORES]
    linhas += [Linha("", estilo="sep"), Linha("Vencidos há 15 dias ou mais (% da carteira do setor)", estilo="grp")]
    linhas += [Linha(r, [Cel(s.vencido(per, banco, t, k), "pct1") for t in tris], "recuo") for k, _, r in setorial.SETORES]
    faixa = f"{tris[-1]} a {tris[0]}" if tris else "sem dados"
    return Vista(f"carteira-setor-{banco}-{per}", f"Carteira PJ por setor, {quadros.NOMES[banco]} (R$ bi) – {faixa}",
                 Tab("R$ bi", tris, linhas, vazio="N/D"),
                 nota=NOTA_SETOR + f" {PERIMETROS[per]}. O relatório passou do conglomerado financeiro para o prudencial no 1T25. Nos cinco maiores, "
                 "3T24 e 1T25 ficam próximos; em BTG e Nubank a mudança pesa mais. O 4T24 é atípico: traz saldo alto sem setor (R$ 272 bi no "
                 "Itaú) e não serve de base de comparação.",
                 linhas_por_slide=18)


# Índices que entram no quadro de revisões; os demais são contas sobre linhas que já aparecem nele.
_INDICES_REVISADOS = {"roe", "cc_pb", "co_pb", "cet1", "basileia"}


def _revisao(formato: str, orig, atual, seguinte) -> tuple | None:
    """(diferença, crescimento sobre o revisado, crescimento sobre a primeira versão, tamanho) ou None se a mudança é pequena."""
    if orig is None or atual is None:
        return None
    if formato.startswith("pct"):
        dif = atual - orig
        return (Cel(_pp(dif), "txt"), Cel(None, "var"), Cel(None, "var"), abs(dif) * 10) if abs(dif) >= .001 else None
    if not orig or abs(atual / orig - 1) < .01 or abs(atual - orig) < .05:
        return None
    cresc = lambda antes: Cel(None if seguinte is None or not antes else seguinte / antes - 1, "var")
    return Cel(atual / orig - 1, "var"), cresc(atual), cresc(orig), abs(atual / orig - 1)


def revisoes(d: Dados) -> Vista:
    """Onde o banco republicou o passado: primeira versão, valor atual e o crescimento em um ano com cada uma."""
    catalogo = [(k, r, f, mascara) for k, r, f, _ in mascara.LINHAS if k and f != "int" and (f[:2] == "bi" or k in _INDICES_REVISADOS)] + \
               [(k, r, f, carteira) for k, r, _, f in carteira.LINHAS if k and k.startswith("cm_")]
    safras = sorted({r.safra for r in d.base}, key=ordem)
    epocas = {s: extrair.visao(d.base, s) for s in safras if ordem(s) >= ordem(d.tris[0])}
    linhas = []
    for b in d.bancos:
        do_banco = []
        for p in d.tris[::-1]:
            versoes = [{m: m.coluna(e.get(b, {}), p) for m in (mascara, carteira)} for s, e in epocas.items() if ordem(s) >= ordem(p)]
            atual = {m: m.coluna(d.idx[b], p) for m in (mascara, carteira)}
            um_ano = {m: m.coluna(d.idx[b], deslocar(p, 4)) for m in (mascara, carteira)}
            achados, vistos = [], set()
            for k, rotulo, f, m in catalogo:
                orig, a = next((v[m].get(k) for v in versoes if v[m].get(k) is not None), None), atual[m].get(k)
                x = _revisao(f, orig, a, um_ano[m].get(k))
                if x and (par := (round(orig, 3), round(a, 3))) not in vistos:   # total e parte iguais aparecem uma vez só
                    vistos.add(par)
                    achados.append((x[-1], Linha(f"{rotulo.replace('Gdes', 'Grandes')}, {p}", [Cel(orig, f), Cel(a, f), *x[:3]], "recuo")))
            do_banco += [l for _, l in sorted(achados, key=lambda x: -x[0])]
        if do_banco:
            linhas += [Linha(quadros.NOMES[b], estilo="grp"), *do_banco]
    return Vista("revisoes", f"Números republicados pelos bancos – {d.tris[0]} a {d.ult}",
                 Tab("R$ bi ou %", ["Primeira versão", "Revisado", "Diferença", "Cresc. em 1 ano", "Com a 1ª versão"],
                     linhas or [Linha("Nenhuma revisão relevante nos bancos escolhidos")]),
                 nota="Primeira versão é o número mais antigo que a base tem do trimestre. Para parte de 2025, ele já vem do arquivo do 4T25. "
                      "Entram mudanças de 1% ou mais nos valores e de 0,1 p.p. ou mais nos índices. Cresc. em 1 ano vai do trimestre da linha "
                      "ao mesmo trimestre do ano seguinte, com o número revisado; é o crescimento coerente. A última coluna mostra a distorção "
                      "de partir da primeira versão.",
                 linhas_por_slide=18)


def guidance(d: Dados) -> Vista:
    g = quadros.tabela_guidance()
    bs = [b for b in ("itau", "bradesco", "bb") if b in g["bancos"]]
    faixa = lambda f, un: " a ".join(f"{x:.1f}".replace(".", ",").replace(",0", "").replace("-", "−") + ("%" if un == "pct" else "") for x in (f["min"], f["max"]))
    linhas = []
    for l in g["linhas"]:
        cels = []
        for b in bs:
            m = g["bancos"][b].get(l["chave"])
            if not m:
                cels.append(Cel(None, "txt"))
            elif m["revisado_em"]:
                atual, orig = faixa(m["atual"], l["un"]), faixa(m["original"], l["un"])
                cels.append(Cel(f"{atual} (antes {orig}; rev. {m['revisado_em']})", "txt",
                                f'<span class="old">{orig}</span>{atual}<span class="rev">rev. {m["revisado_em"]}</span>'))
            else:
                cels.append(Cel(faixa(m["atual"], l["un"]), "txt"))
        linhas.append(Linha(l["rotulo"], cels, "recuo" if l.get("recuo") else ""))
    return Vista("guidance", f"Guidance {g['ano']} (variação anual em % ou R$ bi)",
                 Tab("", [quadros.NOMES[b] for b in bs], linhas, alinhar_grupos="dir", bancos=bs),
                 nota="Fonte: apresentações e relatórios de resultado. Riscado é o guidance original, seguido do vigente e do trimestre da revisão. "
                      "Santander Brasil e Caixa não divulgam guidance.")


# Comparabilidade de quem não segue o padrão contábil e gerencial dos cinco grandes: vai na nota sempre que o banco aparece
NOTAS_BANCO = {
    "nubank": "Nubank: IFRS, consolidado com México e Colômbia, convertido de US$ pelo câmbio que o banco informa (médio do "
              "trimestre para resultado, de fim de período para saldos); custo de transação e impostos sobre receita entram no custo "
              "operacional; carteira é cartão mais empréstimos, brutos; não divulga capital regulatório na planilha.",
    "btg": "BTG Pactual: a receita vem por área de negócio, já líquida de provisões, então produto bancário e margem operacional "
           "são a receita total e não há margem financeira, serviços nem custo de crédito; lucro e custo operacional ajustados, "
           "sem amortização de ágio; carteira é a de Corporate & SME Lending; desde 2026 inclui o Banco PAN.",
    "inter": "Inter&Co: IFRS; margem financeira inclui o resultado de títulos, derivativos e câmbio; serviços já líquidos das "
             "despesas de serviços; crédito pessoal inclui consignado e FGTS; carteira ampliada inclui títulos privados; "
             "a planilha só fica no site no trimestre mais novo, então a visão original coincide com a revisada antes do 3T26.",
    "banrisul": "Banrisul: DRE contábil (o banco não publica DRE gerencial na planilha); não divulga CET1; não separa MPME de "
                "grandes empresas: crédito comercial PJ em MPME, longo prazo e câmbio em grandes empresas.",
    "abc": "ABC Brasil: banco de atacado, sem pessoa física; middle em MPME, large corporate e corporate em grandes empresas; "
           "PLR no custo operacional (o banco a lança depois do resultado antes de IR); lucro recorrente.",
    "pagbank": "PagBank: credenciadora com banco; margem financeira inclui a receita de antecipação aos lojistas, líquida dos "
               "custos financeiros; serviços líquidos dos custos de transação (intercâmbio e bandeiras); custo de crédito inclui "
               "chargeback; carteira ampliada inclui a antecipação aos lojistas (em MPME); NPL só da carteira de crédito; lucro GAAP.",
    "basa": "Banco da Amazônia: DRE contábil divulgada só acumulada no ano (trimestre = diferença entre acumulados); "
            "del credere do FNO em serviços; carteira = operações de crédito do balanço; não divulga inadimplência nem "
            "abertura da carteira; índices de capital com duas casas.",
}
NOTA_CARTEIRA = ("As séries históricas e os relatórios de resultado dos bancos são as fontes da carteira. "
                 "No Santander, PF inclui a parcela PF da financeira e a parcela PJ vai em Outros. Avais e títulos ficam dentro de PMEs "
                 "e Grandes. Itaú: títulos privados dentro de MPME e Grandes; avais são as garantias financeiras prestadas a grandes empresas. "
                 "No BB, rural é o agro PF e MPME inclui agro PJ. Grandes empresas inclui TVM privados e garantias mesmo quando falta a abertura. "
                 "Na Caixa, imobiliário e agro inteiros em PF, carteira "
                 "comercial PF em Outro, PJ comercial e infraestrutura em Grandes.")
NOTA_CREDITO = ("Fonte: séries históricas (Itaú e BB), rótulos do gráfico de inadimplência do release (Bradesco e Santander) e tabela de "
                "principais números (Caixa, em que PF e PJ são recursos livres). Critério de atraso de cada banco. No Santander, MPME é PMEs e "
                "Grandes empresas é Atacado. MPME do BB: frase do relatório de análise do desempenho, a partir de 2T25.")
_FORA_CARTEIRA = {"estagio3_carteira", "cobertura_estagio3"}


@lru_cache(maxsize=1)
def _linhas_carteira() -> tuple:
    out = []
    for l in carteira.LINHAS:
        if l[0] in _FORA_CARTEIRA or (l[0] is None and (not out or out[-1][0] is None)):
            continue
        out.append(l)
    return tuple(out[:-1] if out and out[-1][0] is None else out)
