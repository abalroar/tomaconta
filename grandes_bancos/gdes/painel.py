"""Painel de crédito: quatro quadros por trimestre, lado a lado para os grandes bancos.

  carteira renegociada (R$ bi, barras empilhadas por banco, com o total)
  NPL acima de 90 dias de pessoas físicas e de PMEs (%, dois gráficos de linha no mesmo quadro)
  custo de crédito / produto bancário (%, linha)
  cobertura do NPL acima de 90 dias (%, linha)

Critério contábil: até o CORTE (4T24) vale o número do critério anterior à Res. CMN 4.966, como o banco divulgou na época
(item com sufixo _ant na base); a partir do 1T25, o do critério novo. Nenhum banco reapresentou o passado inteiro, então a
série é emendada e a troca fica marcada (linha tracejada entre 4T24 e 1T25, grupo no cabeçalho da tabela, coluna no Excel).
Sem item _ant, vale o item atual (série que não mudou com a norma, como o NPL de PF do BB).

Os números da tela vêm prontos daqui (Painel), sem formatação: a página, o Excel e o PowerPoint só desenham.
Ausência é None até o fim (vira N/D na tela e célula vazia no Excel); total da barra só quando todos os bancos têm o dado.

python -m grandes_bancos.gdes.painel [--fim 2T25] [--n 12] [--original]   imprime a matriz do painel
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field

from . import extrair, mascara, quadros
from .periodo import deslocar, ordem

CORTE = extrair.CORTE_4966
ANT = extrair.ANT
ROTULO_ANTES, ROTULO_DEPOIS = "Antes da Res. 4.966", "Res. 4.966"
NOTA_QUEBRA = "Res. CMN 4.966"
JANELAS = (8, 12, 16, 20)
JANELA_PADRAO = 12
FOCO_PADRAO = "bradesco"


@dataclass(frozen=True)
class Metrica:
    chave: str
    titulo: str                 # título do quadro, sem unidade
    unidade: str                # "R$ bi" ou "%"
    formato: str                # formato da tabela (mascara.fmt): bi1, pct1, pct0
    casas: int                  # casas do rótulo no gráfico
    delta: str                  # variação: "%" (relativa) ou "p.p." (diferença de pontos percentuais)
    definicao: str              # uma frase, para a nota e o (i)
    tipo: str = "linha"         # "linha" ou "empilhada"
    sinal: int = 1              # custo de crédito vem negativo na base
    eixo: tuple | None = None   # domínio sugerido do eixo y (o do slide de referência), na unidade; None = automático
    composicao: dict = field(default_factory=dict)   # banco -> de onde sai o número (tooltip e nota)
    passo: float | None = None  # intervalo entre marcas do eixo y, na unidade (R$ bi ou pontos de %)


METRICAS: list[Metrica] = [
    Metrica("renegociada", "Carteira renegociada", "R$ bi", "bi1", 0, "%",
            "Saldo da carteira de crédito renegociada no fim do trimestre; a partir de 2025, renegociada e reestruturada "
            "nos termos da Res. 4.966.",
            tipo="empilhada", eixo=(0, 250), passo=50,
            composicao={
                "bradesco": "Até 4T24, carteira renegociada (origem carteira ativa e write-off), rótulo do gráfico do relatório; "
                            "desde 1T25, carteira reestruturada.",
                "itau": "Até 4T24, créditos renegociados totais da planilha (consolidado); desde 1T25, crédito renegociado do "
                        "relatório, que passou a incluir TVM.",
                "santander": "Até 4T24, créditos renegociados da série descontinuada; desde 1T25, estoque de ativos renegociados.",
                "bb": "Saldo final da tabela de carteira renegociada do relatório (Banco Múltiplo); desde 1T25, renegociados e "
                      "reestruturados.",
            }),
    Metrica("npl90_pf", "NPL acima de 90 dias – PF", "%", "pct1", 1, "p.p.",
            "Operações de pessoas físicas vencidas há mais de 90 dias sobre a carteira de pessoas físicas.",
            eixo=(3, 7), passo=1,
            composicao={
                "bradesco": "Rótulo do gráfico de inadimplência do relatório.",
                "itau": "Brasil. Até 4T24, NPL da nova segmentação (sem TVM); desde 1T25, NPL com TVM.",
                "santander": "Até 4T24, indicadores gerenciais da série descontinuada; desde 1T25, gráfico do relatório.",
                "bb": "Operações vencidas há mais de 90 dias sobre a carteira PF, planilha.",
            }),
    Metrica("npl90_mpme", "NPL acima de 90 dias – PMEs", "%", "pct1", 1, "p.p.",
            "Operações de micro, pequenas e médias empresas vencidas há mais de 90 dias sobre a carteira do segmento.",
            eixo=(0, 8), passo=2,
            composicao={
                "bradesco": "Micro, pequenas e médias empresas, rótulo do gráfico do relatório.",
                "itau": "Micro, pequenas e médias empresas no Brasil (mesmos critérios de PF).",
                "santander": "PMEs, rótulo do gráfico do relatório (os relatórios de 3T24 e 4T24 não trazem o texto do gráfico).",
                "bb": "MPME (faturamento até R$ 200 mi), frase do relatório; o banco só divulga desde o 2T25.",
            }),
    Metrica("cc_pb", "Custo de crédito / PB", "%", "pct1", 0, "p.p.",
            "Custo de crédito do trimestre sobre o produto bancário do trimestre (margem financeira mais serviços, seguros "
            "e as demais receitas da máscara de resultado de cada banco).",
            sinal=-1, eixo=(0, 70), passo=10,
            composicao={
                "bradesco": "PDD expandida sobre margem financeira, serviços e seguros; até 4T24, DRE recorrente descontinuada.",
                "itau": "Custo do crédito sobre margem gerencial, serviços e seguros (DRE pro forma); até 4T24, como divulgado em 2024.",
                "santander": "Resultado de PDD sobre margem financeira, comissões e coligadas; até 4T24, DRE gerencial descontinuada "
                             "(2022 pelo relatório do 4T22).",
                "bb": "Custo do crédito (até 4T24, PCLD ampliada da DRE com realocações) sobre margem financeira bruta, serviços, "
                      "coligadas e Previ.",
            }),
    Metrica("cobertura_npl90", "Cobertura NPL acima de 90 dias", "%", "pct0", 0, "p.p.",
            "Saldo de provisão sobre as operações vencidas há mais de 90 dias.",
            eixo=(150, 250), passo=25,
            composicao={
                "bradesco": "Provisão total sobre operações vencidas há mais de 90 dias.",
                "itau": "Até 4T24, índice de cobertura de 90 dias divulgado; desde 1T25, calculado (saldo de PDD sobre saldo NPL 90 "
                        "com TVM), não divulgado pelo banco.",
                "santander": "Cobertura over 90 dos indicadores gerenciais, só até 4T24; desde 1T25 o banco divulga só a cobertura "
                             "do estágio 3.",
                "bb": "Perda esperada sobre operações vencidas há mais de 90 dias.",
            }),
]
POR_CHAVE = {m.chave: m for m in METRICAS}


def escala(m: Metrica, vals: list[float], folga: float = 0.03) -> tuple[float, float, float | None]:
    """Eixo y comum à tela e às exportações: o domínio do slide de referência quando os números cabem nele; senão, aberto
    até caber, sempre em múltiplos do passo. Valores na unidade da base (% como fração)."""
    import math
    k = 0.01 if m.unidade == "%" else 1
    vals = [v for v in vals if v is not None]
    lo, hi = (m.eixo[0] * k, m.eixo[1] * k) if m.eixo else (min(vals, default=0), max(vals, default=1))
    if vals:
        lo, hi = min(lo, min(vals)), max(hi, max(vals) * (1 + folga))
    if not m.passo:
        return lo, hi, None
    d = m.passo * k
    return round(math.floor(round(lo / d, 9)) * d, 10), round(math.ceil(round(hi / d, 9)) * d, 10), d


def janela(fim: str, n: int = JANELA_PADRAO) -> list[str]:
    return [deslocar(fim, k) for k in range(-(n - 1), 1)]


def antes(periodo: str) -> bool:
    return ordem(periodo) <= ordem(CORTE)


def _anteriores(itens: dict) -> dict:
    """Itens do critério anterior com o nome sem sufixo, para a máscara calcular custo/PB igual ao do critério novo."""
    return {k[: -len(ANT)]: v for k, v in itens.items() if k.endswith(ANT)}


def _valor_em(itens: dict, chave: str, p: str):
    """Número de um item (ou de uma conta da máscara, como cc_pb) num índice {item: {período: valor}}."""
    if chave in itens:
        return itens[chave].get(p)
    if chave in mascara.coluna({}, p):          # conta da máscara (cc_pb...): calcula
        return mascara.coluna(itens, p).get(chave)
    return None


def valor(idx: dict, banco: str, periodo: str, chave: str):
    """Número emendado do painel: até o corte, critério anterior se o banco o tem; senão, o item atual."""
    itens = idx.get(banco, {})
    if antes(periodo):
        v = _valor_em(_anteriores(itens), chave, periodo)
        if v is not None:
            return v
    return _valor_em(itens, chave, periodo)


@dataclass
class Painel:
    fim: str
    tris: list[str]
    bancos: list[str]                          # escolhidos, na ordem das legendas
    foco: str
    modo: str                                  # "revisada" ou "original" (como divulgado até o trimestre final)
    valores: dict                              # chave -> banco -> [valor | None] na ordem de tris
    quebra: int | None                         # índice da 1ª coluna do critério novo (a linha fica entre ela e a anterior)
    previos: dict = field(default_factory=dict)   # chave -> banco -> 4 trimestres antes da janela (só para as variações)

    def variacoes(self, chave: str, banco: str, i: int) -> tuple:
        """(Δ t/t, Δ a/a) do trimestre i, no formato da métrica, e se a comparação a/a atravessa a troca de critério."""
        m = POR_CHAVE[chave]
        vals = self.previos.get(chave, {}).get(banco, [None] * 4) + self.valores[chave][banco]
        j = i + 4
        cruza = antes(deslocar(self.tris[i], -4)) != antes(self.tris[i])
        return delta(m, vals[j], vals[j - 1]), delta(m, vals[j], vals[j - 4]), cruza

    def series(self, chave: str) -> list[tuple[str, list]]:
        """(banco, valores) dos bancos que têm algum número na janela."""
        return [(b, vs) for b, vs in self.valores[chave].items() if any(v is not None for v in vs)]

    def sem_dado(self, chave: str) -> list[str]:
        return [b for b, vs in self.valores[chave].items() if all(v is None for v in vs)]

    def total(self, chave: str) -> list:
        """Soma por trimestre dos bancos do quadro; None se algum deles não tem o número (não completa com zero)."""
        # Uma safra anterior pode omitir toda a série de um banco que abre a métrica.
        previstos = POR_CHAVE[chave].composicao
        ser = [(b, vs) for b, vs in self.valores[chave].items()
               if b in previstos or any(v is not None for v in vs)]
        out = []
        for i in range(len(self.tris)):
            vs = [vals[i] for _, vals in ser]
            out.append(sum(vs) if ser and all(v is not None for v in vs) else None)
        return out

    def criterio(self, i: int) -> str:
        return ROTULO_ANTES if antes(self.tris[i]) else ROTULO_DEPOIS

    def bancos_sem_nada(self) -> list[str]:
        return [b for b in self.bancos if all(b in self.sem_dado(m.chave) for m in METRICAS)]


def montar(base, bancos: list[str], foco: str = FOCO_PADRAO, fim: str | None = None, n: int = JANELA_PADRAO,
           modo: str = "revisada", idx: dict | None = None) -> Painel:
    """Painel do trimestre `fim` (padrão: o mais novo que a maioria dos bancos já divulgou), `n` trimestres para trás.
    modo 'original': usa exclusivamente as informações disponíveis até a safra `fim`."""
    if fim is None:
        fim = mascara.colunas_padrao(idx if idx is not None else extrair.visao(base))[0]
    tris = janela(fim, n)
    ext = janela(fim, n + 4)
    if modo == "original":
        idx = extrair.visao(base, fim)
    elif idx is None:
        idx = extrair.visao(base)
    ordem_b = [b for b in quadros.ORDEM_GRAFICO if b in bancos] + [b for b in bancos if b not in quadros.ORDEM_GRAFICO]
    valores, previos = {}, {}
    for m in METRICAS:
        valores[m.chave], previos[m.chave] = {}, {}
        for b in ordem_b:
            vals = []
            for p in ext:
                v = valor(idx, b, p, m.chave)
                vals.append(None if v is None else m.sinal * v)
            previos[m.chave][b], valores[m.chave][b] = vals[:4], vals[4:]
    quebra = next((i for i, p in enumerate(tris) if not antes(p)), None)
    if quebra == 0:
        quebra = None   # janela toda no critério novo: nada a marcar
    return Painel(fim, tris, ordem_b, foco if foco in ordem_b else (ordem_b[0] if ordem_b else foco), modo, valores, quebra,
                  previos)


# ---------------------------------------------------------------- textos
def delta(m: Metrica, atual, anterior):
    """Variação no formato da métrica: relativa para saldo, p.p. para índice. None se faltar um dos lados."""
    if atual is None or anterior is None:
        return None
    if m.delta == "p.p.":
        return (atual - anterior) * 100
    return None if anterior == 0 else atual / anterior - 1


def fmt_delta(m: Metrica, d) -> str:
    if d is None:
        return "N/D"
    sinal = "+" if d >= 0 else "−"
    if m.delta == "p.p.":
        return f"{sinal}{abs(d):.1f} p.p.".replace(".", ",", 1)
    return f"{sinal}{abs(d) * 100:.1f}%".replace(".", ",")


def rotulo(m: Metrica, v, casas: int | None = None) -> str:
    """Rótulo do gráfico: número na unidade do quadro, vírgula decimal, sem o símbolo."""
    if v is None:
        return ""
    c = m.casas if casas is None else casas
    x = v * 100 if m.unidade == "%" else v
    return f"{x:,.{c}f}".replace(",", "§").replace(".", ",").replace("§", ".")


def titulo_quadro(m: Metrica) -> str:
    return f"{m.titulo} ({m.unidade})"


def nota(p: Painel) -> str:
    """Rodapé único: fonte, critério e, por banco, o que muda em cada quadro."""
    partes = [
        "Fonte: séries históricas e relatórios de resultado dos sites de RI de cada banco.",
        f"Até {CORTE}, números do critério anterior à Res. CMN 4.966; a partir de {deslocar(CORTE, 1)}, critério da Res. 4.966. "
        "Os dois trechos não são diretamente comparáveis; a linha tracejada marca a troca.",
    ]
    if p.modo == "original":
        partes.append(f"Números divulgados até o {p.fim}. N/D indica ausência nos arquivos disponíveis até essa data.")
    for m in METRICAS:
        falta = [quadros.NOMES[b] for b in p.sem_dado(m.chave)]
        if falta:
            partes.append(f"{m.titulo}: sem dado para {', '.join(falta)} (N/D).")
    return " ".join(partes)


def definicoes(p: Painel) -> dict[str, str]:
    """Texto do (i) de cada quadro: definição e de onde sai o número de cada banco escolhido."""
    out = {}
    for m in METRICAS:
        linhas = [m.definicao] + [f"{quadros.NOMES[b]}: {m.composicao[b]}" for b in p.bancos if b in m.composicao]
        out[m.chave] = " ".join(linhas)
    return out


# ---------------------------------------------------------------- vista (tabela de valores brutos + quadros)
def vista(p: Painel):
    """Vista no formato das outras páginas: a tabela tem um bloco por quadro; grupos de colunas = critério contábil."""
    from .vistas import Cel, Graf, Linha, Tab, Vista

    linhas = []
    for m in METRICAS:
        linhas.append(Linha(titulo_quadro(m), estilo="grp"))
        for b, vals in p.series(m.chave):
            linhas.append(Linha(quadros.NOMES[b], [Cel(v, m.formato) for v in vals], "recuo"))
        if m.tipo == "empilhada" and len(p.series(m.chave)) > 1:
            linhas.append(Linha("Total", [Cel(v, m.formato) for v in p.total(m.chave)], "forte"))
    k = p.quebra if p.quebra is not None else (len(p.tris) if antes(p.tris[-1]) else 0)
    grupos = [(g, c) for g, c in ((ROTULO_ANTES, k), (ROTULO_DEPOIS, len(p.tris) - k)) if c]
    tab = Tab("", list(p.tris), linhas, grupos=grupos, vazio="N/D")
    grafs = [Graf(titulo_quadro(m), list(p.tris), p.series(m.chave), m.formato) for m in METRICAS]
    return Vista("painel-credito", f"Painel de crédito – {p.tris[0]} a {p.tris[-1]}", tab, grafs, nota(p))


# ---------------------------------------------------------------- linha de comando
def _imprimir(p: Painel) -> None:
    print(f"Painel {p.tris[0]}–{p.tris[-1]} ({p.modo}); quebra antes de {p.tris[p.quebra] if p.quebra is not None else '-'}")
    for m in METRICAS:
        print(f"\n{titulo_quadro(m)}")
        print(f"{'':12}" + "".join(f"{t:>7}" for t in p.tris))
        for b, vals in p.valores[m.chave].items():
            print(f"{quadros.CURTO[b]:12}" + "".join(f"{rotulo(m, v, max(m.casas, 1)) or 'N/D':>7}" for v in vals))
        if m.tipo == "empilhada":
            print(f"{'Total':12}" + "".join(f"{rotulo(m, v, 1) or 'N/D':>7}" for v in p.total(m.chave)))


def main(argv: list[str]) -> None:
    arg = lambda k, d=None: argv[argv.index(k) + 1] if k in argv else d
    base = extrair.ler()
    p = montar(base, quadros.GRANDES, fim=arg("--fim"), n=int(arg("--n", JANELA_PADRAO)),
               modo="original" if "--original" in argv else "revisada")
    _imprimir(p)


if __name__ == "__main__":
    main(sys.argv[1:])
