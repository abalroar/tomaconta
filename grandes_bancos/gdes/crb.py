"""Exposição e ativos problemáticos por setor econômico: tabela CRB do Relatório de Pilar 3 de cada banco.

A base fica em três arquivos de ``data/bundled/grandes_bancos`` (valores em R$ milhões):
  crb_setor.csv      uma linha por banco, trimestre e setor, com o nome que o banco publicou, mais a linha de total
  crb_perimetro.csv  CR1, CR4, SEC1 e OV1 do mesmo relatório: do que é feito o total e quanto fica fora dele
  crb_arquivos.csv   de qual arquivo saiu cada trimestre
Só entra trimestre em que os setores somam o total publicado e em que todo nome de setor está no de-para (config/crb.yaml).

Uso: python -m grandes_bancos.gdes.crb [--todos] [--itau-planilha arquivo.xlsx]
  sem opções   procura nos sites os trimestres que ainda faltam
  --todos      baixa e relê a série inteira
  --itau-planilha  lê a planilha de anexos do Itaú, que traz a série desde 2020 já com as revisões do banco
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import re
import sys
import tempfile
import warnings
import zipfile
from functools import lru_cache
from pathlib import Path

import yaml

from .caminhos import CFG, OUT
from .periodo import MESES, deslocar, ordem, sem_acento

CAMPOS = ("banco", "tri", "origem", "setor", "exposicao", "problematicos")
CAMPOS_PERIMETRO = ("banco", "tri", "item", "valor")
CAMPOS_ARQUIVO = ("banco", "tri", "titulo", "data", "url")
TOTAL = "total"
TOLERANCIA = 0.005
PLANILHA = "Planilha de anexos do Pilar 3"


@lru_cache(maxsize=1)
def cfg() -> dict:
    return yaml.safe_load((CFG / "crb.yaml").read_text(encoding="utf-8"))


def bancos() -> list[str]:
    return list(cfg()["bancos"])


def frequencia(banco: str) -> str:
    """'trimestre' ou 'dezembro'."""
    return cfg()["bancos"][banco]["frequencia"]


def arquivo(nome: str = "crb_setor") -> Path:
    return OUT / f"{nome}.csv"


# ---------------------------------------------------------------- nomes de setor
def _chave(nome: str) -> str:
    """'PETROQUÍMICA & QUÍMICA' e 'PETROQUÍMICAEQUÍMICA' (PDF sem espaço) viram a mesma chave."""
    return re.sub(r"[^a-z0-9]", "", sem_acento(nome).lower().replace("&", "e"))


@lru_cache(maxsize=1)
def _depara() -> dict[tuple[str, str, str], tuple[str, str]]:
    """(banco, origem, chave do nome) -> (setor comum, nome como está no de-para)."""
    mapa = {}
    for bloco in ("setores", "outros"):
        for setor, s in cfg()[bloco].items():
            for b in bancos():
                for nome in s.get(b) or []:
                    origem, nome = ("publico", nome[8:]) if nome.startswith("publico/") else ("", nome)
                    mapa[b, origem, _chave(nome)] = (setor, nome)
    return mapa


def setor_de(banco: str, origem: str, nome: str) -> tuple[str, str] | None:
    return _depara().get((banco, origem, _chave(nome)))


# ---------------------------------------------------------------- leitura das planilhas
def abas(caminho: Path, quais) -> dict[str, list[list]]:
    """Abas cujo nome passa em `quais`, como listas de linhas. Lê .xls e .xlsx, inclusive o 'Strict Open XML' do Bradesco 2T23."""
    if caminho.suffix == ".xls":
        import xlrd
        wb = xlrd.open_workbook(caminho)
        return {s.name: [[None if v == "" else v for v in s.row_values(i)] for i in range(s.nrows)] for s in wb.sheets() if quais(s.name)}
    import openpyxl
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        kw = {"read_only": True, "data_only": True, "keep_links": False}
        try:
            wb = openpyxl.load_workbook(caminho, **kw)
        except TypeError:
            wb = openpyxl.load_workbook(_xlsx_comum(caminho), **kw)
        return {s: [list(r) for r in wb[s].iter_rows(values_only=True)] for s in wb.sheetnames if quais(s)}


def _xlsx_comum(caminho: Path) -> io.BytesIO:
    """Cópia em memória com os endereços de nome usuais e sem as referências externas, que o openpyxl não aceita."""
    base, comum = b"http://purl.oclc.org/ooxml/", b"http://schemas.openxmlformats.org/"
    saida = io.BytesIO()
    with zipfile.ZipFile(caminho) as z, zipfile.ZipFile(saida, "w") as w:
        for i in z.namelist():
            d = z.read(i)
            if i.endswith((".xml", ".rels")):
                d = d.replace(base + b"officeDocument/relationships", comum + b"officeDocument/2006/relationships")
                d = d.replace(base + b"spreadsheetml/main", comum + b"spreadsheetml/2006/main")
            if i == "xl/workbook.xml":
                d = re.sub(rb"<externalReferences.*?</externalReferences>", b"", d, flags=re.S)
            w.writestr(i, d)
    saida.seek(0)
    return saida


def _txt(v) -> str:
    return re.sub(r"\s+", " ", str(v)).strip(" \\") if v is not None else ""


def _num(v) -> float | None:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    return 0.0 if _txt(v) in ("-", "–") else None


def _nome(linha: list) -> str:
    return next((_txt(x) for x in linha if isinstance(x, str) and _txt(x)), "")


def _nums(linha: list) -> list[float]:
    return [n for n in (_num(x) for x in linha) if n is not None]


def _soltos(linha: list) -> list[float]:
    """Só números de verdade: traço sozinho não conta."""
    return [float(x) for x in linha if isinstance(x, (int, float)) and not isinstance(x, bool)]


class _Leitura:
    """Junta exposição e ativos problemáticos do mesmo setor, lidos de abas ou lados diferentes da tabela."""

    def __init__(self, banco: str, tri: str, escala: float = 1.0):
        self.banco, self.tri, self.escala, self.linhas, self.ausentes = banco, tri, escala, {}, []

    def por(self, nome: str, campo: str, valor: float | None, origem: str = "") -> None:
        if valor is None:
            return
        if _chave(nome).startswith(("total", "resultado")):
            chave = (TOTAL, "Total")
        else:
            achado = setor_de(self.banco, origem, nome)
            if achado is None:
                self.ausentes.append(f"{origem + '/' if origem else ''}{nome}")
                return
            chave = (origem, achado[1])
        lin = self.linhas.setdefault(chave, {"banco": self.banco, "tri": self.tri, "origem": chave[0], "setor": chave[1],
                                             "exposicao": None, "problematicos": None})
        lin[campo] = round(valor / self.escala, 3)

    def pronto(self) -> list[dict]:
        if self.ausentes:
            raise ValueError(f"{self.banco} {self.tri}: setor fora do de-para (config/crb.yaml): {', '.join(sorted(set(self.ausentes)))}")
        return list(self.linhas.values())


def _bradesco(arq: Path, tri: str) -> list[dict]:
    a = abas(arq, lambda s: s in ("CRBa", "CRBb", "CRBe", "CRBf"))
    exp, prob = (a["CRBe"], a["CRBf"]) if "CRBf" in a else (a["CRBa"], a["CRBb"])
    lei = _Leitura("bradesco", tri)
    for campo, linhas in (("exposicao", exp), ("problematicos", prob)):
        for r in linhas[10:]:
            nome = next((_txt(x) for x in r[:3] if _txt(x)), "")
            if nome.startswith("Região"):
                break
            v = _nums(r[1:])
            if not nome or nome.startswith(("R$", "Setor")) or len(v) < 3:
                continue
            lei.por(nome, campo, (v[4] if len(v) >= 5 else v[-1]) if campo == "exposicao" else v[0])
    return lei.pronto()


def _bb(arq: Path, tri: str) -> list[dict]:
    a = abas(arq, lambda s: s in ("CRB_a", "CRB_b"))
    lei = _Leitura("bb", tri, escala=1000)                 # a planilha está em R$ mil
    for campo, aba, col in (("exposicao", "CRB_a", 0), ("problematicos", "CRB_b", 1)):     # CRB_b: baixas, problemáticos, provisão
        dentro = False
        for r in a[aba]:
            nome, v = _nome(r), _soltos(r)
            if nome.startswith("Setor Econ"):
                dentro = True
            elif dentro and v:
                lei.por(nome, campo, v[col] if col < len(v) else None)
                if nome.startswith("Total"):
                    break
    return lei.pronto()


def _santander(arq: Path, tri: str) -> list[dict]:
    a = abas(arq, lambda s: s.startswith("CRB"))
    antigo = ordem(tri) < ordem("1T22")                    # até 2021: só exposição, por região, em R$ mil
    lei = _Leitura("santander", tri, escala=1000 if antigo else 1)
    for aba, linhas in a.items():
        texto = " ".join(_txt(x) for r in linhas for x in r if isinstance(x, str)).lower()
        if "setor" not in texto or (antigo and aba == "CRBb"):
            continue
        ext = next(([_txt(x) for x in r].index("Exterior") for r in linhas if any(_txt(x) == "Exterior" for x in r)), None) if antigo else None
        campo = "problematicos" if "baixas" in texto and not antigo else "exposicao"
        dentro = False
        for r in linhas:
            nome = _nome(r)
            dentro = dentro or nome in ("Pessoas Físicas", "Pessoa Física")
            if not dentro or not nome or nome == "Setor Privado":
                continue
            v = _nums(r[next(i for i, x in enumerate(r) if isinstance(x, str) and _txt(x)) + 1:])
            if not v:
                continue
            if antigo:
                if "Total" in nome or "Total" in _txt(r[1]):
                    break
                lei.por(nome, campo, (_num(r[ext - 1]) or 0) + (_num(r[ext]) or 0))
                continue
            lei.por(nome, campo, v[0] if campo == "problematicos" else v[-1])
            if nome.startswith("Total"):
                break
    return lei.pronto()


def _btg(arq: Path, tri: str) -> list[dict]:
    a = abas(arq, lambda s: s in ("CRB Setor Econômico", "CRBe", "CRBf"))
    lei = _Leitura("btg", tri)
    if "CRBe" not in a:                                    # 4T24: exposição líquida, bruta e problemáticos na mesma aba
        for r in a["CRB Setor Econômico"]:
            nome, v = _nome(r), _soltos(r)
            if nome.startswith("Prazo"):
                break
            if nome and len(v) == 3 and not nome.startswith("Setor"):
                lei.por(nome, "exposicao", v[0])
                lei.por(nome, "problematicos", v[2])
        return lei.pronto()
    for campo, aba in (("exposicao", "CRBe"), ("problematicos", "CRBf")):
        for r in a[aba]:
            nome, v = _nome(r), _soltos(r)
            if "Região" in nome:
                break
            if nome and len(v) >= 3 and not nome.startswith("Setor"):
                lei.por(nome, campo, v[-1] if campo == "exposicao" else v[0])
    return lei.pronto()


_N = r"(-|\(?\d[\d.]*\)?)"
_RX_ITAU = re.compile(rf"^(\D.*?) {_N} {_N} (\D.*?) {_N} {_N} {_N}$")


@lru_cache(maxsize=1)
def _texto(arq: Path) -> list[str]:
    from .pdftexto import texto
    return [l for _, l in texto(arq)]


def _itau(arq: Path, tri: str) -> list[dict]:
    """Relatório em PDF: a tabela traz exposição (líquida e bruta) à esquerda e problemáticos à direita, na mesma linha."""
    linhas = _texto(arq)
    ini = [i for i, l in enumerate(linhas) if _chave(l) == "exposicoesporsetoreconomico"]
    if not ini:
        raise ValueError(f"itau {tri}: tabela por setor não encontrada no PDF")
    return ler_itau_texto(linhas[ini[-1]:ini[-1] + 70], tri)


def ler_itau_texto(linhas: list[str], tri: str) -> list[dict]:
    lei, origem = _Leitura("itau", tri), ""
    valor = lambda s: 0.0 if s == "-" else (-1 if s[0] == "(" else 1) * float(s.strip("()").replace(".", ""))
    for l in linhas:
        m = _RX_ITAU.match(l)
        if not m:
            continue
        k = _chave(m[1])
        if k in ("pessoajuridica", "setorprivado", "setorpublico"):
            origem = "publico" if k == "setorpublico" else ""
            continue
        lei.por(m[1], "exposicao", valor(m[2]), origem if k != "pessoafisica" else "")
        lei.por(m[1], "problematicos", valor(m[5]), origem if k != "pessoafisica" else "")
        if k == "totalgeral":
            break
    return lei.pronto()


def ler_itau_planilha(arq: Path) -> tuple[list[dict], list[dict]]:
    """Planilha de anexos do Itaú: a série inteira por setor e o total da CR1 de cada data (para a conferência)."""
    a = abas(arq, lambda s: s in ("CRB Setor", "CRB Setor_Ativos Problemáticos", "CR1"))
    lidas: dict[str, _Leitura] = {}
    for campo, aba, titulo in (("exposicao", "CRB Setor", r"Total da Exposição \(Valor L"),
                               ("problematicos", "CRB Setor_Ativos Problemáticos", "Ativos Problem|Curso Anormal")):
        linhas = a[aba]
        for c in range(3, len(linhas[7])):
            if not re.match(titulo, _txt(linhas[7][c])):
                continue
            data = next((linhas[5][k] for k in range(c, min(c + 4, len(linhas[5]))) if isinstance(linhas[5][k], dt.datetime)), None)
            if data is None:
                continue
            tri = f"{data.month // 3}T{data.year % 100:02d}"
            lei, origem = lidas.setdefault(tri, _Leitura("itau", tri)), ""
            for r in linhas[8:51]:
                grupo, nome = _txt(r[0]), _txt(r[2])
                if grupo in ("Pessoa Jurídica", "Setor Público", "Setor Privado"):
                    origem = "publico" if grupo == "Setor Público" else ""
                    continue
                if nome or grupo in ("Pessoa Física", "Total Geral"):
                    lei.por(nome or grupo, campo, _num(r[c]) if c < len(r) else None, origem if nome else "")
    cr1 = []
    for c, data in enumerate(a["CR1"][2]):
        if isinstance(data, dt.datetime):
            linha = next(r for r in a["CR1"] if _txt(r[0]) == "4 Total" or (len(r) > 1 and _txt(r[1]) == "Total"))
            v = [_num(x) for x in linha[c - 4:c + 3]]
            tri = f"{data.month // 3}T{data.year % 100:02d}"
            if v[4]:
                cr1.append({"banco": "itau", "tri": tri, "item": "total", "valor": round(v[4], 3)})
            prob = v[1] if v[0] is None else _num(linha[c - 5])
            if prob:
                cr1.append({"banco": "itau", "tri": tri, "item": "problematicos", "valor": round(prob, 3)})
    return [l for x in lidas.values() for l in x.pronto()], cr1


LEITORES = {"itau": _itau, "bradesco": _bradesco, "bb": _bb, "santander": _santander, "btg": _btg}

# ---------------------------------------------------------------- perímetro: do que é feito o total e o que fica fora
# item: (aba, rótulo, posição do número na linha, contando do fim)
_ITENS = [
    ("credito", "CR1", "concessao de credito", -1),
    ("titulos_publicos", "CR1", "titulos soberanos nacionais", -1),
    ("outros_titulos", "CR1", "outros titulos", -1),
    ("fora_balanco", "CR1", "operacoes nao contabilizadas no balanco patrimonial", -1),
    ("total", "CR1", "total", -1),
    ("problematicos", "CR1", "total", -6),
    ("participacoes", "CR4", "participacoes societarias e instrumentos de divida subordinada", -6),
    ("securitizacao", "SEC1", "varejo (total)", -1),       # cotas que o banco comprou, como investidor
    ("securitizacao", "SEC1", "atacado (total)", -1),
    ("fundos_rwa", "OV1", "cotas de fundos nao consolidados", -3),
]
DENTRO = ("credito", "outros_titulos", "fora_balanco", "titulos_publicos")


def ler_perimetro(tabelas: dict[str, list[tuple[str, list[float]]]], banco: str, tri: str, escala: float = 1.0) -> list[dict]:
    """`tabelas`: aba -> [(rótulo, números)]. Devolve o que achou; as quatro partes precisam somar o total da CR1."""
    v: dict[str, float] = {}
    for item, aba, rotulo, pos in _ITENS:
        for nome, nums in tabelas.get(aba, []):
            limpo = re.sub(r"^(\d+[ab]?\s+)?(dos quais:\s*)?", "", sem_acento(nome).lower())
            onde = -4 if item == "problematicos" and len(nums) < 6 else pos     # até 2022 a CR1 tinha uma coluna só de provisão
            if len(nums) < abs(onde) or not (limpo.startswith(rotulo) if rotulo != "total" else re.match(r"total\b", limpo)):
                continue
            v[item] = v.get(item, 0) + nums[onde] / escala if item in ("securitizacao", "fundos_rwa") else v.get(item, nums[onde] / escala)
    if all(k in v for k in (*DENTRO, "total")) and not _fecha(sum(v[k] for k in DENTRO), v["total"]):
        raise ValueError(f"{banco} {tri}: as partes da CR1 somam {sum(v[k] for k in DENTRO):,.0f} e o total é {v['total']:,.0f}")
    return [{"banco": banco, "tri": tri, "item": k, "valor": round(x, 3)} for k, x in v.items()]


def _perimetro_planilha(arq: Path, banco: str, tri: str) -> list[dict]:
    a = abas(arq, lambda s: s in ("CR1", "CR4", "SEC1", "OV1"))
    escala = 1000 if banco == "bb" or (banco == "santander" and ordem(tri) < ordem("1T22")) else 1
    return ler_perimetro({s: [(_rotulo(r), _nums(r)) for r in linhas] for s, linhas in a.items()}, banco, tri, escala)


def _rotulo(linha: list) -> str:
    """O texto mais longo da linha: a primeira célula pode ser só o número do item ('2b')."""
    return max((_txt(x) for x in linha if isinstance(x, str)), key=len, default="")


def _perimetro_itau(arq: Path, tri: str) -> list[dict]:
    aba, tabelas = None, {}
    rx = re.compile(r"^(\D.*?)((?: (?:-|\(?\d[\d.]*\)?%?))+)$")
    # o PDF junta palavras ("Concessãode crédito"): os rótulos voltam a ter espaço pela lista de itens
    nomes = {_chave(r): r for _, _, r, _ in _ITENS}
    for l in _texto(arq):
        if m := re.match(r"^(CR1|CR4|SEC1|OV1|[A-Z]{2,4}\d?[a-z]?)\s?[:–-]", l):
            aba = m[1] if m[1] in ("CR1", "CR4", "SEC1", "OV1") else None
        m = rx.match(l) if aba else None
        if not m:
            continue
        k = re.sub(r"^dosquais", "", _chave(m[1]))
        nome = next((r for c, r in nomes.items() if k.startswith(c) and (c != "total" or k == "total")), None)
        if nome:
            nums = [0.0 if t == "-" else (-1 if t[0] == "(" else 1) * float(t.strip("()%").replace(".", "")) for t in m[2].split()]
            tabelas.setdefault(aba, []).append((nome, nums))
    return ler_perimetro(tabelas, "itau", tri)


# ---------------------------------------------------------------- conferência
def _fecha(a: float, b: float) -> bool:
    return abs(a - b) <= max(TOLERANCIA * abs(b), 1.5)


def conferir(linhas: list[dict]) -> list[str]:
    """Setores que não somam o total publicado, por banco, trimestre e medida."""
    ruins, grupos = [], {}
    for l in linhas:
        grupos.setdefault((l["banco"], l["tri"]), []).append(l)
    for (b, t), ls in grupos.items():
        for campo in ("exposicao", "problematicos"):
            total = next((l[campo] for l in ls if l["origem"] == TOTAL), None)
            soma = [l[campo] for l in ls if l["origem"] != TOTAL and l[campo] is not None]
            if total is not None and not _fecha(sum(soma), total):
                ruins.append(f"{b} {t} {campo}: setores somam {sum(soma):,.0f} e o total é {total:,.0f}")
    return ruins


# ---------------------------------------------------------------- base
def ler() -> list[dict]:
    return _ler_csv("crb_setor", CAMPOS, ("exposicao", "problematicos"))


def ler_base_perimetro() -> list[dict]:
    return _ler_csv("crb_perimetro", CAMPOS_PERIMETRO, ("valor",))


def ler_arquivos() -> list[dict]:
    return _ler_csv("crb_arquivos", CAMPOS_ARQUIVO, ())


def _ler_csv(nome: str, campos: tuple, numericos: tuple) -> list[dict]:
    if not arquivo(nome).exists():
        return []
    with arquivo(nome).open(encoding="utf-8", newline="") as f:
        return [{k: (float(l[k]) if l[k] != "" else None) if k in numericos else l[k] for k in campos} for l in csv.DictReader(f)]


def _gravar(nome: str, campos: tuple, linhas: list[dict]) -> None:
    pos = {b: i for i, b in enumerate(bancos())}
    linhas = sorted(linhas, key=lambda l: (pos[l["banco"]], ordem(l["tri"])))          # estável: mantém a ordem dos setores
    num = lambda v: "" if v is None else f"{v:.3f}".rstrip("0").rstrip(".") if isinstance(v, float) else v
    OUT.mkdir(parents=True, exist_ok=True)
    with arquivo(nome).open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(campos)
        w.writerows([num(l[c]) for c in campos] for l in linhas)


# ---------------------------------------------------------------- sites
_RX_TRI = re.compile(r"(?<!\d)([1-4])\s?[TQ]\s?(?:20)?(\d{2})(?!\d)", re.IGNORECASE)
_RX_MES = re.compile(r"(marco|junho|setembro|dezembro) de (20\d{2})")


def tri_do_titulo(titulo: str) -> str | None:
    """O trimestre sai do título: o campo do site às vezes vem trocado (no Santander, o 3T26 está marcado como 4T26)."""
    if m := _RX_TRI.search(titulo):
        return f"{m[1]}T{m[2]}"
    if m := _RX_MES.search(sem_acento(titulo).lower()):
        return f"{MESES[m[1][:3]] // 3}T{m[2][2:]}"
    return None


def listar(banco: str, ano: int) -> list[dict]:
    from . import fetch
    c = cfg()["bancos"][banco]
    if c.get("plataforma") == "solutions_ir":
        r = fetch.SESSAO.get(f"https://api.solutions-ir.com/v2/files/{c['empresa_id']}", timeout=60,
                             params={"language": "pt", "categories": c["categoria"], "date": f"{ano}-12-01"})
        r.raise_for_status()
        docs = [(d["title"], d.get("deliveryDate") or d.get("createdAt"), d["url"])
                for itens in (r.json().get("categories") or {}).values() for d in itens]
    else:
        r = fetch.SESSAO.post(f"https://apicatalog.mziq.com/filemanager/company/{c['mz_id']}/filter/categories/year/meta", timeout=60,
                              json={"year": ano, "categories": [c["categoria"]], "language": "pt_BR", "published": True})
        r.raise_for_status()
        dados = r.json().get("data")
        if dados is None:
            raise ValueError("o site respondeu sem a lista de arquivos")
        docs = [(d.get("file_title") or "", d.get("file_date"), d["file_url"]) for d in dados["document_metas"]]
    out = []
    for titulo, data, url in docs:
        tri = tri_do_titulo(titulo)
        if tri and (banco != "bb" or "anexo" in titulo.lower()) and c.get("titulo", "") in titulo:
            out.append({"banco": banco, "tri": tri, "titulo": _txt(titulo), "data": (data or "")[:10], "url": url})
    return out


def _devidos(banco: str) -> set[str]:
    """Trimestres que o banco deve ter publicado com abertura por setor, do início da série até hoje."""
    t, hoje, out = cfg()["bancos"][banco].get("desde", cfg()["inicio"]), dt.date.today(), set()
    while ordem(t) <= (hoje.year, (hoje.month - 1) // 3 + 1):
        if frequencia(banco) == "trimestre" or t.startswith("4T"):
            out.add(t)
        t = deslocar(t, 1)
    return out


def _baixar(doc: dict, pasta: Path) -> Path:
    from . import fetch
    r = fetch.SESSAO.get(doc["url"], timeout=180)
    r.raise_for_status()
    b = r.content
    ext = ".pdf" if b[:4] == b"%PDF" else ".xls" if b[:4] == b"\xd0\xcf\x11\xe0" else ".xlsx" if b[:2] == b"PK" else None
    if ext is None:
        raise ValueError(f"arquivo de tipo inesperado: {doc['titulo']}")
    destino = pasta / f"{doc['banco']}_{doc['tri']}{ext}"
    destino.write_bytes(b)
    return destino


def ler_documento(arq: Path, banco: str, tri: str) -> tuple[list[dict], list[dict]]:
    """Setores e perímetro de um arquivo. Erro se os setores não somam o total ou se há nome fora do de-para."""
    linhas = LEITORES[banco](arq, tri)
    if not linhas or not any(l["origem"] == TOTAL for l in linhas) and ordem(tri) >= ordem("1T22"):
        raise ValueError(f"{banco} {tri}: tabela por setor sem total")
    if ruins := conferir(linhas):
        raise ValueError("; ".join(ruins))
    return linhas, _perimetro_itau(arq, tri) if banco == "itau" else _perimetro_planilha(arq, banco, tri)


def atualizar(todos: bool = False, so: list[str] | None = None) -> tuple[list[str], list[str]]:
    """Busca o que falta. Devolve (entraram, avisos). Falha em um arquivo não impede os outros nem tira nada da base."""
    linhas, perim, arqs = ler(), ler_base_perimetro(), ler_arquivos()
    entraram, avisos = [], []
    hoje = dt.date.today()
    with tempfile.TemporaryDirectory() as tmp:
        for banco in so or bancos():
            # o que veio da planilha do Itaú já traz as revisões do banco; o PDF da época não volta por cima
            tem = {a["tri"] for a in arqs if a["banco"] == banco and a["titulo"].startswith(PLANILHA)} if todos else \
                {l["tri"] for l in linhas if l["banco"] == banco}
            faltam = _devidos(banco) - tem
            if not faltam:
                continue
            docs = {}
            for ano in sorted({ordem(t)[0] for t in faltam} & set(range(2020, hoje.year + 1))):
                try:
                    docs |= {d["tri"]: d for d in listar(banco, ano) if d["tri"] in faltam}
                except Exception as e:  # noqa: BLE001 — site fora do ar não para os outros bancos
                    avisos.append(f"{banco} {ano}: {type(e).__name__}: {str(e)[:120]}")
            for tri, doc in sorted(docs.items(), key=lambda x: ordem(x[0])):
                try:
                    novas, per = ler_documento(_baixar(doc, Path(tmp)), banco, tri)
                except Exception as e:  # noqa: BLE001 — o trimestre fica fora e o aviso diz por quê
                    avisos.append(f"{banco} {tri}: {type(e).__name__}: {str(e)[:300]}")
                    continue
                fora = lambda ls: [l for l in ls if (l["banco"], l["tri"]) != (banco, tri)]
                linhas, perim, arqs = fora(linhas) + novas, fora(perim) + per, fora(arqs) + [doc]
                entraram.append(f"{banco} {tri}")
    if entraram:
        gravar(linhas, perim, arqs)
    return entraram, avisos


def gravar(linhas: list[dict], perim: list[dict], arqs: list[dict]) -> None:
    _gravar("crb_setor", CAMPOS, linhas)
    _gravar("crb_perimetro", CAMPOS_PERIMETRO, perim)
    _gravar("crb_arquivos", CAMPOS_ARQUIVO, arqs)


def _difere_da_cr1(linhas: list[dict], cr1: list[dict]) -> set[str]:
    """Trimestres em que o total da tabela por setor não é o da CR1 do mesmo arquivo."""
    v = {(l["tri"], l["item"]): l["valor"] for l in cr1}
    return {l["tri"] for l in linhas if l["origem"] == TOTAL for campo, item in (("exposicao", "total"), ("problematicos", "problematicos"))
            if l[campo] is not None and v.get((l["tri"], item)) is not None and ordem(l["tri"]) >= ordem(cfg()["problematicos_desde"])
            and not _fecha(l[campo], v[l["tri"], item])}


def entrar_itau_planilha(arq: Path) -> tuple[list[str], list[str]]:
    """Troca a série por setor do Itaú pela da planilha; do perímetro, só atualiza o total e os problemáticos da CR1.

    Trimestre em que a planilha não fecha com a própria CR1 fica com o PDF da época (em jun/25 ela traz 62.203 de problemáticos
    contra 62.738 na CR1 e no PDF, e põe em Bancos o que o PDF põe em Serviços). Devolve (trimestres que entraram, que ficaram com o PDF)."""
    novas, cr1 = ler_itau_planilha(arq)
    if ruins := conferir(novas):
        raise ValueError("; ".join(ruins))
    fora = _difere_da_cr1(novas, cr1)
    novas = [l for l in novas if l["tri"] not in fora]
    velhas = {a["tri"] for a in ler_arquivos() if a["banco"] == "itau" and a["titulo"].startswith(PLANILHA)} & fora
    tris = sorted({l["tri"] for l in novas} | velhas, key=ordem)      # `velhas`: sai o que tinha vindo de planilha e o robô busca o PDF
    chaves = {(l["tri"], l["item"]) for l in cr1 if l["tri"] in tris}
    linhas = [l for l in ler() if l["banco"] != "itau" or l["tri"] not in tris] + novas
    perim = [l for l in ler_base_perimetro() if l["banco"] != "itau" or (l["tri"], l["item"]) not in chaves] + [l for l in cr1 if l["tri"] in tris]
    doc = {"banco": "itau", "titulo": f"{PLANILHA}, {max(tris, key=ordem)}", "data": "", "url": "https://www.itau.com.br/relacoes-com-investidores/"}
    arqs = [l for l in ler_arquivos() if l["banco"] != "itau" or l["tri"] not in tris] + [dict(doc, tri=t) for t in tris if t not in fora]
    gravar(linhas, perim, arqs)
    return [t for t in tris if t not in fora], sorted(fora, key=ordem)


# ---------------------------------------------------------------- acesso aos números
CORP = "corp"                                              # soma dos 14 setores corporativos


class Setores:
    """Exposição e ativos problemáticos por banco, trimestre e setor comum, em R$ bi. Ausência é None, nunca zero."""

    def __init__(self, linhas: list[dict], perimetro: list[dict] = (), arquivos: list[dict] = ()):
        c = cfg()
        self.nomes = {k: x["nome"] for bloco in ("setores", "outros") for k, x in c[bloco].items()} | {CORP: "Carteira corporativa", TOTAL: "Total da CRB"}
        self.setores, self.outros, self.familias = list(c["setores"]), list(c["outros"]), c["familias"]
        self.da_familia = {f: [k for k in self.setores if c["setores"][k]["familia"] == f] for f in self.familias}
        self.quebras = c["quebras"]
        self.originais: dict[tuple[str, str], list[tuple]] = {}
        self._v: dict[tuple[str, str, str], list] = {}
        desde = ordem(c["problematicos_desde"])
        for l in linhas:
            b, t = l["banco"], l["tri"]
            setor = TOTAL if l["origem"] == TOTAL else setor_de(b, l["origem"], l["setor"])[0]
            exp = None if l["exposicao"] is None else l["exposicao"] / 1e3
            prob = None if l["problematicos"] is None or ordem(t) < desde else l["problematicos"] / 1e3
            if setor != TOTAL:
                self.originais.setdefault((b, t), []).append((setor, l["setor"], l["origem"], exp, prob))
            for k in (setor,) + ((CORP,) if setor in self.setores else ()):
                v = self._v.setdefault((b, t, k), [None, None])
                for i, x in enumerate((exp, prob)):
                    v[i] = v[i] if x is None else (v[i] or 0) + x
        for b, t in list(self.originais):                  # Santander até 2021 não publica a linha de total: vale a soma
            if (b, t, TOTAL) not in self._v:
                partes = [v for (bb, tt, k), v in self._v.items() if (bb, tt) == (b, t) and k != CORP]
                self._v[b, t, TOTAL] = [sum(p[0] for p in partes if p[0] is not None), None]
        self.perimetro = {(l["banco"], l["tri"], l["item"]): l["valor"] / 1e3 for l in perimetro if l["valor"] is not None}
        self.arquivos = {(l["banco"], l["tri"]): l for l in arquivos}

    def tris(self, banco: str) -> list[str]:
        return sorted({t for b, t in self.originais if b == banco}, key=ordem)

    def comuns(self, bancos_: list[str], freq: str) -> list[str]:
        """Trimestres em que todos os bancos têm dado; 'dezembro' fica só com os 4T."""
        if not bancos_:
            return []
        ts = set.intersection(*(set(self.tris(b)) for b in bancos_))
        return sorted((t for t in ts if freq == "trimestre" or t.startswith("4T")), key=ordem)

    def separa(self, banco: str, setor: str) -> bool:
        """O banco publica alguma linha desse setor?"""
        return bool({**cfg()["setores"], **cfg()["outros"]}.get(setor, {}).get(banco)) or setor in (CORP, TOTAL)

    def exposicao(self, banco: str, tri: str, setor: str) -> float | None:
        return self._v.get((banco, tri, setor), (None, None))[0]

    def problematicos(self, banco: str, tri: str, setor: str) -> float | None:
        return self._v.get((banco, tri, setor), (None, None))[1]

    def soma(self, medida: str, bancos_: list[str], tri: str, setores: list[str] | str) -> float | None:
        """Soma o que existe; None quando nenhum banco tem o número."""
        ks = [setores] if isinstance(setores, str) else setores
        vs = [v for b in bancos_ for k in ks if (v := getattr(self, medida)(b, tri, k)) is not None]
        return sum(vs) if vs else None

    def indice(self, bancos_: list[str], tri: str, setores: list[str] | str) -> float | None:
        """Ativos problemáticos sobre a exposição, só com os bancos que têm as duas medidas."""
        bs = [b for b in bancos_ if self.soma("problematicos", [b], tri, setores) is not None]
        p, x = self.soma("problematicos", bs, tri, setores), self.soma("exposicao", bs, tri, setores)
        return None if p is None or not x else p / x

    def quebra(self, banco: str, de: str, ate: str) -> dict | None:
        """A troca de lista de setores do banco entre as duas datas, se houve."""
        return next((q for q in self.quebras if q["banco"] == banco and ordem(de) < ordem(q["tri"]) <= ordem(ate)), None)

    def comparaveis(self, bancos_: list[str], tri: str, setor: str = CORP, passo: int = 4) -> list[str]:
        """Bancos que podem ser comparados com `passo` trimestres antes: têm dado nas duas datas e não trocaram a lista no meio."""
        antes = deslocar(tri, -passo)
        fixo = setor in (TOTAL, "pf", "governo")           # linhas que a troca de lista não altera
        return [b for b in bancos_ if self.exposicao(b, antes, setor) is not None and self.exposicao(b, tri, setor) is not None
                and (fixo or not self.quebra(b, antes, tri))]

    def var12(self, bancos_: list[str], tri: str, setor: str) -> float | None:
        return self.variacao(bancos_, tri, setor, 4)

    def variacao(self, bancos_: list[str], tri: str, setor: str, passo: int) -> float | None:
        """Crescimento da exposição contra `passo` trimestres antes (4 = um ano, 1 = trimestre anterior)."""
        bs = self.comparaveis(bancos_, tri, setor, passo)
        a, v = self.soma("exposicao", bs, deslocar(tri, -passo), setor), self.soma("exposicao", bs, tri, setor)
        return None if not a or a < .5 or v is None else v / a - 1      # base menor que R$ 500 milhões não dá variação útil

    def dif12(self, bancos_: list[str], tri: str, setor: str) -> float | None:
        """Diferença do índice de problemáticos em um ano, em fração (0,01 = 1 p.p.)."""
        bs = self.comparaveis(bancos_, tri, setor)
        a, v = self.indice(bs, deslocar(tri, -4), setor), self.indice(bs, tri, setor)
        return None if a is None or v is None else v - a


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--todos", action="store_true")
    p.add_argument("--bancos", default="")
    p.add_argument("--itau-planilha", type=Path)
    a = p.parse_args()
    if a.itau_planilha:
        tris, fora = entrar_itau_planilha(a.itau_planilha)
        print(f"CRB por setor: Itaú de {tris[0]} a {tris[-1]} pela planilha" + (f"; pelo PDF, porque a planilha não fecha com a CR1: {', '.join(fora)}" if fora else ""))
        if fora:
            a.bancos = "itau"                              # busca agora o PDF do que faltou
        else:
            return
    entraram, avisos = atualizar(a.todos, [b for b in a.bancos.split(",") if b] or None)
    print("CRB por setor:", ", ".join(entraram) if entraram else "nada novo")
    for x in avisos:
        print("::warning::" + x if "GITHUB_ACTIONS" in __import__("os").environ else "  ! " + x, file=sys.stderr)


if __name__ == "__main__":
    main()
