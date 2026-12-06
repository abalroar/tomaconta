"""FGC · Res. 5.114: o cálculo nativo reproduz o painel público de referência."""
import json
from collections import Counter
from pathlib import Path

import pytest

from utils import fgc_5114 as F

REFERENCIA = json.loads((Path(__file__).parent / "fixtures" / "fgc_5114_referencia.json").read_text())["linhas"]
# Trimestres em que o IF.data de hoje difere do usado pelo painel (reenvio posterior à coleta dele).
REVISOES_IFDATA = {
    ("10664513", "2025-06-30"), ("11285104", "2025-03-31"), ("11285104", "2026-03-31"),
    ("58616418", "2025-06-30"), ("62144175", "2025-03-31"), ("62144175", "2025-09-30"),
}


@pytest.fixture(scope="module")
def apuracao():
    presenca: dict[str, list[str]] = {}
    for linha in REFERENCIA:
        presenca.setdefault(linha["id_if"], []).append(linha["data_base"])
    quadro = F.apurar(F.carregar_insumos(), presenca=presenca)
    return {(r["id_if"], r["data_base"]): r for r in quadro.to_dict("records")}


def test_fatores_indexados_pela_data_base():
    assert [F.f_n(t) for t in ("2024-06-30", "2025-03-31", "2025-09-30", "2026-06-30", "2026-09-30", "2029-03-31")] == \
        [1.0, .875, .75, .625, .5, 0.0]
    assert [F.f_linha_n(t) for t in ("2026-06-30", "2026-09-30", "2027-03-31", "2028-09-30")] == [0, .05, .15, 1]


def test_reproduz_vr_excedente_ma_gatilhos_e_status(apuracao):
    placar = Counter()
    for ref in REFERENCIA:
        meu = apuracao[(ref["id_if"], ref["data_base"])]
        for campo in ("vr", "excedente", "ma_5114", "ma_5295"):
            placar[campo] += abs(meu[campo] - (ref[campo] or 0)) < 1
        for campo in ("gatilho_i", "gatilho_ii", "gatilho_iii", "status_5114", "status_5295"):
            placar[campo] += meu[campo] == ref[campo]
        placar["origem"] += meu["vr_origem"] == {"calculado": "estimado"}.get(ref["vr_origem"], ref["vr_origem"])
    assert set(placar.values()) == {len(REFERENCIA)}, placar


def test_cr_e_pla_efetivos_so_divergem_onde_o_ifdata_foi_revisado(apuracao):
    divergentes = {
        (ref["id_if"], ref["data_base"])
        for ref in REFERENCIA
        for campo in ("cr_efetivo", "pla_efetivo")
        if abs(apuracao[(ref["id_if"], ref["data_base"])][campo] - ref[campo]) >= 1
    }
    assert divergentes <= REVISOES_IFDATA


def test_serie_nativa_preenche_lacunas_e_mantem_jun26():
    quadro = F.apurar(F.carregar_insumos())
    jun = quadro[quadro.data_base == "2026-06-30"]
    assert len(jun) == 35
    desenq = jun[jun.status_5295.str.startswith("Desenquadrado")].sort_values("ma_5295", ascending=False)
    assert desenq.nome.tolist() == ["Sofisa", "Original", "Digimais"]
    assert desenq.ma_5295.sum() == pytest.approx(8.07e9, rel=.01)
    # O painel de referência não gravou o Pine em jun/25; a série nativa tem o trimestre.
    assert ((quadro.nome == "Pine") & (quadro.data_base == "2025-06-30")).any()


def test_status_so_olha_gatilho_i():
    assert F.status(False, 10.0, "reportado") == "Enquadrado"
    assert F.status(True, 0.0, "reportado") == "Monitorar"
    assert F.status(True, 1.0, "estimado") == "Desenquadrado (VR estim.)"
