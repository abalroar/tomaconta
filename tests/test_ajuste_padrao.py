import app1


def test_nome_com_prefixo_parecido_nao_define_banco():
    bancos = ["Itaúna", "Itaú Unibanco", "ABB"]
    assert app1._encontrar_bancos_default(bancos) == ["Itaú Unibanco"]
