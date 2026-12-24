"""Carteira PJ por setor econômico: Relatório 12 do IF.data (Banco Central), trimestral e com os mesmos setores para todos.

Dois perímetros, mostrados sempre separados: conglomerado financeiro até 4T24 e conglomerado prudencial desde 1T25, quando o
relatório mudou. O 4T24 é atípico: vários bancos têm saldo alto sem setor, que some no 1T25. A base fica em ``setor_pj.csv`` (R$ mi) e só recebe trimestre novo; ``--todos`` refaz a série.

Só usa a biblioteca padrão: o robô roda este arquivo antes de instalar dependências.

Uso: python -m grandes_bancos.gdes.setorial [--todos]
"""
from __future__ import annotations

import csv
import datetime as dt
import json
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .caminhos import OUT
from .periodo import deslocar, ordem

URL = ("https://olinda.bcb.gov.br/olinda/servico/IFDATA/versao/v1/odata/IfDataValores(AnoMes=@AnoMes,TipoInstituicao=@TipoInstituicao,"
       "Relatorio=@Relatorio)?@AnoMes={anomes}&@TipoInstituicao={tipo}&@Relatorio='12'&$format=json&$top=20000&$filter={filtro}")
INICIO, CORTE = "4T14", "1T25"      # primeiro trimestre da série; primeiro trimestre no perímetro prudencial
FINANCEIRO, PRUDENCIAL = "financeiro", "prudencial"
# Código de cada conglomerado no cadastro do IF.data. O Nubank só aparece como conglomerado financeiro pela Nu Financeira.
CODIGOS = {
    FINANCEIRO: {"santander": "C0030379", "bradesco": "C0010045", "itau": "C0010069", "bb": "C0049906", "cef": "C0051626",
                 "nubank": "C0052058", "btg": "C0049944"},
    PRUDENCIAL: {"santander": "C0080185", "bradesco": "C0080075", "itau": "C0080099", "bb": "C0080329", "cef": "C0080738",
                 "nubank": "C0084693", "btg": "C0080336"},
}
# Antes de virar conglomerado no cadastro, a Caixa aparece pelo próprio CNPJ.
ALTERNATIVOS = {FINANCEIRO: {"cef": "00360305"}, PRUDENCIAL: {}}
TIPO = {FINANCEIRO: 2, PRUDENCIAL: 1}
# (chave, nome no IF.data, rótulo). "Outros" reúne serviços como saúde, telecomunicações e atividades financeiras.
SETORES = [
    ("industria", "Indústrias de Transformação", "Indústria de transformação"),
    ("comercio", "Comércio, Reparação de Veículos Automotores e Motocicletas", "Comércio"),
    ("transporte", "Transporte, Armazenagem e Correio", "Transporte e armazenagem"),
    ("construcao", "Construção", "Construção"),
    ("utilidade", "Serviços Industriais de Utilidade Pública", "Energia, água e saneamento"),
    ("agro", "Agricultura, Pecuária, Produção Florestal, Pesca e Aquicultura", "Agropecuária"),
    ("extrativa", "Industrias Extrativas", "Indústria extrativa"),
    ("publico", "Administração Pública, Defesa e Seguridade Social", "Administração pública"),
    ("outros", "Outros", "Outros setores"),
]
TOTAIS = [
    ("nao_informado", "Atividade não Informada ou não se Aplica", "Atividade não informada"),
    ("nao_individualizado", "Total não Individualizado Pessoa Jurídica", "Não individualizado"),
    ("exterior", "Total Exterior Pessoa Jurídica", "Exterior"),
    ("total", "Total da Carteira de Pessoa Jurídica", "Carteira PJ total"),
]
VENCIDO = "Vencido a Partir de 15 Dias"
CAMPOS = ["perimetro", "banco", "trimestre", "setor", "saldo", "vencido"]


def arquivo():
    return OUT / "setor_pj.csv"


def perimetro(tri: str) -> str:
    return PRUDENCIAL if ordem(tri) >= ordem(CORTE) else FINANCEIRO


def _anomes(tri: str) -> str:
    return f"20{tri[2:]}{int(tri[0]) * 3:02d}"


def _consultar(tri: str, tentativas: int = 3) -> list[dict]:
    codigos = [*CODIGOS[perimetro(tri)].values(), *ALTERNATIVOS[perimetro(tri)].values()]
    filtro = ("(" + " or ".join(f"CodInst eq '{c}'" for c in codigos)
              + f") and (Grupo eq null or NomeColuna eq 'Total' or NomeColuna eq '{VENCIDO}')")
    url = URL.format(anomes=_anomes(tri), tipo=TIPO[perimetro(tri)], filtro=urllib.parse.quote(filtro))
    for n in range(tentativas):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                return json.load(r)["value"]
        except (OSError, ValueError, KeyError):
            if n == tentativas - 1:
                raise
            time.sleep(2 * (n + 1))
    return []


def interpretar(linhas: list[dict], tri: str) -> list[dict]:
    """Linhas do IF.data → uma por banco e setor, em R$ mi. Célula vazia no IF.data continua vazia."""
    per = perimetro(tri)
    banco_de = {c: b for b, c in CODIGOS[per].items()}
    presentes = {x["CodInst"] for x in linhas if x["NomeColuna"] == TOTAIS[-1][1] and x["Saldo"] is not None}
    banco_de |= {c: b for b, c in ALTERNATIVOS[per].items() if CODIGOS[per][b] not in presentes}
    valores = {(banco_de.get(x["CodInst"]), x["Grupo"], x["NomeColuna"]): x["Saldo"] for x in linhas if x["CodInst"] in banco_de}
    mi = lambda v: None if v is None else v / 1e6
    saida = []
    for b in CODIGOS[per]:
        if valores.get((b, None, TOTAIS[-1][1])) is None:      # banco sem o relatório no trimestre
            continue
        for chave, nome, _ in SETORES:
            saida.append(dict(zip(CAMPOS, (per, b, tri, chave, mi(valores.get((b, nome, "Total"))), mi(valores.get((b, nome, VENCIDO)))))))
        for chave, nome, _ in TOTAIS:
            saida.append(dict(zip(CAMPOS, (per, b, tri, chave, mi(valores.get((b, None, nome))), None))))
    return saida


def conferir(linhas: list[dict]) -> list[str]:
    """A soma dos setores e dos demais blocos precisa fechar com o total publicado (tolerância de 0,5%)."""
    somas: dict = {}
    for l in linhas:
        s = somas.setdefault((l["banco"], l["trimestre"]), [0.0, None])
        if l["setor"] == "total":
            s[1] = l["saldo"]
        else:
            s[0] += l["saldo"] or 0.0
    return [f"{b} {t}: setores somam {soma:,.0f} e o total é {total:,.0f}" for (b, t), (soma, total) in somas.items()
            if total and abs(soma / total - 1) > .005]


def ler() -> list[dict]:
    if not arquivo().exists():
        return []
    num = lambda v: float(v) if v != "" else None
    with arquivo().open() as f:
        return [{**d, "saldo": num(d["saldo"]), "vencido": num(d["vencido"])} for d in csv.DictReader(f)]


def gravar(linhas: list[dict]) -> None:
    ordem_banco, ordem_setor = list(CODIGOS[PRUDENCIAL]), [s[0] for s in SETORES + TOTAIS]
    fmt = lambda v: "" if v is None else f"{v:.3f}"
    with arquivo().open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=CAMPOS)
        w.writeheader()
        for l in sorted(linhas, key=lambda l: (ordem_banco.index(l["banco"]), ordem(l["trimestre"]), ordem_setor.index(l["setor"]))):
            w.writerow({**l, "saldo": fmt(l["saldo"]), "vencido": fmt(l["vencido"])})


def atualizar(todos: bool = False) -> list[str]:
    """Busca os trimestres que faltam e relê os quatro últimos, que o Banco Central pode revisar.
    Devolve os que entraram ou mudaram. Se a soma dos setores não fecha com o total, nada é gravado."""
    por_tri: dict = {}
    for l in [] if todos else ler():
        por_tri.setdefault(l["trimestre"], []).append(l)
    tem = set(sorted(por_tri, key=ordem)[:-4])
    hoje = dt.date.today()
    ultimo = deslocar(f"{(hoje.month - 1) // 3 + 1}T{hoje.year % 100:02d}", -1)
    pedir, t = [], INICIO
    while ordem(t) <= ordem(ultimo):
        if t not in tem:
            pedir.append(t)
        t = deslocar(t, 1)
    with ThreadPoolExecutor(4) as ex:
        lidos = dict(zip(pedir, ex.map(_consultar, pedir)))
    novos = []
    for tri, linhas in lidos.items():
        achado = interpretar(linhas, tri)
        if not achado:
            continue
        if problemas := conferir(achado):
            raise ValueError("Carteira por setor não fecha com o total: " + "; ".join(problemas))
        iguais = lambda a, b: a is b or (a is not None and b is not None and abs(a - b) < .001)
        antes = {(l["banco"], l["setor"]): l for l in por_tri.get(tri, [])}
        if len(antes) == len(achado) and all(
                (x := antes.get((l["banco"], l["setor"]))) and iguais(x["saldo"], l["saldo"]) and iguais(x["vencido"], l["vencido"]) for l in achado):
            continue
        por_tri[tri] = achado
        novos.append(tri)
    if novos:
        gravar([l for linhas in por_tri.values() for l in linhas])
    return novos


class Setor:
    """Acesso aos números por perímetro, banco, trimestre e setor (R$ bi na borda)."""

    def __init__(self, linhas: list[dict]):
        self.v = {(l["perimetro"], l["banco"], l["trimestre"], l["setor"]): (l["saldo"], l["vencido"]) for l in linhas}

    def trimestres(self, per: str, banco: str | None = None) -> list[str]:
        return sorted({t for p, b, t, _ in self.v if p == per and banco in (None, b)}, key=ordem)

    def saldo(self, per: str, banco: str, tri: str, setor: str):
        v = self.v.get((per, banco, tri, setor), (None, None))[0]
        return None if v is None else v / 1e3

    def vencido(self, per: str, banco: str, tri: str, setor: str):
        """Vencidos há 15 dias ou mais sobre a carteira do setor."""
        saldo, vencido = self.v.get((per, banco, tri, setor), (None, None))
        return None if vencido is None or not saldo else vencido / saldo


if __name__ == "__main__":
    entraram = atualizar("--todos" in sys.argv)
    print("carteira por setor:", ", ".join(entraram) if entraram else "nada novo no IF.data")
