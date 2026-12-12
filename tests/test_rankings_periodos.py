"""Períodos oferecidos pela aba Rankings devem refletir o parquet, não o metadata.

`salvar_local()` reescreve `metadata["periodos"]` a cada download remoto ou
extração parcial; em modo substituição a lista passa a conter apenas os períodos
daquela execução. Antes, o dropdown de Rankings lia esse metadata e sumia com
períodos que existiam no dataset — assimetria em relação a Snapshot/Peers, que
consomem o artefato bundled de `critical_screens`.
"""

import json
from types import SimpleNamespace

import pandas as pd

import app1


PERIODOS_COMPLETOS = ["3/2025", "4/2025", "1/2026"]


def _cache_falso(tmp_path, periodos_dados, periodos_metadata=None, coluna="Período"):
    arquivo_dados = tmp_path / "dados.parquet"
    arquivo_metadata = tmp_path / "metadata.json"
    if periodos_dados is not None:
        pd.DataFrame(
            {
                "Instituição": [f"Banco {i}" for i in range(len(periodos_dados))],
                coluna: list(periodos_dados),
                "Ativo Total": [1.0] * len(periodos_dados),
            }
        ).to_parquet(arquivo_dados, index=False)
    arquivo_metadata.write_text(
        json.dumps({"periodos": list(periodos_metadata or [])}), encoding="utf-8"
    )
    return SimpleNamespace(arquivo_dados=arquivo_dados, arquivo_metadata=arquivo_metadata)


def test_le_periodos_do_parquet_ignorando_metadata_truncado(tmp_path):
    cache = _cache_falso(tmp_path, PERIODOS_COMPLETOS, periodos_metadata=["3/2025"])
    assert app1._periodos_do_parquet_cache(cache) == tuple(sorted(PERIODOS_COMPLETOS))


def test_aceita_grafia_sem_acento(tmp_path):
    cache = _cache_falso(tmp_path, PERIODOS_COMPLETOS, coluna="Periodo")
    assert app1._periodos_do_parquet_cache(cache) == tuple(sorted(PERIODOS_COMPLETOS))


def test_sem_parquet_retorna_vazio(tmp_path):
    cache = _cache_falso(tmp_path, None, periodos_metadata=PERIODOS_COMPLETOS)
    assert app1._periodos_do_parquet_cache(cache) == ()
    assert app1._periodos_do_parquet_cache(None) == ()


def test_contexto_de_filtros_prefere_parquet(tmp_path, monkeypatch):
    cache = _cache_falso(tmp_path, PERIODOS_COMPLETOS, periodos_metadata=["3/2025"])
    monkeypatch.setattr(
        app1,
        "get_cache_manager",
        lambda: SimpleNamespace(get_cache=lambda nome: cache if nome == "principal" else None),
    )
    app1._get_rankings_filters_context.clear()

    contexto = app1._get_rankings_filters_context("token-parquet", ())

    assert "1/2026" in contexto["periodos_disponiveis"]
    assert app1._periodo_mais_recente(list(contexto["periodos_disponiveis"])) == "1/2026"


def test_contexto_de_filtros_usa_metadata_quando_nao_ha_parquet(tmp_path, monkeypatch):
    cache = _cache_falso(tmp_path, None, periodos_metadata=PERIODOS_COMPLETOS)
    monkeypatch.setattr(
        app1,
        "get_cache_manager",
        lambda: SimpleNamespace(get_cache=lambda nome: cache if nome == "principal" else None),
    )
    app1._get_rankings_filters_context.clear()

    contexto = app1._get_rankings_filters_context("token-metadata", ())

    assert contexto["periodos_disponiveis"] == tuple(sorted(PERIODOS_COMPLETOS))


def test_contexto_do_scatter_tambem_prefere_parquet(tmp_path, monkeypatch):
    """Scatter tinha a mesma dependência do metadata para montar o seletor."""
    cache = _cache_falso(tmp_path, PERIODOS_COMPLETOS, periodos_metadata=["3/2025"])
    monkeypatch.setattr(
        app1,
        "get_cache_manager",
        lambda: SimpleNamespace(get_cache=lambda nome: cache if nome == "principal" else None),
    )
    app1._get_scatter_filters_context.clear()

    contexto = app1._get_scatter_filters_context("token-scatter", ())

    assert "1/2026" in contexto["periodos"]


# ------------------------------------------------ invariantes entre fontes


def test_camada_curada_cobre_os_periodos_oferecidos_pela_aba():
    """Invariante: todo período oferecido no seletor existe na camada curada.

    O seletor é montado a partir do parquet `principal` (base universal — o pool
    por Ativo Total sempre sai dele), enquanto Carteira de Crédito*/Core Funding*
    são servidos por `critical_screens`. Se a cobertura divergir, a aba oferece um
    período que a fonte não serve.
    """
    principal = pd.read_parquet("data/bundled/principal/dados.parquet", columns=["Período"])
    curado = pd.read_parquet("data/bundled/critical_screens/dados.parquet", columns=["Período"])

    periodos_principal = {str(p).strip() for p in principal["Período"].dropna()}
    periodos_curado = {str(p).strip() for p in curado["Período"].dropna()}

    ausentes = sorted(periodos_principal - periodos_curado)
    assert not ausentes, f"períodos sem cobertura na camada curada: {ausentes}"


def test_artefatos_publicados_cobrem_3t26_e_seguem_o_manifesto():
    """A tela acompanha a última competência publicada e preserva os trimestres anteriores."""
    from pathlib import Path

    from utils.ifdata_cache.diagnostics import normalize_period_reference

    manifesto = json.loads(Path("data/cache/manifest.json").read_text(encoding="utf-8"))
    alvo = manifesto["expected_periods"]["quarterly"]
    for caminho in (
        "data/bundled/principal/dados.parquet",
        "data/bundled/critical_screens/dados.parquet",
    ):
        periodos = {
            str(p).strip()
            for p in pd.read_parquet(caminho, columns=["Período"])["Período"].dropna()
        }
        assert "1/2026" in periodos, f"{caminho} não cobre 1/2026 (Mar-26)"
        assert "2/2026" in periodos, f"{caminho} não cobre 2/2026 (Jun-26)"
        assert "3/2026" in periodos, f"{caminho} não cobre 3/2026 (Set-26)"
        ultimo = app1._periodo_mais_recente(sorted(periodos))
        assert normalize_period_reference(ultimo) == alvo


# ------------------------------------------------ artefato bundled imutável


def test_runtime_nunca_escreve_no_artefato_bundled(tmp_path):
    """Download/extração vão para data/cache/; data/bundled/ é somente-leitura."""
    from utils.ifdata_cache.principal import PrincipalCache

    cache = PrincipalCache(tmp_path)
    bundled_dados = cache.bundled_dir / cache.config.arquivo_dados
    bundled_dados.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"Instituição": ["Banco A"], "Período": ["1/2026"]}).to_parquet(
        bundled_dados, index=False
    )
    assinatura_original = bundled_dados.stat().st_size

    # Sem runtime, a leitura resolve para o bundled.
    assert cache.arquivo_dados == bundled_dados
    assert cache.existe_leitura() is True
    assert cache.existe() is False

    # Um salvamento cria o runtime e deixa o bundled intacto.
    cache.salvar_local(
        pd.DataFrame({"Instituição": ["Banco A", "Banco B"], "Período": ["1/2026", "4/2025"]}),
        fonte="api",
    )
    assert cache.arquivo_dados == cache.arquivo_dados_runtime
    assert cache.arquivo_dados_runtime.exists()
    assert bundled_dados.stat().st_size == assinatura_original

    # E a limpeza do runtime devolve a leitura ao bundled, sem apagá-lo.
    cache.limpar_local()
    assert bundled_dados.exists()
    assert cache.arquivo_dados == bundled_dados


def test_extracao_parcial_nao_reduz_cobertura_de_periodos(tmp_path):
    """Modo substituição troca os períodos extraídos, nunca descarta o histórico."""
    from utils.ifdata_cache.manager import CacheManager

    manager = CacheManager(tmp_path)
    cache = manager.get_cache("principal")
    existentes = pd.DataFrame(
        {"Instituição": ["A", "A", "A"], "Período": ["2/2025", "3/2025", "4/2025"], "Ativo Total": [1.0, 2.0, 3.0]}
    )
    novos = pd.DataFrame({"Instituição": ["A"], "Período": ["1/2026"], "Ativo Total": [4.0]})

    resultado = manager._salvar_parcial(
        cache, [novos], existentes, modo="overwrite", info="teste"
    )
    assert resultado.sucesso

    salvo = pd.read_parquet(cache.arquivo_dados_runtime)
    assert set(salvo["Período"]) == {"2/2025", "3/2025", "4/2025", "1/2026"}

    # "rebuild" continua permitindo a reconstrução total, de forma explícita.
    resultado = manager._salvar_parcial(
        cache, [novos], existentes, modo="rebuild", info="teste"
    )
    assert resultado.sucesso
    assert set(pd.read_parquet(cache.arquivo_dados_runtime)["Período"]) == {"1/2026"}


def test_leitura_do_cache_preserva_escala_mesmo_em_recortes_extremos():
    for indicador in ["Índice de Basileia", "Índice de Capital Principal (CET1)"]:
        for razao in [1.25, 0.002, -1.25, 0.0]:
            serie = pd.Series([razao])
            assert app1._normalizar_indice_para_decimal(serie).iat[0] == razao
            assert app1._normalizar_valor_indicador(razao, indicador) == razao
            assert app1._calcular_valores_display(serie, indicador, {}).iat[0] == razao * 100
    recorte = pd.DataFrame({"Índice de Basileia": [1.25, None]})
    pd.testing.assert_frame_equal(app1._ajustar_basileia_para_scatter(recorte), recorte)
