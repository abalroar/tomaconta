from utils.ifdata_cache.institutions import _load_conglomerados_bloprudencial_fallback


def test_catalogo_de_reserva_nao_cria_lider_ou_cnpj_ausente(tmp_path):
    (tmp_path / "BLOPRUDENCIAL.CSV").write_text(";;12345678000100;;Banco;C1;Grupo\n;;;;Sem CNPJ;C1;Grupo")
    integrantes = _load_conglomerados_bloprudencial_fallback(tmp_path)[0]["participacoes"]
    assert integrantes == [{"condicao": "PARTICIPANTE", "nome": "Banco", "cnpj": "12345678000100"}]
