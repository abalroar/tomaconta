"""Compara a extração automática com os valores do print da planilha manual (tests/print_mascara.yaml)."""
from __future__ import annotations

import yaml

from . import extrair, mascara
from .caminhos import TESTES

COLS = ["2T26", "1T26", "4T25", "FY2025"]
PCT = {"roe", "cet1", "basileia"}
INT = {"funcionarios", "agencias", "ativo_total", "carteira_ampliada", "pl"}


def comparar(base, modo="original") -> list[tuple]:
    esperado = yaml.safe_load((TESTES / "print_mascara.yaml").read_text())
    linhas = []
    for banco, metricas in esperado.items():
        cols = mascara.montar(base, COLS, modo)[banco]
        for m, vals in metricas.items():
            for p, e in zip(COLS, vals):
                v = cols[p].get(m)
                if v is None:
                    linhas.append((banco, m, p, e, None, "FALTA"))
                    continue
                v = v * 100 if m in PCT else v
                tol = 0.5 if m in INT else 0.051
                d = v - e
                linhas.append((banco, m, p, e, v, "ok" if abs(d) <= tol else ("~" if abs(d) <= 3 * tol + 0.05 else "DIF")))
    return linhas


def comparar_npl(base) -> list[tuple]:
    """Aba 'NPL>90 d' do print. Vale 'ok' se bater com a visão revisada ou com a original da época."""
    from .periodo import ordem

    esperado = yaml.safe_load((TESTES / "print_npl.yaml").read_text())
    tris = ["1T25", "2T25", "3T25", "4T25", "1T26", "2T26"]
    rev, linhas = extrair.visao(base), []
    for banco, metricas in esperado.items():
        primeira = extrair.safras(banco)[0]
        for m, vals in metricas.items():
            for p, e in zip(tris, vals):
                ori = extrair.visao(base, p if ordem(p) >= ordem(primeira) else primeira)
                cands = [x.get(banco, {}).get(m, {}).get(p) for x in (rev, ori)]
                cands = [c * 100 for c in cands if c is not None]
                if not cands:
                    linhas.append((banco, m, p, e, None, "FALTA"))
                    continue
                v = min(cands, key=lambda c: abs(c - e))
                linhas.append((banco, m, p, e, v, "ok" if abs(v - e) <= 0.051 else "DIF"))
    return linhas


if __name__ == "__main__":
    import sys
    base = extrair.ler()
    res = comparar_npl(base) if sys.argv[1:] == ["npl"] else comparar(base, sys.argv[1] if len(sys.argv) > 1 else "original")
    n = len(res)
    for status in ("ok", "~", "DIF", "FALTA"):
        print(f"{status:6} {sum(1 for r in res if r[5] == status):4} / {n}")
    for r in res:
        if r[5] != "ok":
            v = "—" if r[4] is None else f"{r[4]:.2f}"
            print(f"  {r[5]:5} {r[0]:10} {r[1]:26} {r[2]:7} print={r[3]:>9}  auto={v:>10}")
