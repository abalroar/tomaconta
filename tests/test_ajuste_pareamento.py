import app1


def test_ranking_reconhece_janelas_equivalentes_em_grafias_distintas():
    assert app1._classificar_par_periodos("03/2025", "1/2026") == "coincidente"
    assert app1._classificar_par_periodos("202512", "1/2026") == "consecutivo"
    assert app1._classificar_par_periodos("3/2025", "03/2026") == "nao_consecutivo"
    assert app1._classificar_par_periodos("?", "03/2026") == "invalido"
