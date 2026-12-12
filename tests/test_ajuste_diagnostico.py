import app1


def test_instrucao_de_atualizacao_termina_no_trimestre_consultado():
    texto = app1._instrucao_cache_snapshot("2/2026")
    assert "--ano-final 2026 --mes-final 06" in texto
    assert "--mensal-fim 202606" in texto
    assert "--ano-final" not in app1._instrucao_cache_snapshot("sem data")
