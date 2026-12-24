"""O módulo de grandes bancos é separável: o tombamento pode levar só os dados públicos do BC.

- o motor (grandes_bancos/) não importa nada do TomaConta (utils/, tabs/, app1);
- do lado do TomaConta, só as telas de Grandes Bancos (tabs/grandes_bancos*.py) importam o motor;
- a tela pode sair do menu por variável de ambiente, sem mexer no código.
"""
import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def _importados(arquivo: Path) -> set[str]:
    nomes = set()
    for no in ast.walk(ast.parse(arquivo.read_text())):
        if isinstance(no, ast.Import):
            nomes |= {a.name.split(".")[0] for a in no.names}
        elif isinstance(no, ast.ImportFrom) and no.level == 0 and no.module:
            nomes.add(no.module.split(".")[0])
    return nomes


def test_motor_nao_importa_o_tomaconta():
    for arq in (RAIZ / "grandes_bancos").rglob("*.py"):
        assert not _importados(arq) & {"utils", "tabs", "app1", "data_sources", "scripts"}, arq


def test_so_as_telas_importam_o_motor():
    quem = []
    for pasta in ("utils", "tabs", "scripts", "data_sources"):
        for arq in (RAIZ / pasta).rglob("*.py"):
            if "grandes_bancos" in _importados(arq):
                quem.append(arq.relative_to(RAIZ).as_posix())
    if "grandes_bancos" in _importados(RAIZ / "app1.py"):
        quem.append("app1.py")
    assert sorted(quem) == ["tabs/grandes_bancos.py", "tabs/grandes_bancos_setores.py"]


def test_app1_importa_a_tela_so_dentro_do_despacho():
    arvore = ast.parse((RAIZ / "app1.py").read_text())
    topo = [no for no in arvore.body if isinstance(no, ast.ImportFrom) and (no.module or "").startswith("tabs.grandes_bancos")]
    assert not topo, "importar no topo do app1 obrigaria o tombamento a levar o módulo"


def test_chave_desliga_a_tela(monkeypatch):
    from utils.header_navigation import modulo_ativo

    assert modulo_ativo("Grandes Bancos")
    monkeypatch.setenv("TOMACONTA_GRANDES_BANCOS", "0")
    assert not modulo_ativo("Grandes Bancos")
    assert modulo_ativo("Snapshot")
