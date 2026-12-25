"""Resolver cada combinação (código, nome) uma vez dá o mesmo resultado de resolver linha a linha."""
import pandas as pd
import pytest

from utils.ifdata_cache import institutions as inst

CODIGOS = ("CodInst", "COD_INST", "cod_inst", "CODINST")


def _mapa_linha_a_linha(*frames):
    mapa = {}
    for frame in frames:
        if frame is None or frame.empty:
            continue
        coluna = next((c for c in CODIGOS if c in frame.columns), None)
        if not coluna or "Instituição" not in frame.columns:
            continue
        for _, row in frame[[coluna, "Instituição"]].dropna(subset=[coluna]).iterrows():
            nome = str(row["Instituição"] or "").strip()
            if not nome or inst.is_placeholder_institution_name(nome) or inst.parece_codigo_instituicao(nome):
                continue
            codigo = inst.normalize_institution_code(row[coluna])
            if codigo and codigo not in mapa:
                mapa[codigo] = nome
    return mapa


def _quadro_linha_a_linha(df, extras, catalogo):
    mapa, out = _mapa_linha_a_linha(df, *extras), df.copy()

    def resolver(row):
        nome = str(row["Instituição"] or "").strip()
        codigos = (inst.normalize_institution_code(row[c]) for c in CODIGOS if c in df.columns)
        codigo = next((c for c in codigos if c), "")
        if codigo and (inst.is_placeholder_institution_name(nome) or inst.parece_codigo_instituicao(nome)):
            nome = mapa.get(codigo) or inst.resolver_nome_instituicao(codigo, nome)
        return inst.canonicalize_institution_name(nome, catalog_map=catalogo)

    out["Instituição"] = out.apply(resolver, axis=1)
    return out


CATALOGO = {"BANCO ALFA": "ALFA - PRUDENCIAL", "BANCO BETA": "BETA - PRUDENCIAL"}
EXTRA = pd.DataFrame({"CodInst": ["7", "7", "C9", None], "Instituição": ["Banco Beta", "Outro nome", "[IF C9]", "Sem código"]})
QUADROS = {
    "nome sem código": {"CodInst": [None, float("nan"), "", None], "Instituição": ["Banco Alfa", "[IF 7]", "123", "Banco Alfa"]},
    "nomes históricos do mesmo código": {"CodInst": ["5", "5", "5"], "Instituição": ["Banco Alfa", "Banco Alfa Antigo", "[IF 5]"]},
    "códigos iguais só no valor": {"CodInst": [1, True, 1.0, "1"], "Instituição": ["[IF 1]", "[IF 1]", "Banco Alfa", "1"]},
    "código numérico com ausentes": {"CodInst": [7.0, float("nan"), 7.0], "Instituição": ["[IF 7]", "[IF 7]", None]},
    "segundo código quando o primeiro falta": {"CodInst": [None, " "], "cod_inst": ["7", "7"], "Instituição": ["[IF 7]", "7"]},
    "nomes vazios e NaN": {"CodInst": ["7", "7", "7"], "Instituição": ["", None, float("nan")]},
}


@pytest.mark.parametrize("dados", QUADROS.values(), ids=QUADROS)
def test_igual_ao_calculo_linha_a_linha(dados):
    # Índice repetido e fora de ordem: a posição das linhas não pode mudar.
    df = pd.DataFrame(dados)
    df.index = [3, 1, 1, 0][: len(df)]
    df["Valor"] = range(len(df))
    df.attrs["fonte"] = "BCB"
    original, extras = df.copy(deep=True), (None, pd.DataFrame(), EXTRA)

    obtido = inst.canonicalize_institution_dataframe(df, catalog_map=CATALOGO, extra_frames=extras)

    pd.testing.assert_frame_equal(obtido, _quadro_linha_a_linha(df, extras, CATALOGO), check_exact=True)
    assert obtido.attrs == {"fonte": "BCB"}
    pd.testing.assert_frame_equal(df, original, check_exact=True)
    assert list(inst.build_code_to_name_map(df, *extras).items()) == list(_mapa_linha_a_linha(df, *extras).items())


def test_quadro_vazio_mantem_colunas_e_tipos():
    vazio = pd.DataFrame({"CodInst": pd.Series(dtype=str), "Instituição": pd.Series(dtype=str)})
    pd.testing.assert_frame_equal(inst.canonicalize_institution_dataframe(vazio, catalog_map=CATALOGO), vazio)
    assert inst.build_code_to_name_map(vazio, None) == {}


def test_trabalho_depende_das_combinacoes_e_nao_das_linhas(monkeypatch):
    base = pd.DataFrame({"CodInst": ["1", None], "Instituição": ["Banco Alfa", "Banco Beta"]})
    chamadas = []
    original = inst.parece_codigo_instituicao
    monkeypatch.setattr(inst, "parece_codigo_instituicao", lambda nome: chamadas.append(nome) or original(nome))
    inst.canonicalize_institution_dataframe(pd.concat([base] * 500), catalog_map=CATALOGO)
    assert len(chamadas) == 3  # um par com código no mapa e as duas combinações do quadro
