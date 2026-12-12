"""FGC · Res. CMN 5.114 e 5.295: valor referenciado, gatilhos e MA TPF por instituição.

Base individual (CNPJ base), como no Comunicado 36.763. Insumos:

- IF.data, Passivo individual (relatório 3): a3, a4, c1, c2, e e PL;
- Balancete 4010 individual, a partir de jun/26: AR (3822000003) e VR reportado (9822500002).

Estimativa trimestral com os insumos disponíveis, sem comprovação de alocação.

- VR = VR reportado no 4010 a partir de jun/26; senão VR estimado = a4 + c1 + c2.
- CR = e − a3; PLA aproximado pelo PL. A partir de jun/24, CR e PLA efetivos = máx(trimestre, média
  dos 4 trimestres ANTERIORES). A média do CR exige os 4; a do PLA aceita de 1 a 4.
- Gatilho I: VR > 6·PLA e VR > 0,8·CR. II: VR > 10·PLA. III: VR > AR.
- Excedente = mín(5·(VR − 0,8·CR), VR − 6·PLA) se gatilho I. Base aproximada por dez/23.
- MA TPF (i) = máx(excedente − f_n·base, 0) a partir de jun/24; (ii) e (iii) com f'_n.
"""
from __future__ import annotations

import json
from math import nan
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd

ARQUIVO = Path(__file__).resolve().parents[1] / "data" / "bundled" / "fgc_5114" / "insumos.json"

DATA_BASE_INICIAL = "2023-12-31"   # proxy de 30/11/2023 (base do excedente)
INICIO_MEDIA = "2024-06-30"        # CR e PLA efetivos (art. 9º, §1º)
INICIO_MA = "2024-06-30"           # primeira estimativa trimestral de MA
INICIO_4010 = "2026-06-30"         # VR e AR reportados no balancete 4010

CONTAS_IFDATA = {
    # variável: (conta até dez/24, conta desde mar/25)
    "a3": ("78284", "140224"),
    "a4": ("78286", "140225"),
    "c1": ("78289", "140231"),
    "c2": ("78290", "140232"),
    "e": ("78185", "140239"),
    "pl": ("78186", "140246"),
}
CONTAS_4010 = {"ar": "3822000003", "vr": "9822500002"}

# Fatores de redução por semestre de vigência; a data-base indexa o fator.
_F_N = (("2024-12-31", 1.0), ("2025-06-30", .875), ("2025-12-31", .75), ("2026-06-30", .625),
        ("2026-12-31", .5), ("2027-06-30", .375), ("2027-12-31", .25), ("2028-06-30", .125))
_F_LINHA_N = (("2026-06-30", 0.0), ("2026-12-31", .05), ("2027-06-30", .15),
              ("2027-12-31", .30), ("2028-06-30", .60))

CENARIOS = {"5114": "Res. 5.114", "5295": "Res. 5.114 + 5.295"}


def f_n(data_base: str) -> float:
    return next((f for limite, f in _F_N if data_base <= limite), 0.0)


def f_linha_n(data_base: str) -> float:
    return next((f for limite, f in _F_LINHA_N if data_base <= limite), 1.0)


def trimestres(inicio: str, fim: str) -> list[str]:
    """Fins de trimestre entre ``inicio`` e ``fim`` (AAAA-MM-DD), inclusive."""
    saida, ano, mes = [], int(inicio[:4]), int(inicio[5:7])
    while True:
        fim_mes = {3: 31, 6: 30, 9: 30, 12: 31}[mes]
        atual = f"{ano:04d}-{mes:02d}-{fim_mes:02d}"
        if atual > fim:
            return saida
        saida.append(atual)
        mes += 3
        if mes > 12:
            ano, mes = ano + 1, 3


def anomes(data_base: str) -> str:
    return data_base[:4] + data_base[5:7]


def data_base_de(aaaamm: str) -> str:
    """202606 → 2026-06-30."""
    return f"{aaaamm[:4]}-{aaaamm[4:6]}-{_FIM_MES[aaaamm[4:6]]}"


_FIM_MES = {"03": "31", "06": "30", "09": "30", "12": "31"}


def rotulo(data_base: str) -> str:
    meses = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
    return f"{meses[int(data_base[5:7]) - 1]}/{data_base[2:4]}"


def carregar_insumos(caminho: Path | str | None = None) -> dict:
    return json.loads(Path(caminho or ARQUIVO).read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Bruto:
    vr_calculado: float
    cr: float
    pla: float


def _bruto(passivo: dict, id_if: str, data_base: str) -> Bruto | None:
    x = passivo.get(f"{id_if}|{anomes(data_base)}")
    if x is None:
        return None
    def saldo(conta):
        return x[conta] if pd.notna(x.get(conta)) else nan
    return Bruto(saldo("a4") + saldo("c1") + saldo("c2"), saldo("e") - saldo("a3"), saldo("pl"))


def _excedente(vr, cr, pla):
    if any(pd.isna(v) for v in (vr, cr, pla)):
        return nan
    return max(0.0, min(5 * (vr - .8 * cr), vr - 6 * pla))


def _maior(*valores):
    return nan if any(pd.isna(v) for v in valores) else max(valores)


def apurar(insumos: dict, presenca: dict[str, list[str]] | None = None) -> pd.DataFrame:
    """Uma linha por IF × data-base, com a trilha completa e os dois cenários.

    ``presenca`` (id_if → data-bases) restringe a série a trimestres específicos; serve
    para reproduzir um universo publicado. Sem ela, a série de cada IF vai do trimestre de
    entrada até a última data-base com Passivo no IF.data, sem lacunas.
    """
    passivo, r4010 = insumos["passivo"], insumos.get("r4010", {})
    ultima = max(data_base_de(k[-6:]) for k in passivo)
    linhas = []
    for inst in insumos["instituicoes"]:
        id_if = inst["id_if"]
        if presenca is not None:
            serie = sorted(presenca.get(id_if, []))
        else:
            serie = [t for t in trimestres(inst["inicio"], ultima) if f"{id_if}|{anomes(t)}" in passivo]
        if not serie:
            continue
        brutos = {t: _bruto(passivo, id_if, t) for t in serie}
        todos = trimestres(DATA_BASE_INICIAL, ultima)
        # A proxy histórica independe da data de entrada no painel.
        historico = _bruto(passivo, id_if, DATA_BASE_INICIAL)
        base_exc = _excedente(historico.vr_calculado, historico.cr, historico.pla) if historico else nan
        for t in serie:
            b = brutos[t]
            if b is None:
                continue
            cr_ef, pla_ef = b.cr, b.pla
            cr_media = pla_media = None
            janela: list[str] = []
            if t >= INICIO_MEDIA:
                i = todos.index(t)
                janela = [q for q in todos[max(0, i - 4):i] if q in brutos and brutos[q] is not None]
                if len(janela) == 4:
                    cr_media = sum(brutos[q].cr for q in janela) / 4
                    cr_ef = _maior(cr_ef, cr_media)
                if janela:
                    pla_media = sum(brutos[q].pla for q in janela) / len(janela)
                    pla_ef = _maior(pla_ef, pla_media)
            rep = r4010.get(f"{id_if}|{anomes(t)}", {}) if t >= INICIO_4010 else {}
            vr_rep, ar = rep.get("vr"), rep.get("ar")
            vr = vr_rep if pd.notna(vr_rep) else b.vr_calculado
            origem = "reportado" if pd.notna(vr_rep) else ("estimado" if pd.notna(vr) else None)
            exc = _excedente(vr, cr_ef, pla_ef)
            g1 = None if pd.isna(exc) else exc > 0
            g2 = None if pd.isna(vr) or pd.isna(pla_ef) else vr > 10 * pla_ef
            g3 = None if pd.isna(vr) or pd.isna(ar) else vr > ar
            fn, fl = f_n(t), f_linha_n(t)
            ma_i = 0.0
            if t >= INICIO_MA and exc != 0:
                ma_i = _maior(exc - fn * base_exc, 0.0) if fn else exc
            ma_ii = fl * _maior(vr - 10 * pla_ef, 0.0) if fl else 0.0
            ma_iii = fl * _maior(vr - (ar if pd.notna(ar) else nan), 0.0) if fl else 0.0
            ma_5295 = _maior(ma_i, ma_ii, ma_iii)
            linhas.append({
                "id_if": id_if, "nome": inst["nome"], "tipo": inst.get("tipo", ""), "data_base": t,
                "vr": vr, "vr_origem": origem, "vr_estimado": b.vr_calculado, "vr_reportado": vr_rep, "ar": ar,
                "pla_origem": "PL contábil IF.data (proxy)" if pd.notna(b.pla) else None,
                "ar_origem": "4010 · 3822000003" if pd.notna(ar) else None,
                "base_origem": "dez/23 IF.data (proxy de 30/11/2023)" if pd.notna(base_exc) else None,
                "cr": b.cr, "pla": b.pla, "cr_media": cr_media, "pla_media": pla_media, "janela": len(janela),
                "cr_efetivo": cr_ef, "pla_efetivo": pla_ef,
                "vr_pla": vr / pla_ef if pla_ef else None, "vr_cr": vr / cr_ef if cr_ef else None,
                "vr_ar": vr / ar if ar else None,
                "gatilho_i": g1, "gatilho_ii": g2, "gatilho_iii": g3,
                "excedente": exc, "base": base_exc, "f_n": fn, "f_linha_n": fl,
                "ma_i": ma_i, "ma_ii": ma_ii, "ma_iii": ma_iii, "ma_5114": ma_i, "ma_5295": ma_5295,
                "status_5114": status(g1, ma_i, origem), "status_5295": status(g1, ma_5295, origem),
            })
    return pd.DataFrame(linhas)


def status(gatilho_i: bool | None, ma: float, origem: str | None) -> str:
    """Estimativa de montante para o cenário, sem inferir cumprimento pela instituição."""
    if pd.isna(ma):
        return "N/D"
    if ma == 0 and not gatilho_i:
        return "MA zero" if gatilho_i is not None else "N/D"
    base = "A alocar" if ma > 0 else "Monitorar"
    return base + (" (VR estim.)" if origem == "estimado" else "")


def em_bilhoes(valor: float | None) -> str:
    """Conserva montantes positivos que se perderiam ao arredondar para 0,01 bi."""
    if pd.isna(valor):
        return "N/D"
    if 0 < abs(valor) < 500_000:
        return "<0,001" if valor > 0 else "−<0,001"
    casas = 3 if 0 < abs(valor) < 5_000_000 else 2
    return f"{valor / 1e9:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def data_coleta(insumos: dict) -> date | None:
    valor = insumos.get("meta", {}).get("atualizado_em")
    return date.fromisoformat(valor) if valor else None
