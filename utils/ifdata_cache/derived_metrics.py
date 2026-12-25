"""
derived_metrics.py - Cache e cálculo de métricas derivadas (formato LONG/TIDY)

Cria um cache separado para indicadores derivados calculados a partir de:
- DRE (Relatório 4)
- Resumo/Principal (Relatório 1) para Captações

Formato LONG/TIDY:
    Instituição | Período | Métrica | Valor | Unidade
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
import io
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

import numpy as np
import pandas as pd
import requests

from utils.periodos import ano_mes as _parse_periodo, mapear_unicos

from .base import BaseCache, CacheConfig, CacheResult
from .metric_registry import (
    get_derived_metric_labels,
    get_derived_metric_format_map,
    get_derived_metric_formula_map,
)
from .release_config import add_release_cache_buster, get_release_config

logger = logging.getLogger("ifdata_cache")


METRIC_PDD_INTERMED = "Desp PDD / Resultado Intermediação Fin. Bruto"
METRIC_DESP_CAPT = "Desp Captação / Captação"
METRIC_CUSTO_CREDITO = "Custo de Crédito (%)"
METRIC_CUSTO_CREDITO_RECEITA = "Custo de Crédito / Receita de Crédito (%)"
METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA = "Ativos Problemáticos / Carteira Total"

# Fonte canônica: metric_registry (mantemos labels locais para compatibilidade)
DERIVED_METRICS = get_derived_metric_labels()
if not DERIVED_METRICS:
    DERIVED_METRICS = [
        METRIC_PDD_INTERMED,
        METRIC_DESP_CAPT,
        METRIC_CUSTO_CREDITO,
        METRIC_CUSTO_CREDITO_RECEITA,
        METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA,
    ]

DERIVED_METRICS_FORMAT = get_derived_metric_format_map()
if not DERIVED_METRICS_FORMAT:
    DERIVED_METRICS_FORMAT = {
        METRIC_PDD_INTERMED: "pct",
        METRIC_DESP_CAPT: "pct",
        METRIC_CUSTO_CREDITO: "pct",
        METRIC_CUSTO_CREDITO_RECEITA: "pct",
        METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA: "pct",
    }

DERIVED_METRICS_FORMULAS = get_derived_metric_formula_map()
if not DERIVED_METRICS_FORMULAS:
    DERIVED_METRICS_FORMULAS = {
        METRIC_PDD_INTERMED: "Desp. PDD / Resultado de Intermediação Financeira Bruto",
        METRIC_DESP_CAPT: "Desp. Captação anualizada / Captações",
        METRIC_CUSTO_CREDITO: "|Desp. PDD de crédito (f3)| anualizada / Carteira de Crédito*",
        METRIC_CUSTO_CREDITO_RECEITA: "|Desp. PDD de crédito (f3)| YTD / Rendas de Op. de Crédito (c) YTD",
        METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA: "Ativos problemáticos / Total Geral (Rel. 16)",
    }


DRE_REQUIRED_COLUMNS = {
    "desp_pdd": "Resultado com Perda Esperada (f)",
    "desp_pdd_credito": "Resultado com Perda Esperada de Operações de Crédito (f3)",
    "rec_credito": "Rendas de Operações de Crédito (c)",
    "rec_arrendamento": "Rendas de Arrendamento Financeiro (d)",
    "rec_outras": "Rendas de Outras Operações com Características de Concessão de Crédito (e)",
    "rec_liquidez": "Rendas de Aplicações Interfinanceiras de Liquidez (a)",
    "rec_tvm": "Rendas de Títulos e Valores Mobiliários (b)",
    "desp_captacao": "Despesas de Captações (g)",
}

# Componentes do Relatório 2 usados para reconstruir Carteira de Crédito* com a mesma
# semântica de `critical_screens.resolve_carteira_credito_bruta_value` (ver
# `_resolve_carteira_credito_bruta_series`).
CARTEIRA_LEGACY_COLUMNS = (
    "Operações de Crédito (d1)",
    "Arrendamento Mercantil a Receber (e1)",
    "Outros Créditos - Líquido de Provisão (f)",
)
CARTEIRA_VCB_COLUMNS = (
    "Valor Contábil Bruto (e1)",
    "Valor Contábil Bruto (f1)",
    "Valor Contábil Bruto (g1)",
    "Valor Contábil Bruto (h1)",
)
# O Resumo individual divulga seu próprio denominador. No prudencial,
# somente campos identificados explicitamente como brutos são elegíveis.
CARTEIRA_PRINCIPAL_FALLBACK_COLUMNS = ("Carteira de Crédito Bruta", "Carteira de Crédito*")


def componentes_carteira(ano):
    """Escolhe as rubricas exigidas pelo leiaute da competência do Relatório 2."""
    if pd.isna(ano):
        return ()
    return CARTEIRA_LEGACY_COLUMNS if ano <= 2024 else CARTEIRA_VCB_COLUMNS


DERIVED_CACHE_CONFIG = CacheConfig(
    nome="derived_metrics",
    descricao="Métricas derivadas (DRE + Resumo)",
    subdir="derived_metrics",
    arquivo_dados="dados.parquet",
    arquivo_metadata="metadata.json",
    github_url_base=None,
    max_idade_horas=None,
    colunas_obrigatorias=["Instituição", "Período", "Métrica", "Valor"],
)

DERIVED_INDIVIDUAL_CACHE_CONFIG = CacheConfig(
    nome="derived_metrics_individual",
    descricao="Métricas derivadas (DRE individual + Resumo individual)",
    subdir="derived_metrics_individual",
    arquivo_dados="dados.parquet",
    arquivo_metadata="metadata.json",
    github_url_base=None,
    max_idade_horas=None,
    colunas_obrigatorias=["Instituição", "Período", "Métrica", "Valor"],
)


class DerivedMetricsCache(BaseCache):
    """Cache dedicado para métricas derivadas."""

    def __init__(self, base_dir: Path, config: CacheConfig = DERIVED_CACHE_CONFIG):
        release = get_release_config()
        super().__init__(replace(config, github_url_base=release.release_base_url), base_dir)
        self.release_tag = release.tag
        self.github_release_parquet_url = f"{release.release_base_url}/{config.nome}_dados.parquet"

    @property
    def bundled_data_file(self) -> Path:
        return self.bundled_dir / self.config.arquivo_dados

    @property
    def bundled_metadata_file(self) -> Path:
        return self.bundled_dir / self.config.arquivo_metadata

    @property
    def read_data_file(self) -> Path:
        if (self.config.nome == "derived_metrics" and self.bundled_data_file.exists()
                and not self._publication_metadata()):
            return self.bundled_data_file
        return self.coherent_read_paths()[0]

    @property
    def read_metadata_file(self) -> Path:
        if (self.config.nome == "derived_metrics" and self.bundled_data_file.exists()
                and not self._publication_metadata()):
            return self.bundled_metadata_file
        return self.coherent_read_paths()[1]

    def baixar_remoto(self):
        asset_url = add_release_cache_buster(
            self.github_release_parquet_url,
            self.release_tag,
            self.config.nome,
            "parquet",
        )
        try:
            response = requests.get(
                asset_url,
                timeout=120,
                headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
            )
            if response.status_code == 404:
                return CacheResult(sucesso=False, mensagem="Parquet derivado ausente no release", fonte="nenhum")
            response.raise_for_status()
            df = pd.read_parquet(io.BytesIO(response.content))
            return CacheResult(
                sucesso=True,
                mensagem=f"Baixado dos releases: {len(df)} registros",
                dados=df,
                fonte="github_releases",
            )
        except Exception as exc:
            return CacheResult(sucesso=False, mensagem=f"Falha ao baixar cache derivado: {exc}", fonte="nenhum")

    def extrair_periodo(self, periodo: str, **kwargs):
        return self._unsupported("Cache derivado não suporta extração direta")

    def _unsupported(self, mensagem: str):
        from .base import CacheResult

        return CacheResult(sucesso=False, mensagem=mensagem, fonte="nenhum")


class DerivedMetricsIndividualCache(DerivedMetricsCache):
    """Cache dedicado para métricas derivadas da base individual."""

    def __init__(self, base_dir: Path):
        super().__init__(base_dir, config=DERIVED_INDIVIDUAL_CACHE_CONFIG)


@dataclass
class DerivedMetricsStats:
    denominador_zero_ou_nan: Dict[str, int]
    periodos_detectados: List[str]
    period_type: str
    total_registros: int
    carteira_fonte: str = "indisponivel"


def materialize_derived_metrics_cache(
    *,
    base_dir: Path | None = None,
    manager: "CacheManager" | None = None,
    derived_cache_name: str = "derived_metrics",
    dre_cache_name: str = "dre",
    principal_cache_name: str = "principal",
    ativo_cache_name: Optional[str] = "ativo",
    carteira_instrumentos_cache_name: Optional[str] = "carteira_instrumentos",
    force: bool = False,
) -> CacheResult:
    """Recalcula e salva o cache derivado a partir de DRE + principal."""
    root = Path(base_dir).resolve() if base_dir else Path(__file__).resolve().parents[2]
    from .manager import CacheManager

    cache_manager = manager or CacheManager(root)
    cache_derivado = cache_manager.get_cache(derived_cache_name)
    if cache_derivado is None:
        return CacheResult(
            sucesso=False,
            mensagem=f"cache derivado '{derived_cache_name}' não configurado",
            fonte="nenhum",
        )

    if cache_derivado.existe() and not force:
        return cache_derivado.carregar_local()

    resultado_dre = cache_manager.carregar(dre_cache_name)
    if not resultado_dre.sucesso or resultado_dre.dados is None:
        return CacheResult(
            sucesso=False,
            mensagem=f"{dre_cache_name}: {resultado_dre.mensagem}",
            fonte="nenhum",
        )

    resultado_principal = cache_manager.carregar(principal_cache_name)
    if not resultado_principal.sucesso or resultado_principal.dados is None:
        return CacheResult(
            sucesso=False,
            mensagem=f"{principal_cache_name}: {resultado_principal.mensagem}",
            fonte="nenhum",
        )

    # Relatório 2 alimenta apenas o denominador de Custo de Crédito (%). A ausência
    # dele não pode derrubar a materialização das demais métricas derivadas.
    df_ativo = None
    if ativo_cache_name:
        try:
            resultado_ativo = cache_manager.carregar(ativo_cache_name)
            if resultado_ativo and resultado_ativo.sucesso:
                df_ativo = resultado_ativo.dados
        except Exception:
            logger.warning(
                "[DERIVED] cache '%s' indisponível; Custo de Crédito usará carteira do principal",
                ativo_cache_name,
            )

    # Relatório 16 alimenta apenas Ativos Problemáticos / Carteira Total. Como o Rel. 2,
    # a ausência dele não pode derrubar a materialização das demais métricas.
    df_carteira_instrumentos = None
    if carteira_instrumentos_cache_name:
        try:
            resultado_instr = cache_manager.carregar(carteira_instrumentos_cache_name)
            if resultado_instr and resultado_instr.sucesso:
                df_carteira_instrumentos = resultado_instr.dados
        except Exception:
            logger.warning(
                "[DERIVED] cache '%s' indisponível; Ativos Problemáticos / Carteira Total ficará N/D",
                carteira_instrumentos_cache_name,
            )

    builder = build_individual_derived_metrics if principal_cache_name == "principal_individual" else build_derived_metrics
    df_derived, stats = builder(
        resultado_dre.dados,
        resultado_principal.dados,
        df_ativo=df_ativo,
        df_carteira_instrumentos=df_carteira_instrumentos,
    )
    info_extra = {
        "denominador_zero_ou_nan": stats.denominador_zero_ou_nan,
        "period_type": stats.period_type,
        "periodos_detectados": stats.periodos_detectados,
        "cache_origem_dre": dre_cache_name,
        "cache_origem_principal": principal_cache_name,
        "cache_origem_ativo": ativo_cache_name or "",
        "carteira_fonte": stats.carteira_fonte,
    }
    return cache_derivado.salvar_local(df_derived, fonte="derivado", info_extra=info_extra)


def _normalize_label(texto: str) -> str:
    if texto is None:
        return ""
    return (
        str(texto)
        .strip()
        .lower()
        .replace(".", "")
        .replace("á", "a")
        .replace("à", "a")
        .replace("ã", "a")
        .replace("â", "a")
        .replace("é", "e")
        .replace("ê", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ô", "o")
        .replace("õ", "o")
        .replace("ú", "u")
        .replace("ç", "c")
    )


def _find_column(df: pd.DataFrame, label: str) -> Optional[str]:
    if label in df.columns:
        return label
    target = _normalize_label(label)
    for col in df.columns:
        if _normalize_label(col) == target:
            return col
    for col in df.columns:
        if target in _normalize_label(col):
            return col
    return None


def _coerce_numeric(series: pd.Series) -> pd.Series:
    if series is None:
        return series
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    # O IF.data usa ponto decimal. Só remover pontos de milhar em textos
    # brasileiros completos, com agrupamento válido e vírgula decimal.
    texto = series.astype("string").str.strip()
    local = texto.str.fullmatch(r"[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+),\d+", na=False)
    padrao = texto.loc[local].str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    normalizado = texto.where(~local, padrao)
    return pd.to_numeric(normalizado, errors="coerce").astype("float64")


def _base_fluxo_semestral(df: pd.DataFrame, valores: pd.Series) -> pd.DataFrame:
    periodo = mapear_unicos(df["Período"].astype(str), _parse_periodo)
    nome = df["InstituiçãoKey"] if "InstituiçãoKey" in df else df["Instituição"]
    identidade = nome.astype(str)
    if "CodInst" in df:
        # Há anos de transição com o código só no fim do ano. Só completar a
        # chave pelo nome se houver um único código conhecido naquele exercício.
        codigo = df["CodInst"].astype("string").str.strip().replace("", pd.NA)
        grupo = codigo.groupby([identidade, periodo.str[0]])
        unico = grupo.transform("first").where(grupo.transform("nunique").eq(1))
        identidade = codigo.fillna(unico).fillna(identidade)
    return pd.DataFrame({
        "Instituição": identidade, "Ano": periodo.str[0], "Mes": periodo.str[1],
        "Valor": pd.to_numeric(valores, errors="coerce").astype("float64"),
    })


def _valor_no_mes(base: pd.DataFrame, mes) -> pd.Series:
    chaves = ["Instituição", "Ano", "Mes"]
    dados = base.dropna(subset=chaves).drop_duplicates(chaves, keep=False)
    lookup = dados.set_index(chaves)["Valor"]
    destino = base[chaves].assign(Mes=mes)
    valores = lookup.reindex(pd.MultiIndex.from_frame(destino))
    return pd.Series(valores.to_numpy(), index=base.index)


def _acumulado_semestral(base: pd.DataFrame) -> pd.Series:
    # No segundo semestre o IF.data recomeça a acumulação em julho.
    valor = base["Valor"].where(base["Mes"].notna())
    return valor.where(base["Mes"] <= 6, valor + _valor_no_mes(base, 6))


def _acumular_dre_ytd_por_periodo(df_base: pd.DataFrame, serie_valor: pd.Series) -> pd.Series:
    """Recompõe os fluxos de janeiro até a competência, exigindo junho após julho."""
    return _acumulado_semestral(_base_fluxo_semestral(df_base, serie_valor))


def normalizar_lucro_liquido(df: pd.DataFrame) -> pd.DataFrame:
    """Separa resultado publicado, acumulado anual e trimestre isolado."""
    acumulado = "Lucro Líquido Acumulado YTD"
    if df is None or df.empty or acumulado not in df:
        return df
    out = df.copy()
    # Nos recortes antigos sem a coluna bruta, guardar a primeira leitura
    # impede somar junho novamente ao reprocessar o mesmo DataFrame.
    semestral = "Trace::Lucro Líquido Semestral"
    out[semestral] = out.get("Lucro Líquido", out.get(semestral, out[acumulado]))
    base = _base_fluxo_semestral(out, out[semestral])
    mes = base["Mes"]
    anterior = _valor_no_mes(base, mes - 3)
    trimestral = base["Valor"].where(mes.isin([3, 9]), base["Valor"] - anterior)
    out["Lucro Líquido Trimestral"] = trimestral.where(mes.isin([3, 6, 9, 12]))
    out[acumulado] = _acumulado_semestral(base)
    return out


def _nome_roe(df: pd.DataFrame) -> pd.Series:
    coluna = "InstituiçãoKey" if "InstituiçãoKey" in df else "Instituição"
    return df[coluna].astype("string").str.strip().replace("", pd.NA)


def identidade_roe(df: pd.DataFrame) -> pd.Series:
    """Mantém códigos e nomes legados em espaços de identificação distintos."""
    nome = "nome:" + _nome_roe(df)
    if "CodInst" not in df:
        return nome
    from .institutions import normalize_institution_code

    codigo = df["CodInst"].map(normalize_institution_code).astype("string").replace("", pd.NA)
    return ("codigo:" + codigo).fillna(nome)


def pl_abertura_roe(atual: pd.DataFrame, dezembro: Optional[pd.DataFrame] = None) -> pd.Series:
    """Localiza o PL do dezembro anterior em um histórico ou no par já separado."""
    historico = dezembro is None
    if historico:
        dezembro = atual

    def chaves(df):
        base = pd.DataFrame({"nome": _nome_roe(df), "id": identidade_roe(df)})
        if historico:
            periodo = df["Período"].astype(str).map(_parse_periodo)
            base["ano"] = periodo.str[0]
            base["mes"] = periodo.str[1]
        else:
            base["ano"] = base["mes"] = 0
        return base.reset_index(drop=True)

    destino = chaves(atual)
    origem = destino.copy() if historico else chaves(dezembro)
    origem["PL"] = _coerce_numeric(dezembro["Patrimônio Líquido"]).to_numpy()
    if historico:
        origem = origem[origem["mes"].eq(12)].copy()
        origem["ano"] = origem["ano"] + 1

    def buscar(campo):
        chave = [campo, "ano"]
        indice = pd.MultiIndex.from_frame(destino[chave])
        dados = origem.dropna(subset=chave).drop_duplicates(chave, keep=False)
        return dados.set_index(chave, drop=False)[["id", "PL"]].reindex(indice).reset_index(drop=True)

    por_id = buscar("id")
    por_nome = buscar("nome")
    # A ponte nominal só vale na transição do acervo sem código e se o
    # nome identifica uma única linha em cada uma das duas competências.
    mesmo_codigo = por_id["id"].str.startswith("codigo:", na=False)
    ponte = (
        ~mesmo_codigo
        & ~destino.duplicated(["nome", "ano", "mes"], keep=False)
        & (destino["id"].str.startswith("nome:") | por_nome["id"].str.startswith("nome:"))
    )
    pl = por_id["PL"].where(mesmo_codigo).mask(ponte.fillna(False), por_nome["PL"])
    return pl.set_axis(atual.index)


def normalizar_resultado(df: pd.DataFrame, *, individual: bool = False) -> pd.DataFrame:
    """Normaliza lucro e ROE do Resumo pelo histórico do perímetro selecionado."""
    if df is None or df.empty or "Lucro Líquido Acumulado YTD" not in df:
        return df
    out = normalizar_lucro_liquido(df)
    if "Patrimônio Líquido" not in out:
        return out

    periodo = out["Período"].astype(str).map(_parse_periodo)
    mes = pd.to_numeric(periodo.str[1], errors="coerce")
    fator = 12 / mes.where(mes.isin([3, 6, 9, 12]))
    pl = _coerce_numeric(out["Patrimônio Líquido"])
    if individual:
        base = pl
    else:
        # O ROE prudencial exige dezembro do ano anterior e PL atual da mesma IF.
        anterior = pl_abertura_roe(out)
        out["Trace::PL Dez Ano Anterior"] = anterior
        base = (pl + anterior) / 2
    base = base.where(base > 0)
    out["Trace::Fator Anualização"] = fator
    out["ROE Ac. Anualizado (%)"] = out["Lucro Líquido Acumulado YTD"] * fator / base
    out["ROE Ac. YTD an. (%)"] = out["ROE Ac. Anualizado (%)"]
    out["ROE trimestral anualizado (%)"] = out["Lucro Líquido Trimestral"] * 4 / base
    return out


def atualizar_resultado_resumo(df: pd.DataFrame, *, individual: bool) -> pd.DataFrame:
    """Recalcula só as colunas derivadas do Rel. 1, mantendo a rubrica semestral."""
    if not isinstance(df, pd.DataFrame) or not {"Lucro Líquido", "Período", "Instituição"}.issubset(df):
        return df
    out = df.copy()
    ytd = "Lucro Líquido Acumulado YTD"
    out[ytd] = out["Lucro Líquido"]
    calculado = normalizar_resultado(out, individual=individual)
    out[ytd] = calculado[ytd]
    if "Patrimônio Líquido" in out:
        out["ROE Ac. YTD an. (%)"] = calculado["ROE Ac. YTD an. (%)"]
    return out


def _anualizar_serie_por_periodo(serie_valor: pd.Series, periodos: pd.Series) -> pd.Series:
    """Aplica fator 12/meses com base no período informado."""
    meses = mapear_unicos(periodos.astype(str), lambda x: _parse_periodo(x)[1])
    meses = meses.where(meses.notna() & (meses > 0), pd.NA)
    fator_anualizacao = 12 / meses.astype("float32")
    return serie_valor * fator_anualizacao


def _media_captacoes_ytd(df_dre: pd.DataFrame, principal: pd.DataFrame) -> pd.Series:
    """Alinha o saldo na competência e usa a identidade do fluxo para a média do ano."""
    chaves = ["Instituição", "Período"]
    saldos = df_dre[chaves].merge(
        principal.drop_duplicates(chaves, keep=False), on=chaves, how="left", validate="many_to_one"
    )
    saldos.index = df_dre.index
    df_aux = _base_fluxo_semestral(df_dre, saldos["Captações"]).rename(columns={"Valor": "Captações"})
    df_aux["Período"] = df_dre["Período"].astype(str)
    df_aux["_ord"] = range(len(df_aux))
    df_aux["Captações_Média_YTD"] = pd.NA

    mask_valid = df_aux["Ano"].notna() & df_aux["Mes"].notna()
    if mask_valid.any():
        df_valid = df_aux.loc[mask_valid].copy()
        df_valid = df_valid.sort_values(["Instituição", "Ano", "Mes", "Período", "_ord"])
        df_valid["Captações_Média_YTD"] = (
            df_valid.groupby(["Instituição", "Ano"], dropna=False)["Captações"]
            .expanding().mean().droplevel([0, 1])
        )
        df_aux.loc[df_valid.index, "Captações_Média_YTD"] = df_valid["Captações_Média_YTD"]

    return pd.to_numeric(df_aux["Captações_Média_YTD"], errors="coerce")


def _detect_period_type(periodos: Iterable[str]) -> str:
    for periodo in periodos:
        texto = str(periodo)
        if "/" in texto:
            return "trimestral"
        if texto.isdigit() and len(texto) in (6, 8):
            return "mensal"
    return "desconhecido"


def _safe_ratio(
    numerador: pd.Series,
    denominador: pd.Series,
    metric_label: str,
    contadores: Dict[str, int],
) -> pd.Series:
    denom_invalid = denominador.isna() | (denominador == 0)
    contadores[metric_label] = int(denom_invalid.sum())
    resultado = numerador / denominador
    resultado = resultado.mask(denom_invalid)
    return resultado


def custo_credito_assinado(f3, denominador, metrica=None, contadores=None):
    """Inverte o sinal contábil de f3 e exige uma carteira ou receita positiva."""
    if isinstance(denominador, pd.Series):
        base = pd.to_numeric(denominador, errors="coerce")
        base = base.where(base > 0)
        if contadores is not None:
            contadores[metrica] = int(base.isna().sum())
        return -f3 / base
    if pd.isna(f3) or pd.isna(denominador) or denominador <= 0:
        return np.nan
    return -f3 / denominador


def _prepare_base_dre(df_dre: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, str]]:
    col_periodo = _find_column(df_dre, "Período") or _find_column(df_dre, "Periodo")
    col_inst = _find_column(df_dre, "Instituição") or _find_column(df_dre, "Instituicao")
    if col_periodo is None or col_inst is None:
        raise ValueError("Colunas de período ou instituição não encontradas no DRE")

    colunas = {"Instituição": col_inst, "Período": col_periodo}
    for key, label in DRE_REQUIRED_COLUMNS.items():
        col = _find_column(df_dre, label)
        if col:
            colunas[key] = col

    df_base = df_dre[list(dict.fromkeys(colunas.values()))].copy()
    df_base = df_base.rename(columns={col_inst: "Instituição", col_periodo: "Período"})

    for key, col in colunas.items():
        if key in ("Instituição", "Período"):
            continue
        df_base[col] = _coerce_numeric(df_base[col])

    if "CodInst" in df_dre:
        df_base["CodInst"] = df_dre["CodInst"]
    return df_base, colunas


def _soma_obrigatoria(df: pd.DataFrame, colunas: Tuple[str, ...]) -> Optional[pd.Series]:
    """Soma colunas exigindo todas presentes e não nulas na linha.

    Equivale, de forma vetorizada, a `critical_screens._sum_required_values`:
    qualquer componente ausente invalida a linha inteira (NaN), sem imputar zero.
    Retorna ``None`` quando nenhuma das colunas existe no DataFrame.
    """
    cols_presentes = [_find_column(df, col) for col in colunas]
    cols_presentes = [col for col in cols_presentes if col]
    if not cols_presentes:
        return None
    if len(cols_presentes) < len(colunas):
        # Componente estruturalmente ausente na base: a soma nunca seria válida.
        return pd.Series(np.nan, index=df.index, dtype="float64")
    bloco = pd.DataFrame({col: _coerce_numeric(df[col]) for col in cols_presentes})
    return bloco.sum(axis=1, min_count=len(cols_presentes)).astype("float64")


def _resolve_carteira_credito_bruta_series(df_ativo: pd.DataFrame) -> pd.Series:
    """Reconstrói a composição do ano apenas com todos os campos disponíveis."""
    if df_ativo is None or df_ativo.empty:
        return pd.Series(dtype="float64")

    anos = df_ativo["Período"].astype(str).map(lambda p: _parse_periodo(p)[0])
    saida = pd.Series(np.nan, index=df_ativo.index, dtype="float64")
    for ano in anos.dropna().unique():
        mascara = anos.eq(ano)
        valores = _soma_obrigatoria(df_ativo.loc[mascara], componentes_carteira(ano))
        if valores is not None:
            saida.loc[mascara] = valores
    return saida


def _carteira_credito_lookup(
    df_principal: pd.DataFrame,
    df_ativo: Optional[pd.DataFrame],
    *,
    individual: bool = False,
) -> Tuple[pd.DataFrame, str]:
    """Retorna (lookup Instituição+Período -> Carteira de Crédito*, fonte usada)."""
    if df_ativo is not None and not df_ativo.empty:
        col_inst = _find_column(df_ativo, "Instituição") or _find_column(df_ativo, "Instituicao")
        col_periodo = _find_column(df_ativo, "Período") or _find_column(df_ativo, "Periodo")
        if col_inst and col_periodo:
            df_norm = df_ativo.rename(columns={col_inst: "Instituição", col_periodo: "Período"})
            serie = _resolve_carteira_credito_bruta_series(df_norm)
            if not serie.empty and serie.notna().any():
                lookup = pd.DataFrame(
                    {
                        "Instituição": df_norm["Instituição"],
                        "Período": df_norm["Período"].astype(str),
                        "Carteira de Crédito*": serie.values,
                    }
                )
                lookup = lookup.groupby(["Instituição", "Período"], as_index=False)[
                    "Carteira de Crédito*"
                ].sum(min_count=1)
                return lookup, "relatorio_2_carteira_credito_bruta"

    col_inst = _find_column(df_principal, "Instituição") or _find_column(df_principal, "Instituicao")
    col_periodo = _find_column(df_principal, "Período") or _find_column(df_principal, "Periodo")
    if col_inst and col_periodo:
        candidatos = ("Carteira de Crédito",) if individual else CARTEIRA_PRINCIPAL_FALLBACK_COLUMNS
        for candidato in candidatos:
            if candidato not in df_principal.columns:
                continue
            lookup = pd.DataFrame(
                {
                    "Instituição": df_principal[col_inst],
                    "Período": df_principal[col_periodo].astype(str),
                    "Carteira de Crédito*": _coerce_numeric(df_principal[candidato]),
                }
            )
            lookup = lookup.groupby(["Instituição", "Período"], as_index=False)[
                "Carteira de Crédito*"
            ].sum(min_count=1)
            return lookup, f"fallback_principal:{candidato}"

    vazio = pd.DataFrame(columns=["Instituição", "Período", "Carteira de Crédito*"])
    return vazio, "indisponivel"


def _carteira_instrumentos_lookup(
    df_carteira_instrumentos: Optional[pd.DataFrame],
) -> pd.DataFrame:
    """Lookup Instituição+Período -> ativos problemáticos e carteira total do Rel. 16.

    O Relatório 16 do IFData publica os dois campos já no escopo de carteira de crédito
    ativa (Res. 4.966), então a razão não exige nenhuma reconciliação de perímetro.
    Ausência da instituição no relatório permanece ausente — nunca vira zero.
    """
    vazio = pd.DataFrame(
        columns=["Instituição", "Período", "Ativos Problemáticos 4.966", "Carteira Total 4.966"]
    )
    if df_carteira_instrumentos is None or df_carteira_instrumentos.empty:
        return vazio

    col_inst = _find_column(df_carteira_instrumentos, "Instituição") or _find_column(
        df_carteira_instrumentos, "Instituicao"
    )
    col_periodo = _find_column(df_carteira_instrumentos, "Período") or _find_column(
        df_carteira_instrumentos, "Periodo"
    )
    if not col_inst or not col_periodo:
        return vazio

    col_prob = _find_column(df_carteira_instrumentos, "Ativos problemáticos") or _find_column(
        df_carteira_instrumentos, "Ativos problematicos"
    )
    col_total = _find_column(df_carteira_instrumentos, "Total Geral")
    if not col_prob or not col_total:
        return vazio

    lookup = pd.DataFrame(
        {
            "Instituição": df_carteira_instrumentos[col_inst],
            "Período": df_carteira_instrumentos[col_periodo].astype(str),
            "Ativos Problemáticos 4.966": _coerce_numeric(df_carteira_instrumentos[col_prob]),
            "Carteira Total 4.966": _coerce_numeric(df_carteira_instrumentos[col_total]),
        }
    )
    return lookup.groupby(["Instituição", "Período"], as_index=False)[
        ["Ativos Problemáticos 4.966", "Carteira Total 4.966"]
    ].sum(min_count=1)


def _prepare_base_principal(df_principal: pd.DataFrame) -> pd.DataFrame:
    col_periodo = _find_column(df_principal, "Período") or _find_column(df_principal, "Periodo")
    col_inst = _find_column(df_principal, "Instituição") or _find_column(df_principal, "Instituicao")
    col_captacoes = _find_column(df_principal, "Captações") or _find_column(df_principal, "Captação")

    if col_periodo is None or col_inst is None or col_captacoes is None:
        raise ValueError("Colunas necessárias (Período/Instituição/Captações) não encontradas no principal")

    df_base = df_principal[[col_inst, col_periodo, col_captacoes]].copy()
    df_base = df_base.rename(
        columns={
            col_inst: "Instituição",
            col_periodo: "Período",
            col_captacoes: "Captações",
        }
    )
    df_base["Captações"] = _coerce_numeric(df_base["Captações"])
    return df_base


def _componentes_dre(df_base, colunas_dre, df_principal_base) -> dict[str, pd.Series]:
    """Componentes comuns ao cálculo canônico e à memória exibida nas duas DREs."""
    def _col(key: str) -> Optional[pd.Series]:
        col = colunas_dre.get(key)
        if col is None:
            return None
        return df_base[col]

    desp_pdd = _col("desp_pdd")
    rec_credito = _col("rec_credito")
    rec_arrendamento = _col("rec_arrendamento")
    rec_outras = _col("rec_outras")
    rec_liquidez = _col("rec_liquidez")
    rec_tvm = _col("rec_tvm")
    desp_captacao = _col("desp_captacao")

    if desp_pdd is None:
        raise ValueError("Coluna de Desp. PDD não encontrada no DRE")

    if rec_credito is None or rec_arrendamento is None or rec_outras is None:
        raise ValueError("Colunas para Resultado de Intermediação Financeira Bruto não encontradas no DRE")

    if rec_liquidez is None or rec_tvm is None:
        raise ValueError("Colunas para Resultado de Intermediação Financeira Bruto não encontradas no DRE")

    resultado_intermed_bruto = rec_liquidez + rec_tvm + rec_credito + rec_arrendamento + rec_outras

    if desp_captacao is None:
        raise ValueError("Coluna de Desp. Captação não encontrada no DRE")

    periodos = df_base["Período"].astype(str)

    # Para Set/Dez, DRE vem como 2º semestre (não YTD). Precisamos acumular
    # com Jun e anualizar na mesma lógica de captação.
    desp_pdd_ytd = _acumular_dre_ytd_por_periodo(df_base, desp_pdd)
    desp_pdd_anualizada = _anualizar_serie_por_periodo(desp_pdd_ytd, periodos)

    resultado_intermed_bruto_ytd = _acumular_dre_ytd_por_periodo(df_base, resultado_intermed_bruto)
    resultado_intermed_bruto_anualizado = _anualizar_serie_por_periodo(resultado_intermed_bruto_ytd, periodos)

    desp_captacao_ytd = _acumular_dre_ytd_por_periodo(df_base, desp_captacao)
    desp_captacao_anualizada = _anualizar_serie_por_periodo(desp_captacao_ytd, periodos)

    return {
        "pdd_ytd": desp_pdd_ytd, "pdd_anual": desp_pdd_anualizada,
        "intermed_ytd": resultado_intermed_bruto_ytd, "intermed_anual": resultado_intermed_bruto_anualizado,
        "despesa_ytd": desp_captacao_ytd, "despesa_anual": desp_captacao_anualizada,
        "media_captacoes": _media_captacoes_ytd(df_base, df_principal_base),
    }


def memoria_derivadas_dre(df_dre: pd.DataFrame, df_principal: pd.DataFrame) -> pd.DataFrame:
    """Usa o histórico inteiro da seleção, inclusive saldos dos trimestres não exibidos."""
    base, colunas = _prepare_base_dre(df_dre)
    componentes = _componentes_dre(base, colunas, _prepare_base_principal(df_principal))
    return base[["Instituição", "Período"]].assign(**componentes)


def build_derived_metrics(
    df_dre: pd.DataFrame,
    df_principal: pd.DataFrame,
    df_ativo: Optional[pd.DataFrame] = None,
    df_carteira_instrumentos: Optional[pd.DataFrame] = None,
    *,
    individual: bool = False,
) -> Tuple[pd.DataFrame, DerivedMetricsStats]:
    """Calcula métricas derivadas no formato LONG/TIDY.

    `df_ativo` (Relatório 2) é opcional e serve apenas ao denominador de
    `Custo de Crédito (%)`. No prudencial a reserva requer carteira explicitamente
    bruta. A visão individual usa a carteira do seu próprio Resumo.

    `df_carteira_instrumentos` (Relatório 16) é opcional e alimenta apenas
    `Ativos Problemáticos / Carteira Total`. Sem ele a métrica fica NaN em toda a
    série — nunca zero, para não confundir ausência de relatório com ausência de
    ativo problemático.
    """
    df_base, colunas_dre = _prepare_base_dre(df_dre)
    df_principal_base = _prepare_base_principal(df_principal)

    periodo_type = _detect_period_type(df_base["Período"].dropna().unique())

    denominador_counts: Dict[str, int] = {metric: 0 for metric in DERIVED_METRICS}

    componentes = _componentes_dre(df_base, colunas_dre, df_principal_base)
    desp_pdd_credito = df_base.get(colunas_dre.get("desp_pdd_credito"))
    rec_credito = df_base[colunas_dre["rec_credito"]]
    periodos = df_base["Período"].astype(str)
    dados_metricas = []

    serie_metric_2 = _safe_ratio(
        componentes["pdd_anual"],
        componentes["intermed_anual"],
        METRIC_PDD_INTERMED,
        denominador_counts,
    )
    dados_metricas.append((METRIC_PDD_INTERMED, serie_metric_2))

    serie_metric_3 = _safe_ratio(
        componentes["despesa_anual"],
        componentes["media_captacoes"],
        METRIC_DESP_CAPT,
        denominador_counts,
    )
    dados_metricas.append((METRIC_DESP_CAPT, serie_metric_3))

    # Custo de Crédito: −f3 anualizada ÷ Carteira de Crédito*.
    # f3 só existe no layout IFData 2025+; períodos anteriores permanecem NaN
    # (o layout antigo tem apenas o PDD total b5, sem abertura por tipo de ativo).
    carteira_lookup, carteira_fonte = _carteira_credito_lookup(df_principal, df_ativo, individual=individual)
    if desp_pdd_credito is None:
        serie_custo_credito = pd.Series(np.nan, index=df_base.index, dtype="float64")
        denominador_counts[METRIC_CUSTO_CREDITO] = int(len(df_base))
    else:
        desp_pdd_credito_ytd = _acumular_dre_ytd_por_periodo(df_base, desp_pdd_credito)
        desp_pdd_credito_anualizada = _anualizar_serie_por_periodo(desp_pdd_credito_ytd, periodos)
        if carteira_lookup.empty:
            carteira_serie = pd.Series(np.nan, index=df_base.index, dtype="float64")
        else:
            df_carteira = df_base[["Instituição", "Período"]].copy()
            df_carteira["Período"] = df_carteira["Período"].astype(str)
            carteira_serie = df_carteira.merge(
                carteira_lookup,
                on=["Instituição", "Período"],
                how="left",
            )["Carteira de Crédito*"]
            carteira_serie.index = df_base.index
        serie_custo_credito = custo_credito_assinado(
            desp_pdd_credito_anualizada,
            carteira_serie,
            METRIC_CUSTO_CREDITO,
            denominador_counts,
        )
    dados_metricas.append((METRIC_CUSTO_CREDITO, serie_custo_credito))

    # Custo de Crédito / Receita de Crédito: −f3 YTD ÷ (c) YTD.
    # Numerador e denominador são fluxos do mesmo período, então nenhum fator de
    # anualização é aplicado — ele se cancelaria na razão. Receita nula, negativa ou
    # ausente devolve NaN: é o caso das instituições que não operam crédito.
    if desp_pdd_credito is None:
        serie_custo_credito_receita = pd.Series(np.nan, index=df_base.index, dtype="float64")
        denominador_counts[METRIC_CUSTO_CREDITO_RECEITA] = int(len(df_base))
    else:
        rec_credito_ytd = _acumular_dre_ytd_por_periodo(df_base, rec_credito)
        serie_custo_credito_receita = custo_credito_assinado(
            desp_pdd_credito_ytd,
            rec_credito_ytd,
            METRIC_CUSTO_CREDITO_RECEITA,
            denominador_counts,
        )
    dados_metricas.append((METRIC_CUSTO_CREDITO_RECEITA, serie_custo_credito_receita))

    # Ativos Problemáticos / Carteira Total: os dois campos vêm publicados no
    # Relatório 16, já no escopo de carteira de crédito ativa da Res. 4.966.
    carteira_instr_lookup = _carteira_instrumentos_lookup(df_carteira_instrumentos)
    if carteira_instr_lookup.empty:
        serie_ativos_problematicos = pd.Series(np.nan, index=df_base.index, dtype="float64")
        denominador_counts[METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA] = int(len(df_base))
    else:
        df_instr = df_base[["Instituição", "Período"]].copy()
        df_instr["Período"] = df_instr["Período"].astype(str)
        df_instr = df_instr.merge(carteira_instr_lookup, on=["Instituição", "Período"], how="left")
        problematicos = pd.to_numeric(df_instr["Ativos Problemáticos 4.966"], errors="coerce")
        carteira_total = pd.to_numeric(df_instr["Carteira Total 4.966"], errors="coerce")
        problematicos.index = df_base.index
        carteira_total.index = df_base.index
        serie_ativos_problematicos = _safe_ratio(
            problematicos,
            carteira_total,
            METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA,
            denominador_counts,
        )
    dados_metricas.append((METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA, serie_ativos_problematicos))

    registros = []
    for label, serie in dados_metricas:
        df_metric = df_base[["Instituição", "Período"]].copy()
        df_metric["Métrica"] = label
        df_metric["Valor"] = serie
        df_metric["Unidade"] = "pct"
        registros.append(df_metric)

    df_final = pd.concat(registros, ignore_index=True)

    df_final["Instituição"] = df_final["Instituição"].astype("category")
    df_final["Período"] = df_final["Período"].astype("category")
    df_final["Métrica"] = df_final["Métrica"].astype("category")
    df_final["Unidade"] = df_final["Unidade"].astype("category")
    df_final["Valor"] = df_final["Valor"].astype("float32")

    stats = DerivedMetricsStats(
        denominador_zero_ou_nan=denominador_counts,
        periodos_detectados=sorted(df_final["Período"].astype(str).unique().tolist()),
        period_type=periodo_type,
        total_registros=len(df_final),
        carteira_fonte=carteira_fonte,
    )

    return df_final, stats


def build_individual_derived_metrics(df_dre, df_principal, df_ativo=None, df_carteira_instrumentos=None):
    """Calcula razões individuais com CodInst como identidade e fontes individuais.

    Os nomes oficiais podem repetir entre pessoas jurídicas. A chave temporária
    por código impede joins e médias entre entidades homônimas. Fontes de ativo
    ou carteira prudencial não são usadas para completar o recorte individual.
    """
    from .institutions import normalize_institution_code
    if "CodInst" not in df_dre or "CodInst" not in df_principal:
        if df_dre.duplicated(["Instituição", "Período"]).any() or df_principal.duplicated(["Instituição", "Período"]).any():
            raise ValueError("Base individual sem CodInst e com identidades homônimas; cálculo indisponível.")
        return build_derived_metrics(df_dre, df_principal, individual=True)
    dre, principal = df_dre.copy(), df_principal.copy()
    for frame in (dre, principal):
        frame["CodInst"] = frame["CodInst"].map(normalize_institution_code)
        if not frame["CodInst"].astype(bool).all() or frame.duplicated(["CodInst", "Período"]).any():
            raise ValueError("Base individual com CodInst ausente ou duplicado na competência.")
    names = {(str(row["CodInst"]), str(row["Período"])): str(row["Instituição"])
             for row in dre.to_dict("records")}
    dre["Instituição"] = dre["CodInst"]
    principal["Instituição"] = principal["CodInst"]
    result, stats = build_derived_metrics(dre, principal, individual=True)
    result["CodInst"] = result["Instituição"].astype(str)
    result["Instituição"] = [names[(str(code), str(period))] for code, period in zip(result["CodInst"], result["Período"])]
    result["Instituição"] = result["Instituição"].astype("category")
    return result, stats


def load_derived_metrics_slice(
    cache: DerivedMetricsCache,
    periodos: Optional[Iterable[str]] = None,
    instituicoes: Optional[Iterable[str]] = None,
    metricas: Optional[Iterable[str]] = None,
) -> pd.DataFrame:
    """Carrega recortes do cache derivado sem carregar todo o parquet em RAM."""
    data_file = cache.read_data_file
    if not data_file.exists() and not cache.arquivo_dados_pickle.exists():
        return pd.DataFrame()

    filtros = []
    if periodos:
        filtros.append(("Período", "in", list(periodos)))
    if instituicoes:
        filtros.append(("Instituição", "in", list(instituicoes)))
    if metricas:
        filtros.append(("Métrica", "in", list(metricas)))

    if data_file.exists():
        try:
            import pyarrow.dataset as ds

            dataset = ds.dataset(data_file)
            if filtros:
                tabela = dataset.to_table(filter=_build_arrow_filter(filtros))
            else:
                tabela = dataset.to_table()
            df = tabela.to_pandas()
        except Exception as e:
            logger.warning(f"Falha ao ler parquet com filtros ({e}); usando fallback completo")
            df = pd.read_parquet(data_file)
            df = _apply_filters(df, filtros)
    else:
        import pickle

        with open(cache.arquivo_dados_pickle, "rb") as f:
            df = pickle.load(f)
        df = _apply_filters(df, filtros)

    return df


def _apply_filters(df: pd.DataFrame, filtros: List[Tuple[str, str, list]]) -> pd.DataFrame:
    if not filtros:
        return df
    df_out = df
    for col, op, valores in filtros:
        if col not in df_out.columns:
            continue
        if op == "in":
            df_out = df_out[df_out[col].isin(valores)]
    return df_out


def _build_arrow_filter(filtros: List[Tuple[str, str, list]]):
    import pyarrow.dataset as ds

    filtro_final = None
    for col, op, valores in filtros:
        if op != "in":
            continue
        cond = ds.field(col).isin(valores)
        filtro_final = cond if filtro_final is None else filtro_final & cond
    return filtro_final
