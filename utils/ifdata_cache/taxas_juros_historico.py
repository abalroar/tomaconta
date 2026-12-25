"""Cache histórico de taxas de juros do BCB.

Este módulo implementa uma ingestão batch resumível para o histórico completo
das taxas de juros por instituição financeira. O objetivo é tirar a extração
bruta de dentro do Streamlit e servir a UI a partir de artefatos parquet
materializados.
"""

from __future__ import annotations

import json
import logging
import shutil
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import quote, urlencode
from uuid import uuid4

import pandas as pd
import requests

from .base import BaseCache, CacheConfig, CacheResult
from .release_config import get_release_config
from .update_state import locked_cache_update

logger = logging.getLogger("ifdata_cache")

CONSULTA_UNIFICADA_URL = "https://olinda.bcb.gov.br/olinda/servico/taxaJuros/versao/v2/odata/ConsultaUnificada"
CONSULTA_DATAS_URL = "https://olinda.bcb.gov.br/olinda/servico/taxaJuros/versao/v2/odata/ConsultaDatas"
PARAMETROS_CONSULTA_URL = "https://olinda.bcb.gov.br/olinda/servico/taxaJuros/versao/v2/odata/ParametrosConsulta"

REQUEST_TIMEOUT = 120
RETRYABLE_STATUSES = {408, 429, 500, 502, 503, 504}
DEFAULT_PAGE_SIZE = 2000
WINDOW_SELECT_FIELDS = [
    "InicioPeriodo",
    "FimPeriodo",
    "codigoSegmento",
    "Segmento",
    "codigoModalidade",
    "Modalidade",
    "Posicao",
    "InstituicaoFinanceira",
    "TaxaJurosAoMes",
    "TaxaJurosAoAno",
    "cnpj8",
]
FACT_REQUIRED_COLUMNS = [
    "inicio_periodo",
    "fim_periodo",
    "codigo_segmento",
    "codigo_modalidade",
    "institution_key",
    "instituicao_nome_observado",
    "taxa_juros_ao_mes",
    "taxa_juros_ao_ano",
]
FACT_SORT_COLUMNS = [
    "codigo_segmento",
    "codigo_modalidade",
    "inicio_periodo",
    "institution_key",
    "posicao",
]

FACT_TO_DISPLAY_RENAME = {
    "inicio_periodo": "Início Período",
    "fim_periodo": "Fim Período",
    "codigo_segmento": "Código Segmento",
    "segmento": "Segmento",
    "codigo_modalidade": "Código Modalidade",
    "modalidade": "Produto",
    "institution_key": "Chave Instituição",
    "institution_key_quality": "Qualidade Chave",
    "cnpj8_raw": "CNPJ",
    "instituicao_nome_observado": "Instituição Financeira",
    "posicao": "Posição",
    "taxa_juros_ao_mes": "Taxa Mensal (%)",
    "taxa_juros_ao_ano": "Taxa Anual (%)",
}

TAXAS_JUROS_HISTORICO_CONFIG = CacheConfig(
    nome="taxas_juros_historico",
    descricao="Taxas de Juros Histórico (ConsultaUnificada/BCB)",
    subdir="taxas_juros_historico",
    arquivo_dados="dados.parquet",
    arquivo_metadata="metadata.json",
    github_url_base=None,
    max_idade_horas=24.0,
    colunas_obrigatorias=FACT_REQUIRED_COLUMNS,
    api_url=CONSULTA_UNIFICADA_URL,
)


def _build_odata_url(base_url: str, params: Dict[str, Any]) -> str:
    cleaned = {key: value for key, value in params.items() if value is not None and value != ""}
    query_string = urlencode(cleaned, quote_via=quote, safe="(),'$")
    return f"{base_url}?{query_string}" if query_string else base_url


def _escape_odata_literal(value: str) -> str:
    return str(value).replace("'", "''")


def _request_json(
    url: str,
    *,
    session: Optional[requests.Session] = None,
    timeout: int = REQUEST_TIMEOUT,
    max_attempts: int = 4,
) -> Dict[str, Any]:
    client = session or requests
    last_error: Optional[Exception] = None

    for attempt in range(1, max_attempts + 1):
        try:
            response = client.get(url, timeout=timeout)
        except requests.RequestException as exc:
            last_error = exc
            if attempt >= max_attempts:
                break
            time.sleep(min(2 ** (attempt - 1), 5))
            continue

        if response.status_code in RETRYABLE_STATUSES and attempt < max_attempts:
            time.sleep(min(2 ** (attempt - 1), 5))
            continue

        if response.status_code != 200:
            detalhe = response.text[:250].strip()
            raise RuntimeError(f"HTTP {response.status_code} em {url}: {detalhe}")

        try:
            payload = response.json()
        except Exception as exc:  # pragma: no cover - protegido por testes de integração
            detalhe = response.text[:250].strip()
            raise RuntimeError(f"Resposta não-JSON em {url}: {detalhe}") from exc

        if not isinstance(payload, dict):
            raise RuntimeError(f"Payload inesperado em {url}: {type(payload)}")

        return payload

    raise RuntimeError(f"Falha de rede após {max_attempts} tentativas: {last_error}")


def _valid_cnpj8(value: Any) -> bool:
    texto = str(value or "").strip()
    return len(texto) == 8 and texto.isdigit() and texto != "00000000"


def _safe_string(value: Any) -> str:
    return str(value or "").strip()


def _make_institution_key(cnpj8: Any, nome: Any) -> Tuple[str, str, str, str]:
    cnpj8_raw = _safe_string(cnpj8)
    nome_observado = _safe_string(nome)
    if _valid_cnpj8(cnpj8_raw):
        return f"cnpj8:{cnpj8_raw}", "cnpj8", cnpj8_raw, nome_observado
    fallback_name = nome_observado or "INSTITUICAO_DESCONHECIDA"
    return f"nome:{fallback_name}", "name_fallback", cnpj8_raw, fallback_name


def fetch_taxas_juros_datas_disponiveis(
    *,
    tipo_modalidade: str = "D",
    session: Optional[requests.Session] = None,
    timeout: int = 60,
    max_attempts: int = 4,
) -> pd.DataFrame:
    params = {
        "$format": "json",
        "$top": 5000,
        "$orderby": "inicioPeriodo asc",
        "$filter": f"tipoModalidade eq '{_escape_odata_literal(tipo_modalidade)}'",
    }
    payload = _request_json(_build_odata_url(CONSULTA_DATAS_URL, params), session=session, timeout=timeout,
                            max_attempts=max_attempts)
    df = pd.DataFrame.from_records(payload.get("value") or [])
    if df.empty:
        return pd.DataFrame(columns=["inicio_periodo", "fim_periodo", "tipo_modalidade", "ano_inicio"])

    df = df.rename(
        columns={
            "inicioPeriodo": "inicio_periodo",
            "fimPeriodo": "fim_periodo",
            "tipoModalidade": "tipo_modalidade",
        }
    )
    df["inicio_periodo"] = pd.to_datetime(df["inicio_periodo"], errors="coerce")
    df["fim_periodo"] = pd.to_datetime(df["fim_periodo"], errors="coerce")
    df["tipo_modalidade"] = df["tipo_modalidade"].astype("string")
    df["ano_inicio"] = df["inicio_periodo"].dt.year.astype("Int16")
    df = df.dropna(subset=["inicio_periodo"]).sort_values("inicio_periodo").reset_index(drop=True)
    return df


def fetch_taxas_juros_parametros_consulta(
    *,
    tipo_modalidade: Optional[str] = None,
    session: Optional[requests.Session] = None,
    timeout: int = 60,
) -> pd.DataFrame:
    params = {
        "$format": "json",
        "$top": 1000,
        "$orderby": "tipoModalidade asc,codigoSegmento asc,codigoModalidade asc",
    }
    if tipo_modalidade:
        params["$filter"] = f"tipoModalidade eq '{_escape_odata_literal(tipo_modalidade)}'"

    payload = _request_json(_build_odata_url(PARAMETROS_CONSULTA_URL, params), session=session, timeout=timeout)
    df = pd.DataFrame.from_records(payload.get("value") or [])
    if df.empty:
        return pd.DataFrame(
            columns=["tipo_modalidade", "codigo_segmento", "segmento", "codigo_modalidade", "modalidade"]
        )

    df = df.rename(
        columns={
            "tipoModalidade": "tipo_modalidade",
            "codigoSegmento": "codigo_segmento",
            "segmento": "segmento",
            "codigoModalidade": "codigo_modalidade",
            "modalidade": "modalidade",
        }
    )
    for col in ("tipo_modalidade", "codigo_segmento", "segmento", "codigo_modalidade", "modalidade"):
        if col in df.columns:
            df[col] = df[col].astype("string")
    return df.sort_values(["tipo_modalidade", "codigo_segmento", "codigo_modalidade"]).reset_index(drop=True)


def fetch_taxas_juros_historico_window(
    inicio_periodo: str,
    *,
    session: Optional[requests.Session] = None,
    timeout: int = REQUEST_TIMEOUT,
    page_size: int = DEFAULT_PAGE_SIZE,
    max_pages: int = 3,
) -> pd.DataFrame:
    frames: List[pd.DataFrame] = []
    for page in range(max_pages):
        params = {
            "$format": "json",
            "$top": int(page_size),
            "$skip": int(page * page_size),
            "$select": ",".join(WINDOW_SELECT_FIELDS),
            "$orderby": "codigoSegmento asc,codigoModalidade asc,Posicao asc",
            "$filter": f"InicioPeriodo eq '{_escape_odata_literal(inicio_periodo)}'",
        }
        payload = _request_json(
            _build_odata_url(CONSULTA_UNIFICADA_URL, params),
            session=session,
            timeout=timeout,
        )
        rows = payload.get("value") or []
        if not rows:
            break
        frames.append(pd.DataFrame.from_records(rows))
        if len(rows) < page_size:
            break

    if not frames:
        return pd.DataFrame(columns=WINDOW_SELECT_FIELDS)
    return pd.concat(frames, ignore_index=True)


def normalize_taxas_juros_historico_frame(
    raw_df: pd.DataFrame,
    *,
    run_id: str,
    ingested_at: Optional[str] = None,
    tipo_modalidade: str = "D",
) -> pd.DataFrame:
    if raw_df is None or raw_df.empty:
        return pd.DataFrame(columns=FACT_REQUIRED_COLUMNS)

    df = raw_df.copy()
    ingested_at = ingested_at or datetime.now(timezone.utc).isoformat()

    keys = df.apply(
        lambda row: _make_institution_key(
            row.get("cnpj8"),
            row.get("InstituicaoFinanceira"),
        ),
        axis=1,
        result_type="expand",
    )
    keys.columns = ["institution_key", "institution_key_quality", "cnpj8_raw", "instituicao_nome_observado"]
    df = pd.concat([df, keys], axis=1)

    df = df.rename(
        columns={
            "InicioPeriodo": "inicio_periodo",
            "FimPeriodo": "fim_periodo",
            "codigoSegmento": "codigo_segmento",
            "Segmento": "segmento",
            "codigoModalidade": "codigo_modalidade",
            "Modalidade": "modalidade",
            "Posicao": "posicao",
            "TaxaJurosAoMes": "taxa_juros_ao_mes",
            "TaxaJurosAoAno": "taxa_juros_ao_ano",
        }
    )
    df["tipo_modalidade"] = str(tipo_modalidade)
    df["inicio_periodo"] = pd.to_datetime(df["inicio_periodo"], errors="coerce")
    df["fim_periodo"] = pd.to_datetime(df["fim_periodo"], errors="coerce")
    df["ano_inicio"] = df["inicio_periodo"].dt.year.astype("Int16")
    df["posicao"] = pd.to_numeric(df["posicao"], errors="coerce").astype("Int16")
    df["taxa_juros_ao_mes"] = pd.to_numeric(df["taxa_juros_ao_mes"], errors="coerce").astype("float32")
    df["taxa_juros_ao_ano"] = pd.to_numeric(df["taxa_juros_ao_ano"], errors="coerce").astype("float32")

    for col in (
        "tipo_modalidade",
        "codigo_segmento",
        "segmento",
        "codigo_modalidade",
        "modalidade",
        "institution_key",
        "institution_key_quality",
        "cnpj8_raw",
        "instituicao_nome_observado",
    ):
        if col in df.columns:
            df[col] = df[col].astype("string")

    df["run_id"] = str(run_id)
    df["ingested_at"] = pd.to_datetime(ingested_at, errors="coerce")

    fact_cols = [
        "tipo_modalidade",
        "inicio_periodo",
        "fim_periodo",
        "ano_inicio",
        "codigo_segmento",
        "segmento",
        "codigo_modalidade",
        "modalidade",
        "institution_key",
        "institution_key_quality",
        "cnpj8_raw",
        "instituicao_nome_observado",
        "posicao",
        "taxa_juros_ao_mes",
        "taxa_juros_ao_ano",
        "run_id",
        "ingested_at",
    ]
    df = df[fact_cols].dropna(subset=["inicio_periodo", "codigo_segmento", "codigo_modalidade", "institution_key"])
    df = df.sort_values(FACT_SORT_COLUMNS, kind="stable").reset_index(drop=True)
    return df


def get_taxas_juros_official_daily_window_end(
    df_datas: pd.DataFrame,
    *,
    inicio_periodo: str,
) -> pd.Timestamp:
    """Resolve o fim oficial de uma janela diária a partir de ``ConsultaDatas``."""
    required_columns = {"inicio_periodo", "fim_periodo"}
    missing_columns = sorted(required_columns.difference(df_datas.columns))
    if missing_columns:
        raise ValueError(
            "ConsultaDatas sem coluna(s) obrigatória(s): " + ", ".join(missing_columns)
        )

    inicio_esperado = pd.to_datetime(inicio_periodo, errors="coerce")
    if pd.isna(inicio_esperado):
        raise ValueError(f"Início de período inválido: {inicio_periodo}")

    datas = df_datas.copy()
    if "tipo_modalidade" in datas.columns:
        datas = datas[datas["tipo_modalidade"].astype("string").str.strip().str.upper() == "D"]

    inicios = pd.to_datetime(datas["inicio_periodo"], errors="coerce")
    datas = datas[inicios.dt.normalize() == pd.Timestamp(inicio_esperado).normalize()]
    fins = (
        pd.to_datetime(datas["fim_periodo"], errors="coerce")
        .dropna()
        .dt.normalize()
        .drop_duplicates()
        .sort_values()
    )
    if len(fins) != 1:
        fins_encontrados = [str(pd.Timestamp(value).date()) for value in fins]
        raise ValueError(
            f"ConsultaDatas(D) não definiu um fim único para {pd.Timestamp(inicio_esperado).date()}: "
            f"{fins_encontrados}"
        )
    return pd.Timestamp(fins.iloc[0])


def filter_taxas_juros_historico_daily_window(
    df: pd.DataFrame,
    *,
    fim_periodo_esperado: Any,
) -> pd.DataFrame:
    """Descarta observações de outras periodicidades misturadas pela API."""
    if "fim_periodo" not in df.columns:
        raise ValueError("Janela normalizada sem a coluna fim_periodo")

    fim_esperado = pd.to_datetime(fim_periodo_esperado, errors="coerce")
    if pd.isna(fim_esperado):
        raise ValueError(f"Fim de período oficial inválido: {fim_periodo_esperado}")

    fins_observados = pd.to_datetime(df["fim_periodo"], errors="coerce")
    mask = fins_observados.dt.normalize() == pd.Timestamp(fim_esperado).normalize()
    return df.loc[mask].copy().reset_index(drop=True)


def validate_taxas_juros_historico_window(
    df: pd.DataFrame,
    *,
    inicio_periodo_esperado: str,
    fim_periodo_esperado: Optional[Any] = None,
    df_parametros_diarios: Optional[pd.DataFrame] = None,
) -> None:
    if df.empty:
        raise ValueError(f"Janela {inicio_periodo_esperado} retornou vazia")

    periodos = sorted({str(pd.Timestamp(value).date()) for value in df["inicio_periodo"].dropna().unique()})
    if periodos != [inicio_periodo_esperado]:
        raise ValueError(
            f"Janela {inicio_periodo_esperado} retornou períodos inesperados: {periodos}"
        )

    if fim_periodo_esperado is not None:
        fim_esperado = pd.to_datetime(fim_periodo_esperado, errors="coerce")
        if pd.isna(fim_esperado):
            raise ValueError(f"Fim de período oficial inválido: {fim_periodo_esperado}")
        fins = sorted({str(pd.Timestamp(value).date()) for value in df["fim_periodo"].dropna().unique()})
        fim_esperado_texto = str(pd.Timestamp(fim_esperado).date())
        if fins != [fim_esperado_texto]:
            raise ValueError(
                f"Janela {inicio_periodo_esperado} retornou fins inesperados: {fins}; "
                f"fim oficial diário: {fim_esperado_texto}"
            )

    if df_parametros_diarios is not None:
        pair_columns = ["codigo_segmento", "codigo_modalidade"]
        missing_fact_columns = [column for column in pair_columns if column not in df.columns]
        missing_param_columns = [column for column in pair_columns if column not in df_parametros_diarios.columns]
        if missing_fact_columns:
            raise ValueError("Janela sem coluna(s) de modalidade: " + ", ".join(missing_fact_columns))
        if missing_param_columns:
            raise ValueError(
                "ParametrosConsulta(D) sem coluna(s) obrigatória(s): " + ", ".join(missing_param_columns)
            )

        parametros = df_parametros_diarios.copy()
        if "tipo_modalidade" in parametros.columns:
            parametros = parametros[
                parametros["tipo_modalidade"].astype("string").str.strip().str.upper() == "D"
            ]

        allowed_pairs_frame = parametros[pair_columns].copy()
        observed_pairs_frame = df[pair_columns].copy()
        for column in pair_columns:
            allowed_pairs_frame[column] = allowed_pairs_frame[column].astype("string").str.strip()
            observed_pairs_frame[column] = observed_pairs_frame[column].astype("string").str.strip()

        allowed_pairs = set(
            map(tuple, allowed_pairs_frame.dropna().drop_duplicates().itertuples(index=False, name=None))
        )
        observed_pairs = set(
            map(tuple, observed_pairs_frame.dropna().drop_duplicates().itertuples(index=False, name=None))
        )
        unknown_pairs = sorted(observed_pairs.difference(allowed_pairs))
        if unknown_pairs:
            detalhe = ", ".join(f"{segmento}/{modalidade}" for segmento, modalidade in unknown_pairs)
            raise ValueError(
                f"Janela {inicio_periodo_esperado} retornou par(es) ausente(s) em "
                f"ParametrosConsulta(D): {detalhe}"
            )

    duplicated = df.duplicated(
        subset=["inicio_periodo", "codigo_segmento", "codigo_modalidade", "institution_key"]
    ).sum()
    if int(duplicated) > 0:
        raise ValueError(f"Janela {inicio_periodo_esperado} retornou {duplicated} duplicidades")


def prepare_taxas_juros_historico_daily_window(
    df: pd.DataFrame,
    *,
    inicio_periodo_esperado: str,
    df_datas: pd.DataFrame,
    df_parametros_diarios: pd.DataFrame,
) -> pd.DataFrame:
    """Reconcilia uma resposta de ``ConsultaUnificada`` com os catálogos diários."""
    fim_periodo_esperado = get_taxas_juros_official_daily_window_end(
        df_datas,
        inicio_periodo=inicio_periodo_esperado,
    )
    filtered = filter_taxas_juros_historico_daily_window(
        df,
        fim_periodo_esperado=fim_periodo_esperado,
    )
    validate_taxas_juros_historico_window(
        filtered,
        inicio_periodo_esperado=inicio_periodo_esperado,
        fim_periodo_esperado=fim_periodo_esperado,
        df_parametros_diarios=df_parametros_diarios,
    )
    return filtered


def build_taxas_juros_display_frame(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return pd.DataFrame(columns=list(FACT_TO_DISPLAY_RENAME.values()))

    renamed = df.rename(columns=FACT_TO_DISPLAY_RENAME).copy()
    for col in ("Início Período", "Fim Período"):
        if col in renamed.columns:
            renamed[col] = pd.to_datetime(renamed[col], errors="coerce")
    if "Posição" in renamed.columns:
        renamed["Posição"] = pd.to_numeric(renamed["Posição"], errors="coerce").astype("Int16")
    for col in ("Taxa Mensal (%)", "Taxa Anual (%)"):
        if col in renamed.columns:
            renamed[col] = pd.to_numeric(renamed[col], errors="coerce").astype("float32")
    return renamed


def load_taxas_juros_historico_slice(
    cache: "TaxasJurosHistoricoCache",
    *,
    codigo_segmento: Optional[str] = None,
    codigo_modalidade: Optional[str] = None,
    institution_keys: Optional[Sequence[str]] = None,
    instituicoes_observadas: Optional[Sequence[str]] = None,
    inicio_periodo_min: Optional[str] = None,
    inicio_periodo_max: Optional[str] = None,
    fim_periodo_min: Optional[str] = None,
    fim_periodo_max: Optional[str] = None,
    columns: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    if not cache.arquivo_dados.exists():
        return pd.DataFrame()

    if not any(
        (
            codigo_segmento,
            codigo_modalidade,
            institution_keys,
            instituicoes_observadas,
            inicio_periodo_min,
            inicio_periodo_max,
            fim_periodo_min,
            fim_periodo_max,
        )
    ):
        raise ValueError("ao menos um filtro é obrigatório para ler o histórico de taxas")

    filtros = []
    try:
        import pyarrow.dataset as ds

        dataset = _dataset_taxas(cache)
        if codigo_segmento:
            filtros.append(ds.field("codigo_segmento") == str(codigo_segmento))
        if codigo_modalidade:
            filtros.append(ds.field("codigo_modalidade") == str(codigo_modalidade))
        if institution_keys:
            filtros.append(ds.field("institution_key").isin([str(v) for v in institution_keys]))
        if instituicoes_observadas:
            filtros.append(
                ds.field("instituicao_nome_observado").isin([str(v) for v in instituicoes_observadas])
            )
        if inicio_periodo_min:
            filtros.append(ds.field("inicio_periodo") >= pd.Timestamp(inicio_periodo_min).to_pydatetime())
        if inicio_periodo_max:
            filtros.append(ds.field("inicio_periodo") <= pd.Timestamp(inicio_periodo_max).to_pydatetime())
        if fim_periodo_min:
            filtros.append(ds.field("fim_periodo") >= pd.Timestamp(fim_periodo_min).to_pydatetime())
        if fim_periodo_max:
            filtros.append(ds.field("fim_periodo") <= pd.Timestamp(fim_periodo_max).to_pydatetime())

        filtro_final = None
        for extra in filtros:
            filtro_final = extra if filtro_final is None else filtro_final & extra

        table = dataset.to_table(
            filter=filtro_final,
            columns=list(columns) if columns is not None else None,
        )
        return table.to_pandas()
    except Exception as exc:
        logger.error("[CACHE:TAXAS_JUROS_HISTORICO] Falha no slice parquet filtrado: %s", exc)
        raise RuntimeError(
            "Falha no slice parquet filtrado de taxas; a leitura integral foi bloqueada para evitar OOM"
        ) from exc


def load_taxas_juros_historico_monthly_slice(
    cache: "TaxasJurosHistoricoCache",
    *,
    codigo_segmento: str,
    codigo_modalidade: str,
    fim_periodo_min: str,
    columns: Optional[Sequence[str]] = None,
    batch_size: int = 32_768,
) -> pd.DataFrame:
    """Reduz o histórico por mês durante a leitura para limitar o pico de RAM."""
    if not cache.arquivo_dados.exists():
        return pd.DataFrame(columns=list(columns or ()))
    if not codigo_segmento or not codigo_modalidade or not fim_periodo_min:
        raise ValueError("segmento, modalidade e data mínima são obrigatórios no slice mensal")

    try:
        import pyarrow.dataset as ds

        dataset = _dataset_taxas(cache)
        schema_names = set(dataset.schema.names)
        requested_columns = list(columns) if columns is not None else list(dataset.schema.names)
        output_columns = [column for column in requested_columns if column in schema_names]
        required_columns = [
            "fim_periodo",
            "segmento",
            "modalidade",
            "instituicao_nome_observado",
        ]
        read_columns = list(
            dict.fromkeys([*output_columns, *(column for column in required_columns if column in schema_names)])
        )
        if "fim_periodo" not in read_columns or "instituicao_nome_observado" not in read_columns:
            raise ValueError("parquet de taxas sem colunas necessárias para a redução mensal")

        filtro = (
            (ds.field("codigo_segmento") == str(codigo_segmento))
            & (ds.field("codigo_modalidade") == str(codigo_modalidade))
            & (ds.field("fim_periodo") >= pd.Timestamp(fim_periodo_min).to_pydatetime())
        )
        scanner = dataset.scanner(
            filter=filtro,
            columns=read_columns,
            batch_size=max(1, int(batch_size)),
            use_threads=False,
        )

        monthly_candidates: list[pd.DataFrame] = []
        for batch in scanner.to_batches():
            if batch.num_rows == 0:
                continue
            frame = batch.to_pandas()
            frame["fim_periodo"] = pd.to_datetime(frame["fim_periodo"], errors="coerce")
            frame = frame.dropna(subset=["fim_periodo"])
            if frame.empty:
                continue
            frame["_ano_mes"] = frame["fim_periodo"].dt.to_period("M")
            group_columns = ["_ano_mes", "instituicao_nome_observado"]
            for optional_column in ("segmento", "modalidade"):
                if optional_column in frame.columns:
                    group_columns.insert(0, optional_column)
            indexes = frame.groupby(group_columns, observed=False)["fim_periodo"].idxmax()
            monthly_candidates.append(frame.loc[indexes].copy())

        if not monthly_candidates:
            return pd.DataFrame(columns=output_columns)

        reduced = pd.concat(monthly_candidates, ignore_index=True, copy=False)
        group_columns = ["_ano_mes", "instituicao_nome_observado"]
        for optional_column in ("segmento", "modalidade"):
            if optional_column in reduced.columns:
                group_columns.insert(0, optional_column)
        indexes = reduced.groupby(group_columns, observed=False)["fim_periodo"].idxmax()
        reduced = reduced.loc[indexes].sort_values(
            ["fim_periodo", "instituicao_nome_observado"],
            kind="stable",
        )
        return reduced[output_columns].reset_index(drop=True)
    except Exception as exc:
        logger.error("[CACHE:TAXAS_JUROS_HISTORICO] Falha no slice mensal filtrado: %s", exc)
        raise RuntimeError(
            "Falha no slice mensal filtrado de taxas; a leitura integral foi bloqueada para evitar OOM"
        ) from exc


def load_taxas_juros_historico_dimension(
    cache: "TaxasJurosHistoricoCache",
    *,
    name: str,
) -> pd.DataFrame:
    path = cache.dimension_paths().get(name)
    if path is None or not path.exists():
        return pd.DataFrame()
    df = pd.read_parquet(path)
    if name == "datas":
        recentes = _datas_recentes_validas(cache, df)
        if not recentes.empty:
            df = pd.concat([df, recentes[df.columns.intersection(recentes.columns)]], ignore_index=True)
    return df


def get_taxas_juros_historico_anchor_date(
    cache: "TaxasJurosHistoricoCache",
    *,
    tipo_modalidade: str = "D",
) -> pd.Timestamp:
    df_datas = load_taxas_juros_historico_dimension(cache, name="datas")
    if df_datas.empty or "fim_periodo" not in df_datas.columns:
        return pd.NaT

    datas = df_datas.copy()
    if tipo_modalidade and "tipo_modalidade" in datas.columns:
        datas = datas[datas["tipo_modalidade"].astype(str) == str(tipo_modalidade)]
    if datas.empty:
        return pd.NaT

    anchor = pd.to_datetime(datas["fim_periodo"], errors="coerce").max()
    return pd.Timestamp(anchor) if pd.notna(anchor) else pd.NaT


def load_taxas_juros_historico_recent_daily_display(
    cache: "TaxasJurosHistoricoCache",
    *,
    codigo_segmento: str,
    codigo_modalidade: str,
    institution_keys: Sequence[str],
    institution_label_by_key: Optional[Dict[str, str]] = None,
    lookback_months: int = 3,
    window_start: Optional[str] = None,
    window_end: Optional[str] = None,
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    selected_keys = [str(value) for value in institution_keys if str(value).strip()]
    if not selected_keys:
        return pd.DataFrame(columns=list(FACT_TO_DISPLAY_RENAME.values())), {
            "rows_returned": 0,
            "anchor_date": None,
            "window_start": None,
            "calendar_points": 0,
            "selected_institutions": 0,
        }

    anchor_date = get_taxas_juros_historico_anchor_date(cache, tipo_modalidade="D")
    if pd.isna(anchor_date):
        return pd.DataFrame(columns=list(FACT_TO_DISPLAY_RENAME.values())), {
            "rows_returned": 0,
            "anchor_date": None,
            "window_start": None,
            "calendar_points": 0,
            "selected_institutions": len(selected_keys),
        }

    if window_end is not None:
        anchor_date = min(anchor_date, pd.Timestamp(window_end).normalize())
    window_start = (
        pd.Timestamp(window_start).normalize()
        if window_start is not None
        else anchor_date - pd.DateOffset(months=int(lookback_months))
    )
    if window_start > anchor_date:
        raise ValueError("O início da série diária deve ser anterior ou igual ao fim.")
    df_datas = load_taxas_juros_historico_dimension(cache, name="datas")
    df_datas = df_datas.copy()
    if "tipo_modalidade" in df_datas.columns:
        df_datas = df_datas[df_datas["tipo_modalidade"].astype(str) == "D"]
    if "fim_periodo" in df_datas.columns:
        df_datas["fim_periodo"] = pd.to_datetime(df_datas["fim_periodo"], errors="coerce")
    if "inicio_periodo" in df_datas.columns:
        df_datas["inicio_periodo"] = pd.to_datetime(df_datas["inicio_periodo"], errors="coerce")
    df_datas = (
        df_datas[
            (df_datas["fim_periodo"] >= window_start)
            & (df_datas["fim_periodo"] <= anchor_date)
        ][["inicio_periodo", "fim_periodo"]]
        .dropna()
        .drop_duplicates()
        .sort_values(["fim_periodo", "inicio_periodo"])
        .reset_index(drop=True)
    )
    if df_datas.empty:
        return pd.DataFrame(columns=list(FACT_TO_DISPLAY_RENAME.values())), {
            "rows_returned": 0,
            "anchor_date": str(anchor_date.date()),
            "window_start": str(window_start.date()),
            "calendar_points": 0,
            "selected_institutions": len(selected_keys),
        }

    df_fact = load_taxas_juros_historico_slice(
        cache,
        codigo_segmento=str(codigo_segmento),
        codigo_modalidade=str(codigo_modalidade),
        institution_keys=selected_keys,
        fim_periodo_min=str(window_start.date()),
        fim_periodo_max=str(anchor_date.date()),
    )

    label_map = {str(key): str(value) for key, value in (institution_label_by_key or {}).items()}
    observed_lookup: Dict[str, str] = {}
    if not df_fact.empty and {"institution_key", "instituicao_nome_observado"}.issubset(df_fact.columns):
        observed_lookup = (
            df_fact[["institution_key", "instituicao_nome_observado"]]
            .dropna()
            .drop_duplicates(subset=["institution_key"], keep="last")
            .set_index("institution_key")["instituicao_nome_observado"]
            .astype(str)
            .to_dict()
        )

    date_grid = df_datas.reset_index(drop=True).reset_index().rename(columns={"index": "_date_idx"})
    institution_grid = pd.DataFrame({"institution_key": selected_keys})
    institution_grid["_join_key"] = 1
    date_grid["_join_key"] = 1
    base_grid = (
        institution_grid
        .merge(date_grid, on="_join_key", how="inner")
        .drop(columns=["_join_key", "_date_idx"])
    )

    if df_fact.empty:
        merged = base_grid.copy()
    else:
        merged = base_grid.merge(
            df_fact,
            on=["institution_key", "inicio_periodo", "fim_periodo"],
            how="left",
            suffixes=("", "_fact"),
        )

    merged["codigo_segmento"] = str(codigo_segmento)
    merged["codigo_modalidade"] = str(codigo_modalidade)
    merged["institution_key"] = merged["institution_key"].astype("string")

    observed_series = (
        merged["instituicao_nome_observado"]
        if "instituicao_nome_observado" in merged.columns
        else pd.Series(pd.NA, index=merged.index, dtype="string")
    )
    merged["instituicao_nome_observado"] = (
        merged["institution_key"].astype(str).map(label_map)
        .fillna(observed_series)
        .fillna(merged["institution_key"].astype(str).map(observed_lookup))
        .fillna(merged["institution_key"].astype(str))
        .astype("string")
    )

    for col in ("segmento", "modalidade"):
        if col in merged.columns:
            non_null = merged[col].dropna()
            if not non_null.empty:
                merged[col] = merged[col].fillna(non_null.iloc[0])

    display = build_taxas_juros_display_frame(merged)
    if not display.empty and "Fim Período" in display.columns:
        display = (
            display.sort_values(["Instituição Financeira", "Fim Período"], kind="stable")
            .reset_index(drop=True)
        )

    return display, {
        "rows_returned": int(len(display)),
        "anchor_date": str(anchor_date.date()),
        "window_start": str(window_start.date()),
        "calendar_points": int(len(df_datas)),
        "selected_institutions": int(len(selected_keys)),
    }


# ---------------------------------------------------------------------------
# Janelas recentes
#
# O histórico consolidado (dados.parquet, ~2,8 mi de linhas) é refeito pelo
# "Atualizar Base" e publicado de tempos em tempos. Entre uma publicação e
# outra, o BC continua soltando uma janela por dia útil. As funções abaixo
# trazem só as janelas posteriores à última do histórico, numa consulta por
# intervalo (poucas páginas para todos os produtos), e as gravam ao lado do
# histórico. Os leitores somam as duas partes. Se o histórico consolidado
# passar a cobrir alguma dessas janelas, o complemento é ignorado.
# ---------------------------------------------------------------------------

RECENTES_SUBDIR = "recentes"
RECENTES_MAX_JANELAS = 260  # cerca de um ano; acima disso, refaça o histórico pelo Atualizar Base
RECENTES_PAGE_SIZE = 10_000
RECENTES_MAX_PAGES = 40


def _recentes_dir(cache: "TaxasJurosHistoricoCache") -> Path:
    snapshot = getattr(cache, "_official_snapshot", None)
    if snapshot and getattr(snapshot, "manifest", {}).get("metadata", {}).get("public"):
        # No site, a janela recente faz parte do pacote publicado. Ignorar sobras de outra versão.
        return snapshot.root / "sem_complemento_local"
    # O snapshot oficial é somente leitura: o complemento fica na pasta local do app.
    if getattr(cache, "_official_snapshot", None) is not None:
        return Path(__file__).resolve().parents[2] / "data" / "cache" / "taxas_juros_historico_recentes"
    return cache.cache_dir / RECENTES_SUBDIR


def _arquivos_recentes(cache: "TaxasJurosHistoricoCache") -> Tuple[Path, Path]:
    pasta = _recentes_dir(cache)
    return pasta / "dados.parquet", pasta / "datas.parquet"


def _fim_historico_consolidado(df_datas: pd.DataFrame) -> pd.Timestamp:
    if df_datas is None or df_datas.empty or "inicio_periodo" not in df_datas.columns:
        return pd.NaT
    datas = df_datas
    if "tipo_modalidade" in datas.columns:
        datas = datas[datas["tipo_modalidade"].astype(str) == "D"]
    return pd.to_datetime(datas["inicio_periodo"], errors="coerce").max()


def _datas_recentes_validas(cache: "TaxasJurosHistoricoCache", df_datas_consolidado: pd.DataFrame) -> pd.DataFrame:
    """Calendário das janelas recentes, só se todas forem posteriores ao histórico."""
    dados, datas = _arquivos_recentes(cache)
    if not dados.exists() or not datas.exists():
        return pd.DataFrame()
    try:
        recentes = pd.read_parquet(datas)
    except Exception as exc:
        logger.warning("[CACHE:TAXAS_JUROS_HISTORICO] Janelas recentes ilegíveis: %s", exc)
        return pd.DataFrame()
    if recentes.empty:
        return recentes
    fim_consolidado = _fim_historico_consolidado(df_datas_consolidado)
    inicio_recentes = pd.to_datetime(recentes["inicio_periodo"], errors="coerce").min()
    if pd.notna(fim_consolidado) and not inicio_recentes > fim_consolidado:
        return pd.DataFrame()
    return recentes


def _fontes_parquet(cache: "TaxasJurosHistoricoCache") -> List[str]:
    fontes = [str(cache.arquivo_dados)]
    if not hasattr(cache, "dimension_paths"):
        return fontes
    path_datas = cache.dimension_paths().get("datas")
    if path_datas is None or not path_datas.exists():
        return fontes
    try:
        consolidado = pd.read_parquet(path_datas)
    except Exception:
        return fontes
    if not _datas_recentes_validas(cache, consolidado).empty:
        fontes.append(str(_arquivos_recentes(cache)[0]))
    return fontes


def _dataset_taxas(cache: "TaxasJurosHistoricoCache"):
    import pyarrow.dataset as ds

    principal = ds.dataset(cache.arquivo_dados, format="parquet")
    fontes = _fontes_parquet(cache)
    if len(fontes) == 1:
        return principal
    return ds.dataset(fontes, format="parquet", schema=principal.schema)


def versao_taxas_juros_recentes(cache: "TaxasJurosHistoricoCache") -> str:
    """Muda quando as janelas recentes são regravadas; serve de chave para o cache da UI."""
    dados, _ = _arquivos_recentes(cache)
    try:
        return str(dados.stat().st_mtime_ns)
    except OSError:
        return ""


def fetch_taxas_juros_historico_intervalo(
    inicio_periodo_min: str,
    *,
    session: Optional[requests.Session] = None,
    timeout: int = 60,
    page_size: int = RECENTES_PAGE_SIZE,
    max_pages: int = RECENTES_MAX_PAGES,
) -> pd.DataFrame:
    """Todas as linhas com InicioPeriodo >= data, de todos os produtos, em páginas."""
    frames: List[pd.DataFrame] = []
    for page in range(max_pages):
        params = {
            "$format": "json",
            "$top": int(page_size),
            "$skip": int(page * page_size),
            "$select": ",".join(WINDOW_SELECT_FIELDS),
            "$orderby": "InicioPeriodo asc,codigoSegmento asc,codigoModalidade asc,Posicao asc,cnpj8 asc",
            "$filter": f"InicioPeriodo ge '{_escape_odata_literal(inicio_periodo_min)}'",
        }
        payload = _request_json(_build_odata_url(CONSULTA_UNIFICADA_URL, params), session=session, timeout=timeout)
        rows = payload.get("value") or []
        if rows:
            frames.append(pd.DataFrame.from_records(rows))
        if len(rows) < page_size:
            break
    else:
        raise RuntimeError("A consulta de janelas recentes passou do limite de páginas.")
    if not frames:
        return pd.DataFrame(columns=WINDOW_SELECT_FIELDS)
    return pd.concat(frames, ignore_index=True)


def ultima_janela_taxas_juros_bc(*, timeout: int | Tuple[int, int] = 10) -> pd.Timestamp:
    """Fim da janela diária mais recente publicada pelo BC (uma consulta leve, uma tentativa)."""
    datas = fetch_taxas_juros_datas_disponiveis(timeout=timeout, max_attempts=1)
    if datas.empty:
        return pd.NaT
    return pd.to_datetime(datas["fim_periodo"], errors="coerce").max()


def atualizar_taxas_juros_recentes(
    cache: "TaxasJurosHistoricoCache",
    *,
    timeout: int = 60,
) -> Dict[str, Any]:
    """Busca no BC as janelas posteriores ao histórico consolidado e grava o complemento.

    Cada janela passa pela mesma validação da carga completa (fim oficial pelo
    ConsultaDatas, pares segmento/produto pelo ParametrosConsulta, sem
    duplicidade). Grava-se a sequência contínua de janelas válidas; a primeira
    janela que falhar interrompe a sequência, para não deixar buraco na série.
    """
    import pyarrow as pa
    import pyarrow.parquet as pq

    snapshot = getattr(cache, "_official_snapshot", None)
    if snapshot and getattr(snapshot, "manifest", {}).get("metadata", {}).get("public"):
        from .official_store import OfficialReadOnlyError
        raise OfficialReadOnlyError("Atualize as taxas pelo painel de atualização da base pública.")
    path_datas = cache.dimension_paths().get("datas")
    if not cache.arquivo_dados.exists() or path_datas is None or not path_datas.exists():
        raise RuntimeError("O histórico consolidado de taxas ainda não está disponível.")
    consolidado = pd.read_parquet(path_datas)
    fim_consolidado = _fim_historico_consolidado(consolidado)
    if pd.isna(fim_consolidado):
        raise RuntimeError("O histórico consolidado de taxas não tem calendário diário.")

    with requests.Session() as session:
        df_datas_bc = fetch_taxas_juros_datas_disponiveis(session=session, timeout=timeout)
        df_parametros = fetch_taxas_juros_parametros_consulta(tipo_modalidade="D", session=session, timeout=timeout)
        novas = df_datas_bc[df_datas_bc["inicio_periodo"] > fim_consolidado].sort_values("inicio_periodo")
        if novas.empty:
            return {"janelas": 0, "linhas": 0, "ate": None, "falhas": []}
        if len(novas) > RECENTES_MAX_JANELAS:
            raise RuntimeError(
                f"O histórico está {len(novas)} janelas atrás do BC; refaça a base pelo Atualizar Base."
            )
        primeira = str(novas["inicio_periodo"].iloc[0].date())
        bruto = fetch_taxas_juros_historico_intervalo(primeira, session=session, timeout=timeout)

    run_id = "recentes-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    normalizado = normalize_taxas_juros_historico_frame(bruto, run_id=run_id, tipo_modalidade="D")
    janelas: List[pd.DataFrame] = []
    falhas: List[Dict[str, str]] = []
    for inicio in novas["inicio_periodo"]:
        rotulo = str(pd.Timestamp(inicio).date())
        recorte = normalizado[normalizado["inicio_periodo"] == pd.Timestamp(inicio)]
        try:
            janelas.append(prepare_taxas_juros_historico_daily_window(
                recorte,
                inicio_periodo_esperado=rotulo,
                df_datas=df_datas_bc,
                df_parametros_diarios=df_parametros,
            ))
        except Exception as exc:
            falhas.append({"inicio_periodo": rotulo, "erro": str(exc)})
            break
    if not janelas:
        raise RuntimeError("Nenhuma janela nova passou na validação: " + (falhas[0]["erro"] if falhas else "resposta vazia"))

    fatos = pd.concat(janelas, ignore_index=True).sort_values(FACT_SORT_COLUMNS, kind="stable")
    inicios = fatos["inicio_periodo"].drop_duplicates()
    calendario = novas[novas["inicio_periodo"].isin(inicios)][list(consolidado.columns)].reset_index(drop=True)

    esquema = pq.read_schema(cache.arquivo_dados)
    tabela = pa.Table.from_pandas(fatos.reindex(columns=esquema.names), preserve_index=False)
    tabela = tabela.cast(esquema.remove_metadata())
    dados, datas = _arquivos_recentes(cache)
    dados.parent.mkdir(parents=True, exist_ok=True)
    # Grava em temporários e troca de uma vez: um leitor nunca vê arquivo pela metade.
    # Dados antes do calendário: quem ler no meio da troca vê o calendário antigo, que segue válido.
    sufixo = f".{uuid4().hex}.tmp"
    tmp_dados = dados.with_name(dados.name + sufixo)
    tmp_datas = datas.with_name(datas.name + sufixo)
    try:
        pq.write_table(tabela, tmp_dados)
        calendario.to_parquet(tmp_datas, index=False)
        tmp_dados.replace(dados)
        tmp_datas.replace(datas)
    finally:
        for tmp in (tmp_dados, tmp_datas):
            tmp.unlink(missing_ok=True)
    return {
        "janelas": int(len(calendario)),
        "linhas": int(len(fatos)),
        "ate": pd.to_datetime(calendario["fim_periodo"]).max(),
        "falhas": falhas,
    }


class TaxasJurosHistoricoCache(BaseCache):
    """Cache histórico batch para taxas de juros do BCB."""

    def __init__(self, base_dir: Path):
        super().__init__(TAXAS_JUROS_HISTORICO_CONFIG, base_dir)
        release_config = get_release_config()
        self.release_repo = release_config.repo
        self.release_tag = release_config.tag
        self.release_base_url = release_config.release_base_url
        self.github_release_parquet_url = f"{self.release_base_url}/{self.config.nome}_dados.parquet"
        self.github_release_metadata_url = f"{self.release_base_url}/{self.config.nome}_metadata.json"
        self.github_release_dim_parametros_url = f"{self.release_base_url}/{self.config.nome}_dim_parametros.parquet"
        self.github_release_dim_datas_url = f"{self.release_base_url}/{self.config.nome}_dim_datas.parquet"
        self.github_release_dim_instituicoes_url = f"{self.release_base_url}/{self.config.nome}_dim_instituicoes.parquet"
        self.github_release_manifest_url = f"{self.release_base_url}/{self.config.nome}_manifest.json"

    @property
    def staging_dir(self) -> Path:
        return self.cache_dir / "staging"

    @property
    def window_dir(self) -> Path:
        return self.staging_dir / "windows"

    @property
    def annual_dir(self) -> Path:
        return self.staging_dir / "annual"

    @property
    def checkpoint_path(self) -> Path:
        return self.staging_dir / "checkpoint.json"

    @property
    def manifest_path(self) -> Path:
        return self._official_path(self.cache_dir / "historico_manifest.json")

    def dimension_paths(self) -> Dict[str, Path]:
        paths = {
            "parametros": self.cache_dir / "dim_parametros.parquet",
            "datas": self.cache_dir / "dim_datas.parquet",
            "instituicoes": self.cache_dir / "dim_instituicoes.parquet",
        }
        return {key: self._official_path(path) for key, path in paths.items()}

    def _runtime_paths(self) -> List[Path]:
        return [*super()._runtime_paths(), *self.dimension_paths().values(), self.manifest_path]

    def extra_release_assets(self) -> List[Tuple[Path, str]]:
        extras: List[Tuple[Path, str]] = []
        dim_paths = self.dimension_paths()
        asset_names = {
            "parametros": f"{self.config.nome}_dim_parametros.parquet",
            "datas": f"{self.config.nome}_dim_datas.parquet",
            "instituicoes": f"{self.config.nome}_dim_instituicoes.parquet",
        }
        for key, path in dim_paths.items():
            if path.exists():
                extras.append((path, asset_names[key]))
        if self.manifest_path.exists():
            extras.append((self.manifest_path, f"{self.config.nome}_manifest.json"))
        return extras

    def _garantir_estrutura(self) -> None:
        self._garantir_diretorio()
        self.staging_dir.mkdir(parents=True, exist_ok=True)
        self.window_dir.mkdir(parents=True, exist_ok=True)
        self.annual_dir.mkdir(parents=True, exist_ok=True)

    def _log_local(self, nivel: str, mensagem: str, callback: Optional[Callable[[str], None]] = None) -> None:
        if callback:
            callback(mensagem)
        self._log(nivel, mensagem)

    def _save_json(self, path: Path, payload: Dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._write_json_atomic(path, payload)

    def _seed_windows_from_current(self) -> None:
        """Recupera staging a partir do histórico legível, preservando o recorte externo."""
        if not self.arquivo_dados.exists():
            return
        import pyarrow.parquet as pq
        existing = set(self._list_window_dates())
        fragments: Dict[str, List[Path]] = {}
        with tempfile.TemporaryDirectory(prefix="seed-windows-", dir=self.staging_dir) as directory:
            root = Path(directory)
            for index, batch in enumerate(pq.ParquetFile(self.arquivo_dados).iter_batches(batch_size=50_000)):
                data = batch.to_pandas()
                for window, group in data.groupby("inicio_periodo", observed=True):
                    key = pd.Timestamp(window).strftime("%Y-%m-%d")
                    if key in existing:
                        continue
                    fragment = root / f"{key}-{index}.parquet"
                    group.to_parquet(fragment, index=False)
                    fragments.setdefault(key, []).append(fragment)
            for key, files in fragments.items():
                self._write_window_file(key, pd.concat([pd.read_parquet(path) for path in files], ignore_index=True))

    def _window_path(self, inicio_periodo: str) -> Path:
        ano = str(inicio_periodo)[:4]
        return self.window_dir / ano / f"{inicio_periodo}.parquet"

    def _list_window_dates(self) -> List[str]:
        if not self.window_dir.exists():
            return []
        dates: List[str] = []
        for path in self.window_dir.glob("*/*.parquet"):
            dates.append(path.stem)
        return sorted(set(dates))

    def _write_window_file(self, inicio_periodo: str, df: pd.DataFrame) -> None:
        path = self._window_path(inicio_periodo)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = path.with_suffix(".parquet.tmp")
        df.to_parquet(tmp_path, index=False)
        tmp_path.replace(path)

    def _get_materialized_daily_calendar(
        self,
        df_datas_disponiveis: pd.DataFrame,
    ) -> Tuple[List[str], pd.DataFrame]:
        """Alinha o calendário publicado a todas as janelas presentes no staging."""
        staged_windows = self._list_window_dates()
        if not staged_windows:
            raise RuntimeError("Nenhuma janela disponível no staging para consolidação")

        required_columns = {"inicio_periodo", "fim_periodo"}
        missing_columns = sorted(required_columns.difference(df_datas_disponiveis.columns))
        if missing_columns:
            raise ValueError(
                "ConsultaDatas sem coluna(s) obrigatória(s): " + ", ".join(missing_columns)
            )

        calendar = df_datas_disponiveis.copy()
        if "tipo_modalidade" in calendar.columns:
            calendar = calendar[
                calendar["tipo_modalidade"].astype("string").str.strip().str.upper() == "D"
            ]
        calendar["inicio_periodo"] = pd.to_datetime(calendar["inicio_periodo"], errors="coerce")
        calendar["fim_periodo"] = pd.to_datetime(calendar["fim_periodo"], errors="coerce")
        calendar = calendar.dropna(subset=["inicio_periodo", "fim_periodo"])
        calendar["_inicio_key"] = calendar["inicio_periodo"].dt.strftime("%Y-%m-%d")

        conflicting_ends = (
            calendar.groupby("_inicio_key", observed=False)["fim_periodo"].nunique().loc[lambda values: values > 1]
        )
        if not conflicting_ends.empty:
            raise ValueError(
                "ConsultaDatas(D) retornou fins conflitantes para: "
                + ", ".join(conflicting_ends.index.astype(str))
            )

        calendar = (
            calendar.sort_values(["inicio_periodo", "fim_periodo"], kind="stable")
            .drop_duplicates(subset=["_inicio_key"], keep="last")
        )
        official_windows = set(calendar["_inicio_key"].astype(str))
        unknown_staged_windows = sorted(set(staged_windows).difference(official_windows))
        if unknown_staged_windows:
            raise ValueError(
                "Staging contém janela(s) ausente(s) em ConsultaDatas(D): "
                + ", ".join(unknown_staged_windows)
            )

        materialized_calendar = (
            calendar[calendar["_inicio_key"].isin(staged_windows)]
            .drop(columns=["_inicio_key"])
            .sort_values("inicio_periodo", kind="stable")
            .reset_index(drop=True)
        )
        materialized_windows = materialized_calendar["inicio_periodo"].dt.strftime("%Y-%m-%d").tolist()
        if materialized_windows != staged_windows:
            raise RuntimeError("Calendário oficial e janelas do staging ficaram desalinhados")
        return materialized_windows, materialized_calendar

    def _reconcile_staged_daily_windows(
        self,
        *,
        target_windows: Sequence[str],
        df_parametros: pd.DataFrame,
        df_datas: pd.DataFrame,
    ) -> Dict[str, Any]:
        """Sanitiza staging legado antes de compor os artefatos publicados."""
        discarded_rows = 0
        reconciled_windows: List[str] = []

        for inicio_periodo in target_windows:
            window_path = self._window_path(inicio_periodo)
            if not window_path.exists():
                raise RuntimeError(f"Janela alvo ausente no staging: {inicio_periodo}")

            staged_df = pd.read_parquet(window_path)
            prepared_df = prepare_taxas_juros_historico_daily_window(
                staged_df,
                inicio_periodo_esperado=inicio_periodo,
                df_datas=df_datas,
                df_parametros_diarios=df_parametros,
            )
            removed_rows = int(len(staged_df) - len(prepared_df))
            if removed_rows <= 0:
                continue

            self._write_window_file(inicio_periodo, prepared_df)
            discarded_rows += removed_rows
            reconciled_windows.append(inicio_periodo)

        return {
            "discarded_other_periodicity_rows": discarded_rows,
            "reconciled_windows": reconciled_windows,
        }

    def _build_annual_slice(self, year: str) -> Tuple[Optional[Path], int]:
        year_dir = self.window_dir / str(year)
        window_files = sorted(year_dir.glob("*.parquet"))
        if not window_files:
            return None, 0

        frames = [pd.read_parquet(path) for path in window_files]
        year_df = pd.concat(frames, ignore_index=True)
        if FACT_SORT_COLUMNS:
            year_df = year_df.sort_values(FACT_SORT_COLUMNS, kind="stable")
        year_df = year_df.drop_duplicates(
            subset=["inicio_periodo", "codigo_segmento", "codigo_modalidade", "institution_key"],
            keep="last",
        ).reset_index(drop=True)

        annual_path = self.annual_dir / f"{year}.parquet"
        tmp_path = annual_path.with_suffix(".parquet.tmp")
        year_df.to_parquet(tmp_path, index=False)
        tmp_path.replace(annual_path)
        return annual_path, int(len(year_df))

    def _build_instituicoes_dimension(self, annual_paths: Sequence[Path]) -> pd.DataFrame:
        state: Dict[str, Dict[str, Any]] = {}

        for path in annual_paths:
            if not path.exists():
                continue
            cols = [
                "institution_key",
                "institution_key_quality",
                "cnpj8_raw",
                "instituicao_nome_observado",
                "inicio_periodo",
            ]
            df = pd.read_parquet(path, columns=cols)
            if df.empty:
                continue
            df = df.sort_values(["institution_key", "inicio_periodo"], kind="stable")

            for row in df.itertuples(index=False):
                key = str(row.institution_key)
                current = state.setdefault(
                    key,
                    {
                        "institution_key": key,
                        "institution_key_quality": str(row.institution_key_quality or ""),
                        "cnpj8_raw": str(row.cnpj8_raw or ""),
                        "primeira_aparicao": row.inicio_periodo,
                        "ultima_aparicao": row.inicio_periodo,
                        "nome_atual": str(row.instituicao_nome_observado or ""),
                        "observed_names": set(),
                    },
                )
                current["primeira_aparicao"] = min(current["primeira_aparicao"], row.inicio_periodo)
                current["ultima_aparicao"] = max(current["ultima_aparicao"], row.inicio_periodo)
                nome = str(row.instituicao_nome_observado or "").strip()
                if nome:
                    current["observed_names"].add(nome)
                    if row.inicio_periodo >= current["ultima_aparicao"]:
                        current["nome_atual"] = nome
                if not current["cnpj8_raw"] and str(row.cnpj8_raw or "").strip():
                    current["cnpj8_raw"] = str(row.cnpj8_raw or "").strip()

        if not state:
            return pd.DataFrame(
                columns=[
                    "institution_key",
                    "institution_key_quality",
                    "cnpj8_raw",
                    "nome_atual",
                    "primeira_aparicao",
                    "ultima_aparicao",
                    "observed_names_count",
                    "observed_names",
                ]
            )

        rows = []
        for payload in state.values():
            observed_names = sorted(payload.pop("observed_names"))
            rows.append(
                {
                    **payload,
                    "observed_names_count": len(observed_names),
                    "observed_names": " | ".join(observed_names),
                }
            )

        df = pd.DataFrame(rows).sort_values("nome_atual").reset_index(drop=True)
        return df

    def _write_dimensions(
        self,
        *,
        df_parametros: pd.DataFrame,
        df_datas: pd.DataFrame,
        df_instituicoes: pd.DataFrame,
    ) -> Dict[Path, Path]:
        dim_paths = self.dimension_paths()
        candidates = {}
        for key, data in (("parametros", df_parametros), ("datas", df_datas), ("instituicoes", df_instituicoes)):
            candidate = dim_paths[key].with_suffix(".parquet.tmp")
            data.to_parquet(candidate, index=False)
            candidates[dim_paths[key]] = candidate
        return candidates

    def _write_final_dataset(self, annual_paths: Sequence[Path]) -> int:
        tmp_path = self.cache_dir / "dados.parquet.tmp"
        if tmp_path.exists():
            tmp_path.unlink()

        total_rows = 0
        try:
            import pyarrow.parquet as pq

            writer = None
            for path in annual_paths:
                if not path.exists():
                    continue
                table = pq.read_table(path)
                if writer is None:
                    writer = pq.ParquetWriter(
                        str(tmp_path),
                        table.schema,
                        compression="snappy",
                    )
                writer.write_table(table, row_group_size=50_000)
                total_rows += table.num_rows
            if writer is None:
                raise RuntimeError("Nenhum slice anual disponível para compor o dataset final")
            writer.close()
        except ImportError:
            frames = [pd.read_parquet(path) for path in annual_paths if path.exists()]
            if not frames:
                raise RuntimeError("Nenhum slice anual disponível para compor o dataset final")
            final_df = pd.concat(frames, ignore_index=True)
            total_rows = int(len(final_df))
            final_df.to_parquet(tmp_path, index=False)

        return total_rows

    def _build_metadata(
        self,
        *,
        total_rows: int,
        target_windows: Sequence[str],
        processed_windows: Sequence[str],
        df_parametros: pd.DataFrame,
        finalized_at: str,
        reconciliation_stats: Dict[str, Any],
    ) -> Dict[str, Any]:
        return {
            "timestamp_salvamento": finalized_at,
            "fonte": "api_bcb_consulta_unificada",
            "total_registros": int(total_rows),
            "total_periodos": len(processed_windows),
            "periodos": [str(item) for item in processed_windows],
            "total_periodos_alvo": len(target_windows),
            "periodo_inicial": processed_windows[0] if processed_windows else None,
            "periodo_final": processed_windows[-1] if processed_windows else None,
            "anos_materializados": sorted({str(item)[:4] for item in processed_windows}),
            "total_modalidades_diarias": int(
                len(
                    df_parametros[
                        df_parametros["tipo_modalidade"].astype(str) == "D"
                    ][["codigo_segmento", "codigo_modalidade"]].drop_duplicates()
                )
            ),
            "discarded_other_periodicity_rows": int(
                reconciliation_stats.get("discarded_other_periodicity_rows", 0)
            ),
            "reconciled_windows": list(reconciliation_stats.get("reconciled_windows", [])),
            "schema_version": 1,
        }

    def _write_artifacts(
        self,
        *,
        target_windows: Sequence[str],
        df_parametros: pd.DataFrame,
        df_datas: pd.DataFrame,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        reconciliation_stats = self._reconcile_staged_daily_windows(
            target_windows=target_windows,
            df_parametros=df_parametros,
            df_datas=df_datas,
        )
        discarded_rows = int(reconciliation_stats["discarded_other_periodicity_rows"])
        reconciled_windows = list(reconciliation_stats["reconciled_windows"])
        if reconciled_windows:
            self._log_local(
                "info",
                (
                    f"Reconciliação diária descartou {discarded_rows} linha(s) de outra periodicidade "
                    f"em {len(reconciled_windows)} janela(s)."
                ),
                log_callback,
            )

        self._log_local("info", "Consolidando slices anuais...", log_callback)
        annual_paths: List[Path] = []
        annual_rows: Dict[str, int] = {}
        for year in sorted({str(item)[:4] for item in target_windows}):
            annual_path, rows = self._build_annual_slice(year)
            if annual_path is not None:
                annual_paths.append(annual_path)
                annual_rows[year] = rows

        total_rows = self._write_final_dataset(annual_paths)
        self._log_local("info", "Construindo dimensões auxiliares...", log_callback)
        df_instituicoes = self._build_instituicoes_dimension(annual_paths)
        candidates = self._write_dimensions(
            df_parametros=df_parametros.reset_index(drop=True),
            df_datas=df_datas.reset_index(drop=True),
            df_instituicoes=df_instituicoes.reset_index(drop=True),
        )

        finalized_at = datetime.now().isoformat()
        metadata = self._build_metadata(
            total_rows=total_rows,
            target_windows=target_windows,
            processed_windows=self._list_window_dates(),
            df_parametros=df_parametros,
            finalized_at=finalized_at,
            reconciliation_stats=reconciliation_stats,
        )
        manifest_candidate = self.manifest_path.with_suffix(".json.tmp")
        self._save_json(
            manifest_candidate,
            {
                "finalized_at": finalized_at,
                "total_rows": total_rows,
                "annual_rows": annual_rows,
                "target_windows": len(target_windows),
                "processed_windows": len(self._list_window_dates()),
                "discarded_other_periodicity_rows": discarded_rows,
                "reconciled_windows": reconciled_windows,
            },
        )
        candidates[self.manifest_path] = manifest_candidate
        saved = self.salvar_arquivo_local(self.cache_dir / "dados.parquet.tmp", metadata, candidates)
        if not saved.sucesso:
            raise RuntimeError(saved.mensagem)
        for candidate in [self.cache_dir / "dados.parquet.tmp", *candidates.values()]:
            candidate.unlink(missing_ok=True)
        return saved.metadata

    def _write_materialized_artifacts(
        self,
        *,
        df_parametros: pd.DataFrame,
        df_datas_disponiveis: pd.DataFrame,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        """Publica todo o staging válido, independentemente do recorte reprocessado."""
        materialized_windows, materialized_calendar = self._get_materialized_daily_calendar(
            df_datas_disponiveis
        )
        return self._write_artifacts(
            target_windows=materialized_windows,
            df_parametros=df_parametros,
            df_datas=materialized_calendar,
            log_callback=log_callback,
        )

    @locked_cache_update
    def materialize_history(
        self,
        *,
        data_inicio: Optional[str] = None,
        data_fim: Optional[str] = None,
        overwrite: bool = False,
        max_windows_per_run: Optional[int] = None,
        reprocess_tail_windows: int = 20,
        timeout: int = REQUEST_TIMEOUT,
        progress_callback: Optional[Callable[[float, str], None]] = None,
        log_callback: Optional[Callable[[str], None]] = None,
    ) -> CacheResult:
        self._garantir_estrutura()
        self._seed_windows_from_current()

        with requests.Session() as session:
            df_datas_disponiveis = fetch_taxas_juros_datas_disponiveis(session=session)
            df_parametros = fetch_taxas_juros_parametros_consulta(tipo_modalidade="D", session=session)

            df_datas = df_datas_disponiveis.copy()
            if data_inicio:
                df_datas = df_datas[df_datas["inicio_periodo"] >= pd.Timestamp(data_inicio)]
            if data_fim:
                df_datas = df_datas[df_datas["inicio_periodo"] <= pd.Timestamp(data_fim)]
            df_datas = df_datas.sort_values("inicio_periodo").reset_index(drop=True)

            target_windows = df_datas["inicio_periodo"].dt.strftime("%Y-%m-%d").tolist()
            if not target_windows:
                return CacheResult(
                    sucesso=False,
                    mensagem="Nenhuma janela disponível para o intervalo selecionado.",
                    fonte="nenhum",
                )

            existing_windows = set(self._list_window_dates())
            missing_windows = [item for item in target_windows if item not in existing_windows]
            tail_window_count = max(int(reprocess_tail_windows), 0)
            tail_windows = target_windows[-tail_window_count:] if existing_windows and tail_window_count else []
            windows_to_process = []
            seen = set()
            for item in (target_windows if overwrite else missing_windows + tail_windows):
                if item not in seen:
                    seen.add(item)
                    windows_to_process.append(item)

            previous_checkpoint = json.loads(self.checkpoint_path.read_text()) if self.checkpoint_path.exists() else {}
            resume = (
                not previous_checkpoint.get("finalized", False)
                and previous_checkpoint.get("target_windows") == target_windows
                and previous_checkpoint.get("overwrite") == overwrite
                and previous_checkpoint.get("reprocess_tail_windows") == int(reprocess_tail_windows)
            )
            completed_before = set(previous_checkpoint.get("completed_windows", [])) if resume else set()
            required_windows = previous_checkpoint.get("required_windows", windows_to_process) if resume else windows_to_process
            windows_to_process = [item for item in required_windows if item not in completed_before]
            if max_windows_per_run is not None:
                windows_to_process = windows_to_process[: max(int(max_windows_per_run), 0)]

            run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
            checkpoint = {
                "run_id": run_id,
                "target_windows_total": len(target_windows),
                "target_windows": target_windows,
                "required_windows": required_windows,
                "requested_windows_this_run": len(windows_to_process),
                "data_inicio": data_inicio,
                "data_fim": data_fim,
                "overwrite": overwrite,
                "reprocess_tail_windows": int(reprocess_tail_windows),
                "started_at": datetime.now().isoformat(),
                "completed_windows": [item for item in target_windows if item in completed_before],
                "failed_windows": [],
            }
            self._save_json(self.checkpoint_path, checkpoint)

            if not windows_to_process:
                pending = set(required_windows).difference(completed_before) | set(target_windows).difference(existing_windows)
                if pending:
                    return CacheResult(True, "Nenhuma janela processada; há janelas pendentes em staging.",
                                       metadata={"remaining_windows": len(pending), "finalized": False}, fonte="cache_local")
                metadata = self._write_materialized_artifacts(
                    df_parametros=df_parametros,
                    df_datas_disponiveis=df_datas_disponiveis,
                    log_callback=log_callback,
                )
                checkpoint["finalized"] = True
                self._save_json(self.checkpoint_path, checkpoint)
                return CacheResult(
                    sucesso=True,
                    mensagem="Nenhuma janela nova pendente; artefatos consolidados novamente.",
                    metadata={**metadata, "remaining_windows": 0, "finalized": True},
                    fonte="cache_local",
                )

            failures: List[Dict[str, str]] = []
            completed_this_run = 0
            total_this_run = len(windows_to_process)
            for idx, inicio_periodo in enumerate(windows_to_process, start=1):
                if progress_callback:
                    progress_callback(
                        idx / max(total_this_run, 1),
                        f"Extraindo janela {inicio_periodo} ({idx}/{total_this_run})",
                    )
                self._log_local("info", f"Extraindo janela {inicio_periodo}...", log_callback)
                try:
                    raw_df = fetch_taxas_juros_historico_window(
                        inicio_periodo,
                        session=session,
                        timeout=timeout,
                    )
                    fact_df = normalize_taxas_juros_historico_frame(
                        raw_df,
                        run_id=run_id,
                        ingested_at=datetime.now(timezone.utc).isoformat(),
                        tipo_modalidade="D",
                    )
                    fact_df = prepare_taxas_juros_historico_daily_window(
                        fact_df,
                        inicio_periodo_esperado=inicio_periodo,
                        df_datas=df_datas,
                        df_parametros_diarios=df_parametros,
                    )
                    self._write_window_file(inicio_periodo, fact_df)
                    checkpoint["completed_windows"].append(inicio_periodo)
                    completed_this_run += 1
                    self._save_json(self.checkpoint_path, checkpoint)
                except Exception as exc:
                    failures.append({"inicio_periodo": inicio_periodo, "erro": str(exc)})
                    checkpoint["failed_windows"].append({"inicio_periodo": inicio_periodo, "erro": str(exc)})
                    self._save_json(self.checkpoint_path, checkpoint)
                    self._log_local("error", f"Falha na janela {inicio_periodo}: {exc}", log_callback)

            processed_after_run = set(self._list_window_dates())
            remaining_windows = sorted(
                set(target_windows).difference(processed_after_run)
                | set(required_windows).difference(checkpoint["completed_windows"])
            )

            if failures:
                return CacheResult(
                    sucesso=False,
                    mensagem=f"{len(failures)} janela(s) falharam; progresso salvo em staging.",
                    metadata={
                        "run_id": run_id,
                        "processed_this_run": completed_this_run,
                        "remaining_windows": len(remaining_windows),
                        "failures": failures,
                        "finalized": False,
                    },
                    fonte="nenhum",
                )

            if remaining_windows:
                return CacheResult(
                    sucesso=True,
                    mensagem=(
                        f"Chunk concluído: {completed_this_run} janela(s) processada(s), "
                        f"{len(remaining_windows)} pendente(s)."
                    ),
                    metadata={
                        "run_id": run_id,
                        "processed_this_run": completed_this_run,
                        "remaining_windows": len(remaining_windows),
                        "finalized": False,
                    },
                    fonte="api",
                )

            metadata = self._write_materialized_artifacts(
                df_parametros=df_parametros,
                df_datas_disponiveis=df_datas_disponiveis,
                log_callback=log_callback,
            )
            checkpoint["finished_at"] = datetime.now().isoformat()
            checkpoint["finalized"] = True
            self._save_json(self.checkpoint_path, checkpoint)

            return CacheResult(
                sucesso=True,
                mensagem=(
                    f"Histórico consolidado com sucesso: {metadata.get('total_registros', 0):,} linhas em "
                    f"{metadata.get('total_periodos', 0)} janelas."
                ),
                metadata={**metadata, "remaining_windows": 0, "finalized": True},
                fonte="api",
            )

    @locked_cache_update
    def bootstrap_local_assets(self, *, force: bool = False) -> CacheResult:
        if (
            not force
            and self.arquivo_dados.exists()
            and self.arquivo_metadata.exists()
            and all(path.exists() for path in self.dimension_paths().values())
        ):
            return CacheResult(
                sucesso=True,
                mensagem="Assets históricos já disponíveis localmente.",
                fonte="cache_local",
            )

        urls = {
            self.arquivo_dados_runtime: self.github_release_parquet_url,
            self.arquivo_metadata_runtime: self.github_release_metadata_url,
            self.dimension_paths()["parametros"]: self.github_release_dim_parametros_url,
            self.dimension_paths()["datas"]: self.github_release_dim_datas_url,
            self.dimension_paths()["instituicoes"]: self.github_release_dim_instituicoes_url,
            self.manifest_path: self.github_release_manifest_url,
        }

        return self.baixar_arquivos_local(urls)

    def baixar_remoto(self) -> CacheResult:
        """Baixa e valida o asset sem materializá-lo em pandas.

        ``dados`` fica intencionalmente como ``None``: ``carregar()`` faz a
        única leitura local necessária depois do download.
        """
        bootstrap = self.bootstrap_local_assets(force=True)
        if not bootstrap.sucesso:
            return bootstrap
        try:
            import pyarrow.parquet as pq

            total_registros = int(pq.ParquetFile(self.arquivo_dados).metadata.num_rows)
        except Exception as exc:
            return CacheResult(
                sucesso=False,
                mensagem=f"Asset histórico baixado, mas o parquet é inválido: {exc}",
                fonte="nenhum",
            )
        return CacheResult(
            sucesso=True,
            mensagem=f"Baixado histórico remoto: {total_registros} registros",
            metadata={"total_registros": total_registros},
            fonte="github_releases",
        )

    def carregar(self, forcar_remoto: bool = False) -> CacheResult:
        if not forcar_remoto:
            valido, _ = self.cache_valido()
            if valido:
                resultado = self.carregar_local()
                if resultado.sucesso:
                    return resultado

        resultado = self.baixar_remoto()
        if not resultado.sucesso:
            return resultado
        return self.carregar_local()

    @locked_cache_update
    def extrair_periodo(self, periodo: str, **kwargs) -> CacheResult:
        with requests.Session() as session:
            df_datas = fetch_taxas_juros_datas_disponiveis(session=session)
            df_parametros = fetch_taxas_juros_parametros_consulta(tipo_modalidade="D", session=session)
            raw_df = fetch_taxas_juros_historico_window(
                periodo,
                session=session,
                timeout=int(kwargs.get("timeout", REQUEST_TIMEOUT)),
            )
        normalized = normalize_taxas_juros_historico_frame(
            raw_df,
            run_id=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S"),
        )
        normalized = prepare_taxas_juros_historico_daily_window(
            normalized,
            inicio_periodo_esperado=periodo,
            df_datas=df_datas,
            df_parametros_diarios=df_parametros,
        )
        return CacheResult(
            sucesso=True,
            mensagem=f"Janela {periodo} extraída com {len(normalized)} linhas",
            dados=normalized,
            fonte="api",
        )

    def _validar_dados(self, dados: Any) -> Tuple[bool, str]:
        if dados is None:
            return False, "Dados são None"
        if not isinstance(dados, pd.DataFrame):
            return False, f"Esperado DataFrame, recebido {type(dados)}"
        if dados.empty:
            return False, "DataFrame vazio"
        for col in FACT_REQUIRED_COLUMNS:
            if col not in dados.columns:
                return False, f"Coluna obrigatória ausente: {col}"
        return True, "OK"

    @locked_cache_update
    def limpar_local(self) -> CacheResult:
        resultado = super().limpar_local()
        dim_paths = self.dimension_paths()
        extras_removidos: List[str] = []
        for path in [*dim_paths.values(), self.manifest_path]:
            if path.exists():
                path.unlink()
                extras_removidos.append(path.name)
        if self.staging_dir.exists():
            shutil.rmtree(self.staging_dir, ignore_errors=True)
            extras_removidos.append("staging/")
        if _recentes_dir(self).exists():
            shutil.rmtree(_recentes_dir(self), ignore_errors=True)
            extras_removidos.append("recentes/")
        if extras_removidos:
            return CacheResult(
                sucesso=True,
                mensagem=f"{resultado.mensagem}; extras removidos: {', '.join(extras_removidos)}",
                fonte="nenhum",
            )
        return resultado
