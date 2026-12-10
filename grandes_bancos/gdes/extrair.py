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

# Res. CMN 4.966/21: os quatro grandes passaram a divulgar pelo critério novo em 1º/1/2025, sem reapresentar o passado
# (o Itaú reapresentou só 2024, pro forma). Trimestre até o CORTE é do critério anterior; o número desse critério leva o
# sufixo ANT no nome do item (ex.: cobertura_npl90_ant), para conviver com o do critério novo sem sobrescrever nada.
CORTE_4966 = "4T24"
ANT = "_ant"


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


def fontes_cfg() -> dict:
    return yaml.safe_load((CFG / "fontes.yaml").read_text())


def inicio() -> str:
    """Primeiro trimestre que o robô acompanha com todas as regras (as safras de antes são o acervo)."""
    return fontes_cfg().get("inicio", "4T25")


def historica(safra: str) -> bool:
    """Safra do acervo: arquivo anterior ao `inicio`, baixado só para o painel de crédito (config/fontes.yaml, `acervo`)."""
    return ordem(safra) < ordem(inicio())


def antes_da_4966(periodo: str) -> bool:
    return ordem(periodo) <= ordem(CORTE_4966)


def itens_da_safra(cfg: dict, safra: str) -> dict:
    """Regras que valem para a safra. Safra do acervo até o corte lê só os itens de `acervo.itens` do YAML do banco (o
    leiaute antigo costuma ser outro; 'principal' reaproveita a regra de `itens`); safra do acervo depois do corte lê os
    itens de `acervo.depois_do_corte` com a regra de `itens` (é o que o modo 'como divulgado' do painel usa)."""
    if not historica(safra):
        return cfg["itens"]
    ac = cfg.get("acervo") or {}
    if not antes_da_4966(safra):   # arquivo de 2025 do acervo: só os itens do painel, com a regra de hoje
        return {n: cfg["itens"][n] for n in ac.get("depois_do_corte") or [] if n in cfg["itens"]}
    out = {}
    for nome, regra in ((cfg.get("acervo") or {}).get("itens") or {}).items():
        if isinstance(regra, dict) and "safras" in regra and safra not in regra["safras"]:
            continue   # regra de leiaute que só um arquivo antigo tem (ex.: a DRE gerencial de 2022 no relatório do 4T22)
        out[nome] = cfg["itens"][nome] if regra == "principal" else regra
    return out


def _criterio(r: "Registro", acervo_cfg: dict | None) -> "Registro | None":
    """Põe o número no critério contábil certo.
    Item ANT (série descontinuada da planilha atual) só vale até o corte. Do acervo: arquivo até o corte é todo do
    critério anterior (vira item ANT); arquivo de 2025 em diante só contribui com os itens de `acervo.depois_do_corte`,
    nos trimestres do critério novo (o que o banco só divulga no trimestre corrente, como a frase de MPME do BB)."""
    if r.item.endswith(ANT):
        return r if antes_da_4966(r.periodo) else None
    if acervo_cfg is None:
        return r
    if antes_da_4966(r.safra):
        r.item += ANT
        return r
    return r if r.item in (acervo_cfg.get("depois_do_corte") or []) and not antes_da_4966(r.periodo) else None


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
        if "juntar" in r or r.get("colunas") == "direita" or r.get("seguintes"):   # leiaute variável: âncora não ajuda
            continue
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
    """`regra` pode ser uma lista de alternativas: vale a primeira que encontrar.
    {juntar: [...]} soma os períodos de várias regras (série partida em duas abas, como as descontinuadas do Santander):
    cada uma tem de achar, salvo a marcada `opcional`; no período repetido vale a primeira."""
    if isinstance(regra, dict) and "juntar" in regra:
        regs, vistos = [], set()
        for alt in regra["juntar"]:
            rs, erro = _pela_regra(banco, safra, nome, alt)
            if erro and not alt.get("opcional"):
                return [], erro
            for r in rs:
                if r.periodo not in vistos:
                    vistos.add(r.periodo)
                    regs.append(r)
        return (regs, None) if regs else ([], f"nenhuma das regras de {nome} achou")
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
        pers = pdfgrafico.periodos(g.eixo)     # trimestre de cada coluna pelo eixo; sem eixo legível, a última é o do arquivo
        if not pers or len(pers) != n:
            if historica(safra):                # no acervo o leiaute muda muito: sem eixo legível, não arrisca
                return [], f"gráfico /{regra['grafico']}/ em {arq.name}: eixo sem trimestres legíveis"
            pers = [deslocar(safra, k - (n - 1)) for k in range(n)]
        for k, col in enumerate(g.colunas):
            sel = [v for v, neutra in col if cor is None or neutra == (cor == "neutra")]
            if (esperadas and len(col) != esperadas) or len(sel) < abs(pos):
                continue
            v = sel[pos - 1] if pos > 0 else sel[pos]
            regs.append(Registro(banco, nome, pers[k], sinal * _escalar(v, un), safra, origem))
        if not regs or (regs[-1].periodo != safra and not historica(safra)):
            return [], f"gráfico /{regra['grafico']}/ em {arq.name}: coluna do {safra} sem os rótulos esperados"
        return regs, None
    if arq.suffix == ".pdf":
        a = pdftexto.buscar(arq, regra["texto"], regra.get("apos"), regra.get("ocorrencia", 1),
                            so_pct=(un == "pct"), min_numeros=regra.get("min_numeros", 1),
                            kerning=regra.get("kerning", _kerning(banco)), seguintes=regra.get("seguintes", 0))
        if a is None:
            return [], f"texto /{regra['texto']}/ não encontrado em {arq.name}"
        origem = f"{arq.name} › p.{a.pagina} › “{a.linha[:90]}”"
        nums = [n for n in a.numeros if n.inteiro] if regra.get("inteiros") else a.numeros
        colunas = regra.get("colunas", [0])
        if colunas == "direita":   # tabela que cresce um trimestre por vez: a última coluna é a do arquivo
            colunas = list(range(-(len(nums) - 1), 1))
        regs = []
        for i, desloc in enumerate(colunas):
            if desloc is None or i >= len(nums):
                continue
            v = nums[i].valor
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


def _acervo_publicado() -> dict[tuple[str, str], list[Registro]]:
    """Registros das safras do acervo que a base publicada já tem, por (banco, safra). Quando o arquivo antigo não está no
    disco (cache do Actions novo, volume novo na AWS), a base mantém o que já tinha lido dele em vez de perder o histórico."""
    if not (OUT / "base.csv").exists():
        return {}
    out: dict = {}
    for r in ler():
        if eh_trimestre(r.safra) and historica(r.safra) and not r.origem.startswith("manual:"):
            out.setdefault((r.banco, r.safra), []).append(r)
    return out


def montar_base(verboso: bool = True) -> tuple[list[Registro], list[str]]:
    """Lê todas as safras em ordem. Guarda a 1ª aparição de cada número e cada revisão posterior
    (uma linha nova só quando o valor muda), então a base carrega o 'original' e o 'revisado'.
    Quando a regra de um item falha, a âncora procura o número pelo histórico que a base já tem (ver ancora.py).
    Safras do acervo (antes do `inicio`) leem só os itens do painel de crédito; sem o arquivo no disco, ficam como estavam."""
    base: list[Registro] = []
    erros: list[str] = []
    lacunas: list[str] = []   # regra do acervo que não achou num arquivo antigo: aviso, não erro (o teste do painel cobre)
    publicado = _acervo_publicado()
    for banco in bancos():
        cfg = config(banco)
        ultimo: dict[tuple, float] = {}
        no_disco = safras(banco)
        guardadas = {s for (b, s) in publicado if b == banco and s not in no_disco}

        def guardar(r: Registro) -> None:
            k = (r.item, r.periodo)
            ant = ultimo.get(k)
            if ant is None or abs(ant - r.valor) > max(5e-5, 1e-9 * abs(ant)):
                base.append(r)
                ultimo[k] = r.valor

        for safra in sorted(set(no_disco) | guardadas, key=ordem):
            if safra not in no_disco:
                for r in publicado[(banco, safra)]:
                    guardar(r)
                continue
            acervo_cfg = (cfg.get("acervo") or {}) if historica(safra) else None
            for nome, regra in itens_da_safra(cfg, safra).items():
                conhecidos = {p: v for (it, p), v in ultimo.items() if it in (nome, nome + ANT)}
                regs, erro = extrair_item(banco, safra, nome, regra, conhecidos)
                if erro and isinstance(regra, dict) and regra.get("opcional"):   # linha que só existe em parte da série
                    continue
                if erro and acervo_cfg is not None:   # acervo: o leiaute muda de ano para ano e o trimestre vem de outro arquivo
                    lacunas.append(f"{banco} {safra} {nome}: {erro}")
                    continue
                if erro:
                    erros.append(f"{banco} {safra} {nome}: {erro}")
                    continue
                for r in regs:
                    if ordem(r.periodo) > ordem(safra):
                        continue
                    r = _criterio(r, acervo_cfg)
                    if r is not None:
                        guardar(r)
    # config/manual.yaml: último recurso para o que nenhum Ctrl+F acha (entra por cima, com a fonte anotada)
    manual = CFG / "manual.yaml"
    if manual.exists():
        for m in yaml.safe_load(manual.read_text()) or []:
            base.append(Registro(m["banco"], m["item"], m["periodo"], float(m["valor"]), m["periodo"], f"manual: {m.get('fonte', '')}"))
    if verboso:
        for e in erros:
            print("  ! ", e)
        if lacunas:
            print(f"  · acervo: {len(lacunas)} regra(s) sem achado em arquivo antigo (normal quando o trimestre vem de outro arquivo)")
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
        anteriores = {k[: -len(ANT)]: v for k, v in itens.items() if k.endswith(ANT)}
        for sufixo, fonte in (("", dict(itens)), (ANT, anteriores)):   # a mesma receita vale para o critério anterior
            for p in {p for v in fonte.values() for p in v}:
                nomes = {k: v[p] for k, v in fonte.items() if p in v}
                for metrica, expr in receita.items():
                    v = calcular(expr, nomes)
                    if v is not None:
                        itens.setdefault(metrica + sufixo, {})[p] = v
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
