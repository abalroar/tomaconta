import app1
import pytest


def test_typeerror_do_extrator_nao_repete_sem_filtro():
    chamadas = []
    def buscar(**kwargs):
        chamadas.append(kwargs)
        raise TypeError("erro interno")
    with pytest.raises(TypeError, match="erro interno"):
        app1._buscar_taxa_instituicao(buscar, "A", {})
    assert chamadas == [{"instituicao": "A"}]
