"""Conteúdo do setorial de seguros, montado uma vez para a tela, o PowerPoint e o Excel.

``utils/susep_seguros.py`` calcula; aqui os números viram gráficos, tabelas e comentários descritos em
estruturas simples. Quem desenha (Plotly em ``tabs/seguros.py`` e gráfico nativo em ``utils/seguros_pptx.py``)
não refaz conta nem escolhe cor, então tela e arquivo não divergem.

O formato segue o setorial da área; só a paleta muda: laranja, preto e cinzas. Os comentários são regras fixas
sobre os números, sem modelo de linguagem.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from itertools import product
from math import floor, log10
import re
from textwrap import shorten

import pandas as pd

from utils import susep_seguros as S

LARANJA, PRETO, GRAFITE, CINZA, PRATA, GELO = "EC7000", "1A1A1A", "595959", "8C8C8C", "BFBFBF", "E3E3E3"
CINZA_CLARO, NEVOA, PESSEGO, LARANJA_ESCURO, BRANCO = "A6A6A6", "D9D9D9", "F8CBA0", "C24E00", "FFFFFF"
COR_RAMO = {"Automóvel": PRETO, "Pessoas Coletivo": LARANJA, "Patrimonial": GRAFITE, "Pessoas Individual": CINZA_CLARO,
            "Demais": NEVOA, "Rural": PRETO, "Habitacional": LARANJA, "Riscos Financeiros": GRAFITE,
            "Transportes": PRATA, "Responsabilidades": CINZA, "Demais 2": GELO}
TRIOS = (("Automóvel", "Pessoas Coletivo", "Patrimonial"), ("Pessoas Individual", "Rural", "Habitacional"),
         ("Riscos Financeiros", "Transportes", "Responsabilidades"))
DEFINICOES = (
    ("Prêmios Ganhos", "Prêmios Emitidos (+/-) Variação de Provisões Técnicas"),
    ("Mg Seguros", "Prêmios Ganhos (-) Sinistros (+/-) Res. Resseguros (-) Comissões"),
    ("Resseguros", "Res. Resseguros / Prêmios Ganhos"),
)
NOTAS_RAMOS = (
    ("Automóvel", "Casco, Responsabilidade Civil e Assistência"),
    ("Pessoas Coletivo (contratação pelas empresas)",
     "Prestamista (ex Habitacional e Rural), Vida em Grupo, Acidentes Pessoais, Funeral e Doenças Graves"),
    ("Patrimonial", S.DESCRICAO["Patrimonial"]), ("Pessoas Individual", S.DESCRICAO["Pessoas Individual"]),
)
NOTA_SALTO = "† O prêmio mais que dobrou em um ano. O salto pode refletir incorporação ou transferência de carteira."


# =============================================================================
# FORMATOS
# =============================================================================

FORMATOS = {"0": "#,##0", "1": "#,##0.0", "0%": "0%", "1%": "0.0%", "x": '0.0"x"',
            "pp": '+0.0" p.p.";-0.0" p.p.";0.0" p.p."', "+1%": "+0.0%;-0.0%;0.0%"}


def texto(valor, fmt: str = "0") -> str:
    """Número em formato brasileiro; ausência é N/D."""
    if fmt == "texto" or isinstance(valor, str):
        return "" if valor is None else str(valor)
    if valor is None or pd.isna(valor):
        return "N/D"
    casas, sufixo, escala = {"0": (0, "", 1), "1": (1, "", 1), "0%": (0, "%", 100), "1%": (1, "%", 100),
                             "x": (1, "x", 1), "pp": (1, " p.p.", 100), "+1%": (1, "%", 100)}[fmt]
    numero = round(float(valor) * escala, casas) + 0.0  # +0.0 tira o sinal de −0,0
    corpo = f"{abs(numero):,.{casas}f}".translate(str.maketrans(",.", ".,"))
    sinal = "-" if numero < 0 else "+" if fmt in ("pp", "+1%") and numero > 0 else ""
    return f"{sinal}{corpo}{sufixo}"


def _lista(serie) -> list:
    return [None if pd.isna(v) else float(v) for v in serie]


# =============================================================================
# GRÁFICOS
# =============================================================================


@dataclass
class Serie:
    nome: str
    valores: list
    cor: str
    tipo: str = "coluna"      # coluna | linha
    eixo: int = 1             # 1 = visível à esquerda; 2 = oculto, só posiciona a linha
    traco: str = "solido"     # solido | tracejado | nenhum
    marcador: bool = False
    fmt: str = "0"
    pos: list | str = "t"     # t | b | l | r | ctr | outEnd, um para todos ou por ponto
    caixa: str | None = None  # fundo do rótulo
    cor_rotulo: str = PRETO
    cor_negativo: str | None = None
    negrito: bool = False
    legenda: bool = True
    rotular: set | None = None  # posições com rótulo; None = todas
    espessura: float = 1.75

    def posicao(self, i: int) -> str:
        return self.pos if isinstance(self.pos, str) else self.pos[i]


@dataclass
class Grafico:
    chave: str
    titulo: str
    categorias: list[str]
    series: list[Serie]
    eixo: tuple[float, float, float, float]  # mínimo, máximo, passo e último valor escrito no eixo
    eixo2: tuple[float, float] | None = None
    fmt_eixo: str = "0"
    mostrar_eixo: bool = True
    empilhado: bool = False
    inclinar: bool = False
    legenda_lateral: bool = False
    nota: str = ""

    def tabela(self) -> pd.DataFrame:
        """Os números desenhados, para o Excel: série por linha e período por coluna."""
        return pd.DataFrame({s.nome: s.valores for s in self.series}, index=self.categorias).T


def _claro(cor: str) -> bool:
    r, g, b = (int(cor[i:i + 2], 16) for i in (0, 2, 4))
    return .299 * r + .587 * g + .114 * b > 125


def _sobre(cor: str) -> str:
    """Cor do rótulo que se lê sobre a coluna."""
    return PRETO if _claro(cor) else BRANCO


def _passo(maximo: float, divisoes: int = 5) -> float:
    base = 10 ** floor(log10(maximo / divisoes))
    return next(m * base for m in (1, 2, 2.5, 5, 10) if maximo / (m * base) <= divisoes)


def _eixo_colunas(maximo: float, ocupar: float) -> tuple[float, float, float, float]:
    """Colunas até a fração ``ocupar`` da altura; o que sobra em cima é da linha flutuante."""
    passo = _passo(maximo)
    return 0.0, maximo / ocupar, passo, floor(maximo / passo) * passo


def _faixa(valores: list, base: float, topo: float) -> tuple[float, float]:
    """Limites do eixo oculto que põem a linha entre as frações ``base`` e ``topo`` da altura."""
    v = [x for x in valores if x is not None]
    if not v:
        return 0.0, 1.0
    menor, maior = min(v), max(v)
    amplitude = (maior - menor) or abs(maior) or 1.0
    escala = amplitude / (topo - base)
    return menor - base * escala, menor - base * escala + escala


def _reta(valores: list, altura: float) -> tuple[float, float]:
    """Eixo oculto tão amplo que a linha vira uma reta na altura pedida, com os rótulos ligados ao valor real."""
    v = [abs(x) for x in valores if x is not None]
    escala = (max(v) if v else 1.0) * 1e4 or 1.0
    return -altura * escala, (1 - altura) * escala


def _afastar_rotulos(series: list[Serie], eixo: tuple) -> None:
    """Escolhe, ponto a ponto, rótulo acima ou abaixo da linha para que os números não se cubram."""
    amplitude = eixo[1] - eixo[0]
    distancia, altura = .08 * amplitude, .095 * amplitude
    posicoes = [[] for _ in series]
    for i in range(len(series[0].valores)):
        pontos = [(k, s.valores[i]) for k, s in enumerate(series) if s.valores[i] is not None]
        melhor, menor_custo = None, float("inf")
        for lados in product("tb", repeat=len(pontos)):
            centros = [v + (distancia if lado == "t" else -distancia) for (_, v), lado in zip(pontos, lados)]
            custo = sum(.02 for (k, _), lado in zip(pontos, lados) if lado != series[k].pos)
            for a, ca in enumerate(centros):
                custo += sum(max(0, 1 - abs(ca - cb) / altura) * 2 for cb in centros[a + 1:])
                custo += sum(max(0, 1 - abs(ca - v) / (altura / 2)) for b, (_, v) in enumerate(pontos) if b != a)
                custo += max(0, eixo[0] + altura - ca) / altura * 1.5
            if custo < menor_custo:
                melhor, menor_custo = lados, custo
        escolha = {k: lado for (k, _), lado in zip(pontos, melhor or ())}
        for k, s in enumerate(series):
            posicoes[k].append(escolha.get(k, s.pos))
    for s, p in zip(series, posicoes):
        s.pos = p


def _coluna(nome: str, valores, cor: str, **k) -> Serie:
    return Serie(nome, _lista(valores), cor, pos=k.pop("pos", "ctr"), cor_rotulo=k.pop("cor_rotulo", _sobre(cor)), **k)


def _sem_miudos(series: list[Serie], eixo: tuple) -> list[Serie]:
    """Fatia menor que 3% da altura não comporta número; o valor segue na planilha do gráfico e na dica da tela."""
    for s in series:
        s.rotular = {i for i, v in enumerate(s.valores) if v is not None and abs(v) >= .03 * (eixo[1] - eixo[0])}
    return series


def _total(valores, fmt: str = "0") -> Serie:
    return Serie("Total", _lista(valores), PRETO, "linha", traco="nenhum", fmt=fmt, negrito=True, legenda=False)


def _yoy(nome: str, valores: pd.Series, periodos: list[S.Periodo]) -> Serie:
    """Crescimento anual. O acumulado do ano fica sem ponto, como no setorial: a taxa dele está nos destaques."""
    v = [x if p.fechado else None for x, p in zip(_lista(valores), periodos)]
    return Serie(nome, v, GRAFITE, "linha", 2, "tracejado", True, "1%", cor_rotulo=GRAFITE,
                 cor_negativo=LARANJA_ESCURO, negrito=True)


def anos_premios(dados: dict) -> list[S.Periodo]:
    return S.periodos_anuais(dados["fim"], S.ultimo_ano(dados["fim"]) - 9)


def anos_balanco(dados: dict) -> list[S.Periodo]:
    return S.periodos_anuais(dados["fim"], S.ultimo_ano(dados["fim"]) - 8)


def _rotulos_saldo(periodos: list[S.Periodo]) -> list[str]:
    return [p.rotulo if p.fechado else S.mes_curto(p.fim) for p in periodos]


def grafico_premios(dados: dict) -> Grafico:
    periodos = anos_premios(dados)
    q = S.premios_por_ramo(dados, periodos) / 1e9
    blocos = q.loc[list(S.PRINCIPAIS)].copy()
    blocos.loc["Demais"] = q.drop(index=list(S.PRINCIPAIS)).sum()
    yoy = _yoy("Seguros YoY", S.crescimento(S.premios_por_ramo, dados, periodos), periodos)
    eixo = _eixo_colunas(q.sum().max(), .68)
    return Grafico("premios", "Seguros - Prêmios Emitidos - R$ Bi", list(q), [
        *_sem_miudos([_coluna(n, blocos.loc[n], COR_RAMO[n]) for n in blocos.index], eixo), _total(q.sum()), yoy],
        eixo, _faixa(yoy.valores, .82, .93), empilhado=True)


def grafico_demais(dados: dict) -> Grafico:
    q = S.premios_por_ramo(dados, anos_premios(dados)).drop(index=list(S.PRINCIPAIS)) / 1e9
    eixo = _eixo_colunas(q.sum().max(), .9)
    return Grafico("demais", "Demais Seguros - Prêmios Emitidos - R$ Bi", list(q), [
        *_sem_miudos([_coluna(n, q.loc[n], COR_RAMO[n]) for n in q.index], eixo), _total(q.sum())], eixo, empilhado=True)


def grafico_receitas(dados: dict) -> Grafico:
    periodos = anos_premios(dados)
    q = S.receitas_totais(dados, periodos) / 1e9
    yoy = _yoy("Mercado SUSEP YoY", S.crescimento(S.receitas_totais, dados, periodos), periodos)
    cores = {"Seguros": PRETO, "Previdência": LARANJA, "Capitalização": PRATA}
    return Grafico("receitas", "Mercado SUSEP: Receitas Totais - R$ Bi", list(q), [
        *[_coluna(n, q.loc[n], c) for n, c in cores.items()], _total(q.sum()), yoy],
        _eixo_colunas(q.sum().max(), .75), _reta(yoy.valores, .91), empilhado=True)


def grafico_receitas_simples(dados: dict) -> Grafico:
    q = S.receitas_totais(dados, anos_premios(dados)).sum() / 1e9
    return Grafico("receitas_simples", "Mercado SUSEP: Receitas Totais - R$ Bi", list(q.index), [
        _coluna("Receitas totais", q, CINZA_CLARO, pos="outEnd", cor_rotulo=PRETO, negrito=True, legenda=False)],
        _eixo_colunas(q.max(), .88))


def grafico_previdencia(dados: dict) -> Grafico:
    periodos = anos_premios(dados)
    q = S.previdencia(dados, periodos) / 1e9
    yoy = _yoy("Previdência YoY", S.crescimento(S.previdencia, dados, periodos), periodos)
    return Grafico("previdencia", "Previdência - Receitas de Contribuições - R$ Bi", list(q), [
        _coluna("VGBL", q.loc["VGBL"], LARANJA), _coluna("PGBL", q.loc["PGBL"], PESSEGO), _total(q.sum()), yoy],
        _eixo_colunas(q.sum().max(), .68), _faixa(yoy.valores, .8, .92), empilhado=True,
        nota=f"O total inclui a previdência tradicional (R$ {texto(q.loc['PrevTrad'].iloc[-1], '1')} bi em {q.columns[-1]}).")


def grafico_indices(dados: dict) -> Grafico:
    periodos = anos_balanco(dados)
    q = S.balanco_mercado(dados, periodos)
    series = [Serie("Combinado", _lista(q.combinado), PRETO, "linha", fmt="0%"),
              Serie("Combinado Ampliado", _lista(q.combinado_ampliado), CINZA, "linha", fmt="0%", pos="b", cor_rotulo=GRAFITE),
              Serie("Sinistralidade", _lista(q.sinistralidade), LARANJA, "linha", fmt="0%", cor_rotulo=LARANJA_ESCURO),
              Serie("Comissionamento", _lista(q.comissionamento), GRAFITE, "linha", fmt="0%")]
    eixo = (.15, 1.33, .25, 1.15)
    _afastar_rotulos(series, eixo)
    pg = _lista(q.premios_ganhos / 1e9)
    caixas = Serie("Prêmios Ganhos (R$ Bi)", pg, GRAFITE, "linha", 2, "nenhum", pos="ctr", caixa=GRAFITE,
                   cor_rotulo=BRANCO, negrito=True, legenda=False)
    return Grafico("indices", "Seguradoras - (%) Prêmios Ganhos Seguros", _rotulos_saldo(periodos),
                   [*series, caixas], eixo, _reta(pg, .94), "0%",
                   nota="Caixas: prêmios ganhos, em R$ bi.")


def grafico_ativos(dados: dict) -> Grafico:
    periodos = anos_balanco(dados)
    q = S.balanco_mercado(dados, periodos)
    alav = _lista(q.alavancagem)
    return Grafico("ativos", "Seguradoras - R$ Bi", _rotulos_saldo(periodos), [
        _coluna("Ativos Totais", q.ativo_total / 1e9, PRETO, pos="inEnd", cor_rotulo=BRANCO, caixa=PRETO),
        _coluna("PL Total", q.pl / 1e9, LARANJA, pos="outEnd", cor_rotulo=GRAFITE),
        Serie("Ativo / PL", alav, CINZA, "linha", 2, marcador=True, fmt="x", cor_rotulo=GRAFITE)],
        _eixo_colunas(q.ativo_total.max() / 1e9, .74), _faixa(alav, .8, .9))


def grafico_pla_cmr(dados: dict) -> Grafico:
    q = S.pla_cmr(dados)
    v = _lista(q)
    maximo, minimo, ultimo = v.index(max(v)), v.index(min(v)), len(v) - 1
    piso, teto = floor(min(v) * 5 - 1) / 5, floor(max(v) * 5 + 1.5) / 5
    return Grafico("pla_cmr", "PLA / CMR", [S.mes_curto(m) for m in q.index], [
        Serie("PLA / CMR", v, PRETO, "linha", fmt="0%", negrito=True, rotular={maximo, minimo, ultimo},
              pos=["b" if i == minimo or (i == ultimo and v[-1] < v[-2]) else "t" for i in range(len(v))], espessura=2.25)],
        (piso, teto, .2, teto), fmt_eixo="0%", inclinar=True)


def grafico_resultado(dados: dict) -> Grafico:
    periodos = anos_balanco(dados)
    q = S.balanco_mercado(dados, periodos)
    total = q.operacional / 1e9
    roe = _lista(q.roe)
    return Grafico("resultado", "Seguradoras - Composição Res. Operacional - R$ Bi", _rotulos_saldo(periodos), [
        _coluna("Res. Seguros", q.resultado_seguros / 1e9, PRETO),
        _coluna("Res. Previdência", q.previdencia / 1e9, LARANJA),
        _coluna("Res. Fin. e Patrimonial", q.fin_patrimonial / 1e9, NEVOA),
        Serie("Res. Operacional", _lista(total), GRAFITE, "linha", traco="nenhum", marcador=True, caixa=GRAFITE,
              cor_rotulo=BRANCO, negrito=True),
        Serie("ROE*", roe, PRETO, "linha", 2, "tracejado", True, "0%", cor_rotulo=GRAFITE)],
        _eixo_colunas(total.max(), .66), _faixa(roe, .82, .93), empilhado=True, nota=S.NOTA_ROE)


def graficos_ramo(dados: dict, ramo: str, trimestral: bool) -> tuple[Grafico, Grafico]:
    """O card do ramo: prêmios ganhos com a margem por cima e, embaixo, as linhas de índices."""
    if trimestral:
        periodos = S.trimestres(dados["fim"])
    else:
        periodos = [p for p in anos_premios(dados) if p.fechado]
    q = S.indices_por_ramo(dados, periodos)[ramo]
    sufixo = f"{'tri' if trimestral else 'ano'}_{ramo.lower().replace(' ', '_')}"
    pg, margem = q.pg / 1e9, _lista(q.margem)
    cima = Grafico(f"pg_{sufixo}", ramo, list(q.index), [
        _coluna("Prêmios Ganhos", pg, COR_RAMO[ramo], fmt="1" if pg.max() < 20 else "0", pos="outEnd",
                cor_rotulo=PRETO, negrito=True),
        Serie("Mg Seguros / PG", margem, GRAFITE, "linha", 2, "tracejado", fmt="0%", cor_rotulo=GRAFITE, espessura=1.0)],
        _eixo_colunas(pg.max(), .6), _faixa(margem, .8, .9), mostrar_eixo=False)
    res = _lista(q.resseguro)
    series = [Serie("Sinistralidade", _lista(q.sinistralidade), LARANJA, "linha", fmt="0%", cor_rotulo=LARANJA_ESCURO, espessura=1.25),
              Serie("Comissionamento", _lista(q.comissionamento), PRETO, "linha", fmt="0%", espessura=1.25),
              Serie("Resseguros", res, CINZA, "linha", fmt="1%" if max(abs(v) for v in res if v is not None) < .1 else "0%",
                    pos="b", cor_rotulo=GRAFITE, espessura=1.25)]
    v = [x for s in series for x in s.valores if x is not None]
    folga = (max(v) - min(v)) * .16
    eixo = (min(v) - 1.7 * folga, max(v) + folga, .25, max(v) + folga)
    _afastar_rotulos(series, eixo)
    return cima, Grafico(f"ind_{sufixo}", "", list(q.index), series, eixo, fmt_eixo="0%", mostrar_eixo=False)


def grafico_companhia(ficha: S.Ficha) -> Grafico:
    i = ficha.indicadores
    pg, ll = i.loc["premios_ganhos"] / 1e6, i.loc["lucro_liquido"] / 1e6
    linhas = [("Índice de Sinistralidade", "sinistralidade", LARANJA, "l"), ("Índice Combinado", "combinado", GRAFITE, "r"),
              ("Índice Combinado Ampliado", "combinado_ampliado", CINZA, "l")]
    indices = [Serie(n, _lista(i.loc[c]), cor, "linha", 2, marcador=True, fmt="0%", pos=pos, caixa=cor,
                     cor_rotulo=_sobre(cor) if cor != CINZA else BRANCO, negrito=True) for n, c, cor, pos in linhas
               if i.loc[c].notna().any()]  # quem não tem prêmio ganho não tem índice
    valores = [v for s in indices for v in s.valores if v is not None]
    maior = max(float(pg.max()), float(ll.max()), 1.0) if pg.notna().any() else 1.0
    menor = min(0.0, float(ll.min())) if ll.notna().any() else 0.0
    return Grafico("companhia", "Lucro, prêmios ganhos e índices - R$ MM", ficha.rotulos, [
        _coluna("Lucro Líquido", ll, PRATA, pos="outEnd", cor_rotulo=PRETO, caixa=PRATA),
        _coluna("Prêmios Ganhos", pg, PRETO, cor_rotulo=BRANCO, caixa=PRETO), *indices],
        (menor * 1.2, maior * 1.12, maior, 0), _faixa(valores, .42, .95) if valores else None,
        mostrar_eixo=False, legenda_lateral=True)


# =============================================================================
# TABELAS
# =============================================================================


@dataclass
class Coluna:
    rotulo: str
    fmt: str = "texto"
    grupo: str = ""
    largura: float = 1.0
    calor: bool = False
    esquerda: bool = False
    divisa: bool = False  # abre um novo bloco: respiro à esquerda
    sinal: int = 0        # +1: alta é melhora; −1: alta é piora


@dataclass
class Linha:
    valores: list
    estilo: str = ""      # total | faixa | negrito | sub | corte (régua laranja embaixo)
    dica: str = ""


@dataclass
class Tabela:
    chave: str
    titulo: str
    colunas: list[Coluna]
    linhas: list[Linha]
    notas: list[str] = field(default_factory=list)
    negativo_laranja: bool = False

    def quadro(self) -> pd.DataFrame:
        nomes = [f"{c.grupo} · {c.rotulo}" if c.grupo else c.rotulo for c in self.colunas]
        return pd.DataFrame([linha.valores for linha in self.linhas], columns=nomes)


def calor(valor, maximo) -> str | None:
    """Fundo da célula no mapa de calor: do branco ao laranja claro, proporcional ao maior da coluna."""
    if valor is None or pd.isna(valor) or not maximo or valor <= 0:
        return None
    t = min(1.0, valor / maximo) ** 1.3
    if t < .12:
        return None
    alvo = (0xF6, 0xB2, 0x6B)
    return "".join(f"{round(255 + (c - 255) * t):02X}" for c in alvo)


def celula_formatada(t: Tabela, linha: Linha, c: Coluna, v) -> tuple[str, str, bool]:
    """(texto, cor, negrito) de uma célula: a mesma regra na tela e no arquivo."""
    fmt = linha.dica if c.fmt == "linha" else c.fmt
    vazio = v is None or (not isinstance(v, str) and v != v)
    escrito = "" if v is None else texto(v, fmt)
    negativo = escrito.startswith("-") and escrito != "--"  # -0,04 p.p. aparece como 0,0 e fica neutro
    cor = LARANJA_ESCURO if negativo and t.negativo_laranja else PRETO
    forte = "negrito" in linha.estilo
    if c.sinal and not vazio and round(v, 3) != 0:
        melhora = (v > 0) == (c.sinal > 0)
        escrito = ("▲ " if v > 0 else "▼ ") + escrito.lstrip("+-")
        cor, forte = (PRETO if melhora else LARANJA_ESCURO), True
    return escrito, cor, forte


def maximo_calor(tabela: Tabela, i: int) -> float:
    return max((l.valores[i] for l in tabela.linhas if l.estilo != "total" and l.valores[i] is not None
                and pd.notna(l.valores[i])), default=0)


def _dica_grupo(dados: dict, grupo: str) -> str:
    membros = S.composicao_grupo(dados, grupo)
    return "; ".join(membros) if len(membros) > 1 else ""


def _notas_grupos(dados: dict, grupos: list[str]) -> list[str]:
    """Explica os grupos cujo nome oficial não aparece no nome de nenhuma companhia (ex.: Talanx)."""
    partes = []
    for g in grupos:
        membros = S.composicao_grupo(dados, g)
        if membros and not any(S.nome_grupo(g).split()[0].lower() in m.lower() for m in membros):
            partes.append(f"{S.nome_grupo(g)}: {', '.join(membros[:4])}")
    return [f"Composição dos grupos conforme o cadastro da Susep. {'; '.join(partes)}."] if partes else \
        ["Composição dos grupos conforme o cadastro da Susep."]


def _saltou(r) -> bool:
    return pd.notna(r.variacao) and r.variacao > 1 and r.share > .005


def _linhas_participacao(dados: dict, q: pd.DataFrame, campos: list[str]) -> list[Linha]:
    linhas = []
    for posicao, (grupo, r) in enumerate(q.iterrows(), 1):
        valores = [r[c] / 1e9 if c == "pe" else r[c] for c in campos]
        if grupo in ("Demais", "Total"):
            linhas.append(Linha(["--" if grupo == "Demais" else "", grupo, *valores], "total" if grupo == "Total" else ""))
        else:
            linhas.append(Linha([posicao, S.nome_grupo(grupo) + (" †" if _saltou(r) else ""), *valores],
                                dica=_dica_grupo(dados, grupo)))
    return linhas


def _notas_participacao(dados: dict, q: pd.DataFrame) -> list[str]:
    corpo = q.drop(index=["Demais", "Total"])
    return _notas_grupos(dados, list(corpo.index[:10])) + ([NOTA_SALTO] if corpo.apply(_saltou, axis=1).any() else [])


def tabela_participacao(dados: dict, p: S.Periodo, n: int = 25) -> Tabela:
    q = S.participacao(dados, p, n)
    baldes = [*S.BALDES.values(), "Outros"]
    return Tabela(f"share_{p.rotulo}", f"Market Share Seguros – Prêmios Emitidos - {p.rotulo}", [
        Coluna("#", "0", largura=.35), Coluna("Grupo Econômico", largura=2.6, esquerda=True),
        Coluna("Prêmios Emitidos Seguros R$ Bi", "1", largura=1.05), Coluna("Market Share Total", "0%"),
        *[Coluna(b, "0%", "Market Share Ramos", 1.18 if b == "Patrimonial" else 1.0, calor=True, divisa=i == 0) for i, b in enumerate(baldes)]],
        _linhas_participacao(dados, q, ["pe", "share", *[f"share_{b}" for b in baldes]]), _notas_participacao(dados, q))


def tabela_variacao(dados: dict, p: S.Periodo, n: int = 25) -> Tabela:
    q = S.participacao(dados, p, n)
    return Tabela(f"delta_{p.rotulo}", f"Market Share e Variação – Prêmios Emitidos - {p.rotulo}", [
        Coluna("#", "0", largura=.35), Coluna("Grupo Econômico", largura=2.5, esquerda=True),
        Coluna("Prêmios Emitidos Seguros R$ Bi", "1", largura=1.1),
        Coluna(f"Var. vs {p.ano_antes.rotulo}", "+1%", largura=1.1),
        Coluna("Market Share Total", "1%"), Coluna(f"Δ Share vs {p.ano_antes.rotulo}", "pp", largura=1.2)],
        _linhas_participacao(dados, q, ["pe", "variacao", "share", "delta_share"]), _notas_participacao(dados, q),
        negativo_laranja=True)


def tabela_composicao(dados: dict, p: S.Periodo, n: int = 25) -> Tabela:
    q = S.participacao(dados, p, n)
    baldes = [*S.BALDES.values(), "Outros"]
    return Tabela(f"mix_{p.rotulo}", "(%) Prêmios Emitidos / Prêmios Totais – Composição das Receitas (PE) por Ramos "
                  f"para as Principais Seguradoras - {p.rotulo}", [
        Coluna("#", "0", largura=.35), Coluna("Grupo Econômico", largura=2.6, esquerda=True),
        Coluna("Prêmios Emitidos Seguros R$ Bi", "1", largura=1.05),
        *[Coluna(b, "0%", "(%) Prêmios Emitidos", 1.18 if b == "Patrimonial" else 1.0, calor=True, divisa=i == 0) for i, b in enumerate(baldes)],
        Coluna("Pessoas", "0%", divisa=True), Coluna("Danos", "0%")],
        _linhas_participacao(dados, q, ["pe", *[f"mix_{b}" for b in baldes], "mix_Pessoas", "mix_Danos"]),
        _notas_participacao(dados, q))


def tabela_concentracao(dados: dict) -> Tabela:
    """Top 5, top 10 e HHI no total e por ramo, contra o mesmo período do ano anterior."""
    p = S.acumulado(dados["fim"])
    a, b = p.ano_antes.rotulo, p.rotulo
    linhas = []
    for ramo, q in S.concentracao(dados, [p.ano_antes, p]).items():
        x, y = q.loc[a], q.loc[b]
        linhas.append(Linha(["Total Seguros" if ramo == "Total" else ramo, y.grupos, x.top5, y.top5, y.top5 - x.top5,
                             x.top10, y.top10, y.top10 - x.top10, x.hhi, y.hhi], "negrito" if ramo == "Total" else ""))
    return Tabela("concentracao", f"Concentração dos Prêmios Emitidos por Ramo - {b} vs {a}", [
        Coluna("Ramo", largura=2, esquerda=True), Coluna("Grupos", "0"),
        Coluna(a, "1%", "5 maiores", divisa=True), Coluna(b, "1%", "5 maiores"), Coluna("Δ", "pp", "5 maiores", 1.2),
        Coluna(a, "1%", "10 maiores", divisa=True), Coluna(b, "1%", "10 maiores"), Coluna("Δ", "pp", "10 maiores", 1.2),
        Coluna(a, "0", "HHI", divisa=True), Coluna(b, "0", "HHI")], linhas,
        ["HHI = soma dos quadrados das participações, de 0 a 10.000. Quanto maior, mais concentrado.",
         "Por grupo econômico, com a composição atual do cadastro da Susep em todos os períodos."])


def grafico_concentracao(dados: dict) -> Grafico:
    q = S.concentracao(dados, anos_premios(dados))["Total"]
    series = [Serie("5 maiores", _lista(q.top5), LARANJA, "linha", marcador=True, fmt="0%", cor_rotulo=LARANJA_ESCURO),
              Serie("10 maiores", _lista(q.top10), PRETO, "linha", marcador=True, fmt="0%")]
    return Grafico("concentracao_ano", "Seguros - Participação dos Maiores Grupos em Prêmios Emitidos", list(q.index), series,
                   (0, 1, .2, 1), fmt_eixo="0%")


def tabela_modelos(dados: dict, n: int = 20) -> Tabela:
    """Os modelos de negócio lado a lado e, dentro de cada um, os maiores grupos."""
    p = S.acumulado(dados["fim"])
    q = S.modelos_negocio(dados, p)
    maiores, campos = set(q.index[:n]), ["pe", "variacao", "comissao_pe", "sinistralidade", "comissionamento", "resseguro", "margem"]
    total = q.pe.sum()
    soma = q.drop(columns=["modelo", "peso"])
    por_modelo = S.indices_modelo(soma.groupby(q.modelo).sum())
    por_grupo = S.indices_modelo(soma)

    def valores(r):
        return [r.pe / 1e9, r.variacao, r.pe / total, *[r[c] for c in campos[2:]]]

    linhas = []
    for modelo in S.MODELOS:
        if modelo not in por_modelo.index:
            continue
        do_modelo = q[q.modelo == modelo]
        linhas.append(Linha([f"{modelo} ({len(do_modelo)} grupos)", None, *valores(por_modelo.loc[modelo])], "negrito"))
        for grupo in [g for g in do_modelo.index if g in maiores]:
            r = por_grupo.loc[grupo]
            linhas.append(Linha([S.nome_grupo(grupo) + (" †" if r.variacao > 1 else "") + (" ‡" if r.capitalizado > .2 else ""), do_modelo.peso[grupo], *valores(r)], "sub"))
    linhas.append(Linha(["Total Seguros", None, *valores(S.indices_modelo(soma.sum().to_frame().T).iloc[0])], "total"))
    notas = [f"O modelo é o bloco com mais de {texto(S.CORTE_MODELO, '0%')} dos prêmios do grupo no período: automóvel, pessoas "
             "(coletivo e individual) ou danos exceto auto. Sem bloco acima do corte, o grupo é diversificado. "
             f"Aparecem os {n} maiores grupos; o subtotal soma todos."]
    if any("‡" in str(l.valores[0]) for l in linhas):
        notas.append("‡ Mais de 20% do prêmio é de seguros em regime de capitalização. Ele fica fora do PG por ramo, mas a comissão entra: "
                     "comissionamento e margem sobre o PG saem distorcidos. Para comparar, use comissões sobre PE.")
    if any("†" in str(l.valores[0]) for l in linhas):
        notas.append(NOTA_SALTO)
    return Tabela("modelos", f"Modelos de Negócio - {p.rotulo}", [
        Coluna("Modelo e Grupo Econômico", largura=2.6, esquerda=True), Coluna("Peso do bloco", "0%", largura=.9),
        Coluna("Prêmios Emitidos R$ Bi", "1", divisa=True), Coluna(f"Var. vs {p.ano_antes.rotulo}", "+1%", largura=1.1),
        Coluna("Market Share", "1%"), Coluna("Comissões / PE", "0%", largura=1.1),
        Coluna("Sinistralidade", "0%", "(%) Prêmios Ganhos", 1.1, divisa=True), Coluna("Comissionamento", "0%", "(%) Prêmios Ganhos", 1.3), Coluna("Resseguros", "0%", "(%) Prêmios Ganhos"),
        Coluna("Mg Seguros", "0%", "(%) Prêmios Ganhos")], linhas, notas, negativo_laranja=True)


def tabela_previdencia(dados: dict, p: S.Periodo, n: int = 10) -> Tabela:
    q = S.participacao_previdencia(dados, p, n)
    linhas = []
    for i, (grupo, r) in enumerate(q.iterrows(), 1):
        especial = grupo in ("Demais", "Total")
        linhas.append(Linha(
            ["" if grupo == "Total" else "--" if grupo == "Demais" else i, grupo if especial else S.nome_grupo(grupo),
             r.contribuicao / 1e9, r.share_contribuicao, r.share_VGBL, r.share_PGBL, r.provisoes / 1e9, r.share_provisoes],
            "total" if grupo == "Total" else "corte" if i == 5 else "", "" if especial else _dica_grupo(dados, grupo)))
    return Tabela(f"prev_{p.rotulo}", f"Market Share Previdência – Contribuições e Provisões – R$ Bi - {p.rotulo}", [
        Coluna("#", "0", largura=.35), Coluna("Grupo Econômico", largura=2.2, esquerda=True),
        Coluna("Contribuições PGBL e VGBL R$ Bi", "1", largura=1.25), Coluna("Market Share Contribuições", "0%", largura=1.25),
        Coluna("Market Share VGBL", "0%"), Coluna("Market Share PGBL", "0%"),
        Coluna("Provisões Previdência R$ Bi", "0", largura=1.2, divisa=True),
        Coluna("(%) Share Provisões Previdência", "0%", largura=1.2)], linhas,
        ["Provisões: VGBL e previdência complementar aberta, na posição do fim do período."]
        + _notas_grupos(dados, list(q.index[:n])))


def tabela_resumo_trimestral(dados: dict) -> Tabela:
    """Último trimestre contra o mesmo trimestre do ano anterior, por ramo."""
    atual = S.trimestres(dados["fim"], 1)[0]
    antes = atual.ano_antes
    a, b = S.nome_trimestre(antes), S.nome_trimestre(atual)
    q = S.indices_por_ramo(dados, [antes, atual])
    blocos = (("Sinistralidade", "sinistralidade", -1), ("Comissionamento", "comissionamento", -1),
              ("Resseguros", "resseguro", 1), ("Mg Seguros / PG", "margem", 1))
    colunas = [Coluna("Ramo", largura=1.9, esquerda=True),
               Coluna(a, "1", "Prêmios Ganhos - R$ Bi", divisa=True), Coluna(b, "1", "Prêmios Ganhos - R$ Bi"),
               Coluna("Var.", "+1%", "Prêmios Ganhos - R$ Bi", 1.1, sinal=1)]
    for nome, _, sinal in blocos:
        colunas += [Coluna(a, "0%", nome, divisa=True), Coluna(b, "0%", nome), Coluna("Δ", "pp", nome, 1.2, sinal=sinal)]
    linhas = []
    for ramo, t in q.items():
        x, y = t.iloc[0], t.iloc[1]
        valores = [ramo, x.pg / 1e9, y.pg / 1e9, S.variacao(y.pg, x.pg)]
        for _, campo, _ in blocos:
            valores += [x[campo], y[campo], y[campo] - x[campo]]
        linhas.append(Linha(valores, "total" if ramo == "Total" else ""))
    return Tabela("resumo_trimestral", f"Resumo do Trimestre – {b} vs {a}", colunas, linhas,
                  ["▲▼ em laranja: piora; em preto: melhora. Em sinistralidade e comissionamento, alta é piora.",
                   "O Total soma os ramos. O índice das seguradoras, nos destaques, usa a DRE e fica um pouco diferente."])


def tabela_balanco(ficha: S.Ficha) -> Tabela:
    return _tabela_ficha("balanco", ficha, ficha.balanco, S.BALANCO_LINHAS, ficha.balanco.loc["Total do Ativo"],
                         sem_percentual={"sub"})


def tabela_dre(ficha: S.Ficha) -> Tabela:
    t = _tabela_ficha("dre", ficha, ficha.dre, S.DRE_LINHAS, ficha.dre.loc["Prêmios Ganhos"], sem_percentual=set())
    t.negativo_laranja = True
    t.notas = ["Percentuais sobre os prêmios ganhos. Os custos de aquisição incluem o comissionamento."]
    return t


def _tabela_ficha(chave, ficha, quadro, definicao, base, sem_percentual) -> Tabela:
    colunas = [Coluna(f"{ficha.codigo} - {ficha.nome} | R$ MM", largura=3.2, esquerda=True)]
    for r in ficha.rotulos:
        colunas += [Coluna("R$ MM", "0", r, divisa=True), Coluna("%", "0%", r, .7)]
    linhas = []
    for rotulo, _, estilo in definicao:
        valores = [rotulo]
        for p in quadro:
            v = quadro.at[rotulo, p]
            valores += [v / 1e6, None if estilo in sem_percentual else S._divide(v, base[p])]
        linhas.append(Linha(valores, estilo))
    return Tabela(chave, f"{ficha.codigo} - {ficha.nome}", colunas, linhas)


def _tabela_indicadores(chave, titulo, ficha, itens) -> Tabela:
    linhas = [Linha([rotulo, *[v / 1e6 if fmt in ("0", "1") else v for v in ficha.indicadores.loc[campo]]], estilo, fmt)
              for rotulo, campo, fmt, estilo in itens]
    return Tabela(chave, titulo, [Coluna(titulo, largura=3.2, esquerda=True)] + [Coluna(r, "linha") for r in ficha.rotulos],
                  linhas)


def tabela_indicadores_balanco(ficha: S.Ficha) -> Tabela:
    return _tabela_indicadores("ind_balanco", "Indicadores de Balanço", ficha, [
        ("PLA / CMR", "pla_cmr", "0%", "negrito"), ("PLA", "pla", "0", "sub"), ("CMR", "cmr", "0", "sub"),
        ("Suficiência Capital (R$ mm)", "suficiencia", "1", "negrito"),
        ("Liquidez Gerencial - CX & Aplic. / (Prov - At. Resseg)", "liquidez", "0%", "negrito")])


def tabela_indicadores_dre(ficha: S.Ficha) -> Tabela:
    t = _tabela_indicadores("ind_dre", "Indicadores DRE", ficha, [
        ("Margem de Seguros", "margem_seguros", "1%", "negrito"), ("Índice de Sinistralidade", "sinistralidade", "1%", "sub"),
        ("Índice de Res. Resseguro", "resseguro_pg", "1%", "sub"), ("Índice de Comissionamento", "comissionamento", "1%", "sub"),
        ("Margem Operacional de Seguros", "margem_operacional", "1%", "negrito"),
        ("Índice Combinado", "combinado", "1%", "negrito"), ("Índice Combinado Ampliado", "combinado_ampliado", "1%", "negrito"),
        ("RoE (anualizado)*", "roe", "1%", "faixa")])
    t.notas, t.negativo_laranja = [S.NOTA_ROE], True
    return t


def tabela_desempenho(ficha: S.Ficha) -> Tabela:
    t = _tabela_indicadores("desempenho", "R$ MM", ficha, [
        ("RoE (anualizado)*", "roe", "0%", "negrito"), ("Patrimônio Líquido", "pl", "0", "negrito"),
        ("Liquidez Gerencial", "liquidez", "0%", "negrito"), ("PLA/CMR", "pla_cmr", "0%", "negrito corte-preto"),
        ("Prêmios Ganhos", "premios_ganhos", "0", ""), ("Lucro Líquido", "lucro_liquido", "0", ""),
        ("Margem de Seguros", "margem_seguros", "0%", "pontilhado"), ("Índice de Sinistralidade", "sinistralidade", "0%", "sub"),
        ("Índice de Res. Resseg.", "resseguro_pg", "0%", "sub"), ("Índice de Comissionamento", "comissionamento", "0%", "sub pontilhado"),
        ("Margem Operacional de Seguros", "margem_operacional", "0%", ""), ("Índice Combinado", "combinado", "0%", ""),
        ("Índice Combinado Ampliado", "combinado_ampliado", "0%", "corte-preto"), ("Total do Ativo", "ativo_total", "0", "corte-preto")])
    t.notas, t.negativo_laranja = [S.NOTA_ROE], True
    return t


def _nomes(dados: dict) -> dict:
    return {c: shorten(S.nome_grupo(n), 40, placeholder="…") for c, n in zip(dados["companhias"].coenti, dados["companhias"].noenti)}


def tabela_resseguradoras(dados: dict) -> Tabela:
    p = S.acumulado(S.fim_resseguradoras(dados))
    q, nomes = S.resseguradoras_locais(dados, p), _nomes(dados)
    linhas = [Linha(["" if c == "Total" else i, nomes.get(c, c), r.premios_emitidos / 1e6, r.variacao, r.share, r.sinistralidade,
                     r.combinado, r.lucro_liquido / 1e6, r.pl / 1e6, r.roe, r.pla_cmr], "total" if c == "Total" else "")
              for i, (c, r) in enumerate(q.iterrows(), 1)]
    return Tabela("resseguradoras", f"Resseguradoras Locais - R$ MM - {p.rotulo}", [
        Coluna("#", "0", largura=.35), Coluna("Resseguradora", largura=2.4, esquerda=True),
        Coluna("Prêmios Emitidos", "0"), Coluna(f"Var. vs {p.ano_antes.rotulo}", "+1%", largura=1.1),
        Coluna("Market Share", "0%"), Coluna("Sinistralidade", "0%", "(%) Prêmios Ganhos", 1.1, divisa=True),
        Coluna("Combinado", "0%", "(%) Prêmios Ganhos", 1.1), Coluna("Lucro Líquido", "0", divisa=True),
        Coluna("Patrimônio Líquido", "0"), Coluna("ROE*", "0%"), Coluna("PLA / CMR", "0%")], linhas,
        [S.NOTA_ROE, f"Último mês com balanço de pelo menos 90% das resseguradoras locais: {S.mes_curto(p.fim)}."],
        negativo_laranja=True)


def tabela_cessoes(dados: dict, n: int = 15) -> Tabela:
    periodos = S.periodos_anuais(dados["fim"], S.ultimo_ano(dados["fim"]) - 3)
    return _tabela_cedidos(dados, "cessoes", "Prêmios de Resseguro Cedidos pelas Seguradoras - R$ MM", "Resseguradora",
                           S.cessoes(dados, periodos, n), periodos,
                           ["Inclui resseguradoras locais, admitidas e eventuais. As duas últimas não publicam balanço na Susep."])


def _tabela_cedidos(dados: dict, chave: str, titulo: str, quem: str, q: pd.DataFrame, periodos: list[S.Periodo], notas: list[str]) -> Tabela:
    nomes = _nomes(dados)
    ultimo = periodos[-1].rotulo
    linhas = [Linha([i if c not in ("Demais", "Total") else "--" if c == "Demais" else "", nomes.get(c, c), r.tipo,
                     *[r[p.rotulo] / 1e6 for p in periodos], r[ultimo] / q.at["Total", ultimo]],
                    "total" if c == "Total" else "") for i, (c, r) in enumerate(q.iterrows(), 1)]
    return Tabela(chave, titulo, [
        Coluna("#", "0", largura=.35), Coluna(quem, largura=2.6, esquerda=True), Coluna("Tipo", esquerda=True),
        *[Coluna(p.rotulo, "0", divisa=i == 0) for i, p in enumerate(periodos)],
        Coluna(f"Share {ultimo}", "0%", divisa=True)], linhas, notas)


def _periodos_retrocessao(dados: dict, anos: int) -> list[S.Periodo]:
    """Termina no último mês com balanço das resseguradoras, para dividir a retrocessão pelo prêmio do mesmo período."""
    fim = S.fim_resseguradoras(dados)
    return S.periodos_anuais(fim, max(2015, S.ultimo_ano(fim) - anos + 1))


def tabela_retrocessao(dados: dict) -> Tabela:
    periodos = _periodos_retrocessao(dados, 6)
    q = S.retrocessao(dados, periodos)
    linhas = [Linha([rotulo, *[v / 1e6 if fmt == "0" else v for v in q[campo]]], estilo, dica=fmt) for rotulo, campo, fmt, estilo in (
        ("Prêmios emitidos das resseguradoras locais", "premios", "0", ""), ("Retrocessão", "retrocessao", "0", "negrito"),
        *((f"Para {nome}", campo, "0", "sub") for nome, campo in (
            ("resseguradora local", "Local"), ("resseguradora admitida", "Admitida"),
            ("resseguradora eventual", "Eventual"), ("seguradora", "Seguradora"))),
        ("Retrocessão / Prêmios emitidos", "indice", "1%", "negrito"),
        ("Parte cedida a admitidas e eventuais", "exterior", "1%", "sub"),
        ("Sinistros recuperados / Retrocessão", "recuperado", "1%", "sub"))]
    return Tabela("retrocessao", "Retrocessão das Resseguradoras - R$ MM", [
        Coluna("", largura=3, esquerda=True), *[Coluna(p.rotulo, "linha", divisa=i == 0) for i, p in enumerate(periodos)]], linhas,
        ["Retrocessão é o resseguro da resseguradora: a parte do prêmio que ela repassa a outra companhia. A base da Susep mostra "
         "quem recebeu, sem identificar quem cedeu.",
         f"Último mês com balanço de pelo menos 90% das resseguradoras locais: {S.mes_curto(periodos[-1].fim)}."])


def tabela_retrocessionarias(dados: dict, n: int = 10) -> Tabela:
    periodos = _periodos_retrocessao(dados, 3)
    return _tabela_cedidos(dados, "retrocessionarias", "Quem Recebe a Retrocessão - R$ MM", "Companhia",
                           S.cessoes(dados, periodos, n, "Retrocessao"), periodos, [])


# =============================================================================
# DESTAQUES: regras fixas sobre os números
# =============================================================================


@dataclass
class Destaque:
    texto: str       # **negrito** e __sublinhado__
    nivel: int = 0   # 0 = título do bloco, 1 e 2 = itens
    marca: str = ""  # "ok" = ✓


def pedacos(marcado: str):
    """'**negrito** e __sublinhado__' → [(texto, negrito, sublinhado)]."""
    for parte in re.split(r"(\*\*.+?\*\*|__.+?__)", marcado):
        if parte.startswith("**") and parte.endswith("**") and len(parte) > 4:
            yield parte[2:-2], True, False
        elif parte.startswith("__") and parte.endswith("__") and len(parte) > 4:
            yield parte[2:-2], False, True
        elif parte:
            yield parte, False, False


@dataclass
class Quadro:
    titulo: str
    itens: list[Destaque]


def _cresc(v) -> str:
    """Taxa com sinal; menos de meio ponto é estável."""
    return "N/D" if pd.isna(v) else "estável" if abs(v) < .005 else texto(v, "+1%")


def _nivel(atual, referencia) -> str:
    d = atual - referencia
    return "em linha com" if abs(d) < .005 else "acima de" if d > 0 else "abaixo de"


def _periodo_pct(serie: pd.Series, funcao: str) -> tuple[str, float]:
    i = getattr(serie, funcao)()
    return i, serie[i]


def _em(p: S.Periodo) -> str:
    return f"{'em' if p.fechado else 'no'} {p.rotulo}"


def destaques_setor(dados: dict) -> Quadro:
    fim = dados["fim"]
    p = S.acumulado(fim)
    ant = p.ano_antes
    rec = S.receitas_totais(dados, [ant, p])
    a, b = rec[ant.rotulo], rec[p.rotulo]
    var, delta = S.variacao(b, a), b - a
    ramos = S.premios_por_ramo(dados, [ant, p])
    var_ramo = S.variacao(ramos[p.rotulo], ramos[ant.rotulo])
    outros = ramos.drop(index=list(S.PRINCIPAIS)).sum()
    itens = [Destaque("**Receitas do mercado:**"),
             Destaque(f"**R$ {texto(b.sum() / 1e9)} bi {_em(p)} (Seg. + Prev. + Cap.)**", 1, "ok"),
             Destaque(f"Crescimento: {_cresc(S.variacao(b.sum(), a.sum()))} vs {ant.rotulo}", 1, "ok")]
    pior = delta.idxmin()
    if delta[pior] < 0:
        itens.append(Destaque(f"__Principal detrator:__ {pior} ({_cresc(var[pior])}, "
                              f"{texto(delta[pior] / a.sum(), 'pp')} no crescimento)", 1, "ok"))
    else:
        itens.append(Destaque(f"__Menor crescimento:__ {var.idxmin()} ({_cresc(var.min())})", 1, "ok"))
    itens += [Destaque(f"Cresc. Seguros: {_cresc(var['Seguros'])}", 1),
              *[Destaque(f"{r.replace('Automóvel', 'Auto')}: {_cresc(var_ramo[r])}", 2) for r in S.PRINCIPAIS],
              Destaque(f"Demais Ramos: {_cresc(S.variacao(outros[p.rotulo], outros[ant.rotulo]))}", 2)]

    hist = S.balanco_mercado(dados, [*S.periodos_anuais(fim, 2017), ant])
    atual, um_ano = hist.loc[p.rotulo], hist.loc[ant.rotulo]
    anos = hist[[i.isdigit() for i in hist.index]]
    pico, valor_pico = _periodo_pct(anos.sinistralidade, "idxmax")
    pre = anos.at["2019", "sinistralidade"]
    itens += [Destaque("**Sinistralidade**"), Destaque(
        f"**{texto(atual.sinistralidade, '1%')} {_em(p)}, {texto(atual.sinistralidade - um_ano.sinistralidade, 'pp')} vs {ant.rotulo}**; "
        f"{_nivel(atual.sinistralidade, pre)} 2019, pré-pandemia ({texto(pre, '1%')}); pico da série em {pico} ({texto(valor_pico, '1%')})", 1)]
    ind = S.indices_por_ramo(dados, [ant, p])
    soma = ind["Total"].iloc[1]
    itens.append(Destaque(f"Pela soma dos ramos: {texto(soma.sinistralidade, '1%')}. O PG dos ramos é R$ {texto((atual.premios_ganhos - soma.pg) / 1e9, '1')} bi "
                          "menor, porque deixa de fora seguros em regime de capitalização e coberturas de risco da previdência", 1))
    relevantes = {r: t for r, t in ind.items() if r not in ("Total", S.DEMAIS)}
    mov = pd.Series({r: t.sinistralidade.iloc[1] - t.sinistralidade.iloc[0] for r, t in relevantes.items()})
    for funcao, nome in (("idxmin", "Maior queda"), ("idxmax", "Maior alta")):
        ramo, d = _periodo_pct(mov, funcao)
        if (d < 0) == (funcao == "idxmin"):
            s = relevantes[ramo].sinistralidade
            itens.append(Destaque(f"{nome} entre os ramos: **{ramo}** ({texto(s.iloc[1], '0%')} vs {texto(s.iloc[0], '0%')})", 1))

    anterior = anos.iloc[-1] if anos.index[-1] != p.rotulo else anos.iloc[-2]
    menor, maior = _periodo_pct(anos.roe, "idxmin"), _periodo_pct(anos.roe, "idxmax")
    anualizado = "" if p.fechado else " a.a."
    itens += [Destaque(f"**ROE* de {texto(atual.roe, '1%')}{anualizado} {_em(p)}** ({texto(anterior.roe, '1%')} em {anterior.name})"),
              Destaque(f"Faixa desde 2017: {texto(menor[1], '1%')} ({menor[0]}) a {texto(maior[1], '1%')} ({maior[0]})", 1),
              Destaque(f"Combinado ampliado: {texto(atual.combinado_ampliado, '1%')} do PG "
                       f"({texto(atual.combinado_ampliado - um_ano.combinado_ampliado, 'pp')} vs {ant.rotulo}); "
                       f"res. financeiro de R$ {texto(atual.financeiro / 1e9, '1')} bi ({_cresc(S.variacao(atual.financeiro, um_ano.financeiro))})", 1),
              Destaque(f"Comissionamento: {texto(atual.comissionamento, '1%')} do PG "
                       f"({texto(atual.comissionamento - um_ano.comissionamento, 'pp')} vs {ant.rotulo})", 1)]

    solv = S.pla_cmr(dados, mensal=True)
    tri = S.pla_cmr(dados)
    itens += [Destaque(f"**Solvência: PLA/CMR de {texto(solv[fim], '0%')} em {S.mes_curto(fim)}**"),
              Destaque(f"{texto(solv[fim - 100], '0%')} em {S.mes_curto(fim - 100)}; mínimo da série trimestral de "
                       f"{texto(tri.min(), '0%')} ({S.mes_curto(tri.idxmin())}) e máximo de {texto(tri.max(), '0%')} ({S.mes_curto(tri.idxmax())})", 1)]
    return Quadro(f"Destaques do Setor | {fim // 100}.{fim % 100:02d}", itens)


def _lideres(dados: dict, ramo: str, p: S.Periodo, n: int = 3) -> tuple[str, str]:
    q = S.participacao_ramo(dados, ramo, p)
    nomes = [f"{S.nome_grupo(g)} ({texto(v, '0%')})" for g, v in q.share.head(n).items()]
    lideres = f"**{', '.join(nomes[:-1])} e {nomes[-1]}** são os maiores; os cinco primeiros somam {texto(q.share.head(5).sum(), '0%')}"
    # Quem dobrou ou caiu à metade em um ano costuma ter recebido ou cedido carteira; não conta como disputa de mercado.
    antes = q.share - q.delta
    d = q.delta[(q.share > .5 * antes) & (q.share <= 2 * antes)]
    ganho, perda = d.idxmax(), d.idxmin()
    return lideres, (f"Maior ganho de share em um ano: {S.nome_grupo(ganho)} ({texto(d[ganho], 'pp')}); "
                     f"maior perda: {S.nome_grupo(perda)} ({texto(d[perda], 'pp')})")


def _margem(t: pd.DataFrame, antes: str) -> str:
    """Margem, variação em um ano e o componente que mais explica a variação."""
    x, y = t.iloc[0], t.iloc[1]
    d = y.margem - x.margem
    partes = {"sinistralidade": x.sinistralidade - y.sinistralidade, "comissionamento": x.comissionamento - y.comissionamento,
              "resseguros": y.resseguro - x.resseguro}
    base = f"Mg Seguros de {texto(y.margem, '0%')} do PG"
    if abs(d) < .005:
        return f"{base}, estável vs {antes}; sinistralidade de {texto(y.sinistralidade, '0%')}"
    causa = max(partes, key=lambda k: partes[k] * (1 if d > 0 else -1))
    return (f"{base} ({texto(d, 'pp')} vs {antes}), maior efeito: {causa} ({texto(partes[causa], 'pp')}); "
            f"sinistralidade de {texto(y.sinistralidade, '0%')}")


def destaques_ramos(dados: dict) -> Quadro:
    p = S.acumulado(dados["fim"])
    ant = p.ano_antes
    ref = S.ano(p.fim // 100 - 3)
    pe = S.premios_por_ramo(dados, [ref, ant, p])
    share, var = pe / pe.sum(), S.variacao(pe[p.rotulo], pe[ant.rotulo])
    ind = S.indices_por_ramo(dados, [ant, p])

    def peso(r):
        return f"{texto(share.at[r, p.rotulo], '0%')} dos PE de Seguros | era {texto(share.at[r, ref.rotulo], '0%')} em {ref.rotulo}"

    itens = []
    for ramo, nome in (("Automóvel", "Auto"), ("Patrimonial", "Patrimonial")):
        lideres, trocas = _lideres(dados, ramo, p)
        bloco = [Destaque(f"**{nome} ({peso(ramo)})**"), Destaque(lideres, 1), Destaque(trocas, 1),
                 Destaque(_margem(ind[ramo], ant.rotulo), 1)]
        if ramo == "Automóvel":
            itens += bloco
            continue
        r = ind[ramo].resseguro
        bloco.append(Destaque(f"Resseguros: {texto(r.iloc[1], '0%')} do PG ({texto(r.iloc[0], '0%')} {_em(ant)})", 1))
        patrimonial = bloco
    itens.append(Destaque(f"**Pessoas: Coletivo ({texto(share.at['Pessoas Coletivo', p.rotulo], '0%')} dos PE de Seguros) e "
                          f"Individual ({texto(share.at['Pessoas Individual', p.rotulo], '0%')})**"))
    for ramo, nome in (("Pessoas Coletivo", "Coletivo"), ("Pessoas Individual", "Individual")):
        itens += [Destaque(f"**{nome}:** {_lideres(dados, ramo, p)[0]}", 1), Destaque(_margem(ind[ramo], ant.rotulo), 2)]
    itens += patrimonial
    itens.append(Destaque("**Demais Ramos:**"))
    # Os dois ramos menores com a maior mudança de margem, ponderada pelo prêmio ganho.
    impacto = pd.Series({r: abs(ind[r].margem.iloc[1] - ind[r].margem.iloc[0]) * ind[r].pg.iloc[1] for r in S.OUTROS_RAMOS})
    for ramo in impacto.nlargest(2).index:
        itens.append(Destaque(f"**{ramo} ({texto(share.at[ramo, p.rotulo], '0%')}):** PE {_cresc(var[ramo])}. "
                              f"{_margem(ind[ramo], ant.rotulo)}", 1))
    return Quadro("Destaques Principais Ramos (Share % Prêmios Emitidos)", itens)


# =============================================================================
# RODAPÉ E TÍTULOS
# =============================================================================


def fonte(dados: dict) -> str:
    return f"Fonte: SUSEP/SES – data-base {S.mes_curto(dados['fim'])}"


def titulo_ramos(dados: dict, trio, trimestral: bool) -> str:
    if trimestral:
        return "Overview do Setor | Dados Susep | Acompanhamento Trimestral"
    p = S.ano(S.ultimo_ano(dados["fim"]))
    q = S.indices_por_ramo(dados, [p])
    peso = sum(q[r].pg.iloc[0] for r in trio) / q["Total"].pg.iloc[0]
    nome = "Principais Ramos Anual" if trio == TRIOS[0] else "Demais Ramos Anual"
    return f"Overview do Setor | Dados Susep | {nome} ({texto(peso, '0%')} PG)"


def periodos_participacao(dados: dict) -> list[S.Periodo]:
    """Último ano fechado e, fora de dezembro, o acumulado do ano."""
    fechado, corrente = S.ano(S.ultimo_ano(dados["fim"])), S.acumulado(dados["fim"])
    return [fechado] if corrente.fechado else [fechado, corrente]


# =============================================================================
# EXCEL
# =============================================================================


def conteudo(dados: dict) -> list[Grafico | Tabela]:
    """Tudo o que o setorial mostra, na ordem dos slides."""
    itens = [grafico_receitas(dados), grafico_premios(dados), grafico_demais(dados), grafico_previdencia(dados),
             grafico_indices(dados), grafico_ativos(dados), grafico_pla_cmr(dados), grafico_resultado(dados)]
    for p in periodos_participacao(dados):
        itens += [f(dados, p) for f in (tabela_participacao, tabela_variacao, tabela_composicao, tabela_previdencia)]
    itens += [grafico_concentracao(dados), tabela_concentracao(dados), tabela_modelos(dados)]
    for trimestral in (False, True):
        for trio in TRIOS:
            itens += [g for ramo in trio for g in graficos_ramo(dados, ramo, trimestral)]
    return [*itens, tabela_resumo_trimestral(dados), tabela_resseguradoras(dados), tabela_cessoes(dados),
            tabela_retrocessao(dados), tabela_retrocessionarias(dados)]


def conteudo_companhia(ficha: S.Ficha) -> list[Grafico | Tabela]:
    return [tabela_balanco(ficha), tabela_indicadores_balanco(ficha), tabela_dre(ficha), tabela_indicadores_dre(ficha),
            tabela_desempenho(ficha)]


def planilha(itens: list[Grafico | Tabela], rodape: str) -> bytes:
    """Excel com os números sem arredondar; ausência é célula vazia."""
    import xlsxwriter

    saida = BytesIO()
    livro = xlsxwriter.Workbook(saida, {"in_memory": True, "nan_inf_to_errors": True})
    base = {"font_name": "Arial", "font_size": 9}
    titulo = livro.add_format({**base, "bold": True, "font_color": f"#{LARANJA}", "font_size": 12})
    cab = livro.add_format({**base, "bold": True, "font_color": "#FFFFFF", "bg_color": f"#{PRETO}", "text_wrap": True,
                            "align": "center", "valign": "vcenter"})
    nota = livro.add_format({**base, "font_color": f"#{GRAFITE}", "font_size": 8})
    formatos = {}

    def estilo(fmt: str, forte: bool):
        if (fmt, forte) not in formatos:
            mascara = {"num_format": "0.0%" if fmt == "0%" else FORMATOS[fmt]} if fmt in FORMATOS else {}
            formatos[fmt, forte] = livro.add_format({**base, **mascara, "bold": forte})
        return formatos[fmt, forte]

    def escrever(aba, i, j, valor, fmt, forte=False):
        if valor is None or (not isinstance(valor, str) and pd.isna(valor)):
            aba.write_blank(i, j, None, estilo(fmt, forte))
        elif isinstance(valor, str):
            aba.write_string(i, j, valor, estilo("texto", forte))
        else:  # variação em p.p. sai em pontos, para a máscara ler 1,5 p.p.
            aba.write_number(i, j, float(valor) * (100 if fmt == "pp" else 1), estilo(fmt, forte))

    for item in itens:
        aba = livro.add_worksheet(re.sub(r"[^\w ]", "", item.chave)[:31])
        aba.hide_gridlines(2)
        aba.write_string(0, 0, item.titulo or item.chave, titulo)
        if isinstance(item, Grafico):
            aba.write_row(2, 0, ["Série", *item.categorias], cab)
            for i, s in enumerate(item.series, 3):
                aba.write_string(i, 0, s.nome, estilo("texto", False))
                for j, v in enumerate(s.valores, 1):
                    escrever(aba, i, j, v, s.fmt)
            aba.set_column(0, 0, 28)
            aba.set_column(1, len(item.categorias), 11)
            fim, notas, coluna = 3 + len(item.series), [item.nota] if item.nota else [], 1
        else:
            aba.write_row(2, 0, list(item.quadro().columns), cab)
            for i, linha in enumerate(item.linhas, 3):
                for j, (c, v) in enumerate(zip(item.colunas, linha.valores)):
                    escrever(aba, i, j, v, linha.dica if c.fmt == "linha" else c.fmt,
                             any(e in linha.estilo for e in ("total", "faixa", "negrito")))
            for j, c in enumerate(item.colunas):
                aba.set_column(j, j, max(6, 13 * c.largura))
            fim, notas, coluna = 3 + len(item.linhas), item.notas, 2 if item.colunas[0].rotulo == "#" else 1
        aba.freeze_panes(3, coluna)
        for i, n in enumerate([*notas, rodape], fim + 1):
            aba.write_string(i, 0, n, nota)
    livro.close()
    return saida.getvalue()
