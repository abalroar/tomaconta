"""Aplica as regras de config/bancos/<banco>.yaml sobre os arquivos de RI e monta a base em formato longo.

Cada item bruto é um 'Ctrl+F': {fonte, aba, linha} numa planilha, {fonte, texto} numa linha de PDF
ou {fonte, grafico} nos rótulos de um gráfico de PDF.
A 'receita' de cada banco combina itens brutos nas métricas comuns da máscara.
"""
from __future__ import annotations

import ast
import csv
import operator as op
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from . import ancora, pdfgrafico, pdftexto, planilha
from .periodo import deslocar, eh_trimestre, ordem

from .caminhos import CFG, OUT, RAW
ESCALA = {"reais": 1e-9, "mil": 1e-6, "milhoes": 1e-3, "bi": 1.0, "un": 1.0, "frac": 1.0, "pct100": 0.01}


@dataclass
class Registro:
    banco: str
    item: str
    periodo: str
    valor: float
    safra: str       # trimestre do arquivo de onde o número saiu
    origem: str      # arquivo › aba/página › linha › rótulo encontrado


def _escalar(v: float, unidade: str) -> float:
    if unidade == "pct_auto":  # séries longas que mudaram de 15,1 para 0,151 no meio do caminho
        return v / 100 if abs(v) > 1.5 else v
    return v * ESCALA[unidade]


def config(banco: str) -> dict:
    return yaml.safe_load((CFG / "bancos" / f"{banco}.yaml").read_text())


@lru_cache(maxsize=None)
def _kerning(banco: str) -> bool:
    """Conserto de milhar quebrado no PDF ('7 9.699' -> '79.699'). Vale por padrão; o banco desliga com `kerning: false`
    quando a tabela traz variações pequenas antes de um milhar ('-12 3.208' viraria '-123.208')."""
    return bool(config(banco).get("kerning", True))


def bancos() -> list[str]:
    ordem_fixa = ["santander", "bradesco", "itau", "bb", "cef", "nubank", "btg", "inter", "banrisul", "abc", "pagbank", "basa"]
    achados = {p.stem for p in (CFG / "bancos").glob("*.yaml")}
    return [b for b in ordem_fixa if b in achados] + sorted(achados - set(ordem_fixa))


def safras(banco: str) -> list[str]:
    pasta = RAW / banco
    return sorted((p.name for p in pasta.iterdir() if p.is_dir() and eh_trimestre(p.name)), key=ordem) if pasta.exists() else []


def _arquivo(banco: str, safra: str, fonte: str) -> Path | None:
    for ext in (".xlsx", ".xlsm", ".xls", ".pdf"):
        p = RAW / banco / safra / f"{fonte}{ext}"
        if p.exists():
            return p
    return None


def extrair_item(banco: str, safra: str, nome: str, regra, conhecidos: dict[str, float] | None = None) -> tuple[list[Registro], str | None]:
    """Devolve (registros, erro). erro != None significa que nem a regra nem a âncora acharam o número.
    `conhecidos` ({período: valor} que a base já tem para o item) liga a âncora pelo histórico quando a regra falha."""
    regs, erro = _pela_regra(banco, safra, nome, regra)
    if erro and conhecidos:
        regs = _pela_ancora(banco, safra, nome, regra, conhecidos)
        if regs:
            return regs, None
    return regs, erro


def _pela_ancora(banco: str, safra: str, nome: str, regra, conhecidos: dict[str, float]) -> list[Registro]:
    for r in (regra if isinstance(regra, list) else [regra]):
        arq = _arquivo(banco, safra, r["fonte"])
        if arq is None or "grafico" in r:
            continue
        un, sinal = r.get("unidade", "milhoes"), r.get("sinal", 1)
        if arq.suffix == ".pdf":
            conv = (lambda v: sinal * v / 100) if un == "pct" else (lambda v: sinal * _escalar(v, un))
            a = ancora.em_pdf(arq, safra, conhecidos, r.get("colunas", [0]), conv, r.get("kerning", _kerning(banco)), un == "pct")
            if a:
                nums, pag, linha = a
                origem = f"{ancora.MARCA}{arq.name} › p.{pag} › “{linha[:90]}”"
                return [Registro(banco, nome, deslocar(safra, d), conv(nums[i].valor), safra, origem)
                        for i, d in enumerate(r.get("colunas", [0])) if d is not None and i < len(nums)]
            continue
        conv = lambda v: sinal * _escalar(v, un)
        a = ancora.em_planilha(arq, safra, conhecidos, conv, r)
        if a:
            vals, origem = a
            return [Registro(banco, nome, p, conv(v), safra, origem) for p, v in vals.items()]
    return []


def _pela_regra(banco: str, safra: str, nome: str, regra) -> tuple[list[Registro], str | None]:
    """`regra` pode ser uma lista de alternativas: vale a primeira que encontrar."""
    if isinstance(regra, list):
        erros = []
        for alt in regra:
            regs, erro = _pela_regra(banco, safra, nome, alt)
            if not erro:
                return regs, None
            erros.append(erro)
        return [], " | ".join(erros)
    arq = _arquivo(banco, safra, regra["fonte"])
    if arq is None:
        return [], f"arquivo '{regra['fonte']}' ausente em {banco}/{safra}"
    un, sinal = regra.get("unidade", "milhoes"), regra.get("sinal", 1)
    if arq.suffix == ".pdf" and "grafico" in regra:
        g = pdfgrafico.ler(str(arq), regra["grafico"], regra.get("quadro", 1), regra.get("ocorrencia", 1))
        if g is None:
            return [], f"gráfico /{regra['grafico']}/ não encontrado em {arq.name}"
        # série = cor do rótulo (opcional) + posição do valor na coluna (1 = maior, -1 = menor);
        # 'series' = quantos rótulos a coluna tem de ter ao todo: coluna com rótulo faltando ou sobrando não entra
        cor, pos, esperadas = regra.get("cor"), regra.get("posicao", 1), regra.get("series")
        qual = f"{abs(pos)}º {'maior' if pos > 0 else 'menor'}" + (f" entre os rótulos de cor {cor}" if cor else "")
        origem = f"{arq.name} › p.{g.pagina} › gráfico “{g.titulo[:60]}” › {qual} da coluna"
        regs, n = [], len(g.colunas)
        for k, col in enumerate(g.colunas):   # última coluna = trimestre do arquivo; as anteriores recuam um a um
            sel = [v for v, neutra in col if cor is None or neutra == (cor == "neutra")]
            if (esperadas and len(col) != esperadas) or len(sel) < abs(pos):
                continue
            v = sel[pos - 1] if pos > 0 else sel[pos]
            regs.append(Registro(banco, nome, deslocar(safra, k - (n - 1)), sinal * _escalar(v, un), safra, origem))
        if not regs or regs[-1].periodo != safra:
            return [], f"gráfico /{regra['grafico']}/ em {arq.name}: coluna do {safra} sem os rótulos esperados"
        return regs, None
    if arq.suffix == ".pdf":
        a = pdftexto.buscar(arq, regra["texto"], regra.get("apos"), regra.get("ocorrencia", 1),
                            so_pct=(un == "pct"), min_numeros=regra.get("min_numeros", 1),
                            kerning=regra.get("kerning", _kerning(banco)))
        if a is None:
            return [], f"texto /{regra['texto']}/ não encontrado em {arq.name}"
        origem = f"{arq.name} › p.{a.pagina} › “{a.linha[:90]}”"
        regs = []
        for i, desloc in enumerate(regra.get("colunas", [0])):
            if desloc is None or i >= len(a.numeros):
                continue
            v = a.numeros[i].valor
            v = v / 100 if un == "pct" else _escalar(v, un)
            regs.append(Registro(banco, nome, deslocar(safra, desloc), sinal * v, safra, origem))
        return regs, None
    aba = planilha.abrir(str(arq)).aba(regra["aba"])
    if aba is None:
        return [], f"aba /{regra['aba']}/ não existe em {arq.name}"
    a = aba.buscar(regra["linha"], regra.get("apos"), regra.get("ocorrencia", 1), regra.get("subcoluna"))
    if a is None:
        return [], f"linha /{regra['linha']}/ não encontrada na aba '{aba.titulo}'"
    origem = f"{arq.name} › {a.aba.strip()} › linha {a.linha} › “{a.rotulo[:70]}”"
    vals = a.valores
    if regra.get("acumulado"):
        vals = de_acumulado(vals)
        origem += " (trimestre = diferença entre acumulados)"
    return [Registro(banco, nome, p, sinal * _escalar(v, un), safra, origem) for p, v in vals.items()], None


def de_acumulado(vals: dict[str, float]) -> dict[str, float]:
    """Planilha que só traz o acumulado do ano (1T, 1S/6M, 9M, ano): cada trimestre é a diferença entre dois acumulados.
    Devolve os trimestres e o ano; o trimestre sem os dois acumulados vizinhos fica de fora."""
    out: dict[str, float] = {}
    anos = {p[-2:] for p in vals if len(p) >= 4 and p[-2:].isdigit()}
    for a in anos:
        acum = [vals.get(f"1T{a}"), vals.get(f"1S{a}", vals.get(f"6M{a}")), vals.get(f"9M{a}"), vals.get(f"20{a}")]
        for q in range(4):
            if acum[q] is None:
                continue
            if q == 0:
                out[f"1T{a}"] = acum[0]
            elif acum[q - 1] is not None:
                out[f"{q + 1}T{a}"] = acum[q] - acum[q - 1]
        if acum[3] is not None:
            out[f"20{a}"] = acum[3]
    return out


# ---------- fórmulas das receitas (só + - * / e nomes de itens) ----------
_OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv}


def calcular(expr: str, nomes: dict[str, float]) -> float | None:
    def ev(n):
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.Name):
            return nomes.get(n.id)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            v = ev(n.operand)
            return None if v is None else -v
        if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
            a, b = ev(n.left), ev(n.right)
            if a is None or b is None or (isinstance(n.op, ast.Div) and b == 0):
                return None
            return _OPS[type(n.op)](a, b)
        raise ValueError(f"expressão não suportada: {expr}")

    return ev(ast.parse(str(expr), mode="eval").body)


def montar_base(verboso: bool = True) -> tuple[list[Registro], list[str]]:
    """Lê todas as safras em ordem. Guarda a 1ª aparição de cada número e cada revisão posterior
    (uma linha nova só quando o valor muda), então a base carrega o 'original' e o 'revisado'.
    Quando a regra de um item falha, a âncora procura o número pelo histórico que a base já tem (ver ancora.py)."""
    base: list[Registro] = []
    erros: list[str] = []
    for banco in bancos():
        cfg = config(banco)
        ultimo: dict[tuple, float] = {}
        for safra in safras(banco):
            for nome, regra in cfg["itens"].items():
                conhecidos = {p: v for (it, p), v in ultimo.items() if it == nome}
                regs, erro = extrair_item(banco, safra, nome, regra, conhecidos)
                if erro and isinstance(regra, dict) and regra.get("opcional"):   # linha que só existe em parte da série
                    continue
                if erro:
                    erros.append(f"{banco} {safra} {nome}: {erro}")
                    continue
                for r in regs:
                    k = (r.item, r.periodo)
                    if ordem(r.periodo) > ordem(safra):
                        continue
                    ant = ultimo.get(k)
                    if ant is None or abs(ant - r.valor) > max(5e-5, 1e-9 * abs(ant)):
                        base.append(r)
                        ultimo[k] = r.valor
    # config/manual.yaml: último recurso para o que nenhum Ctrl+F acha (entra por cima, com a fonte anotada)
    manual = CFG / "manual.yaml"
    if manual.exists():
        for m in yaml.safe_load(manual.read_text()) or []:
            base.append(Registro(m["banco"], m["item"], m["periodo"], float(m["valor"]), m["periodo"], f"manual: {m.get('fonte', '')}"))
    if verboso:
        for e in erros:
            print("  ! ", e)
    return base, erros


def visao(base: list[Registro], ate_safra: str | None = None) -> dict:
    """{banco: {item: {periodo: valor}}} como se conhecia na safra `ate_safra` (None = mais recente),
    já com as receitas de cada banco aplicadas."""
    lim = ordem(ate_safra) if ate_safra else (9999, 9)
    idx: dict = {}
    for r in sorted(base, key=lambda r: ordem(r.safra)):
        if ordem(r.safra) <= lim:
            idx.setdefault(r.banco, {}).setdefault(r.item, {})[r.periodo] = r.valor
    for banco, itens in idx.items():
        receita = config(banco).get("receita") or {}
        for p in {p for v in itens.values() for p in v}:
            nomes = {k: v[p] for k, v in itens.items() if p in v}
            for metrica, expr in receita.items():
                v = calcular(expr, nomes)
                if v is not None:
                    itens.setdefault(metrica, {})[p] = v
                    nomes[metrica] = v
    return idx


def revisoes(base: list[Registro]) -> list[dict]:
    out, visto = [], {}
    for r in sorted(base, key=lambda r: ordem(r.safra)):
        k = (r.banco, r.item, r.periodo)
        if k in visto:
            a = visto[k]
            out.append({"banco": r.banco, "item": r.item, "periodo": r.periodo, "safra_anterior": a.safra,
                        "valor_anterior": a.valor, "safra_nova": r.safra, "valor_novo": r.valor})
        visto[k] = r
    return out


def gravar(base: list[Registro]) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    chave = lambda r: (bancos().index(r.banco), r.item, ordem(r.periodo), ordem(r.safra))
    with (OUT / "base.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(Registro.__dataclass_fields__))
        w.writeheader()
        for r in sorted(base, key=chave):
            d = asdict(r)
            d["valor"] = f"{r.valor:.6f}"
            w.writerow(d)
    with (OUT / "revisoes.csv").open("w", newline="") as f:
        campos = ["banco", "item", "periodo", "safra_anterior", "valor_anterior", "safra_nova", "valor_novo"]
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for r in revisoes(base):
            w.writerow({k: (f"{v:.6f}" if isinstance(v, float) else v) for k, v in r.items()})


def ler() -> list[Registro]:
    with (OUT / "base.csv").open() as f:
        return [Registro(d["banco"], d["item"], d["periodo"], float(d["valor"]), d["safra"], d["origem"]) for d in csv.DictReader(f)]
