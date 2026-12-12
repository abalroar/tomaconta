import json

import pytest

from utils.ifdata_cache.ifdata_web import IFDataWeb


def source_files(tmp_path):
    root = tmp_path / "202606"
    root.mkdir()
    info = [
        {"id": 1, "n": "Ativo Total", "d": "[1]+[2]", "td": 3, "ty": 1, "a": 1, "lid": 140220},
        {"id": 2, "n": "Índice de Basileia", "d": "PR/RWA", "td": 3, "ty": 1, "a": 1, "lid": 79664},
        {"id": 3, "n": "Conglomerado Prudencial", "d": "nome", "td": 1, "ty": 1, "a": 1, "lid": 22},
    ]
    def entity(key, code, name, marker="1"):
        return {"c0": str(key), "c1": "202606", "c2": name, "c33": code, "c34": marker,
                "c22": "CONGLOMERADO"}
    payloads = {
        "info202606.json": info,
        "cadastro202606_1009.json": [entity(1000080075, "00080075", "GRUPO", "4"),
                                     entity(7, "00000007", "BANCO")],
        "cadastro202606_1006.json": [entity(7, "00000007", "BANCO")],
        "dados202606_1.json": {"id": 1, "values": [
            {"e": 1000080075, "v": [{"i": 140220, "v": 1234567890123.45}, {"i": 79664, "v": 0.175}]},
            {"e": 7, "v": [{"i": 140220, "v": 0}]},
        ]},
    }
    catalog = {"dt": 202606, "files": [{"f": f"202606/{name}"} for name in payloads]}
    for selector in (1009, 1006):
        catalog["files"].append({"f": f"202606/report_{selector}.json", "trel": {
            "id": selector, "n": "Resumo", "s": [{"id": selector}], "fx": "",
            "c": [{"ifd": 1, "sc": []}, {"ifd": 2, "sc": []}, {"ifd": 3, "sc": []}],
        }})
    payloads["relatorios2025a2030.json"] = [catalog]
    for name, payload in payloads.items():
        (root / name).write_text(json.dumps(payload))
    return root


def test_public_web_preserves_identity_units_zero_missing_and_perimeter(tmp_path, monkeypatch):
    root = source_files(tmp_path)
    monkeypatch.setattr("utils.ifdata_cache.ifdata_web.requests.get",
                        lambda *a, **k: pytest.fail("Fonte local auditada não deve baixar novamente"))
    source = IFDataWeb("202606", tmp_path)
    data = source.valores(1, 1)
    assert set(data.CodInst) == {"C0080075", "00000007"}
    assert data.loc[data.Conta.eq("140220"), "Saldo"].tolist() == [1234567890123.45, 0]
    assert data.loc[data.Conta.eq("79664"), "Saldo"].tolist() == [0.175]
    assert len(source.valores(1, 3)) == 1
    assert len(source.cadastro_frame()) == 2
    audit = json.loads((root / "sources.json").read_text())
    assert audit["source"] == "ifdata_web"
    assert all(len(item["sha256"]) == 64 for item in audit["files"].values())


def test_web_rejects_duplicate_cells(tmp_path):
    root = source_files(tmp_path)
    path = root / "dados202606_1.json"
    data = json.loads(path.read_text())
    data["values"][0]["v"].append(data["values"][0]["v"][0])
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="duplicada"):
        IFDataWeb("202606", tmp_path).valores(1, 1)


def test_web_rejects_missing_area_and_unknown_report_filters(tmp_path):
    root = source_files(tmp_path)
    path = root / "relatorios2025a2030.json"
    data = json.loads(path.read_text())
    data[0]["files"] = [f for f in data[0]["files"] if "dados" not in f["f"]]
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="obrigatório"):
        IFDataWeb("202606", tmp_path).valores(1, 1)
    next(f["trel"] for f in data[0]["files"] if f.get("trel"))["fx"] = "return 1;"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="filtro"):
        IFDataWeb("202606", tmp_path).valores(1, 1)


def test_web_backend_requires_supported_period():
    with pytest.raises(ValueError, match="trimestres"):
        IFDataWeb("202607", None)
    with pytest.raises(ValueError, match="trimestres"):
        IFDataWeb("199912", None)


def old_layout_files(tmp_path):
    """Leiaute até set/24: catálogo 2000–2024, cadastro sem c33/c34, nome com espaço no fim e filtro de cadastro."""
    root = tmp_path / "202409"
    root.mkdir()
    info = [{"id": 1, "n": "Ativo Total", "d": "", "td": 3, "ty": 1, "a": 1, "lid": 78182}]
    cadastro = [
        {"c0": "1000084710", "c1": "202409", "c2": "CIELO IP - PRUDENCIAL", "c15": "84710", "c30": "0"},
        {"c0": "1000080075", "c1": "202409", "c2": "OCULTO NO SITE", "c15": "80075", "c30": "1"},
        {"c0": "68987", "c1": "202409", "c2": "COOPERATIVA", "c15": "", "c30": "0"},
    ]
    payloads = {
        "info202409.json": info,
        "cadastro202409_1009.json": cadastro,
        "dados202409_1.json": {"id": 1, "values": [
            {"e": 1000084710, "v": [{"i": 78182, "v": 10.0}]},
            {"e": 1000080075, "v": [{"i": 78182, "v": 20.0}]},
            {"e": 68987, "v": [{"i": 78182, "v": 30.0}]},
        ]},
    }
    catalog = {"dt": 202409, "files": [{"f": f"202409/{name}"} for name in payloads]}
    catalog["files"].append({"f": "202409/trel.json", "trel": {
        "id": 104, "n": "Resumo ", "s": [{"id": 1009}],
        "fx": "if (cad.c30 == 1)  { return 0; } else { return 1; }", "c": [{"ifd": 1, "sc": []}],
    }})
    payloads["relatorios2000a2024.json"] = [catalog]
    for name, payload in payloads.items():
        (root / name).write_text(json.dumps(payload))
    return root


def test_web_reads_old_layout_with_registry_filter(tmp_path, monkeypatch):
    old_layout_files(tmp_path)
    monkeypatch.setattr("utils.ifdata_cache.ifdata_web.requests.get",
                        lambda *a, **k: pytest.fail("Fonte local auditada não deve baixar novamente"))
    data = IFDataWeb("202409", tmp_path).valores(1, 1)
    # c0 com 10 dígitos é conglomerado prudencial (C + código); o filtro do relatório esconde c30 == 1.
    assert dict(zip(data.CodInst, data.Saldo)) == {"C0084710": 10.0, "00068987": 30.0}


def test_web_registry_includes_financial_groups_without_merging_perimeters(tmp_path):
    root = source_files(tmp_path)
    filename = "cadastro202606_1005.json"
    (root / filename).write_text(json.dumps([
        {"c0": "10045", "c1": "202606", "c2": "GRUPO FINANCEIRO", "c33": "00010045", "c34": "5"},
        {"c0": "7", "c1": "202606", "c2": "BANCO", "c33": "00000007", "c34": "1"},
    ]))
    path = root / "relatorios2025a2030.json"
    catalog = json.loads(path.read_text())
    catalog[0]["files"].append({"f": f"202606/{filename}"})
    path.write_text(json.dumps(catalog))
    source = IFDataWeb("202606", tmp_path)
    names = source.cadastro_frame().set_index("CodInst")["NomeInstituicao"]
    assert names.to_dict() == {"C0080075": "GRUPO", "00000007": "BANCO"}
    financial = source.cadastro_frame(tipo=2).set_index("CodInst")["NomeInstituicao"]
    assert financial.to_dict() == {"C0010045": "GRUPO FINANCEIRO", "00000007": "BANCO"}


def test_extractor_web_backend_is_explicit(tmp_path, monkeypatch):
    source_files(tmp_path)
    from utils.ifdata_cache import extractor, institution_registry
    from utils.ifdata_cache.ifdata_web import get_web_source
    # O cadastro sintético não deve herdar instituições da publicação real.
    monkeypatch.setattr(institution_registry, "_root", lambda base_dir=None: tmp_path)
    monkeypatch.setenv("TOMACONTA_IFDATA_SOURCE", "web")
    monkeypatch.setenv("TOMACONTA_IFDATA_WEB_DIR", str(tmp_path))
    monkeypatch.setenv("TOMACONTA_IFDATA_REGISTRY_DIR", str(tmp_path / "registry"))
    get_web_source.cache_clear()
    monkeypatch.setattr(extractor, "_fetch_json", lambda *a, **k: pytest.fail("Olinda não deve ser chamada"))
    assert len(extractor.extrair_cadastro("202606")) == 2
    assert len(extractor.extrair_valores("202606", 1, 3)) == 1
    get_web_source.cache_clear()


def test_catalogo_anterior_a_divulgacao_e_renovado_uma_vez(tmp_path, monkeypatch):
    from unittest.mock import Mock

    path = source_files(tmp_path) / "relatorios2025a2030.json"
    valido = path.read_bytes()
    path.write_text("[]")
    get = Mock(return_value=Mock(content=valido))
    monkeypatch.setattr("utils.ifdata_cache.ifdata_web.requests.get", get)
    for _ in range(2):
        assert IFDataWeb("202606", tmp_path).catalog["dt"] == 202606
    get.assert_called_once()
    assert path.read_bytes() == valido


def test_extrator_preserva_razoes_acima_de_cem_por_cento(monkeypatch):
    import pandas as pd
    from utils.ifdata_cache import extractor

    def valores(periodo, relatorio, **kwargs):
        colunas = {
            1: {"Índice de Basileia": 1.25, "Índice de Imobilização": 1.09},
            5: {
                "Patrimônio de Referência para Comparação com o RWA (e)": 125.0,
                "Ativos Ponderados pelo Risco (RWA) (j) = (f) + (g) + (h) + (i)": 100.0,
                "Índice de Basileia (n) = (e) / (j)": 1.25,
                "Índice de Capital Principal (l) = (a) / (j)": 1.08,
            },
        }
        return pd.DataFrame([
            {"CodInst": "00000007", "NomeColuna": nome, "Saldo": saldo}
            for nome, saldo in colunas[relatorio].items()
        ])

    monkeypatch.setattr(extractor, "extrair_valores", valores)
    monkeypatch.setattr(extractor, "extrair_cadastro", lambda periodo: pd.DataFrame())
    monkeypatch.setattr("utils.ifdata_cache.institution_registry.attach_institution_names",
                        lambda dados, *args: dados.assign(Instituição="BANCO"))
    resumo = extractor.extrair_resumo("202609").iloc[0]
    capital = extractor.extrair_capital("202609").iloc[0]
    assert resumo["Índice de Basileia"] == capital["Índice de Basileia Capital"] == 1.25
    assert capital["Patrimônio de Referência"] / capital["RWA Total"] == 1.25
    assert capital["Índice de Capital Principal"] == 1.08
    assert resumo["Índice de Imobilização"] == 1.09
