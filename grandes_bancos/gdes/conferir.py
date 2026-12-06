"""Conferência dos números de cada banco no último trimestre, sem LLM: identidades, saltos e erro de escala.

Cada métrica do último trimestre sai com um status:
  confirmado    entra numa identidade que fecha (duas contas independentes dão o mesmo número)
  fonte única   lido pela regra, sem conferência possível
  a conferir    achado pela âncora (a regra precisa de ajuste), identidade que não fecha, salto fora do padrão
                ou provável erro de escala (×1.000)

Identidades:
  • automáticas, para todo banco que tiver os itens: resultado antes de IR calculado × divulgado, ROE calculado ×
    divulgado e soma dos segmentos × carteira total reportada;
  • declaradas no YAML do banco, seção `conferir` (ex.: no BTG, receitas por área somam a receita total).
"""
from __future__ import annotations

import datetime as dt
import json
import re

from . import ancora, carteira, extrair, mascara
from .periodo import deslocar, ordem

# (métrica, tipo) para saltos: saldo varia pouco no trimestre; fluxo varia mais; índice, em termos relativos
SALTOS = {"ativo_total": ("saldo", 0.15), "carteira_ampliada": ("saldo", 0.15), "pl": ("saldo", 0.15),
          "lucro_liquido": ("fluxo", 0.60), "margem_financeira": ("fluxo", 0.40), "custo_credito": ("fluxo", 0.60),
          "npl90_total": ("indice", 0.30), "basileia": ("indice", 0.20), "cet1": ("indice", 0.20)}
_AUTOMATICAS = [
    ("Resultado antes de IR: calculado × divulgado", "resultado_antes_ir", "resultado_antes_ir_divulgado", 0.01,
     ["margem_financeira", "servicos_outras_seguros", "custo_credito", "custo_operacional", "resultado_antes_ir"]),
    ("ROE: calculado × divulgado", "roe", "roe_divulgado", None, ["roe", "lucro_liquido", "pl"]),
]


def rotulo(item: str) -> str:
    """Nome do item como aparece nas tabelas (máscara de resultado ou de carteira); o nome interno, se não estiver lá."""
    nomes = {k: r for k, r, *_ in mascara.LINHAS if k} | {k: r for k, r, *_ in carteira.LINHAS if k}
    nomes |= {"resultado_antes_ir": "Resultado Gerencial Antes de IR", "npl90_total": "NPL Acima de 90 Dias", "cobertura_npl90": "Cobertura"}
    return nomes.get(item, item)


def _divulgado(itens: dict, y: str, p: str, fora: list[str]):
    """Resultado antes de IR divulgado, sem o que o banco inclui e a máscara deixa de fora
    (`fora_da_mascara` no YAML do banco: não operacional, coligadas...)."""
    v = itens.get(y, {}).get(p)
    if v is None or y != "resultado_antes_ir_divulgado":
        return v
    return v - sum(itens.get(k, {}).get(p) or 0 for k in fora)


def _nomes(expr: str) -> list[str]:
    return re.findall(r"[a-z_][a-z0-9_]*", str(expr))


def _fmt(v) -> str:
    return "–" if v is None else f"{v:,.3f}".replace(",", "§").replace(".", ",").replace("§", ".")


def banco(idx: dict, b: str, base, erros: list[str]) -> dict:
    tri = mascara.ultimo(idx, b)
    if tri is None:
        return {"trimestre": None, "verificacoes": [], "a_conferir": [], "confirmados": [], "sem_resultado": []}
    itens = idx[b]
    col = mascara.coluna(itens, tri)
    nomes = {k: v[tri] for k, v in itens.items() if tri in v} | {k: v for k, v in col.items() if v is not None}
    verif, confirmados, conferir = [], set(), {}

    fora = extrair.config(b).get("fora_da_mascara") or []

    def checa(nome, a, bv, tol, envolvidos, relativo=True, habitual=None):
        """Fecha se a diferença é pequena ou igual à diferença habitual do banco (método de cálculo diferente,
        como ROE sobre PL médio): o que importa é a conta mudar de comportamento no trimestre novo."""
        if a is None or bv is None:
            return
        gap = (a - bv) / abs(bv) if relativo and bv else a - bv
        ok = abs(gap) <= tol or (habitual is not None and abs(gap - habitual) <= tol / 2)
        extra = f"; diferença habitual {habitual * 100:+.1f}%" if habitual is not None and relativo and abs(gap) > tol else ""
        verif.append({"nome": nome, "ok": ok, "detalhe": f"{_fmt(a)} × {_fmt(bv)}{extra}"})
        for m in envolvidos:
            if ok:
                confirmados.add(m)
            else:
                conferir.setdefault(m, ("identidade", f"{nome} não fecha ({_fmt(a)} × {_fmt(bv)}{extra})"))

    def habitual(x, y, relativo=True):
        gaps = []
        for k in range(1, 5):
            p = deslocar(tri, -k)
            c = mascara.coluna(itens, p)
            a, bv = c.get(x), _divulgado(itens, y, p, fora)
            if a is not None and bv:
                gaps.append((a - bv) / abs(bv) if relativo else a - bv)
        return sorted(gaps)[len(gaps) // 2] if len(gaps) >= 2 else None

    for nome, x, y, tol, envolvidos in _AUTOMATICAS:
        if x == "roe":
            checa(nome, col.get("roe"), nomes.get("roe_divulgado"), 0.015, envolvidos, relativo=False, habitual=habitual(x, y, False))
        else:
            checa(nome, col.get(x), _divulgado(itens, y, tri, fora), tol, envolvidos, habitual=habitual(x, y))
    cc = carteira.coluna(itens, tri)
    if cc.get("cm_total") is not None and cc.get("cm_reportado"):
        checa("Carteira: soma dos segmentos × total reportado", cc["cm_total"], cc["cm_reportado"], 0.005,
              ["carteira_ampliada", "cm_pf", "cm_mpme", "cm_gdes"])
    for c in extrair.config(b).get("conferir") or []:
        a, bv = extrair.calcular(c["a"], nomes), extrair.calcular(c["b"], nomes)
        checa(c["nome"], a, bv, c.get("tol", 0.01), sorted(set(_nomes(c["a"]) + _nomes(c["b"])) & set(nomes)))

    ant = deslocar(tri, -1)
    for m, (tipo, lim) in SALTOS.items():
        v, v0 = itens.get(m, {}).get(tri, col.get(m)), itens.get(m, {}).get(ant)
        if v is None or not v0:
            continue
        r = v / v0
        if 300 <= abs(r) <= 3000 or 1 / 3000 <= abs(r) <= 1 / 300:
            conferir[m] = ("escala", f"provável erro de escala: {_fmt(v)} contra {_fmt(v0)} no {ant}")
        elif abs(r - 1) > lim and (tipo != "fluxo" or (v > 0) == (v0 > 0)) and m not in confirmados:
            conferir.setdefault(m, ("salto", f"variação de {(r - 1) * 100:+.0f}% sobre o {ant}, acima do usual ({lim * 100:.0f}%)"))

    for r in base:
        if r.banco == b and r.safra == tri and r.origem.startswith(ancora.MARCA):
            conferir[r.item] = ("ancora", f"achado pela âncora (a regra não achou): {r.origem[len(ancora.MARCA):]}")
    sem = [e.split(": ", 1)[0].split()[-1] + ": " + e.split(": ", 1)[1] for e in erros if e.startswith(f"{b} {tri} ")]
    return {"trimestre": tri, "verificacoes": verif,
            "a_conferir": [{"item": k, "tipo": t, "motivo": v} for k, (t, v) in sorted(conferir.items())],
            "confirmados": sorted(confirmados - set(conferir)), "sem_resultado": sem}


def arquivos(b: str, tri: str | None) -> list[dict]:
    if not tri:
        return []
    out = []
    for m in sorted((extrair.RAW / b / tri).glob("*.meta.json")):
        d = json.loads(m.read_text())
        out.append({"tipo": d["tipo"], "titulo": d.get("titulo", ""), "data": d.get("data", ""),
                    "republicado": len(d.get("historico") or []) > 0})
    return out


def situacao(base, erros: list[str], agenda: dict | None = None, falhas: dict | None = None) -> dict:
    """Situação de cada banco: último trimestre, arquivos lidos, conferências e o que está pendente."""
    idx = extrair.visao(base)
    out = {"gerado_em": dt.datetime.now().isoformat(timespec="minutes"), "bancos": {}}
    for b in extrair.bancos():
        s = banco(idx, b, base, erros) if b in idx else {"trimestre": None, "verificacoes": [], "a_conferir": [],
                                                           "confirmados": [], "sem_resultado": []}
        s["arquivos"] = arquivos(b, s["trimestre"])
        s["lidos"] = sum(1 for r in base if r.banco == b and r.safra == s["trimestre"])
        if agenda and b in agenda:
            s["agenda"] = agenda[b]
        if falhas and b in falhas:
            s["falha"] = falhas[b]
        out["bancos"][b] = s
    return out


def avisos(sit: dict) -> list[dict]:
    """Um aviso por banco e trimestre com pendência; a chave é estável para abrir, atualizar e fechar a issue."""
    out = []
    for b, s in sit["bancos"].items():
        nome = extrair.config(b).get("nome", b)
        linhas = [f"- **{rotulo(x['item'])}** (`{x['item']}`): {x['motivo']}" for x in s["a_conferir"] if x["tipo"] != "salto"]   # salto real não é defeito
        linhas += [f"- **sem resultado** {x}" for x in s["sem_resultado"]]
        if s.get("falha"):
            linhas.append(f"- **site de RI**: {s['falha']}")
        if "atrasado" in (s.get("agenda") or ""):
            linhas.append(f"- **agenda**: {s['agenda']}")
        if not linhas:
            continue
        tri = s["trimestre"] or "sem dados"
        n = len(linhas)
        out.append({"chave": f"{b}-{tri}", "titulo": f"{nome} {tri}: {n} {'ponto' if n == 1 else 'pontos'} a conferir",
                    "corpo": "\n".join([f"Rodada de {sit['gerado_em'][:16].replace('T', ' ')}.", ""] + linhas +
                                       ["", "Detalhe em Grandes Bancos › Fontes e atualização, no TomaConta, e em data/bundled/grandes_bancos/situacao.json."])})
    return out


def _sem_horario(sit: dict) -> dict:
    return {k: v for k, v in json.loads(json.dumps(sit, ensure_ascii=False)).items() if k != "gerado_em"}


def gravar(sit: dict) -> None:
    # Rodada que não muda nada além do horário mantém o horário anterior: assim os arquivos não mudam e o
    # workflow não abre pull request vazio (só a data da consulta mudaria).
    try:
        antes = json.loads((extrair.OUT / "situacao.json").read_text())
    except (OSError, ValueError):
        antes = None
    if isinstance(antes, dict) and antes.get("gerado_em") and _sem_horario(antes) == _sem_horario(sit):
        sit = {**sit, "gerado_em": antes["gerado_em"]}
    (extrair.OUT / "situacao.json").write_text(json.dumps(sit, ensure_ascii=False, indent=1))
    av = avisos(sit)
    (extrair.OUT / "avisos.json").write_text(json.dumps(av, ensure_ascii=False, indent=1))
    (extrair.OUT / "avisos.md").write_text("\n\n".join(f"## {a['titulo']}\n\n{a['corpo']}" for a in av) or "Nenhum ponto a conferir.\n")
