"""Vistas da seção Carteira por setor: exposição e ativos problemáticos por setor econômico (tabela CRB do Pilar 3, crb.py).

Cada vista é uma Pagina: indicadores, quadros (gráficos) e tabela. O mesmo Quadro vira gráfico na tela (Altair), no Excel e no
PowerPoint (exportar_setor.py), então os três mostram os mesmos números, cores e ordem.
Cores IBBA: laranja, preto e tons de cinza. A cor é da família de setores ou do banco e não muda com o filtro.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import crb, mascara, quadros
from .crb import CORP, TOTAL, Setores
from .periodo import deslocar, ordem
from .vistas import Cel, Linha, Tab, Vista, _pp, data_base

# (tema claro, tema escuro, número por cima no claro, no escuro). Ordem e passos conferidos para daltonismo entre vizinhos da pilha.
PALETA = {
    "laranja": ("#EC7000", "#EC7000", "#141414", "#141414"),
    "preto": ("#141414", "#EDEDED", "#FFFFFF", "#141414"),
    "laranja_claro": ("#F7B267", "#F7B267", "#141414", "#141414"),
    "cinza": ("#757575", "#8C8C8C", "#FFFFFF", "#141414"),
    "cinza_claro": ("#CFCFCF", "#565656", "#141414", "#FFFFFF"),
    "laranja_escuro": ("#A34700", "#A34700", "#FFFFFF", "#FFFFFF"),
}
COR_FAMILIA = dict(zip(crb.cfg()["familias"], PALETA))
COR_BANCO = {"itau": "laranja", "bradesco": "preto", "bb": "laranja_claro", "santander": "cinza", "btg": "cinza_claro"}
FREQUENCIAS = {"dezembro": "Dezembro, 5 bancos", "trimestre": "Trimestre, Itaú e Bradesco"}
COLUNAS_NO_SLIDE = 12                    # tabela com mais colunas sai repartida em temas no PowerPoint
TRIMESTRES = 12                          # barras no gráfico trimestral


@dataclass
class Serie:
    nome: str
    cor: str                             # chave da PALETA
    vals: list


@dataclass
class Quadro:
    titulo: str
    tipo: str                            # "pilha", "linhas", "colunas" ou "barras" (horizontais)
    cats: list[str]
    series: list[Serie]
    formato: str = "bi0"
    totais: list | None = None           # número em cima da pilha
    rodape: list[str] | None = None      # segunda linha do eixo, sob cada data
    quebras: list[tuple[int, str]] = field(default_factory=list)   # (posição, texto): linha tracejada antes desta categoria
    nota: str = ""
    maximo: float | None = None          # fim do eixo de valores, quando vários quadros usam a mesma escala
    ultimo_forte: bool = False           # colunas: a última em preto (cinza nas outras)


@dataclass
class Kpi:
    rotulo: str
    valor: str
    detalhe: str = ""


@dataclass
class Pagina(Vista):
    kpis: list[Kpi] = field(default_factory=list)
    quadros: list[Quadro] = field(default_factory=list)
    por_slide: int = 2                   # quadros em cada slide do PowerPoint
    pesos: tuple[float, ...] | None = None   # largura relativa das colunas da tabela no PowerPoint
    conclusao: str = ""                  # título do slide de gráficos: a mensagem com o número principal
    conclusao_tabela: str | tuple[str, ...] = ""   # idem, para o slide da tabela; tupla = um título por slide
    partes: list[tuple] = field(default_factory=list)   # (títulos, tabela): a tabela larga repartida em temas no PowerPoint
    fonte: str = ""                      # linha de fontes do slide
    avisos: list[str] = field(default_factory=list)   # ressalvas do período à mostra, no formato "Termo: explicação"

    def __post_init__(self):
        self.avisos = [x for x in self.avisos if x]

    @property
    def rodape(self) -> str:
        """Nota e avisos num texto só, para o Excel e o PowerPoint."""
        return " ".join([self.nota, *self.avisos])


FONTE = "Fonte: tabela CRB do Relatório de Pilar 3 de cada banco."
CONCEITO = ("A exposição é o saldo líquido de provisões de empréstimos, títulos de dívida na carteira bancária, garantias prestadas e limites que o "
            "banco não pode cancelar. O percentual de problemáticos divide o valor bruto dos ativos problemáticos por essa exposição.")


# ---------------------------------------------------------------- texto e números
def nomes(bs: list[str]) -> str:
    n = [quadros.CURTO[b] for b in bs]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " e " + n[-1]


def _bi(v: float | None, casas: str = "bi0") -> str:
    return "N/D" if v is None else f"R$ {mascara.fmt(v, casas)} bi"


def _pct(v: float | None) -> str:
    return "N/D" if v is None else mascara.fmt(v, "pct1")


def _sinal(v: float | None) -> str:
    return "N/D" if v is None else ("+" if v >= 0 else "−") + mascara.fmt(abs(v), "pct1")


def _quebras(S: Setores, bs: list[str], tris: list[str], problematicos: bool) -> list[tuple[int, str]]:
    """Onde a série muda de regra: lista de setores do banco e, nos problemáticos, a Res. CMN 4.966. Coincidindo, um texto só."""
    pos: dict[int, list[str]] = {}
    for i in range(1, len(tris)):
        for b in bs:
            if S.quebra(b, tris[i - 1], tris[i]):
                pos.setdefault(i, []).append(f"{quadros.CURTO[b]}: nova lista")
        if problematicos and ordem(tris[i - 1]) < ordem(crb.cfg()["corte_4966"]) <= ordem(tris[i]):
            pos.setdefault(i, []).append("Res. 4.966")
    return [(i, " e ".join(t)) for i, t in sorted(pos.items())]


def _nota_quebras(S: Setores, bs: list[str], de: str, ate: str) -> str:
    return " ".join(f"{q['chave']}: {q['motivo']}. Por isso, a variação que atravessa essa data não inclui o {quadros.CURTO[b]}."
                    for b in bs if (q := S.quebra(b, de, ate)))


def _fonte(S: Setores, bs: list[str], tri: str) -> str:
    return f"Fontes: Relatórios de Pilar 3 (tabela CRB) de {nomes(bs)}, data-base {data_base(tri)}."


def _com_artigo(bs: list[str]) -> str:
    """'o Bradesco', 'o Bradesco e o BB'."""
    return nomes(bs) if not bs else " e ".join(f"o {quadros.CURTO[b]}" for b in bs)


def _quem(bs: list[str]) -> str:
    return "cinco bancos" if len(bs) == len(crb.bancos()) else nomes(bs)


def _alertas(bs: list[str], de: str, ate: str, setores=None, medida: str | None = None) -> list[str]:
    """Ressalvas de possível troca de classificação que mexem com a janela; sem `setores`, todas."""
    return [f"{a['chave']}: {a['texto']}." for a in crb.cfg()["alertas"] if a["banco"] in bs and ordem(de) < ordem(a.get("ate", a["tri"])) and ordem(a["tri"]) <= ordem(ate)
            and (setores is None or set(setores) & set(a["setores"])) and medida in (None, a.get("medida", "exposicao"))]


def _sem_setor(S: Setores, bs: list[str]) -> str:
    """BB e BTG não têm linha para alguns setores: o valor deles está em outra linha do banco, por isso N/D e não zero."""
    partes = []
    for b in bs:
        falta = [S.nomes[k] for k in S.setores if not S.separa(b, k)]
        if falta:
            partes.append(f"o {quadros.CURTO[b]} não separa {' nem '.join(falta)}")
    return f"Setores sem abertura: {', e '.join(partes)}. O valor deles está somado em outra linha do banco." if partes else ""


def _sem_linha(bs: list[str]) -> list[str]:
    """Fora da carteira corporativa, a linha que falta em cada banco."""
    return ["BB, pessoa física: o banco não abre essa linha, que está somada em Demais."] * ("bb" in bs) + \
           ["Bradesco, setor público: a tabela do banco não traz essa linha."] * ("bradesco" in bs)


def longos(S: Setores, bs: list[str], freq: str) -> list[str]:
    """Bancos com a série mais comprida: a evolução usa só estes quando um banco começou a publicar anos depois."""
    n = {b: len(S.comuns([b], freq)) for b in bs}
    maior = max(n.values(), default=0)
    return [b for b in bs if n[b] >= maior - 1]


# ---------------------------------------------------------------- quadros
def _pilha(S: Setores, bs: list[str], tris: list[str], medida: str, titulo: str, relativo: bool = False) -> Quadro | None:
    """Pilha por família de setores. Problemáticos levam o índice sob cada data."""
    prob = medida == "problematicos"
    tris = [t for t in tris if S.soma(medida, bs, t, CORP) is not None]
    if not tris:
        return None
    tot = [S.soma(medida, bs, t, CORP) for t in tris]
    series = []
    for f in S.familias:
        vals = [S.soma(medida, bs, t, S.da_familia[f]) for t in tris]
        series.append(Serie(f, COR_FAMILIA[f], [mascara._div(v, x) for v, x in zip(vals, tot)] if relativo else vals))
    return Quadro(titulo, "pilha", [data_base(t) for t in tris], series, "pct0" if relativo else ("bi1" if prob else "bi0"),
                  None if relativo else tot, [_pct(S.indice(bs, t, CORP)) for t in tris] if prob else None, _quebras(S, bs, tris, prob))


def evolucao(S: Setores, bs: list[str], freq: str, relativo: bool = False) -> list[Quadro]:
    """Os dois gráficos principais: exposição e problemáticos por família, no tempo."""
    usados = longos(S, bs, freq)
    fora = [b for b in bs if b not in usados]
    tris = S.comuns(usados, freq)[-TRIMESTRES:]
    ex = f", ex-{nomes(fora)}" if fora else ""
    un = "% do total" if relativo else "R$ bi"
    a = _pilha(S, usados, tris, "exposicao", f"Exposição corporativa por família de setores{ex} ({un})", relativo)
    b = _pilha(S, usados, tris, "problematicos", f"Ativos problemáticos por família de setores{ex} ({un})", relativo)
    if fora and tris:
        ini = S.tris(fora[0])[0]
        a.nota = f"O gráfico não inclui o {nomes(fora)}, que só abre a tabela por setor desde {data_base(ini)}."
    if b:
        b.nota = "O percentual sob cada data é o de problemáticos sobre a exposição corporativa."
    return [q for q in (a, b) if q]


# ---------------------------------------------------------------- 1) comparativo entre bancos
def _so_colunas(t: Tab, por_banco: int, manter: list[int]) -> Tab:
    """A mesma tabela com parte das colunas de cada banco."""
    js = [i * por_banco + k for i in range(len(t.bancos)) for k in manter]
    linhas = [Linha(l.rotulo, [l.cels[j] for j in js] if l.cels else [], l.estilo) for l in t.linhas]
    linhas = [l for l in linhas if not l.cels or any(c.v != "" for c in l.cels)]
    return Tab(t.canto, [t.colunas[j] for j in js], linhas, [(n, len(manter)) for n, _ in t.grupos], vazio=t.vazio, bancos=t.bancos)


def comparativo(S: Setores, bs: list[str], freq: str) -> Pagina:
    """Banco ao lado de banco, no desenho do comparativo da carteira por produto: exposição, variações e problemáticos de cada um."""
    tri = S.comuns(bs, freq)[-1]
    data, antes = data_base(tri), deslocar(tri, -4)
    cols = [data, "YoY", *(["QoQ"] if freq == "trimestre" else []), "Probl.", "p.p."]

    def cels(k):
        out = []
        for b in bs:
            d = S.dif12([b], tri, k)
            out += [Cel(S.exposicao(b, tri, k), "bi1"), Cel(S.var12([b], tri, k), "var"),
                    *([Cel(S.variacao([b], tri, k, 1), "var")] if freq == "trimestre" else []),
                    Cel(S.indice([b], tri, k), "pct1"), Cel(None if d is None else d * 100, "pp")]
        return out

    def peso(k):
        return [c for b in bs for c in (Cel(mascara._div(S.exposicao(b, tri, k), S.exposicao(b, tri, TOTAL)), "pct1"), *[Cel("", "txt")] * (len(cols) - 1))]

    ks = sorted(S.setores, key=lambda k: -(S.soma("exposicao", bs, tri, k) or 0))
    fora = [k for k in S.outros if S.soma("exposicao", bs, tri, k) is not None]
    linhas = [Linha(S.nomes[CORP], cels(CORP), "forte"), *(Linha(S.nomes[k], cels(k), "recuo") for k in ks),
              Linha("Fora da carteira corporativa", estilo="grp"), *(Linha(S.nomes[k], cels(k), "recuo") for k in fora),
              Linha(S.nomes[TOTAL], cels(TOTAL), "forte"), Linha("", estilo="sep"),
              *(Linha(f"% {S.nomes[k]}", peso(k), "mix") for k in (CORP, *fora))]
    lider = max(bs, key=lambda b: S.exposicao(b, tri, CORP) or 0)
    pior = max(bs, key=lambda b: S.indice([b], tri, CORP) or 0)
    maior, indice = _bi(S.exposicao(lider, tri, CORP)), _pct(S.indice([pior], tri, CORP))
    peso_corp = f"Carteira corporativa é {_pct(mascara._div(S.soma('exposicao', bs, tri, CORP), S.soma('exposicao', bs, tri, TOTAL)))} do total da CRB em {data}"
    tab = Tab("R$ bi", cols * len(bs), linhas, [(quadros.NOMES[b], len(cols)) for b in bs], vazio="N/D", bancos=list(bs))
    n = cols.index("Probl.")
    partes = [((f"{quadros.CURTO[lider]} tem a maior exposição corporativa, com {maior} em {data}", peso_corp), _so_colunas(tab, len(cols), list(range(n)))),
              ((f"{quadros.CURTO[pior]} tem o maior índice de problemáticos da carteira corporativa ({indice} em {data})",
                f"Ativos problemáticos são {_pct(S.indice(bs, tri, TOTAL))} do total da CRB em {data}"), _so_colunas(tab, len(cols), list(range(n, len(cols)))))]
    partes[1][1].canto = "% da exposição (p.p. YoY)"
    return Pagina("carteira-setor-comparativo", f"Carteira por setor (R$ bi) – {data}",
                  tab, partes=partes if len(tab.colunas) > COLUNAS_NO_SLIDE else [],
                  conclusao_tabela=(f"{quadros.CURTO[lider]} tem {maior} de exposição corporativa em {data}, com {indice} em ativos problemáticos" if lider == pior else
                                    f"{quadros.CURTO[lider]} tem a maior exposição ({maior}), e {quadros.CURTO[pior]} tem o maior índice de problemáticos ({indice})",
                                    peso_corp),
                  fonte=_fonte(S, bs, tri),
                  nota=f"{FONTE} {CONCEITO} YoY é a variação da exposição em 12 meses" + (" e QoQ, em relação ao trimestre anterior" if freq == "trimestre" else "")
                       + ". Probl. é o percentual de ativos problemáticos, e p.p. mostra quanto ele mudou em 12 meses. As últimas linhas trazem o peso de cada grupo no "
                         "total da CRB. A tabela reúne empresas de todos os portes, porque nenhum banco cruza setor com porte.",
                  avisos=[_nota_quebras(S, bs, antes, tri), *_alertas(bs, antes, tri), _sem_setor(S, bs),
                          *_sem_linha(bs)])


# ---------------------------------------------------------------- 2) panorama
def _linha_setor(S: Setores, bs: list[str], tri: str, k: str, maior: float, maior_pct: float, estilo: str = "recuo") -> Linha:
    v, i, d = S.soma("exposicao", bs, tri, k), S.indice(bs, tri, k), S.dif12(bs, tri, k)
    barra = lambda x, m, cor: None if x is None or estilo != "recuo" else (min(1, x / m) if m else 0, cor)
    return Linha(S.nomes[k], [
        Cel(v, "bi1", barra=barra(v, maior, "cinza")),
        Cel(mascara._div(v, S.soma("exposicao", bs, tri, CORP)) if k in S.setores else None if k == CORP else "", "pct1") if k != CORP else Cel(1.0, "pct0"),
        Cel(S.var12(bs, tri, k), "var"),
        Cel(S.soma("problematicos", bs, tri, k), "bi1"),
        Cel(i, "pct1", barra=barra(i, maior_pct, "laranja")),
        Cel(None if d is None else _pp(d), "txt")], estilo)


def panorama(S: Setores, bs: list[str], freq: str, relativo: bool = False) -> Pagina:
    """Quanto os bancos têm em cada setor, quanto está problemático e o que mudou em um ano."""
    tri = S.comuns(bs, freq)[-1]
    antes = deslocar(tri, -4)
    comp = S.comparaveis(bs, tri)
    exp, prob, ind = S.soma("exposicao", bs, tri, CORP), S.soma("problematicos", bs, tri, CORP), S.indice(bs, tri, CORP)
    sem = [b for b in bs if b not in comp]
    base = "" if not sem else f"sem {_com_artigo(sem)}" if comp else ""
    alertas = _alertas(bs, antes, tri)
    ver = {m: "; ver ressalvas" if _alertas(comp, antes, tri, S.setores, m) else "" for m in ("exposicao", "problematicos")}
    dif = S.dif12(bs, tri, CORP)
    kpis = [Kpi("Exposição corporativa", _bi(exp), f"{_pct(mascara._div(exp, S.soma('exposicao', bs, tri, TOTAL)))} do total da CRB"),
            Kpi("Variação em 12 meses", _sinal(S.var12(bs, tri, CORP)), (base or f"contra {data_base(antes)}") + ver["exposicao"]),
            Kpi("Ativos problemáticos", _bi(prob, "bi1"), "nos 14 setores corporativos"),
            Kpi("Problemáticos sobre a exposição", _pct(ind), ("N/D em 12 meses" if dif is None else f"{_pp(dif)} em 12 meses") + (f", {base}" if base and dif is not None else "") + ver["problematicos"])]
    ks = sorted(S.setores, key=lambda k: -(S.soma("exposicao", bs, tri, k) or 0))
    maior = max(S.soma("exposicao", bs, tri, k) or 0 for k in ks)
    maior_pct = max(S.indice(bs, tri, k) or 0 for k in ks)
    linhas = [_linha_setor(S, bs, tri, k, maior, maior_pct) for k in ks]
    linhas.append(_linha_setor(S, bs, tri, CORP, 0, 0, "forte"))
    linhas += [Linha("", estilo="sep"), Linha("Fora da carteira corporativa", estilo="grp")]
    linhas += [_linha_setor(S, bs, tri, k, 0, 0, "mix") for k in S.outros if S.soma("exposicao", bs, tri, k) is not None]
    linhas.append(_linha_setor(S, bs, tri, TOTAL, 0, 0, "forte"))
    avisos = [_nota_quebras(S, bs, antes, tri), *alertas, _sem_setor(S, bs),
              *_sem_linha(bs)]
    return Pagina("setores-panorama", f"Exposição por setor, {_quem(bs)} – {data_base(tri)}",
                  Tab("R$ bi", ["Exposição", "Peso", "Em 12 meses", "Problemáticos", "% da exposição", "Em 12 meses, p.p."], linhas, vazio="N/D"),
                  conclusao=f"Exposição corporativa soma {_bi(exp)} em {data_base(tri)}, com {_pct(ind)} em ativos problemáticos", fonte=_fonte(S, bs, tri),
                  conclusao_tabela=(f"{S.nomes[ks[0]]} é o maior setor, com {_pct(mascara._div(S.soma('exposicao', bs, tri, ks[0]), exp))} da exposição corporativa em {data_base(tri)}",
                                    f"Carteira corporativa é {_pct(mascara._div(exp, S.soma('exposicao', bs, tri, TOTAL)))} do total da CRB em {data_base(tri)}"),
                  nota=f"{FONTE} {CONCEITO}", avisos=avisos, kpis=kpis, quadros=evolucao(S, bs, freq, relativo))


# ---------------------------------------------------------------- 3) um quadro por setor
def setor_a_setor(S: Setores, bs: list[str], freq: str) -> Pagina:
    """14 pares de gráficos pequenos: exposição em cima, problemáticos embaixo, do maior setor para o menor."""
    usados = longos(S, bs, freq)
    fora = [b for b in bs if b not in usados]
    tris = S.comuns(usados, freq)[-(6 if freq == "dezembro" else 8):]
    tri = tris[-1]
    ks = sorted(S.setores, key=lambda k: -(S.soma("exposicao", usados, tri, k) or 0))
    indices = {k: [S.indice(usados, t, k) for t in tris] for k in ks}
    maximo = max((x for v in indices.values() for x in v if x is not None), default=.01)
    cats, qs, linhas = [data_base(t) for t in tris], [], []
    for k in ks:
        exp = [S.soma("exposicao", usados, t, k) for t in tris]
        q = _quebras(S, usados, tris, False)
        qs += [Quadro(f"{S.nomes[k]}: exposição (R$ bi)", "colunas", cats, [Serie("Exposição", "cinza_claro", exp)], "bi0", quebras=q, ultimo_forte=True),
               Quadro(f"{S.nomes[k]}: problemáticos (% da exposição)", "colunas", cats, [Serie("Problemáticos", "laranja", indices[k])], "pct1", quebras=q, maximo=maximo)]
    for titulo, dados, f in (("Exposição (R$ bi)", lambda k, t: S.soma("exposicao", usados, t, k), "bi1"),
                             ("Ativos problemáticos (% da exposição)", lambda k, t: S.indice(usados, t, k), "pct1")):
        linhas += ([Linha("", estilo="sep")] if linhas else []) + [Linha(titulo, estilo="grp")]
        linhas += [Linha(S.nomes[k], [Cel(dados(k, t), f) for t in tris], "recuo") for k in ks]
        linhas.append(Linha(S.nomes[CORP], [Cel(dados(CORP, t), f) for t in tris], "forte"))
    de = quadros_fora(S, fora)
    pior = max(ks, key=lambda k: S.indice(usados, tri, k) or 0)
    return Pagina("setores-setor-a-setor", f"Exposição e problemáticos por setor, {_quem(usados)} – {data_base(tri)}", Tab("", cats, linhas, vazio="N/D"),
                  conclusao=f"{S.nomes[pior]} tem o maior índice de problemáticos ({_pct(S.indice(usados, tri, pior))} em {data_base(tri)}"
                            + (f", sem {_com_artigo(fora)})" if fora else ")"),
                  conclusao_tabela=f"{S.nomes[ks[0]]} é o maior setor, com {_bi(S.soma('exposicao', usados, tri, ks[0]))} em {data_base(tri)}" + (f", sem {_com_artigo(fora)}" if fora else ""),
                  fonte=_fonte(S, usados, tri),
                  nota=f"{FONTE} A escala da exposição muda de setor para setor, enquanto a dos problemáticos é a mesma em todos os quadros.",
                  avisos=["Problemáticos até dez/21: a tabela trazia operações com atraso acima de 90 dias, outro conceito, e por isso o índice só aparece a partir de 2022."
                          if ordem(tris[0]) < ordem("1T22") else "",
                          "Res. CMN 4.966: desde mar/25, os ativos problemáticos seguem essa norma."
                          if ordem(tris[0]) < ordem(crb.cfg()["corte_4966"]) <= ordem(tri) else "",
                          de, _marca(S, usados, tris), *_alertas(usados, tris[0], tri, S.setores), _sem_setor(S, usados)],
                  linhas_por_slide=18, quadros=qs, por_slide=8)


def quadros_fora(S: Setores, fora: list[str]) -> str:
    return f"{nomes(fora)} fora da evolução: o banco só abre a tabela por setor desde {data_base(S.tris(fora[0])[0])}." if fora else ""


def _marca(S: Setores, bs: list[str], tris: list[str]) -> str:
    q = [x for b in bs if (x := S.quebra(b, tris[0], tris[-1]))]
    return f"{q[0]['chave']} (linha tracejada): {q[0]['motivo']}." if q else ""


# ---------------------------------------------------------------- 4) um setor, banco a banco
def por_setor(S: Setores, bs: list[str], freq: str, setor: str) -> Pagina:
    com = [b for b in bs if S.separa(b, setor)]
    if not com:
        return Pagina(f"setores-{setor}", S.nomes[setor], nota=_sem_setor(S, bs))
    tris = sorted({t for b in com for t in S.comuns([b], freq)}, key=ordem)[-TRIMESTRES:]
    tri = S.comuns(com, freq)[-1]
    cats = [data_base(t) for t in tris]
    ser = lambda f: [Serie(quadros.CURTO[b], COR_BANCO[b], [f(b, t) for t in tris]) for b in com]
    completo = [all(S.exposicao(b, t, setor) is not None for b in com) for t in tris]
    exp = Quadro(f"{S.nomes[setor]}: exposição por banco (R$ bi)", "pilha", cats, ser(lambda b, t: S.exposicao(b, t, setor)), "bi1",
                 [S.soma("exposicao", com, t, setor) if ok else None for t, ok in zip(tris, completo)], quebras=_quebras(S, com, tris, False))
    if not all(completo):
        exp.nota = "O total aparece só nas datas em que todos os bancos escolhidos publicaram a tabela."
    tp = [t for t in tris if any(S.problematicos(b, t, setor) is not None for b in com)]
    prob = Quadro(f"{S.nomes[setor]}: ativos problemáticos por banco (% da exposição do setor)", "linhas", [data_base(t) for t in tp],
                  [Serie(quadros.CURTO[b], COR_BANCO[b], [S.indice([b], t, setor) for t in tp]) for b in com], "pct1", quebras=_quebras(S, com, tp, True))
    linhas = []
    for b in com:
        t = S.comuns([b], freq)[-1]
        antes = deslocar(t, -4)
        velho = {(o, n): x for s, n, o, x, _ in S.originais.get((b, antes), []) if s == setor}
        lin = lambda rot, v, p, a, estilo: Linha(rot, [Cel(v, "bi1"), Cel(mascara._div(v, S.exposicao(b, t, CORP)), "pct1"),
                                                      Cel(None if not a or a < .5 or v is None or S.quebra(b, antes, t) else v / a - 1, "var"),
                                                      Cel(p, "bi1"), Cel(mascara._div(p, v), "pct1")], estilo)
        linhas += ([Linha("", estilo="sep")] if linhas else [])
        linhas.append(lin(f"{quadros.NOMES[b]}, {data_base(t)}", S.exposicao(b, t, setor), S.problematicos(b, t, setor), S.exposicao(b, antes, setor), "forte"))
        linhas += [lin(titulo(n) + (" (setor público)" if o == "publico" else ""), x, p, velho.get((o, n)), "recuo")
                   for s, n, o, x, p in S.originais[b, t] if s == setor and x]
    lider = max(com, key=lambda b: S.exposicao(b, tri, setor) or 0)
    parte = mascara._div(S.exposicao(lider, tri, setor), S.soma("exposicao", com, tri, setor))
    return Pagina(f"setores-{setor}", f"{S.nomes[setor]}, banco a banco – {data_base(tri)}",
                  Tab("R$ bi", ["Exposição", "Peso na carteira", "Em 12 meses", "Problemáticos", "% da exposição"], linhas, vazio="N/D"),
                  conclusao=f"{S.nomes[setor]} soma {_bi(S.soma('exposicao', com, tri, setor))} em {data_base(tri)}, com {_pct(S.indice(com, tri, setor))} em ativos problemáticos",
                  conclusao_tabela=f"{quadros.CURTO[lider]} responde por {_pct(parte)} da exposição somada em {S.nomes[setor]} em {data_base(tri)}" if len(com) > 1 else "",
                  fonte=_fonte(S, com, tri),
                  nota=f"{FONTE} As linhas em recuo são as que o banco publica e que compõem este setor. O peso é calculado sobre a carteira corporativa do banco.",
                  avisos=[_nota_quebras(S, com, deslocar(tri, -4), tri), *_alertas(com, tris[0], tri, [setor]), _sem_setor(S, [b for b in bs if b not in com])],
                  quadros=[q for q in (exp, prob) if q.cats])


# ---------------------------------------------------------------- 5) mapa de calor
METRICAS = {"exposicao": "Exposição", "peso": "Peso na carteira", "indice": "% problemáticos", "var12": "Em 12 meses"}
TITULOS = {"exposicao": "Exposição", "peso": "Peso na carteira corporativa", "indice": "Ativos problemáticos em % da exposição", "var12": "Variação da exposição em 12 meses"}


def mapa(S: Setores, bs: list[str], freq: str, metrica: str = "exposicao") -> Pagina:
    """Matriz setor × banco. O tom de laranja acompanha o tamanho do número dentro da matriz inteira."""
    tri = S.comuns(bs, freq)[-1]
    f = {"exposicao": lambda b, k: S.exposicao(b, tri, k), "peso": lambda b, k: mascara._div(S.exposicao(b, tri, k), S.exposicao(b, tri, CORP)),
         "indice": lambda b, k: S.indice([b], tri, k), "var12": lambda b, k: S.var12([b], tri, k)}[metrica]
    junto = {"exposicao": lambda k: S.soma("exposicao", bs, tri, k), "peso": lambda k: mascara._div(S.soma("exposicao", bs, tri, k), S.soma("exposicao", bs, tri, CORP)),
             "indice": lambda k: S.indice(bs, tri, k), "var12": lambda k: S.var12(bs, tri, k)}[metrica]
    fmt = {"exposicao": "bi1", "peso": "pct1", "indice": "pct1", "var12": "var"}[metrica]
    ks = sorted(S.setores, key=lambda k: -(S.soma("exposicao", bs, tri, k) or 0))
    junto_corp = S.soma("exposicao", bs, tri, CORP)
    topo = max((v for b in bs for k in ks if (v := f(b, k)) is not None and v > 0), default=1)
    if metrica == "var12":
        topo = min(topo, .5)                               # variação enorme sobre base pequena não apaga as outras
    tom = lambda v: None if v is None else max(0.0, min(1.0, v / topo))
    linhas = [Linha(S.nomes[k], [Cel(f(b, k), fmt, tom=tom(f(b, k))) for b in bs] + ([Cel(junto(k), fmt)] if len(bs) > 1 else []), "recuo") for k in ks]
    linhas.append(Linha(S.nomes[CORP], [Cel(f(b, CORP), fmt) for b in bs] + ([Cel(junto(CORP), fmt)] if len(bs) > 1 else []), "forte"))
    mix = Quadro(f"Composição da carteira corporativa, {data_base(tri)} (%)", "pilha", [quadros.CURTO[b] for b in bs],
                 [Serie(x, COR_FAMILIA[x], [mascara._div(S.soma("exposicao", [b], tri, S.da_familia[x]), S.exposicao(b, tri, CORP)) for b in bs]) for x in S.familias], "pct0")
    ord_ = sorted(bs, key=lambda b: -(S.indice([b], tri, CORP) or 0))
    probs = Quadro(f"Ativos problemáticos na carteira corporativa, {data_base(tri)} (% da exposição)", "barras", [quadros.CURTO[b] for b in ord_],
                   [Serie("Problemáticos", "laranja", [S.indice([b], tri, CORP) for b in ord_])], "pct1")
    extra = {"peso": " O peso é calculado sobre a carteira corporativa de cada banco.",
             "var12": " Quando a exposição de um ano antes é menor que R$ 500 milhões, a variação aparece como N/D.",
             "indice": " O percentual divide o valor bruto dos problemáticos pela exposição líquida de provisões.", "exposicao": ""}[metrica]
    data = data_base(tri)
    lider, pior, sem = max(bs, key=lambda b: S.exposicao(b, tri, CORP) or 0), ord_[0], [b for b in bs if b not in S.comparaveis(bs, tri)]
    conclusao = {
        "exposicao": f"{quadros.CURTO[lider]} responde por {_pct(mascara._div(S.exposicao(lider, tri, CORP), junto_corp))} da exposição corporativa de {_quem(bs)} em {data}"
        if len(bs) > 1 else f"{quadros.CURTO[lider]} tem {_bi(S.exposicao(lider, tri, CORP))} de exposição corporativa em {data}",
        "peso": f"{S.nomes[ks[0]]} é o setor de maior peso na carteira corporativa ({_pct(junto(ks[0]))} em {data})",
        "indice": f"{quadros.CURTO[pior]} tem " + ("o maior índice de problemáticos da" if len(bs) > 1 else "este índice de problemáticos na")
                  + f" carteira corporativa ({_pct(S.indice([pior], tri, CORP))} em {data})",
        "var12": f"Variação da exposição em 12 meses até {data}" if junto(CORP) is None else
                 f"Exposição corporativa {'cresceu' if junto(CORP) >= 0 else 'caiu'} {_pct(abs(junto(CORP)))} em 12 meses até {data}" + (f", sem {_com_artigo(sem)}" if sem else "")}[metrica]
    v_, b_, k_ = max(((f(b, k), b, k) for b in bs for k in ks if f(b, k) is not None), default=(None, bs[0], ks[0]))
    inicio = {"exposicao": "A maior exposição", "peso": "O maior peso na carteira", "indice": "O maior índice de problemáticos"}.get(metrica)
    maior = f"{inicio} está em {S.nomes[k_]}, no {quadros.CURTO[b_]} ({_bi(v_) if metrica == 'exposicao' else _pct(v_)} em {data})" if inicio and v_ is not None else ""
    avisos = [_nota_quebras(S, bs, deslocar(tri, -4), tri), *_alertas(bs, deslocar(tri, -4), tri, S.setores, "exposicao")] if metrica == "var12" else []
    return Pagina(f"setores-mapa-{metrica}", f"{TITULOS[metrica]} por setor e banco – {data_base(tri)}",
                  Tab("R$ bi" if metrica == "exposicao" else "%", [quadros.CURTO[b] for b in bs] + (["Juntos"] if len(bs) > 1 else []), linhas, vazio="N/D"),
                  conclusao=conclusao, conclusao_tabela=maior, fonte=_fonte(S, bs, tri),
                  nota=f"{FONTE}{extra} Como cada banco usa a própria lista de setores, o de-para está na vista O que entra na CRB.", avisos=[*avisos, _sem_setor(S, bs)],
                  quadros=[mix, probs])


# ---------------------------------------------------------------- 6) um banco, com os nomes dele
_PEQUENAS = {"e", "de", "da", "do", "das", "dos", "não", "sem", "em", "a", "o"}
_SIGLAS = {"ti", "wm"}


def titulo(nome: str) -> str:
    """'ENERGIA & SANEAMENTO' → 'Energia & Saneamento'; nome que já vem em caixa mista fica como está."""
    if nome != nome.upper():
        return nome
    def palavra(i, p):
        if p.lower() in _SIGLAS or (i and p.lower() in _PEQUENAS):
            return p.upper() if p.lower() in _SIGLAS else p.lower()
        return "/".join(x[:1] + x[1:].lower() for x in p.split("/"))
    return " ".join(palavra(i, p) for i, p in enumerate(nome.split()))


def por_banco(S: Setores, b: str) -> Pagina:
    freq = crb.frequencia(b)
    todos = S.comuns([b], freq)
    tris = todos[-TRIMESTRES:]
    ts = todos[-(8 if freq == "trimestre" else 6):][::-1]
    cats = [data_base(t) for t in ts]
    por = {t: {(s, o, n): (x, p) for s, n, o, x, p in S.originais[b, t]} for t in ts}
    chaves = list(dict.fromkeys(k for t in ts for k in por[t]))
    linhas = []
    blocos = [("Exposição (R$ bi)", 0), ("Ativos problemáticos (% da exposição)", 1)]
    for rotulo, medida in blocos:
        linhas += ([Linha("", estilo="sep")] if linhas else []) + [Linha(rotulo, estilo="grp")]
        for grupo, estilo in ((S.setores, "recuo"), (S.outros, "recuo")):
            for s in grupo:
                for k in (k for k in chaves if k[0] == s):
                    vals = [por[t].get(k, (None, None)) for t in ts]
                    if not any(x for x, _ in vals):
                        continue
                    cel = [x if medida == 0 else mascara._div(p, x) for x, p in vals]
                    linhas.append(Linha(titulo(k[2]) + (" (setor público)" if k[1] == "publico" else ""), [Cel(v, "pct1" if medida else "bi1") for v in cel], estilo))
            if grupo is S.setores:
                linhas.append(Linha(S.nomes[CORP], [Cel(S.indice([b], t, CORP) if medida else S.exposicao(b, t, CORP), "pct1" if medida else "bi1") for t in ts], "forte"))
        linhas.append(Linha(S.nomes[TOTAL], [Cel(S.indice([b], t, TOTAL) if medida else S.exposicao(b, t, TOTAL), "pct1" if medida else "bi1") for t in ts], "forte"))
    qs = [_pilha(S, [b], tris, "exposicao", "Exposição corporativa por família de setores (R$ bi)"),
          _pilha(S, [b], tris, "problematicos", "Ativos problemáticos por família de setores (R$ bi)")]
    if qs[1]:
        qs[1].nota = "O percentual sob cada data é o de problemáticos sobre a exposição corporativa."
    marca = _marca(S, [b], tris)
    maior = max(((x, n) for s, n, _, x, _ in S.originais[b, todos[-1]] if s in S.setores and x), default=None)
    return Pagina(f"setores-{b}", f"{quadros.NOMES[b]}, setores como o banco publica – {data_base(todos[-1])}", Tab("", cats, linhas, vazio="N/D"),
                  conclusao=f"{quadros.NOMES[b]} tem {_bi(S.exposicao(b, todos[-1], CORP))} de exposição corporativa em {data_base(todos[-1])}, com "
                            f"{_pct(S.indice([b], todos[-1], CORP))} em ativos problemáticos",
                  conclusao_tabela=f"{titulo(maior[1])} é a maior linha corporativa do {quadros.CURTO[b]}, com {_bi(maior[0])} em {data_base(todos[-1])}" if maior else "",
                  fonte=_fonte(S, [b], todos[-1]),
                  nota=f"{FONTE} Os nomes das linhas são os do relatório do banco, que abre a tabela por setor "
                       + ("todo trimestre." if freq == "trimestre" else "uma vez por ano, em dezembro."),
                  avisos=[marca, *_alertas([b], tris[0], tris[-1])],
                  linhas_por_slide=22, quadros=[q for q in qs if q])


# ---------------------------------------------------------------- 7) o que entra na conta
ENTRA = {"sim": "Sim", "parte": "Em parte", "nao": "Não"}
PARTES = [("credito", "Empréstimos e financiamentos", "laranja"), ("outros_titulos", "Títulos privados", "preto"),
          ("fora_balanco", "Garantias e limites", "laranja_claro"), ("titulos_publicos", "Títulos públicos", "cinza")]
FORA = [("participacoes", "Participações societárias e dívida subordinada", "CR4"), ("securitizacao", "Cotas de FIDC, CRI e CRA com mais de uma classe", "SEC1"),
        ("fundos_rwa", "Cotas de fundos, em ativos ponderados", "OV1")]


def o_que_entra(S: Setores, bs: list[str], freq: str) -> Pagina:
    tri = S.comuns(bs, freq)[-1]
    v = lambda b, item: S.perimetro.get((b, tri, item))
    qs = [Quadro(f"Composição do total da CRB, {data_base(tri)} (% do total)", "pilha", [quadros.CURTO[b] for b in bs],
                 [Serie(r, cor, [mascara._div(v(b, k), v(b, "total")) for b in bs]) for k, r, cor in PARTES], "pct0"),
          Quadro(f"Composição do total da CRB, {data_base(tri)} (R$ bi)", "pilha", [quadros.CURTO[b] for b in bs],
                 [Serie(r, cor, [v(b, k) for b in bs]) for k, r, cor in PARTES], "bi0", [v(b, "total") for b in bs])]
    linhas = [Linha(x["item"], [Cel(ENTRA[x["entra"]], "txt"), Cel(x["regra"], "txt"), Cel(x["base"], "txt")]) for x in crb.cfg()["escopo"]]
    cred, tot = (sum(x for b in bs if (x := v(b, k)) is not None) for k in ("credito", "total"))
    return Pagina("setores-o-que-entra", "O que entra na CRB", conclusao_tabela="FIDC, CRI, CRA, cotas de fundos e ações ficam fora da CRB", tabela=Tab("Item", ["Entra?", "Regra", "Base na norma"], linhas),
                  conclusao=f"Empréstimos e financiamentos são {_pct(mascara._div(cred, tot))} do total da CRB em {data_base(tri)} ({_quem(bs)})",
                  fonte=f"Fontes: Resoluções BCB 54/2020 e 229/2022, leiautes das tabelas CR1 e CRB e Relatórios de Pilar 3, data-base {data_base(tri)}.",
                  nota="Fontes: Resolução BCB 54/2020 (Relatório de Pilar 3), Resolução BCB 229/2022 e leiautes das tabelas CR1 e CRB. Desde 1º/7/2024, a exposição "
                       "cobre só a carteira bancária. Antes dessa data, incluía também títulos da carteira de negociação.", quadros=qs, pesos=(1, 5, 4))


def composicao(S: Setores, bs: list[str], freq: str) -> Tab:
    """Em R$: de que é feito o total de cada banco e o que o relatório mostra fora dele."""
    tri = S.comuns(bs, freq)[-1]
    v = lambda b, item: S.perimetro.get((b, tri, item))
    linhas = [Linha("Incluído na CRB", estilo="grp")]
    linhas += [Linha(r, [Cel(v(b, k), "bi1") for b in bs], "recuo") for k, r, _ in PARTES]
    linhas += [Linha("Total (tabela CR1)", [Cel(v(b, "total"), "bi1") for b in bs], "forte"), Linha("", estilo="sep"), Linha("Fora da CRB", estilo="grp")]
    linhas += [Linha(f"{r} ({tab})", [Cel(v(b, k), "bi1") for b in bs], "recuo") for k, r, tab in FORA]
    return Tab(f"R$ bi, {data_base(tri)}", [quadros.CURTO[b] for b in bs], linhas, vazio="N/D")


def conferencias(S: Setores) -> Tab:
    """A soma dos setores contra o total da CRB e o total da CRB contra a CR1, no último relatório de cada banco."""
    linhas = []
    for b in crb.bancos():
        t = S.tris(b)[-1]
        soma = sum(x for _, _, _, x, _ in S.originais[b, t] if x is not None)
        tot, cr1 = S.exposicao(b, t, TOTAL), S.perimetro.get((b, t, "total"))
        p, pcr1 = S.problematicos(b, t, TOTAL), S.perimetro.get((b, t, "problematicos"))
        linhas.append(Linha(quadros.NOMES[b], [Cel(data_base(t), "txt"), Cel(str(len(S.tris(b))), "txt"), Cel(soma, "bi1"), Cel(tot, "bi1"), Cel(cr1, "bi1"),
                                               Cel(p, "bi1"), Cel(pcr1, "bi1")]))
    return Tab("R$ bi", ["Último dado", "Datas na base", "Soma dos setores", "Total da CRB", "Total da CR1", "Problemáticos CRB", "Problemáticos CR1"], linhas, vazio="N/D")


def depara() -> Tab:
    """Quais linhas de cada banco formam cada setor comum."""
    c = crb.cfg()
    limpa = lambda n: titulo(n[8:]) + " (setor público)" if n.startswith("publico/") else titulo(n)
    linhas = []
    for bloco, nome in (("setores", "Carteira corporativa"), ("outros", "Fora da carteira corporativa")):
        linhas.append(Linha(nome, estilo="grp"))
        for s in c[bloco].values():
            linhas.append(Linha(s["nome"], [Cel(", ".join(limpa(n) for n in s[b]) if s.get(b) else None, "txt") for b in crb.bancos()], "recuo"))
    return Tab("Setor", [quadros.CURTO[b] for b in crb.bancos()], linhas, vazio="não separa")


def arquivos(S: Setores) -> list[tuple[str, str, str, str]]:
    """(banco, data-base, título, url) do último arquivo de cada banco."""
    out = []
    for b in crb.bancos():
        a = S.arquivos.get((b, S.tris(b)[-1]))
        if a:
            out.append((quadros.NOMES[b], data_base(a["tri"]), a["titulo"], a["url"]))
    return out


def extras(S: Setores, bs: list[str], freq: str) -> list[tuple[str, str, Tab]]:
    """Tabelas que acompanham O que entra na CRB: (nome da aba, título do slide, tabela)."""
    tri = S.comuns(bs, freq)[-1]
    cotas = sum(S.perimetro.get((b, tri, "securitizacao")) or 0 for b in bs)
    difere = [b for b in crb.bancos() if (p := S.problematicos(b, t := S.tris(b)[-1], TOTAL)) and (c := S.perimetro.get((b, t, "problematicos"))) and abs(p / c - 1) > .005]
    return [("Composição em R$", f"Cotas de FIDC, CRI e CRA somam {_bi(cotas)} fora da CRB em {data_base(tri)}", composicao(S, bs, freq)),
            ("Conferência com a CR1", "Os setores somam o total da CRB nos cinco bancos" + (f", e os problemáticos diferem da CR1 no {nomes(difere)}" if difere else ""), conferencias(S)),
            ("De-para dos setores", "Linhas de cada banco que compõem cada setor", depara())]


def ressalvas() -> list[str]:
    """Quebras e movimentos suspeitos de todos os bancos, para a vista O que entra na CRB."""
    c = crb.cfg()
    return [f"{q['chave']}: {q['motivo']}." for q in c["quebras"]] + [f"{a['chave']}: {a['texto']}." for a in c["alertas"]] + [
        "Problemáticos até dez/21: a tabela trazia operações com atraso acima de 90 dias. O conceito de ativos problemáticos, mais amplo, entrou em mar/22, "
        "e por isso o índice começa em 2022.",
        "Res. CMN 4.966: desde mar/25, os ativos problemáticos seguem essa norma. A linha tracejada marca a mudança nos gráficos.",
        "Santander e BTG: o Santander abre os problemáticos por setor desde dez/22, e o BTG publica a tabela por setor desde dez/24.",
        "Porte das empresas: nenhum banco cruza setor com porte, de modo que a tabela reúne grandes, médias e pequenas empresas."]
