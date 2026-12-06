"""Testes do robô de grandes bancos: python -m pytest tests/grandes_bancos

- regressão: a extração sobre os arquivos guardados em data/cache/grandes_bancos/raw reproduz a base publicada
  (data/bundled/grandes_bancos/base.csv);
  uma mudança de código que altere um número do passado falha aqui;
- âncora: com a regra quebrada de propósito (rótulo e aba renomeados), o número ainda é achado pelo histórico;
- conferência: as identidades fecham no último trimestre de todos os bancos;
- agenda e cabeçalhos de período.
"""
from __future__ import annotations

import copy
import datetime as dt

import pytest

from grandes_bancos.gdes import agenda, conferir, extrair
from grandes_bancos.gdes.periodo import normalizar, ordem

try:
    import pdfplumber  # noqa: F401 — só o robô precisa (grandes_bancos/requirements.txt)
    TEM_LEITOR = True
except ImportError:
    TEM_LEITOR = False
TEM_RAW = TEM_LEITOR and extrair.RAW.exists() and any(extrair.RAW.iterdir())
sem_raw = pytest.mark.skipif(not TEM_RAW, reason="sem arquivos de RI em data/cache/grandes_bancos/raw (python -m grandes_bancos.gdes atualizar --todos)")


def completo(banco: str) -> bool:
    """O banco tem no disco todas as safras que a base publicada traz (no CI, depende do cache do robô)."""
    na_base = {r.safra for r in extrair.ler() if r.banco == banco and r.safra[:1].isdigit() and r.safra[1:2] == "T"}
    return bool(na_base) and na_base <= set(extrair.safras(banco))


@pytest.fixture(scope="module")
def extraida():
    return extrair.montar_base(verboso=False)


@sem_raw
def test_regressao_reproduz_base_publicada(extraida):
    base, _ = extraida
    chave = lambda r: (r.banco, r.item, r.periodo, r.safra)
    bancos = {b for b in extrair.bancos() if completo(b)}   # quem não tem os arquivos no disco fica de fora, não falha
    assert bancos, "nenhum banco com arquivos completos no disco"
    publicada = {chave(r): round(r.valor, 6) for r in extrair.ler() if r.banco in bancos}
    nova = {chave(r): round(r.valor, 6) for r in base if r.banco in bancos}
    difs = sorted(k for k in publicada.keys() | nova.keys() if publicada.get(k) != nova.get(k))
    assert not difs, f"{len(difs)} número(s) mudaram, ex.: {difs[:5]}"


@sem_raw
def test_todas_as_regras_acham(extraida):
    _, erros = extraida
    assert not erros, erros[:5]


def _conhecidos(base, banco, item, safra):
    out = {}
    for r in sorted(base, key=lambda r: ordem(r.safra)):
        if r.banco == banco and r.item == item and ordem(r.safra) < ordem(safra):
            out[r.periodo] = r.valor
    return out


@sem_raw
@pytest.mark.parametrize("banco,item", [("itau", "lucro_liquido"), ("bradesco", "margem_financeira"), ("bb", "pl"),
                                        ("santander", "custo_credito"), ("bradesco", "cet1"), ("cef", "lucro_liquido"),
                                        ("nubank", "lucro_usd"), ("btg", "receita_total")])
def test_ancora_acha_com_regra_quebrada(banco, item):
    if not completo(banco):
        pytest.skip(f"sem os arquivos de {banco} no disco")
    base = extrair.ler()
    safra = extrair.safras(banco)[-1]       # último arquivo do banco (nem todos já divulgaram o trimestre mais novo)
    regra = copy.deepcopy(extrair.config(banco)["itens"][item])
    r0 = regra[0] if isinstance(regra, list) else regra
    certo, _ = extrair.extrair_item(banco, safra, item, r0)
    r0.update({k: "^rotulo que nao existe mais" for k in ("linha", "texto") if k in r0})
    if "aba" in r0:
        r0["aba"] = "^aba renomeada"
    assert extrair.extrair_item(banco, safra, item, r0)[1], "a regra quebrada deveria falhar"
    regs, erro = extrair.extrair_item(banco, safra, item, r0, _conhecidos(base, banco, item, safra))
    assert not erro, erro
    valor = lambda rs: {r.periodo: r.valor for r in rs}[safra]
    assert valor(regs) == pytest.approx(valor(certo), rel=1e-6)
    assert regs[0].origem.startswith("âncora › ")


def test_identidades_fecham_no_ultimo_trimestre():
    sit = conferir.situacao(extrair.ler(), [])
    falhas = [(b, v["nome"], v["detalhe"]) for b, s in sit["bancos"].items() for v in s["verificacoes"] if not v["ok"]]
    assert not falhas, falhas
    assert all(s["verificacoes"] for s in sit["bancos"].values()), "todo banco precisa de ao menos uma conferência"


def test_agenda(tmp_path):
    csv = tmp_path / "base.csv"
    csv.write_text("banco,item,periodo,valor,safra,origem\n" + "".join(f"{b},lucro_liquido,3T26,1,3T26,x\n" for b in agenda.bancos()))
    assert agenda.plano(dt.date(2026, 12, 15), csv) == {}                          # terça fora da temporada
    assert set(agenda.plano(dt.date(2026, 12, 14), csv)) == set(agenda.bancos())    # segunda: varredura
    p = agenda.plano(dt.date(2027, 1, 21), csv)                                    # 21 dias após o 4T26
    assert all("4T26 devido" in m for m in p.values()) and len(p) == len(agenda.bancos())
    assert all("atrasado" in m for m in agenda.plano(dt.date(2027, 4, 15), csv).values())


@pytest.mark.parametrize("cab,esperado", [("3T26", "3T26"), ("3Q26", "3T26"), ("1Q 2011", "1T11"), ("Set/26", "3T26"),
                                          ("30/09/2026", "3T26"), ("31/12/2025", "4T25"), ("2026-06-30", "2T26"),
                                          (dt.datetime(2026, 3, 31), "1T26"), ("15/08/2026", None), ("2025", "2025")])
def test_cabecalhos_de_periodo(cab, esperado):
    assert normalizar(cab) == esperado


def test_trimestre_a_partir_de_acumulados():
    acum = {"1T25": 1.0, "1S25": 3.0, "9M25": 6.0, "2025": 10.0, "1T26": 2.0, "6M26": 5.0}
    assert extrair.de_acumulado(acum) == {"1T25": 1.0, "2T25": 2.0, "3T25": 3.0, "4T25": 4.0, "2025": 10.0, "1T26": 2.0, "2T26": 3.0}
