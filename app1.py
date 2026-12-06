import importlib
import math
import hashlib
import hmac
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable, Dict, Optional, List, Sequence, Mapping, Iterable
import streamlit as st
import pandas as pd
import os
import requests
import json
import threading
import plotly.express as px
import plotly.graph_objects as go
from pathlib import Path
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from typing import Tuple
import time
import html as _html_mod


# === PERFORMANCE TIMER ===
_perf_timers = {}


def _perf_start(label: str):
    """Inicia timer de performance para uma etapa."""
    _perf_timers[label] = time.perf_counter()

def _perf_end(label: str) -> float:
    """Finaliza timer e retorna tempo em segundos."""
    if label in _perf_timers:
        elapsed = time.perf_counter() - _perf_timers[label]
        del _perf_timers[label]
        return elapsed
    return 0.0

def _perf_log(label: str) -> str:
    """Finaliza timer e retorna mensagem formatada."""
    elapsed = _perf_end(label)
    return f"[PERF] {label}: {elapsed:.3f}s"


def _timer_reset_if_selection_changed(timer_key: str, selection_signature) -> None:
    """Reseta timer visual quando a seleção da aba muda."""
    state = st.session_state.get(timer_key)
    if not isinstance(state, dict) or state.get("signature") != selection_signature:
        st.session_state[timer_key] = {"signature": selection_signature, "elapsed": None}


def _timer_store_elapsed(timer_key: str, selection_signature, elapsed_seconds: float) -> None:
    """Armazena tempo medido para a seleção corrente."""
    st.session_state[timer_key] = {
        "signature": selection_signature,
        "elapsed": float(elapsed_seconds),
    }


def _modo_diagnostico() -> bool:
    """Informação operacional, como cronômetros e caches, fica fora da tela do usuário."""
    try:
        return bool(st.secrets.get("debug_mode", False))
    except Exception:
        return False


def _debug_liberado() -> bool:
    """Caches e cronômetro das telas só aparecem com ?debug=1 na URL ou com o modo diagnóstico."""
    if _modo_diagnostico():
        return True
    try:
        return str(st.query_params.get("debug", "")).strip().lower() in {"1", "true", "sim"}
    except Exception:
        return False


def _timer_render_caption(timer_key: str, container, label: str) -> None:
    """Renderiza cronômetro de carregamento para a aba, só com ?debug=1 ou o modo diagnóstico."""
    if not _debug_liberado():
        return
    state = st.session_state.get(timer_key, {})
    elapsed = state.get("elapsed")
    if elapsed is None:
        container.caption(f"⏱️ {label}: medindo carregamento desta seleção...")
        return
    container.caption(f"⏱️ {label}: {elapsed:.2f}s (seleção atual)")
importlib.invalidate_caches()

_EXPECTED_CACHE_RELEASE_TAG = "v1.1-cache"
_EXPECTED_SCR_RELEASE_TAG = "v1.2-scr-cache"
_PEERS_INDIVIDUAL_RELEASE_BASE_URL = (
    f"https://github.com/abalroar/tomaconta/releases/download/{_EXPECTED_CACHE_RELEASE_TAG}"
)
_CARTEIRA_4966_RELEASE_BASE_URL = (
    f"https://github.com/abalroar/tomaconta/releases/download/{_EXPECTED_CACHE_RELEASE_TAG}"
)
_CARTEIRA_4966_RELEASE_MANIFEST_URL = f"{_CARTEIRA_4966_RELEASE_BASE_URL}/manifest.json"
if str(os.getenv("TOMACONTA_RELEASE_TAG") or "").strip() in {"", "v1.0-cache"}:
    os.environ["TOMACONTA_RELEASE_TAG"] = _EXPECTED_CACHE_RELEASE_TAG

from utils.ifdata_cache.carteira_4966_quality import (
    CARTEIRA_4966_METRIC_COLUMNS,
    CARTEIRA_4966_MINIMUM_COVERAGE,
    CARTEIRA_4966_REQUIRED_PERIODS,
    validate_carteira_4966_quality,
)
from utils.formatting import (
    formatar_monetario_br_auto_reais,
    formatar_numero_br,
    formatar_delta_br,
    formatar_percentual_br,
)
from utils.analytical_status_excel import (
    write_analytical_status_sheet as _write_analytical_status_sheet_impl,
)
from utils.snapshot_delta import compute_delta
from utils.ui_help import (
    COSIF_BASE_HELP, COSIF_CALCULATION_HELP, PAYMENT_FREQUENCY_HELP,
    PERIOD_HELP, RATE_HELP, get_help_text,
)
from utils.evolucao_visual import METRIC_LABELS, axis_scale, build_evolucao_chart, period_label, render_evolucao_table
from utils.device_detection import detect_device_from_headers


def _importar_atualizado(nome_modulo: str, *nomes: str):
    """Importa nomes de um módulo e recarrega o módulo se a cópia em memória for anterior ao deploy.

    O Streamlit Cloud atualiza os arquivos com git pull, mas o processo mantém os módulos já
    importados em sys.modules. Quando um deploy acrescenta uma função, a cópia antiga não a tem
    e o import quebraria até um reboot manual.
    """
    modulo = importlib.import_module(nome_modulo)
    if any(not hasattr(modulo, nome) for nome in nomes):
        modulo = importlib.reload(modulo)
    return [getattr(modulo, nome) for nome in nomes]


# Recarregado antes das telas: a frase de contexto e o (i) de fontes ganharam nomes em 06/12/2026.
(render_module_help,) = _importar_atualizado("utils.ui_help", "MODULE_SOURCES", "render_module_help")[1:]
# Recarregado antes das telas, que importam rotulo_menu dele.
(render_header_navigation, _, _modulo_ativo) = _importar_atualizado(
    "utils.header_navigation", "render_header_navigation", "rotulo_menu", "modulo_ativo"
)
# Cores de tela criadas em 06/12/2026 (#401): as abas importam estes nomes ao carregar.
_importar_atualizado("utils.comparison_table_style", "HEADER_BACKGROUND_SCREEN")
_importar_atualizado("utils.financial_statement_style", "ACCENT_SCREEN")
from utils.institution_search import search_institutions
from tabs.carteira_4966 import (
    GLOSSARY_ROWS as CARTEIRA_4966_GLOSSARY_ROWS,
    build_carteira_4966_excel,
    build_carteira_4966_model,
    build_carteira_4966_raw_excel,
    comparison_source_periods as carteira_4966_source_periods,
    format_period_label as _carteira_4966_rotulo_periodo,
    variation_dataframe as carteira_4966_variation_dataframe,
    VARIATION_NOTE as CARTEIRA_4966_VARIATION_NOTE,
    COLOR_NOTE as CARTEIRA_4966_COLOR_NOTE,
    model_to_audit_dataframe as carteira_4966_audit_dataframe,
    quality_issue_message as carteira_4966_quality_issue_message,
    quality_issues_dataframe as carteira_4966_quality_dataframe,
    render_carteira_4966_html,
)
from tabs import rankings_data
from tabs.peers_config import (
    PEERS_ALLOWANCE_RATIO_METRICS,
    PEERS_GLOSSARIO_RESUMIDO,  # lido pelos testes como app1.PEERS_GLOSSARIO_RESUMIDO
    PEERS_PERCENT_DECIMALS,
    PEERS_RATIO_COMPONENTS,
    PEERS_TABELA_LAYOUT,
    PEERS_TRACE_COMPONENTS,
)

from utils.cosif_pdf_mapping import (
    get_cosif_description_map_cached,
    normalize_cosif_code_digits,
)
from data_sources.cosif_metadata import (
    ifdata_to_cosif_code,
    get_cosif_metadata_for_accounts,
)

from utils.ifdata_extractor import (
    construir_mapa_codinst,
)
# Sistema unificado de cache (capital e principal)
from utils.ifdata_cache import (
    CacheResult,
    # Cache principal (compat)
    carregar_cache,
    CacheManager,
    get_manager as get_cache_manager,
    CRITICAL_EXTRA_METRICS,
    materialize_critical_screens_cache as materialize_critical_screens_cache,
    load_critical_screens_filters_context,
    load_critical_screens_slice,
    load_bloprudencial_parquet_slice,
    load_institution_pairs_for_diagnostic,
    get_critical_screens_runtime_status,
    resolve_carteira_credito_bruta_value,
    resolve_core_funding_value,
    resolve_depositos_totais_value,
    canonicalize_institution_name,
    build_institution_to_conglomerate_map,
    filter_supported_periods,
    describe_support_window,
)
from utils.ifdata_cache.official_store import begin_official_read
from utils.ifdata_cache.revision_cache import revision_cache_data

# Uma revisão global por render, somente quando o armazenamento portátil é configurado.
_official_read_snapshot = begin_official_read()
_official_revision_id = _official_read_snapshot.revision_id if _official_read_snapshot else None
if st.session_state.get("_official_revision_id") != _official_revision_id:
    for _revision_state_key in (
        "dados_periodos", "dados_periodos_erro", "dados_periodos_fonte", "cache_fonte",
        "dados_capital", "capital_cache_fonte", "_dados_capital_mesclados",
        "derived_metrics_last_error", "derived_metrics_individual_last_error",
        "spb_prepared_ppt", "bloprudencial_df", "bloprudencial_dfs",
        "bloprudencial_yyyymm", "bloprudencial_yyyymm_list", "cache_manager",
    ):
        st.session_state.pop(_revision_state_key, None)
st.session_state["_official_revision_id"] = _official_revision_id
import utils.ifdata_cache.metric_registry as _ifdata_metric_registry
import utils.ifdata_cache.derived_metrics as _ifdata_derived_metrics

# O hot reload do Streamlit pode manter este modulo em sys.modules enquanto
# app1.py ja aponta para uma revisao mais nova do mesmo deploy. Recarregar aqui
# (registro primeiro, depois o modulo que o consome) evita ImportError no boot e
# mantem labels, formulas e assinaturas alinhados com a revisao em execucao.
if not hasattr(_ifdata_derived_metrics, "METRIC_CUSTO_CREDITO_RECEITA"):
    _ifdata_metric_registry = importlib.reload(_ifdata_metric_registry)
    _ifdata_derived_metrics = importlib.reload(_ifdata_derived_metrics)
METRIC_CUSTO_CREDITO = _ifdata_derived_metrics.METRIC_CUSTO_CREDITO
METRIC_CUSTO_CREDITO_RECEITA = _ifdata_derived_metrics.METRIC_CUSTO_CREDITO_RECEITA
METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA = _ifdata_derived_metrics.METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA
DERIVED_METRICS = _ifdata_derived_metrics.DERIVED_METRICS
DERIVED_METRICS_FORMULAS = _ifdata_derived_metrics.DERIVED_METRICS_FORMULAS
build_derived_metrics = _ifdata_derived_metrics.build_derived_metrics
materialize_derived_metrics_cache = _ifdata_derived_metrics.materialize_derived_metrics_cache
load_derived_metrics_slice = _ifdata_derived_metrics.load_derived_metrics_slice
_resolve_carteira_credito_bruta_series = _ifdata_derived_metrics._resolve_carteira_credito_bruta_series
from utils.ifdata_cache.diagnostics import build_runtime_manifest, max_period_from_values, normalize_period_reference
from utils.ifdata_cache.artifact_identity import artifact_content_token, build_bundle_id, inspect_parquet_artifact
import utils.ifdata_cache.institutions as _ifdata_institutions

# O hot reload do Streamlit pode manter este modulo em sys.modules enquanto
# app1.py ja aponta para uma revisao mais nova do mesmo deploy.
if not all(
    hasattr(_ifdata_institutions, helper)
    for helper in (
        "normalize_institution_code",
        "stabilize_institution_names_by_code",
        "canonicalize_institution_history",
    )
):
    _ifdata_institutions = importlib.reload(_ifdata_institutions)
canonicalize_institution_dataframe = _ifdata_institutions.canonicalize_institution_dataframe
canonicalize_institution_history = _ifdata_institutions.canonicalize_institution_history
normalize_institution_code = _ifdata_institutions.normalize_institution_code
stabilize_institution_names_by_code = _ifdata_institutions.stabilize_institution_names_by_code
from utils.ifdata_cache.release_ops import (
    github_error_detail,
    github_permission_hint,
    get_postprocess_targets,
    materialize_for_publication,
    prepare_release_publication,
    upload_release_assets,
)
from utils.ifdata_cache.update_state import (
    UpdateRunStore, mutation_lock, is_update_running, get_update_lock_info, _write_json_atomic,
)
from utils.ifdata_cache.update_service import (
    prepare_run, resumable_run, checkpoint_view, run_quarterly_update,
    adapter_update_session, save_period_window, extract_taxas_window,
)
import utils.ifdata_cache.release_config as _ifdata_release_config

if (
    _ifdata_release_config.DEFAULT_RELEASE_TAG != _EXPECTED_CACHE_RELEASE_TAG
    or not hasattr(_ifdata_release_config, "DEPRECATED_RELEASE_TAGS")
):
    _ifdata_release_config = importlib.reload(_ifdata_release_config)
    import utils.ifdata_cache as _ifdata_cache_package

    _ifdata_cache_package._manager = None
    _ifdata_cache_package._manager_release_tag = None
import utils.ifdata_cache as _ifdata_cache_package
import utils.ifdata_cache.scr_data as _ifdata_scr_data

# O Streamlit Cloud pode reaproveitar módulos de uma revisão anterior durante
# o hot reload. Recarrega o SCR quando o contrato do release dedicado ainda não
# existe na classe mantida em memória e descarta o manager que a instanciou.
if getattr(_ifdata_scr_data, "SCR_RELEASE_TAG", None) != _EXPECTED_SCR_RELEASE_TAG:
    _ifdata_scr_data = importlib.reload(_ifdata_scr_data)
    _ifdata_cache_package._manager = None
    _ifdata_cache_package._manager_release_tag = None

if getattr(_ifdata_cache_package, "_manager_release_tag", None) != _EXPECTED_CACHE_RELEASE_TAG:
    _ifdata_cache_package._manager = None
    _ifdata_cache_package._manager_release_tag = _EXPECTED_CACHE_RELEASE_TAG
get_release_config = _ifdata_release_config.get_release_config
from utils import cdsfn_live as cdsfn_live_module
consultar_pessoas_juridicas, raiz_cnpj = _importar_atualizado(
    "utils.pessoas_juridicas_api", "consultar_pessoas_juridicas", "raiz_cnpj"
)
from utils.ifdata_cache import taxas_juros as taxas_juros_module
from utils.sgs_credit_analytics import eixo_datas_semestral
try:
    from utils.ifdata_cache import taxas_juros_historico as taxas_juros_historico_module
except Exception:  # pragma: no cover - fallback defensivo para deploys defasados
    taxas_juros_historico_module = None
from tabs.dre_ifdata_schema import render_streamlit_app as render_dre_ifdata_schema_app
import io
import base64
import re
import unicodedata
import xlsxwriter
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

CDSFN_BLOCKS = cdsfn_live_module.CDSFN_BLOCKS
combine_normalized_blocks_cdsfn = cdsfn_live_module.combine_normalized_blocks_cdsfn
combine_reference_periods_cdsfn = cdsfn_live_module.combine_reference_periods_cdsfn
build_hierarchy_frame_cdsfn = cdsfn_live_module.build_hierarchy_frame_cdsfn
extract_metadata_cdsfn = cdsfn_live_module.extract_metadata_cdsfn
fetch_documento_cdsfn = cdsfn_live_module.fetch_documento_cdsfn
load_instituicoes_csv_cdsfn = cdsfn_live_module.load_instituicoes_csv_cdsfn
validate_json_cdsfn = cdsfn_live_module.validate_json_cdsfn
_build_credit_package_excel_cdsfn_impl = getattr(cdsfn_live_module, "build_credit_package_excel_cdsfn", None)
build_balanco_dre_dmpl_individual_pptx = cdsfn_live_module.build_balanco_dre_dmpl_individual_pptx


def _write_excel_display_sheet_cdsfn_fallback(
    workbook: xlsxwriter.Workbook,
    *,
    sheet_name: str,
    df_view: pd.DataFrame,
    value_columns: list[str],
    column_labels: dict[str, str] | None,
    title: str,
    institution_label: str,
    cnpj: str,
    source_label: str,
    unit_label: str,
    timestamp_label: str,
    reference_label: str | None,
    document_periods_label: str | None,
):
    worksheet = workbook.add_worksheet(sheet_name[:31])
    ui_font = "IBM Plex Sans"
    last_col_idx = max(len(value_columns), 1)

    fmt_title = workbook.add_format(
        {
            "font_name": ui_font,
            "font_size": 14,
            "bold": True,
            "font_color": "#111111",
            "align": "left",
            "valign": "vcenter",
            "bottom": 1,
        }
    )
    fmt_meta = workbook.add_format(
        {
            "font_name": ui_font,
            "font_size": 10,
            "font_color": "#555555",
            "align": "left",
            "valign": "vcenter",
        }
    )
    fmt_header = workbook.add_format(
        {
            "font_name": ui_font,
            "font_size": 11,
            "bold": True,
            "font_color": "#FFFFFF",
            "bg_color": "#111111",
            "border": 1,
            "align": "center",
            "valign": "vcenter",
        }
    )
    fmt_parent_text = workbook.add_format(
        {
            "font_name": ui_font,
            "font_size": 11,
            "bold": True,
            "bg_color": "#F6F6F6",
            "border": 1,
            "align": "left",
            "valign": "top",
        }
    )
    fmt_leaf_text = workbook.add_format(
        {
            "font_name": ui_font,
            "font_size": 11,
            "border": 1,
            "align": "left",
            "valign": "top",
        }
    )
    fmt_parent_num = workbook.add_format(
        {
            "font_name": ui_font,
            "font_size": 11,
            "bold": True,
            "bg_color": "#F6F6F6",
            "border": 1,
            "align": "right",
            "valign": "top",
            "num_format": "#,##0.00",
        }
    )
    fmt_leaf_num = workbook.add_format(
        {
            "font_name": ui_font,
            "font_size": 11,
            "border": 1,
            "align": "right",
            "valign": "top",
            "num_format": "#,##0.00",
        }
    )
    fmt_parent_num_neg = workbook.add_format(
        {
            "font_name": ui_font,
            "font_size": 11,
            "bold": True,
            "bg_color": "#F6F6F6",
            "border": 1,
            "align": "right",
            "valign": "top",
            "num_format": "#,##0.00",
            "font_color": "#7A1E2B",
        }
    )
    fmt_leaf_num_neg = workbook.add_format(
        {
            "font_name": ui_font,
            "font_size": 11,
            "border": 1,
            "align": "right",
            "valign": "top",
            "num_format": "#,##0.00",
            "font_color": "#7A1E2B",
        }
    )

    worksheet.merge_range(0, 0, 0, last_col_idx, title, fmt_title)
    worksheet.merge_range(
        1,
        0,
        1,
        last_col_idx,
        " | ".join(
            [item for item in [f"Instituição: {institution_label}" if institution_label else "", f"CNPJ: {cnpj}" if cnpj else ""] if item]
        ),
        fmt_meta,
    )
    worksheet.merge_range(
        2,
        0,
        2,
        last_col_idx,
        " | ".join(
            [
                item
                for item in [
                    f"Fonte: {source_label}" if source_label else "",
                    f"Ref. Info Contábil: {reference_label}" if reference_label else "",
                    f"Competências: {document_periods_label}" if document_periods_label else "",
                ]
                if item
            ]
        ),
        fmt_meta,
    )
    worksheet.merge_range(
        3,
        0,
        3,
        last_col_idx,
        " | ".join(
            [
                item
                for item in [
                    f"Unidade monetária: {unit_label}" if unit_label else "",
                    f"Extraído em: {timestamp_label}" if timestamp_label else "",
                ]
                if item
            ]
        ),
        fmt_meta,
    )

    header_row_idx = 4
    data_start_row = 5
    headers = ["Conta"] + [column_labels.get(col, col) if column_labels else col for col in value_columns]
    for col_idx, header in enumerate(headers):
        worksheet.write(header_row_idx, col_idx, header, fmt_header)

    conta_width = len("Conta")
    value_widths = [len(str(header)) for header in headers[1:]]
    worksheet.set_row(0, 24)
    worksheet.set_row(1, 18)
    worksheet.set_row(2, 18)
    worksheet.set_row(3, 18)
    worksheet.set_row(header_row_idx, 22)

    for row_idx, (_, row) in enumerate(df_view.iterrows(), start=data_start_row):
        depth = int(row.get("depth", 0) or 0)
        has_children = bool(row.get("has_children")) or depth == 0
        nivel = str(row.get("nivel") or "").strip()
        descricao = str(row.get("descricao") or "")
        conta_text = f"{nivel} {descricao}".strip() if nivel else descricao
        conta_text = f"{'   ' * min(depth, 12)}{conta_text}"
        worksheet.write(row_idx, 0, conta_text, fmt_parent_text if has_children else fmt_leaf_text)
        conta_width = max(conta_width, len(conta_text))
        worksheet.set_row(row_idx, 22 if has_children else 20)

        for col_pos, value_col in enumerate(value_columns, start=1):
            valor = pd.to_numeric(row.get(value_col), errors="coerce")
            if pd.isna(valor):
                worksheet.write_blank(row_idx, col_pos, None, fmt_parent_num if has_children else fmt_leaf_num)
                value_widths[col_pos - 1] = max(value_widths[col_pos - 1], 1)
                continue
            fmt = fmt_parent_num if has_children else fmt_leaf_num
            if float(valor) < 0:
                fmt = fmt_parent_num_neg if has_children else fmt_leaf_num_neg
            worksheet.write_number(row_idx, col_pos, float(valor), fmt)
            value_widths[col_pos - 1] = max(value_widths[col_pos - 1], len(formatar_numero_br(float(valor), casas=2)))

    worksheet.freeze_panes(data_start_row, 1)
    worksheet.hide_gridlines(2)
    worksheet.set_zoom(90)
    worksheet.set_column(0, 0, min(max(conta_width + 4, 24), 72))
    for idx, width in enumerate(value_widths, start=1):
        worksheet.set_column(idx, idx, min(max(width + 4, 16), 24))
    return worksheet


def _build_credit_package_excel_cdsfn_fallback(
    *,
    payloads: list[dict[str, Any]],
    institution_label: str,
    cnpj: str,
    periodos_ref_sel: list[str],
    column_labels: dict[str, str] | None = None,
    reference_label: str | None = None,
    document_periods: list[str] | None = None,
) -> bytes:
    output = io.BytesIO()
    periodos_label = ", ".join(str(item) for item in (document_periods or []) if str(item).strip())
    timestamp_label = datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%Y-%m-%d %H:%M:%S GMT-3")
    metadata = extract_metadata_cdsfn(payloads[0]) if payloads else {}
    unit_label = str(metadata.get("unidade_medida") or "N/D")
    source_label = "Documento 9011 JSON do Banco Central"

    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    try:
        for block_key in [
            "BalancoPatrimonial",
            "DemonstracaoDoResultado",
            "DemonstracaoDoResultadoAbrangente",
            "DemonstracaoDosFluxosDeCaixa",
            "DemonstracaoDasMutacoesDoPatrimonioLiquido",
        ]:
            if not any(block_key in payload for payload in payloads):
                continue

            df_long = combine_normalized_blocks_cdsfn(payloads, block_key)
            df_view, _ = build_hierarchy_frame_cdsfn(df_long, block_key)
            df_view_render = df_view.copy()
            for periodo_ref in periodos_ref_sel:
                if periodo_ref not in df_view_render.columns:
                    df_view_render[periodo_ref] = pd.NA
            _write_excel_display_sheet_cdsfn_fallback(
                workbook,
                sheet_name=CDSFN_BLOCKS[block_key]["sigla"],
                df_view=df_view_render,
                value_columns=list(periodos_ref_sel),
                column_labels=column_labels,
                title=f"{CDSFN_BLOCKS[block_key]['sigla']} - {CDSFN_BLOCKS[block_key]['label']}",
                institution_label=institution_label,
                cnpj=cnpj,
                source_label=source_label,
                unit_label=unit_label,
                timestamp_label=timestamp_label,
                reference_label=reference_label,
                document_periods_label=periodos_label,
            )
    finally:
        workbook.close()
    return output.getvalue()


def build_credit_package_excel_cdsfn(**kwargs):
    if _build_credit_package_excel_cdsfn_impl is not None:
        return _build_credit_package_excel_cdsfn_impl(**kwargs)
    return _build_credit_package_excel_cdsfn_fallback(**kwargs)
import numpy as np
from PIL import Image as PILImage
from io import BytesIO
from utils.spb_meios_pagamento_viz import (
    ITAU_BBA_PALETTE as SPB_ITAU_BBA_PALETTE,
    MONTHLY_DEFAULT_INSTRUMENTS as SPB_MONTHLY_DEFAULT_INSTRUMENTS,
    QUARTERLY_DEFAULT_INSTRUMENTS as SPB_QUARTERLY_DEFAULT_INSTRUMENTS,
    SPB_CONSOLIDADO_MAPA,
    available_instruments as spb_available_instruments,
    build_line_figure as spb_build_line_figure,
    build_share_figure as spb_build_share_figure,
    build_spb_native_pptx,
    default_start_index as spb_default_start_index,
    filter_period_range as spb_filter_period_range,
    format_trimestre_label as spb_format_trimestre_label,
    latest_summary as spb_latest_summary,
    media_ponderada_por_valor as spb_media_ponderada_por_valor,
    melt_nucleo_spb,
    period_label_map as spb_period_label_map,
    period_options as spb_period_options,
)

fetch_taxas_juros_scoped = taxas_juros_module.fetch_taxas_juros_scoped
formatar_nome_modalidade = taxas_juros_module.formatar_nome_modalidade
reduce_taxas_juros_to_monthly_snapshot = taxas_juros_module.reduce_taxas_juros_to_monthly_snapshot
TaxasJurosHistoricoCache = getattr(taxas_juros_historico_module, "TaxasJurosHistoricoCache", None)
load_taxas_juros_historico_monthly_slice = getattr(
    taxas_juros_historico_module,
    "load_taxas_juros_historico_monthly_slice",
    None,
)
load_taxas_juros_historico_dimension = getattr(taxas_juros_historico_module, "load_taxas_juros_historico_dimension", None)
get_taxas_juros_historico_anchor_date = getattr(
    taxas_juros_historico_module,
    "get_taxas_juros_historico_anchor_date",
    lambda *_args, **_kwargs: pd.NaT,
)
load_taxas_juros_historico_recent_daily_display = getattr(
    taxas_juros_historico_module,
    "load_taxas_juros_historico_recent_daily_display",
    None,
)
build_taxas_juros_display_frame = getattr(
    taxas_juros_historico_module,
    "build_taxas_juros_display_frame",
    lambda df: df.copy() if isinstance(df, pd.DataFrame) else pd.DataFrame(),
)

if hasattr(taxas_juros_module, "fetch_taxas_juros_for_institutions"):
    fetch_taxas_juros_for_institutions = taxas_juros_module.fetch_taxas_juros_for_institutions
else:
    def fetch_taxas_juros_for_institutions(
        *,
        instituicoes: List[str],
        data_inicio: str,
        data_fim: Optional[str] = None,
        segmento: Optional[str] = None,
        modalidade: Optional[str] = None,
        select_fields: Optional[List[str]] = None,
        page_size: int = 1000,
        max_pages_per_institution: int = 3,
        timeout: int = 120,
    ):
        """Fallback compatível com deploys onde o helper novo ainda não existe."""
        frames = []
        total_rows_fetched = 0
        total_rows_returned = 0
        total_pages_loaded = 0
        hit_any_page_limit = False
        errors = {}
        per_institution = []

        for instituicao in instituicoes:
            try:
                df_inst, meta_inst = fetch_taxas_juros_scoped(
                    data_inicio=data_inicio,
                    data_fim=data_fim,
                    segmento=segmento,
                    modalidade=modalidade,
                    instituicao=instituicao,
                    select_fields=select_fields,
                    page_size=page_size,
                    max_pages=max_pages_per_institution,
                    timeout=timeout,
                )
            except TypeError:
                df_inst, meta_inst = fetch_taxas_juros_scoped(
                    data_inicio=data_inicio,
                    data_fim=data_fim,
                    segmento=segmento,
                    modalidade=modalidade,
                    select_fields=select_fields,
                    page_size=page_size,
                    max_pages=max_pages_per_institution,
                    timeout=timeout,
                )
                if not df_inst.empty and 'Instituição Financeira' in df_inst.columns:
                    df_inst = df_inst[df_inst['Instituição Financeira'] == instituicao].copy()
                    meta_inst = {
                        **meta_inst,
                        "rows_returned": int(len(df_inst)),
                    }
            if not df_inst.empty:
                frames.append(df_inst)

            total_rows_fetched += int(meta_inst.get("rows_fetched", 0) or 0)
            total_rows_returned += int(meta_inst.get("rows_returned", 0) or 0)
            total_pages_loaded += int(meta_inst.get("pages_loaded", 0) or 0)
            hit_any_page_limit = hit_any_page_limit or bool(meta_inst.get("hit_page_limit"))
            if meta_inst.get("error"):
                errors[instituicao] = str(meta_inst["error"])

            per_institution.append(
                {
                    "instituicao": instituicao,
                    "rows_returned": int(meta_inst.get("rows_returned", 0) or 0),
                    "pages_loaded": int(meta_inst.get("pages_loaded", 0) or 0),
                    "hit_page_limit": bool(meta_inst.get("hit_page_limit")),
                    "error": meta_inst.get("error", ""),
                }
            )

        if not frames:
            return pd.DataFrame(), {
                "rows_fetched": total_rows_fetched,
                "rows_returned": total_rows_returned,
                "pages_loaded": total_pages_loaded,
                "hit_page_limit": hit_any_page_limit,
                "errors": errors,
                "per_institution": per_institution,
            }

        df = pd.concat(frames, ignore_index=True)
        if {'Fim Período', 'Instituição Financeira'}.issubset(df.columns):
            df = df.sort_values(['Fim Período', 'Instituição Financeira']).reset_index(drop=True)

        return df, {
            "rows_fetched": total_rows_fetched,
            "rows_returned": total_rows_returned,
            "pages_loaded": total_pages_loaded,
            "hit_page_limit": hit_any_page_limit,
            "errors": errors,
            "per_institution": per_institution,
        }

st.set_page_config(page_title="🏦 👀 toma.conta!", page_icon="👁️", layout="wide", initial_sidebar_state="collapsed")

# CSS e JS de interface — injetados uma única vez na carga da página.
# O Streamlit reavalia esta chamada a cada rerun, mas o React difere o HTML
# e só executa o <script> na primeira montagem do elemento no DOM,
# evitando registro duplicado de event listeners entre reruns.
st.markdown("""
<script>
(function () {
    /* Guarda de execução única: impede re-registro caso o React remontar o nó */
    if (window.__tomaconta_tab_bar_init) return;
    window.__tomaconta_tab_bar_init = true;

    /* Barra de progresso fina no topo da página */
    var bar = document.createElement('div');
    bar.id = '__tc_tab_bar';
    bar.style.cssText = [
        'position:fixed', 'top:0', 'left:0', 'height:2px', 'width:0',
        'background:linear-gradient(90deg,#1f77b4,#4fb8e0)',
        'z-index:99999', 'opacity:0',
        'transition:width .45s ease-out, opacity .2s ease'
    ].join(';');
    document.body.appendChild(bar);

    function showBar() {
        bar.style.opacity = '1';
        bar.style.width = '0';
        /* Force reflow para a transition width funcionar corretamente */
        void bar.offsetWidth;
        bar.style.width = '75%';
    }

    function completeBar() {
        bar.style.width = '100%';
        setTimeout(function () {
            bar.style.opacity = '0';
            setTimeout(function () { bar.style.width = '0'; }, 220);
        }, 180);
    }

    /* Detecta a seleção de abas nos menus de navegação */
    document.addEventListener('click', function (e) {
        if (!e.target.closest('[class*="st-key-header_navigation_menu_"] [data-testid="stButton"] button')) return;
        showBar();

        /* Observa mudanças no DOM da área principal para saber quando
           o Streamlit terminou de renderizar o novo conteúdo */
        var target = document.querySelector('section.main') || document.body;
        var obs = new MutationObserver(function () {
            completeBar();
            obs.disconnect();
        });
        obs.observe(target, { childList: true, subtree: true });

        /* Fallback: completa após 3 s caso o MutationObserver não dispare */
        setTimeout(function () { completeBar(); obs.disconnect(); }, 3000);
    }, true);
})();
</script>
<style>
    @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@100;200;300;400;500;600;700&display=swap');
    @import url('https://fonts.googleapis.com/css2?family=Material+Symbols+Rounded:opsz,wght,FILL,GRAD@20..48,100..700,0..1,-50..200');

    /* ===========================================
       SIDEBAR - esconde completamente quando recolhido
       =========================================== */
    [data-testid="stSidebar"][aria-expanded="false"] {
        display: none !important;
        width: 0 !important;
        min-width: 0 !important;
    }

    [data-testid="stSidebar"][aria-expanded="false"] > div {
        display: none !important;
    }

    /* Esconde decoração do header */
    [data-testid="stDecoration"] { display: none !important; }
    [data-testid="stToolbar"] { display: none !important; }

    /* ===========================================
       TIPOGRAFIA - IBM Plex Sans
       IMPORTANTE: Não aplicar em spans de ícones
       =========================================== */
    html, body, .stApp {
        font-family: 'IBM Plex Sans', sans-serif !important;
    }

    /* Elementos de texto (exclui spans que podem ser ícones) */
    div, p, label, input, select, textarea, button, h1, h2, h3, h4, h5, h6 {
        font-family: 'IBM Plex Sans', sans-serif !important;
    }

    p, label, div { font-weight: 300 !important; }
    h1, h2, h3, h4, h5, h6 { font-weight: 500 !important; }
    button { font-weight: 400 !important; }

    /* ===========================================
       ÍCONES - Material Symbols (corrige texto)
       =========================================== */
    /* Ícone do expander */
    [data-testid="stExpander"] summary span[data-testid="stExpanderToggleIcon"],
    [data-testid="stExpander"] summary > span:first-child,
    [data-testid="stExpanderToggleIcon"] {
        font-family: 'Material Symbols Rounded' !important;
        font-weight: normal !important;
        font-style: normal !important;
        font-size: 24px !important;
        line-height: 1 !important;
        letter-spacing: normal !important;
        text-transform: none !important;
        white-space: nowrap !important;
        direction: ltr !important;
        -webkit-font-feature-settings: 'liga' !important;
        font-feature-settings: 'liga' !important;
        -webkit-font-smoothing: antialiased !important;
    }

    /* ===========================================
       LAYOUT - Sidebar e Expander
       =========================================== */
    .block-container {
        padding-top: 1rem !important;
        padding-bottom: 0rem !important;
    }

    [data-testid="stSidebar"] > div:first-child {
        padding-top: 0.5rem !important;
    }

    /* Expander - corrige sobreposição */
    [data-testid="stExpander"] {
        margin-top: 1rem !important;
        overflow: visible !important;
    }

    [data-testid="stExpander"] summary {
        display: flex !important;
        align-items: center !important;
        gap: 0.5rem !important;
        padding: 0.5rem 0 !important;
    }

    /* ===========================================
       ESTILOS CUSTOMIZADOS
       =========================================== */
    .sidebar-logo-container {
        width: 100%; display: flex; justify-content: center;
        padding: 1rem 0 0.5rem 0;
    }
    .sidebar-logo-container img {
        border-radius: 50%; box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        max-width: 100px;
    }
    .sidebar-title {
        text-align: center; font-size: 1.8rem; font-weight: 300;
        color: #1f77b4; margin: 0.5rem 0 0.2rem 0;
    }
    .sidebar-subtitle {
        text-align: center; font-size: 0.85rem; color: #666;
        margin: 0 0 0.2rem 0;
    }
    .sidebar-author {
        text-align: center; font-size: 0.75rem; color: #888;
        margin: 0 0 1rem 0;
    }

    .stMetric {
        background-color: #f8f9fa; padding: 15px;
        border-radius: 8px; box-shadow: 0 2px 4px rgba(0,0,0,0.1);
    }
    div[data-testid="stMetricValue"] { font-size: 2rem; font-weight: 400 !important; }

    .stSelectbox, .stTextInput, .stNumberInput, .stSlider {
        font-weight: 300 !important;
    }

    [data-testid="stMetricLabel"], [data-testid="stMetricValue"] {
        font-family: 'IBM Plex Sans', sans-serif !important;
    }

    [data-testid="stMetricLabel"] {
        font-weight: 300 !important;
    }

    [data-testid="stMetricValue"] {
        font-weight: 400 !important;
    }

    .stMarkdown p, .stMarkdown div {
        font-family: 'IBM Plex Sans', sans-serif !important;
        font-weight: 300 !important;
    }

    .streamlit-expanderHeader {
        font-family: 'IBM Plex Sans', sans-serif !important;
        font-weight: 400 !important;
    }

    .stCaption {
        font-family: 'IBM Plex Sans', sans-serif !important;
        font-weight: 300 !important;
    }

    .stMetric {
        background-color: #f8f9fa;
        padding: 15px;
        border-radius: 8px;
        box-shadow: 0 2px 4px rgba(0,0,0,0.1);
    }

    div[data-testid="stMetricValue"] {
        font-size: 2rem;
        font-weight: 400 !important;
        font-family: 'IBM Plex Sans', sans-serif !important;
    }

    /* ============================================================
       STACK TECNOLÓGICA
       ============================================================ */
    .stack-panel {
        border-radius: 16px;
        padding: 1.1rem 1.25rem 0.5rem 1.25rem;
        background: #ffffff;
        border: 1px solid rgba(31,119,180,0.12);
        box-shadow: 0 10px 26px rgba(0,0,0,0.04);
        margin-bottom: 1.25rem;
    }

    .stack-panel table {
        width: 100%;
        border-collapse: collapse;
        font-size: 0.88rem;
    }

    .stack-panel thead th {
        text-align: left;
        font-weight: 500;
        color: #1f77b4;
        padding: 0.4rem 0.35rem;
        border-bottom: 1px solid rgba(31,119,180,0.18);
    }

    .stack-panel tbody td {
        padding: 0.45rem 0.35rem;
        border-bottom: 1px solid rgba(31,119,180,0.1);
        color: #2f3a48;
        font-weight: 300;
    }

    .stack-panel tbody tr:last-child td {
        border-bottom: none;
    }

    /* ===================================================
       TRANSIÇÃO DE ABAS — reduz o "ghost" do Streamlit
       =================================================== */

    /*
     * Durante um rerun, o Streamlit aplica opacity reduzida ao conteúdo
     * via JavaScript inline. Adicionamos uma transition CSS para que a
     * mudança de opacidade seja gradual (fade suave) em vez de abrupta.
     * Isso torna o "ghost" visualmente mais polido enquanto o backend
     * processa o novo conteúdo.
     */
    .stMain .stMainBlockContainer,
    section.main > div {
        transition: opacity 0.10s ease-out !important;
    }

    /*
     * Barra de progresso no topo — indica visualmente que algo está
     * carregando logo que a aba é clicada, usando apenas CSS e o
     * evento :focus/:active do segmented control (sem JS extra).
     */
    [data-testid="stSegmentedControl"] button:active ~ * {
        /* seletor de CSS puro para dar feedback imediato — efeito cosmético */
        opacity: 0.6;
    }

    /* Spinner global de transição de aba: usa a mesma animação do Streamlit
       mas aplicada ao ícone de loading que já existe no DOM */
    [data-testid="stStatusWidget"] {
        position: sticky;
        top: 0.25rem;
        z-index: 200;
        backdrop-filter: blur(4px);
        background: rgba(255,255,255,0.85);
        border-radius: 8px;
        box-shadow: 0 2px 8px rgba(0,0,0,0.08);
    }
</style>
""", unsafe_allow_html=True)

# Diretório base relativo ao app.py (funciona independente do nome do repo)
APP_DIR = Path(__file__).parent.resolve()
DATA_DIR = APP_DIR / "data"


LOGO_PATH = str(DATA_DIR / "logo.jpg")

# Senha para proteger a funcionalidade de atualização de cache
def _senha_admin_configurada() -> str:
    """Segredo fora do código: Secrets no Streamlit Cloud, variável de ambiente na AWS."""
    try:
        valor = st.secrets.get("TOMACONTA_ADMIN_PASSWORD", "")
    except Exception:
        valor = ""
    return str(valor or os.getenv("TOMACONTA_ADMIN_PASSWORD", ""))

VARS_PERCENTUAL = [
    'ROE Ac. Anualizado (%)',
    'ROE Ac. YTD an. (%)',
    'ROE trimestral anualizado (%)',
    'Índice de Basileia',
    'Índice de CET1',
    'Carteira de Crédito/Core Funding (%)',
    'Crédito/Ativo (%)',
    'Índice de Imobilização',
    'Perda Esperada / Carteira de Crédito Bruta',
    'Perda Esperada / (Carteira C4 + C5)',
    'Carteira de Créd. Class. C4+C5 / Carteira Classificada',
    'PDD / Estágio 3',
    'Ativos Estágio 3 / Carteira de Crédito',
    'Perda Esperada / Estágio 3',
    'Perda Esperada / Est2+3',
    'Inadimplência / Carteira de Crédito',
    'Inadimplência / Carteira Total',
    # Variáveis de Capital (Relatório 5)
    'Índice de Capital Principal',
    'Índice de Capital Principal (CET1)',
    'Índice de Capital T1 (%)',
    'Índice de Capital T1',
    'Índice de Capital Nível I',
    'Índice de Capital Nivel I',
    'Índice Capital Nível I',
    'Índice Capital Nivel I',
    'Índice Capital T1',
    'Razão de Alavancagem',
    # Métricas derivadas
    *DERIVED_METRICS,
]
VARS_RAZAO = ['Carteira de Crédito Bruta / PL', 'Ativo/PL', 'Crédito/PL (%)']
VARS_MOEDAS = [
    'Carteira de Crédito',
    'Carteira de Crédito Bruta',
    'Carteira de Crédito*',
    'Core Funding',
    'Core Funding*',
    'Carteira de Crédito Classificada',
    'Ativos Líquidos',
    'Depósitos Totais',
    'Perda Esperada',
    'Carteira de Créd. Class. C4+C5',
    'Lucro Líquido Acumulado YTD',
    'Lucro Líquido Trimestral',
    'Patrimônio Líquido',
    'Captações',
    'Ativo Total',
    'Títulos e Valores Mobiliários',
    'Passivo Exigível',
    'Patrimônio de Referência',
    'Patrimônio de Referência para Comparação com o RWA (e)',
    # Variáveis de Capital (Relatório 5)
    'Capital Principal',
    'Capital Complementar',
    'Capital Nível II',
    'RWA Total',
    'RWA Crédito',
    'RWA Mercado',
    'RWA Operacional',
    'Exposição Total',
    'Adicional de Capital Principal',
    'Saldo PDD Crédito',
    'Saldo PDD Outros Créditos',
    'PDD Total 4060',
    'Carteira Estágio 1',
    'Ativos Estágio 2',
    'Ativos Estágio 3',
    'Inadimplência',
    'Inadimplência 4.966',
]
VARS_CONTAGEM = ['Número de Agências', 'Número de Postos de Atendimento']


# Variáveis disponíveis para ponderação (variáveis de tamanho/volume em valores absolutos)
# Mapeamento: label exibido -> nome da coluna no DataFrame
VARIAVEIS_PONDERACAO = {
    'Média Simples': None,  # Sem ponderação
    'Ativo Total': 'Ativo Total',
    'Carteira de Crédito Bruta': 'Carteira de Crédito Bruta',
    'Core Funding': 'Core Funding',
    'Patrimônio Líquido': 'Patrimônio Líquido',
    'Patrimônio de Referência': 'Patrimônio de Referência',
    'Passivo Exigível': 'Passivo Exigível',
    'RWA Total': 'RWA Total',
}

def calcular_media_ponderada(df, coluna_valor, coluna_peso=None):
    """Calcula média simples ou ponderada de uma coluna.

    Args:
        df: DataFrame com os dados
        coluna_valor: Nome da coluna cujos valores serão promediados
        coluna_peso: Nome da coluna de peso (None para média simples)

    Returns:
        float: Média calculada
    """
    if df.empty or coluna_valor not in df.columns:
        return 0

    valores = df[coluna_valor].dropna()
    if valores.empty:
        return 0

    # Média simples se não houver coluna de peso
    if coluna_peso is None:
        return valores.mean()

    if coluna_peso not in df.columns:
        return valores.mean()

    # Filtrar apenas registros com peso e valor válidos
    mask = df[coluna_valor].notna() & df[coluna_peso].notna() & (df[coluna_peso] > 0)
    df_valid = df[mask]

    if df_valid.empty:
        return valores.mean()

    # Calcular média ponderada: sum(valor * peso) / sum(peso)
    soma_ponderada = (df_valid[coluna_valor] * df_valid[coluna_peso]).sum()
    soma_pesos = df_valid[coluna_peso].sum()

    if soma_pesos == 0:
        return valores.mean()

    return soma_ponderada / soma_pesos

def get_label_media(coluna_peso):
    """Retorna o label descritivo do tipo de média."""
    if coluna_peso is None:
        return 'Média'
    # Abreviar nomes longos
    abreviacoes = {
        'Ativo Total': 'Ativo Total',
        'Carteira de Crédito Bruta': 'Cart. Crédito Bruta',
        'Core Funding': 'Core Funding',
        'Patrimônio Líquido': 'PL',
        'Patrimônio de Referência': 'PR',
        'Passivo Exigível': 'Passivo',
        'RWA Total': 'RWA',
    }
    nome_abrev = abreviacoes.get(coluna_peso, coluna_peso)
    return f'Média (pond. {nome_abrev})'

def get_cache_info_detalhado():
    """Retorna informações detalhadas sobre o arquivo de cache."""
    cache_manager = get_cache_manager()
    cache = cache_manager.get_cache("principal") if cache_manager else None
    info = {
        'existe': False,
        'caminho': '',
        'tamanho': 0,
        'tamanho_formatado': '0 B',
        'data_modificacao': None,
        'data_formatada': 'N/A',
        'fonte': 'nenhuma',
        'formato': 'N/A',
    }
    if cache and cache.existe():
        if cache.arquivo_dados.exists():
            arquivo_dados = cache.arquivo_dados
            info['formato'] = 'parquet'
        else:
            arquivo_dados = cache.arquivo_dados_pickle
            info['formato'] = 'pickle'

        info['existe'] = True
        info['caminho'] = str(arquivo_dados.resolve())
        stat = arquivo_dados.stat()
        info['tamanho'] = stat.st_size
        # Formatar tamanho
        tamanho = stat.st_size
        for unidade in ['B', 'KB', 'MB', 'GB']:
            if tamanho < 1024:
                info['tamanho_formatado'] = f"{tamanho:.1f} {unidade}"
                break
            tamanho /= 1024
        # Data de modificação
        info['data_modificacao'] = datetime.fromtimestamp(stat.st_mtime)
        info['data_formatada'] = info['data_modificacao'].strftime('%d/%m/%Y %H:%M:%S')

        if cache.arquivo_metadata.exists():
            try:
                metadata = json.loads(cache.arquivo_metadata.read_text())
                info['fonte'] = metadata.get('fonte', 'desconhecida')
            except Exception:
                info['fonte'] = 'desconhecida'
    return info


def _fator_anualizacao(mes: int) -> float:
    """Retorna fator de anualização por mês: Mar=4, Jun=2, Set=12/9, Dez=1."""
    if isinstance(mes, pd.Series):
        return pd.to_numeric(mes, errors='coerce').map(_fator_anualizacao)
    if mes == 3:
        return 4.0
    elif mes == 6:
        return 2.0
    elif mes == 9:
        return 12 / 9
    elif mes == 12:
        return 1.0
    return 12 / mes if mes and mes > 0 else 1.0


def _calcular_roe_anualizado(ll_ytd, pl_t, pl_dez_anterior, mes):
    """ROE Ac. Anualizado = (LL_YTD × fator) / ((PL_t + PL_Dez_anterior) / 2).

    Aceita escalares ou pandas Series.
    Retorna None (escalar) ou NaN (Series) quando PL médio <= 0 ou dados faltantes.
    """
    pl_medio = (pl_t + pl_dez_anterior) / 2

    if isinstance(pl_medio, pd.Series):
        # Suporta mes escalar ou vetorial para cálculos em lote.
        if isinstance(mes, pd.Series):
            fator = pd.to_numeric(mes, errors='coerce').map(_fator_anualizacao)
        else:
            fator = _fator_anualizacao(mes)
        return (fator * ll_ytd) / pl_medio.where(pl_medio > 0, np.nan)

    fator = _fator_anualizacao(mes)

    # Escalar
    for v in [ll_ytd, pl_t, pl_dez_anterior]:
        if v is None:
            return None
        try:
            if pd.isna(v):
                return None
        except (TypeError, ValueError):
            pass
    pl_medio_f = float(pl_medio)
    if pl_medio_f <= 0:
        return None
    return float(ll_ytd) * fator / pl_medio_f


def recalcular_metricas_derivadas(dados_periodos):
    """Recalcula métricas derivadas para dados carregados do cache.

    SEMPRE recalcula as métricas para garantir que estejam corretas,
    mesmo que a coluna já exista (pode ter valores NaN de cache antigo).
    """
    if not dados_periodos:
        return dados_periodos

    # Mapeamento de nomes antigos para novos
    RENOMEAR_COLUNAS = {
        'Lucro Líquido': 'Lucro Líquido Acumulado YTD',
        'ROE An. (%)': 'ROE Ac. YTD an. (%)',
        'Crédito/PL': 'Carteira de Crédito Bruta / PL',
        'Crédito/PL (%)': 'Carteira de Crédito Bruta / PL',
        'Crédito/Captações (%)': 'Carteira de Crédito/Core Funding (%)',
    }

    # Colunas obsoletas a serem removidas
    COLUNAS_OBSOLETAS = ['Risco/Retorno', 'Funding Gap (%)']

    dados_atualizados = {}
    for periodo, df in dados_periodos.items():
        df_atualizado = df.copy()

        # Renomear colunas antigas para novos nomes
        colunas_para_renomear = {
            old: new for old, new in RENOMEAR_COLUNAS.items()
            if old in df_atualizado.columns and new not in df_atualizado.columns
        }
        if colunas_para_renomear:
            df_atualizado = df_atualizado.rename(columns=colunas_para_renomear)

        # Remover colunas obsoletas
        colunas_remover = [col for col in COLUNAS_OBSOLETAS if col in df_atualizado.columns]
        if colunas_remover:
            df_atualizado = df_atualizado.drop(columns=colunas_remover)

        # Extrair mês do período para cálculo do fator de anualização
        periodo_str = None
        if 'Período' in df_atualizado.columns and len(df_atualizado) > 0:
            periodo_str = df_atualizado['Período'].iloc[0]
        mes = _extrair_mes_periodo(periodo_str, periodo)
        if mes is None:
            mes = 12

        # ROE Anualizado com PL Médio - SEMPRE recalcular
        # Fórmula: (LL_YTD × fator) / ((PL_t + PL_Dez_ano_anterior) / 2)
        # Se PL médio <= 0 ou dados faltantes → N/A.
        #
        # IMPORTANTE: o ajuste/normalização de LL (YTD consistente e trimestralização)
        # é aplicado no DataFrame consolidado em _normalizar_lucro_liquido().
        # Aqui usamos o valor já disponível da coluna para cálculo do ROE.
        if "Lucro Líquido Acumulado YTD" in df_atualizado.columns and "Patrimônio Líquido" in df_atualizado.columns:
            ll_col = "Lucro Líquido Acumulado YTD"
            pl_col = "Patrimônio Líquido"
            ll_ytd = df_atualizado[ll_col].copy()

            # PL médio: (PL_t + PL_Dez_ano_anterior) / 2
            pl_t = df_atualizado[pl_col].copy()
            pl_dez_anterior = pd.Series(np.nan, index=df_atualizado.index)
            parsed_per = _parse_periodo(periodo_str) if periodo_str else _parse_periodo(periodo)
            if parsed_per and "Instituição" in df_atualizado.columns:
                per_dez = _periodo_dez_ano_anterior(periodo_str or periodo)
                df_dez = dados_atualizados.get(per_dez, dados_periodos.get(per_dez)) if per_dez else None
                if df_dez is not None and pl_col in df_dez.columns and "Instituição" in df_dez.columns:
                    df_dez_dedup = df_dez.drop_duplicates(subset=["Instituição"], keep="first")
                    pl_dez_anterior = df_atualizado["Instituição"].map(
                        df_dez_dedup.set_index("Instituição")[pl_col]
                    )

            df_atualizado["ROE Ac. YTD an. (%)"] = _calcular_roe_anualizado(
                ll_ytd, pl_t, pl_dez_anterior, mes
            )
            # Nome canônico preferido na UI e para consumo transversal.
            df_atualizado["ROE Ac. Anualizado (%)"] = df_atualizado["ROE Ac. YTD an. (%)"]
            # Persistir valor de LL utilizado no cálculo do ROE para uso downstream
            df_atualizado[ll_col] = ll_ytd

        # Carteira de Crédito Bruta / PL - SEMPRE recalcular
        base_credito_col = "Carteira de Crédito Bruta" if "Carteira de Crédito Bruta" in df_atualizado.columns else "Carteira de Crédito"
        if base_credito_col in df_atualizado.columns and "Patrimônio Líquido" in df_atualizado.columns:
            serie_credito = pd.to_numeric(df_atualizado[base_credito_col], errors="coerce")
            df_atualizado["Carteira de Crédito Bruta / PL"] = (
                serie_credito /
                df_atualizado["Patrimônio Líquido"].replace(0, np.nan)
            )
            df_atualizado["Crédito/PL (%)"] = df_atualizado["Carteira de Crédito Bruta / PL"]

        # Carteira/Core Funding - SEMPRE recalcular (base carteira bruta quando disponível)
        if base_credito_col in df_atualizado.columns and "Core Funding" in df_atualizado.columns:
            serie_credito = pd.to_numeric(df_atualizado[base_credito_col], errors="coerce")
            df_atualizado["Carteira de Crédito/Core Funding (%)"] = (
                serie_credito /
                df_atualizado["Core Funding"].replace(0, np.nan)
            )
            df_atualizado["Crédito/Captações (%)"] = df_atualizado["Carteira de Crédito/Core Funding (%)"]

        # Crédito/Ativo (%) - SEMPRE recalcular (base carteira bruta quando disponível)
        if base_credito_col in df_atualizado.columns and "Ativo Total" in df_atualizado.columns:
            serie_credito = pd.to_numeric(df_atualizado[base_credito_col], errors="coerce")
            df_atualizado["Crédito/Ativo (%)"] = (
                serie_credito /
                df_atualizado["Ativo Total"].replace(0, np.nan)
            )

        # Migrar nome antigo Carteira/Ativo (%) para Crédito/Ativo (%) se existir
        if "Carteira/Ativo (%)" in df_atualizado.columns and "Crédito/Ativo (%)" not in df_atualizado.columns:
            df_atualizado["Crédito/Ativo (%)"] = df_atualizado["Carteira/Ativo (%)"]

        # Normalizar índices percentuais para base decimal (0-1).
        # O cache (parquet/pickle) pode conter valores em 0-100 (API bruta)
        # ou em 0-1 (extrator normalizado). Forçar sempre 0-1.
        for _col_pct in (
            "Índice de Basileia",
            "Índice de Basileia Total",
            "Índice de Imobilização",
            "Índice de Capital Principal",
            "Índice de Capital Principal (CET1)",
        ):
            if _col_pct in df_atualizado.columns:
                df_atualizado[_col_pct] = _normalizar_indice_para_decimal(df_atualizado[_col_pct])

        if "ROE Ac. Anualizado (%)" not in df_atualizado.columns and "ROE Ac. YTD an. (%)" in df_atualizado.columns:
            df_atualizado["ROE Ac. Anualizado (%)"] = df_atualizado["ROE Ac. YTD an. (%)"]

        dados_atualizados[periodo] = df_atualizado

    return dados_atualizados


def _sincronizar_roe_anualizado(dados_periodos: dict) -> dict:
    """Recalcula e padroniza ROE Ac. Anualizado (%) em todos os períodos.

    Usa a mesma fórmula econômica aplicada em peers para garantir consistência
    entre Scatter, Rankings e Peers com a mesma base de LL YTD e PL médio.
    """
    if not dados_periodos:
        return dados_periodos

    periodos_ordenados = ordenar_periodos(list(dados_periodos.keys()), reverso=False)
    dados_out = {}

    for periodo in periodos_ordenados:
        df_periodo = dados_periodos.get(periodo)
        if df_periodo is None or df_periodo.empty:
            dados_out[periodo] = df_periodo
            continue

        df_atualizado = df_periodo.copy()
        if {"Lucro Líquido Acumulado YTD", "Patrimônio Líquido", "Instituição"}.issubset(df_atualizado.columns):
            periodo_str = None
            if 'Período' in df_atualizado.columns and len(df_atualizado) > 0:
                periodo_str = df_atualizado['Período'].iloc[0]
            mes = _extrair_mes_periodo(periodo_str, periodo)
            if mes is None:
                mes = 12

            ll_ytd = pd.to_numeric(df_atualizado["Lucro Líquido Acumulado YTD"], errors="coerce")
            pl_t = pd.to_numeric(df_atualizado["Patrimônio Líquido"], errors="coerce")
            pl_dez_anterior = pd.Series(np.nan, index=df_atualizado.index)

            parsed_per = _parse_periodo(periodo_str) if periodo_str else _parse_periodo(periodo)
            if parsed_per:
                per_dez = _periodo_dez_ano_anterior(periodo_str or periodo)
                df_dez = dados_out.get(per_dez, dados_periodos.get(per_dez)) if per_dez else None
                if df_dez is not None and not df_dez.empty and {"Instituição", "Patrimônio Líquido"}.issubset(df_dez.columns):
                    df_dez_dedup = df_dez.drop_duplicates(subset=["Instituição"], keep="first")
                    pl_dez_anterior = df_atualizado["Instituição"].map(
                        pd.to_numeric(df_dez_dedup.set_index("Instituição")["Patrimônio Líquido"], errors="coerce")
                    )

            roe = _calcular_roe_anualizado(ll_ytd, pl_t, pl_dez_anterior, mes)
            df_atualizado["ROE Ac. Anualizado (%)"] = roe
            df_atualizado["ROE Ac. YTD an. (%)"] = roe

        dados_out[periodo] = df_atualizado

    return dados_out


def _extrair_mes_periodo(periodo_preferencial: Optional[str], periodo_fallback: Optional[str]) -> Optional[int]:
    for periodo_raw in (periodo_preferencial, periodo_fallback):
        if not periodo_raw:
            continue
        periodo_str = str(periodo_raw)
        if "/" in periodo_str:
            parte = periodo_str.split("/")[0].strip()
            if parte.isdigit():
                parte_int = int(parte)
                if 1 <= parte_int <= 4:
                    return {1: 3, 2: 6, 3: 9, 4: 12}.get(parte_int)
                if 1 <= parte_int <= 12:
                    return parte_int
        if periodo_str.isdigit() and len(periodo_str) >= 6:
            mes = periodo_str[4:6]
            if mes.isdigit():
                return int(mes)
    return None

# Variáveis de capital que serão mescladas com os dados principais

def normalizar_colunas_capital(df_capital: pd.DataFrame) -> pd.DataFrame:
    mapa_colunas = {
        'Capital Principal': ['Capital Principal', 'Capital Principal para Comparação com RWA (a)'],
        'RWA Total': [
            'RWA Total',
            'Ativos Ponderados pelo Risco (RWA) (j) = (f) + (g) + (h) + (i)',
            'Ativos Ponderados pelo Risco (RWA) (j)',
            'Ativos Ponderados pelo Risco (RWA) (i) = (f) + (g) + (h)',
            'Ativos Ponderados pelo Risco (RWA) (i)',
            'RWA',
        ],
    }
    df_capital = df_capital.copy()
    for nome_padrao, alternativas in mapa_colunas.items():
        if nome_padrao in df_capital.columns:
            continue
        alternativa = next((col for col in alternativas if col in df_capital.columns), None)
        if alternativa:
            df_capital = df_capital.rename(columns={alternativa: nome_padrao})
    return df_capital


def ler_info_cache():
    cache_manager = get_cache_manager()
    cache = cache_manager.get_cache("principal") if cache_manager else None
    if not cache or not cache.arquivo_metadata.exists():
        return None

    try:
        metadata = json.loads(cache.arquivo_metadata.read_text())
    except Exception:
        return None

    linhas = []
    if metadata.get("timestamp_salvamento"):
        try:
            ts = datetime.fromisoformat(metadata["timestamp_salvamento"])
            linhas.append(f"Última extração: {ts.strftime('%d/%m/%Y %H:%M')}")
        except ValueError:
            linhas.append(f"Última extração: {metadata['timestamp_salvamento']}")

    if metadata.get("total_periodos") is not None:
        linhas.append(f"Total de períodos: {metadata.get('total_periodos')}")

    if metadata.get("fonte"):
        linhas.append(f"Fonte: {metadata.get('fonte')}")

    return "\n".join(linhas) if linhas else None

def forcar_recarregar_cache():
    """Força o recarregamento do cache do disco, ignorando session_state."""
    dados = carregar_cache()
    if dados:
        dados = recalcular_metricas_derivadas(dados)
        if 'dict_aliases' in st.session_state:
            mapa_codigos = None
            periodos_disponiveis = sorted(dados.keys())
            if periodos_disponiveis:
                mapa_codigos = construir_mapa_codinst(periodos_disponiveis[-1])
            dados = aplicar_aliases_em_periodos(
                dados,
                st.session_state['dict_aliases'],
                mapa_codigos=mapa_codigos,
            )
        st.session_state['dados_periodos'] = dados
        st.session_state['cache_fonte'] = 'local (recarregado)'
        return True
    return False


def _get_sgs_credit_cache(cache_manager=None):
    """Registra o cache SGS também em processos Streamlit mantidos após hot reload."""
    manager = cache_manager or get_cache_manager()
    if manager is not None and manager.get_cache("mercado_imobiliario") is None:
        from utils.ifdata_cache.mercado_imobiliario import MercadoImobiliarioCache
        manager.registrar(MercadoImobiliarioCache(manager.base_dir))
    cache = manager.get_cache("mercado_credito_sgs") if manager else None
    if cache is None:
        from utils.ifdata_cache.sgs_credit import SGSCreditCache

        cache = SGSCreditCache(Path.cwd())
        if manager is not None:
            manager.registrar(cache)
    return cache


def _expected_periods_publicacao(
    cache_manager: CacheManager,
    tipo_cache: str,
    periodos: Optional[Iterable[str]] = None,
) -> dict[str, str]:
    valores = [str(periodo).strip() for periodo in (periodos or []) if str(periodo or "").strip()]
    info = cache_manager.info(tipo_cache) if cache_manager else {}
    valores.extend(str(periodo).strip() for periodo in (info.get("periodos") or []) if str(periodo or "").strip())

    periodo_final = max_period_from_values(valores)
    if not periodo_final:
        return {}

    if tipo_cache in {"bloprudencial", "cosif_4010", "mercado_credito_sgs", "mercado_imobiliario"}:
        return {"monthly": str(periodo_final)}
    periodo_ref = str(periodo_final).replace("/", "")
    if len(periodo_ref) >= 6 and periodo_ref[-2:] in {"03", "06", "09", "12"}:
        return {"quarterly": str(periodo_final)}
    return {}


def _resumo_publicacao_consistente(tipo_cache: str) -> str:
    targets = get_postprocess_targets([tipo_cache])
    dependentes = [cache_name for cache_name in targets if cache_name != tipo_cache]
    if not dependentes:
        return "Publicação direta do cache selecionado + `manifest.json`."
    return (
        f"Publicação consistente: `{tipo_cache}` + {', '.join(f'`{cache_name}`' for cache_name in dependentes)} "
        "quando a materialização e os gates estiverem válidos."
    )


def _publicar_bundle_release(
    cache_manager: CacheManager,
    *,
    caches_selecionados: Iterable[str],
    gh_token: Optional[str],
    expected_periods: Optional[Mapping[str, str]] = None,
    materialization_details: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Tuple[bool, str, dict]:
    selected = list(dict.fromkeys(str(cache_name).strip() for cache_name in caches_selecionados if str(cache_name or "").strip()))
    if not selected:
        return False, "nenhum cache selecionado para publicação.", {}

    release_cfg = _release_config_app()
    if selected == ["cosif_4010"]:
        from dataclasses import replace
        cache_4010 = cache_manager.get_cache("cosif_4010")
        release_cfg = replace(release_cfg, tag=cache_4010.release_tag,
                              release_base_url=cache_4010.config.github_url_base,
                              tag_source="cosif_4010")
    ok_validacao, msg_validacao = _validar_token_release_github(release_cfg.repo, gh_token, tag=release_cfg.tag)
    if not ok_validacao:
        return False, msg_validacao, {}

    try:
        with mutation_lock(cache_manager.base_dir, owner={"label": "publicação de bases"}):
            manifest_path, manifest_payload, publishable_caches, assets = prepare_release_publication(
                cache_manager, selected_caches=selected,
                release_config=release_cfg, expected_periods=expected_periods,
                materialization_details=materialization_details, token=gh_token,
            )
            upload_result = upload_release_assets(
                repo=release_cfg.repo, tag=release_cfg.tag, assets=assets,
                token=str(gh_token or "").strip(), base_dir=cache_manager.base_dir,
                expected_sha256={item["name"]: item["sha256"]
                                 for item in manifest_payload["publication_assets"]},
            )
    except Exception as exc:
        return False, f"falha ao publicar bundle: {exc}", {"selected": selected}
    return True, (
        f"bundle publicado e verificado em {release_cfg.repo}@{release_cfg.tag}: "
        f"{', '.join(publishable_caches)} + manifest.json"
    ), {
        "manifest_path": str(manifest_path), "manifest": manifest_payload,
        "selected": selected, "published_caches": publishable_caches,
        "skipped_targets": [], "assets": upload_result.get("assets", []),
        "activation_confirmed": False,
    }


def _materializar_dependencias_publicacao(
    cache_manager: CacheManager,
    *,
    tipo_cache: str,
) -> list[dict]:
    return materialize_for_publication(
        cache_manager,
        cache_names=[tipo_cache],
        base_dir=cache_manager.base_dir if cache_manager else None,
        force=True,
        save_bundled=False,
    )


def _render_materialization_details(details: Sequence[Mapping[str, Any]]) -> None:
    if not details:
        st.caption("Nenhum cache derivado/curado precisa ser recalculado para esta seleção.")
        return

    for item in details:
        cache_name = str(item.get("cache") or "-")
        status = str(item.get("status") or "desconhecido").upper()
        message = str(item.get("message") or "")
        prefix = "OK" if status == "OK" else "ERRO"
        st.caption(f"{prefix} | `{cache_name}`: {message}")


def _runbook_atualizacao_seq_rows() -> list[dict[str, str]]:
    return [
        {
            "Ordem": "1",
            "Etapa": "Bases trimestrais",
            "Caches": "principal, capital, ativo, passivo, dre",
            "Regra": "Atualizar tudo até o mesmo período final antes de derivar qualquer cache curado.",
        },
        {
            "Ordem": "2",
            "Etapa": "Carteiras",
            "Caches": "carteira_pf, carteira_pj, carteira_instrumentos",
            "Regra": "Usar incremental por padrão. Janela suportada começa em 1/2025 (202503).",
        },
        {
            "Ordem": "3",
            "Etapa": "Base individual",
            "Caches": "principal_individual, dre_individual",
            "Regra": "Necessária para DRE individual e para derived_metrics_individual.",
        },
        {
            "Ordem": "4",
            "Etapa": "Mensal prudencial",
            "Caches": "bloprudencial",
            "Regra": "Atualizar a competência final do trimestre; persistir o parquet antes de materializar.",
        },
        {
            "Ordem": "5",
            "Etapa": "Derivação final",
            "Caches": "derived_metrics, derived_metrics_individual, critical_screens",
            "Regra": "Rodar só depois de todas as bases estarem salvas localmente e alinhadas.",
        },
        {
            "Ordem": "6",
            "Etapa": "Validação e publicação",
            "Caches": "manifest + release assets",
            "Regra": "Publicar apenas com os gates verdes no mesmo período alvo.",
        },
    ]


def _runbook_atualizacao_ritmo_rows() -> list[dict[str, str]]:
    return [
        {
            "Evento": "Saiu IFData trimestral novo",
            "Frequência": "1x por trimestre",
            "Ação": "Atualizar bases trimestrais, carteiras, bases individuais, bloprudencial do mês final, derivar e publicar.",
        },
        {
            "Evento": "Saiu BLOPRUDENCIAL mensal novo",
            "Frequência": "Mensal, se necessário",
            "Ação": "Atualizar bloprudencial. Se quiser refletir isso em Snapshot/Peers do trimestre corrente, rematerializar critical_screens.",
        },
        {
            "Evento": "Falhou só a publicação",
            "Frequência": "Sob demanda",
            "Ação": "Não reextrair. Validar gates e repetir apenas a publicação manual.",
        },
        {
            "Evento": "Precisa corrigir período antigo",
            "Frequência": "Sob demanda",
            "Ação": "Preferir incremental focado. Usar overwrite só para rebuild controlado do cache.",
        },
    ]


def _runbook_atualizacao_crash_rows() -> list[dict[str, str]]:
    return [
        {
            "Sintoma": "Snapshot/Peers continuam antigos",
            "Causa provável": "critical_screens não foi rematerializado após atualizar bases.",
            "Resposta": "Salvar todas as bases localmente, persistir bloprudencial e materializar critical_screens no fim.",
        },
        {
            "Sintoma": "Rankings ou Scatter quebram com períodos diferentes",
            "Causa provável": "principal/capital/dre estão desalinhados.",
            "Resposta": "Não publicar. Atualizar os caches faltantes até o mesmo período máximo e rerodar os derivados.",
        },
        {
            "Sintoma": "Carteira PF/PJ/4.966 falha no overwrite histórico",
            "Causa provável": "janela começou antes de 1/2025 (202503), quando esses relatórios ainda não existiam.",
            "Resposta": "Usar incremental ou limitar a janela ao suporte real do relatório.",
        },
        {
            "Sintoma": "FGC/FGCoop funciona localmente e quebra após restart/deploy",
            "Causa provável": "bloprudencial ficou só no bruto local ou só em sessão.",
            "Resposta": "Persistir `bloprudencial` no cache manager e publicar o pacote final.",
        },
        {
            "Sintoma": "DRE individual some",
            "Causa provável": "principal_individual e dre_individual ausentes ou antigos.",
            "Resposta": "Atualizar ambos e deixar derived_metrics_individual ser recalculado.",
        },
        {
            "Sintoma": "Publicação sobe, mas produção continua antiga",
            "Causa provável": "release/tag errados, token ruim ou caches só locais.",
            "Resposta": "Checar repo/tag/token, manifesto global e se ainda há itens 'Somente local'.",
        },
    ]


def _render_runbook_atualizar_base(
    *,
    runtime_gates: Mapping[str, Mapping[str, Any]],
    total_efemero: int,
    release_cfg,
) -> None:
    gates_ok = sum(1 for gate in runtime_gates.values() if gate.get("success"))
    total_gates = len(runtime_gates)

    st.markdown("### Runbook Operacional")
    st.info(
        "Regra de ouro: atualize bases primeiro, derive/publice só no fim. "
        "Se os gates não fecharem no mesmo período, a atualização ainda não terminou."
    )

    col_g1, col_g2, col_g3 = st.columns(3)
    with col_g1:
        st.metric("Gates verdes", f"{gates_ok}/{total_gates}")
    with col_g2:
        st.metric("Somente local", total_efemero)
    with col_g3:
        st.metric("Release alvo", release_cfg.tag)

    with st.expander("sequência recomendada", expanded=True):
        st.dataframe(pd.DataFrame(_runbook_atualizacao_seq_rows()), width="stretch", hide_index=True)
        st.caption("Fluxo seguro: bases -> mensal prudencial -> derivados/curado -> validação -> publicação.")

    with st.expander("ritmo recomendado", expanded=False):
        st.dataframe(pd.DataFrame(_runbook_atualizacao_ritmo_rows()), width="stretch", hide_index=True)

    with st.expander("crashes comuns e resposta rápida", expanded=False):
        st.dataframe(pd.DataFrame(_runbook_atualizacao_crash_rows()), width="stretch", hide_index=True)

    with st.expander("definição de pronto", expanded=False):
        st.markdown(
            "\n".join(
                [
                    "- Todos os gates críticos em `OK` no mesmo período-alvo.",
                    "- Nenhum cache crítico apenas em `Somente local` antes do publish final.",
                    "- `critical_screens` materializado depois das bases e do `bloprudencial`.",
                    "- `principal`, `capital`, `dre` e derivados apontando para o mesmo período máximo.",
                    "- Release/tag corretos e `manifest.json` acessível no destino.",
                ]
            )
        )
        for gate_key, gate in runtime_gates.items():
            status_txt = "OK" if gate.get("success") else "ERRO"
            st.caption(f"{status_txt} | {gate.get('label')}: {gate.get('message')}")


def upload_cache_github(cache_manager: CacheManager, tipo_cache: str, gh_token: str = None) -> Tuple[bool, str]:
    """Publica somente o cache selecionado + manifest via API do GitHub."""
    sucesso, mensagem, _ = _publicar_bundle_release(
        cache_manager,
        caches_selecionados=[tipo_cache],
        gh_token=gh_token,
        expected_periods=_expected_periods_publicacao(cache_manager, tipo_cache),
        materialization_details=[],
    )
    return sucesso, mensagem


# FIX PROBLEMA 3: Normalização de nomes de instituições
def normalizar_nome_instituicao(nome):
    """Normaliza nome removendo espaços extras e convertendo para uppercase."""
    if pd.isna(nome):
        return ""
    return " ".join(str(nome).split()).upper()


def _carregar_pares_instituicoes_para_diagnostico(cache_obj, *, batch_size: int = 65_536):
    """Compatibilidade local para o leitor projetado e testável do cache."""
    return load_institution_pairs_for_diagnostic(cache_obj, batch_size=batch_size)


def _diagnostico_mapeamento_instituicoes(
    cache_manager,
    df_aliases: Optional[pd.DataFrame],
) -> dict:
    """Audita nomenclatura canônica por código sem dependência de Alias local."""
    _ = df_aliases
    if cache_manager is None:
        return {
            "status": "sem_cache_manager",
            "cobertura_pct": 0.0,
            "total_codigos_cache": 0,
            "total_codigos_alias": 0,
            "conflitos_alias": pd.DataFrame(),
            "sem_alias": pd.DataFrame(),
            "divergencias_nome": pd.DataFrame(),
            "placeholder_if": pd.DataFrame(),
            "detalhes_cache": pd.DataFrame(),
        }

    catalog_map = build_institution_to_conglomerate_map(APP_DIR)
    cache_catalogo = []
    detalhes_cache = []
    for cache_tipo in ["principal", "capital", "ativo", "passivo", "dre", "bloprudencial"]:
        cache_obj = cache_manager.get_cache(cache_tipo)
        df_cache, col_cod, col_inst, detalhe = _carregar_pares_instituicoes_para_diagnostico(cache_obj)
        detalhes_cache.append({"cache": cache_tipo, **detalhe})
        if df_cache.empty or not col_cod or not col_inst:
            continue
        base = df_cache.copy()
        base[col_cod] = pd.to_numeric(base[col_cod], errors="coerce")
        base = base.dropna(subset=[col_cod]).copy()
        if base.empty:
            continue
        base["cod_inst"] = base[col_cod].astype(int)
        base["nome_cache"] = base[col_inst].astype(str)
        base["nome_canonico"] = base["nome_cache"].apply(
            lambda nome: canonicalize_institution_name(nome, catalog_map=catalog_map)
        )
        base["cache"] = cache_tipo
        cache_catalogo.append(base[["cache", "cod_inst", "nome_cache", "nome_canonico"]].drop_duplicates())

    if not cache_catalogo:
        return {
            "status": "sem_coluna_codigo",
            "cobertura_pct": 0.0,
            "total_codigos_cache": 0,
            "total_codigos_alias": 0,
            "conflitos_alias": pd.DataFrame(),
            "sem_alias": pd.DataFrame(),
            "divergencias_nome": pd.DataFrame(),
            "placeholder_if": pd.DataFrame(),
            "detalhes_cache": pd.DataFrame(detalhes_cache),
        }

    df_catalogo = pd.concat(cache_catalogo, ignore_index=True).drop_duplicates()
    codigos_catalogo = set(df_catalogo["cod_inst"].dropna().astype(int).tolist())
    placeholder_if = df_catalogo[
        df_catalogo["nome_cache"].astype(str).str.contains(r"^\[IF\s+[A-Za-z0-9]+\]$", regex=True, na=False)
    ].copy()
    codigos_resolvidos = set(
        df_catalogo.loc[~df_catalogo["cod_inst"].isin(set(placeholder_if["cod_inst"].tolist())), "cod_inst"]
        .dropna()
        .astype(int)
        .tolist()
    )
    cobertura = (len(codigos_resolvidos) / len(codigos_catalogo) * 100) if codigos_catalogo else 0.0

    conflitos_alias = (
        df_catalogo.dropna(subset=["nome_canonico"])
        .groupby("nome_canonico", as_index=False)["cod_inst"]
        .nunique()
        .query("cod_inst > 1")
        .rename(columns={"nome_canonico": "nome_canonico", "cod_inst": "qtd_codigos"})
        .sort_values("qtd_codigos", ascending=False)
    )
    if not conflitos_alias.empty:
        amostra_codigos = (
            df_catalogo.groupby("nome_canonico")["cod_inst"]
            .apply(lambda s: " | ".join(str(v) for v in sorted(set(s.astype(int)))[:5]))
            .reset_index(name="amostra_codigos")
        )
        conflitos_alias = conflitos_alias.merge(amostra_codigos, on="nome_canonico", how="left")

    sem_alias = (
        placeholder_if[["cache", "cod_inst", "nome_cache"]]
        .drop_duplicates()
        .sort_values(["cache", "nome_cache"])
        .reset_index(drop=True)
    )

    divergencias_nome = (
        df_catalogo.groupby("cod_inst", as_index=False)["nome_cache"]
            .nunique()
        .query("nome_cache > 1")
        .rename(columns={"nome_cache": "qtd_nomes"})
        .sort_values("qtd_nomes", ascending=False)
    )
    if not divergencias_nome.empty:
        nomes_por_cod = (
            df_catalogo.groupby("cod_inst")["nome_cache"]
            .apply(lambda s: " | ".join(sorted(set(s.astype(str)))[:5]))
            .reset_index(name="amostra_nomes")
        )
        divergencias_nome = divergencias_nome.merge(nomes_por_cod, on="cod_inst", how="left")

    return {
        "status": "ok",
        "cobertura_pct": cobertura,
        "total_codigos_cache": len(codigos_catalogo),
        "total_codigos_alias": len(codigos_resolvidos),
        "conflitos_alias": conflitos_alias,
        "sem_alias": sem_alias,
        "divergencias_nome": divergencias_nome,
        "placeholder_if": placeholder_if,
        "detalhes_cache": pd.DataFrame(detalhes_cache),
    }


def aplicar_aliases_em_periodos(dados_periodos, dict_aliases, mapa_codigos=None):
    _ = (dict_aliases, mapa_codigos)
    return dados_periodos


def resolver_nomes_instituicoes_capital(df_capital, dict_aliases, df_aliases=None, dados_periodos=None):
    """Resolve placeholders do capital para nome oficial/canônico da instituição."""
    _ = (dict_aliases, df_aliases)
    if df_capital is None or df_capital.empty:
        return df_capital

    if "Instituição" not in df_capital.columns:
        return df_capital

    extra_frames = list(dados_periodos.values()) if dados_periodos else []
    return canonicalize_institution_dataframe(
        df_capital,
        catalog_map=build_institution_to_conglomerate_map(APP_DIR),
        base_dir=APP_DIR,
        extra_frames=extra_frames,
    )


def normalizar_codigo_cor(cor_valor):
    if pd.isna(cor_valor):
        return None

    if isinstance(cor_valor, (int, np.integer)):
        cor_str = f"{int(cor_valor):06X}"
    elif isinstance(cor_valor, (float, np.floating)) and float(cor_valor).is_integer():
        cor_str = f"{int(cor_valor):06X}"
    else:
        cor_str = str(cor_valor).strip().upper()
        if cor_str.startswith('#'):
            cor_str = cor_str[1:]
        cor_str = cor_str.replace(" ", "")

    if len(cor_str) < 6:
        cor_str = cor_str.zfill(6)

    if len(cor_str) == 6 and all(c in '0123456789ABCDEF' for c in cor_str):
        return f"#{cor_str}"

    return None

# FIX PROBLEMA 3: Carregamento correto de cores com normalização


def _normalizar_texto_sem_acento(valor: str) -> str:
    txt = unicodedata.normalize("NFKD", str(valor or ""))
    txt = "".join(ch for ch in txt if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", txt).strip().upper()


TZ_BRASILIA = ZoneInfo("America/Sao_Paulo")


def _agora_brasilia() -> datetime:
    """Retorna timestamp timezone-aware em Horário de Brasília (GMT-3)."""
    return datetime.now(TZ_BRASILIA)


def _classificar_prioridade_cargo_estatutario(cargo: str) -> int:
    """Classifica cargos para ordenação: Presidente -> Vice-Presidente -> Demais."""
    cargo_norm = _normalizar_texto_sem_acento(cargo)
    cargo_norm = re.sub(r"[^A-Z0-9\s]", " ", cargo_norm)
    cargo_norm = re.sub(r"\s+", " ", cargo_norm).strip()

    # Estratégia 1: normalização + padrões genéricos robustos
    if re.search(r"\bVICE\s*PRESIDENTE(S)?\b", cargo_norm):
        return 1
    if re.search(r"\bPRESIDENTE\b", cargo_norm):
        return 0
    return 2


def _ordenar_cargos_estatutarios(df_orgaos: pd.DataFrame) -> pd.DataFrame:
    """Aplica ordenação prioritária por cargo mantendo ordem BACEN para demais."""
    if df_orgaos.empty or "Cargo" not in df_orgaos.columns:
        return df_orgaos

    df_ord = df_orgaos.copy()
    df_ord["_ordem_bacen"] = range(len(df_ord))
    df_ord["_prioridade_cargo"] = df_ord["Cargo"].astype(str).apply(_classificar_prioridade_cargo_estatutario)
    df_ord = df_ord.sort_values(["_prioridade_cargo", "_ordem_bacen"]).drop(columns=["_prioridade_cargo", "_ordem_bacen"])
    return df_ord.reset_index(drop=True)


def obter_aliases_orgaos() -> pd.DataFrame:
    """Compatibilidade: a aba passa a operar apenas com nome oficial."""
    return pd.DataFrame(columns=["Instituição", "Alias Banco", "Cor", "Código Cor"])


def _parsear_conglomerados_csv(texto: str) -> list[dict]:
    blocos = re.split(r"(?=Conglomerado)", texto, flags=re.IGNORECASE)
    resultados = []
    for bloco in blocos:
        bloco_limpo = " ".join(bloco.split())
        if not bloco_limpo:
            continue

        cod_match = re.search(r"CDIGO\D*(\d{4,8})", bloco_limpo, flags=re.IGNORECASE)
        nome_match = re.search(r"NOME\s*(.*?)\s*TIPO", bloco_limpo, flags=re.IGNORECASE)
        if not cod_match:
            continue

        codigo = int(cod_match.group(1))
        nome = nome_match.group(1).strip(" -") if nome_match else "SEM NOME"
        participacoes = []

        for part in re.finditer(
            r"CNPJ\D*([0-9]{8,14})\s*(.*?)\s*(LIDER|PARTICIPANTE)",
            bloco_limpo,
            flags=re.IGNORECASE,
        ):
            cnpj = part.group(1).zfill(14)
            nome_inst = re.sub(r"\s+", " ", part.group(2)).strip(" -")
            condicao = _normalizar_texto_sem_acento(part.group(3))
            participacoes.append({"cnpj": cnpj, "nome": nome_inst, "condicao": condicao})

        resultados.append({"codigo": codigo, "nome": nome, "participacoes": participacoes})
    return resultados


def _carregar_conglomerados_bloprudencial_fallback() -> list[dict]:
    """Monta lista de conglomerados a partir dos CSVs BLOPRUDENCIAL de reserva."""
    candidatos = sorted((APP_DIR / "data" / "bundled" / "conglomerados_reserva").glob("*BLOPRUDENCIAL*.CSV"), reverse=True)
    if not candidatos:
        return []

    conglomerados = {}
    for caminho in candidatos:
        try:
            with caminho.open("r", encoding="latin1", errors="ignore") as fp:
                for linha in fp:
                    if not linha or linha.startswith("Balancete") or linha.startswith("Data de geracao") or linha.startswith("Fonte:"):
                        continue
                    if linha.startswith("#"):
                        continue

                    partes = [p.strip() for p in linha.split(";")]
                    if len(partes) < 7:
                        continue

                    cnpj = re.sub(r"\D", "", partes[2]).zfill(14)
                    nome_inst = partes[4].strip()
                    cod_congl = partes[5].strip()
                    nome_congl = partes[6].strip()
                    if not cod_congl or not nome_congl:
                        continue

                    codigo = re.sub(r"\D", "", cod_congl)
                    if not codigo:
                        continue

                    chave = codigo
                    if chave not in conglomerados:
                        conglomerados[chave] = {
                            "codigo": int(codigo),
                            "nome": nome_congl,
                            "participacoes": [],
                        }

                    if cnpj and nome_inst:
                        reg = {"cnpj": cnpj, "nome": nome_inst, "condicao": "PARTICIPANTE"}
                        if reg not in conglomerados[chave]["participacoes"]:
                            conglomerados[chave]["participacoes"].append(reg)
        except Exception:
            continue

    resultado = sorted(conglomerados.values(), key=lambda x: x.get("codigo", 0))
    for item in resultado:
        if item.get("participacoes"):
            item["participacoes"][0]["condicao"] = "LIDER"
    return resultado


@revision_cache_data(ttl=3600, show_spinner=False)
def carregar_conglomerados() -> list[dict]:
    """Carrega conglomerados com fallback progressivo (CSV local -> API -> BLOPRUDENCIAL)."""
    arquivo_local = APP_DIR / "conglomerados.csv"
    if arquivo_local.exists():
        conteudo = arquivo_local.read_text(encoding="utf-8", errors="ignore")
        dados_csv = _parsear_conglomerados_csv(conteudo)
        if dados_csv:
            return dados_csv

    url = "https://www3.bcb.gov.br/informes/rest/conglomerados"
    headers = {
        "Accept": "application/json, text/plain, */*",
        "User-Agent": "Mozilla/5.0",
    }

    for metodo in ("GET", "POST"):
        try:
            resposta = requests.request(metodo, url, timeout=40, headers=headers)
            if resposta.status_code == 405:
                continue
            resposta.raise_for_status()
            payload = json.loads(resposta.text)
            dados_api = payload.get("content", []) if isinstance(payload, dict) else payload
            if dados_api:
                return dados_api
        except Exception:
            continue

    fallback = _carregar_conglomerados_bloprudencial_fallback()
    if fallback:
        return fallback

    raise RuntimeError("Não foi possível carregar conglomerados (CSV local, API ou BLOPRUDENCIAL).")


PADROES_RUIDO_ORGAOS = (
    "HTTP://", "HTTPS://", "WWW.", "CEP", "ENDERECO", "LOGRADOURO", "BAIRRO", "CIDADE", "PAIS", "UF"
)


def _texto_parece_ruido(texto: str) -> bool:
    txt = _normalizar_texto_sem_acento(texto)
    if not txt:
        return True
    if any(p in txt for p in PADROES_RUIDO_ORGAOS):
        return True
    if re.fullmatch(r"[0-9\-\s/]{6,}", txt):
        return True
    return False


def _nome_pessoa_valido(nome: str) -> bool:
    nome_norm = _normalizar_texto_sem_acento(nome)
    if _texto_parece_ruido(nome_norm):
        return False
    tokens = [t for t in nome_norm.split() if t]
    if len(tokens) < 2:
        return False
    if any(tok in {"S/A", "LTDA", "BRASIL", "AUTORIZADA", "ATIVIDADE"} for tok in tokens):
        return False
    return True


def _extrair_orgaos_do_json(payload) -> pd.DataFrame:
    """Extrai órgãos exatamente da estrutura primária retornada pelo BCB (payload['orgaos'])."""
    colunas = ["OrgaoId", "OrgaoNome", "Nome", "Cargo"]
    if not isinstance(payload, dict):
        return pd.DataFrame(columns=colunas)

    orgaos = payload.get("orgaos")
    if not isinstance(orgaos, list):
        return pd.DataFrame(columns=colunas)

    linhas = []
    for orgao in orgaos:
        if not isinstance(orgao, dict):
            continue

        orgao_id = orgao.get("id")
        orgao_nome = str(orgao.get("nome") or "").strip()
        administradores = orgao.get("administradores") or []
        if not isinstance(administradores, list):
            continue

        for adm in administradores:
            if not isinstance(adm, dict):
                continue
            nome = _normalizar_texto_sem_acento(re.sub(r"\d{11}", "", str(adm.get("nome") or "")).strip())
            cargo = _normalizar_texto_sem_acento(str(adm.get("cargo") or "").strip())
            if not nome or not cargo:
                continue
            if _texto_parece_ruido(nome) or not _nome_pessoa_valido(nome):
                continue

            linhas.append(
                {
                    "OrgaoId": orgao_id,
                    "OrgaoNome": orgao_nome,
                    "Nome": nome,
                    "Cargo": cargo,
                }
            )

    if not linhas:
        return pd.DataFrame(columns=colunas)

    df = pd.DataFrame(linhas)
    return df.drop_duplicates().reset_index(drop=True)


def _render_orgaos_tabela_html(df_orgaos: pd.DataFrame, cor_linha: str = "#F4F1EA") -> str:
    if df_orgaos.empty:
        return ""

    linhas_html = []
    for _, row in df_orgaos.iterrows():
        nome = _html_mod.escape(str(row.get("Nome", "")))
        cargo = _html_mod.escape(str(row.get("Cargo", "")))
        linhas_html.append(f"<tr><td>{nome}</td><td>{cargo}</td></tr>")

    return f"""
    <style>
    .orgaos-table-wrap {{
        border: 1px solid #dcdcdc;
        border-radius: 10px;
        max-height: 520px;
        overflow: auto;
        margin-top: 0.4rem;
    }}
    .orgaos-table {{
        width: 100%;
        border-collapse: collapse;
        font-family: 'IBM Plex Sans', sans-serif;
        font-size: 1.02rem;
    }}
    .orgaos-table thead th {{
        background: #111111;
        color: #ffffff;
        text-align: left;
        padding: 12px 14px;
        font-weight: 600;
        border-bottom: 1px solid #c7c9d0;
        position: sticky;
        top: 0;
        z-index: 1;
    }}
    .orgaos-table tbody td {{
        padding: 12px 14px;
        border-bottom: 1px solid #ececec;
    }}
    .orgaos-table tbody tr:nth-child(odd) td {{
        background: {cor_linha}22;
    }}
    .orgaos-table tbody tr:nth-child(even) td {{
        background: #f8f9fc;
    }}
    </style>
    <div class="orgaos-table-wrap">
      <table class="orgaos-table">
        <thead>
          <tr><th>Nome</th><th>Cargo</th></tr>
        </thead>
        <tbody>
          {''.join(linhas_html)}
        </tbody>
      </table>
    </div>
    """


@revision_cache_data(ttl=1800, show_spinner=False)
def consultar_orgaos_estatutarios_result(cnpj: str, id_bacen: str = "") -> dict:
    resultado = consultar_pessoas_juridicas(cnpj, id_bacen=id_bacen)
    payload = resultado.payload if resultado.sucesso and isinstance(resultado.payload, dict) else {}
    df_orgaos = _extrair_orgaos_do_json(payload)
    return {
        "sucesso": resultado.sucesso,
        "status": resultado.status,
        "mensagem": resultado.mensagem,
        "status_code": resultado.status_code,
        "method": resultado.method,
        "payload": payload,
        "df_orgaos": df_orgaos,
    }


def gerar_excel_orgaos_estatutarios(
    df_orgaos: pd.DataFrame,
    titulo: str,
    cor_fundo: str = "#F5F5F5",
    fonte: str = "Banco Central do Brasil via API /informes/rest/pessoasJuridicas",
    data_extracao: str = "",
) -> bytes:
    output = io.BytesIO()
    data_txt = data_extracao or datetime.now().strftime("%d/%m/%Y")

    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df_export = df_orgaos[["Nome", "Cargo"]].copy() if {"Nome", "Cargo"}.issubset(df_orgaos.columns) else df_orgaos.copy()
        df_export.to_excel(writer, sheet_name="Órgãos", index=False, startrow=2)

        workbook = writer.book
        worksheet = writer.sheets["Órgãos"]

        title_fmt = workbook.add_format({"bold": True, "font_size": 14, "font_color": "#2b2f3a"})
        subtitle_fmt = workbook.add_format({"italic": True, "font_color": "#50555f"})
        header_fmt = workbook.add_format({"bold": True, "bg_color": "#D6D8DE", "border": 1, "align": "left"})
        row_a_fmt = workbook.add_format({"border": 1, "bg_color": cor_fundo})
        row_b_fmt = workbook.add_format({"border": 1, "bg_color": "#F8F9FC"})

        worksheet.merge_range(0, 0, 0, 1, titulo, title_fmt)
        worksheet.merge_range(1, 0, 1, 1, f"Fonte: {fonte} | Data de extração: {data_txt}", subtitle_fmt)

        worksheet.write(2, 0, "Nome", header_fmt)
        worksheet.write(2, 1, "Cargo", header_fmt)
        worksheet.set_column(0, 0, 46)
        worksheet.set_column(1, 1, 34)

        for i in range(len(df_export)):
            fmt = row_a_fmt if i % 2 == 0 else row_b_fmt
            worksheet.write(i + 3, 0, str(df_export.iloc[i]["Nome"]), fmt)
            worksheet.write(i + 3, 1, str(df_export.iloc[i]["Cargo"]), fmt)

    output.seek(0)
    return output.getvalue()


def _listar_periodos_documento_cdsfn(qtd: int = 20) -> list[str]:
    if qtd <= 0:
        return []

    agora = _agora_brasilia()
    quarter_months = [3, 6, 9, 12]
    candidatos = [m for m in quarter_months if m < agora.month or (m == agora.month and agora.day >= 15)]
    if candidatos:
        mes = candidatos[-1]
        ano = agora.year
    else:
        mes = 12
        ano = agora.year - 1

    periodos: list[str] = []
    for _ in range(qtd):
        periodos.append(f"{ano}{mes:02d}")
        idx = quarter_months.index(mes)
        if idx == 0:
            mes = 12
            ano -= 1
        else:
            mes = quarter_months[idx - 1]
    return periodos


def _filtrar_instituicoes_cdsfn(df_instituicoes: pd.DataFrame, termo: str) -> pd.DataFrame:
    termo = str(termo or "").strip()
    if not termo:
        return df_instituicoes

    termo_nome = _normalizar_texto_sem_acento(termo).upper()
    termo_cnpj = re.sub(r"\D", "", termo)

    mask_nome = df_instituicoes["nome"].fillna("").astype(str).map(
        lambda valor: termo_nome in _normalizar_texto_sem_acento(valor).upper()
    )
    if termo_cnpj:
        mask_cnpj = df_instituicoes["cnpj"].fillna("").astype(str).str.contains(termo_cnpj, na=False)
        mask = mask_nome | mask_cnpj
    else:
        mask = mask_nome
    return df_instituicoes[mask].reset_index(drop=True)


def _formatar_valor_cdsfn(valor) -> str:
    valor_num = pd.to_numeric(valor, errors="coerce")
    if pd.isna(valor_num):
        return "—"
    casas = 0 if float(valor_num).is_integer() else 2
    return formatar_numero_br(float(valor_num), casas=casas)


def _rotulo_tipo_referencia_cdsfn(prefixo: str) -> str:
    prefixo = str(prefixo or "").strip().upper()
    if prefixo == "A":
        return "Anual (A)"
    if prefixo == "S":
        return "Semestral (S)"
    if prefixo == "T":
        return "Trimestral (T)"
    return prefixo or "Sem prefixo"


def _prefixo_tem_periodo_documento_cdsfn(refs: list[dict], prefixo: str, periodos_documento: list[str]) -> bool:
    prefixo_norm = str(prefixo or "").strip().upper()
    sufixos = {f"{periodo[4:6]}{periodo[:4]}" for periodo in periodos_documento if _validar_yyyymm_str(periodo)}
    if not prefixo_norm or not sufixos:
        return False
    return any(
        str(item.get("prefixo") or "").strip().upper() == prefixo_norm
        and str(item.get("raw") or "").strip().upper().endswith(tuple(sufixos))
        for item in refs
    )


def _prefixo_default_cdsfn(refs: list[dict], periodos_documento: list[str], prefixos_disponiveis: list[str]) -> str:
    for prefixo in prefixos_disponiveis:
        if _prefixo_tem_periodo_documento_cdsfn(refs, prefixo, periodos_documento):
            return prefixo
    return "A" if "A" in prefixos_disponiveis else prefixos_disponiveis[0]


def _render_cdsfn_hierarchy_table(
    df_view: pd.DataFrame,
    value_columns: list[str],
    *,
    column_labels: dict[str, str] | None = None,
    block_key: str | None = None,
) -> None:
    if df_view.empty:
        st.info("Sem linhas para exibir nesta seção.")
        return

    html = """
    <style>
    .cdsfn-table-wrap {
        width: 100%;
        overflow-x: auto;
        margin-top: 0.4rem;
        border: 1px solid #d9d9d9;
        border-radius: 10px;
    }
    .cdsfn-table {
        width: max-content;
        border-collapse: collapse;
        font-size: 14px;
        font-family: 'IBM Plex Sans', sans-serif;
    }
    .cdsfn-table th, .cdsfn-table td {
        border: 1px solid #e5e5e5;
        padding: 8px 10px;
        text-align: right;
        vertical-align: top;
        white-space: nowrap;
    }
    .cdsfn-table thead tr:first-child th {
        background: #111111;
        color: #ffffff;
        text-align: center;
        font-weight: 700;
    }
    .cdsfn-table td:first-child, .cdsfn-table th:first-child {
        text-align: left;
        white-space: nowrap;
        width: auto;
    }
    .cdsfn-row-parent td {
        background: #f6f6f6;
        font-weight: 700;
    }
    .cdsfn-row-leaf td:first-child {
        font-weight: 500;
    }
    .cdsfn-negative {
        color: #7a1e2b;
        font-weight: 600;
    }
    .cdsfn-level-tag {
        color: #6b7280;
        font-size: 11px;
        margin-right: 6px;
    }
    </style>
    """
    html += "<div class='cdsfn-table-wrap'><table class='cdsfn-table'><thead><tr><th>Conta</th>"
    for col in value_columns:
        header = column_labels.get(col, col) if column_labels else col
        html += f"<th>{_html_mod.escape(str(header))}</th>"
    html += "</tr></thead><tbody>"
    for _, row in df_view.iterrows():
        depth = int(row.get("depth", 0) or 0)
        has_children = bool(row.get("has_children"))
        row_class = "cdsfn-row-parent" if has_children or depth == 0 else "cdsfn-row-leaf"
        descricao = _html_mod.escape(str(row.get("descricao") or ""))
        nivel = _html_mod.escape(str(row.get("nivel") or ""))
        padding = 14 + (depth * 18)
        conta_html = (
            f"<span class='cdsfn-level-tag'>{nivel}</span>"
            f"<span style='padding-left:{padding}px; display:inline-block;'>{descricao}</span>"
        )
        html += f"<tr class='{row_class}'><td>{conta_html}</td>"
        for col in value_columns:
            valor = pd.to_numeric(row.get(col), errors="coerce")
            valor_fmt = _formatar_valor_cdsfn(valor)
            if pd.notna(valor) and float(valor) < 0:
                html += f"<td><span class='cdsfn-negative'>{valor_fmt}</span></td>"
            else:
                html += f"<td>{valor_fmt}</td>"
        html += "</tr>"

    html += "</tbody></table></div>"
    st.markdown(html, unsafe_allow_html=True)


def _rotulo_yyyymm_cdsfn(valor) -> str:
    texto = str(valor)
    meses = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
    if len(texto) == 6 and texto.isdigit() and 1 <= int(texto[4:]) <= 12:
        return f"{meses[int(texto[4:]) - 1]}/{texto[2:4]}"
    return texto


def render_tab_cdsfn() -> None:
    st.markdown("### Balanço, DRE e DMPL (Ind.)")
    # O que antes ficava num "Mini-glossário" solto no topo agora vive no (i) do cabeçalho.
    render_module_help(
        "Balanço, DRE e DMPL (Ind.)",
        note=(
            "**Como ler.** O BC devolve o documento 9011 da instituição na data-base escolhida, sem cache local. "
            "Aparecem os blocos que a instituição publicou: BP (balanço), DRE (resultado), DRA (resultado abrangente), "
            "DFC (fluxo de caixa) e DMPL (mutações do patrimônio).\n\n"
            "**Referências.** A = acumulado; S = semestre. Na DRE, S06 cobre janeiro a junho e S12, julho a dezembro; "
            "confira a janela antes de comparar.\n\n"
            "**Comparação.** Até duas datas-base lado a lado; bloco ou referência ausente fica em branco. "
            "O Excel traz as demonstrações em planilhas editáveis, na unidade informada pela instituição."
        ),
    )

    try:
        df_instituicoes = load_instituicoes_csv_cdsfn(Path("JSON_Lista_Completa.csv"))
    except Exception as exc:
        st.error(f"Erro ao carregar a base local de instituições para o Caderno 9011: {exc}")
        return

    termo_busca = st.text_input(
        "Filtrar instituição por nome ou CNPJ",
        key="cdsfn_live_filtro_instituicao",
        placeholder="Ex.: Itaú, Bradesco, 05503849",
    )
    df_filtrado = _filtrar_instituicoes_cdsfn(df_instituicoes, termo_busca)
    if df_filtrado.empty:
        st.warning("Nenhuma instituição encontrada para o filtro informado.")
        return

    mapa_instituicoes = {row["label"]: row for _, row in df_filtrado.iterrows()}
    opcoes_instituicao = list(mapa_instituicoes.keys())
    idx_default = 0
    if (df_filtrado["cnpj"] == "05503849").any():
        idx_default = int(df_filtrado.index[df_filtrado["cnpj"] == "05503849"][0])
    elif opcoes_instituicao:
        idx_default = _indice_default_itau_unibanco(
        opcoes_instituicao,
        labels=[f"{row['label']} {row.get('nome', '')}" for _, row in df_filtrado.iterrows()],
        codigos=[None for _ in range(len(df_filtrado))],
    )

    opcoes_periodo_documento = _listar_periodos_documento_cdsfn(20)
    if not opcoes_periodo_documento:
        st.error("Não foi possível montar a lista de competências candidatas do documento 9011.")
        return

    col_if, col_periodo1, col_periodo2 = st.columns([2.2, 1.1, 1.1])
    with col_if:
        instituicao_sel = st.selectbox(
            "Instituição financeira",
            options=opcoes_instituicao,
            index=idx_default if idx_default < len(opcoes_instituicao) else 0,
            key="cdsfn_live_instituicao",
        )
    with col_periodo1:
        idx_periodo_principal_default = _indice_periodo_mais_recente(opcoes_periodo_documento)
        periodo_documento_principal = st.selectbox(
            "Data-base",
            options=opcoes_periodo_documento,
            format_func=_rotulo_yyyymm_cdsfn,
            index=idx_periodo_principal_default,
            key="cdsfn_live_periodo_documento_principal",
            help="Data-base do documento 9011 individual. As demonstrações e referências internas dependem do que a instituição publicou.",
        )
    with col_periodo2:
        periodo_documento_comparativo = st.selectbox(
            "Comparar com",
            options=["(nenhum)"] + opcoes_periodo_documento,
            format_func=lambda v: "Nenhuma" if v == "(nenhum)" else _rotulo_yyyymm_cdsfn(v),
            index=0,
            key="cdsfn_live_periodo_documento_comparativo",
            help="Documento individual adicional para comparar as demonstrações lado a lado. Confira unidades e janelas de mesma duração; blocos ausentes permanecem como lacunas.",
        )

    inst_row = mapa_instituicoes.get(instituicao_sel)
    if inst_row is None:
        st.error("Instituição selecionada não encontrada no resultado atual da API.")
        return
    periodos_documento_sel = [str(periodo_documento_principal)]
    if periodo_documento_comparativo and periodo_documento_comparativo != "(nenhum)":
        periodos_documento_sel.append(str(periodo_documento_comparativo))
    if len(set(periodos_documento_sel)) != len(periodos_documento_sel):
        st.error("O documento comparativo deve ser diferente do documento principal.")
        return

    assinatura = (str(inst_row.get("cnpj") or ""), tuple(sorted(periodos_documento_sel)), "9011")
    botao_baixar = st.button("Carregar demonstrações", key="cdsfn_live_download", type="primary")

    if botao_baixar:
        try:
            payloads_carregados: dict[str, dict] = {}
            urls_documento: dict[str, str] = {}
            with st.spinner("Consultando o Banco Central…"):
                for periodo_doc in periodos_documento_sel:
                    payload, url_documento = fetch_documento_cdsfn(inst_row.get("cnpj", ""), periodo_doc, "9011")
                    validate_json_cdsfn(payload)
                    metadata = extract_metadata_cdsfn(payload)
                    if metadata.get("codigo_documento") != "9011":
                        raise ValueError(
                            f"Documento retornado com código {metadata.get('codigo_documento')} em vez de 9011."
                        )
                    payloads_carregados[str(periodo_doc)] = payload
                    urls_documento[str(periodo_doc)] = url_documento
            st.session_state["cdsfn_live_signature"] = assinatura
            st.session_state["cdsfn_live_payloads"] = payloads_carregados
            st.session_state["cdsfn_live_urls"] = urls_documento
        except Exception as exc:
            st.session_state.pop("cdsfn_live_signature", None)
            st.session_state.pop("cdsfn_live_payloads", None)
            st.session_state.pop("cdsfn_live_urls", None)
            st.error(f"Erro ao baixar/validar o documento 9011: {exc}")
            return

    if st.session_state.get("cdsfn_live_signature") != assinatura:
        st.caption("Escolha a instituição e a data-base e clique em **Carregar demonstrações**.")
        return

    payloads_por_periodo = st.session_state.get("cdsfn_live_payloads")
    if not isinstance(payloads_por_periodo, dict):
        st.error("Os documentos 9011 não estão disponíveis no estado da sessão para a seleção atual.")
        return
    payloads_ordenados = []
    for periodo_doc in periodos_documento_sel:
        payload = payloads_por_periodo.get(str(periodo_doc))
        if not isinstance(payload, dict):
            st.error(f"Documento 9011 ausente no estado da sessão para o período {periodo_doc}.")
            return
        payloads_ordenados.append(payload)

    try:
        metadatas = [extract_metadata_cdsfn(payload) for payload in payloads_ordenados]
    except Exception as exc:
        st.error(f"Erro ao estruturar os JSONs 9011 retornados: {exc}")
        return
    metadata = metadatas[0]
    refs = combine_reference_periods_cdsfn(payloads_ordenados)
    if not refs:
        st.error("Os documentos retornados não possuem datasBaseReferencia utilizáveis para montar a visualização contábil.")
        return

    ordem_blocos = [
        "BalancoPatrimonial",
        "DemonstracaoDoResultado",
        "DemonstracaoDasMutacoesDoPatrimonioLiquido",
        "DemonstracaoDoResultadoAbrangente",
        "DemonstracaoDosFluxosDeCaixa",
    ]
    blocos = []
    for block_key in ordem_blocos:
        if any(block_key in payload for payload in payloads_ordenados):
            blocos.append(
                {
                    "block_key": block_key,
                    "sigla": CDSFN_BLOCKS[block_key]["sigla"],
                    "label": CDSFN_BLOCKS[block_key]["label"],
                    "contas": max(
                        len(payload.get(block_key, {}).get("contas") or [])
                        for payload in payloads_ordenados
                        if block_key in payload
                    ),
                }
            )

    tipos_remessa = sorted({item.get("tipo_remessa") for item in metadatas if item.get("tipo_remessa")})

    prefixos_disponiveis = []
    for prefixo in [item.get("prefixo", "") for item in refs]:
        if prefixo and prefixo not in prefixos_disponiveis:
            prefixos_disponiveis.append(prefixo)
    if not prefixos_disponiveis:
        st.error("O documento retornado não possui prefixos de referência válidos (ex.: A ou S).")
        return

    prefixo_default = _prefixo_default_cdsfn(refs, periodos_documento_sel, prefixos_disponiveis)
    col_tipo, col_refs = st.columns([1, 2.2])
    with col_tipo:
        prefixo_sel = st.radio(
            "Ref. Info Contábil",
            options=prefixos_disponiveis,
            format_func=_rotulo_tipo_referencia_cdsfn,
            index=prefixos_disponiveis.index(prefixo_default),
            key="cdsfn_live_prefixo_ref",
            horizontal=True,
        )
    refs_filtradas = [item for item in refs if item.get("prefixo") == prefixo_sel]
    if not refs_filtradas:
        st.warning(f"O documento retornado não possui períodos internos do tipo {prefixo_sel}.")
        return

    periodos_disponiveis = [item["raw"] for item in refs_filtradas]
    labels_periodos = {item["raw"]: item["label"] for item in refs_filtradas}
    sufixos_periodos_documento = {f"{periodo[4:6]}{periodo[:4]}" for periodo in periodos_documento_sel}
    periodos_ref_sel = [periodo for periodo in periodos_disponiveis if str(periodo).endswith(tuple(sufixos_periodos_documento))]
    periodos_invalidos = [item for item in periodos_ref_sel if item not in periodos_disponiveis]
    if periodos_invalidos:
        st.error(
            "Há períodos selecionados que não existem para o tipo escolhido no documento atual: "
            + ", ".join(periodos_invalidos)
        )
        return
    if not periodos_ref_sel:
        st.warning("Nenhum período interno compatível com o(s) documento(s) carregado(s) para este tipo de referência.")
        return

    linha_estado = []
    if tipos_remessa:
        linha_estado.append(f"Remessa: {', '.join(tipos_remessa)}")
    linha_estado.append(f"Referência: {_rotulo_tipo_referencia_cdsfn(prefixo_sel)}")
    linha_estado.append("Períodos: " + ", ".join(labels_periodos.get(valor, valor) for valor in periodos_ref_sel))
    st.caption(" | ".join(linha_estado))
    if prefixo_sel == "S":
        st.caption("Na DRE, S06 acumula jan–jun e S12 acumula jul–dez.")

    blocos_presentes = {item["block_key"] for item in blocos}
    blocos_ausentes = [meta["label"] for chave, meta in CDSFN_BLOCKS.items() if chave not in blocos_presentes]
    if blocos_ausentes:
        st.warning(f"Blocos não presentes no documento retornado: {', '.join(blocos_ausentes)}")

    column_labels_periodos = {col: labels_periodos.get(col, col) for col in periodos_ref_sel}
    demonstrativos_render: dict[str, pd.DataFrame] = {}
    demonstrativos_por_bloco: dict[str, dict] = {}
    erros_demonstrativos: dict[str, Exception] = {}

    for bloco_info in blocos:
        bloco_key = bloco_info["block_key"]
        docs_sem_bloco = [
            periodo
            for periodo, payload in zip(periodos_documento_sel, payloads_ordenados)
            if bloco_key not in payload
        ]
        try:
            df_long = combine_normalized_blocks_cdsfn(payloads_ordenados, bloco_key)
            df_view, _value_columns = build_hierarchy_frame_cdsfn(df_long, bloco_key)
            df_view_render = df_view.copy()
            for periodo_ref in periodos_ref_sel:
                if periodo_ref not in df_view_render.columns:
                    df_view_render[periodo_ref] = pd.NA
            value_columns_render = list(periodos_ref_sel)
            possui_valor_render = any(df_view_render[col].notna().any() for col in value_columns_render)
            demonstrativos_por_bloco[bloco_key] = {
                "df_view_render": df_view_render,
                "value_columns_render": value_columns_render,
                "column_labels": column_labels_periodos,
                "possui_valor_render": possui_valor_render,
                "docs_sem_bloco": docs_sem_bloco,
            }
            demonstrativos_render[bloco_info["sigla"]] = df_view_render
        except Exception as exc:
            erros_demonstrativos[bloco_key] = exc

    try:
        excel_credit_package = build_credit_package_excel_cdsfn(
            payloads=payloads_ordenados,
            institution_label=str(inst_row.get("nome") or instituicao_sel),
            cnpj=str(metadata.get("cnpj") or inst_row.get("cnpj") or ""),
            periodos_ref_sel=periodos_ref_sel,
            column_labels=column_labels_periodos,
            reference_label=_rotulo_tipo_referencia_cdsfn(prefixo_sel),
            document_periods=periodos_documento_sel,
        )
    except Exception as exc:
        st.error(f"Erro ao montar o pacote Excel do Documento 9011: {exc}")
        return

    pptx_credit_package = None
    pptx_export_error = None
    try:
        pptx_credit_package = build_balanco_dre_dmpl_individual_pptx(
            institution_name=str(inst_row.get("nome") or instituicao_sel),
            cnpj=str(metadata.get("cnpj") or inst_row.get("cnpj") or ""),
            periodo_atual=periodos_ref_sel[0],
            periodo_anterior=periodos_ref_sel[1] if len(periodos_ref_sel) > 1 else None,
            referencia=_rotulo_tipo_referencia_cdsfn(prefixo_sel),
            remessa=", ".join(tipos_remessa) if tipos_remessa else str(metadata.get("tipo_remessa") or ""),
            unidade=str(metadata.get("unidade_medida") or "N/D"),
            demonstrativos=demonstrativos_render,
            column_labels=column_labels_periodos,
            document_periods=periodos_documento_sel,
        )
    except Exception as exc:
        pptx_export_error = exc

    siglas_export = [
        CDSFN_BLOCKS[item["block_key"]]["sigla"]
        for item in blocos
        if item["block_key"] in CDSFN_BLOCKS
    ]
    col_export_excel, col_export_pptx = st.columns([1, 1])
    with col_export_excel:
        st.download_button(
            "Exportar pacote Excel",
            data=excel_credit_package,
            file_name=(
                f"pacote_credito_9011_ind_{str(metadata.get('cnpj') or 'sem_cnpj')}_{prefixo_sel}_"
                f"{'_'.join(periodos_documento_sel)}.xlsx"
            ),
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="cdsfn_live_download_credit_package",
            width="content",
        )
    with col_export_pptx:
        if pptx_export_error is not None:
            st.error(f"Erro ao montar o PPTX do Documento 9011: {pptx_export_error}")
        else:
            cnpj_export = re.sub(r"\D", "", str(metadata.get("cnpj") or inst_row.get("cnpj") or "")) or "sem_cnpj"
            periodo_export = re.sub(r"\D", "", str(periodo_documento_principal or "")) or str(periodos_ref_sel[0])
            st.download_button(
                "Exportar PPTX",
                data=pptx_credit_package,
                file_name=f"balanco_dre_dmpl_individual_{cnpj_export}_{periodo_export}.pptx",
                mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                key="cdsfn_live_download_credit_package_pptx",
                width="content",
            )
    st.caption(
        "Planilhas incluídas: "
        + ", ".join(siglas_export)
        + f" | Fonte: Documento 9011 | Unidade: {metadata.get('unidade_medida') or 'N/D'}"
    )

    mapa_bloco_label = {item["block_key"]: f"{item['sigla']} — {item['label']}" for item in blocos}
    tabs_blocos = st.tabs([mapa_bloco_label[item["block_key"]] for item in blocos])

    for tab_bloco, bloco_info in zip(tabs_blocos, blocos):
        bloco_key = bloco_info["block_key"]
        with tab_bloco:
            erro_bloco = erros_demonstrativos.get(bloco_key)
            if erro_bloco is not None:
                st.error(f"Erro ao normalizar a demonstração '{bloco_info['label']}': {erro_bloco}")
                continue
            demonstrativo_info = demonstrativos_por_bloco.get(bloco_key)
            if not demonstrativo_info:
                st.warning("Demonstração não disponível para os filtros selecionados.")
                continue
            docs_sem_bloco = demonstrativo_info["docs_sem_bloco"]
            df_view_render = demonstrativo_info["df_view_render"]
            value_columns_render = demonstrativo_info["value_columns_render"]
            column_labels = demonstrativo_info["column_labels"]
            possui_valor_render = demonstrativo_info["possui_valor_render"]

            st.caption(f"{bloco_info['contas']} contas | unidade: {metadata.get('unidade_medida') or 'N/D'}")
            if docs_sem_bloco:
                st.warning(
                    "Bloco ausente nos documentos: " + ", ".join(docs_sem_bloco)
                )

            if not possui_valor_render:
                st.warning(
                    "Esta demonstração existe no documento, mas não possui valores para os períodos internos selecionados."
                )
            _render_cdsfn_hierarchy_table(
                df_view_render,
                value_columns_render,
                column_labels=column_labels,
                block_key=bloco_key,
            )

@revision_cache_data(ttl=300, show_spinner=False)
def verificar_caches_github() -> dict:
    """Verifica quais caches existem no GitHub Releases.

    Retorna dict com status de cada cache no GitHub (sem autenticação, apenas leitura pública).
    Verifica todos os 8 tipos de cache disponíveis.
    """
    release_cfg = _release_config_app()
    repo = release_cfg.repo
    tag = release_cfg.tag

    # Tipos monitorados no release/status (inclui BLOPRUDENCIAL e derivadas para visibilidade operacional)
    tipos_cache = [
        'principal', 'capital', 'ativo', 'passivo', 'dre',
        'dre_individual', 'principal_individual',
        'carteira_pf', 'carteira_pj', 'carteira_instrumentos',
        'bloprudencial', 'derived_metrics', 'derived_metrics_individual',
        'critical_screens'
    ]

    result = {
        'release_existe': False,
        'repo': repo,
        'tag': tag,
        'repo_source': release_cfg.repo_source,
        'tag_source': release_cfg.tag_source,
        'erro': None,
        'caches': {},
        'manifesto': {'existe': False, 'tamanho': 0, 'tamanho_fmt': 'N/A'},
    }

    # Inicializar todos os caches como não existentes
    for tipo in tipos_cache:
        result['caches'][tipo] = {'existe': False, 'tamanho': 0, 'tamanho_fmt': 'N/A'}

    # Manter compatibilidade com código antigo
    result['cache_principal'] = result['caches']['principal']
    result['cache_capital'] = result['caches']['capital']

    try:
        release_url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
        r = requests.get(release_url, timeout=10)

        if r.status_code == 404:
            result['erro'] = f"Release '{tag}' não encontrada"
            return result
        elif r.status_code != 200:
            result['erro'] = f"Erro ao acessar release: {r.status_code}"
            return result

        result['release_existe'] = True
        release_data = r.json()

        for asset in release_data.get('assets', []):
            size = asset.get('size', 0)
            size_fmt = f"{size / 1024 / 1024:.1f} MB" if size > 1024*1024 else f"{size / 1024:.1f} KB"
            nome_asset = asset.get('name', '')

            # Identificar tipo de cache pelo nome do asset
            for tipo in tipos_cache:
                if nome_asset.startswith(f'{tipo}_dados') or nome_asset.startswith(f'{tipo}_cache'):
                    result['caches'][tipo] = {
                        'existe': True,
                        'tamanho': size,
                        'tamanho_fmt': size_fmt,
                        'nome_asset': nome_asset
                    }
                    break
            if nome_asset == "manifest.json":
                result['manifesto'] = {
                    'existe': True,
                    'tamanho': size,
                    'tamanho_fmt': size_fmt,
                    'nome_asset': nome_asset,
                }

        # Atualizar referências de compatibilidade
        result['cache_principal'] = result['caches']['principal']
        result['cache_capital'] = result['caches']['capital']

    except requests.exceptions.Timeout:
        result['erro'] = "Timeout ao verificar GitHub"
    except Exception as e:
        result['erro'] = str(e)

    return result


def _release_config_app():
    """Resolve configuração efetiva de release usada por upload e download."""
    return get_release_config(secrets_provider=st.secrets)


def _resolver_release_repo() -> str:
    return _release_config_app().repo


def _resolver_release_tag() -> str:
    return _release_config_app().tag


GITHUB_PUBLISH_TOKEN_KEYS = ("GITHUB_PAT", "GH_TOKEN", "GITHUB_TOKEN")


def _github_api_headers(token: str) -> dict:
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _obter_token_github() -> Tuple[Optional[str], str]:
    """Obtém token GitHub com suporte a aliases usuais em secrets/env."""
    candidates = GITHUB_PUBLISH_TOKEN_KEYS

    for key in candidates:
        try:
            value = st.secrets.get(key)
            token = str(value).strip() if value else ""
            if token:
                return token, f"secret:{key}"
        except Exception:
            pass
        value = os.getenv(key)
        token = str(value).strip() if value else ""
        if token:
            return token, f"env:{key}"

    return None, ""


def _validar_token_release_github(repo: str, token: Optional[str], tag: Optional[str] = None) -> Tuple[bool, str]:
    """Valida acesso do token ao release de cache no repositório alvo."""
    if not token:
        return False, "token ausente. Ação: configure `GITHUB_PAT`, `GH_TOKEN` ou `GITHUB_TOKEN`."

    headers = _github_api_headers(token)
    tag = tag or _resolver_release_tag()
    repo_url = f"https://api.github.com/repos/{repo}"
    release_url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"

    try:
        repo_resp = requests.get(repo_url, headers=headers, timeout=20)
        if repo_resp.status_code == 401:
            return False, "token inválido/expirado (401). Ação: gere novo token e atualize o secret."
        if repo_resp.status_code == 403:
            detalhe = github_error_detail(repo_resp)
            hint = github_permission_hint(repo, repo_resp.status_code, detalhe)
            return False, f"token sem acesso ao repositório '{repo}' (403) {detalhe}.{hint}"
        if repo_resp.status_code == 404:
            return False, f"repositório '{repo}' não encontrado/sem acesso (404). Ação: corrija `TOMACONTA_RELEASE_REPO`."
        if repo_resp.status_code != 200:
            return False, f"falha ao validar repositório ({repo_resp.status_code}) em '{repo}'."

        repo_payload = repo_resp.json() if repo_resp.content else {}
        permissions = repo_payload.get("permissions", {}) if isinstance(repo_payload, dict) else {}
        write_permission_verified = False
        if permissions and not (permissions.get("push") or permissions.get("admin") or permissions.get("maintain")):
            return False, (
                "token sem permissão de escrita no repo. Ação: use fine-grained PAT com "
                "`Contents: Read and write` ou PAT clássico com escopo `repo`."
            )
        if permissions:
            write_permission_verified = True

        oauth_scopes = {
            scope.strip()
            for scope in str(repo_resp.headers.get("X-OAuth-Scopes", "")).split(",")
            if scope.strip()
        }
        if oauth_scopes and not oauth_scopes.intersection({"repo", "public_repo"}):
            return False, (
                "token não expõe escopo de escrita para releases. Ação: use fine-grained PAT com "
                "`Contents: Read and write` ou PAT clássico com escopo `repo`."
            )
        if oauth_scopes.intersection({"repo", "public_repo"}):
            write_permission_verified = True

        r = requests.get(release_url, headers=headers, timeout=20)
        if r.status_code == 200:
            release_payload = r.json() if r.content else {}
            if not isinstance(release_payload, dict) or not release_payload.get("upload_url"):
                return False, f"release '{tag}' em '{repo}' não expôs upload_url. Ação: recrie/valide o release."
            if write_permission_verified:
                return True, f"pré-validação ok para {repo}@{tag}"
            return True, (
                f"pré-validação de leitura ok para {repo}@{tag}; GitHub não expôs a permissão de escrita. "
                "O upload exige `Contents: Read and write`."
            )
        if r.status_code == 401:
            return False, "token inválido ao acessar release (401). Ação: gere novo token."
        if r.status_code == 403:
            detalhe = github_error_detail(r)
            hint = github_permission_hint(repo, r.status_code, detalhe)
            return False, f"token sem escopo para releases (403) {detalhe}.{hint}"
        if r.status_code == 404:
            return False, f"tag/release '{tag}' inexistente em '{repo}'. Ação: crie a tag/release antes do upload."
        return False, f"falha ao validar release/tag ({r.status_code}) em {repo}@{tag}"
    except requests.exceptions.Timeout:
        return False, "erro de rede/timeout na validação GitHub. Ação: tente novamente em alguns segundos."
    except requests.exceptions.RequestException as exc:
        return False, f"erro de rede na validação GitHub: {exc}"


def ordenar_periodos(periodos, reverso=False):
    def chave_periodo(valor):
        try:
            mes, ano = valor.split('/')
            return (int(ano), int(mes))
        except (ValueError, AttributeError):
            return (0, 0)

    return sorted(periodos, key=chave_periodo, reverse=reverso)


def _periodo_sort_key_geral(valor) -> tuple[int, int, str]:
    texto = str(valor or "").strip()
    if not texto:
        return (0, 0, "")

    if "/" in texto:
        partes = texto.split("/")
        if len(partes) == 2:
            parte_txt, ano_txt = partes
            try:
                parte = int(parte_txt)
                ano = int(ano_txt)
                if ano < 100:
                    ano += 2000
                mes = parte * 3 if 1 <= parte <= 4 else parte
                return (ano, mes, texto)
            except ValueError:
                return (0, 0, texto)

    if texto.isdigit():
        if len(texto) >= 6:
            try:
                return (int(texto[:4]), int(texto[4:6]), texto)
            except ValueError:
                return (0, 0, texto)
        if len(texto) == 5:
            try:
                return (int(texto[:4]), int(texto[4:5]), texto)
            except ValueError:
                return (0, 0, texto)

    return (0, 0, texto)


def _periodos_ordenados_mais_recentes(periodos) -> list:
    valores = list(dict.fromkeys([p for p in periodos if p is not None]))
    return sorted(valores, key=_periodo_sort_key_geral, reverse=True)


def _periodo_mais_recente(periodos):
    ordenados = _periodos_ordenados_mais_recentes(periodos)
    return ordenados[0] if ordenados else None


def _indice_periodo_mais_recente(opcoes, fallback: int = 0) -> int:
    opcoes_lista = list(opcoes or [])
    periodo = _periodo_mais_recente(opcoes_lista)
    if periodo in opcoes_lista:
        return opcoes_lista.index(periodo)
    return fallback if opcoes_lista else 0


def _periodos_mais_recentes(periodos, quantidade: int) -> list:
    if quantidade <= 0:
        return []
    return _periodos_ordenados_mais_recentes(periodos)[:quantidade]


def periodo_para_exibicao(periodo_trimestre: str) -> str:
    """Converte período trimestral para formato mês abreviado (Mar/25).

    Args:
        periodo_trimestre: Período no formato "trimestre/ano" (ex: "1/2025")

    Returns:
        Período no formato "Mês/AA" (ex: "Mar/25")
    """
    if not periodo_trimestre or '/' not in str(periodo_trimestre):
        return str(periodo_trimestre)
    try:
        trimestre, ano = str(periodo_trimestre).split('/')
        trimestre_norm = trimestre.strip().lstrip("0") or "0"
        meses_map = {
            '1': 'Mar', '2': 'Jun', '3': 'Set', '4': 'Dez',
            '03': 'Mar', '06': 'Jun', '09': 'Set', '12': 'Dez',
        }
        mes = meses_map.get(trimestre_norm, trimestre.strip())
        ano_curto = ano[-2:] if len(ano) == 4 else ano
        return f"{mes}/{ano_curto}"
    except Exception:
        return str(periodo_trimestre)


def formatar_periodo_mm_yyyy(periodo_val: object, trimestral_para_mes_final: bool = True) -> str:
    """Normaliza rótulos de período para MM/YYYY (ex.: 03/2025).

    Quando `trimestral_para_mes_final=True`, entradas no formato trimestre/ano
    (ex.: 1/2025, 2/2025, 3/2025, 4/2025) são convertidas para mês final do
    trimestre (03/2025, 06/2025, 09/2025, 12/2025).
    """
    if periodo_val is None:
        return ""
    periodo_str = str(periodo_val).strip()
    if not periodo_str:
        return ""

    if trimestral_para_mes_final:
        m_tri = re.fullmatch(r"([1-4])(?:\s*[Tt])?/(\d{4})", periodo_str)
        if m_tri:
            trimestre = int(m_tri.group(1))
            ano = m_tri.group(2)
            return f"{trimestre * 3:02d}/{ano}"

    m_iso = re.fullmatch(r"(\d{4})-(\d{1,2})", periodo_str)
    if m_iso:
        ano, mes = m_iso.group(1), int(m_iso.group(2))
        if 1 <= mes <= 12:
            return f"{mes:02d}/{ano}"

    m_br = re.fullmatch(r"(\d{1,2})/(\d{4})", periodo_str)
    if m_br:
        mes, ano = int(m_br.group(1)), m_br.group(2)
        if trimestral_para_mes_final and mes in (1, 2, 4) and periodo_str.startswith("0"):
            return f"{mes * 3:02d}/{ano}"
        if 1 <= mes <= 12:
            return f"{mes:02d}/{ano}"

    yyyymm = _validar_yyyymm_str(periodo_str)
    if yyyymm:
        return f"{yyyymm[4:6]}/{yyyymm[:4]}"

    dt = pd.to_datetime(periodo_str, errors="coerce")
    if not pd.isna(dt):
        return dt.strftime("%m/%Y")

    return periodo_str


def _prox_periodo_api(periodo_exib: str) -> str:
    if not periodo_exib or "/" not in str(periodo_exib):
        return ""
    try:
        tri_str, ano_str = str(periodo_exib).split("/")
        tri = int(tri_str)
        ano = int(ano_str)
        if tri >= 4:
            tri = 1
            ano += 1
        else:
            tri += 1
        mes_map = {1: "03", 2: "06", 3: "09", 4: "12"}
        return f"{ano}{mes_map.get(tri, '03')}"
    except Exception:
        return ""

CHECKPOINT_ATUALIZACAO_PATH = APP_DIR / "data/cache/update_checkpoint.json"
STATUS_ATUALIZACAO_PATH = APP_DIR / "data/cache/update_job_status.json"

def _carregar_checkpoint_atualizacao(cache_tipo: str = None) -> dict:
    store = UpdateRunStore(APP_DIR)
    record = store.latest(cache_tipo)
    if record and record["periods"] != ["materialization"] and resumable_run(record, record["cache_type"]):
        return checkpoint_view(record)
    return {}

def _salvar_checkpoint_atualizacao(payload: dict) -> None:
    with mutation_lock(APP_DIR):
        _write_json_atomic(CHECKPOINT_ATUALIZACAO_PATH, payload)

def _limpar_checkpoint_atualizacao(cache_tipo: str = None, *, supersede: bool = False) -> None:
    with mutation_lock(APP_DIR):
        if supersede:
            store = UpdateRunStore(APP_DIR)
            record = store.latest(cache_tipo)
            if record and resumable_run(record, record["cache_type"]):
                store.finish(record, "superseded")
        CHECKPOINT_ATUALIZACAO_PATH.unlink(missing_ok=True)

def _carregar_status_atualizacao() -> dict:
    try:
        payload = json.loads(STATUS_ATUALIZACAO_PATH.read_text())
    except FileNotFoundError:
        payload = {}
    except (OSError, ValueError):
        payload = {"current": "registro de status ilegível"}
    owner = get_update_lock_info(APP_DIR)
    payload["running"] = bool(owner)
    if owner:
        payload["cache_tipo"] = owner.get("cache_type")
    elif payload.get("current") not in {"concluído", "parcial"} and payload.get("run_id"):
        record = UpdateRunStore(APP_DIR).load(payload["run_id"])
        if record and resumable_run(record, record["cache_type"]):
            payload["current"] = "parcial" if record["persisted_periods"] else "erro: execução interrompida; use retomar"
    return payload

def _salvar_status_atualizacao(payload: dict) -> None:
    with mutation_lock(APP_DIR):
        _write_json_atomic(STATUS_ATUALIZACAO_PATH, payload)

def _limpar_status_atualizacao() -> None:
    with mutation_lock(APP_DIR):
        STATUS_ATUALIZACAO_PATH.unlink(missing_ok=True)


def _ordenar_opcoes_cache_atualizacao(cache_keys: list[str], caches_info: dict) -> list[str]:
    """Ordena caches da aba de atualização por relatório e nome de exibição."""
    ordenacao_manual = {
        "principal": 1,
        "principal_individual": 2,
        "ativo": 3,
        "passivo": 4,
        "dre": 5,
        "dre_individual": 6,
        "capital": 7,
        "carteira_pf": 8,
        "carteira_pj": 9,
        "carteira_instrumentos": 10,
        "taxas_juros": 11,
        "bloprudencial": 12,
    }

    def _sort_key(cache_key: str):
        info = caches_info.get(cache_key, {})
        relatorio = info.get("relatorio")
        nome = info.get("nome_exibicao", cache_key)
        return (
            ordenacao_manual.get(cache_key, 999),
            relatorio if relatorio is not None else 999,
            nome,
        )

    return sorted(cache_keys, key=_sort_key)


def _status_cache_atualizacao(info_local: dict, info_github: dict) -> str:
    """Resume o status operacional do cache sem depender de emojis."""
    existe_local = info_local.get("existe", False)
    existe_github = info_github.get("existe", False)
    if existe_github:
        return "Publicado"
    if existe_local:
        return "Somente local"
    return "Ausente"

def _periodo_exibicao_para_api_local(periodo_exib: str) -> str:
    """Converte período T/YYYY para YYYYMM (local, sem depender do extrator)."""
    if not periodo_exib or "/" not in str(periodo_exib):
        return ""
    try:
        tri, ano = str(periodo_exib).split("/")
        tri = tri.strip()
        mes_map = {"1": "03", "2": "06", "3": "09", "4": "12"}
        mes = mes_map.get(tri, "03")
        return f"{ano.strip()}{mes}"
    except Exception:
        return ""


def _normalizar_periodo_cache(periodo_raw) -> str:
    """Normaliza período do metadata para formato YYYYMM."""
    if periodo_raw is None:
        return ""
    texto = str(periodo_raw).strip()
    if not texto:
        return ""

    if len(texto) == 6 and texto.isdigit():
        return texto

    if "/" in texto:
        parte1, parte2 = texto.split("/", 1)
        parte1 = parte1.strip()
        parte2 = parte2.strip()

        if len(parte1) == 4 and parte1.isdigit() and len(parte2) == 2 and parte2.isdigit():
            return f"{parte1}{parte2}"

        if len(parte2) == 4 and parte2.isdigit():
            mes_map = {"1": "03", "2": "06", "3": "09", "4": "12"}
            mes = mes_map.get(parte1, "")
            if mes:
                return f"{parte2}{mes}"

    return ""


def _periodo_yyyymm_para_exibicao(periodo_yyyymm: str) -> str:
    """Converte YYYYMM para MM/YYYY."""
    if not periodo_yyyymm or len(periodo_yyyymm) != 6 or not periodo_yyyymm.isdigit():
        return "-"
    return f"{periodo_yyyymm[4:6]}/{periodo_yyyymm[:4]}"


def _periodo_ref_cache(periodo_raw) -> str:
    """Normaliza período para comparação cronológica YYYYMM."""
    ref = normalize_period_reference(periodo_raw)
    if ref and len(str(ref)) == 6 and str(ref).isdigit():
        return str(ref)
    return _normalizar_periodo_cache(periodo_raw)


def _periodo_sort_key_cache(periodo_raw) -> tuple[int, int, str]:
    ref = _periodo_ref_cache(periodo_raw)
    if len(ref) == 6 and ref.isdigit():
        return (int(ref[:4]), int(ref[4:6]), str(periodo_raw))
    return (0, 0, str(periodo_raw or ""))


def _max_periodo_cache(periodos) -> str:
    valores = [str(periodo).strip() for periodo in (periodos or []) if str(periodo or "").strip()]
    if not valores:
        return ""
    return max(valores, key=_periodo_sort_key_cache)


def _periodos_from_df_cache(df: pd.DataFrame | None) -> list[str]:
    if df is None or df.empty:
        return []
    col_periodo = None
    for candidato in ("Período", "Periodo", "PERIODO", "PERÍODO"):
        if candidato in df.columns:
            col_periodo = candidato
            break
    if col_periodo is None:
        return []
    return [str(p).strip() for p in df[col_periodo].dropna().astype(str).unique().tolist() if str(p).strip()]


def _release_manifest_url() -> str:
    release_cfg = _release_config_app()
    return f"{release_cfg.release_base_url}/manifest.json"


def _bundled_manifest_path_cache() -> Path:
    return Path(__file__).resolve().parent / "data" / "cache" / "manifest.json"


def _manifest_expected_quarterly_ref_cache(manifest: dict | None) -> str:
    if not isinstance(manifest, dict):
        return ""
    expected_periods = manifest.get("expected_periods")
    if not isinstance(expected_periods, dict):
        return ""
    return _periodo_ref_cache(expected_periods.get("quarterly"))


def _manifest_generated_token_cache(manifest: dict | None) -> str:
    if not isinstance(manifest, dict):
        return ""
    return str(manifest.get("generated_at_utc") or manifest.get("_erro") or "")


def _bundled_manifest_token_cache() -> str:
    path = _bundled_manifest_path_cache()
    try:
        stat = path.stat()
    except OSError:
        return "missing"
    return f"{stat.st_mtime_ns}:{stat.st_size}"


def _manifest_official_cache() -> Optional[dict]:
    from utils.ifdata_cache.official_store import get_official_read_snapshot
    snapshot = get_official_read_snapshot()
    if snapshot is None:
        return None
    manager = get_cache_manager()
    caches = {}
    for name in manager.listar_caches():
        cache = manager.get_cache(name)
        info = cache.get_info()
        if not info.get("existe"):
            continue
        data, _ = cache.coherent_read_paths()
        logical = data.relative_to(snapshot.root).as_posix()
        periods = [str(value) for value in (info.get("periodos") or [])]
        refs = [value for value in (_periodo_ref_cache(period) for period in periods) if value]
        caches[name] = {"sha256": snapshot.manifest["files"][logical]["sha256"],
                        "max_period": max(refs) if refs else "",
                        "period_count": info.get("total_periodos", len(set(periods))),
                        "record_count": info.get("total_registros", 0),
                        "timestamp_salvamento": info.get("timestamp_salvamento")}
    return {"official_revision_id": snapshot.revision_id,
            "generated_at_utc": snapshot.manifest.get("created_at_utc"), "caches": caches}


@revision_cache_data(ttl=300, show_spinner=False)
def _carregar_manifest_bundled_cache(cache_token: str = "") -> dict:
    official = _manifest_official_cache()
    if official is not None:
        return official
    path = _bundled_manifest_path_cache()
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else {"_erro": "manifesto bundled inválido"}
    except FileNotFoundError:
        return {"_erro": "manifesto bundled ausente"}
    except Exception as exc:
        return {"_erro": str(exc)}


@revision_cache_data(ttl=60, show_spinner=False)
def _carregar_manifest_release_cache(url: str, cache_token: str = "") -> dict:
    official = _manifest_official_cache()
    if official is not None:
        return official
    try:
        headers = {"Cache-Control": "no-cache", "Pragma": "no-cache"}
        cache_parts = [str(cache_token).strip()] if str(cache_token or "").strip() else []
        cache_parts.append(str(int(time.time() // 60)))
        params = {"cache_bust": "|".join(cache_parts)}
        response = requests.get(url, timeout=20, headers=headers, params=params)
        if response.status_code != 200:
            return {"_erro": f"HTTP {response.status_code}"}
        payload = response.json()
        return payload if isinstance(payload, dict) else {"_erro": "manifesto inválido"}
    except Exception as exc:
        return {"_erro": str(exc)}


def _periodo_maximo_manifest_cache(manifest: dict | None, cache_name: str) -> str:
    if isinstance(manifest, (list, tuple)):
        refs = [
            _periodo_maximo_manifest_cache(item, cache_name)
            for item in manifest
        ]
        refs = [ref for ref in refs if ref]
        return max(refs, key=_periodo_sort_key_cache) if refs else ""
    if not isinstance(manifest, dict):
        return ""
    caches = manifest.get("caches") if isinstance(manifest.get("caches"), dict) else {}
    cache_info = caches.get(cache_name) if isinstance(caches.get(cache_name), dict) else {}
    refs = []
    for value in (
        cache_info.get("max_period"),
        cache_info.get("max_period_ref"),
        (manifest.get("expected_periods") or {}).get("quarterly")
        if isinstance(manifest.get("expected_periods"), dict)
        else None,
    ):
        ref = _periodo_ref_cache(value)
        if ref:
            refs.append(ref)
    return max(refs, key=_periodo_sort_key_cache) if refs else ""


def _manifest_ref_resumo_cache(manifest: dict | None, cache_names: Sequence[str]) -> str:
    if not isinstance(manifest, dict):
        return "-"
    erro = manifest.get("_erro")
    if erro:
        return f"erro: {erro}"
    partes = []
    for cache_name in cache_names:
        ref = _periodo_maximo_manifest_cache(manifest, cache_name)
        partes.append(f"{cache_name} {_periodo_yyyymm_para_exibicao(ref) if ref else '-'}")
    expected = _manifest_expected_quarterly_ref_cache(manifest)
    if expected:
        partes.append(f"esperado {_periodo_yyyymm_para_exibicao(expected)}")
    generated = _manifest_generated_token_cache(manifest)
    if generated:
        partes.append(f"gerado {generated}")
    return " | ".join(partes) if partes else "-"


def _manifest_items_cache(manifest: dict | Sequence[dict] | None) -> list[dict]:
    if isinstance(manifest, dict):
        return [manifest]
    if isinstance(manifest, (list, tuple)):
        return [item for item in manifest if isinstance(item, dict)]
    return []


def _manifest_release_base_url_cache(manifest: dict | None) -> str:
    if not isinstance(manifest, dict):
        return ""
    release_info = manifest.get("release")
    if not isinstance(release_info, dict):
        return ""
    return str(release_info.get("release_base_url") or "").strip().rstrip("/")


def _release_base_candidates_cache(manifest: dict | Sequence[dict] | None, cache_name: str) -> list[str]:
    candidates = []
    for item in _manifest_items_cache(manifest):
        base_url = _manifest_release_base_url_cache(item)
        ref = _periodo_maximo_manifest_cache(item, cache_name)
        if base_url and ref:
            candidates.append((ref, base_url))
    candidates.sort(key=lambda pair: _periodo_sort_key_cache(pair[0]), reverse=True)
    ordered = []
    seen = set()
    for _, base_url in candidates:
        if base_url in seen:
            continue
        seen.add(base_url)
        ordered.append(base_url)
    return ordered


def _baixar_cache_release_base_cache(
    cache_name: str,
    release_base_url: str,
    *,
    expected_sha256: str = "",
) -> CacheResult:
    from utils.ifdata_cache.official_store import get_official_read_snapshot, OfficialReadOnlyError
    if get_official_read_snapshot() is not None:
        raise OfficialReadOnlyError("A revisão oficial não admite fallback de download GitHub")
    asset_url = f"{release_base_url.rstrip('/')}/{cache_name}_dados.parquet"
    try:
        response = requests.get(
            asset_url,
            timeout=120,
            headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
            params={"cache_bust": str(int(time.time() * 1000))},
        )
        if response.status_code != 200:
            return CacheResult(
                sucesso=False,
                mensagem=f"fallback {asset_url} retornou HTTP {response.status_code}",
                fonte="nenhum",
            )
        content_sha256 = hashlib.sha256(response.content).hexdigest()
        expected_sha256 = str(expected_sha256 or "").strip().lower()
        if expected_sha256 and content_sha256.lower() != expected_sha256:
            return CacheResult(
                sucesso=False,
                mensagem=(
                    f"integridade inválida para {asset_url}: "
                    f"sha256 recebido {content_sha256}, esperado {expected_sha256}"
                ),
                fonte="nenhum",
            )
        import io

        df = pd.read_parquet(io.BytesIO(response.content))
        from utils.ifdata_cache.institution_registry import INSTITUTION_NAMED_CACHE_NAMES, validate_institution_names
        if cache_name in INSTITUTION_NAMED_CACHE_NAMES:
            valid, message = validate_institution_names(df)
            if not valid:
                return CacheResult(sucesso=False, mensagem=message, fonte="nenhum")
        return CacheResult(
            sucesso=True,
            mensagem=f"Baixado de fallback canônico: {len(df)} registros",
            dados=df,
            metadata={"sha256": content_sha256},
            fonte=f"github_releases_fallback:{release_base_url}",
        )
    except Exception as exc:
        return CacheResult(
            sucesso=False,
            mensagem=f"falha no fallback {asset_url}: {exc}",
            fonte="nenhum",
        )


def _salvar_cache_fallback_local(manager, cache_name: str, result: CacheResult) -> CacheResult:
    from utils.ifdata_cache.official_store import get_official_read_snapshot, OfficialReadOnlyError
    if get_official_read_snapshot() is not None:
        raise OfficialReadOnlyError("Salvamento de fallback exige workspace privado do worker")
    if not result.sucesso or result.dados is None:
        return result
    cache = manager.get_cache(cache_name) if manager is not None else None
    if cache is None:
        return result
    saved = cache.salvar_local(result.dados, fonte=result.fonte)
    if not saved.sucesso:
        return saved
    result.metadata = saved.metadata
    return result


def _manifest_period_count_cache(manifest: dict | Sequence[dict] | None, cache_name: str) -> int:
    counts = []
    for item in _manifest_items_cache(manifest):
        caches = item.get("caches") if isinstance(item.get("caches"), dict) else {}
        cache_info = caches.get(cache_name) if isinstance(caches.get(cache_name), dict) else {}
        try:
            count = int(cache_info.get("period_count") or 0)
        except (TypeError, ValueError):
            count = 0
        if count > 0:
            counts.append(count)
    return max(counts) if counts else 0


def _cache_period_status_from_result(cache_name: str, result, manifest: dict | None) -> dict:
    dados = getattr(result, "dados", None)
    metadata = getattr(result, "metadata", None) or {}
    periodos = _periodos_from_df_cache(dados)
    if not periodos:
        periodos = metadata.get("periodos") if isinstance(metadata, dict) else None
    periodos = [str(periodo).strip() for periodo in (periodos or []) if str(periodo or "").strip()]
    local_period = _max_periodo_cache(periodos)
    local_ref = _periodo_ref_cache(local_period)
    release_ref = _periodo_maximo_manifest_cache(manifest, cache_name)
    local_period_count = len(set(periodos))
    release_period_count = _manifest_period_count_cache(manifest, cache_name)
    stale_period = bool(release_ref and (not local_ref or local_ref < release_ref))
    stale_count = bool(release_period_count and local_period_count < release_period_count)
    return {
        "cache": cache_name,
        "local_period": local_period,
        "local_ref": local_ref,
        "local_period_count": local_period_count,
        "release_ref": release_ref,
        "release_period_count": release_period_count,
        "fonte": getattr(result, "fonte", ""),
        "stale": stale_period or stale_count,
    }


def _carregar_cache_com_freshness(manager, cache_name: str, manifest: dict | None):
    from utils.ifdata_cache.official_store import get_official_read_snapshot
    if get_official_read_snapshot() is not None:
        result = manager.carregar(cache_name)
        status = _cache_period_status_from_result(cache_name, result, _manifest_official_cache())
        status.update(remote_forced=False, fallback_release_base="", official_revision_id=get_official_read_snapshot().revision_id)
        return result, status
    result = manager.carregar(cache_name)
    status = _cache_period_status_from_result(cache_name, result, manifest)
    if status["stale"]:
        result = manager.carregar(cache_name, forcar_remoto=True)
        status = _cache_period_status_from_result(cache_name, result, manifest)
        status["remote_forced"] = True
        status["fallback_release_base"] = ""
        if status["stale"]:
            for release_base_url in _release_base_candidates_cache(manifest, cache_name):
                fallback_result = _baixar_cache_release_base_cache(cache_name, release_base_url)
                fallback_status = _cache_period_status_from_result(cache_name, fallback_result, manifest)
                fallback_status["remote_forced"] = True
                fallback_status["fallback_release_base"] = release_base_url
                if fallback_result.sucesso and not fallback_status["stale"]:
                    result = _salvar_cache_fallback_local(manager, cache_name, fallback_result)
                    status = _cache_period_status_from_result(cache_name, result, manifest)
                    status["remote_forced"] = True
                    status["fallback_release_base"] = release_base_url
                    break
    else:
        status["remote_forced"] = False
        status["fallback_release_base"] = ""
    return result, status


def _manifest_cache_entry_cache(manifest: dict | None, cache_name: str) -> dict:
    if not isinstance(manifest, dict):
        return {}
    caches = manifest.get("caches") if isinstance(manifest.get("caches"), dict) else {}
    entry = caches.get(cache_name)
    return entry if isinstance(entry, dict) else {}


def _carteira_4966_manifest_entry(manifest: dict | None) -> dict:
    return _manifest_cache_entry_cache(manifest, "carteira_instrumentos")


def _carteira_4966_release_token(manifest: dict | None) -> str:
    carteira_entry = _carteira_4966_manifest_entry(manifest)
    ativo_entry = _manifest_cache_entry_cache(manifest, "ativo")
    parts = [
        _EXPECTED_CACHE_RELEASE_TAG,
        str(carteira_entry.get("sha256") or ""),
        str(carteira_entry.get("max_period_ref") or carteira_entry.get("max_period") or ""),
        str(carteira_entry.get("period_count") or ""),
        str(ativo_entry.get("sha256") or ""),
        str(ativo_entry.get("max_period_ref") or ativo_entry.get("max_period") or ""),
        str(ativo_entry.get("period_count") or ""),
        _manifest_generated_token_cache(manifest),
    ]
    return "|".join(parts)


def _arquivo_sha256_cache(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _filtrar_periodos_carteira_4966(
    dados: pd.DataFrame | None,
    periodos: Sequence[str],
) -> pd.DataFrame:
    if dados is None or dados.empty:
        return pd.DataFrame()
    out = _normalizar_nomes_carteira(dados)
    col_periodo = next(
        (column for column in ("Período", "Periodo") if column in out.columns),
        None,
    )
    periodos_normalizados = {str(periodo).strip() for periodo in periodos if str(periodo).strip()}
    if col_periodo is None or not periodos_normalizados:
        return out.copy()
    return out[out[col_periodo].astype(str).str.strip().isin(periodos_normalizados)].copy()


def _load_carteira_4966_ativo_periods_impl(
    manifest: dict | None,
    periodos: Sequence[str],
) -> tuple[pd.DataFrame, dict]:
    """Carrega o Rel. 2 fixado ao mesmo manifesto usado pela Carteira 4.966.

    O recorte genérico de cache considera apenas o arquivo local. Como assets de
    GitHub Release são substituídos no mesmo tag, esse arquivo pode permanecer
    defasado mesmo após a atualização do manifesto. Aqui o SHA-256 publicado é a
    fonte de verdade: um arquivo divergente é substituído pelo asset verificado
    antes de calcular PDD.
    """
    manager = get_cache_manager()
    cache = manager.get_cache("ativo") if manager is not None else None
    if cache is None:
        return pd.DataFrame(), {
            "valid": False,
            "integrity_verified": False,
            "error": "cache Ativo (Relatório 2) não registrado",
        }

    from utils.ifdata_cache.official_store import get_official_read_snapshot
    snapshot = get_official_read_snapshot()
    if snapshot is not None:
        result = cache.carregar_local()
        if not result.sucesso or result.dados is None:
            return pd.DataFrame(), {"valid": False, "integrity_verified": False, "error": result.mensagem}
        status = {"valid": True, "integrity_verified": True, "source": result.fonte,
                  "official_revision_id": snapshot.revision_id}
        return _filtrar_periodos_carteira_4966(result.dados, periodos), status

    entry = _manifest_cache_entry_cache(manifest, "ativo")
    expected_sha256 = str(entry.get("sha256") or "").strip().lower()
    local_integrity_verified = False
    if cache.arquivo_dados.exists() and expected_sha256:
        try:
            local_integrity_verified = (
                _arquivo_sha256_cache(cache.arquivo_dados).lower() == expected_sha256
            )
        except OSError:
            local_integrity_verified = False

    if local_integrity_verified or not expected_sha256:
        local_result = cache.carregar_local() if cache.existe() else None
        if local_result is not None and local_result.sucesso and local_result.dados is not None:
            status = {
                "valid": True,
                "integrity_verified": local_integrity_verified,
                "source": local_result.fonte,
            }
            if not expected_sha256:
                status["warning"] = (
                    "manifesto do release sem digest do Relatório 2; "
                    "usando o cache local disponível"
                )
            return _filtrar_periodos_carteira_4966(local_result.dados, periodos), status

    remote_result = _baixar_cache_release_base_cache(
        "ativo",
        _CARTEIRA_4966_RELEASE_BASE_URL,
        expected_sha256=expected_sha256,
    )
    if remote_result.sucesso and remote_result.dados is not None:
        _salvar_cache_fallback_local(manager, "ativo", remote_result)
        status = {
            "valid": True,
            "integrity_verified": bool(expected_sha256),
            "source": remote_result.fonte,
        }
        if not expected_sha256:
            status["warning"] = (
                "Relatório 2 baixado sem digest publicado no manifesto; "
                "a origem foi validada, mas a integridade não pôde ser fixada"
            )
        return _filtrar_periodos_carteira_4966(remote_result.dados, periodos), status

    return pd.DataFrame(), {
        "valid": False,
        "integrity_verified": False,
        "error": getattr(
            remote_result,
            "mensagem",
            "falha ao carregar o cache Ativo (Relatório 2)",
        ),
    }


def _carteira_4966_result_status(result, manifest: dict | None) -> dict:
    status = _cache_period_status_from_result("carteira_instrumentos", result, manifest)
    dados = getattr(result, "dados", None)
    quality_check = validate_carteira_4966_quality(
        dados if isinstance(dados, pd.DataFrame) else None
    )
    metric_coverage: dict[str, dict[str, dict[str, float | int]]] = {}
    incomplete_metric_periods: dict[str, list[str]] = {}
    for metric_name in CARTEIRA_4966_METRIC_COLUMNS:
        coverage_by_period = {}
        incomplete_periods = []
        for period_ref in CARTEIRA_4966_REQUIRED_PERIODS:
            period_quality = quality_check.get("coverage_by_period", {}).get(period_ref)
            if not isinstance(period_quality, dict):
                continue
            coverage_ratio = float(
                period_quality.get("coverage", {}).get(metric_name, 0.0)
            )
            coverage_by_period[period_ref] = {
                "valid_rows": int(
                    period_quality.get("valid_counts", {}).get(metric_name, 0)
                ),
                "total_rows": int(period_quality.get("record_count", 0)),
                "eligible_rows": int(period_quality.get("eligible_total_count", 0)),
                "coverage_ratio": coverage_ratio,
            }
            if coverage_ratio < CARTEIRA_4966_MINIMUM_COVERAGE:
                incomplete_periods.append(period_ref)
        metric_coverage[metric_name] = coverage_by_period
        if incomplete_periods:
            incomplete_metric_periods[metric_name] = incomplete_periods
    status["missing_columns"] = quality_check.get("missing_columns", [])
    status["missing_required_periods"] = quality_check.get("missing_periods", [])
    status["metric_coverage"] = metric_coverage
    status["incomplete_metric_periods"] = incomplete_metric_periods
    status["quality_check"] = quality_check
    status["quality_warnings"] = quality_check.get("warnings", [])
    status["valid"] = bool(
        getattr(result, "sucesso", False)
        and isinstance(dados, pd.DataFrame)
        and not dados.empty
        and quality_check.get("success", False)
        and not status["stale"]
    )
    return status


def _load_carteira_4966_data_impl(manifest: dict | None):
    """Carrega o Rel. 16 do release curado e normaliza a identidade histórica."""
    manager = get_cache_manager()
    cache = manager.get_cache("carteira_instrumentos")
    if cache is None:
        return None, {"valid": False, "error": "cache carteira_instrumentos não registrado"}

    from utils.ifdata_cache.official_store import get_official_read_snapshot
    snapshot = get_official_read_snapshot()
    if snapshot is not None:
        result = cache.carregar_local()
        status = _carteira_4966_result_status(result, _manifest_official_cache())
        status.update(integrity_verified=bool(result.sucesso), official_revision_id=snapshot.revision_id)
        if not status["valid"]:
            status["error"] = result.mensagem if not result.sucesso else "Carteira da revisão oficial reprovada no controle de qualidade"
            return None, status
        prepared = canonicalize_institution_history(result.dados, base_dir=APP_DIR)
        status["identity_collision_count"] = int(prepared.attrs.get("institution_identity_collision_count", 0))
        return prepared, status

    entry = _carteira_4966_manifest_entry(manifest)
    expected_sha256 = str(entry.get("sha256") or "").strip().lower()
    local_integrity_verified = False
    local_result = None

    if cache.arquivo_dados.exists() and expected_sha256:
        try:
            local_integrity_verified = _arquivo_sha256_cache(cache.arquivo_dados).lower() == expected_sha256
        except OSError:
            local_integrity_verified = False
    if not local_integrity_verified and expected_sha256 and cache.existe():
        local_candidate = cache.carregar_local()
        candidate_status = _carteira_4966_result_status(local_candidate, manifest)
        local_is_newer = bool(
            candidate_status.get("local_ref", "") > candidate_status.get("release_ref", "")
            or candidate_status.get("local_period_count", 0)
            > candidate_status.get("release_period_count", 0)
        )
        if candidate_status["valid"] and local_is_newer:
            prepared = canonicalize_institution_history(local_candidate.dados, base_dir=APP_DIR)
            candidate_status["integrity_verified"] = False
            candidate_status["warning"] = (
                "cache local mais recente que o release curado; usando a atualização local validada"
            )
            candidate_status["identity_collision_count"] = int(
                prepared.attrs.get("institution_identity_collision_count", 0)
            )
            return prepared, candidate_status
    if local_integrity_verified or not expected_sha256:
        local_result = cache.carregar_local()
        local_status = _carteira_4966_result_status(local_result, manifest)
        if local_status["valid"]:
            local_status["integrity_verified"] = local_integrity_verified
            if not expected_sha256:
                local_status["warning"] = (
                    "manifesto do release curado indisponível ou sem digest; "
                    "usando cache local com cobertura validada"
                )
            prepared = canonicalize_institution_history(local_result.dados, base_dir=APP_DIR)
            local_status["identity_collision_count"] = int(
                prepared.attrs.get("institution_identity_collision_count", 0)
            )
            return prepared, local_status

    remote_result = _baixar_cache_release_base_cache(
        "carteira_instrumentos",
        _CARTEIRA_4966_RELEASE_BASE_URL,
        expected_sha256=expected_sha256,
    )
    remote_status = _carteira_4966_result_status(remote_result, manifest)
    if remote_status["valid"]:
        remote_result = _salvar_cache_fallback_local(manager, "carteira_instrumentos", remote_result)
        prepared = canonicalize_institution_history(remote_result.dados, base_dir=APP_DIR)
        remote_status = _carteira_4966_result_status(remote_result, manifest)
        remote_status["integrity_verified"] = bool(expected_sha256)
        remote_status["identity_collision_count"] = int(
            prepared.attrs.get("institution_identity_collision_count", 0)
        )
        return prepared, remote_status

    if local_result is None and cache.existe():
        local_result = cache.carregar_local()
    if local_result is not None:
        local_status = _carteira_4966_result_status(local_result, manifest)
        if local_status["valid"]:
            prepared = canonicalize_institution_history(local_result.dados, base_dir=APP_DIR)
            local_status["integrity_verified"] = False
            local_status["warning"] = (
                "release curado indisponível; usando cache local com cobertura validada, "
                "mas sem confirmação de integridade"
            )
            local_status["identity_collision_count"] = int(
                prepared.attrs.get("institution_identity_collision_count", 0)
            )
            return prepared, local_status

        error_message = getattr(remote_result, "mensagem", "falha ao carregar release curado")
        local_status["error"] = (
            f"{error_message}. O cache local também foi rejeitado porque não contém "
            "todos os períodos obrigatórios de mar/25 a mar/26 com cobertura e integridade "
            "mínimas no Total Geral, na classificação, na Inadimplência e nos Ativos problemáticos."
        )
        local_status["remote_error"] = error_message
        return None, local_status

    error_message = getattr(remote_result, "mensagem", "falha ao carregar release curado")
    remote_status["error"] = error_message
    return None, remote_status


@revision_cache_data(ttl=3600, show_spinner=False)
def load_carteira_4966_data(release_token: str, manifest_payload: str):
    """Carrega usando exatamente o manifesto que originou a chave de cache."""
    try:
        manifest = json.loads(manifest_payload)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        manifest = {"_erro": f"manifesto serializado inválido: {exc}"}
    if not isinstance(manifest, dict):
        manifest = {"_erro": "manifesto serializado não é um objeto"}
    return _load_carteira_4966_data_impl(manifest)


@revision_cache_data(ttl=3600, show_spinner=False)
def load_carteira_4966_ativo_periods(
    release_token: str,
    manifest_payload: str,
    periodos: tuple[str, ...],
):
    """Carrega a Perda Esperada usando o digest que compõe ``release_token``."""
    del release_token  # Faz parte da chave do cache Streamlit.
    try:
        manifest = json.loads(manifest_payload)
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        manifest = {"_erro": f"manifesto serializado inválido: {exc}"}
    if not isinstance(manifest, dict):
        manifest = {"_erro": "manifesto serializado não é um objeto"}
    return _load_carteira_4966_ativo_periods_impl(manifest, periodos)


def _periodos_catalogo_dre_individual(
    df_periodos: pd.DataFrame,
    *,
    ano_inicial: int = 2025,
    mes_inicial: int = 3,
) -> pd.DataFrame:
    if df_periodos is None or df_periodos.empty or "Periodo" not in df_periodos.columns:
        return pd.DataFrame(columns=["Periodo", "ano", "mes"])
    catalogo = df_periodos[["Periodo", "ano", "mes"]].dropna(subset=["Periodo", "ano", "mes"]).copy()
    if catalogo.empty:
        return pd.DataFrame(columns=["Periodo", "ano", "mes"])
    catalogo["Periodo"] = catalogo["Periodo"].astype(str)
    catalogo["ano"] = pd.to_numeric(catalogo["ano"], errors="coerce").astype("Int64")
    catalogo["mes"] = pd.to_numeric(catalogo["mes"], errors="coerce").astype("Int64")
    catalogo = catalogo.dropna(subset=["ano", "mes"]).copy()
    catalogo = catalogo[
        catalogo["mes"].isin([3, 6, 9, 12])
        & (catalogo["ano"] >= ano_inicial)
        & ((catalogo["ano"] > ano_inicial) | (catalogo["mes"] >= mes_inicial))
    ]
    return (
        catalogo.drop_duplicates(subset=["Periodo"])
        .sort_values(["ano", "mes", "Periodo"])
        .reset_index(drop=True)
    )


def _default_periodos_dre_individual(periodos_catalogo: pd.DataFrame) -> list[str]:
    if periodos_catalogo is None or periodos_catalogo.empty:
        return []
    periodos_opcoes = periodos_catalogo["Periodo"].astype(str).tolist()
    periodo_mais_recente = periodos_opcoes[-1]
    info_mais_recente = periodos_catalogo[periodos_catalogo["Periodo"].astype(str) == periodo_mais_recente].iloc[-1]
    if int(info_mais_recente.get("mes") or 0) == 3:
        ano_anterior = int(info_mais_recente.get("ano") or 0) - 1
        periodo_dez_anterior = periodos_catalogo[
            (periodos_catalogo["ano"] == ano_anterior) & (periodos_catalogo["mes"] == 12)
        ]["Periodo"].astype(str).tolist()
        if periodo_dez_anterior:
            return [periodo_dez_anterior[-1], periodo_mais_recente]
    if len(periodos_opcoes) >= 2:
        return periodos_opcoes[-2:]
    return [periodo_mais_recente]


def _intervalo_periodos_cache(info_local: dict) -> tuple[str, str]:
    """Retorna período inicial/final disponível no cache local."""
    periodos = info_local.get("periodos") or []
    periodos_norm = sorted({p for p in (_normalizar_periodo_cache(x) for x in periodos) if p})
    if not periodos_norm:
        return "-", "-"
    return (
        _periodo_yyyymm_para_exibicao(periodos_norm[0]),
        _periodo_yyyymm_para_exibicao(periodos_norm[-1]),
    )


def _versao_local_cache(info_local: dict) -> str:
    """Retorna carimbo de versão local (timestamp do metadata)."""
    ts = info_local.get("timestamp_salvamento")
    if not ts:
        return "-"
    try:
        dt = datetime.fromisoformat(str(ts))
        return dt.strftime("%d/%m/%Y %H:%M")
    except Exception:
        return str(ts)


def _inferir_periodo_api_padrao() -> str:
    """Infere um período YYYYMM padrão a partir do metadata do cache principal."""
    try:
        manager = get_cache_manager()
        cache_principal = manager.get_cache("principal") if manager else None
        meta_path = getattr(cache_principal, "arquivo_metadata", None)
        if meta_path is None or not meta_path.exists():
            return "202503"
        meta = json.loads(meta_path.read_text())
        periodos = meta.get("periodos") or []
        if not periodos:
            return "202503"
        ultimo = sorted(periodos, key=lambda p: (int(p.split("/")[1]), int(p.split("/")[0])))[-1]
        return _periodo_exibicao_para_api_local(ultimo) or "202503"
    except Exception:
        return "202503"

@revision_cache_data(ttl=900, show_spinner=False)
def _diagnosticar_ifdata_resumo(periodo_api: str, termo_busca: str):
    """Diagnóstico objetivo da presença de IF no Relatório 1 (Resumo) do IFData."""
    from utils.ifdata_cache.extractor import (
        extrair_cadastro,
        extrair_valores,
        _normalizar_nome_coluna,
        VARIAVEIS_RESUMO_API,
    )

    termo = (termo_busca or "").strip()
    if not periodo_api or not termo:
        return {"erro": "período e termo são obrigatórios"}

    df_cad = extrair_cadastro(periodo_api)
    df_val = extrair_valores(periodo_api, relatorio=1)

    col_nome = None
    for candidato in ["NomeInstituicao", "NomeInstituição", "NomeInstituicaoCompleto"]:
        if candidato in df_cad.columns:
            col_nome = candidato
            break

    resultado = {
        "periodo": periodo_api,
        "termo": termo,
        "cadastro_total": len(df_cad),
        "valores_total": len(df_val),
        "cadastro_match": [],
        "codinst_match": [],
        "vars_resumo_match": [],
        "erro": None,
    }

    if df_cad.empty or not col_nome:
        resultado["erro"] = "cadastro vazio ou coluna de nome não encontrada"
        return resultado

    mask = df_cad[col_nome].astype(str).str.contains(termo, case=False, na=False)
    df_match = df_cad.loc[mask, ["CodInst", col_nome]].drop_duplicates()
    resultado["cadastro_match"] = df_match[col_nome].astype(str).head(10).tolist()
    codinsts = df_match["CodInst"].dropna().astype(str).unique().tolist()
    resultado["codinst_match"] = codinsts

    if not codinsts or df_val.empty:
        return resultado

    df_val = df_val.copy()
    if "NomeColuna" in df_val.columns:
        df_val["NomeColuna"] = df_val["NomeColuna"].apply(_normalizar_nome_coluna)
    variaveis_norm = set(_normalizar_nome_coluna(v) for v in VARIAVEIS_RESUMO_API)

    df_val = df_val[df_val["CodInst"].astype(str).isin(codinsts)]
    df_val_vars = df_val[df_val["NomeColuna"].isin(variaveis_norm)]
    resultado["vars_resumo_match"] = sorted(df_val_vars["NomeColuna"].dropna().unique().tolist())

    return resultado


def ordenar_bancos_com_alias(bancos: list, dict_aliases: dict = None) -> list:
    """Ordena instituições por nome oficial."""
    _ = dict_aliases

    def sort_key(nome):
        nome = str(nome)
        primeiro_char = nome[0].lower() if nome else "z"
        if primeiro_char.isdigit():
            return (1, nome.lower())
        return (0, nome.lower())

    bancos_validos = {str(banco) for banco in bancos if pd.notna(banco)}
    return sorted(bancos_validos, key=sort_key)


# --- Defaults helpers ---

ITAU_UNIBANCO_CODINST_DEFAULT = "1000080099"
ITAU_UNIBANCO_CONGLOMERADO_DEFAULT = "80099 - ITAU"
ITAU_UNIBANCO_LABEL_DEFAULT = "ITAU - PRUDENCIAL"


def _normalizar_codigo_institucional(valor) -> str:
    """Normaliza CodInst/idBacen para comparação determinística de defaults."""
    if valor is None or pd.isna(valor):
        return ""
    digitos = re.sub(r"\D", "", str(valor))
    return digitos.lstrip("0") or digitos


def _score_label_itau_unibanco(label) -> Optional[int]:
    """Prioriza Itaú Unibanco sem matching por substring (ex.: Itaúna)."""
    if label is None or pd.isna(label):
        return None
    txt = _normalizar_texto_sem_acento(str(label))
    txt_simplificado = re.sub(r"[^A-Z0-9]+", " ", txt).strip()
    tokens = set(txt_simplificado.split())

    if txt in {ITAU_UNIBANCO_LABEL_DEFAULT, "ITAU PRUDENCIAL"}:
        return 0
    if {"ITAU", "PRUDENCIAL"}.issubset(tokens):
        return 1
    if {"ITAU", "UNIBANCO"}.issubset(tokens):
        return 2
    if "ITAU" in tokens and "BANCO" in tokens:
        return 3
    if "ITAU" in tokens and not tokens.intersection({"COOPERATIVA", "FUNCIONARIOS", "CREDITO", "ITAUNA"}):
        return 10
    return None


def _indice_default_itau_unibanco(
    opcoes: list,
    *,
    labels: Optional[list] = None,
    codigos: Optional[list] = None,
    fallback_index: int = 0,
) -> int:
    """Índice default do Itaú Unibanco usando CodInst/idBacen quando disponível."""
    if not opcoes:
        return 0

    alvo_codigo = _normalizar_codigo_institucional(ITAU_UNIBANCO_CODINST_DEFAULT)
    if codigos is not None:
        for idx, codigo in enumerate(codigos[: len(opcoes)]):
            if _normalizar_codigo_institucional(codigo) == alvo_codigo:
                return idx

    labels_busca = labels if labels is not None else opcoes
    candidatos = []
    for idx, label in enumerate(labels_busca[: len(opcoes)]):
        score = _score_label_itau_unibanco(label)
        if score is not None:
            candidatos.append((score, idx))
    if candidatos:
        return min(candidatos, key=lambda item: (item[0], item[1]))[1]

    if 0 <= fallback_index < len(opcoes):
        return fallback_index
    return 0


def _snapshot_select_institution(instituicao: str) -> None:
    """Atualiza seleção única da Snapshot a partir da busca rankeada."""
    instituicao_str = str(instituicao).strip()
    if instituicao_str:
        st.session_state["snapshot_banco"] = instituicao_str
    st.session_state["snapshot_banco_search"] = ""


def _snapshot_clear_institution_search() -> None:
    st.session_state["snapshot_banco_search"] = ""


def _render_snapshot_institution_selector(bancos: list[str]) -> Optional[str]:
    """Renderiza seletor de instituição com busca precisa e seleção única."""
    if not bancos:
        return None

    idx_default = _indice_default_itau_unibanco(bancos)
    default_banco = bancos[idx_default] if 0 <= idx_default < len(bancos) else bancos[0]
    banco_atual = str(st.session_state.get("snapshot_banco") or "").strip()
    if banco_atual not in bancos:
        banco_atual = default_banco
        st.session_state["snapshot_banco"] = banco_atual

    query = st.text_input(
        "Buscar instituição",
        key="snapshot_banco_search",
        placeholder="Buscar outra instituição: nome, sigla ou alias",
        label_visibility="collapsed",
    )

    query_clean = str(query or "").strip()
    if query_clean:
        matches = search_institutions(bancos, query_clean, limit=8)
        if matches:
            st.caption("Resultados mais relevantes")
            for idx, match in enumerate(matches):
                digest = hashlib.sha1(str(match).encode("utf-8")).hexdigest()[:10]
                label = f"{'Selecionada: ' if match == banco_atual else ''}{match}"
                st.button(
                    label,
                    key=f"snapshot_bank_match_{idx}_{digest}",
                    width="stretch",
                    on_click=_snapshot_select_institution,
                    args=(match,),
                )
        else:
            st.info("Nenhuma instituição relevante encontrada para a busca.")
        st.button(
            "Limpar busca",
            key="snapshot_bank_clear_search",
            on_click=_snapshot_clear_institution_search,
        )
    return banco_atual

# Nomes-alvo para defaults (slug normalizado → possíveis matches)
_BANCOS_DEFAULT_SLUGS = [
    ("itau", "itaú"),
    ("santander",),
    ("banco do brasil", "bb"),
    ("btg", "btg pactual"),
    ("bradesco",),
]


def _encontrar_bancos_default(bancos_disponiveis: list, slugs=None) -> list:
    """Encontra bancos nos disponíveis por matching fuzzy de substrings."""
    if slugs is None:
        slugs = _BANCOS_DEFAULT_SLUGS
    resultado = []
    for grupo in slugs:
        encontrado = None
        for slug in grupo:
            for banco in bancos_disponiveis:
                if slug == banco.lower() or slug in banco.lower():
                    encontrado = banco
                    break
            if encontrado:
                break
        if encontrado and encontrado not in resultado:
            resultado.append(encontrado)
    return resultado


def _obter_top_instituicoes_por_ativo(df_periodo: pd.DataFrame, top_n: int) -> list[str]:
    """Retorna instituições Top N por Ativo Total para o período de referência."""
    if df_periodo is None or df_periodo.empty or top_n <= 0:
        return []
    if "Instituição" not in df_periodo.columns or "Ativo Total" not in df_periodo.columns:
        return []

    df_top = df_periodo[["Instituição", "Ativo Total"]].copy()
    df_top["Ativo Total"] = pd.to_numeric(df_top["Ativo Total"], errors="coerce")
    df_top = df_top.dropna(subset=["Instituição", "Ativo Total"])
    if df_top.empty:
        return []

    df_top = (
        df_top.sort_values(["Ativo Total", "Instituição"], ascending=[False, True])
        .drop_duplicates(subset=["Instituição"], keep="first")
        .head(int(top_n))
    )
    return df_top["Instituição"].tolist()


def _is_variavel_percentual(variavel: str) -> bool:
    if not variavel:
        return False
    if variavel in VARS_PERCENTUAL:
        return True
    return "Basileia" in variavel


def _percentual_pode_vir_em_0_100(variavel: Optional[str]) -> bool:
    if not variavel:
        return False
    return any(
        token in str(variavel)
        for token in (
            "Basileia",
            "Capital Principal",
            "CET1",
            "Capital T1",
            "Capital Nível I",
            "Capital Nivel I",
            "Capital Nivel",
            "Razão de Alavancagem",
            "Índice de Imobilização",
        )
    )


def _to_ptbr_decimal(texto: str) -> str:
    if texto is None:
        return ""
    return str(texto).replace(",", "X").replace(".", ",").replace("X", ".")


def _formatar_numero_ptbr(valor, decimais: int = 2) -> str:
    if valor is None or pd.isna(valor):
        return "N/A"
    try:
        valor_float = float(valor)
    except Exception:
        return "N/A"
    return _to_ptbr_decimal(f"{valor_float:.{decimais}f}")


def _formatar_percentual(valor, decimais: int = 2) -> str:
    if valor is None or pd.isna(valor):
        return "N/A"
    try:
        valor_float = float(valor)
    except Exception:
        return "N/A"
    # Métricas percentuais curadas usam escala interna decimal. Não inferir
    # escala por magnitude: coberturas > 100% são valores válidos.
    valor_float *= 100
    return f"{_formatar_numero_ptbr(valor_float, decimais)}%"


def _write_excel_number_or_blank(worksheet, row_idx: int, col_idx: int, valor, cell_format) -> None:
    valor_num = pd.to_numeric(pd.Series([valor]), errors="coerce").iloc[0]
    if pd.isna(valor_num):
        worksheet.write_blank(row_idx, col_idx, None, cell_format)
        return
    worksheet.write_number(row_idx, col_idx, float(valor_num), cell_format)


def _formatar_monetario_br_inteligente(valor, decimais: int = 1, usar_sufixo_mm_maiusculo: bool = False) -> str:
    """Formata valor monetário em pt-BR com unidade automática (MM/bi/tri)."""
    if valor is None or pd.isna(valor):
        return "N/D"
    try:
        valor_float = float(valor)
    except Exception:
        return "N/D"

    abs_v = abs(valor_float)
    sinal = "-" if valor_float < 0 else ""
    sufixo_mm = "MM" if usar_sufixo_mm_maiusculo else "mm"

    if abs_v >= 1_000_000_000_000:
        base = _to_ptbr_decimal(f"{abs_v / 1_000_000_000_000:,.{decimais}f}")
        return f"{sinal}R$ {base} tri"
    if abs_v >= 1_000_000_000:
        base = _to_ptbr_decimal(f"{abs_v / 1_000_000_000:,.{decimais}f}")
        return f"{sinal}R$ {base} bi"
    if abs_v >= 1_000_000:
        base = _to_ptbr_decimal(f"{abs_v / 1_000_000:,.{decimais}f}")
        return f"{sinal}R$ {base} {sufixo_mm}"
    base = _to_ptbr_decimal(f"{abs_v:,.2f}")
    return f"{sinal}R$ {base}"


def formatar_valor(valor, variavel):
    if pd.isna(valor) or valor == 0:
        return "N/A"

    if _is_variavel_percentual(variavel):
        return _formatar_percentual(valor)
    elif variavel in VARS_RAZAO:
        return f"{_formatar_numero_ptbr(valor)}x"
    elif variavel in VARS_MOEDAS:
        return _formatar_monetario_br_inteligente(valor, decimais=1, usar_sufixo_mm_maiusculo=True)
    elif variavel in VARS_CONTAGEM:
        return f"{valor:,.0f}".replace(",", ".")
    else:
        return _formatar_numero_ptbr(valor)

def get_axis_format(variavel, serie: Optional[pd.Series] = None):
    if variavel in {'Carteira de Crédito / PL', 'Carteira de Crédito Bruta / PL', 'Crédito/PL (%)', 'Crédito/PL', 'Ativo/PL'}:
        return {'tickformat': '.1f', 'ticksuffix': 'x', 'multiplicador': 1}
    if _is_variavel_percentual(variavel):
        return {'tickformat': '.2f', 'ticksuffix': '%', 'multiplicador': 100}
    elif variavel in VARS_MOEDAS:
        return {'tickformat': ',.0f', 'tickprefix': 'R$ ', 'ticksuffix': ' MM', 'multiplicador': 1/1e6}
    elif variavel in VARS_CONTAGEM:
        return {'tickformat': ',.0f', 'ticksuffix': '', 'multiplicador': 1}
    else:
        return {'tickformat': '.2f', 'ticksuffix': '', 'multiplicador': 1}


def _normalizar_percentual_display(serie: pd.Series, variavel: Optional[str] = None) -> pd.Series:
    serie_num = pd.to_numeric(serie, errors="coerce")
    if serie_num.empty:
        return serie_num
    if _percentual_pode_vir_em_0_100(variavel):
        serie_valid = serie_num.dropna().abs()
        if not serie_valid.empty and float(serie_valid.median()) >= 1:
            return serie_num
    return serie_num * 100


def _normalizar_basileia_display(serie: pd.Series) -> pd.Series:
    """Converte Basileia de base decimal (0-1) para display (0-100).

    Os dados de Basileia em dados_periodos são normalizados para base
    decimal (0-1) por _normalizar_indice_para_decimal / recalcular_metricas_derivadas.
    Para display, usa a mediana da série para detectar a escala de forma
    robusta (evitando o heurístico per-value ``abs <= 1`` que falha em
    corner cases como dupla divisão residual).

    - mediana < 1  → série em base decimal  → multiplicar por 100
    - mediana >= 1 → série já em base 0-100 → manter sem multiplicar
    """
    serie_num = pd.to_numeric(serie, errors="coerce")
    if serie_num.empty:
        return serie_num

    serie_valid = serie_num.dropna().abs()
    if serie_valid.empty:
        return serie_num

    med = float(serie_valid.median())

    if med < 1:
        # Base decimal (0-1) → converter para 0-100
        return serie_num * 100
    else:
        # Já em 0-100 → manter
        return serie_num


def _normalizar_capital_principal_display(serie: pd.Series) -> pd.Series:
    """Converte CET1/Capital Principal para display percentual (0-100) de forma robusta.

    Resolve o cenário recorrente de alternância 0.15% vs 15.00% quando há
    dupla divisão residual por 100 em alguma etapa do pipeline.

    Regras (para séries de capital regulatório):
    - q95 < 0.03 e med < 0.02  -> provável dupla divisão -> multiplicar por 10.000
    - med < 1                   -> base decimal normal -> multiplicar por 100
    - med >= 1                  -> já em 0-100         -> manter
    """
    serie_num = pd.to_numeric(serie, errors="coerce")
    if serie_num.empty:
        return serie_num

    serie_valid = serie_num.dropna().abs()
    if serie_valid.empty:
        return serie_num

    q95 = float(serie_valid.quantile(0.95))
    med = float(serie_valid.median())

    if q95 < 0.03 and med < 0.02:
        print(f"[DIAG][PCT][CET1] Reescala 10.000 aplicada: med={med:.6f}, q95={q95:.6f}")
        return serie_num * 10000
    if med < 1:
        return serie_num * 100
    return serie_num


def _normalizar_valor_indicador(valor, variavel: Optional[str]):
    """Normaliza valor bruto para escala interna consistente antes do display.

    Para variáveis percentuais, converte escala 0-100 para decimal (0-1),
    preservando valores já em decimal.
    """
    if valor is None or pd.isna(valor):
        return np.nan

    try:
        valor_num = float(valor)
    except Exception:
        return np.nan

    if _is_variavel_percentual(variavel) and _percentual_pode_vir_em_0_100(variavel) and abs(valor_num) > 1:
        return valor_num / 100
    return valor_num


def _selecionar_valor_delta(df_periodo: pd.DataFrame, instituicao: str, coluna_variavel: str):
    """Seleciona valor robusto para cálculo de delta em caso de duplicidades."""
    if df_periodo is None or df_periodo.empty or coluna_variavel not in df_periodo.columns:
        return np.nan

    serie = pd.to_numeric(
        df_periodo.loc[df_periodo['Instituição'] == instituicao, coluna_variavel],
        errors='coerce'
    ).dropna()
    if serie.empty:
        return np.nan

    # Em períodos com linhas duplicadas para a instituição, prioriza maior |valor|,
    # reduzindo chance de capturar registro parcial/stale.
    idx = serie.abs().idxmax()
    return _normalizar_valor_indicador(serie.loc[idx], coluna_variavel)


def _classificar_par_periodos(p1: str, p2: str) -> str:
    """Classifica par de períodos para lógica de comparação delta.

    Retorna:
        'coincidente' — mesmo trimestre, anos diferentes (ex: 3/2025 vs 3/2024)
        'consecutivo' — trimestres consecutivos, exatamente 3 meses de distância
        'nao_consecutivo' — trimestres não-consecutivos (> 3 meses, trimestres diferentes)
    """
    t1, a1 = int(p1.split('/')[0]), int(p1.split('/')[1])
    t2, a2 = int(p2.split('/')[0]), int(p2.split('/')[1])

    if t1 == t2 and a1 != a2:
        return 'coincidente'

    meses_map = {1: 3, 2: 6, 3: 9, 4: 12}
    m1 = a1 * 12 + meses_map[t1]
    m2 = a2 * 12 + meses_map[t2]
    dist = abs(m1 - m2)

    if dist == 3:
        return 'consecutivo'
    return 'nao_consecutivo'


# Indicadores que variam conforme modo tri/acumulado
_INDICADORES_SOMENTE_TRI = {'Lucro Líquido Trimestral', 'ROE Trim. Anualizado (%)'}
_INDICADORES_SOMENTE_ACUM = {
    'Lucro Líquido Acumulado YTD',
    'ROE Ac. Anualizado (%)',
    # Custo de Crédito é YTD anualizado, mesma natureza do ROE acumulado.
    METRIC_CUSTO_CREDITO,
    # A razão PDD/Receita também é construída sobre o YTD reconstruído do Rel. 4.
    # (Ativos Problemáticos / Carteira Total fica de fora: é razão de estoque,
    # medida no fim do período e válida nos dois modos.)
    METRIC_CUSTO_CREDITO_RECEITA,
}


def _is_indice_capital_display(variavel: Optional[str]) -> bool:
    if not variavel:
        return False
    return any(
        token in variavel
        for token in ("Capital Principal", "CET1")
    )


def _calcular_valores_display(serie: pd.Series, variavel: str, format_info: dict) -> pd.Series:
    if variavel and "Basileia" in variavel:
        return _normalizar_basileia_display(serie)
    if _is_indice_capital_display(variavel):
        return _normalizar_capital_principal_display(serie)
    if variavel in {'Carteira de Crédito / PL', 'Carteira de Crédito Bruta / PL', 'Crédito/PL (%)', 'Crédito/PL', 'Ativo/PL'}:
        return serie * format_info['multiplicador']
    if _is_variavel_percentual(variavel):
        return _normalizar_percentual_display(serie, variavel)
    return serie * format_info['multiplicador']


def _inferir_escala_percentual(valor) -> str:
    try:
        valor_num = float(valor)
    except Exception:
        return "indefinida"
    if pd.isna(valor_num):
        return "indefinida"
    return "0-1" if abs(valor_num) <= 1 else "0-100"


def _normalizar_indice_para_decimal(serie: pd.Series) -> pd.Series:
    """Normaliza índices percentuais (Basileia, CET1, etc.) para base decimal (0-1).

    Detecta valores na escala 0-100 (ex.: 15.55 para 15.55%) e converte para 0-1
    (ex.: 0.1555). Valores já em 0-1 são mantidos. Usa limiar > 1 para detecção
    (índices de capital regulatório típicos ficam entre 5% e 30%, ou 0.05–0.30).
    """
    serie_num = pd.to_numeric(serie, errors="coerce")
    mask_percentual = serie_num.abs() > 1
    if mask_percentual.any():
        serie_num = serie_num.copy()
        serie_num.loc[mask_percentual] = serie_num.loc[mask_percentual] / 100
    return serie_num


def _ajustar_basileia_para_scatter(df: pd.DataFrame) -> pd.DataFrame:
    """Ajuste específico da aba Scatter para evitar dupla divisão por 100.

    Regras:
    - Se vier em 0-100, converte para decimal (0-1).
    - Se aparentar já ter sido dividido duas vezes (ex.: 0.00165 para 16.5%),
      reescala para decimal correto multiplicando por 100.

    Observação: ajuste aplicado apenas para o uso da coluna canônica
    ``Índice de Basileia`` no Scatter.
    """
    if df is None or df.empty or "Índice de Basileia" not in df.columns:
        return df

    df_out = df.copy()
    serie = pd.to_numeric(df_out["Índice de Basileia"], errors="coerce")

    # 1) Normalização padrão para decimal (0-1)
    mask_0_100 = serie.abs() > 1
    if mask_0_100.any():
        serie = serie.copy()
        serie.loc[mask_0_100] = serie.loc[mask_0_100] / 100

    # 2) Correção excepcional: provável dupla divisão por 100
    #    Cenário típico do bug: 0.00165 (deveria 0.165)
    serie_valid = serie.dropna().abs()
    if not serie_valid.empty:
        q95 = float(serie_valid.quantile(0.95))
        med = float(serie_valid.median())
        # Se praticamente toda a distribuição está abaixo de 3%,
        # assume erro de dupla divisão e corrige para base decimal correta.
        if q95 < 0.03 and med < 0.02:
            serie = serie * 100
            print(f"[DIAG][SCATTER][BASILEIA] Reescala aplicada (dupla divisão detectada): med={med:.6f}, q95={q95:.6f}")

    # mantém somente valores positivos plausíveis (sem truncar extremos altos)
    df_out["Índice de Basileia"] = serie
    return df_out

def _log_diagnostico_basileia_scatter(
    df_base: pd.DataFrame,
    eixo_variavel: str,
    eixo_display: str,
    periodo: str,
    contexto: str,
) -> None:
    if eixo_variavel != "Índice de Basileia" or df_base is None or df_base.empty:
        return

    bancos_alvo = [
        "Banco do Brasil",
        "Itaú Unibanco",
    ]
    bancos_registrados = []

    for banco in bancos_alvo:
        mask = df_base["Instituição"].astype(str).str.contains(banco, case=False, na=False)
        if not mask.any():
            print(f"[DIAG][SCATTER][{contexto}] banco não encontrado: {banco} | período={periodo}")
            continue

        row = df_base.loc[mask].iloc[0]
        valor_bruto = row.get(eixo_variavel)
        valor_display = row.get(eixo_display)
        escala = _inferir_escala_percentual(valor_bruto)
        if escala == "0-1":
            transformacao = "display = valor_bruto * 100"
        elif escala == "0-100":
            transformacao = "display = valor_bruto (já em percentual)"
        else:
            transformacao = "display indefinido (valor nulo/não numérico)"

        print(
            f"[DIAG][SCATTER][{contexto}] período={periodo} | banco={row.get('Instituição')} | "
            f"valor_bruto={valor_bruto} | tipo={type(valor_bruto).__name__} | "
            f"escala_inferida={escala} | transformação={transformacao} | "
            f"valor_display={valor_display}"
        )
        bancos_registrados.append(str(row.get("Instituição")))

    # Banco de controle (primeiro disponível fora BB/Itaú)
    mask_controle = ~df_base["Instituição"].astype(str).isin(bancos_registrados)
    if mask_controle.any():
        row = df_base.loc[mask_controle].iloc[0]
        valor_bruto = row.get(eixo_variavel)
        valor_display = row.get(eixo_display)
        escala = _inferir_escala_percentual(valor_bruto)
        if escala == "0-1":
            transformacao = "display = valor_bruto * 100"
        elif escala == "0-100":
            transformacao = "display = valor_bruto (já em percentual)"
        else:
            transformacao = "display indefinido (valor nulo/não numérico)"

        print(
            f"[DIAG][SCATTER][{contexto}] período={periodo} | banco_controle={row.get('Instituição')} | "
            f"valor_bruto={valor_bruto} | tipo={type(valor_bruto).__name__} | "
            f"escala_inferida={escala} | transformação={transformacao} | "
            f"valor_display={valor_display}"
        )

def _garantir_indice_basileia_coluna(df: pd.DataFrame) -> pd.DataFrame:
    """Garante coluna canônica 'Índice de Basileia' para uso no Scatter Plot.

    Usa fallback de colunas equivalentes quando a coluna padrão estiver ausente
    ou com lacunas (ex.: caches legados de capital).
    Normaliza valores para base decimal (0-1) independentemente da fonte.
    """
    if df is None or df.empty:
        return df

    alternativas = [
        'Índice de Basileia Capital',
        'Índice de Basileia (n) = (e) / (j)',
    ]

    df_out = df.copy()

    if 'Índice de Basileia' not in df_out.columns:
        alt_col = next((c for c in alternativas if c in df_out.columns), None)
        if alt_col:
            df_out['Índice de Basileia'] = _normalizar_indice_para_decimal(df_out[alt_col])
        return df_out

    # Preencher lacunas da coluna canônica com alternativas, quando houver
    df_out['Índice de Basileia'] = _normalizar_indice_para_decimal(df_out['Índice de Basileia'])
    for alt_col in alternativas:
        if alt_col in df_out.columns:
            alt_vals = _normalizar_indice_para_decimal(df_out[alt_col])
            df_out['Índice de Basileia'] = df_out['Índice de Basileia'].fillna(alt_vals)

    return df_out


def _normalizar_label_peers(texto: str) -> str:
    if texto is None:
        return ""
    return (
        str(texto)
        .replace("\n", " ")
        .replace("\r", " ")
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


def _resolver_coluna_peers(df: pd.DataFrame, candidatos: list) -> Optional[str]:
    if df is None or df.empty:
        return None
    for candidato in candidatos:
        if candidato in df.columns:
            return candidato
    candidatos_norm = [_normalizar_label_peers(c) for c in candidatos]
    for col in df.columns:
        col_norm = _normalizar_label_peers(col)
        if col_norm in candidatos_norm:
            return col
    for col in df.columns:
        col_norm = _normalizar_label_peers(col)
        if any(cand in col_norm for cand in candidatos_norm):
            return col
    return None


def _resolver_colunas_peers(df: pd.DataFrame, candidatos: list) -> list[str]:
    if df is None or df.empty:
        return []
    resolved: list[str] = []
    seen: set[str] = set()
    for candidato in candidatos:
        coluna = _resolver_coluna_peers(df, [candidato])
        if coluna and coluna not in seen:
            resolved.append(coluna)
            seen.add(coluna)
    return resolved


def _formatar_valor_peers(valor, format_key: str, coluna_origem: Optional[str] = None) -> str:
    if valor is None or pd.isna(valor):
        return "N/D"
    if format_key in PEERS_PERCENT_DECIMALS:
        try:
            return _formatar_percentual(float(valor), decimais=PEERS_PERCENT_DECIMALS[format_key])
        except Exception:
            return "N/D"
    if format_key == "Ativo/PL":
        try:
            return f"{_formatar_numero_ptbr(float(valor), 2)}x"
        except Exception:
            return "N/D"
    if format_key in ("Crédito/PL (%)", "Carteira de Crédito Bruta / PL"):
        try:
            return f"{_formatar_numero_ptbr(float(valor), 2)}x"
        except Exception:
            return "N/D"
    if coluna_origem and "(%)" in coluna_origem:
        try:
            valor_display = _calcular_valores_display(
                pd.Series([float(valor)]),
                coluna_origem,
                get_axis_format(coluna_origem),
            ).iloc[0]
            return _formatar_numero_ptbr(valor_display, 2) + "%"
        except Exception:
            return "N/D"
    return formatar_valor(valor, format_key)


def _fmt_tooltip_mm(valor) -> str:
    """Formata valor numérico em pt-BR com escala monetária automática para tooltip."""
    if valor is None:
        return "N/A"
    try:
        v = float(valor)
        if pd.isna(v):
            return "N/A"
        return _formatar_monetario_br_inteligente(v, decimais=2, usar_sufixo_mm_maiusculo=True)
    except Exception:
        return "N/A"


def _tooltip_ll_peers(df, banco, periodo, coluna, valor):
    """Tooltip para Lucro Líquido (saldo semestral do Rel. 1 recomposto com junho no segundo semestre)."""
    fmt = _fmt_tooltip_mm
    return f"Lucro de janeiro à data-base: {fmt(valor)}"


def _tooltip_ratio_peers(label, valor_num, valor_den, valor_ratio):
    """Tooltip para métricas do tipo razão (Ativo/PL, Carteira Bruta/PL, ratios %)."""
    fmt = _fmt_tooltip_mm
    _NOMES_COMPONENTES = {
        "Ativo Total / PL": ("Ativo Total", "PL"),
        "Carteira de Crédito* / PL": ("Carteira de Crédito Bruta", "PL"),
        "Ativos Estágio 3 / Carteira de Crédito": ("Ativos Estágio 3", "Carteira de Crédito Bruta"),
        "Inadimplência / Carteira de Crédito": ("Inadimplência", "Carteira de Crédito Bruta"),
        "Perda Esperada / Carteira de Crédito*": ("Perda Esperada", "Carteira de Crédito Bruta"),
        "Perda Esperada / Estágio 3": ("Perda Esperada", "Estágio 3"),
        "Perda Esperada / Est2+3": ("Perda Esperada", "Estágio 2 + Estágio 3"),
        "Carteira de Créd. Class. C4+C5 / Carteira Classificada": ("C4+C5", "Carteira de Crédito Classificada"),
        "Perda Esperada / (Carteira C4 + C5)": ("Perda Esperada", "C4+C5"),
        "Custo de Crédito (%)": ("PDD de crédito (f3) anualizada", "Carteira de Crédito*"),
        "Custo de Crédito / Receita de Crédito (%)": ("PDD de crédito (f3) YTD", "Receita de crédito (c) YTD"),
        "Ativos Problemáticos / Carteira Total": ("Ativos problemáticos (Rel. 16)", "Carteira Total (Rel. 16)"),
        "Inadimplência / Carteira Total": ("Inadimplência (Rel. 16)", "Carteira Total (Rel. 16)"),
    }
    lines = []
    if label in _NOMES_COMPONENTES:
        n_name, d_name = _NOMES_COMPONENTES[label]
        lines.append(f"{n_name}: {fmt(valor_num)}")
        lines.append(f"{d_name}: {fmt(valor_den)}")
    else:
        lines.append(f"Numerador: {fmt(valor_num)}")
        lines.append(f"Denominador: {fmt(valor_den)}")
    if valor_ratio is not None and not pd.isna(valor_ratio):
        # Leverage ratios (x/PL) show as Nx; other ratios as %
        if "/ PL" in label or "/PL" in label:
            lines.append(f"= {_formatar_numero_ptbr(float(valor_ratio), decimais=2)}x")
        else:
            lines.append(f"= {_formatar_percentual(float(valor_ratio), decimais=PEERS_PERCENT_DECIMALS.get(label, 2))}")
    else:
        lines.append("= N/A")
    return "\n".join(lines)


def _parse_periodo(periodo: str) -> Optional[Tuple[str, int, int]]:
    if not periodo or "/" not in str(periodo):
        return None
    partes = str(periodo).split("/")
    if len(partes) != 2:
        return None
    parte, ano_str = partes
    try:
        ano = int(ano_str)
    except ValueError:
        return None
    return parte, ano, len(ano_str)


def _periodo_ano_anterior(periodo: str) -> Optional[str]:
    parsed = _parse_periodo(periodo)
    if not parsed:
        return None
    parte, ano, ano_len = parsed
    ano_anterior = ano - 1
    if ano_len == 2:
        return f"{parte}/{str(ano_anterior)[-2:]}"
    return f"{parte}/{ano_anterior}"


def _periodo_mesma_estrutura(periodo: str, novo_parte: int) -> Optional[str]:
    parsed = _parse_periodo(periodo)
    if not parsed:
        return None
    parte, ano, ano_len = parsed
    nova_parte = str(novo_parte).zfill(len(str(parte)))
    if ano_len == 2:
        return f"{nova_parte}/{str(ano)[-2:]}"
    return f"{nova_parte}/{ano}"


def _validar_yyyymm_str(valor: str) -> Optional[str]:
    txt = str(valor or "").strip()
    if not re.fullmatch(r"\d{6}", txt):
        return None
    ano = int(txt[:4])
    mes = int(txt[4:6])
    if ano < 1900 or mes < 1 or mes > 12:
        return None
    return txt


def _yyyymm_para_periodo_exibicao(valor: str) -> str:
    yyyymm = _validar_yyyymm_str(valor)
    if not yyyymm:
        return str(valor)
    return f"{yyyymm[4:6]}/{yyyymm[:4]}"


def _normalizar_documento_bloprudencial(valor: Optional[str]) -> Optional[str]:
    if valor is None:
        return None
    try:
        if pd.isna(valor):
            return None
    except Exception:
        pass
    txt_bruto = str(valor).strip()
    try:
        num = float(txt_bruto.replace(",", "."))
        if math.isfinite(num) and num.is_integer():
            return str(int(num))
    except Exception:
        pass
    txt = re.sub(r"\D", "", txt_bruto)
    if not txt:
        return None
    return txt


def _somar_meses_yyyymm(yyyymm: str, meses: int) -> Optional[str]:
    ym = _validar_yyyymm_str(yyyymm)
    if not ym:
        return None
    ano = int(ym[:4])
    mes = int(ym[4:6])
    idx = ano * 12 + (mes - 1) + int(meses)
    return f"{idx // 12:04d}{(idx % 12) + 1:02d}"


def _range_mensal_yyyymm(inicio: str, fim: str) -> list[str]:
    ym_inicio = _validar_yyyymm_str(inicio)
    ym_fim = _validar_yyyymm_str(fim)
    if not ym_inicio or not ym_fim:
        return []

    idx_inicio = int(ym_inicio[:4]) * 12 + (int(ym_inicio[4:6]) - 1)
    idx_fim = int(ym_fim[:4]) * 12 + (int(ym_fim[4:6]) - 1)
    if idx_inicio > idx_fim:
        return []
    return [f"{idx // 12:04d}{(idx % 12) + 1:02d}" for idx in range(idx_inicio, idx_fim + 1)]


def _candidatos_sondagem_bloprudencial(periodos_locais: Iterable[str]) -> tuple[str, ...]:
    periodos_validos = sorted({p for p in (_validar_yyyymm_str(p) for p in periodos_locais) if p})
    hoje = datetime.now(ZoneInfo("America/Sao_Paulo"))
    ym_atual = f"{hoje.year:04d}{hoje.month:02d}"

    if periodos_validos:
        inicio = _somar_meses_yyyymm(periodos_validos[-1], 1)
    else:
        inicio = _somar_meses_yyyymm(ym_atual, -36)

    if not inicio:
        return tuple()
    return tuple(_range_mensal_yyyymm(inicio, ym_atual))


@revision_cache_data(ttl=6 * 3600, show_spinner=False)
def _sondar_periodos_bloprudencial_bcb(candidatos_yyyymm: tuple[str, ...], probe_version: str = "v1") -> list[str]:
    _ = probe_version
    candidatos = tuple(dict.fromkeys(p for p in (_validar_yyyymm_str(v) for v in candidatos_yyyymm) if p))
    if not candidatos:
        return []

    def _existe_no_bcb(ym: str) -> Optional[str]:
        url = (
            "https://www.bcb.gov.br/content/estabilidadefinanceira/cosif/"
            f"Conglomerados-prudenciais/{ym}BLOPRUDENCIAL.csv.zip"
        )
        try:
            resp = requests.head(url, timeout=12, allow_redirects=True)
            if resp.status_code == 200:
                return ym
            if resp.status_code in {403, 405}:
                resp_get = requests.get(url, timeout=20, stream=True)
                try:
                    return ym if resp_get.status_code == 200 else None
                finally:
                    resp_get.close()
        except Exception:
            return None
        return None

    encontrados: list[str] = []
    with ThreadPoolExecutor(max_workers=min(6, max(1, len(candidatos)))) as executor:
        futuros = {executor.submit(_existe_no_bcb, ym): ym for ym in candidatos}
        for futuro in as_completed(futuros):
            ym_encontrado = futuro.result()
            if ym_encontrado:
                encontrados.append(ym_encontrado)
    return sorted(encontrados)


def _normalizar_periodos_cosif_selecionados(selecionados: Iterable[str], opcoes_desc: Sequence[str]) -> list[str]:
    opcoes_validas = [p for p in opcoes_desc if _validar_yyyymm_str(p)]
    permitidos = set(opcoes_validas)
    periodos = [p for p in dict.fromkeys(_validar_yyyymm_str(v) for v in selecionados) if p and p in permitidos]
    return sorted(periodos, reverse=True)


def _default_periodos_cosif(periodos_desc: Sequence[str], quantidade: int = 2) -> list[str]:
    periodos = [p for p in periodos_desc if _validar_yyyymm_str(p)]
    return periodos[: max(1, min(int(quantidade or 1), 2))]


COSIF_CONTA_RESULTADO_CREDOR = "7000000003"
COSIF_CONTA_RESULTADO_DEVEDOR = "8000000002"
COSIF_PREFIXOS_CONTAS_RESULTADO = frozenset({"7", "8"})
COSIF_LUCRO_LIQUIDO_SINTETICO = "__lucro_liquido_cosif__"
COSIF_LUCRO_LIQUIDO_NOME = "Lucro Líquido COSIF"
COSIF_LUCRO_LIQUIDO_LABEL = (
    f"{COSIF_LUCRO_LIQUIDO_NOME} | "
    f"{COSIF_CONTA_RESULTADO_CREDOR} - |{COSIF_CONTA_RESULTADO_DEVEDOR}|"
)


def _conta_cosif_lucro_liquido_sintetico(conta_cosif: Optional[str]) -> bool:
    return str(conta_cosif or "") == COSIF_LUCRO_LIQUIDO_SINTETICO


def _calcular_lucro_liquido_cosif_raw(resultado_credor: Any, resultado_devedor: Any) -> Optional[float]:
    """Lucro líquido COSIF = Resultado Credor menos a magnitude do Resultado Devedor."""
    try:
        credor = float(resultado_credor)
        devedor = float(resultado_devedor)
    except Exception:
        return None
    if pd.isna(credor) or pd.isna(devedor):
        return None
    return credor - abs(devedor)


def _get_cosif_4010_cache():
    from utils.ifdata_cache.cosif_4010 import Cosif4010Cache
    cache = Cosif4010Cache(APP_DIR)
    manager = get_cache_manager()
    if manager is not None and manager.get_cache("cosif_4010") is None:
        manager.registrar(cache)
    return cache


@revision_cache_data(ttl=3600, max_entries=4, show_spinner=False)
def _cosif_4010_fgc_referencias(periodos: tuple[str, ...], cache_version: str) -> pd.DataFrame:
    from utils.ifdata_cache.cosif_4010 import fgc_reference_frame
    return fgc_reference_frame(_get_cosif_4010_cache(), periodos)


def _modos_comuns_conta_bloprudencial(conta_cosif: Optional[str], periodos_referencia: Sequence[str]) -> list[tuple[str, str]]:
    periodos = [_validar_yyyymm_str(p) for p in periodos_referencia]
    periodos = [p for p in periodos if p]
    if not periodos:
        return []
    modos_base = _modos_disponiveis_conta_bloprudencial(conta_cosif, periodos[0])
    if len(periodos) == 1:
        return modos_base

    modos_comuns = {modo for _label, modo in modos_base}
    for periodo in periodos[1:]:
        modos_periodo = {modo for _label, modo in _modos_disponiveis_conta_bloprudencial(conta_cosif, periodo)}
        modos_comuns &= modos_periodo
    return [(label, modo) for label, modo in modos_base if modo in modos_comuns]


def _bloprud_pick_col(df_src: Optional[pd.DataFrame], candidates: list[str]) -> Optional[str]:
    if df_src is None or df_src.empty:
        return None
    cols = list(df_src.columns)
    lower_map = {str(c).strip().lower(): c for c in cols}
    for cand in candidates:
        key = str(cand).strip().lower()
        if key in lower_map:
            return lower_map[key]
    for cand in candidates:
        key = str(cand).strip().lower()
        for col in cols:
            col_l = str(col).strip().lower()
            if key in col_l or col_l in key:
                return col
    return None


@revision_cache_data(ttl=3600, show_spinner=False)
def _listar_periodos_bloprudencial_disponiveis(_cache_token_bloprud: str) -> list[str]:
    """Lista competências YYYYMM disponíveis para BLOPRUDENCIAL.

    Une o parquet persistido, arquivos brutos locais e a sondagem leve dos
    arquivos mensais publicados pelo BCB depois do último mês conhecido.
    """
    _ = _cache_token_bloprud
    periodos: set[str] = set()
    from utils.ifdata_cache.official_store import get_official_read_snapshot
    official = get_official_read_snapshot()
    if official is not None:
        cache = get_cache_manager().get_cache("bloprudencial")
        if cache is None or not cache.existe():
            return []
        info = cache.get_info()
        periods = {canonical for value in (info.get("periodos") or [])
                   if (canonical := _validar_yyyymm_str(str(value)))}
        if periods:
            return sorted(periods)

    try:
        manager = get_cache_manager()
        cache = manager.get_cache("bloprudencial") if manager else None
        if cache and cache.arquivo_dados.exists():
            import pyarrow.dataset as ds
            import pyarrow.compute as pc

            dataset = ds.dataset(cache.arquivo_dados)
            schema_names = set(dataset.schema.names)
            col_periodo = next(
                (name for name in ("DATA_BASE", "Data_Base", "data_base", "Período") if name in schema_names),
                None,
            )
            if col_periodo:
                tabela = dataset.to_table(columns=[col_periodo])
                valores_unicos = pc.unique(tabela[col_periodo]).to_pylist()
                for valor in valores_unicos:
                    canonico = re.sub(r"\D", "", str(valor or ""))[:6]
                    if _validar_yyyymm_str(canonico):
                        periodos.add(canonico)
    except Exception:
        pass

    if official is not None:
        return sorted(periodos)
    try:
        cache_dirs = [
            APP_DIR / "data" / "cache" / "bcb_bloprudencial" / "csv",
            APP_DIR / "data" / "cache" / "bcb_bloprudencial" / "zips",
        ]
        for cache_dir in cache_dirs:
            if not cache_dir.exists():
                continue
            for path in cache_dir.glob("*BLOPRUDENCIAL*"):
                match = re.match(r"(\d{6})BLOPRUDENCIAL", path.name.upper())
                if match:
                    ym = _validar_yyyymm_str(match.group(1))
                    if ym:
                        periodos.add(ym)
    except Exception:
        pass

    try:
        candidatos_bcb = _candidatos_sondagem_bloprudencial(periodos)
        periodos.update(_sondar_periodos_bloprudencial_bcb(candidatos_bcb))
    except Exception:
        pass

    return sorted(periodos)


@revision_cache_data(ttl=3600, max_entries=16, show_spinner=False)
def _carregar_bloprud_conta_por_periodos(
    periodos_yyyymm: tuple[str, ...],
    conta_cosif: Optional[str] = None,
    documento_bloprudencial: Optional[str] = "4060",
    loader_version: str = "v3",
) -> pd.DataFrame:
    """Carrega/normaliza conta BLOPRUDENCIAL por competência e instituição."""
    _ = loader_version
    conta_norm = re.sub(r"\D", "", str(conta_cosif or ""))
    documento_norm = _normalizar_documento_bloprudencial(documento_bloprudencial)
    colunas_saida = ["DATA_BASE", "DOCUMENTO", "Instituição", "CONTA", "NOME_CONTA", "VALOR_CONTA"]
    if documento_norm == "4010" and periodos_yyyymm:
        cache = _get_cosif_4010_cache()
        data = cache.load_slice(periodos_yyyymm, contas=(conta_norm,) if conta_norm else None)
        data["Instituição"] = data["NOME_INSTITUICAO"] + " [" + data["CNPJ"] + "]"
        return data.rename(columns={"SALDO": "VALOR_CONTA"})[[*colunas_saida, "CNPJ"]]
    if not periodos_yyyymm:
        return pd.DataFrame(columns=colunas_saida)

    def _normalizar_bloprud_frame(df_ym: pd.DataFrame, *, yyyymm_fallback: str = "") -> pd.DataFrame:
        if df_ym is None or df_ym.empty:
            return pd.DataFrame(columns=colunas_saida)

        col_conta = _bloprud_pick_col(df_ym, ["CONTA", "Conta", "codigo_conta", "COD_CONTA"])
        col_nome_conta = _bloprud_pick_col(df_ym, ["NOME_CONTA", "Nome_Conta", "nome_conta"])
        col_saldo = _bloprud_pick_col(df_ym, ["SALDO", "Saldo", "VALOR", "Valor"])
        col_data_base = _bloprud_pick_col(df_ym, ["DATA_BASE", "Data_Base", "data_base"])
        col_inst = _bloprud_pick_col(df_ym, ["NOME_INSTITUICAO", "Instituição", "Instituicao"])
        col_congl = _bloprud_pick_col(df_ym, ["NOME_CONGL", "Nome_Congl", "nome_congl"])
        col_documento = _bloprud_pick_col(df_ym, ["DOCUMENTO", "Documento", "doc", "cadoc"])

        if not col_conta or not col_saldo or (not col_inst and not col_congl):
            return pd.DataFrame(columns=colunas_saida)

        tmp = df_ym.copy()
        tmp["_conta"] = tmp[col_conta].astype(str).str.replace(r"\D", "", regex=True)
        if conta_norm:
            tmp = tmp[tmp["_conta"] == conta_norm].copy()
        if tmp.empty:
            return pd.DataFrame(columns=colunas_saida)

        tmp["VALOR_CONTA"] = pd.to_numeric(tmp[col_saldo], errors="coerce")

        if col_data_base:
            tmp["DATA_BASE"] = tmp[col_data_base].astype(str).str.replace(r"\D", "", regex=True).str[:6]
        else:
            tmp["DATA_BASE"] = str(yyyymm_fallback)

        if col_documento:
            tmp["DOCUMENTO"] = tmp[col_documento].map(lambda v: _normalizar_documento_bloprudencial(v) or "")
            if documento_norm:
                tmp = tmp[tmp["DOCUMENTO"] == documento_norm].copy()
                if tmp.empty:
                    return pd.DataFrame(columns=colunas_saida)
        else:
            tmp["DOCUMENTO"] = documento_norm or ""

        if col_inst:
            inst_series = tmp[col_inst].astype(str).str.strip()
        else:
            inst_series = pd.Series([""] * len(tmp), index=tmp.index)
        if col_congl:
            congl_series = tmp[col_congl].astype(str).str.strip()
        else:
            congl_series = pd.Series([""] * len(tmp), index=tmp.index)

        tmp["Instituição"] = congl_series.where(congl_series.ne(""), inst_series)
        if col_nome_conta:
            tmp["NOME_CONTA"] = tmp[col_nome_conta].astype(str).str.strip()
        else:
            tmp["NOME_CONTA"] = ""
        tmp["CONTA"] = tmp["_conta"]
        tmp_saida = tmp[colunas_saida].dropna(subset=["DATA_BASE", "Instituição", "CONTA"])
        return tmp_saida.drop_duplicates()

    manager = get_cache_manager()
    periodos_validos = {p for p in (_validar_yyyymm_str(ym) for ym in sorted(set(periodos_yyyymm))) if p}
    bases_norm: list[pd.DataFrame] = []

    def _agregar_base_bloprud(base: pd.DataFrame) -> pd.DataFrame:
        if base is None or base.empty:
            return pd.DataFrame(columns=colunas_saida)
        base = base.copy()
        base["DATA_BASE"] = base["DATA_BASE"].astype(str).str.replace(r"\D", "", regex=True).str[:6]
        if "DOCUMENTO" in base.columns:
            base["DOCUMENTO"] = base["DOCUMENTO"].map(lambda v: _normalizar_documento_bloprudencial(v) or "")
        else:
            base["DOCUMENTO"] = documento_norm or ""
        base = base[base["DATA_BASE"].map(_validar_yyyymm_str).notna()].copy()
        if base.empty:
            return pd.DataFrame(columns=colunas_saida)
        base["NOME_CONTA"] = base["NOME_CONTA"].fillna("").astype(str).str.strip()
        nome_map = (
            base.groupby("CONTA", dropna=False)["NOME_CONTA"]
            .agg(lambda s: next((nome for nome in s if nome), ""))
            .to_dict()
        )
        ag = (
            base.groupby(["DATA_BASE", "DOCUMENTO", "Instituição", "CONTA"], dropna=False)["VALOR_CONTA"]
            .sum(min_count=1)
            .reset_index()
        )
        ag["NOME_CONTA"] = ag["CONTA"].map(nome_map).fillna("")
        return ag[colunas_saida]

    cache_bloprud = manager.get_cache("bloprudencial") if manager else None
    if cache_bloprud is not None and cache_bloprud.arquivo_dados.exists():
        try:
            df_cache = load_bloprudencial_parquet_slice(
                cache_bloprud,
                periodos_yyyymm=tuple(sorted(periodos_validos)),
                contas_cosif=(conta_norm,) if conta_norm else None,
                documentos=(documento_norm,) if documento_norm else None,
                columns=(
                    "DATA_BASE", "Data_Base", "data_base", "Período",
                    "DOCUMENTO", "Documento", "doc", "cadoc",
                    "NOME_INSTITUICAO", "Instituição", "Instituicao",
                    "NOME_CONGL", "Nome_Congl", "nome_congl",
                    "CONTA", "Conta", "codigo_conta", "COD_CONTA",
                    "NOME_CONTA", "Nome_Conta", "nome_conta",
                    "SALDO", "Saldo", "VALOR", "Valor",
                ),
            )
        except Exception as exc:
            print(f"[BLOPRUD_SLICE] falha no parquet filtrado; usando fontes mensais: {exc}")
            df_cache = pd.DataFrame()
        if not df_cache.empty:
            if "DATA_BASE" not in df_cache.columns and "Período" in df_cache.columns:
                df_cache["DATA_BASE"] = df_cache["Período"]
            df_cache_norm = _normalizar_bloprud_frame(df_cache)
            if not df_cache_norm.empty:
                bases_norm.append(df_cache_norm)

    from utils.ifdata_cache import load_bloprudencial_df_cached

    periodos_cobertos = set()
    for base_norm in bases_norm:
        if base_norm is not None and not base_norm.empty and "DATA_BASE" in base_norm.columns:
            periodos_cobertos.update(
                p for p in base_norm["DATA_BASE"].astype(str).str.replace(r"\D", "", regex=True).str[:6].tolist()
                if _validar_yyyymm_str(p)
            )
    periodos_para_carregar = sorted(periodos_validos - periodos_cobertos)

    for ym in periodos_para_carregar:
        yyyymm = _validar_yyyymm_str(ym)
        if not yyyymm:
            continue
        try:
            df_ym = load_bloprudencial_df_cached(
                yyyymm=yyyymm,
                cache_dir="data/cache/bcb_bloprudencial",
                force_refresh=False,
            )
        except Exception:
            continue
        tmp = _normalizar_bloprud_frame(df_ym, yyyymm_fallback=yyyymm)
        if tmp.empty:
            continue
        bases_norm.append(tmp)

    if not bases_norm:
        return pd.DataFrame(columns=colunas_saida)

    return _agregar_base_bloprud(pd.concat(bases_norm, ignore_index=True))


@revision_cache_data(ttl=3600, max_entries=8, show_spinner=False)
def _catalogo_contas_bloprudencial(
    periodos_yyyymm: tuple[str, ...],
    documento_bloprudencial: Optional[str] = "4060",
    loader_version: str = "v1",
) -> pd.DataFrame:
    _ = loader_version
    periodos_validos = {
        periodo
        for periodo in (_validar_yyyymm_str(value) for value in periodos_yyyymm)
        if periodo
    }
    documento_norm = _normalizar_documento_bloprudencial(documento_bloprudencial)
    catalog_parts: list[pd.DataFrame] = []
    periodos_cobertos: set[str] = set()

    manager = get_cache_manager()
    cache_bloprud = manager.get_cache("bloprudencial") if manager else None
    if documento_norm == "4010":
        cache_bloprud = _get_cosif_4010_cache()
        cache_bloprud.ensure_available()
    if cache_bloprud is not None and cache_bloprud.arquivo_dados.exists() and periodos_validos:
        try:
            df_catalogo_cache = load_bloprudencial_parquet_slice(
                cache_bloprud,
                periodos_yyyymm=tuple(sorted(periodos_validos)),
                documentos=(documento_norm,) if documento_norm else None,
                columns=(
                    "DATA_BASE", "Data_Base", "data_base", "Período",
                    "DOCUMENTO", "Documento", "doc", "cadoc",
                    "CONTA", "Conta", "codigo_conta", "COD_CONTA",
                    "NOME_CONTA", "Nome_Conta", "nome_conta",
                ),
            )
        except Exception as exc:
            print(f"[BLOPRUD_CATALOG] falha no parquet filtrado; usando fontes mensais: {exc}")
            df_catalogo_cache = pd.DataFrame()
        if not df_catalogo_cache.empty:
            periodo_col = _bloprud_pick_col(df_catalogo_cache, ["DATA_BASE", "Data_Base", "data_base", "Período"])
            conta_col = _bloprud_pick_col(df_catalogo_cache, ["CONTA", "Conta", "codigo_conta", "COD_CONTA"])
            nome_conta_col = _bloprud_pick_col(df_catalogo_cache, ["NOME_CONTA", "Nome_Conta", "nome_conta"])
            if not periodo_col or not conta_col:
                df_catalogo_cache = pd.DataFrame()
        if not df_catalogo_cache.empty:
            df_catalogo_cache["DATA_BASE"] = (
                df_catalogo_cache[periodo_col].astype(str).str.replace(r"\D", "", regex=True).str[:6]
            )
            df_catalogo_cache["CONTA"] = (
                df_catalogo_cache[conta_col].astype(str).str.replace(r"\D", "", regex=True)
            )
            df_catalogo_cache["NOME_CONTA"] = (
                df_catalogo_cache[nome_conta_col].fillna("").astype(str).str.strip()
                if nome_conta_col
                else ""
            )
            periodos_cobertos.update(df_catalogo_cache["DATA_BASE"].dropna().astype(str).unique().tolist())
            catalog_parts.append(df_catalogo_cache[["CONTA", "NOME_CONTA"]])

    periodos_faltantes = tuple(sorted(periodos_validos - periodos_cobertos))
    if periodos_faltantes:
        df_fallback = _carregar_bloprud_conta_por_periodos(
            periodos_faltantes,
            conta_cosif=None,
            documento_bloprudencial=documento_bloprudencial,
            loader_version=f"catalog_fallback_{loader_version}",
        )
        if not df_fallback.empty:
            catalog_parts.append(df_fallback[["CONTA", "NOME_CONTA"]])

    df = pd.concat(catalog_parts, ignore_index=True) if catalog_parts else pd.DataFrame()
    if df.empty:
        return pd.DataFrame(columns=["CONTA", "NOME_CONTA", "LABEL", "VARIANTES_NOME"])

    def _nomes_variantes(series: pd.Series) -> list[str]:
        nomes = [str(v).strip() for v in series.fillna("").tolist() if str(v).strip()]
        return sorted(set(nomes))

    grouped = (
        df.groupby("CONTA", dropna=False)["NOME_CONTA"]
        .agg(_nomes_variantes)
        .reset_index(name="VARIANTES_NOME")
    )
    grouped["NOME_CONTA"] = grouped["VARIANTES_NOME"].apply(lambda nomes: nomes[0] if nomes else "")
    grouped["LABEL"] = grouped.apply(
        lambda row: f"{row['CONTA']} | {row['NOME_CONTA']}" if row["NOME_CONTA"] else f"{row['CONTA']} | (sem nome da conta)",
        axis=1,
    )
    grouped = grouped.sort_values(["CONTA", "NOME_CONTA"]).reset_index(drop=True)
    contas_catalogo = set(grouped["CONTA"].astype(str))
    if {COSIF_CONTA_RESULTADO_CREDOR, COSIF_CONTA_RESULTADO_DEVEDOR}.issubset(contas_catalogo):
        row_lucro = pd.DataFrame([{
            "CONTA": COSIF_LUCRO_LIQUIDO_SINTETICO,
            "NOME_CONTA": COSIF_LUCRO_LIQUIDO_NOME,
            "LABEL": COSIF_LUCRO_LIQUIDO_LABEL,
            "VARIANTES_NOME": [COSIF_LUCRO_LIQUIDO_NOME],
        }])
        grouped = pd.concat([row_lucro, grouped], ignore_index=True)
    return grouped.reset_index(drop=True)


@revision_cache_data(ttl=3600, show_spinner=False)
def _carregar_lucro_liquido_cosif_por_periodos(
    periodos_yyyymm: tuple[str, ...],
    documento_bloprudencial: Optional[str] = "4060",
    loader_version: str = "v1",
) -> pd.DataFrame:
    """Neta Resultado Credor e Resultado Devedor mantendo o sinal cru do BCB."""
    colunas_saida = [
        "DATA_BASE",
        "DOCUMENTO",
        "Instituição",
        "CONTA",
        "NOME_CONTA",
        "VALOR_CONTA",
        "RESULTADO_CREDOR",
        "RESULTADO_DEVEDOR",
        "RESULTADO_DEVEDOR_ABS",
    ]
    _ = loader_version
    partes = []
    for conta in (COSIF_CONTA_RESULTADO_CREDOR, COSIF_CONTA_RESULTADO_DEVEDOR):
        df_conta = _carregar_bloprud_conta_por_periodos(
            periodos_yyyymm,
            conta_cosif=conta,
            documento_bloprudencial=documento_bloprudencial,
            loader_version=f"lucro_liquido_{loader_version}_{conta}",
        )
        if df_conta is not None and not df_conta.empty:
            partes.append(df_conta)

    if not partes:
        return pd.DataFrame(columns=colunas_saida)

    base = pd.concat(partes, ignore_index=True)
    base = base[base["CONTA"].astype(str).isin([COSIF_CONTA_RESULTADO_CREDOR, COSIF_CONTA_RESULTADO_DEVEDOR])].copy()
    if base.empty:
        return pd.DataFrame(columns=colunas_saida)

    piv = (
        base.pivot_table(
            index=["DATA_BASE", "DOCUMENTO", "Instituição"],
            columns="CONTA",
            values="VALOR_CONTA",
            aggfunc="sum",
        )
        .reset_index()
    )
    for conta in (COSIF_CONTA_RESULTADO_CREDOR, COSIF_CONTA_RESULTADO_DEVEDOR):
        if conta not in piv.columns:
            return pd.DataFrame(columns=colunas_saida)

    piv = piv[
        piv[COSIF_CONTA_RESULTADO_CREDOR].notna()
        & piv[COSIF_CONTA_RESULTADO_DEVEDOR].notna()
    ].copy()
    if piv.empty:
        return pd.DataFrame(columns=colunas_saida)

    piv["RESULTADO_CREDOR"] = pd.to_numeric(piv[COSIF_CONTA_RESULTADO_CREDOR], errors="coerce")
    piv["RESULTADO_DEVEDOR"] = pd.to_numeric(piv[COSIF_CONTA_RESULTADO_DEVEDOR], errors="coerce")
    piv["RESULTADO_DEVEDOR_ABS"] = piv["RESULTADO_DEVEDOR"].abs()
    piv["VALOR_CONTA"] = [
        _calcular_lucro_liquido_cosif_raw(credor, devedor)
        for credor, devedor in zip(piv["RESULTADO_CREDOR"], piv["RESULTADO_DEVEDOR"])
    ]
    piv = piv[piv["VALOR_CONTA"].notna()].copy()
    piv["CONTA"] = COSIF_LUCRO_LIQUIDO_SINTETICO
    piv["NOME_CONTA"] = COSIF_LUCRO_LIQUIDO_NOME
    return piv[colunas_saida]


def _conta_bloprudencial_suporta_acumulacao(conta_cosif: Optional[str]) -> bool:
    if _conta_cosif_lucro_liquido_sintetico(conta_cosif):
        return True
    conta_norm = re.sub(r"\D", "", str(conta_cosif or ""))
    return bool(conta_norm) and conta_norm[:1] in COSIF_PREFIXOS_CONTAS_RESULTADO


def _modos_disponiveis_conta_bloprudencial(conta_cosif: Optional[str], periodo_referencia: str) -> list[tuple[str, str]]:
    if _conta_cosif_lucro_liquido_sintetico(conta_cosif):
        return [
            ("acumulado semestral cru", "acumulado_semestral"),
            ("acumulado anual", "acumulado_anual"),
        ]
    conta_norm = re.sub(r"\D", "", str(conta_cosif or ""))
    ym_ref = _validar_yyyymm_str(periodo_referencia)
    if not conta_norm or not ym_ref:
        return []

    mes = int(ym_ref[4:6])
    if conta_norm[:1] in COSIF_PREFIXOS_CONTAS_RESULTADO:
        modos = [
            ("acumulado semestral cru", "acumulado_semestral"),
            ("acumulado anual", "acumulado_anual"),
        ]
        if mes in {3, 6, 9, 12}:
            modos.append(("valor do trimestre", "trimestre"))
        return modos
    return [("saldo do período", "saldo_periodo")]


def _periodos_requeridos_fgc(periodo_referencia: str, modo_calculo: str) -> tuple[list[str], str, Optional[str]]:
    ym_ref = _validar_yyyymm_str(periodo_referencia)
    if not ym_ref:
        return [], "", "período de referência inválido."

    ano = ym_ref[:4]
    mes = int(ym_ref[4:6])
    if modo_calculo == "saldo_periodo":
        return [ym_ref], f"Saldo do período = {ym_ref}", None
    if modo_calculo == "acumulado_semestral":
        return [ym_ref], f"Acumulado semestral cru = {ym_ref}", None
    if modo_calculo == "acumulado_anual":
        if mes <= 6:
            return [ym_ref], f"Acumulado anual = {ym_ref}", None
        ym_jun = f"{ano}06"
        return [ym_jun, ym_ref], f"Acumulado anual = {ym_jun} + {ym_ref}", None

    if modo_calculo == "trimestre":
        if mes not in {3, 6, 9, 12}:
            return [], "", "modo trimestral exige período de referência em março, junho, setembro ou dezembro."
        if mes == 3:
            return [ym_ref], f"Trimestre = {ym_ref}", None
        if mes == 6:
            ym_base = f"{ano}03"
            return [ym_base, ym_ref], f"Trimestre = {ym_ref} - {ym_base}", None
        if mes == 9:
            return [ym_ref], f"Trimestre = {ym_ref}", None
        ym_base = f"{ano}09"
        return [ym_base, ym_ref], f"Trimestre = {ym_ref} - {ym_base}", None

    return [], "", f"modo de cálculo inválido: {modo_calculo}"


def _calcular_valor_conta_bloprudencial(
    periodo_referencia: str,
    valores_por_mes: dict[str, float],
    modo_calculo: str,
) -> tuple[Optional[float], dict[str, Optional[float] | str], Optional[str]]:
    """Reconstrói conta acumulada por semestre ou trimestre a partir do mês final."""
    ym_ref = _validar_yyyymm_str(periodo_referencia)
    if not ym_ref:
        return None, {"referencia": None, "base": None, "periodo_base": ""}, "período de referência inválido."

    def _valor_mes(ym: str) -> Optional[float]:
        v = valores_por_mes.get(ym)
        if v is None or pd.isna(v):
            return None
        try:
            return float(v)
        except Exception:
            return None

    val_ref = _valor_mes(ym_ref)
    if val_ref is None:
        return None, {"referencia": None, "base": None, "periodo_base": ""}, f"sem valor para o período de referência {ym_ref}."

    ano = ym_ref[:4]
    mes = int(ym_ref[4:6])
    if modo_calculo == "saldo_periodo":
        return val_ref, {"referencia": val_ref, "base": None, "periodo_base": ""}, None
    if modo_calculo == "acumulado_semestral":
        return val_ref, {"referencia": val_ref, "base": None, "periodo_base": ""}, None
    if modo_calculo == "acumulado_anual":
        if mes <= 6:
            return val_ref, {"referencia": val_ref, "base": None, "periodo_base": ""}, None
        ym_base = f"{ano}06"
        val_base = _valor_mes(ym_base)
        if val_base is None:
            return None, {"referencia": val_ref, "base": None, "periodo_base": ym_base}, f"sem valor de junho ({ym_base}) para recompor o acumulado anual."
        return val_ref + val_base, {"referencia": val_ref, "base": val_base, "periodo_base": ym_base}, None

    if modo_calculo == "trimestre":
        if mes not in {3, 6, 9, 12}:
            return None, {"referencia": val_ref, "base": None, "periodo_base": ""}, "modo trimestral exige referência em março, junho, setembro ou dezembro."
        if mes in {3, 9}:
            return val_ref, {"referencia": val_ref, "base": None, "periodo_base": ""}, None
        ym_base = f"{ano}{'03' if mes == 6 else '09'}"
        val_base = _valor_mes(ym_base)
        if val_base is None:
            return None, {"referencia": val_ref, "base": None, "periodo_base": ym_base}, f"sem valor base {ym_base} para isolar o trimestre."
        return val_ref - val_base, {"referencia": val_ref, "base": val_base, "periodo_base": ym_base}, None

    return None, {"referencia": val_ref, "base": None, "periodo_base": ""}, f"modo de cálculo inválido: {modo_calculo}"


def _comparar_valores_conta_bloprudencial(
    periodo_atual: str,
    periodo_anterior: str,
    valores_por_mes: dict[str, float],
    modo_calculo: str,
) -> tuple[Optional[dict], Optional[str]]:
    valor_atual, componentes_atual, erro_atual = _calcular_valor_conta_bloprudencial(
        periodo_atual,
        valores_por_mes,
        modo_calculo,
    )
    if erro_atual or valor_atual is None:
        return None, f"período atual: {erro_atual or 'dados insuficientes'}"

    valor_anterior, componentes_anterior, erro_anterior = _calcular_valor_conta_bloprudencial(
        periodo_anterior,
        valores_por_mes,
        modo_calculo,
    )
    if erro_anterior or valor_anterior is None:
        return None, f"período anterior: {erro_anterior or 'dados insuficientes'}"

    variacao = float(valor_atual) - float(valor_anterior)
    variacao_pct = compute_delta(valor_atual, valor_anterior, "pct")

    return {
        "Valor Atual": float(valor_atual),
        "Valor Anterior": float(valor_anterior),
        "Variação": variacao,
        "Variação %": variacao_pct,
        "Componente Atual": componentes_atual.get("referencia"),
        "Componente Base Atual": componentes_atual.get("base"),
        "Período Base Atual": componentes_atual.get("periodo_base") or "",
        "Componente Anterior": componentes_anterior.get("referencia"),
        "Componente Base Anterior": componentes_anterior.get("base"),
        "Período Base Anterior": componentes_anterior.get("periodo_base") or "",
    }, None


def _render_contas_cosif_unificado(periodos_yyyymm: Sequence[str]) -> None:
    from utils.cosif_view import account_label, compact_table, period_label

    periodos_yyyymm_desc = sorted({p for p in (_validar_yyyymm_str(v) for v in periodos_yyyymm) if p}, reverse=True)
    base_labels = {"4060": "Conglomerado prudencial · 4060", "4066": "Balanço prudencial · 4066", "4010": "Instituição individual · 4010"}
    modo_display = {"acumulado semestral cru": "Acumulado do semestre", "acumulado anual": "Acumulado no ano",
                    "valor do trimestre": "Trimestre", "saldo do período": "Saldo do período"}
    col_doc, col_ref = st.columns([1.4, 2])
    with col_doc:
        documento_bloprudencial = st.selectbox("Base", ["4060", "4066", "4010"],
            format_func=base_labels.get, key="fgc_documento_bloprudencial", help=COSIF_BASE_HELP)
    individual_4010 = documento_bloprudencial == "4010"
    cache_version = "unificado_v6_" + _cache_version_token("bloprudencial")
    if individual_4010:
        try:
            cache_4010 = _get_cosif_4010_cache()
            periodos_yyyymm_desc = sorted(cache_4010.available_periods(), reverse=True)
            cache_version = json.loads(cache_4010.arquivo_metadata.read_text()).get("sha256", cache_version)
        except Exception as exc:
            st.error(f"Não foi possível consultar a base individual: {exc}")
            return
    if not periodos_yyyymm_desc:
        st.info("Nenhum período disponível para esta base.")
        return
    with col_ref:
        periodos_referencia_raw = st.multiselect("Períodos", periodos_yyyymm_desc,
            default=_default_periodos_cosif(periodos_yyyymm_desc, quantidade=1 if individual_4010 else 2),
            format_func=period_label,
            key="cosif_4010_periodos" if individual_4010 else "fgc_periodos_referencia", help=PERIOD_HELP)
    periodos_referencia = _normalizar_periodos_cosif_selecionados(periodos_referencia_raw, periodos_yyyymm_desc)
    if not periodos_referencia:
        st.info("Selecione ao menos um período.")
        return
    periodo_atual = periodos_referencia[0]
    periodo_anterior = periodos_referencia[1] if len(periodos_referencia) >= 2 else None
    comparando_periodos = len(periodos_referencia) >= 2
    catalogo_contas = _catalogo_contas_bloprudencial(tuple(sorted(periodos_referencia)),
        documento_bloprudencial=documento_bloprudencial, loader_version=cache_version)
    if catalogo_contas.empty:
        st.info("Nenhuma conta disponível para a base e os períodos selecionados.")
        return
    contas_divergentes = catalogo_contas[catalogo_contas["VARIANTES_NOME"].map(len) > 1]
    conta_options = catalogo_contas["CONTA"].astype(str).tolist()
    preferred_account = "3822000003" if individual_4010 else "8118500009"
    conta_default = preferred_account if preferred_account in conta_options else conta_options[0]
    conta_labels = dict(zip(catalogo_contas["CONTA"].astype(str), catalogo_contas["LABEL"].astype(str)))
    conta_widget_key = "cosif_4010_conta" if individual_4010 else "fgc_conta_cosif"
    if st.session_state.get(conta_widget_key) not in conta_options:
        st.session_state.pop(conta_widget_key, None)
    col_conta, col_modo = st.columns([2.2, 1.2])
    with col_conta:
        conta_cosif = st.selectbox("Conta", conta_options, index=conta_options.index(conta_default),
            format_func=lambda conta: account_label(str(conta), conta_labels.get(str(conta), str(conta))),
            key=conta_widget_key, help="Busque pelo nome ou código COSIF. Contas sintéticas incluem suas subcontas; somá-las duplica valores. O plano de contas mudou em 2025.")
    modos_disponiveis = _modos_comuns_conta_bloprudencial(conta_cosif, periodos_referencia)
    if not modos_disponiveis:
        st.info("Selecione períodos com uma regra de apuração comum para esta conta.")
        return
    modo_labels = [label for label, _ in modos_disponiveis]
    modo_widget_key = (
        "cosif_4010_modo_resultado" if _conta_bloprudencial_suporta_acumulacao(conta_cosif)
        else "cosif_4010_modo_saldo"
    ) if individual_4010 else "fgc_modo_calculo"
    if st.session_state.get(modo_widget_key) not in modo_labels:
        st.session_state.pop(modo_widget_key, None)
    with col_modo:
        modo_fgc_label = st.selectbox("Apuração", modo_labels, format_func=modo_display.get, key=modo_widget_key, help=COSIF_CALCULATION_HELP)
    modo_fgc = dict(modos_disponiveis)[modo_fgc_label]
    periodos_necessarios_por_ref, formulas_por_ref, erros_periodos = {}, {}, []
    for periodo_ref in periodos_referencia:
        req, formula, erro_req = _periodos_requeridos_fgc(periodo_ref, modo_fgc)
        if erro_req:
            erros_periodos.append(f"{period_label(periodo_ref)}: {erro_req}")
        periodos_necessarios_por_ref[periodo_ref], formulas_por_ref[periodo_ref] = req, formula
    if erros_periodos:
        st.error("; ".join(erros_periodos))
        return
    periodos_necessarios = sorted({p for req in periodos_necessarios_por_ref.values() for p in req})
    if _conta_cosif_lucro_liquido_sintetico(conta_cosif):
        df_fgc = _carregar_lucro_liquido_cosif_por_periodos(tuple(periodos_necessarios),
            documento_bloprudencial=documento_bloprudencial, loader_version=cache_version)
    else:
        df_fgc = _carregar_bloprud_conta_por_periodos(tuple(periodos_necessarios), conta_cosif=str(conta_cosif),
            documento_bloprudencial=documento_bloprudencial, loader_version=cache_version)
    if df_fgc.empty:
        st.info("Nenhum saldo disponível para esta conta e apuração.")
        return
    if not individual_4010:
        df_fgc = _aplicar_aliases_df(df_fgc, st.session_state.get("dict_aliases", {}))
    bancos_todos = ordenar_bancos_com_alias(sorted(df_fgc["Instituição"].dropna().astype(str).unique().tolist()), st.session_state.get("dict_aliases", {}))
    col_bancos, col_topn = st.columns([2.6, 0.8])
    with col_bancos:
        bancos_selecionados = st.multiselect("Instituições", bancos_todos,
            default=[] if individual_4010 else _encontrar_bancos_default(bancos_todos),
            key=f"cosif_4010_bancos_{conta_cosif}" if individual_4010 else "fgc_bancos",
            max_selections=None if individual_4010 else 60, placeholder="Todas as instituições",
            help="Deixe vazio para considerar todas as instituições.")
    with col_topn:
        top_n = st.selectbox("Exibir", [10, 20, 50, "Todos"],
            format_func=lambda n: "Todas" if n == "Todos" else f"Top {n}", key="fgc_top_n")
    if bancos_selecionados:
        df_fgc = df_fgc[df_fgc["Instituição"].isin(bancos_selecionados)].copy()
    if df_fgc.empty:
        st.info("Nenhum saldo para as instituições selecionadas.")
        return

    piv = (
        df_fgc.pivot_table(
            index="Instituição",
            columns="DATA_BASE",
            values="VALOR_CONTA",
            aggfunc=lambda values: values.sum(min_count=1),
        ).reset_index()
    )

    linhas: list[dict[str, Any]] = []
    faltas: list[dict[str, str]] = []
    for _, row in piv.iterrows():
        inst = row["Instituição"]
        valores_por_mes = {c: row[c] for c in piv.columns if c != "Instituição"}
        linha: dict[str, Any] = {"Instituição": inst}
        linha_ok = True
        for periodo_ref in periodos_referencia:
            valor_calc, componentes, motivo = _calcular_valor_conta_bloprudencial(
                periodo_ref,
                valores_por_mes,
                modo_fgc,
            )
            if valor_calc is None:
                faltas.append({
                    "Instituição": inst,
                    "Período": periodo_ref,
                    "Motivo": motivo or "dados insuficientes",
                })
                linha_ok = False
                break

            linha[f"Valor {periodo_ref}"] = float(valor_calc)
            linha[f"Valor {periodo_ref} (abs)"] = abs(float(valor_calc))
            linha[f"Componente Referência {periodo_ref}"] = componentes.get("referencia")
            linha[f"Componente Base {periodo_ref}"] = componentes.get("base")
            linha[f"Período Base {periodo_ref}"] = componentes.get("periodo_base") or ""

        if not linha_ok:
            continue

        if comparando_periodos:
            valor_atual = linha[f"Valor {periodo_atual}"]
            valor_ant = linha[f"Valor {periodo_anterior}"]
            variacao = float(valor_atual) - float(valor_ant)
            linha["Variação"] = variacao
            linha["Variação %"] = (variacao / abs(float(valor_ant))) * 100.0 if valor_ant not in (None, 0) and not pd.isna(valor_ant) else None
        linhas.append(linha)

    if faltas:
        st.warning(f"{len({item['Instituição'] for item in faltas})} instituições sem base suficiente para a apuração. Veja os detalhes em Memória de cálculo.")

    df_rank = pd.DataFrame(linhas)
    if df_rank.empty:
        st.warning("não há instituições com dados suficientes para o cálculo selecionado.")
        return

    col_abs_atual = f"Valor {periodo_atual} (abs)"
    df_rank = df_rank.sort_values(col_abs_atual, ascending=False)
    df_top = df_rank.copy() if top_n == "Todos" else df_rank.head(int(top_n)).copy()
    total_exibido = float(df_top[col_abs_atual].sum())
    df_top["% do Total Exibido"] = (df_top[col_abs_atual] / total_exibido) * 100.0 if total_exibido > 0 else 0.0
    df_top["Ranking"] = range(1, len(df_top) + 1)

    colunas_show = ["Ranking", "Instituição"]
    rename_map = {}
    for periodo_ref in periodos_referencia:
        periodo_label = _yyyymm_para_periodo_exibicao(periodo_ref)
        col_val = f"Valor {periodo_ref}"
        col_abs = f"Valor {periodo_ref} (abs)"
        colunas_show.extend([col_val, col_abs])
        rename_map[col_val] = f"Valor {periodo_label}"
        rename_map[col_abs] = f"Valor {periodo_label} (abs)"

    if comparando_periodos:
        colunas_show.extend(["Variação", "Variação %"])

    colunas_show.append("% do Total Exibido")
    for periodo_ref in periodos_referencia:
        periodo_label = _yyyymm_para_periodo_exibicao(periodo_ref)
        col_ref = f"Componente Referência {periodo_ref}"
        col_base = f"Componente Base {periodo_ref}"
        col_periodo_base = f"Período Base {periodo_ref}"
        colunas_show.extend([col_ref, col_base, col_periodo_base])
        rename_map[col_ref] = f"Componente Ref. {periodo_label}"
        rename_map[col_base] = f"Componente Base {periodo_label}"
        rename_map[col_periodo_base] = f"Período Base {periodo_label}"

    df_show = df_top[colunas_show].copy().rename(columns=rename_map)
    df_show.insert(2, "Caderno", str(documento_bloprudencial))
    if individual_4010:
        df_show.insert(2, "CNPJ-base", df_show["Instituição"].str.extract(r"\[(\d{8})\]$", expand=False))

    summary_slot, export_slot = st.columns([3, 1])
    with summary_slot:
        st.caption(f"{len(df_top)} instituições · {', '.join(period_label(p) for p in periodos_referencia)} · {modo_display[modo_fgc_label]} · Valores em R$ milhões")
    tab_graph, tab_table = st.tabs(["Gráfico", "Tabela"])
    with tab_graph:
        st.caption("Barras em valor absoluto; a tabela mantém o sinal dos saldos.")
        if len(df_top) <= 50:
            if comparando_periodos:
                ordem_inst = df_top.sort_values(col_abs_atual, ascending=True)["Instituição"].tolist()
                df_plot = pd.concat([df_top[["Instituição", f"Valor {p} (abs)"]]
                    .rename(columns={f"Valor {p} (abs)": "Valor (R$ mi)"}).assign(Período=period_label(p))
                    for p in periodos_referencia], ignore_index=True)
                df_plot["Valor (R$ mi)"] /= 1_000_000
                palette = ["#FF6200", "#6B7280", "#2563EB", "#10B981", "#8B5CF6", "#F59E0B", "#EF4444", "#14B8A6"]
                labels = [period_label(p) for p in periodos_referencia]
                fig = px.bar(df_plot, x="Valor (R$ mi)", y="Instituição", color="Período", orientation="h", barmode="group",
                    color_discrete_map={label: palette[i % len(palette)] for i, label in enumerate(labels)}, category_orders={"Período": labels})
                fig.update_yaxes(categoryorder="array", categoryarray=ordem_inst)
            else:
                df_plot = df_top.sort_values(col_abs_atual, ascending=True).assign(**{"Valor (R$ mi)": lambda d: d[col_abs_atual] / 1_000_000})
                fig = px.bar(df_plot, x="Valor (R$ mi)", y="Instituição", orientation="h")
                fig.update_traces(marker_color="#FF6200")
            for trace in fig.data:
                trace.text = [formatar_numero_br(v, casas=1) for v in trace.x]
                trace.texttemplate = "%{text}"
                trace.hovertemplate = "%{y}<br>R$ %{text} milhões<extra>%{fullData.name}</extra>"
            fig.update_traces(textposition="outside", textfont=dict(size=14), cliponaxis=False)
            maior = df_plot["Valor (R$ mi)"].max()
            if pd.notna(maior) and maior > 0:
                fig.update_xaxes(range=[0, float(maior) * 1.22])
            chart_height = max(400, 24 * len(periodos_referencia) * len(df_top) + 160)
            fig.update_layout(xaxis_title="R$ milhões · valor absoluto", yaxis_title=None,
                separators=",.", height=chart_height,
                plot_bgcolor="white", paper_bgcolor="white", font=dict(family="IBM Plex Sans"),
                # Legenda numa linha, acima da área do gráfico: com o título "Período" ela descia sobre a 1ª barra.
                legend=dict(orientation="h", yanchor="bottom", y=1.01, x=0, title_text=""),
                margin=dict(l=10, r=35, t=48, b=45))
            if chart_height > 800:
                with st.container(height=720, border=False):
                    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
            else:
                st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
        else:
            st.info("Selecione até 50 instituições para visualizar o gráfico. Todas estão disponíveis na tabela e no Excel.")
    with tab_table:
        st.dataframe(compact_table(df_top, periodos_referencia), hide_index=True, width="stretch")
        if comparando_periodos:
            st.caption(f"Variação: {period_label(periodo_atual)} em relação a {period_label(periodo_anterior)}. Percentual sobre o módulo do saldo anterior; base zero = N/D.")
        st.caption("Participação sobre a soma dos valores absolutos das instituições exibidas.")
    with st.expander("Metodologia", expanded=False, icon=":material/menu_book:"):
        _aba_mem_cosif, _aba_crit_cosif = st.tabs(["Memória de cálculo", "Critérios e fonte"])
        with _aba_mem_cosif:
            for periodo_ref in periodos_referencia:
                st.caption(f"{period_label(periodo_ref)}: {formulas_por_ref[periodo_ref]}")
            st.dataframe(df_show, hide_index=True, width="stretch")
            if faltas:
                st.markdown("**Instituições sem base suficiente**")
                st.dataframe(pd.DataFrame(faltas), hide_index=True, width="stretch")
            st.caption("O Excel traz os saldos em reais, os valores absolutos e todos os componentes.")
        with _aba_crit_cosif:
            st.markdown(
                f"**Fonte.** [Balancetes e balanços COSIF do Banco Central](https://www.bcb.gov.br/estabilidadefinanceira/balancetesbalancospatrimoniais), "
                f"{base_labels[documento_bloprudencial]}. Meses usados: {', '.join(period_label(p) for p in periodos_necessarios)}."
            )
            st.markdown(
                "**Apuração.** Contas de saldo usam o valor publicado. Contas de resultado vêm acumuladas no semestre; "
                "o acumulado no ano soma junho ao mês de referência no segundo semestre. O trimestre é junho menos março "
                "ou dezembro menos setembro; março e setembro usam o saldo publicado."
            )
            st.markdown(
                "**Sinais.** Ranking e participação usam valores absolutos; tabela e Excel mantêm o sinal. "
                "Sem um dos componentes, a instituição sai da apuração e aparece na memória de cálculo."
            )
            if not contas_divergentes.empty:
                st.markdown("**Mesmo código, nomes diferentes entre períodos**")
                st.dataframe(contas_divergentes[["CONTA", "VARIANTES_NOME"]], hide_index=True, width="stretch")
    if individual_4010:
        with st.expander("FGC — AR, VR e cobertura de todas as instituições", expanded=False):
            from utils.ifdata_cache.cosif_4010 import FGC_CR_NOTE, SOURCE_PAGE
            referencias = _cosif_4010_fgc_referencias(tuple(sorted(periodos_referencia)), cache_version)
            st.caption(
                f"{referencias['CNPJ'].nunique():,} instituições na base selecionada. "
                "Ausência de rubrica = N/D; contas de controle são exibidas separadamente."
            )
            st.caption(FGC_CR_NOTE)
            referencias_display = referencias.rename(columns={
                "NOME_INSTITUICAO": "Instituição", "CNPJ": "CNPJ-base",
            }).copy()
            for coluna in ("AR", "VR", "AR - controle", "VR - controle", "CR"):
                referencias_display[coluna] = referencias_display[coluna].map(
                    lambda valor: "N/D" if pd.isna(valor) else _to_ptbr_decimal(f"{valor:,.2f}")
                )
            st.dataframe(referencias_display, hide_index=True, width="stretch")
            st.download_button(
                "Download FGC — todas as instituições (CSV)",
                referencias.to_csv(index=False, sep=";", decimal=",", na_rep="N/D").encode("utf-8-sig"),
                file_name="cosif_4010_fgc_" + "_".join(periodos_referencia) + ".csv",
                mime="text/csv", key="cosif_4010_fgc_csv",
            )
            st.caption(f"[Fonte BCB]({SOURCE_PAGE}) • Caderno 4010 • R$ • perímetro individual.")
            st.caption(
                "O enquadramento nos limites das Res. CMN 5.114 e 5.295 fica na tela "
                "[FGC · Res. 5.114](?menu=FGC%20%C2%B7%20Res.%205.114), com o ranking e a memória de cálculo."
            )

    def _excel_cosif() -> bytes:
        buffer_excel = BytesIO()
        with pd.ExcelWriter(buffer_excel, engine='xlsxwriter') as writer:
            sheet_name = "cosif_comparacao" if comparando_periodos else "cosif_ranking"
            df_show.to_excel(writer, index=False, sheet_name=sheet_name)
            workbook = writer.book
            worksheet = writer.sheets[sheet_name]

            fmt_header = workbook.add_format({
                'bold': True,
                'bg_color': '#F2F2F2',
                'border': 1,
                'align': 'center',
                'valign': 'vcenter'
            })
            fmt_num = workbook.add_format({'num_format': '#,##0.00'})
            fmt_pct = workbook.add_format({'num_format': '0.00"%"'})
            fmt_text = workbook.add_format({'align': 'left'})

            for col_idx, col_name in enumerate(df_show.columns):
                worksheet.write(0, col_idx, col_name, fmt_header)
                tamanho_base = max(len(str(col_name)), 12)
                if col_name == "Instituição" or "Período Base" in str(col_name):
                    largura = max(tamanho_base, int(df_show[col_name].astype(str).str.len().max()) + 2)
                    worksheet.set_column(col_idx, col_idx, min(largura, 48), fmt_text)
                elif "%" in str(col_name):
                    worksheet.set_column(col_idx, col_idx, max(tamanho_base, 18), fmt_pct)
                elif pd.api.types.is_numeric_dtype(df_show[col_name]) and col_name != "Ranking":
                    worksheet.set_column(col_idx, col_idx, max(tamanho_base, 18), fmt_num)
                else:
                    worksheet.set_column(col_idx, col_idx, min(max(tamanho_base, 14), 42), fmt_text)

            worksheet.freeze_panes(1, 0)
            worksheet.autofilter(0, 0, len(df_show), len(df_show.columns) - 1)
        return buffer_excel.getvalue()

    with export_slot:
        with st.container(horizontal=True, key="cosif_exportar"):
            st.space("stretch")
            with st.popover("Exportar", icon=":material/download:", type="tertiary"):
                st.download_button(
                    "Excel, tabela e memória",
                    data=_excel_cosif,
                    file_name=f"cosif_{documento_bloprudencial}_{conta_cosif}_{modo_fgc}_{'_'.join(periodos_referencia)}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    key="exportar_fgc_excel",
                    on_click="ignore",
                    width="stretch",
                )


def _parte_periodo_para_trimestre_idx(valor) -> Optional[int]:
    """Normaliza parte do período para índice trimestral (1..4).

    Aceita formatos com trimestre (1/2/3/4) e mensal trimestral (03/06/09/12).
    """
    parte_txt = str(valor).strip()

    # Primeiro resolve formatos mensais trimestrais com zero à esquerda.
    if parte_txt == "03":
        return 1
    if parte_txt == "06":
        return 2
    if parte_txt == "09":
        return 3
    if parte_txt == "12":
        return 4

    try:
        parte = int(parte_txt)
    except Exception:
        return None

    if parte in (1, 2, 3, 4):
        return parte
    if parte == 6:
        return 2
    if parte == 9:
        return 3
    if parte == 12:
        return 4
    return None


def _periodo_dez_ano_anterior(periodo: str) -> Optional[str]:
    """Retorna período de dezembro do ano anterior respeitando formato da parte.

    Exemplos:
    - 3/2025  -> 4/2024
    - 03/2025 -> 12/2024
    - 09/25   -> 12/24
    """
    parsed = _parse_periodo(periodo)
    if not parsed:
        return None

    parte, ano, ano_len = parsed
    try:
        parte_int = int(str(parte).strip())
    except Exception:
        return None

    parte_txt = str(parte).strip()
    if parte_txt in ("03", "06", "09", "12"):
        parte_dez = "12"
    elif parte_int in (1, 2, 3, 4):
        parte_dez = "4"
    elif parte_int in (6, 9, 12):
        parte_dez = "12"
    else:
        # fallback conservador para formato trimestral
        parte_dez = "4"

    ano_ant = ano - 1
    ano_txt = str(ano_ant)[-2:] if ano_len == 2 else str(ano_ant)
    return f"{parte_dez}/{ano_txt}"


# Conversão de período usada pela DRE do conglomerado e por _aplicar_base_trimestral_dre.
def extrair_ano_mes_periodo(serie_periodo: pd.Series) -> pd.DataFrame:
    """Extrai ano/mês de períodos em formatos `T/AAAA`, `AAAAMM` e `AAAAMMDD`."""
    texto = serie_periodo.astype(str).str.strip()
    ano = pd.Series(pd.NA, index=serie_periodo.index, dtype="Float64")
    mes = pd.Series(pd.NA, index=serie_periodo.index, dtype="Float64")

    mask_slash = texto.str.contains("/", na=False)
    if mask_slash.any():
        partes = texto[mask_slash].str.split("/", expand=True)
        p1 = pd.to_numeric(partes[0], errors="coerce")
        p2 = pd.to_numeric(partes[1], errors="coerce")
        ano.loc[mask_slash] = p2
        mes_calc = p1.copy()
        tri_mask = p1.between(1, 4, inclusive="both")
        mes_calc.loc[tri_mask] = p1.loc[tri_mask].map({1: 3, 2: 6, 3: 9, 4: 12})
        mes.loc[mask_slash] = mes_calc

    mask_num = ~mask_slash & texto.str.match(r"^\d{6,8}$", na=False)
    if mask_num.any():
        nums = texto[mask_num]
        ano_num = pd.to_numeric(nums.str.slice(0, 4), errors="coerce")
        mes_num = pd.to_numeric(nums.str.slice(4, 6), errors="coerce")
        ano.loc[mask_num] = ano_num
        mes.loc[mask_num] = mes_num

    return pd.DataFrame({"ano": ano.astype("Int64"), "mes": mes.astype("Int64")})


def _aplicar_base_trimestral_dre(df: pd.DataFrame, df_valores_raw: pd.DataFrame) -> pd.DataFrame:
    """Converte linhas da DRE para base trimestral usando valores brutos (pré-YTD).

    Regras (base semestral do IFData):
      - 03: valor cru 03
      - 06: valor cru 06 - valor cru 03
      - 09: valor cru 09 (reset do 2º semestre)
      - 12: valor cru 12 - valor cru 09
    """
    if df is None or df.empty or "Label" not in df.columns or "ytd" not in df.columns:
        return df
    if df_valores_raw is None or df_valores_raw.empty:
        return df

    out = df.copy()
    raw = df_valores_raw.copy()

    if "Periodo" not in raw.columns or "Label" not in raw.columns or "valor" not in raw.columns:
        return out

    raw["valor"] = pd.to_numeric(raw["valor"], errors="coerce")
    if "ano" not in raw.columns or "mes" not in raw.columns:
        raw[["ano", "mes"]] = extrair_ano_mes_periodo(raw["Periodo"])

    key_cols = [c for c in ["Instituicao", "Label", "ano"] if c in raw.columns and c in out.columns]
    if not key_cols:
        return out

    raw = raw.dropna(subset=["mes"]).copy()
    raw["mes"] = pd.to_numeric(raw["mes"], errors="coerce")
    raw = raw[raw["mes"].isin([3, 6, 9, 12])]
    if raw.empty:
        return out

    piv = raw.pivot_table(index=key_cols, columns="mes", values="valor", aggfunc="last")

    def _serie_mes_ou_nan(mes_ref: int) -> pd.Series:
        if mes_ref in piv.columns:
            return pd.to_numeric(piv[mes_ref], errors="coerce")
        return pd.Series(np.nan, index=piv.index, dtype="float64")

    v3 = _serie_mes_ou_nan(3)
    v6 = _serie_mes_ou_nan(6)
    v9 = _serie_mes_ou_nan(9)
    v12 = _serie_mes_ou_nan(12)

    tri = pd.DataFrame(index=piv.index)
    tri[3] = v3
    tri[6] = v6 - v3
    tri[9] = v9
    tri[12] = v12 - v9

    mes_out = out.get("mes")
    if mes_out is None:
        return out

    for mes_ref in [3, 6, 9, 12]:
        mask_mes = mes_out.eq(mes_ref)
        if not mask_mes.any():
            continue
        idx = pd.MultiIndex.from_frame(out.loc[mask_mes, key_cols])
        novos = pd.to_numeric(tri[mes_ref].reindex(idx).to_numpy(), errors="coerce")
        out.loc[mask_mes, "ytd"] = novos

    return out


def _normalizar_lucro_liquido(df: pd.DataFrame) -> pd.DataFrame:
    """Normaliza LL para YTD consistente e calcula LL Trimestral.

    Regras (IF.data com acumulação semestral):
      - Q1 (Mar): LL_trimestral = LL(03)
      - Q2 (Jun): LL_trimestral = LL(06) - LL(03)
      - Q3 (Set): LL_trimestral = LL(09)
      - Q4 (Dez): LL_trimestral = LL(12) - LL(09)
    """
    def _calcular_ll_ytd(raw_map: dict[int, float], tri_idx: int) -> float:
        ll_db = raw_map.get(tri_idx)
        if pd.isna(ll_db):
            return np.nan
        if tri_idx in (1, 2):
            return ll_db
        if tri_idx in (3, 4):
            ll_jun = raw_map.get(2)
            return ll_jun + ll_db if pd.notna(ll_jun) else np.nan
        return np.nan

    def _calcular_ll_trimestral(raw_map: dict[int, float], tri_idx: int) -> float:
        ll_db = raw_map.get(tri_idx)
        if pd.isna(ll_db):
            return np.nan
        if tri_idx in (1, 3):
            return ll_db
        if tri_idx == 2:
            ll_mar = raw_map.get(1)
            return ll_db - ll_mar if pd.notna(ll_mar) else np.nan
        if tri_idx == 4:
            ll_set = raw_map.get(3)
            return ll_db - ll_set if pd.notna(ll_set) else np.nan
        return np.nan

    col_ll = "Lucro Líquido Acumulado YTD"
    if df is None or df.empty or col_ll not in df.columns:
        return df

    out = df.copy()
    out["Lucro Líquido Trimestral"] = np.nan
    ll_ytd_ajustado = pd.Series(np.nan, index=out.index, dtype="float64")

    periodo_split = out["Período"].astype(str).str.split("/", expand=True)
    out["_tri_tmp"] = pd.to_numeric(periodo_split[0], errors="coerce")
    out["_tri_idx_tmp"] = out["_tri_tmp"].map(_parte_periodo_para_trimestre_idx)
    out["_ano_tmp"] = pd.to_numeric(periodo_split[1], errors="coerce")

    for (_, _), idx in out.groupby(["Instituição", "_ano_tmp"], dropna=False, observed=False).groups.items():
        g = out.loc[idx].copy().sort_values("_tri_idx_tmp")
        raw_map = g.set_index("_tri_idx_tmp")[col_ll].to_dict()

        for row_idx, tri in zip(g.index, g["_tri_idx_tmp"]):
            tri_int = int(tri) if pd.notna(tri) else None
            if tri_int is None:
                out.at[row_idx, "Lucro Líquido Trimestral"] = np.nan
                ll_ytd_ajustado.at[row_idx] = out.at[row_idx, col_ll]
                continue

            out.at[row_idx, "Lucro Líquido Trimestral"] = _calcular_ll_trimestral(raw_map, tri_int)
            ll_ytd_ajustado.at[row_idx] = _calcular_ll_ytd(raw_map, tri_int)

    out[col_ll] = ll_ytd_ajustado.where(out["_tri_idx_tmp"].notna(), out[col_ll])
    out = out.drop(columns=["_tri_tmp", "_tri_idx_tmp", "_ano_tmp"], errors="ignore")
    return out


def _recalcular_roe_anualizado_df(df: pd.DataFrame) -> pd.DataFrame:
    """Recalcula ROE anualizado no dataframe consolidado (multi-períodos).

    Pré-condição recomendada: LL já normalizado para YTD consistente
    via ``_normalizar_lucro_liquido``.
    """
    if df is None or df.empty:
        return df
    if not {"Instituição", "Período", "Lucro Líquido Acumulado YTD", "Patrimônio Líquido"}.issubset(df.columns):
        return df

    out = df.copy()
    periodo_split = out["Período"].astype(str).str.split("/", expand=True)
    tri = pd.to_numeric(periodo_split[0], errors="coerce")
    ano = pd.to_numeric(periodo_split[1], errors="coerce")

    out["_tri_tmp"] = tri
    out["_tri_idx_tmp"] = out["_tri_tmp"].map(_parte_periodo_para_trimestre_idx)
    out["_ano_tmp"] = ano
    out["_mes_tmp"] = out["_tri_idx_tmp"].map({1: 3, 2: 6, 3: 9, 4: 12}).fillna(12)

    pl_num = pd.to_numeric(out["Patrimônio Líquido"], errors="coerce")
    ll_num = pd.to_numeric(out["Lucro Líquido Acumulado YTD"], errors="coerce")

    # PL de dezembro do ano anterior por instituição/ano.
    pl_dez = (
        out[out["_tri_idx_tmp"] == 4]
        .dropna(subset=["_ano_tmp"])
        .sort_values(["Instituição", "_ano_tmp", "Período"])
        .drop_duplicates(subset=["Instituição", "_ano_tmp"], keep="last")
        .set_index(["Instituição", "_ano_tmp"])["Patrimônio Líquido"]
    )

    idx_prev = pd.MultiIndex.from_arrays(
        [out["Instituição"].values, (out["_ano_tmp"] - 1).values],
        names=["Instituição", "_ano_tmp"],
    )
    pl_dez_prev = pd.to_numeric(pl_dez.reindex(idx_prev).to_numpy(), errors="coerce")

    roe = _calcular_roe_anualizado(ll_num, pl_num, pl_dez_prev, out["_mes_tmp"])
    out["ROE Ac. Anualizado (%)"] = roe
    out["ROE Ac. YTD an. (%)"] = roe

    return out.drop(columns=["_tri_tmp", "_tri_idx_tmp", "_ano_tmp", "_mes_tmp"], errors="ignore")


def _recalcular_roe_trimestral_df(df: pd.DataFrame) -> pd.DataFrame:
    """Calcula ROE trimestral anualizado com PL médio (Dez ano anterior vs período)."""
    if df is None or df.empty:
        return df
    cols_obrig = {"Instituição", "Período", "Lucro Líquido Trimestral", "Patrimônio Líquido"}
    if not cols_obrig.issubset(df.columns):
        return df

    out = df.copy()
    periodo_split = out["Período"].astype(str).str.split("/", expand=True)
    out["_tri_tmp"] = pd.to_numeric(periodo_split[0], errors="coerce")
    out["_tri_idx_tmp"] = out["_tri_tmp"].map(_parte_periodo_para_trimestre_idx)
    out["_ano_tmp"] = pd.to_numeric(periodo_split[1], errors="coerce")

    out["ROE trimestral anualizado (%)"] = np.nan

    for instituicao, idx in out.groupby("Instituição", dropna=False, observed=False).groups.items():
        _ = instituicao
        g = out.loc[idx].copy().sort_values(["_ano_tmp", "_tri_idx_tmp", "Período"])
        pl_atual = pd.to_numeric(g["Patrimônio Líquido"], errors="coerce")

        pl_dez_por_ano = (
            g[g["_tri_idx_tmp"] == 4]
            .dropna(subset=["_ano_tmp"])
            .sort_values(["_ano_tmp", "Período"])
            .drop_duplicates(subset=["_ano_tmp"], keep="last")
            .set_index("_ano_tmp")["Patrimônio Líquido"]
        )
        idx_prev_ano = (g["_ano_tmp"] - 1).values
        pl_dez_anterior = pd.to_numeric(pl_dez_por_ano.reindex(idx_prev_ano).to_numpy(), errors="coerce")

        ll_trimestral = pd.to_numeric(g["Lucro Líquido Trimestral"], errors="coerce")
        pl_medio = (pl_atual + pl_dez_anterior) / 2
        ll_anualizado = ll_trimestral * 4
        roe_tri = ll_anualizado / pl_medio.where(pl_medio > 0, np.nan) * 100
        out.loc[g.index, "ROE trimestral anualizado (%)"] = roe_tri.to_numpy()

    return out.drop(columns=["_tri_tmp", "_tri_idx_tmp", "_ano_tmp"], errors="ignore")


def _formatar_ptbr_memoria_roe(valor, tipo: str = "monetario") -> str:
    """Formata valores da memória de cálculo em padrão pt-BR."""
    if valor is None or pd.isna(valor):
        return "—"
    try:
        valor_f = float(valor)
    except Exception:
        return "—"

    if tipo == "percentual":
        base = f"{valor_f:,.2f}%"
        return base.replace(",", "X").replace(".", ",").replace("X", ".")

    return _formatar_monetario_br_inteligente(valor_f, decimais=2, usar_sufixo_mm_maiusculo=True)


def _build_memoria_calculo_roe_rankings(df_base: pd.DataFrame, instituicoes: list[str], periodos: list[str]) -> pd.DataFrame:
    """Monta memória de cálculo do ROE trimestral por IF e período."""
    if df_base is None or df_base.empty:
        return pd.DataFrame()

    cols_req = {"Instituição", "Período", "Lucro Líquido Acumulado YTD", "Patrimônio Líquido"}
    if not cols_req.issubset(df_base.columns):
        return pd.DataFrame()

    recorte = df_base[
        (df_base["Instituição"].isin(instituicoes))
        & (df_base["Período"].isin(periodos))
    ].copy()
    if recorte.empty:
        return pd.DataFrame()

    periodo_split = recorte["Período"].astype(str).str.split("/", expand=True)
    recorte["_tri_idx"] = pd.to_numeric(periodo_split[0], errors="coerce").map(_parte_periodo_para_trimestre_idx)
    recorte["_ano"] = pd.to_numeric(periodo_split[1], errors="coerce")
    recorte = recorte.dropna(subset=["_tri_idx", "_ano"]).copy()
    if recorte.empty:
        return pd.DataFrame()

    recorte["_tri_idx"] = recorte["_tri_idx"].astype(int)
    recorte["_ano"] = recorte["_ano"].astype(int)
    recorte["ll_reportado"] = pd.to_numeric(recorte["Lucro Líquido Acumulado YTD"], errors="coerce")
    recorte["ll_trimestral"] = pd.to_numeric(recorte.get("Lucro Líquido Trimestral"), errors="coerce") if "Lucro Líquido Trimestral" in recorte.columns else np.nan
    recorte["pl_db"] = pd.to_numeric(recorte["Patrimônio Líquido"], errors="coerce")

    idx_last = recorte.groupby(["Instituição", "_ano", "_tri_idx"], observed=False).tail(1).index
    recorte = recorte.loc[idx_last].copy()

    lookup = recorte.set_index(["Instituição", "_ano", "_tri_idx"])

    # --- Lookup auxiliar: incluir períodos de dezembro do ano anterior, buscando de
    # df_base (sem filtro de período) para que pl_dez_ant não fique NaN.
    periodos_auxiliares: set[str] = set()
    for _per in periodos:
        per_dez = _periodo_dez_ano_anterior(_per)
        if per_dez:
            periodos_auxiliares.add(per_dez)
    periodos_auxiliares -= set(periodos)

    if periodos_auxiliares:
        _aux = df_base[
            df_base["Instituição"].isin(instituicoes)
            & df_base["Período"].isin(periodos_auxiliares)
        ].copy()
        if not _aux.empty:
            _ps = _aux["Período"].astype(str).str.split("/", expand=True)
            _aux["_tri_idx"] = pd.to_numeric(_ps[0], errors="coerce").map(_parte_periodo_para_trimestre_idx)
            _aux["_ano"] = pd.to_numeric(_ps[1], errors="coerce")
            _aux = _aux.dropna(subset=["_tri_idx", "_ano"]).copy()
            _aux["_tri_idx"] = _aux["_tri_idx"].astype(int)
            _aux["_ano"] = _aux["_ano"].astype(int)
            _aux["ll_reportado"] = pd.to_numeric(_aux.get("Lucro Líquido Acumulado YTD"), errors="coerce")
            _aux["ll_trimestral"] = pd.to_numeric(_aux.get("Lucro Líquido Trimestral"), errors="coerce") if "Lucro Líquido Trimestral" in _aux.columns else np.nan
            _aux["pl_db"] = pd.to_numeric(_aux["Patrimônio Líquido"], errors="coerce")
            _idx_last_aux = _aux.groupby(["Instituição", "_ano", "_tri_idx"], observed=False).tail(1).index
            _aux = _aux.loc[_idx_last_aux].copy()
            _lookup_aux = _aux.set_index(["Instituição", "_ano", "_tri_idx"])
            lookup = pd.concat([_lookup_aux, lookup])
            lookup = lookup[~lookup.index.duplicated(keep="last")]

    componentes_ordem = [
        "LL acumulado YTD (R$)",
        "LL trimestral (R$)",
        "LL trimestral × 4 (R$)",
        "PL data-base (R$)",
        "PL dez/anterior (R$)",
        "PL médio (R$)",
        "= (LL trim × 4) / PL médio",
    ]
    rows = []
    for instituicao in instituicoes:
        for periodo in periodos:
            partes = str(periodo).split("/")
            if len(partes) != 2:
                continue
            tri = _parte_periodo_para_trimestre_idx(partes[0])
            ano = pd.to_numeric(partes[1], errors="coerce")
            if tri is None or pd.isna(ano):
                continue
            ano = int(ano)

            if (instituicao, ano, tri) in lookup.index:
                base = lookup.loc[(instituicao, ano, tri)]
                ll_reportado = pd.to_numeric(base.get("ll_reportado"), errors="coerce")
                ll_tri = pd.to_numeric(base.get("ll_trimestral"), errors="coerce") if "ll_trimestral" in lookup.columns else np.nan
                pl_db = pd.to_numeric(base.get("pl_db"), errors="coerce")
            else:
                ll_reportado = np.nan
                ll_tri = np.nan
                pl_db = np.nan

            ll_x4 = ll_tri * 4 if pd.notna(ll_tri) else np.nan
            pl_dez_ant = pd.to_numeric(lookup["pl_db"].get((instituicao, ano - 1, 4), np.nan), errors="coerce")
            pl_medio = (pl_dez_ant + pl_db) / 2 if pd.notna(pl_dez_ant) and pd.notna(pl_db) else np.nan
            roe_formula = np.nan
            if pd.notna(pl_medio) and pl_medio > 0 and pd.notna(ll_x4):
                roe_formula = (ll_x4 / pl_medio) * 100

            valores = [
                ll_reportado,
                ll_tri,
                ll_x4,
                pl_db,
                pl_dez_ant,
                pl_medio,
                roe_formula,
            ]
            for ordem, (comp, valor) in enumerate(zip(componentes_ordem, valores), start=1):
                rows.append(
                    {
                        "Instituição": instituicao,
                        "Período": periodo,
                        "componente": comp,
                        "valor": valor,
                        "ordem": ordem,
                    }
                )

    return pd.DataFrame(rows)


def _build_memoria_calculo_cet1_rankings(
    df_base: pd.DataFrame, instituicoes: list[str], periodos: list[str]
) -> pd.DataFrame:
    """Monta memória de cálculo do CET1 (Capital Principal / RWA Total) por IF e período."""
    if df_base is None or df_base.empty:
        return pd.DataFrame()
    cols_req = {"Instituição", "Período", "Capital Principal", "RWA Total"}
    if not cols_req.issubset(df_base.columns):
        return pd.DataFrame()

    recorte = df_base[
        (df_base["Instituição"].isin(instituicoes)) & (df_base["Período"].isin(periodos))
    ].drop_duplicates(subset=["Instituição", "Período"], keep="last").copy()
    if recorte.empty:
        return pd.DataFrame()

    componentes_ordem = [
        "Capital Principal (R$ MM)",
        "RWA Total (R$ MM)",
        "= Capital Principal ÷ RWA Total",
    ]
    rows = []
    for _, row in recorte.iterrows():
        inst = row["Instituição"]
        per = row["Período"]
        cp = pd.to_numeric(row.get("Capital Principal"), errors="coerce")
        rwa = pd.to_numeric(row.get("RWA Total"), errors="coerce")
        cet1 = (cp / rwa * 100) if pd.notna(cp) and pd.notna(rwa) and rwa > 0 else np.nan
        valores = [cp, rwa, cet1]
        for ordem, (comp, val) in enumerate(zip(componentes_ordem, valores), start=1):
            rows.append({"Instituição": inst, "Período": per, "componente": comp, "valor": val, "ordem": ordem})
    return pd.DataFrame(rows)


def _build_memoria_calculo_basileia_rankings(
    df_base: pd.DataFrame, instituicoes: list[str], periodos: list[str]
) -> pd.DataFrame:
    """Monta memória de cálculo do Índice de Basileia por IF e período."""
    if df_base is None or df_base.empty:
        return pd.DataFrame()
    if "Instituição" not in df_base.columns or "Período" not in df_base.columns:
        return pd.DataFrame()
    cols_capital = {"Capital Principal", "RWA Total"}
    if not cols_capital.issubset(df_base.columns):
        return pd.DataFrame()

    recorte = df_base[
        (df_base["Instituição"].isin(instituicoes)) & (df_base["Período"].isin(periodos))
    ].drop_duplicates(subset=["Instituição", "Período"], keep="last").copy()
    if recorte.empty:
        return pd.DataFrame()

    componentes_ordem = [
        "Capital Principal (R$ MM)",
        "Capital Complementar (R$ MM)",
        "Capital Nível II (R$ MM)",
        "PR = CP + CC + N2 (R$ MM)",
        "RWA Total (R$ MM)",
        "= PR ÷ RWA Total",
    ]
    rows = []
    for _, row in recorte.iterrows():
        inst = row["Instituição"]
        per = row["Período"]
        cp = pd.to_numeric(row.get("Capital Principal"), errors="coerce")
        cc = pd.to_numeric(row.get("Capital Complementar", 0), errors="coerce")
        n2 = pd.to_numeric(row.get("Capital Nível II", 0), errors="coerce")
        rwa = pd.to_numeric(row.get("RWA Total"), errors="coerce")
        if pd.isna(cc):
            cc = 0.0
        if pd.isna(n2):
            n2 = 0.0
        pr = (cp + cc + n2) if pd.notna(cp) else np.nan
        basileia = (pr / rwa * 100) if pd.notna(pr) and pd.notna(rwa) and rwa > 0 else np.nan
        valores = [cp, cc, n2, pr, rwa, basileia]
        for ordem, (comp, val) in enumerate(zip(componentes_ordem, valores), start=1):
            rows.append({"Instituição": inst, "Período": per, "componente": comp, "valor": val, "ordem": ordem})
    return pd.DataFrame(rows)


def _build_memoria_calculo_roe_ac_rankings(
    df_base: pd.DataFrame, instituicoes: list[str], periodos: list[str]
) -> pd.DataFrame:
    """Monta memória de cálculo do ROE Ac. Anualizado por IF e período."""
    if df_base is None or df_base.empty:
        return pd.DataFrame()
    cols_req = {"Instituição", "Período", "Lucro Líquido Acumulado YTD", "Patrimônio Líquido"}
    if not cols_req.issubset(df_base.columns):
        return pd.DataFrame()

    recorte = df_base[
        (df_base["Instituição"].isin(instituicoes)) & (df_base["Período"].isin(periodos))
    ].copy()
    if recorte.empty:
        return pd.DataFrame()

    periodo_split = recorte["Período"].astype(str).str.split("/", expand=True)
    recorte["_tri_idx"] = pd.to_numeric(periodo_split[0], errors="coerce").map(_parte_periodo_para_trimestre_idx)
    recorte["_ano"] = pd.to_numeric(periodo_split[1], errors="coerce")
    recorte = recorte.dropna(subset=["_tri_idx", "_ano"]).copy()
    if recorte.empty:
        return pd.DataFrame()

    recorte["_tri_idx"] = recorte["_tri_idx"].astype(int)
    recorte["_ano"] = recorte["_ano"].astype(int)
    recorte["ll_ytd"] = pd.to_numeric(recorte["Lucro Líquido Acumulado YTD"], errors="coerce")
    recorte["pl_db"] = pd.to_numeric(recorte["Patrimônio Líquido"], errors="coerce")

    idx_last = recorte.groupby(["Instituição", "_ano", "_tri_idx"], observed=False).tail(1).index
    recorte = recorte.loc[idx_last].copy()
    lookup = recorte.set_index(["Instituição", "_ano", "_tri_idx"])

    # Lookup auxiliar: incluir dezembro do ano anterior
    periodos_auxiliares: set[str] = set()
    for _per in periodos:
        per_dez = _periodo_dez_ano_anterior(_per)
        if per_dez:
            periodos_auxiliares.add(per_dez)
    periodos_auxiliares -= set(periodos)

    if periodos_auxiliares:
        _aux = df_base[
            df_base["Instituição"].isin(instituicoes) & df_base["Período"].isin(periodos_auxiliares)
        ].copy()
        if not _aux.empty:
            _ps = _aux["Período"].astype(str).str.split("/", expand=True)
            _aux["_tri_idx"] = pd.to_numeric(_ps[0], errors="coerce").map(_parte_periodo_para_trimestre_idx)
            _aux["_ano"] = pd.to_numeric(_ps[1], errors="coerce")
            _aux = _aux.dropna(subset=["_tri_idx", "_ano"]).copy()
            _aux["_tri_idx"] = _aux["_tri_idx"].astype(int)
            _aux["_ano"] = _aux["_ano"].astype(int)
            _aux["ll_ytd"] = pd.to_numeric(_aux.get("Lucro Líquido Acumulado YTD"), errors="coerce")
            _aux["pl_db"] = pd.to_numeric(_aux["Patrimônio Líquido"], errors="coerce")
            _idx_last_aux = _aux.groupby(["Instituição", "_ano", "_tri_idx"], observed=False).tail(1).index
            _aux = _aux.loc[_idx_last_aux].copy()
            _lookup_aux = _aux.set_index(["Instituição", "_ano", "_tri_idx"])
            lookup = pd.concat([_lookup_aux, lookup])
            lookup = lookup[~lookup.index.duplicated(keep="last")]

    _mes_map = {1: 3, 2: 6, 3: 9, 4: 12}
    componentes_ordem = [
        "LL acumulado YTD (R$)",
        "Fator de anualização",
        "LL YTD × fator (R$)",
        "PL data-base (R$)",
        "PL dez/anterior (R$)",
        "PL médio (R$)",
        "= (LL YTD × fator) / PL médio",
    ]
    rows = []
    for instituicao in instituicoes:
        for periodo in periodos:
            partes = str(periodo).split("/")
            if len(partes) != 2:
                continue
            tri = _parte_periodo_para_trimestre_idx(partes[0])
            ano = pd.to_numeric(partes[1], errors="coerce")
            if tri is None or pd.isna(ano):
                continue
            ano = int(ano)
            mes = _mes_map.get(tri, 12)

            if (instituicao, ano, tri) in lookup.index:
                base = lookup.loc[(instituicao, ano, tri)]
                ll_ytd = pd.to_numeric(base.get("ll_ytd"), errors="coerce")
                pl_db = pd.to_numeric(base.get("pl_db"), errors="coerce")
            else:
                ll_ytd = np.nan
                pl_db = np.nan

            fator = _fator_anualizacao(mes)
            ll_anualizado = ll_ytd * fator if pd.notna(ll_ytd) else np.nan
            pl_dez_ant = pd.to_numeric(lookup["pl_db"].get((instituicao, ano - 1, 4), np.nan), errors="coerce")
            pl_medio = (pl_dez_ant + pl_db) / 2 if pd.notna(pl_dez_ant) and pd.notna(pl_db) else np.nan
            roe_formula = np.nan
            if pd.notna(pl_medio) and pl_medio > 0 and pd.notna(ll_anualizado):
                roe_formula = (ll_anualizado / pl_medio) * 100

            # Fator formatado como texto (e.g. "4× (12/3)")
            fator_val = fator

            valores = [ll_ytd, fator_val, ll_anualizado, pl_db, pl_dez_ant, pl_medio, roe_formula]
            for ordem, (comp, val) in enumerate(zip(componentes_ordem, valores), start=1):
                rows.append({
                    "Instituição": instituicao,
                    "Período": periodo,
                    "componente": comp,
                    "valor": val,
                    "ordem": ordem,
                })
    return pd.DataFrame(rows)


def _calcular_roe_alinhado_peers_para_instituicao(df_base: pd.DataFrame, instituicao: str) -> pd.DataFrame:
    """Retorna ROE (critério Peers) por Ano/Tri para uma instituição."""
    if df_base is None or df_base.empty:
        return pd.DataFrame(columns=["Ano", "Tri", "ROE Ac. Anualizado (%)"])

    cols_obrig = {"Instituição", "Período", "Lucro Líquido Acumulado YTD", "Patrimônio Líquido"}
    if not cols_obrig.issubset(df_base.columns):
        return pd.DataFrame(columns=["Ano", "Tri", "ROE Ac. Anualizado (%)"])

    recorte = df_base[df_base["Instituição"] == instituicao].copy()
    if recorte.empty:
        return pd.DataFrame(columns=["Ano", "Tri", "ROE Ac. Anualizado (%)"])

    periodo_split = recorte["Período"].astype(str).str.split("/", expand=True)
    recorte["Ano"] = pd.to_numeric(periodo_split[1], errors="coerce")
    recorte["Tri"] = pd.to_numeric(periodo_split[0], errors="coerce").map(_parte_periodo_para_trimestre_idx)
    recorte = recorte.dropna(subset=["Ano", "Tri"]).copy()
    if recorte.empty:
        return pd.DataFrame(columns=["Ano", "Tri", "ROE Ac. Anualizado (%)"])

    recorte["Ano"] = recorte["Ano"].astype(int)
    recorte["Tri"] = recorte["Tri"].astype(int)

    idx_ult = recorte.groupby(["Ano", "Tri"], observed=False).tail(1).index
    recorte = recorte.loc[idx_ult].sort_values(["Ano", "Tri"]).copy()

    ll = pd.to_numeric(recorte["Lucro Líquido Acumulado YTD"], errors="coerce")
    pl_t = pd.to_numeric(recorte["Patrimônio Líquido"], errors="coerce")

    pl_dez_prev = (
        recorte.assign(_pl=pl_t)
        .loc[recorte["Tri"] == 4]
        .groupby("Ano", observed=False)["_pl"]
        .last()
        .shift(1)
        .rename("_pl_dez_prev")
    )
    recorte = recorte.merge(pl_dez_prev, left_on="Ano", right_index=True, how="left")

    mes = pd.to_numeric(recorte["Tri"], errors="coerce").map({1: 3, 2: 6, 3: 9, 4: 12})
    recorte["ROE Ac. Anualizado (%)"] = pd.to_numeric(
        _calcular_roe_anualizado(ll, pl_t, recorte["_pl_dez_prev"], mes),
        errors="coerce",
    )

    return recorte[["Ano", "Tri", "ROE Ac. Anualizado (%)"]]


def _build_peers_lookup(df: Optional[pd.DataFrame]) -> dict:
    """Cria índice rápido (Instituição, Período) -> linha para lookups repetidos.

    Esta função evita filtros booleanos O(n) em cada célula da tabela de peers.
    O lookup é armazenado em ``df.attrs`` e reutilizado enquanto o DataFrame
    não muda (mesmo shape e mesmas colunas).
    """
    if df is None or df.empty:
        return {}
    if "Instituição" not in df.columns or "Período" not in df.columns:
        return {}

    meta_nova = (len(df), tuple(df.columns))
    meta_existente = df.attrs.get("_peers_lookup_meta")
    lookup_existente = df.attrs.get("_peers_lookup")
    if meta_existente == meta_nova and isinstance(lookup_existente, dict):
        return lookup_existente

    lookup = {}
    lookup_por_codigo = {}
    instituicao_para_codigos = {}
    col_codigo_congl = next(
        (
            c for c in df.columns
            if str(c).strip().lower() in {
                "codigo_conglomerado",
                "código_conglomerado",
                "cod_conglomerado",
                "codigoconglomerado",
                "cod_congl",
                "codinst",
                "cod_inst",
            }
        ),
        None,
    )
    # Evita iterrows(): converte para registros e preserva 1ª ocorrência por chave.
    inst_vals = df["Instituição"].tolist()
    per_vals = df["Período"].tolist()
    registros = df.to_dict("records")

    for inst, per, row in zip(inst_vals, per_vals, registros):
        chave = (inst, per)
        if chave not in lookup:
            lookup[chave] = row

        if col_codigo_congl:
            cod = row.get(col_codigo_congl)
            if pd.notna(cod):
                cod_norm = str(cod).strip()
                if cod_norm:
                    chave_cod = (cod_norm, per)
                    if chave_cod not in lookup_por_codigo:
                        lookup_por_codigo[chave_cod] = row
                    inst_norm = normalizar_nome_instituicao(inst)
                    if inst_norm:
                        instituicao_para_codigos.setdefault(inst_norm, set()).add(cod_norm)

    df.attrs["_peers_lookup"] = lookup
    df.attrs["_peers_lookup_por_codigo"] = lookup_por_codigo
    df.attrs["_peers_inst_to_codigos"] = instituicao_para_codigos
    df.attrs["_peers_lookup_meta"] = meta_nova
    return lookup


def _obter_valor_peers(df: pd.DataFrame, banco: str, periodo: str, coluna: Optional[str]):
    if coluna is None or df is None or df.empty:
        return None
    lookup = _build_peers_lookup(df)
    if not lookup:
        return None
    row = lookup.get((banco, periodo))
    if row is None:
        codigos_por_inst = df.attrs.get("_peers_inst_to_codigos", {})
        lookup_por_codigo = df.attrs.get("_peers_lookup_por_codigo", {})
        banco_norm = normalizar_nome_instituicao(banco)
        codigos = codigos_por_inst.get(banco_norm, set()) if banco_norm else set()
        for cod in codigos:
            row = lookup_por_codigo.get((str(cod).strip(), periodo))
            if row is not None:
                break
    if row is None:
        return None
    return row.get(coluna)


def _perf_peers_stage(perf: dict, stage: str, start: float):
    """Registra duração de uma etapa da aba Peers."""
    perf[stage] = perf.get(stage, 0.0) + (time.perf_counter() - start)


def _log_roe_trace(
    df: Optional[pd.DataFrame],
    contexto: str,
    banco_hint: str = "itau",
    periodo_hint: Optional[str] = None,
):
    """Loga insumos do ROE para diagnóstico de consistência entre abas."""
    if df is None or df.empty or not {"Instituição", "Período"}.issubset(df.columns):
        return

    periodos_disponiveis = set(df["Período"].dropna().astype(str).tolist())
    periodo_candidato = str(periodo_hint) if periodo_hint else None
    if periodo_candidato not in periodos_disponiveis:
        periodo_candidato = _periodo_mais_recente(periodos_disponiveis)
    if not periodo_candidato:
        return

    df_periodo = df[df["Período"].astype(str) == str(periodo_candidato)]
    if df_periodo.empty:
        return

    bancos = df_periodo["Instituição"].dropna().astype(str).tolist()
    banco_sel = next((b for b in bancos if banco_hint in normalizar_nome_instituicao(b)), None)
    if not banco_sel:
        return

    linha = df_periodo[df_periodo["Instituição"] == banco_sel].head(1)
    if linha.empty:
        return

    ll = pd.to_numeric(linha.get("Lucro Líquido Acumulado YTD"), errors="coerce").iloc[0] if "Lucro Líquido Acumulado YTD" in linha.columns else np.nan
    pl_t = pd.to_numeric(linha.get("Patrimônio Líquido"), errors="coerce").iloc[0] if "Patrimônio Líquido" in linha.columns else np.nan
    per_dez = _periodo_dez_ano_anterior(periodo_candidato)
    pl_dez_prev = np.nan
    if per_dez:
        df_dez = df[(df["Período"].astype(str) == str(per_dez)) & (df["Instituição"] == banco_sel)]
        if not df_dez.empty and "Patrimônio Líquido" in df_dez.columns:
            pl_dez_prev = pd.to_numeric(df_dez["Patrimônio Líquido"], errors="coerce").iloc[0]

    mes = _extrair_mes_periodo(periodo_candidato, periodo_candidato) or 12
    fator = _fator_anualizacao(mes)
    roe_calc = _calcular_roe_anualizado(ll, pl_t, pl_dez_prev, mes)
    roe_col = np.nan
    if "ROE Ac. Anualizado (%)" in linha.columns:
        roe_col = pd.to_numeric(linha["ROE Ac. Anualizado (%)"], errors="coerce").iloc[0]

    print(
        "[ROE_TRACE]",
        {
            "contexto": contexto,
            "instituicao": banco_sel,
            "periodo": periodo_candidato,
            "ll_ytd": None if pd.isna(ll) else float(ll),
            "pl_t": None if pd.isna(pl_t) else float(pl_t),
            "pl_dez_prev": None if pd.isna(pl_dez_prev) else float(pl_dez_prev),
            "fator_anualizacao": fator,
            "roe_coluna": None if pd.isna(roe_col) else float(roe_col),
            "roe_recalculado": None if roe_calc is None or pd.isna(roe_calc) else float(roe_calc),
        },
    )


def _coerce_numeric_value(valor):
    if valor is None or pd.isna(valor):
        return None
    if isinstance(valor, str):
        cleaned = valor.replace(".", "").replace(",", ".")
        valor = cleaned
    return pd.to_numeric(valor, errors="coerce")


def _somar_valores(valores: list) -> Optional[float]:
    numeros = []
    for valor in valores:
        val_num = _coerce_numeric_value(valor)
        if val_num is not None and not pd.isna(val_num):
            numeros.append(float(val_num))
    if not numeros:
        return None
    return float(sum(numeros))


def _periodo_ano_int(periodo_txt: str) -> Optional[int]:
    parsed = _parse_periodo(periodo_txt)
    if not parsed:
        return None
    _, ano, _ = parsed
    return int(ano)


def _prefer_carteira_bruta(colunas: list) -> str:
    if "Carteira de Crédito" in colunas:
        return "Carteira de Crédito"
    if "Carteira de Crédito Bruta" in colunas:
        return "Carteira de Crédito Bruta"
    return "Carteira de Crédito"


def _ajustar_colunas_core_funding(colunas: list) -> list:
    """Remove Captações quando Core Funding estiver disponível na lista de seleção."""
    if "Core Funding" in colunas and "Captações" in colunas:
        return [c for c in colunas if c != "Captações"]
    return colunas


def _build_scatter_var_options(colunas: list) -> Tuple[list, Dict[str, str]]:
    """Monta opções de variáveis do Scatter com aliases de UI e exclusões."""
    excluidas = {
        "Desp Captação / Captação",
        "Índice de Imobilização",
        "Títulos e Valores Mobiliários",
        "Desp PDD / Resultado Intermediação Fin. Bruto",
        "Crédito/Ativo (%)",
        "Crédito/PL (%)",
        "Crédito/PL",
        "Passivo Exigível",
        "Crédito/Captações (%)",
        "Patrimônio de Referência para Comparação com o RWA (e)",
        "Patrimônio de Referência para Comparação com RWA",
    }
    opcoes_base = [c for c in colunas if c not in excluidas]
    if "Lucro Líquido Trimestral" not in opcoes_base and "Lucro Líquido" in opcoes_base:
        opcoes_base.append("Lucro Líquido Trimestral")
    display_to_internal = {c: c for c in opcoes_base}

    aliases_ui = {
        "Carteira de Crédito": [
            "Carteira de Crédito",
            "Carteira de Crédito*",
            "Carteira de Crédito Bruta",
            "Carteira de Crédito Classificada",
        ],
        "Core Funding": ["Core Funding", "Core Funding*", "Captações"],
        "ROE YTD Ac. Anualizado (%)": ["ROE Ac. Anualizado (%)", "ROE Ac. YTD an. (%)"],
        "Lucro Líquido Trimestral": ["Lucro Líquido Trimestral", "Lucro Líquido"],
        "Carteira de Crédito / PL": ["Carteira de Crédito / PL", "Carteira de Crédito Bruta / PL"],
    }

    for label_ui, candidatos in aliases_ui.items():
        interno = next((c for c in candidatos if c in opcoes_base), None)
        if label_ui == "Lucro Líquido Trimestral" and "Lucro Líquido Trimestral" in opcoes_base:
            interno = "Lucro Líquido Trimestral"
        if not interno:
            continue
        display_to_internal[label_ui] = interno
        if interno in opcoes_base and interno != label_ui:
            opcoes_base = [c for c in opcoes_base if c != interno]
        if label_ui not in opcoes_base:
            opcoes_base.append(label_ui)

    remover_pos_alias = {
        "Carteira de Crédito Classificada",
        "Carteira de Crédito Bruta",
        "Carteira de Crédito*",
        "ROE Ac. YTD an. (%)",
    }
    opcoes_base = [c for c in opcoes_base if c not in remover_pos_alias]

    # Deduplicação automática (Opção 2): se duas labels apontarem para a mesma série interna,
    # mantém apenas a label canônica quando houver (aliases_ui) ou a primeira em ordem alfabética.
    labels_canonicas = set(aliases_ui.keys())
    labels_por_interno = {}
    for label in opcoes_base:
        interno = display_to_internal.get(label, label)
        labels_por_interno.setdefault(interno, []).append(label)

    opcoes_dedup = []
    for interno, labels in labels_por_interno.items():
        labels_ordenadas = sorted(labels, key=lambda x: str(x).lower())
        preferida = next((l for l in labels_ordenadas if l in labels_canonicas), labels_ordenadas[0])
        opcoes_dedup.append(preferida)
        display_to_internal[preferida] = interno

    opcoes_base = sorted(opcoes_dedup, key=lambda x: str(x).lower())
    display_to_internal = {label: display_to_internal[label] for label in opcoes_base}
    return opcoes_base, display_to_internal


def _scatter_usa_metricas_derivadas(*variaveis: Optional[str]) -> bool:
    return any(var in DERIVED_METRICS for var in variaveis if var and var != "Tamanho Fixo")


def _scatter_precisa_base_preparada(*variaveis: Optional[str]) -> bool:
    """Indica se o Scatter precisa do loader enriquecido com ativo/passivo."""
    metricas_enriquecidas = {
        "Carteira de Crédito",
        "Carteira de Crédito*",
        "Carteira de Crédito Bruta",
        "Carteira de Crédito Classificada",
        "Carteira de Crédito / PL",
        "Carteira de Crédito Bruta / PL",
        "Carteira de Crédito/Core Funding (%)",
        "Core Funding",
        "Core Funding*",
        "Crédito/PL",
        "Crédito/PL (%)",
        "Crédito/Captações (%)",
        "Captações",
    }
    return any(var in metricas_enriquecidas for var in variaveis if var and var != "Tamanho Fixo")


def _scatter_colunas_preparadas(colunas_base: Sequence[str]) -> list[str]:
    """Replica o catálogo de colunas do Scatter sem materializar toda a base."""
    colunas = list(dict.fromkeys(str(col) for col in colunas_base if col))
    colunas_set = set(colunas)

    def add(col: str):
        if col not in colunas_set:
            colunas.append(col)
            colunas_set.add(col)

    if "Carteira de Crédito" in colunas_set or "Carteira de Crédito Classificada" in colunas_set:
        add("Carteira de Crédito Bruta")
    if "Captações" in colunas_set:
        add("Core Funding")
    if {"Carteira de Crédito", "Patrimônio Líquido"}.issubset(colunas_set) or {"Carteira de Crédito Bruta", "Patrimônio Líquido"}.issubset(colunas_set):
        add("Carteira de Crédito Bruta / PL")
        add("Crédito/PL (%)")
    if {"Carteira de Crédito", "Core Funding"}.issubset(colunas_set) or {"Carteira de Crédito Bruta", "Core Funding"}.issubset(colunas_set):
        add("Carteira de Crédito/Core Funding (%)")
        add("Crédito/Captações (%)")
    if {"Lucro Líquido Acumulado YTD", "Patrimônio Líquido"}.issubset(colunas_set):
        add("ROE Ac. Anualizado (%)")
        add("ROE Ac. YTD an. (%)")
    if "Lucro Líquido Acumulado YTD" in colunas_set:
        add("Lucro Líquido Trimestral")
    if {"Lucro Líquido Acumulado YTD", "Patrimônio Líquido"}.issubset(colunas_set):
        add("ROE trimestral anualizado (%)")

    return colunas


def _format_scatter_label_value(valor, format_info: dict, usar_mm_numeral: bool = False) -> str:
    if valor is None or pd.isna(valor):
        return "N/A"
    tickformat = format_info.get('tickformat', '.2f')
    tickprefix = format_info.get('tickprefix', '')
    ticksuffix = format_info.get('ticksuffix', '')
    if usar_mm_numeral and ticksuffix.strip() == 'M':
        ticksuffix = f" {ticksuffix}" if not ticksuffix.startswith(' ') else ticksuffix
    if usar_mm_numeral and ticksuffix.strip() == 'MM' and not ticksuffix.startswith(' '):
        ticksuffix = f" {ticksuffix}"
    try:
        valor_fmt = f"{valor:{tickformat}}"
        if any(ch in tickformat for ch in [",", "f", "g", "%"]):
            valor_fmt = _to_ptbr_decimal(valor_fmt)
        return f"{tickprefix}{valor_fmt}{ticksuffix}"
    except Exception:
        return str(valor)


def _scatter_compor_texto_label(
    instituicao: str,
    x_label: str,
    x_valor,
    format_x: dict,
    y_label: str,
    y_valor,
    format_y: dict,
    size_label: Optional[str] = None,
    size_valor=None,
    format_size: Optional[dict] = None,
) -> str:
    incluir_nome = instituicao is not None and str(instituicao).strip() != ""
    linhas = [instituicao] if incluir_nome else []
    _ = (x_label, y_label)
    linhas.append(f"X: {_format_scatter_label_value(x_valor, format_x, usar_mm_numeral=True)}")
    linhas.append(f"Y: {_format_scatter_label_value(y_valor, format_y, usar_mm_numeral=True)}")
    if size_label and format_size is not None:
        linhas.append(f"Tamanho: {_format_scatter_label_value(size_valor, format_size, usar_mm_numeral=True)}")
    return "<br>".join(linhas)


def _scatter_metric_criteria(label_exibicao: str) -> str:
    central = get_help_text(
        label_exibicao,
        long=True,
        include_source=True,
    )
    if central:
        return central
    criterios = {
        "Core Funding": "Captações (e) no Relatório de Passivo; a partir de 2025, exige-se Captações (e) + Instrumentos de Dívida Elegíveis a Capital (h).",
        "Carteira de Crédito Classificada": "Prioriza Carteira de Crédito Classificada/Carteira de Crédito*; fallback para Carteira de Crédito Bruta/Carteira de Crédito, conforme disponibilidade da base.",
        "ROE YTD Ac. Anualizado (%)": "(LL YTD × fator de anualização) ÷ PL Médio.",
        "Crédito/Ativo (%)": "Carteira de Crédito ÷ Ativo Total.",
        "Carteira de Crédito / PL": "Carteira de Crédito ÷ Patrimônio Líquido.",
        "Carteira de Crédito/Core Funding (%)": "Carteira de Crédito ÷ Core Funding.",
        "Lucro Líquido Trimestral": "Lucro líquido do trimestre de referência (não acumulado YTD).",
    }
    return criterios.get(label_exibicao, "Definição específica não cadastrada; usa série da base principal conforme nome da variável.")


def _scatter_variable_health(df_periodo: pd.DataFrame, opcoes_ui: list, display_to_internal: Dict[str, str]) -> pd.DataFrame:
    linhas = []
    for var_ui in opcoes_ui:
        interno = display_to_internal.get(var_ui, var_ui)
        status = "ausente"
        preenchimento = 0.0
        if interno in df_periodo.columns:
            serie = pd.to_numeric(df_periodo[interno], errors="coerce")
            validos = int(serie.notna().sum())
            total = int(len(serie))
            preenchimento = (validos / total * 100.0) if total > 0 else 0.0
            status = "ok" if validos > 0 else "sem dados"
        linhas.append({
            "Variável (UI)": var_ui,
            "Série interna": interno,
            "Status": status,
            "% preenchimento": preenchimento,
        })
    df_health = pd.DataFrame(linhas)
    if not df_health.empty:
        df_health["% preenchimento"] = df_health["% preenchimento"].round(1)
    return df_health


def _anexar_carteira_credito_bruta(dados_periodos: dict) -> dict:
    """Anexa Carteira de Crédito Bruta (Rel. 2) e uniformiza Carteira de Crédito."""
    if not dados_periodos:
        return dados_periodos
    cache_manager = get_cache_manager()
    if cache_manager is None:
        return dados_periodos
    resultado = cache_manager.carregar("ativo")
    if not resultado or not resultado.sucesso or resultado.dados is None:
        return dados_periodos

    df_ativo = resultado.dados
    if df_ativo is None or df_ativo.empty:
        return dados_periodos

    col_e1 = _resolver_coluna_peers(df_ativo, ["Valor Contábil Bruto (e1)", "Valor Contabil Bruto (e1)"])
    col_f1 = _resolver_coluna_peers(df_ativo, ["Valor Contábil Bruto (f1)", "Valor Contabil Bruto (f1)"])
    col_g1 = _resolver_coluna_peers(df_ativo, ["Valor Contábil Bruto (g1)", "Valor Contabil Bruto (g1)"])
    col_h1 = _resolver_coluna_peers(df_ativo, ["Valor Contábil Bruto (h1)", "Valor Contabil Bruto (h1)"])
    col_d1 = _resolver_coluna_peers(df_ativo, ["Operações de Crédito (d1)", "Operacoes de Credito (d1)"])
    col_e1_alt = _resolver_coluna_peers(df_ativo, ["Arrendamento Mercantil a Receber (e1)", "Arrendamento Mercantil a Receber"])
    col_f_old = _resolver_coluna_peers(
        df_ativo,
        ["Outros Créditos - Líquido de Provisão (f)", "Outros Creditos - Liquido de Provisao (f)", "Outros Créditos - Líquido de Provisão"],
    )
    col_e = _resolver_coluna_peers(df_ativo, ["Operações de Crédito (e)", "Operacoes de Credito (e)"])
    col_f = _resolver_coluna_peers(df_ativo, ["Operações de Arrendamento Financeiro (f)", "Operacoes de Arrendamento Financeiro (f)"])
    col_g = _resolver_coluna_peers(
        df_ativo,
        ["Outras Operações com Características de Concessão de Crédito (g)", "Outras Operacoes com Caracteristicas de Concessao de Credito (g)"],
    )
    col_h = _resolver_coluna_peers(
        df_ativo,
        ["Valores a Receber de Transações de Pagamentos - Usuários Finais (Pós-pago) (h)", "Valores a Receber de Transacoes de Pagamentos - Usuarios Finais (Pos-pago) (h)"],
    )

    cols_relevantes = [
        "Instituição",
        "Período",
        *[col for col in [col_e1, col_f1, col_g1, col_h1, col_d1, col_e1_alt, col_f_old, col_e, col_f, col_g, col_h] if col],
    ]
    if len(cols_relevantes) <= 2:
        return dados_periodos

    df_bruta = df_ativo[cols_relevantes].copy()
    valor_cols = [col for col in cols_relevantes if col not in {"Instituição", "Período"}]
    for col in valor_cols:
        df_bruta[col] = pd.to_numeric(df_bruta[col], errors="coerce")

    # [CHANGE] Data: 2026-08-11 | Aba: Rankings/Evolução | Prioridade: P0
    # Motivo: o apply linha a linha custava 29,5s sobre as 62k linhas do Rel. 2 e
    # dominava o caminho frio da aba Rankings (50-110s em produção).
    # Solução: usar a série vetorizada de derived_metrics, que aplica exatamente a
    # mesma regra de resolve_carteira_credito_bruta_value (equivalência travada em
    # tests/test_custo_credito.py) em 0,086s.
    # Impacto: apenas performance; nenhuma fórmula financeira muda.
    df_bruta["Carteira de Crédito Bruta"] = _resolve_carteira_credito_bruta_series(df_bruta).values
    df_bruta = df_bruta[["Instituição", "Período", "Carteira de Crédito Bruta"]]
    # Garante unicidade por período/instituição para evitar InvalidIndexError no map
    df_bruta = (
        df_bruta.groupby(["Período", "Instituição"], as_index=False)["Carteira de Crédito Bruta"]
        .sum(min_count=1)
    )

    dados_out = {}
    for periodo, df in dados_periodos.items():
        if df is None or df.empty or "Instituição" not in df.columns:
            dados_out[periodo] = df
            continue
        df_out = df.copy()
        sub = df_bruta[df_bruta["Período"].astype(str) == str(periodo)][["Instituição", "Carteira de Crédito Bruta"]]
        if sub.empty:
            dados_out[periodo] = df_out
            continue
        if "Período" in df_out.columns:
            sub = sub.copy()
            sub["Período"] = periodo
            left_df = df_out.set_index(["Período", "Instituição"])
            right_df = sub.set_index(["Período", "Instituição"])
            df_out = left_df.join(right_df, how="left", rsuffix="_bruta").reset_index()
        else:
            df_out = df_out.merge(sub, on="Instituição", how="left", suffixes=("", "_bruta"))
        if "Carteira de Crédito Bruta_bruta" in df_out.columns and "Carteira de Crédito Bruta" in df_out.columns:
            df_out["Carteira de Crédito Bruta"] = df_out["Carteira de Crédito Bruta_bruta"].combine_first(
                df_out["Carteira de Crédito Bruta"]
            )
            df_out = df_out.drop(columns=["Carteira de Crédito Bruta_bruta"])
        # Uniformiza Carteira de Crédito para critério Bruto quando disponível
        if "Carteira de Crédito" in df_out.columns:
            df_out["Carteira de Crédito"] = df_out["Carteira de Crédito Bruta"].combine_first(
                df_out["Carteira de Crédito"]
            )
        dados_out[periodo] = df_out

    return dados_out


def _anexar_core_funding(dados_periodos: dict) -> dict:
    """Anexa Core Funding (Passivo) aos dados por período."""
    if not dados_periodos:
        return dados_periodos
    cache_manager = get_cache_manager()
    if cache_manager is None:
        return dados_periodos
    resultado = cache_manager.carregar("passivo")
    if not resultado or not resultado.sucesso or resultado.dados is None:
        return dados_periodos

    df_passivo = resultado.dados
    if df_passivo is None or df_passivo.empty:
        return dados_periodos

    col_capt = _resolver_coluna_peers(
        df_passivo,
        [
            "Captações (e) = (a) + (b) + (c) + (d)",
            "Captações (e)",
            "Captações",
            "Captacoes (e)",
        ],
    )
    col_instr = _resolver_coluna_peers(
        df_passivo,
        [
            "Instrumentos de Dívida Elegíveis a Capital (h)",
            "Instrumentos de Divida Elegiveis a Capital (h)",
            "Instrumentos de Dívida Elegíveis a Capital",
            "Instrumentos de Divida Elegiveis a Capital",
        ],
    )
    if not col_capt:
        return dados_periodos

    df_tmp = df_passivo[["Instituição", "Período"]].copy()
    df_tmp["_cap"] = pd.to_numeric(df_passivo[col_capt], errors="coerce")
    df_tmp["_instr"] = pd.to_numeric(df_passivo[col_instr], errors="coerce") if col_instr else pd.NA
    df_tmp["_ano"] = df_tmp["Período"].astype(str).map(_periodo_ano_int)
    df_tmp["Core Funding"] = [
        resolve_core_funding_value(
            year_ref=int(ano_ref) if pd.notna(ano_ref) else None,
            captacoes_value=cap_val,
            instrumentos_value=instr_val,
        ).get("value")
        for ano_ref, cap_val, instr_val in zip(df_tmp["_ano"], df_tmp["_cap"], df_tmp["_instr"])
    ]

    df_core = (
        df_tmp.groupby(["Período", "Instituição"], as_index=False)["Core Funding"]
        .sum(min_count=1)
    )

    dados_out = {}
    for periodo, df in dados_periodos.items():
        if df is None or df.empty or "Instituição" not in df.columns:
            dados_out[periodo] = df
            continue
        sub = df_core[df_core["Período"].astype(str) == str(periodo)][["Instituição", "Core Funding"]]
        if sub.empty:
            dados_out[periodo] = df
            continue
        df_out = df.copy()
        if "Período" in df_out.columns:
            sub = sub.copy()
            sub["Período"] = periodo
            left_df = df_out.set_index(["Período", "Instituição"])
            right_df = sub.set_index(["Período", "Instituição"])
            df_out = left_df.join(right_df, how="left", rsuffix="_core").reset_index()
        else:
            df_out = df_out.merge(sub, on="Instituição", how="left", suffixes=("", "_core"))
        if "Core Funding_core" in df_out.columns and "Core Funding" in df_out.columns:
            df_out["Core Funding"] = df_out["Core Funding_core"].combine_first(df_out["Core Funding"])
            df_out = df_out.drop(columns=["Core Funding_core"])
        dados_out[periodo] = df_out

    return dados_out


def _normalizar_nomes_carteira(df: Optional[pd.DataFrame]) -> Optional[pd.DataFrame]:
    if df is None or df.empty:
        return df
    rename_map = {
        "Carteira Bruta": "Carteira Classificada",
        "Perda Esperada / Carteira Bruta": "Perda Esperada / Carteira de Crédito Bruta",
        "Perda Esperada / Carteira Classificada": "Perda Esperada / Carteira de Crédito Bruta",
        "Carteira de Créd. Class. C4+C5 / Carteira Bruta": "Carteira de Créd. Class. C4+C5 / Carteira Classificada",
    }
    rename_cols = {k: v for k, v in rename_map.items() if k in df.columns}
    if not rename_cols:
        return df
    return df.rename(columns=rename_cols)


def _aplicar_aliases_df(df: Optional[pd.DataFrame], dict_aliases: dict) -> Optional[pd.DataFrame]:
    if df is None or df.empty:
        return df
    df_out = _normalizar_nomes_carteira(df.copy())
    if "Instituição" not in df_out.columns:
        return df_out
    _ = dict_aliases
    catalog_map = build_institution_to_conglomerate_map(APP_DIR)
    df_out["Instituição"] = [
        canonicalize_institution_name(nome, catalog_map=catalog_map)
        for nome in df_out["Instituição"].tolist()
    ]
    return df_out


@revision_cache_data(ttl=3600, show_spinner=False)
def _carregar_cache_relatorio_slice(
    tipo_cache: str,
    cache_token: str,
    periodos: tuple = (),
    instituicoes: tuple = (),
    codinsts: tuple = (),
) -> Optional[pd.DataFrame]:
    """Carrega recorte de cache por período/instituição para reduzir I/O e RAM."""
    def _periodos_to_yyyymm(periodos_src: tuple) -> tuple[str, ...]:
        out = []
        for p in (periodos_src or ()):
            if not isinstance(p, str) or "/" not in p:
                continue
            mm, yyyy = p.split("/", 1)
            mm = mm.strip().zfill(2)
            yyyy = yyyy.strip()
            if len(yyyy) == 4 and mm.isdigit():
                out.append(f"{yyyy}{mm}")
        return tuple(sorted(set(out)))

    def _periodos_to_data_base_candidates(periodos_src: tuple) -> tuple:
        vals = set()
        for ym in _periodos_to_yyyymm(periodos_src):
            vals.add(ym)
            vals.add(int(ym))
            ano = ym[:4]
            mes = ym[4:6]
            vals.add(f"{ano}-{mes}")
            for dia in range(1, 32):
                dd = f"{dia:02d}"
                vals.add(f"{ym}{dd}")
                vals.add(int(f"{ym}{dd}"))
                vals.add(f"{ano}-{mes}-{dd}")
        return tuple(sorted(vals, key=lambda x: str(x)))

    manager = get_cache_manager()
    if manager is None:
        return None

    cache = manager.get_cache(tipo_cache)
    if cache is None:
        return None

    periodos = tuple(periodos or ())
    instituicoes = tuple(instituicoes or ())
    codinsts = tuple(normalize_institution_code(codigo) for codigo in (codinsts or ()))
    codinsts = tuple(codigo for codigo in codinsts if codigo)
    instituicoes_expandidas = (
        _expandir_instituicoes_canonicas(instituicoes)
        if instituicoes and tipo_cache not in {"bloprudencial", "principal_individual"}
        else instituicoes
    )

    if tipo_cache == "critical_screens":
        return load_critical_screens_slice(
            base_dir=APP_DIR,
            periodos=list(periodos) if periodos else None,
            instituicoes=list(instituicoes_expandidas or instituicoes) if (instituicoes_expandidas or instituicoes) else None,
        )

    # Caminho rápido: parquet com filtro no reader
    if cache.arquivo_dados.exists():
        try:
            import pyarrow.dataset as ds
            dataset = ds.dataset(cache.arquivo_dados)
            schema_names = {str(n) for n in dataset.schema.names}
            filtro = None
            if periodos:
                if "Período" in schema_names:
                    f = ds.field("Período").isin(list(periodos))
                    filtro = f if filtro is None else filtro & f
                elif tipo_cache == "bloprudencial":
                    yyyymm_needed = _periodos_to_data_base_candidates(tuple(periodos))
                    if yyyymm_needed and "DATA_BASE" in schema_names:
                        # DATA_BASE pode vir como YYYYMM, YYYYMMDD, int ou data string.
                        f = ds.field("DATA_BASE").isin(list(yyyymm_needed))
                        filtro = f if filtro is None else filtro & f
            if codinsts and "CodInst" in schema_names:
                f = ds.field("CodInst").isin(list(codinsts))
                filtro = f if filtro is None else filtro & f
            elif instituicoes_expandidas and "Instituição" in schema_names and tipo_cache != "bloprudencial":
                f = ds.field("Instituição").isin(list(instituicoes_expandidas))
                filtro = f if filtro is None else filtro & f
            if tipo_cache == "bloprudencial":
                cols_blop = [
                    c for c in [
                        "DATA_BASE", "Período", "DOCUMENTO", "CONTA", "SALDO",
                        "NOME_INSTITUICAO", "NOME_CONGL", "COD_CONGL",
                        "Instituição", "Instituicao", "Documento", "Conta", "Saldo",
                        "Nome_Congl", "Cod_Congl",
                    ] if c in schema_names
                ]
                tabela = dataset.to_table(columns=cols_blop or None, filter=filtro) if filtro is not None else dataset.to_table(columns=cols_blop or None)
            else:
                tabela = dataset.to_table(filter=filtro) if filtro is not None else dataset.to_table()
            return _normalizar_nomes_carteira(tabela.to_pandas())
        except Exception:
            pass

    # Fallback: carregar e filtrar em pandas
    resultado = manager.carregar(tipo_cache)
    if not resultado.sucesso or resultado.dados is None:
        return None

    df = _normalizar_nomes_carteira(resultado.dados)
    if periodos:
        if "Período" in df.columns:
            df = df[df["Período"].isin(periodos)]
        elif tipo_cache == "bloprudencial":
            col_data_base = next((c for c in ["DATA_BASE", "Data_Base", "data_base"] if c in df.columns), None)
            if col_data_base:
                periodos_yyyymm = {
                    str(p).split("/")[1] + str(p).split("/")[0].zfill(2)
                    for p in periodos
                    if isinstance(p, str) and "/" in p
                }
                if periodos_yyyymm:
                    base_txt = df[col_data_base].astype(str).str.replace(r"\D", "", regex=True).str[:6]
                    df = df[base_txt.isin(periodos_yyyymm)]
    if codinsts and "CodInst" in df.columns:
        codigos_df = df["CodInst"].map(normalize_institution_code)
        df = df[codigos_df.isin(codinsts)]
    elif instituicoes_expandidas and "Instituição" in df.columns and tipo_cache != "bloprudencial":
        mask = df["Instituição"].isin(instituicoes_expandidas)
        if not mask.any():
            inst_norm = df["Instituição"].apply(normalizar_nome_instituicao)
            filtros_norm = {normalizar_nome_instituicao(i) for i in instituicoes_expandidas}
            filtros_norm.discard("")
            if filtros_norm:
                mask = inst_norm.isin(filtros_norm)
        df = df[mask]
    return df


def _apply_peers_individual_display_names(
    df: Optional[pd.DataFrame],
    codinst_para_nome: Mapping[str, str],
) -> Optional[pd.DataFrame]:
    """Mantém CodInst como identidade e aplica o nome oficial apenas para exibição."""
    if df is None or df.empty or "CodInst" not in df.columns or "Instituição" not in df.columns:
        return df
    out = df.copy()
    codigos = out["CodInst"].map(normalize_institution_code)
    nomes = codigos.map({normalize_institution_code(k): str(v).strip() for k, v in codinst_para_nome.items()})
    out["Instituição"] = nomes.where(nomes.notna(), out["Instituição"].astype(str).str.strip())
    return out


def _carregar_passivo_evolucao_slice(
    cache_token: str, periodos: tuple, instituicao: str, codinsts: tuple,
) -> Optional[pd.DataFrame]:
    """Liga o Rel. 3 por código e mantém períodos legados sem CodInst."""
    by_code = _carregar_cache_relatorio_slice(
        "passivo", cache_token, periodos, (instituicao,), codinsts=codinsts,
    )
    if not codinsts:
        return by_code
    legacy = _carregar_cache_relatorio_slice(
        "passivo", cache_token, periodos, (instituicao,),
    )
    if legacy is not None and not legacy.empty:
        if "CodInst" in legacy.columns:
            legacy = legacy[legacy["CodInst"].map(normalize_institution_code).eq("")]
        frames = [frame for frame in (by_code, legacy) if frame is not None and not frame.empty]
        if frames:
            by_code = pd.concat(frames, ignore_index=True)
    return _apply_peers_individual_display_names(
        by_code, {codigo: instituicao for codigo in codinsts},
    )


def _critical_metric_lookup(df: Optional[pd.DataFrame]) -> dict:
    if df is None or df.empty:
        return {}
    required = {"Instituição", "Período"}
    if not required.issubset(df.columns):
        return {}
    base = (
        df.dropna(subset=["Instituição", "Período"])
        .drop_duplicates(subset=["Instituição", "Período"], keep="last")
        .set_index(["Instituição", "Período"])
    )
    return base.to_dict("index")


def _critical_metric_value(metric_lookup: dict, instituicao: str, periodo: str, coluna: str):
    if not metric_lookup or not coluna:
        return None
    row = metric_lookup.get((instituicao, periodo))
    if row is None:
        return None
    return row.get(coluna)


def _critical_metric_map(df: Optional[pd.DataFrame], instituicao: str, periodos: list[str], coluna: str) -> dict[str, Optional[float]]:
    lookup = _critical_metric_lookup(df)
    return {
        periodo: _coerce_numeric_value(_critical_metric_value(lookup, instituicao, periodo, coluna))
        for periodo in periodos
    }


def _garantir_cache_telas_criticas(menu_nome: str) -> bool:
    manager = get_cache_manager()
    status = get_critical_screens_runtime_status(manager=manager)
    cache = status.get("cache")

    if cache is not None and status.get("mode") == "bootstrap_bundle":
        bootstrap_result = cache.bootstrap_local_from_bundle()
        if bootstrap_result.sucesso:
            return True
        st.error(f"critical_screens: {bootstrap_result.mensagem}")
        st.caption("o app não continuará para rematerialização remota automática no boot.")
        return False

    if status.get("local_ready"):
        return True

    if status.get("mode") == "materialize_local":
        st.error("critical_screens indisponível para runtime.")
        st.caption(
            status.get("message")
            or "artefato curado ausente/inválido; a aba não iniciará rematerialização pesada durante a navegação."
        )
        st.caption(
            "a rematerialização automática do cache curado foi desabilitada no runtime para evitar travamentos. "
            "gere/publice o bundle curado ou prepare as fontes localmente via Atualizar Base."
        )
        return False

    if not status.get("can_materialize_from_local_sources"):
        faltantes = status.get("missing_local_source_caches") or []
        st.error("critical_screens indisponível para runtime.")
        st.caption(status.get("message") or "artefato curado ausente e fontes locais incompletas.")
        if faltantes:
            st.caption(f"fontes locais ausentes: {', '.join(faltantes)}")
        st.caption("gere/publice o bundle curado ou prepare as fontes localmente via Atualizar Base.")
        return False

    st.error("critical_screens indisponível para runtime.")
    st.caption(status.get("message") or "artefato curado ausente ou inválido.")
    return False


@revision_cache_data(ttl=900, show_spinner=False)
def _carregar_metadata_critical_screens(cache_token: str) -> dict:
    _ = cache_token
    manager = get_cache_manager()
    cache = manager.get_cache("critical_screens") if manager else None
    if cache is None:
        return {}
    caminho = cache.arquivo_metadata
    if not caminho.exists():
        bootstrap = cache.bootstrap_local_from_bundle()
        if not bootstrap.sucesso:
            return {}
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _expandir_instituicoes_canonicas(instituicoes: tuple[str, ...]) -> tuple[str, ...]:
    if not instituicoes:
        return ()
    metadata = _carregar_metadata_critical_screens(_cache_version_token("critical_screens"))
    extra = metadata.get("extra") or {}
    canonical_variants = extra.get("canonical_variants") or {}
    raw_to_canonical = extra.get("raw_to_canonical") or {}

    expandidas = []
    vistos = set()
    for nome in instituicoes:
        nome_txt = str(nome).strip()
        if not nome_txt:
            continue
        canonico = raw_to_canonical.get(nome_txt, nome_txt)
        for candidato in [canonico, *canonical_variants.get(canonico, [])]:
            candidato_txt = str(candidato).strip()
            if not candidato_txt or candidato_txt in vistos:
                continue
            vistos.add(candidato_txt)
            expandidas.append(candidato_txt)
    return tuple(expandidas)


@revision_cache_data(ttl=3600, show_spinner=False)
def _carregar_bloprudencial_fallback_periodos(yyyymm_needed: tuple) -> pd.DataFrame:
    """Carrega base prudencial por competências (fallback) com cache para reuso entre reruns."""
    if not yyyymm_needed:
        return pd.DataFrame()
    try:
        from utils.ifdata_cache import load_bloprudencial_df_cached
    except Exception:
        return pd.DataFrame()

    dfs_blop = []
    for ym in yyyymm_needed:
        ym_txt = str(ym)
        if len(ym_txt) != 6:
            continue
        try:
            df_ym = load_bloprudencial_df_cached(
                yyyymm=ym_txt,
                cache_dir="data/cache/bcb_bloprudencial",
                force_refresh=False,
            )
        except Exception:
            continue
        if df_ym is None or df_ym.empty:
            continue
        tmp = df_ym.copy()
        if "DATA_BASE" not in tmp.columns:
            tmp["DATA_BASE"] = ym_txt
        if "Período" not in tmp.columns:
            tmp["Período"] = f"{ym_txt[4:6]}/{ym_txt[:4]}"
        dfs_blop.append(tmp)

    if not dfs_blop:
        return pd.DataFrame()
    return pd.concat(dfs_blop, ignore_index=True)


def _preparar_metricas_extra_peers(
    bancos: list,
    periodos: list,
    cache_ativo: Optional[pd.DataFrame],
    cache_passivo: Optional[pd.DataFrame],
    cache_carteira_pf: Optional[pd.DataFrame],
    cache_carteira_pj: Optional[pd.DataFrame],
    cache_carteira_instr: Optional[pd.DataFrame],
    cache_capital: Optional[pd.DataFrame] = None,
    cache_bloprudencial: Optional[pd.DataFrame] = None,
) -> dict:
    # TODO(V3): eliminar duplicidade estrutural de métricas canônicas vs "*"
    # (ex.: Core Funding/Core Funding* e Carteira de Crédito Bruta/Carteira de Crédito*)
    # mantendo apenas uma chave de dado e aliases apenas de apresentação.
    extra = {
        "Carteira de Crédito Bruta": {},
        "Carteira de Crédito*": {},
        "Carteira de Crédito Classificada": {},
        "Ativos Líquidos": {},
        "Depósitos Totais": {},
        "Core Funding": {},
        "Core Funding*": {},
        "Perda Esperada": {},
        "Perda Esperada / Carteira de Crédito Bruta": {},
        "Perda Esperada / Carteira de Crédito*": {},
        "Carteira de Créd. Class. C4+C5": {},
        "Carteira de Créd. Class. C4+C5 / Carteira Classificada": {},
        "Carteira Total 4.966": {},
        "Inadimplência": {},
        "Inadimplência 4.966": {},
        "Inadimplência / Carteira Total": {},
        "Ativos Problemáticos 4.966": {},
        "Ativos Problemáticos / Carteira Total": {},
        "Perda Esperada / (Carteira C4 + C5)": {},
        "Saldo PDD Crédito": {},
        "Saldo PDD Outros Créditos": {},
        "PDD Total 4060": {},
        "Carteira Estágio 1": {},
        "Ativos Estágio 2": {},
        "Ativos Estágio 3": {},
        "PDD / Estágio 3": {},
        "Ativos Estágio 3 / Carteira de Crédito": {},
        "Perda Esperada / Estágio 3": {},
        "Perda Esperada / Est2+3": {},
        "Inadimplência / Carteira de Crédito": {},
        "Índice de Capital Principal (CET1)": {},
        "Índice de Basileia Total (%)": {},
    }
    periodos_base = {_periodo_ano_anterior(periodo) for periodo in periodos}
    periodos_ext = [p for p in periodos + sorted(periodos_base) if p]

    def _resolver_coluna_base(df_src: Optional[pd.DataFrame], candidatos: list[str]) -> Optional[str]:
        if df_src is None or df_src.empty:
            return None
        cols = list(df_src.columns)
        lower_map = {str(c).strip().lower(): c for c in cols}
        for cand in candidatos:
            key = str(cand).strip().lower()
            if key in lower_map:
                return lower_map[key]
        return None

    bancos_set = {str(b) for b in bancos if b is not None and str(b).strip() != ""}
    periodos_set = {str(p) for p in periodos_ext if p is not None and str(p).strip() != ""}

    def _build_metric_pivot(df_src: Optional[pd.DataFrame], metric_cols: list[str]) -> dict:
        if df_src is None or df_src.empty:
            return {}
        metric_cols = [c for c in metric_cols if c and c in df_src.columns]
        if not metric_cols:
            return {}
        col_inst = _resolver_coluna_base(df_src, ["Instituição", "instituicao", "banco"])
        col_per = _resolver_coluna_base(df_src, ["Período", "periodo", "competencia", "data"])
        if not col_inst or not col_per:
            return {}

        # PERF: limita base ao recorte de bancos/períodos selecionados antes do groupby.
        df_work = df_src[[col_inst, col_per] + metric_cols].copy()
        if periodos_set:
            per_mask = df_work[col_per].astype(str).isin(periodos_set)
            if per_mask.any():
                df_work = df_work.loc[per_mask]
        if bancos_set:
            inst_mask = df_work[col_inst].astype(str).isin(bancos_set)
            if not inst_mask.any():
                inst_norm_series = df_work[col_inst].map(normalizar_nome_instituicao)
                bancos_norm = {normalizar_nome_instituicao(b) for b in bancos_set}
                bancos_norm.discard("")
                if bancos_norm:
                    inst_mask = inst_norm_series.isin(bancos_norm)
            if inst_mask.any():
                df_work = df_work.loc[inst_mask]

        # PERF: pre-materialized pivot replaces O(N) per-call DataFrame scans
        grouped = (
            df_work
            .assign(**{col_per: lambda d: d[col_per].astype(str)})
            .groupby([col_inst, col_per], dropna=False, sort=False)[metric_cols]
            .first()
            .reset_index()
        )
        pivot = {}
        for row in grouped.itertuples(index=False, name=None):
            inst = row[0]
            per = str(row[1])
            for idx, metric_col in enumerate(metric_cols, start=2):
                pivot[(inst, per, metric_col)] = row[idx]
        return pivot

    def _lk_get(pivot_src: dict, banco: str, periodo: str, coluna: Optional[str]):
        if coluna is None or not pivot_src:
            return None
        return pivot_src.get((banco, str(periodo), coluna))

    def _periodo_to_yyyymm(periodo: str) -> Optional[str]:
        parsed = _parse_periodo(periodo)
        if not parsed:
            return None
        parte, ano, _ = parsed
        tri_idx = _parte_periodo_para_trimestre_idx(parte)
        if tri_idx is None:
            return None
        mes_map = {1: "03", 2: "06", 3: "09", 4: "12"}
        mes = mes_map.get(tri_idx)
        if mes is None:
            return None
        return f"{ano:04d}{mes}"

    def _bloprud_norm_name(valor: str) -> str:
        if valor is None:
            return ""
        txt = str(valor).strip().upper()
        txt = txt.replace("Á", "A").replace("À", "A").replace("Ã", "A").replace("Â", "A")
        txt = txt.replace("É", "E").replace("Ê", "E")
        txt = txt.replace("Í", "I")
        txt = txt.replace("Ó", "O").replace("Õ", "O").replace("Ô", "O")
        txt = txt.replace("Ú", "U").replace("Ç", "C")
        txt = " ".join(txt.split())
        return txt

    def _bloprud_strip_suffixes(valor_norm: str) -> str:
        txt = str(valor_norm or "").strip()
        if not txt:
            return ""
        suffixes = [" - PRUDENCIAL", " PRUDENCIAL", " HOLDING", " S.A.", " S A", " SA"]
        changed = True
        while changed and txt:
            changed = False
            for suffix in suffixes:
                if txt.endswith(suffix):
                    txt = txt[: -len(suffix)].strip()
                    changed = True
                    break
        return " ".join(txt.split())

    def _bloprud_name_variants(valor: str) -> set[str]:
        base = _bloprud_norm_name(valor)
        if not base:
            return set()
        variants = {base}
        stripped = _bloprud_strip_suffixes(base)
        if stripped:
            variants.add(stripped)
        if " - " in base:
            left = base.split(" - ", 1)[0].strip()
            if left:
                variants.add(left)
        for v in list(variants):
            v2 = v.replace("BANCO", "BCO").replace("BCO", "BANCO")
            variants.add(" ".join(v2.split()))
        for v in list(variants):
            if v.startswith("BANCO "):
                variants.add(v[len("BANCO "):].strip())
            if v.startswith("BCO "):
                variants.add(v[len("BCO "):].strip())
        return {v for v in variants if v}

    def _bloprud_pick_col(df_src: Optional[pd.DataFrame], candidates: list[str]) -> Optional[str]:
        if df_src is None or df_src.empty:
            return None
        cols = list(df_src.columns)
        if not cols:
            return None
        lower_map = {str(c).strip().lower(): c for c in cols}
        for cand in candidates:
            key = str(cand).strip().lower()
            if key in lower_map:
                return lower_map[key]
        for cand in candidates:
            key = str(cand).strip().lower()
            for col in cols:
                col_l = str(col).strip().lower()
                if key in col_l or col_l in key:
                    return col
        return None

    # Fallback: quando o cache manager "bloprudencial" estiver vazio/ausente,
    # carregar competências necessárias direto do loader mensal em disco/rede.
    if cache_bloprudencial is None or cache_bloprudencial.empty:
        yyyymm_needed = tuple(sorted({
            ym for ym in (_periodo_to_yyyymm(p) for p in periodos)
            if ym
        }))
        df_blop_fallback = _carregar_bloprudencial_fallback_periodos(yyyymm_needed)
        if df_blop_fallback is not None and not df_blop_fallback.empty:
            cache_bloprudencial = df_blop_fallback

    col_blop_nome_inst = _bloprud_pick_col(cache_bloprudencial, ["NOME_INSTITUICAO", "Instituição", "Instituicao"])
    col_blop_nome_congl = _bloprud_pick_col(cache_bloprudencial, ["NOME_CONGL", "Nome_Congl", "nome_congl"])
    col_blop_conta = _bloprud_pick_col(cache_bloprudencial, ["CONTA", "Conta", "codigo_conta", "COD_CONTA"])
    col_blop_saldo = _bloprud_pick_col(cache_bloprudencial, ["SALDO", "Saldo", "VALOR", "Valor"])
    col_blop_cod_congl = _bloprud_pick_col(cache_bloprudencial, ["COD_CONGL", "Cod_Congl", "codigo_congl", "cod_congl"])
    col_blop_documento = _bloprud_pick_col(cache_bloprudencial, ["DOCUMENTO", "Documento", "doc", "cadoc"])

    blop_lookup: dict[tuple[str, str, str], float] = {}
    blop_lookup_por_mes_conta: dict[tuple[str, str], dict[str, float]] = {}
    blop_lookup_cod: dict[tuple[str, str, str], float] = {}
    blop_nome_para_codigos: dict[str, set[str]] = {}
    blop_cod_para_inst_keys: dict[str, set[str]] = {}
    contas_blop_necessarias = {"1490000004", "1890000006", "3311000002", "3312000001", "3313000000"}
    yyyymm_blop_necessarios = {
        ym for ym in (_periodo_to_yyyymm(p) for p in periodos_ext)
        if ym and len(str(ym)) == 6
    }

    if (
        cache_bloprudencial is not None
        and not cache_bloprudencial.empty
        and (col_blop_nome_inst or col_blop_nome_congl)
        and col_blop_conta
        and col_blop_saldo
    ):
        df_blop = cache_bloprudencial.copy()

        # Em alguns casos o cache vem sem coluna Período e o slice por período retorna vazio.
        # Reidratar Período a partir de DATA_BASE (YYYYMM -> MM/YYYY) para compatibilizar filtros da aba Peers.
        if "Período" not in df_blop.columns:
            col_data_base = _bloprud_pick_col(df_blop, ["DATA_BASE", "Data_Base", "data_base"])
            if col_data_base:
                base_txt = df_blop[col_data_base].astype(str).str.replace(r"\D", "", regex=True).str[:6]
                df_blop["Período"] = base_txt.str[4:6] + "/" + base_txt.str[:4]
        if col_blop_documento:
            docs_num = pd.to_numeric(df_blop[col_blop_documento], errors="coerce")
            mask_4060 = docs_num == 4060
            # Jun/Dez podem vir com 4060 e 4066 no mesmo arquivo mensal; para contas
            # prudenciais usadas em Peers/Snapshot (PDD + estágios) manter apenas Cadoc 4060
            # evita duplicação exata (~2x) ao agregar por instituição/conta.
            if mask_4060.any():
                df_blop = df_blop.loc[mask_4060].copy()
        if col_blop_nome_inst:
            df_blop["_inst_norm"] = df_blop[col_blop_nome_inst].map(_bloprud_norm_name)
        else:
            df_blop["_inst_norm"] = ""
        if col_blop_nome_congl:
            df_blop["_congl_norm"] = df_blop[col_blop_nome_congl].map(_bloprud_norm_name)
        else:
            df_blop["_congl_norm"] = ""
        if col_blop_cod_congl:
            df_blop["_cod_congl"] = (
                df_blop[col_blop_cod_congl]
                .astype(str)
                .str.strip()
                .str.upper()
                .str.replace(r"\s+", "", regex=True)
            )
        else:
            df_blop["_cod_congl"] = ""
        col_data_base = _bloprud_pick_col(df_blop, ["DATA_BASE", "Data_Base", "data_base"])
        if col_data_base:
            df_blop["_yyyymm"] = df_blop[col_data_base].astype(str).str.replace(r"\D", "", regex=True).str[:6]
            if yyyymm_blop_necessarios:
                mask_ym = df_blop["_yyyymm"].isin(yyyymm_blop_necessarios)
                if mask_ym.any():
                    df_blop = df_blop.loc[mask_ym].copy()
        else:
            df_blop["_yyyymm"] = None

        # Mapa de nomes->código usa o conjunto de períodos (não restringir por conta),
        # para preservar cobertura de bancos menores sem reabrir varredura global.
        df_blop_map = df_blop[["_inst_norm", "_congl_norm", "_cod_congl"]].copy()

        if col_blop_conta:
            contas_num = df_blop[col_blop_conta].astype(str).str.replace(r"\D", "", regex=True)
            mask_contas = contas_num.isin(contas_blop_necessarias)
            if mask_contas.any():
                df_blop = df_blop.loc[mask_contas].copy()
                contas_num = contas_num.loc[df_blop.index]
            df_blop["_conta"] = contas_num
        else:
            df_blop["_conta"] = ""

        df_blop["_saldo"] = pd.to_numeric(df_blop[col_blop_saldo], errors="coerce")

        # Pre-compute name variants cache to avoid redundant calls inside loops
        _variants_cache: dict[str, set[str]] = {}
        def _cached_variants(name: str) -> set[str]:
            v = _variants_cache.get(name)
            if v is None:
                v = _bloprud_name_variants(name)
                _variants_cache[name] = v
            return v

        # Pre-warm variants cache with unique names from all 3 columns
        for _col_name in ("_inst_norm", "_congl_norm"):
            if _col_name in df_blop.columns:
                for _uname in df_blop[_col_name].dropna().unique():
                    _uname_s = str(_uname).strip()
                    if _uname_s and _uname_s != "None":
                        _cached_variants(_uname_s)

        ag_inst = (
            df_blop.groupby(["_yyyymm", "_inst_norm", "_conta"], dropna=False)["_saldo"]
            .sum(min_count=1)
            .reset_index()
        )
        for row in ag_inst.itertuples(index=False):
            yyyymm = str(row[0])
            inst_norm = str(row[1])
            conta = str(row[2])
            val = row[3]
            if not yyyymm or yyyymm == "None" or len(yyyymm) != 6:
                continue
            if inst_norm and inst_norm != "None" and pd.notna(val):
                val_f = float(val)
                for inst_variant in _cached_variants(inst_norm):
                    blop_lookup[(yyyymm, inst_variant, conta)] = val_f
                    blop_lookup_por_mes_conta.setdefault((yyyymm, conta), {}).setdefault(inst_variant, val_f)

        ag_congl = (
            df_blop.groupby(["_yyyymm", "_congl_norm", "_conta"], dropna=False)["_saldo"]
            .sum(min_count=1)
            .reset_index()
        )
        for row in ag_congl.itertuples(index=False):
            yyyymm = str(row[0])
            congl_norm = str(row[1])
            conta = str(row[2])
            val = row[3]
            if not yyyymm or yyyymm == "None" or len(yyyymm) != 6:
                continue
            if congl_norm and congl_norm != "None" and pd.notna(val):
                val_f = float(val)
                for congl_variant in _cached_variants(congl_norm):
                    blop_lookup[(yyyymm, congl_variant, conta)] = val_f
                    blop_lookup_por_mes_conta.setdefault((yyyymm, conta), {}).setdefault(congl_variant, val_f)

        if col_blop_cod_congl:
            ag_cod = (
                df_blop.groupby(["_yyyymm", "_cod_congl", "_conta"], dropna=False)["_saldo"]
                .sum(min_count=1)
                .reset_index()
            )
            for row in ag_cod.itertuples(index=False):
                yyyymm = str(row[0])
                cod_congl = str(row[1]).strip().upper()
                conta = str(row[2])
                val = row[3]
                if not yyyymm or yyyymm == "None" or len(yyyymm) != 6:
                    continue
                if cod_congl and cod_congl != "None" and pd.notna(val):
                    blop_lookup_cod[(yyyymm, cod_congl, conta)] = float(val)

            for row in df_blop_map.itertuples(index=False):
                cod = str(row[2]).strip().upper()
                if not cod or cod == "None":
                    continue
                inst_norm = str(row[0]).strip()
                if inst_norm and inst_norm != "None":
                    for inst_variant in _cached_variants(inst_norm):
                        blop_cod_para_inst_keys.setdefault(cod, set()).add(inst_variant)
                for nome in (row[0], row[1]):
                    nome_norm = str(nome).strip()
                    if not nome_norm:
                        continue
                    for nome_variant in _cached_variants(nome_norm):
                        blop_nome_para_codigos.setdefault(nome_variant, set()).add(cod)

    _blop_query_cache: dict[tuple[str, str, str], Optional[float]] = {}
    _blop_banco_variants_cache: dict[str, set[str]] = {}
    _blop_banco_codigos_cache: dict[str, set[str]] = {}

    def _blop_get_sum_periodo_conta(banco: str, periodo: str, conta: str) -> Optional[float]:
        query_key = (str(banco), str(periodo), str(conta))
        if query_key in _blop_query_cache:
            return _blop_query_cache[query_key]
        if not blop_lookup and not blop_lookup_cod:
            _blop_query_cache[query_key] = None
            return None
        yyyymm = _periodo_to_yyyymm(periodo)
        if not yyyymm:
            _blop_query_cache[query_key] = None
            return None
        banco_variants = _blop_banco_variants_cache.get(str(banco))
        if banco_variants is None:
            banco_variants = _bloprud_name_variants(banco)
            _blop_banco_variants_cache[str(banco)] = banco_variants
        diag_alvo = (yyyymm == "202509" and str(conta) == "3313000000")

        # Prioridade: lookup por código estável do conglomerado prudencial.
        codigos = _blop_banco_codigos_cache.get(str(banco))
        if codigos is None:
            codigos = set()
            for variant in banco_variants:
                codigos.update(blop_nome_para_codigos.get(variant, set()))
            _blop_banco_codigos_cache[str(banco)] = codigos
        for cod in codigos:
            val_cod = blop_lookup_cod.get((yyyymm, cod, conta))
            if val_cod is not None and not pd.isna(val_cod):
                if diag_alvo:
                    inst_keys = sorted(blop_cod_para_inst_keys.get(cod, set()))
                    print(
                        "[DIAG][PE_EST3][BLOP_MATCH]",
                        {
                            "banco": banco,
                            "periodo": periodo,
                            "yyyymm": yyyymm,
                            "conta": conta,
                            "caminho": "COD_CONGL",
                            "cod_congl": cod,
                            "inst_key": inst_keys[0] if inst_keys else "",
                            "inst_keys_count": len(inst_keys),
                            "saldo_bruto": float(val_cod),
                        },
                    )
                _blop_query_cache[query_key] = float(val_cod)
                return float(val_cod)

        for variant in banco_variants:
            val = blop_lookup.get((yyyymm, variant, conta))
            if val is not None and not pd.isna(val):
                if diag_alvo:
                    cods_variant = sorted(blop_nome_para_codigos.get(variant, set()))
                    print(
                        "[DIAG][PE_EST3][BLOP_MATCH]",
                        {
                            "banco": banco,
                            "periodo": periodo,
                            "yyyymm": yyyymm,
                            "conta": conta,
                            "caminho": "NOME_EXATO",
                            "cod_congl": cods_variant[0] if cods_variant else "",
                            "inst_key": variant,
                            "inst_keys_count": 1,
                            "saldo_bruto": float(val),
                        },
                    )
                _blop_query_cache[query_key] = float(val)
                return float(val)

        # fallback: compatibilizar por inclusão textual entre variantes e chaves do lookup
        # já indexadas por (yyyymm, conta) para evitar varredura global.
        val_fallback = None
        inst_map = blop_lookup_por_mes_conta.get((yyyymm, str(conta)), {})
        for inst_key, saldo in inst_map.items():
            if any(
                v and (
                    v == inst_key
                    or (len(v) >= 4 and f" {v} " in f" {inst_key} ")
                    or (len(inst_key) >= 4 and f" {inst_key} " in f" {v} ")
                )
                for v in banco_variants
            ):
                if saldo is None or pd.isna(saldo):
                    continue
                val_fallback = float(saldo)
                if diag_alvo:
                    cods_inst = sorted(blop_nome_para_codigos.get(inst_key, set()))
                    print(
                        "[DIAG][PE_EST3][BLOP_MATCH]",
                        {
                            "banco": banco,
                            "periodo": periodo,
                            "yyyymm": yyyymm,
                            "conta": conta,
                            "caminho": "FALLBACK_TEXTUAL",
                            "cod_congl": cods_inst[0] if cods_inst else "",
                            "inst_key": inst_key,
                            "inst_keys_count": 1,
                            "saldo_bruto": float(saldo),
                        },
                    )
                break

        val = val_fallback
        out = None if val is None or pd.isna(val) else float(val)
        if out is None and banco_variants:
            print(
                f"[BLOP_MISS] banco={banco}, periodo={periodo}, conta={conta}, "
                f"variants={sorted(banco_variants)[:5]}, codigos={sorted(codigos)[:3]}, "
                f"lookup_keys_sample={len(blop_lookup)}, cod_keys_sample={len(blop_lookup_cod)}"
            )
        _blop_query_cache[query_key] = out
        return out

    col_pf_total = _resolver_coluna_peers(
        cache_carteira_pf,
        [
            "Total da Carteira de Pessoa Física",
            "Total da Carteira Pessoa Física",
            "Total da Carteira PF",
            "Total da Carteira de Pessoa Fisica",
        ],
    )
    col_pj_total = _resolver_coluna_peers(
        cache_carteira_pj,
        [
            "Total da Carteira de Pessoa Jurídica",
            "Total da Carteira Pessoa Jurídica",
            "Total da Carteira PJ",
            "Total da Carteira de Pessoa Juridica",
        ],
    )

    # Ativos Líquidos: Disponibilidades (a) + Aplicações Interfinanceiras de Liquidez (b)
    # + TVM (c) do relatório de Ativo (Rel. 2)
    col_disp_ativo = _resolver_coluna_peers(
        cache_ativo,
        ["Disponibilidades (a)", "Disponibilidades", "Disponibilidades (a) ="],
    )
    col_aplic_ativo = _resolver_coluna_peers(
        cache_ativo,
        [
            "Aplicações Interfinanceiras de Liquidez (b)",
            "Aplicacoes Interfinanceiras de Liquidez (b)",
            "Aplicações Interfinanceiras de Liquidez",
        ],
    )
    col_tvm_ativo = _resolver_coluna_peers(
        cache_ativo,
        [
            "Títulos e Valores Mobiliários (c)",
            "Titulos e Valores Mobiliarios (c)",
            "Títulos e Valores Mobiliários e Instrumentos Financeiros Derivativos (c)",
            "Títulos e Valores Mobiliários",
        ],
    )

    # Depósitos Totais: prioriza a linha agregada oficial disponível por linha
    # e só cai para soma a1..a6 quando nenhum agregado oficial estiver preenchido.
    cols_depositos_passivo = _resolver_colunas_peers(
        cache_passivo,
        [
            "Depósitos (e)",
            "Depositos (e)",
            "Depósitos (a)",
            "Depósitos Totais (a)",
            "Depósito Total (a)",
            "Depositos (a)",
            "Deposito Total (a)",
            "Depósitos",
            "Depositos",
        ],
    )
    col_dep_a1 = _resolver_coluna_peers(
        cache_passivo,
        ["Depósitos à Vista (a1)", "Depositos a Vista (a1)", "Depósitos à Vista", "Depositos a Vista"],
    )
    col_dep_a2 = _resolver_coluna_peers(
        cache_passivo,
        ["Depósitos de Poupança (a2)", "Depositos de Poupanca (a2)", "Depósitos de Poupança"],
    )
    col_dep_a3 = _resolver_coluna_peers(
        cache_passivo,
        ["Depósitos Interfinanceiros (a3)", "Depositos Interfinanceiros (a3)"],
    )
    col_dep_a4 = _resolver_coluna_peers(
        cache_passivo,
        ["Depósitos a Prazo (a4)", "Depositos a Prazo (a4)"],
    )
    col_dep_a5 = _resolver_coluna_peers(
        cache_passivo,
        [
            "Outros Depósitos (a5)",
            "Outros Depositos (a5)",
            "Conta de Pagamento Pré-Paga (a5)",
            "Conta de Pagamento Pre-Paga (a5)",
            "Conta de Pagamento Pre Paga (a5)",
        ],
    )
    col_dep_a6 = _resolver_coluna_peers(
        cache_passivo,
        ["Depósitos Outros (a6)", "Depositos Outros (a6)"],
    )

    # Core Funding: Captações (e); 2025+ inclui Instrumentos de Dívida Elegíveis a Capital (h)
    col_capt_passivo = _resolver_coluna_peers(
        cache_passivo,
        [
            "Captações (e) = (a) + (b) + (c) + (d)",
            "Captações (e)",
            "Captações",
            "Captacoes (e)",
        ],
    )
    col_instr_passivo = _resolver_coluna_peers(
        cache_passivo,
        [
            "Instrumentos de Dívida Elegíveis a Capital (h)",
            "Instrumentos de Divida Elegiveis a Capital (h)",
            "Instrumentos de Dívida Elegíveis a Capital",
            "Instrumentos de Divida Elegiveis a Capital",
        ],
    )

    # Carteira de Crédito Bruta: Valor Contábil Bruto (e1 + f1 + g1 + h1) do relatório de Ativo (Rel. 2)
    col_credito_bruta_e1 = _resolver_coluna_peers(
        cache_ativo,
        ["Valor Contábil Bruto (e1)", "Valor Contabil Bruto (e1)"],
    )
    col_credito_bruta_f1 = _resolver_coluna_peers(
        cache_ativo,
        ["Valor Contábil Bruto (f1)", "Valor Contabil Bruto (f1)"],
    )
    col_credito_bruta_g1 = _resolver_coluna_peers(
        cache_ativo,
        ["Valor Contábil Bruto (g1)", "Valor Contabil Bruto (g1)"],
    )
    col_credito_bruta_h1 = _resolver_coluna_peers(
        cache_ativo,
        ["Valor Contábil Bruto (h1)", "Valor Contabil Bruto (h1)"],
    )
    col_credito_bruta_d1 = _resolver_coluna_peers(
        cache_ativo,
        ["Operações de Crédito (d1)", "Operacoes de Credito (d1)"],
    )
    col_credito_bruta_e1_alt = _resolver_coluna_peers(
        cache_ativo,
        ["Arrendamento Mercantil a Receber (e1)", "Arrendamento Mercantil a Receber"],
    )
    col_credito_bruta_f = _resolver_coluna_peers(
        cache_ativo,
        ["Outros Créditos - Líquido de Provisão (f)", "Outros Creditos - Liquido de Provisao (f)", "Outros Créditos - Líquido de Provisão"],
    )
    col_credito_net_e = _resolver_coluna_peers(
        cache_ativo,
        ["Operações de Crédito (e)", "Operacoes de Credito (e)"],
    )
    col_credito_net_f = _resolver_coluna_peers(
        cache_ativo,
        ["Operações de Arrendamento Financeiro (f)", "Operacoes de Arrendamento Financeiro (f)"],
    )
    col_credito_net_g = _resolver_coluna_peers(
        cache_ativo,
        ["Outras Operações com Características de Concessão de Crédito (g)", "Outras Operacoes com Caracteristicas de Concessao de Credito (g)"],
    )
    col_credito_net_h = _resolver_coluna_peers(
        cache_ativo,
        ["Valores a Receber de Transações de Pagamentos - Usuários Finais (Pós-pago) (h)",
         "Valores a Receber de Transacoes de Pagamentos - Usuarios Finais (Pos-pago) (h)"],
    )

    perda_colunas_base = [
        "Perda Esperada (e2)",
        "Hedge de Valor Justo (e3)",
        "Ajuste a Valor Justo (e4)",
        "Perda Esperada (f2)",
        "Hedge de Valor Justo (f3)",
        "Perda Esperada (g2)",
        "Hedge de Valor Justo (g3)",
        "Ajuste a Valor Justo (g4)",
        "Perda Esperada (h2)",
    ]
    perda_colunas = []
    for coluna in perda_colunas_base:
        col_resolvida = _resolver_coluna_peers(cache_ativo, [coluna])
        if col_resolvida and col_resolvida not in perda_colunas:
            perda_colunas.append(col_resolvida)

    col_c4 = _resolver_coluna_peers(cache_carteira_instr, ["C4"])
    col_c5 = _resolver_coluna_peers(cache_carteira_instr, ["C5"])
    col_instr_total = _resolver_coluna_peers(cache_carteira_instr, ["Total Geral"])
    col_instr_inad = _resolver_coluna_peers(cache_carteira_instr, ["Inadimplência", "Inadimplencia"])
    col_instr_prob = _resolver_coluna_peers(cache_carteira_instr, ["Ativos problemáticos", "Ativos problematicos"])

    # Capital: colunas para Índice de Capital Principal e Índice de Basileia Total
    col_cap_principal = _resolver_coluna_peers(
        cache_capital,
        ["Capital Principal", "Capital Principal para Comparação com RWA (a)"],
    )
    col_cap_complementar = _resolver_coluna_peers(
        cache_capital,
        ["Capital Complementar", "Capital Complementar (b)"],
    )
    col_cap_nivel2 = _resolver_coluna_peers(
        cache_capital,
        ["Capital Nível II", "Capital Nível II (d)", "Capital Nivel II"],
    )
    col_rwa_total = _resolver_coluna_peers(
        cache_capital,
        [
            "RWA Total",
            "Ativos Ponderados pelo Risco (RWA) (j) = (f) + (g) + (h) + (i)",
            "Ativos Ponderados pelo Risco (RWA) (j)",
            "Ativos Ponderados pelo Risco (RWA) (i) = (f) + (g) + (h)",
            "Ativos Ponderados pelo Risco (RWA) (i)",
            "RWA",
        ],
    )
    col_indice_cap_principal = _resolver_coluna_peers(
        cache_capital,
        [
            "Índice de Capital Principal",
            "Índice de Capital Principal (l) = (a) / (j)",
            "Índice de Capital Principal (k) = (a) / (i)",
        ],
    )
    col_indice_basileia_precalc = _resolver_coluna_peers(
        cache_capital,
        [
            "Índice de Basileia",
            "Índice de Basileia Capital",
            "Índice de Basileia (n) = (e) / (j)",
            "Índice de Basileia (m) = (e) / (i)",
        ],
    )

    cols_ativo_pivot = [
        col_credito_bruta_e1, col_credito_bruta_f1, col_credito_bruta_g1, col_credito_bruta_h1,
        col_credito_bruta_d1, col_credito_bruta_e1_alt, col_credito_bruta_f,
        col_credito_net_e, col_credito_net_f, col_credito_net_g, col_credito_net_h,
        col_disp_ativo, col_aplic_ativo, col_tvm_ativo,
    ] + perda_colunas
    cols_passivo_pivot = [
        *cols_depositos_passivo, col_dep_a1, col_dep_a2, col_dep_a3, col_dep_a4, col_dep_a5, col_dep_a6,
        col_capt_passivo, col_instr_passivo,
    ]
    cols_capital_pivot = [
        col_cap_principal, col_cap_complementar, col_cap_nivel2, col_rwa_total,
        col_indice_cap_principal, col_indice_basileia_precalc,
    ]
    cols_pf_pivot = [col_pf_total]
    cols_pj_pivot = [col_pj_total]
    cols_instr_pivot = [col_c4, col_c5, col_instr_total, col_instr_inad, col_instr_prob]

    lk_ativo = _build_metric_pivot(cache_ativo, cols_ativo_pivot)
    lk_passivo = _build_metric_pivot(cache_passivo, cols_passivo_pivot)
    lk_capital = _build_metric_pivot(cache_capital, cols_capital_pivot)
    lk_pf = _build_metric_pivot(cache_carteira_pf, cols_pf_pivot)
    lk_pj = _build_metric_pivot(cache_carteira_pj, cols_pj_pivot)
    lk_instr = _build_metric_pivot(cache_carteira_instr, cols_instr_pivot)

    for banco in bancos:
        for periodo in periodos_ext:
            chave = (banco, periodo)
            valor_pf = _lk_get(lk_pf, banco, periodo, col_pf_total)
            valor_pj = _lk_get(lk_pj, banco, periodo, col_pj_total)
            carteira_classificada = _somar_valores([valor_pf, valor_pj])
            extra["Carteira de Crédito Classificada"][chave] = carteira_classificada

            ano_ref = _periodo_ano_int(periodo)
            carteira_bruta = resolve_carteira_credito_bruta_value(
                year_ref=ano_ref,
                legacy_credito_value=_lk_get(lk_ativo, banco, periodo, col_credito_bruta_d1),
                legacy_arrendamento_value=_lk_get(lk_ativo, banco, periodo, col_credito_bruta_e1_alt),
                legacy_outros_value=_lk_get(lk_ativo, banco, periodo, col_credito_bruta_f),
                vcb_credito_value=_lk_get(lk_ativo, banco, periodo, col_credito_bruta_e1),
                vcb_arrendamento_value=_lk_get(lk_ativo, banco, periodo, col_credito_bruta_f1),
                vcb_outras_ops_value=_lk_get(lk_ativo, banco, periodo, col_credito_bruta_g1),
                vcb_pagamentos_value=_lk_get(lk_ativo, banco, periodo, col_credito_bruta_h1),
                net_credito_value=_lk_get(lk_ativo, banco, periodo, col_credito_net_e),
                net_arrendamento_value=_lk_get(lk_ativo, banco, periodo, col_credito_net_f),
                net_outras_ops_value=_lk_get(lk_ativo, banco, periodo, col_credito_net_g),
                net_pagamentos_value=_lk_get(lk_ativo, banco, periodo, col_credito_net_h),
            ).get("value")
            extra["Carteira de Crédito Bruta"][chave] = carteira_bruta
            extra["Carteira de Crédito*"][chave] = carteira_bruta

            # Ativos Líquidos = Disponibilidades (a) + Aplicações Interfinanceiras (b) + TVM (c)
            # do relatório de Ativo (Rel. 2)
            ativos_liquidos = _somar_valores([
                _lk_get(lk_ativo, banco, periodo, col_disp_ativo),
                _lk_get(lk_ativo, banco, periodo, col_aplic_ativo),
                _lk_get(lk_ativo, banco, periodo, col_tvm_ativo),
            ])
            extra["Ativos Líquidos"][chave] = ativos_liquidos

            depositos_totais = resolve_depositos_totais_value(
                aggregate_candidates=[
                    (col_name, _lk_get(lk_passivo, banco, periodo, col_name))
                    for col_name in cols_depositos_passivo
                ],
                component_values={
                    "Depósitos à Vista (a1)": _lk_get(lk_passivo, banco, periodo, col_dep_a1),
                    "Depósitos de Poupança (a2)": _lk_get(lk_passivo, banco, periodo, col_dep_a2),
                    "Depósitos Interfinanceiros (a3)": _lk_get(lk_passivo, banco, periodo, col_dep_a3),
                    "Depósitos a Prazo (a4)": _lk_get(lk_passivo, banco, periodo, col_dep_a4),
                    "Outros Depósitos (a5)": _lk_get(lk_passivo, banco, periodo, col_dep_a5),
                    "Depósitos Outros (a6)": _lk_get(lk_passivo, banco, periodo, col_dep_a6),
                },
            )
            extra["Depósitos Totais"][chave] = _coerce_numeric_value(depositos_totais.get("value"))

            # Core Funding (até 2024 = Captações; 2025+ exige Captações + dívida subordinada h)
            cap_val = _lk_get(lk_passivo, banco, periodo, col_capt_passivo)
            instr_val = _lk_get(lk_passivo, banco, periodo, col_instr_passivo)
            core_funding = resolve_core_funding_value(
                year_ref=ano_ref,
                captacoes_value=cap_val,
                instrumentos_value=instr_val,
            ).get("value")
            extra["Core Funding"][chave] = _coerce_numeric_value(core_funding)
            extra["Core Funding*"][chave] = _coerce_numeric_value(core_funding)

            perda_vals = [
                _lk_get(lk_ativo, banco, periodo, col)
                for col in perda_colunas
            ]
            perda_esperada = _somar_valores(perda_vals)
            extra["Perda Esperada"][chave] = perda_esperada
            perda_ratio = _calcular_ratio_peers(
                perda_esperada,
                carteira_bruta,
                abs_num=True,
            )
            extra["Perda Esperada / Carteira de Crédito Bruta"][chave] = perda_ratio
            extra["Perda Esperada / Carteira de Crédito*"][chave] = perda_ratio

            valor_c4 = _lk_get(lk_instr, banco, periodo, col_c4)
            valor_c5 = _lk_get(lk_instr, banco, periodo, col_c5)
            carteira_4966_total = _coerce_numeric_value(_lk_get(lk_instr, banco, periodo, col_instr_total))
            inadimplencia_4966 = _coerce_numeric_value(_lk_get(lk_instr, banco, periodo, col_instr_inad))
            ativos_problematicos_4966 = _coerce_numeric_value(_lk_get(lk_instr, banco, periodo, col_instr_prob))
            carteira_c4_c5 = _somar_valores([valor_c4, valor_c5])
            extra["Carteira de Créd. Class. C4+C5"][chave] = carteira_c4_c5
            extra["Carteira de Créd. Class. C4+C5 / Carteira Classificada"][chave] = _calcular_ratio_peers(
                carteira_c4_c5,
                carteira_classificada,
            )
            extra["Carteira Total 4.966"][chave] = carteira_4966_total
            extra["Inadimplência"][chave] = inadimplencia_4966
            extra["Inadimplência 4.966"][chave] = inadimplencia_4966
            extra["Ativos Problemáticos 4.966"][chave] = ativos_problematicos_4966
            extra["Inadimplência / Carteira Total"][chave] = _calcular_ratio_peers(
                inadimplencia_4966,
                carteira_4966_total,
            )
            extra["Ativos Problemáticos / Carteira Total"][chave] = _calcular_ratio_peers(
                ativos_problematicos_4966,
                carteira_4966_total,
            )
            extra["Inadimplência / Carteira de Crédito"][chave] = _calcular_ratio_peers(
                inadimplencia_4966,
                carteira_bruta,
            )
            extra["Perda Esperada / (Carteira C4 + C5)"][chave] = _calcular_ratio_peers(
                perda_esperada,
                carteira_c4_c5,
                abs_num=True,
            )

            pdd_credito = _blop_get_sum_periodo_conta(banco, periodo, "1490000004")
            pdd_outros = _blop_get_sum_periodo_conta(banco, periodo, "1890000006")
            pdd_total_4060 = _somar_valores([pdd_credito, pdd_outros])
            estagio1_mes = _blop_get_sum_periodo_conta(banco, periodo, "3311000002")
            estagio2_mes = _blop_get_sum_periodo_conta(banco, periodo, "3312000001")
            estagio3_mes = _blop_get_sum_periodo_conta(banco, periodo, "3313000000")

            extra["Saldo PDD Crédito"][chave] = pdd_credito
            extra["Saldo PDD Outros Créditos"][chave] = pdd_outros
            extra["PDD Total 4060"][chave] = pdd_total_4060
            extra["Carteira Estágio 1"][chave] = estagio1_mes
            extra["Ativos Estágio 2"][chave] = estagio2_mes
            extra["Ativos Estágio 3"][chave] = estagio3_mes
            extra["PDD / Estágio 3"][chave] = _calcular_ratio_peers(pdd_total_4060, estagio3_mes, abs_num=True)
            extra["Ativos Estágio 3 / Carteira de Crédito"][chave] = _calcular_ratio_peers(
                estagio3_mes,
                carteira_bruta,
            )
            extra["Perda Esperada / Estágio 3"][chave] = _calcular_ratio_peers(perda_esperada, estagio3_mes, abs_num=True)
            extra["Perda Esperada / Est2+3"][chave] = _calcular_ratio_peers(
                perda_esperada,
                _somar_estagios_2_3_peers(estagio2_mes, estagio3_mes),
                abs_num=True,
            )

            # Capital: Índice de Capital Principal e Índice de Basileia Total
            # Prioridade: calcular da composição (Capital Principal / RWA);
            # fallback: usar valor pré-calculado do cache de capital.
            indice_cap_principal = None
            if col_cap_principal and col_rwa_total:
                val_cp = _coerce_numeric_value(
                    _lk_get(lk_capital, banco, periodo, col_cap_principal)
                )
                val_rwa = _coerce_numeric_value(
                    _lk_get(lk_capital, banco, periodo, col_rwa_total)
                )
                if val_cp is not None and val_rwa is not None and not pd.isna(val_cp) and not pd.isna(val_rwa) and float(val_rwa) != 0:
                    indice_cap_principal = float(val_cp) / float(val_rwa)
            if indice_cap_principal is None and col_indice_cap_principal:
                val_precalc = _coerce_numeric_value(
                    _lk_get(lk_capital, banco, periodo, col_indice_cap_principal)
                )
                if val_precalc is not None and not pd.isna(val_precalc):
                    v = float(val_precalc)
                    # Normalizar para decimal (0-1): cache pode ter 0-100
                    indice_cap_principal = v / 100 if abs(v) > 1 else v
            extra["Índice de Capital Principal (CET1)"][chave] = indice_cap_principal

            indice_basileia = None
            if col_cap_principal and col_cap_complementar and col_cap_nivel2 and col_rwa_total:
                val_cp = _coerce_numeric_value(
                    _lk_get(lk_capital, banco, periodo, col_cap_principal)
                )
                val_cc = _coerce_numeric_value(
                    _lk_get(lk_capital, banco, periodo, col_cap_complementar)
                )
                val_n2 = _coerce_numeric_value(
                    _lk_get(lk_capital, banco, periodo, col_cap_nivel2)
                )
                val_rwa = _coerce_numeric_value(
                    _lk_get(lk_capital, banco, periodo, col_rwa_total)
                )
                if (
                    val_cp is not None and val_cc is not None and val_n2 is not None and val_rwa is not None
                    and not pd.isna(val_cp) and not pd.isna(val_cc) and not pd.isna(val_n2) and not pd.isna(val_rwa)
                    and float(val_rwa) != 0
                ):
                    indice_basileia = (float(val_cp) + float(val_cc) + float(val_n2)) / float(val_rwa)
            if indice_basileia is None and col_indice_basileia_precalc:
                val_precalc = _coerce_numeric_value(
                    _lk_get(lk_capital, banco, periodo, col_indice_basileia_precalc)
                )
                if val_precalc is not None and not pd.isna(val_precalc):
                    v = float(val_precalc)
                    # Normalizar para decimal (0-1): cache pode ter 0-100
                    indice_basileia = v / 100 if abs(v) > 1 else v
            extra["Índice de Basileia Total (%)"][chave] = indice_basileia

    return extra


def _calcular_ratio_peers(valor_num, valor_den, *, abs_num: bool = False) -> Optional[float]:
    if valor_num is None or valor_den is None:
        return None
    if pd.isna(valor_num) or pd.isna(valor_den):
        return None
    try:
        valor_num_float = float(valor_num)
        valor_den_float = float(valor_den)
        if valor_den_float == 0:
            return None
        if abs_num:
            valor_num_float = abs(valor_num_float)
        return valor_num_float / valor_den_float
    except Exception:
        return None


def _somar_estagios_2_3_peers(estagio2, estagio3) -> Optional[float]:
    valor_est2 = _coerce_numeric_value(estagio2)
    valor_est3 = _coerce_numeric_value(estagio3)
    if valor_est2 is None or valor_est3 is None:
        return None
    if pd.isna(valor_est2) or pd.isna(valor_est3):
        return None
    return float(valor_est2) + float(valor_est3)


def _compute_ytd_irregular_ifdata_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Reconstrói YTD semestral do Rel. 4 sem imputar junho ausente como zero."""
    if df.empty:
        return df.copy()

    out = df.copy()
    parsed = out["Periodo"].apply(_parse_periodo)
    out["ano"] = parsed.apply(lambda x: x[1] if x else pd.NA).astype("Int64")
    out["mes"] = parsed.apply(
        lambda x: ({1: 3, 2: 6, 3: 9, 4: 12}.get(_parte_periodo_para_trimestre_idx(x[0]), int(x[0])) if x else pd.NA)
    ).astype("Int64")
    out["valor"] = pd.to_numeric(out["valor"], errors="coerce")
    out = out.sort_values(["Instituicao", "Label", "ano", "mes", "Periodo"], na_position="last").reset_index(drop=True)
    out["valor_raw_ifdata"] = out["valor"]
    out["ytd"] = out["valor"]
    out["valor_ytd"] = out["ytd"]
    out["valor_anualizado"] = np.nan
    out["fator_anualizacao"] = np.nan
    out["regra_ytd"] = "raw_ifdata_mar_ou_jun"
    out.loc[out["mes"].isin([9, 12]), "regra_ytd"] = "raw_ifdata_set_ou_dez_mais_jun"
    out.loc[~out["mes"].isin([3, 6, 9, 12]), "regra_ytd"] = "periodo_nao_padrao"

    keys = ["Instituicao", "Label", "ano"]
    jun = (
        out[out["mes"] == 6][keys + ["valor"]]
        .rename(columns={"valor": "valor_jun"})
        .drop_duplicates(subset=keys, keep="last")
    )
    out = out.merge(jun, on=keys, how="left")
    mask_set_dez = out["mes"].isin([9, 12])
    if mask_set_dez.any():
        out.loc[mask_set_dez, "ytd"] = out.loc[mask_set_dez, "valor"] + out.loc[mask_set_dez, "valor_jun"]
        out.loc[mask_set_dez & out["valor_jun"].isna(), "ytd"] = np.nan
        out.loc[mask_set_dez & out["valor_jun"].isna(), "regra_ytd"] = "junho_ausente"
    out["valor_ytd"] = out["ytd"]
    out = out.drop(columns=["valor_jun"])

    return out


DRE_INTERMEDIATION_GROSS_LABEL = "Resultado de Intermediação Financeira Bruto"
DRE_INTERMEDIATION_REVENUE_CHILDREN = [
    "Rec. Aplicações Interfinanceiras Liquidez",
    "Rec. TVMs",
    "Rec. Crédito",
    "Rec. Arrendamento Financeiro",
    "Rec. Outras Operações c/ Características de Crédito",
]


def _build_dre_ytd_ifdata_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Monta DRE em YTD preservando bruto IFData e sem anualizar linhas monetárias."""
    out = _compute_ytd_irregular_ifdata_frame(df)
    if out.empty:
        return out
    out["valor_ytd"] = pd.to_numeric(out["ytd"], errors="coerce")
    out["valor_anualizado"] = np.nan
    out["fator_anualizacao"] = np.nan
    return out


def _validate_dre_ytd_identities(df_ytd: pd.DataFrame, tolerance: float = 1.0) -> pd.DataFrame:
    """Valida regras YTD semestrais e identidade do resultado bruto de intermediação."""
    columns = [
        "Instituicao",
        "Periodo",
        "Label",
        "status",
        "regra",
        "valor_raw_ifdata",
        "valor_ytd",
        "valor_esperado",
        "diferenca",
        "observacao",
    ]
    if df_ytd is None or df_ytd.empty:
        return pd.DataFrame(columns=columns)

    df = df_ytd.copy()
    if "valor_raw_ifdata" not in df.columns:
        df["valor_raw_ifdata"] = pd.to_numeric(df.get("valor"), errors="coerce")
    if "valor_ytd" not in df.columns:
        df["valor_ytd"] = pd.to_numeric(df.get("ytd"), errors="coerce")
    df["valor_raw_ifdata"] = pd.to_numeric(df["valor_raw_ifdata"], errors="coerce")
    df["valor_ytd"] = pd.to_numeric(df["valor_ytd"], errors="coerce")

    rows: list[dict[str, Any]] = []
    key_cols = [col for col in ["CodInst", "Instituicao", "Periodo", "ano", "mes"] if col in df.columns]

    mar_jun = df[df.get("mes").isin([3, 6]) if "mes" in df.columns else pd.Series(False, index=df.index)]
    for _, row in mar_jun.iterrows():
        raw = row.get("valor_raw_ifdata")
        ytd = row.get("valor_ytd")
        diff = ytd - raw if pd.notna(raw) and pd.notna(ytd) else np.nan
        status = "OK" if pd.notna(diff) and abs(float(diff)) <= tolerance else "erro"
        rows.append(
            {
                "Instituicao": row.get("Instituicao"),
                "Periodo": row.get("Periodo"),
                "Label": row.get("Label"),
                "status": status,
                "regra": "mar_jun_sem_soma_sem_anualizacao",
                "valor_raw_ifdata": raw,
                "valor_ytd": ytd,
                "valor_esperado": raw,
                "diferenca": diff,
                "observacao": "Mar e Jun devem permanecer iguais ao bruto IFData.",
            }
        )

    if not set([DRE_INTERMEDIATION_GROSS_LABEL, *DRE_INTERMEDIATION_REVENUE_CHILDREN]).intersection(set(df["Label"].astype(str))):
        return pd.DataFrame(rows, columns=columns)

    if key_cols:
        pivot = (
            df[df["Label"].isin([DRE_INTERMEDIATION_GROSS_LABEL, *DRE_INTERMEDIATION_REVENUE_CHILDREN])]
            .pivot_table(index=key_cols, columns="Label", values="valor_ytd", aggfunc="last")
            .reset_index()
        )
        for _, row in pivot.iterrows():
            if DRE_INTERMEDIATION_GROSS_LABEL not in row.index:
                continue
            parent = row.get(DRE_INTERMEDIATION_GROSS_LABEL)
            child_values = [row.get(label) for label in DRE_INTERMEDIATION_REVENUE_CHILDREN]
            if pd.isna(parent) or any(pd.isna(value) for value in child_values):
                status = "não testável"
                expected = np.nan
                diff = np.nan
                obs = "Fonte ausente para ao menos um componente da receita de intermediação."
            else:
                expected = float(np.nansum(child_values))
                diff = float(parent) - expected
                status = "OK" if abs(diff) <= tolerance else "erro"
                obs = "Resultado bruto deve bater com a soma das receitas componentes em YTD."
            rows.append(
                {
                    "Instituicao": row.get("Instituicao"),
                    "Periodo": row.get("Periodo"),
                    "Label": DRE_INTERMEDIATION_GROSS_LABEL,
                    "status": status,
                    "regra": "resultado_bruto_igual_soma_componentes_ytd",
                    "valor_raw_ifdata": np.nan,
                    "valor_ytd": parent,
                    "valor_esperado": expected,
                    "diferenca": diff,
                    "observacao": obs,
                }
            )

    return pd.DataFrame(rows, columns=columns)


_DRE_CONSOLIDATED_ORDER = [
    "Resultado de Intermediação Financeira Bruto",
    "Rec. Aplicações Interfinanceiras Liquidez",
    "Rec. TVMs",
    "Rec. Crédito",
    "Rec. Arrendamento Financeiro",
    "Rec. Outras Operações c/ Características de Crédito",
    "Desp. PDD",
    "Desp. Captação",
    "Desp. Dívida Elegível a Capital",
    "Res. Derivativos",
    "Outros Res. Intermediação Financeira",
    "Resultado Int. Financeira Líquido",
    "Resultado Transações Pgto",
    "Renda Tarifas Bancárias",
    "Outras Prestações de Serviços",
    "Desp. Pessoal",
    "Desp. Adm",
    "Desp. PDD Outras Operações",
    "Desp. JSCP Cooperativas",
    "Desp. Tributárias",
    "Res. Participação Controladas",
    "Outras Receitas",
    "Outras Despesas",
    "IR/CSLL",
    "Res. Participação Lucro",
    "Lucro Líquido Período Acumulado",
]

_DRE_CONSOLIDATED_CHILD_LABELS = {
    "Rec. Aplicações Interfinanceiras Liquidez",
    "Rec. TVMs",
    "Rec. Crédito",
    "Rec. Arrendamento Financeiro",
    "Rec. Outras Operações c/ Características de Crédito",
}

_DRE_CONSOLIDATED_ALIAS_LOOKUP = {
    "Lucro Líquido Período Acumulado": "Lucro Líquido Período",
}


def _normalize_dre_sources(value) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    if isinstance(value, str):
        parts = [p.strip() for p in value.replace("|", ";").split(";")]
        return [p for p in parts if p]
    return []


def _normalize_dre_source_name(value: str) -> str:
    return re.sub(r"\s+", "", str(value or "").strip()).lower()


def _find_dre_source_column(df: pd.DataFrame, source_name: str) -> Optional[str]:
    target = _normalize_dre_source_name(source_name)
    if not target:
        return None
    for col in df.columns:
        if _normalize_dre_source_name(col) == target:
            return col
    return None


@revision_cache_data(ttl=3600, show_spinner=False)
def _load_dre_mapping_payload():
    caminho = Path("data/dre_mapping.json")
    if not caminho.exists():
        return []
    try:
        payload = json.loads(caminho.read_text(encoding="utf-8"))
    except Exception:
        return []
    return payload if isinstance(payload, list) else []


def _build_dre_consolidated_mapping_entries() -> list[dict]:
    payload = _load_dre_mapping_payload()
    payload_map = {
        str(item.get("label") or "").strip(): item
        for item in payload
        if isinstance(item, dict) and str(item.get("label") or "").strip()
    }
    entries = []
    for label in _DRE_CONSOLIDATED_ORDER:
        lookup = _DRE_CONSOLIDATED_ALIAS_LOOKUP.get(label, label)
        base_item = payload_map.get(lookup, {})
        sources_old = _normalize_dre_sources(base_item.get("sources_old"))
        sources_new = _normalize_dre_sources(base_item.get("sources_new"))
        sources_new_q4 = _normalize_dre_sources(base_item.get("sources_new_q4"))

        current_sources = sources_new_q4 or sources_new or sources_old
        all_sources = []
        for group in (sources_old, sources_new, sources_new_q4):
            for source in group:
                if source not in all_sources:
                    all_sources.append(source)

        entries.append(
            {
                "label": label,
                "sources": current_sources,
                "sources_old": sources_old,
                "sources_new": sources_new,
                "sources_new_q4": sources_new_q4,
                "has_sources_new_q4": "sources_new_q4" in base_item,
                "concept": str(base_item.get("concept") or "").strip(),
                "original_label": " / ".join(all_sources) if all_sources else lookup,
                "is_child": label in _DRE_CONSOLIDATED_CHILD_LABELS,
            }
        )

    entries.extend(
        [
            {
                "label": "Desp PDD / Resultado Intermediação Fin. Bruto",
                "derived_metric": "Desp PDD / Resultado Intermediação Fin. Bruto",
                "format": "pct",
                "concept": "Desp. PDD dividido pelo Resultado de Intermediação Financeira Bruto.",
            },
            {
                "label": "Desp Captação / Captação",
                "derived_metric": "Desp Captação / Captação",
                "format": "pct",
                "concept": "Desp. Captação anualizada dividida por Captações.",
            },
        ]
    )
    return entries


def _resolve_dre_entry_values_period_aware(
    df: pd.DataFrame,
    entry: Mapping[str, Any],
    numericas: Mapping[str, pd.Series],
    source_to_column: Mapping[str, str],
) -> pd.Series:
    valores = pd.Series(np.nan, index=df.index, dtype="float64")

    def _family_values(sources) -> Optional[pd.Series]:
        cols = [source_to_column[s] for s in _normalize_dre_sources(sources) if s in source_to_column]
        if not cols:
            return None
        return pd.concat([numericas[col] for col in cols], axis=1).sum(axis=1, min_count=1)

    old_values = _family_values(entry.get("sources_old"))
    new_values = _family_values(entry.get("sources_new"))
    q4_values = _family_values(entry.get("sources_new_q4"))

    old_mask = df["ano"].fillna(0) <= 2024
    new_mask = df["ano"].fillna(0) >= 2025
    # O layout introduzido em dez/2025 permanece nos arquivos de 2026.
    q4_2025_mask = (df["ano"].eq(2025) & df["mes"].eq(12)) | df["ano"].ge(2026)

    if old_values is not None:
        valores.loc[old_mask] = old_values.loc[old_mask]

    if new_values is not None:
        mask_new_effective = new_mask & ~q4_2025_mask if entry.get("has_sources_new_q4") else new_mask
        valores.loc[mask_new_effective] = new_values.loc[mask_new_effective]

    if entry.get("has_sources_new_q4"):
        if q4_values is not None:
            valores.loc[q4_2025_mask] = q4_values.loc[q4_2025_mask]
        else:
            valores.loc[q4_2025_mask] = np.nan

    return valores


def _ajustar_lucro_acumulado_peers(
    df: pd.DataFrame,
    banco: str,
    periodo: str,
    coluna: Optional[str],
):
    """Retorna LL YTD do período.

    A acumulação Set (Q3 + Jun) já foi feita em recalcular_metricas_derivadas(),
    que sobrescreve a coluna 'Lucro Líquido Acumulado YTD' com o valor YTD.
    Aqui apenas lemos o valor já acumulado — NÃO somar Jun novamente.
    """
    return _obter_valor_peers(df, banco, periodo, coluna)


def _calcular_metrica_extra_curada_peers(metric: str, row: Mapping[str, Any]) -> Optional[float]:
    """Normaliza métricas curadas e recompõe ratios quando houver componentes."""
    row = row or {}
    valor = _coerce_numeric_value(row.get(metric))

    if metric == "Inadimplência":
        inad = _coerce_numeric_value(row.get("Inadimplência"))
        if inad is not None and not pd.isna(inad):
            return inad
        return _coerce_numeric_value(row.get("Inadimplência 4.966"))

    if metric == "Ativos Estágio 3 / Carteira de Crédito":
        recomputed = _calcular_ratio_peers(row.get("Ativos Estágio 3"), row.get("Carteira de Crédito Bruta"))
        return recomputed if recomputed is not None else valor

    if metric == "Inadimplência / Carteira de Crédito":
        inad = row.get("Inadimplência")
        if inad is None or pd.isna(inad):
            inad = row.get("Inadimplência 4.966")
        recomputed = _calcular_ratio_peers(inad, row.get("Carteira de Crédito Bruta"))
        return recomputed if recomputed is not None else valor

    if metric == "Inadimplência / Carteira Total":
        recomputed = _calcular_ratio_peers(row.get("Inadimplência 4.966"), row.get("Carteira Total 4.966"))
        return recomputed if recomputed is not None else valor

    if metric == "Ativos Problemáticos / Carteira Total":
        recomputed = _calcular_ratio_peers(row.get("Ativos Problemáticos 4.966"), row.get("Carteira Total 4.966"))
        return recomputed if recomputed is not None else valor

    if metric == "Custo de Crédito (%)":
        recomputed = _calcular_ratio_peers(
            row.get("Trace::Custo de Crédito::PDD Crédito Anualizada"),
            row.get("Carteira de Crédito Bruta"),
            abs_num=True,
        )
        return recomputed if recomputed is not None else (abs(valor) if valor is not None and not pd.isna(valor) else valor)

    if metric == "Custo de Crédito / Receita de Crédito (%)":
        receita = _coerce_numeric_value(row.get("Trace::Custo de Crédito::Receita de Crédito YTD"))
        # Receita nula ou negativa não é denominador válido: preserva o valor curado
        # (que já é N/D nesse caso) em vez de inventar uma razão sem interpretação.
        if receita is not None and not pd.isna(receita) and receita > 0:
            recomputed = _calcular_ratio_peers(
                row.get("Trace::Custo de Crédito::PDD Crédito YTD"),
                receita,
                abs_num=True,
            )
            if recomputed is not None:
                return recomputed
        return abs(valor) if valor is not None and not pd.isna(valor) else valor

    if metric in {"Perda Esperada / Carteira de Crédito Bruta", "Perda Esperada / Carteira de Crédito*"}:
        recomputed = _calcular_ratio_peers(
            row.get("Perda Esperada"),
            row.get("Carteira de Crédito Bruta"),
            abs_num=True,
        )
        return recomputed if recomputed is not None else (abs(valor) if valor is not None and not pd.isna(valor) else valor)

    if metric == "Perda Esperada / (Carteira C4 + C5)":
        recomputed = _calcular_ratio_peers(
            row.get("Perda Esperada"),
            row.get("Carteira de Créd. Class. C4+C5"),
            abs_num=True,
        )
        return recomputed if recomputed is not None else (abs(valor) if valor is not None and not pd.isna(valor) else valor)

    if metric == "PDD / Estágio 3":
        recomputed = _calcular_ratio_peers(row.get("PDD Total 4060"), row.get("Ativos Estágio 3"), abs_num=True)
        return recomputed if recomputed is not None else (abs(valor) if valor is not None and not pd.isna(valor) else valor)

    if metric == "Perda Esperada / Estágio 3":
        recomputed = _calcular_ratio_peers(row.get("Perda Esperada"), row.get("Ativos Estágio 3"), abs_num=True)
        return recomputed if recomputed is not None else (abs(valor) if valor is not None and not pd.isna(valor) else valor)

    if metric == "Perda Esperada / Est2+3":
        recomputed = _calcular_ratio_peers(
            row.get("Perda Esperada"),
            _somar_estagios_2_3_peers(row.get("Ativos Estágio 2"), row.get("Ativos Estágio 3")),
            abs_num=True,
        )
        return recomputed if recomputed is not None else (abs(valor) if valor is not None and not pd.isna(valor) else valor)

    return valor


def _preparar_metricas_extra_peers_from_slice(
    df_slice: Optional[pd.DataFrame],
    bancos: list[str],
    periodos: Sequence[str],
) -> dict:
    """Extrai métricas extras diretamente do slice já carregado do cache curado."""
    lookup = _critical_metric_lookup(df_slice)
    result = {metric: {} for metric in CRITICAL_EXTRA_METRICS}
    # Os traces entram como pseudo-métricas para que os tooltips de razão e a memória
    # de cálculo mostrem numerador e denominador reais em vez de "N/A".
    for coluna in PEERS_TRACE_COMPONENTS:
        result.setdefault(coluna, {})
    for banco in bancos:
        for periodo in periodos:
            row = lookup.get((banco, periodo), {})
            chave = (banco, periodo)
            for metric in CRITICAL_EXTRA_METRICS:
                result[metric][chave] = _calcular_metrica_extra_curada_peers(metric, row)
            for coluna in PEERS_TRACE_COMPONENTS:
                result[coluna][chave] = _coerce_numeric_value(row.get(coluna))
    return result


def _preparar_metricas_extra_peers_individual_from_slice(
    df_slice: Optional[pd.DataFrame],
    bancos: list[str],
    periodos: Sequence[str],
) -> dict:
    """Adapta métricas diretas da base individual ao layout Peers."""
    lookup = _critical_metric_lookup(df_slice)
    result = {metric: {} for metric in CRITICAL_EXTRA_METRICS}
    for banco in bancos:
        for periodo in periodos:
            row = lookup.get((banco, periodo), {})
            chave = (banco, periodo)
            carteira = _coerce_numeric_value(row.get("Carteira de Crédito"))
            if carteira is None or pd.isna(carteira):
                carteira = _coerce_numeric_value(row.get("Carteira de Crédito Classificada"))
            result["Carteira de Crédito Bruta"][chave] = carteira
            result["Carteira de Crédito*"][chave] = carteira
    return result


def _montar_tabela_peers(
    df: pd.DataFrame,
    bancos: list,
    periodos: list,
    caches_extras: Optional[dict] = None,
    perf: Optional[dict] = None,
    extra_values_precomputed: Optional[dict] = None,
    allow_capital_fallback: bool = True,
):
    """Monta estrutura da tabela peers com valores por banco/período."""
    valores = {}
    colunas_usadas = {}
    faltas = set()
    delta_flags = {}
    delta_context = {}
    tooltips = {}
    coluna_ativo = _resolver_coluna_peers(df, ["Ativo Total"])
    coluna_pl = _resolver_coluna_peers(df, ["Patrimônio Líquido"])
    if perf is None:
        perf = {}

    # FIX-2: evita reconstruções/lazy builds por célula.
    main_lookup = _build_peers_lookup(df)
    def _lk_main_get(banco: str, periodo: str, coluna: Optional[str]):
        if coluna is None or not main_lookup:
            return None
        row = main_lookup.get((banco, periodo))
        if row is None:
            return None
        return row.get(coluna)
    t_extra = time.perf_counter()
    if extra_values_precomputed is not None:
        extra_values = extra_values_precomputed
    else:
        extra_values = _preparar_metricas_extra_peers(
            bancos,
            periodos,
            (caches_extras or {}).get("ativo"),
            (caches_extras or {}).get("passivo"),
            (caches_extras or {}).get("carteira_pf"),
            (caches_extras or {}).get("carteira_pj"),
            (caches_extras or {}).get("carteira_instrumentos"),
            (caches_extras or {}).get("capital"),
            (caches_extras or {}).get("bloprudencial"),
        )
    _perf_peers_stage(perf, "c_joins_mapeamentos_metricas_extra", t_extra)

    # Fonte canônica de capital compartilhada com Rankings:
    # evita divergência de CET1/Basileia entre abas.
    # PERF: só consulta base canônica quando houver lacunas no recorte já calculado.
    precisa_capital_canonico = False
    for banco in bancos:
        for periodo in periodos:
            chave_cap = (banco, periodo)
            cet1_v = extra_values.get("Índice de Capital Principal (CET1)", {}).get(chave_cap)
            bas_v = extra_values.get("Índice de Basileia Total (%)", {}).get(chave_cap)
            if cet1_v is None or bas_v is None or pd.isna(cet1_v) or pd.isna(bas_v):
                precisa_capital_canonico = True
                break
        if precisa_capital_canonico:
            break

    if precisa_capital_canonico and allow_capital_fallback:
        t_capital_unificado = time.perf_counter()
        df_capital_idx = _construir_indices_capital_unificados(
            _cache_version_token("capital"),
            _alias_signature(),
        )
        _perf_peers_stage(perf, "c_capital_unificado_fallback", t_capital_unificado)
        if df_capital_idx is not None and not df_capital_idx.empty:
            df_capital_idx = df_capital_idx.copy()
            if "Instituição" in df_capital_idx.columns and "Período" in df_capital_idx.columns:
                df_capital_idx["inst_key"] = df_capital_idx["Instituição"].apply(normalizar_nome_instituicao)
                df_capital_idx["per_key"] = df_capital_idx["Período"].apply(normalizar_periodo_chave)
                capital_dict = (
                    df_capital_idx
                    .dropna(subset=["inst_key", "per_key"])
                    .set_index(["inst_key", "per_key"])
                    .to_dict("index")
                )
                for banco in bancos:
                    for periodo in periodos:
                        chave_saida = (banco, periodo)
                        chave_peers = (normalizar_nome_instituicao(banco), normalizar_periodo_chave(periodo))
                        row_cap = capital_dict.get(chave_peers) or {}
                        cet1_atual = extra_values["Índice de Capital Principal (CET1)"].get(chave_saida)
                        bas_atual = extra_values["Índice de Basileia Total (%)"].get(chave_saida)
                        if cet1_atual is None or pd.isna(cet1_atual):
                            extra_values["Índice de Capital Principal (CET1)"][chave_saida] = _coerce_numeric_value(
                                row_cap.get("Índice de Capital Principal (CET1)")
                            )
                        if bas_atual is None or pd.isna(bas_atual):
                            extra_values["Índice de Basileia Total (%)"][chave_saida] = _coerce_numeric_value(
                                row_cap.get("Índice de Basileia Total (%)")
                            )

    coluna_credito = _resolver_coluna_peers(df, ["Carteira de Crédito Bruta", "Carteira de Crédito"])

    t_calc = time.perf_counter()
    for section in PEERS_TABELA_LAYOUT:
        for row in section["rows"]:
            label = row["label"]
            candidatos = row.get("data_keys", [])
            coluna = _resolver_coluna_peers(df, candidatos) if candidatos else None
            if label == "Ativo Total / PL":
                coluna = None
            colunas_usadas[label] = coluna
            if coluna is None and row.get("todo"):
                faltas.add(label)

            for banco in bancos:
                for periodo in periodos:
                    chave = (label, banco, periodo)
                    valor = None
                    tip = ""
                    if label == "Perda Esperada / Est2+3" and label in extra_values:
                        valor = extra_values[label].get((banco, periodo))
                        valor_num = extra_values.get("Perda Esperada", {}).get((banco, periodo))
                        valor_den = _somar_estagios_2_3_peers(
                            extra_values.get("Ativos Estágio 2", {}).get((banco, periodo)),
                            extra_values.get("Ativos Estágio 3", {}).get((banco, periodo)),
                        )
                        tip = _tooltip_ratio_peers(label, valor_num, valor_den, valor)
                    elif label in extra_values and label in PEERS_RATIO_COMPONENTS:
                        valor = extra_values[label].get((banco, periodo))
                        num_key, den_key = PEERS_RATIO_COMPONENTS[label]
                        valor_num = extra_values.get(num_key, {}).get((banco, periodo))
                        valor_den = extra_values.get(den_key, {}).get((banco, periodo))
                        tip = _tooltip_ratio_peers(label, valor_num, valor_den, valor)
                    elif label in extra_values:
                        valor = extra_values[label].get((banco, periodo))
                        if label in ("Índice de Capital Principal (CET1)", "Índice de Basileia Total (%)"):
                            if valor is not None and not pd.isna(valor):
                                tip = f"{label}: {_formatar_percentual(float(valor), decimais=2)}"
                            else:
                                tip = f"{label}: N/A"
                        else:
                            tip = f"{label}: {_fmt_tooltip_mm(valor)}" if valor is not None else ""
                    elif label == "Ativo Total / PL":
                        valor_ativo = _lk_main_get(banco, periodo, coluna_ativo)
                        valor_pl = _lk_main_get(banco, periodo, coluna_pl)
                        valor = _calcular_ratio_peers(valor_ativo, valor_pl)
                        tip = _tooltip_ratio_peers(label, valor_ativo, valor_pl, valor)
                    elif label == "Carteira de Crédito* / PL":
                        valor_credito = extra_values.get("Carteira de Crédito Bruta", {}).get((banco, periodo))
                        if valor_credito is None or pd.isna(valor_credito):
                            valor_credito = _lk_main_get(banco, periodo, coluna_credito)
                        valor_pl_v = _lk_main_get(banco, periodo, coluna_pl)
                        valor = _calcular_ratio_peers(valor_credito, valor_pl_v)
                        tip = _tooltip_ratio_peers(label, valor_credito, valor_pl_v, valor)
                    elif coluna:
                        if label == "Lucro Líquido Acumulado":
                            valor = _ajustar_lucro_acumulado_peers(df, banco, periodo, coluna)
                            tip = _tooltip_ll_peers(df, banco, periodo, coluna, valor)
                        else:
                            valor = _lk_main_get(banco, periodo, coluna)
                            if coluna and "(%)" in coluna and valor is not None and not pd.isna(valor):
                                try:
                                    tip = f"{label}: {_formatar_percentual(float(valor), decimais=2)}"
                                except Exception:
                                    tip = ""
                            else:
                                tip = f"{coluna}: {_fmt_tooltip_mm(valor)}" if valor is not None else ""
                    valores[chave] = valor
                    tooltips[chave] = tip

                    delta_flag = None
                    periodo_base = _periodo_ano_anterior(periodo)
                    if periodo_base and label in extra_values:
                        valor_base = extra_values[label].get((banco, periodo_base))
                    elif periodo_base and coluna:
                        if label == "Lucro Líquido Acumulado":
                            valor_base = _ajustar_lucro_acumulado_peers(df, banco, periodo_base, coluna)
                        else:
                            valor_base = _lk_main_get(banco, periodo_base, coluna)
                    elif periodo_base and label == "Ativo Total / PL":
                        valor_ativo_base = _lk_main_get(banco, periodo_base, coluna_ativo)
                        valor_pl_base = _lk_main_get(banco, periodo_base, coluna_pl)
                        valor_base = _calcular_ratio_peers(valor_ativo_base, valor_pl_base)
                    elif periodo_base and label == "Carteira de Crédito* / PL":
                        valor_credito_b = extra_values.get("Carteira de Crédito Bruta", {}).get((banco, periodo_base))
                        if valor_credito_b is None or pd.isna(valor_credito_b):
                            valor_credito_b = _lk_main_get(banco, periodo_base, coluna_credito)
                        valor_pl_b = _lk_main_get(banco, periodo_base, coluna_pl)
                        valor_base = _calcular_ratio_peers(valor_credito_b, valor_pl_b)
                    else:
                        valor_base = None
                    if valor_base is not None and valor is not None and not pd.isna(valor) and not pd.isna(valor_base):
                        delta = valor - valor_base
                        if delta > 0:
                            delta_flag = "up"
                        elif delta < 0:
                            delta_flag = "down"
                        if delta_flag in ("up", "down"):
                            valor_atual_fmt = _formatar_valor_peers(valor, row["format_key"], coluna_origem=coluna)
                            valor_base_fmt = _formatar_valor_peers(valor_base, row["format_key"], coluna_origem=coluna)
                            delta_context[chave] = (
                                f"Comparação Δ: {periodo_para_exibicao(periodo)} vs {periodo_para_exibicao(periodo_base)}"
                                f"\nAtual: {valor_atual_fmt}"
                                f"\nBase: {valor_base_fmt}"
                            )
                    delta_flags[chave] = delta_flag

    _perf_peers_stage(perf, "d_calculo_metricas_colunas_derivadas", t_calc)
    return valores, colunas_usadas, faltas, delta_flags, delta_context, tooltips


def _memoria_fmt_monetario(valor) -> str:
    if valor is None or pd.isna(valor):
        return "N/D"
    return _formatar_monetario_br_inteligente(valor, decimais=2, usar_sufixo_mm_maiusculo=True)


def _memoria_fmt_resultado(metrica: str, valor) -> str:
    if valor is None or pd.isna(valor):
        return "N/D"
    format_map = {
        "Carteira de Crédito": "Carteira de Crédito Bruta",
        "Patrimônio Líquido (PL)": "Patrimônio Líquido",
        "Lucro Líquido Acum. YTD": "Lucro Líquido Acumulado YTD",
        "ROE Acumulado YTD (%)": "ROE Ac. Anualizado (%)",
        "ROE trim. anualizado": "ROE trimestral anualizado (%)",
        "ROE Ac. Anualizado": "ROE Ac. Anualizado (%)",
        "Crédito / Captações": "Carteira de Crédito/Core Funding (%)",
        "Ativo Total / PL": "Ativo/PL",
        "Carteira de Crédito* / PL": "Carteira de Crédito Bruta / PL",
        "Perda Esperada / Carteira de Crédito*": "Perda Esperada / Carteira de Crédito Bruta",
        "Perda Esperada / Carteira": "Perda Esperada / Carteira de Crédito Bruta",
        "Índice de Capital Principal (CET1)": "Índice de Capital Principal",
        "Índice de Basileia": "Índice de Basileia",
        "Índice de Basileia Total (%)": "Índice de Basileia",
        "CET1": "Índice de Capital Principal",
        "Desp. Anualizada Captação / Volume Captação": "Desp Captação / Captação",
        "Desp. Anualizada Captações / Volume Captações": "Desp Captação / Captação",
    }
    return _formatar_valor_peers(valor, format_map.get(metrica, metrica))


def _memoria_fmt_fator(valor) -> str:
    if valor is None or pd.isna(valor):
        return "N/D"
    return f"{float(valor):.2f}x".replace(".", ",")


def _append_memoria_linha(
    rows: list[dict],
    *,
    periodo: str,
    etapa: str,
    fonte: str,
    campo: str,
    filtro: str,
    transformacao: str,
    valor_fmt: str,
    ordem: int,
):
    rows.append(
        {
            "Período": periodo_para_exibicao(periodo),
            "Etapa": etapa,
            "Fonte": fonte,
            "Campo/Conta": campo,
            "Filtro": filtro,
            "Transformação": transformacao,
            "Valor": valor_fmt,
            "Ordem": ordem,
        }
    )


def _snapshot_metric_to_curated_column(metrica: str) -> str:
    mapping = {
        "Carteira de Crédito": "Carteira de Crédito Bruta",
        "Patrimônio Líquido (PL)": "Patrimônio Líquido",
        "Lucro Líquido Acum. YTD": "Lucro Líquido Acumulado YTD",
        "ROE Acumulado YTD (%)": "ROE Ac. Anualizado (%)",
        "ROE trim. anualizado": "ROE trimestral anualizado (%)",
        "ROE Ac. Anualizado": "ROE Ac. Anualizado (%)",
        "Perda Esperada / Carteira": "Perda Esperada / Carteira de Crédito*",
        "Índice de Basileia": "Índice de Basileia Total (%)",
        "CET1": "Índice de Capital Principal (CET1)",
        "Desp. Anualizada Captação / Volume Captação": "Desp Captação / Captação",
        "Desp. Anualizada Captações / Volume Captações": "Desp Captação / Captação",
    }
    return mapping.get(metrica, metrica)


def _build_memoria_calculo_curado_metrica(
    df_curado: Optional[pd.DataFrame],
    banco: str,
    periodos: list[str],
    metrica: str,
) -> pd.DataFrame:
    if df_curado is None or df_curado.empty:
        return pd.DataFrame()

    lookup = _critical_metric_lookup(df_curado)
    metric_column = _snapshot_metric_to_curated_column(metrica)
    rows: list[dict] = []

    def _row(periodo: str) -> dict:
        return lookup.get((banco, periodo), {}) or {}

    for periodo in periodos:
        row = _row(periodo)
        if not row:
            continue
        filtro = f"Instituição = {banco}; Período = {periodo_para_exibicao(periodo)}"
        ordem = 1
        resultado = row.get(metric_column)

        def add(etapa: str, fonte: str, campo: str, transformacao: str, valor_fmt: str):
            nonlocal ordem
            _append_memoria_linha(
                rows,
                periodo=periodo,
                etapa=etapa,
                fonte=fonte,
                campo=campo,
                filtro=filtro,
                transformacao=transformacao,
                valor_fmt=valor_fmt,
                ordem=ordem,
            )
            ordem += 1

        if metrica in {"Ativo Total", "Patrimônio Líquido (PL)", "Patrimônio Líquido", "Lucro Líquido Acumulado", "Lucro Líquido Acum. YTD", "Lucro Líquido Trimestral"}:
            source_map = {
                "Ativo Total": ("BCB IFData Rel. 1", "Ativo Total"),
                "Patrimônio Líquido (PL)": ("BCB IFData Rel. 1", "Patrimônio Líquido"),
                "Patrimônio Líquido": ("BCB IFData Rel. 1", "Patrimônio Líquido"),
                "Lucro Líquido Acumulado": ("BCB IFData Rel. 1", "Lucro Líquido Acumulado YTD"),
                "Lucro Líquido Acum. YTD": ("BCB IFData Rel. 1", "Lucro Líquido Acumulado YTD"),
                "Lucro Líquido Trimestral": ("BCB IFData Rel. 1", "Lucro Líquido Trimestral"),
            }
            fonte, campo = source_map[metrica]
            add("Fonte canônica", fonte, campo, "Valor publicado/normalizado no cache curado", _memoria_fmt_monetario(resultado))
            add("Resultado renderizado", "Snapshot/Peers", metric_column, "Sem transformação adicional", _memoria_fmt_resultado(metrica, resultado))
            continue

        if metrica == "Ativos Líquidos":
            comps = [
                ("Trace::Ativos Líquidos::Disponibilidades (a)", "Disponibilidades (a)"),
                ("Trace::Ativos Líquidos::Aplicações Interfinanceiras de Liquidez (b)", "Aplicações Interfinanceiras de Liquidez (b)"),
                ("Trace::Ativos Líquidos::Títulos e Valores Mobiliários (c)", "Títulos e Valores Mobiliários (c)"),
            ]
            for col, label in comps:
                add("Componente", "BCB IFData Rel. 2", label, "Soma simples", _memoria_fmt_monetario(row.get(col)))
            add("Resultado renderizado", "Snapshot/Peers", "Ativos Líquidos", "Disponibilidades + AIL + TVM", _memoria_fmt_resultado(metrica, resultado))
            continue

        if metrica in {"Carteira de Crédito*", "Carteira de Crédito"}:
            carteira_status = str(row.get("Trace::Carteira::Status") or "").strip()
            carteira_field = str(row.get("Trace::Carteira::Campo Selecionado") or "").strip()
            if carteira_status == "fallback_net_components":
                comps = [
                    ("Trace::Carteira::Operações de Crédito (e)", "Operações de Crédito (e)"),
                    ("Trace::Carteira::Operações de Arrendamento Financeiro (f)", "Operações de Arrendamento Financeiro (f)"),
                    ("Trace::Carteira::Outras Operações com Características de Concessão de Crédito (g)", "Outras Operações com Características de Concessão de Crédito (g)"),
                    ("Trace::Carteira::Valores a Receber de Transações de Pagamentos - Usuários Finais (Pós-pago) (h)", "Valores a Receber de Transações de Pagamentos - Usuários Finais (Pós-pago) (h)"),
                ]
                formula = carteira_field or "Fallback para componentes líquidos e+f+g+h"
            elif carteira_status == "official_vcb_components":
                comps = [
                    ("Trace::Carteira::Valor Contábil Bruto (e1)", "Valor Contábil Bruto (e1)"),
                    ("Trace::Carteira::Valor Contábil Bruto (f1)", "Valor Contábil Bruto (f1)"),
                    ("Trace::Carteira::Valor Contábil Bruto (g1)", "Valor Contábil Bruto (g1)"),
                    ("Trace::Carteira::Valor Contábil Bruto (h1)", "Valor Contábil Bruto (h1)"),
                ]
                formula = carteira_field or "e1 + f1 + g1 + h1"
            else:
                comps = [
                    ("Trace::Carteira::Operações de Crédito (d1)", "Operações de Crédito (d1)"),
                    ("Trace::Carteira::Arrendamento Mercantil a Receber (e1)", "Arrendamento Mercantil a Receber (e1)"),
                    ("Trace::Carteira::Outros Créditos - Líquido de Provisão (f)", "Outros Créditos - Líquido de Provisão (f)"),
                ]
                formula = carteira_field or "d1 + e1 + f"
            for col, label in comps:
                add("Componente", "BCB IFData Rel. 2", label, "Soma simples", _memoria_fmt_monetario(row.get(col)))
            if carteira_status == "missing_required_component":
                add("Diagnóstico", "BCB IFData Rel. 2", "Disponibilidade da carteira", "Um ou mais componentes obrigatórios da carteira bruta ficaram ausentes no período; o valor permanece indisponível.", "N/D")
            elif carteira_status == "fallback_net_components":
                add("Regra aplicada", "Cache curado", "Fallback analítico", "Sem componentes brutos completos para a regra canônica do período; a base caiu explicitamente para os componentes líquidos e+f+g+h.", _memoria_fmt_monetario(resultado))
            add("Resultado renderizado", "Snapshot/Peers", metric_column, formula, _memoria_fmt_resultado(metrica, resultado))
            continue

        if metrica == "Perda Esperada":
            comps = [
                ("Trace::Perda Esperada::Perda Esperada (e2)", "Perda Esperada (e2)"),
                ("Trace::Perda Esperada::Hedge de Valor Justo (e3)", "Hedge de Valor Justo (e3)"),
                ("Trace::Perda Esperada::Ajuste a Valor Justo (e4)", "Ajuste a Valor Justo (e4)"),
                ("Trace::Perda Esperada::Perda Esperada (f2)", "Perda Esperada (f2)"),
                ("Trace::Perda Esperada::Hedge de Valor Justo (f3)", "Hedge de Valor Justo (f3)"),
                ("Trace::Perda Esperada::Perda Esperada (g2)", "Perda Esperada (g2)"),
                ("Trace::Perda Esperada::Hedge de Valor Justo (g3)", "Hedge de Valor Justo (g3)"),
                ("Trace::Perda Esperada::Ajuste a Valor Justo (g4)", "Ajuste a Valor Justo (g4)"),
                ("Trace::Perda Esperada::Perda Esperada (h2)", "Perda Esperada (h2)"),
            ]
            for col, label in comps:
                add("Componente", "BCB IFData Rel. 2", label, "Soma simples", _memoria_fmt_monetario(row.get(col)))
            add("Resultado renderizado", "Snapshot/Peers", "Perda Esperada", "Soma dos componentes e/f/g/h", _memoria_fmt_resultado(metrica, resultado))
            continue

        if metrica == "Depósitos Totais":
            deposito_status = str(row.get("Trace::Depósitos Totais::Status") or "").strip()
            deposito_campo = str(row.get("Trace::Depósitos Totais::Campo Selecionado") or "").strip()
            deposito_agregado = row.get("Trace::Depósitos Totais::Agregado Oficial")
            deposito_soma = row.get("Trace::Depósitos Totais::Soma Subtipos")
            deposito_conflito = row.get("Trace::Depósitos Totais::Conflito vs Soma (%)")
            if deposito_status == "official_aggregate" and deposito_agregado is not None and not pd.isna(deposito_agregado):
                campo_label = deposito_campo or "Linha agregada oficial"
                add("Fonte canônica", "BCB IFData Rel. 3", campo_label, "Linha agregada oficial publicada e selecionada por linha", _memoria_fmt_monetario(deposito_agregado))
                if deposito_soma is not None and not pd.isna(deposito_soma):
                    conflito_fmt = "N/D"
                    if deposito_conflito is not None and not pd.isna(deposito_conflito):
                        conflito_fmt = _formatar_percentual(float(deposito_conflito), decimais=2)
                    add("Checagem analítica", "BCB IFData Rel. 3", "Soma dos subtipos (a1..a6)", f"Comparação de consistência com a linha agregada oficial | divergência = {conflito_fmt}", _memoria_fmt_monetario(deposito_soma))
            else:
                comps = [
                    ("Trace::Depósitos Totais::Depósitos à Vista (a1)", "Depósitos à Vista (a1)"),
                    ("Trace::Depósitos Totais::Depósitos de Poupança (a2)", "Depósitos de Poupança (a2)"),
                    ("Trace::Depósitos Totais::Depósitos Interfinanceiros (a3)", "Depósitos Interfinanceiros (a3)"),
                    ("Trace::Depósitos Totais::Depósitos a Prazo (a4)", "Depósitos a Prazo (a4)"),
                    ("Trace::Depósitos Totais::Outros Depósitos (a5)", "Outros Depósitos (a5)"),
                    ("Trace::Depósitos Totais::Depósitos Outros (a6)", "Depósitos Outros (a6)"),
                ]
                for col, label in comps:
                    add("Componente", "BCB IFData Rel. 3", label, "Soma simples", _memoria_fmt_monetario(row.get(col)))
                if deposito_status == "fallback_components":
                    add("Regra aplicada", "Cache curado", "Fallback analítico", "Sem agregado oficial preenchido na linha; soma dos subtipos a1..a6", _memoria_fmt_monetario(deposito_soma))
            add("Resultado renderizado", "Snapshot/Peers", "Depósitos Totais", "Agregado oficial por linha quando disponível; fallback para soma a1..a6 apenas sem agregado oficial", _memoria_fmt_resultado(metrica, resultado))
            continue

        if metrica == "Core Funding*":
            core_status = str(row.get("Trace::Core Funding::Status") or "").strip()
            add("Componente", "BCB IFData Rel. 3", "Captações (e)", "Base principal de funding", _memoria_fmt_monetario(row.get("Trace::Core Funding::Captações (e)")))
            if _periodo_ano_int(periodo) and _periodo_ano_int(periodo) >= 2025:
                add("Componente", "BCB IFData Rel. 3", "Instrumentos de Dívida Elegíveis a Capital (h)", "Complemento pós-2025", _memoria_fmt_monetario(row.get("Trace::Core Funding::Instrumentos de Dívida Elegíveis a Capital (h)")))
            if core_status == "missing_required_component":
                add("Diagnóstico", "BCB IFData Rel. 3", "Disponibilidade do funding", "Em 2025+, o Core Funding exige Captações (e) e Instrumentos (h); como um dos componentes faltou, o valor foi mantido como N/D.", "N/D")
            elif core_status == "missing":
                add("Diagnóstico", "BCB IFData Rel. 3", "Disponibilidade do funding", "Sem insumo suficiente de Captações (e) para calcular o Core Funding do período.", "N/D")
            add("Resultado renderizado", "Snapshot/Peers", "Core Funding*", "Até 2024 usa Captações (e); em 2025+ só soma (e)+(h) quando os dois componentes estiverem disponíveis.", _memoria_fmt_resultado(metrica, resultado))
            continue

        if metrica in {"Ativos Estágio 2", "Ativos Estágio 3"}:
            conta = "3312000001" if metrica == "Ativos Estágio 2" else "3313000000"
            blop_status = str(row.get("Trace::Bloprudencial::Status") or "").strip()
            if (resultado is None or pd.isna(resultado)) and blop_status:
                diagnosticos = {
                    "source_structurally_unavailable": "Cadoc 4060/estágios não publicado na fonte mensal para este período.",
                    "institution_match_missing": "Cadoc 4060 existe no período, mas não houve correspondência prudencial confiável para a instituição.",
                }
                add("Diagnóstico", "Cadoc 4060", "Disponibilidade prudencial", diagnosticos.get(blop_status, blop_status), "N/D")
            add("Fonte canônica", "Cadoc 4060", f"Conta {conta}", "Soma de saldo no período", _memoria_fmt_monetario(resultado))
            add("Resultado renderizado", "Snapshot/Peers", metric_column, "Sem transformação adicional", _memoria_fmt_resultado(metrica, resultado))
            continue

        if metrica == "Perda Esperada / Est2+3":
            valor_est2 = row.get("Ativos Estágio 2")
            valor_est3 = row.get("Ativos Estágio 3")
            denominador = _somar_estagios_2_3_peers(valor_est2, valor_est3)
            ratio_result = _calcular_ratio_peers(row.get("Perda Esperada"), denominador, abs_num=True)
            qualidade_status = str(row.get("Trace::Qualidade Carteira::Status") or "").strip()
            if (resultado is None or pd.isna(resultado)) and qualidade_status:
                diagnosticos = {
                    "source_structurally_unavailable": "Ativos de estágio não publicados na fonte mensal para este período.",
                    "institution_match_missing": "Ativos de estágio não foram conciliados para a instituição neste período.",
                    "loss_source_unavailable": "Perda Esperada indisponível no IFData Rel. 2 para o período.",
                    "denominator_unavailable": "Denominador indisponível para a razão no período.",
                }
                add("Diagnóstico", "Cache curado", "Disponibilidade da métrica", diagnosticos.get(qualidade_status, qualidade_status), "N/D")
            add("Numerador", "Cache curado", "Perda Esperada", "Valor renderizado canônico", _memoria_fmt_monetario(row.get("Perda Esperada")))
            add("Denominador", "Cadoc 4060", "Ativos Estágio 2 — conta 3312000001", "Componente do denominador", _memoria_fmt_monetario(valor_est2))
            add("Denominador", "Cadoc 4060", "Ativos Estágio 3 — conta 3313000000", "Componente do denominador", _memoria_fmt_monetario(valor_est3))
            add("Denominador", "Cache curado", "Ativos Estágio 2 + Ativos Estágio 3", "Soma dos componentes do denominador", _memoria_fmt_monetario(denominador))
            add("Resultado renderizado", "Snapshot/Peers", metrica, "|Perda Esperada| ÷ (Estágio 2 + Estágio 3)", _memoria_fmt_resultado(metrica, ratio_result if ratio_result is not None else resultado))
            continue

        if metrica in {
            "Ativos Estágio 3 / Carteira de Crédito",
            "Inadimplência / Carteira de Crédito",
            "Inadimplência / Carteira Total",
            "Ativos Problemáticos / Carteira Total",
            "Custo de Crédito (%)",
            "Custo de Crédito / Receita de Crédito (%)",
            "Perda Esperada / Estágio 3",
            "Perda Esperada / Carteira de Crédito*",
            "Perda Esperada / Carteira",
            "Ativo Total / PL",
            "Carteira de Crédito* / PL",
            "Crédito / Captações",
        }:
            ratio_map = {
                "Ativos Estágio 3 / Carteira de Crédito": ("Ativos Estágio 3", "Carteira de Crédito Bruta", "Ativos Estágio 3 ÷ Carteira de Crédito Bruta"),
                "Inadimplência / Carteira Total": ("Inadimplência 4.966", "Carteira Total 4.966", "Inadimplência ÷ Carteira Total (IFData Rel. 16)"),
                "Ativos Problemáticos / Carteira Total": ("Ativos Problemáticos 4.966", "Carteira Total 4.966", "Ativos problemáticos ÷ Total Geral (IFData Rel. 16)"),
                "Custo de Crédito (%)": ("Trace::Custo de Crédito::PDD Crédito Anualizada", "Carteira de Crédito Bruta", "|PDD de crédito (f3) YTD anualizada| ÷ Carteira de Crédito*"),
                "Custo de Crédito / Receita de Crédito (%)": ("Trace::Custo de Crédito::PDD Crédito YTD", "Trace::Custo de Crédito::Receita de Crédito YTD", "|PDD de crédito (f3) YTD| ÷ Rendas de Op. de Crédito (c) YTD"),
                "Inadimplência / Carteira de Crédito": ("Inadimplência", "Carteira de Crédito Bruta", "Inadimplência ÷ Carteira de Crédito Bruta"),
                "Perda Esperada / Estágio 3": ("Perda Esperada", "Ativos Estágio 3", "|Perda Esperada| ÷ Estágio 3"),
                "Perda Esperada / Carteira de Crédito*": ("Perda Esperada", "Carteira de Crédito*", "|Perda Esperada| ÷ Carteira de Crédito*"),
                "Perda Esperada / Carteira": ("Perda Esperada", "Carteira de Crédito Bruta", "|Perda Esperada| ÷ Carteira de Crédito Bruta"),
                "Ativo Total / PL": ("Ativo Total", "Patrimônio Líquido", "Ativo Total ÷ Patrimônio Líquido"),
                "Carteira de Crédito* / PL": ("Carteira de Crédito*", "Patrimônio Líquido", "Carteira de Crédito* ÷ Patrimônio Líquido"),
                "Crédito / Captações": ("Carteira de Crédito Bruta", "Core Funding*", "Carteira de Crédito Bruta ÷ Core Funding*"),
            }
            num_col, den_col, formula = ratio_map[metrica]
            ratio_result = _calcular_ratio_peers(
                row.get(num_col),
                row.get(den_col),
                abs_num=metrica in PEERS_ALLOWANCE_RATIO_METRICS,
            )
            if metrica.startswith("Perda Esperada /"):
                qualidade_status = str(row.get("Trace::Qualidade Carteira::Status") or "").strip()
                if (resultado is None or pd.isna(resultado)) and qualidade_status:
                    diagnosticos = {
                        "source_structurally_unavailable": "Cadoc 4060/estágios não publicado na fonte mensal para este período.",
                        "institution_match_missing": "Não houve correspondência prudencial confiável para a instituição neste período.",
                        "loss_source_unavailable": "Perda Esperada indisponível no IFData Rel. 2 para o período.",
                        "denominator_unavailable": "Denominador indisponível para a razão no período.",
                    }
                    add("Diagnóstico", "Cache curado", "Disponibilidade da métrica", diagnosticos.get(qualidade_status, qualidade_status), "N/D")
            add("Numerador", "Cache curado", num_col, "Valor renderizado canônico", _memoria_fmt_monetario(row.get(num_col)))
            add("Denominador", "Cache curado", den_col, "Valor renderizado canônico", _memoria_fmt_monetario(row.get(den_col)))
            add("Resultado renderizado", "Snapshot/Peers", metrica, formula, _memoria_fmt_resultado(metrica, ratio_result if ratio_result is not None else resultado))
            continue

        if metrica in {"Índice de Capital Principal (CET1)", "CET1"}:
            cp = row.get("Trace::Capital::Capital Principal")
            rwa = row.get("Trace::Capital::RWA Total")
            if cp is not None and not pd.isna(cp) and rwa is not None and not pd.isna(rwa):
                add("Numerador", "BCB IFData Rel. 5", "Capital Principal", "Valor publicado", _memoria_fmt_monetario(cp))
                add("Denominador", "BCB IFData Rel. 5", "RWA Total", "Valor publicado", _memoria_fmt_monetario(rwa))
                add("Resultado renderizado", "Snapshot/Peers", "Índice de Capital Principal (CET1)", "Capital Principal ÷ RWA Total", _memoria_fmt_resultado(metrica, resultado))
            else:
                add("Fonte canônica", "BCB IFData Rel. 5", "Índice de Capital Principal publicado", "Uso do índice publicado quando componentes faltam", _memoria_fmt_resultado(metrica, row.get("Trace::Capital::Índice CET1 Publicado")))
                add("Resultado renderizado", "Snapshot/Peers", "Índice de Capital Principal (CET1)", "Sem transformação adicional", _memoria_fmt_resultado(metrica, resultado))
            continue

        if metrica in {"Índice de Basileia Total (%)", "Índice de Basileia"}:
            cp = row.get("Trace::Capital::Capital Principal")
            cc = row.get("Trace::Capital::Capital Complementar")
            n2 = row.get("Trace::Capital::Capital Nível II")
            rwa = row.get("Trace::Capital::RWA Total")
            if all(v is not None and not pd.isna(v) for v in [cp, cc, n2, rwa]):
                add("Componente", "BCB IFData Rel. 5", "Capital Principal", "Soma para PR", _memoria_fmt_monetario(cp))
                add("Componente", "BCB IFData Rel. 5", "Capital Complementar", "Soma para PR", _memoria_fmt_monetario(cc))
                add("Componente", "BCB IFData Rel. 5", "Capital Nível II", "Soma para PR", _memoria_fmt_monetario(n2))
                add("Denominador", "BCB IFData Rel. 5", "RWA Total", "Valor publicado", _memoria_fmt_monetario(rwa))
                add("Resultado renderizado", "Snapshot/Peers", "Índice de Basileia Total (%)", "(CP + CC + N2) ÷ RWA Total", _memoria_fmt_resultado(metrica, resultado))
            else:
                add("Fonte canônica", "BCB IFData Rel. 5", "Índice de Basileia publicado", "Uso do índice publicado quando componentes faltam", _memoria_fmt_resultado(metrica, row.get("Trace::Capital::Índice Basileia Publicado")))
                add("Resultado renderizado", "Snapshot/Peers", "Índice de Basileia Total (%)", "Sem transformação adicional", _memoria_fmt_resultado(metrica, resultado))
            continue

        if metrica in {"ROE Acumulado YTD (%)", "ROE Ac. Anualizado", "ROE trim. anualizado"}:
            is_trim = metrica == "ROE trim. anualizado"
            ll_col = "Lucro Líquido Trimestral" if is_trim else "Lucro Líquido Acumulado YTD"
            ll_val = row.get(ll_col)
            fator = 4.0 if is_trim else row.get("Trace::Fator Anualização")
            pl_atual = row.get("Patrimônio Líquido")
            pl_dez = row.get("Trace::PL Dez Ano Anterior")
            pl_medio = None
            if pl_atual is not None and pl_dez is not None and not pd.isna(pl_atual) and not pd.isna(pl_dez):
                pl_medio = (float(pl_atual) + float(pl_dez)) / 2.0
            add("Numerador", "BCB IFData Rel. 1", ll_col, "Lucro base do período", _memoria_fmt_monetario(ll_val))
            add("Fator", "Regra do app", "Fator de anualização", "4x para ROE trimestral; 12/meses para ROE acumulado", _memoria_fmt_fator(fator))
            add("Componente", "BCB IFData Rel. 1", "Patrimônio Líquido atual", "Valor publicado", _memoria_fmt_monetario(pl_atual))
            add("Componente", "BCB IFData Rel. 1", "PL Dez ano anterior", "Valor publicado em Dez do ano anterior", _memoria_fmt_monetario(pl_dez))
            add("Denominador", "Cache curado", "PL Médio", "(PL atual + PL Dez anterior) ÷ 2", _memoria_fmt_monetario(pl_medio))
            formula = "(LL trimestral × 4) ÷ PL médio" if is_trim else "(LL YTD × fator) ÷ PL médio"
            add("Resultado renderizado", "Snapshot/Peers", metric_column, formula, _memoria_fmt_resultado(metrica, resultado))
            continue

        if metrica in {"Desp Captação / Captação", "Desp. Anualizada Captação / Volume Captação", "Desp. Anualizada Captações / Volume Captações"}:
            add("Numerador", "BCB IFData Rel. 4", "Despesa de Captação YTD", "DRE acumulada para YTD", _memoria_fmt_monetario(row.get("Trace::Desp Captação::Despesa YTD")))
            add("Fator", "Regra do app", "Fator de anualização", "12/meses do período", _memoria_fmt_fator(row.get("Trace::Fator Anualização")))
            add("Componente", "Cache derivado curado", "Despesa de Captação anualizada", "Despesa YTD × fator", _memoria_fmt_monetario(row.get("Trace::Desp Captação::Despesa Anualizada")))
            add("Denominador", "BCB IFData Rel. 1", "Captações média YTD", "Média simples das captações no ano", _memoria_fmt_monetario(row.get("Trace::Desp Captação::Captações Média YTD")))
            add("Resultado renderizado", "Snapshot/Peers", "Desp Captação / Captação", "Despesa anualizada ÷ Captações média YTD", _memoria_fmt_resultado(metrica, resultado))
            continue

        add("Resultado renderizado", "Snapshot/Peers", metric_column, "Valor final do cache curado", _memoria_fmt_resultado(metrica, resultado))

    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows).drop(columns=["Ordem"])


def _build_peers_export_status_rows(
    *,
    df_base: pd.DataFrame,
    bancos: list[str],
    periodos: list[str],
    valores: dict,
    colunas_usadas: dict,
) -> list[dict]:
    if df_base is None or df_base.empty:
        return []

    lookup = _critical_metric_lookup(df_base)
    rows: list[dict] = []

    for section in PEERS_TABELA_LAYOUT:
        for metric_row in section["rows"]:
            metric_label = str(metric_row["label"])
            format_key = str(metric_row["format_key"])
            metric_column = _snapshot_metric_to_curated_column(metric_label)
            for banco in bancos:
                for periodo in periodos:
                    key = (metric_label, banco, periodo)
                    valor = valores.get(key)
                    base_row = lookup.get((banco, periodo), {}) or {}
                    status = "curated_value" if valor is not None and not pd.isna(valor) else "missing"
                    source = str(colunas_usadas.get(metric_label) or metric_column or metric_label)
                    note = ""

                    if metric_label == "Depósitos Totais":
                        deposit_status = str(base_row.get("Trace::Depósitos Totais::Status") or "").strip()
                        deposit_field = str(base_row.get("Trace::Depósitos Totais::Campo Selecionado") or "").strip()
                        if deposit_status:
                            status = deposit_status
                        if deposit_status == "official_aggregate":
                            source = deposit_field or "Linha agregada oficial"
                            note = "Valor vindo da linha agregada oficial selecionada por instituição/período."
                        elif deposit_status == "fallback_components":
                            source = "Soma dos subtipos a1..a6"
                            note = "Sem agregado oficial preenchido na linha; valor calculado pela soma dos subtipos de depósitos."
                        elif deposit_status == "missing":
                            source = deposit_field or "Depósitos Totais"
                            note = "Sem agregado oficial preenchido e sem componentes suficientes para fallback."

                    elif metric_label == "Carteira de Crédito*":
                        carteira_status = str(base_row.get("Trace::Carteira::Status") or "").strip()
                        carteira_field = str(base_row.get("Trace::Carteira::Campo Selecionado") or "").strip()
                        if carteira_status:
                            status = carteira_status
                        if carteira_status in {"official_legacy_components", "official_vcb_components"}:
                            source = carteira_field or "Carteira de Crédito Bruta"
                            note = "Valor reconstruído pela regra canônica do período a partir do Relatório de Ativo."
                        elif carteira_status == "fallback_net_components":
                            source = carteira_field or "Fallback líquido e+f+g+h"
                            note = "Sem componentes brutos completos para a regra canônica do período; valor caiu explicitamente para a soma líquida e+f+g+h."
                        elif carteira_status == "missing_required_component":
                            source = carteira_field or "Carteira de Crédito Bruta"
                            note = "Um ou mais componentes obrigatórios da carteira bruta ficaram ausentes no período."

                    elif metric_label == "Core Funding*":
                        core_status = str(base_row.get("Trace::Core Funding::Status") or "").strip()
                        core_field = str(base_row.get("Trace::Core Funding::Campo Selecionado") or "").strip()
                        if core_status:
                            status = core_status
                        if core_status == "official_captacoes":
                            source = core_field or "Captações (e)"
                            note = "Até 2024, o indicador usa apenas Captações (e)."
                        elif core_status == "official_components":
                            source = core_field or "Captações (e) + Instrumentos de Dívida Elegíveis a Capital (h)"
                            note = "Em 2025+, o indicador foi calculado com os dois componentes requeridos."
                        elif core_status == "missing_required_component":
                            source = core_field or "Captações (e) + Instrumentos de Dívida Elegíveis a Capital (h)"
                            note = "Em 2025+, ausência de um dos componentes requeridos manteve o indicador indisponível."
                        elif core_status == "missing":
                            source = core_field or "Captações (e)"
                            note = "Sem insumo suficiente no Relatório de Passivo para o período."

                    elif metric_label in {"Ativos Estágio 2", "Ativos Estágio 3"}:
                        blop_status = str(base_row.get("Trace::Bloprudencial::Status") or "").strip()
                        if blop_status:
                            status = blop_status
                        source = "Cadoc 4060"
                        note = "Conta 3312000001." if metric_label == "Ativos Estágio 2" else "Conta 3313000000."
                        if blop_status == "source_structurally_unavailable":
                            note += " Fonte mensal estruturalmente indisponível no período."
                        elif blop_status == "institution_match_missing":
                            note += " Não houve correspondência prudencial confiável para a instituição."

                    elif metric_label in {"Perda Esperada / Estágio 3", "Perda Esperada / Est2+3"}:
                        qual_status = str(base_row.get("Trace::Qualidade Carteira::Status") or "").strip()
                        if qual_status:
                            status = qual_status
                        source = metric_column
                        diagnostics = {
                            "available": "Razão calculada com numerador e denominador disponíveis.",
                            "source_structurally_unavailable": "Ativos de estágio não publicados na fonte mensal do período.",
                            "institution_match_missing": "Sem correspondência prudencial confiável para a instituição.",
                            "loss_source_unavailable": "Perda Esperada indisponível no IFData Rel. 2 para o período.",
                            "denominator_unavailable": "Denominador da razão indisponível no período.",
                        }
                        note = diagnostics.get(status, "")

                    elif metric_label == "Crédito / Captações":
                        core_status = str(base_row.get("Trace::Core Funding::Status") or "").strip()
                        source = "Carteira de Crédito Bruta ÷ Core Funding*"
                        if (valor is None or pd.isna(valor)) and core_status in {"missing_required_component", "missing"}:
                            status = core_status
                            if core_status == "missing_required_component":
                                note = "Razão indisponível porque o Core Funding pós-2025 ficou incompleto."
                            else:
                                note = "Razão indisponível porque o Core Funding não pôde ser calculado."
                        else:
                            status = "derived_from_curated"
                            note = "Razão calculada a partir dos valores curados de carteira e funding."

                    if status == "missing" and not note:
                        note = "Sem valor disponível na base curada para a instituição/período selecionados."

                    rows.append(
                        {
                            "Instituição": banco,
                            "Período": periodo_para_exibicao(periodo),
                            "Período Raw": periodo,
                            "Indicador": metric_label,
                            "Valor": valor,
                            "Status analítico": status,
                            "Fonte analítica": source,
                            "Observação": note,
                            "Format key": format_key,
                        }
                    )

    return rows


def _build_peers_status_lookup(
    *,
    df_base: pd.DataFrame,
    bancos: list[str],
    periodos: list[str],
    valores: dict,
    colunas_usadas: dict,
) -> dict[tuple[str, str, str], dict]:
    rows = _build_peers_export_status_rows(
        df_base=df_base,
        bancos=bancos,
        periodos=periodos,
        valores=valores,
        colunas_usadas=colunas_usadas,
    )
    return {
        (str(row.get("Indicador")), str(row.get("Instituição")), str(row.get("Período Raw"))): row
        for row in rows
    }


def _write_analytical_status_sheet(
    workbook: xlsxwriter.Workbook,
    *,
    rows: list[dict],
    sheet_name: str = "status_analitico",
) -> None:
    _write_analytical_status_sheet_impl(
        workbook,
        rows=rows,
        sheet_name=sheet_name,
        coerce_numeric=_coerce_numeric_value,
        is_percentage=_is_variavel_percentual,
        percent_decimals=PEERS_PERCENT_DECIMALS,
    )


def _periodo_trimestre_anterior(periodo: Optional[str], periodos_disponiveis: list[str]) -> Optional[str]:
    """Retorna o período imediatamente anterior (QoQ) respeitando o formato disponível."""
    if not periodo:
        return None
    parsed = _parse_periodo(str(periodo))
    if not parsed:
        return None
    parte, ano, _ = parsed
    tri_idx = _parte_periodo_para_trimestre_idx(parte)
    if tri_idx is None:
        return None

    if tri_idx > 1:
        ano_prev = ano
        tri_prev = tri_idx - 1
    else:
        ano_prev = ano - 1
        tri_prev = 4

    candidatos = [
        f"{tri_prev}/{ano_prev}",
        f"{tri_prev}/{str(ano_prev)[-2:]}",
        f"{tri_prev * 3:02d}/{ano_prev}",
        f"{tri_prev * 3:02d}/{str(ano_prev)[-2:]}",
    ]
    for candidato in candidatos:
        encontrado = next((p for p in periodos_disponiveis if _periodos_equivalentes(p, candidato)), None)
        if encontrado:
            return encontrado
    return None


def _formatar_valor_snapshot(metrica_cfg: dict, valor) -> str:
    try:
        valor_num = float(valor)
    except (TypeError, ValueError, OverflowError):
        return "N/D"
    if not math.isfinite(valor_num):
        return "N/D"

    format_key = metrica_cfg.get("format_key", "")
    coluna_origem = metrica_cfg.get("coluna_origem")
    if metrica_cfg.get("is_pct"):
        return _formatar_percentual(valor_num, decimais=PEERS_PERCENT_DECIMALS.get(format_key, 2))
    monetarios_auto = {
        "Ativo Total",
        "Carteira de Crédito Bruta",
        "Patrimônio Líquido",
        "Lucro Líquido Trimestral",
        "Lucro Líquido Acumulado YTD",
    }
    if format_key in monetarios_auto:
        v_mm = valor_num / 1e6
        if abs(v_mm) >= 1000:
            txt = f"R$ {valor_num / 1e9:,.1f} bi"
        else:
            txt = f"R$ {v_mm:,.0f} mm"
        return txt.replace(",", "X").replace(".", ",").replace("X", ".")

    return _formatar_valor_peers(valor, format_key, coluna_origem=coluna_origem)


def _snapshot_metric_status_note(
    *,
    label: str,
    periodo_ref: str,
    valor_atual: object,
    capital_disp_map: Optional[dict[str, bool]] = None,
    qual_status_map: Optional[dict[str, str]] = None,
    core_status_map: Optional[dict[str, str]] = None,
    carteira_status_map: Optional[dict[str, str]] = None,
    perda_esperada_map: Optional[dict[str, object]] = None,
) -> tuple[str, str]:
    if label in {"Carteira de Crédito", "Crédito / Captações", "Perda Esperada / Carteira"} and (carteira_status_map or {}).get(periodo_ref) == "fallback_net_components":
        return "‡", "Carteira em base líquida por ausência dos componentes brutos do Rel. 2: e+f+g+h. A comparação exige conferir o mesmo conceito nas duas datas; cor mantida neutra."
    if valor_atual is not None and not pd.isna(valor_atual):
        return "", ""

    capital_disp_map = capital_disp_map or {}
    qual_status_map = qual_status_map or {}
    core_status_map = core_status_map or {}
    carteira_status_map = carteira_status_map or {}
    perda_esperada_map = perda_esperada_map or {}

    if label in {"Índice de Basileia", "CET1"} and not bool(capital_disp_map.get(periodo_ref)):
        return "†", "Sem registro utilizável no Rel. 5 para a instituição/período; o indicador permanece indisponível."

    if label == "Carteira de Crédito":
        carteira_status = str(carteira_status_map.get(periodo_ref) or "").strip()
        if carteira_status == "missing_required_component":
            return "†", "Carteira de Crédito Bruta indisponível: faltou ao menos um componente obrigatório do Rel. 2 para a regra canônica do período."
        if carteira_status == "missing":
            return "†", "Carteira de Crédito Bruta indisponível por ausência de insumo suficiente no Rel. 2."

    if label == "Crédito / Captações":
        core_status = str(core_status_map.get(periodo_ref) or "").strip()
        if core_status == "missing_required_component":
            return "†", "Core Funding indisponível: em 2025+, falta um dos componentes obrigatórios do Rel. 3."
        if core_status == "missing":
            return "†", "Core Funding indisponível por ausência de insumo suficiente no Rel. 3."
        carteira_status = str(carteira_status_map.get(periodo_ref) or "").strip()
        if carteira_status == "missing_required_component":
            return "†", "Carteira de Crédito Bruta indisponível: faltou ao menos um componente obrigatório do Rel. 2 para a regra canônica do período."
        if carteira_status == "missing":
            return "†", "Carteira de Crédito Bruta indisponível por ausência de insumo suficiente no Rel. 2."

    if label == "Perda Esperada / Estágio 3":
        qual_status = str(qual_status_map.get(periodo_ref) or "").strip()
        status_notes = {
            "source_structurally_unavailable": "Cadoc 4060/estágios não é publicado na base mensal disponível para este período.",
            "institution_match_missing": "Há publicação prudencial no período, mas não houve correspondência confiável com a instituição selecionada.",
            "loss_source_unavailable": "Perda Esperada indisponível no Rel. 2 para o período.",
            "denominator_unavailable": "Ativos de estágio indisponíveis para compor o denominador da razão.",
            "missing": "Sem insumo prudencial suficiente para calcular a razão no período.",
        }
        if qual_status in status_notes:
            return "†", status_notes[qual_status]

    if label == "Perda Esperada / Carteira":
        perda_esperada = _coerce_numeric_value(perda_esperada_map.get(periodo_ref))
        if perda_esperada is None:
            return "†", "Perda Esperada indisponível no Rel. 2 para o período; a razão permanece indisponível."
        carteira_status = str(carteira_status_map.get(periodo_ref) or "").strip()
        if carteira_status == "missing_required_component":
            return "†", "Carteira de Crédito Bruta indisponível: faltou ao menos um componente obrigatório do Rel. 2 para a regra canônica do período."
        if carteira_status == "missing":
            return "†", "Carteira de Crédito Bruta indisponível por ausência de insumo suficiente no Rel. 2."

    return "†", "Sem valor disponível no cache curado para a instituição/período selecionados."


def _snapshot_pick_col(df: Optional[pd.DataFrame], candidatos: list[str]) -> Optional[str]:
    return _resolver_coluna_peers(df, candidatos)


def _snapshot_normalize_cmp_values(valor_atual, valor_base, higher_is_better: bool):
    """Normaliza comparação para indicadores de risco negativos (mais negativo = pior)."""
    a, b = float(valor_atual), float(valor_base)
    if not higher_is_better and a < 0 and b < 0:
        return -a, -b
    return a, b


# ---------------------------------------------------------------------------
# Snapshot V2 – helpers
# ---------------------------------------------------------------------------

SNAPSHOT_METRICS = {
    "Índice de Basileia":                                {"tipo_delta": "bps", "escala": "dec"},
    "ROE trim. anualizado":                              {"tipo_delta": "bps",  "escala": "dec"},
    "ROE Ac. Anualizado":                                {"tipo_delta": "bps",  "escala": "dec"},
    "Crédito / Captações":                               {"tipo_delta": "pp",  "escala": "dec"},
    "Desp. Anualizada Captação / Volume Captação":       {"tipo_delta": "bps",  "escala": "dec"},
    "Desp. Anualizada Captações / Volume Captações":     {"tipo_delta": "bps",  "escala": "dec"},
    "Perda Esperada / Estágio 3":                        {"tipo_delta": "pp",  "escala": "dec"},
    "Perda Esperada / Carteira":                         {"tipo_delta": "pp",  "escala": "dec"},
    "Custo anualizado de captação":                      {"tipo_delta": "bps", "escala": "dec"},
    "Inadimplência >90 dias":                            {"tipo_delta": "bps", "escala": "dec"},
    "Cobertura dos vencidos >90 dias":                   {"tipo_delta": "pp", "escala": "dec"},
    "CET1":                                              {"tipo_delta": "bps", "escala": "dec"},
}


def _snap_metric_delta_meta(metric_cfg: dict) -> tuple[str, str]:
    """Resolve tipo/escala de delta para a métrica da Snapshot."""
    label = metric_cfg.get("label", "")
    meta = SNAPSHOT_METRICS.get(label, {})
    if metric_cfg.get("is_pct", False):
        default_tipo = "pp"
        default_escala = "dec"
    else:
        default_tipo = "pct"
        default_escala = "pct"
    return (
        metric_cfg.get("delta_kind", meta.get("tipo_delta", default_tipo)),
        metric_cfg.get("scale", meta.get("escala", default_escala)),
    )


def _snapshot_comparison_labels(metric_cfg: dict) -> tuple[str, str]:
    qoq_label = str(metric_cfg.get("comparison_label_qoq") or "").strip()
    yoy_label = str(metric_cfg.get("comparison_label_yoy") or "").strip()
    if qoq_label or yoy_label:
        return qoq_label or "QoQ", yoy_label or "YoY"

    basis = str(metric_cfg.get("comparison_basis") or "").strip().lower()
    if basis == "trimestral":
        return "QoQ", "YoY"
    if basis == "ytd":
        return "QoQ YTD", "YoY YTD"
    return "QoQ", "YoY"


def _snap_sparkline_svg(
    values: list,
    width: int = 80,
    height: int = 24,
    color: str = "#8A98A6",
    accent: Optional[str] = None,
) -> str:
    """Gera SVG inline de sparkline a partir de uma lista de valores numéricos."""
    nums = []
    for v in values:
        try:
            f = float(v)
            nums.append(f if math.isfinite(f) else None)
        except (TypeError, ValueError):
            nums.append(None)
    available = [v for v in nums if v is not None]
    if len(available) < 2:
        return ""
    min_v, max_v = min(available), max(available)
    rng = max_v - min_v or 1
    # Keep the full endpoint circle inside the SVG at either extreme.
    padding = 3
    segments = []
    points = []
    last_point = None
    for i, v in enumerate(nums):
        if v is None:
            if points:
                segments.append(points)
                points = []
            continue
        x = padding + i / (len(nums) - 1) * (width - 2 * padding)
        y = height - padding - (v - min_v) / rng * (height - 2 * padding)
        last_point = f"{x:.1f},{y:.1f}"
        points.append(last_point)
    if points:
        segments.append(points)
    paths = []
    for segment in segments:
        if len(segment) == 1:
            x, y = segment[0].split(",")
            paths.append(f'<circle cx="{x}" cy="{y}" r="1.5" fill="{color}"/>')
        else:
            paths.append(
                f'<polyline points="{" ".join(segment)}" fill="none" stroke="{color}" '
                f'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'
            )
    last_x, last_y = last_point.split(",")
    endpoint_color = accent if accent and nums[-1] is not None else color
    return (
        f'<svg class="snap-sparkline" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" aria-hidden="true" focusable="false" style="vertical-align:middle">'
        f'{"".join(paths)}'
        f'<circle cx="{last_x}" cy="{last_y}" r="2.5" fill="{endpoint_color}"/>'
        f"</svg>"
    )


def _snap_sparkbars_svg(
    values: list,
    width: int = 80,
    height: int = 24,
    color: str = "#8A98A6",
    accent: Optional[str] = None,
) -> str:
    """Gera mini barras SVG para cards de rentabilidade/capital."""
    nums = []
    for v in values:
        try:
            f = float(v)
            nums.append(f if math.isfinite(f) else None)
        except (TypeError, ValueError):
            nums.append(None)
    available = [v for v in nums if v is not None]
    if len(available) < 2:
        return ""

    # Base no zero: prejuízo desce e nunca parece uma barra positiva pequena.
    min_v, max_v = min(0, *available), max(0, *available)
    rng = max_v - min_v or 1
    bar_gap = 2
    bar_w = max((width - (len(nums) - 1) * bar_gap) / len(nums), 2)
    rects = []
    for i, v in enumerate(nums):
        if v is None:
            continue
        x = i * (bar_w + bar_gap)
        h = max(abs(v) / rng * height, 1.5)
        y = (max_v - max(v, 0)) / rng * height
        rects.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{h:.1f}" '
            f'rx="1.2" ry="1.2" fill="{accent if accent and i == len(nums) - 1 else color}" opacity="0.82" />'
        )
    return (
        f'<svg class="snap-sparkline" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" aria-hidden="true" focusable="false" style="vertical-align:middle">'
        f'{"".join(rects)}'
        f"</svg>"
    )


def _label_desp_captacao_por_denominador(coluna_denominador: Optional[str]) -> str:
    texto = _normalizar_texto_sem_acento(str(coluna_denominador or ""))
    if "captacao" in texto and "captacoes" not in texto:
        return "Desp. Anualizada Captação / Volume Captação"
    return "Desp. Anualizada Captações / Volume Captações"


def _aliases_metrica_desp_captacao(label_exibicao: Optional[str] = None) -> list[str]:
    aliases = [
        "Desp Captação / Captação",
        "Desp. Anualizada Captação / Volume Captação",
        "Desp. Anualizada Captações / Volume Captações",
    ]
    if label_exibicao:
        aliases = [label_exibicao] + aliases
    # Remove duplicados preservando ordem.
    return list(dict.fromkeys(aliases))


def _snap_delta_calc(
    valor_atual,
    valor_base,
    delta_kind: str = "pct",
    scale: str = "pct",
) -> dict:
    """Calcula texto do delta e metadados para cards/memória da Snapshot."""
    payload = {
        "a": None,
        "b": None,
        "suffix": "—",
        "valido": False,
        "motivo": "período anterior sem dado",
    }
    if valor_atual is None or valor_base is None:
        return payload

    try:
        a, b = float(valor_atual), float(valor_base)
    except (TypeError, ValueError):
        return payload

    if not math.isfinite(a) or not math.isfinite(b):
        return payload

    payload["a"] = a
    payload["b"] = b
    if b <= 0 and delta_kind == "pct":
        payload["motivo"] = "variação relativa indisponível: período anterior ≤ 0"
        return payload

    diff = compute_delta(a, b, tipo=delta_kind, escala=scale)
    if diff is None:
        return payload
    if delta_kind == "bps":
        payload["suffix"] = formatar_delta_br(diff, "bps", casas=0)
    elif delta_kind == "pp":
        payload["suffix"] = formatar_delta_br(diff, "p.p.", casas=2)
    else:
        payload["suffix"] = formatar_numero_br(diff, casas=2, sufixo="%", com_sinal=True).replace("-", "−")

    payload["valido"] = True
    payload["motivo"] = ""
    return payload


def _snap_delta_presentation(
    valor_atual,
    valor_base,
    label: str,
    higher_is_better: Optional[bool] = True,
    delta_kind: str = "pct",
    scale: str = "pct",
    *,
    favorable_direction: Optional[str] = "auto",
    reliable: bool = True,
    normalize_negative_risk: bool = True,
) -> dict:
    """Texto e leitura do delta compartilhados entre card e PowerPoint."""
    calc = _snap_delta_calc(valor_atual, valor_base, delta_kind=delta_kind, scale=scale)
    a, b = calc.get("a"), calc.get("b")
    suffix = calc.get("suffix", "—")
    payload = {
        "label": str(label),
        "display": "—",
        "suffix": suffix,
        "tone": "neutral",
        "reason": calc.get("motivo", ""),
        "direction": None,
        "valido": bool(calc.get("valido")),
        "current": a,
        "reference": b,
    }

    if not calc.get("valido") or a is None or b is None:
        return payload

    resolved_higher = (
        higher_is_better if favorable_direction == "auto"
        else True if favorable_direction == "up"
        else False if favorable_direction == "down"
        else None
    )
    a_cmp, b_cmp = _snapshot_normalize_cmp_values(a, b, resolved_higher) if normalize_negative_risk else (a, b)
    direction = "up" if a > b else "down" if a < b else "flat"
    arrow = "↑" if direction == "up" else "↓" if direction == "down" else "—"
    if direction != "flat" and resolved_higher is not None and reliable:
        improved = (a_cmp > b_cmp and resolved_higher) or (
            a_cmp < b_cmp and resolved_higher is False
        )
        payload["tone"] = "favorable" if improved else "attention"
    payload["direction"] = direction
    # A seta já indica o sentido de um movimento abaixo do limiar de exibição.
    payload["display"] = f"{arrow} {suffix}".replace("−<", "<").replace("+<", "<")
    return payload


def _snap_delta_payload_html(payload: dict) -> str:
    """Renderiza o payload fechado, sem recalcular a comparação."""
    css_mod = {
        "favorable": "snap-card__delta--positive",
        "attention": "snap-card__delta--negative",
        "neutral": "snap-card__delta--neutral",
    }[payload["tone"]]
    title = _html_mod.escape(payload["reason"], quote=True)

    return (
        f'<span class="snap-card__delta {css_mod}" title="{title}">'
        f'<span class="snap-card__delta-label">{_html_mod.escape(payload["label"])}</span>'
        f'<span class="snap-card__movement">{_html_mod.escape(payload["display"])}</span></span>'
    )


def _snap_metric_favorable_direction(metric_cfg: dict) -> Optional[str]:
    """Direção usual de crédito, coerente com a política da Tabela de Peers."""
    if "favorable_direction" in metric_cfg:
        override = metric_cfg["favorable_direction"]
        return override if override in {"up", "down"} else None
    policies = {
        "Índice de Basileia": "up",
        "CET1": "up",
        "Patrimônio Líquido": "up",  # Capital: queda é sinal de crédito, ao contrário dos demais saldos.
        "ROE trim. anualizado": "up",
        "ROE Ac. Anualizado": "up",
        "Perda Esperada / Estágio 3": "up",
        "Desp. Anualizada Captação / Volume Captação": "down",
        "Desp. Anualizada Captações / Volume Captações": "down",
        "Crédito / Captações": None,
        "Perda Esperada / Carteira": None,
        "Custo anualizado de captação": "down",
        "Inadimplência >90 dias": "down",
        "Cobertura dos vencidos >90 dias": "up",
    }
    label = str(metric_cfg.get("label") or "")
    if label in policies:
        return policies[label]
    if not metric_cfg.get("is_pct", False):
        return None  # Saldos e resultados monetários exigem contexto de crédito.
    favorable = metric_cfg.get("favorable_direction")
    return favorable if favorable in {"up", "down"} else None


def _snapshot_card_delta(
    metric_cfg: dict,
    current_period: str,
    reference_period: Optional[str],
    label: str,
) -> dict:
    """Comparação canônica do Snapshot, com a mesma ressalva de base dos Peers."""
    series = metric_cfg.get("serie") or {}
    delta_kind, scale = _snap_metric_delta_meta(metric_cfg)
    quality = metric_cfg.get("quality_by_period") or {}
    checked = [quality[p] for p in (current_period, reference_period) if p in quality]
    reliable = bool(metric_cfg.get("variation_reliable", not metric_cfg.get("status_marker"))) and all(q.get("reliable", True) for q in checked)
    payload = _snap_delta_presentation(
        series.get(current_period), series.get(reference_period) if reference_period else None,
        label, metric_cfg.get("higher_is_better", True), delta_kind, scale,
        favorable_direction=_snap_metric_favorable_direction(metric_cfg),
        reliable=reliable,
        normalize_negative_risk=bool(metric_cfg.get("normalize_negative_risk", True)),
    )
    if not reliable:
        payload["reason"] = " ".join(dict.fromkeys(q.get("reason", "") for q in checked if q.get("reason"))) or str(metric_cfg.get("status_note") or "Comparação com alerta de qualidade na fonte.")
    current_year = _periodo_ano_int(current_period)
    reference_year = _periodo_ano_int(reference_period) if reference_period else None
    basis_change_metrics = {"Carteira de Crédito", "Crédito / Captações", "Perda Esperada / Carteira"}
    if (
        current_year is not None and reference_year is not None
        and current_year >= 2025 > reference_year
        and metric_cfg.get("label") in basis_change_metrics
    ):
        payload.update(
            display="Quebra em 2025", suffix="—", tone="neutral", direction=None, valido=False,
            reason="O formato e a base contábil do IFData mudaram em 2025; a comparação cruza essa mudança.",
        )
    if metric_cfg.get("comparison_basis") == "ytd" and str(label).startswith("QoQ"):
        payload.update(
            display="Janelas YTD diferentes", suffix="—", tone="neutral", direction=None, valido=False,
            reason="Acumulados no ano têm janelas de duração diferente. Compare o mesmo trimestre do ano anterior.",
        )
    return payload


def _render_snap_card(
    metric_cfg: dict,
    periodo_atual: str,
    periodo_qoq: Optional[str],
    periodo_yoy: Optional[str],
    sparkline_values: Optional[list] = None,
    sparkline_type: str = "line",
    is_hero: bool = False,
) -> str:
    """Monta HTML completo de um card Snapshot V2."""
    serie = metric_cfg.get("serie", {})
    label = metric_cfg.get("display_label") or metric_cfg.get("label", "Métrica")
    source = metric_cfg.get("source", "")
    comparison = metric_cfg.get("comparison", "qoq")
    qoq_label, yoy_label = _snapshot_comparison_labels(metric_cfg)
    status_note = str(metric_cfg.get("status_note") or "").strip()
    status_marker = str(metric_cfg.get("status_marker") or "").strip()

    valor_atual = serie.get(periodo_atual)
    valor_fmt = _formatar_valor_snapshot(metric_cfg, valor_atual)

    # Períodos base
    periodo_base_qoq = periodo_qoq
    periodo_base_yoy = periodo_yoy

    # Para métricas YTD, QoQ não faz sentido; comparação principal é YoY
    if comparison == "yoy":
        delta_1 = _snap_delta_payload_html(
            _snapshot_card_delta(metric_cfg, periodo_atual, periodo_base_yoy, yoy_label)
        )
        delta_2 = ""
    else:
        delta_1 = _snap_delta_payload_html(
            _snapshot_card_delta(metric_cfg, periodo_atual, periodo_base_qoq, qoq_label)
        )
        delta_2 = _snap_delta_payload_html(
            _snapshot_card_delta(metric_cfg, periodo_atual, periodo_base_yoy, yoy_label)
        )

    hero_cls = "snap-card--hero" if is_hero else ""

    # Sparkline
    spark_html = ""
    spark_delta = _snapshot_card_delta(metric_cfg, periodo_atual, periodo_base_qoq, qoq_label)
    spark_accent = {"favorable": "#16713B", "attention": "#B32624"}.get(spark_delta["tone"])
    if sparkline_values:
        if sparkline_type == "bars":
            spark_html = _snap_sparkbars_svg(sparkline_values, width=80, height=24, accent=spark_accent)
        else:
            spark_html = _snap_sparkline_svg(sparkline_values, width=80, height=24, accent=spark_accent)

    # Info tooltip
    info_html = ""
    definition = metric_cfg.get("definition") or get_help_text(metric_cfg.get("format_key", label)) or get_help_text(label)
    tooltip_parts = [part for part in [definition, source, status_note] if part]
    tooltip_parts = list(dict.fromkeys(tooltip_parts))
    if tooltip_parts:
        safe_source = _html_mod.escape("\n\n".join(tooltip_parts)).replace("\n", "<br>")
        help_id = "snap-help-" + hashlib.sha256(label.encode("utf-8")).hexdigest()[:12]
        info_html = (
            f'<details class="snap-card__info">'
            f'<summary aria-label="Ajuda: {_html_mod.escape(label, quote=True)}" aria-controls="{help_id}">'
            f'<span aria-hidden="true">i</span></summary>'
            f'<div class="snap-tip" id="{help_id}">{safe_source}</div></details>'
        )
    value_marker_html = ""
    if status_marker:
        marker_class = "snap-card__status-mark--unavailable" if status_marker == "†" else "snap-card__status-mark--fallback"
        value_marker_html = f'<span class="snap-card__status-mark {marker_class}">{_html_mod.escape(status_marker)}</span>'

    # A fonte fica no ícone i; só o escopo Individual, que varia por linha, permanece no card.
    individual_source = metric_cfg.get("source_label") if str(metric_cfg.get("scope") or "") == "Individual" else ""
    meta_text = str(metric_cfg.get("subtitle") or individual_source or "").strip()
    meta_html = f'<div class="snap-card__meta">{_html_mod.escape(meta_text)}</div>' if meta_text else ""
    # A single HTML block avoids Markdown inserting empty paragraphs beside
    # <details>, which would become extra items in the flex header.
    return (
        f'<div class="snap-card {hero_cls}">'
        f'<div class="snap-card__header">'
        f'<span class="snap-card__label">{_html_mod.escape(label)}</span>{info_html}</div>'
        f'{meta_html}<div class="snap-card__spark-row">'
        f'<span class="snap-card__value">{valor_fmt}{value_marker_html}</span>{spark_html}</div>'
        f'<div class="snap-card__comparisons">{delta_1}{delta_2}</div></div>'
    )


def _render_snap_grid(cards_html: list, grid_class: str) -> str:
    """Wrapa lista de cards HTML em um CSS Grid container."""
    inner = "\n".join(cards_html)
    return f'<div class="snap-grid {grid_class}">{inner}</div>'


_SNAPSHOT_PROVENANCE = [
    ("Ativo Total", "BCB IFData Rel. 1 — Balanço Patrimonial", "Valor direto", "Mostra porte contábil; a qualidade depende da composição e do risco dos ativos."),
    ("Carteira de Crédito", "BCB IFData Rel. 2 — Ativo Detalhado", "Até 2024: Crédito Bruta + Arrendamento Bruta + Outros Créditos Líquidos de Provisão; 2025+: Valor Contábil Bruto (e1+f1+g1+h1). Se a regra canônica do período ficar incompleta, o fallback líquido e+f+g+h é explicitamente sinalizado.", "Aumento do saldo contábil; composição, risco e mudanças de base em 2025 afetam a leitura."),
    ("Patrimônio Líquido", "BCB IFData Rel. 1 — Balanço Patrimonial", "Valor direto", "Aportes, dividendos e ajustes contábeis também alteram o patrimônio."),
    ("Índice de Basileia", "BCB IFData Rel. 5 — Patrimônio de Referência", "(CP + CC + N2) ÷ RWA Total", "Maior capital por risco ponderado; a folga depende dos requisitos aplicáveis à instituição."),
    ("Lucro Líquido Trimestral", "BCB IFData Rel. 1 + decomposição semestral", "LL_YTD(t) − LL_YTD(t−1) conforme regime Bacen", "Resultado de três meses, sujeito a sazonalidade e itens extraordinários."),
    ("Lucro Líquido Acum. YTD", "BCB IFData Rel. 1", "Acumulado no ano normalizado", "Compare com o mesmo número de meses do ano anterior."),
    ("ROE trim. anualizado", "Calculado", "(LL_Trimestral × 4) ÷ PL Médio × 100", "Maior retorno anualizado; sujeito a sazonalidade, itens extraordinários e variações de PL."),
    ("ROE Ac. Anualizado", "Calculado", "(LL_YTD × Fator Anualização) ÷ PL Médio × 100", "Maior retorno anualizado; sujeito a sazonalidade, itens extraordinários e variações de PL."),
    ("Crédito / Captações", "BCB IFData Rel. 2 ÷ Rel. 3", "Carteira de Crédito* ÷ Core Funding; saldos de fechamento", "Confira a composição, os prazos e as demais fontes de financiamento. As bases mudaram em 2025."),
    ("Desp. Anualizada Captação / Volume Captação", "Métricas derivadas (DRE ÷ base de captação)", "Despesa de captação anualizada ÷ saldo de captação indicado na memória", "Custo contábil: depende da composição das captações e do sinal da despesa."),
    ("Perda Esperada / Estágio 3", "BCB IFData Rel. 2 + Cadoc 4060", "|Perda Esperada| ÷ Ativos Estágio 3", "Cobertura aproximada por perdas e ajustes. O numerador pode abranger ativos fora do estágio 3."),
    ("Perda Esperada / Carteira", "BCB IFData Rel. 2", "|Perda Esperada| ÷ Carteira de Crédito*", "Peso do agregado de perdas e ajustes na carteira contábil; examine os componentes antes de interpretar uma queda."),
    ("CET1", "BCB IFData Rel. 5 — Patrimônio de Referência", "Capital Principal ÷ RWA Total", "Maior capital por risco ponderado; a folga depende dos requisitos aplicáveis à instituição."),
]


def _build_provenance_html(metricas: Optional[list[dict]] = None) -> str:
    """Gera tabela HTML com origem dos dados e critérios de cálculo."""
    rows = ""
    entries = _SNAPSHOT_PROVENANCE if metricas is None else [
        (cfg["label"], f"{cfg.get('scope', '')} · {cfg.get('source_label', '')}",
         cfg.get("source", ""), cfg.get("definition") or get_help_text(cfg.get("format_key", cfg["label"])) or "")
        for cfg in metricas
    ]
    for label, fonte, formula, interpretacao in entries:
        label, fonte, formula, interpretacao = (_html_mod.escape(str(value)) for value in (label, fonte, formula, interpretacao))
        rows += (
            f"<tr>"
            f"<td style='font-weight:500;white-space:nowrap;padding:6px 10px;border-bottom:1px solid #eee'>{label}</td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;color:#555'>{fonte}</td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;color:#555;font-size:0.82rem'>{formula}</td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;color:#555;font-size:0.82rem'>{interpretacao}</td>"
            f"</tr>"
        )
    return (
        "<div style='overflow-x:auto'><table style='width:100%;border-collapse:collapse;font-family:IBM Plex Sans,sans-serif;font-size:0.85rem'>"
        "<thead><tr style='border-bottom:2px solid #1f77b4'>"
        "<th style='text-align:left;padding:6px 10px;color:#1f77b4'>Indicador</th>"
        "<th style='text-align:left;padding:6px 10px;color:#1f77b4'>Fonte</th>"
        "<th style='text-align:left;padding:6px 10px;color:#1f77b4'>Cálculo</th>"
        "<th style='text-align:left;padding:6px 10px;color:#1f77b4'>Interpretação</th>"
        "</tr></thead><tbody>"
        f"{rows}"
        "</tbody></table></div>"
    )


# ---------------------------------------------------------------------------
# Snapshot V2 – CSS
# ---------------------------------------------------------------------------

_SNAPSHOT_V2_CSS = """
<style>
/* ===== SNAPSHOT V2 ===== */

.snap-grid {
    display: grid;
    gap: 12px;
    margin: 0.5rem 0;
}

.snap-grid--hero {
    grid-template-columns: repeat(4, minmax(0, 1fr));
}

.snap-grid--profit,
.snap-grid--supporting {
    grid-template-columns: repeat(2, minmax(0, 1fr));
}

.snap-card {
    background: #ffffff;
    border: 1px solid #e5e7eb;
    border-radius: 10px;
    padding: 12px 14px;
    position: relative;
    font-family: 'IBM Plex Sans', sans-serif;
    min-width: 0;
}

.snap-card__header {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 6px;
}

.snap-card__label {
    flex: 1;
    min-width: 0;
    font-size: 0.82rem;
    font-weight: 500;
    color: #555b63;
    line-height: 1.4;
}

.snap-card__meta {
    color: #777d85;
    font-size: 0.7rem;
    line-height: 1.35;
    margin: -2px 0 8px;
    overflow-wrap: anywhere;
}

.snap-card__value {
    font-size: 1.5rem;
    font-weight: 500;
    color: #212529;
    line-height: 1.2;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
}

.snap-card__status-mark {
    margin-left: 4px;
    font-size: 0.75rem;
    font-weight: 700;
    vertical-align: super;
}

.snap-card__status-mark--unavailable {
    color: #7a1f1f;
}

.snap-card__status-mark--fallback {
    color: #6f4e37;
}

.snap-card--hero .snap-card__value {
    font-size: 1.5rem;
}

.snap-card__spark-row {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    flex-wrap: wrap;
    gap: 4px 12px;
    margin: 2px 0 6px 0;
}

.snap-sparkline {
    opacity: 0.9;
    flex-shrink: 0;
}

.snap-card__comparisons {
    display: flex;
    gap: 8px 16px;
    flex-wrap: wrap;
}

.snap-card__delta {
    font-size: 0.8rem;
    font-weight: 400;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    line-height: 1.5;
    white-space: nowrap;
}

.snap-card__delta--positive { color: #16713B; }
.snap-card__delta--negative { color: #B32624; }
.snap-card__delta--neutral { color: #666666; }

.snap-card__movement {
    font-weight: 500;
    font-variant-numeric: tabular-nums;
}

.snap-card__delta-label {
    color: #6b7077;
    font-size: 0.73rem;
}

.snap-card__info {
    position: static;
    flex: 0 0 28px;
    width: 28px;
}

.snap-card__info summary {
    display: flex;
    width: 28px;
    height: 28px;
    list-style: none;
    justify-content: center;
    align-items: center;
    cursor: pointer;
    border-radius: 6px;
    -webkit-tap-highlight-color: transparent;
}

.snap-card__info summary::-webkit-details-marker { display: none; }

.snap-card__info summary span {
    display: inline-flex;
    width: 18px;
    height: 18px;
    border-radius: 50%;
    justify-content: center;
    align-items: center;
    font-size: 11px;
    font-weight: 600;
    color: #666666;
    border: 1px solid #dee2e6;
}

.snap-card__info summary:focus-visible {
    outline: 2px solid #EC7000;
    outline-offset: 2px;
}

.snap-card__info summary:active,
.snap-card__info[open] summary {
    background: #f3f4f5;
}

.snap-card__info .snap-tip {
    display: none;
    position: absolute;
    top: calc(100% + 6px);
    left: 0;
    right: 0;
    background: #ffffff;
    color: #333333;
    font-size: 0.82rem;
    padding: 12px;
    border: 1px solid #dfe2e5;
    border-radius: 8px;
    box-shadow: 0 4px 16px rgba(0,0,0,0.10);
    white-space: pre-line;
    max-height: min(320px, 45vh);
    overflow: auto;
    overflow-wrap: anywhere;
    overscroll-behavior: contain;
    z-index: 1000;
    font-weight: 400;
    text-transform: none;
    letter-spacing: normal;
    line-height: 1.5;
}

.snap-card__info[open] .snap-tip {
    display: block;
}

.snap-section {
    color: #3c4249;
    font-size: 0.92rem;
    font-weight: 600;
    margin: 1rem 0 0.25rem 0;
    padding-bottom: 0.25rem;
    border-bottom: 1px solid #e9ecef;
    font-family: 'IBM Plex Sans', sans-serif;
}

.snap-period-bar {
    display: flex;
    gap: 6px;
    flex-wrap: wrap;
    font-family: 'IBM Plex Sans', sans-serif;
    font-size: 0.8rem;
    color: #666666;
    padding-top: 0.55rem;
}

.snap-period-bar span {
    display: inline-flex;
    align-items: center;
    gap: 4px;
}

.snap-period-bar strong {
    color: #212529;
    font-weight: 500;
}

div[class*="st-key-snapshot_bank_match_"] button {
    justify-content: flex-start;
    min-height: 42px;
    white-space: normal;
    line-height: 1.25;
    text-align: left;
}

/* ===== MOBILE / TABLET ===== */
@media (max-width: 1100px) {
    .snap-grid--hero {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
}

@media (max-width: 768px) {
    .snap-grid--hero {
        grid-template-columns: 1fr;
    }
    .snap-grid--profit,
    .snap-grid--supporting {
        grid-template-columns: 1fr;
    }
    .snap-card {
        padding: 12px 14px;
    }
    .snap-card__value {
        font-size: 1.45rem;
    }
    .snap-card--hero .snap-card__value {
        font-size: 1.65rem;
    }
    .snap-card__label {
        font-size: 0.85rem;
    }
    .snap-card__comparisons {
        gap: 8px 14px;
    }
    .snap-period-bar {
        font-size: 0.78rem;
        gap: 8px 14px;
    }
    .snap-card__info {
        flex-basis: 44px;
        width: 44px;
    }
    .snap-card__info summary {
        width: 44px;
        height: 44px;
    }
    div[class*="st-key-snapshot_bank_match_"] button {
        min-height: 46px;
    }
    .stMain .st-key-snapshot_export [data-testid="stDownloadButton"] button {
        min-height: 44px;
        width: 100%;
    }
    .stMain .st-key-snapshot_export [data-testid="stDownloadButton"] {
        max-width: none;
    }
}

/* iPhone SE / small screens */
@media (max-width: 375px) {
    .snap-sparkline {
        width: 56px;
    }
    .snap-card__delta {
        white-space: normal;
        flex-wrap: wrap;
    }
}

@media (hover: hover) and (pointer: fine) {
    .snap-card__info summary:hover {
        background: #f3f4f5;
    }
}
</style>
"""


def _build_memoria_calculo_snapshot(
    df_curado: pd.DataFrame,
    banco: str,
    metrica: str,
    periodo_atual: str,
    periodo_anterior_qoq: Optional[str],
    periodo_anterior_yoy: Optional[str],
    *,
    metric_cfg: Optional[dict] = None,
    base: str = "Consolidada / Prudencial",
) -> pd.DataFrame:
    """Monta memória de cálculo detalhada da Snapshot a partir do cache curado."""
    periodos = [p for p in [periodo_atual, periodo_anterior_qoq, periodo_anterior_yoy] if p]
    periodos = list(dict.fromkeys(periodos))
    special = {"Inadimplência >90 dias", "Cobertura dos vencidos >90 dias", "Custo anualizado de captação"}
    if metric_cfg is not None and (base == "Individual" or metrica in special):
        lookup = _critical_metric_lookup(df_curado)
        rows = []
        for periodo in periodos:
            row = lookup.get((banco, periodo), {})
            components = []
            if metrica in special - {"Custo anualizado de captação"} and base != "Individual":
                components = [("Inadimplência 4.966", "IFData Rel. 16", "Saldo integral dos vencidos por arrasto")]
                if metrica == "Inadimplência >90 dias":
                    components.append(("Carteira Total 4.966", "IFData Rel. 16", "Carteira total da mesma competência"))
                else:
                    from tabs.carteira_4966 import EXPECTED_LOSS_COLUMNS
                    components += [(f"Trace::Perda Esperada::{c}", "IFData Rel. 2", "Soma dos quatro componentes; módulo após a soma") for c in EXPECTED_LOSS_COLUMNS]
            elif metrica == "Custo anualizado de captação":
                components = [("Desp Captação / Captação", "Derivado individual" if base == "Individual" else "Cache curado", "Razão contábil publicada no cache; sinal invertido para custo econômico")]
            elif base == "Individual":
                if metrica.startswith("ROE"):
                    components = [("Lucro Líquido Trimestral" if "trim." in metrica else "Lucro Líquido Acumulado YTD", "IFData Rel. 1 individual", "Numerador normalizado"), ("Patrimônio Líquido", "IFData Rel. 1 individual", "PL atual, sem média de conglomerado")]
                elif metrica == "Crédito / Captações":
                    components = [("Carteira de Crédito Bruta", "IFData Rel. 1 individual", "Carteira selecionada"), ("Captações", "IFData Rel. 1 individual", "Denominador positivo")]
                elif metrica.startswith("Lucro"):
                    components = [("Trace::Lucro Líquido::Valor Reportado", "IFData Rel. 1 individual", "Valor semestral reportado; trimestre isolado por subtração, YTD recomposto com junho")]
            for column, source, transformation in components:
                _append_memoria_linha(rows, periodo=periodo, etapa="Componente", fonte=source, campo=column,
                    filtro=f"{banco}; {base}; {periodo_para_exibicao(periodo)}", transformacao=transformation,
                    valor_fmt=_formatar_valor_snapshot({"format_key": "Desp Captação / Captação", "is_pct": True}, row.get(column)) if column == "Desp Captação / Captação" else _memoria_fmt_monetario(row.get(column)), ordem=len(rows)+1)
            _append_memoria_linha(rows, periodo=periodo, etapa="Resultado renderizado", fonte=metric_cfg.get("source_label", ""), campo=metrica,
                filtro=f"{banco}; {base}; {periodo_para_exibicao(periodo)}", transformacao=metric_cfg.get("source", ""),
                valor_fmt=_formatar_valor_snapshot(metric_cfg, (metric_cfg.get("serie") or {}).get(periodo)), ordem=len(rows)+1)
        return pd.DataFrame(rows)
    return _build_memoria_calculo_curado_metrica(df_curado, banco, periodos, metrica)


def _snapshot_scope_metadata(cfg: dict, base: str) -> dict:
    """Expõe o perímetro e a fonte de cada card, sem preencher lacunas do grupo."""
    out = dict(cfg)
    out["scope"] = base
    label = out["label"]
    unavailable = {"Índice de Basileia", "CET1", "Perda Esperada / Estágio 3", "Perda Esperada / Carteira", "Inadimplência >90 dias", "Cobertura dos vencidos >90 dias"}
    if base == "Individual":
        if label in unavailable:
            from utils.snapshot_data import INDIVIDUAL_RISK_NOTE
            out.update(source=INDIVIDUAL_RISK_NOTE, source_label="Individual · fonte indisponível", definition=INDIVIDUAL_RISK_NOTE)
        elif label == "Custo anualizado de captação":
            out.update(source="IFData Rel. 4 e Rel. 1 individuais, trimestrais. Sinal da despesa invertido para apresentar custo; valores negativos podem refletir receitas ou reversões.", source_label="Individual · Rel. 4 / Rel. 1", definition="Custo contábil anualizado dividido pelas captações médias. Depende da composição do funding e de receitas ou reversões na despesa.")
        elif label.startswith("ROE"):
            out.update(source="Calculado com lucro individual e PL atual do Rel. 1; periodicidade trimestral. O ROE acumulado usa lucro de janeiro até a data-base, anualizado.", source_label="Individual · cálculo sobre Rel. 1", definition="Retorno do lucro individual sobre o patrimônio líquido atual da pessoa jurídica, anualizado. A janela trimestral usa três meses; a acumulada usa o resultado desde janeiro. A anualização não projeta lucros futuros.")
        elif label == "Carteira de Crédito":
            from utils.snapshot_data import INDIVIDUAL_CARTEIRA_NOTE
            out.update(source=INDIVIDUAL_CARTEIRA_NOTE + " Periodicidade trimestral; valores de fechamento da pessoa jurídica.", source_label="Individual · Rel. 1", definition=INDIVIDUAL_CARTEIRA_NOTE)
        elif label == "Crédito / Captações":
            out.update(source="Carteira de crédito ÷ captações do Rel. 1 individual; fechamento trimestral. O denominador individual não é o core funding do grupo.", source_label="Individual · Rel. 1", definition="Parcela das captações individuais representada pela carteira de crédito da mesma pessoa jurídica e competência. Prazos, composição e outras fontes de financiamento afetam a leitura.")
        else:
            out.update(source="IFData Rel. 1 individual; periodicidade trimestral. Lucro do segundo semestre é recomposto com junho para obter o acumulado anual; o trimestre é isolado por subtração quando há os componentes necessários.", source_label="Individual · Rel. 1", definition="Informação da pessoa jurídica selecionada no IFData individual. Ativo e patrimônio são saldos de fechamento; lucro trimestral cobre três meses e lucro YTD cobre janeiro até a data-base.")
    else:
        sources = {
            "Ativo Total": "IFData Rel. 1", "Patrimônio Líquido": "IFData Rel. 1",
            "Carteira de Crédito": "IFData Rel. 2", "Índice de Basileia": "IFData Rel. 5", "CET1": "IFData Rel. 5",
            "Lucro Líquido Trimestral": "IFData Rel. 1", "Lucro Líquido Acum. YTD": "IFData Rel. 1",
            "ROE trim. anualizado": "Cálculo sobre Rel. 1", "ROE Ac. Anualizado": "Cálculo sobre Rel. 1",
            "Crédito / Captações": "IFData Rel. 2 / Rel. 3", "Custo anualizado de captação": "IFData Rel. 4 / Rel. 1",
            "Perda Esperada / Estágio 3": "Rel. 2 / Cadoc 4060", "Perda Esperada / Carteira": "IFData Rel. 2",
            "Inadimplência >90 dias": "IFData Rel. 16", "Cobertura dos vencidos >90 dias": "IFData Rel. 2 / Rel. 16",
        }
        out["source_label"] = sources.get(label, "BCB IFData")
    return out


def _audit_deltas_snapshot(
    metricas: list[dict],
    periodo_atual: str,
    periodo_anterior_qoq: Optional[str],
    periodo_anterior_yoy: Optional[str],
) -> list[dict]:
    """Audita deltas renderizados da Snapshot contra recomputação centralizada."""
    anomalias = []
    for cfg in metricas:
        serie = cfg.get("serie", {}) or {}
        label = cfg.get("label", "Métrica")
        delta_kind, delta_scale = _snap_metric_delta_meta(cfg)
        qoq_label, yoy_label = _snapshot_comparison_labels(cfg)
        tolerancia = 0.50000001 if delta_kind == "bps" else 0.00500001 if delta_kind == "pp" else 0.0051
        comparacoes = [
            (qoq_label, periodo_anterior_qoq),
            (yoy_label, periodo_anterior_yoy),
        ]
        for comp_label, periodo_base in comparacoes:
            if cfg.get("comparison") == "yoy" and comp_label == qoq_label:
                continue
            if not periodo_base:
                continue
            atual = serie.get(periodo_atual)
            base = serie.get(periodo_base)
            calc_payload = _snap_delta_calc(atual, base, delta_kind=delta_kind, scale=delta_scale)
            delta_calc = compute_delta(atual, base, tipo=delta_kind, escala=delta_scale)
            if not calc_payload.get("valido") and delta_calc is None:
                continue
            # Lê o texto realmente renderizado; evita comparar a fórmula consigo mesma.
            match = re.search(r"[+−-]?\d[\d.,]*", calc_payload.get("suffix", ""))
            expected_unit = {"bps": "bps", "pp": "p.p.", "pct": "%"}[delta_kind]
            suffix = calc_payload.get("suffix", "")
            threshold = 0.5 if delta_kind == "bps" else 0.005 if delta_kind == "pp" else 0
            if "<" in suffix and delta_calc is not None and 0 < abs(delta_calc) < threshold and suffix == formatar_delta_br(delta_calc, "bps" if delta_kind == "bps" else "p.p.", casas=0 if delta_kind == "bps" else 2):
                exibido = delta_calc
            elif match is None or expected_unit not in suffix or not calc_payload.get("valido"):
                exibido = float("inf")
            else:
                exibido = float(match.group().replace("−", "-").replace(".", "").replace(",", "."))
            computado = delta_calc
            discrepancia = abs(float(exibido) - float(computado)) if computado is not None else float("inf")
            if discrepancia > tolerancia:
                anomalias.append(
                    {
                        "Métrica": label,
                        "Comparação": comp_label,
                        "Delta renderizado": calc_payload.get("suffix", "—"),
                        "Delta esperado (bruto)": round(computado, 4) if computado is not None else None,
                        "Tipo delta": delta_kind,
                        "Escala": delta_scale,
                        "Discrepância": round(discrepancia, 4),
                    }
                )
    return anomalias


def pagina_snapshot():
    st.markdown(_SNAPSHOT_V2_CSS, unsafe_allow_html=True)

    t0 = time.perf_counter()
    titulo_box = st.empty()
    col_busca, col_base, col_periodo, col_fontes, col_exportar = st.columns([3.3, 2.6, 2.2, .95, 1.15], vertical_alignment="top")
    with col_base:
        base = st.segmented_control("Base das demonstrações", options=["Consolidada / Prudencial", "Individual"], default="Consolidada / Prudencial", key="snapshot_base", label_visibility="collapsed") or "Consolidada / Prudencial"
    with col_fontes:
        render_module_help("Snapshot", caption=False, label="Fontes", note="Individual: pessoa jurídica selecionada. Consolidada / Prudencial: conglomerado ou instituição independente. Fontes sem cobertura individual permanecem N/D.")
    if base == "Individual":
        from tabs.peers_table import _load_context
        snapshot_ctx, identities = _load_context(globals(), True)
        cache_name = "principal_individual"
        st.caption("Individual: dados da pessoa jurídica selecionada. Capital regulatório, estágios, PDD e arrasto ficam N/D quando falta fonte no mesmo perímetro.")
    else:
        if not _garantir_cache_telas_criticas("Snapshot"):
            return
        cache_name = "critical_screens"
        snapshot_ctx = _get_peers_filters_context(_cache_version_token(cache_name))
        identities = {}
    critical_token = _cache_version_token(cache_name)
    bancos_ctx = snapshot_ctx.get("bancos_todos", []) or []
    if not bancos_ctx:
        st.warning("cache curado indisponível para Snapshot.")
        return

    bancos = ordenar_bancos_com_alias(list(bancos_ctx), st.session_state.get("dict_aliases", {}))
    with col_busca:
        banco = _render_snapshot_institution_selector(bancos)
    if not banco:
        st.warning("sem instituições disponíveis para Snapshot.")
        return
    from utils.peers_table_model import short_bank
    titulo_box.markdown(f"### Snapshot · {_html_mod.escape(short_bank(banco))}")
    timer_box = st.empty()
    snapshot_signature = ("snapshot", base, banco)
    _timer_reset_if_selection_changed("snapshot_timer_state", snapshot_signature)
    if _modo_diagnostico():
        _timer_render_caption("snapshot_timer_state", timer_box, "Tempo de carregamento da aba Snapshot")

    df_bank_all = _carregar_cache_relatorio_slice(
        cache_name,
        critical_token,
        instituicoes=(banco,),
        codinsts=(identities[banco],) if banco in identities else (),
    )
    if base == "Individual":
        from utils.snapshot_data import individual_snapshot_frame
        df_bank_all = _apply_peers_individual_display_names(df_bank_all, snapshot_ctx.get("codinst_para_nome", {}))
        derived_cache = get_cache_manager().get_cache("derived_metrics_individual")
        from utils.individual_release_cache import ensure_individual_release_cache
        individual_manifest = _carregar_manifest_release_cache(f"{_PEERS_INDIVIDUAL_RELEASE_BASE_URL}/manifest.json")
        try:
            ensure_individual_release_cache(derived_cache, (individual_manifest.get("caches") or {}).get("derived_metrics_individual") or {}, _PEERS_INDIVIDUAL_RELEASE_BASE_URL)
            derived = _carregar_cache_relatorio_slice("derived_metrics_individual", _cache_version_token("derived_metrics_individual"), instituicoes=(banco,), codinsts=(identities[banco],) if banco in identities else ())
        except Exception as exc:
            derived = pd.DataFrame()
            st.caption(f"Custo de captação N/D: fonte individual derivada sem versão validada. {exc}")
        df_bank_all = individual_snapshot_frame(df_bank_all, banco, derived, codes=(identities[banco],) if banco in identities else ())
    if df_bank_all is None or df_bank_all.empty or "Período" not in df_bank_all.columns:
        st.warning("cache curado sem períodos disponíveis para a instituição selecionada.")
        return

    periodos_banco = ordenar_periodos(
        df_bank_all["Período"].dropna().astype(str).unique().tolist(),
        reverso=True,
    )
    if not periodos_banco:
        st.warning("sem períodos disponíveis para a instituição selecionada.")
        return

    periodo_atual = periodos_banco[0]
    periodo_anterior_qoq = _periodo_trimestre_anterior(periodo_atual, periodos_banco)
    periodo_anterior_yoy = _periodo_ano_anterior(periodo_atual)
    periodo_yoy_existente = next((p for p in periodos_banco if periodo_anterior_yoy and _periodos_equivalentes(p, periodo_anterior_yoy)), None)

    # Barra de contexto de períodos
    _lbl_atual = periodo_para_exibicao(periodo_atual)
    _lbl_qoq = periodo_para_exibicao(periodo_anterior_qoq) if periodo_anterior_qoq else "—"
    _lbl_yoy = periodo_para_exibicao(periodo_yoy_existente) if periodo_yoy_existente else "—"
    col_periodo.markdown(
        f'<div class="snap-period-bar">'
        f'<strong>{_lbl_atual}</strong><span>vs {_lbl_qoq} e {_lbl_yoy}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )
    snapshot_export_container = col_exportar.popover("Exportar", width="stretch")

    periodos_snapshot = [p for p in [periodo_atual, periodo_anterior_qoq, periodo_yoy_existente] if p]
    periodos_status_snapshot = list(dict.fromkeys(periodos_snapshot))
    # Os históricos e o PPTX usam os mesmos oito pontos, inclusive lacunas.
    periodos_snapshot = list(dict.fromkeys(periodos_snapshot + periodos_banco[:8]))

    cache_snapshot = df_bank_all[df_bank_all["Período"].astype(str).isin(periodos_snapshot)].copy()
    critical_lookup = _critical_metric_lookup(cache_snapshot)

    label_desp_captacao = "Custo anualizado de captação"
    ativo_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Ativo Total")
    carteira_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Carteira de Crédito Bruta")
    pl_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Patrimônio Líquido")
    ll_tri_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Lucro Líquido Trimestral")
    ll_ytd_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Lucro Líquido Acumulado YTD")
    roe_tri_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "ROE trimestral anualizado (%)")
    roe_ac_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "ROE Ac. Anualizado (%)")
    credito_capt_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Crédito / Captações")
    desp_capt_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Desp Captação / Captação")
    # Despesa contábil tem sinal negativo; custo econômico inverte esse sinal.
    desp_capt_map = {p: -v if v is not None else None for p, v in desp_capt_map.items()}
    cet1_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Índice de Capital Principal (CET1)")
    bas_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Índice de Basileia Total (%)")
    perda_est3_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Perda Esperada / Estágio 3")
    perda_carteira_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Perda Esperada / Carteira de Crédito*")
    perda_esperada_map = _critical_metric_map(cache_snapshot, banco, periodos_snapshot, "Perda Esperada")
    from utils.snapshot_data import snapshot_risk_maps
    risk_maps = snapshot_risk_maps(cache_snapshot, banco, periodos_snapshot, base)
    npl90_map, coverage90_map = risk_maps["npl90"], risk_maps["coverage90"]
    carteira_status_map = {
        p: str(_critical_metric_value(critical_lookup, banco, p, "Trace::Carteira::Status") or "").strip()
        for p in periodos_status_snapshot
    }
    core_status_map = {
        p: str(_critical_metric_value(critical_lookup, banco, p, "Trace::Core Funding::Status") or "").strip()
        for p in periodos_status_snapshot
    }
    blop_disp_map = {
        p: bool(_critical_metric_value(critical_lookup, banco, p, "BloprudencialDisponivel"))
        for p in periodos_status_snapshot
    }
    blop_status_map = {
        p: str(_critical_metric_value(critical_lookup, banco, p, "Trace::Bloprudencial::Status") or "").strip()
        for p in periodos_status_snapshot
    }
    capital_disp_map = {
        p: bool(_critical_metric_value(critical_lookup, banco, p, "CapitalDisponivel"))
        for p in periodos_status_snapshot
    }
    qual_disp_map = {
        p: bool(_critical_metric_value(critical_lookup, banco, p, "QualidadeCarteiraDisponivel"))
        for p in periodos_status_snapshot
    }
    qual_status_map = {
        p: str(_critical_metric_value(critical_lookup, banco, p, "Trace::Qualidade Carteira::Status") or "").strip()
        for p in periodos_status_snapshot
    }

    diagnostico_snapshot = []
    dependencias_snapshot_incompletas = set()

    def _add_diagnostico_snapshot(dependencia: str, mensagem: str) -> None:
        if base == "Individual":
            return  # Ausência de fonte prudencial é esperada neste perímetro.
        dependencias_snapshot_incompletas.add(dependencia)
        diagnostico_snapshot.append(mensagem)

    def _cache_local_disponivel(tipo_cache: str) -> bool:
        manager_local = get_cache_manager()
        cache_local = manager_local.get_cache(tipo_cache) if manager_local else None
        if cache_local is None:
            return False
        return bool(cache_local.arquivo_dados.exists() or cache_local.arquivo_dados_pickle.exists())

    if not _cache_local_disponivel("critical_screens"):
        _add_diagnostico_snapshot("critical_screens", "arquivo local de critical_screens ausente")
    elif cache_snapshot is None or cache_snapshot.empty:
        _add_diagnostico_snapshot(
            "critical_screens",
            f"critical_screens sem instituição/períodos correspondentes para {banco}",
        )

    if not any(capital_disp_map.values()):
        _add_diagnostico_snapshot("capital", "capital indisponível no cache curado para os períodos selecionados")

    if not any(v is not None and not pd.isna(v) for v in perda_esperada_map.values()):
        _add_diagnostico_snapshot(
            "perda esperada",
            "perda esperada indisponível no cache curado para os períodos selecionados",
        )
    elif any(status == "source_structurally_unavailable" for status in blop_status_map.values()):
        periodos_sem_fonte = [
            periodo_para_exibicao(periodo)
            for periodo, status in blop_status_map.items()
            if status == "source_structurally_unavailable"
        ]
        _add_diagnostico_snapshot(
            "BLOPRUDENCIAL/4060",
            "Cadoc 4060/estágios não publicado na base mensal disponível para "
            + ", ".join(periodos_sem_fonte),
        )
    elif not any(blop_disp_map.values()):
        _add_diagnostico_snapshot(
            "BLOPRUDENCIAL/4060",
            f"BLOPRUDENCIAL sem conglomerado correspondente para {banco} nos períodos selecionados",
        )
    elif any(status == "institution_match_missing" for status in qual_status_map.values()):
        _add_diagnostico_snapshot(
            "qualidade de carteira",
            "há publicação prudencial no período, mas a conciliação com o conglomerado selecionado não foi confiável em pelo menos um recorte.",
        )
    elif not any(qual_disp_map.values()):
        _add_diagnostico_snapshot(
            "qualidade de carteira",
            "qualidade de carteira indisponível no cache curado para os períodos selecionados",
        )

    def _snapshot_apply_status(cfg: dict) -> dict:
        cfg_out = _snapshot_scope_metadata(cfg, base)
        risk_key = {"Inadimplência >90 dias": "npl90", "Cobertura dos vencidos >90 dias": "coverage90"}.get(cfg["label"])
        if risk_key:
            quality = risk_maps["status"][risk_key][periodo_atual]
            cfg_out.update(status_marker="†" if quality["status"] in {"missing", "warning", "critical"} else "", status_note=quality["reason"], variation_reliable=quality["reliable"], quality_by_period=risk_maps["status"][risk_key])
            return cfg_out
        if base == "Individual":
            value = _coerce_numeric_value((cfg.get("serie") or {}).get(periodo_atual))
            note = cfg_out["source"] if value is None else ""
            if value is None and cfg["label"] not in {"Índice de Basileia", "CET1", "Perda Esperada / Estágio 3", "Perda Esperada / Carteira"}:
                note = "N/D: informação ou componente necessário não disponível para a pessoa jurídica e competência selecionadas. " + cfg_out["source"]
            cfg_out.update(status_marker="†" if value is None else "", status_note=note)
            return cfg_out
        marker, note = _snapshot_metric_status_note(
            label=str(cfg.get("label") or ""),
            periodo_ref=periodo_atual,
            valor_atual=(cfg.get("serie") or {}).get(periodo_atual),
            capital_disp_map=capital_disp_map,
            qual_status_map=qual_status_map,
            core_status_map=core_status_map,
            carteira_status_map=carteira_status_map,
            perda_esperada_map=perda_esperada_map,
        )
        cfg_out["status_marker"] = marker
        cfg_out["status_note"] = note
        if marker == "‡":
            cfg_out["source"] = {
                "Carteira de Crédito": "IFData Rel. 2: soma dos componentes líquidos e+f+g+h; componentes brutos indisponíveis na competência.",
                "Crédito / Captações": "Carteira líquida e+f+g+h do Rel. 2 ÷ Core Funding do Rel. 3, na mesma competência.",
                "Perda Esperada / Carteira": "|Perdas e ajustes do Rel. 2| ÷ carteira líquida e+f+g+h; componentes brutos indisponíveis na competência.",
            }[cfg["label"]]
        quality = {}
        for period in periodos_status_snapshot:
            period_marker, period_note = _snapshot_metric_status_note(
                label=cfg["label"], periodo_ref=period, valor_atual=(cfg.get("serie") or {}).get(period),
                capital_disp_map=capital_disp_map, qual_status_map=qual_status_map,
                core_status_map=core_status_map, carteira_status_map=carteira_status_map,
                perda_esperada_map=perda_esperada_map,
            )
            quality[period] = {"reliable": not bool(period_marker), "reason": period_note}
        cfg_out["quality_by_period"] = quality
        return cfg_out

    # --- Sparkline data (last 8 quarters) ---
    periodos_sparkline = periodos_banco[:8]
    df_spark = df_bank_all[df_bank_all["Período"].isin(periodos_sparkline)].copy()
    # Sort chronologically (oldest first) for sparkline rendering
    df_spark_sorted = df_spark.copy()
    if not df_spark_sorted.empty and "Período" in df_spark_sorted.columns:
        try:
            periodos_spark_ordered = ordenar_periodos(periodos_sparkline, reverso=False)
            df_spark_sorted["_ord"] = df_spark_sorted["Período"].map(
                {p: i for i, p in enumerate(periodos_spark_ordered)}
            )
            df_spark_sorted = df_spark_sorted.sort_values("_ord")
        except Exception:
            pass

    def _spark_series(col_candidates):
        col = _snapshot_pick_col(df_spark_sorted, col_candidates) if not df_spark_sorted.empty else None
        if not col:
            return []
        return [_coerce_numeric_value(v) for v in df_spark_sorted[col].tolist()]

    def _spark_from_map(serie_map: dict) -> list:
        vals = []
        for per in ordenar_periodos(periodos_sparkline, reverso=False):
            vals.append(_coerce_numeric_value(serie_map.get(per)))
        return vals

    spark_ativo = _spark_series(["Ativo Total"])
    spark_carteira = _spark_series(["Carteira de Crédito Bruta", "Carteira de Crédito", "Carteira de Crédito*"])
    spark_pl = _spark_series(["Patrimônio Líquido"])
    spark_lucro_tri = _spark_from_map(ll_tri_map)
    spark_lucro_ytd = _spark_from_map(ll_ytd_map)
    spark_roe_tri = _spark_from_map(roe_tri_map)
    spark_roe_ac = _spark_from_map(roe_ac_map)
    spark_credito_capt = _spark_from_map(credito_capt_map)
    spark_desp_capt = _spark_from_map(desp_capt_map)
    spark_perda_est3 = _spark_from_map({p: perda_est3_map.get(p) for p in periodos_sparkline})
    spark_perda_carteira = _spark_from_map({p: perda_carteira_map.get(p) for p in periodos_sparkline})
    spark_cet1 = _spark_from_map(cet1_map)
    spark_basileia = _spark_from_map(bas_map)
    spark_npl90 = _spark_from_map(npl90_map)
    spark_coverage90 = _spark_from_map(coverage90_map)

    # ===================================================================
    # TIER 1: Hero KPIs
    # ===================================================================
    hero_metrics = [
        {"label": "Ativo Total", "format_key": "Ativo Total", "higher_is_better": True,
         "serie": ativo_map, "source": "BCB IFData Rel. 1 — Balanço Patrimonial", "comparison_basis": "trimestral"},
        {"label": "Carteira de Crédito", "display_label": "Carteira de Crédito Ampliada", "format_key": "Carteira de Crédito Bruta", "higher_is_better": True,
         "serie": carteira_map, "source": "BCB IFData Rel. 2 — Soma Valor Contábil Bruto (e1+f1+g1+h1)", "comparison_basis": "trimestral"},
        {"label": "Patrimônio Líquido", "format_key": "Patrimônio Líquido", "higher_is_better": True,
         "serie": pl_map, "source": "BCB IFData Rel. 1 — Balanço Patrimonial", "comparison_basis": "trimestral"},
        {"label": "Índice de Basileia", "format_key": "Índice de Basileia", "higher_is_better": True,
         "serie": bas_map, "is_pct": True, "show_bps": True, "comparison_basis": "trimestral",
         "source": "BCB IFData Rel. 5 — (CP+CC+N2) ÷ RWA Total"},
    ]
    hero_metrics = [_snapshot_apply_status(cfg) for cfg in hero_metrics]
    hero_sparklines = [spark_ativo, spark_carteira, spark_pl, spark_basileia]

    hero_cards = [
        _render_snap_card(cfg, periodo_atual, periodo_anterior_qoq, periodo_yoy_existente,
                          sparkline_values=hero_sparklines[i], is_hero=True)
        for i, cfg in enumerate(hero_metrics)
    ]
    st.markdown(_render_snap_grid(hero_cards, "snap-grid--hero"), unsafe_allow_html=True)

    # ===================================================================
    # TIER 2: Rentabilidade
    # ===================================================================
    st.markdown('<div class="snap-section">Rentabilidade</div>', unsafe_allow_html=True)

    profit_metrics = [
        {"label": "Lucro Líquido Trimestral", "format_key": "Lucro Líquido Trimestral", "higher_is_better": True,
         "serie": ll_tri_map, "source": "Rel. 1 + decomposição semestral Bacen", "comparison_basis": "trimestral"},
        {"label": "Lucro Líquido Acum. YTD", "format_key": "Lucro Líquido Acumulado YTD", "higher_is_better": True,
         "comparison": "yoy", "comparison_basis": "ytd", "serie": ll_ytd_map, "source": "Rel. 1 — acumulado normalizado no ano"},
        {"label": "ROE trim. anualizado", "format_key": "ROE trimestral anualizado (%)", "higher_is_better": True,
         "serie": roe_tri_map, "is_pct": True, "comparison_basis": "trimestral", "coluna_origem": "ROE trimestral anualizado (%)",
         "source": "(LL Trimestral × 4) ÷ PL Médio × 100"},
        {"label": "ROE Ac. Anualizado", "format_key": "ROE Ac. Anualizado (%)", "higher_is_better": True,
         "comparison": "yoy", "comparison_basis": "ytd", "serie": roe_ac_map, "is_pct": True, "coluna_origem": "ROE Ac. Anualizado (%)",
         "source": "(LL YTD × Fator Anualização) ÷ PL Médio × 100"},
    ]
    profit_metrics = [_snapshot_apply_status(cfg) for cfg in profit_metrics]

    profit_sparklines = [spark_lucro_tri, spark_lucro_ytd, spark_roe_tri, spark_roe_ac]
    profit_cards = [
        _render_snap_card(
            cfg,
            periodo_atual,
            periodo_anterior_qoq,
            periodo_yoy_existente,
            sparkline_values=profit_sparklines[i],
            sparkline_type="bars",
        )
        for i, cfg in enumerate(profit_metrics)
    ]
    st.markdown(_render_snap_grid(profit_cards, "snap-grid--profit"), unsafe_allow_html=True)

    # ===================================================================
    # TIER 3: Métricas de suporte
    # ===================================================================
    supporting_sections = [
        {
            "section": "Funding",
            "rows": [
                {"label": "Crédito / Captações", "format_key": "Carteira de Crédito/Core Funding (%)",
                 "higher_is_better": False, "serie": credito_capt_map, "is_pct": True, "comparison_basis": "trimestral",
                 "source": "Carteira Bruta ÷ Core Funding (Rel. 2 / Rel. 3). QoQ e YoY usam o valor trimestral de fechamento, não acumulado YTD."},
                {"label": label_desp_captacao, "format_key": "Desp Captação / Captação",
                 "higher_is_better": False, "serie": desp_capt_map, "is_pct": True, "comparison_basis": "trimestral",
                 "normalize_negative_risk": False,
                 "source": "Despesa anualizada de captação (Rel. 4) com sinal invertido ÷ captações médias. Custo negativo pode refletir receitas ou reversões; fechamento trimestral."},
            ],
        },
        {
            "section": "Qualidade da carteira",
            "rows": [
                {"label": "Inadimplência >90 dias", "subtitle": "Arrasto · % da carteira", "format_key": "Inadimplência / Carteira Total",
                 "higher_is_better": False, "favorable_direction": "down", "is_pct": True, "comparison_basis": "trimestral", "serie": npl90_map,
                 "definition": "Percentual da carteira do Rel. 16 formado pelo saldo integral de operações com alguma parcela vencida há mais de 90 dias. O conceito de arrasto inclui parcelas a vencer. Dados trimestrais desde mar/2025.",
                 "source": "BCB IFData Rel. 16: vencidos >90 dias por arrasto ÷ Total Geral, na mesma competência e perímetro."},
                {"label": "Cobertura dos vencidos >90 dias", "subtitle": "PDD / vencidos por arrasto", "format_key": "PDD / Inadimplência (arrasto)",
                 "higher_is_better": True, "favorable_direction": "up", "is_pct": True, "comparison_basis": "trimestral", "serie": coverage90_map,
                 "definition": "PDD dividida pelo saldo integral dos vencidos acima de 90 dias por arrasto. É uma aproximação de cobertura: a provisão inclui outros ativos. Leia o movimento junto com PDD e inadimplência; dados trimestrais desde mar/2025.",
                 "source": "BCB IFData Rel. 2: |e2 + f2 + g2 + h2| ÷ vencidos por arrasto do Rel. 16, na mesma competência e perímetro."},
                {"label": "Perda Esperada / Estágio 3", "format_key": "Perda Esperada / Estágio 3",
                 "higher_is_better": True, "is_pct": True, "comparison_basis": "trimestral",
                 "serie": perda_est3_map,
                 "source": "Tabela de Peers: Perda Esperada (Rel. 2) ÷ Ativos Estágio 3 (Cadoc 4060)"},
                {"label": "Perda Esperada / Carteira", "format_key": "Perda Esperada / Carteira de Crédito Bruta",
                 "higher_is_better": False, "is_pct": True, "comparison_basis": "trimestral",
                 "serie": perda_carteira_map,
                 "source": "Tabela de Peers: Perda Esperada ÷ Carteira de Crédito Bruta"},
            ],
        },
        {
            "section": "Capital",
            "rows": [
                {"label": "CET1", "format_key": "Índice de Capital Principal",
                 "higher_is_better": True, "serie": cet1_map, "is_pct": True, "show_bps": True, "comparison_basis": "trimestral",
                 "source": "BCB IFData Rel. 5 — Capital Principal ÷ RWA Total"},
            ],
        },
    ]
    supporting_sections = [
        {
            **sec,
            "rows": [_snapshot_apply_status(cfg) for cfg in sec["rows"]],
        }
        for sec in supporting_sections
    ]

    section_sparklines = {
        "Funding": [spark_credito_capt, spark_desp_capt],
        "Qualidade da carteira": [spark_npl90, spark_coverage90, spark_perda_est3, spark_perda_carteira],
        "Capital": [spark_cet1],
    }
    section_spark_types = {
        "Funding": "line",
        "Qualidade da carteira": "line",
        "Capital": "bars",
    }

    for sec in supporting_sections:
        st.markdown(f'<div class="snap-section">{sec["section"]}</div>', unsafe_allow_html=True)
        cards = [
            _render_snap_card(
                cfg,
                periodo_atual,
                periodo_anterior_qoq,
                periodo_yoy_existente,
                sparkline_values=section_sparklines.get(sec["section"], [])[i] if i < len(section_sparklines.get(sec["section"], [])) else None,
                sparkline_type=section_spark_types.get(sec["section"], "line"),
            )
            for i, cfg in enumerate(sec["rows"])
        ]
        st.markdown(_render_snap_grid(cards, "snap-grid--supporting"), unsafe_allow_html=True)

    if any(str(cfg.get("status_marker") or "").strip() for cfg in (hero_metrics + profit_metrics + [row for sec in supporting_sections for row in sec["rows"]])):
        st.caption("† indicador indisponível; o (i) do card explica a causa.")
    st.caption("Verde indica direção usualmente favorável; vermelho, atenção.")

    todas_metricas_snapshot = hero_metrics + profit_metrics + [row for sec in supporting_sections for row in sec["rows"]]
    from utils.snapshot_export_data import snapshot_payload, export_snapshot_package

    history_periods = [periodo_para_exibicao(p) for p in ordenar_periodos(periodos_sparkline, reverso=False)]
    export_histories = {
        cfg["label"]: {"periods": history_periods, "values": values, "kind": kind}
        for configs, series_list, kind in (
            (hero_metrics, hero_sparklines, "line"),
            (profit_metrics, profit_sparklines, "bars"),
        )
        for cfg, values in zip(configs, series_list)
    }
    for sec in supporting_sections:
        for cfg, values in zip(sec["rows"], section_sparklines[sec["section"]]):
            export_histories[cfg["label"]] = {"periods": history_periods, "values": values, "kind": section_spark_types[sec["section"]]}
    snapshot_for_export = snapshot_payload(
        banco, periodo_atual, periodo_anterior_qoq, periodo_yoy_existente,
        [("hero", hero_metrics), ("profit", profit_metrics),
         ("support", [row for sec in supporting_sections for row in sec["rows"]])],
        export_histories, globals(), base=base,
    )
    with snapshot_export_container:
        bank_filename = re.sub(r"[^\w\-.]+", "_", str(banco), flags=re.UNICODE).strip("_")
        st.download_button(
            "Exportar Snapshot",
            data=lambda: export_snapshot_package(snapshot_for_export, df_bank_all, globals()),
            file_name=f"Resumo_{bank_filename}_{'Individual_' if base == 'Individual' else ''}{periodo_atual.replace('/', '-')}.pptx",
            mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            key="snapshot_download_powerpoint", on_click="ignore",
            width="stretch",
        )
        st.caption("Snapshot, histórico trimestral e Carteira 4.966.")
        individual_comite = base == "Individual"
        codigo_comite = identities.get(banco) if individual_comite else _codigo_comite_snapshot(df_bank_all, banco)
        periodos_comite = _periodos_comite_snapshot(codigo_comite, individual_comite) if codigo_comite else []
        if periodos_comite:
            from utils.prudential_presentation import period_label
            referencia_cosif = periodos_comite[-1]
            st.caption(f"Snapshot IF.data · {periodo_para_exibicao(periodo_atual)}. Balanço e DRE COSIF · {period_label(referencia_cosif)}.")
            st.download_button(
                "Exportar material de comitê",
                data=lambda: _material_comite_snapshot(snapshot_for_export, df_bank_all, codigo_comite, periodos_comite, individual_comite),
                file_name=f"Comite_{bank_filename}_IFdata_{periodo_atual.replace('/', '-')}_COSIF_{referencia_cosif}.pptx",
                mime="application/vnd.openxmlformats-officedocument.presentationml.presentation",
                key="snapshot_download_comite", on_click="ignore", width="stretch",
            )
            st.caption("Snapshot, Balanço, DRE e histórico. Carteira 4.966 e Evolução sem fonte individual." if individual_comite else
                       "5 slides, com Balanço, DRE e Evolução. Sem comparação com pares e liquidez regulatória.")
            st.download_button(
                "Excel",
                data=lambda: _excel_comite_snapshot(codigo_comite, periodos_comite, individual_comite),
                file_name=f"Dados_{bank_filename}_COSIF_{referencia_cosif}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="snapshot_download_excel", on_click="ignore", width="stretch",
            )
            st.caption("Demonstrações completas, com fórmulas.")
        else:
            st.caption("Sem balancete trimestral COSIF neste perímetro para o material de comitê e o Excel.")
    anomalias_delta_snapshot = _audit_deltas_snapshot(
        todas_metricas_snapshot,
        periodo_atual,
        periodo_anterior_qoq,
        periodo_yoy_existente,
    )
    # Metodologia única: memória de cálculo e origem dos dados no mesmo lugar.
    with st.expander("Metodologia", expanded=False, icon=":material/menu_book:"):
        _aba_memoria, _aba_origem = st.tabs(["Memória de cálculo", "Origem dos dados"])
        with _aba_origem:
            st.markdown(_build_provenance_html(todas_metricas_snapshot), unsafe_allow_html=True)
        with _aba_memoria:
            metricas_snapshot_disponiveis = [cfg["label"] for cfg in todas_metricas_snapshot]
            metrica_snapshot_sel = st.selectbox(
                "Métrica",
                metricas_snapshot_disponiveis,
                key="snapshot_memoria_metrica",
            )
            df_memoria_snapshot = _build_memoria_calculo_snapshot(
                cache_snapshot,
                banco,
                metrica_snapshot_sel,
                periodo_atual,
                periodo_anterior_qoq,
                periodo_yoy_existente,
                metric_cfg=next(cfg for cfg in todas_metricas_snapshot if cfg["label"] == metrica_snapshot_sel),
                base=base,
            )
            if df_memoria_snapshot.empty:
                st.info("memória de cálculo indisponível para os filtros atuais.")
            else:
                st.dataframe(df_memoria_snapshot, width='stretch', hide_index=True)

    try:
        debug_mode = bool(st.secrets.get("debug_mode", False))
    except Exception:
        debug_mode = False
    if debug_mode:
        with st.expander("⚙ Diagnóstico — Auditoria de deltas Snapshot", expanded=False):
            if not anomalias_delta_snapshot:
                st.success("Nenhuma inconsistência acima da tolerância na auditoria de deltas.")
            else:
                st.dataframe(pd.DataFrame(anomalias_delta_snapshot), width='stretch', hide_index=True)


    if diagnostico_snapshot:
        dependencias_txt = ", ".join(sorted(dependencias_snapshot_incompletas))
        st.warning(
            f"Snapshot: dependências incompletas para a instituição selecionada: {dependencias_txt}."
        )
        with st.expander("Diagnóstico do cache curado", expanded=False):
            st.markdown(
                "\n".join(
                    [
                        "1. Rode `python tools/update_caches_cli.py --all --ano-inicial 2015 --mes-inicial 03 --ano-final 2025 --mes-final 09 --mensal-inicio 201503 --mensal-fim 202509`.",
                        "2. Verifique se o processo concluiu a materialização de `critical_screens` sem erro.",
                        "3. Se apenas o BLOPRUDENCIAL faltar, confira se o conglomerado existe com nome oficial equivalente no arquivo mensal.",
                        "",
                        "**Diagnóstico encontrado nesta execução:**",
                    ]
                    + [f"- {item}" for item in diagnostico_snapshot]
                )
            )

    tempo_total = time.perf_counter() - t0
    _timer_store_elapsed("snapshot_timer_state", snapshot_signature, tempo_total)
    if _modo_diagnostico():
        _timer_render_caption("snapshot_timer_state", timer_box, "Tempo de carregamento da aba Snapshot")


def _build_evolucao_export_status_rows(
    *,
    instituicao: str,
    df_ano: pd.DataFrame,
    core_funding_trace_map: Optional[dict[str, dict]] = None,
    carteira_trace_map: Optional[dict[str, dict]] = None,
) -> list[dict]:
    if df_ano is None or df_ano.empty:
        return []

    core_funding_trace_map = core_funding_trace_map or {}
    carteira_trace_map = carteira_trace_map or {}
    rows: list[dict] = []

    def _append(metric_label: str, periodo_label: str, value: object, status: str, source: str, note: str, format_key: str) -> None:
        rows.append(
            {
                "Instituição": instituicao,
                "Período": periodo_label,
                "Indicador": metric_label,
                "Valor": value,
                "Status analítico": status,
                "Fonte analítica": source,
                "Observação": note,
                "Format key": format_key,
            }
        )

    for _, row in df_ano.iterrows():
        periodo_ref = str(row.get("Período") or "")
        periodo_label = str(row.get("LabelPeriodo") or periodo_para_exibicao(periodo_ref))
        ll_val = _coerce_numeric_value(row.get("Lucro Líquido Acumulado YTD"))
        pl_val = _coerce_numeric_value(row.get("Patrimônio Líquido"))
        cart_val = _coerce_numeric_value(row.get("Carteira de Crédito Bruta"))
        core_val = _coerce_numeric_value(row.get("Core Funding"))
        roe_val = _coerce_numeric_value(row.get("ROE Ac. Anualizado (%)"))
        cart_pl_val = _coerce_numeric_value(row.get("Carteira de Crédito Bruta / PL"))
        cet1_val = _coerce_numeric_value(row.get("Índice de Capital Principal (CET1)"))
        t1_val = _coerce_numeric_value(row.get("Índice de Capital T1 (%)"))
        bas_val = _coerce_numeric_value(row.get("Índice de Basileia Total (%)"))

        _append(
            "Lucro Líquido Acumulado",
            periodo_label,
            ll_val,
            "curated_value" if ll_val is not None else "missing",
            "Lucro Líquido Acumulado YTD",
            "Valor acumulado no ano exibido na aba Evolução." if ll_val is not None else "Sem valor disponível na base curada para o período.",
            "money",
        )
        _append(
            "Patrimônio Líquido",
            periodo_label,
            pl_val,
            "curated_value" if pl_val is not None else "missing",
            "Patrimônio Líquido",
            "Valor contábil do patrimônio líquido no período." if pl_val is not None else "Sem valor disponível na base curada para o período.",
            "money",
        )
        cart_trace = carteira_trace_map.get(periodo_ref, {}) or {}
        cart_status = str(cart_trace.get("status") or ("derived_from_relatorio_ativo" if cart_val is not None else "missing"))
        cart_source = str(cart_trace.get("source") or "Rel. 2 (Carteira de Crédito Bruta)")
        cart_note = str(cart_trace.get("note") or "")
        if not cart_note:
            cart_note = {
                "official_legacy_components": "Até 2024, o indicador foi reconstruído pelos componentes canônicos d1+e1+f do Rel. 2.",
                "official_vcb_components": "Em 2025+, o indicador foi reconstruído pelos componentes canônicos VCB e1+f1+g1+h1 do Rel. 2.",
                "fallback_net_components": "Sem componentes brutos completos para a regra canônica do período; o valor caiu explicitamente para os componentes líquidos e+f+g+h.",
                "missing_required_component": "Um ou mais componentes obrigatórios da carteira bruta ficaram ausentes no Rel. 2 para o período.",
                "missing": "Sem insumo suficiente do Relatório de Ativo para reconstruir a carteira no período.",
            }.get(cart_status, "")
        _append(
            "Carteira de Crédito*",
            periodo_label,
            cart_val,
            cart_status,
            cart_source,
            cart_note,
            "money",
        )

        core_trace = core_funding_trace_map.get(periodo_ref, {}) or {}
        core_status = str(core_trace.get("status") or ("curated_value" if core_val is not None else "missing"))
        core_source = str(core_trace.get("source") or "Core Funding*")
        core_note = str(core_trace.get("note") or "")
        if not core_note:
            core_note = {
                "official_captacoes": "Até 2024, o indicador usa apenas Captações (e).",
                "official_components": "Em 2025+, o indicador foi calculado com Captações (e) e Instrumentos de Dívida Elegíveis a Capital (h).",
                "missing_required_component": "Em 2025+, ausência de um dos componentes requeridos manteve o indicador indisponível.",
                "missing": "Sem insumo suficiente no Relatório de Passivo para o período.",
                "fallback_capitacoes_view": "A visualização caiu defensivamente para Captações porque a reconstrução completa pelo Rel. 3 não ficou disponível.",
            }.get(core_status, "")
        _append(
            "Core Funding*",
            periodo_label,
            core_val,
            core_status,
            core_source,
            core_note,
            "money",
        )
        _append(
            "ROE Ac. Anualizado (%)",
            periodo_label,
            roe_val,
            "derived_from_curated" if roe_val is not None else "missing",
            "(Lucro Líquido Acumulado YTD × fator de anualização) ÷ PL médio",
            (
                "ROE anualizado calculado a partir do lucro acumulado YTD, fator de anualização e PL médio."
                if roe_val is not None
                else "Sem insumo suficiente ou denominador válido para o cálculo do ROE anualizado."
            ),
            "percent_2",
        )
        cart_pl_status = "derived_from_curated"
        cart_pl_source = "Carteira de Crédito* ÷ Patrimônio Líquido"
        if cart_pl_val is not None:
            if cart_status == "fallback_net_components":
                cart_pl_status = "fallback_net_components"
                cart_pl_note = "Razão calculada com Carteira de Crédito* derivada explicitamente do fallback líquido e+f+g+h e Patrimônio Líquido disponível."
            else:
                cart_pl_note = "Razão calculada a partir da Carteira de Crédito* e do Patrimônio Líquido."
        else:
            if cart_status in {"missing_required_component", "missing"}:
                cart_pl_status = cart_status
                cart_pl_note = (
                    "Razão indisponível porque a Carteira de Crédito* não pôde ser reconstruída com insumo suficiente do Rel. 2."
                )
            elif pl_val is None or pd.isna(pl_val) or float(pl_val) == 0.0:
                cart_pl_status = "denominator_unavailable"
                cart_pl_note = "Razão indisponível por ausência de patrimônio líquido utilizável no denominador."
            else:
                cart_pl_status = "denominator_unavailable"
                cart_pl_note = "Razão indisponível por ausência de carteira, patrimônio líquido ou denominador não válido."
        _append(
            "Carteira de Crédito* / PL",
            periodo_label,
            cart_pl_val,
            cart_pl_status,
            cart_pl_source,
            cart_pl_note,
            "multiple",
        )
        capital_missing_note = "Sem registro utilizável no Rel. 5 para a instituição/período; a aba exibe N/D."
        _append(
            "Índice de Capital Principal (CET1)",
            periodo_label,
            cet1_val,
            "capital_report_available" if cet1_val is not None else "capital_report_missing",
            "Rel. 5 (Capital Principal ÷ RWA Total)",
            "Índice calculado/exibido com base no Rel. 5." if cet1_val is not None else capital_missing_note,
            "percent_2",
        )
        _append(
            "Índice de Capital T1 (%)",
            periodo_label,
            t1_val,
            "capital_report_available" if t1_val is not None else "capital_report_missing",
            "Rel. 5 ((Capital Principal + Capital Complementar) ÷ RWA Total)",
            "Índice calculado/exibido com base no Rel. 5." if t1_val is not None else capital_missing_note,
            "percent_2",
        )
        _append(
            "Índice de Basileia Total (%)",
            periodo_label,
            bas_val,
            "capital_report_available" if bas_val is not None else "capital_report_missing",
            "Rel. 5 ((Capital Principal + Capital Complementar + Capital Nível II) ÷ RWA Total)",
            "Índice calculado/exibido com base no Rel. 5." if bas_val is not None else capital_missing_note,
            "percent_2",
        )

    return rows


def _build_evolucao_visual_status_lookup(
    *,
    instituicao: str,
    df_ano: Optional[pd.DataFrame],
    core_funding_trace_map: Optional[dict[str, dict]] = None,
    carteira_trace_map: Optional[dict[str, dict]] = None,
) -> dict[tuple[str, str], dict]:
    rows = _build_evolucao_export_status_rows(
        instituicao=instituicao,
        df_ano=df_ano if df_ano is not None else pd.DataFrame(),
        core_funding_trace_map=core_funding_trace_map,
        carteira_trace_map=carteira_trace_map,
    )
    return {
        (str(row.get("Indicador")), str(row.get("Período"))): row
        for row in rows
    }


def _decorate_evolucao_visual_table(
    df_show: pd.DataFrame,
    periodos_cols: list[str],
    *,
    instituicao: str,
    df_ano: Optional[pd.DataFrame],
    core_funding_trace_map: Optional[dict[str, dict]] = None,
    carteira_trace_map: Optional[dict[str, dict]] = None,
) -> tuple[pd.DataFrame, dict[tuple[str, str], str], dict[str, bool]]:
    if df_show is None or df_show.empty:
        return df_show, {}, {"fallback": False, "unavailable": False}

    status_lookup = _build_evolucao_visual_status_lookup(
        instituicao=instituicao,
        df_ano=df_ano,
        core_funding_trace_map=core_funding_trace_map,
        carteira_trace_map=carteira_trace_map,
    )
    decorated = df_show.copy()
    cell_tooltips: dict[tuple[str, str], str] = {}
    marker_presence = {"fallback": False, "unavailable": False}

    fallback_statuses = {"fallback_capitacoes_view", "fallback_net_components"}
    unavailable_statuses = {
        "missing",
        "missing_required_component",
        "denominator_unavailable",
        "capital_report_missing",
    }
    neutral_statuses = {
        "curated_value",
        "derived_from_curated",
        "derived_from_relatorio_ativo",
        "capital_report_available",
        "official_captacoes",
        "official_components",
        "official_legacy_components",
        "official_vcb_components",
    }

    for row_idx, row in decorated.iterrows():
        metric_label = str(row.get("Métrica") or "")
        for periodo_label in periodos_cols:
            key = (metric_label, str(periodo_label))
            payload = status_lookup.get(key)
            if not payload:
                continue

            status = str(payload.get("Status analítico") or "").strip()
            source = str(payload.get("Fonte analítica") or "").strip()
            note = str(payload.get("Observação") or "").strip()
            marker = ""
            if status in fallback_statuses:
                marker = "*"
                marker_presence["fallback"] = True
            elif status in unavailable_statuses and note:
                marker = "†"
                marker_presence["unavailable"] = True

            base_value = str(decorated.at[row_idx, periodo_label])
            if marker and not base_value.endswith(marker):
                decorated.at[row_idx, periodo_label] = f"{base_value}{marker}"

            analytic_parts = []
            if status and status not in neutral_statuses:
                analytic_parts.append(f"Status analítico: {status}")
            if source and (marker or status not in neutral_statuses):
                analytic_parts.append(f"Fonte analítica: {source}")
            if note:
                analytic_parts.append(note)
            if analytic_parts:
                cell_tooltips[key] = "\n".join(analytic_parts).strip()

    return decorated, cell_tooltips, marker_presence


def _gerar_excel_evolucao_dados_puros(
    *,
    instituicao: str,
    df_graph: pd.DataFrame,
    df_metric: pd.DataFrame,
    df_ano: pd.DataFrame,
    core_funding_trace_map: Optional[dict[str, dict]] = None,
    carteira_trace_map: Optional[dict[str, dict]] = None,
) -> BytesIO:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df_graph.to_excel(writer, index=False, sheet_name="grafico_dados")
        df_metric.to_excel(writer, index=False, sheet_name="tabela_metricas")
        nota_df = pd.DataFrame(
            {
                "nota": [
                    "* Carteira de Crédito: 2000–2024 = Crédito Bruta + Arrendamento Bruta + Outros Créditos Líquidos de Provisão (base líquida, sem detalhamento — comparação imprecisa).",
                    "2025+ = Valor Contábil Bruto (e1+f1+g1+h1), onde: e = Operações de Crédito; f = Arrendamento; g = Outras Ops.; h = Transações de Pagamentos. Se os componentes canônicos ficarem incompletos, o status analítico explicita eventual fallback líquido e+f+g+h.",
                    "Core Funding*: até 2024 = Captações (e); 2025+ = Captações (e) + Instrumentos de Dívida Elegíveis a Capital (h) no Relatório de Passivo (Rel. 3), sem tratar componente ausente como zero. Se o Rel. 3 falhar inteiro nesta aba, há fallback explícito para Captações.",
                    "A aba `status_analitico` lista a origem e o status dos indicadores quando houver fallback, indisponibilidade ou derivação relevante.",
                ]
            }
        )
        nota_df.to_excel(writer, index=False, sheet_name="nota")
        status_rows = _build_evolucao_export_status_rows(
            instituicao=instituicao,
            df_ano=df_ano,
            core_funding_trace_map=core_funding_trace_map,
            carteira_trace_map=carteira_trace_map,
        )
        _write_analytical_status_sheet(writer.book, rows=status_rows, sheet_name="status_analitico")
    output.seek(0)
    return output


def _build_rankings_export_status_rows(
    *,
    periodo_ref: str,
    indicador_label: str,
    indicador_col: str,
    bancos_referencia: list[str],
    df_source: pd.DataFrame,
    df_exported: pd.DataFrame,
) -> list[dict]:
    rows: list[dict] = []
    periodo_label = periodo_para_exibicao(periodo_ref)
    format_info = get_axis_format(indicador_col)
    if format_info.get("ticksuffix") == "%":
        format_key = "percent_2"
    elif format_info.get("ticksuffix") == "x":
        format_key = "multiple"
    else:
        format_key = "money"

    source_lookup: dict[str, object] = {}
    if df_source is not None and not df_source.empty and indicador_col in df_source.columns:
        df_source_norm = df_source.copy()
        df_source_norm["Instituição"] = df_source_norm["Instituição"].astype(str)
        df_source_norm["Período"] = df_source_norm["Período"].astype(str)
        df_source_norm = df_source_norm[df_source_norm["Período"].eq(str(periodo_ref))]
        for banco_ref, df_bank in df_source_norm.groupby("Instituição", observed=False):
            serie = pd.to_numeric(df_bank[indicador_col], errors="coerce")
            valor = next((float(v) for v in serie.tolist() if pd.notna(v)), None)
            source_lookup[str(banco_ref)] = valor

    exported_lookup = {
        str(row["Instituição"]): _coerce_numeric_value(row.get("Valor"))
        for _, row in (df_exported if df_exported is not None else pd.DataFrame()).iterrows()
    }
    bancos_iter = bancos_referencia or sorted(exported_lookup.keys())
    for banco in bancos_iter:
        valor_exportado = exported_lookup.get(str(banco))
        valor_source = source_lookup.get(str(banco))
        if valor_exportado is not None:
            status = "included"
            valor = valor_exportado
            note = "Instituição entrou no ranking com valor válido para o indicador no período selecionado."
        elif str(banco) in source_lookup:
            status = "indicator_missing"
            valor = valor_source
            note = "Instituição foi omitida do ranking por ausência de valor válido para o indicador no período selecionado."
        else:
            status = "institution_period_missing"
            valor = None
            note = "Instituição não teve linha utilizável no dataset filtrado para o período selecionado."
        rows.append(
            {
                "Instituição": banco,
                "Período": periodo_label,
                "Indicador": indicador_label,
                "Valor": valor,
                "Status analítico": status,
                "Fonte analítica": indicador_col,
                "Observação": note,
                "Format key": format_key,
            }
        )

    return rows


def _gerar_excel_rankings_dados_puros(
    *,
    df_export: pd.DataFrame,
    periodo_ref: str,
    indicador_label: str,
    indicador_col: str,
    bancos_referencia: list[str],
    df_source: pd.DataFrame,
) -> BytesIO:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df_export.to_excel(writer, index=False, sheet_name="ranking")
        nota_df = pd.DataFrame(
            {
                "nota": [
                    "Esta planilha exporta os valores numéricos do ranking exibido na tela.",
                    "A aba `status_analitico` informa quais instituições entraram no ranking e quais foram omitidas por ausência do indicador no período selecionado.",
                ]
            }
        )
        nota_df.to_excel(writer, index=False, sheet_name="nota")
        status_rows = _build_rankings_export_status_rows(
            periodo_ref=periodo_ref,
            indicador_label=indicador_label,
            indicador_col=indicador_col,
            bancos_referencia=bancos_referencia,
            df_source=df_source,
            df_exported=df_export,
        )
        _write_analytical_status_sheet(writer.book, rows=status_rows, sheet_name="status_analitico")
    output.seek(0)
    return output


def _build_rankings_capital_export_status_rows(
    *,
    periodos_ref: list[str],
    bancos_referencia: list[str],
    df_source: pd.DataFrame,
    df_exported: pd.DataFrame,
) -> list[dict]:
    rows: list[dict] = []
    exported_lookup = {
        (str(row.get("Instituição")), str(row.get("Período"))): _coerce_numeric_value(row.get("Índice de Basileia Total (%)"))
        for _, row in (df_exported if df_exported is not None else pd.DataFrame()).iterrows()
    }
    source_lookup: dict[tuple[str, str], object] = {}
    if df_source is not None and not df_source.empty and "Índice de Basileia Total (%)" in df_source.columns:
        df_source_norm = df_source.copy()
        df_source_norm["Instituição"] = df_source_norm["Instituição"].astype(str)
        df_source_norm["Período"] = df_source_norm["Período"].astype(str)
        for _, row in df_source_norm.iterrows():
            source_lookup[(str(row.get("Instituição")), str(row.get("Período")))] = _coerce_numeric_value(
                row.get("Índice de Basileia Total (%)")
            )

    for periodo_ref in periodos_ref:
        periodo_label = periodo_para_exibicao(periodo_ref)
        for banco in bancos_referencia:
            key = (str(banco), str(periodo_ref))
            valor_exportado = exported_lookup.get(key)
            valor_source = source_lookup.get(key)
            if valor_exportado is not None:
                status = "included"
                valor = valor_exportado
                note = "Instituição entrou no ranking de capital com Índice de Basileia válido no período selecionado."
            elif key in source_lookup:
                status = "capital_indicator_missing"
                valor = valor_source
                note = "Instituição foi omitida do ranking de capital por ausência de Índice de Basileia válido no período selecionado."
            else:
                status = "institution_period_missing"
                valor = None
                note = "Instituição não teve linha utilizável do Rel. 5 no dataset filtrado para o período selecionado."
            rows.append(
                {
                    "Instituição": banco,
                    "Período": periodo_label,
                    "Indicador": "Índice de Basileia Total (%)",
                    "Valor": valor,
                    "Status analítico": status,
                    "Fonte analítica": "Rel. 5 (Índice de Basileia Total (%))",
                    "Observação": note,
                    "Format key": "percent_2",
                }
            )

    return rows


def _gerar_excel_rankings_capital_dados_puros(
    *,
    df_export: pd.DataFrame,
    periodos_ref: list[str],
    bancos_referencia: list[str],
    df_source: pd.DataFrame,
) -> BytesIO:
    output = BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df_export.to_excel(writer, index=False, sheet_name="indice_basileia")
        nota_df = pd.DataFrame(
            {
                "nota": [
                    "Esta planilha exporta os valores numéricos do ranking de capital exibido na tela.",
                    "A aba `status_analitico` informa quais instituições entraram no ranking e quais foram omitidas por ausência do Índice de Basileia no período selecionado.",
                ]
            }
        )
        nota_df.to_excel(writer, index=False, sheet_name="nota")
        status_rows = _build_rankings_capital_export_status_rows(
            periodos_ref=periodos_ref,
            bancos_referencia=bancos_referencia,
            df_source=df_source,
            df_exported=df_export,
        )
        _write_analytical_status_sheet(writer.book, rows=status_rows, sheet_name="status_analitico")
    output.seek(0)
    return output


def _gerar_excel_evolucao_tabela_visual(
    df_show: pd.DataFrame,
    periodos_cols: list[str],
    instituicao: str,
    periodo_inicio: str,
    periodo_final: str,
    df_ano: Optional[pd.DataFrame] = None,
    core_funding_trace_map: Optional[dict[str, dict]] = None,
    carteira_trace_map: Optional[dict[str, dict]] = None,
    marker_presence: Optional[dict[str, bool]] = None,
) -> BytesIO:
    """Exporta a tabela de Evolução em layout visual (similar ao Excel visual de Peers)."""
    output = BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    worksheet = workbook.add_worksheet("evolucao_visual")

    n_cols = 1 + len(periodos_cols)
    border = {"border": 1, "border_color": "#dddddd"}

    title_fmt = workbook.add_format({
        "bold": True,
        "align": "left",
        "valign": "vcenter",
        "bg_color": "#111111",
        "font_color": "white",
        "font_size": 11,
        **border,
    })
    header_first_fmt = workbook.add_format({
        "bold": True,
        "align": "left",
        "valign": "vcenter",
        "bg_color": "#EC7000",
        "font_color": "white",
        "font_name": "Calibri",
        "font_size": 12,
        **border,
    })
    header_period_fmt = workbook.add_format({
        "bold": True,
        "align": "center",
        "valign": "vcenter",
        "bg_color": "#EC7000",
        "font_color": "white",
        "font_name": "Calibri",
        "font_size": 12,
        **border,
    })
    row_even_label = workbook.add_format({"align": "left", "valign": "vcenter", "bg_color": "#ffffff", **border})
    row_odd_label = workbook.add_format({"align": "left", "valign": "vcenter", "bg_color": "#ffffff", **border})
    row_even_val = workbook.add_format({"align": "right", "valign": "vcenter", "bg_color": "#ffffff", **border})
    row_odd_val = workbook.add_format({"align": "right", "valign": "vcenter", "bg_color": "#ffffff", **border})
    row_latest_val = workbook.add_format({"align": "right", "valign": "vcenter", "bg_color": "#ffffff", "bold": True, **border})

    worksheet.set_column(0, 0, 40)
    worksheet.set_column(1, max(1, n_cols - 1), 16)

    row_idx = 0
    titulo = f"Evolução - {instituicao} | {periodo_para_exibicao(periodo_inicio)} a {periodo_para_exibicao(periodo_final)}"
    worksheet.merge_range(row_idx, 0, row_idx, n_cols - 1, titulo, title_fmt)
    row_idx += 1

    nota = "* Carteira de Crédito: 2000–2024 = Crédito Bruta + Arrendamento Bruta + Outros Créditos Líquidos de Provisão. 2025+ = VCB (e1+f1+g1+h1); se a regra canônica do período ficar incompleta, o fallback líquido e+f+g+h aparece explicitamente no status analítico. Core Funding*: até 2024 = Captações (e); 2025+ = Captações (e) + Instrumentos de Dívida Elegíveis a Capital (h). Captações (e) = (a) + (b) + (c) + (d). Componente ausente pós-2025 não é tratado como zero."
    visual_legends = []
    if (marker_presence or {}).get("fallback"):
        visual_legends.append("* fallback analítico explícito")
    if (marker_presence or {}).get("unavailable"):
        visual_legends.append("† indisponibilidade com causa identificada")
    if visual_legends:
        nota += " | Símbolos visuais: " + "; ".join(visual_legends) + ". Ver aba status_analitico."
    worksheet.merge_range(row_idx, 0, row_idx, n_cols - 1, nota, workbook.add_format({"font_size": 9, "font_color": "#666666"}))
    row_idx += 1

    worksheet.write(row_idx, 0, "Indicador", header_first_fmt)
    col_idx = 1
    for periodo in periodos_cols:
        worksheet.write(row_idx, col_idx, period_label(periodo), header_period_fmt)
        col_idx += 1
    row_idx += 1

    for i, (_, row) in enumerate(df_show.iterrows()):
        is_even = i % 2 == 0
        fmt_label = row_even_label if is_even else row_odd_label
        fmt_val = row_even_val if is_even else row_odd_val
        metric_label = str(row.get("Métrica", ""))
        worksheet.write(row_idx, 0, METRIC_LABELS.get(metric_label, metric_label), fmt_label)
        col_idx = 1
        for periodo in periodos_cols:
            worksheet.write(row_idx, col_idx, str(row.get(periodo, "-")), row_latest_val if periodo == periodos_cols[-1] else fmt_val)
            col_idx += 1
        row_idx += 1

    worksheet.freeze_panes(3, 1)
    if df_ano is not None and not df_ano.empty:
        status_rows = _build_evolucao_export_status_rows(
            instituicao=instituicao,
            df_ano=df_ano,
            core_funding_trace_map=core_funding_trace_map,
            carteira_trace_map=carteira_trace_map,
        )
        _write_analytical_status_sheet(workbook, rows=status_rows, sheet_name="status_analitico")
    workbook.close()
    output.seek(0)
    return output


def _gerar_png_tabela_evolucao(
    df_show: pd.DataFrame,
    periodos_cols: list[str],
    marker_presence: Optional[dict[str, bool]] = None,
) -> Optional[bytes]:
    """Renderiza a tabela de evolução (visual) como PNG."""
    if df_show is None or df_show.empty:
        return None

    df_disp = df_show.copy()
    cols = ["Métrica"] + periodos_cols
    df_disp = df_disp[cols]
    df_disp["Métrica"] = df_disp["Métrica"].map(lambda label: METRIC_LABELS.get(label, label))
    df_disp.columns = ["Indicador", *[period_label(period) for period in periodos_cols]]
    marker_presence = marker_presence or {"fallback": False, "unavailable": False}

    n_rows, n_cols = df_disp.shape
    fig_width = min(18, max(8, n_cols * 1.6))
    footer_lines = []
    if marker_presence.get("fallback"):
        footer_lines.append("* fallback analítico explícito")
    if marker_presence.get("unavailable"):
        footer_lines.append("† indisponibilidade com causa identificada")
    footer_extra = 0.38 * len(footer_lines) if footer_lines else 0.0
    fig_height = min(10, max(3, n_rows * 0.5 + footer_extra))
    fig, ax = plt.subplots(figsize=(fig_width, fig_height))
    ax.axis("off")

    table = ax.table(
        cellText=df_disp.values,
        colLabels=df_disp.columns,
        cellLoc="right",
        colLoc="center",
        colWidths=[.34, *[.66 / (n_cols - 1)] * (n_cols - 1)] if n_cols > 1 else [1],
        loc="center",
    )
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1, 1.3)

    for (row, col), cell in table.get_celld().items():
        if row == 0:
            cell.set_facecolor("#EC7000")
            cell.set_text_props(color="white", weight="bold", fontsize=12)
        else:
            if col == 0:
                cell.set_text_props(ha="left")
            cell.set_facecolor("white")
            if col == n_cols - 1:
                cell.set_text_props(weight="bold")

    if footer_lines:
        fig.subplots_adjust(bottom=min(0.18, 0.08 + 0.04 * len(footer_lines)))
        fig.text(
            0.01,
            0.01,
            " | ".join(footer_lines) + ". Consulte o export analítico para a origem detalhada.",
            ha="left",
            va="bottom",
            fontsize=8.0,
            color="#444444",
        )

    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


def _mapear_colunas_capital(df_capital: pd.DataFrame):
    mapa_colunas_capital = {
        'Capital Principal': ['Capital Principal', 'Capital Principal para Comparação com RWA (a)'],
        'Capital Complementar': ['Capital Complementar', 'Capital Complementar (b)'],
        'Capital Nível II': ['Capital Nível II', 'Capital Nível II (d)'],
        'RWA Total': ['RWA Total', 'Ativos Ponderados pelo Risco (RWA) (j) = (f) + (g) + (h) + (i)', 'Ativos Ponderados pelo Risco (RWA) (j)', 'Ativos Ponderados pelo Risco (RWA) (i) = (f) + (g) + (h)', 'Ativos Ponderados pelo Risco (RWA) (i)', 'RWA'],
        'Índice de Basileia Capital': ['Índice de Basileia Capital', 'Índice de Basileia (n) = (e) / (j)', 'Índice de Basileia (m) = (e) / (i)', 'Índice de Basileia'],
    }
    colunas_encontradas = {}
    colunas_faltantes = []
    for nome_padrao, alternativas in mapa_colunas_capital.items():
        encontrada = None
        for alt in alternativas:
            if alt in df_capital.columns:
                encontrada = alt
                break
        if encontrada:
            colunas_encontradas[nome_padrao] = encontrada
        else:
            colunas_faltantes.append(nome_padrao)
    colunas_composicao = ['Capital Principal', 'Capital Complementar', 'Capital Nível II', 'RWA Total']
    faltantes_composicao = [c for c in colunas_composicao if c in colunas_faltantes]
    tem_indice_basileia_precalc = 'Índice de Basileia Capital' in colunas_encontradas
    return colunas_encontradas, colunas_faltantes, faltantes_composicao, tem_indice_basileia_precalc


def _preparar_df_capital_base(periodos_filter: Optional[tuple] = None) -> pd.DataFrame:
    dados_capital = st.session_state.get('dados_capital')
    if not dados_capital:
        cache_token = _cache_version_token("capital")
        alias_sig = _alias_signature_cache_key()
        dados_capital = _carregar_dados_capital_preparados(cache_token, alias_sig)
        if dados_capital:
            st.session_state['dados_capital'] = dados_capital
            st.session_state['capital_cache_fonte'] = 'local (cache preparado)'

    if not dados_capital:
        return pd.DataFrame()

    periodos_set = {str(periodo) for periodo in (periodos_filter or ()) if periodo is not None}
    if periodos_set:
        dados_capital = {
            periodo: df_periodo
            for periodo, df_periodo in dados_capital.items()
            if str(periodo) in periodos_set
        }
        if not dados_capital:
            return pd.DataFrame()

    dados_periodos = st.session_state.get('dados_periodos')
    if not dados_periodos:
        principal_token = _cache_version_token("principal")
        alias_sig = _alias_signature_cache_key()
        dados_periodos = _carregar_dados_periodos_preparados(principal_token, alias_sig)
        if dados_periodos:
            st.session_state['dados_periodos'] = dados_periodos
    if dados_periodos and periodos_set:
        dados_periodos = {
            periodo: df_periodo
            for periodo, df_periodo in dados_periodos.items()
            if str(periodo) in periodos_set
        }

    df_capital = pd.concat(dados_capital.values(), ignore_index=True)
    df_capital = normalizar_colunas_capital(df_capital)
    dict_aliases = st.session_state.get('dict_aliases', {})
    df_aliases = st.session_state.get('df_aliases', None)
    df_capital = resolver_nomes_instituicoes_capital(df_capital, dict_aliases, df_aliases, dados_periodos)
    return df_capital


@revision_cache_data(ttl=3600, show_spinner=False)
def _construir_indices_capital_unificados(capital_token: str, alias_sig: tuple) -> pd.DataFrame:
    """Fonte única de índices de capital (CET1, T1 e Basileia Total) para Evolução e Rankings."""
    df_componentes = _construir_componentes_capital_rankings(capital_token, alias_sig)
    if df_componentes is None or df_componentes.empty:
        return pd.DataFrame(columns=[
            "Período",
            "Instituição",
            "Índice de Capital Principal (CET1)",
            "Índice de Capital T1 (%)",
            "Índice de Basileia Total (%)",
        ])

    colunas = [
        "Período",
        "Instituição",
        "Índice de Capital Principal (CET1)",
        "Índice de Capital T1 (%)",
        "Índice de Basileia Total (%)",
    ]
    return df_componentes[colunas].copy()


@st.cache_resource(show_spinner=False)
def _construir_componentes_capital_rankings(capital_token: str, alias_sig: tuple) -> pd.DataFrame:
    """Pré-calcula componentes de capital para Rankings sem recalcular no render."""
    _ = (capital_token, alias_sig)
    df_capital = _preparar_df_capital_base()
    return _calcular_componentes_capital_rankings_df(df_capital)


def _calcular_componentes_capital_rankings_df(df_capital: pd.DataFrame) -> pd.DataFrame:
    if df_capital is None or df_capital.empty:
        return pd.DataFrame(columns=[
            "Período",
            "Instituição",
            "Capital Principal",
            "Capital Complementar",
            "Capital Nível II",
            "RWA Total",
            "Índice de Capital Principal (CET1)",
            "Índice de Capital T1 (%)",
            "Índice de Basileia Total (%)",
            "CET1 (%)",
            "AT1 (%)",
            "T2 (%)",
            "Índice de Basileia Total (%)_display",
        ])

    colunas_encontradas, _, _, _ = _mapear_colunas_capital(df_capital)
    col_capital_principal = colunas_encontradas.get("Capital Principal")
    col_capital_complementar = colunas_encontradas.get("Capital Complementar")
    col_capital_n2 = colunas_encontradas.get("Capital Nível II")
    col_rwa = colunas_encontradas.get("RWA Total")
    col_basileia_precalc = colunas_encontradas.get("Índice de Basileia Capital")

    if not all([col_capital_principal, col_rwa]):
        return pd.DataFrame(columns=[
            "Período",
            "Instituição",
            "Capital Principal",
            "Capital Complementar",
            "Capital Nível II",
            "RWA Total",
            "Índice de Capital Principal (CET1)",
            "Índice de Capital T1 (%)",
            "Índice de Basileia Total (%)",
            "CET1 (%)",
            "AT1 (%)",
            "T2 (%)",
            "Índice de Basileia Total (%)_display",
        ])

    principal = pd.to_numeric(df_capital[col_capital_principal], errors="coerce")
    complementar = (
        pd.to_numeric(df_capital[col_capital_complementar], errors="coerce")
        if col_capital_complementar and col_capital_complementar in df_capital.columns
        else pd.Series(0.0, index=df_capital.index)
    )
    capital_n2 = (
        pd.to_numeric(df_capital[col_capital_n2], errors="coerce")
        if col_capital_n2 and col_capital_n2 in df_capital.columns
        else pd.Series(0.0, index=df_capital.index)
    )
    rwa = pd.to_numeric(df_capital[col_rwa], errors="coerce").replace(0, np.nan)

    df_idx = df_capital[["Período", "Instituição"]].copy()
    df_idx["Capital Principal"] = principal
    df_idx["Capital Complementar"] = complementar.fillna(0.0)
    df_idx["Capital Nível II"] = capital_n2.fillna(0.0)
    df_idx["RWA Total"] = rwa
    df_idx["Índice de Capital Principal (CET1)"] = principal / rwa
    df_idx["Índice de Capital T1 (%)"] = (principal + complementar.fillna(0.0)) / rwa
    df_idx["Índice de Basileia Total (%)"] = (
        principal + complementar.fillna(0.0) + capital_n2.fillna(0.0)
    ) / rwa

    if col_basileia_precalc and col_basileia_precalc in df_capital.columns:
        bas_pre = _normalizar_indice_para_decimal(pd.to_numeric(df_capital[col_basileia_precalc], errors="coerce"))
        df_idx["Índice de Basileia Total (%)"] = df_idx["Índice de Basileia Total (%)"].combine_first(bas_pre)

    df_idx["CET1 (%)"] = df_idx["Índice de Capital Principal (CET1)"] * 100
    df_idx["AT1 (%)"] = (
        pd.to_numeric(df_idx["Capital Complementar"], errors="coerce")
        / pd.to_numeric(df_idx["RWA Total"], errors="coerce").replace(0, np.nan)
    ) * 100
    df_idx["T2 (%)"] = (
        pd.to_numeric(df_idx["Capital Nível II"], errors="coerce")
        / pd.to_numeric(df_idx["RWA Total"], errors="coerce").replace(0, np.nan)
    ) * 100
    df_idx["Índice de Basileia Total (%)_display"] = df_idx["Índice de Basileia Total (%)"] * 100

    df_idx = (
        df_idx.sort_values(["Período", "Instituição"])
        .groupby(["Período", "Instituição"], as_index=False)
        .agg({
            "Capital Principal": "last",
            "Capital Complementar": "last",
            "Capital Nível II": "last",
            "RWA Total": "last",
            "Índice de Capital Principal (CET1)": "last",
            "Índice de Capital T1 (%)": "last",
            "Índice de Basileia Total (%)": "last",
            "CET1 (%)": "last",
            "AT1 (%)": "last",
            "T2 (%)": "last",
            "Índice de Basileia Total (%)_display": "last",
        })
    )
    return df_idx


@revision_cache_data(ttl=3600, show_spinner=False)
def _construir_componentes_capital_rankings_slice(
    capital_token: str,
    alias_sig: tuple,
    periodos_filter: tuple,
) -> pd.DataFrame:
    """Pré-calcula apenas os períodos necessários para a aba Rankings."""
    _ = (capital_token, alias_sig)
    df_capital = _preparar_df_capital_base(periodos_filter=periodos_filter)
    return _calcular_componentes_capital_rankings_df(df_capital)


@revision_cache_data(ttl=3600, show_spinner=False)
def _construir_indices_capital_unificados_slice(
    capital_token: str,
    alias_sig: tuple,
    periodos_filter: tuple,
) -> pd.DataFrame:
    """Fonte fatiada de índices de capital para telas que não precisam do histórico completo."""
    df_componentes = _construir_componentes_capital_rankings_slice(
        capital_token,
        alias_sig,
        tuple(periodos_filter or ()),
    )
    colunas = [
        "Período",
        "Instituição",
        "Índice de Capital Principal (CET1)",
        "Índice de Capital T1 (%)",
        "Índice de Basileia Total (%)",
    ]
    if df_componentes is None or df_componentes.empty:
        return pd.DataFrame(columns=colunas)
    return df_componentes[colunas].copy()


@revision_cache_data(ttl=3600, show_spinner=False)
def _construir_componentes_capital_instituicao_slice(
    capital_token: str,
    alias_sig: tuple,
    periodos_filter: tuple,
    instituicao: str,
) -> pd.DataFrame:
    """Pré-calcula capital apenas para uma IF/períodos, evitando canonicalizar a base inteira."""
    _ = (capital_token, alias_sig)
    if not instituicao:
        return _calcular_componentes_capital_rankings_df(pd.DataFrame())

    dados_capital = _carregar_dados_capital_preparados(capital_token, alias_sig)
    if not dados_capital:
        return _calcular_componentes_capital_rankings_df(pd.DataFrame())

    periodos_set = {str(periodo) for periodo in (periodos_filter or ()) if periodo is not None}
    instituicao_str = str(instituicao)
    frames_exatos = []
    frames_para_resolver = []

    for periodo, df_periodo in dados_capital.items():
        if periodos_set and str(periodo) not in periodos_set:
            continue
        if df_periodo is None or df_periodo.empty or "Instituição" not in df_periodo.columns:
            continue

        serie_inst = df_periodo["Instituição"].astype(str)
        mask_exata = serie_inst.eq(instituicao_str)
        if mask_exata.any():
            df_slice = df_periodo.loc[mask_exata].copy()
            df_slice["Instituição"] = instituicao_str
            frames_exatos.append(df_slice)
        else:
            frames_para_resolver.append(df_periodo.copy())

    frames = []
    if frames_exatos:
        frames.append(pd.concat(frames_exatos, ignore_index=True))

    if frames_para_resolver:
        df_fallback = pd.concat(frames_para_resolver, ignore_index=True)
        df_fallback = normalizar_colunas_capital(df_fallback)
        dados_periodos = st.session_state.get("dados_periodos")
        if not dados_periodos:
            principal_token = _cache_version_token("principal")
            dados_periodos = _carregar_dados_periodos_preparados(principal_token, alias_sig)
        if dados_periodos and periodos_set:
            dados_periodos = {
                periodo: df_periodo
                for periodo, df_periodo in dados_periodos.items()
                if str(periodo) in periodos_set
            }
        df_fallback = resolver_nomes_instituicoes_capital(
            df_fallback,
            st.session_state.get("dict_aliases", {}),
            st.session_state.get("df_aliases", None),
            dados_periodos,
        )
        df_fallback = df_fallback[df_fallback["Instituição"].astype(str).eq(instituicao_str)].copy()
        if not df_fallback.empty:
            frames.append(df_fallback)

    if not frames:
        return _calcular_componentes_capital_rankings_df(pd.DataFrame())

    df_capital = normalizar_colunas_capital(pd.concat(frames, ignore_index=True))
    return _calcular_componentes_capital_rankings_df(df_capital)


@revision_cache_data(ttl=3600, show_spinner=False)
def _construir_indices_capital_instituicao_slice(
    capital_token: str,
    alias_sig: tuple,
    periodos_filter: tuple,
    instituicao: str,
) -> pd.DataFrame:
    """Fonte fatiada de índices de capital para uma instituição."""
    df_componentes = _construir_componentes_capital_instituicao_slice(
        capital_token,
        alias_sig,
        tuple(periodos_filter or ()),
        instituicao,
    )
    colunas = [
        "Período",
        "Instituição",
        "Índice de Capital Principal (CET1)",
        "Índice de Capital T1 (%)",
        "Índice de Basileia Total (%)",
    ]
    if df_componentes is None or df_componentes.empty:
        return pd.DataFrame(columns=colunas)
    return df_componentes[colunas].copy()


def normalizar_periodo_chave(periodo: str) -> str:
    if periodo is None:
        return ""
    periodo_str = str(periodo)
    if "/" in periodo_str:
        return periodo_str
    if periodo_str.isdigit() and len(periodo_str) == 6:
        return f"{periodo_str[4:6]}/{periodo_str[:4]}"
    if periodo_str.isdigit() and len(periodo_str) == 5:
        return f"0{periodo_str[3:5]}/{periodo_str[:4]}"
    return periodo_str


def _periodo_para_ano_trimestre(periodo: str) -> Optional[tuple[int, int]]:
    if periodo is None:
        return None
    parsed = _parse_periodo(str(periodo))
    if parsed:
        parte, ano, _ = parsed
        return int(ano), _parte_periodo_para_trimestre_idx(parte)

    periodo_str = str(periodo).strip()
    match_mes = re.match(r"^(\d{1,2})\/(\d{4})$", periodo_str)
    if not match_mes:
        return None
    mes = int(match_mes.group(1))
    ano = int(match_mes.group(2))
    if 1 <= mes <= 3:
        tri = 1
    elif 4 <= mes <= 6:
        tri = 2
    elif 7 <= mes <= 9:
        tri = 3
    elif 10 <= mes <= 12:
        tri = 4
    else:
        return None
    return ano, tri


def _periodos_equivalentes(periodo_a: str, periodo_b: str) -> bool:
    chave_a = _periodo_para_ano_trimestre(periodo_a)
    chave_b = _periodo_para_ano_trimestre(periodo_b)
    if chave_a and chave_b:
        return chave_a == chave_b
    return normalizar_periodo_chave(periodo_a) == normalizar_periodo_chave(periodo_b)


@st.cache_resource(show_spinner=False)
def _carregar_logo_base64(logo_path: str, target_width: int = 200) -> str:
    """Carrega e processa o logo uma única vez, retornando base64.

    Usa cache_resource para manter em memória entre reruns.
    """
    _perf_start("carregar_logo")
    if not os.path.exists(logo_path):
        print(_perf_log("carregar_logo"))
        return ""

    logo_image = PILImage.open(logo_path)
    if logo_image.width < target_width:
        ratio = target_width / logo_image.width
        new_height = int(logo_image.height * ratio)
        logo_image = logo_image.resize((target_width, new_height), PILImage.LANCZOS)
    buffer = BytesIO()
    logo_image.save(buffer, format="PNG", optimize=True)
    logo_base64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
    print(_perf_log("carregar_logo"))
    return logo_base64


def _popover_exportar(chave: str, arquivos: list[tuple[str, Callable[[], bytes], str, str]]) -> None:
    """Popover "Exportar" alinhado à direita; cada arquivo é gerado só no clique.

    arquivos: (rótulo, gerador, nome do arquivo, mime).
    """
    with st.container(horizontal=True, key=f"{chave}_exportar"):
        st.space("stretch")
        with st.popover("Exportar", icon=":material/download:", type="tertiary"):
            for i, (rotulo, gerador, nome, mime) in enumerate(arquivos):
                st.download_button(rotulo, data=gerador, file_name=nome, mime=mime,
                                   key=f"{chave}_dl_{i}", on_click="ignore", width="stretch")


@revision_cache_data(ttl=900, show_spinner=False)
def _get_peers_filters_context(critical_token: str) -> dict:
    """Retorna bancos/períodos da aba Peers a partir do cache curado final."""
    _ = critical_token
    return load_critical_screens_filters_context(base_dir=APP_DIR)


PEERS_INDIVIDUAL_MIN_PERIODS = 13


def _peers_individual_cache_matches_release(
    df: Optional[pd.DataFrame],
    *,
    expected_period_count: int = 0,
    expected_record_count: int = 0,
) -> bool:
    """Confirma que o cache local corresponde ao bundle individual curado."""
    if df is None or df.empty or not {"CodInst", "Instituição", "Período"}.issubset(df.columns):
        return False
    minimum_periods = max(PEERS_INDIVIDUAL_MIN_PERIODS, int(expected_period_count or 0))
    if int(df["Período"].dropna().astype(str).nunique()) < minimum_periods:
        return False
    if expected_record_count and len(df) != int(expected_record_count):
        return False
    from utils.ifdata_cache.institution_registry import validate_institution_names
    return validate_institution_names(df)[0]


def _download_peers_individual_curated_cache(
    *,
    expected_period_count: int,
    expected_record_count: int,
) -> tuple[Optional[pd.DataFrame], str]:
    """Baixa o asset imutável usado por Peers sem herdar tag legado do runtime."""
    from utils.ifdata_cache.official_store import get_official_read_snapshot, OfficialReadOnlyError
    if get_official_read_snapshot() is not None:
        raise OfficialReadOnlyError("A revisão oficial não admite download de Peers individuais")
    asset_url = f"{_PEERS_INDIVIDUAL_RELEASE_BASE_URL}/principal_individual_dados.parquet"
    last_error = "download não iniciado"
    for tentativa in range(3):
        try:
            response = requests.get(
                asset_url,
                params={"cache_bust": f"peers-individual-{time.time_ns()}"},
                timeout=120,
                headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
            )
            response.raise_for_status()
            remote_df = pd.read_parquet(io.BytesIO(response.content))
            if _peers_individual_cache_matches_release(
                remote_df,
                expected_period_count=expected_period_count,
                expected_record_count=expected_record_count,
            ):
                return remote_df, ""
            period_count = int(remote_df["Período"].nunique()) if "Período" in remote_df.columns else 0
            last_error = f"asset reprovado: {len(remote_df)} registros/{period_count} períodos"
        except Exception as exc:
            last_error = str(exc)
        if tentativa < 2:
            time.sleep(1.0)
    return None, last_error


@revision_cache_data(ttl=60, show_spinner=False)
def _get_peers_individual_filters_context(
    principal_individual_token: str,
    release_token: str = "",
    expected_period_count: int = 0,
    expected_record_count: int = 0,
) -> dict:
    """Retorna bancos/períodos da base individual para Peers."""
    _ = (principal_individual_token, release_token)
    manager = get_cache_manager()
    cache = manager.get_cache("principal_individual") if manager else None
    from utils.ifdata_cache.official_store import get_official_read_snapshot
    official = get_official_read_snapshot()
    if official is not None and cache is not None and not cache.existe():
        return {"bancos_todos": (), "periodos_disponiveis": (), "nome_para_codinsts": {},
                "codinst_para_nome": {}, "erro": "Cache individual não incluído na revisão oficial"}
    if cache is None:
        return {
            "bancos_todos": (),
            "periodos_disponiveis": (),
            "nome_para_codinsts": {},
            "codinst_para_nome": {},
        }

    if official is not None:
        info = cache.get_info()
        expected_period_count = int(info.get("total_periodos") or len(info.get("periodos") or []))
        expected_record_count = int(info.get("total_registros") or 0)
    df = None
    if cache.arquivo_dados.exists():
        try:
            import pyarrow.dataset as ds

            dataset = ds.dataset(cache.arquivo_dados, format="parquet")
            schema_names = {str(name) for name in dataset.schema.names}
            cols = [col for col in ("CodInst", "Instituição", "Período") if col in schema_names]
            if cols:
                df = dataset.to_table(columns=cols).to_pandas()
        except Exception:
            df = None

    force_release_refresh = df is not None and not _peers_individual_cache_matches_release(
        df,
        expected_period_count=expected_period_count,
        expected_record_count=expected_record_count,
    )
    if force_release_refresh:
        if official is not None:
            return {"bancos_todos": (), "periodos_disponiveis": (), "nome_para_codinsts": {},
                    "codinst_para_nome": {}, "erro": "Cache individual oficial reprovado no controle de identidade/cobertura"}
        df = None
        remote_df, remote_error = _download_peers_individual_curated_cache(
            expected_period_count=expected_period_count,
            expected_record_count=expected_record_count,
        )
        if remote_df is None:
            return {
                "bancos_todos": (),
                "periodos_disponiveis": (),
                "nome_para_codinsts": {},
                "codinst_para_nome": {},
                "erro": f"{_EXPECTED_CACHE_RELEASE_TAG}: {remote_error}",
            }
        cache.salvar_local(remote_df, fonte=f"github_releases:{_EXPECTED_CACHE_RELEASE_TAG}")
        df = remote_df.loc[:, ["CodInst", "Instituição", "Período"]].copy()

    if df is None:
        resultado = cache.carregar_local()
        if not resultado.sucesso:
            resultado = manager.carregar("principal_individual")
        if not resultado.sucesso or resultado.dados is None or resultado.dados.empty:
            return {
                "bancos_todos": (),
                "periodos_disponiveis": (),
                "nome_para_codinsts": {},
                "codinst_para_nome": {},
                "erro": f"{resultado.fonte}: {resultado.mensagem}",
            }
        cols = [col for col in ("CodInst", "Instituição", "Período") if col in resultado.dados.columns]
        if not cols:
            return {
                "bancos_todos": (),
                "periodos_disponiveis": (),
                "nome_para_codinsts": {},
                "codinst_para_nome": {},
            }
        df = resultado.dados.loc[:, cols].copy()
        if not _peers_individual_cache_matches_release(
            df,
            expected_period_count=expected_period_count,
            expected_record_count=expected_record_count,
        ):
            if official is not None:
                return {"bancos_todos": (), "periodos_disponiveis": (), "nome_para_codinsts": {},
                        "codinst_para_nome": {}, "erro": "Cache individual oficial reprovado no controle de identidade/cobertura"}
            remote_df, remote_error = _download_peers_individual_curated_cache(
                expected_period_count=expected_period_count,
                expected_record_count=expected_record_count,
            )
            if remote_df is None:
                return {
                    "bancos_todos": (),
                    "periodos_disponiveis": (),
                    "nome_para_codinsts": {},
                    "codinst_para_nome": {},
                    "erro": f"{_EXPECTED_CACHE_RELEASE_TAG}: {remote_error}",
                }
            cache.salvar_local(remote_df, fonte=f"github_releases:{_EXPECTED_CACHE_RELEASE_TAG}")
            df = remote_df.loc[:, ["CodInst", "Instituição", "Período"]].copy()

    df = stabilize_institution_names_by_code(df)
    periodos = tuple(sorted(df["Período"].dropna().astype(str).unique().tolist())) if "Período" in df.columns else ()
    nome_para_codinsts: dict[str, tuple[str, ...]] = {}
    codinst_para_nome: dict[str, str] = {}
    if {"CodInst", "Instituição"}.issubset(df.columns):
        pares = df[["CodInst", "Instituição"]].dropna().drop_duplicates().copy()
        pares["CodInst"] = pares["CodInst"].map(normalize_institution_code)
        pares["Instituição"] = pares["Instituição"].astype(str).str.strip()
        pares = pares[pares["CodInst"].astype(bool) & pares["Instituição"].astype(bool)]
        codigos_por_nome = pares.groupby("Instituição")["CodInst"].nunique()
        nomes_duplicados = set(codigos_por_nome[codigos_por_nome > 1].index.astype(str))
        pares["Rótulo"] = pares.apply(
            lambda row: (
                f"{row['Instituição']} (CodInst {row['CodInst']})"
                if str(row["Instituição"]) in nomes_duplicados
                else str(row["Instituição"])
            ),
            axis=1,
        )
        codinst_para_nome = dict(zip(pares["CodInst"], pares["Rótulo"]))
        nome_para_codinsts = {
            str(nome): tuple(sorted(grupo["CodInst"].astype(str).unique().tolist()))
            for nome, grupo in pares.groupby("Rótulo", sort=True)
        }
    bancos = tuple(sorted(nome_para_codinsts)) if nome_para_codinsts else (
        tuple(sorted(df["Instituição"].dropna().astype(str).unique().tolist()))
        if "Instituição" in df.columns
        else ()
    )
    return {
        "bancos_todos": bancos,
        "periodos_disponiveis": periodos,
        "nome_para_codinsts": nome_para_codinsts,
        "codinst_para_nome": codinst_para_nome,
    }


def _periodos_do_parquet_cache(cache_obj) -> tuple[str, ...]:
    """Períodos existentes no parquet de um cache (fonte de verdade).

    Delega para `tabs.rankings_data`; ver lá a justificativa de não usar o
    `metadata.json`, que é reescrito a cada download ou extração parcial.
    """
    return rankings_data.periodos_do_parquet(cache_obj)


def _cobertura_cache(nome_cache: str) -> dict:
    """Cobertura real de um cache em disco: períodos, registros e origem."""
    manager = get_cache_manager()
    cache_obj = manager.get_cache(nome_cache) if manager else None
    return rankings_data.cobertura_do_cache(nome_cache, cache_obj)


def _rankings_diagnostico_fontes(periodos_pedidos: Optional[tuple] = None) -> pd.DataFrame:
    """Tabela de diagnóstico das fontes que alimentam a aba Rankings."""
    pedidos = tuple(str(p) for p in (periodos_pedidos or ()) if p)
    linhas = []
    for nome in ("principal", "capital", "derived_metrics"):
        info = _cobertura_cache(nome)
        ausentes = [p for p in pedidos if p not in info["periodos"]]
        linhas.append({
            "Cache": nome,
            "Arquivo": "presente" if info["existe"] else "ausente",
            "Registros": info["total_registros"] if info["total_registros"] is not None else "—",
            "Períodos": info["total_periodos"],
            "Mais recente": periodo_para_exibicao(info["periodo_mais_recente"]) if info["periodo_mais_recente"] else "—",
            "Pedidos ausentes": ", ".join(periodo_para_exibicao(p) for p in ausentes) or "—",
            "Atualizado em": info["atualizado_em"],
        })
    return pd.DataFrame(linhas)


@revision_cache_data(ttl=900, show_spinner=False)
def _get_rankings_filters_context(principal_token: str, alias_sig: tuple) -> dict:
    """Retorna períodos para filtros da aba Rankings sem concatenar dataframe completo."""
    _ = alias_sig
    manager = get_cache_manager()
    cache_principal = manager.get_cache("principal") if manager else None

    # Fonte de verdade é o parquet; o metadata entra apenas como fallback.
    periodos_parquet = _periodos_do_parquet_cache(cache_principal)
    if periodos_parquet:
        return {"periodos_disponiveis": periodos_parquet}

    metadata = _load_cache_metadata(cache_principal)
    periodos_metadata = metadata.get("periodos") or []
    if periodos_metadata:
        periodos_disponiveis = tuple(sorted({str(periodo) for periodo in periodos_metadata if str(periodo).strip()}))
        return {
            "periodos_disponiveis": periodos_disponiveis,
        }

    dados_periodos = _carregar_dados_periodos_preparados(principal_token, alias_sig)
    if not dados_periodos:
        return {"periodos_disponiveis": []}

    periodos_disponiveis = []
    for periodo in dados_periodos:
        periodos_disponiveis.append(str(periodo))

    return {
        "periodos_disponiveis": tuple(sorted(set(periodos_disponiveis))),
    }


@revision_cache_data(ttl=900, show_spinner=False)
def _get_evolucao_filters_context(principal_token: str, alias_sig: tuple) -> dict:
    # [CHANGE] Data: 2026-04-05 | Aba: Evolução | Prioridade: P1
    # Motivo: a aba concatenava a base analítica inteira antes mesmo de montar os filtros.
    # Solução: contexto leve com apenas instituições e períodos válidos.
    # Impacto: reduz tempo até o menu ficar utilizável; sem alterar cálculos financeiros.
    # Testado em: py_compile e medição direta do contexto leve.
    """Retorna instituições e períodos válidos da aba Evolução sem concatenar a base inteira."""
    dados_periodos = _carregar_dados_periodos_preparados(principal_token, alias_sig)
    if not dados_periodos:
        return {"instituicoes": (), "periodos_validos": ()}

    instituicoes = set()
    periodos_validos = []
    for periodo, df_periodo in dados_periodos.items():
        parsed = _parse_periodo(str(periodo))
        if parsed:
            parte, ano, _ = parsed
            tri = _parte_periodo_para_trimestre_idx(parte)
            if tri is not None:
                periodos_validos.append((str(periodo), int(ano), int(tri)))

        if df_periodo is None or df_periodo.empty or "Instituição" not in df_periodo.columns:
            continue
        instituicoes.update(df_periodo["Instituição"].dropna().astype(str).unique().tolist())

    periodos_validos = tuple(sorted(set(periodos_validos), key=lambda item: (item[1], item[2], item[0])))
    return {
        "instituicoes": tuple(sorted(instituicoes)),
        "periodos_validos": periodos_validos,
    }


@revision_cache_data(ttl=900, show_spinner=False)
def _get_evolucao_instituicao_base_df(
    principal_token: str,
    alias_sig: tuple,
    instituicao: str,
    periodos_filter: tuple,
) -> pd.DataFrame:
    # [CHANGE] Data: 2026-04-05 | Aba: Evolução | Prioridade: P1
    # Motivo: a troca de IF recalculava/concatenava dados de todas as instituições.
    # Solução: carregar só a série da instituição/períodos selecionados.
    # Impacto: reduz custo de troca de IF; sem alterar fórmulas nem memória de cálculo.
    # Testado em: py_compile e medição direta do slice por instituição.
    """Carrega apenas a série necessária da instituição selecionada para a aba Evolução."""
    dados_periodos = _carregar_dados_periodos_preparados(principal_token, alias_sig)
    if not dados_periodos or not instituicao:
        return pd.DataFrame()

    periodos_set = {str(p) for p in periodos_filter if p is not None}
    frames = []
    for periodo, df_periodo in dados_periodos.items():
        if periodos_set and str(periodo) not in periodos_set:
            continue
        if df_periodo is None or df_periodo.empty or "Instituição" not in df_periodo.columns:
            continue
        df_slice = df_periodo[df_periodo["Instituição"].astype(str) == str(instituicao)].copy()
        if not df_slice.empty:
            frames.append(df_slice)

    if not frames:
        return pd.DataFrame()

    result = pd.concat(frames, ignore_index=True)
    result = _normalizar_lucro_liquido(result.copy())
    result = _recalcular_roe_anualizado_df(result)
    result = _recalcular_roe_trimestral_df(result)
    return result


RANKINGS_FAMILY_PRINCIPAL_PREPARED = frozenset(
    {
        "Ativo Total",
        "Carteira de Crédito*",
        "Core Funding*",
        "Patrimônio Líquido",
    }
)
# Indicadores servidos pela camada curada (critical_screens), já materializada
# offline com Carteira de Crédito*/Core Funding* resolvidos. Evita reexecutar o
# enriquecimento Rel. 2/Rel. 3 dentro do request — mesmo padrão de Snapshot/Peers.
RANKINGS_FAMILY_CURATED = frozenset(
    {
        "Carteira de Crédito*",
        "Core Funding*",
    }
)
RANKINGS_CURATED_COLUNAS = (
    "Ativo Total",
    "Patrimônio Líquido",
    "Carteira de Crédito*",
    "Carteira de Crédito Bruta",
    "Core Funding*",
    "Core Funding",
)
RANKINGS_FAMILY_CAPITAL_PREPARED = frozenset(
    {
        "Índice de Capital Principal (CET1)",
        "Índice de Capital T1 (%)",
        "Índice de Basileia Total (%)",
    }
)
RANKINGS_FAMILY_ANALYTICAL = frozenset(
    {
        "Lucro Líquido Trimestral",
        "ROE Trim. Anualizado (%)",
    }
)
RANKINGS_FAMILY_PRINCIPAL_LIGHT = frozenset(
    {
        "Ativo Total",
        "Patrimônio Líquido",
        # As métricas derivadas vêm prontas do cache derivado: do principal só precisam
        # de Instituição/Período/Ativo Total (pool). Não passam pelo enriquecimento Rel. 2.
        METRIC_CUSTO_CREDITO,
        METRIC_CUSTO_CREDITO_RECEITA,
        METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA,
    }
)
# Indicadores que exigem enriquecimento com o cache `derived_metrics`
# (DRE Rel. 4 para as razões de custo; Rel. 16 para ativos problemáticos).
RANKINGS_FAMILY_DERIVED = frozenset(
    {
        METRIC_CUSTO_CREDITO,
        METRIC_CUSTO_CREDITO_RECEITA,
        METRIC_ATIVOS_PROBLEMATICOS_CARTEIRA,
    }
)


def _rankings_periodos_selecionados(periodos_selecionados: Sequence[str]) -> tuple[str, ...]:
    return tuple(sorted({str(periodo) for periodo in periodos_selecionados if periodo}))


def _rankings_principal_cache_disponivel() -> bool:
    """Indica se Rankings consegue montar filtros sem materializar a base principal."""
    manager = get_cache_manager()
    cache_principal = manager.get_cache("principal") if manager else None
    if cache_principal is None:
        return False
    arquivo_leitura = getattr(cache_principal, "read_data_file", cache_principal.arquivo_dados)
    return bool(arquivo_leitura.exists() or cache_principal.arquivo_dados_pickle.exists())


def _rankings_periodo_mesma_representacao(periodo: str, tri_idx: int) -> Optional[str]:
    parsed = _parse_periodo(periodo)
    if not parsed:
        return None
    parte_txt = str(parsed[0]).strip()
    if parte_txt in {"03", "06", "09", "12"}:
        tri_para_parte = {1: 3, 2: 6, 3: 9, 4: 12}
    else:
        tri_para_parte = {1: 1, 2: 2, 3: 3, 4: 4}
    novo_parte = tri_para_parte.get(tri_idx)
    if novo_parte is None:
        return None
    return _periodo_mesma_estrutura(periodo, novo_parte)


def _expandir_periodos_evolucao_calculo(periodos_exibicao: Sequence[str]) -> tuple[str, ...]:
    """Inclui dependências temporais usadas para LL YTD semestral e ROE."""
    periodos_set = {str(periodo) for periodo in periodos_exibicao if periodo}
    for periodo in list(periodos_set):
        parsed = _parse_periodo(periodo)
        if not parsed:
            continue
        parte, _, _ = parsed
        tri_idx = _parte_periodo_para_trimestre_idx(parte)
        if tri_idx in (3, 4):
            periodo_jun = _rankings_periodo_mesma_representacao(periodo, 2)
            if periodo_jun:
                periodos_set.add(periodo_jun)
        periodo_dez_anterior = _periodo_dez_ano_anterior(periodo)
        if periodo_dez_anterior:
            periodos_set.add(periodo_dez_anterior)
    return tuple(ordenar_periodos(list(periodos_set), reverso=False))


def _rankings_expandir_periodos_analiticos(
    periodos_selecionados: Sequence[str],
    *,
    incluir_prev_dez: bool,
    incluir_contexto_trimestral: bool,
) -> tuple[str, ...]:
    """Expande apenas os períodos realmente exigidos por métricas analíticas.

    - ROE anualizado: precisa de dezembro do ano anterior para PL médio.
    - Lucro trimestral / ROE trimestral: precisam do trimestre-base e, para Jun/Dez,
      também do trimestre imediatamente anterior do mesmo ano para decomposição do YTD.
    """
    periodos_set = set(_rankings_periodos_selecionados(periodos_selecionados))
    for periodo in list(periodos_set):
        if incluir_prev_dez:
            periodo_dez = _periodo_dez_ano_anterior(periodo)
            if periodo_dez:
                periodos_set.add(periodo_dez)

        if not incluir_contexto_trimestral:
            continue

        parsed = _periodo_para_ano_trimestre(periodo)
        tri_idx = parsed[1] if parsed else None
        if tri_idx == 2:
            periodo_aux = _rankings_periodo_mesma_representacao(periodo, 1)
            if periodo_aux:
                periodos_set.add(periodo_aux)
        elif tri_idx == 4:
            periodo_aux = _rankings_periodo_mesma_representacao(periodo, 3)
            if periodo_aux:
                periodos_set.add(periodo_aux)

    return tuple(sorted(periodos_set))


def _rankings_expandir_periodos_ytd_acumulado(
    periodos_selecionados: Sequence[str],
    *,
    incluir_prev_dez: bool,
) -> tuple[str, ...]:
    """Inclui dependências para LL/ROE YTD no regime semestral do IFData."""
    periodos_set = set(_rankings_periodos_selecionados(periodos_selecionados))
    for periodo in list(periodos_set):
        if incluir_prev_dez:
            periodo_dez = _periodo_dez_ano_anterior(periodo)
            if periodo_dez:
                periodos_set.add(periodo_dez)

        parsed = _periodo_para_ano_trimestre(periodo)
        tri_idx = parsed[1] if parsed else None
        if tri_idx in (3, 4):
            periodo_jun = _rankings_periodo_mesma_representacao(periodo, 2)
            if periodo_jun:
                periodos_set.add(periodo_jun)

    return tuple(sorted(periodos_set))


def _resolve_rankings_source_family(indicador_label: str) -> str:
    if indicador_label in RANKINGS_FAMILY_CURATED:
        return "curated"
    if indicador_label in RANKINGS_FAMILY_DERIVED:
        # A métrica vem pronta do cache derivado; do principal só é preciso o
        # recorte leve (Instituição/Período/Ativo Total) usado pelo pool.
        return "principal_prepared"
    if indicador_label in RANKINGS_FAMILY_PRINCIPAL_PREPARED:
        return "principal_prepared"
    if indicador_label in RANKINGS_FAMILY_CAPITAL_PREPARED:
        return "capital_prepared"
    if indicador_label in RANKINGS_FAMILY_ANALYTICAL:
        return "analytical_principal"
    return "analytical_principal"


def _resolve_rankings_source_request(
    grafico_base: str,
    indicador_label: str,
    periodos_resumo: Sequence[str],
    *,
    periodo_tabela: Optional[str] = None,
    modo_tabela: Optional[str] = None,
) -> dict:
    """Resolve a família de dados e os períodos auxiliares necessários para Rankings."""
    if grafico_base == "Tabela":
        periodo_base = periodo_tabela or (periodos_resumo[0] if periodos_resumo else None)
        periodos_base = [periodo_base] if periodo_base else []
        if modo_tabela == "Trimestral":
            return {
                "source_kind": "analytical_with_capital",
                "periodos_filter": _rankings_expandir_periodos_analiticos(
                    periodos_base,
                    incluir_prev_dez=True,
                    incluir_contexto_trimestral=True,
                ),
                "needs_capital": True,
                "needs_derived": False,
                "perf_label": "rankings_df_source_table_trimestral",
            }
        return {
            "source_kind": "analytical_with_capital",
            "periodos_filter": _rankings_expandir_periodos_ytd_acumulado(
                periodos_base,
                incluir_prev_dez=True,
            ),
            "needs_capital": True,
            "needs_derived": False,
            "perf_label": "rankings_df_source_table_acumulado",
        }

    source_family = _resolve_rankings_source_family(indicador_label)
    if indicador_label == "Lucro Líquido Acumulado YTD":
        source_family = "lucro_ytd_fast"
        periodos_filter = _rankings_expandir_periodos_ytd_acumulado(
            periodos_resumo,
            incluir_prev_dez=False,
        )
        perf_label = "rankings_df_source_lucro_ytd_fast"
    elif indicador_label == "ROE Ac. Anualizado (%)":
        source_family = "analytical_principal"
        periodos_filter = _rankings_expandir_periodos_ytd_acumulado(
            periodos_resumo,
            incluir_prev_dez=True,
        )
        perf_label = "rankings_df_source_analytical"
    elif source_family == "principal_prepared":
        if indicador_label in RANKINGS_FAMILY_PRINCIPAL_LIGHT:
            source_family = "principal_light"
            perf_label = "rankings_df_source_principal_light"
        else:
            perf_label = "rankings_df_source_principal_prepared"
        periodos_filter = _rankings_periodos_selecionados(periodos_resumo)
    elif source_family == "curated":
        periodos_filter = _rankings_periodos_selecionados(periodos_resumo)
        perf_label = "rankings_df_source_curated"
    elif source_family == "capital_prepared":
        periodos_filter = _rankings_periodos_selecionados(periodos_resumo)
        perf_label = "rankings_df_source_capital_prepared"
    else:
        periodos_filter = _rankings_expandir_periodos_analiticos(
            periodos_resumo,
            incluir_prev_dez=True,
            incluir_contexto_trimestral=True,
        )
        perf_label = "rankings_df_source_analytical"

    return {
        "source_kind": source_family,
        "periodos_filter": periodos_filter,
        "needs_capital": source_family == "capital_prepared",
        "needs_derived": indicador_label in RANKINGS_FAMILY_DERIVED,
        # Só a métrica selecionada é lida do cache derivado: carregar as três
        # obrigaria a varrer o parquet long inteiro a cada troca de indicador.
        "metricas_derivadas": (
            (indicador_label,) if indicador_label in RANKINGS_FAMILY_DERIVED else ()
        ),
        "perf_label": perf_label,
    }


@revision_cache_data(ttl=900, show_spinner=False)
def _get_analise_base_df(
    principal_token: str,
    alias_sig: tuple,
    capital_mesclado: bool,
    periodos_filter: Optional[tuple] = None,
) -> pd.DataFrame:
    """Base unificada para abas analíticas com dependências explícitas para cache."""
    _ = (principal_token, capital_mesclado)
    dados_periodos = _carregar_dados_periodos_preparados(principal_token, alias_sig)
    if not dados_periodos:
        return pd.DataFrame()

    if periodos_filter is not None:
        periodos_set = {str(p) for p in periodos_filter if p is not None}
        dados_periodos = {
            periodo: df_periodo
            for periodo, df_periodo in dados_periodos.items()
            if str(periodo) in periodos_set
        }

    if not dados_periodos:
        return pd.DataFrame()

    result = pd.concat(dados_periodos.values(), ignore_index=True)
    assert result.shape[0] > 0, "get_analise_base_df retornou vazio"

    if result is None or result.empty:
        return pd.DataFrame()

    result = _normalizar_lucro_liquido(result.copy())
    result = _recalcular_roe_anualizado_df(result)
    result = _recalcular_roe_trimestral_df(result)
    return result


def _get_cache_data_mtime(cache_obj) -> Optional[float]:
    if cache_obj is None:
        return None
    from utils.ifdata_cache.official_store import get_official_read_snapshot
    if get_official_read_snapshot() is not None:
        if not cache_obj.existe():
            return None
        return cache_obj.coherent_read_paths()[0].stat().st_mtime
    arquivo_leitura = getattr(cache_obj, "read_data_file", cache_obj.arquivo_dados)
    if arquivo_leitura.exists():
        return arquivo_leitura.stat().st_mtime
    if cache_obj.arquivo_dados_pickle.exists():
        return cache_obj.arquivo_dados_pickle.stat().st_mtime
    return None


def _load_cache_metadata(cache_obj) -> dict:
    if cache_obj is None:
        return {}
    from utils.ifdata_cache.official_store import get_official_read_snapshot
    if get_official_read_snapshot() is not None:
        if not cache_obj.existe():
            return {}
        return json.loads(cache_obj.coherent_read_paths()[1].read_text(encoding="utf-8"))
    arquivo_metadata = getattr(cache_obj, "read_metadata_file", cache_obj.arquivo_metadata)
    if not arquivo_metadata.exists():
        return {}
    try:
        return json.loads(arquivo_metadata.read_text())
    except Exception:
        return {}


def _derived_cache_cobre_metricas_atuais(cache_derivado) -> bool:
    """Checa se o cache derivado já contém todas as métricas do registro atual.

    Usa o metadata (`denominador_zero_ou_nan` traz uma chave por métrica) para não
    pagar leitura de parquet. Metadata ausente/ilegível é tratado como suficiente:
    o gate de frescor por mtime continua sendo a regra principal.
    """
    metadata = _load_cache_metadata(cache_derivado)
    contadores = (metadata.get("extra") or {}).get("denominador_zero_ou_nan")
    if not isinstance(contadores, dict) or not contadores:
        return True
    return all(metrica in contadores for metrica in DERIVED_METRICS)


def ensure_derived_metrics_cache(
    derived_cache_name: str = "derived_metrics",
    dre_cache_name: str = "dre",
    principal_cache_name: str = "principal",
    ativo_cache_name: Optional[str] = "ativo",
    carteira_instrumentos_cache_name: Optional[str] = "carteira_instrumentos",
) -> Tuple[Optional[object], Optional[str], dict]:
    manager = get_cache_manager()
    cache_derivado = manager.get_cache(derived_cache_name) if manager else None
    if cache_derivado is None:
        return None, "cache de métricas derivadas não configurado", {}

    from utils.ifdata_cache.official_store import get_official_read_snapshot
    if get_official_read_snapshot() is not None:
        info = cache_derivado.get_info()
        if not info.get("existe"):
            return cache_derivado, info.get("erro_metadata") or "cache de métricas derivadas não incluído na revisão oficial", {}
        metadata = _load_cache_metadata(cache_derivado)
        if not _derived_cache_cobre_metricas_atuais(cache_derivado):
            return cache_derivado, "cache de métricas derivadas da revisão oficial não contém todas as métricas atuais", metadata
        return cache_derivado, None, metadata

    mtime_derivado = _get_cache_data_mtime(cache_derivado)
    dre_cache = manager.get_cache(dre_cache_name)
    principal_cache = manager.get_cache(principal_cache_name)
    mtime_dre = _get_cache_data_mtime(dre_cache)
    mtime_principal = _get_cache_data_mtime(principal_cache)
    # Rel. 2 entra na referência de frescor porque alimenta o denominador de
    # Custo de Crédito (%); sem isso a métrica ficaria presa a um cache antigo.
    ativo_cache = manager.get_cache(ativo_cache_name) if (manager and ativo_cache_name) else None
    mtime_ativo = _get_cache_data_mtime(ativo_cache) if ativo_cache is not None else None
    # Rel. 16 entra pelo mesmo motivo: alimenta Ativos Problemáticos / Carteira Total.
    instr_cache = (
        manager.get_cache(carteira_instrumentos_cache_name)
        if (manager and carteira_instrumentos_cache_name)
        else None
    )
    mtime_instr = _get_cache_data_mtime(instr_cache) if instr_cache is not None else None

    precisa_recalcular = True
    if mtime_derivado is not None:
        referencia = max(
            [t for t in [mtime_dre, mtime_principal, mtime_ativo, mtime_instr] if t is not None],
            default=None,
        )
        if referencia is None or mtime_derivado >= referencia:
            precisa_recalcular = False

    if not precisa_recalcular and not _derived_cache_cobre_metricas_atuais(cache_derivado):
        # Cache mais novo que as fontes, porém gerado antes de alguma métrica existir
        # (ex.: asset de release anterior). Recalcula para não exibir N/D silencioso.
        precisa_recalcular = True

    if not precisa_recalcular:
        return cache_derivado, None, _load_cache_metadata(cache_derivado)

    resultado_dre = manager.carregar(dre_cache_name) if manager else None
    if not resultado_dre or not resultado_dre.sucesso or resultado_dre.dados is None:
        msg = resultado_dre.mensagem if resultado_dre else "falha ao carregar DRE"
        return cache_derivado, msg, {}

    resultado_principal = manager.carregar(principal_cache_name) if manager else None
    if not resultado_principal or not resultado_principal.sucesso or resultado_principal.dados is None:
        msg = resultado_principal.mensagem if resultado_principal else "falha ao carregar principal"
        return cache_derivado, msg, {}

    _perf_start("derived_metrics_build")
    resultado_materializacao = materialize_derived_metrics_cache(
        manager=manager,
        derived_cache_name=derived_cache_name,
        dre_cache_name=dre_cache_name,
        principal_cache_name=principal_cache_name,
        ativo_cache_name=ativo_cache_name,
        carteira_instrumentos_cache_name=carteira_instrumentos_cache_name,
        force=True,
    )
    elapsed = _perf_end("derived_metrics_build")
    if not resultado_materializacao.sucesso:
        return cache_derivado, resultado_materializacao.mensagem, {}

    metadata_atual = _load_cache_metadata(cache_derivado)
    extra = metadata_atual.setdefault("extra", {})
    extra["tempo_execucao_s"] = round(elapsed, 3)
    if cache_derivado.arquivo_metadata.exists():
        try:
            cache_derivado.arquivo_metadata.write_text(
                json.dumps(metadata_atual, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass
    return cache_derivado, None, _load_cache_metadata(cache_derivado)


def carregar_metricas_derivadas_slice(periodos=None, instituicoes=None, metricas=None) -> pd.DataFrame:
    cache_derivado, erro, _ = ensure_derived_metrics_cache()
    if cache_derivado is None or erro:
        st.session_state["derived_metrics_last_error"] = erro or "cache derivado indisponível"
        return pd.DataFrame()
    st.session_state.pop("derived_metrics_last_error", None)
    return load_derived_metrics_slice(
        cache_derivado,
        periodos=periodos,
        instituicoes=instituicoes,
        metricas=metricas,
    )


def _df_mem_mb(df: Optional[pd.DataFrame]) -> float:
    if df is None or df.empty:
        return 0.0
    return df.memory_usage(deep=True).sum() / (1024 * 1024)


def anexar_metricas_derivadas_periodo(df_periodo: pd.DataFrame, periodo: str):
    if df_periodo is None or df_periodo.empty:
        return df_periodo, {}
    _perf_start("scatter_derived_load")
    df_derived = carregar_metricas_derivadas_slice(
        periodos=[periodo],
        instituicoes=df_periodo["Instituição"].dropna().unique().tolist(),
        metricas=DERIVED_METRICS,
    )
    tempo = _perf_end("scatter_derived_load")
    if df_derived.empty:
        df_out = df_periodo.copy()
        for metric in DERIVED_METRICS:
            if metric not in df_out.columns:
                df_out[metric] = pd.NA
        return df_out, {"tempo_s": round(tempo, 3), "linhas": 0, "mem_mb": 0.0}
    df_pivot = df_derived.pivot_table(
        index="Instituição",
        columns="Métrica",
        values="Valor",
        aggfunc="first",
        observed=False,
    ).reset_index()
    df_pivot.columns.name = None
    df_out = df_periodo.merge(df_pivot, on="Instituição", how="left")
    for metric in DERIVED_METRICS:
        if metric not in df_out.columns:
            df_out[metric] = pd.NA
    diag = {
        "tempo_s": round(tempo, 3),
        "linhas": len(df_derived),
        "mem_mb": _df_mem_mb(df_derived),
    }
    return df_out, diag


def _scatter_periodos_dependencias_analiticas(periodo: str) -> tuple[str, ...]:
    """Períodos mínimos para LL YTD/trimestral e ROE sem carregar todo o histórico."""
    if not periodo:
        return tuple()
    periodos_set = {str(periodo)}
    parsed = _periodo_para_ano_trimestre(str(periodo))
    tri_idx = parsed[1] if parsed else None

    if tri_idx == 2:
        periodo_aux = _rankings_periodo_mesma_representacao(str(periodo), 1)
        if periodo_aux:
            periodos_set.add(periodo_aux)
    elif tri_idx == 3:
        periodo_aux = _rankings_periodo_mesma_representacao(str(periodo), 2)
        if periodo_aux:
            periodos_set.add(periodo_aux)
    elif tri_idx == 4:
        for tri_aux in (2, 3):
            periodo_aux = _rankings_periodo_mesma_representacao(str(periodo), tri_aux)
            if periodo_aux:
                periodos_set.add(periodo_aux)

    periodo_dez = _periodo_dez_ano_anterior(str(periodo))
    if periodo_dez:
        periodos_set.add(periodo_dez)

    return tuple(ordenar_periodos(list(periodos_set), reverso=False))


def _scatter_principal_columns_from_metadata() -> tuple[str, ...]:
    manager = get_cache_manager()
    cache_principal = manager.get_cache("principal") if manager else None
    metadata = _load_cache_metadata(cache_principal)
    colunas = metadata.get("colunas") or []
    if colunas:
        return tuple(str(col) for col in colunas if col)
    return tuple()


@revision_cache_data(ttl=900, show_spinner=False)
def _get_scatter_filters_context(principal_token: str, alias_sig: tuple) -> dict:
    """Contexto leve de filtros/seletores do Scatter sem carregar ativo/passivo/DRE."""
    _ = (principal_token, alias_sig)
    manager = get_cache_manager()
    cache_principal = manager.get_cache("principal") if manager else None
    metadata = _load_cache_metadata(cache_principal)
    colunas_meta = tuple(str(col) for col in (metadata.get("colunas") or []) if col)
    periodos_meta = tuple(str(p) for p in (metadata.get("periodos") or []) if p)

    df_keys = pd.DataFrame()
    if cache_principal is not None and cache_principal.arquivo_dados.exists():
        try:
            df_keys = pd.read_parquet(cache_principal.arquivo_dados, columns=["Instituição", "Período"])
        except Exception:
            df_keys = pd.DataFrame()

    if df_keys.empty:
        dados_periodos = _carregar_dados_periodos_preparados(principal_token, alias_sig)
        if not dados_periodos:
            return {"periodos": tuple(periodos_meta), "bancos": tuple(), "colunas_numericas": tuple()}
        frames = []
        for periodo, df_periodo in dados_periodos.items():
            if df_periodo is None or df_periodo.empty:
                continue
            cols = [col for col in ("Instituição", "Período") if col in df_periodo.columns]
            if {"Instituição", "Período"}.issubset(cols):
                frames.append(df_periodo[cols].copy())
            if not colunas_meta:
                colunas_meta = tuple(str(col) for col in df_periodo.columns if col)
        df_keys = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    # Mesma regra da aba Rankings: o parquet manda, o metadata é só fallback —
    # `salvar_local()` pode tê-lo reescrito com um subconjunto dos períodos.
    periodos = tuple()
    if "Período" in df_keys.columns:
        periodos = tuple(sorted({
            texto
            for texto in df_keys["Período"].dropna().astype(str).str.strip()
            if texto
        }))
    if not periodos:
        periodos = periodos_meta

    bancos = tuple()
    if "Instituição" in df_keys.columns:
        bancos = tuple(df_keys["Instituição"].dropna().astype(str).unique().tolist())

    colunas_base = _scatter_colunas_preparadas(colunas_meta)
    colunas_numericas = tuple(
        col for col in colunas_base
        if col not in {"Instituição", "Período", "CodInst"}
    )

    return {
        "periodos": tuple(ordenar_periodos(list(periodos), reverso=True)),
        "bancos": bancos,
        "colunas_numericas": colunas_numericas,
    }


@revision_cache_data(ttl=900, show_spinner=False)
def _get_scatter_principal_direct_periodo_df(
    principal_token: str,
    alias_sig: tuple,
    periodo: str,
) -> pd.DataFrame:
    """Recorte direto do principal para o Scatter quando não há métricas enriquecidas."""
    colunas_principal = _scatter_principal_columns_from_metadata()
    if not colunas_principal:
        colunas_principal = (
            "Instituição",
            "Período",
            "Ativo Total",
            "Captações",
            "Carteira de Crédito Classificada",
            "Lucro Líquido",
            "Lucro Líquido Acumulado YTD",
            "Patrimônio Líquido",
            "ROE Ac. YTD an. (%)",
            "Índice de Basileia",
            "Índice de Imobilização",
            "Carteira de Crédito",
            "Crédito/Ativo (%)",
            "Crédito/Captações (%)",
            "Crédito/PL (%)",
            "Passivo Exigível",
            "Patrimônio de Referência para Comparação com o RWA (e)",
            "Títulos e Valores Mobiliários",
            "CodInst",
        )

    periodos_contexto = _scatter_periodos_dependencias_analiticas(periodo)
    df_base = _get_rankings_principal_slice_df(
        principal_token,
        alias_sig,
        periodos_contexto,
        tuple(colunas_principal),
    )
    if df_base is None or df_base.empty:
        return pd.DataFrame()

    df_base = _normalizar_lucro_liquido(df_base.copy())
    df_base = _recalcular_roe_anualizado_df(df_base)
    df_base = _recalcular_roe_trimestral_df(df_base)
    if "Período" not in df_base.columns:
        return pd.DataFrame()

    df_periodo = df_base[df_base["Período"].astype(str) == str(periodo)].copy()
    if df_periodo.empty:
        return pd.DataFrame()

    return df_periodo


@revision_cache_data(ttl=900, show_spinner=False)
def get_scatter_periodo_df(
    periodo: str,
    principal_token: str,
    derived_token: str,
    alias_sig: tuple,
    capital_mesclado: bool,
    incluir_metricas_derivadas: bool = True,
    variaveis_key: tuple = tuple(),
):
    """Carrega dataframe de um período do Scatter já com métricas derivadas anexadas.

    Diagnóstico definitivo de Basileia no Scatter:
    - garante a coluna canônica ``Índice de Basileia``;
    - normaliza para base decimal (0-1);
    - corrige casos residuais de dupla divisão por 100.

    Isso evita o erro recorrente de exibir 0.15% quando o correto é 15.00%.
    """
    _ = derived_token
    usar_base_preparada = _scatter_precisa_base_preparada(*(variaveis_key or tuple()))
    if usar_base_preparada:
        df_base = _get_analise_base_df(
            principal_token,
            alias_sig,
            capital_mesclado,
            periodos_filter=_scatter_periodos_dependencias_analiticas(periodo),
        )
        if df_base is None or df_base.empty or 'Período' not in df_base.columns:
            return pd.DataFrame(), {"tempo_s": 0.0, "linhas": 0, "mem_mb": 0.0}
        df_periodo = df_base[df_base['Período'].astype(str) == str(periodo)].copy()
    else:
        df_periodo = _get_scatter_principal_direct_periodo_df(principal_token, alias_sig, periodo)
        if df_periodo is None or df_periodo.empty:
            df_base = _get_analise_base_df(
                principal_token,
                alias_sig,
                capital_mesclado,
                periodos_filter=_scatter_periodos_dependencias_analiticas(periodo),
            )
            if df_base is None or df_base.empty or 'Período' not in df_base.columns:
                return pd.DataFrame(), {"tempo_s": 0.0, "linhas": 0, "mem_mb": 0.0}
            df_periodo = df_base[df_base['Período'].astype(str) == str(periodo)].copy()

    df_periodo = _garantir_indice_basileia_coluna(df_periodo)
    df_periodo = _ajustar_basileia_para_scatter(df_periodo)
    if incluir_metricas_derivadas:
        df_periodo, diag = anexar_metricas_derivadas_periodo(df_periodo, periodo)
    else:
        diag = {"tempo_s": 0.0, "linhas": 0, "mem_mb": 0.0, "skipped": True}
    if 'Lucro Líquido Trimestral' not in df_periodo.columns:
        if 'Lucro Líquido' in df_periodo.columns:
            df_periodo['Lucro Líquido Trimestral'] = pd.to_numeric(df_periodo['Lucro Líquido'], errors='coerce')
        else:
            df_periodo['Lucro Líquido Trimestral'] = pd.NA
    return df_periodo, diag


# FIX PROBLEMA 3: Busca de cor com normalização
def obter_cor_banco(instituicao):
    if 'dict_cores_personalizadas' in st.session_state:
        instituicao_norm = normalizar_nome_instituicao(instituicao)
        if instituicao_norm in st.session_state['dict_cores_personalizadas']:
            return st.session_state['dict_cores_personalizadas'][instituicao_norm]
    return None


# === INICIALIZAÇÃO COM CACHE E PERFORMANCE LOGS ===
_perf_start("init_total")

if 'df_aliases' not in st.session_state:
    st.session_state['df_aliases'] = pd.DataFrame()
    st.session_state['dict_aliases'] = {}
    st.session_state['dict_aliases_norm'] = {}
    st.session_state['dict_cores_personalizadas'] = {}
    st.session_state['colunas_classificacao'] = []

def _cache_file_token(tipo_cache: str) -> str:
    from utils.ifdata_cache.official_store import get_official_read_snapshot
    snapshot = get_official_read_snapshot()
    if snapshot is not None:
        return f"official:{snapshot.revision_id}:{tipo_cache}"
    cache_manager = get_cache_manager()
    cache_obj = cache_manager.get_cache(tipo_cache) if cache_manager else None
    if cache_obj is None:
        return f"{tipo_cache}:missing"

    arquivo_leitura = getattr(cache_obj, "read_data_file", cache_obj.arquivo_dados)
    arquivo = None
    if arquivo_leitura.exists():
        arquivo = arquivo_leitura
    elif cache_obj.arquivo_dados_pickle.exists():
        arquivo = cache_obj.arquivo_dados_pickle

    if arquivo is None:
        return f"{tipo_cache}:empty"

    return f"{tipo_cache}:{artifact_content_token(arquivo)}"


def _cache_version_token(tipo_cache: str) -> str:
    """Token estável para invalidar caches processados quando arquivo base muda."""
    token = _cache_file_token(tipo_cache)
    if tipo_cache in {"dre", "dre_individual"}:
        # O layout mudou sem alterar o parquet; invalida tabelas já processadas.
        token = f"{token}|layout-desde-202512-v1"
    if tipo_cache == "critical_screens":
        deps = (
            _cache_file_token("principal"),
            _cache_file_token("passivo"),
        )
        return "|".join((token, *deps))
    return token


@revision_cache_data(ttl=300, show_spinner=False)
def _published_artifact_identity_for_ui(
    cache_name: str,
    data_path: str,
    metadata_path: str,
    cache_token: str,
) -> dict:
    """Identidade observável do parquet efetivamente selecionado pelo runtime."""
    _ = (cache_name, cache_token)
    return inspect_parquet_artifact(
        Path(data_path),
        metadata_path=Path(metadata_path) if metadata_path else None,
    )


def _published_bundle_status_for_ui() -> tuple[str, list[dict]]:
    manager = get_cache_manager()
    from utils.ifdata_cache.official_store import get_official_read_snapshot
    official = get_official_read_snapshot()
    identities = {}
    rows = []
    for cache_name in ("critical_screens", "derived_metrics"):
        cache = manager.get_cache(cache_name) if manager else None
        if cache is None:
            continue
        if official is not None and not cache.existe():
            continue
        data_path = getattr(cache, "read_data_file", cache.arquivo_dados)
        if not data_path.exists():
            data_path = cache.arquivo_dados_pickle
        metadata_path = getattr(cache, "read_metadata_file", cache.arquivo_metadata)
        identity = _published_artifact_identity_for_ui(
            cache_name,
            str(data_path),
            str(metadata_path),
            _cache_file_token(cache_name),
        )
        identities[cache_name] = identity
        rows.append(
            {
                "Artefato": cache_name,
                "SHA256": str(identity.get("sha256") or "")[:12] or "N/D",
                "Linhas": int(identity.get("rows") or 0),
                "Competência máxima": identity.get("max_period") or "N/D",
                "Schema": identity.get("schema_version") or "N/D",
                "Caminho": identity.get("path") or "N/D",
            }
        )
    return (build_bundle_id(identities) if identities else "bundle-indisponivel", rows)


def _alias_signature() -> tuple:
    return ()


def _alias_signature_cache_key() -> tuple:
    """Compatibilidade: não há mais assinatura variável de Alias institucional."""
    return ()


def _precisa_recalcular_metricas_rapido(dados_periodos: dict) -> bool:
    """Heurística conservadora para evitar recálculo global desnecessário."""
    if not dados_periodos:
        return False

    colunas_obsoletas = {'Risco/Retorno', 'Funding Gap (%)', 'Lucro Líquido', 'ROE An. (%)', 'Crédito/PL', 'Crédito/PL (%)'}
    for _, df in dados_periodos.items():
        if df is None or df.empty:
            continue
        cols = set(df.columns)

        if cols & colunas_obsoletas:
            return True

        if {"Lucro Líquido Acumulado YTD", "Patrimônio Líquido"}.issubset(cols) and not ({"ROE Ac. YTD an. (%)", "ROE Ac. Anualizado (%)"} & cols):
            return True
        if {"Carteira de Crédito", "Patrimônio Líquido"}.issubset(cols) and "Carteira de Crédito Bruta / PL" not in cols:
            return True
        if {"Carteira de Crédito", "Core Funding"}.issubset(cols) and "Carteira de Crédito/Core Funding (%)" not in cols:
            return True
        if {"Carteira de Crédito", "Ativo Total"}.issubset(cols) and "Crédito/Ativo (%)" not in cols:
            return True

        for col_pct in (
            "Índice de Basileia",
            "Índice de Basileia Total",
            "Índice de Imobilização",
            "Índice de Capital Principal",
            "Índice de Capital Principal (CET1)",
        ):
            if col_pct in cols:
                serie = pd.to_numeric(df[col_pct], errors='coerce')
                if (serie.abs() > 1).any():
                    return True

    return False

@st.cache_resource(show_spinner=False)
def _carregar_dados_periodos_preparados(cache_token: str, alias_sig: tuple):
    """Carrega e prepara cache principal com memoização entre sessões.

    Evita recomputar métricas derivadas e aplicação de aliases em todo reload.
    """
    cache_manager = get_cache_manager()
    cache_principal = cache_manager.get_cache("principal") if cache_manager else None
    dados_cache = cache_principal.carregar_formato_antigo() if cache_principal else None
    if not dados_cache:
        return None

    dados_cache = _anexar_carteira_credito_bruta(dados_cache)
    dados_cache = _anexar_core_funding(dados_cache)

    if _precisa_recalcular_metricas_rapido(dados_cache):
        dados_cache = recalcular_metricas_derivadas(dados_cache)

    # Garante coluna canônica e valores consistentes de ROE entre abas.
    dados_cache = _sincronizar_roe_anualizado(dados_cache)

    return dados_cache


@st.cache_resource(show_spinner=False)
def _carregar_dados_capital_preparados(cache_token: str, alias_sig: tuple):
    """Carrega e prepara cache de capital com memoização entre sessões."""
    cache_manager = get_cache_manager()
    cache_capital = cache_manager.get_cache("capital") if cache_manager else None
    dados_capital = cache_capital.carregar_formato_antigo() if cache_capital else None
    if not dados_capital:
        return None

    return dados_capital


def carregar_dados_periodos():
    if 'dados_periodos' in st.session_state and st.session_state['dados_periodos']:
        return
    _perf_start("init_dados_periodos")

    cache_token = _cache_version_token("principal")
    alias_sig = _alias_signature_cache_key()

    _perf_start("principal_preparado_cache")
    dados_cache = _carregar_dados_periodos_preparados(cache_token, alias_sig)
    print(_perf_log("principal_preparado_cache"))

    if dados_cache:
        st.session_state['dados_periodos'] = dados_cache
        if 'cache_fonte' not in st.session_state:
            st.session_state['cache_fonte'] = 'local (cache preparado)'
        if 'dados_periodos_erro' in st.session_state:
            del st.session_state['dados_periodos_erro']
    else:
        st.session_state['dados_periodos_erro'] = "cache principal não disponível ou vazio"
        st.session_state['dados_periodos_fonte'] = 'desconhecida'
    print(_perf_log("init_dados_periodos"))


@revision_cache_data(ttl=3600, show_spinner=False)
def _get_rankings_base_df(
    principal_token: str,
    capital_token: str,
    capital_mesclado: bool,
    alias_sig: tuple,
    periodos_filter: Optional[tuple] = None,
) -> pd.DataFrame:
    """Pré-processa DataFrame base de Rankings uma única vez por versão de cache.

    Reutiliza _get_analise_base_df (concat + ROE) e adiciona apenas etapas
    específicas de Rankings: merge de capital e normalização de indicadores.
    """
    _ = (capital_mesclado,)
    df = _get_rankings_analytical_df(
        principal_token,
        alias_sig,
        periodos_filter=periodos_filter,
    )
    if df is None or df.empty:
        return pd.DataFrame()

    return _merge_rankings_capital(df, capital_token, alias_sig, periodos_filter)


def _merge_rankings_capital(
    df_base: pd.DataFrame,
    capital_token: str,
    alias_sig: tuple,
    periodos_filter: Optional[tuple] = None,
) -> pd.DataFrame:
    if df_base is None or df_base.empty:
        return pd.DataFrame()

    df = df_base.copy()
    df_capital_idx = _get_rankings_capital_slice(
        capital_token,
        alias_sig,
        tuple(periodos_filter or ()),
    )
    if not df_capital_idx.empty:
        left_df = df.set_index(["Período", "Instituição"])
        right_df = df_capital_idx.set_index(["Período", "Instituição"])
        df = left_df.join(right_df, how="left", rsuffix="_capital_idx").reset_index()
    return _normalizar_indicadores_rankings(df)


@revision_cache_data(ttl=3600, show_spinner=False)
def _get_rankings_analytical_df(
    principal_token: str,
    alias_sig: tuple,
    periodos_filter: Optional[tuple] = None,
) -> pd.DataFrame:
    _ = (principal_token, alias_sig)
    df = _get_analise_base_df(
        principal_token,
        alias_sig,
        False,
        periodos_filter=periodos_filter,
    )
    if df is None or df.empty:
        return pd.DataFrame()
    return _normalizar_indicadores_rankings(df)


@revision_cache_data(ttl=3600, show_spinner=False)
def _get_rankings_direct_df(
    principal_token: str,
    alias_sig: tuple,
    periodos_filter: Optional[tuple] = None,
) -> pd.DataFrame:
    # [CHANGE] Data: 2026-04-05 | Aba: Rankings | Prioridade: P1
    # Motivo: indicadores diretos como Ativo Total pagavam a base analítica completa
    # (concat + recálculo de lucro/ROE), embora dependam apenas do cache principal preparado.
    # Solução: recorte direto por período a partir de dados_periodos preparados, com
    # normalização leve de aliases/nomes de coluna já usada nos Rankings.
    # Impacto: reduz o custo do caminho frio de Rankings sem alterar fórmulas financeiras.
    # Testado em: py_compile, pytest e execução headless da aba Rankings.
    """Retorna recorte direto de Rankings para indicadores que não exigem recálculo analítico."""
    _ = (principal_token, alias_sig)
    dados_periodos = _carregar_dados_periodos_preparados(principal_token, alias_sig)
    if not dados_periodos:
        return pd.DataFrame()

    if periodos_filter is not None:
        periodos_set = {str(p) for p in periodos_filter if p is not None}
    else:
        periodos_set = set()

    frames = []
    for periodo, df_periodo in dados_periodos.items():
        if periodos_set and str(periodo) not in periodos_set:
            continue
        if df_periodo is None or df_periodo.empty:
            continue
        frames.append(df_periodo.copy())

    if not frames:
        return pd.DataFrame()

    df = pd.concat(frames, ignore_index=True)
    if df.empty:
        return pd.DataFrame()

    return _normalizar_indicadores_rankings(df)


@revision_cache_data(ttl=900, show_spinner=False)
def _get_rankings_principal_slice_df(
    principal_token: str,
    alias_sig: tuple,
    periodos_filter: Optional[tuple],
    columns_key: tuple[str, ...],
) -> pd.DataFrame:
    """Lê do cache principal somente os períodos/colunas exigidos por Rankings.

    O caminho normal usa parquet com predicate pushdown. Se o arquivo/engine local
    não suportar o recorte, cai para o loader preparado existente para preservar
    compatibilidade sem alterar fórmulas.
    """
    manager = get_cache_manager()
    cache_principal = manager.get_cache("principal") if manager else None
    periodos_set = {str(p) for p in (periodos_filter or ()) if p is not None}
    columns_req = tuple(dict.fromkeys(str(col) for col in columns_key if col))

    arquivo_principal = (
        getattr(cache_principal, "read_data_file", cache_principal.arquivo_dados)
        if cache_principal is not None
        else None
    )
    if arquivo_principal is not None and arquivo_principal.exists():
        metadata = _load_cache_metadata(cache_principal)
        available_cols = set(metadata.get("colunas") or [])
        if available_cols:
            columns = [col for col in columns_req if col in available_cols]
            for col in ("Instituição", "Período"):
                if col in available_cols and col not in columns:
                    columns.insert(0, col)
        else:
            columns = list(columns_req)

        if {"Instituição", "Período"}.issubset(set(columns)):
            try:
                kwargs = {"columns": columns}
                if periodos_set:
                    kwargs["filters"] = [("Período", "in", sorted(periodos_set))]
                df = pd.read_parquet(arquivo_principal, **kwargs)
                if periodos_set and "Período" in df.columns:
                    df = df[df["Período"].astype(str).isin(periodos_set)].copy()
                return df
            except Exception:
                pass

    dados_periodos = _carregar_dados_periodos_preparados(principal_token, alias_sig)
    if not dados_periodos:
        return pd.DataFrame()

    frames = []
    for periodo, df_periodo in dados_periodos.items():
        if periodos_set and str(periodo) not in periodos_set:
            continue
        if df_periodo is None or df_periodo.empty:
            continue
        columns = [col for col in columns_req if col in df_periodo.columns]
        for col in ("Instituição", "Período"):
            if col in df_periodo.columns and col not in columns:
                columns.insert(0, col)
        if {"Instituição", "Período"}.issubset(set(columns)):
            frames.append(df_periodo[columns].copy())

    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


@revision_cache_data(ttl=900, show_spinner=False)
def _get_rankings_pool_period_df(
    principal_token: str,
    alias_sig: tuple,
    periodo: Optional[str],
) -> pd.DataFrame:
    """Recorte leve do período de referência usado para lista/top pool."""
    if not periodo:
        return pd.DataFrame()
    return _get_rankings_principal_slice_df(
        principal_token,
        alias_sig,
        (str(periodo),),
        ("Instituição", "Período", "Ativo Total", "CodInst"),
    )


@revision_cache_data(ttl=3600, show_spinner=False)
def _get_rankings_principal_light_df(
    principal_token: str,
    alias_sig: tuple,
    periodos_filter: Optional[tuple] = None,
) -> pd.DataFrame:
    """Caminho leve para indicadores diretos que já existem no cache principal."""
    df = _get_rankings_principal_slice_df(
        principal_token,
        alias_sig,
        periodos_filter,
        ("Instituição", "Período", "Ativo Total", "Patrimônio Líquido", "CodInst"),
    )
    if df is None or df.empty:
        return _get_rankings_direct_df(
            principal_token,
            alias_sig,
            periodos_filter=periodos_filter,
        )
    return _normalizar_indicadores_rankings(df)


@revision_cache_data(ttl=3600, show_spinner=False)
def _get_rankings_principal_with_capital_df(
    principal_token: str,
    capital_token: str,
    alias_sig: tuple,
    periodos_filter: Optional[tuple] = None,
) -> pd.DataFrame:
    df = _get_rankings_direct_df(
        principal_token,
        alias_sig,
        periodos_filter=periodos_filter,
    )
    if df is None or df.empty:
        return pd.DataFrame()
    return _merge_rankings_capital(df, capital_token, alias_sig, periodos_filter)


def _normalizar_indicadores_rankings(df: pd.DataFrame) -> pd.DataFrame:
    """Padroniza colunas-chave dos Rankings com a mesma semântica da aba Peers."""
    if df is None or df.empty:
        return pd.DataFrame()

    df_out = canonicalize_institution_dataframe(
        df,
        catalog_map=build_institution_to_conglomerate_map(APP_DIR),
        base_dir=APP_DIR,
    )

    def _coalesce_colunas(colunas_candidatas: list[str]) -> Optional[pd.Series]:
        serie_out = None
        for col in colunas_candidatas:
            if col not in df_out.columns:
                continue
            serie = pd.to_numeric(df_out[col], errors="coerce")
            serie_out = serie if serie_out is None else serie_out.combine_first(serie)
        return serie_out

    serie_carteira = _coalesce_colunas([
        "Carteira de Crédito*",
        "Carteira de Crédito Bruta",
        "Carteira de Crédito",
    ])
    if serie_carteira is not None:
        df_out["Carteira de Crédito Bruta"] = serie_carteira
        df_out["Carteira de Crédito*"] = serie_carteira

    serie_core = _coalesce_colunas([
        "Core Funding*",
        "Core Funding",
        "Captações",
    ])
    if serie_core is not None:
        df_out["Core Funding"] = serie_core
        df_out["Core Funding*"] = serie_core

    serie_cet1 = _coalesce_colunas([
        "Índice de Capital Principal (CET1)",
        "Índice de Capital Principal (CET1)_capital_idx",
        "Índice de Capital Principal",
        "Índice de CET1",
    ])
    if serie_cet1 is not None:
        df_out["Índice de Capital Principal (CET1)"] = _normalizar_indice_para_decimal(serie_cet1)

    serie_t1 = _coalesce_colunas([
        "Índice de Capital T1 (%)",
        "Índice de Capital T1 (%)_capital_idx",
        "Índice de Capital Nível I",
        "Índice Capital Nível I",
        "Índice de Capital Nivel I",
        "Índice de Capital T1",
        "Índice Capital T1",
    ])
    if serie_t1 is not None:
        df_out["Índice de Capital T1 (%)"] = _normalizar_indice_para_decimal(serie_t1)

    serie_basileia_total = _coalesce_colunas([
        "Índice de Basileia Total (%)",
        "Índice de Basileia Total (%)_capital_idx",
        "Índice de Basileia",
        "Índice de Basileia Total",
    ])
    if serie_basileia_total is not None:
        df_out["Índice de Basileia Total (%)"] = _normalizar_indice_para_decimal(serie_basileia_total)

    return df_out


def _normalizar_instituicoes_rankings_leve(df: pd.DataFrame) -> pd.DataFrame:
    """Canonicaliza nomes repetidos por valores únicos, evitando apply linha a linha."""
    if df is None or df.empty:
        return pd.DataFrame()
    if "Instituição" not in df.columns:
        return df.copy()

    out = df.copy()
    inst_txt = out["Instituição"].astype(str).str.strip()
    if inst_txt.str.fullmatch(r"\d+(?:\.0)?").any():
        return canonicalize_institution_dataframe(
            out,
            catalog_map=build_institution_to_conglomerate_map(APP_DIR),
            base_dir=APP_DIR,
        )

    catalog_map = build_institution_to_conglomerate_map(APP_DIR)
    nomes_unicos = [nome for nome in inst_txt.dropna().unique().tolist() if nome]
    mapa_nomes = {
        nome: canonicalize_institution_name(nome, catalog_map=catalog_map, base_dir=APP_DIR)
        for nome in nomes_unicos
    }
    out["Instituição"] = inst_txt.map(mapa_nomes).fillna(inst_txt)
    return out


@revision_cache_data(ttl=3600, show_spinner=False)
def _get_rankings_lucro_ytd_df(
    principal_token: str,
    alias_sig: tuple,
    periodos_filter: Optional[tuple] = None,
) -> pd.DataFrame:
    """Caminho enxuto para LL YTD em Rankings.

    Mantém a normalização semestral do IFData, mas evita recalcular ROE/capital
    quando o indicador selecionado usa apenas lucro líquido acumulado.
    """
    df = _get_rankings_principal_slice_df(
        principal_token,
        alias_sig,
        periodos_filter,
        ("Instituição", "Período", "Lucro Líquido Acumulado YTD", "Lucro Líquido"),
    )
    if df is None or df.empty:
        return pd.DataFrame()

    if "Lucro Líquido Acumulado YTD" not in df.columns and "Lucro Líquido" in df.columns:
        df = df.rename(columns={"Lucro Líquido": "Lucro Líquido Acumulado YTD"})
    colunas_base = ["Instituição", "Período", "Lucro Líquido Acumulado YTD"]
    if not set(colunas_base).issubset(df.columns):
        return pd.DataFrame()

    df = df[colunas_base].copy()
    df = _normalizar_lucro_liquido(df)
    return _normalizar_instituicoes_rankings_leve(df)


@revision_cache_data(ttl=900, show_spinner=False)
def _get_rankings_capital_slice(
    capital_token: str,
    alias_sig: tuple,
    periodos_filter: tuple,
) -> pd.DataFrame:
    """Recorte enxuto de capital para o branch de Basileia em Rankings."""
    df_capital = _construir_componentes_capital_rankings_slice(
        capital_token,
        alias_sig,
        tuple(periodos_filter or ()),
    )
    if df_capital is None or df_capital.empty:
        return pd.DataFrame()
    if not periodos_filter:
        return _normalizar_indicadores_rankings(df_capital.copy())
    periodos_set = {str(p) for p in periodos_filter if p is not None}
    df_capital = df_capital[df_capital["Período"].astype(str).isin(periodos_set)].copy()
    return _normalizar_indicadores_rankings(df_capital)


@revision_cache_data(ttl=3600, show_spinner=False)
def _get_rankings_curated_df(
    curated_token: str,
    alias_sig: tuple,
    periodos_filter: Optional[tuple] = None,
) -> pd.DataFrame:
    """Recorte da camada curada (critical_screens) para indicadores de carteira/funding.

    O parquet curado já traz Carteira de Crédito* e Core Funding* resolvidos pela
    regra canônica, materializados offline. Ler daqui remove do request o
    enriquecimento Rel. 2/Rel. 3 que custava 50-110s na aba.
    """
    _ = (curated_token, alias_sig)
    try:
        df = load_critical_screens_slice(
            base_dir=APP_DIR,
            periodos=[str(p) for p in (periodos_filter or ())] or None,
            colunas=list(RANKINGS_CURATED_COLUNAS),
        )
    except Exception:
        return pd.DataFrame()
    if df is None or df.empty:
        return pd.DataFrame()
    return _normalizar_indicadores_rankings(df)


@revision_cache_data(ttl=3600, show_spinner=False)
def _get_rankings_source_df(
    principal_token: str,
    capital_token: str,
    alias_sig: tuple,
    source_kind: str,
    periodos_filter: Optional[tuple] = None,
    curated_token: str = "",
) -> pd.DataFrame:
    if source_kind == "curated":
        df_curado = _get_rankings_curated_df(
            curated_token,
            alias_sig,
            periodos_filter=periodos_filter,
        )
        if not df_curado.empty:
            return df_curado
        # Degradação explícita: sem a camada curada, cai no caminho antigo em vez
        # de devolver vazio e derrubar a aba.
        return _get_rankings_direct_df(
            principal_token,
            alias_sig,
            periodos_filter=periodos_filter,
        )
    if source_kind == "lucro_ytd_fast":
        return _get_rankings_lucro_ytd_df(
            principal_token,
            alias_sig,
            periodos_filter=periodos_filter,
        )
    if source_kind == "principal_prepared":
        return _get_rankings_direct_df(
            principal_token,
            alias_sig,
            periodos_filter=periodos_filter,
        )
    if source_kind == "principal_light":
        return _get_rankings_principal_light_df(
            principal_token,
            alias_sig,
            periodos_filter=periodos_filter,
        )
    if source_kind == "capital_prepared":
        return _get_rankings_capital_slice(
            capital_token,
            alias_sig,
            tuple(periodos_filter or ()),
        )
    if source_kind == "principal_with_capital":
        return _get_rankings_principal_with_capital_df(
            principal_token,
            capital_token,
            alias_sig,
            periodos_filter=periodos_filter,
        )
    if source_kind == "analytical_with_capital":
        return _get_rankings_base_df(
            principal_token,
            capital_token,
            False,
            alias_sig,
            periodos_filter=periodos_filter,
        )
    return _get_rankings_analytical_df(
        principal_token,
        alias_sig,
        periodos_filter=periodos_filter,
    )

@revision_cache_data(ttl=3600, show_spinner=False)
def _get_rankings_derivadas_pivot(
    derived_token: str,
    periodos_filter: tuple,
    metricas: tuple,
) -> pd.DataFrame:
    """Recorte largo do cache derivado, pronto para merge em Rankings.

    Lê direto do parquet derivado (sem tocar em session_state) para poder ser
    memoizado. A garantia de que o cache existe/está atualizado fica com
    `ensure_derived_metrics_cache`, chamada antes por `_anexar_metricas_derivadas_rankings`.
    """
    _ = derived_token
    metricas_lista = [str(m) for m in metricas if m]
    if not metricas_lista:
        return pd.DataFrame()

    manager = get_cache_manager()
    cache_derivado = manager.get_cache("derived_metrics") if manager else None
    if cache_derivado is None:
        return pd.DataFrame()

    df_long = load_derived_metrics_slice(
        cache_derivado,
        periodos=list(periodos_filter) if periodos_filter else None,
        metricas=metricas_lista,
    )
    if df_long is None or df_long.empty:
        return pd.DataFrame()

    df_out = pd.DataFrame(
        {
            "Instituição": df_long["Instituição"].astype(str),
            "Período": df_long["Período"].astype(str),
            "Métrica": df_long["Métrica"].astype(str),
            "Valor": pd.to_numeric(df_long["Valor"], errors="coerce"),
        }
    )
    # O bundle derivado é materializado com as mesmas chaves Instituição+Período
    # da camada curada. O smoke check bloqueia publicação quando uma observação
    # válida deixa de casar com critical_screens; repetir o fuzzy matching aqui
    # custava segundos em toda invalidação do cache sem ampliar a cobertura.
    df_out["Instituição"] = df_out["Instituição"].str.strip()
    df_out = df_out.dropna(subset=["Instituição", "Período"])
    if df_out.empty:
        return pd.DataFrame()

    df_pivot = df_out.pivot_table(
        index=["Instituição", "Período"],
        columns="Métrica",
        values="Valor",
        aggfunc="first",
        observed=True,
    ).reset_index()
    df_pivot.columns.name = None
    for metrica in metricas_lista:
        if metrica not in df_pivot.columns:
            df_pivot[metrica] = pd.NA
    return df_pivot[["Instituição", "Período", *metricas_lista]]


def _anexar_metricas_derivadas_rankings(
    df_base: pd.DataFrame,
    periodos_filter: Optional[tuple] = None,
    metricas: Optional[Sequence[str]] = None,
) -> pd.DataFrame:
    """Anexa as colunas de métricas derivadas à base de Rankings.

    Ausência do cache derivado não derruba a aba: as colunas entram vazias e os
    indicadores são exibidos como N/D, sem substituir por zero.
    """
    if df_base is None or df_base.empty:
        return df_base

    metricas_lista = [str(m) for m in (metricas or sorted(RANKINGS_FAMILY_DERIVED)) if m]
    df_out = df_base.copy()

    def _vazias() -> pd.DataFrame:
        for metrica in metricas_lista:
            df_out[metrica] = pd.NA
        return df_out

    cache_derivado, erro, _ = ensure_derived_metrics_cache()
    if cache_derivado is None or erro:
        return _vazias()

    df_pivot = _get_rankings_derivadas_pivot(
        _cache_version_token("derived_metrics"),
        tuple(str(p) for p in (periodos_filter or ()) if p),
        tuple(metricas_lista),
    )
    if df_pivot.empty:
        return _vazias()

    colisoes = [m for m in metricas_lista if m in df_out.columns]
    if colisoes:
        df_out = df_out.drop(columns=colisoes)
    df_out["Período"] = df_out["Período"].astype(str)
    df_out = df_out.merge(df_pivot, on=["Instituição", "Período"], how="left")
    return df_out


def carregar_dados_capital():
    if 'dados_capital' in st.session_state and st.session_state['dados_capital']:
        return
    _perf_start("init_dados_capital")

    cache_token = _cache_version_token("capital")
    alias_sig = _alias_signature_cache_key()

    _perf_start("capital_preparado_cache")
    dados_capital = _carregar_dados_capital_preparados(cache_token, alias_sig)
    print(_perf_log("capital_preparado_cache"))

    if dados_capital:
        st.session_state['dados_capital'] = dados_capital
        st.session_state['capital_cache_fonte'] = 'local (cache preparado)'
    print(_perf_log("init_dados_capital"))


print(_perf_log("init_total"))

# Menu horizontal no topo
if 'menu_atual' not in st.session_state:
    st.session_state['menu_atual'] = "Sobre"


def _normalizar_rotulo_menu(valor):
    if valor is None:
        return None
    menu_norm = str(valor).strip()
    aliases = {
        "Tabela de peers": "Tabela de Peers",
        "Peers (Tabela Nova)": "Tabela de Peers",
        "Peers (Tabela)": "Tabela de Peers",
        "Taxas de Juros": "Taxas de Juros por Produto",
        "Taxas de Juros (Beta Leve)": "Taxas de Juros por Produto",
        "Taxas de Juros por Produto": "Taxas de Juros por Produto",
        "Taxas de Juros por Produto (Legado)": "Taxas de Juros por Produto",
        "Mercado de Crédito (SGS)": "Estatísticas Crédito BC",
        "Inadimplência (SCR)": "Estatísticas Crédito BC",
        "Atualização Base": "Atualizar Base",
        "Painel": "Rankings",
        "Contas COSIF": "Explorador COSIF",
        "Contribuições FGC": "Explorador COSIF",
        "FGC · Aderência às Resoluções 5.114 e 5.295": "FGC · Res. 5.114",
        "FGC": "FGC · Res. 5.114",
        "Contribuições FGC/FGCoop": "Explorador COSIF",
        "DRE": "DRE (Ind. e Congl.)",
        "DRE Individual": "DRE (Ind. e Congl.)",
        "Balanco, DRE e DMPL Ind.": "Balanço, DRE e DMPL (Ind.)",
        "Crie sua métrica!": "Sobre",
        "Meios de Pagamento (SPB)": "Pagamentos",
        "Meios de Pagamento": "Pagamentos",
        # Crédito por porte virou subaba de Crédito SFN em 05/12/2026.
        "Crédito por Porte (S1–S5)": "Estatísticas Crédito BC",
        "Crédito por Porte": "Estatísticas Crédito BC",
    }
    from utils.header_navigation import ROTULOS_MENU as _rotulos
    aliases.update({rotulo: chave for chave, rotulo in _rotulos.items()})
    return aliases.get(menu_norm, menu_norm)


# Lista de opções do menu principal (análise)
MENU_PRINCIPAL = [
    "Cockpit",
    "Snapshot",
    "Rankings",
    "Tabela de Peers",
    "Peer Adquirentes",
    "Conselho e Diretoria",
    "Evolução",
    "Scatter Plot",
    "DRE (Ind. e Congl.)",
    "Balanço, DRE e DMPL (Ind.)",
    "Explorador COSIF",
    "Carteira 4.966",
    "Garantias de Arranjo",
    "FGC · Res. 5.114",
    "Grandes Bancos",
]

# Lista de opções de dados e estatísticas do Banco Central
MENU_BCB = [
    "Estatísticas Crédito BC", "Taxas de Juros por Produto", "Pagamentos", "Seguros",
]

# Lista de opções do menu secundário (utilitários)
MENU_SECUNDARIO = ["Sobre", "Atualizar Base", "Glossário"]

TODOS_MENUS = MENU_PRINCIPAL + MENU_BCB + MENU_SECUNDARIO


_DEVICE_PROFILE_JS = """
export default function(component) {
    const nav = window.navigator || {};
    const ua = nav.userAgent || "";
    const uaLower = ua.toLowerCase();
    const maxTouchPoints = Number(nav.maxTouchPoints || 0);
    const width = Math.round(window.innerWidth || document.documentElement.clientWidth || 0);
    const height = Math.round(window.innerHeight || document.documentElement.clientHeight || 0);
    const visualViewport = window.visualViewport || {};
    const viewportWidth = Math.round(visualViewport.width || width || 0);
    const viewportHeight = Math.round(visualViewport.height || height || 0);
    const coarsePointer = !!(window.matchMedia && window.matchMedia("(pointer: coarse)").matches);
    const hoverNone = !!(window.matchMedia && window.matchMedia("(hover: none)").matches);
    const uaDataMobile = nav.userAgentData && typeof nav.userAgentData.mobile === "boolean"
        ? nav.userAgentData.mobile
        : null;

    const isAndroid = /android/i.test(ua);
    const isIphone = /iphone|ipod/i.test(ua);
    const isIpadDesktopUa = /macintosh/i.test(ua) && maxTouchPoints > 1;
    const isIpad = /ipad/i.test(ua) || isIpadDesktopUa;
    const isTablet = isIpad || (/tablet/i.test(ua)) || (isAndroid && !/mobile/i.test(ua) && maxTouchPoints > 0);
    const isPhone = isIphone || /windows phone/i.test(ua) || (isAndroid && /mobile/i.test(ua));
    const mobileViewport = viewportWidth > 0 && viewportWidth <= 820 && (coarsePointer || hoverNone || maxTouchPoints > 1);
    const isMobile = isPhone || isTablet || uaDataMobile === true || mobileViewport;

    let browser = "unknown";
    if (/edgios/i.test(ua)) browser = "edge_ios";
    else if (/edga/i.test(ua)) browser = "edge_android";
    else if (/edg\\//i.test(ua)) browser = "edge";
    else if (/crios/i.test(ua)) browser = "chrome_ios";
    else if (/chrome|chromium/i.test(ua)) browser = "chrome";
    else if (/fxios/i.test(ua)) browser = "firefox_ios";
    else if (/firefox/i.test(ua)) browser = "firefox";
    else if (/safari/i.test(ua) && /version/i.test(ua)) browser = "safari";

    let os = "unknown";
    if (isIphone || isIpad) os = "ios";
    else if (isAndroid) os = "android";
    else if (/mac os x|macintosh/i.test(ua)) os = "macos";
    else if (/windows nt/i.test(ua)) os = "windows";
    else if (/linux/i.test(ua)) os = "linux";

    component.setStateValue("profile", {
        is_mobile: isMobile,
        device_type: isTablet ? "tablet" : (isPhone ? "phone" : (isMobile ? "mobile" : "desktop")),
        browser,
        os,
        width,
        height,
        viewport_width: viewportWidth,
        viewport_height: viewportHeight,
        orientation: viewportWidth > viewportHeight ? "landscape" : "portrait",
        max_touch_points: maxTouchPoints,
        coarse_pointer: coarsePointer,
        hover_none: hoverNone,
        user_agent: ua
    });
}
"""


@st.cache_resource(show_spinner=False)
def _device_profile_component_renderer():
    components = getattr(st, "components", None)
    components_v2 = getattr(components, "v2", None)
    if components_v2 is None:
        return None
    return components_v2.component(
        "tomaconta_device_profile",
        html="<span></span>",
        css=":host { display: block; height: 0; overflow: hidden; }",
        js=_DEVICE_PROFILE_JS,
    )


def _browser_device_profile() -> Optional[dict]:
    renderer = _device_profile_component_renderer()
    if renderer is None:
        return {"is_mobile": False, "component_unavailable": True}
    result = renderer(
        default={"profile": None},
        on_profile_change=lambda: None,
        key="tomaconta_device_profile",
        height=1,
    )
    profile = getattr(result, "profile", None)
    return profile if isinstance(profile, dict) else None


def _menu_query_param_inicial() -> Optional[str]:
    """Lê menu explícito da URL sem criar dependência obrigatória de query params."""
    query_params = getattr(st, "query_params", None)
    if query_params is None:
        return None
    for key in ("menu", "aba", "tab"):
        try:
            valor = query_params.get(key)
        except Exception:
            valor = None
        if (str(valor).strip() in ("Crédito por Porte (S1–S5)", "Crédito por Porte")
                and not st.session_state.get("_porte_query_aplicada")):
            st.session_state["_porte_query_aplicada"] = True
            st.session_state["sgs_credit_main_section"] = "Crédito SFN"
            st.session_state["sgs_credit_subsection"] = "Por Porte (S1–S5)"
        if str(valor).strip() == "Inadimplência (SCR)":
            st.session_state["sgs_credit_main_section"] = "Inadimplência e Provisionamento"
            st.session_state["sgs_npl_subsection"] = "Inadimplência SCR"
        menu_query = _normalizar_rotulo_menu(valor) if valor else None
        if menu_query in TODOS_MENUS:
            return menu_query
    return None


def _streamlit_headers_context() -> Mapping[str, str]:
    context = getattr(st, "context", None)
    if context is None:
        return {}
    try:
        headers = context.headers
    except Exception:
        return {}
    return headers or {}


def _aplicar_navegacao_inicial_mobile() -> None:
    """Abre Snapshot automaticamente em mobile sem rerun explícito."""
    menu_query = _menu_query_param_inicial()
    if menu_query and not st.session_state.get("_menu_query_initialized"):
        st.session_state["_menu_query_initialized"] = True
        st.session_state["menu_atual"] = menu_query
        st.session_state["_user_selected_menu"] = True
        st.session_state["_mobile_snapshot_autoroute_done"] = True
        return

    if st.session_state.get("_mobile_snapshot_autoroute_done"):
        return

    profile = detect_device_from_headers(_streamlit_headers_context())
    st.session_state["_device_profile_server"] = profile.as_dict()

    browser_profile = None
    if not profile.is_mobile and profile.confidence in {"low", "unknown"}:
        browser_profile = _browser_device_profile()
        if browser_profile is None:
            st.stop()
        st.session_state["_device_profile_browser"] = browser_profile

    st.session_state["_mobile_snapshot_autoroute_done"] = True
    is_mobile = profile.is_mobile or bool((browser_profile or {}).get("is_mobile"))
    if is_mobile and not st.session_state.get("_user_selected_menu"):
        st.session_state["menu_atual"] = "Snapshot"


if str(st.session_state.get('menu_atual')).strip() == "Crédito por Porte (S1–S5)":
    st.session_state["sgs_credit_main_section"] = "Crédito SFN"
    st.session_state["sgs_credit_subsection"] = "Por Porte (S1–S5)"
_legacy_scr_menu = str(st.session_state.get('menu_atual')).strip() == "Inadimplência (SCR)"
st.session_state['menu_atual'] = _normalizar_rotulo_menu(st.session_state.get('menu_atual')) or "Sobre"
if _legacy_scr_menu:
    st.session_state["sgs_credit_main_section"] = "Inadimplência e Provisionamento"
    st.session_state["sgs_npl_subsection"] = "Inadimplência SCR"
if st.session_state['menu_atual'] not in TODOS_MENUS:
    st.session_state['menu_atual'] = "Sobre"

for _nav_key in ("nav_main", "nav_bcb", "nav_sec"):
    _valor_nav = _normalizar_rotulo_menu(st.session_state.get(_nav_key))
    st.session_state[_nav_key] = _valor_nav if _valor_nav in TODOS_MENUS else None

_aplicar_navegacao_inicial_mobile()
menu_atual = st.session_state['menu_atual']

def _garantir_dados_principais(menu_nome: str) -> bool:
    """Garante dados principais apenas quando a aba realmente precisar processar."""
    if 'dados_periodos' in st.session_state and st.session_state['dados_periodos']:
        return True

    # O aviso de carregamento some quando termina: "dados carregados" ficava na tela sem dizer nada.
    _aviso = st.empty()
    with _aviso.status("Carregando dados do Banco Central…", expanded=False) as _status:
        carregar_dados_periodos()
        ok = bool(st.session_state.get('dados_periodos'))
        if not ok:
            _status.update(label="Falha ao carregar os dados", state="error", expanded=True)
    if ok:
        _aviso.empty()
    return ok

def _nav_para_menu(dest: str):
    """Callback de navegação direta: atualiza menu_atual sem st.rerun() explícito.

    Usado por botões de atalho (página Sobre, sidebar) para evitar double rerun:
    o callback roda antes do rerun que o próprio clique do botão já dispara.
    """
    st.session_state['_user_selected_menu'] = True
    st.session_state['menu_atual'] = dest
    st.session_state['_header_nav_revision'] = st.session_state.get('_header_nav_revision', 0) + 1
    if dest in MENU_PRINCIPAL:
        st.session_state['nav_main'] = dest
        st.session_state['nav_bcb'] = None
        st.session_state['nav_sec'] = None
    elif dest in MENU_BCB:
        st.session_state['nav_bcb'] = dest
        st.session_state['nav_main'] = None
        st.session_state['nav_sec'] = None
    elif dest in MENU_SECUNDARIO:
        st.session_state['nav_sec'] = dest
        st.session_state['nav_main'] = None
        st.session_state['nav_bcb'] = None

def _recarregar_cache_callback():
    """Callback para o botão de recarga de cache: evita double rerun."""
    if forcar_recarregar_cache():
        st.toast("cache recarregado com sucesso!", icon="✅")
    else:
        st.toast("falha ao recarregar — arquivo não existe", icon="⚠️")

# Configurar valores iniciais nos widgets (antes de renderizar)
if menu_atual in MENU_PRINCIPAL:
    st.session_state['nav_main'] = menu_atual
    st.session_state['nav_bcb'] = None
    st.session_state['nav_sec'] = None
elif menu_atual in MENU_BCB:
    st.session_state['nav_main'] = None
    st.session_state['nav_bcb'] = menu_atual
    st.session_state['nav_sec'] = None
else:
    st.session_state['nav_main'] = None
    st.session_state['nav_bcb'] = None
    st.session_state['nav_sec'] = menu_atual

# Blocos temáticos no desktop e lista vertical em telas estreitas.
render_header_navigation(
    menu_atual,
    _carregar_logo_base64(LOGO_PATH, target_width=48),
    _nav_para_menu,
    revision=st.session_state.get("_header_nav_revision", 0),
)

# Usar menu_atual (já atualizado pelos callbacks)
menu = st.session_state['menu_atual']
_menu_prev_rendered = st.session_state.get('_menu_prev_rendered')
st.session_state['_menu_prev_rendered'] = menu

if menu != "Sobre":
    from utils.ui_polish import WORKSPACE_CSS
    st.html(WORKSPACE_CSS)
from utils.tc_design import DESIGN_CSS as _DESIGN_CSS
st.html(_DESIGN_CSS)

CACHE_DEPENDENCIAS_POR_ABA = {
    "Snapshot": ["critical_screens"],
    "Cockpit": ["critical_screens"],
    "Garantias de Arranjo": ["bloprudencial"],
    "Rankings": ["principal", "capital", "derived_metrics"],
    "Tabela de Peers": ["critical_screens"],
    "Evolução": ["principal", "passivo", "ativo", "capital"],
    "Scatter Plot": ["principal", "capital", "derived_metrics"],
    "DRE (Ind. e Congl.)": ["dre", "principal", "dre_individual", "principal_individual"],
    "Carteira 4.966": ["carteira_instrumentos", "ativo"],
    "Estatísticas Crédito BC": ["mercado_credito_sgs", "scr_data", "scr_segmento", "mercado_imobiliario"],
    "Taxas de Juros por Produto": ["taxas_juros_historico"],
    "Pagamentos": ["spb_meios_pagamento"],
    "Explorador COSIF": ["bloprudencial", "cosif_4010"],
    "Atualizar Base": [
        "principal", "capital", "ativo", "passivo", "dre", "carteira_pf",
        "carteira_pj", "carteira_instrumentos", "bloprudencial", "taxas_juros_historico",
        "spb_meios_pagamento", "scr_data", "mercado_credito_sgs", "mercado_imobiliario",
        "derived_metrics", "derived_metrics_individual",
    ],
}


def _nota_cache_dependencia(cache_nome: str) -> str:
    if cache_nome == "derived_metrics":
        return "calculado automaticamente (DRE + principal)"
    if cache_nome == "derived_metrics_individual":
        return "calculado automaticamente (DRE individual + principal individual)"
    if cache_nome == "bloprudencial":
        return "fonte mensal BLOPRUDENCIAL (BCB)"
    if cache_nome == "taxas_juros_historico":
        return "histórico batch consolidado de taxas de juros (BCB)"
    if cache_nome == "scr_data":
        return "SCR.data — ZIPs anuais do PDA/BCB agregados por UF, segmento, porte e produto"
    if cache_nome == "scr_segmento":
        return "SCR.data no leiaute planilha (coluna sr) — PDA/BCB, agregado por segmento, produto e porte"
    if cache_nome == "mercado_credito_sgs":
        return "séries mensais agregadas do Sistema Gerenciador de Séries Temporais do BCB"
    if cache_nome == "mercado_imobiliario":
        return "Mercado Imobiliário — Olinda/BCB; contratação, estoque e imóveis; BNDU excluído"
    if cache_nome == "spb_meios_pagamento":
        return "Pagamentos - 12 datasets Olinda (MPV_DadosAbertos, BCB)"
    if cache_nome == "critical_screens":
        return "parquet curado materializado a partir de principal/capital/ativo/passivo/carteiras/BLOPRUDENCIAL"
    return "extração/cache padrão"


def _render_cache_status_por_aba(menu_nome: str) -> None:
    if not _debug_liberado():
        return
    if (
        menu_nome == "Taxas de Juros por Produto"
        and not st.session_state.get("modo_diagnostico")
    ):
        return
    caches = CACHE_DEPENDENCIAS_POR_ABA.get(menu_nome)
    if menu_nome == "DRE (Ind. e Congl.)" and st.session_state.get("dre_consolidada_tipo_visualizacao") == "Balanço, DRE e Carteira (Congl.)":
        caches = ["bloprudencial", "ativo", "dre", "capital", "principal", "carteira_instrumentos"]
    if menu_nome == "Snapshot" and st.session_state.get("snapshot_base") == "Individual":
        caches = ["principal_individual", "derived_metrics_individual"]
    if not caches:
        return
    # Observabilidade: sem a cobertura real em disco é impossível distinguir
    # "o dado não existe" de "o cache está degradado" sem acesso ao servidor.
    linhas_cobertura = []
    for cache_nome in caches:
        try:
            info = _cobertura_cache(cache_nome)
        except Exception:
            continue
        if not info["existe"]:
            linhas_cobertura.append({"Cache": cache_nome, "Cobertura": "ausente", "Mais recente": "—", "Atualizado em": "—"})
            continue
        linhas_cobertura.append({
            "Cache": cache_nome,
            "Cobertura": f"{info['total_periodos']} períodos",
            "Mais recente": periodo_para_exibicao(info["periodo_mais_recente"]) if info["periodo_mais_recente"] else "—",
            "Atualizado em": info["atualizado_em"],
        })

    rotulo = "Cachês necessários para esta aba"
    referencia = next(
        (linha["Mais recente"] for linha in linhas_cobertura if linha["Mais recente"] != "—"),
        None,
    )
    if referencia:
        rotulo = f"{rotulo} — base até {referencia}"

    with st.expander(rotulo, expanded=False):
        st.markdown(
            "\n".join([f"- `{cache_nome}` — {_nota_cache_dependencia(cache_nome)}" for cache_nome in caches])
        )
        if linhas_cobertura:
            st.dataframe(pd.DataFrame(linhas_cobertura), width="stretch", hide_index=True)
        if any(c in {"derived_metrics", "derived_metrics_individual"} for c in caches):
            st.caption("Métricas derivadas não possuem extração direta no BCB.")


if menu not in {"Explorador COSIF", "Garantias de Arranjo", "DRE (Ind. e Congl.)"} and (menu not in {"Snapshot", "Cockpit"} or _modo_diagnostico()) and _debug_liberado():
    _render_cache_status_por_aba(menu)

# Sidebar apenas para informações básicas
with st.sidebar:
    st.markdown('<p class="sidebar-title">toma.conta</p>', unsafe_allow_html=True)
    st.markdown('<p class="sidebar-subtitle">análise de instituições financeiras brasileiras</p>', unsafe_allow_html=True)
    st.markdown('<p class="sidebar-author">por matheus prates, cfa</p>', unsafe_allow_html=True)

    st.markdown("")

    with st.expander("controle avançado"):
        manager_sidebar = get_cache_manager()
        cache_curado = manager_sidebar.get_cache("critical_screens") if manager_sidebar else None
        if cache_curado is not None and (cache_curado.arquivo_dados.exists() or cache_curado.arquivo_dados_pickle.exists()):
            st.success("critical_screens materializado")
        else:
            st.warning("critical_screens ainda não materializado")

        bundle_id_runtime, bundle_rows_runtime = _published_bundle_status_for_ui()
        st.caption(f"**bundle carregado:** `{bundle_id_runtime}`")
        if bundle_rows_runtime:
            with st.expander("identidade dos artefatos", expanded=False):
                st.dataframe(pd.DataFrame(bundle_rows_runtime), width="stretch", hide_index=True)

        # Informações detalhadas do cache
        st.markdown("**status do cache**")
        cache_info = get_cache_info_detalhado()
        fonte = st.session_state.get('cache_fonte', 'desconhecida')

        if cache_info['existe']:
            st.caption(f"**caminho:** `{cache_info['caminho']}`")
            st.caption(f"**modificado:** {cache_info['data_formatada']}")
            st.caption(f"**tamanho:** {cache_info['tamanho_formatado']}")
            st.caption(f"**fonte:** {fonte}")

            # Mostrar info do cache_info.txt se existir
            info_cache = ler_info_cache()
            if info_cache:
                st.caption(f"{info_cache.replace(chr(10), ' | ')}")
        else:
            st.warning("cache não encontrado no disco")

        # Botão para forçar recarregamento do cache local
        st.button(
            "recarregar cache do disco",
            width='stretch',
            on_click=_recarregar_cache_callback,
        )

        st.markdown("---")
        st.markdown("**diagnóstico**")
        st.toggle(
            "modo diagnóstico",
            value=False,
            key="modo_diagnostico",
            help="exibe memória aproximada, tamanho do recorte do cache derivado e tempos de execução",
        )
        if st.session_state.get("modo_diagnostico"):
            with st.expander("diagnóstico IFData (Rel. 1)", expanded=False):
                periodo_default = _inferir_periodo_api_padrao()
                termo_busca = st.text_input("instituição (texto exato ou parcial)", value="DOCK IP", key="diag_ifdata_texto")
                periodo_api = st.text_input("período (YYYYMM)", value=periodo_default, key="diag_ifdata_periodo")
                if st.button("rodar diagnóstico", key="diag_ifdata_run"):
                    with st.spinner("consultando IFData (Rel. 1)..."):
                        resultado = _diagnosticar_ifdata_resumo(periodo_api.strip(), termo_busca.strip())

                    if resultado.get("erro"):
                        st.error(resultado["erro"])
                    else:
                        st.caption(f"Período: {resultado['periodo']} | Termo: {resultado['termo']}")
                        st.caption(f"Cadastro: {resultado['cadastro_total']} linhas | Valores (Rel. 1): {resultado['valores_total']} linhas")
                        if resultado["cadastro_match"]:
                            st.markdown("**Matches no cadastro (exemplos):**")
                            st.write(resultado["cadastro_match"])
                        else:
                            st.warning("Nenhum match no cadastro para o termo informado.")

                        if resultado["codinst_match"]:
                            st.caption(f"CodInst encontrados: {', '.join(resultado['codinst_match'][:10])}")
                        else:
                            st.warning("Nenhum CodInst encontrado para o termo.")

                        if resultado["vars_resumo_match"]:
                            st.markdown("**Variáveis do Rel. 1 encontradas para a IF:**")
                            st.write(resultado["vars_resumo_match"])
                        else:
                            st.warning("Nenhuma variável do Rel. 1 (Resumo) encontrada para essa IF.")

        st.markdown("---")
        st.markdown("**atualizar dados (admin)**")
        st.caption("este painel foi simplificado. use o menu **Atualizar Base** para extração e publicação.")
        st.button(
            "ir para Atualizar Base",
            width='stretch',
            key="sidebar_ir_atualizar_base",
            on_click=_nav_para_menu,
            args=("Atualizar Base",),
        )

AVISO_CARTEIRA_REFERENCIA = (
    "Carteira de referência desta tela: Carteira de Crédito Bruta do Rel. 2 (Ativo), o valor contábil bruto das "
    "operações de crédito (e1 + f1 + g1 + h1), antes da provisão. A aba Carteira 4.966 usa o Total Geral do Rel. 16: "
    "a carteira ativa por carteira de risco (C1 a C5), mais a não informada, o exterior e o não individualizado. "
    "Os dois totais não batem; para comparar bancos ou trimestres, use sempre o mesmo."
)


def _evolucao_enriquecer(df_ano, df_ev, instituicao):
    """Core Funding, Carteira, ROE e capital da Evolução, usados pela aba e pelas exportações."""
    evolucao_avisos = []
    def _numeric_series(dataframe, coluna):
        if coluna in dataframe.columns:
            return pd.to_numeric(dataframe[coluna], errors="coerce")
        return pd.Series(np.nan, index=dataframe.index, dtype="float64")

    # Core Funding: Captações (e) + Instrumentos de Dívida Elegíveis a Capital (h) do Passivo (Rel. 3)
    core_funding_series = None
    core_funding_memoria_map = {}
    core_funding_trace_map = {}
    core_funding_fallback_reason = None
    try:
        periodos_evo = df_ano.get("Período", pd.Series(dtype="object")).dropna().unique().tolist()
        # O Rel. 3 pode trazer [IF CodInst] no lugar do nome (Dez/25).
        # Preserve a identidade da instituição selecionada antes do filtro do parquet.
        codinsts_evo = tuple(sorted({
            codigo for codigo in df_ev.get("CodInst", pd.Series(dtype="object")).map(normalize_institution_code)
            if codigo
        }))
        cache_passivo = _carregar_passivo_evolucao_slice(
            _cache_version_token("passivo"),
            tuple(periodos_evo),
            instituicao,
            codinsts_evo,
        )
        cache_passivo = _aplicar_aliases_df(cache_passivo, st.session_state.get("dict_aliases", {}))

        col_capt = _resolver_coluna_peers(
            cache_passivo,
            [
                "Captações (e) = (a) + (b) + (c) + (d)",
                "Captações (e)",
                "Captações",
                "Captacoes (e)",
            ],
        )
        col_instr = _resolver_coluna_peers(
            cache_passivo,
            [
                "Instrumentos de Dívida Elegíveis a Capital (h)",
                "Instrumentos de Divida Elegiveis a Capital (h)",
                "Instrumentos de Dívida Elegíveis a Capital",
                "Instrumentos de Divida Elegiveis a Capital",
            ],
        )
        if col_capt or col_instr:
            core_map = {}
            for periodo in periodos_evo:
                df_cap_per = cache_passivo[
                    (cache_passivo.get("Instituição", pd.Series(dtype="object")).astype(str) == str(instituicao))
                    & (cache_passivo.get("Período", pd.Series(dtype="object")).astype(str) == str(periodo))
                ].copy()
                cap_val = pd.to_numeric(df_cap_per.get(col_capt), errors="coerce").sum(min_count=1) if col_capt else np.nan
                ins_val = pd.to_numeric(df_cap_per.get(col_instr), errors="coerce").sum(min_count=1) if col_instr else np.nan
                core_resolved = resolve_core_funding_value(
                    year_ref=_periodo_ano_int(periodo),
                    captacoes_value=cap_val,
                    instrumentos_value=ins_val,
                )
                core_map[periodo] = core_resolved.get("value")
                core_funding_memoria_map[periodo] = {"captacoes": cap_val, "instr_capital": ins_val}
                core_funding_trace_map[str(periodo)] = {
                    "status": core_resolved.get("source_kind"),
                    "source": core_resolved.get("source_field"),
                }
            core_funding_series = df_ano.get("Período", pd.Series(index=df_ano.index)).map(core_map)
        else:
            core_funding_fallback_reason = "colunas estruturantes do Rel. 3 indisponíveis"
    except Exception:
        core_funding_series = None
        core_funding_fallback_reason = "falha ao reconstruir Core Funding pelo Rel. 3"

    if core_funding_series is None:
        core_funding_series = _numeric_series(df_ano, "Captações")
        core_funding_memoria_map = {}
        if core_funding_fallback_reason is None:
            core_funding_fallback_reason = "cache de passivo indisponível"
        for _, row_ano in df_ano.iterrows():
            periodo_ref = str(row_ano.get("Período") or "")
            cap_value = _coerce_numeric_value(row_ano.get("Captações"))
            core_funding_trace_map[periodo_ref] = {
                "status": "fallback_capitacoes_view" if cap_value is not None else "missing",
                "source": "Captações (base da aba Evolução)",
                "note": (
                    "A visualização caiu defensivamente para Captações porque a reconstrução completa pelo Rel. 3 não ficou disponível."
                    if cap_value is not None
                    else "Sem Captações disponíveis para sustentar o fallback desta visualização."
                ),
            }
    df_ano["Core Funding"] = core_funding_series
    if core_funding_fallback_reason:
        evolucao_avisos.append(
            "Core Funding* em fallback para Captações nesta visualização, "
            f"porque a reconstrução pelo Rel. 3 não ficou disponível ({core_funding_fallback_reason})."
        )
    else:
        periodos_core_missing_component = [
            str(row_label)
            for _, row_label in df_ano.loc[
                df_ano["Período"].astype(str).map(lambda p: core_funding_trace_map.get(str(p), {}).get("status"))
                == "missing_required_component",
                "LabelPeriodo",
            ].dropna().items()
        ]
        if periodos_core_missing_component:
            evolucao_avisos.append(
                "Core Funding* indisponível para "
                + ", ".join(periodos_core_missing_component)
                + " por ausência de um dos componentes obrigatórios do Rel. 3."
            )
        periodos_core_missing_source = [
            str(row_label)
            for _, row_label in df_ano.loc[
                df_ano["Período"].astype(str).map(lambda p: core_funding_trace_map.get(str(p), {}).get("status"))
                == "missing",
                "LabelPeriodo",
            ].dropna().items()
        ]
        if periodos_core_missing_source:
            evolucao_avisos.append(
                "Core Funding* indisponível para "
                + ", ".join(periodos_core_missing_source)
                + " por ausência de insumo suficiente no Rel. 3."
            )

    # Carteira de Crédito Bruta: preferir cálculo direto do Rel. 2 (Ativo)
    carteira_bruta_series = None
    carteira_memoria_map = {}
    carteira_trace_map = {}
    try:
        periodos_evo = df_ano.get("Período", pd.Series(dtype="object")).dropna().unique().tolist()

        def _periodo_tri_key(periodo_txt: str) -> Optional[str]:
            parsed = _parse_periodo(periodo_txt)
            if not parsed:
                return None
            parte, ano, _ = parsed
            tri = _parte_periodo_para_trimestre_idx(parte)
            if tri is None:
                return None
            return f"{tri}/{ano}"

        periodos_evo_expand = []
        for p in periodos_evo:
            parsed = _parse_periodo(p)
            if not parsed:
                continue
            parte, ano, _ = parsed
            tri = _parte_periodo_para_trimestre_idx(parte)
            if tri is None:
                continue
            periodos_evo_expand.append(f"{tri}/{ano}")
            mes_map = {1: "03", 2: "06", 3: "09", 4: "12"}
            mes = mes_map.get(tri)
            if mes:
                periodos_evo_expand.append(f"{mes}/{ano}")

        cache_ativo = _carregar_cache_relatorio_slice(
            "ativo",
            _cache_version_token("ativo"),
            tuple(sorted(set(periodos_evo_expand))) if periodos_evo_expand else tuple(periodos_evo),
            (instituicao,),
        )
        cache_ativo = _aplicar_aliases_df(cache_ativo, st.session_state.get("dict_aliases", {}))
        col_e1 = _resolver_coluna_peers(cache_ativo, ["Valor Contábil Bruto (e1)", "Valor Contabil Bruto (e1)"])
        col_f1 = _resolver_coluna_peers(cache_ativo, ["Valor Contábil Bruto (f1)", "Valor Contabil Bruto (f1)"])
        col_g1 = _resolver_coluna_peers(cache_ativo, ["Valor Contábil Bruto (g1)", "Valor Contabil Bruto (g1)"])
        col_h1 = _resolver_coluna_peers(cache_ativo, ["Valor Contábil Bruto (h1)", "Valor Contabil Bruto (h1)"])
        col_e = _resolver_coluna_peers(cache_ativo, ["Operações de Crédito (e)", "Operacoes de Credito (e)"])
        col_f = _resolver_coluna_peers(cache_ativo, ["Operações de Arrendamento Financeiro (f)", "Operacoes de Arrendamento Financeiro (f)"])
        col_g = _resolver_coluna_peers(
            cache_ativo,
            ["Outras Operações com Características de Concessão de Crédito (g)", "Outras Operacoes com Caracteristicas de Concessao de Credito (g)"],
        )
        col_h = _resolver_coluna_peers(
            cache_ativo,
            ["Valores a Receber de Transações de Pagamentos - Usuários Finais (Pós-pago) (h)",
             "Valores a Receber de Transacoes de Pagamentos - Usuarios Finais (Pos-pago) (h)"],
        )
        col_d1 = _resolver_coluna_peers(cache_ativo, ["Operações de Crédito (d1)", "Operacoes de Credito (d1)"])
        col_e1_alt = _resolver_coluna_peers(cache_ativo, ["Arrendamento Mercantil a Receber (e1)", "Arrendamento Mercantil a Receber"])
        col_f_outros = _resolver_coluna_peers(
            cache_ativo,
            ["Outros Créditos - Líquido de Provisão (f)", "Outros Creditos - Liquido de Provisao (f)", "Outros Créditos - Líquido de Provisão"],
        )
        if col_e1 or col_f1 or col_g1 or col_h1:
            cache_ativo = cache_ativo.copy()
            cache_ativo["_tri_key"] = cache_ativo.get("Período", pd.Series(dtype="object")).astype(str).map(_periodo_tri_key)
            anos = cache_ativo.get("Período", pd.Series(dtype="object")).astype(str).map(_periodo_ano_int)
            for col_name in [col_d1, col_e1_alt, col_f_outros, col_e1, col_f1, col_g1, col_h1, col_e, col_f, col_g, col_h]:
                if col_name:
                    cache_ativo[col_name] = pd.to_numeric(cache_ativo.get(col_name), errors="coerce")
            cache_ativo["_carteira_bruta"] = [
                resolve_carteira_credito_bruta_value(
                    year_ref=int(ano_ref) if pd.notna(ano_ref) else None,
                    legacy_credito_value=row.get(col_d1) if col_d1 else None,
                    legacy_arrendamento_value=row.get(col_e1_alt) if col_e1_alt else None,
                    legacy_outros_value=row.get(col_f_outros) if col_f_outros else None,
                    vcb_credito_value=row.get(col_e1) if col_e1 else None,
                    vcb_arrendamento_value=row.get(col_f1) if col_f1 else None,
                    vcb_outras_ops_value=row.get(col_g1) if col_g1 else None,
                    vcb_pagamentos_value=row.get(col_h1) if col_h1 else None,
                    net_credito_value=row.get(col_e) if col_e else None,
                    net_arrendamento_value=row.get(col_f) if col_f else None,
                    net_outras_ops_value=row.get(col_g) if col_g else None,
                    net_pagamentos_value=row.get(col_h) if col_h else None,
                ).get("value")
                for ano_ref, (_, row) in zip(anos, cache_ativo.iterrows())
            ]
            cache_ativo["_carteira_status"] = [
                str(
                    resolve_carteira_credito_bruta_value(
                        year_ref=int(ano_ref) if pd.notna(ano_ref) else None,
                        legacy_credito_value=row.get(col_d1) if col_d1 else None,
                        legacy_arrendamento_value=row.get(col_e1_alt) if col_e1_alt else None,
                        legacy_outros_value=row.get(col_f_outros) if col_f_outros else None,
                        vcb_credito_value=row.get(col_e1) if col_e1 else None,
                        vcb_arrendamento_value=row.get(col_f1) if col_f1 else None,
                        vcb_outras_ops_value=row.get(col_g1) if col_g1 else None,
                        vcb_pagamentos_value=row.get(col_h1) if col_h1 else None,
                        net_credito_value=row.get(col_e) if col_e else None,
                        net_arrendamento_value=row.get(col_f) if col_f else None,
                        net_outras_ops_value=row.get(col_g) if col_g else None,
                        net_pagamentos_value=row.get(col_h) if col_h else None,
                    ).get("source_kind")
                    or ""
                )
                for ano_ref, (_, row) in zip(anos, cache_ativo.iterrows())
            ]
            cache_ativo["_carteira_source"] = [
                str(
                    resolve_carteira_credito_bruta_value(
                        year_ref=int(ano_ref) if pd.notna(ano_ref) else None,
                        legacy_credito_value=row.get(col_d1) if col_d1 else None,
                        legacy_arrendamento_value=row.get(col_e1_alt) if col_e1_alt else None,
                        legacy_outros_value=row.get(col_f_outros) if col_f_outros else None,
                        vcb_credito_value=row.get(col_e1) if col_e1 else None,
                        vcb_arrendamento_value=row.get(col_f1) if col_f1 else None,
                        vcb_outras_ops_value=row.get(col_g1) if col_g1 else None,
                        vcb_pagamentos_value=row.get(col_h1) if col_h1 else None,
                        net_credito_value=row.get(col_e) if col_e else None,
                        net_arrendamento_value=row.get(col_f) if col_f else None,
                        net_outras_ops_value=row.get(col_g) if col_g else None,
                        net_pagamentos_value=row.get(col_h) if col_h else None,
                    ).get("source_field")
                    or ""
                )
                for ano_ref, (_, row) in zip(anos, cache_ativo.iterrows())
            ]
            bruta_map = (
                cache_ativo.groupby("_tri_key", dropna=True)["_carteira_bruta"]
                .sum(min_count=1)
                .to_dict()
            )
            comp_cols = [c for c in [col_d1, col_e1_alt, col_f_outros, col_e1, col_f1, col_g1, col_h1] if c]
            if comp_cols:
                cache_ativo["_d1"] = pd.to_numeric(cache_ativo.get(col_d1), errors="coerce") if col_d1 else np.nan
                cache_ativo["_e1_alt"] = pd.to_numeric(cache_ativo.get(col_e1_alt), errors="coerce") if col_e1_alt else np.nan
                cache_ativo["_f_outros"] = pd.to_numeric(cache_ativo.get(col_f_outros), errors="coerce") if col_f_outros else np.nan
                cache_ativo["_e1"] = pd.to_numeric(cache_ativo.get(col_e1), errors="coerce") if col_e1 else np.nan
                cache_ativo["_f1"] = pd.to_numeric(cache_ativo.get(col_f1), errors="coerce") if col_f1 else np.nan
                cache_ativo["_g1"] = pd.to_numeric(cache_ativo.get(col_g1), errors="coerce") if col_g1 else np.nan
                cache_ativo["_h1"] = pd.to_numeric(cache_ativo.get(col_h1), errors="coerce") if col_h1 else np.nan
                cache_ativo["_net_e"] = pd.to_numeric(cache_ativo.get(col_e), errors="coerce") if col_e else np.nan
                cache_ativo["_net_f"] = pd.to_numeric(cache_ativo.get(col_f), errors="coerce") if col_f else np.nan
                cache_ativo["_net_g"] = pd.to_numeric(cache_ativo.get(col_g), errors="coerce") if col_g else np.nan
                cache_ativo["_net_h"] = pd.to_numeric(cache_ativo.get(col_h), errors="coerce") if col_h else np.nan

                def _agg_nonempty_text(series: pd.Series) -> str:
                    for value in series.tolist():
                        texto = str(value or "").strip()
                        if texto:
                            return texto
                    return ""

                comp_df = cache_ativo.groupby("_tri_key", dropna=True).agg(
                    d1=("_d1", "sum"),
                    e1_alt=("_e1_alt", "sum"),
                    f_outros=("_f_outros", "sum"),
                    e1=("_e1", "sum"),
                    f1=("_f1", "sum"),
                    g1=("_g1", "sum"),
                    h1=("_h1", "sum"),
                    net_e=("_net_e", "sum"),
                    net_f=("_net_f", "sum"),
                    net_g=("_net_g", "sum"),
                    net_h=("_net_h", "sum"),
                    status=("_carteira_status", _agg_nonempty_text),
                    source=("_carteira_source", _agg_nonempty_text),
                ).reset_index()
                carteira_memoria_map = {
                    str(r["_tri_key"]): {
                        "d1": r["d1"], "e1_alt": r["e1_alt"], "f_outros": r["f_outros"],
                        "e1": r["e1"], "f1": r["f1"], "g1": r["g1"], "h1": r["h1"],
                        "net_e": r["net_e"], "net_f": r["net_f"], "net_g": r["net_g"], "net_h": r["net_h"],
                        "status": r["status"], "source": r["source"],
                    }
                    for _, r in comp_df.iterrows()
                }
                carteira_trace_map = {
                    str(r["_tri_key"]): {
                        "status": r["status"],
                        "source": r["source"],
                        "note": (
                            "Sem componentes brutos completos para a regra canônica do período; valor caiu explicitamente para a soma líquida e+f+g+h."
                            if str(r["status"] or "").strip() == "fallback_net_components"
                            else (
                                "Um ou mais componentes obrigatórios da carteira bruta ficaram ausentes no Rel. 2 para o período."
                                if str(r["status"] or "").strip() == "missing_required_component"
                                else ""
                            )
                        ),
                    }
                    for _, r in comp_df.iterrows()
                }
            carteira_bruta_series = df_ano.get("Período", pd.Series(index=df_ano.index)).astype(str).map(_periodo_tri_key).map(bruta_map)
    except Exception:
        carteira_bruta_series = None

    carteira_credito_base = _numeric_series(df_ano, _prefer_carteira_bruta(list(df_ano.columns)))
    if carteira_bruta_series is not None:
        df_ano["Carteira de Crédito Bruta"] = carteira_bruta_series.combine_first(carteira_credito_base)
    else:
        df_ano["Carteira de Crédito Bruta"] = carteira_credito_base
    # ROE na Evolução: usar exatamente o mesmo valor já calculado para Peers (coluna canônica).
    col_roe = "ROE Ac. Anualizado (%)" if "ROE Ac. Anualizado (%)" in df_ano.columns else (
        "ROE Ac. YTD an. (%)" if "ROE Ac. YTD an. (%)" in df_ano.columns else None
    )
    if col_roe:
        df_ano["ROE Ac. Anualizado (%)"] = pd.to_numeric(df_ano[col_roe], errors="coerce")
    else:
        # Fallback defensivo: recalcula com o mesmo critério da Peers se a coluna não existir.
        roe_peers_inst = _calcular_roe_alinhado_peers_para_instituicao(df_ev, instituicao)
        if not roe_peers_inst.empty:
            df_ano = df_ano.merge(
                roe_peers_inst.rename(columns={"ROE Ac. Anualizado (%)": "_roe_peers"}),
                on=["Ano", "Tri"],
                how="left",
            )
            df_ano["ROE Ac. Anualizado (%)"] = pd.to_numeric(df_ano["_roe_peers"], errors="coerce")
            df_ano = df_ano.drop(columns=["_roe_peers"], errors="ignore")
        else:
            df_ano["ROE Ac. Anualizado (%)"] = np.nan
    df_ano["Carteira de Crédito Bruta / PL"] = np.where(
        pd.to_numeric(df_ano.get("Patrimônio Líquido"), errors="coerce") != 0,
        pd.to_numeric(df_ano["Carteira de Crédito Bruta"], errors="coerce") / pd.to_numeric(df_ano.get("Patrimônio Líquido"), errors="coerce"),
        np.nan,
    )
    periodos_capital_evolucao = tuple(
        df_ano.get("Período", pd.Series(dtype="object")).dropna().astype(str).unique().tolist()
    )
    df_capital_idx = _construir_indices_capital_instituicao_slice(
        _cache_version_token("capital"),
        _alias_signature_cache_key(),
        periodos_capital_evolucao,
        instituicao,
    )
    if not df_capital_idx.empty:
        # Merge por chave temporal robusta (Ano/Tri) para cobrir variações de formato de Período
        # entre bases (ex.: "12/2021" vs "4/2021").
        df_capital_idx = df_capital_idx.copy()
        chave_cap = df_capital_idx["Período"].astype(str).apply(_parse_periodo)
        df_capital_idx["Ano"] = chave_cap.apply(lambda x: x[1] if x else np.nan)
        df_capital_idx["Tri"] = chave_cap.apply(lambda x: _parte_periodo_para_trimestre_idx(x[0]) if x else np.nan)
        df_ano = df_ano.merge(
            df_capital_idx,
            on=["Período", "Instituição", "Ano", "Tri"],
            how="left",
            suffixes=("", "_capital_idx"),
        )
        for col_cap in [
            "Índice de Capital Principal (CET1)",
            "Índice de Capital T1 (%)",
            "Índice de Basileia Total (%)",
        ]:
            col_cap_idx = f"{col_cap}_capital_idx"
            if col_cap_idx in df_ano.columns:
                if col_cap in df_ano.columns:
                    df_ano[col_cap] = pd.to_numeric(df_ano[col_cap], errors="coerce").combine_first(
                        pd.to_numeric(df_ano[col_cap_idx], errors="coerce")
                    )
                else:
                    df_ano[col_cap] = pd.to_numeric(df_ano[col_cap_idx], errors="coerce")
    else:
        df_ano["Índice de Capital Principal (CET1)"] = np.nan
        df_ano["Índice de Capital T1 (%)"] = np.nan
        df_ano["Índice de Basileia Total (%)"] = np.nan
    return df_ano, core_funding_trace_map, core_funding_memoria_map, carteira_trace_map, carteira_memoria_map, evolucao_avisos


def _fmt_pct(v):
    if pd.isna(v):
        return "-"
    try:
        v_num = float(v)
        v_pct = v_num * 100
        return f"{v_pct:.1f}%".replace(".", ",")
    except Exception:
        return "-"


def _evolucao_tabela(df_ano):
    """Séries do gráfico e indicadores da tabela, formatados como na aba."""
    graf_cols = {
        "Lucro Líquido": "Lucro Líquido Acumulado YTD",
        "Patrimônio Líquido": "Patrimônio Líquido",
        "Carteira de Crédito*": "Carteira de Crédito Bruta",
        "Core Funding*": "Core Funding",
    }
    df_graph = pd.DataFrame({"Ano": df_ano["Ano"]})
    for k, c in graf_cols.items():
        df_graph[k] = pd.to_numeric(df_ano.get(c), errors="coerce")
    df_metric = pd.DataFrame({
        "Métrica": [
            "ROE Ac. Anualizado (%)",
            "Carteira de Crédito* / PL",
            "Índice de Capital Principal (CET1)",
            "Índice de Capital T1 (%)",
            "Índice de Basileia Total (%)",
        ]
    })
    for _, row in df_ano.iterrows():
        periodo_label = row.get("LabelPeriodo", str(int(row["Ano"])))
        df_metric[periodo_label] = [
            row.get("ROE Ac. Anualizado (%)"),
            row.get("Carteira de Crédito Bruta / PL"),
            row.get("Índice de Capital Principal (CET1)"),
            row.get("Índice de Capital T1 (%)"),
            row.get("Índice de Basileia Total (%)"),
        ]

    def _fmt_valor_br(v):
        if pd.isna(v):
            return "-"
        try:
            return f"{float(v):,.0f}".replace(",", ".")
        except Exception:
            return "-"

    def _fmt_evol(v, m):
        if pd.isna(v):
            return "-"
        if m in ("ROE Ac. Anualizado (%)", "Índice de Basileia Total (%)", "Índice de Capital Principal (CET1)", "Índice de Capital T1 (%)"):
            return _fmt_pct(v)
        if m == "Carteira de Crédito* / PL":
            return f"{float(v):.1f}x".replace(".", ",")
        return _fmt_valor_br(v)

    df_show = df_metric.copy()
    for c in df_show.columns[1:]:
        df_show[c] = [_fmt_evol(v, m) for v, m in zip(df_metric[c], df_metric["Métrica"])]
    return df_graph, df_metric, df_show


def _instituicao_principal_por_codigo(codigo):
    """Nome da instituição na base principal a partir do código do conglomerado."""
    alvo = normalize_institution_code(codigo)
    dados = _carregar_dados_periodos_preparados(_cache_version_token("principal"), _alias_signature_cache_key())
    for periodo in sorted(dados or {}, key=lambda p: (_parse_periodo(str(p)) or (0, 0, 0))[1], reverse=True):
        df_periodo = dados[periodo]
        if df_periodo is None or df_periodo.empty or "CodInst" not in df_periodo.columns:
            continue
        linhas = df_periodo[df_periodo["CodInst"].map(normalize_institution_code) == alvo]
        if not linhas.empty:
            return str(linhas["Instituição"].iloc[0])
    return None


def _evolucao_payload_exportacao(codigo):
    """Janela padrão da aba Evolução para uma instituição, ou None sem dados."""
    if not st.session_state.get("dados_capital"):
        carregar_dados_capital()
    instituicao = _instituicao_principal_por_codigo(codigo)
    if not instituicao:
        return None
    principal_token, alias_sig = _cache_version_token("principal"), _alias_signature_cache_key()
    contexto = _get_evolucao_filters_context(principal_token, alias_sig)
    validos = pd.DataFrame(list(contexto.get("periodos_validos", ())), columns=["Período", "Ano", "Tri"]).drop_duplicates().sort_values(["Ano", "Tri"])
    dezembros = validos[validos["Tri"] == 4]
    if dezembros.empty:
        return None
    inicio = dezembros.iloc[max(0, len(dezembros) - 5)]
    final = validos.iloc[-1]
    janela = list(dict.fromkeys([(ano, 4) for ano in range(int(inicio["Ano"]), int(final["Ano"]))] + [(int(final["Ano"]), int(final["Tri"]))]))
    periodos = validos[validos[["Ano", "Tri"]].apply(tuple, axis=1).isin(janela)]["Período"].astype(str).tolist()
    df_ev = _get_evolucao_instituicao_base_df(principal_token, alias_sig, instituicao, tuple(_expandir_periodos_evolucao_calculo(periodos)))
    if df_ev is None or df_ev.empty:
        return None
    df_ev = df_ev.copy()
    parsed = df_ev["Período"].astype(str).apply(_parse_periodo)
    df_ev["Ano"] = parsed.apply(lambda x: x[1] if x else None)
    df_ev["Tri"] = parsed.apply(lambda x: _parte_periodo_para_trimestre_idx(x[0]) if x else None)
    df_ev = df_ev.dropna(subset=["Ano", "Tri"]).copy()
    df_ev["Ano"], df_ev["Tri"] = df_ev["Ano"].astype(int), df_ev["Tri"].astype(int)
    df_inst = df_ev[(df_ev["Instituição"] == instituicao) & (df_ev[["Ano", "Tri"]].apply(tuple, axis=1).isin(janela))]
    if df_inst.empty:
        return None
    df_ano = df_inst.loc[df_inst.groupby(["Ano", "Tri"], observed=False).tail(1).index].sort_values(["Ano", "Tri"]).copy()
    meses = {1: "mar", 2: "jun", 3: "set", 4: "dez"}
    df_ano["LabelPeriodo"] = df_ano.apply(lambda r: f"{meses[int(r['Tri'])]}-{str(int(r['Ano']))[-2:]}", axis=1)
    df_ano, core_trace, _, carteira_trace, _, _ = _evolucao_enriquecer(df_ano, df_ev, instituicao)
    df_graph, _, df_show = _evolucao_tabela(df_ano)
    periodos_cols = list(df_show.columns[1:])
    df_visual, _, _ = _decorate_evolucao_visual_table(
        df_show, periodos_cols, instituicao=instituicao, df_ano=df_ano,
        core_funding_trace_map=core_trace, carteira_trace_map=carteira_trace,
    )
    return {
        "df_graph": df_graph, "df_show": df_visual, "periods": periodos_cols, "institution": instituicao,
        "queried_at": datetime.now(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M %Z"),
        "status_rows": _build_evolucao_export_status_rows(
            instituicao=instituicao, df_ano=df_ano, core_funding_trace_map=core_trace, carteira_trace_map=carteira_trace,
        ),
    }


def _codigo_comite_snapshot(df_bank_all, banco):
    """Código do conglomerado da instituição do Snapshot, ou None sem identidade."""
    frames = [df_bank_all]
    dados = _carregar_dados_periodos_preparados(_cache_version_token("principal"), _alias_signature_cache_key())
    for periodo in sorted(dados or {}, key=lambda p: (_parse_periodo(str(p)) or (0, 0, 0))[1], reverse=True)[:8]:
        frames.append(dados[periodo])
    for frame in frames:
        if frame is None or frame.empty or "CodInst" not in frame.columns or "Instituição" not in frame.columns:
            continue
        codigos = frame.loc[frame["Instituição"].astype(str) == str(banco), "CodInst"].map(normalize_institution_code).dropna()
        codigos = [c for c in codigos.unique().tolist() if c]
        if codigos:
            return codigos[-1]
    return None


def _periodos_comite_snapshot(codigo, individual):
    """Usa os últimos trimestres COSIF da própria instituição para as páginas contábeis."""
    from tabs.prudential_analysis import statement_catalog
    from utils.prudential_presentation import default_periods
    manager = get_cache_manager()
    cache_name = "balancete_individual" if individual else "bloprudencial"
    cache = manager.get_cache(cache_name)
    if cache is None or not cache.arquivo_dados.exists():
        return []
    data = statement_catalog(manager, _cache_version_token(cache_name), individual)
    available = data.loc[data.COD_CONGL.eq(codigo), "DATA_BASE"]
    quarters = available[available.str.endswith(("03", "06", "09", "12"))].unique().tolist()
    return sorted(default_periods(quarters, datetime.now(ZoneInfo("America/Sao_Paulo")).date()))


def _sincronizar_bloprudencial_publicado(manager):
    """Uma vez por sessão: traz a competência publicada pela tela de atualização."""
    if st.session_state.get("_bloprudencial_sincronizado"):
        return
    st.session_state["_bloprudencial_sincronizado"] = True
    from utils.individual_release_cache import ensure_published_bloprudencial, ensure_published_individual_statements
    try:
        manifesto = _carregar_manifest_release_cache(_CARTEIRA_4966_RELEASE_MANIFEST_URL, _EXPECTED_CACHE_RELEASE_TAG)
        caches = manifesto.get("caches") or {}
        atualizou = False
        if caches.get("bloprudencial"):
            atualizou = ensure_published_bloprudencial(manager.get_cache("bloprudencial"), caches["bloprudencial"], _CARTEIRA_4966_RELEASE_BASE_URL)
        if caches.get("balancete_individual"):
            atualizou = ensure_published_individual_statements(manager.get_cache("balancete_individual"), caches["balancete_individual"], _CARTEIRA_4966_RELEASE_BASE_URL) or atualizou
        if atualizou:
            st.cache_data.clear()
    except Exception as exc:
        # A base instalada continua válida; a falha fica visível, sem interromper a leitura.
        st.warning(f"Não foi possível conferir a base COSIF publicada: {exc}")


def _analise_comite_snapshot(codigo, periodos, individual=False):
    from tabs.prudential_analysis import load_analysis
    _sincronizar_bloprudencial_publicado(get_cache_manager())
    return load_analysis(get_cache_manager(), codigo, periodos, individual=individual)


def _material_comite_snapshot(snapshot, df_bank_all, codigo, periodos, individual=False):
    from utils.prudential_pptx import committee_slides
    from utils.snapshot_export_data import export_snapshot_package
    analise = _analise_comite_snapshot(codigo, periodos, individual)
    evolucao = None if individual else _evolucao_payload_exportacao(codigo)
    return export_snapshot_package(snapshot, df_bank_all, globals(),
                                   committee_slides=lambda prs: committee_slides(prs, analise, evolucao))


def _excel_comite_snapshot(codigo, periodos, individual=False):
    from utils.prudential_workbook import render_xlsx
    analise = _analise_comite_snapshot(codigo, periodos, individual)
    if individual:
        return render_xlsx(analise)
    return render_xlsx(analise, portfolio=_modelo_4966_por_codigo(codigo, analise.periods),
                       evolution=_evolucao_payload_exportacao(codigo))


def _modelo_4966_por_codigo(codigo, periodos_aaaamm):
    """Modelo do menu Carteira 4.966 para os fins de trimestre da seleção."""
    from utils.prudential_presentation import period_key_to_quarter
    manifesto = _carregar_manifest_release_cache(_CARTEIRA_4966_RELEASE_MANIFEST_URL, _EXPECTED_CACHE_RELEASE_TAG)
    token = _carteira_4966_release_token(manifesto)
    payload = json.dumps(manifesto, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    df_carteira, _ = load_carteira_4966_data(token, payload)
    if df_carteira is None or df_carteira.empty or "CodInst" not in df_carteira.columns:
        return None
    alvo = normalize_institution_code(codigo)
    df_inst = df_carteira[df_carteira["CodInst"].map(normalize_institution_code) == alvo].copy()
    if df_inst.empty:
        return None
    coluna = "Período" if "Período" in df_inst.columns else "Periodo"
    disponiveis = set(df_inst[coluna].astype(str))
    selecionados = ordenar_periodos([q for q in map(period_key_to_quarter, periodos_aaaamm) if q in disponiveis], reverso=False)
    if not selecionados:
        return None
    df_ativo_inst = pd.DataFrame()
    df_ativo, status = load_carteira_4966_ativo_periods(token, payload, carteira_4966_source_periods(selecionados))
    if status.get("valid") and df_ativo is not None and not df_ativo.empty:
        df_ativo = canonicalize_institution_history(df_ativo, base_dir=APP_DIR)
        # Como no menu: períodos históricos sem CodInst só se associam pelo nome.
        nomes = set(df_inst["Instituição"].dropna().astype(str).str.strip())
        mascara = df_ativo["Instituição"].astype(str).str.strip().isin(nomes)
        if "CodInst" in df_ativo.columns:
            mascara |= df_ativo["CodInst"].map(normalize_institution_code) == alvo
        df_ativo_inst = df_ativo[mascara].copy()
    return build_carteira_4966_model(df_inst, df_ativo_inst, selecionados)


DRE_VISUALIZACOES = ["Balanço, DRE e Carteira (Congl.)", "Balanço e DRE (Ind.)", "DRE Gerencial", "Conglomerado Prudencial", "DRE Individual"]
_DRE_VIEW_LABELS = {
    "Balanço, DRE e Carteira (Congl.)": "Análise · Prudencial",
    "Balanço e DRE (Ind.)": "Análise · Individual",
    "DRE Gerencial": "DRE reorganizada · IF.data",
    "Conglomerado Prudencial": "DRE · Prudencial",
    "DRE Individual": "DRE · Individual",
}
if st.session_state.get("dre_consolidada_tipo_visualizacao") not in DRE_VISUALIZACOES:
    st.session_state["dre_consolidada_tipo_visualizacao"] = DRE_VISUALIZACOES[0]
dre_consolidada_tipo = st.session_state["dre_consolidada_tipo_visualizacao"]
if menu == "DRE (Ind. e Congl.)":
    st.markdown("### Análise financeira")
    _dre_sources = {
        "Balanço, DRE e Carteira (Congl.)": "Nesta visão: BCB COSIF mensal e IF.data trimestral, conglomerado prudencial.",
        "Balanço e DRE (Ind.)": "Nesta visão: BCB COSIF 4010, fins de trimestre, instituição individual.",
        "DRE Gerencial": "Nesta visão: BCB IF.data trimestral, acumulado no semestre, perímetro selecionável.",
        "Conglomerado Prudencial": "Nesta visão: BCB IF.data trimestral, acumulado no ano, conglomerado prudencial.",
        "DRE Individual": "Nesta visão: BCB IF.data trimestral, acumulado no ano, instituição individual.",
    }
    render_module_help("DRE (Ind. e Congl.)", note=_dre_sources.get(dre_consolidada_tipo, ""))
    # Discreet, on a single line: narrow screens scroll the four views instead of wrapping them.
    with st.container(key="tc_fin_views"):
        st.markdown(
            """<style>
.st-key-tc_fin_views [data-testid="stElementContainer"]:has(style) { display:none; }
.st-key-tc_fin_export button p { white-space:nowrap; }
@media(min-width:641px) {
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-tc_fin_export) { flex-wrap:nowrap; }
  [data-testid="stHorizontalBlock"]:has(> [data-testid="stColumn"] .st-key-tc_fin_export) > [data-testid="stColumn"] { min-width:0; }
  [data-testid="stHorizontalBlock"] > [data-testid="stColumn"]:has(.st-key-tc_fin_export) { flex:0 0 7.5rem; min-width:7.5rem; }
}
.st-key-tc_fin_views [data-baseweb="button-group"] { flex-wrap:nowrap; overflow-x:auto; scrollbar-width:none; }
.st-key-tc_fin_views button { flex:0 0 auto; min-height:1.85rem; padding:.1rem .8rem; background:transparent; color:#626970; border-color:#E8EAED; }
.st-key-tc_fin_views button p { font-size:.82rem; white-space:nowrap; }
.st-key-tc_fin_views button[kind="segmented_controlActive"] { background:#F3F5F6; color:#24282E; border-color:#8A9099; }
.st-key-tc_fin_views button[kind="segmented_controlActive"] p { font-weight:600; }
</style>""",
            unsafe_allow_html=True,
        )
        dre_consolidada_tipo = st.segmented_control(
            "Visão contábil", options=DRE_VISUALIZACOES,
            key="dre_consolidada_tipo_visualizacao", label_visibility="collapsed",
            format_func=_DRE_VIEW_LABELS.get, selection_mode="single", width="content",
        )
    # A second click on the active segment deselects it in Streamlit.
    dre_consolidada_tipo = dre_consolidada_tipo or DRE_VISUALIZACOES[0]

CARTEIRA_4966_VISOES = ["Carteiras C1 a C5", "Estágios (4060)"]
carteira_4966_visao = CARTEIRA_4966_VISOES[0]
if menu == "Carteira 4.966":
    st.markdown("### Carteira 4.966")
    render_module_help("Carteira 4.966")
    with st.container(key="tc_carteira_views"):
        st.html(
            """<style>
.st-key-tc_carteira_views button { min-height:1.85rem; padding:.1rem .8rem; background:transparent; color:#626970; border-color:#E8EAED; }
.st-key-tc_carteira_views button p { font-size:.82rem; white-space:nowrap; }
.st-key-tc_carteira_views button[kind="segmented_controlActive"] { background:#F3F5F6; color:#24282E; border-color:#8A9099; }
.st-key-tc_carteira_views button[kind="segmented_controlActive"] p { font-weight:600; }
</style>"""
        )
        carteira_4966_visao = st.segmented_control(
            "Visão", options=CARTEIRA_4966_VISOES, default=CARTEIRA_4966_VISOES[0],
            key="carteira_4966_visao", label_visibility="collapsed", width="content",
        ) or CARTEIRA_4966_VISOES[0]

timer_box_menu = None
menu_timer_state_key = None
menu_timer_signature = None
t0_menu_timer = None
if (
    menu in MENU_PRINCIPAL + MENU_BCB
    and menu not in {"Snapshot", "Cockpit", "Garantias de Arranjo", "Tabela de Peers", "DRE (Ind. e Congl.)", "Evolução", "Rankings"}
    and (
        menu not in {"Taxas de Juros por Produto", "Explorador COSIF"}
        or st.session_state.get("modo_diagnostico")
    )
    and _debug_liberado()
):
    timer_box_menu = st.empty()
    menu_timer_state_key = f"timer_state_{menu}"
    menu_timer_signature = ("menu", menu)
    _timer_reset_if_selection_changed(menu_timer_state_key, menu_timer_signature)
    _timer_render_caption(menu_timer_state_key, timer_box_menu, f"Tempo de carregamento da aba {menu}")
    t0_menu_timer = time.perf_counter()

if menu == "Sobre":
    from tabs.about import render as render_about
    render_about(globals())


# GUARDA DO DISPATCHER: cada condição aparece uma única vez neste `if/elif`; uma tela
# com várias visões tem um ramo por visão, antes do ramo só com `menu == "X"`
# (scripts/check_menu_dispatch_uniqueness.py). Telas grandes ficam em tabs/<tela>.py
# e recebem os globais do app1 em `render(globals())`.
elif menu == "Snapshot":
    pagina_snapshot()

elif menu == "Cockpit":
    from tabs.cockpit import render as render_cockpit
    render_cockpit(globals())

elif menu == "Garantias de Arranjo":
    from tabs.arranjo_garantias import render as render_arranjo_garantias
    render_arranjo_garantias(globals())

elif menu == "Seguros":
    from tabs.seguros import render as render_seguros
    render_seguros()

elif menu == "FGC · Res. 5.114":
    from tabs.fgc_5114 import render as render_fgc_5114
    render_fgc_5114(get_cache_manager=get_cache_manager)

elif menu == "Grandes Bancos":
    # Módulo separável (grandes_bancos/): só esta tela o importa. Desligado, a rota cai na home.
    if _modulo_ativo("Grandes Bancos"):
        from tabs.grandes_bancos import render as render_grandes_bancos
        render_grandes_bancos()
    else:
        st.info("A tela Grandes Bancos está desligada nesta instalação.")

elif menu == "Tabela de Peers":
    from tabs.peers_table import render as render_peers_table_new
    render_peers_table_new(globals())


elif menu == "Conselho e Diretoria":
    from tabs.conselho_diretoria import render as render_conselho_diretoria
    render_conselho_diretoria(globals())

elif menu == "Evolução":
    from tabs.evolucao import render as render_evolucao
    render_evolucao(globals())


elif menu == "Scatter Plot":
    from tabs.scatter_plot import render as render_scatter_plot
    render_scatter_plot(globals())

elif menu == "Rankings":
    from tabs.rankings import render as render_rankings
    render_rankings(globals())

elif menu == "Explorador COSIF":
    st.markdown("### Explorador COSIF")
    render_module_help("Explorador COSIF")
    periodos_yyyymm = _listar_periodos_bloprudencial_disponiveis(_cache_version_token("bloprudencial"))
    _render_contas_cosif_unificado(periodos_yyyymm)

elif menu == "Balanço, DRE e DMPL (Ind.)":
    render_tab_cdsfn()

elif menu == "DRE (Ind. e Congl.)" and dre_consolidada_tipo == "DRE Gerencial":
    render_dre_ifdata_schema_app()

elif menu == "DRE (Ind. e Congl.)" and dre_consolidada_tipo == "Balanço, DRE e Carteira (Congl.)":
    from tabs.prudential_analysis import render as render_prudential_analysis
    _sincronizar_bloprudencial_publicado(get_cache_manager())
    render_prudential_analysis(
        get_cache_manager(), _cache_version_token,
        portfolio_model=_modelo_4966_por_codigo, evolution_payload=_evolucao_payload_exportacao,
    )

elif menu == "DRE (Ind. e Congl.)" and dre_consolidada_tipo == "Balanço e DRE (Ind.)":
    from tabs.prudential_analysis import render as render_prudential_analysis
    _sincronizar_bloprudencial_publicado(get_cache_manager())
    render_prudential_analysis(get_cache_manager(), _cache_version_token, individual=True)

elif menu == "DRE (Ind. e Congl.)" and dre_consolidada_tipo == "Conglomerado Prudencial":
    from tabs.dre_conglomerado import render as render_dre_conglomerado
    render_dre_conglomerado(globals())

elif menu == "DRE (Ind. e Congl.)" and dre_consolidada_tipo == "DRE Individual":
    from tabs.dre_individual import render as render_dre_individual
    render_dre_individual(globals())


elif menu == "Carteira 4.966" and carteira_4966_visao == "Estágios (4060)":
    from tabs.estagios_4060 import render as render_estagios_4060
    render_estagios_4060()
elif menu == "Carteira 4.966":
    from tabs.carteira_4966_view import render as render_carteira_4966_view
    render_carteira_4966_view(globals())
elif menu == "Taxas de Juros por Produto":
    from tabs.taxas_juros import render as render_taxas_juros
    render_taxas_juros(globals())

elif menu == "Pagamentos":
    from tabs.pagamentos import render as render_pagamentos
    render_pagamentos(globals())


elif menu == "Peer Adquirentes":
    from tabs.peer_adquirentes import render_peer_adquirentes

    render_peer_adquirentes()

elif menu == "Estatísticas Crédito BC":
    from tabs.mercado_credito import render_mercado_credito

    render_mercado_credito(_get_sgs_credit_cache(), get_cache_manager=get_cache_manager)

elif menu == "Atualizar Base":
    from tabs.atualizar_base import render as render_atualizar_base
    render_atualizar_base(globals())

elif menu == "Glossário":
    from tabs.glossary import render as render_glossary
    render_glossary()

if menu in {"Explorador COSIF", "DRE (Ind. e Congl.)"} and not (
    menu == "DRE (Ind. e Congl.)" and dre_consolidada_tipo == "Balanço, DRE e Carteira (Congl.)"
):
    _render_cache_status_por_aba(menu)

if timer_box_menu is not None and menu_timer_state_key and menu_timer_signature and t0_menu_timer is not None:
    tempo_total_menu = time.perf_counter() - t0_menu_timer
    _timer_store_elapsed(menu_timer_state_key, menu_timer_signature, tempo_total_menu)
    _timer_render_caption(menu_timer_state_key, timer_box_menu, f"Tempo de carregamento da aba {menu}")

# Rodapé único: aviso de uso, fonte e a legenda do marcador de estimativa, uma vez por página.
from utils.tc_design import rodape_global as _rodape_global
st.html(_rodape_global())
