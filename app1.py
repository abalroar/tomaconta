import importlib
import math
from typing import Dict, Optional, List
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
from typing import Tuple, Optional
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
import utils  # garante pacote utils carregado
importlib.invalidate_caches()
from utils.formatting import (
    formatar_monetario_br_auto_reais,
    formatar_numero_br,
    formatar_percentual_br,
    formatar_razao_br,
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
    gerar_periodos,
    processar_todos_periodos,
    construir_mapa_codinst,
    construir_mapa_codinst_multiperiodo,
    get_log_file_path,
    parece_codigo_instituicao,
)
# Sistema unificado de cache (capital e principal)
from utils.ifdata_cache import (
    # Cache principal (compat)
    carregar_cache,
    salvar_cache,
    get_cache_info,
    # Cache de capital
    gerar_periodos_capital,
    processar_todos_periodos_capital,
    salvar_cache_capital,
    carregar_cache_capital,
    get_capital_cache_info,
    ler_info_cache_capital,
    get_campos_capital_info,
    # Gerenciador unificado
    CacheManager,
    get_manager as get_cache_manager,
    DERIVED_METRICS,
    DERIVED_METRICS_FORMAT,
    DERIVED_METRICS_FORMULAS,
    build_derived_metrics,
    load_derived_metrics_slice,
)
import io
import base64
import subprocess
import re
import unicodedata
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from pptx import Presentation
from pptx.util import Inches
from matplotlib.ticker import FuncFormatter
import numpy as np
import xlsxwriter
from PIL import Image as PILImage
from io import BytesIO

st.set_page_config(page_title="🏦 👀 toma.conta!", page_icon="👁️", layout="wide", initial_sidebar_state="expanded")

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

    /* Detecta cliques nos segmented controls de navegação */
    document.addEventListener('click', function (e) {
        if (!e.target.closest('[data-testid="stSegmentedControl"]')) return;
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

    .feature-card {
        background-color: #f8f9fa; padding: 1.5rem; border-radius: 8px;
        margin-bottom: 1rem; border-left: 4px solid #1f77b4;
    }
    .feature-card h4 { color: #1f77b4; margin-bottom: 0.5rem; }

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
       CARDS E ELEMENTOS CUSTOMIZADOS
       ============================================================ */
    .feature-card {
        background-color: #f8f9fa;
        padding: 1.5rem;
        border-radius: 8px;
        margin-bottom: 1rem;
        border-left: 4px solid #1f77b4;
    }

    .feature-card h4 {
        color: #1f77b4;
        margin-bottom: 0.5rem;
        font-family: 'IBM Plex Sans', sans-serif !important;
    }

    .feature-card p {
        font-family: 'IBM Plex Sans', sans-serif !important;
    }

    /* ============================================================
       MÓDULOS - BOTÕES COMPACTOS (HOMEPAGE)
       ============================================================ */
    .modules-panel {
        background: linear-gradient(180deg, rgba(31,119,180,0.08), rgba(31,119,180,0.02));
        border: 1px solid rgba(31,119,180,0.15);
        border-radius: 16px;
        padding: 1.25rem 1.25rem 1rem 1.25rem;
        margin: 0.5rem 0 1.25rem 0;
        box-shadow: 0 10px 30px rgba(0,0,0,0.04);
        position: relative;
        overflow: hidden;
    }

    .modules-panel::after {
        content: "";
        position: absolute;
        right: -120px;
        top: -120px;
        width: 240px;
        height: 240px;
        background: radial-gradient(circle, rgba(31,119,180,0.15), rgba(31,119,180,0));
        pointer-events: none;
    }

    .modules-header {
        display: flex;
        align-items: baseline;
        justify-content: space-between;
        gap: 1rem;
        margin-bottom: 0.75rem;
    }

    .modules-kicker {
        font-size: 1.1rem;
        font-weight: 500;
        color: #1f77b4;
        letter-spacing: 0.2px;
    }

    .modules-sub {
        font-size: 0.85rem;
        color: #5f6b7a;
        font-weight: 300;
    }

    .module-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(220px, 1fr));
        gap: 0.75rem;
    }

    .module-chip {
        background: #ffffff;
        border: 1px solid rgba(31,119,180,0.2);
        border-radius: 12px;
        padding: 0.75rem 0.9rem;
        display: grid;
        gap: 0.35rem;
        min-height: 78px;
        transition: transform 160ms ease, box-shadow 160ms ease, border-color 160ms ease;
        box-shadow: 0 6px 18px rgba(0,0,0,0.05);
        cursor: default;
    }

    .module-chip:hover {
        transform: translateY(-2px);
        border-color: rgba(31,119,180,0.35);
        box-shadow: 0 10px 26px rgba(0,0,0,0.08);
    }

    .module-top {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 0.5rem;
    }

    .module-title {
        color: #1f77b4;
        font-size: 1rem;
        font-weight: 500;
    }

    .module-pill {
        font-size: 0.7rem;
        font-weight: 500;
        color: #1f77b4;
        border: 1px solid rgba(31,119,180,0.3);
        border-radius: 999px;
        padding: 0.1rem 0.5rem;
        background: rgba(31,119,180,0.08);
        white-space: nowrap;
    }

    .module-desc {
        font-size: 0.85rem;
        color: #3b4654;
        font-weight: 300;
        display: -webkit-box;
        -webkit-line-clamp: 2;
        -webkit-box-orient: vertical;
        overflow: hidden;
    }

    @media (max-width: 900px) {
        .modules-header {
            flex-direction: column;
            align-items: flex-start;
        }
        .module-grid {
            grid-template-columns: 1fr;
        }
    }

    /* ============================================================
       INDICADORES - GRID DE CHIPS
       ============================================================ */
    .metrics-panel {
        border-radius: 16px;
        padding: 1.25rem;
        background: linear-gradient(180deg, rgba(31,119,180,0.06), rgba(255,255,255,0.95));
        border: 1px solid rgba(31,119,180,0.12);
        box-shadow: 0 10px 26px rgba(0,0,0,0.04);
        margin-bottom: 1.25rem;
    }

    .metrics-title {
        font-size: 1.05rem;
        font-weight: 500;
        color: #1f77b4;
        margin-bottom: 0.5rem;
    }

    .metrics-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(220px, 1fr));
        gap: 0.9rem;
    }

    .metrics-card {
        background: #ffffff;
        border-radius: 14px;
        padding: 0.95rem 1rem;
        border: 1px solid rgba(31,119,180,0.18);
        box-shadow: 0 8px 18px rgba(0,0,0,0.05);
    }

    .metrics-kicker {
        font-size: 0.95rem;
        font-weight: 500;
        color: #223247;
        margin-bottom: 0.45rem;
    }

    .metrics-list {
        margin: 0.25rem 0 0 0;
        padding-left: 1.05rem;
        color: #2f3a48;
        font-size: 0.86rem;
        line-height: 1.55;
        font-weight: 300;
    }

    .metrics-list li {
        margin: 0.1rem 0;
    }

    .metrics-divider {
        height: 1px;
        background: rgba(31,119,180,0.12);
        margin: 0.75rem 0 0.6rem 0;
    }

    /* ============================================================
       RECURSOS OPERACIONAIS - CARTÕES COMPACTOS
       ============================================================ */
    .ops-panel {
        border-radius: 16px;
        padding: 1.1rem 1.25rem;
        background: #f8fafc;
        border: 1px solid rgba(31,119,180,0.12);
        margin-bottom: 1.25rem;
    }

    .ops-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(240px, 1fr));
        gap: 0.9rem;
    }

    .ops-card {
        background: #ffffff;
        border-radius: 14px;
        padding: 0.9rem 1rem;
        border: 1px solid rgba(31,119,180,0.16);
        box-shadow: 0 8px 18px rgba(0,0,0,0.05);
        display: grid;
        gap: 0.35rem;
        position: relative;
        overflow: hidden;
    }

    .ops-card::before {
        content: "";
        position: absolute;
        top: 0;
        left: 0;
        width: 100%;
        height: 4px;
        background: linear-gradient(90deg, rgba(31,119,180,0.6), rgba(31,119,180,0.15));
    }

    .ops-title {
        font-size: 0.98rem;
        font-weight: 500;
        color: #1f77b4;
    }

    .ops-desc {
        font-size: 0.85rem;
        color: #3b4654;
        font-weight: 300;
    }

    /* ============================================================
       COMO UTILIZAR - PASSOS
       ============================================================ */
    .steps-panel {
        border-radius: 16px;
        padding: 1.1rem 1.25rem;
        background: linear-gradient(180deg, rgba(255,255,255,0.98), rgba(31,119,180,0.03));
        border: 1px solid rgba(31,119,180,0.12);
        box-shadow: 0 10px 26px rgba(0,0,0,0.04);
        margin-bottom: 1.25rem;
    }

    .steps-list {
        list-style: none;
        padding: 0;
        margin: 0.25rem 0 0 0;
        display: grid;
        gap: 0.65rem;
    }

    .steps-item {
        display: grid;
        grid-template-columns: 28px 1fr;
        gap: 0.6rem;
        align-items: start;
    }

    .steps-num {
        width: 28px;
        height: 28px;
        border-radius: 999px;
        background: rgba(31,119,180,0.12);
        border: 1px solid rgba(31,119,180,0.25);
        color: #1f77b4;
        font-size: 0.8rem;
        font-weight: 600;
        display: flex;
        align-items: center;
        justify-content: center;
        margin-top: 0.1rem;
    }

    .steps-text {
        font-size: 0.9rem;
        color: #2f3a48;
        font-weight: 300;
    }

    .steps-text strong {
        font-weight: 500;
        color: #1f77b4;
    }

    @media (max-width: 900px) {
        .metrics-grid {
            grid-template-columns: 1fr;
        }
        .ops-grid {
            grid-template-columns: 1fr;
        }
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


def _resolver_aliases_path() -> Path:
    """Resolve caminho do arquivo de aliases com fallback para variações de nome/case.

    Em ambientes Linux, `Data/alias.xlsx` e `data/Aliases.xlsx` são caminhos diferentes.
    Usuários frequentemente atualizam o arquivo com variações de maiúsculas/minúsculas;
    este resolvedor evita que o app "perca" o arquivo por causa disso.
    """
    candidatos = [
        APP_DIR / "data" / "Aliases.xlsx",
        APP_DIR / "data" / "alias.xlsx",
        APP_DIR / "Data" / "Aliases.xlsx",
        APP_DIR / "Data" / "alias.xlsx",
    ]

    for caminho in candidatos:
        if caminho.exists():
            return caminho

    # fallback: mantém caminho canônico para mensagens/diagnóstico
    return candidatos[0]


ALIASES_PATH = _resolver_aliases_path()
LOGO_PATH = str(DATA_DIR / "logo.jpg")

# Senha para proteger a funcionalidade de atualização de cache
SENHA_ADMIN = "***REMOVIDO***"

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
    'Perda Esperada / Estágio 3',
    # Variáveis de Capital (Relatório 5)
    'Índice de Capital Principal',
    'Índice de Capital Principal (CET1)',
    'Índice de Capital Nível I',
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
]
VARS_CONTAGEM = ['Número de Agências', 'Número de Postos de Atendimento']

PEERS_TABELA_LAYOUT = [
    {
        "section": "Balanço",
        "rows": [
            {
                "label": "Ativo Total",
                "data_keys": ["Ativo Total"],
                "format_key": "Ativo Total",
            },
            {
                "label": "Ativos Líquidos",
                "data_keys": [],
                "format_key": "Ativos Líquidos",
            },
            {
                "label": "Carteira de Crédito*",
                "data_keys": [],
                "format_key": "Carteira de Crédito Bruta",
            },
            {
                "label": "Perda Esperada",
                "data_keys": [],
                "format_key": "Perda Esperada",
            },
            {
                "label": "Depósitos Totais",
                "data_keys": [],
                "format_key": "Depósitos Totais",
            },
            {
                "label": "Core Funding*",
                "data_keys": [],
                "format_key": "Core Funding",
            },
            {
                "label": "Patrimônio Líquido (PL)",
                "data_keys": ["Patrimônio Líquido"],
                "format_key": "Patrimônio Líquido",
            },
        ],
    },
    {
        "section": "Qualidade Carteira 4060",
        "rows": [
            {
                "label": "Ativos Estágio 2",
                "data_keys": [],
                "format_key": "Ativos Estágio 2",
            },
            {
                "label": "Ativos Estágio 3",
                "data_keys": [],
                "format_key": "Ativos Estágio 3",
            },
            {
                "label": "Perda Esperada / Estágio 3",
                "data_keys": [],
                "format_key": "Perda Esperada / Estágio 3",
            },
            {
                "label": "Perda Esperada / Carteira de Crédito*",
                "data_keys": [],
                "format_key": "Perda Esperada / Carteira de Crédito Bruta",
            },
        ],
    },
    {
        "section": "Alavancagem",
        "rows": [
            {
                "label": "Ativo Total / PL",
                "data_keys": ["Ativo/PL", "Ativo / PL"],
                "format_key": "Ativo/PL",
                "todo": "TODO: Integrar Ativo/PL a partir das fontes do projeto (sem criar fórmula nova).",
            },
            {
                "label": "Carteira de Crédito* / PL",
                "data_keys": ["Carteira de Crédito Bruta / PL", "Crédito/PL (%)", "Crédito/PL"],
                "format_key": "Carteira de Crédito Bruta / PL",
            },
            {
                "label": "Índice de Capital Principal (CET1)",
                "data_keys": [],
                "format_key": "Índice de Capital Principal",
            },
            {
                "label": "Índice de Basileia Total",
                "data_keys": [],
                "format_key": "Índice de Basileia",
            },
        ],
    },
    {
        "section": "Desempenho",
        "rows": [
            {
                "label": "Lucro Líquido Acumulado",
                "data_keys": ["Lucro Líquido Acumulado YTD"],
                "format_key": "Lucro Líquido Acumulado YTD",
            },
            {
                "label": "ROE Acumulado YTD (%)",
                "data_keys": ["ROE Ac. Anualizado (%)", "ROE Ac. YTD an. (%)"],
                "format_key": "ROE Ac. Anualizado (%)",
            },
        ],
    },
]

PEERS_GLOSSARIO_RESUMIDO = {
    "Ativo Total": "Ativo Total do balanço principal (Rel. 1).",
    "Ativos Líquidos": "Disponibilidades (a) + Aplicações Interfinanceiras de Liquidez (b) + TVM (c) no Rel. 2.",
    "Carteira de Crédito*": "Soma do Valor Contábil Bruto (e1+f1+g1+h1) no Rel. 2.",
    "Perda Esperada": "Soma de perdas esperadas e ajustes de valor justo das bases e/f/g/h no Rel. 2.",
    "Depósitos Totais": "Depósitos (e) no Rel. 3; fallback para soma dos subtipos quando necessário.",
    "Core Funding*": "Captações (e) no Rel. 3; a partir de 2025, soma-se Dívida Subordinada (h).",
    "Patrimônio Líquido (PL)": "Patrimônio Líquido do balanço principal (Rel. 1).",
    "Ativos Estágio 2": "Saldo da conta 3312000001 (Cadoc 4060) no período.",
    "Ativos Estágio 3": "Saldo da conta 3313000000 (Cadoc 4060) no período.",
    "Perda Esperada / Estágio 3": "Perda Esperada (Rel. 2) ÷ Ativos Estágio 3 (Cadoc 4060).",
    "Perda Esperada / Carteira de Crédito*": "Perda Esperada ÷ Carteira de Crédito*.",
    "Ativo Total / PL": "Ativo Total ÷ Patrimônio Líquido.",
    "Carteira de Crédito* / PL": "Carteira de Crédito* ÷ Patrimônio Líquido.",
    "Índice de Capital Principal (CET1)": "Capital Principal ÷ RWA Total (Rel. 5).",
    "Índice de Basileia Total": "(CET1 + AT1 + T2) ÷ RWA Total (Rel. 5).",
    "Lucro Líquido Acumulado": "Lucro Líquido acumulado no ano (YTD) até o fim do período (Rel. 1).",
    "ROE Acumulado YTD (%)": "(LL YTD × fator de anualização) ÷ PL Médio.",
}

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
VARS_CAPITAL_MERGE = [
    'Capital Principal',
    'Capital Complementar',
    'Capital Nível II',
    'RWA Total',
    'RWA Crédito',
    'RWA Mercado',
    'RWA Operacional',
    'Exposição Total',
    'Índice de Capital Principal',
    'Índice de Capital Nível I',
    'Razão de Alavancagem',
    'Adicional de Capital Principal',
]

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

def mesclar_dados_capital(dados_periodos, dados_capital):
    """Mescla dados de capital (Relatório 5) com os dados principais.

    Permite que as variáveis de capital estejam disponíveis nas abas
    Resumo, Análise Individual, Série Histórica, Scatter Plot, Deltas e Brincar.
    """
    if not dados_periodos or not dados_capital:
        return dados_periodos

    dados_mesclados = {}

    for periodo, df_principal in dados_periodos.items():
        df_merged = df_principal.copy()

        # Encontrar período correspondente no cache de capital
        # O formato pode ser diferente, então precisamos normalizar
        if periodo in dados_capital:
            df_capital = dados_capital[periodo]
        else:
            # Tentar formatos alternativos (ex: "03/2024" vs "202403")
            periodo_alt = None
            for p in dados_capital.keys():
                # Normalizar ambos para comparação
                p_norm = p.replace('/', '')
                periodo_norm = periodo.replace('/', '')
                if p_norm == periodo_norm or p == periodo:
                    periodo_alt = p
                    break
            if periodo_alt:
                df_capital = dados_capital[periodo_alt]
            else:
                dados_mesclados[periodo] = df_merged
                continue

        df_capital = normalizar_colunas_capital(df_capital)

        # Fazer merge por nome da instituição
        if 'Instituição' in df_capital.columns:
            # Selecionar apenas as colunas de capital que queremos mesclar
            colunas_para_merge = ['Instituição'] + [c for c in VARS_CAPITAL_MERGE if c in df_capital.columns]

            if len(colunas_para_merge) > 1:  # Tem pelo menos uma variável de capital
                df_capital_subset = df_capital[colunas_para_merge].drop_duplicates(subset=['Instituição'])

                # Fazer merge preservando os dados principais
                df_merged = df_merged.merge(
                    df_capital_subset,
                    on='Instituição',
                    how='left',
                    suffixes=('', '_capital')
                )

                # Se houver colunas duplicadas, manter a versão do capital (mais atualizada/específica)
                for col in VARS_CAPITAL_MERGE:
                    if f'{col}_capital' in df_merged.columns:
                        df_merged[col] = df_merged[f'{col}_capital']
                        df_merged = df_merged.drop(columns=[f'{col}_capital'])

        # Normalizar índices percentuais de capital para base decimal (0-1).
        # O cache de capital pode ter valores em 0-100 (API bruta) ou 0-1 (extrator normalizado).
        _INDICES_CAPITAL_PERCENTUAL = [
            'Índice de Capital Principal',
            'Índice de Capital Nível I',
            'Razão de Alavancagem',
        ]
        for col in _INDICES_CAPITAL_PERCENTUAL:
            if col in df_merged.columns:
                df_merged[col] = _normalizar_indice_para_decimal(df_merged[col])

        dados_mesclados[periodo] = df_merged

    # Renomear coluna para display (CET1) sem afetar chaves internas do cache
    for periodo, df_m in dados_mesclados.items():
        if 'Índice de Capital Principal' in df_m.columns:
            df_m.rename(columns={'Índice de Capital Principal': 'Índice de Capital Principal (CET1)'}, inplace=True)

    return dados_mesclados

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

def upload_cache_github(cache_manager: CacheManager, tipo_cache: str, gh_token: str = None) -> Tuple[bool, str]:
    """Publica cache (parquet + metadata) no GitHub Releases.

    Retorna (sucesso, mensagem).
    """
    cache = cache_manager.get_cache(tipo_cache) if cache_manager else None
    if cache is None:
        return False, f"cache '{tipo_cache}' não encontrado"

    data_path = cache.arquivo_dados
    metadata_path = cache.arquivo_metadata

    if not data_path.exists():
        return False, f"arquivo parquet não encontrado para '{tipo_cache}' (gere o cache com pyarrow)"
    if not metadata_path.exists():
        return False, f"metadata.json não encontrada para '{tipo_cache}'"

    repo = _resolver_release_repo()
    tag = _resolver_release_tag()
    asset_data_name = f"{tipo_cache}_dados.parquet"
    asset_metadata_name = f"{tipo_cache}_metadata.json"

    cache_size = data_path.stat().st_size

    ok_validacao, msg_validacao = _validar_token_release_github(repo, gh_token, tag=tag)
    if not ok_validacao:
        return False, msg_validacao

    try:
        result = subprocess.run(['gh', 'auth', 'status'], capture_output=True, text=True, timeout=10)
        gh_available = result.returncode == 0

        if gh_available:
            subprocess.run(
                ['gh', 'release', 'delete-asset', tag, asset_data_name, '-y', '-R', repo],
                capture_output=True, text=True, timeout=30
            )
            subprocess.run(
                ['gh', 'release', 'delete-asset', tag, asset_metadata_name, '-y', '-R', repo],
                capture_output=True, text=True, timeout=30
            )

            result = subprocess.run(
                ['gh', 'release', 'upload', tag, f"{data_path}#{asset_data_name}", '--clobber', '-R', repo],
                capture_output=True, text=True, timeout=120
            )
            if result.returncode != 0:
                return False, f"erro ao fazer upload do cache: {result.stderr}"

            subprocess.run(
                ['gh', 'release', 'upload', tag, f"{metadata_path}#{asset_metadata_name}", '--clobber', '-R', repo],
                capture_output=True, text=True, timeout=30
            )

            return True, f"cache '{tipo_cache}' enviado para {repo}@{tag} ({cache_size / 1024 / 1024:.1f} MB)"

    except FileNotFoundError:
        pass
    except subprocess.TimeoutExpired:
        return False, "timeout ao executar gh CLI"
    except Exception as e:
        return False, f"erro ao usar gh CLI: {str(e)}"

    if gh_token:
        try:
            headers = {
                'Authorization': f'token {gh_token}',
                'Accept': 'application/vnd.github.v3+json'
            }

            release_url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"
            r = requests.get(release_url, headers=headers, timeout=30)
            if r.status_code != 200:
                return False, f"tag/release '{tag}' não encontrada em '{repo}'. Ação: crie a tag/release e tente novamente."

            release_data = r.json()
            upload_url = release_data['upload_url'].replace('{?name,label}', '')

            for asset in release_data.get('assets', []):
                if asset['name'] in [asset_data_name, asset_metadata_name]:
                    delete_url = f"https://api.github.com/repos/{repo}/releases/assets/{asset['id']}"
                    requests.delete(delete_url, headers=headers, timeout=30)

            upload_headers = {
                'Authorization': f'token {gh_token}',
                'Content-Type': 'application/octet-stream'
            }

            with open(data_path, 'rb') as f:
                r = requests.post(
                    f"{upload_url}?name={asset_data_name}",
                    headers=upload_headers,
                    data=f,
                    timeout=300
                )
                if r.status_code not in [200, 201]:
                    return False, f"falha de upload do asset parquet ({r.status_code}) em {repo}@{tag}"

            with open(metadata_path, 'rb') as f:
                r = requests.post(
                    f"{upload_url}?name={asset_metadata_name}",
                    headers=upload_headers,
                    data=f,
                    timeout=60
                )
                if r.status_code not in [200, 201]:
                    return False, f"falha de upload do asset metadata ({r.status_code}) em {repo}@{tag}"

            return True, f"cache '{tipo_cache}' enviado para {repo}@{tag} ({cache_size / 1024 / 1024:.1f} MB)"

        except requests.exceptions.Timeout:
            return False, "erro de rede/timeout ao publicar no GitHub. Ação: verifique conectividade e tente novamente."
        except Exception as e:
            return False, f"erro ao usar API do github: {str(e)}"

    return False, "token GitHub ausente. Ação: configure `GITHUB_TOKEN`, `GH_TOKEN` ou `GITHUB_PAT`."


def preparar_download_cache_local(cache_manager: CacheManager, tipo_cache: str) -> Optional[dict]:
    """Prepara bytes do cache local para download (parquet ou pickle)."""
    cache = cache_manager.get_cache(tipo_cache) if cache_manager else None
    if cache is None:
        return None

    if cache.arquivo_dados.exists():
        data_path = cache.arquivo_dados
    elif cache.arquivo_dados_pickle.exists():
        data_path = cache.arquivo_dados_pickle
    else:
        return None

    return {
        "data": data_path.read_bytes(),
        "file_name": f"{tipo_cache}_cache{data_path.suffix}",
        "mime": "application/octet-stream",
    }

def _aliases_file_token() -> str:
    """Token de versão do arquivo de aliases para invalidação de cache."""
    path = _resolver_aliases_path()
    if not path.exists():
        return "aliases:missing"
    stat = path.stat()
    return f"aliases:{path.as_posix()}:{int(stat.st_mtime)}:{stat.st_size}"


@st.cache_data(ttl=3600, show_spinner=False)
def carregar_aliases(alias_file_token: str):
    """Carrega aliases do Excel com cache de 1 hora e invalidação por arquivo."""
    _ = alias_file_token
    _perf_start("carregar_aliases")
    aliases_path = _resolver_aliases_path()
    if aliases_path.exists():
        df = pd.read_excel(aliases_path)
        # higiene mínima de cabeçalhos para evitar quebra por espaços acidentais
        df.columns = [str(col).strip() for col in df.columns]
        print(_perf_log("carregar_aliases"))
        return df
    print(_perf_log("carregar_aliases"))
    return None


ALIAS_OVERRIDES = {
    # Conglomerados novos no BLOPRUDENCIAL podem ainda não constar no XLS.
    # Mantemos fallback explícito para não sumirem dos seletores.
    "DOCK IP - PRUDENCIAL": "Dock",
}


def aplicar_alias_overrides(df_aliases: Optional[pd.DataFrame]) -> pd.DataFrame:
    """Garante aliases mínimos para instituições ausentes no arquivo principal."""
    if df_aliases is None or df_aliases.empty:
        return pd.DataFrame(
            [{"Instituição": inst, "Alias Banco": alias} for inst, alias in ALIAS_OVERRIDES.items()]
        )

    if "Instituição" not in df_aliases.columns or "Alias Banco" not in df_aliases.columns:
        return df_aliases

    df_out = df_aliases.copy()
    existentes = set(df_out["Instituição"].dropna().astype(str).tolist())
    faltantes = [
        {"Instituição": inst, "Alias Banco": alias}
        for inst, alias in ALIAS_OVERRIDES.items()
        if inst not in existentes
    ]
    if faltantes:
        df_out = pd.concat([df_out, pd.DataFrame(faltantes)], ignore_index=True)
    return df_out

# FIX PROBLEMA 3: Normalização de nomes de instituições
def normalizar_nome_instituicao(nome):
    """Normaliza nome removendo espaços extras e convertendo para uppercase."""
    if pd.isna(nome):
        return ""
    return " ".join(str(nome).split()).upper()


def normalizar_nome_instituicao_match(nome):
    """Gera chave determinística para conciliação de instituições.

    Regras:
    - remove acentos;
    - converte para uppercase;
    - remove pontuação;
    - remove sufixos societários/prudenciais recorrentes;
    - colapsa espaços.
    """
    if pd.isna(nome):
        return ""

    txt = _normalizar_texto_sem_acento(nome)
    txt = re.sub(r"[^A-Z0-9\s]", " ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    txt = re.sub(r"\bS\s*A\b$", "", txt).strip()

    sufixos = [
        " PRUDENCIAL",
        " HOLDING",
        " BANCO MULTIPLO",
        " BANCO COMERCIAL",
        " CONGLOMERADO",
    ]
    alterado = True
    while alterado and txt:
        alterado = False
        for sufixo in sufixos:
            if txt.endswith(sufixo):
                txt = txt[: -len(sufixo)].strip()
                alterado = True

    return re.sub(r"\s+", " ", txt).strip()

@st.cache_data(ttl=3600, show_spinner=False)
def construir_dict_aliases_normalizado(_df_aliases_hash: str, df_aliases_data: tuple):
    """Constrói dicionário de aliases com nomes normalizados para lookup robusto.

    Usa hash do dataframe para cache (evita recomputar a cada rerun).
    Mapeia tanto o nome original (Instituição) quanto variantes normalizadas
    para o alias amigável (Alias Banco).
    """
    _perf_start("construir_dict_aliases")
    dict_norm = {}
    if not df_aliases_data:
        print(_perf_log("construir_dict_aliases"))
        return dict_norm

    # Reconstruir DataFrame a partir da tupla (para cache funcionar)
    instituicoes, aliases = df_aliases_data

    for i in range(len(instituicoes)):
        instituicao = instituicoes[i]
        alias = aliases[i]

        if pd.notna(instituicao) and pd.notna(alias):
            # Mapeamento direto
            dict_norm[instituicao] = alias
            # Mapeamento normalizado (uppercase, sem espaços extras)
            dict_norm[normalizar_nome_instituicao(instituicao)] = alias
            # Mapeamento sem acentos (simplificado)
            nome_simples = instituicao.upper().strip()
            dict_norm[nome_simples] = alias

    print(_perf_log("construir_dict_aliases"))
    return dict_norm


def _preparar_aliases_para_cache(df_aliases):
    """Prepara dados do DataFrame para funções cacheadas."""
    if df_aliases is None or df_aliases.empty:
        return "", ()
    # Hash baseado no conteúdo
    content_hash = str(hash(tuple(df_aliases['Instituição'].fillna('').tolist())))
    # Dados como tupla (hashável)
    instituicoes = tuple(df_aliases['Instituição'].tolist())
    aliases = tuple(df_aliases['Alias Banco'].tolist())
    return content_hash, (instituicoes, aliases)

def aplicar_aliases_em_periodos(dados_periodos, dict_aliases, mapa_codigos=None):
    if not dados_periodos:
        return dados_periodos
    dados_corrigidos = {}

    for periodo, df in dados_periodos.items():
        if 'Instituição' not in df.columns:
            dados_corrigidos[periodo] = df
            continue

        df_corrigido = df.copy()

        if mapa_codigos:
            df_corrigido['Instituição'] = df_corrigido['Instituição'].apply(
                lambda nome: mapa_codigos.get(str(nome).strip(), nome) if pd.notna(nome) else nome
            )

        df_corrigido['Instituição'] = df_corrigido['Instituição'].apply(
            lambda nome: dict_aliases.get(nome, nome) if pd.notna(nome) else nome
        )

        dados_corrigidos[periodo] = df_corrigido

    return dados_corrigidos


def resolver_nomes_instituicoes_capital(df_capital, dict_aliases, df_aliases=None, dados_periodos=None):
    """Resolve nomes de instituições que estão como códigos [IF xxxxx] no cache de capital.

    Usa múltiplas estratégias de lookup:
    1. Busca direta no dict_aliases (nome original -> alias)
    2. Busca por CodInst no df_aliases se disponível
    3. Busca no dados_periodos (cache principal) como fallback
    4. Mantém o nome original se não encontrar correspondência

    Args:
        df_capital: DataFrame com dados de capital
        dict_aliases: Dicionário nome original -> alias
        df_aliases: DataFrame do Aliases.xlsx com mapeamentos
        dados_periodos: Dicionário do cache principal para fallback de nomes

    Returns:
        DataFrame com nomes de instituições resolvidos
    """
    import re

    if df_capital is None or df_capital.empty:
        return df_capital

    if 'Instituição' not in df_capital.columns:
        return df_capital

    df_result = df_capital.copy()

    # Construir mapa CodInst -> Nome a partir do df_aliases se disponível
    mapa_codinst_nome = {}
    if df_aliases is not None and not df_aliases.empty:
        # Verificar se há coluna de código no aliases
        colunas_codigo = ['CodInst', 'Código', 'Cod', 'CNPJ']
        col_codigo = None
        for col in colunas_codigo:
            if col in df_aliases.columns:
                col_codigo = col
                break

        if col_codigo and 'Alias Banco' in df_aliases.columns:
            df_aliases_validos = df_aliases[[col_codigo, 'Alias Banco']].dropna(subset=[col_codigo, 'Alias Banco'])
            mapa_codinst_nome = dict(
                zip(
                    df_aliases_validos[col_codigo].astype(str).str.strip(),
                    df_aliases_validos['Alias Banco']
                )
            )

    # Construir mapa adicional a partir do dados_periodos (cache principal) como fallback
    mapa_dados_periodos = {}
    if dados_periodos:
        for periodo, df_periodo in dados_periodos.items():
            if 'Instituição' in df_periodo.columns and 'CodInst' in df_periodo.columns:
                for _, row in df_periodo.iterrows():
                    cod = row.get('CodInst')
                    nome = row.get('Instituição')
                    # Só usar se o nome não for um placeholder
                    if pd.notna(cod) and pd.notna(nome) and not str(nome).startswith('[IF'):
                        cod_str = str(int(cod)) if isinstance(cod, float) else str(cod)
                        if cod_str not in mapa_dados_periodos:
                            mapa_dados_periodos[cod_str] = nome

    def resolver_nome(nome, codinst=None):
        """Resolve um nome de instituição."""
        if pd.isna(nome):
            return nome

        nome_str = str(nome).strip()

        # 1. Busca direta no dict_aliases
        if dict_aliases and nome_str in dict_aliases:
            return dict_aliases[nome_str]

        # 2. Verificar se é um placeholder [IF xxxxx] - agora aceita alfanuméricos
        match = re.match(r'\[IF\s+([A-Za-z0-9]+)\]', nome_str)
        if match:
            cod_extraido = match.group(1)

            # Tentar resolver pelo código extraído no mapa de aliases
            if mapa_codinst_nome and cod_extraido in mapa_codinst_nome:
                return mapa_codinst_nome[cod_extraido]

            # Tentar resolver no mapa do dados_periodos
            if mapa_dados_periodos and cod_extraido in mapa_dados_periodos:
                return mapa_dados_periodos[cod_extraido]

            # Se temos CodInst na linha, usar para lookup
            if codinst is not None and pd.notna(codinst):
                cod_str = str(int(codinst)) if isinstance(codinst, float) else str(codinst)
                if mapa_codinst_nome and cod_str in mapa_codinst_nome:
                    return mapa_codinst_nome[cod_str]
                if mapa_dados_periodos and cod_str in mapa_dados_periodos:
                    return mapa_dados_periodos[cod_str]

        # 3. Se temos CodInst, tentar lookup direto
        if codinst is not None and pd.notna(codinst):
            cod_str = str(int(codinst)) if isinstance(codinst, float) else str(codinst)
            if mapa_codinst_nome and cod_str in mapa_codinst_nome:
                return mapa_codinst_nome[cod_str]
            if mapa_dados_periodos and cod_str in mapa_dados_periodos:
                return mapa_dados_periodos[cod_str]

        # 4. Manter nome original se não encontrou correspondência
        return nome_str

    # Aplicar resolução de nomes
    if 'CodInst' in df_result.columns:
        df_result['Instituição'] = df_result.apply(
            lambda row: resolver_nome(row['Instituição'], row.get('CodInst')),
            axis=1
        )
    else:
        df_result['Instituição'] = df_result['Instituição'].apply(
            lambda nome: resolver_nome(nome)
        )

    return df_result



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
@st.cache_data(ttl=3600, show_spinner=False)
def carregar_cores_aliases_local(_df_hash: str, cores_data: tuple):
    """Lê a cor do Aliases.xlsx e cria um dicionário de cores.

    Usa hash do dataframe para cache (evita recomputar a cada rerun).
    Importante: mapeia tanto o valor da coluna 'Instituição' (nome original vindo do BCB)
    quanto o valor da coluna 'Alias Banco' (nome amigável que aparece no app),
    para que a cor seja aplicada em qualquer tela.
    """
    _perf_start("carregar_cores_aliases")
    dict_cores = {}
    if not cores_data:
        print(_perf_log("carregar_cores_aliases"))
        return dict_cores

    instituicoes, aliases, cores = cores_data

    for i in range(len(instituicoes)):
        instituicao = instituicoes[i]
        alias = aliases[i]
        cor_valor = cores[i]

        cor_str = normalizar_codigo_cor(cor_valor)
        if not cor_str:
            continue

        if pd.notna(instituicao):
            dict_cores[normalizar_nome_instituicao(instituicao)] = cor_str
            # Também aceita busca pelo 'Alias Banco' (útil quando a coluna Instituição já vem renomeada)
            if pd.notna(alias):
                dict_cores[normalizar_nome_instituicao(alias)] = cor_str

        # Também mapeia pelo alias (é o que aparece na UI)
        if pd.notna(alias):
            dict_cores[normalizar_nome_instituicao(alias)] = cor_str

    print(_perf_log("carregar_cores_aliases"))
    return dict_cores


def _preparar_cores_para_cache(df_aliases):
    """Prepara dados de cores do DataFrame para função cacheada."""
    if df_aliases is None or df_aliases.empty:
        return "", ()

    # Encontrar coluna de cor
    colunas_possiveis = ['Código Cor', 'Cor', 'Color', 'Hex', 'Código']
    coluna_cor = None
    for col in colunas_possiveis:
        if col in df_aliases.columns:
            coluna_cor = col
            break

    if coluna_cor is None:
        return "", ()

    # Hash baseado no conteúdo
    content_hash = str(hash(tuple(df_aliases['Instituição'].fillna('').tolist())))
    # Dados como tupla (hashável)
    instituicoes = tuple(df_aliases['Instituição'].tolist())
    aliases = tuple(df_aliases['Alias Banco'].tolist())
    cores = tuple(df_aliases[coluna_cor].tolist())
    return content_hash, (instituicoes, aliases, cores)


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
    """Reutiliza o mesmo cache de Aliases.xlsx já carregado nas demais abas."""
    df_aliases = st.session_state.get("df_aliases")
    if isinstance(df_aliases, pd.DataFrame) and not df_aliases.empty:
        return df_aliases

    # fallback defensivo: mantém o mesmo fluxo/padrão de cache das outras abas
    alias_file_token = _aliases_file_token()
    df_aliases = carregar_aliases(alias_file_token)
    if isinstance(df_aliases, pd.DataFrame) and not df_aliases.empty:
        return aplicar_alias_overrides(df_aliases)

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
    """Monta lista de conglomerados a partir dos CSVs BLOPRUDENCIAL locais."""
    candidatos = sorted(APP_DIR.glob("*BLOPRUDENCIAL*.CSV"), reverse=True)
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


@st.cache_data(ttl=3600, show_spinner=False)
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


@st.cache_data(ttl=1800, show_spinner=False)
def consultar_orgaos_estatutarios(cnpj: str, id_bacen: str = "") -> pd.DataFrame:
    url = f"https://www3.bcb.gov.br/informes/rest/pessoasJuridicas?cnpj={cnpj}"
    if id_bacen:
        url = f"{url}&idBacen={id_bacen}"
    resposta = requests.get(url, timeout=40)
    resposta.raise_for_status()
    payload = json.loads(resposta.text)
    return _extrair_orgaos_do_json(payload)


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

@st.cache_data(ttl=300, show_spinner=False)
def verificar_caches_github() -> dict:
    """Verifica quais caches existem no GitHub Releases.

    Retorna dict com status de cada cache no GitHub (sem autenticação, apenas leitura pública).
    Verifica todos os 8 tipos de cache disponíveis.
    """
    repo = _resolver_release_repo()
    tag = _resolver_release_tag()

    # Tipos monitorados no release/status (inclui BLOPRUDENCIAL e derivadas para visibilidade operacional)
    tipos_cache = [
        'principal', 'capital', 'ativo', 'passivo', 'dre',
        'carteira_pf', 'carteira_pj', 'carteira_instrumentos',
        'bloprudencial', 'derived_metrics', 'derived_metrics_individual'
    ]

    result = {
        'release_existe': False,
        'repo': repo,
        'tag': tag,
        'erro': None,
        'caches': {}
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
                if nome_asset.startswith(f'{tipo}_dados'):
                    result['caches'][tipo] = {
                        'existe': True,
                        'tamanho': size,
                        'tamanho_fmt': size_fmt,
                        'nome_asset': nome_asset
                    }
                    break

        # Atualizar referências de compatibilidade
        result['cache_principal'] = result['caches']['principal']
        result['cache_capital'] = result['caches']['capital']

    except requests.exceptions.Timeout:
        result['erro'] = "Timeout ao verificar GitHub"
    except Exception as e:
        result['erro'] = str(e)

    return result


def _resolver_release_repo() -> str:
    """Resolve repositório de release com prioridade para env e fallback em secrets."""
    repo_env = os.getenv("TOMACONTA_RELEASE_REPO")
    if repo_env:
        return repo_env.strip()

    try:
        repo_secret = st.secrets.get("TOMACONTA_RELEASE_REPO")
        if repo_secret:
            return str(repo_secret).strip()
    except Exception:
        pass

    return "abalroar/tomaconta"


def _resolver_release_tag() -> str:
    """Resolve tag de release com prioridade para env e fallback em secrets."""
    tag_env = os.getenv("TOMACONTA_RELEASE_TAG")
    if tag_env:
        return tag_env.strip()

    try:
        tag_secret = st.secrets.get("TOMACONTA_RELEASE_TAG")
        if tag_secret:
            return str(tag_secret).strip()
    except Exception:
        pass

    return "v1.0-cache"


def _obter_token_github() -> Tuple[Optional[str], str]:
    """Obtém token GitHub com suporte a aliases usuais em secrets/env."""
    candidates = ["GITHUB_TOKEN", "GH_TOKEN", "GITHUB_PAT"]

    for key in candidates:
        try:
            value = st.secrets.get(key)
            if value:
                return str(value), f"secret:{key}"
        except Exception:
            pass
        value = os.getenv(key)
        if value:
            return value, f"env:{key}"

    return None, ""


def _validar_token_release_github(repo: str, token: Optional[str], tag: Optional[str] = None) -> Tuple[bool, str]:
    """Valida acesso do token ao release de cache no repositório alvo."""
    if not token:
        return False, "token ausente. Ação: configure `GITHUB_TOKEN`, `GH_TOKEN` ou `GITHUB_PAT`."

    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json",
    }
    tag = tag or _resolver_release_tag()
    repo_url = f"https://api.github.com/repos/{repo}"
    release_url = f"https://api.github.com/repos/{repo}/releases/tags/{tag}"

    try:
        repo_resp = requests.get(repo_url, headers=headers, timeout=20)
        if repo_resp.status_code == 401:
            return False, "token inválido/expirado (401). Ação: gere novo token e atualize o secret."
        if repo_resp.status_code == 403:
            return False, f"token sem acesso ao repositório '{repo}' (403). Ação: conceda escopo `repo`/`contents:write`."
        if repo_resp.status_code == 404:
            return False, f"repositório '{repo}' não encontrado/sem acesso (404). Ação: corrija `TOMACONTA_RELEASE_REPO`."
        if repo_resp.status_code != 200:
            return False, f"falha ao validar repositório ({repo_resp.status_code}) em '{repo}'."

        repo_payload = repo_resp.json() if repo_resp.content else {}
        permissions = repo_payload.get("permissions", {}) if isinstance(repo_payload, dict) else {}
        if permissions and not (permissions.get("push") or permissions.get("admin") or permissions.get("maintain")):
            return False, "token sem permissão de escrita no repo. Ação: habilite push/write em Contents."

        r = requests.get(release_url, headers=headers, timeout=20)
        if r.status_code == 200:
            return True, f"pré-validação ok para {repo}@{tag}"
        if r.status_code == 401:
            return False, "token inválido ao acessar release (401). Ação: gere novo token."
        if r.status_code == 403:
            return False, "token sem escopo para releases (403). Ação: inclua `repo`/`contents:write`."
        if r.status_code == 404:
            return False, f"tag/release '{tag}' inexistente em '{repo}'. Ação: crie a tag/release antes do upload."
        return False, f"falha ao validar release/tag ({r.status_code}) em {repo}@{tag}"
    except requests.exceptions.Timeout:
        return False, "erro de rede/timeout na validação GitHub. Ação: tente novamente em alguns segundos."
    except requests.exceptions.RequestException as exc:
        return False, f"erro de rede na validação GitHub: {exc}"


DEV_HOURS_CONFIG_PATH = Path("data/dev_hours_config.json")
DEV_HOURS_CACHE_PATH = Path("data/dev_hours_cache.json")
DEV_HOURS_DEFAULT_CONFIG = {
    "repositorios": ["abalroar/tomaconta-dev", "abalroar/tomaconta", "abalroar/ficadeolho"],
    "limiar_sessao_min": 90,
    "overhead_sessao_min": 30,
    "incluir_merges": False,
}


def _ler_json_local(path: Path) -> Optional[dict]:
    try:
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _salvar_json_local(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _carregar_config_estimativa_horas() -> dict:
    data = _ler_json_local(DEV_HOURS_CONFIG_PATH) or {}
    cfg = DEV_HOURS_DEFAULT_CONFIG.copy()
    cfg.update({k: v for k, v in data.items() if v is not None})
    if not isinstance(cfg.get("repositorios"), list) or not cfg["repositorios"]:
        cfg["repositorios"] = DEV_HOURS_DEFAULT_CONFIG["repositorios"].copy()
    return cfg


def _eh_merge_commit(mensagem: str) -> bool:
    msg = (mensagem or "").strip().lower()
    return (
        msg.startswith("merge pull request")
        or msg.startswith("merge branch")
        or msg.startswith("merge remote-tracking branch")
    )


def _listar_commits_github_repo(repo_full_name: str, headers: dict, incluir_merges: bool) -> list[dict]:
    commits: list[dict] = []
    page = 1
    while True:
        url = f"https://api.github.com/repos/{repo_full_name}/commits"
        resp = requests.get(
            url,
            headers=headers,
            params={"per_page": 100, "page": page},
            timeout=30,
        )
        if resp.status_code != 200:
            raise RuntimeError(f"erro ao consultar {repo_full_name}: HTTP {resp.status_code}")
        lote = resp.json() if resp.content else []
        if not isinstance(lote, list) or not lote:
            break

        for item in lote:
            commit_data = item.get("commit", {}) if isinstance(item, dict) else {}
            author_data = commit_data.get("author", {}) if isinstance(commit_data, dict) else {}
            dt_raw = author_data.get("date")
            msg = commit_data.get("message", "")
            sha = item.get("sha")
            if not dt_raw or not sha:
                continue
            if (not incluir_merges) and _eh_merge_commit(msg):
                continue
            dt = datetime.fromisoformat(str(dt_raw).replace("Z", "+00:00"))
            commits.append(
                {
                    "repo": repo_full_name,
                    "sha": sha,
                    "mensagem": msg,
                    "data": dt,
                }
            )

        if len(lote) < 100:
            break
        page += 1

    return commits


def _calcular_estimativa_horas_dev(
    repositorios: list[str],
    limiar_sessao_min: int,
    overhead_sessao_min: int,
    incluir_merges: bool,
) -> dict:
    token, _ = _obter_token_github()
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"token {token}"

    todos_commits: list[dict] = []
    for repo in repositorios:
        repo_limpo = str(repo).strip()
        if not repo_limpo:
            continue
        todos_commits.extend(_listar_commits_github_repo(repo_limpo, headers, incluir_merges=incluir_merges))

    commits_unicos: list[dict] = []
    chaves_sha: set[str] = set()
    chaves_data_hora: set[tuple[str, str]] = set()
    for commit in todos_commits:
        sha = str(commit.get("sha", "")).strip()
        if sha and sha in chaves_sha:
            continue
        dt = commit.get("data")
        mensagem = str(commit.get("mensagem", "")).strip().lower()
        chave_data_hora = (
            dt.isoformat(timespec="seconds") if isinstance(dt, datetime) else "",
            mensagem,
        )
        if chave_data_hora in chaves_data_hora:
            continue
        if sha:
            chaves_sha.add(sha)
        chaves_data_hora.add(chave_data_hora)
        commits_unicos.append(commit)

    commits_unicos.sort(key=lambda c: c["data"])
    total_commits = len(commits_unicos)

    if total_commits == 0:
        return {
            "calculado_em": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
            "horas_base_commits": 0.0,
            "horas_overhead": 0.0,
            "total_horas": 0.0,
            "faixa_estimativa_horas": {"min": 0.0, "central": 0.0, "max": 0.0},
            "distribuicao_sessoes": {},
            "commits_por_mes": {},
            "total_sessoes": 0,
            "sessao_media_horas": 0.0,
            "total_commits": 0,
            "primeiro_commit": None,
            "ultimo_commit": None,
            "repositorios": repositorios,
            "parametros": {
                "limiar_sessao_min": limiar_sessao_min,
                "overhead_sessao_min": overhead_sessao_min,
                "incluir_merges": incluir_merges,
            },
        }

    limiar = timedelta(minutes=limiar_sessao_min)
    sessoes: list[list[dict]] = []
    sessao_atual: list[dict] = []

    for commit in commits_unicos:
        if not sessao_atual:
            sessao_atual = [commit]
            continue
        gap = commit["data"] - sessao_atual[-1]["data"]
        if gap > limiar:
            sessoes.append(sessao_atual)
            sessao_atual = [commit]
        else:
            sessao_atual.append(commit)
    if sessao_atual:
        sessoes.append(sessao_atual)

    horas_base_commits = 0.0
    distribuicao_sessoes = {
        "< 30 min": 0,
        "30-60 min": 0,
        "1-2 h": 0,
        "2-4 h": 0,
        "> 4 h": 0,
    }

    def _bucket_sessao(minutos: float) -> str:
        if minutos < 30:
            return "< 30 min"
        if minutos < 60:
            return "30-60 min"
        if minutos < 120:
            return "1-2 h"
        if minutos <= 240:
            return "2-4 h"
        return "> 4 h"

    for sessao in sessoes:
        inicio = sessao[0]["data"]
        fim = sessao[-1]["data"]
        duracao_horas = max(0.0, (fim - inicio).total_seconds() / 3600.0)
        horas_base_commits += duracao_horas
        bucket = _bucket_sessao(duracao_horas * 60.0)
        distribuicao_sessoes[bucket] += 1

    commits_por_mes: dict[str, int] = {}
    for commit in commits_unicos:
        mes = commit["data"].astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%Y-%m")
        commits_por_mes[mes] = commits_por_mes.get(mes, 0) + 1

    total_sessoes = len(sessoes)
    horas_overhead = total_sessoes * (overhead_sessao_min / 60.0)
    total_horas = horas_base_commits + horas_overhead
    total_horas_min = horas_base_commits
    total_horas_max = horas_base_commits + total_sessoes
    sessao_media_horas = (total_horas / total_sessoes) if total_sessoes else 0.0

    return {
        "calculado_em": datetime.now(ZoneInfo("America/Sao_Paulo")).isoformat(),
        "horas_base_commits": round(horas_base_commits, 2),
        "horas_overhead": round(horas_overhead, 2),
        "total_horas": round(total_horas, 2),
        "faixa_estimativa_horas": {
            "min": round(total_horas_min, 2),
            "central": round(total_horas, 2),
            "max": round(total_horas_max, 2),
        },
        "distribuicao_sessoes": distribuicao_sessoes,
        "commits_por_mes": dict(sorted(commits_por_mes.items())),
        "total_sessoes": total_sessoes,
        "sessao_media_horas": round(sessao_media_horas, 2),
        "total_commits": total_commits,
        "primeiro_commit": commits_unicos[0]["data"].isoformat(),
        "ultimo_commit": commits_unicos[-1]["data"].isoformat(),
        "repositorios": repositorios,
        "parametros": {
            "limiar_sessao_min": limiar_sessao_min,
            "overhead_sessao_min": overhead_sessao_min,
            "incluir_merges": incluir_merges,
        },
    }


def _formatar_horas_br(valor: Optional[float]) -> str:
    if valor is None:
        return "—"
    return f"{valor:,.1f}".replace(",", "X").replace(".", ",").replace("X", ".") + " h"


def _formatar_data_hora_br(valor_iso: Optional[str]) -> str:
    if not valor_iso:
        return "—"
    dt = datetime.fromisoformat(str(valor_iso))
    return dt.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m/%Y %H:%M")


def _formatar_periodo_commit_br(inicio_iso: Optional[str], fim_iso: Optional[str]) -> str:
    if not inicio_iso or not fim_iso:
        return "—"
    inicio = datetime.fromisoformat(str(inicio_iso)).astimezone(ZoneInfo("America/Sao_Paulo"))
    fim = datetime.fromisoformat(str(fim_iso)).astimezone(ZoneInfo("America/Sao_Paulo"))
    return f"{inicio.strftime('%b/%Y')} → {fim.strftime('%b/%Y')}"


def ordenar_periodos(periodos, reverso=False):
    def chave_periodo(valor):
        try:
            mes, ano = valor.split('/')
            return (int(ano), int(mes))
        except (ValueError, AttributeError):
            return (0, 0)

    return sorted(periodos, key=chave_periodo, reverse=reverso)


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

def formatar_periodos_lista(periodos: list) -> list:
    """Converte lista de períodos para formato de exibição (Mar/25).

    Args:
        periodos: Lista de períodos no formato "trimestre/ano"

    Returns:
        Lista de períodos formatados
    """
    return [periodo_para_exibicao(p) for p in periodos]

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

CHECKPOINT_ATUALIZACAO_PATH = Path("data/cache/update_checkpoint.json")
STATUS_ATUALIZACAO_PATH = Path("data/cache/update_job_status.json")

def _carregar_checkpoint_atualizacao() -> dict:
    if not CHECKPOINT_ATUALIZACAO_PATH.exists():
        return {}
    try:
        return json.loads(CHECKPOINT_ATUALIZACAO_PATH.read_text())
    except Exception:
        return {}

def _salvar_checkpoint_atualizacao(payload: dict) -> None:
    try:
        CHECKPOINT_ATUALIZACAO_PATH.parent.mkdir(parents=True, exist_ok=True)
        CHECKPOINT_ATUALIZACAO_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    except Exception:
        pass

def _limpar_checkpoint_atualizacao() -> None:
    try:
        if CHECKPOINT_ATUALIZACAO_PATH.exists():
            CHECKPOINT_ATUALIZACAO_PATH.unlink()
    except Exception:
        pass

def _carregar_status_atualizacao() -> dict:
    if not STATUS_ATUALIZACAO_PATH.exists():
        return {}
    try:
        return json.loads(STATUS_ATUALIZACAO_PATH.read_text())
    except Exception:
        return {}

def _salvar_status_atualizacao(payload: dict) -> None:
    try:
        STATUS_ATUALIZACAO_PATH.parent.mkdir(parents=True, exist_ok=True)
        STATUS_ATUALIZACAO_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2))
    except Exception:
        pass

def _limpar_status_atualizacao() -> None:
    try:
        if STATUS_ATUALIZACAO_PATH.exists():
            STATUS_ATUALIZACAO_PATH.unlink()
    except Exception:
        pass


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
        meta_path = Path("data/cache/principal/metadata.json")
        if not meta_path.exists():
            return "202503"
        meta = json.loads(meta_path.read_text())
        periodos = meta.get("periodos") or []
        if not periodos:
            return "202503"
        ultimo = sorted(periodos, key=lambda p: (int(p.split("/")[1]), int(p.split("/")[0])))[-1]
        return _periodo_exibicao_para_api_local(ultimo) or "202503"
    except Exception:
        return "202503"

@st.cache_data(ttl=900, show_spinner=False)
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
    """Ordena bancos com alias primeiro (A-Z), depois sem alias (A-Z).

    Args:
        bancos: Lista de nomes de bancos
        dict_aliases: Dicionário de aliases {nome_original: alias}

    Returns:
        Lista ordenada de bancos
    """
    if not dict_aliases:
        return sorted(bancos)

    aliases_set = set(dict_aliases.values())

    bancos_com_alias = []
    bancos_sem_alias = []

    for banco in bancos:
        if banco in aliases_set:
            bancos_com_alias.append(banco)
        else:
            bancos_sem_alias.append(banco)

    def sort_key(nome):
        primeiro_char = nome[0].lower() if nome else 'z'
        if primeiro_char.isdigit():
            return (1, nome.lower())
        return (0, nome.lower())

    bancos_com_alias_sorted = sorted(bancos_com_alias, key=sort_key)
    bancos_sem_alias_sorted = sorted(bancos_sem_alias, key=sort_key)

    return bancos_com_alias_sorted + bancos_sem_alias_sorted


# --- Defaults helpers ---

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


def _encontrar_periodo(periodos: list, trimestre: int, ano: int) -> Optional[str]:
    """Encontra um período na lista pelo trimestre e ano."""
    for p in periodos:
        if f"{trimestre}/{ano}" == p or f"{trimestre}/{str(ano)[-2:]}" == p:
            return p
    return None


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
    # Normalização estrutural de escala:
    # - base decimal (0-1)  -> converte para 0-100
    # - base percentual 0-100 -> preserva
    if abs(valor_float) <= 1:
        valor_float *= 100
    return f"{_formatar_numero_ptbr(valor_float, decimais)}%"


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

    # Regra de display robusta: valores em base decimal (0-1) viram 0-100.
    # Valores já em 0-100 permanecem sem nova multiplicação.
    mask_decimal = serie_num.abs() <= 1
    serie_display = serie_num.copy()
    serie_display.loc[mask_decimal] = serie_display.loc[mask_decimal] * 100
    return serie_display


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

    if _is_variavel_percentual(variavel) and abs(valor_num) > 1:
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


def _delta_percentual_em_bps(variavel: Optional[str]) -> bool:
    """Indica se o delta percentual deve ser exibido em bps para a variável."""
    if not variavel:
        return False
    return variavel in {
        "Índice de Basileia",
        "Índice de Capital Principal",
        "Índice de Capital Principal (CET1)",
    }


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
_INDICADORES_SOMENTE_ACUM = {'Lucro Líquido Acumulado YTD', 'ROE Ac. Anualizado (%)'}


def _calcular_valores_display(serie: pd.Series, variavel: str, format_info: dict) -> pd.Series:
    if variavel and "Basileia" in variavel:
        return _normalizar_basileia_display(serie)
    if variavel and ("Capital Principal" in variavel or "CET1" in variavel):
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


def _formatar_valor_peers(valor, format_key: str, coluna_origem: Optional[str] = None) -> str:
    if valor is None or pd.isna(valor):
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
    """Tooltip para Lucro Líquido (BCB Rel. 1 já publica YTD acumulado)."""
    fmt = _fmt_tooltip_mm
    return f"LL YTD: {fmt(valor)}"


def _tooltip_ratio_peers(label, valor_num, valor_den, valor_ratio):
    """Tooltip para métricas do tipo razão (Ativo/PL, Carteira Bruta/PL, ratios %)."""
    fmt = _fmt_tooltip_mm
    _NOMES_COMPONENTES = {
        "Ativo Total / PL": ("Ativo Total", "PL"),
        "Carteira de Crédito* / PL": ("Carteira de Crédito Bruta", "PL"),
        "Perda Esperada / Carteira de Crédito*": ("Perda Esperada", "Carteira de Crédito Bruta"),
        "Carteira de Créd. Class. C4+C5 / Carteira Classificada": ("C4+C5", "Carteira de Crédito Classificada"),
        "Perda Esperada / (Carteira C4 + C5)": ("Perda Esperada", "C4+C5"),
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
            lines.append(f"= {_formatar_percentual(float(valor_ratio), decimais=2)}")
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


@st.cache_data(ttl=3600, show_spinner=False)
def _listar_periodos_bloprudencial_disponiveis(_cache_token_bloprud: str) -> list[str]:
    """Lista competências YYYYMM disponíveis para BLOPRUDENCIAL.

    Prioriza o parquet do cache manager (coluna DATA_BASE); fallback em arquivos
    locais *BLOPRUDENCIAL*.CSV no diretório do app.
    """
    _ = _cache_token_bloprud
    periodos: set[str] = set()

    try:
        manager = get_cache_manager()
        cache = manager.get_cache("bloprudencial") if manager else None
        if cache and cache.arquivo_dados.exists():
            import pyarrow.dataset as ds

            dataset = ds.dataset(cache.arquivo_dados)
            tabela = dataset.to_table(columns=["DATA_BASE"])
            serie = tabela.to_pandas()["DATA_BASE"].astype(str).str.replace(r"\D", "", regex=True).str[:6]
            periodos.update({v for v in serie.dropna().unique().tolist() if _validar_yyyymm_str(v)})
    except Exception:
        pass

    if not periodos:
        try:
            for path in APP_DIR.glob("*BLOPRUDENCIAL*.CSV"):
                match = re.match(r"(\d{6})BLOPRUDENCIAL", path.name.upper())
                if match:
                    ym = _validar_yyyymm_str(match.group(1))
                    if ym:
                        periodos.add(ym)
        except Exception:
            pass

    return sorted(periodos)


@st.cache_data(ttl=3600, show_spinner=False)
def _carregar_fgc_8118500009_por_periodos(periodos_yyyymm: tuple[str, ...], loader_version: str = "v1") -> pd.DataFrame:
    """Carrega/normaliza conta COSIF 8118500009 por competência e instituição."""
    _ = loader_version
    if not periodos_yyyymm:
        return pd.DataFrame(columns=["DATA_BASE", "Instituição", "FGC_8118500009"])

    from utils.ifdata_cache import load_bloprudencial_df_cached

    def _pick_col(df_src: Optional[pd.DataFrame], candidates: list[str]) -> Optional[str]:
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

    dfs = []
    for ym in sorted(set(periodos_yyyymm)):
        yyyymm = _validar_yyyymm_str(ym)
        if not yyyymm:
            continue
        df_ym = load_bloprudencial_df_cached(
            yyyymm=yyyymm,
            cache_dir="data/cache/bcb_bloprudencial",
            force_refresh=False,
        )
        if df_ym is None or df_ym.empty:
            continue

        col_conta = _pick_col(df_ym, ["CONTA", "Conta", "codigo_conta", "COD_CONTA"])
        col_saldo = _pick_col(df_ym, ["SALDO", "Saldo", "VALOR", "Valor"])
        col_data_base = _pick_col(df_ym, ["DATA_BASE", "Data_Base", "data_base"])
        col_inst = _pick_col(df_ym, ["NOME_INSTITUICAO", "Instituição", "Instituicao"])
        col_congl = _pick_col(df_ym, ["NOME_CONGL", "Nome_Congl", "nome_congl"])

        if not col_conta or not col_saldo or (not col_inst and not col_congl):
            continue

        tmp = df_ym.copy()
        tmp["_conta"] = tmp[col_conta].astype(str).str.replace(r"\D", "", regex=True)
        tmp = tmp[tmp["_conta"] == "8118500009"].copy()
        if tmp.empty:
            continue
        tmp["FGC_8118500009"] = pd.to_numeric(tmp[col_saldo], errors="coerce")

        if col_data_base:
            tmp["DATA_BASE"] = tmp[col_data_base].astype(str).str.replace(r"\D", "", regex=True).str[:6]
        else:
            tmp["DATA_BASE"] = yyyymm

        if col_inst:
            inst_series = tmp[col_inst].astype(str).str.strip()
        else:
            inst_series = pd.Series([""] * len(tmp), index=tmp.index)
        if col_congl:
            congl_series = tmp[col_congl].astype(str).str.strip()
        else:
            congl_series = pd.Series([""] * len(tmp), index=tmp.index)
        tmp["Instituição"] = inst_series.where(inst_series.ne(""), congl_series)

        tmp = tmp[["DATA_BASE", "Instituição", "FGC_8118500009"]].dropna(subset=["DATA_BASE", "Instituição"]) 
        dfs.append(tmp)

    if not dfs:
        return pd.DataFrame(columns=["DATA_BASE", "Instituição", "FGC_8118500009"])

    base = pd.concat(dfs, ignore_index=True)
    base["DATA_BASE"] = base["DATA_BASE"].astype(str).str.replace(r"\D", "", regex=True).str[:6]
    base = base[base["DATA_BASE"].map(_validar_yyyymm_str).notna()].copy()
    ag = (
        base.groupby(["DATA_BASE", "Instituição"], dropna=False)["FGC_8118500009"]
        .sum(min_count=1)
        .reset_index()
    )
    return ag


def _calcular_ytd_customizado_fgc(
    start_period: str,
    end_period: str,
    valores_por_mes: dict[str, float],
) -> tuple[Optional[float], dict[str, Optional[float]]]:
    """YTD customizado para conta semestral (Opção B).

    Regra adotada: sempre reconstruir pelo período final.
      - end em Jan-Jun: YTD = valor(end)
      - end em Jul-Dez: YTD = valor(end) + valor(junho mesmo ano)
    """
    _ = start_period
    end_ym = _validar_yyyymm_str(end_period)
    if not end_ym:
        return None, {"end": None, "jun": None}

    def _valor_mes(ym: str) -> Optional[float]:
        v = valores_por_mes.get(ym)
        if v is None or pd.isna(v):
            return None
        try:
            return float(v)
        except Exception:
            return None

    val_end = _valor_mes(end_ym)
    if val_end is None:
        return None, {"end": None, "jun": None}

    mes_end = int(end_ym[4:6])
    if mes_end <= 6:
        return val_end, {"end": val_end, "jun": None}

    ym_jun = f"{end_ym[:4]}06"
    val_jun = _valor_mes(ym_jun)
    if val_jun is None:
        return None, {"end": val_end, "jun": None}
    return val_end + val_jun, {"end": val_end, "jun": val_jun}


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


def _aplicar_lucro_trimestral_dre(df: pd.DataFrame, label_lucro: str = "Lucro Líquido Período Acumulado") -> pd.DataFrame:
    """Converte a linha de lucro da DRE para exibição trimestral no padrão Rel. 4.

    Regras de exibição (MM/AAAA, base semestral do IFData):
      - 03: usa o valor bruto do IFData
      - 06: 06 - 03
      - 09: usa o valor bruto do IFData
      - 12: 12 - 09
    """
    if df is None or df.empty or "Label" not in df.columns:
        return df

    out = df.copy()
    mask = out["Label"] == label_lucro
    if not mask.any():
        return out

    out.loc[mask, "ytd"] = pd.to_numeric(out.loc[mask, "ytd"], errors="coerce")

    group_cols = [c for c in ["InstituicaoRaw", "Instituicao", "InstituicaoExib", "InstituicaoKey", "ano"] if c in out.columns]
    if "ano" not in group_cols and "ano" in out.columns:
        group_cols.append("ano")
    if not group_cols:
        group_cols = ["Label"]

    for _, idxs in out.loc[mask].groupby(group_cols, dropna=False, observed=False).groups.items():
        g = out.loc[idxs]
        by_mes = g.dropna(subset=["mes"]).copy()
        if by_mes.empty:
            continue
        by_mes["mes"] = pd.to_numeric(by_mes["mes"], errors="coerce")
        raw_map = by_mes.dropna(subset=["mes"]).set_index(by_mes["mes"].astype(int))["ytd"].to_dict()

        for row_idx, mes in by_mes["mes"].items():
            mes_int = int(mes) if pd.notna(mes) else None
            if mes_int == 3:
                novo = raw_map.get(3, np.nan)
            elif mes_int == 6:
                v6, v3 = raw_map.get(6), raw_map.get(3)
                novo = (v6 - v3) if pd.notna(v6) and pd.notna(v3) else np.nan
            elif mes_int == 9:
                novo = raw_map.get(9, np.nan)
            elif mes_int == 12:
                v12, v9 = raw_map.get(12), raw_map.get(9)
                novo = (v12 - v9) if pd.notna(v12) and pd.notna(v9) else np.nan
            else:
                novo = out.at[row_idx, "ytd"]
            out.at[row_idx, "ytd"] = novo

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

    out[col_ll] = ll_ytd_ajustado.where(ll_ytd_ajustado.notna(), out[col_ll])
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


def _log_roe_trace(df: Optional[pd.DataFrame], contexto: str, banco_hint: str = "itau", periodo_hint: str = "3/25"):
    """Loga insumos do ROE para diagnóstico de consistência entre abas."""
    if df is None or df.empty or not {"Instituição", "Período"}.issubset(df.columns):
        return

    periodo_candidato = periodo_hint
    periodos_disponiveis = set(df["Período"].dropna().astype(str).tolist())
    if periodo_candidato not in periodos_disponiveis:
        periodo_candidato = _encontrar_periodo(list(periodos_disponiveis), 3, 2025)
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


def _calcular_core_funding(
    cache_passivo: Optional[pd.DataFrame],
    instituicao: str,
    periodo: str,
    col_capt: Optional[str],
    col_instr: Optional[str],
) -> Optional[float]:
    """Core Funding por período: até 2024 usa Captações (e); 2025+ usa Captações (e) + Dívida Subordinada (h)."""
    if cache_passivo is None or cache_passivo.empty:
        return None
    ano_ref = _periodo_ano_int(periodo)
    cap_val = _obter_valor_peers(cache_passivo, instituicao, periodo, col_capt) if col_capt else None
    if ano_ref is None or ano_ref <= 2024:
        return _coerce_numeric_value(cap_val)
    instr_val = _obter_valor_peers(cache_passivo, instituicao, periodo, col_instr) if col_instr else None
    return _somar_valores([cap_val, instr_val])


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
    linhas.append(f"X ({x_label}): {_format_scatter_label_value(x_valor, format_x, usar_mm_numeral=True)}")
    linhas.append(f"Y ({y_label}): {_format_scatter_label_value(y_valor, format_y, usar_mm_numeral=True)}")
    if size_label and format_size is not None:
        linhas.append(f"Tamanho ({size_label}): {_format_scatter_label_value(size_valor, format_size, usar_mm_numeral=True)}")
    return "<br>".join(linhas)


def _scatter_metric_criteria(label_exibicao: str) -> str:
    criterios = {
        "Core Funding": "Captações (e) no Relatório de Passivo; a partir de 2025, soma-se Dívida Subordinada (h).",
        "Carteira de Crédito Classificada": "Prioriza Carteira de Crédito Classificada/Carteira de Crédito*; fallback para Carteira de Crédito Bruta/Carteira de Crédito, conforme disponibilidade da base.",
        "ROE YTD Ac. Anualizado (%)": "(LL YTD × fator de anualização) ÷ PL Médio.",
        "Crédito/Ativo (%)": "Carteira de Crédito ÷ Ativo Total.",
        "Carteira de Crédito / PL": "Carteira de Crédito ÷ Patrimônio Líquido.",
        "Carteira de Crédito/Core Funding (%)": "Carteira de Crédito ÷ Core Funding.",
        "Lucro Líquido Trimestral": "Lucro líquido do trimestre de referência (não acumulado YTD).",
    }
    return criterios.get(label_exibicao, "Definição específica não cadastrada; usa série da base principal conforme nome da variável.")


def _scatter_preferred_ui_option(opcoes_ui: list, display_to_internal: Dict[str, str], prefer_internal: str) -> Optional[str]:
    """Retorna a opção de UI preferida para o Top N considerando aliases UI→interno."""
    if prefer_internal in opcoes_ui:
        return prefer_internal
    for opcao in opcoes_ui:
        if display_to_internal.get(opcao, opcao) == prefer_internal:
            return opcao
    return opcoes_ui[0] if opcoes_ui else None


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
    if not all([col_e1, col_f1, col_g1, col_h1]):
        return dados_periodos

    df_bruta = df_ativo[["Instituição", "Período", col_e1, col_f1, col_g1, col_h1]].copy()
    for col in [col_e1, col_f1, col_g1, col_h1]:
        df_bruta[col] = pd.to_numeric(df_bruta[col], errors="coerce")
    df_bruta["Carteira de Crédito Bruta"] = (
        df_bruta[col_e1].fillna(0)
        + df_bruta[col_f1].fillna(0)
        + df_bruta[col_g1].fillna(0)
        + df_bruta[col_h1].fillna(0)
    )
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
    df_tmp["Core Funding"] = df_tmp["_cap"]
    mask_2025 = df_tmp["_ano"].notna() & (df_tmp["_ano"] >= 2025)
    if col_instr:
        df_tmp.loc[mask_2025, "Core Funding"] = (
            df_tmp.loc[mask_2025, "_cap"].fillna(0) + df_tmp.loc[mask_2025, "_instr"].fillna(0)
        )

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
    if dict_aliases and "Instituição" in df_out.columns:
        df_out["Instituição"] = df_out["Instituição"].apply(
            lambda nome: dict_aliases.get(nome, dict_aliases.get(normalizar_nome_instituicao(nome), nome))
            if pd.notna(nome) else nome
        )
    return df_out


def _instituicoes_filtro_snapshot(banco: str, dict_aliases: dict) -> tuple:
    """Monta variantes de instituição para filtro robusto de slice."""
    if not banco:
        return tuple()

    candidatos = {str(banco)}
    banco_norm = normalizar_nome_instituicao(banco)
    if banco_norm:
        candidatos.add(banco_norm)

    # dict_aliases é montado como Instituição -> Alias.
    # Se o banco selecionado for um alias, incluir os nomes originais que mapeiam para ele.
    if isinstance(dict_aliases, dict) and dict_aliases:
        for nome_original, alias in dict_aliases.items():
            if pd.isna(nome_original) or pd.isna(alias):
                continue
            if str(alias) == str(banco):
                candidatos.add(str(nome_original))
                candidatos.add(normalizar_nome_instituicao(nome_original))

    return tuple(sorted(c for c in candidatos if c))


@st.cache_data(ttl=3600, show_spinner=False)
def _carregar_cache_relatorio(tipo_cache: str) -> Optional[pd.DataFrame]:
    manager = get_cache_manager()
    if manager is None:
        return None
    resultado = manager.carregar(tipo_cache)
    if resultado.sucesso and resultado.dados is not None:
        return _normalizar_nomes_carteira(resultado.dados)
    return None




def _slice_cache_for_peers(
    df: Optional[pd.DataFrame],
    bancos: Optional[list] = None,
    periodos: Optional[list] = None,
) -> Optional[pd.DataFrame]:
    """Compat shim para versões que ainda chamam este helper.

    Mantido para evitar NameError em deployments com código parcialmente atualizado.
    """
    if df is None or df.empty:
        return df
    if "Instituição" not in df.columns or "Período" not in df.columns:
        return df

    mask = pd.Series(True, index=df.index)
    if bancos:
        mask &= df["Instituição"].isin(bancos)
    if periodos:
        mask &= df["Período"].isin(periodos)
    return df.loc[mask].copy()

@st.cache_data(ttl=3600, show_spinner=False)
def _carregar_cache_relatorio_slice(
    tipo_cache: str,
    cache_token: str,
    periodos: tuple = (),
    instituicoes: tuple = (),
) -> Optional[pd.DataFrame]:
    """Carrega recorte de cache por período/instituição para reduzir I/O e RAM."""
    manager = get_cache_manager()
    if manager is None:
        return None

    cache = manager.get_cache(tipo_cache)
    if cache is None:
        return None

    periodos = tuple(periodos or ())
    instituicoes = tuple(instituicoes or ())

    # Caminho rápido: parquet com filtro no reader
    if cache.arquivo_dados.exists():
        try:
            import pyarrow.dataset as ds
            dataset = ds.dataset(cache.arquivo_dados)
            filtro = None
            if periodos:
                f = ds.field("Período").isin(list(periodos))
                filtro = f if filtro is None else filtro & f
            if instituicoes:
                f = ds.field("Instituição").isin(list(instituicoes))
                filtro = f if filtro is None else filtro & f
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
    if instituicoes and "Instituição" in df.columns:
        mask = df["Instituição"].isin(instituicoes)
        if not mask.any():
            inst_norm = df["Instituição"].apply(normalizar_nome_instituicao)
            filtros_norm = {normalizar_nome_instituicao(i) for i in instituicoes}
            filtros_norm.discard("")
            if filtros_norm:
                mask = inst_norm.isin(filtros_norm)
        df = df[mask]
    return df




def _get_slice_cache_for_peers_fn():
    """Retorna função de recorte para peers com fallback defensivo."""
    fn = globals().get("_slice_cache_for_peers")
    if callable(fn):
        return fn

    def _fallback(df: Optional[pd.DataFrame], bancos: Optional[list] = None, periodos: Optional[list] = None):
        if df is None or df.empty:
            return df
        if "Instituição" not in df.columns or "Período" not in df.columns:
            return df
        mask = pd.Series(True, index=df.index)
        if bancos:
            mask &= df["Instituição"].isin(bancos)
        if periodos:
            mask &= df["Período"].isin(periodos)
        return df.loc[mask].copy()

    return _fallback

def _preparar_metricas_extra_peers(
    bancos: list,
    periodos: list,
    cache_ativo: Optional[pd.DataFrame],
    cache_passivo: Optional[pd.DataFrame],
    cache_carteira_pf: Optional[pd.DataFrame],
    cache_carteira_pj: Optional[pd.DataFrame],
    cache_carteira_instr: Optional[pd.DataFrame],
    cache_dre: Optional[pd.DataFrame],
    cache_capital: Optional[pd.DataFrame] = None,
    cache_bloprudencial: Optional[pd.DataFrame] = None,
) -> dict:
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
        "Perda Esperada / (Carteira C4 + C5)": {},
        "Saldo PDD Crédito": {},
        "Saldo PDD Outros Créditos": {},
        "PDD Total 4060": {},
        "Carteira Estágio 1": {},
        "Ativos Estágio 2": {},
        "Ativos Estágio 3": {},
        "PDD / Estágio 3": {},
        "Perda Esperada / Estágio 3": {},
        "Índice de Capital Principal (CET1)": {},
        "Índice de Basileia Total": {},
    }
    periodos_base = {_periodo_ano_anterior(periodo) for periodo in periodos}
    periodos_ext = [p for p in periodos + sorted(periodos_base) if p]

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
        for suffix in [" - PRUDENCIAL", " PRUDENCIAL", " S.A.", " S A", " SA"]:
            if txt.endswith(suffix):
                txt = txt[: -len(suffix)].strip()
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
        try:
            from utils.ifdata_cache import load_bloprudencial_df_cached

            yyyymm_needed = sorted({
                ym for ym in (_periodo_to_yyyymm(p) for p in periodos)
                if ym
            })
            dfs_blop = []
            for ym in yyyymm_needed:
                df_ym = load_bloprudencial_df_cached(
                    yyyymm=ym,
                    cache_dir="data/cache/bcb_bloprudencial",
                    force_refresh=False,
                )
                if df_ym is None or df_ym.empty:
                    continue
                tmp = df_ym.copy()
                if "DATA_BASE" not in tmp.columns:
                    tmp["DATA_BASE"] = ym
                if "Período" not in tmp.columns:
                    tmp["Período"] = f"{ym[4:6]}/{ym[:4]}"
                dfs_blop.append(tmp)
            if dfs_blop:
                cache_bloprudencial = pd.concat(dfs_blop, ignore_index=True)
        except Exception:
            pass

    col_blop_nome_inst = _bloprud_pick_col(cache_bloprudencial, ["NOME_INSTITUICAO", "Instituição", "Instituicao"])
    col_blop_nome_congl = _bloprud_pick_col(cache_bloprudencial, ["NOME_CONGL", "Nome_Congl", "nome_congl"])
    col_blop_conta = _bloprud_pick_col(cache_bloprudencial, ["CONTA", "Conta", "codigo_conta", "COD_CONTA"])
    col_blop_saldo = _bloprud_pick_col(cache_bloprudencial, ["SALDO", "Saldo", "VALOR", "Valor"])
    col_blop_cod_congl = _bloprud_pick_col(cache_bloprudencial, ["COD_CONGL", "Cod_Congl", "codigo_congl", "cod_congl"])

    blop_lookup: dict[tuple[str, str, str], float] = {}
    blop_lookup_cod: dict[tuple[str, str, str], float] = {}
    blop_nome_para_codigos: dict[str, set[str]] = {}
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
        df_blop["_conta"] = df_blop[col_blop_conta].astype(str).str.replace(r"\D", "", regex=True)
        df_blop["_saldo"] = pd.to_numeric(df_blop[col_blop_saldo], errors="coerce")

        col_data_base = _bloprud_pick_col(df_blop, ["DATA_BASE", "Data_Base", "data_base"])
        if col_data_base:
            df_blop["_yyyymm"] = df_blop[col_data_base].astype(str).str.replace(r"\D", "", regex=True).str[:6]
        else:
            df_blop["_yyyymm"] = None

        ag_inst = (
            df_blop.groupby(["_yyyymm", "_inst_norm", "_conta"], dropna=False)["_saldo"]
            .sum(min_count=1)
            .reset_index()
        )
        for _, row in ag_inst.iterrows():
            yyyymm = str(row["_yyyymm"])
            inst_norm = str(row["_inst_norm"])
            conta = str(row["_conta"])
            val = row["_saldo"]
            if not yyyymm or yyyymm == "None" or len(yyyymm) != 6:
                continue
            if inst_norm and inst_norm != "None" and pd.notna(val):
                blop_lookup[(yyyymm, inst_norm, conta)] = float(val)

        ag_congl = (
            df_blop.groupby(["_yyyymm", "_congl_norm", "_conta"], dropna=False)["_saldo"]
            .sum(min_count=1)
            .reset_index()
        )
        for _, row in ag_congl.iterrows():
            yyyymm = str(row["_yyyymm"])
            congl_norm = str(row["_congl_norm"])
            conta = str(row["_conta"])
            val = row["_saldo"]
            if not yyyymm or yyyymm == "None" or len(yyyymm) != 6:
                continue
            if congl_norm and congl_norm != "None" and pd.notna(val):
                blop_lookup[(yyyymm, congl_norm, conta)] = float(val)

        if col_blop_cod_congl:
            ag_cod = (
                df_blop.groupby(["_yyyymm", "_cod_congl", "_conta"], dropna=False)["_saldo"]
                .sum(min_count=1)
                .reset_index()
            )
            for _, row in ag_cod.iterrows():
                yyyymm = str(row["_yyyymm"])
                cod_congl = str(row["_cod_congl"]).strip().upper()
                conta = str(row["_conta"])
                val = row["_saldo"]
                if not yyyymm or yyyymm == "None" or len(yyyymm) != 6:
                    continue
                if cod_congl and cod_congl != "None" and pd.notna(val):
                    blop_lookup_cod[(yyyymm, cod_congl, conta)] = float(val)

            for _, row in df_blop.iterrows():
                cod = str(row.get("_cod_congl", "")).strip().upper()
                if not cod or cod == "None":
                    continue
                for nome in (row.get("_inst_norm", ""), row.get("_congl_norm", "")):
                    nome_norm = str(nome).strip()
                    if not nome_norm:
                        continue
                    blop_nome_para_codigos.setdefault(nome_norm, set()).add(cod)

    def _blop_get_sum_periodo_conta(banco: str, periodo: str, conta: str) -> Optional[float]:
        if not blop_lookup and not blop_lookup_cod:
            return None
        yyyymm = _periodo_to_yyyymm(periodo)
        if not yyyymm:
            return None
        banco_variants = _bloprud_name_variants(banco)

        # Prioridade: lookup por código estável do conglomerado prudencial.
        codigos = set()
        for variant in banco_variants:
            codigos.update(blop_nome_para_codigos.get(variant, set()))
        for cod in codigos:
            val_cod = blop_lookup_cod.get((yyyymm, cod, conta))
            if val_cod is not None and not pd.isna(val_cod):
                return float(val_cod)

        for variant in banco_variants:
            val = blop_lookup.get((yyyymm, variant, conta))
            if val is not None and not pd.isna(val):
                return float(val)

        # fallback: compatibilizar por inclusão textual entre variantes e chaves do lookup
        val_fallback = None
        for (ym_key, inst_key, conta_key), saldo in blop_lookup.items():
            if ym_key != yyyymm or conta_key != conta:
                continue
            if any(v and (v in inst_key or inst_key in v) for v in banco_variants):
                if saldo is None or pd.isna(saldo):
                    continue
                val_fallback = float(saldo)
                break

        val = val_fallback
        return None if val is None or pd.isna(val) else float(val)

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

    # Depósitos Totais: Depósitos (e) do relatório de Passivo (Rel. 3)
    # Nota: coluna pode aparecer com variações de nome ao longo do tempo no IFData.
    col_depositos_passivo = _resolver_coluna_peers(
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

    # Core Funding: Captações (e); 2025+ inclui Dívida Subordinada (h)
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

    for banco in bancos:
        for periodo in periodos_ext:
            chave = (banco, periodo)
            valor_pf = _obter_valor_peers(cache_carteira_pf, banco, periodo, col_pf_total)
            valor_pj = _obter_valor_peers(cache_carteira_pj, banco, periodo, col_pj_total)
            carteira_classificada = _somar_valores([valor_pf, valor_pj])
            extra["Carteira de Crédito Classificada"][chave] = carteira_classificada

            ano_ref = _periodo_ano_int(periodo)
            if ano_ref is not None and ano_ref <= 2024:
                carteira_bruta = _somar_valores([
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_bruta_d1),
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_bruta_e1_alt),
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_bruta_f),
                ])
            else:
                carteira_bruta = _somar_valores([
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_bruta_e1),
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_bruta_f1),
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_bruta_g1),
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_bruta_h1),
                ])
            if carteira_bruta is None:
                carteira_bruta = _somar_valores([
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_net_e),
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_net_f),
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_net_g),
                    _obter_valor_peers(cache_ativo, banco, periodo, col_credito_net_h),
                ])
            extra["Carteira de Crédito Bruta"][chave] = carteira_bruta
            extra["Carteira de Crédito*"][chave] = carteira_bruta

            # Ativos Líquidos = Disponibilidades (a) + Aplicações Interfinanceiras (b) + TVM (c)
            # do relatório de Ativo (Rel. 2)
            ativos_liquidos = _somar_valores([
                _obter_valor_peers(cache_ativo, banco, periodo, col_disp_ativo),
                _obter_valor_peers(cache_ativo, banco, periodo, col_aplic_ativo),
                _obter_valor_peers(cache_ativo, banco, periodo, col_tvm_ativo),
            ])
            extra["Ativos Líquidos"][chave] = ativos_liquidos

            # Depósitos Totais = Depósitos (e) do relatório de Passivo (Rel. 3)
            depositos_totais = _obter_valor_peers(cache_passivo, banco, periodo, col_depositos_passivo)
            if depositos_totais is None or pd.isna(_coerce_numeric_value(depositos_totais)):
                depositos_totais = _somar_valores([
                    _obter_valor_peers(cache_passivo, banco, periodo, col_dep_a1),
                    _obter_valor_peers(cache_passivo, banco, periodo, col_dep_a2),
                    _obter_valor_peers(cache_passivo, banco, periodo, col_dep_a3),
                    _obter_valor_peers(cache_passivo, banco, periodo, col_dep_a4),
                    _obter_valor_peers(cache_passivo, banco, periodo, col_dep_a5),
                    _obter_valor_peers(cache_passivo, banco, periodo, col_dep_a6),
                ])
            extra["Depósitos Totais"][chave] = _coerce_numeric_value(depositos_totais)

            # Core Funding (Captações; 2025+ inclui dívida subordinada h)
            core_funding = _calcular_core_funding(
                cache_passivo,
                banco,
                periodo,
                col_capt_passivo,
                col_instr_passivo,
            )
            extra["Core Funding"][chave] = _coerce_numeric_value(core_funding)
            extra["Core Funding*"][chave] = _coerce_numeric_value(core_funding)

            perda_vals = [
                _obter_valor_peers(cache_ativo, banco, periodo, col)
                for col in perda_colunas
            ]
            perda_esperada = _somar_valores(perda_vals)
            extra["Perda Esperada"][chave] = perda_esperada
            perda_ratio = _calcular_ratio_peers(
                perda_esperada,
                carteira_bruta,
            )
            extra["Perda Esperada / Carteira de Crédito Bruta"][chave] = perda_ratio
            extra["Perda Esperada / Carteira de Crédito*"][chave] = perda_ratio

            valor_c4 = _obter_valor_peers(cache_carteira_instr, banco, periodo, col_c4)
            valor_c5 = _obter_valor_peers(cache_carteira_instr, banco, periodo, col_c5)
            carteira_c4_c5 = _somar_valores([valor_c4, valor_c5])
            extra["Carteira de Créd. Class. C4+C5"][chave] = carteira_c4_c5
            extra["Carteira de Créd. Class. C4+C5 / Carteira Classificada"][chave] = _calcular_ratio_peers(
                carteira_c4_c5,
                carteira_classificada,
            )
            extra["Perda Esperada / (Carteira C4 + C5)"][chave] = _calcular_ratio_peers(
                perda_esperada,
                carteira_c4_c5,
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
            extra["PDD / Estágio 3"][chave] = _calcular_ratio_peers(pdd_total_4060, estagio3_mes)
            extra["Perda Esperada / Estágio 3"][chave] = _calcular_ratio_peers(perda_esperada, estagio3_mes)

            # Capital: Índice de Capital Principal e Índice de Basileia Total
            # Prioridade: calcular da composição (Capital Principal / RWA);
            # fallback: usar valor pré-calculado do cache de capital.
            indice_cap_principal = None
            if col_cap_principal and col_rwa_total:
                val_cp = _coerce_numeric_value(
                    _obter_valor_peers(cache_capital, banco, periodo, col_cap_principal)
                )
                val_rwa = _coerce_numeric_value(
                    _obter_valor_peers(cache_capital, banco, periodo, col_rwa_total)
                )
                if val_cp is not None and val_rwa is not None and not pd.isna(val_cp) and not pd.isna(val_rwa) and float(val_rwa) != 0:
                    indice_cap_principal = float(val_cp) / float(val_rwa)
            if indice_cap_principal is None and col_indice_cap_principal:
                val_precalc = _coerce_numeric_value(
                    _obter_valor_peers(cache_capital, banco, periodo, col_indice_cap_principal)
                )
                if val_precalc is not None and not pd.isna(val_precalc):
                    v = float(val_precalc)
                    # Normalizar para decimal (0-1): cache pode ter 0-100
                    indice_cap_principal = v / 100 if abs(v) > 1 else v
            extra["Índice de Capital Principal (CET1)"][chave] = indice_cap_principal

            indice_basileia = None
            if col_cap_principal and col_cap_complementar and col_cap_nivel2 and col_rwa_total:
                val_cp = _coerce_numeric_value(
                    _obter_valor_peers(cache_capital, banco, periodo, col_cap_principal)
                )
                val_cc = _coerce_numeric_value(
                    _obter_valor_peers(cache_capital, banco, periodo, col_cap_complementar)
                )
                val_n2 = _coerce_numeric_value(
                    _obter_valor_peers(cache_capital, banco, periodo, col_cap_nivel2)
                )
                val_rwa = _coerce_numeric_value(
                    _obter_valor_peers(cache_capital, banco, periodo, col_rwa_total)
                )
                if (
                    val_cp is not None and val_cc is not None and val_n2 is not None and val_rwa is not None
                    and not pd.isna(val_cp) and not pd.isna(val_cc) and not pd.isna(val_n2) and not pd.isna(val_rwa)
                    and float(val_rwa) != 0
                ):
                    indice_basileia = (float(val_cp) + float(val_cc) + float(val_n2)) / float(val_rwa)
            if indice_basileia is None and col_indice_basileia_precalc:
                val_precalc = _coerce_numeric_value(
                    _obter_valor_peers(cache_capital, banco, periodo, col_indice_basileia_precalc)
                )
                if val_precalc is not None and not pd.isna(val_precalc):
                    v = float(val_precalc)
                    # Normalizar para decimal (0-1): cache pode ter 0-100
                    indice_basileia = v / 100 if abs(v) > 1 else v
            extra["Índice de Basileia Total"][chave] = indice_basileia

    return extra


def _calcular_ratio_peers(valor_num, valor_den) -> Optional[float]:
    if valor_num is None or valor_den is None:
        return None
    if pd.isna(valor_num) or pd.isna(valor_den):
        return None
    try:
        valor_den_float = float(valor_den)
        if valor_den_float == 0:
            return None
        return float(valor_num) / valor_den_float
    except Exception:
        return None


def _acumular_dre_ytd_peers(
    cache_dre: Optional[pd.DataFrame],
    banco: str,
    periodo: str,
    coluna: Optional[str],
) -> Optional[float]:
    """Converte valor DRE bruto para YTD acumulado.

    O BCB (Relatório 4) publica dados DRE de forma semestral:
      - Mar (parte=1): Jan-Mar → já é YTD (3 meses)
      - Jun (parte=2): Jan-Jun → já é YTD (6 meses)
      - Set (parte=3): Jul-Set → precisa somar Jun (Jan-Jun) para YTD (9 meses)
      - Dez (parte=4): Jul-Dez → precisa somar Jun (Jan-Jun) para YTD (12 meses)

    Retorna valor numérico YTD ou None se dados insuficientes.
    """
    valor_raw = _obter_valor_peers(cache_dre, banco, periodo, coluna)
    if valor_raw is None or pd.isna(valor_raw):
        return None
    valor_num = _coerce_numeric_value(valor_raw)
    if valor_num is None or pd.isna(valor_num):
        return None
    parsed = _parse_periodo(periodo)
    if not parsed:
        return float(valor_num)
    parte, _, _ = parsed
    try:
        parte_int = int(parte)
    except ValueError:
        return float(valor_num)
    # Determinar se precisa acumular (Set e Dez precisam de Jun)
    if 1 <= parte_int <= 4:
        precisa_jun = parte_int in (3, 4)
        parte_jun = 2
    elif 1 <= parte_int <= 12:
        precisa_jun = parte_int in (9, 12)
        parte_jun = 6
    else:
        return float(valor_num)
    if not precisa_jun:
        return float(valor_num)
    periodo_jun = _periodo_mesma_estrutura(periodo, parte_jun)
    if not periodo_jun:
        return None
    valor_jun = _obter_valor_peers(cache_dre, banco, periodo_jun, coluna)
    if valor_jun is None or pd.isna(valor_jun):
        return None
    valor_jun_num = _coerce_numeric_value(valor_jun)
    if valor_jun_num is None or pd.isna(valor_jun_num):
        return None
    return float(valor_num) + float(valor_jun_num)


def _anualizar_valor_dre(valor, periodo: str) -> Optional[float]:
    """Anualiza valor DRE já acumulado YTD: valor_ytd / meses * 12."""
    if valor is None or pd.isna(valor):
        return None
    valor_num = _coerce_numeric_value(valor)
    if valor_num is None or pd.isna(valor_num):
        return None
    parsed = _parse_periodo(periodo)
    if not parsed:
        return float(valor_num)
    parte, _, _ = parsed
    try:
        parte_int = int(parte)
    except ValueError:
        return float(valor_num)
    if 1 <= parte_int <= 4:
        meses = parte_int * 3
    elif 1 <= parte_int <= 12:
        meses = parte_int
    else:
        meses = None
    if not meses:
        return float(valor_num)
    if meses == 0:
        return None
    return float(valor_num) / meses * 12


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


def _montar_tabela_peers(
    df: pd.DataFrame,
    bancos: list,
    periodos: list,
    caches_extras: Optional[dict] = None,
    perf: Optional[dict] = None,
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
    coluna_lucro = _resolver_coluna_peers(df, ["Lucro Líquido Acumulado YTD", "Lucro Líquido"])
    if perf is None:
        perf = {}

    t_extra = time.perf_counter()
    extra_values = _preparar_metricas_extra_peers(
        bancos,
        periodos,
        (caches_extras or {}).get("ativo"),
        (caches_extras or {}).get("passivo"),
        (caches_extras or {}).get("carteira_pf"),
        (caches_extras or {}).get("carteira_pj"),
        (caches_extras or {}).get("carteira_instrumentos"),
        (caches_extras or {}).get("dre"),
        (caches_extras or {}).get("capital"),
        (caches_extras or {}).get("bloprudencial"),
    )
    _perf_peers_stage(perf, "c_joins_mapeamentos_metricas_extra", t_extra)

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
                    # Mapeamento de ratios → (chave numerador, chave denominador)
                    _RATIO_COMPONENTS = {
                        "Perda Esperada / Carteira de Crédito*": ("Perda Esperada", "Carteira de Crédito Bruta"),
                        "Carteira de Créd. Class. C4+C5 / Carteira Classificada": ("Carteira de Créd. Class. C4+C5", "Carteira de Crédito Classificada"),
                        "Perda Esperada / (Carteira C4 + C5)": ("Perda Esperada", "Carteira de Créd. Class. C4+C5"),
                        "PDD / Estágio 3": ("PDD Total 4060", "Ativos Estágio 3"),
                        "Perda Esperada / Estágio 3": ("Perda Esperada", "Ativos Estágio 3"),
                    }
                    if label in extra_values and label in _RATIO_COMPONENTS:
                        valor = extra_values[label].get((banco, periodo))
                        num_key, den_key = _RATIO_COMPONENTS[label]
                        valor_num = extra_values.get(num_key, {}).get((banco, periodo))
                        valor_den = extra_values.get(den_key, {}).get((banco, periodo))
                        tip = _tooltip_ratio_peers(label, valor_num, valor_den, valor)
                    elif label in extra_values:
                        valor = extra_values[label].get((banco, periodo))
                        if label in ("Índice de Capital Principal (CET1)", "Índice de Basileia Total"):
                            if valor is not None and not pd.isna(valor):
                                tip = f"{label}: {_formatar_percentual(float(valor), decimais=2)}"
                            else:
                                tip = f"{label}: N/A"
                        else:
                            tip = f"{label}: {_fmt_tooltip_mm(valor)}" if valor is not None else ""
                    elif label == "Ativo Total / PL":
                        valor_ativo = _obter_valor_peers(df, banco, periodo, coluna_ativo)
                        valor_pl = _obter_valor_peers(df, banco, periodo, coluna_pl)
                        valor = _calcular_ratio_peers(valor_ativo, valor_pl)
                        tip = _tooltip_ratio_peers(label, valor_ativo, valor_pl, valor)
                    elif label == "Carteira de Crédito* / PL":
                        valor_credito = extra_values.get("Carteira de Crédito Bruta", {}).get((banco, periodo))
                        if valor_credito is None or pd.isna(valor_credito):
                            valor_credito = _obter_valor_peers(df, banco, periodo, coluna_credito)
                        valor_pl_v = _obter_valor_peers(df, banco, periodo, coluna_pl)
                        valor = _calcular_ratio_peers(valor_credito, valor_pl_v)
                        tip = _tooltip_ratio_peers(label, valor_credito, valor_pl_v, valor)
                    elif coluna:
                        if label == "Lucro Líquido Acumulado":
                            valor = _ajustar_lucro_acumulado_peers(df, banco, periodo, coluna)
                            tip = _tooltip_ll_peers(df, banco, periodo, coluna, valor)
                        else:
                            valor = _obter_valor_peers(df, banco, periodo, coluna)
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
                            valor_base = _obter_valor_peers(df, banco, periodo_base, coluna)
                    elif periodo_base and label == "Ativo Total / PL":
                        valor_ativo_base = _obter_valor_peers(df, banco, periodo_base, coluna_ativo)
                        valor_pl_base = _obter_valor_peers(df, banco, periodo_base, coluna_pl)
                        valor_base = _calcular_ratio_peers(valor_ativo_base, valor_pl_base)
                    elif periodo_base and label == "Carteira de Crédito* / PL":
                        valor_credito_b = extra_values.get("Carteira de Crédito Bruta", {}).get((banco, periodo_base))
                        if valor_credito_b is None or pd.isna(valor_credito_b):
                            valor_credito_b = _obter_valor_peers(df, banco, periodo_base, coluna_credito)
                        valor_pl_b = _obter_valor_peers(df, banco, periodo_base, coluna_pl)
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


def _render_peers_table_html(
    bancos: list,
    periodos: list,
    valores: dict,
    colunas_usadas: dict,
    delta_flags: dict,
    delta_context: Optional[dict] = None,
    tooltips: Optional[dict] = None,
):
    colunas_total = 1 + len(bancos) * len(periodos)
    html = """
    <style>
    .peers-table-wrap {
        width: 100%;
        overflow-x: auto;
        margin-top: 10px;
    }
    .peers-table {
        width: max-content;
        max-width: 100%;
        border-collapse: collapse;
        font-size: 14px;
        margin: 0 auto;
        table-layout: auto;
    }
    .peers-table th, .peers-table td {
        border: 1px solid #ddd;
        padding: 6px 10px;
        text-align: right;
        vertical-align: top;
        white-space: nowrap;
    }
    .peers-table th {
        background-color: #f5f5f5;
        font-weight: 600;
        text-align: center;
        white-space: normal;
    }
    .peers-table td:first-child {
        text-align: left;
        font-weight: 500;
        white-space: nowrap;
        width: 1%;
        padding-right: 8px;
    }
    .peers-table thead tr:first-child th {
        background-color: #111111;
        color: white;
    }
    .peers-table thead tr:nth-child(2) th {
        background-color: #6E6E6E;
        color: white;
    }
    .peer-section {
        background-color: #ff5a00;
        color: white;
        font-weight: 600;
        text-align: left !important;
    }
    .peer-item td:first-child {
        padding-left: 18px;
        font-weight: 400;
    }
    .peer-zebra {
        background-color: #f8f9fa;
    }
    .delta-pos { color: #28a745; margin-left: 4px; }
    .delta-neg { color: #dc3545; margin-left: 4px; }
    .peers-table td.has-tip {
        position: relative;
        cursor: help;
    }
    .peers-table .tip-text {
        visibility: hidden;
        opacity: 0;
        position: absolute;
        top: calc(100% + 6px);
        left: 50%;
        transform: translateX(-50%);
        background: #333;
        color: #fff;
        padding: 8px 10px;
        border-radius: 4px;
        font-size: 11px;
        white-space: normal;
        z-index: 9999;
        min-width: 220px;
        max-width: 340px;
        text-align: left;
        box-shadow: 0 2px 8px rgba(0,0,0,0.25);
        pointer-events: none;
        line-height: 1.5;
        transition: opacity .16s ease-in-out, visibility .16s ease-in-out, transform .16s ease-in-out;
    }
    .peers-table td.has-tip:hover .tip-text {
        visibility: visible;
        opacity: 1;
        transform: translateX(-50%) translateY(1px);
    }
    .peers-table .metric-with-info {
        display: inline-flex;
        align-items: center;
        gap: 6px;
    }
    .peers-table .metric-info {
        display: inline-flex;
        width: 16px;
        height: 16px;
        border-radius: 50%;
        justify-content: center;
        align-items: center;
        background: #eceff1;
        color: #333;
        font-size: 11px;
        font-weight: 700;
        cursor: help;
        position: relative;
    }
    .peers-table .metric-info .tip-text {
        min-width: 220px;
        left: 0;
        transform: translateX(0);
    }
    .peers-table .metric-info:hover .tip-text {
        visibility: visible;
        opacity: 1;
        transform: translateY(1px);
    }
    </style>
    <div class="peers-table-wrap"><table class="peers-table">
    <thead>
    <tr>
        <th rowspan="2">R$ (auto) e %</th>
    """

    for banco in bancos:
        html += f'<th colspan="{len(periodos)}">{banco}</th>'
    html += "</tr><tr>"

    for _ in bancos:
        for periodo in periodos:
            html += f"<th>{periodo_para_exibicao(periodo)}</th>"
    html += "</tr></thead><tbody>"

    zebra_idx = 0
    for section in PEERS_TABELA_LAYOUT:
        html += f'<tr><td class="peer-section" colspan="{colunas_total}">{section["section"]}</td></tr>'
        for row in section["rows"]:
            zebra_class = "peer-zebra" if zebra_idx % 2 == 0 else ""
            zebra_idx += 1
            label = row["label"]
            label_html = _html_mod.escape(label)
            gloss = PEERS_GLOSSARIO_RESUMIDO.get(label)
            if gloss:
                gloss_html = _html_mod.escape(gloss)
                label_html = (
                    f'<span class="metric-with-info">{label_html}'
                    f'<span class="metric-info" aria-label="Informação da métrica" role="img">i'
                    f'<span class="tip-text tip-metric">{gloss_html}</span>'
                    f'</span></span>'
                )
            html += f'<tr class="peer-item {zebra_class}"><td>{label_html}</td>'

            for banco in bancos:
                for periodo in periodos:
                    chave = (row["label"], banco, periodo)
                    coluna = colunas_usadas.get(row["label"])
                    valor = valores.get(chave)
                    valor_fmt = _formatar_valor_peers(valor, row["format_key"], coluna_origem=coluna)

                    delta_html = ""
                    delta_flag = delta_flags.get(chave)
                    delta_tip = (delta_context or {}).get(chave, "")
                    if delta_flag == "up":
                        delta_html = ' <span class="delta-pos" aria-label="Variação positiva">▲</span>'
                    elif delta_flag == "down":
                        delta_html = ' <span class="delta-neg" aria-label="Variação negativa">▼</span>'
                    tip_base = (tooltips or {}).get(chave, "") if tooltips else ""
                    tip = tip_base
                    if delta_tip:
                        tip = f"{tip_base}\n\n{delta_tip}".strip() if tip_base else delta_tip
                    if tip:
                        tip_html = _html_mod.escape(tip).replace("\n", "<br>")
                        html += f'<td class="has-tip">{valor_fmt}{delta_html}<span class="tip-text tip-main">{tip_html}</span></td>'
                    else:
                        html += f"<td>{valor_fmt}{delta_html}</td>"

            html += "</tr>"

    html += "</tbody></table></div>"
    return html


def _build_memoria_calculo_peers_tabela_metrica(
    df_base: pd.DataFrame,
    banco: str,
    periodos: list[str],
    metrica: str,
    valores: dict,
) -> pd.DataFrame:
    """Monta memória de cálculo da Peers para uma métrica, no padrão componente × período."""
    rows = []

    if metrica == "ROE Acumulado YTD (%)":
        df_mem = _build_memoria_calculo_roe_ac_rankings(df_base, [banco], periodos)
        if df_mem.empty:
            return pd.DataFrame()
        return df_mem[df_mem["Instituição"] == banco].copy()

    if metrica == "Índice de Capital Principal (CET1)":
        df_mem = _build_memoria_calculo_cet1_rankings(df_base, [banco], periodos)
        if df_mem.empty:
            return pd.DataFrame()
        return df_mem[df_mem["Instituição"] == banco].copy()

    if metrica == "Índice de Basileia Total":
        df_mem = _build_memoria_calculo_basileia_rankings(df_base, [banco], periodos)
        if df_mem.empty:
            return pd.DataFrame()
        return df_mem[df_mem["Instituição"] == banco].copy()

    for periodo in periodos:
        valor_final = valores.get((metrica, banco, periodo))
        if metrica == "Ativo Total / PL":
            ativo = valores.get(("Ativo Total", banco, periodo))
            pl = valores.get(("Patrimônio Líquido (PL)", banco, periodo))
            rows.extend([
                {"Instituição": banco, "Período": periodo, "componente": "Ativo Total", "valor": ativo, "ordem": 1},
                {"Instituição": banco, "Período": periodo, "componente": "Patrimônio Líquido", "valor": pl, "ordem": 2},
                {"Instituição": banco, "Período": periodo, "componente": "= Ativo Total ÷ PL", "valor": valor_final, "ordem": 3},
            ])
        elif metrica == "Carteira de Crédito* / PL":
            carteira = valores.get(("Carteira de Crédito*", banco, periodo))
            pl = valores.get(("Patrimônio Líquido (PL)", banco, periodo))
            rows.extend([
                {"Instituição": banco, "Período": periodo, "componente": "Carteira de Crédito*", "valor": carteira, "ordem": 1},
                {"Instituição": banco, "Período": periodo, "componente": "Patrimônio Líquido", "valor": pl, "ordem": 2},
                {"Instituição": banco, "Período": periodo, "componente": "= Carteira de Crédito* ÷ PL", "valor": valor_final, "ordem": 3},
            ])
        elif metrica == "Perda Esperada / Estágio 3":
            pe = valores.get(("Perda Esperada", banco, periodo))
            est3 = valores.get(("Ativos Estágio 3", banco, periodo))
            rows.extend([
                {"Instituição": banco, "Período": periodo, "componente": "Perda Esperada", "valor": pe, "ordem": 1},
                {"Instituição": banco, "Período": periodo, "componente": "Ativos Estágio 3", "valor": est3, "ordem": 2},
                {"Instituição": banco, "Período": periodo, "componente": "= Perda Esperada ÷ Estágio 3", "valor": valor_final, "ordem": 3},
            ])
        elif metrica == "Perda Esperada / Carteira de Crédito*":
            pe = valores.get(("Perda Esperada", banco, periodo))
            carteira = valores.get(("Carteira de Crédito*", banco, periodo))
            rows.extend([
                {"Instituição": banco, "Período": periodo, "componente": "Perda Esperada", "valor": pe, "ordem": 1},
                {"Instituição": banco, "Período": periodo, "componente": "Carteira de Crédito*", "valor": carteira, "ordem": 2},
                {"Instituição": banco, "Período": periodo, "componente": "= Perda Esperada ÷ Carteira de Crédito*", "valor": valor_final, "ordem": 3},
            ])
        else:
            rows.append(
                {
                    "Instituição": banco,
                    "Período": periodo,
                    "componente": "Valor final",
                    "valor": valor_final,
                    "ordem": 1,
                }
            )

    if not rows:
        return pd.DataFrame()
    return pd.DataFrame(rows)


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


def _obter_valor_snapshot(
    df_base: pd.DataFrame,
    banco: str,
    periodo: str,
    metrica_cfg: dict,
    extra_values: Optional[dict] = None,
):
    """Obtém valor bruto para Snapshot reutilizando o padrão da aba Peers."""
    extra_key = metrica_cfg.get("extra_key")
    if extra_key:
        return (extra_values or {}).get(extra_key, {}).get((banco, periodo))

    for coluna in metrica_cfg.get("data_keys", []):
        col_resolvida = _resolver_coluna_peers(df_base, [coluna])
        if not col_resolvida:
            continue
        val = _obter_valor_peers(df_base, banco, periodo, col_resolvida)
        if val is not None and not pd.isna(val):
            return val
    return None


def _formatar_valor_snapshot(metrica_cfg: dict, valor) -> str:
    if valor is None or pd.isna(valor):
        return "—"

    format_key = metrica_cfg.get("format_key", "")
    coluna_origem = metrica_cfg.get("coluna_origem")
    monetarios_auto = {
        "Ativo Total",
        "Carteira de Crédito Bruta",
        "Patrimônio Líquido",
        "Lucro Líquido Trimestral",
        "Lucro Líquido Acumulado YTD",
    }
    if format_key in monetarios_auto:
        try:
            v = float(valor)
            v_mm = v / 1e6
            if abs(v_mm) >= 1000:
                txt = f"R$ {v / 1e9:,.1f} bi"
            else:
                txt = f"R$ {v_mm:,.0f}MM"
            return txt.replace(",", "X").replace(".", ",").replace("X", ".")
        except (TypeError, ValueError):
            return "—"

    return _formatar_valor_peers(valor, format_key, coluna_origem=coluna_origem)


def _snapshot_pick_col(df: Optional[pd.DataFrame], candidatos: list[str]) -> Optional[str]:
    return _resolver_coluna_peers(df, candidatos)


def _snapshot_carteira_bruta_por_periodo(
    cache_ativo: Optional[pd.DataFrame],
    banco: str,
    periodos: list[str],
) -> dict[str, Optional[float]]:
    """Calcula Carteira de Crédito Bruta para poucos períodos (Snapshot)."""
    out = {p: None for p in periodos}
    if cache_ativo is None or cache_ativo.empty:
        return out

    col_e1 = _snapshot_pick_col(cache_ativo, ["Valor Contábil Bruto (e1)", "Valor Contabil Bruto (e1)"])
    col_f1 = _snapshot_pick_col(cache_ativo, ["Valor Contábil Bruto (f1)", "Valor Contabil Bruto (f1)"])
    col_g1 = _snapshot_pick_col(cache_ativo, ["Valor Contábil Bruto (g1)", "Valor Contabil Bruto (g1)"])
    col_h1 = _snapshot_pick_col(cache_ativo, ["Valor Contábil Bruto (h1)", "Valor Contabil Bruto (h1)"])
    col_d1 = _snapshot_pick_col(cache_ativo, ["Operações de Crédito (d1)", "Operacoes de Credito (d1)"])
    col_e1_alt = _snapshot_pick_col(cache_ativo, ["Arrendamento Mercantil a Receber (e1)", "Arrendamento Mercantil a Receber"])
    col_f_old = _snapshot_pick_col(cache_ativo, ["Outros Créditos - Líquido de Provisão (f)", "Outros Creditos - Liquido de Provisao (f)"])
    col_e = _snapshot_pick_col(cache_ativo, ["Operações de Crédito (e)", "Operacoes de Credito (e)"])
    col_f = _snapshot_pick_col(cache_ativo, ["Operações de Arrendamento Financeiro (f)", "Operacoes de Arrendamento Financeiro (f)"])
    col_g = _snapshot_pick_col(cache_ativo, ["Outras Operações com Características de Concessão de Crédito (g)", "Outras Operacoes com Caracteristicas de Concessao de Credito (g)"])
    col_h = _snapshot_pick_col(cache_ativo, ["Valores a Receber de Transações de Pagamentos - Usuários Finais (Pós-pago) (h)", "Valores a Receber de Transacoes de Pagamentos - Usuarios Finais (Pos-pago) (h)"])

    for periodo in periodos:
        ano_ref = _periodo_ano_int(periodo)
        if ano_ref is not None and ano_ref <= 2024:
            valor = _somar_valores([
                _obter_valor_peers(cache_ativo, banco, periodo, col_d1),
                _obter_valor_peers(cache_ativo, banco, periodo, col_e1_alt),
                _obter_valor_peers(cache_ativo, banco, periodo, col_f_old),
            ])
        else:
            valor = _somar_valores([
                _obter_valor_peers(cache_ativo, banco, periodo, col_e1),
                _obter_valor_peers(cache_ativo, banco, periodo, col_f1),
                _obter_valor_peers(cache_ativo, banco, periodo, col_g1),
                _obter_valor_peers(cache_ativo, banco, periodo, col_h1),
            ])
        if valor is None:
            valor = _somar_valores([
                _obter_valor_peers(cache_ativo, banco, periodo, col_e),
                _obter_valor_peers(cache_ativo, banco, periodo, col_f),
                _obter_valor_peers(cache_ativo, banco, periodo, col_g),
                _obter_valor_peers(cache_ativo, banco, periodo, col_h),
            ])
        out[periodo] = valor
    return out


def _snapshot_bloprud_stage3_pdd_por_periodo(
    cache_bloprudencial: Optional[pd.DataFrame],
    banco: str,
    periodos: list[str],
) -> tuple[dict[str, Optional[float]], dict[str, Optional[float]]]:
    """Extrai Ativos Estágio 3 e PDD Total 4060 por período para um banco."""
    stage3_map = {p: None for p in periodos}
    pdd_map = {p: None for p in periodos}
    if cache_bloprudencial is None or cache_bloprudencial.empty:
        return stage3_map, pdd_map

    col_inst = _snapshot_pick_col(cache_bloprudencial, ["NOME_INSTITUICAO", "Instituição", "Instituicao", "NOME_CONGL", "Nome_Congl"])
    col_conta = _snapshot_pick_col(cache_bloprudencial, ["CONTA", "Conta", "codigo_conta", "COD_CONTA"])
    col_saldo = _snapshot_pick_col(cache_bloprudencial, ["SALDO", "Saldo", "VALOR", "Valor"])
    if not col_inst or not col_conta or not col_saldo:
        return stage3_map, pdd_map

    df_blop = cache_bloprudencial.copy()
    if "Período" not in df_blop.columns:
        col_data_base = _snapshot_pick_col(df_blop, ["DATA_BASE", "Data_Base", "data_base"])
        if not col_data_base:
            return stage3_map, pdd_map
        base_txt = df_blop[col_data_base].astype(str).str.replace(r"\D", "", regex=True).str[:6]
        df_blop["Período"] = base_txt.str[4:6] + "/" + base_txt.str[:4]

    def _snapshot_nome_variants(valor: str) -> set[str]:
        base = _normalizar_label_peers(valor)
        if not base:
            return set()
        variantes = {base}
        txt = base
        for suffix in [" - prudencial", " prudencial", " s.a.", " s a", " sa"]:
            if txt.endswith(suffix):
                txt = txt[: -len(suffix)].strip()
        if txt:
            variantes.add(txt)
        if " - " in base:
            variantes.add(base.split(" - ", 1)[0].strip())
        return {v for v in variantes if v}

    banco_variants = _snapshot_nome_variants(str(banco))
    inst_norm = df_blop[col_inst].astype(str).map(_normalizar_label_peers)
    df_blop["_inst_norm"] = inst_norm
    df_blop = df_blop.loc[df_blop["_inst_norm"].isin(banco_variants)].copy()
    if df_blop.empty and banco_variants:
        # fallback único e determinístico: comparação por inclusão para acomodar pequenas variações de nome
        banco_alvo = next(iter(banco_variants))
        mask_like = inst_norm.astype(str).str.contains(banco_alvo, regex=False) | pd.Series(
            [banco_alvo in v for v in inst_norm.astype(str)], index=inst_norm.index
        )
        df_blop = cache_bloprudencial.loc[mask_like].copy()
        if not df_blop.empty:
            if "Período" not in df_blop.columns and "Período" in cache_bloprudencial.columns:
                df_blop["Período"] = cache_bloprudencial.loc[df_blop.index, "Período"]
            df_blop["_conta"] = df_blop[col_conta].astype(str).str.replace(r"\D", "", regex=True)
            df_blop["_saldo"] = pd.to_numeric(df_blop[col_saldo], errors="coerce")
    if df_blop.empty:
        return stage3_map, pdd_map

    df_blop["_conta"] = df_blop[col_conta].astype(str).str.replace(r"\D", "", regex=True)
    df_blop["_saldo"] = pd.to_numeric(df_blop[col_saldo], errors="coerce")

    for periodo in periodos:
        per_mask = df_blop["Período"].astype(str).apply(lambda p: _periodos_equivalentes(p, periodo))
        recorte = df_blop.loc[per_mask]
        if recorte.empty:
            continue
        stage3_val = recorte.loc[recorte["_conta"] == "3313000000", "_saldo"].sum(min_count=1)
        pdd_credito = recorte.loc[recorte["_conta"] == "1490000004", "_saldo"].sum(min_count=1)
        pdd_outros = recorte.loc[recorte["_conta"] == "1890000006", "_saldo"].sum(min_count=1)
        stage3_map[periodo] = None if pd.isna(stage3_val) else float(stage3_val)
        pdd_map[periodo] = _somar_valores([pdd_credito, pdd_outros])
    return stage3_map, pdd_map


def _snapshot_capital_indices_por_periodo(
    cache_capital: Optional[pd.DataFrame],
    banco: str,
    periodos: list[str],
) -> tuple[dict[str, Optional[float]], dict[str, Optional[float]]]:
    cet1 = {p: None for p in periodos}
    basileia = {p: None for p in periodos}
    if cache_capital is None or cache_capital.empty:
        return cet1, basileia

    col_cp = _snapshot_pick_col(cache_capital, ["Capital Principal", "Capital Principal para Comparação com RWA (a)"])
    col_cc = _snapshot_pick_col(cache_capital, ["Capital Complementar", "Capital Complementar (b)"])
    col_n2 = _snapshot_pick_col(cache_capital, ["Capital Nível II", "Capital Nível II (d)", "Capital Nivel II"])
    col_rwa = _snapshot_pick_col(cache_capital, ["RWA Total", "Ativos Ponderados pelo Risco (RWA) (j)", "RWA"])
    col_cet1_pre = _snapshot_pick_col(cache_capital, ["Índice de Capital Principal", "Índice de Capital Principal (l) = (a) / (j)"])
    col_bas_pre = _snapshot_pick_col(cache_capital, ["Índice de Basileia", "Índice de Basileia Capital", "Índice de Basileia (n) = (e) / (j)"])

    for periodo in periodos:
        val_cet1 = None
        if col_cp and col_rwa:
            cp = _coerce_numeric_value(_obter_valor_peers(cache_capital, banco, periodo, col_cp))
            rwa = _coerce_numeric_value(_obter_valor_peers(cache_capital, banco, periodo, col_rwa))
            val_cet1 = _calcular_ratio_peers(cp, rwa)
        if val_cet1 is None and col_cet1_pre:
            pre = _coerce_numeric_value(_obter_valor_peers(cache_capital, banco, periodo, col_cet1_pre))
            if pre is not None and not pd.isna(pre):
                val_cet1 = float(pre) / 100 if abs(float(pre)) > 1 else float(pre)
        cet1[periodo] = val_cet1

        val_bas = None
        if col_cp and col_cc and col_n2 and col_rwa:
            cp = _coerce_numeric_value(_obter_valor_peers(cache_capital, banco, periodo, col_cp))
            cc = _coerce_numeric_value(_obter_valor_peers(cache_capital, banco, periodo, col_cc))
            n2 = _coerce_numeric_value(_obter_valor_peers(cache_capital, banco, periodo, col_n2))
            rwa = _coerce_numeric_value(_obter_valor_peers(cache_capital, banco, periodo, col_rwa))
            if all(v is not None and not pd.isna(v) for v in (cp, cc, n2, rwa)) and float(rwa) != 0:
                val_bas = (float(cp) + float(cc) + float(n2)) / float(rwa)
        if val_bas is None and col_bas_pre:
            pre = _coerce_numeric_value(_obter_valor_peers(cache_capital, banco, periodo, col_bas_pre))
            if pre is not None and not pd.isna(pre):
                val_bas = float(pre) / 100 if abs(float(pre)) > 1 else float(pre)
        basileia[periodo] = val_bas
    return cet1, basileia


def _snapshot_delta_ui(metrica_cfg: dict, valor_atual, valor_base) -> str:
    """Retorna o indicador visual HTML de melhora/piora/estabilidade da métrica."""
    if (
        valor_atual is None or valor_base is None
        or pd.isna(valor_atual) or pd.isna(valor_base)
    ):
        return '<span class="snapshot-direction snapshot-direction--neutral">—</span>'

    atual_f = float(valor_atual)
    base_f = float(valor_base)
    if atual_f > base_f:
        direcao = "up"
    elif atual_f < base_f:
        direcao = "down"
    else:
        direcao = "neutral"

    if direcao == "neutral":
        return '<span class="snapshot-direction snapshot-direction--neutral">—</span>'

    regra_sobe_bom = bool(metrica_cfg.get("higher_is_better", True))
    melhorou = (direcao == "up" and regra_sobe_bom) or (direcao == "down" and not regra_sobe_bom)
    classe = "snapshot-direction--positive" if melhorou else "snapshot-direction--negative"
    simbolo = "↑" if melhorou else "↓"
    return f'<span class="snapshot-direction {classe}">{simbolo}</span>'


# ---------------------------------------------------------------------------
# Snapshot V2 – helpers
# ---------------------------------------------------------------------------

def _snap_pct_change(valor_atual, valor_base) -> Optional[float]:
    """Variação percentual entre dois valores."""
    if valor_atual is None or valor_base is None:
        return None
    try:
        a, b = float(valor_atual), float(valor_base)
        if pd.isna(a) or pd.isna(b) or b == 0:
            return None
        return ((a - b) / abs(b)) * 100
    except (TypeError, ValueError):
        return None


def _snap_pp_change(valor_atual, valor_base) -> Optional[float]:
    """Diferença em pontos percentuais (para métricas já em decimal 0-1)."""
    if valor_atual is None or valor_base is None:
        return None
    try:
        a, b = float(valor_atual), float(valor_base)
        if pd.isna(a) or pd.isna(b):
            return None
        return (a - b) * 100  # decimal → p.p.
    except (TypeError, ValueError):
        return None


def _snap_sparkline_svg(
    values: list,
    width: int = 80,
    height: int = 24,
    color: str = "#1f77b4",
) -> str:
    """Gera SVG inline de sparkline a partir de uma lista de valores numéricos."""
    nums = []
    for v in values:
        try:
            f = float(v)
            if not pd.isna(f):
                nums.append(f)
        except (TypeError, ValueError):
            continue
    if len(nums) < 2:
        return ""
    min_v, max_v = min(nums), max(nums)
    rng = max_v - min_v or 1
    points = []
    for i, v in enumerate(nums):
        x = i / (len(nums) - 1) * width
        y = height - ((v - min_v) / rng * (height - 4) + 2)
        points.append(f"{x:.1f},{y:.1f}")
    polyline = " ".join(points)
    last_x, last_y = points[-1].split(",")
    return (
        f'<svg class="snap-sparkline" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" style="vertical-align:middle">'
        f'<polyline points="{polyline}" fill="none" stroke="{color}" '
        f'stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<circle cx="{last_x}" cy="{last_y}" r="2" fill="{color}"/>'
        f"</svg>"
    )


def _snap_sparkbars_svg(
    values: list,
    width: int = 80,
    height: int = 24,
    color: str = "#1f77b4",
) -> str:
    """Gera mini barras SVG para cards de rentabilidade/capital."""
    nums = []
    for v in values:
        try:
            f = float(v)
            if not pd.isna(f):
                nums.append(f)
        except (TypeError, ValueError):
            continue
    if len(nums) < 2:
        return ""

    min_v, max_v = min(nums), max(nums)
    rng = max_v - min_v or 1
    bar_gap = 2
    bar_w = max((width - (len(nums) - 1) * bar_gap) / len(nums), 2)
    x = 0.0
    rects = []
    for v in nums:
        h = ((v - min_v) / rng) * (height - 4) + 2
        y = height - h
        rects.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{h:.1f}" '
            f'rx="1.2" ry="1.2" fill="{color}" opacity="0.72" />'
        )
        x += bar_w + bar_gap
    return (
        f'<svg class="snap-sparkline" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" style="vertical-align:middle">'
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


def _snap_delta_html(
    valor_atual,
    valor_base,
    label: str,
    higher_is_better: bool = True,
    is_pct_metric: bool = False,
    show_bps: bool = False,
) -> str:
    """Gera HTML de um delta (QoQ ou YoY) para o card V2."""
    if valor_atual is None or valor_base is None:
        return (
            f'<span class="snap-card__delta snap-card__delta--neutral">'
            f'<span class="snap-card__delta-label">{label}</span> —</span>'
        )
    try:
        a, b = float(valor_atual), float(valor_base)
        if pd.isna(a) or pd.isna(b):
            return (
                f'<span class="snap-card__delta snap-card__delta--neutral">'
                f'<span class="snap-card__delta-label">{label}</span> —</span>'
            )
    except (TypeError, ValueError):
        return (
            f'<span class="snap-card__delta snap-card__delta--neutral">'
            f'<span class="snap-card__delta-label">{label}</span> —</span>'
        )

    base_zero = False
    try:
        base_zero = abs(b) == 0
    except Exception:
        base_zero = False

    if is_pct_metric:
        diff = _snap_pp_change(valor_atual, valor_base)
        if diff is None:
            suffix = "—"
        elif show_bps:
            diff_bps = int(round(diff * 100))
            sinal = "+" if diff_bps > 0 else ""
            suffix = f"{sinal}{diff_bps} bps"
        else:
            sinal = "+" if diff > 0 else ""
            suffix = f"{sinal}{diff:,.1f} p.p.".replace(",", "X").replace(".", ",").replace("X", ".")
    else:
        diff = _snap_pct_change(valor_atual, valor_base)
        if diff is None:
            suffix = "—"
        else:
            sinal = "+" if diff > 0 else ""
            suffix = f"{sinal}{diff:,.1f}%".replace(",", "X").replace(".", ",").replace("X", ".")

    # Direção e cor
    if base_zero and a != 0:
        direcao = "neutral"
    elif a > b:
        direcao = "up"
    elif a < b:
        direcao = "down"
    else:
        direcao = "neutral"

    if direcao == "neutral":
        css_mod = "snap-card__delta--neutral"
        arrow = "—"
    else:
        melhorou = (direcao == "up" and higher_is_better) or (direcao == "down" and not higher_is_better)
        css_mod = "snap-card__delta--positive" if melhorou else "snap-card__delta--negative"
        arrow = "↑" if direcao == "up" else "↓"

    return (
        f'<span class="snap-card__delta {css_mod}">'
        f'{arrow} <span class="snap-card__delta-label">{label}</span> {suffix}</span>'
    )


def _snap_card_status(valor_atual, valor_base, higher_is_better: bool) -> str:
    """Retorna classe CSS para borda esquerda do card hero."""
    if valor_atual is None or valor_base is None:
        return ""
    try:
        a, b = float(valor_atual), float(valor_base)
        if pd.isna(a) or pd.isna(b):
            return ""
    except (TypeError, ValueError):
        return ""
    if a == b:
        return ""
    melhorou = (a > b and higher_is_better) or (a < b and not higher_is_better)
    return "snap-card--improved" if melhorou else "snap-card--worsened"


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
    label = metric_cfg.get("label", "Métrica")
    higher_is_better = metric_cfg.get("higher_is_better", True)
    source = metric_cfg.get("source", "")
    is_pct = metric_cfg.get("is_pct", False)
    show_bps = metric_cfg.get("show_bps", False)
    comparison = metric_cfg.get("comparison", "qoq")

    valor_atual = serie.get(periodo_atual)
    valor_fmt = _formatar_valor_snapshot(metric_cfg, valor_atual)

    # Períodos base
    periodo_base_qoq = periodo_qoq
    periodo_base_yoy = periodo_yoy

    valor_qoq = serie.get(periodo_base_qoq) if periodo_base_qoq else None
    valor_yoy = serie.get(periodo_base_yoy) if periodo_base_yoy else None

    # Para métricas YTD, QoQ não faz sentido; comparação principal é YoY
    if comparison == "yoy":
        delta_1 = _snap_delta_html(valor_atual, valor_yoy, "YoY", higher_is_better, is_pct, show_bps)
        delta_2 = ""
    else:
        delta_1 = _snap_delta_html(valor_atual, valor_qoq, "QoQ", higher_is_better, is_pct, show_bps)
        delta_2 = _snap_delta_html(valor_atual, valor_yoy, "YoY", higher_is_better, is_pct, show_bps)

    # Borda esquerda (status) — usa QoQ como base primária
    base_for_status = valor_yoy if comparison == "yoy" else valor_qoq
    status_cls = _snap_card_status(valor_atual, base_for_status, higher_is_better)
    hero_cls = "snap-card--hero" if is_hero else ""

    # Sparkline
    spark_html = ""
    if sparkline_values:
        if sparkline_type == "bars":
            spark_html = _snap_sparkbars_svg(sparkline_values, width=80, height=24)
        else:
            spark_html = _snap_sparkline_svg(sparkline_values, width=80, height=24)

    # Info tooltip
    info_html = ""
    if source:
        safe_source = source.replace('"', '&quot;').replace("'", "&#39;")
        info_html = (
            f'<span class="snap-card__info">i'
            f'<span class="snap-tip">{safe_source}</span></span>'
        )

    return f"""<div class="snap-card {status_cls} {hero_cls}">
  <div class="snap-card__header">
    <span class="snap-card__label">{label}</span>{info_html}
  </div>
  <div class="snap-card__spark-row">
    <span class="snap-card__value">{valor_fmt}</span>
    {spark_html}
  </div>
  <div class="snap-card__comparisons">
    {delta_1}{delta_2}
  </div>
</div>"""


def _render_snap_grid(cards_html: list, grid_class: str) -> str:
    """Wrapa lista de cards HTML em um CSS Grid container."""
    inner = "\n".join(cards_html)
    return f'<div class="snap-grid {grid_class}">{inner}</div>'


_SNAPSHOT_PROVENANCE = [
    ("Ativo Total", "BCB IFData Rel. 1 — Balanço Patrimonial", "Valor direto", "↑ = melhora (maior porte)"),
    ("Carteira de Crédito", "BCB IFData Rel. 2 — Ativo Detalhado", "Soma Valor Contábil Bruto (e1+f1+g1+h1)", "↑ = melhora (maior carteira)"),
    ("Patrimônio Líquido", "BCB IFData Rel. 1 — Balanço Patrimonial", "Valor direto", "↑ = melhora (maior solidez)"),
    ("Índice de Basileia", "BCB IFData Rel. 5 — Patrimônio de Referência", "(CP + CC + N2) ÷ RWA Total", "↑ = melhora (maior folga de capital)"),
    ("Lucro Líquido Trimestral", "BCB IFData Rel. 1 + decomposição semestral", "LL_YTD(t) − LL_YTD(t−1) conforme regime Bacen", "↑ = melhora"),
    ("Lucro Líquido Acum. YTD", "BCB IFData Rel. 1", "Acumulado no ano normalizado", "↑ = melhora"),
    ("ROE trim. anualizado", "Calculado", "(LL_Trimestral × 4) ÷ PL Médio × 100", "↑ = melhora (maior retorno)"),
    ("ROE Ac. Anualizado", "Calculado", "(LL_YTD × Fator Anualização) ÷ PL Médio × 100", "↑ = melhora (maior retorno)"),
    ("Crédito / Captações", "BCB IFData Rel. 2 ÷ Rel. 3", "Carteira de Crédito ÷ Core Funding", "↓ = melhora (menor alavancagem)"),
    ("Desp. Captação / Captações", "Métricas derivadas (DRE ÷ Passivo)", "Despesas de captação ÷ Captações totais", "↓ = melhora (menor custo de funding)"),
    ("Estágio 3 / Carteira", "BLOPrudencial (Cadoc 4060) ÷ Rel. 2", "Conta 3313000000 ÷ Carteira Bruta", "↓ = melhora (menor inadimplência)"),
    ("PDD / Estágio 3", "BLOPrudencial (Cadoc 4060)", "(PDD Crédito + PDD Outros) ÷ Estágio 3", "↑ = melhora (maior cobertura)"),
    ("CET1", "BCB IFData Rel. 5 — Patrimônio de Referência", "Capital Principal ÷ RWA Total", "↑ = melhora (maior folga de capital)"),
]


def _build_provenance_html() -> str:
    """Gera tabela HTML com origem dos dados e critérios de cálculo."""
    rows = ""
    for label, fonte, formula, interpretacao in _SNAPSHOT_PROVENANCE:
        rows += (
            f"<tr>"
            f"<td style='font-weight:500;white-space:nowrap;padding:6px 10px;border-bottom:1px solid #eee'>{label}</td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;color:#555'>{fonte}</td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;color:#555;font-size:0.82rem'>{formula}</td>"
            f"<td style='padding:6px 10px;border-bottom:1px solid #eee;color:#555;font-size:0.82rem'>{interpretacao}</td>"
            f"</tr>"
        )
    return (
        "<table style='width:100%;border-collapse:collapse;font-family:IBM Plex Sans,sans-serif;font-size:0.85rem'>"
        "<thead><tr style='border-bottom:2px solid #1f77b4'>"
        "<th style='text-align:left;padding:6px 10px;color:#1f77b4'>Indicador</th>"
        "<th style='text-align:left;padding:6px 10px;color:#1f77b4'>Fonte</th>"
        "<th style='text-align:left;padding:6px 10px;color:#1f77b4'>Cálculo</th>"
        "<th style='text-align:left;padding:6px 10px;color:#1f77b4'>Interpretação</th>"
        "</tr></thead><tbody>"
        f"{rows}"
        "</tbody></table>"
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
    grid-template-columns: repeat(4, 1fr);
}

.snap-grid--profit,
.snap-grid--supporting {
    grid-template-columns: repeat(2, 1fr);
}

.snap-card {
    background: #ffffff;
    border: 1px solid #e9ecef;
    border-radius: 10px;
    padding: 16px;
    border-left: 3px solid #e9ecef;
    box-shadow: 0 1px 3px rgba(0,0,0,0.04);
    position: relative;
    font-family: 'IBM Plex Sans', sans-serif;
}

.snap-card--improved { border-left-color: #28a745; }
.snap-card--worsened { border-left-color: #dc3545; }

.snap-card__header {
    display: flex;
    align-items: center;
    gap: 4px;
    margin-bottom: 4px;
}

.snap-card__label {
    font-size: 0.7rem;
    font-weight: 500;
    color: #6c757d;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    line-height: 1.2;
}

.snap-card__value {
    font-size: 1.5rem;
    font-weight: 400;
    color: #212529;
    line-height: 1.1;
}

.snap-card--hero .snap-card__value {
    font-size: 1.8rem;
}

.snap-card__spark-row {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    margin: 6px 0 10px 0;
}

.snap-sparkline {
    opacity: 0.7;
    flex-shrink: 0;
}

.snap-card__comparisons {
    display: flex;
    gap: 14px;
    flex-wrap: wrap;
}

.snap-card__delta {
    font-size: 0.78rem;
    font-weight: 400;
    display: inline-flex;
    align-items: center;
    gap: 3px;
}

.snap-card__delta--positive { color: #28a745; }
.snap-card__delta--negative { color: #dc3545; }
.snap-card__delta--neutral { color: #adb5bd; }

.snap-card__delta-label {
    color: #adb5bd;
    font-size: 0.65rem;
    font-weight: 500;
    text-transform: uppercase;
    margin-right: 2px;
}

.snap-card__info {
    display: inline-flex;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    justify-content: center;
    align-items: center;
    font-size: 9px;
    font-weight: 600;
    color: #adb5bd;
    border: 1px solid #dee2e6;
    cursor: help;
    position: relative;
    flex-shrink: 0;
}

.snap-card__info .snap-tip {
    display: none;
    position: absolute;
    bottom: 120%;
    left: 50%;
    transform: translateX(-50%);
    background: #333;
    color: #fff;
    font-size: 11px;
    padding: 6px 10px;
    border-radius: 6px;
    white-space: normal;
    min-width: 200px;
    max-width: 280px;
    z-index: 1000;
    font-weight: 300;
    text-transform: none;
    letter-spacing: normal;
    line-height: 1.4;
}

.snap-card__info:hover .snap-tip,
.snap-card__info:focus .snap-tip {
    display: block;
}

.snap-section {
    color: #1f77b4;
    font-size: 0.7rem;
    font-weight: 500;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    margin: 1.5rem 0 0.35rem 0;
    padding-bottom: 0.35rem;
    border-bottom: 1px solid #e9ecef;
    font-family: 'IBM Plex Sans', sans-serif;
}

.snap-period-bar {
    display: flex;
    gap: 16px;
    flex-wrap: wrap;
    font-family: 'IBM Plex Sans', sans-serif;
    font-size: 0.78rem;
    color: #6c757d;
    margin-bottom: 0.75rem;
    padding: 8px 12px;
    background: #f8f9fa;
    border-radius: 8px;
    border-left: 3px solid #1f77b4;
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

/* ===== MOBILE / TABLET ===== */
@media (max-width: 768px) {
    .snap-grid--hero {
        grid-template-columns: 1fr;
    }
    .snap-grid--profit,
    .snap-grid--supporting {
        grid-template-columns: 1fr;
    }
    .snap-card {
        padding: 12px;
    }
    .snap-card__value {
        font-size: 1.3rem !important;
    }
    .snap-card--hero .snap-card__value {
        font-size: 1.5rem !important;
    }
    .snap-card__label {
        min-height: 44px;
        display: flex;
        align-items: center;
    }
    .snap-card__comparisons {
        gap: 10px;
    }
    .snap-period-bar {
        font-size: 0.72rem;
        gap: 10px;
        padding: 6px 10px;
    }
}

/* iPhone SE / small screens */
@media (max-width: 375px) {
    .snap-card--hero .snap-card__value {
        font-size: 1.6rem !important;
    }
}
</style>
"""


def pagina_snapshot():
    st.markdown(_SNAPSHOT_V2_CSS, unsafe_allow_html=True)

    t0 = time.perf_counter()
    if not _garantir_dados_principais("Snapshot"):
        st.info("carregando dados automaticamente do github...")
        return

    st.markdown("### Snapshot")
    st.caption("briefing executivo rápido com os principais indicadores da instituição.")

    df_base = get_analise_base_df()
    if df_base is None or df_base.empty or "Instituição" not in df_base.columns:
        st.warning("base indisponível para Snapshot.")
        return

    bancos = ordenar_bancos_com_alias(df_base["Instituição"].dropna().unique().tolist(), st.session_state.get("dict_aliases", {}))
    banco_snapshot_default = next(
        (
            b
            for b in bancos
            if "ITAU" in _normalizar_texto_sem_acento(b) and "UNIBANCO" in _normalizar_texto_sem_acento(b)
        ),
        None,
    )
    idx_snapshot_default = bancos.index(banco_snapshot_default) if banco_snapshot_default in bancos else 0
    banco = st.selectbox("Instituição", bancos, index=idx_snapshot_default, key="snapshot_banco")

    periodos_banco = ordenar_periodos(df_base.loc[df_base["Instituição"] == banco, "Período"].dropna().unique().tolist(), reverso=True)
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
    st.markdown(
        f'<div class="snap-period-bar">'
        f'<span><strong>Período:</strong> {_lbl_atual}</span>'
        f'<span><strong>QoQ:</strong> {_lbl_qoq}</span>'
        f'<span><strong>YoY:</strong> {_lbl_yoy}</span>'
        f'</div>',
        unsafe_allow_html=True,
    )

    periodos_snapshot = [p for p in [periodo_atual, periodo_anterior_qoq, periodo_yoy_existente] if p]
    periodos_snapshot = list(dict.fromkeys(periodos_snapshot))

    dict_aliases_snapshot = st.session_state.get("dict_aliases", {})
    bancos_tuple = _instituicoes_filtro_snapshot(banco, dict_aliases_snapshot)
    periodos_tuple = tuple(periodos_snapshot)
    t_dados = time.perf_counter()
    cache_bloprud = None
    cache_ativo = _carregar_cache_relatorio_slice("ativo", _cache_version_token("ativo"), periodos_tuple, bancos_tuple)
    cache_capital = _carregar_cache_relatorio_slice("capital", _cache_version_token("capital"), periodos_tuple, bancos_tuple)
    cache_bloprud = _carregar_cache_relatorio_slice("bloprudencial", _cache_version_token("bloprudencial"), periodos_tuple, bancos_tuple)
    cache_passivo = _carregar_cache_relatorio_slice("passivo", _cache_version_token("passivo"), periodos_tuple, bancos_tuple)

    # Alinhamento com Peers (Tabela): aplicar os mesmos aliases de instituição
    # antes de calcular métricas extras, evitando divergência de matching por nome.
    cache_ativo = _aplicar_aliases_df(cache_ativo, dict_aliases_snapshot)
    cache_capital = _aplicar_aliases_df(cache_capital, dict_aliases_snapshot)
    cache_bloprud = _aplicar_aliases_df(cache_bloprud, dict_aliases_snapshot)
    cache_passivo = _aplicar_aliases_df(cache_passivo, dict_aliases_snapshot)
    df_inst = df_base[(df_base["Instituição"] == banco) & (df_base["Período"].isin(periodos_snapshot))].copy()
    col_capt = _snapshot_pick_col(df_inst, ["Captações", "Core Funding", "Captação"])
    label_desp_captacao = _label_desp_captacao_por_denominador(col_capt)
    df_deriv = carregar_metricas_derivadas_slice(
        periodos=periodos_snapshot,
        instituicoes=list(bancos_tuple),
        metricas=_aliases_metrica_desp_captacao(label_desp_captacao),
    )
    erro_derivadas_snapshot = st.session_state.get("derived_metrics_last_error")
    if (df_deriv is None or df_deriv.empty) and erro_derivadas_snapshot:
        st.warning(f"Métricas derivadas indisponíveis no Snapshot: {erro_derivadas_snapshot}")

    tempo_dados = time.perf_counter() - t_dados

    # --- Data maps (existing) ---
    col_carteira_df = _snapshot_pick_col(df_inst, ["Carteira de Crédito Bruta", "Carteira de Crédito", "Carteira de Crédito*"])
    carteira_map = {
        p: _coerce_numeric_value(_obter_valor_peers(df_inst, banco, p, col_carteira_df)) if col_carteira_df else None
        for p in periodos_snapshot
    }
    if all(v is None or pd.isna(v) for v in carteira_map.values()):
        carteira_map = _snapshot_carteira_bruta_por_periodo(cache_ativo, banco, periodos_snapshot)

    col_ativo = _snapshot_pick_col(df_inst, ["Ativo Total"])
    ativo_map = {p: _coerce_numeric_value(_obter_valor_peers(df_inst, banco, p, col_ativo)) if col_ativo else None for p in periodos_snapshot}

    capt_map = {p: _coerce_numeric_value(_obter_valor_peers(df_inst, banco, p, col_capt)) if col_capt else None for p in periodos_snapshot}

    col_pl = _snapshot_pick_col(df_inst, ["Patrimônio Líquido"])
    pl_map = {p: _coerce_numeric_value(_obter_valor_peers(df_inst, banco, p, col_pl)) if col_pl else None for p in periodos_snapshot}

    col_credito_capt = _snapshot_pick_col(df_inst, ["Carteira de Crédito/Core Funding (%)", "Crédito/Captações (%)"])
    credito_capt_map = {
        p: _coerce_numeric_value(_obter_valor_peers(df_inst, banco, p, col_credito_capt)) if col_credito_capt else None
        for p in periodos_snapshot
    }

    desp_capt_map = {}
    if df_deriv is not None and not df_deriv.empty:
        rec = df_deriv[df_deriv["Métrica"].isin(_aliases_metrica_desp_captacao(label_desp_captacao))]
        desp_capt_map = {str(r["Período"]): _coerce_numeric_value(r["Valor"]) for _, r in rec.iterrows()}
    desp_capt_map = {p: next((v for per, v in desp_capt_map.items() if _periodos_equivalentes(per, p)), None) for p in periodos_snapshot}

    col_ll_tri = _snapshot_pick_col(df_inst, ["Lucro Líquido Trimestral"])
    ll_tri_map = {p: _coerce_numeric_value(_obter_valor_peers(df_inst, banco, p, col_ll_tri)) if col_ll_tri else None for p in periodos_snapshot}

    col_ll_ytd = _snapshot_pick_col(df_inst, ["Lucro Líquido Acumulado YTD"])
    ll_ytd_map = {p: _coerce_numeric_value(_obter_valor_peers(df_inst, banco, p, col_ll_ytd)) if col_ll_ytd else None for p in periodos_snapshot}

    cet1_map, bas_map = _snapshot_capital_indices_por_periodo(cache_capital, banco, periodos_snapshot)

    extra_snapshot = _preparar_metricas_extra_peers(
        bancos=[banco],
        periodos=periodos_snapshot,
        cache_ativo=cache_ativo,
        cache_passivo=cache_passivo,
        cache_carteira_pf=None,
        cache_carteira_pj=None,
        cache_carteira_instr=None,
        cache_dre=None,
        cache_capital=cache_capital,
        cache_bloprudencial=cache_bloprud,
    )
    perda_est3_raw = (extra_snapshot or {}).get("Perda Esperada / Estágio 3", {})
    perda_carteira_raw = (extra_snapshot or {}).get("Perda Esperada / Carteira de Crédito*", {})
    perda_est3_map = {p: _coerce_numeric_value(perda_est3_raw.get((banco, p))) for p in periodos_snapshot}
    perda_carteira_map = {p: _coerce_numeric_value(perda_carteira_raw.get((banco, p))) for p in periodos_snapshot}

    diagnostico_snapshot = []

    def _cache_local_disponivel(tipo_cache: str) -> bool:
        manager_local = get_cache_manager()
        cache_local = manager_local.get_cache(tipo_cache) if manager_local else None
        if cache_local is None:
            return False
        return bool(cache_local.arquivo_dados.exists() or cache_local.arquivo_dados_pickle.exists())

    def _diagnosticar_corte_cache(tipo_cache: str, df_slice: Optional[pd.DataFrame], periodos: list, banco_sel: str) -> Optional[str]:
        if not _cache_local_disponivel(tipo_cache):
            return f"arquivo local de {tipo_cache} ausente"
        if df_slice is None or df_slice.empty:
            df_periodo = _carregar_cache_relatorio_slice(
                tipo_cache,
                _cache_version_token(tipo_cache),
                tuple(periodos),
                tuple(),
            )
            if df_periodo is None or df_periodo.empty:
                return f"cache de {tipo_cache} sem períodos selecionados"
            return f"cache de {tipo_cache} sem instituição correspondente ({banco_sel})"
        return None

    msg_capital = _diagnosticar_corte_cache("capital", cache_capital, periodos_snapshot, banco)
    if msg_capital:
        diagnostico_snapshot.append(msg_capital)
    else:
        col_rwa_diag = _snapshot_pick_col(cache_capital, ["RWA Total", "Ativos Ponderados pelo Risco (RWA) (j)", "RWA"])
        col_cp_diag = _snapshot_pick_col(cache_capital, ["Capital Principal", "Capital Principal para Comparação com RWA (a)"])
        col_bas_diag = _snapshot_pick_col(cache_capital, ["Índice de Basileia", "Índice de Basileia Capital"])
        if not (col_rwa_diag and (col_cp_diag or col_bas_diag)):
            diagnostico_snapshot.append("cache de capital sem colunas suficientes para CET1/Basileia")

    msg_ativo = _diagnosticar_corte_cache("ativo", cache_ativo, periodos_snapshot, banco)
    if msg_ativo:
        diagnostico_snapshot.append(msg_ativo)
    else:
        perda_colunas_diag = [
            _snapshot_pick_col(cache_ativo, ["Perda Esperada (e2)"]),
            _snapshot_pick_col(cache_ativo, ["Perda Esperada (f2)"]),
            _snapshot_pick_col(cache_ativo, ["Perda Esperada (g2)"]),
            _snapshot_pick_col(cache_ativo, ["Perda Esperada (h2)"]),
        ]
        if all(col is None for col in perda_colunas_diag):
            diagnostico_snapshot.append("cache de ativo sem colunas de Perda Esperada (e2/f2/g2/h2)")

    bloprud_efetivo = any(
        not pd.isna(v)
        for v in list(perda_est3_map.values()) + list(perda_carteira_map.values())
    )
    if not bloprud_efetivo:
        msg_blop = _diagnosticar_corte_cache("bloprudencial", cache_bloprud, periodos_snapshot, banco)
        if msg_blop:
            diagnostico_snapshot.append(msg_blop)

    if diagnostico_snapshot:
        st.warning(
            "Snapshot: dependências incompletas para Capital/Qualidade de Carteira. "
            "Revise os caches antes de validar os cartões."
        )
        with st.expander("Como corrigir definitivamente (passo a passo)", expanded=False):
            st.markdown(
                "\n".join(
                    [
                        "1. Abra **Atualizar base** e rode atualização completa dos caches: `capital`, `ativo`, `passivo` e `bloprudencial`.",
                        "2. Confirme que a instituição existe com o mesmo alias/nome nos quatro caches.",
                        "3. Reabra a aba Snapshot e verifique se CET1/Basileia e métricas de qualidade aparecem no período atual e no YoY.",
                        "4. Se persistir, execute `python tools/update_caches_cli.py --tipos capital ativo passivo bloprudencial` e recarregue o app.",
                        "",
                        "**Diagnóstico encontrado nesta execução:**",
                    ]
                    + [f"- {item}" for item in diagnostico_snapshot]
                )
            )

    # --- New data maps: ROE ---
    col_roe_tri = _snapshot_pick_col(
        df_inst,
        ["ROE trimestral anualizado (%)", "ROE Trim. Anualizado (%)", "ROE Trimestral An. (%)"],
    )
    roe_tri_map = {p: _coerce_numeric_value(_obter_valor_peers(df_inst, banco, p, col_roe_tri)) if col_roe_tri else None for p in periodos_snapshot}

    col_roe_ac = _snapshot_pick_col(df_inst, ["ROE Ac. Anualizado (%)", "ROE Ac. YTD an. (%)"])
    roe_ac_map = {p: _coerce_numeric_value(_obter_valor_peers(df_inst, banco, p, col_roe_ac)) if col_roe_ac else None for p in periodos_snapshot}

    # --- Sparkline data (last 8 quarters) ---
    periodos_sparkline = periodos_banco[:8]
    df_spark = df_base[
        (df_base["Instituição"] == banco) & (df_base["Período"].isin(periodos_sparkline))
    ].copy()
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

    t_render = time.perf_counter()

    # ===================================================================
    # TIER 1: Hero KPIs
    # ===================================================================
    hero_metrics = [
        {"label": "Ativo Total", "format_key": "Ativo Total", "higher_is_better": True,
         "serie": ativo_map, "source": "BCB IFData Rel. 1 — Balanço Patrimonial"},
        {"label": "Carteira de Crédito", "format_key": "Carteira de Crédito Bruta", "higher_is_better": True,
         "serie": carteira_map, "source": "BCB IFData Rel. 2 — Soma Valor Contábil Bruto (e1+f1+g1+h1)"},
        {"label": "Patrimônio Líquido", "format_key": "Patrimônio Líquido", "higher_is_better": True,
         "serie": pl_map, "source": "BCB IFData Rel. 1 — Balanço Patrimonial"},
        {"label": "Índice de Basileia", "format_key": "Índice de Basileia", "higher_is_better": True,
         "serie": bas_map, "is_pct": True, "show_bps": True,
         "source": "BCB IFData Rel. 5 — (CP+CC+N2) ÷ RWA Total"},
    ]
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
         "serie": ll_tri_map, "source": "Rel. 1 + decomposição semestral Bacen"},
        {"label": "Lucro Líquido Acum. YTD", "format_key": "Lucro Líquido Acumulado YTD", "higher_is_better": True,
         "comparison": "yoy", "serie": ll_ytd_map, "source": "Rel. 1 — acumulado normalizado no ano"},
        {"label": "ROE trim. anualizado", "format_key": "ROE trimestral anualizado (%)", "higher_is_better": True,
         "serie": roe_tri_map, "is_pct": True, "coluna_origem": "ROE trimestral anualizado (%)",
         "source": "(LL Trimestral × 4) ÷ PL Médio × 100"},
        {"label": "ROE Ac. Anualizado", "format_key": "ROE Ac. Anualizado (%)", "higher_is_better": True,
         "comparison": "yoy", "serie": roe_ac_map, "is_pct": True, "coluna_origem": "ROE Ac. Anualizado (%)",
         "source": "(LL YTD × Fator Anualização) ÷ PL Médio × 100"},
    ]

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
                 "higher_is_better": False, "serie": credito_capt_map, "is_pct": True,
                 "source": "Carteira Bruta ÷ Core Funding (Rel. 2 / Rel. 3)"},
                {"label": label_desp_captacao, "format_key": "Desp Captação / Captação",
                 "higher_is_better": False, "serie": desp_capt_map, "is_pct": True,
                 "source": "DRE (Rel. 4) ÷ Passivo (Rel. 3)"},
            ],
        },
        {
            "section": "Qualidade de Carteira",
            "rows": [
                {"label": "Perda Esperada / Estágio 3", "format_key": "Perda Esperada / Estágio 3",
                 "higher_is_better": False, "is_pct": True,
                 "serie": perda_est3_map,
                 "source": "Peers (Tabela): Perda Esperada (Rel. 2) ÷ Ativos Estágio 3 (Cadoc 4060)"},
                {"label": "Perda Esperada / Carteira", "format_key": "Perda Esperada / Carteira de Crédito Bruta",
                 "higher_is_better": False, "is_pct": True,
                 "serie": perda_carteira_map,
                 "source": "Peers (Tabela): Perda Esperada ÷ Carteira de Crédito Bruta"},
            ],
        },
        {
            "section": "Capital",
            "rows": [
                {"label": "CET1", "format_key": "Índice de Capital Principal",
                 "higher_is_better": True, "serie": cet1_map, "is_pct": True, "show_bps": True,
                 "source": "BCB IFData Rel. 5 — Capital Principal ÷ RWA Total"},
            ],
        },
    ]

    section_sparklines = {
        "Funding": [spark_credito_capt, spark_desp_capt],
        "Qualidade de Carteira": [spark_perda_est3, spark_perda_carteira],
        "Capital": [spark_cet1],
    }
    section_spark_types = {
        "Funding": "line",
        "Qualidade de Carteira": "line",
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

    # ===================================================================
    # Origem dos dados
    # ===================================================================
    with st.expander("Origem dos dados e critérios de cálculo", expanded=False):
        st.markdown(_build_provenance_html(), unsafe_allow_html=True)

    tempo_render = time.perf_counter() - t_render
    tempo_total = time.perf_counter() - t0


def _gerar_imagem_peers_tabela(
    bancos: list,
    periodos: list,
    valores: dict,
    colunas_usadas: dict,
    delta_flags: dict,
    scale: float = 1.0,
):
    """Gera imagem PNG da tabela peers para exportação."""
    header_row_1 = ["R$ MM e %"]
    for banco in bancos:
        for idx in range(len(periodos)):
            header_row_1.append(banco if idx == 0 else "")
    header_row_2 = [""]
    for _ in bancos:
        for periodo in periodos:
            header_row_2.append(periodo_para_exibicao(periodo))

    rows = [header_row_1, header_row_2]
    delta_flags_rows = []
    row_styles = ["header", "subheader"]

    for section in PEERS_TABELA_LAYOUT:
        rows.append([section["section"]] + [""] * (len(bancos) * len(periodos)))
        row_styles.append("section")
        delta_flags_rows.append([None] * len(rows[-1]))

        for row in section["rows"]:
            linha = [row["label"]]
            deltas = [None]
            for banco in bancos:
                for periodo in periodos:
                    chave = (row["label"], banco, periodo)
                    coluna = colunas_usadas.get(row["label"])
                    valor = valores.get(chave)
                    valor_fmt = _formatar_valor_peers(valor, row["format_key"], coluna_origem=coluna)
                    delta_flag = None
                    delta_flag = delta_flags.get(chave)
                    if delta_flag == "up":
                        valor_fmt = f"{valor_fmt} ▲"
                    elif delta_flag == "down":
                        valor_fmt = f"{valor_fmt} ▼"
                    linha.append(valor_fmt)
                    deltas.append(delta_flag)
            rows.append(linha)
            row_styles.append("data")
            delta_flags_rows.append(deltas)

    n_rows = len(rows)
    n_cols = len(rows[0])

    col_widths = []
    for col_idx in range(n_cols):
        max_len = max(len(str(row[col_idx])) for row in rows)
        base = 0.16 if col_idx == 0 else 0.12
        col_widths.append(max(base, min(0.35, max_len * 0.012)))

    fig_width = max(10, sum(col_widths) * 10 * scale)
    fig_height = max(3, n_rows * 0.32 * scale)
    fig, ax = plt.subplots(figsize=(fig_width, fig_height))
    ax.axis("off")

    table = ax.table(
        cellText=rows,
        cellLoc="right",
        colWidths=col_widths,
        loc="upper left",
    )
    table.auto_set_font_size(False)
    table.set_fontsize(10 * scale)
    table.scale(1, 1.2 * scale)

    for (row_idx, col_idx), cell in table.get_celld().items():
        cell.set_edgecolor("#dddddd")
        if row_idx == 0:
            cell.set_facecolor("#111111")
            cell.get_text().set_color("white")
            cell.get_text().set_fontweight("bold")
            cell.get_text().set_ha("center")
        elif row_idx == 1:
            cell.set_facecolor("#6E6E6E")
            cell.get_text().set_color("white")
            cell.get_text().set_fontweight("bold")
            cell.get_text().set_ha("center")
        else:
            style = row_styles[row_idx]
            if style == "section":
                cell.set_facecolor("#4a90e2")
                cell.get_text().set_color("white")
                cell.get_text().set_fontweight("bold")
                if col_idx == 0:
                    cell.get_text().set_ha("left")
                else:
                    cell.get_text().set_text("")
            else:
                cell.set_facecolor("#ffffff" if row_idx % 2 == 0 else "#f8f9fa")
                if col_idx == 0:
                    cell.get_text().set_ha("left")
                delta_flag = delta_flags_rows[row_idx - 2][col_idx] if row_idx >= 2 else None
                if delta_flag == "up":
                    cell.get_text().set_color("#28a745")
                elif delta_flag == "down":
                    cell.get_text().set_color("#dc3545")

    buffer = BytesIO()
    fig.savefig(buffer, format="png", dpi=int(180 * scale), bbox_inches="tight")
    plt.close(fig)
    buffer.seek(0)
    return buffer


def _gerar_excel_peers_tabela(
    bancos: list,
    periodos: list,
    valores: dict,
    colunas_usadas: dict,
    delta_flags: dict,
) -> BytesIO:
    output = BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    worksheet = workbook.add_worksheet("peers_tabela")

    n_cols = 1 + len(bancos) * len(periodos)
    border = {"border": 1, "border_color": "#dddddd"}
    header_fmt = workbook.add_format(
        {"bold": True, "align": "center", "valign": "vcenter", "bg_color": "#111111", "font_color": "white", "font_size": 11, **border}
    )
    subheader_fmt = workbook.add_format(
        {"bold": True, "align": "center", "valign": "vcenter", "bg_color": "#6E6E6E", "font_color": "white", "font_size": 10, **border}
    )
    section_fmt = workbook.add_format(
        {"bold": True, "align": "left", "valign": "vcenter", "bg_color": "#ff5a00", "font_color": "white", "font_size": 10, **border}
    )
    row_even = workbook.add_format({"align": "right", "valign": "vcenter", "bg_color": "#f8f9fa", "font_size": 10, **border})
    row_odd = workbook.add_format({"align": "right", "valign": "vcenter", "bg_color": "#ffffff", "font_size": 10, **border})
    row_even_label = workbook.add_format({"align": "left", "valign": "vcenter", "bg_color": "#f8f9fa", "font_size": 10, **border})
    row_odd_label = workbook.add_format({"align": "left", "valign": "vcenter", "bg_color": "#ffffff", "font_size": 10, **border})
    row_even_up = workbook.add_format(
        {"align": "right", "valign": "vcenter", "bg_color": "#f8f9fa", "font_color": "#28a745", "font_size": 10, **border}
    )
    row_even_down = workbook.add_format(
        {"align": "right", "valign": "vcenter", "bg_color": "#f8f9fa", "font_color": "#dc3545", "font_size": 10, **border}
    )
    row_odd_up = workbook.add_format(
        {"align": "right", "valign": "vcenter", "bg_color": "#ffffff", "font_color": "#28a745", "font_size": 10, **border}
    )
    row_odd_down = workbook.add_format(
        {"align": "right", "valign": "vcenter", "bg_color": "#ffffff", "font_color": "#dc3545", "font_size": 10, **border}
    )

    worksheet.set_column(0, 0, 38)
    worksheet.set_column(1, max(1, n_cols - 1), 16)

    row_idx = 0
    worksheet.write(row_idx, 0, "R$ MM e %", header_fmt)
    col_idx = 1
    for banco in bancos:
        start_col = col_idx
        end_col = col_idx + len(periodos) - 1
        if start_col <= end_col:
            worksheet.merge_range(row_idx, start_col, row_idx, end_col, banco, header_fmt)
        col_idx = end_col + 1
    row_idx += 1

    worksheet.write(row_idx, 0, "", subheader_fmt)
    col_idx = 1
    for _ in bancos:
        for periodo in periodos:
            worksheet.write(row_idx, col_idx, periodo_para_exibicao(periodo), subheader_fmt)
            col_idx += 1
    row_idx += 1

    nota = "* Carteira de Crédito: 2000–2024 = Crédito Bruta + Arrendamento Bruta + Outros Créditos Líquidos de Provisão (base líquida, sem detalhamento — comparação imprecisa). 2025+ = VCB (e1+f1+g1+h1), onde e = Crédito, f = Arrendamento, g = Outras Ops., h = Transações de Pgto. | Core Funding*: até 2024 = Captações (e); 2025+ = Captações (e) + Dívida Subordinada (h). Captações (e) = (a) + (b) + (c) + (d)."
    worksheet.merge_range(row_idx, 0, row_idx, n_cols - 1, nota, workbook.add_format({"font_size": 9, "font_color": "#666666"}))
    row_idx += 1

    zebra_idx = 0
    for section in PEERS_TABELA_LAYOUT:
        worksheet.merge_range(row_idx, 0, row_idx, n_cols - 1, section["section"], section_fmt)
        row_idx += 1
        for row in section["rows"]:
            is_even = zebra_idx % 2 == 0
            label_fmt = row_even_label if is_even else row_odd_label
            base_fmt = row_even if is_even else row_odd
            base_fmt_up = row_even_up if is_even else row_odd_up
            base_fmt_down = row_even_down if is_even else row_odd_down

            worksheet.write(row_idx, 0, row["label"], label_fmt)
            col_idx = 1
            for banco in bancos:
                for periodo in periodos:
                    chave = (row["label"], banco, periodo)
                    coluna = colunas_usadas.get(row["label"])
                    valor = valores.get(chave)
                    valor_fmt = _formatar_valor_peers(valor, row["format_key"], coluna_origem=coluna)
                    delta_flag = delta_flags.get(chave)
                    cell_fmt = base_fmt
                    if delta_flag == "up":
                        valor_fmt = f"{valor_fmt} ▲"
                        cell_fmt = base_fmt_up
                    elif delta_flag == "down":
                        valor_fmt = f"{valor_fmt} ▼"
                        cell_fmt = base_fmt_down
                    worksheet.write(row_idx, col_idx, valor_fmt, cell_fmt)
                    col_idx += 1
            row_idx += 1
            zebra_idx += 1

    # congelar cabeçalho e primeira coluna
    worksheet.freeze_panes(4, 1)

    workbook.close()
    output.seek(0)
    return output


def _gerar_excel_peers_dados_puros(
    bancos: list,
    periodos: list,
    valores: dict,
    colunas_usadas: dict,
    delta_flags: dict,
) -> BytesIO:
    """Exporta tabela Peers em paridade visual (mesma string formatada exibida no UI)."""
    output = BytesIO()
    workbook = xlsxwriter.Workbook(output, {"in_memory": True})
    worksheet = workbook.add_worksheet("dados_puros")

    n_cols = 1 + len(bancos) * len(periodos)
    border = {"border": 1, "border_color": "#dddddd"}
    header_fmt = workbook.add_format(
        {"bold": True, "align": "center", "valign": "vcenter", "bg_color": "#111111", "font_color": "white", "font_size": 11, **border}
    )
    subheader_fmt = workbook.add_format(
        {"bold": True, "align": "center", "valign": "vcenter", "bg_color": "#6E6E6E", "font_color": "white", "font_size": 10, **border}
    )
    section_fmt = workbook.add_format(
        {"bold": True, "align": "left", "valign": "vcenter", "bg_color": "#ff5a00", "font_color": "white", "font_size": 10, **border}
    )
    label_fmt = workbook.add_format({"align": "left", "valign": "vcenter", **border})
    num_fmt = workbook.add_format({"align": "right", "valign": "vcenter", "num_format": "#.##0", **border})
    empty_fmt = workbook.add_format({"align": "right", "valign": "vcenter", **border})

    worksheet.set_column(0, 0, 38)
    worksheet.set_column(1, max(1, n_cols - 1), 18)

    # Cabeçalho: bancos
    row_idx = 0
    worksheet.write(row_idx, 0, "Dados Puros", header_fmt)
    col_idx = 1
    for banco in bancos:
        start_col = col_idx
        end_col = col_idx + len(periodos) - 1
        if start_col <= end_col:
            worksheet.merge_range(row_idx, start_col, row_idx, end_col, banco, header_fmt)
        col_idx = end_col + 1
    row_idx += 1

    # Sub-cabeçalho: períodos
    worksheet.write(row_idx, 0, "", subheader_fmt)
    col_idx = 1
    for _ in bancos:
        for periodo in periodos:
            worksheet.write(row_idx, col_idx, periodo_para_exibicao(periodo), subheader_fmt)
            col_idx += 1
    row_idx += 1

    # Dados por seção/indicador
    for section in PEERS_TABELA_LAYOUT:
        worksheet.merge_range(row_idx, 0, row_idx, n_cols - 1, section["section"], section_fmt)
        row_idx += 1
        for row in section["rows"]:
            worksheet.write(row_idx, 0, row["label"], label_fmt)
            col_idx = 1
            for banco in bancos:
                for periodo in periodos:
                    chave = (row["label"], banco, periodo)
                    valor = valores.get(chave)
                    coluna = colunas_usadas.get(row["label"])
                    valor_fmt = _formatar_valor_peers(valor, row["format_key"], coluna_origem=coluna)
                    delta_flag = delta_flags.get(chave)
                    if delta_flag == "up":
                        valor_fmt = f"{valor_fmt} ▲"
                    elif delta_flag == "down":
                        valor_fmt = f"{valor_fmt} ▼"
                    worksheet.write(row_idx, col_idx, valor_fmt, empty_fmt)
                    col_idx += 1
            row_idx += 1

    # congelar cabeçalho e primeira coluna
    worksheet.freeze_panes(2, 1)

    nota_ws = workbook.add_worksheet("nota")
    nota_ws.write(0, 0, "* Carteira de Crédito: 2000–2024 = Crédito Bruta + Arrendamento Bruta + Outros Créditos Líquidos de Provisão (base líquida, sem detalhamento — comparação imprecisa).")
    nota_ws.write(1, 0, "2025+ = Valor Contábil Bruto (e1+f1+g1+h1), onde: e = Operações de Crédito; f = Arrendamento; g = Outras Ops.; h = Transações de Pagamentos.")
    nota_ws.write(2, 0, "Core Funding*: até 2024 = Captações (e); 2025+ = Captações (e) + Dívida Subordinada (h) no Relatório de Passivo (Rel. 3). Captações (e) = (a) + (b) + (c) + (d).")

    workbook.close()
    output.seek(0)
    return output


def _gerar_excel_evolucao_tabela_visual(
    df_show: pd.DataFrame,
    periodos_cols: list[str],
    instituicao: str,
    periodo_inicio: str,
    periodo_final: str,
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
        "bg_color": "#111111",
        "font_color": "white",
        **border,
    })
    header_period_fmt = workbook.add_format({
        "bold": True,
        "align": "center",
        "valign": "vcenter",
        "bg_color": "#6E6E6E",
        "font_color": "white",
        **border,
    })
    row_even_label = workbook.add_format({"align": "left", "valign": "vcenter", "bg_color": "#f8f9fa", **border})
    row_odd_label = workbook.add_format({"align": "left", "valign": "vcenter", "bg_color": "#ffffff", **border})
    row_even_val = workbook.add_format({"align": "right", "valign": "vcenter", "bg_color": "#f8f9fa", **border})
    row_odd_val = workbook.add_format({"align": "right", "valign": "vcenter", "bg_color": "#ffffff", **border})

    worksheet.set_column(0, 0, 40)
    worksheet.set_column(1, max(1, n_cols - 1), 16)

    row_idx = 0
    titulo = f"Evolução - {instituicao} | {periodo_para_exibicao(periodo_inicio)} a {periodo_para_exibicao(periodo_final)}"
    worksheet.merge_range(row_idx, 0, row_idx, n_cols - 1, titulo, title_fmt)
    row_idx += 1

    nota = "* Carteira de Crédito: 2000–2024 = Crédito Bruta + Arrendamento Bruta + Outros Créditos Líquidos de Provisão. 2025+ = VCB (e1+f1+g1+h1). Core Funding*: até 2024 = Captações (e); 2025+ = Captações (e) + Dívida Subordinada (h). Captações (e) = (a) + (b) + (c) + (d)."
    worksheet.merge_range(row_idx, 0, row_idx, n_cols - 1, nota, workbook.add_format({"font_size": 9, "font_color": "#666666"}))
    row_idx += 1

    worksheet.write(row_idx, 0, "Métrica", header_first_fmt)
    col_idx = 1
    for periodo in periodos_cols:
        worksheet.write(row_idx, col_idx, periodo, header_period_fmt)
        col_idx += 1
    row_idx += 1

    for i, (_, row) in enumerate(df_show.iterrows()):
        is_even = i % 2 == 0
        fmt_label = row_even_label if is_even else row_odd_label
        fmt_val = row_even_val if is_even else row_odd_val
        worksheet.write(row_idx, 0, str(row.get("Métrica", "")), fmt_label)
        col_idx = 1
        for periodo in periodos_cols:
            worksheet.write(row_idx, col_idx, str(row.get(periodo, "-")), fmt_val)
            col_idx += 1
        row_idx += 1

    worksheet.freeze_panes(2, 1)
    workbook.close()
    output.seek(0)
    return output


def _gerar_png_tabela_evolucao(df_show: pd.DataFrame, periodos_cols: list[str]) -> Optional[bytes]:
    """Renderiza a tabela de evolução (visual) como PNG."""
    if df_show is None or df_show.empty:
        return None

    df_disp = df_show.copy()
    cols = ["Métrica"] + periodos_cols
    df_disp = df_disp[cols]

    n_rows, n_cols = df_disp.shape
    fig_width = min(18, max(8, n_cols * 1.6))
    fig_height = min(10, max(3, n_rows * 0.5))
    fig, ax = plt.subplots(figsize=(fig_width, fig_height))
    ax.axis("off")

    table = ax.table(
        cellText=df_disp.values,
        colLabels=df_disp.columns,
        cellLoc="right",
        colLoc="center",
        loc="center",
    )
    table.auto_set_font_size(False)
    table.set_fontsize(10)
    table.scale(1, 1.3)

    for (row, col), cell in table.get_celld().items():
        if row == 0:
            cell.set_facecolor("#6E6E6E")
            cell.set_text_props(color="white", weight="bold")
        else:
            if col == 0:
                cell.set_text_props(ha="left")
            if row % 2 == 0:
                cell.set_facecolor("#f8f9fa")

    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf.getvalue()


def _gerar_pptx_evolucao(
    instituicao: str,
    periodo_inicio: str,
    periodo_final: str,
    tabela_png: Optional[bytes],
    grafico_png: Optional[bytes],
) -> Optional[bytes]:
    """Gera PPTX com tabela (PNG) e gráfico (PNG)."""
    if tabela_png is None and grafico_png is None:
        return None

    prs = Presentation()

    def _add_slide_with_image(title: str, img_bytes: bytes):
        slide = prs.slides.add_slide(prs.slide_layouts[5])  # Title Only
        title_box = slide.shapes.title
        if title_box:
            title_box.text = title
        img_stream = io.BytesIO(img_bytes)
        slide.shapes.add_picture(img_stream, Inches(0.7), Inches(1.3), width=Inches(12.0))

    title_base = f"Evolução - {instituicao} | {periodo_para_exibicao(periodo_inicio)} a {periodo_para_exibicao(periodo_final)}"
    if tabela_png is not None:
        _add_slide_with_image(f"{title_base} (Tabela)", tabela_png)
    if grafico_png is not None:
        _add_slide_with_image(f"{title_base} (Gráfico)", grafico_png)

    out = io.BytesIO()
    prs.save(out)
    out.seek(0)
    return out.getvalue()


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


def _preparar_df_capital_base() -> pd.DataFrame:
    if 'dados_capital' not in st.session_state or not st.session_state['dados_capital']:
        return pd.DataFrame()
    df_capital = pd.concat(st.session_state['dados_capital'].values(), ignore_index=True)
    df_capital = normalizar_colunas_capital(df_capital)
    dict_aliases = st.session_state.get('dict_aliases', {})
    df_aliases = st.session_state.get('df_aliases', None)
    dados_periodos = st.session_state.get('dados_periodos', None)
    df_capital = resolver_nomes_instituicoes_capital(df_capital, dict_aliases, df_aliases, dados_periodos)
    return df_capital


def _calcular_basileia_periodo(
    df_capital: pd.DataFrame,
    periodo: str,
    colunas_encontradas: dict,
) -> Tuple[pd.DataFrame, dict]:
    df_periodo_cap = df_capital[df_capital['Período'] == periodo].copy()
    info = {"usou_precalc": False, "mensagem": None}

    pode_calcular_composicao = all(
        col in colunas_encontradas
        for col in ['Capital Principal', 'Capital Complementar', 'Capital Nível II', 'RWA Total']
    )

    if pode_calcular_composicao:
        col_capital_principal = colunas_encontradas['Capital Principal']
        col_capital_complementar = colunas_encontradas['Capital Complementar']
        col_capital_nivel2 = colunas_encontradas['Capital Nível II']
        col_rwa_total = colunas_encontradas['RWA Total']

        df_periodo_cap['RWA_valido'] = (
            df_periodo_cap[col_rwa_total].notna() &
            (df_periodo_cap[col_rwa_total] != 0)
        )

        df_periodo_cap['CET1 (%)'] = np.where(
            df_periodo_cap['RWA_valido'],
            (df_periodo_cap[col_capital_principal] / df_periodo_cap[col_rwa_total]) * 100,
            np.nan
        )
        df_periodo_cap['AT1 (%)'] = np.where(
            df_periodo_cap['RWA_valido'],
            (df_periodo_cap[col_capital_complementar] / df_periodo_cap[col_rwa_total]) * 100,
            np.nan
        )
        df_periodo_cap['T2 (%)'] = np.where(
            df_periodo_cap['RWA_valido'],
            (df_periodo_cap[col_capital_nivel2] / df_periodo_cap[col_rwa_total]) * 100,
            np.nan
        )

        df_periodo_cap['Índice de Basileia Total (%)'] = (
            df_periodo_cap['CET1 (%)'] +
            df_periodo_cap['AT1 (%)'] +
            df_periodo_cap['T2 (%)']
        )
    else:
        df_periodo_cap['Índice de Basileia Total (%)'] = np.nan
        df_periodo_cap['CET1 (%)'] = np.nan
        df_periodo_cap['AT1 (%)'] = np.nan
        df_periodo_cap['T2 (%)'] = np.nan
        df_periodo_cap['RWA_valido'] = False

    if 'Índice de Basileia Capital' in colunas_encontradas:
        col_indice_basileia = colunas_encontradas['Índice de Basileia Capital']
        valores_ib = pd.to_numeric(df_periodo_cap[col_indice_basileia], errors="coerce")
        mask_preencher = df_periodo_cap['Índice de Basileia Total (%)'].isna() & valores_ib.notna()
        if mask_preencher.any():
            valores_fill = valores_ib[mask_preencher].copy()
            mask_decimal = valores_fill.abs() <= 1
            valores_fill.loc[mask_decimal] = valores_fill.loc[mask_decimal] * 100
            df_periodo_cap.loc[mask_preencher, 'Índice de Basileia Total (%)'] = valores_fill
            df_periodo_cap.loc[mask_preencher, 'RWA_valido'] = True
            info["usou_precalc"] = True
        return df_periodo_cap, info

    info["mensagem"] = "Não foi possível calcular o Índice de Basileia. Verifique se o cache possui as colunas necessárias."
    return pd.DataFrame(), info

def adicionar_indice_cet1(df_base: pd.DataFrame) -> pd.DataFrame:
    if df_base.empty or "Índice de CET1" in df_base.columns:
        return df_base
    if "CET1 (%)" in df_base.columns:
        df_base = df_base.copy()
        df_base["Índice de CET1"] = df_base["CET1 (%)"] / 100
        return df_base
    if "Capital Principal" not in df_base.columns or "RWA Total" not in df_base.columns:
        return df_base
    df_base = df_base.copy()
    df_base["Índice de CET1"] = (
        df_base["Capital Principal"] / df_base["RWA Total"].replace(0, np.nan)
    )
    return df_base


@st.cache_data(ttl=3600, show_spinner=False)
def _construir_indices_capital_unificados(capital_token: str, alias_sig: tuple) -> pd.DataFrame:
    """Fonte única de índices de capital (CET1, T1 e Basileia Total) para Evolução e Rankings."""
    _ = (capital_token, alias_sig)
    df_capital = _preparar_df_capital_base()
    if df_capital is None or df_capital.empty:
        return pd.DataFrame(columns=[
            "Período",
            "Instituição",
            "Índice de Capital Principal (CET1)",
            "Índice de Capital T1 (%)",
            "Índice de Basileia Total (%)",
        ])

    colunas_encontradas, _, _, _ = _mapear_colunas_capital(df_capital)
    col_capital_principal = colunas_encontradas.get("Capital Principal")
    col_capital_complementar = colunas_encontradas.get("Capital Complementar")
    col_capital_n2 = colunas_encontradas.get("Capital Nível II")
    col_rwa = colunas_encontradas.get("RWA Total")
    col_basileia_precalc = colunas_encontradas.get("Índice de Basileia Capital")

    if not all([col_capital_principal, col_capital_complementar, col_capital_n2, col_rwa]):
        return pd.DataFrame(columns=[
            "Período",
            "Instituição",
            "Índice de Capital Principal (CET1)",
            "Índice de Capital T1 (%)",
            "Índice de Basileia Total (%)",
        ])

    principal = pd.to_numeric(df_capital[col_capital_principal], errors="coerce")
    complementar = pd.to_numeric(df_capital[col_capital_complementar], errors="coerce")
    capital_n2 = pd.to_numeric(df_capital[col_capital_n2], errors="coerce")
    rwa = pd.to_numeric(df_capital[col_rwa], errors="coerce").replace(0, np.nan)

    df_idx = df_capital[["Período", "Instituição"]].copy()
    df_idx["Índice de Capital Principal (CET1)"] = principal / rwa
    df_idx["Índice de Capital T1 (%)"] = (principal + complementar) / rwa
    df_idx["Índice de Basileia Total (%)"] = (principal + complementar + capital_n2) / rwa

    if col_basileia_precalc and col_basileia_precalc in df_capital.columns:
        bas_pre = _normalizar_indice_para_decimal(pd.to_numeric(df_capital[col_basileia_precalc], errors="coerce"))
        df_idx["Índice de Basileia Total (%)"] = df_idx["Índice de Basileia Total (%)"].combine_first(bas_pre)

    df_idx = (
        df_idx.sort_values(["Período", "Instituição"])
        .groupby(["Período", "Instituição"], as_index=False)
        .agg({
            "Índice de Capital Principal (CET1)": "last",
            "Índice de Capital T1 (%)": "last",
            "Índice de Basileia Total (%)": "last",
        })
    )
    return df_idx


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


def construir_cet1_capital(
    dados_capital: dict,
    dict_aliases: Optional[dict] = None,
    df_aliases: Optional[pd.DataFrame] = None,
    dados_periodos: Optional[dict] = None,
) -> pd.DataFrame:
    if not dados_capital:
        return pd.DataFrame()
    registros = []
    for periodo, df_capital in dados_capital.items():
        if df_capital is None or df_capital.empty:
            continue
        df_capital = normalizar_colunas_capital(df_capital)
        if dict_aliases:
            df_capital = resolver_nomes_instituicoes_capital(
                df_capital, dict_aliases, df_aliases, dados_periodos
            )
        if "Instituição" not in df_capital.columns:
            continue
        if "CET1 (%)" in df_capital.columns:
            df_temp = df_capital[["Instituição", "CET1 (%)"]].copy()
            df_temp["Índice de CET1"] = df_temp["CET1 (%)"] / 100
        elif "Capital Principal" in df_capital.columns and "RWA Total" in df_capital.columns:
            df_temp = df_capital[["Instituição", "Capital Principal", "RWA Total"]].copy()
            df_temp["Índice de CET1"] = (
                df_temp["Capital Principal"] / df_temp["RWA Total"].replace(0, np.nan)
            )
        else:
            continue
        df_temp["Período"] = normalizar_periodo_chave(periodo)
        registros.append(df_temp[["Período", "Instituição", "Índice de CET1"]])
    if not registros:
        return pd.DataFrame()
    return pd.concat(registros, ignore_index=True)


def obter_cet1_periodo(
    periodo: str,
    dados_capital: dict,
    dict_aliases: dict,
    df_aliases: Optional[pd.DataFrame] = None,
    dados_periodos: Optional[dict] = None,
) -> pd.DataFrame:
    if not dados_capital:
        return pd.DataFrame()
    chave_periodo = None
    for chave in dados_capital.keys():
        if _periodos_equivalentes(chave, periodo):
            chave_periodo = chave
            break
    if chave_periodo is None:
        return pd.DataFrame()

    df_capital = dados_capital.get(chave_periodo)
    if df_capital is None or df_capital.empty:
        return pd.DataFrame()

    df_capital = normalizar_colunas_capital(df_capital)
    df_capital = resolver_nomes_instituicoes_capital(
        df_capital, dict_aliases, df_aliases, dados_periodos
    )

    colunas_saida = ["Instituição"]
    if "CodInst" in df_capital.columns:
        colunas_saida.append("CodInst")

    if "CET1 (%)" in df_capital.columns:
        df_temp = df_capital[colunas_saida + ["CET1 (%)"]].copy()
        df_temp["Índice de CET1"] = df_temp["CET1 (%)"] / 100
    elif "Capital Principal" in df_capital.columns and "RWA Total" in df_capital.columns:
        df_temp = df_capital[colunas_saida + ["Capital Principal", "RWA Total"]].copy()
        df_temp["Índice de CET1"] = (
            df_temp["Capital Principal"] / df_temp["RWA Total"].replace(0, np.nan)
        )
    else:
        return pd.DataFrame()

    return df_temp[colunas_saida + ["Índice de CET1"]]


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


@st.cache_data(show_spinner=False)
def _plotly_fig_to_png_bytes(fig, width: int = 1600, height: int = 900, scale: int = 2) -> Optional[bytes]:
    """Converte figura Plotly para PNG (retorna None se dependência indisponível)."""
    if fig is None:
        return None
    try:
        import plotly.io as pio
        return pio.to_image(fig, format="png", width=width, height=height, scale=scale)
    except Exception:
        return None


def _get_dados_concatenados(periodos_hash: str, dados_keys: tuple) -> pd.DataFrame:
    """Concatena todos os DataFrames de períodos uma única vez.

    Evita pd.concat() repetido em cada página/rerun.
    Usa hash dos períodos para invalidar cache quando dados mudam.
    """
    _perf_start("concat_dados")
    if 'dados_periodos' not in st.session_state:
        print(_perf_log("concat_dados"))
        return pd.DataFrame()

    cache_hash_key = '_dados_concatenados_hash'
    cache_df_key = '_dados_concatenados_df'

    if (
        cache_hash_key in st.session_state
        and cache_df_key in st.session_state
        and st.session_state[cache_hash_key] == periodos_hash
    ):
        print(_perf_log("concat_dados"))
        return st.session_state[cache_df_key]

    df = pd.concat(st.session_state['dados_periodos'].values(), ignore_index=True)
    st.session_state[cache_hash_key] = periodos_hash
    st.session_state[cache_df_key] = df
    print(_perf_log("concat_dados"))
    return df


def get_dados_concatenados() -> pd.DataFrame:
    """Retorna DataFrame concatenado de todos os períodos (com cache)."""
    if 'dados_periodos' not in st.session_state or not st.session_state['dados_periodos']:
        return pd.DataFrame()

    # Hash baseado nas chaves dos períodos E nas colunas para invalidação de cache
    # Isso garante que o cache seja invalidado quando métricas derivadas são recalculadas
    # ou quando dados de capital são mesclados
    periodos_keys = tuple(sorted(st.session_state['dados_periodos'].keys()))

    # Incluir colunas do primeiro DataFrame no hash para detectar mudanças
    primeiro_periodo = next(iter(st.session_state['dados_periodos'].values()))
    colunas_hash = tuple(sorted(primeiro_periodo.columns.tolist()))

    # Flag de mesclagem de capital também invalida o cache
    capital_mesclado = st.session_state.get('_dados_capital_mesclados', False)

    periodos_hash = str(hash((periodos_keys, colunas_hash, capital_mesclado)))

    return _get_dados_concatenados(periodos_hash, periodos_keys)


@st.cache_data(show_spinner=False)
def _get_crie_metrica_context(periodos_hash: str, periodos_keys: tuple):
    """Pré-processa metadados leves da aba Crie sua métrica sem concatenar tudo."""
    dados_periodos = st.session_state.get('dados_periodos', {})
    if not dados_periodos:
        return {
            'colunas_numericas': [],
            'periodos_disponiveis': [],
            'periodos_dropdown': [],
            'bancos_todos': [],
        }

    colunas_numericas = set()
    bancos_todos = set()

    for periodo in periodos_keys:
        df_periodo = dados_periodos.get(periodo)
        if df_periodo is None or df_periodo.empty:
            continue

        if 'Instituição' in df_periodo.columns:
            bancos_todos.update(df_periodo['Instituição'].dropna().unique().tolist())

        for col in df_periodo.columns:
            if col in ['Instituição', 'Período']:
                continue
            if pd.api.types.is_numeric_dtype(df_periodo[col]):
                colunas_numericas.add(col)

    periodos_disponiveis = ordenar_periodos(list(periodos_keys))
    periodos_dropdown = ordenar_periodos(list(periodos_keys), reverso=True)

    colunas_numericas_list = _ajustar_colunas_core_funding(sorted(colunas_numericas))
    return {
        'colunas_numericas': colunas_numericas_list,
        'periodos_disponiveis': periodos_disponiveis,
        'periodos_dropdown': periodos_dropdown,
        'bancos_todos': sorted(bancos_todos),
    }


def get_df_periodo_brincar(periodo: str) -> pd.DataFrame:
    """Obtém DataFrame de um período específico sem concatenar todos os períodos."""
    dados_periodos = st.session_state.get('dados_periodos', {})
    df_periodo = dados_periodos.get(periodo)
    if df_periodo is None:
        return pd.DataFrame()
    return df_periodo




@st.cache_data(ttl=900, show_spinner=False)
def _get_analise_base_df(principal_token: str, alias_sig: tuple, capital_mesclado: bool) -> pd.DataFrame:
    """Base unificada para abas analíticas com dependências explícitas para cache."""
    _ = (principal_token, capital_mesclado)
    dados_periodos = _carregar_dados_periodos_preparados(principal_token, alias_sig)
    if not dados_periodos:
        return pd.DataFrame()

    df = pd.concat(dados_periodos.values(), ignore_index=True)
    if df is None or df.empty:
        return pd.DataFrame()

    df = _normalizar_lucro_liquido(df.copy())
    df = _recalcular_roe_anualizado_df(df)
    df = _recalcular_roe_trimestral_df(df)
    return df


def get_analise_base_df() -> pd.DataFrame:
    """Retorna base memoizada para Peers e Scatter."""
    principal_token = _cache_version_token("principal")
    alias_sig = _alias_signature()
    capital_mesclado = bool(st.session_state.get('_dados_capital_mesclados', False))
    return _get_analise_base_df(principal_token, alias_sig, capital_mesclado)


def _get_cache_data_mtime(cache_obj) -> Optional[float]:
    if cache_obj is None:
        return None
    if cache_obj.arquivo_dados.exists():
        return cache_obj.arquivo_dados.stat().st_mtime
    if cache_obj.arquivo_dados_pickle.exists():
        return cache_obj.arquivo_dados_pickle.stat().st_mtime
    return None


def _load_cache_metadata(cache_obj) -> dict:
    if cache_obj is None or not cache_obj.arquivo_metadata.exists():
        return {}
    try:
        return json.loads(cache_obj.arquivo_metadata.read_text())
    except Exception:
        return {}


def ensure_derived_metrics_cache(
    derived_cache_name: str = "derived_metrics",
    dre_cache_name: str = "dre",
    principal_cache_name: str = "principal",
) -> Tuple[Optional[object], Optional[str], dict]:
    manager = get_cache_manager()
    cache_derivado = manager.get_cache(derived_cache_name) if manager else None
    if cache_derivado is None:
        return None, "cache de métricas derivadas não configurado", {}

    mtime_derivado = _get_cache_data_mtime(cache_derivado)
    dre_cache = manager.get_cache(dre_cache_name)
    principal_cache = manager.get_cache(principal_cache_name)
    mtime_dre = _get_cache_data_mtime(dre_cache)
    mtime_principal = _get_cache_data_mtime(principal_cache)

    precisa_recalcular = True
    if mtime_derivado is not None:
        referencia = max([t for t in [mtime_dre, mtime_principal] if t is not None], default=None)
        if referencia is None or mtime_derivado >= referencia:
            precisa_recalcular = False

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
    df_derived, stats = build_derived_metrics(resultado_dre.dados, resultado_principal.dados)
    elapsed = _perf_end("derived_metrics_build")

    info_extra = {
        "denominador_zero_ou_nan": stats.denominador_zero_ou_nan,
        "period_type": stats.period_type,
        "periodos_detectados": stats.periodos_detectados,
        "tempo_execucao_s": round(elapsed, 3),
    }
    cache_derivado.salvar_local(df_derived, fonte="derivado", info_extra=info_extra)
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


def carregar_metricas_derivadas_individual_slice(periodos=None, instituicoes=None, metricas=None) -> pd.DataFrame:
    cache_derivado, erro, _ = ensure_derived_metrics_cache(
        derived_cache_name="derived_metrics_individual",
        dre_cache_name="dre_individual",
        principal_cache_name="principal_individual",
    )
    if cache_derivado is None or erro:
        st.session_state["derived_metrics_individual_last_error"] = erro or "cache derivado individual indisponível"
        return pd.DataFrame()
    st.session_state.pop("derived_metrics_individual_last_error", None)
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


@st.cache_data(ttl=900, show_spinner=False)
def get_scatter_periodo_df(periodo: str, principal_token: str, derived_token: str, alias_sig: tuple, capital_mesclado: bool):
    """Carrega dataframe de um período do Scatter já com métricas derivadas anexadas.

    Diagnóstico definitivo de Basileia no Scatter:
    - garante a coluna canônica ``Índice de Basileia``;
    - normaliza para base decimal (0-1);
    - corrige casos residuais de dupla divisão por 100.

    Isso evita o erro recorrente de exibir 0.15% quando o correto é 15.00%.
    """
    _ = derived_token
    df_base = _get_analise_base_df(principal_token, alias_sig, capital_mesclado)
    if df_base is None or df_base.empty or 'Período' not in df_base.columns:
        return pd.DataFrame(), {"tempo_s": 0.0, "linhas": 0, "mem_mb": 0.0}

    df_periodo = df_base[df_base['Período'] == periodo].copy()
    df_periodo = _garantir_indice_basileia_coluna(df_periodo)
    df_periodo = _ajustar_basileia_para_scatter(df_periodo)
    df_periodo, diag = anexar_metricas_derivadas_periodo(df_periodo, periodo)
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


ITAU_BBA_COLOR_SEQUENCE = [
    "#111111",  # preto
    "#ff5a00",  # laranja
    "#6E6E6E",  # cinza
    "#3F3F3F",  # grafite suave
    "#C9864A",  # laranja queimado discreto
    "#9B9B9B",  # cinza claro
    "#595959",  # chumbo intermediário
    "#E2A06C",  # laranja claro discreto
]


def _mapear_cores_itau_bba(chaves: list[str]) -> dict[str, str]:
    """Mapeia uma lista ordenada de chaves para a paleta Itaú BBA."""
    chaves_validas = [str(chave) for chave in chaves if chave is not None]
    if not chaves_validas:
        return {}
    return {
        chave: ITAU_BBA_COLOR_SEQUENCE[idx % len(ITAU_BBA_COLOR_SEQUENCE)]
        for idx, chave in enumerate(chaves_validas)
    }

def criar_mini_grafico(df_banco, variavel, titulo, tipo='linha'):
    df_sorted = df_banco.copy()
    if 'ano' not in df_sorted.columns:
        df_sorted['ano'] = df_sorted['Período'].str.split('/').str[1].astype(int)
        df_sorted['trimestre'] = df_sorted['Período'].str.split('/').str[0].astype(int)
    df_sorted = df_sorted.sort_values(['ano', 'trimestre'])

    instituicao = df_sorted['Instituição'].iloc[0]
    cor_banco = obter_cor_banco(instituicao)
    if not cor_banco:
        cor_banco = '#1f77b4'

    if variavel in VARS_PERCENTUAL:
        hover_values = df_sorted[variavel] * 100
        tickformat = '.2f'
        suffix = '%'
    elif variavel in VARS_MOEDAS:
        hover_values = df_sorted[variavel] / 1e6
        tickformat = ',.0f'
        suffix = 'M'
    elif variavel in VARS_CONTAGEM:
        hover_values = df_sorted[variavel]
        tickformat = ',.0f'
        suffix = ''
    else:
        hover_values = df_sorted[variavel]
        tickformat = '.2f'
        suffix = ''

    fig = go.Figure()

    if tipo == 'barra':
        fig.add_trace(go.Bar(
            x=df_sorted['Período'],
            y=hover_values,
            marker=dict(color=cor_banco, opacity=0.8),
            hovertemplate='%{x}<br>%{y:' + tickformat + '}' + suffix + '<extra></extra>'
        ))
    else:
        fig.add_trace(go.Scatter(
            x=df_sorted['Período'],
            y=hover_values,
            mode='lines',
            line=dict(color=cor_banco, width=2),
            fill='tozeroy',
            fillcolor=f'rgba({int(cor_banco[1:3], 16)}, {int(cor_banco[3:5], 16)}, {int(cor_banco[5:7], 16)}, 0.2)',
            hovertemplate='%{x}<br>%{y:' + tickformat + '}' + suffix + '<extra></extra>'
        ))

    fig.update_layout(
        title=dict(text=titulo, font=dict(size=12, color='#333', family='IBM Plex Sans')),
        height=180,
        margin=dict(l=10, r=10, t=35, b=30),
        plot_bgcolor='#f8f9fa',
        paper_bgcolor='white',
        xaxis=dict(showgrid=False, showticklabels=False),
        yaxis=dict(showgrid=True, gridcolor='#e0e0e0', tickformat=tickformat, ticksuffix=suffix),
        hovermode='x',
        font=dict(family='IBM Plex Sans')
    )

    return fig

# === INICIALIZAÇÃO COM CACHE E PERFORMANCE LOGS ===
_perf_start("init_total")

if 'df_aliases' not in st.session_state:
    _perf_start("init_aliases")
    alias_file_token = _aliases_file_token()
    df_aliases = carregar_aliases(alias_file_token)
    if df_aliases is not None:
        df_aliases = aplicar_alias_overrides(df_aliases)
        st.session_state['df_aliases'] = df_aliases
        st.session_state['dict_aliases'] = dict(zip(df_aliases['Instituição'], df_aliases['Alias Banco']))
        # Usar funções cacheadas com dados preparados
        alias_hash, alias_data = _preparar_aliases_para_cache(df_aliases)
        dict_aliases_norm = construir_dict_aliases_normalizado(alias_hash, alias_data)
        st.session_state['dict_aliases_norm'] = dict_aliases_norm
        # Usa lookup robusto como dicionário principal para cobrir variações de nome entre bases.
        st.session_state['dict_aliases'] = dict_aliases_norm
        cores_hash, cores_data = _preparar_cores_para_cache(df_aliases)
        st.session_state['dict_cores_personalizadas'] = carregar_cores_aliases_local(cores_hash, cores_data)
        st.session_state['colunas_classificacao'] = [c for c in df_aliases.columns if c not in ['Instituição','Alias Banco','Cor','Código Cor']]
    print(_perf_log("init_aliases"))

def _cache_version_token(tipo_cache: str) -> str:
    """Token estável para invalidar caches processados quando arquivo base muda."""
    cache_manager = get_cache_manager()
    cache_obj = cache_manager.get_cache(tipo_cache) if cache_manager else None
    if cache_obj is None:
        return f"{tipo_cache}:missing"

    arquivo = None
    if cache_obj.arquivo_dados.exists():
        arquivo = cache_obj.arquivo_dados
    elif cache_obj.arquivo_dados_pickle.exists():
        arquivo = cache_obj.arquivo_dados_pickle

    if arquivo is None:
        return f"{tipo_cache}:empty"

    stat = arquivo.stat()
    return f"{tipo_cache}:{int(stat.st_mtime)}:{stat.st_size}"


def _alias_signature() -> tuple:
    dict_aliases = st.session_state.get('dict_aliases', {}) or {}
    return tuple(sorted((str(k), str(v)) for k, v in dict_aliases.items()))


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

@st.cache_data(ttl=3600, show_spinner=False)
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

    if alias_sig:
        dict_aliases = dict(alias_sig)
        dados_cache = aplicar_aliases_em_periodos(
            dados_cache,
            dict_aliases,
            mapa_codigos=None,
        )
    return dados_cache


@st.cache_data(ttl=3600, show_spinner=False)
def _carregar_dados_capital_preparados(cache_token: str, alias_sig: tuple):
    """Carrega e prepara cache de capital com memoização entre sessões."""
    cache_manager = get_cache_manager()
    cache_capital = cache_manager.get_cache("capital") if cache_manager else None
    dados_capital = cache_capital.carregar_formato_antigo() if cache_capital else None
    if not dados_capital:
        return None

    if alias_sig:
        dict_aliases = dict(alias_sig)
        dados_capital = aplicar_aliases_em_periodos(
            dados_capital,
            dict_aliases,
            mapa_codigos=None,
        )
    return dados_capital


def carregar_dados_periodos():
    if 'dados_periodos' in st.session_state and st.session_state['dados_periodos']:
        return
    _perf_start("init_dados_periodos")

    cache_token = _cache_version_token("principal")
    alias_sig = _alias_signature()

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




@st.cache_data(ttl=3600, show_spinner=False)
def _get_rankings_base_df(
    principal_token: str,
    capital_token: str,
    capital_mesclado: bool,
    alias_sig: tuple,
) -> pd.DataFrame:
    """Pré-processa DataFrame base de Rankings uma única vez por versão de cache.

    Evita recomputar, a cada interação do multiselect, etapas pesadas como:
    - normalização de lucro líquido no dataframe completo
    - enriquecimento CET1/merge de capital
    """
    _ = (principal_token, capital_token, capital_mesclado, alias_sig)
    df = get_dados_concatenados()
    if df is None or df.empty:
        return pd.DataFrame()

    df = _normalizar_lucro_liquido(df.copy())
    df = _recalcular_roe_anualizado_df(df)
    df = _recalcular_roe_trimestral_df(df)
    df_capital_idx = _construir_indices_capital_unificados(capital_token, alias_sig)
    if not df_capital_idx.empty:
        left_df = df.set_index(["Período", "Instituição"])
        right_df = df_capital_idx.set_index(["Período", "Instituição"])
        df = left_df.join(right_df, how="left", rsuffix="_capital_idx").reset_index()

    return _normalizar_indicadores_rankings(df)


def _normalizar_indicadores_rankings(df: pd.DataFrame) -> pd.DataFrame:
    """Padroniza colunas-chave dos Rankings com a mesma semântica da aba Peers."""
    if df is None or df.empty:
        return pd.DataFrame()

    df_out = df.copy()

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

def carregar_dados_capital():
    if 'dados_capital' in st.session_state and st.session_state['dados_capital']:
        return
    _perf_start("init_dados_capital")

    cache_token = _cache_version_token("capital")
    alias_sig = _alias_signature()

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

# Header e menu centralizados
st.markdown("""
<style>
    /* Remove padding extra do topo */
    .main .block-container {
        padding-top: 1rem !important;
    }

    .header-nav {
        display: flex;
        justify-content: center;
        width: 100%;
    }

    .header-nav [data-testid="stSegmentedControl"] > div {
        justify-content: center;
    }

    .header-logo {
        display: flex;
        justify-content: center;
        width: 100%;
        margin-top: 0.5rem;
    }

    .header-logo img {
        width: 200px;
        height: auto;
        image-rendering: auto;
    }
</style>
""", unsafe_allow_html=True)

# Header usando colunas Streamlit para garantir centralização
_, col_header, _ = st.columns([1, 3, 1])
with col_header:
    # OTIMIZAÇÃO: Usar função cacheada para processamento do logo
    logo_base64 = _carregar_logo_base64(LOGO_PATH, target_width=200)
    if logo_base64:
        st.markdown(
            f"""
            <div class="header-logo">
                <img src="data:image/png;base64,{logo_base64}" alt="toma.conta logo" />
            </div>
            """,
            unsafe_allow_html=True
        )

    # Título e subtítulos centralizados via HTML
    st.markdown("""
        <div style="text-align: center; margin-top: -0.5rem;">
            <p style="font-size: 3.6rem; font-weight: 700; color: #1f77b4; margin-bottom: 0.2rem;">toma.conta</p>
            <p style="font-size: 1.6rem; color: #666; margin-bottom: 0.1rem;">análise de instituições financeiras brasileiras</p>
            <p style="font-size: 0.9rem; color: #888; margin-bottom: 0.5rem;">por matheus prates, cfa</p>
        </div>
    """, unsafe_allow_html=True)

# Lista de opções do menu principal (análise)
MENU_PRINCIPAL = [
    "Snapshot",
    "Rankings",
    "Peers (Tabela)",
    "Conselho e Diretoria",
    "Evolução",
    "Scatter Plot",
    "DRE (Ind. e Congl.)",
    "Carteira 4.966",
    "Taxas de Juros por Produto",
    "Crie sua métrica!",
    "Contribuições FGC/FGCoop",
]

# Lista de opções do menu secundário (utilitários)
MENU_SECUNDARIO = ["Sobre", "Atualizar Base", "Glossário"]

TODOS_MENUS = MENU_PRINCIPAL + MENU_SECUNDARIO

# Validar menu_atual
if st.session_state['menu_atual'] not in TODOS_MENUS:
    if st.session_state['menu_atual'] == "Taxas de Juros":
        st.session_state['menu_atual'] = "Taxas de Juros por Produto"
    elif st.session_state['menu_atual'] == "Atualização Base":
        st.session_state['menu_atual'] = "Atualizar Base"
    elif st.session_state['menu_atual'] == "Painel":
        st.session_state['menu_atual'] = "Rankings"
    elif st.session_state['menu_atual'] == "Contribuições FGC":
        st.session_state['menu_atual'] = "Contribuições FGC/FGCoop"
    elif st.session_state['menu_atual'] in {"DRE", "DRE Individual"}:
        st.session_state['menu_atual'] = "DRE (Ind. e Congl.)"
    else:
        st.session_state['menu_atual'] = "Sobre"

menu_atual = st.session_state['menu_atual']

# Higienizar estado legado para evitar exibir rótulos antigos no menu
if st.session_state.get('menu_atual') == 'Contribuições FGC':
    st.session_state['menu_atual'] = 'Contribuições FGC/FGCoop'
if st.session_state.get('nav_main') == 'Contribuições FGC':
    st.session_state['nav_main'] = 'Contribuições FGC/FGCoop'
if st.session_state.get('nav_sec') == 'Contribuições FGC':
    st.session_state['nav_sec'] = None

def _garantir_dados_principais(menu_nome: str) -> bool:
    """Garante dados principais apenas quando a aba realmente precisar processar."""
    if 'dados_periodos' in st.session_state and st.session_state['dados_periodos']:
        return True

    with st.status("carregando dados do banco central...", expanded=True) as _status:
        st.write("lendo cache local (parquet)...")
        carregar_dados_periodos()
        ok = bool(st.session_state.get('dados_periodos'))
        if ok:
            _status.update(label="dados carregados", state="complete", expanded=False)
        else:
            _status.update(label="falha ao carregar dados", state="error", expanded=True)
    return ok

# Callbacks para navegação entre menus (evita conflito)
def _on_main_menu_change():
    """Callback quando menu principal é clicado."""
    sel = st.session_state.get('nav_main')
    if sel is not None and sel in MENU_PRINCIPAL:
        st.session_state['menu_atual'] = sel
        # Limpar seleção do menu secundário
        if 'nav_sec' in st.session_state:
            st.session_state['nav_sec'] = None

def _on_sec_menu_change():
    """Callback quando menu secundário é clicado."""
    sel = st.session_state.get('nav_sec')
    if sel is not None and sel in MENU_SECUNDARIO:
        st.session_state['menu_atual'] = sel
        # Limpar seleção do menu principal
        if 'nav_main' in st.session_state:
            st.session_state['nav_main'] = None

def _nav_para_menu(dest: str):
    """Callback de navegação direta: atualiza menu_atual sem st.rerun() explícito.

    Usado por botões de atalho (página Sobre, sidebar) para evitar double rerun:
    o callback roda antes do rerun que o próprio clique do botão já dispara.
    """
    st.session_state['menu_atual'] = dest
    if dest in MENU_PRINCIPAL:
        st.session_state['nav_main'] = dest
        st.session_state['nav_sec'] = None
    else:
        st.session_state['nav_sec'] = dest
        st.session_state['nav_main'] = None

def _recarregar_cache_callback():
    """Callback para o botão de recarga de cache: evita double rerun."""
    if forcar_recarregar_cache():
        st.toast("cache recarregado com sucesso!", icon="✅")
    else:
        st.toast("falha ao recarregar — arquivo não existe", icon="⚠️")

# Configurar valores iniciais nos widgets (antes de renderizar)
if menu_atual in MENU_PRINCIPAL:
    st.session_state['nav_main'] = menu_atual
    st.session_state['nav_sec'] = None
else:
    st.session_state['nav_main'] = None
    st.session_state['nav_sec'] = menu_atual

# Menu principal (análise)
st.markdown('<div class="header-nav">', unsafe_allow_html=True)
st.segmented_control(
    "menu principal",
    MENU_PRINCIPAL,
    label_visibility="collapsed",
    key="nav_main",
    on_change=_on_main_menu_change
)
st.markdown('</div>', unsafe_allow_html=True)

# Menu secundário (utilitários)
st.markdown('<div class="header-nav">', unsafe_allow_html=True)
st.segmented_control(
    "menu secundário",
    MENU_SECUNDARIO,
    label_visibility="collapsed",
    key="nav_sec",
    on_change=_on_sec_menu_change
)
st.markdown('</div>', unsafe_allow_html=True)

# Usar menu_atual (já atualizado pelos callbacks)
menu = st.session_state['menu_atual']
_menu_prev_rendered = st.session_state.get('_menu_prev_rendered')
_just_entered_scatter = menu == "Scatter Plot" and _menu_prev_rendered != "Scatter Plot"
_just_changed_tab = menu != _menu_prev_rendered and _menu_prev_rendered is not None
st.session_state['_menu_prev_rendered'] = menu

st.markdown("---")

CACHE_DEPENDENCIAS_POR_ABA = {
    "Snapshot": ["principal", "ativo", "capital", "bloprudencial", "derived_metrics"],
    "Rankings": ["principal", "capital"],
    "Peers (Tabela)": [
        "principal", "ativo", "passivo", "carteira_pf", "carteira_pj",
        "carteira_instrumentos", "dre", "capital", "bloprudencial", "derived_metrics",
    ],
    "Evolução": ["principal", "passivo", "ativo", "capital"],
    "Scatter Plot": ["principal", "capital", "derived_metrics"],
    "DRE (Ind. e Congl.)": ["dre", "principal", "dre_individual", "principal_individual"],
    "Carteira 4.966": ["carteira_instrumentos"],
    "Contribuições FGC/FGCoop": ["bloprudencial"],
    "Atualizar Base": [
        "principal", "capital", "ativo", "passivo", "dre", "carteira_pf",
        "carteira_pj", "carteira_instrumentos", "bloprudencial",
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
    return "extração/cache padrão"


def _render_cache_status_por_aba(menu_nome: str) -> None:
    caches = CACHE_DEPENDENCIAS_POR_ABA.get(menu_nome)
    if not caches:
        return
    with st.expander("Cachês necessários para esta aba", expanded=False):
        st.markdown(
            "\n".join([f"- `{cache_nome}` — {_nota_cache_dependencia(cache_nome)}" for cache_nome in caches])
        )
        if any(c in {"derived_metrics", "derived_metrics_individual"} for c in caches):
            st.caption("Métricas derivadas não possuem extração direta no BCB.")


_render_cache_status_por_aba(menu)

# Sidebar apenas para informações básicas
with st.sidebar:
    st.markdown('<p class="sidebar-title">toma.conta</p>', unsafe_allow_html=True)
    st.markdown('<p class="sidebar-subtitle">análise de instituições financeiras brasileiras</p>', unsafe_allow_html=True)
    st.markdown('<p class="sidebar-author">por matheus prates, cfa</p>', unsafe_allow_html=True)

    st.markdown("")

    with st.expander("controle avançado"):
        if 'df_aliases' in st.session_state:
            st.success(f"{len(st.session_state['df_aliases'])} aliases carregados")
        else:
            st.error("aliases não encontrados")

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

if "dre_consolidada_tipo_visualizacao" not in st.session_state:
    st.session_state["dre_consolidada_tipo_visualizacao"] = "Conglomerado prudencial"
dre_consolidada_tipo = st.session_state.get("dre_consolidada_tipo_visualizacao", "Conglomerado prudencial")
if menu == "DRE (Ind. e Congl.)":
    st.markdown("### DRE (Ind. e Congl.)")
    st.caption("Selecione a visualização abaixo para acessar exatamente a experiência atual de conglomerado prudencial ou DRE individual.")
    dre_consolidada_tipo = st.segmented_control(
        "Tipo de visualização",
        options=["Conglomerado prudencial", "DRE Individual"],
        key="dre_consolidada_tipo_visualizacao",
    )
    st.markdown("---")

if menu == "Sobre":
    st.markdown("""
    ## sobre a plataforma

    o **toma.conta** consolida dados oficiais do banco central para análise comparativa de instituições financeiras brasileiras, com foco em leitura rápida, filtros reproduzíveis e exportação.
    """)

    st.markdown("""
    <div class="modules-panel">
        <div class="modules-header">
            <div class="modules-kicker">módulos de análise</div>
            <div class="modules-sub">acessos compactos e diretos ao ponto</div>
        </div>
        <div class="module-grid">
            <div class="module-chip">
                <div class="module-top">
                    <span class="module-title">rankings</span>
                    <span class="module-pill">ranking</span>
                </div>
                <div class="module-desc">ordene indicadores por período com comparação imediata.</div>
            </div>
            <div class="module-chip">
                <div class="module-top">
                    <span class="module-title">dre</span>
                    <span class="module-pill">resultado</span>
                </div>
                <div class="module-desc">leitura de receitas, despesas e margens em um painel limpo.</div>
            </div>
            <div class="module-chip">
                <div class="module-top">
                    <span class="module-title">peers (tabela)</span>
                    <span class="module-pill">comparativo</span>
                </div>
                <div class="module-desc">multi-bancos e até 3 períodos com variação anual.</div>
            </div>
            <div class="module-chip">
                <div class="module-top">
                    <span class="module-title">carteira 4.966</span>
                    <span class="module-pill">risco</span>
                </div>
                <div class="module-desc">qualidade da carteira com foco em classes críticas.</div>
            </div>
            <div class="module-chip">
                <div class="module-top">
                    <span class="module-title">evolução</span>
                    <span class="module-pill">tendência</span>
                </div>
                <div class="module-desc">séries temporais para aceleração, desaceleração e patamar.</div>
            </div>
            <div class="module-chip">
                <div class="module-top">
                    <span class="module-title">taxas por produto</span>
                    <span class="module-pill">juros</span>
                </div>
                <div class="module-desc">comparação por modalidade (pf/pj) e período.</div>
            </div>
            <div class="module-chip">
                <div class="module-top">
                    <span class="module-title">scatter plot</span>
                    <span class="module-pill">x/y</span>
                </div>
                <div class="module-desc">relação entre indicadores com tamanho de bolha.</div>
            </div>
            <div class="module-chip">
                <div class="module-top">
                    <span class="module-title">métrica + glossário</span>
                    <span class="module-pill">custom</span>
                </div>
                <div class="module-desc">crie indicadores e navegue a documentação técnica.</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("---")

    st.markdown("""
    <div class="metrics-panel">
        <div class="metrics-title">indicadores e métricas disponíveis</div>
        <div class="metrics-grid">
            <div class="metrics-card">
                <div class="metrics-kicker">estrutura patrimonial</div>
                <ul class="metrics-list">
                    <li>ativo total</li>
                    <li>ativos líquidos</li>
                    <li>carteira de crédito classificada e líquida</li>
                    <li>títulos e valores mobiliários</li>
                    <li>depósitos e captações</li>
                    <li>patrimônio líquido</li>
                    <li>lucro líquido acumulado (ytd)</li>
                </ul>
            </div>
            <div class="metrics-card">
                <div class="metrics-kicker">capital e prudencial</div>
                <ul class="metrics-list">
                    <li>capital principal (tier 1)</li>
                    <li>capital complementar</li>
                    <li>capital nível ii</li>
                    <li>rwa total / crédito / mercado / operacional</li>
                    <li>exposição total</li>
                    <li>índices de capital (cet1 e basileia)</li>
                    <li>razão de alavancagem</li>
                </ul>
            </div>
            <div class="metrics-card">
                <div class="metrics-kicker">métricas derivadas</div>
                <ul class="metrics-list">
                    <li>roe acumulado anualizado (%)</li>
                    <li>ativo / pl</li>
                    <li>crédito / pl (%)</li>
                    <li>crédito / captações (%)</li>
                    <li>perda esperada / carteira</li>
                    <li>pdd total e coberturas</li>
                </ul>
                <div class="metrics-divider"></div>
                <div class="metrics-kicker">outros blocos</div>
                <ul class="metrics-list">
                    <li>carteira 4.966 por classe de risco</li>
                    <li>taxas de juros por produto (pf e pj)</li>
                    <li>conselho e diretoria por conglomerado</li>
                </ul>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("---")

    st.markdown("""
    <div class="ops-panel">
        <div class="metrics-title">recursos operacionais</div>
        <div class="ops-grid">
            <div class="ops-card">
                <div class="ops-title">filtros inteligentes</div>
                <div class="ops-desc">seleção por lista customizada e recortes por período.</div>
            </div>
            <div class="ops-card">
                <div class="ops-title">nomenclatura personalizada</div>
                <div class="ops-desc">aliases e cores por instituição para manter consistência visual.</div>
            </div>
            <div class="ops-card">
                <div class="ops-title">exportação</div>
                <div class="ops-desc">excel e csv nas análises tabulares, com artefatos para relatórios.</div>
            </div>
            <div class="ops-card">
                <div class="ops-title">dados oficiais</div>
                <div class="ops-desc">fontes oficiais do bcb (if.data, relatório 5 e 4.966).</div>
            </div>
        </div>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("---")

    st.markdown("""
    <div class="steps-panel">
        <div class="metrics-title">como utilizar</div>
        <ul class="steps-list">
            <li class="steps-item">
                <div class="steps-num">1</div>
                <div class="steps-text"><strong>selecione o módulo</strong> com foco no objetivo (rankings, peers, evolução, scatter, dre, carteira 4.966, taxas, conselho ou métrica customizada).</div>
            </li>
            <li class="steps-item">
                <div class="steps-num">2</div>
                <div class="steps-text"><strong>defina período e instituições</strong> para ajustar o recorte comparativo.</div>
            </li>
            <li class="steps-item">
                <div class="steps-num">3</div>
                <div class="steps-text"><strong>aplique filtros e aliases</strong> para padronizar nomes e cores.</div>
            </li>
            <li class="steps-item">
                <div class="steps-num">4</div>
                <div class="steps-text"><strong>consulte o glossário</strong> para validar fórmulas e conceitos.</div>
            </li>
            <li class="steps-item">
                <div class="steps-num">5</div>
                <div class="steps-text"><strong>exporte os resultados</strong> em excel/csv quando precisar compartilhar.</div>
            </li>
        </ul>
    </div>

    ---

    <div class="stack-panel">
        <div class="metrics-title">stack tecnológica</div>
        <table>
            <thead>
                <tr>
                    <th>componente</th>
                    <th>função</th>
                </tr>
            </thead>
            <tbody>
                <tr><td><strong>python 3.10+</strong></td><td>linguagem base</td></tr>
                <tr><td><strong>streamlit</strong></td><td>interface web interativa</td></tr>
                <tr><td><strong>pandas</strong></td><td>processamento e análise de dados</td></tr>
                <tr><td><strong>numpy</strong></td><td>computação numérica e vetorização</td></tr>
                <tr><td><strong>plotly</strong></td><td>visualizações dinâmicas e interativas</td></tr>
                <tr><td><strong>matplotlib</strong></td><td>gráficos auxiliares e exportações</td></tr>
                <tr><td><strong>reportlab</strong></td><td>geração de pdfs e scorecards</td></tr>
                <tr><td><strong>openpyxl / xlsxwriter</strong></td><td>exportação avançada para excel</td></tr>
                <tr><td><strong>pillow</strong></td><td>tratamento de imagens e assets</td></tr>
                <tr><td><strong>requests</strong></td><td>integrações http e consumo de apis</td></tr>
                <tr><td><strong>api bcb olinda</strong></td><td>fonte oficial de dados</td></tr>
            </tbody>
        </table>
    </div>
    """, unsafe_allow_html=True)

    st.markdown("---")
    st.markdown("### Investimento de Desenvolvimento")
    st.caption("Estimativa baseada em sessões de commits no GitHub + **Overhead de Sessão** (tempo de ideação, leitura e navegação).")
    st.caption("Leitura rápida: agrupamos commits em blocos de trabalho (sessões) e adicionamos um buffer por sessão para representar tempo sem commit.")
    st.caption("A conta exibida é: **Horas entre commits** + **Overhead de Sessão** = **Total estimado**.")

    config_horas = _carregar_config_estimativa_horas()
    cache_horas = _ler_json_local(DEV_HOURS_CACHE_PATH)

    horas_base_commits_cache = cache_horas.get("horas_base_commits") if isinstance(cache_horas, dict) else None
    horas_overhead_cache = cache_horas.get("horas_overhead") if isinstance(cache_horas, dict) else None
    total_horas_cache = cache_horas.get("total_horas") if isinstance(cache_horas, dict) else None
    faixa_cache = cache_horas.get("faixa_estimativa_horas") if isinstance(cache_horas, dict) else {}
    total_sessoes_cache = cache_horas.get("total_sessoes") if isinstance(cache_horas, dict) else None
    sessao_media_cache = cache_horas.get("sessao_media_horas") if isinstance(cache_horas, dict) else None
    total_commits_cache = cache_horas.get("total_commits") if isinstance(cache_horas, dict) else None
    periodo_cache = (
        _formatar_periodo_commit_br(
            cache_horas.get("primeiro_commit"),
            cache_horas.get("ultimo_commit"),
        ) if isinstance(cache_horas, dict) else "—"
    )
    calculado_em_cache = (
        _formatar_data_hora_br(cache_horas.get("calculado_em")) if isinstance(cache_horas, dict) else "—"
    )
    repos_cache = cache_horas.get("repositorios") if isinstance(cache_horas, dict) else []

    col_h1, col_h2, col_h3 = st.columns(3)
    with col_h1:
        st.metric("Horas entre commits", _formatar_horas_br(horas_base_commits_cache))
    with col_h2:
        st.metric("Overhead de Sessão", _formatar_horas_br(horas_overhead_cache))
    with col_h3:
        st.metric("Total estimado", _formatar_horas_br(total_horas_cache))

    col_h4, col_h5 = st.columns(2)
    with col_h4:
        st.metric("Sessões de trabalho", str(total_sessoes_cache) if total_sessoes_cache is not None else "—")
    with col_h5:
        st.metric("Sessão média", _formatar_horas_br(sessao_media_cache))

    if isinstance(faixa_cache, dict) and faixa_cache:
        faixa_min = _formatar_horas_br(faixa_cache.get("min"))
        faixa_max = _formatar_horas_br(faixa_cache.get("max"))
        faixa_central = _formatar_horas_br(faixa_cache.get("central"))
        st.caption(f"Faixa estimada: {faixa_min} — {faixa_max} · ponto central: {faixa_central}")

    st.caption(
        f"{periodo_cache} · {total_commits_cache if total_commits_cache is not None else '—'} commits · "
        f"{', '.join(repos_cache) if repos_cache else 'repositório não calculado'}"
    )
    st.caption(
        f"Estimativa baseada em {total_commits_cache if total_commits_cache is not None else '—'} commits e "
        f"{total_sessoes_cache if total_sessoes_cache is not None else '—'} sessões. "
        f"Inclui overhead de {int(config_horas.get('overhead_sessao_min', 30))} min por sessão."
    )

    with st.expander("Como calculamos?", expanded=False):
        st.markdown(
            f"""
Como estimamos o tempo investido no projeto

Analisamos os commits no GitHub e identificamos blocos de trabalho (sessões).
Quando o intervalo entre commits passa de **{int(config_horas.get('limiar_sessao_min', 90))} minutos**, iniciamos uma nova sessão.

Em cada sessão adicionamos **Overhead de Sessão** de **{int(config_horas.get('overhead_sessao_min', 30))} min** para representar tempo sem commit:
abrir ambiente, retomar contexto, revisar, testar e validar.

Exemplo didático de um dia:
- Sessão A: 20 min de codificação + 30 min de overhead = 50 min  
- Sessão B: 1h30 de codificação + 30 min de overhead = 2h00  
- Sessão C (commit único): 0 min de codificação + 30 min de overhead = 30 min  
"""
        )

        if (horas_base_commits_cache is not None) and (horas_overhead_cache is not None):
            total_comp = max((horas_base_commits_cache + horas_overhead_cache), 0.0)
            pct_cod = (horas_base_commits_cache / total_comp) if total_comp > 0 else 0.0
            pct_ovh = (horas_overhead_cache / total_comp) if total_comp > 0 else 0.0

            st.markdown("**Composição do total (último cálculo):**")
            st.write(
                f"Codificação medida: {_formatar_horas_br(horas_base_commits_cache)} "
                f"({pct_cod * 100:.0f}%)"
            )
            st.progress(int(round(pct_cod * 100)))
            st.write(
                f"Overhead estimado: {_formatar_horas_br(horas_overhead_cache)} "
                f"({pct_ovh * 100:.0f}%)"
            )
            st.progress(int(round(pct_ovh * 100)))

        st.markdown(
            """
**FAQ rápida**

**E se a sessão teve só 1 commit?**  
Aplicamos o overhead como estimativa mínima conservadora.

**30 minutos não é alto para sessão curta?**  
Esse tempo cobre setup, leitura, teste e fechamento da tarefa, mesmo com pouco código.

**Por que 90 minutos para separar sessão?**  
Pausas longas tendem a indicar interrupção real; abaixo disso tratamos como continuidade.
"""
        )

        dist_cache = cache_horas.get("distribuicao_sessoes", {}) if isinstance(cache_horas, dict) else {}
        if isinstance(dist_cache, dict) and sum(int(v) for v in dist_cache.values()) >= 10:
            st.markdown("**Distribuição de sessões (duração bruta):**")
            st.bar_chart(pd.DataFrame({"faixa": list(dist_cache.keys()), "sessoes": list(dist_cache.values())}).set_index("faixa"))

        commits_mes_cache = cache_horas.get("commits_por_mes", {}) if isinstance(cache_horas, dict) else {}
        if isinstance(commits_mes_cache, dict) and commits_mes_cache:
            st.markdown("**Linha do tempo de commits por mês:**")
            st.bar_chart(pd.DataFrame({"mes": list(commits_mes_cache.keys()), "commits": list(commits_mes_cache.values())}).set_index("mes"))

    if st.button("Recalcular estimativa", key="btn_recalcular_horas_dev", width="content"):
        with st.spinner("Buscando commits no GitHub..."):
            try:
                novo_cache = _calcular_estimativa_horas_dev(
                    repositorios=config_horas["repositorios"],
                    limiar_sessao_min=int(config_horas["limiar_sessao_min"]),
                    overhead_sessao_min=int(config_horas["overhead_sessao_min"]),
                    incluir_merges=bool(config_horas.get("incluir_merges", False)),
                )
                _salvar_json_local(DEV_HOURS_CACHE_PATH, novo_cache)
                st.success("Estimativa atualizada com sucesso.")
                st.rerun()
            except Exception as exc:
                st.error(f"Não foi possível recalcular agora: {exc}")

    st.caption(f"Atualizado em: {calculado_em_cache}")

    with st.expander("Parâmetros de estimativa", expanded=False):
        col_p1, col_p2 = st.columns(2)
        with col_p1:
            limiar_sessao_ui = st.number_input(
                "Limiar de sessão (min)",
                min_value=15,
                max_value=480,
                value=int(config_horas["limiar_sessao_min"]),
                step=15,
                key="dev_hours_limiar_sessao_min",
            )
        with col_p2:
            overhead_sessao_ui = st.number_input(
                "Overhead de Sessão (min)",
                min_value=0,
                max_value=120,
                value=int(config_horas["overhead_sessao_min"]),
                step=5,
                key="dev_hours_overhead_sessao_min",
            )

        repos_disponiveis = ["abalroar/tomaconta-dev", "abalroar/tomaconta", "abalroar/ficadeolho"]
        repos_ui = st.multiselect(
            "Repositórios considerados",
            options=repos_disponiveis,
            default=[r for r in config_horas["repositorios"] if r in repos_disponiveis] or repos_disponiveis,
            key="dev_hours_repositorios",
        )
        incluir_merges_ui = st.checkbox(
            "Incluir commits de merge",
            value=bool(config_horas.get("incluir_merges", False)),
            key="dev_hours_incluir_merges",
        )

        st.caption("Overhead de Sessão: tempo estimado de ideação, leitura e navegação por bloco de trabalho, não registrado em commits.")
        if st.button("Salvar parâmetros", key="btn_salvar_parametros_horas_dev", width="content"):
            novo_cfg = {
                "limiar_sessao_min": int(limiar_sessao_ui),
                "overhead_sessao_min": int(overhead_sessao_ui),
                "repositorios": repos_ui or DEV_HOURS_DEFAULT_CONFIG["repositorios"],
                "incluir_merges": bool(incluir_merges_ui),
            }
            _salvar_json_local(DEV_HOURS_CONFIG_PATH, novo_cfg)
            if DEV_HOURS_CACHE_PATH.exists():
                DEV_HOURS_CACHE_PATH.unlink()
            st.success("Parâmetros salvos. Clique em Recalcular para gerar uma nova estimativa.")
            st.rerun()

    if not isinstance(cache_horas, dict):
        st.info("Clique em **Recalcular estimativa** para gerar o primeiro cálculo.")

    st.markdown("---")
    st.caption("desenvolvido por matheus prates, cfa | ferramenta open-source para análise de instituições financeiras brasileiras")

elif False and menu == "Painel":
    st.markdown("## resumo comparativo por período")
    st.caption("compare múltiplas instituições em um único trimestre, com ranking e média do grupo selecionado.")

    if 'dados_periodos' in st.session_state and st.session_state['dados_periodos']:
        df = get_dados_concatenados()  # OTIMIZAÇÃO: usar cache

        indicadores_config = {
            'Ativo Total': ['Ativo Total'],
            'Carteira de Crédito Bruta': ['Carteira de Crédito Bruta', 'Carteira de Crédito'],
            'Títulos e Valores Mobiliários': ['Títulos e Valores Mobiliários'],
            'Passivo Exigível': ['Passivo Exigível'],
            'Core Funding': ['Core Funding', 'Captações'],
            'Patrimônio Líquido': ['Patrimônio Líquido'],
            'Lucro Líquido Acumulado YTD': ['Lucro Líquido Acumulado YTD'],
            'Lucro Líquido Trimestral': ['Lucro Líquido Trimestral'],
            'Índice de CET1': ['Índice de CET1'],
            'Patrimônio de Referência': [
                'Patrimônio de Referência para Comparação com o RWA (e)',
                'Patrimônio de Referência',
            ],
            'Índice de Basileia': ['Índice de Basileia'],
            'Índice de Imobilização': ['Índice de Imobilização'],
            'Número de Agências': ['Número de Agências'],
            'Número de Postos de Atendimento': ['Número de Postos de Atendimento'],
            # Variáveis de Capital (Relatório 5)
            'RWA Total': ['RWA Total'],
            'Capital Principal': ['Capital Principal'],
            'Índice de Capital Principal (CET1)': ['Índice de Capital Principal (CET1)', 'Índice de Capital Principal'],
            'Índice de Capital Nível I': ['Índice de Capital Nível I'],
            'Razão de Alavancagem': ['Razão de Alavancagem'],
        }

        indicadores_disponiveis = {}
        for label, colunas in indicadores_config.items():
            coluna_valida = next((col for col in colunas if col in df.columns), None)
            if coluna_valida:
                indicadores_disponiveis[label] = coluna_valida
        if 'Índice de CET1' not in indicadores_disponiveis:
            df_cet1_check = construir_cet1_capital(
                st.session_state.get("dados_capital", {}),
                st.session_state.get("dict_aliases", {}),
                st.session_state.get("df_aliases"),
                st.session_state.get("dados_periodos"),
            )
            if not df_cet1_check.empty:
                indicadores_disponiveis['Índice de CET1'] = 'Índice de CET1'
        if 'Índice de CET1' not in indicadores_disponiveis:
            df_cet1_check = construir_cet1_capital(
                st.session_state.get("dados_capital", {}),
                st.session_state.get("dict_aliases", {}),
                st.session_state.get("df_aliases"),
                st.session_state.get("dados_periodos"),
            )
            if not df_cet1_check.empty:
                indicadores_disponiveis['Índice de CET1'] = 'Índice de CET1'

        if not indicadores_disponiveis:
            st.warning("nenhum dos indicadores requeridos foi encontrado nos dados atuais.")
        else:
            periodos = ordenar_periodos(df['Período'].dropna().unique(), reverso=True)

            componentes_indicador = {
                'Patrimônio de Referência': [
                    'RWA Crédito',
                    'RWA Contraparte',
                    'RWA Operacional',
                    'RWA Mercado',
                    'RWA Outros',
                ]
            }

            col_periodo, col_indicador, col_media = st.columns([1.2, 2, 1.8])
            with col_periodo:
                periodo_resumo = st.selectbox(
                    "período",
                    periodos,
                    index=0,
                    key="periodo_resumo",
                    format_func=periodo_para_exibicao
                )
            with col_indicador:
                indicador_label = st.selectbox(
                    "indicador",
                    list(indicadores_disponiveis.keys()),
                    key="indicador_resumo"
                )
            componentes_disponiveis = [
                col for col in componentes_indicador.get(indicador_label, []) if col in df.columns
            ]
            tipo_grafico = "Composição (100%)" if componentes_disponiveis else None
            with col_media:
                tipo_media_label = st.selectbox(
                    "ponderar média por",
                    list(VARIAVEIS_PONDERACAO.keys()),
                    index=0,
                    key="tipo_media_resumo"
                )
                coluna_peso_resumo = VARIAVEIS_PONDERACAO[tipo_media_label]

            df_periodo = df[df['Período'] == periodo_resumo].copy()
            if indicador_label == "Índice de CET1":
                df_cet1_periodo = obter_cet1_periodo(
                    periodo_resumo,
                    st.session_state.get("dados_capital", {}),
                    st.session_state.get("dict_aliases", {}),
                    st.session_state.get("df_aliases"),
                    st.session_state.get("dados_periodos"),
                )
                if not df_cet1_periodo.empty:
                    df_periodo = df_periodo.merge(
                        df_cet1_periodo,
                        on="Instituição",
                        how="left",
                    )
            if indicador_label == "Índice de CET1":
                df_cet1_periodo = obter_cet1_periodo(
                    periodo_resumo,
                    st.session_state.get("dados_capital", {}),
                    st.session_state.get("dict_aliases", {}),
                    st.session_state.get("df_aliases"),
                    st.session_state.get("dados_periodos"),
                )
                if not df_cet1_periodo.empty:
                    df_periodo = df_periodo.merge(
                        df_cet1_periodo,
                        on="Instituição",
                        how="left",
                    )
            df_periodo_universo = df_periodo.copy()

            bancos_todos = df_periodo['Instituição'].dropna().unique().tolist()
            dict_aliases = st.session_state.get('dict_aliases', {})
            bancos_todos = ordenar_bancos_com_alias(bancos_todos, dict_aliases)

            indicador_col = indicadores_disponiveis[indicador_label]
            coluna_selecao = indicador_col
            if componentes_disponiveis:
                df_periodo['total_componentes'] = df_periodo[componentes_disponiveis].sum(axis=1, skipna=True)
                df_periodo_universo['total_componentes'] = df_periodo_universo[componentes_disponiveis].sum(axis=1, skipna=True)
                coluna_selecao = 'total_componentes'

            bancos_default = []
            if usar_top_universo:
                df_universo_valid = df_periodo_universo.dropna(subset=[coluna_selecao]).copy()
                if df_universo_valid.empty:
                    st.warning("não há dados disponíveis para calcular o top N do universo.")
                else:
                    df_universo_top = df_universo_valid.sort_values(coluna_selecao, ascending=False).head(top_universo_n)
                    bancos_default = df_universo_top['Instituição'].tolist()

            bancos_default = [banco for banco in bancos_default if banco in bancos_todos]

            with col_bancos:
                bancos_selecionados = st.multiselect(
                    "selecionar instituições (até 40)",
                    bancos_todos,
                    default=bancos_default,
                    key="bancos_resumo"
                )

            col_top, col_ordem, col_sort = st.columns([1.4, 1.4, 1.8])
            with col_top:
                usar_top_n = st.toggle("usar top/bottom n", value=True, key="usar_top_resumo")
                top_n_resumo = st.selectbox("n", [10, 15, 20], index=0, key="top_n_resumo")
            with col_ordem:
                direcao_top = st.radio(
                    "top/bottom",
                    ["Top", "Bottom"],
                    horizontal=True,
                    key="top_bottom_resumo"
                )
            with col_sort:
                modo_ordenacao = st.radio(
                    "ordenação",
                    ["Ordenar por valor", "Manter ordem de seleção"],
                    horizontal=True,
                    key="ordenacao_resumo"
                )

            format_info = get_axis_format(indicador_col)

            def formatar_numero(valor, fmt_info, incluir_sinal=False, variavel_ref: Optional[str] = None):
                valor_norm = _normalizar_valor_indicador(valor, variavel_ref)
                if pd.isna(valor_norm):
                    return "N/A"

                valor_display = valor_norm * fmt_info['multiplicador']
                valor_formatado = format(valor_display, fmt_info['tickformat'])
                if incluir_sinal and valor_display > 0:
                    valor_formatado = f"+{valor_formatado}"
                return f"{valor_formatado}{fmt_info['ticksuffix']}"

            max_bancos = 40
            if bancos_selecionados and len(bancos_selecionados) > max_bancos:
                st.warning(f"limite de {max_bancos} instituições excedido; exibindo as primeiras {max_bancos}.")
                bancos_selecionados = bancos_selecionados[:max_bancos]

            if usar_top_n or not bancos_selecionados:
                df_periodo_valid = df_periodo.dropna(subset=[coluna_selecao]).copy()
                if df_periodo_valid.empty:
                    st.info("não há dados suficientes para o período e indicador selecionados.")
                else:
                    ascending = direcao_top == "Bottom"
                    df_selecionado = df_periodo_valid.sort_values(coluna_selecao, ascending=ascending).head(top_n_resumo)
            else:
                df_selecionado = df_periodo[df_periodo['Instituição'].isin(bancos_selecionados)].copy()

            df_selecionado = df_selecionado.dropna(subset=[coluna_selecao])

            if df_selecionado.empty:
                st.info("selecione instituições ou ajuste os filtros para visualizar o resumo.")
            else:
                df_selecionado['valor_display'] = df_selecionado[indicador_col] * format_info['multiplicador']
                media_display = calcular_media_ponderada(df_selecionado, 'valor_display', coluna_peso_resumo)
                label_media = get_label_media(coluna_peso_resumo)

                if modo_ordenacao == "Ordenar por valor":
                    ordenar_asc = direcao_top == "Bottom"
                    if tipo_grafico == "Composição (100%)" and componentes_disponiveis:
                        df_selecionado = df_selecionado.sort_values(coluna_selecao, ascending=ordenar_asc)
                    else:
                        df_selecionado = df_selecionado.sort_values('valor_display', ascending=ordenar_asc)
                elif bancos_selecionados:
                    ordem = bancos_selecionados
                    df_selecionado['ordem'] = pd.Categorical(df_selecionado['Instituição'], categories=ordem, ordered=True)
                    df_selecionado = df_selecionado.sort_values('ordem')

                if componentes_disponiveis:
                    df_componentes = df_selecionado[['Instituição'] + componentes_disponiveis].copy()
                    df_componentes['total'] = df_componentes[componentes_disponiveis].sum(axis=1, skipna=True)
                    df_componentes = df_componentes[df_componentes['total'] > 0]

                    if df_componentes.empty:
                        st.info("não há dados suficientes para exibir a composição selecionada.")
                    else:
                        df_percent = df_componentes.copy()
                        df_percent[componentes_disponiveis] = df_percent[componentes_disponiveis].div(
                            df_componentes['total'],
                            axis=0
                        ) * 100

                        fig_resumo = go.Figure()
                        for componente in componentes_disponiveis:
                            fig_resumo.add_trace(go.Bar(
                                x=df_percent['Instituição'],
                                y=df_percent[componente],
                                name=componente,
                                hovertemplate=(
                                    "<b>%{x}</b><br>"
                                    f"{componente}: %{{y:.1f}}%<extra></extra>"
                                )
                            ))

                        fig_resumo.update_layout(
                            title=f"{indicador_label} - {formatar_periodo_mm_yyyy(periodo_resumo)} ({len(df_percent)} instituições)",
                            xaxis_title="instituições",
                            yaxis_title="participação (%)",
                            plot_bgcolor='#f8f9fa',
                            paper_bgcolor='white',
                            height=max(650, len(df_percent) * 24),
                            barmode='stack',
                            showlegend=True,
                            legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                            xaxis=dict(tickangle=-45),
                            yaxis=dict(tickformat='.1f', ticksuffix='%'),
                            font=dict(family='IBM Plex Sans')
                        )

                        st.plotly_chart(fig_resumo, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})

                        df_componentes['ranking'] = df_componentes['total'].rank(method='first', ascending=False).astype(int)
                        # Merge com df_selecionado para ter acesso às colunas de peso
                        colunas_peso_possiveis = [v for v in VARIAVEIS_PONDERACAO.values() if v is not None]
                        colunas_peso_disponiveis = ['Instituição'] + [c for c in colunas_peso_possiveis if c in df_selecionado.columns]
                        if len(colunas_peso_disponiveis) > 1:
                            df_componentes_merge = df_componentes.merge(
                                df_selecionado[colunas_peso_disponiveis].drop_duplicates(),
                                on='Instituição',
                                how='left'
                            )
                        else:
                            df_componentes_merge = df_componentes.copy()
                        media_grupo_raw = calcular_media_ponderada(df_componentes_merge, 'total', coluna_peso_resumo)
                        df_export_base = df_componentes.copy()
                        df_export_base['Período'] = periodo_resumo
                        df_export_base['Indicador'] = indicador_label
                        df_export_base['Valor'] = df_export_base['total']
                        df_export_base['Média do Grupo'] = media_grupo_raw
                        df_export_base['Tipo de Média'] = tipo_media_label
                        df_export_base['Diferença vs Média'] = df_export_base['Valor'] - media_grupo_raw
                        df_export_base = df_export_base[[
                            'Período',
                            'Instituição',
                            'Indicador',
                            'Valor',
                            'ranking',
                            'Média do Grupo',
                            'Tipo de Média',
                            'Diferença vs Média'
                        ]].rename(columns={'ranking': 'Ranking'})

                        df_export_comp = df_percent.melt(
                            id_vars=['Instituição'],
                            value_vars=componentes_disponiveis,
                            var_name='Componente',
                            value_name='Participação (%)'
                        )
                        df_export_comp['Período'] = periodo_resumo
                        df_export_comp['Indicador'] = indicador_label

                        buffer_excel = BytesIO()
                        with pd.ExcelWriter(buffer_excel, engine='xlsxwriter') as writer:
                            df_export_base.to_excel(writer, index=False, sheet_name='resumo')
                            df_export_comp.to_excel(writer, index=False, sheet_name='composicao')
                        buffer_excel.seek(0)

                        st.download_button(
                            label="Download Excel",
                            data=buffer_excel,
                            file_name=f"resumo_{periodo_resumo.replace('/', '-')}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            key="exportar_resumo_excel"
                        )
                else:
                    st.info("composição disponível apenas para indicadores com componentes detalhados (ex.: Patrimônio de Referência).")
    else:
        erro_cache = st.session_state.get('dados_periodos_erro')
        if erro_cache:
            st.error("dados principais indisponíveis no cache.")
            st.caption(f"detalhe: {erro_cache}")
            st.caption("abra 'Atualizar Base' e publique o cache no GitHub Releases.")
        else:
            st.info("carregando dados automaticamente do github...")
            st.markdown("por favor, aguarde alguns segundos e recarregue a página")

# GUARDA DO DISPATCHER: cada rótulo de `menu` deve aparecer uma única vez
# neste bloco `if/elif` para evitar branches mortos e comportamento inesperado.
elif menu == "Snapshot":
    pagina_snapshot()

elif menu == "Peers (Tabela)":
    if _garantir_dados_principais("Peers (Tabela)"):
        peers_perf = {}

        t_dados = time.perf_counter()
        df = get_analise_base_df()
        _perf_peers_stage(peers_perf, "a_leitura_dados_brutos", t_dados)
        _log_roe_trace(df, "peers_df_base")

        if len(df) > 0 and 'Instituição' in df.columns:
            bancos_todos = df['Instituição'].dropna().unique().tolist()
            dict_aliases = st.session_state.get('dict_aliases', {})
            bancos_disponiveis = ordenar_bancos_com_alias(bancos_todos, dict_aliases)
            periodos_disponiveis = ordenar_periodos(df['Período'].dropna().unique())
            periodos_dropdown = ordenar_periodos(df['Período'].dropna().unique(), reverso=True)

            if bancos_disponiveis and periodos_disponiveis:
                st.markdown("### Peers (Tabela)")
                st.caption("comparativo multi-bancos com períodos sincronizados.")

                _default_peers_bancos = _encontrar_bancos_default(
                    bancos_disponiveis, [("itau", "itaú")]
                )
                if not _default_peers_bancos:
                    _default_peers_bancos = bancos_disponiveis[:1]

                _default_peers_periodos = []
                for _tri, _ano in [(3, 2025), (2, 2025), (1, 2025)]:
                    _p = _encontrar_periodo(periodos_dropdown, _tri, _ano)
                    if _p:
                        _default_peers_periodos.append(_p)
                if not _default_peers_periodos:
                    _default_peers_periodos = periodos_dropdown[:3]

                col_bancos, col_periodos = st.columns([2, 2])
                with col_bancos:
                    bancos_selecionados = st.multiselect(
                        "selecionar instituições (até 5)",
                        bancos_disponiveis,
                        default=_default_peers_bancos,
                        max_selections=5,
                        key="peers_tabela_bancos",
                    )
                with col_periodos:
                    periodos_selecionados = st.multiselect(
                        "selecionar períodos (até 3)",
                        periodos_dropdown,
                        default=_default_peers_periodos,
                        max_selections=3,
                        key="peers_tabela_periodos",
                        format_func=periodo_para_exibicao,
                    )

                if bancos_selecionados and periodos_selecionados:
                    periodos_selecionados = ordenar_periodos(periodos_selecionados, reverso=True)
                    periodos_base_peers = {_periodo_ano_anterior(p) for p in periodos_selecionados}
                    periodos_ext_peers = tuple(sorted({p for p in (periodos_selecionados + sorted(periodos_base_peers)) if p}))
                    bancos_tuple = tuple(bancos_selecionados)

                    # Carregamento já recortado no nível do cache (evita ler dataset inteiro)
                    t_slice = time.perf_counter()
                    cache_ativo = _carregar_cache_relatorio_slice("ativo", _cache_version_token("ativo"), periodos_ext_peers, bancos_tuple)
                    cache_passivo = _carregar_cache_relatorio_slice("passivo", _cache_version_token("passivo"), periodos_ext_peers, bancos_tuple)
                    cache_carteira_pf = _carregar_cache_relatorio_slice("carteira_pf", _cache_version_token("carteira_pf"), periodos_ext_peers, bancos_tuple)
                    cache_carteira_pj = _carregar_cache_relatorio_slice("carteira_pj", _cache_version_token("carteira_pj"), periodos_ext_peers, bancos_tuple)
                    cache_carteira_instr = _carregar_cache_relatorio_slice("carteira_instrumentos", _cache_version_token("carteira_instrumentos"), periodos_ext_peers, bancos_tuple)
                    cache_dre = _carregar_cache_relatorio_slice("dre", _cache_version_token("dre"), periodos_ext_peers, bancos_tuple)
                    cache_capital = _carregar_cache_relatorio_slice("capital", _cache_version_token("capital"), periodos_ext_peers, bancos_tuple)
                    cache_bloprudencial = _carregar_cache_relatorio_slice("bloprudencial", _cache_version_token("bloprudencial"), periodos_ext_peers, bancos_tuple)
                    _perf_peers_stage(peers_perf, "a_leitura_cache_slices", t_slice)

                    t_filtros = time.perf_counter()
                    cache_ativo = _aplicar_aliases_df(cache_ativo, dict_aliases)
                    cache_passivo = _aplicar_aliases_df(cache_passivo, dict_aliases)
                    cache_carteira_pf = _aplicar_aliases_df(cache_carteira_pf, dict_aliases)
                    cache_carteira_pj = _aplicar_aliases_df(cache_carteira_pj, dict_aliases)
                    cache_carteira_instr = _aplicar_aliases_df(cache_carteira_instr, dict_aliases)
                    cache_dre = _aplicar_aliases_df(cache_dre, dict_aliases)
                    cache_capital = _aplicar_aliases_df(cache_capital, dict_aliases)
                    cache_bloprudencial = _aplicar_aliases_df(cache_bloprudencial, dict_aliases)

                    # Fallback defensivo: garante ausência de NameError em deploy parcial.
                    # Quando o recorte foi feito no carregamento, evitar novo slice para não duplicar custo.
                    if not periodos_ext_peers and not bancos_selecionados:
                        slice_fn = _get_slice_cache_for_peers_fn()
                        cache_ativo = slice_fn(cache_ativo, bancos_selecionados, periodos_ext_peers)
                        cache_passivo = slice_fn(cache_passivo, bancos_selecionados, periodos_ext_peers)
                        cache_carteira_pf = slice_fn(cache_carteira_pf, bancos_selecionados, periodos_ext_peers)
                        cache_carteira_pj = slice_fn(cache_carteira_pj, bancos_selecionados, periodos_ext_peers)
                        cache_carteira_instr = slice_fn(cache_carteira_instr, bancos_selecionados, periodos_ext_peers)
                        cache_dre = slice_fn(cache_dre, bancos_selecionados, periodos_ext_peers)
                        cache_capital = slice_fn(cache_capital, bancos_selecionados, periodos_ext_peers)
                        cache_bloprudencial = slice_fn(cache_bloprudencial, bancos_selecionados, periodos_ext_peers)
                    _perf_peers_stage(peers_perf, "b_filtros_alias_periodo_banco", t_filtros)

                    valores, colunas_usadas, faltas, delta_flags, delta_context, tooltips = _montar_tabela_peers(
                        df,
                        bancos_selecionados,
                        periodos_selecionados,
                        caches_extras={
                            "ativo": cache_ativo,
                            "passivo": cache_passivo,
                            "carteira_pf": cache_carteira_pf,
                            "carteira_pj": cache_carteira_pj,
                            "carteira_instrumentos": cache_carteira_instr,
                            "dre": cache_dre,
                            "capital": cache_capital,
                            "bloprudencial": cache_bloprudencial,
                        },
                        perf=peers_perf,
                    )

                    t_format = time.perf_counter()
                    html_tabela = _render_peers_table_html(
                        bancos_selecionados,
                        periodos_selecionados,
                        valores,
                        colunas_usadas,
                        delta_flags,
                        delta_context,
                        tooltips,
                    )
                    _perf_peers_stage(peers_perf, "e_formatacao", t_format)

                    t_render = time.perf_counter()
                    st.markdown(html_tabela, unsafe_allow_html=True)
                    _perf_peers_stage(peers_perf, "f_render_tabela", t_render)

                    st.markdown("#### Exportar")
                    col_exp1, col_exp2, col_exp3 = st.columns(3)
                    with col_exp1:
                        st.caption("Tabela formatada (layout visual)")
                        t_export_fmt = time.perf_counter()
                        excel_buffer = _gerar_excel_peers_tabela(
                            bancos_selecionados,
                            periodos_selecionados,
                            valores,
                            colunas_usadas,
                            delta_flags,
                        )
                        st.download_button(
                            label="Download Excel",
                            data=excel_buffer,
                            file_name=f"peers_tabela_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            key="peers_tabela_excel",
                            use_container_width=True,
                        )
                        _perf_peers_stage(peers_perf, "g_preparo_export", t_export_fmt)
                    with col_exp2:
                        st.caption("Dados puros (sem formatação)")
                        t_export_raw = time.perf_counter()
                        excel_raw = _gerar_excel_peers_dados_puros(
                            bancos_selecionados,
                            periodos_selecionados,
                            valores,
                            colunas_usadas,
                            delta_flags,
                        )
                        st.download_button(
                            label="Download Dados Puros",
                            data=excel_raw,
                            file_name=f"peers_dados_puros_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            key="peers_dados_puros_excel",
                            use_container_width=True,
                        )
                        _perf_peers_stage(peers_perf, "g_preparo_export", t_export_raw)
                    with col_exp3:
                        st.caption("Imagem da tabela")
                        t_export_png = time.perf_counter()
                        peers_tabela_png = _gerar_imagem_peers_tabela(
                            bancos_selecionados,
                            periodos_selecionados,
                            valores,
                            colunas_usadas,
                            delta_flags,
                        )
                        st.download_button(
                            label="Download PNG",
                            data=peers_tabela_png.getvalue(),
                            file_name=f"peers_tabela_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png",
                            mime="image/png",
                            key="peers_tabela_png",
                            use_container_width=True,
                        )
                        _perf_peers_stage(peers_perf, "g_preparo_export", t_export_png)

                    print("[PEERS_PERF]", {k: round(v, 3) for k, v in sorted(peers_perf.items())})
                    _log_roe_trace(df, "peers_pos_render")

                    with st.expander("Memória de cálculo — Peers (Tabela)", expanded=False):
                        formatos_metrica = {
                            row["label"]: row["format_key"]
                            for section in PEERS_TABELA_LAYOUT
                            for row in section["rows"]
                        }
                        metricas_memoria = list(formatos_metrica.keys())

                        def _fmt_memoria_peers(metrica: str, componente: str, valor_ref):
                            if valor_ref is None or pd.isna(valor_ref):
                                return "N/D"
                            comp_txt = str(componente)
                            if "Fator de anualização" in comp_txt:
                                return f"{float(valor_ref):.2f}x".replace(".", ",")
                            if comp_txt.strip().startswith("="):
                                return _formatar_valor_peers(valor_ref, formatos_metrica.get(metrica, metrica))
                            return _formatar_monetario_br_inteligente(valor_ref, decimais=2, usar_sufixo_mm_maiusculo=True)

                        tabs_mem_peers = st.tabs(bancos_selecionados)
                        for tab_mem, banco_mem in zip(tabs_mem_peers, bancos_selecionados):
                            with tab_mem:
                                metrica_sel = st.selectbox(
                                    "Métrica",
                                    metricas_memoria,
                                    key=f"peers_memoria_metrica_{banco_mem}",
                                )
                                df_metrica = _build_memoria_calculo_peers_tabela_metrica(
                                    df_base=df,
                                    banco=banco_mem,
                                    periodos=periodos_selecionados,
                                    metrica=metrica_sel,
                                    valores=valores,
                                )
                                if df_metrica.empty:
                                    st.caption("sem memória de cálculo para esta métrica nos períodos selecionados.")
                                    continue

                                pivot = (
                                    df_metrica.pivot_table(
                                        index="componente",
                                        columns="Período",
                                        values="valor",
                                        aggfunc="first",
                                    )
                                    .reset_index()
                                )
                                colunas_periodo = [p for p in periodos_selecionados if p in pivot.columns]
                                for col_per in colunas_periodo:
                                    pivot[col_per] = pivot.apply(
                                        lambda row: _fmt_memoria_peers(metrica_sel, row["componente"], row[col_per]),
                                        axis=1,
                                    )
                                mapa_periodos = {p: periodo_para_exibicao(p) for p in colunas_periodo}
                                pivot = pivot.rename(columns=mapa_periodos)

                                ordem_comp = (
                                    df_metrica[["componente", "ordem"]]
                                    .drop_duplicates()
                                    .sort_values("ordem")["componente"]
                                    .tolist()
                                )
                                pivot["ordem"] = pivot["componente"].map({c: i for i, c in enumerate(ordem_comp)})
                                pivot = pivot.sort_values("ordem").drop(columns=["ordem"])

                                st.dataframe(pivot, width="stretch", hide_index=True)

                    with st.expander("Mini-glossário", expanded=False):
                        st.markdown(
                            """
                        <div style="font-size: 12px; color: #666; margin-top: 8px;">
                            <em>Balanço</em><br>
                            <strong>Ativo Total</strong> = Ativo Total do balanço principal (Rel. 1, IFData).<br>
                            <strong>Ativos Líquidos</strong> = Disponibilidades (a) + Aplicações Interfinanceiras de Liquidez (b) + Títulos e Valores Mobiliários (c), no relatório de Ativo (Rel. 2).<br>
                            <strong>Carteira de Crédito*</strong> = Soma do Valor Contábil Bruto (e1+f1+g1+h1) no Relatório de Ativo (Rel. 2), onde:<br>
                            e = Operações de Crédito; f = Operações de Arrendamento Financeiro; g = Outras Operações com Características de Concessão de Crédito; h = Valores a Receber de Transações de Pagamentos - Usuários Finais (Pós-pago).<br>
                            <em>Nota:</em> Para 2000–2024, usamos Carteira de Crédito Bruta + Carteira de Arrendamento Bruta + Outros Créditos Líquidos de Provisão (Rel. 2). A partir de 2025, usamos Valor Contábil Bruto (e1+f1+g1+h1).<br>
                            <strong>Carteira de Crédito Classificada</strong> = Total da Carteira de Pessoa Física (Rel. 11) + Total da Carteira de Pessoa Jurídica (Rel. 13).<br>
                            <strong>Depósitos Totais</strong> = Depósitos (e) no relatório de Passivo (Rel. 3), conforme o IFData. Quando indisponível, soma Depósitos à Vista (a1) + Poupança (a2) + Interfinanceiros (a3) + a Prazo (a4) + Outros (a5/a6).<br>
                            <strong>Core Funding*</strong> = Captações (e) no Relatório Passivo; a partir de 2025, soma-se Dívida Subordinada (h). Captações (e) = (a) + (b) + (c) + (d), onde:<br>
                            (a) Depósitos (inclui À Vista, Poupança, DI, Dep. a Prazo, Contas de Pagamento Pré-Paga e Outros); (b) Obrigações por Operações Compromissadas; (c) Recursos de Aceite e Emissão de Títulos (inclui LCIs, LCAs, LFs e TVMs no Exterior); (d) Obrigações por Empréstimos e Repasses; (h) Instrumentos de Dívida Elegíveis a Capital.<br>
                            <strong>Patrimônio Líquido (PL)</strong> = Patrimônio Líquido do balanço principal (Rel. 1).<br>
                            <br>
                            <em>Qualidade Carteira</em><br>
                            <strong>Perda Esperada</strong> = Soma das linhas Perda Esperada (e2), Hedge de Valor Justo (e3), Ajuste a Valor Justo (e4), Perda Esperada (f2), Hedge de Valor Justo (f3), Perda Esperada (g2), Hedge de Valor Justo (g3), Ajuste a Valor Justo (g4) e Perda Esperada (h2), no relatório de Ativo (Rel. 2).<br>
                            Base (e,f,g,h) refere-se a Operações de Crédito, Operações de Arrendamento Financeiro, Outras Operações com Características de Concessão de Crédito e Valores a Receber de Transações de Pagamentos - Usuários Finais (Pós-pago).<br>
                            <strong>Perda Esperada / Carteira de Crédito*</strong> = Perda Esperada ÷ Carteira de Crédito*.<br>
                            <strong>Ativos Estágio 2</strong> = Saldo da conta 3312000001 (Cadoc 4060) no mês/período selecionado.<br>
                            <strong>Ativos Estágio 3</strong> = Saldo da conta 3313000000 (Cadoc 4060) no mês/período selecionado.<br>
                            <strong>Perda Esperada / Estágio 3</strong> = Perda Esperada (Rel. 2) ÷ Ativos Estágio 3 (Cadoc 4060) do mesmo período.<br>
                            <br>
                            <em>Alavancagem</em><br>
                            <strong>Ativo Total / PL</strong> = Ativo Total ÷ Patrimônio Líquido.<br>
                            <strong>Carteira de Crédito* / PL</strong> = Carteira de Crédito* (Rel. 2) ÷ Patrimônio Líquido (Rel. 1).<br>
                            <strong>Índice de Capital Principal (CET1)</strong> = Capital Principal ÷ RWA Total, extraído do relatório de Informações de Capital (Rel. 5).<br>
                            <strong>Índice de Basileia Total</strong> = (Capital Principal + Capital Complementar + Capital Nível II) ÷ RWA Total (Rel. 5). Equivale à soma CET1 + AT1 + T2.<br>
                            <br>
                            <em>Desempenho</em><br>
                            <strong>Lucro Líquido Acumulado</strong> = Lucro Líquido acumulado no ano (YTD) até o fim do período (Rel. 1).<br>
                            <strong>ROE Ac. Anualizado (%)</strong> = (LL YTD × fator de anualização) ÷ PL Médio, onde PL Médio = (PL no período + PL em Dez do ano anterior) / 2. O LL YTD de Set é obtido somando Jun (Jan-Jun) ao Set (Jul-Sep). Fator: Mar=4, Jun=2, Set=12/9, Dez=1. Se PL médio ≤ 0 ou dado faltante: N/A.<br>
                            <br>
                            <strong>Δ (▲/▼)</strong> = Variação vs. mesmo período do ano anterior.
                        </div>
                            """,
                            unsafe_allow_html=True,
                        )
                else:
                    st.info("selecione instituições e períodos para visualizar a tabela.")
            else:
                st.warning("nenhuma instituição ou período disponível nos dados.")
        else:
            st.warning("dados incompletos ou vazios.")
    else:
        st.info("carregando dados automaticamente do github...")
        st.markdown("por favor, aguarde alguns segundos e recarregue a página")

elif menu == "Conselho e Diretoria":
    st.markdown("### Conselho e Diretoria")

    try:
        dados_conglomerados = carregar_conglomerados()
    except Exception as exc:
        st.error(f"Erro ao carregar conglomerados: {exc}")
        dados_conglomerados = []

    if not dados_conglomerados:
        st.warning("Nenhum conglomerado disponível para seleção.")
    else:
        opcoes_conglomerado = []
        mapa_conglomerado = {}
        for item in dados_conglomerados:
            codigo = item.get("codigo")
            nome = str(item.get("nome") or "SEM NOME").replace(" - PRUDENCIAL", "").strip()
            if not codigo:
                continue
            chave = f"{int(codigo)} - {nome}"
            if chave in mapa_conglomerado:
                continue
            mapa_conglomerado[chave] = item
            opcoes_conglomerado.append(chave)

        default_conglomerado = "80099 - ITAU"
        idx_conglomerado = opcoes_conglomerado.index(default_conglomerado) if default_conglomerado in opcoes_conglomerado else 0
        conglomerado_sel = st.selectbox(
            "Selecione o conglomerado",
            options=opcoes_conglomerado,
            index=idx_conglomerado,
            key="orgaos_conglomerado",
        )

        selecionado = mapa_conglomerado.get(conglomerado_sel, {})
        participacoes = selecionado.get("participacoes", []) or []
        instituicoes = []
        vistos = set()
        for part in participacoes:
            cnpj_raw = part.get("cnpj")
            if cnpj_raw is None:
                continue
            cnpj = re.sub(r"\D", "", str(cnpj_raw)).zfill(14)
            cond = _normalizar_texto_sem_acento(part.get("condicao", ""))
            if cond not in {"LIDER", "PARTICIPANTE"}:
                continue
            nome_inst = str(part.get("nome") or "NOME NÃO INFORMADO").strip()
            chave_inst = f"{cnpj} - {nome_inst}"
            if chave_inst in vistos:
                continue
            vistos.add(chave_inst)
            instituicoes.append({"label": chave_inst, "cnpj": cnpj, "nome": nome_inst, "id_bacen": str(part.get("idBacen") or "").strip()})

        if not instituicoes:
            st.warning("Não há instituições LIDER/PARTICIPANTE para este conglomerado.")
        else:
            opcoes_instituicao = [x["label"] for x in instituicoes]
            default_instituicao = "2523178 - CONSELHO DE ADMINISTRACAO"
            idx_instituicao = opcoes_instituicao.index(default_instituicao) if default_instituicao in opcoes_instituicao else 0
            inst_sel = st.selectbox(
                "Selecione a instituição",
                options=opcoes_instituicao,
                index=idx_instituicao,
                key="orgaos_instituicao",
            )
            inst_obj = next((x for x in instituicoes if x["label"] == inst_sel), None)

            if inst_obj:
                st.markdown(f"### Conselho e Diretoria - {inst_obj['nome']}")

                aliases_df = obter_aliases_orgaos()
                cor_linha = "#F4F1EA"
                if not aliases_df.empty and "Instituição" in aliases_df.columns:
                    col_cor = "Código Cor" if "Código Cor" in aliases_df.columns else ("Cor" if "Cor" in aliases_df.columns else None)
                    if col_cor:
                        match = aliases_df[
                            aliases_df["Instituição"].astype(str).str.upper().str.strip() == inst_obj["nome"].upper().strip()
                        ]
                        if match.empty and "Alias Banco" in aliases_df.columns:
                            match = aliases_df[
                                aliases_df["Alias Banco"].astype(str).str.upper().str.strip() == inst_obj["nome"].upper().strip()
                            ]
                        if not match.empty:
                            cor_tmp = normalizar_codigo_cor(match.iloc[0].get(col_cor))
                            if cor_tmp:
                                cor_linha = cor_tmp

                st.markdown(
                    f"""
                    <style>
                    div[data-testid="stDataFrame"] tbody tr:nth-child(odd) td {{
                        background-color: {cor_linha}20;
                    }}
                    </style>
                    """,
                    unsafe_allow_html=True,
                )

                try:
                    df_orgaos = consultar_orgaos_estatutarios(inst_obj["cnpj"], inst_obj.get("id_bacen", ""))
                    if df_orgaos.empty:
                        st.warning("A API não retornou membros de órgãos estatutários para esta instituição.")
                    else:
                        orgaos_disponiveis = (
                            df_orgaos[["OrgaoId", "OrgaoNome"]]
                            .drop_duplicates()
                            .sort_values(["OrgaoNome", "OrgaoId"], na_position="last")
                            .reset_index(drop=True)
                        )
                        mapa_opcoes = {
                            f"{str(row['OrgaoId']) if pd.notna(row['OrgaoId']) else 'sem-id'} - {row['OrgaoNome']}": row
                            for _, row in orgaos_disponiveis.iterrows()
                        }
                        opcoes_orgao = ["Todos"] + list(mapa_opcoes.keys())
                        orgao_sel = st.selectbox(
                            "Selecione o órgão estatutário",
                            options=opcoes_orgao,
                            index=0,
                            key="orgaos_tipo_orgao",
                        )

                        if orgao_sel == "Todos":
                            df_filtrado = df_orgaos.copy()
                        else:
                            orgao_ref = mapa_opcoes.get(orgao_sel)
                            if orgao_ref is None:
                                df_filtrado = df_orgaos.copy()
                            else:
                                mask_nome = df_orgaos["OrgaoNome"] == orgao_ref["OrgaoNome"]
                                if pd.notna(orgao_ref["OrgaoId"]):
                                    mask = mask_nome & (df_orgaos["OrgaoId"] == orgao_ref["OrgaoId"])
                                else:
                                    mask = mask_nome
                                df_filtrado = df_orgaos[mask].copy()

                        df_filtrado = _ordenar_cargos_estatutarios(df_filtrado)

                        if df_filtrado.empty:
                            st.info(f"Sem registros para '{orgao_sel}' nesta instituição.")
                        else:
                            st.caption(
                                f"Órgãos retornados pela fonte primária: {len(orgaos_disponiveis)} | "
                                + ", ".join(op for op in mapa_opcoes.keys())
                            )
                            st.markdown(
                                _render_orgaos_tabela_html(df_filtrado[["Nome", "Cargo"]], cor_linha=cor_linha),
                                unsafe_allow_html=True,
                            )

                            data_extracao = _agora_brasilia().strftime('%d/%m/%Y')
                            excel_bytes = gerar_excel_orgaos_estatutarios(
                                df_filtrado,
                                titulo=f"Órgãos Estatutários - {inst_obj['nome']} ({orgao_sel})",
                                cor_fundo=cor_linha,
                                data_extracao=data_extracao,
                            )
                            st.download_button(
                                "Download Excel",
                                data=excel_bytes,
                                file_name=f"orgaos_estatutarios_{inst_obj['cnpj']}_{_agora_brasilia().strftime('%Y%m%d_%H%M%S')}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key="download_orgaos_estatutarios",
                            )
                except Exception as exc:
                    st.error(f"Erro ao consultar API de pessoas jurídicas: {exc}")

                st.caption(
                    f"Dados extraídos em {_agora_brasilia().strftime('%d/%m/%Y às %H:%M')} (GMT-3). "
                    "Fonte: Banco Central do Brasil via API /informes/rest/pessoasJuridicas (horário exibido em GMT-3)"
                )

elif menu == "Evolução":
    if _garantir_dados_principais("Evolução"):
        st.markdown("### Evolução")
        # descrição removida a pedido

        # Diagnóstico raiz: CET1 na Evolução vinha vazio quando `dados_capital`
        # ainda não estava carregado nesta aba.
        # Peers lê Capital explicitamente na própria aba; aqui garantimos o mesmo
        # pré-requisito antes de buscar CET1 por período.
        if not st.session_state.get("dados_capital"):
            carregar_dados_capital()

        df_ev = get_analise_base_df()
        if df_ev is None or df_ev.empty:
            st.warning("dados indisponíveis para a aba Evolução.")
            st.stop()

        df_ev = df_ev.copy()
        parsed = df_ev["Período"].astype(str).apply(_parse_periodo)
        df_ev["Ano"] = parsed.apply(lambda x: x[1] if x else None)
        df_ev["Tri"] = parsed.apply(lambda x: _parte_periodo_para_trimestre_idx(x[0]) if x else None)
        df_ev = df_ev.dropna(subset=["Ano", "Tri"]).copy()
        df_ev["Ano"] = df_ev["Ano"].astype(int)
        df_ev["Tri"] = df_ev["Tri"].astype(int)

        anos_disp = sorted(df_ev["Ano"].unique().tolist())
        if not anos_disp:
            st.warning("não há anos válidos para montar a evolução.")
            st.stop()

        periodos_validos = (
            df_ev[["Período", "Ano", "Tri"]]
            .drop_duplicates()
            .sort_values(["Ano", "Tri"])
            .reset_index(drop=True)
        )
        periodos_dez = periodos_validos[periodos_validos["Tri"] == 4]["Período"].tolist()
        if not periodos_dez:
            st.warning("não há períodos de dezembro para definir o início da janela histórica.")
            st.stop()

        insts = ordenar_bancos_com_alias(df_ev["Instituição"].dropna().unique().tolist(), st.session_state.get("dict_aliases", {}))
        inst_padrao = [i for i in insts if "itau" in str(i).lower() or "itaú" in str(i).lower()][:1]
        if not inst_padrao and insts:
            inst_padrao = [insts[0]]

        instituicao = st.selectbox("instituição", insts, index=insts.index(inst_padrao[0]) if inst_padrao else 0)
        periodo_final_padrao = periodos_validos.iloc[-1]["Período"]
        idx_inicio_padrao = max(0, len(periodos_dez) - 5)

        col_inicio, col_fim = st.columns(2)
        with col_inicio:
            periodo_inicio = st.selectbox(
                "período inicial (dezembro)",
                periodos_dez,
                index=idx_inicio_padrao,
                format_func=periodo_para_exibicao,
            )

        idx_inicio_ordenado = periodos_validos.index[periodos_validos["Período"] == periodo_inicio][0]
        periodos_finais_validos = periodos_validos.loc[idx_inicio_ordenado:, "Período"].tolist()
        idx_fim_padrao = periodos_finais_validos.index(periodo_final_padrao) if periodo_final_padrao in periodos_finais_validos else len(periodos_finais_validos) - 1

        with col_fim:
            periodo_final = st.selectbox(
                "período final",
                periodos_finais_validos,
                index=idx_fim_padrao,
                format_func=periodo_para_exibicao,
            )

        info_inicio = periodos_validos[periodos_validos["Período"] == periodo_inicio].iloc[0]
        info_final = periodos_validos[periodos_validos["Período"] == periodo_final].iloc[0]
        ano_inicio, ano_final = int(info_inicio["Ano"]), int(info_final["Ano"])
        tri_final = int(info_final["Tri"])

        periodos_janela = [(ano, 4) for ano in range(ano_inicio, ano_final)]
        periodos_janela.append((ano_final, tri_final))
        periodos_janela = list(dict.fromkeys(periodos_janela))

        df_inst = df_ev[
            (df_ev["Instituição"] == instituicao)
            & (df_ev[["Ano", "Tri"]].apply(tuple, axis=1).isin(periodos_janela))
        ].copy()
        if df_inst.empty:
            st.info("sem dados para a instituição na janela selecionada.")
            st.stop()

        idx_tri = df_inst.groupby(["Ano", "Tri"], observed=False).tail(1).index
        df_ano = df_inst.loc[idx_tri].sort_values(["Ano", "Tri"]).copy()
        map_mes = {1: "mar", 2: "jun", 3: "set", 4: "dez"}
        df_ano["LabelPeriodo"] = df_ano.apply(lambda r: f"{map_mes.get(int(r['Tri']), str(r['Tri']))}-{str(int(r['Ano']))[-2:]}", axis=1)

        def _numeric_series(dataframe, coluna):
            if coluna in dataframe.columns:
                return pd.to_numeric(dataframe[coluna], errors="coerce")
            return pd.Series(np.nan, index=dataframe.index, dtype="float64")

        # Core Funding: Captações (e) + Instrumentos de Dívida Elegíveis a Capital (h) do Passivo (Rel. 3)
        core_funding_series = None
        core_funding_memoria_map = {}
        try:
            periodos_evo = df_ano.get("Período", pd.Series(dtype="object")).dropna().unique().tolist()
            cache_passivo = _carregar_cache_relatorio_slice(
                "passivo",
                _cache_version_token("passivo"),
                tuple(periodos_evo),
                (instituicao,),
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
                    core_map[periodo] = _calcular_core_funding(
                        cache_passivo,
                        instituicao,
                        periodo,
                        col_capt,
                        col_instr,
                    )
                    core_funding_memoria_map[periodo] = {"captacoes": cap_val, "instr_capital": ins_val}
                core_funding_series = df_ano.get("Período", pd.Series(index=df_ano.index)).map(core_map)
        except Exception:
            core_funding_series = None

        if core_funding_series is None:
            core_funding_series = _numeric_series(df_ano, "Captações")
            core_funding_memoria_map = {}
        df_ano["Core Funding"] = core_funding_series

        # Carteira de Crédito Bruta: preferir cálculo direto do Rel. 2 (Ativo)
        carteira_bruta_series = None
        carteira_memoria_map = {}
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
                (),
            )
            cache_ativo = _aplicar_aliases_df(cache_ativo, st.session_state.get("dict_aliases", {}))
            if cache_ativo is not None and not cache_ativo.empty and "Instituição" in cache_ativo.columns:
                cache_ativo = cache_ativo[cache_ativo["Instituição"] == instituicao].copy()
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
                carteira_vcb = (
                    pd.to_numeric(cache_ativo.get(col_e1), errors="coerce").fillna(0)
                    + pd.to_numeric(cache_ativo.get(col_f1), errors="coerce").fillna(0)
                    + pd.to_numeric(cache_ativo.get(col_g1), errors="coerce").fillna(0)
                    + pd.to_numeric(cache_ativo.get(col_h1), errors="coerce").fillna(0)
                )
                carteira_old = None
                if col_d1 or col_e1_alt or col_f_outros:
                    carteira_old = (
                        pd.to_numeric(cache_ativo.get(col_d1), errors="coerce").fillna(0)
                        + pd.to_numeric(cache_ativo.get(col_e1_alt), errors="coerce").fillna(0)
                        + pd.to_numeric(cache_ativo.get(col_f_outros), errors="coerce").fillna(0)
                    )
                carteira_net = None
                if col_e or col_f or col_g or col_h:
                    carteira_net = (
                        pd.to_numeric(cache_ativo.get(col_e), errors="coerce").fillna(0)
                        + pd.to_numeric(cache_ativo.get(col_f), errors="coerce").fillna(0)
                        + pd.to_numeric(cache_ativo.get(col_g), errors="coerce").fillna(0)
                        + pd.to_numeric(cache_ativo.get(col_h), errors="coerce").fillna(0)
                    )
                # Regra por ano: até 2024 usa d1+e1+f (outros créditos líqu. prov.).
                # A partir de 2025 usa VCB (e1+f1+g1+h1). Fallbacks para net quando necessário.
                anos = cache_ativo.get("Período", pd.Series(dtype="object")).astype(str).map(_periodo_ano_int)
                use_old = anos <= 2024
                base_old = carteira_old if carteira_old is not None else carteira_net
                base_new = carteira_vcb
                if carteira_net is not None:
                    base_new = base_new.mask(base_new <= 0, carteira_net)
                cache_ativo["_carteira_bruta"] = base_new
                if base_old is not None:
                    cache_ativo.loc[use_old, "_carteira_bruta"] = base_old[use_old]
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
                    comp_df = cache_ativo.groupby("_tri_key", dropna=True).agg(
                        d1=("_d1", "sum"),
                        e1_alt=("_e1_alt", "sum"),
                        f_outros=("_f_outros", "sum"),
                        e1=("_e1", "sum"),
                        f1=("_f1", "sum"),
                        g1=("_g1", "sum"),
                        h1=("_h1", "sum"),
                    ).reset_index()
                    carteira_memoria_map = {
                        str(r["_tri_key"]): {
                            "d1": r["d1"], "e1_alt": r["e1_alt"], "f_outros": r["f_outros"],
                            "e1": r["e1"], "f1": r["f1"], "g1": r["g1"], "h1": r["h1"],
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
        df_capital_idx = _construir_indices_capital_unificados(_cache_version_token("capital"), _alias_signature())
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

        periodos_sem_capital = df_ano.loc[
            df_ano["Índice de Capital Principal (CET1)"].isna()
            & df_ano["Índice de Capital T1 (%)"].isna()
            & df_ano["Índice de Basileia Total (%)"].isna(),
            "LabelPeriodo",
        ].dropna().tolist()
        if periodos_sem_capital:
            st.caption(
                "Capital indisponível para: "
                + ", ".join(periodos_sem_capital)
                + ". Quando não há registro no Rel. 5 para a instituição/período, exibimos N/D."
            )

        graf_cols = {
            "Lucro Líquido": "Lucro Líquido Acumulado YTD",
            "Patrimônio Líquido": "Patrimônio Líquido",
            "Carteira de Crédito*": "Carteira de Crédito Bruta",
            "Core Funding*": "Core Funding",
        }
        df_graph = pd.DataFrame({"Ano": df_ano["Ano"]})
        for k, c in graf_cols.items():
            df_graph[k] = pd.to_numeric(df_ano.get(c), errors="coerce")

        ano_labels = df_ano["LabelPeriodo"].tolist()

        def _fmt_mm_plot(v):
            if pd.isna(v):
                return ""
            try:
                valor_mm = float(v) / 1e6
                return f"R$ {valor_mm:,.0f} MM".replace(",", ".")
            except Exception:
                return ""

        fig_ev = go.Figure()
        fig_ev.add_trace(
            go.Bar(
                x=ano_labels,
                y=df_graph["Lucro Líquido"],
                name="Lucro Líquido Acumulado",
                marker_color="#111111",
                yaxis="y",
            )
        )
        fig_ev.add_trace(
            go.Bar(
                x=ano_labels,
                y=df_graph["Patrimônio Líquido"],
                name="Patrimônio Líquido",
                marker_color="#6E6E6E",
                yaxis="y",
            )
        )
        fig_ev.add_trace(
            go.Scatter(
                x=ano_labels,
                y=df_graph["Carteira de Crédito*"],
                mode="lines+markers",
                name="Carteira de Crédito*",
                line=dict(color="#ff5a00", width=2, shape="spline", smoothing=1.15),
                marker=dict(size=8, color="#ff5a00"),
                connectgaps=True,
                yaxis="y2",
            )
        )
        fig_ev.add_trace(
            go.Scatter(
                x=ano_labels,
                y=df_graph["Core Funding*"],
                mode="lines+markers",
                name="Core Funding*",
                line=dict(color="#222222", width=2, shape="spline", smoothing=1.15),
                marker=dict(size=8, color="#222222"),
                connectgaps=True,
                yaxis="y2",
            )
        )

        annotations_ev = []

        def _add_label_annotations(serie, yref, font_color, bg_color, yshift):
            for idx, valor in enumerate(serie):
                texto = _fmt_mm_plot(valor)
                if not texto:
                    continue
                annotations_ev.append(
                    dict(
                        x=ano_labels[idx],
                        y=valor,
                        xref="x",
                        yref=yref,
                        text=texto,
                        showarrow=False,
                        yshift=yshift,
                        font=dict(size=16, color=font_color),
                        bgcolor=bg_color,
                        bordercolor="rgba(0,0,0,0.08)",
                        borderwidth=1,
                        borderpad=3,
                    )
                )

        _add_label_annotations(df_graph["Lucro Líquido"], "y", "#FFFFFF", "rgba(17,17,17,0.94)", 14)
        _add_label_annotations(df_graph["Patrimônio Líquido"], "y", "#111111", "rgba(232,232,232,0.96)", 14)
        _add_label_annotations(df_graph["Carteira de Crédito*"], "y2", "#ff5a00", "rgba(255,243,236,0.96)", 16)
        _add_label_annotations(df_graph["Core Funding*"], "y2", "#FFFFFF", "rgba(34,34,34,0.94)", -22)

        fig_ev.update_layout(
            barmode="group",
            height=480,
            yaxis=dict(title="Lucro/PL (R$ mm)", rangemode="tozero"),
                yaxis2=dict(title="Carteira* / Core Funding* (R$ mm)", overlaying="y", side="right", rangemode="tozero"),
            xaxis_title="Ano",
            xaxis=dict(type="category", categoryorder="array", categoryarray=ano_labels),
            legend=dict(orientation="h", yanchor="bottom", y=1.05, xanchor="left", x=0.0),
            margin=dict(t=80, b=20),
            plot_bgcolor="#f2f2f2",
            paper_bgcolor="#f2f2f2",
            annotations=annotations_ev,
        )
        st.plotly_chart(fig_ev, width='stretch', config={"displaylogo": False})

        df_metric = pd.DataFrame({
            "Métrica": [
                "ROE Ac. Anualizado (%)",
                "Carteira de Crédito* / PL",
                "Índice de Capital Principal (CET1)",
                "Índice de Capital T1 (%)",
                "Índice de Basileia Total (%)",
            ]
        })
        evolucao_glossario = {
            "ROE Ac. Anualizado (%)": "Retorno sobre PL: (Lucro Líquido Acumulado YTD × fator de anualização) ÷ PL médio.",
            "Carteira de Crédito* / PL": "Carteira de Crédito Bruta ÷ Patrimônio Líquido.",
            "Índice de Capital Principal (CET1)": "Capital Principal ÷ RWA Total (Rel. 5).",
            "Índice de Capital T1 (%)": "(Capital Principal + Capital Complementar) ÷ RWA Total (Rel. 5).",
            "Índice de Basileia Total (%)": "(Capital Principal + Capital Complementar + Capital Nível II) ÷ RWA Total (Rel. 5).",
        }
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

        def _fmt_pct(v):
            if pd.isna(v):
                return "-"
            try:
                v_num = float(v)
                v_pct = v_num * 100 if abs(v_num) <= 1 else v_num
                return f"{v_pct:.2f}%".replace(".", ",")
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
            df_show[c] = [ _fmt_evol(v, m) for v,m in zip(df_metric[c], df_metric["Métrica"]) ]

        periodos_cols = list(df_show.columns[1:])

        def _render_evolucao_table_html(df_show_local: pd.DataFrame, periodos_local: list) -> str:
            html = """
            <style>
            .evol-table-wrap { width: 100%; overflow-x: auto; margin-top: 10px; }
            .evol-table { width: 100%; border-collapse: collapse; font-size: 14px; }
            .evol-table th, .evol-table td { border: 1px solid #ddd; padding: 8px 10px; white-space: nowrap; }
            .evol-table th { background-color: #6E6E6E; color: white; text-align: center; font-weight: 600; }
            .evol-table th:first-child { background-color: #111111; text-align: left; }
            .evol-table td:first-child { text-align: left; font-weight: 500; }
            .evol-table td { text-align: right; }
            .evol-zebra { background-color: #f8f9fa; }
            .evol-table .metric-with-info { display: inline-flex; align-items: center; gap: 6px; }
            .evol-table .metric-info {
                display: inline-flex; width: 16px; height: 16px; border-radius: 50%;
                justify-content: center; align-items: center; background: #eceff1;
                color: #333; font-size: 11px; font-weight: 700; cursor: help; position: relative;
            }
            .evol-table .metric-info .tip-text {
                display: none; position: absolute; top: 20px; left: 0;
                background: #333; color: #fff; padding: 8px 10px; border-radius: 4px;
                font-size: 11px; white-space: normal; z-index: 9999; min-width: 220px; max-width: 340px;
                text-align: left; box-shadow: 0 2px 8px rgba(0,0,0,0.25); pointer-events: none; line-height: 1.5;
            }
            .evol-table .metric-info:hover .tip-text { display: block; }
            </style>
            <div class="evol-table-wrap"><table class="evol-table"><thead><tr><th>Métrica</th>
            """
            for p in periodos_local:
                html += f"<th>{_html_mod.escape(str(p))}</th>"
            html += "</tr></thead><tbody>"

            for idx, row in df_show_local.iterrows():
                zebra = "evol-zebra" if idx % 2 == 0 else ""
                metrica_label = str(row["Métrica"])
                label_html = _html_mod.escape(metrica_label)
                gloss = evolucao_glossario.get(metrica_label)
                if gloss:
                    gloss_html = _html_mod.escape(gloss)
                    label_html = (
                        f'<span class="metric-with-info">{label_html}'
                        f'<span class="metric-info" aria-label="Informação da métrica" role="img">i'
                        f'<span class="tip-text tip-metric">{gloss_html}</span>'
                        f'</span></span>'
                    )
                html += f'<tr class="{zebra}"><td>{label_html}</td>'
                for p in periodos_local:
                    html += f"<td>{_html_mod.escape(str(row[p]))}</td>"
                html += "</tr>"

            html += "</tbody></table></div>"
            return html

        tabela_html = _render_evolucao_table_html(df_show, periodos_cols)
        st.markdown(tabela_html, unsafe_allow_html=True)

        # Memória de cálculo: componentes de cada variável exibida na Evolução (por período/IF selecionados).
        with st.expander("Memória de cálculo — Evolução", expanded=False):
            memoria_rows = []
            capital_base = _preparar_df_capital_base()
            if not capital_base.empty and "Instituição" in capital_base.columns:
                capital_base = capital_base[capital_base["Instituição"] == instituicao].copy()
            for _, row in df_ano.iterrows():
                periodo_ref = row.get("Período")
                label_periodo = row.get("LabelPeriodo", periodo_ref)
                tri_key_ref = None
                _parsed_ref = _parse_periodo(periodo_ref) if periodo_ref else None
                if _parsed_ref:
                    _parte_ref, _ano_ref, _ = _parsed_ref
                    _tri_ref = _parte_periodo_para_trimestre_idx(_parte_ref)
                    if _tri_ref is not None:
                        tri_key_ref = f"{_tri_ref}/{_ano_ref}"
                ll = pd.to_numeric(pd.Series([row.get("Lucro Líquido Acumulado YTD")]), errors="coerce").iloc[0]
                pl = pd.to_numeric(pd.Series([row.get("Patrimônio Líquido")]), errors="coerce").iloc[0]
                cart = pd.to_numeric(pd.Series([row.get("Carteira de Crédito Bruta")]), errors="coerce").iloc[0]
                core = pd.to_numeric(pd.Series([row.get("Core Funding")]), errors="coerce").iloc[0]
                roe = pd.to_numeric(pd.Series([row.get("ROE Ac. Anualizado (%)")]), errors="coerce").iloc[0]
                cart_pl = pd.to_numeric(pd.Series([row.get("Carteira de Crédito Bruta / PL")]), errors="coerce").iloc[0]
                comp_cart = carteira_memoria_map.get(str(tri_key_ref), {}) if tri_key_ref else {}
                comp_core = core_funding_memoria_map.get(periodo_ref, {})
                cart_memoria = _fmt_mm_plot(cart)
                if comp_cart and row.get("Ano", 0) >= 2025:
                    cart_memoria = (
                        f"{_fmt_mm_plot(comp_cart.get('e1'))} + {_fmt_mm_plot(comp_cart.get('f1'))} + "
                        f"{_fmt_mm_plot(comp_cart.get('g1'))} + {_fmt_mm_plot(comp_cart.get('h1'))} = {_fmt_mm_plot(cart)}"
                    )
                elif comp_cart:
                    cart_memoria = (
                        f"{_fmt_mm_plot(comp_cart.get('d1'))} + {_fmt_mm_plot(comp_cart.get('e1_alt'))} + "
                        f"{_fmt_mm_plot(comp_cart.get('f_outros'))} = {_fmt_mm_plot(cart)}"
                    )
                core_memoria = _fmt_mm_plot(core)
                if comp_core:
                    core_memoria = (
                        f"{_fmt_mm_plot(comp_core.get('captacoes'))} + {_fmt_mm_plot(comp_core.get('instr_capital'))} = {_fmt_mm_plot(core)}"
                    )

                memoria_rows.extend([
                    {"Período": label_periodo, "Métrica": "Lucro Líquido Acumulado", "Memória de cálculo": _fmt_mm_plot(ll)},
                    {"Período": label_periodo, "Métrica": "Patrimônio Líquido", "Memória de cálculo": _fmt_mm_plot(pl)},
                    {"Período": label_periodo, "Métrica": "Carteira de Crédito*", "Memória de cálculo": cart_memoria},
                    {"Período": label_periodo, "Métrica": "Core Funding*", "Memória de cálculo": core_memoria},
                    {
                        "Período": label_periodo,
                        "Métrica": "Carteira de Crédito* / PL",
                        "Memória de cálculo": (
                            f"{_fmt_mm_plot(cart)} ÷ {_fmt_mm_plot(pl)} = {f'{cart_pl:.2f}x'.replace('.', ',') if pd.notna(cart_pl) else 'N/D'}"
                        ),
                    },
                    {
                        "Período": label_periodo,
                        "Métrica": "ROE Ac. Anualizado (%)",
                        "Memória de cálculo": _fmt_pct(roe) if pd.notna(roe) else "N/D",
                    },
                ])

                if capital_base.empty or periodo_ref not in capital_base.get("Período", pd.Series(dtype="object")).astype(str).values:
                    memoria_rows.extend([
                        {"Período": label_periodo, "Métrica": "Índice de Capital Principal (CET1)", "Memória de cálculo": "N/D (sem Rel. 5 no período/IF)"},
                        {"Período": label_periodo, "Métrica": "Índice de Capital T1 (%)", "Memória de cálculo": "N/D (sem Rel. 5 no período/IF)"},
                        {"Período": label_periodo, "Métrica": "Índice de Basileia Total (%)", "Memória de cálculo": "N/D (sem Rel. 5 no período/IF)"},
                    ])
                    continue

                cap_per = capital_base[capital_base["Período"].astype(str) == str(periodo_ref)].copy().tail(1)
                cols_cap, _, _, _ = _mapear_colunas_capital(cap_per)
                c_princ = pd.to_numeric(cap_per.get(cols_cap.get("Capital Principal")), errors="coerce").iloc[0] if cols_cap.get("Capital Principal") else np.nan
                c_comp = pd.to_numeric(cap_per.get(cols_cap.get("Capital Complementar")), errors="coerce").iloc[0] if cols_cap.get("Capital Complementar") else np.nan
                c_n2 = pd.to_numeric(cap_per.get(cols_cap.get("Capital Nível II")), errors="coerce").iloc[0] if cols_cap.get("Capital Nível II") else np.nan
                rwa = pd.to_numeric(cap_per.get(cols_cap.get("RWA Total")), errors="coerce").iloc[0] if cols_cap.get("RWA Total") else np.nan
                cet1 = pd.to_numeric(pd.Series([row.get("Índice de Capital Principal (CET1)")]), errors="coerce").iloc[0]
                t1 = pd.to_numeric(pd.Series([row.get("Índice de Capital T1 (%)")]), errors="coerce").iloc[0]
                bas = pd.to_numeric(pd.Series([row.get("Índice de Basileia Total (%)")]), errors="coerce").iloc[0]
                memoria_rows.extend([
                    {"Período": label_periodo, "Métrica": "Índice de Capital Principal (CET1)", "Memória de cálculo": f"{_fmt_mm_plot(c_princ)} ÷ {_fmt_mm_plot(rwa)} = {_fmt_pct(cet1) if pd.notna(cet1) else 'N/D'}"},
                    {"Período": label_periodo, "Métrica": "Índice de Capital T1 (%)", "Memória de cálculo": f"({_fmt_mm_plot(c_princ)} + {_fmt_mm_plot(c_comp)}) ÷ {_fmt_mm_plot(rwa)} = {_fmt_pct(t1) if pd.notna(t1) else 'N/D'}"},
                    {"Período": label_periodo, "Métrica": "Índice de Basileia Total (%)", "Memória de cálculo": f"({_fmt_mm_plot(c_princ)} + {_fmt_mm_plot(c_comp)} + {_fmt_mm_plot(c_n2)}) ÷ {_fmt_mm_plot(rwa)} = {_fmt_pct(bas) if pd.notna(bas) else 'N/D'}"},
                ])

            if memoria_rows:
                st.dataframe(pd.DataFrame(memoria_rows), width="stretch", hide_index=True)
            else:
                st.info("memória de cálculo indisponível para os filtros atuais.")

        col_export1, col_export2, col_export3, col_export4 = st.columns(4)
        buffer_excel_visual = _gerar_excel_evolucao_tabela_visual(
            df_show=df_show,
            periodos_cols=periodos_cols,
            instituicao=instituicao,
            periodo_inicio=periodo_inicio,
            periodo_final=periodo_final,
        )

        buffer_excel = io.BytesIO()
        with pd.ExcelWriter(buffer_excel, engine='xlsxwriter') as writer:
            df_graph.to_excel(writer, index=False, sheet_name='grafico_dados')
            df_metric.to_excel(writer, index=False, sheet_name='tabela_metricas')
            nota_df = pd.DataFrame({
                "nota": [
                    "* Carteira de Crédito: 2000–2024 = Crédito Bruta + Arrendamento Bruta + Outros Créditos Líquidos de Provisão (base líquida, sem detalhamento — comparação imprecisa).",
                    "2025+ = Valor Contábil Bruto (e1+f1+g1+h1), onde: e = Operações de Crédito; f = Arrendamento; g = Outras Ops.; h = Transações de Pagamentos.",
                    "Core Funding*: até 2024 = Captações (e); 2025+ = Captações (e) + Dívida Subordinada (h) no Relatório de Passivo (Rel. 3). Captações (e) = (a) + (b) + (c) + (d).",
                ]
            })
            nota_df.to_excel(writer, index=False, sheet_name='nota')
        buffer_excel.seek(0)
        instituicao_arquivo = re.sub(r"[^\w\-.]+", "_", str(instituicao), flags=re.UNICODE).strip("_") or "instituicao"

        with col_export1:
            st.download_button(
                label="Download Excel",
                data=buffer_excel_visual.getvalue(),
                file_name=f"evolucao_tabela_visual_{instituicao_arquivo}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="evolucao_excel_visual",
                use_container_width=True,
            )

        with col_export2:
            st.download_button(
                label="Download Dados Puros",
                data=buffer_excel.getvalue(),
                file_name=f"evolucao_{instituicao_arquivo}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                key="evolucao_excel",
                use_container_width=True,
            )

        with col_export3:
            png_bytes = _plotly_fig_to_png_bytes(fig_ev)
            if png_bytes:
                st.download_button(
                    label="exportar gráfico PNG",
                    data=png_bytes,
                    file_name=f"evolucao_grafico_{instituicao_arquivo}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png",
                    mime="image/png",
                    key="evolucao_grafico_png",
                    use_container_width=True,
                )
            else:
                pass

        with col_export4:
            tabela_png = _gerar_png_tabela_evolucao(df_show, periodos_cols)
            if tabela_png:
                st.download_button(
                    label="exportar tabela PNG",
                    data=tabela_png,
                    file_name=f"evolucao_tabela_{instituicao_arquivo}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png",
                    mime="image/png",
                    key="evolucao_tabela_png",
                    use_container_width=True,
                )

        # exportação PPT removida
        with st.expander("Mini-glossário", expanded=False):
            st.markdown(
                """
                <div style="font-size: 12px; color: #666; margin-top: 6px;">
                    <strong>Core Funding*:</strong> Captações (e) no Relatório Passivo; a partir de 2025, soma-se Dívida Subordinada (h). Captações (e) = (a) + (b) + (c) + (d), onde: (a) Depósitos — inclui À Vista, Poupança, DI, Dep. a Prazo, Contas de Pagamento Pré-Paga e Outros; (b) Obrigações por Operações Compromissadas; (c) Recursos de Aceite e Emissão de Títulos — inclui LCIs, LCAs, LFs e TVMs no Exterior; (d) Obrigações por Empréstimos e Repasses; (h) Instrumentos de Dívida Elegíveis a Capital.<br>
                    <strong>Carteira de Crédito*:</strong> Soma do Valor Contábil Bruto (e1+f1+g1+h1) no Relatório de Ativo (Rel. 2), onde: e = Operações de Crédito; f = Operações de Arrendamento Financeiro; g = Outras Operações com Características de Concessão; h = Valores de Transação de Pagamentos – Usuários Finais.<br>
                    <em>Nota:</em> Para 2000–2024, usamos Carteira de Crédito Bruta + Carteira de Arrendamento Bruta + Outros Créditos Líquidos de Provisão (Rel. 2). Isso significa que, em “Outros Créditos”, a base é líquida de provisão e não há detalhamento — logo, a comparação é imprecisa. A partir de 2025, usamos Valor Contábil Bruto (e1+f1+g1+h1).<br>
                    <br>
                    <strong>ROE Ac. Anualizado (%):</strong> Retorno sobre o patrimônio líquido. (Lucro Líquido acumulado no ano × fator de anualização) ÷ PL Médio, onde PL Médio = (PL no período + PL em Dez do ano anterior) / 2. Fator: Mar=4, Jun=2, Set=12/9, Dez=1. Se PL médio ≤ 0 ou dado faltante: N/A.<br>
                    <strong>Carteira de Crédito* / PL:</strong> Carteira de Crédito* (Rel. 2) ÷ Patrimônio Líquido (Rel. 1).<br>
                    <strong>Índice de Basileia Total (%):</strong> (Capital Principal + Capital Complementar + Capital Nível II) ÷ RWA Total (Rel. 5). Equivale à soma CET1 + AT1 + T2.<br>
                    <strong>Índice de Capital Principal (CET1):</strong> Capital Principal ÷ RWA Total, extraído do relatório de Informações de Capital (Rel. 5).<br>
                </div>
                """,
                unsafe_allow_html=True,
            )
    else:
        st.info("carregando dados automaticamente do github...")
        st.markdown("por favor, aguarde alguns segundos e recarregue a página")


elif menu == "Scatter Plot":
    if _garantir_dados_principais("Scatter Plot"):
        df = get_analise_base_df()
        _log_roe_trace(df, "scatter_df_base")
        df = _garantir_indice_basileia_coluna(df)
        df = _ajustar_basileia_para_scatter(df)

        colunas_base = [
            col for col in df.columns
            if col not in ['Instituição', 'Período'] and pd.api.types.is_numeric_dtype(df[col])
        ]
        colunas_numericas = colunas_base + [m for m in DERIVED_METRICS if m not in colunas_base]
        colunas_numericas = _ajustar_colunas_core_funding(colunas_numericas)
        colunas_scatter, scatter_display_to_internal = _build_scatter_var_options(colunas_numericas)
        scatter_internal_to_display = {v: k for k, v in scatter_display_to_internal.items()}
        periodos = ordenar_periodos(df['Período'].unique(), reverso=True)

        # Lista de todos os bancos disponíveis com ordenação por alias
        bancos_todos = df['Instituição'].dropna().unique().tolist()
        dict_aliases = st.session_state.get('dict_aliases', {})
        todos_bancos = ordenar_bancos_com_alias(bancos_todos, dict_aliases)
        _default_scatter_bancos = _encontrar_bancos_default(
            todos_bancos,
            [
                ("itau", "itaú"),
                ("banco do brasil", "bb"),
                ("caixa economica federal", "caixa econômica federal", "caixa"),
                ("santander",),
                ("bradesco",),
                ("btg", "btg pactual"),
            ],
        )
        # Força defaults ao ENTRAR na aba (multiselect com key ignora `default` quando já há estado).
        if _just_entered_scatter:
            st.session_state["bancos_multiselect"] = _default_scatter_bancos
            st.session_state["bancos_multiselect_n2"] = _default_scatter_bancos

        # Primeira linha: variáveis dos eixos e tamanho
        col1, col2, col3, col4, col5, col6 = st.columns([1.25, 1.25, 1.25, 1.25, 1.0, 0.3])

        with col1:
            idx_x = colunas_scatter.index('Índice de Basileia') if 'Índice de Basileia' in colunas_scatter else 0
            var_x_ui = st.selectbox("eixo x", colunas_scatter, index=idx_x)
        with col2:
            idx_y = colunas_scatter.index('ROE YTD Ac. Anualizado (%)') if 'ROE YTD Ac. Anualizado (%)' in colunas_scatter else min(1, len(colunas_scatter) - 1)
            var_y_ui = st.selectbox("eixo y", colunas_scatter, index=idx_y)
        with col3:
            opcoes_tamanho = ['Tamanho Fixo'] + colunas_scatter
            var_size_ui = st.selectbox("tamanho", opcoes_tamanho, index=0)
        with col4:
            periodo_scatter = st.selectbox("período", periodos, index=0, format_func=periodo_para_exibicao)
        with col5:
            mostrar_labels_scatter = st.toggle("data labels", value=False, key="scatter_labels_t1")
        with col6:
            st.markdown("<div style='margin-top:1.65rem'></div>", unsafe_allow_html=True)
            with st.popover("ℹ️", use_container_width=True):
                st.markdown("**Critérios das variáveis selecionadas**")
                selecionadas_info = [
                    ("Eixo X", var_x_ui),
                    ("Eixo Y", var_y_ui),
                    ("Tamanho", var_size_ui),
                ]
                for posicao, var_ui in selecionadas_info:
                    if var_ui == "Tamanho Fixo":
                        st.markdown(f"- **{posicao}**: Tamanho Fixo (sem série associada).")
                        continue
                    st.markdown(f"- **{posicao} · {var_ui}**")
                    st.caption(_scatter_metric_criteria(var_ui))

        var_x = scatter_display_to_internal.get(var_x_ui, var_x_ui)
        var_y = scatter_display_to_internal.get(var_y_ui, var_y_ui)
        var_size = scatter_display_to_internal.get(var_size_ui, var_size_ui) if var_size_ui != 'Tamanho Fixo' else 'Tamanho Fixo'

        # Segunda linha: Pool Top N único (Ativo Total)
        col_t1, col_t2 = st.columns([1, 2])
        with col_t1:
            pool_scatter = st.selectbox(
                "pool",
                ["Top 5", "Top 10", "Top 15", "Top 20"],
                index=1,
                key="pool_scatter_top_n",
            )
            top_map_scatter = {"Top 5": 5, "Top 10": 10, "Top 15": 15, "Top 20": 20}
            top_n_scatter = top_map_scatter[pool_scatter]

        # Terceira linha: Seleção de bancos
        col_f = st.columns(1)[0]
        with col_f:
            bancos_selecionados = st.multiselect(
                "selecionar bancos",
                todos_bancos,
                default=_default_scatter_bancos,
                key="bancos_multiselect"
            )

        # Aplica filtros ao dataframe (já com métricas derivadas cacheadas por período)
        df_periodo, diag_scatter_derived = get_scatter_periodo_df(
            periodo_scatter,
            _cache_version_token("principal"),
            _cache_version_token("derived_metrics"),
            _alias_signature(),
            bool(st.session_state.get('_dados_capital_mesclados', False)),
        )

        df_scatter_health = _scatter_variable_health(df_periodo, colunas_scatter, scatter_display_to_internal)
        with st.expander("diagnóstico de variáveis do scatter", expanded=False):
            st.caption("Use esta tabela para decidir quais variáveis remover: status e cobertura no período selecionado.")
            st.dataframe(df_scatter_health, width='stretch', hide_index=True)

        if bancos_selecionados:
            # Usa os bancos selecionados no multiselect
            df_scatter = df_periodo[df_periodo['Instituição'].isin(bancos_selecionados)]
        else:
            # Usa Top N por Ativo Total no período selecionado
            top_bancos_t1 = _obter_top_instituicoes_por_ativo(df_periodo, top_n_scatter)
            df_scatter = df_periodo[df_periodo['Instituição'].isin(top_bancos_t1)]

        format_x = get_axis_format(var_x, df_scatter[var_x] if var_x in df_scatter.columns else None)
        format_y = get_axis_format(var_y, df_scatter[var_y] if var_y in df_scatter.columns else None)

        df_scatter_plot = df_scatter.copy()
        df_scatter_plot['x_display'] = _calcular_valores_display(df_scatter_plot[var_x], var_x, format_x)
        df_scatter_plot['y_display'] = _calcular_valores_display(df_scatter_plot[var_y], var_y, format_y)

        _log_diagnostico_basileia_scatter(df_scatter_plot, var_x, 'x_display', periodo_scatter, 't=1/x')
        _log_diagnostico_basileia_scatter(df_scatter_plot, var_y, 'y_display', periodo_scatter, 't=1/y')

        if var_size == 'Tamanho Fixo':
            tamanho_constante = 25
        else:
            format_size = get_axis_format(var_size, df_scatter[var_size] if var_size in df_scatter.columns else None)
            df_scatter_plot['size_display'] = _calcular_valores_display(df_scatter_plot[var_size], var_size, format_size)

        fig_scatter = go.Figure()
        cores_plotly = px.colors.qualitative.Plotly
        idx_cor = 0

        for instituicao in df_scatter_plot['Instituição'].unique():
            df_inst = df_scatter_plot[df_scatter_plot['Instituição'] == instituicao]
            cor = obter_cor_banco(instituicao)
            if not cor:
                cor = cores_plotly[idx_cor % len(cores_plotly)]
                idx_cor += 1

            if var_size == 'Tamanho Fixo':
                marker_size = tamanho_constante
            else:
                max_size_t1 = pd.to_numeric(df_scatter_plot['size_display'], errors='coerce').max()
                marker_size = (df_inst['size_display'] / max_size_t1 * 100) if pd.notna(max_size_t1) and max_size_t1 > 0 else 25

            x_label = scatter_internal_to_display.get(var_x, var_x)
            y_label = scatter_internal_to_display.get(var_y, var_y)
            x_val = df_inst['x_display'].iloc[0]
            y_val = df_inst['y_display'].iloc[0]

            size_line = ""
            texto = _scatter_compor_texto_label(
                instituicao,
                x_label,
                x_val,
                format_x,
                y_label,
                y_val,
                format_y,
            )
            if var_size != 'Tamanho Fixo' and 'size_display' in df_inst.columns:
                size_fmt = get_axis_format(var_size, df_scatter[var_size] if var_size in df_scatter.columns else None)
                size_label = scatter_internal_to_display.get(var_size, var_size)
                size_val = df_inst['size_display'].iloc[0]
                size_txt = _format_scatter_label_value(size_val, size_fmt, usar_mm_numeral=True)
                size_line = f"<br>{size_label}: {size_txt}"
                texto = _scatter_compor_texto_label(
                    instituicao,
                    x_label,
                    x_val,
                    format_x,
                    y_label,
                    y_val,
                    format_y,
                    size_label=size_label,
                    size_valor=size_val,
                    format_size=size_fmt,
                )

            fig_scatter.add_trace(go.Scatter(
                x=df_inst['x_display'],
                y=df_inst['y_display'],
                mode='markers+text' if mostrar_labels_scatter else 'markers',
                text=[texto],
                textposition='top center',
                texttemplate='%{text}',
                cliponaxis=False,
                textfont=dict(size=12, color='#1f2937'),
                name=instituicao,
                marker=dict(size=marker_size, color=cor, opacity=1.0, line=dict(width=1, color='white')),
                hovertemplate=f'<b>{instituicao}</b><br>{scatter_internal_to_display.get(var_x, var_x)}: %{{x:{format_x["tickformat"]}}}{format_x["ticksuffix"]}<br>{scatter_internal_to_display.get(var_y, var_y)}: %{{y:{format_y["tickformat"]}}}{format_y["ticksuffix"]}{size_line}<extra></extra>'
            ))

        # Título dinâmico - Scatter Plot t=1
        st.markdown("#### Scatter Plot t=1")
        if bancos_selecionados:
            titulo_scatter = f'{scatter_internal_to_display.get(var_y, var_y)} vs {scatter_internal_to_display.get(var_x, var_x)} - {periodo_scatter} ({len(df_scatter)} bancos)'
        else:
            titulo_scatter = f'{scatter_internal_to_display.get(var_y, var_y)} vs {scatter_internal_to_display.get(var_x, var_x)} - {periodo_scatter} ({pool_scatter})'

        fig_scatter.update_layout(
            title=titulo_scatter,
            xaxis_title=scatter_internal_to_display.get(var_x, var_x),
            yaxis_title=scatter_internal_to_display.get(var_y, var_y),
            height=650,
            plot_bgcolor='#f8f9fa',
            paper_bgcolor='white',
            showlegend=True,
            legend=dict(orientation="v", yanchor="top", y=1, xanchor="left", x=1.02),
            xaxis=dict(
                tickformat=format_x['tickformat'],
                tickprefix=format_x.get('tickprefix', ''),
                ticksuffix=format_x['ticksuffix'],
            ),
            yaxis=dict(
                tickformat=format_y['tickformat'],
                tickprefix=format_y.get('tickprefix', ''),
                ticksuffix=format_y['ticksuffix'],
            ),
            font=dict(family='IBM Plex Sans')
        )

        st.plotly_chart(fig_scatter, width='stretch')

        if st.session_state.get("modo_diagnostico"):
            with st.expander("diagnóstico scatter n=1"):
                st.caption(f"Memória df_periodo: {_df_mem_mb(df_periodo):.2f} MB")
                st.caption(f"Memória df_scatter: {_df_mem_mb(df_scatter):.2f} MB")
                st.caption(f"Recorte derivado: {diag_scatter_derived.get('linhas', 0)} linhas")
                st.caption(f"Memória recorte derivado: {diag_scatter_derived.get('mem_mb', 0):.2f} MB")
                st.caption(f"Tempo recorte derivado: {diag_scatter_derived.get('tempo_s', 0):.3f}s")

        # ============================================================
        # SCATTER PLOT t=2 - Comparação entre dois períodos
        # ============================================================
        st.markdown("---")
        st.markdown("#### Scatter Plot t=2")
        st.caption("Visualize a movimentação dos bancos entre dois períodos")
        mostrar_labels_scatter_n2 = st.toggle("data labels", value=False, key="scatter_labels_t2")

        # Seletores para os dois períodos
        col_p1, col_p2, col_p3, col_p4 = st.columns(4)

        with col_p1:
            var_x_n2 = st.selectbox(
                "eixo x",
                colunas_scatter,
                index=colunas_scatter.index('Índice de Basileia') if 'Índice de Basileia' in colunas_scatter else 0,
                key="var_x_n2"
            )
        with col_p2:
            var_y_n2 = st.selectbox(
                "eixo y",
                colunas_scatter,
                index=colunas_scatter.index('ROE YTD Ac. Anualizado (%)') if 'ROE YTD Ac. Anualizado (%)' in colunas_scatter else min(1, len(colunas_scatter) - 1),
                key="var_y_n2"
            )
        with col_p3:
            # Período inicial (Dez/2024 por padrão)
            _p_dez24 = _encontrar_periodo(periodos, 4, 2024)
            _idx_ini_n2 = periodos.index(_p_dez24) if _p_dez24 and _p_dez24 in periodos else (min(1, len(periodos) - 1) if len(periodos) > 1 else 0)
            periodo_inicial = st.selectbox(
                "período inicial",
                periodos,
                index=_idx_ini_n2,
                key="periodo_inicial_n2",
                format_func=periodo_para_exibicao
            )
        with col_p4:
            # Período subsequente (Set/2025 por padrão)
            _p_set25_n2 = _encontrar_periodo(periodos, 3, 2025)
            _idx_sub_n2 = periodos.index(_p_set25_n2) if _p_set25_n2 and _p_set25_n2 in periodos else 0
            periodo_subseq = st.selectbox(
                "período subsequente",
                periodos,
                index=_idx_sub_n2,
                key="periodo_subseq_n2",
                format_func=periodo_para_exibicao
            )

        var_x_n2 = scatter_display_to_internal.get(var_x_n2, var_x_n2)
        var_y_n2 = scatter_display_to_internal.get(var_y_n2, var_y_n2)

        # Segunda linha: tamanho
        col_n2_t1 = st.columns(1)[0]
        with col_n2_t1:
            opcoes_tamanho_n2 = ['Tamanho Fixo'] + colunas_scatter
            var_size_n2_ui = st.selectbox("tamanho", opcoes_tamanho_n2, index=0, key="var_size_n2")
            var_size_n2 = scatter_display_to_internal.get(var_size_n2_ui, var_size_n2_ui) if var_size_n2_ui != "Tamanho Fixo" else "Tamanho Fixo"

        # Terceira linha: Seleção de bancos
        col_n2_f = st.columns(1)[0]
        with col_n2_f:
            bancos_selecionados_n2 = st.multiselect(
                "selecionar bancos",
                todos_bancos,
                default=_default_scatter_bancos,
                key="bancos_multiselect_n2"
            )

        # Validação: períodos devem ser diferentes
        if periodo_inicial == periodo_subseq:
            st.warning("Selecione dois períodos diferentes para visualizar a movimentação.")
        else:
            # Filtra dados para os dois períodos (com métricas derivadas cacheadas)
            df_p1, diag_scatter_derived_p1 = get_scatter_periodo_df(
                periodo_inicial,
                _cache_version_token("principal"),
                _cache_version_token("derived_metrics"),
                _alias_signature(),
                bool(st.session_state.get('_dados_capital_mesclados', False)),
            )
            df_p2, diag_scatter_derived_p2 = get_scatter_periodo_df(
                periodo_subseq,
                _cache_version_token("principal"),
                _cache_version_token("derived_metrics"),
                _alias_signature(),
                bool(st.session_state.get('_dados_capital_mesclados', False)),
            )

            # Aplica seleção de bancos ou top N
            if bancos_selecionados_n2:
                df_p1 = df_p1[df_p1['Instituição'].isin(bancos_selecionados_n2)]
                df_p2 = df_p2[df_p2['Instituição'].isin(bancos_selecionados_n2)]
            else:
                # Usa Top N por Ativo Total no período mais recente entre inicial e subsequente
                periodo_ref_top_n2 = periodo_subseq
                if periodo_inicial in periodos and periodo_subseq in periodos:
                    periodo_ref_top_n2 = (
                        periodo_inicial
                        if periodos.index(periodo_inicial) < periodos.index(periodo_subseq)
                        else periodo_subseq
                    )
                df_ref_top_n2 = df_p1 if periodo_ref_top_n2 == periodo_inicial else df_p2
                top_bancos = _obter_top_instituicoes_por_ativo(df_ref_top_n2, top_n_scatter)
                df_p1 = df_p1[df_p1['Instituição'].isin(top_bancos)]
                df_p2 = df_p2[df_p2['Instituição'].isin(top_bancos)]

            # Encontra bancos presentes em ambos os períodos
            bancos_comuns = set(df_p1['Instituição'].unique()) & set(df_p2['Instituição'].unique())

            if len(bancos_comuns) == 0:
                st.warning("Nenhum banco encontrado em ambos os períodos selecionados.")
            else:
                # Formatos dos eixos
                format_x_n2 = get_axis_format(var_x_n2, df_p1[var_x_n2] if var_x_n2 in df_p1.columns else None)
                format_y_n2 = get_axis_format(var_y_n2, df_p1[var_y_n2] if var_y_n2 in df_p1.columns else None)

                # Prepara dados com valores de exibição
                df_p1['x_display'] = _calcular_valores_display(df_p1[var_x_n2], var_x_n2, format_x_n2)
                df_p1['y_display'] = _calcular_valores_display(df_p1[var_y_n2], var_y_n2, format_y_n2)
                df_p2['x_display'] = _calcular_valores_display(df_p2[var_x_n2], var_x_n2, format_x_n2)
                df_p2['y_display'] = _calcular_valores_display(df_p2[var_y_n2], var_y_n2, format_y_n2)

                _log_diagnostico_basileia_scatter(df_p1, var_x_n2, 'x_display', periodo_inicial, 't=2/p1/x')
                _log_diagnostico_basileia_scatter(df_p1, var_y_n2, 'y_display', periodo_inicial, 't=2/p1/y')
                _log_diagnostico_basileia_scatter(df_p2, var_x_n2, 'x_display', periodo_subseq, 't=2/p2/x')
                _log_diagnostico_basileia_scatter(df_p2, var_y_n2, 'y_display', periodo_subseq, 't=2/p2/y')

                # Tamanho dos pontos
                if var_size_n2 != 'Tamanho Fixo':
                    format_size_n2 = get_axis_format(var_size_n2, df_p1[var_size_n2] if var_size_n2 in df_p1.columns else None)
                    df_p1['size_display'] = _calcular_valores_display(df_p1[var_size_n2], var_size_n2, format_size_n2)
                    df_p2['size_display'] = _calcular_valores_display(df_p2[var_size_n2], var_size_n2, format_size_n2)
                    max_size = max(df_p1['size_display'].max(), df_p2['size_display'].max())

                fig_scatter_n2 = go.Figure()
                cores_plotly = px.colors.qualitative.Plotly
                idx_cor_n2 = 0

                for instituicao in sorted(bancos_comuns):
                    # Dados do período inicial
                    row_p1 = df_p1[df_p1['Instituição'] == instituicao]
                    # Dados do período subsequente
                    row_p2 = df_p2[df_p2['Instituição'] == instituicao]

                    if row_p1.empty or row_p2.empty:
                        continue

                    x1 = row_p1['x_display'].values[0]
                    y1 = row_p1['y_display'].values[0]
                    x2 = row_p2['x_display'].values[0]
                    y2 = row_p2['y_display'].values[0]

                    # Cor do banco
                    cor = obter_cor_banco(instituicao)
                    if not cor:
                        cor = cores_plotly[idx_cor_n2 % len(cores_plotly)]
                        idx_cor_n2 += 1

                    # Tamanho dos marcadores
                    if var_size_n2 == 'Tamanho Fixo':
                        marker_size_p1 = 20
                        marker_size_p2 = 20
                    else:
                        marker_size_p1 = row_p1['size_display'].values[0] / max_size * 80 if max_size > 0 else 20
                        marker_size_p2 = row_p2['size_display'].values[0] / max_size * 80 if max_size > 0 else 20

                    # Adiciona linha conectando os dois pontos (seta)
                    fig_scatter_n2.add_trace(go.Scatter(
                        x=[x1, x2],
                        y=[y1, y2],
                        mode='lines',
                        line=dict(color=cor, width=2),
                        showlegend=False,
                        hoverinfo='skip'
                    ))

                    x_label_n2 = scatter_internal_to_display.get(var_x_n2, var_x_n2)
                    y_label_n2 = scatter_internal_to_display.get(var_y_n2, var_y_n2)
                    size_label_n2 = scatter_internal_to_display.get(var_size_n2, var_size_n2) if var_size_n2 != 'Tamanho Fixo' else None
                    size_fmt_n2 = get_axis_format(var_size_n2, df_p1[var_size_n2] if var_size_n2 in df_p1.columns else None) if var_size_n2 != 'Tamanho Fixo' else None
                    size_val_p1 = row_p1['size_display'].values[0] if var_size_n2 != 'Tamanho Fixo' and 'size_display' in row_p1.columns else None
                    size_val_p2 = row_p2['size_display'].values[0] if var_size_n2 != 'Tamanho Fixo' and 'size_display' in row_p2.columns else None

                    texto_p1 = _scatter_compor_texto_label(
                        instituicao,
                        x_label_n2,
                        x1,
                        format_x_n2,
                        y_label_n2,
                        y1,
                        format_y_n2,
                        size_label=size_label_n2,
                        size_valor=size_val_p1,
                        format_size=size_fmt_n2,
                    )
                    texto_p2 = _scatter_compor_texto_label(
                        None,
                        x_label_n2,
                        x2,
                        format_x_n2,
                        y_label_n2,
                        y2,
                        format_y_n2,
                        size_label=size_label_n2,
                        size_valor=size_val_p2,
                        format_size=size_fmt_n2,
                    )

                    # Ponto do período inicial (círculo vazio/anel)
                    fig_scatter_n2.add_trace(go.Scatter(
                        x=[x1],
                        y=[y1],
                        mode='markers+text' if mostrar_labels_scatter_n2 else 'markers',
                        text=[texto_p1],
                        textposition='top center',
                        texttemplate='%{text}',
                        cliponaxis=False,
                        textfont=dict(size=11, color='#1f2937'),
                        name=f'{instituicao} ({periodo_inicial})',
                        marker=dict(
                            size=marker_size_p1,
                            color='white',
                            opacity=1.0,
                            line=dict(width=3, color=cor)
                        ),
                        hovertemplate=f'<b>{instituicao}</b> ({periodo_inicial})<br>{x_label_n2}: %{{x:{format_x_n2["tickformat"]}}}{format_x_n2["ticksuffix"]}<br>{y_label_n2}: %{{y:{format_y_n2["tickformat"]}}}{format_y_n2["ticksuffix"]}<extra></extra>',
                        legendgroup=instituicao,
                        showlegend=False
                    ))

                    # Ponto do período subsequente (círculo cheio com seta)
                    fig_scatter_n2.add_trace(go.Scatter(
                        x=[x2],
                        y=[y2],
                        mode='markers+text' if mostrar_labels_scatter_n2 else 'markers',
                        text=[texto_p2],
                        textposition='top center',
                        texttemplate='%{text}',
                        cliponaxis=False,
                        textfont=dict(size=11, color='#1f2937'),
                        name=instituicao,
                        marker=dict(
                            size=marker_size_p2,
                            color=cor,
                            opacity=1.0,
                            line=dict(width=1, color='white'),
                            symbol='circle'
                        ),
                        hovertemplate=f'<b>{instituicao}</b> ({periodo_subseq})<br>{x_label_n2}: %{{x:{format_x_n2["tickformat"]}}}{format_x_n2["ticksuffix"]}<br>{y_label_n2}: %{{y:{format_y_n2["tickformat"]}}}{format_y_n2["ticksuffix"]}<extra></extra>',
                        legendgroup=instituicao,
                        showlegend=True
                    ))

                    # Adiciona seta (annotation) para indicar direção
                    fig_scatter_n2.add_annotation(
                        x=x2,
                        y=y2,
                        ax=x1,
                        ay=y1,
                        xref='x',
                        yref='y',
                        axref='x',
                        ayref='y',
                        showarrow=True,
                        arrowhead=2,
                        arrowsize=1.5,
                        arrowwidth=2,
                        arrowcolor=cor,
                        opacity=0.7
                    )

                # Título do gráfico n=2
                if bancos_selecionados_n2:
                    titulo_scatter_n2 = f'{scatter_internal_to_display.get(var_y_n2, var_y_n2)} vs {scatter_internal_to_display.get(var_x_n2, var_x_n2)} - {periodo_inicial} → {periodo_subseq} ({len(bancos_comuns)} bancos)'
                else:
                    titulo_scatter_n2 = f'{scatter_internal_to_display.get(var_y_n2, var_y_n2)} vs {scatter_internal_to_display.get(var_x_n2, var_x_n2)} - {periodo_inicial} → {periodo_subseq} ({pool_scatter})'

                fig_scatter_n2.update_layout(
                    title=titulo_scatter_n2,
                    xaxis_title=scatter_internal_to_display.get(var_x_n2, var_x_n2),
                    yaxis_title=scatter_internal_to_display.get(var_y_n2, var_y_n2),
                    height=650,
                    plot_bgcolor='#f8f9fa',
                    paper_bgcolor='white',
                    showlegend=True,
                    legend=dict(orientation="v", yanchor="top", y=1, xanchor="left", x=1.02),
                    xaxis=dict(
                        tickformat=format_x_n2['tickformat'],
                        tickprefix=format_x_n2.get('tickprefix', ''),
                        ticksuffix=format_x_n2['ticksuffix'],
                    ),
                    yaxis=dict(
                        tickformat=format_y_n2['tickformat'],
                        tickprefix=format_y_n2.get('tickprefix', ''),
                        ticksuffix=format_y_n2['ticksuffix'],
                    ),
                    font=dict(family='IBM Plex Sans')
                )

                st.plotly_chart(fig_scatter_n2, width='stretch')

                # Legenda explicativa
                st.caption("○ Círculo vazio = período inicial | ● Círculo cheio = período subsequente | → Seta indica direção da movimentação")

                if st.session_state.get("modo_diagnostico"):
                    with st.expander("diagnóstico scatter n=2"):
                        st.caption(f"Memória df_p1: {_df_mem_mb(df_p1):.2f} MB")
                        st.caption(f"Memória df_p2: {_df_mem_mb(df_p2):.2f} MB")
                        st.caption(f"Recorte derivado p1: {diag_scatter_derived_p1.get('linhas', 0)} linhas")
                        st.caption(f"Recorte derivado p2: {diag_scatter_derived_p2.get('linhas', 0)} linhas")
                        st.caption(f"Memória recorte derivado p1: {diag_scatter_derived_p1.get('mem_mb', 0):.2f} MB")
                        st.caption(f"Memória recorte derivado p2: {diag_scatter_derived_p2.get('mem_mb', 0):.2f} MB")
                        st.caption(f"Tempo recorte derivado p1: {diag_scatter_derived_p1.get('tempo_s', 0):.3f}s")
                        st.caption(f"Tempo recorte derivado p2: {diag_scatter_derived_p2.get('tempo_s', 0):.3f}s")

    else:
        st.caption("Use o botão de carregamento acima para abrir o Scatter imediatamente.")

elif menu == "Rankings":
    if _garantir_dados_principais("Rankings"):
        if not st.session_state.get('_dados_capital_mesclados'):
            carregar_dados_capital()
            if 'dados_capital' in st.session_state and st.session_state['dados_capital']:
                st.session_state['dados_periodos'] = mesclar_dados_capital(
                    st.session_state['dados_periodos'],
                    st.session_state['dados_capital']
                )
                st.session_state['_dados_capital_mesclados'] = True

        _perf_start("rankings_base_df")
        df = _get_rankings_base_df(
            _cache_version_token("principal"),
            _cache_version_token("capital"),
            bool(st.session_state.get('_dados_capital_mesclados', False)),
            _alias_signature(),
        )
        print(_perf_log("rankings_base_df"))

        periodos_disponiveis = ordenar_periodos(df['Período'].dropna().unique())
        periodos_dropdown = ordenar_periodos(df['Período'].dropna().unique(), reverso=True)

        st.markdown("### ranking")
        opcoes_grafico = ["Ranking (barras)", "Deltas (barras)", "Tabela"]
        if st.session_state.get("grafico_rankings_toggle_v2") not in opcoes_grafico:
            st.session_state["grafico_rankings_toggle_v2"] = opcoes_grafico[0]
        grafico_escolhido = st.radio(
            "gráfico",
            opcoes_grafico,
            key="grafico_rankings_toggle_v2",
            index=0,
            horizontal=True
        )
        if grafico_escolhido.startswith("Ranking"):
            grafico_base = "Ranking"
        elif grafico_escolhido == "Tabela":
            grafico_base = "Tabela"
        else:
            grafico_base = "Deltas (antes e depois)"

        indicadores_config = {
            'Ativo Total': ['Ativo Total'],
            'Carteira de Crédito*': ['Carteira de Crédito*', 'Carteira de Crédito Bruta', 'Carteira de Crédito'],
            'Core Funding*': ['Core Funding*', 'Core Funding', 'Captações'],
            'Patrimônio Líquido': ['Patrimônio Líquido'],
            'Índice de Capital Principal (CET1)': ['Índice de Capital Principal (CET1)', 'Índice de Capital Principal'],
            'Índice de Capital T1 (%)': ['Índice de Capital T1 (%)', 'Índice de Capital T1', 'Índice de Capital Nível I', 'Índice Capital Nível I', 'Índice de Capital Nivel I', 'Índice Capital T1'],
            'Índice de Basileia Total (%)': ['Índice de Basileia Total (%)', 'Índice de Basileia', 'Índice de Basileia Total'],
            'Lucro Líquido Acumulado YTD': ['Lucro Líquido Acumulado YTD'],
            'Lucro Líquido Trimestral': ['Lucro Líquido Trimestral'],
            'ROE Trim. Anualizado (%)': ['ROE trimestral anualizado (%)', 'ROE Trim. Anualizado (%)', 'ROE Trimestral An. (%)'],
            'ROE Ac. Anualizado (%)': ['ROE Ac. Anualizado (%)', 'ROE Ac. YTD an. (%)'],
        }

        indicadores_disponiveis = {}
        for label, colunas in indicadores_config.items():
            coluna_valida = next((col for col in colunas if col in df.columns), None)
            if coluna_valida:
                indicadores_disponiveis[label] = coluna_valida

        if not indicadores_disponiveis:
            st.warning("nenhum dos indicadores requeridos foi encontrado nos dados atuais.")
        else:
            periodos = ordenar_periodos(df['Período'].dropna().unique(), reverso=True)
            ordem_prioritaria = [
                'Ativo Total',
                'Carteira de Crédito*',
                'Core Funding*',
                'Patrimônio Líquido',
                'Índice de Capital Principal (CET1)',
                'Índice de Capital T1 (%)',
                'Índice de Basileia Total (%)',
                'Lucro Líquido Acumulado YTD',
                'Lucro Líquido Trimestral',
                'ROE Trim. Anualizado (%)',
                'ROE Ac. Anualizado (%)',
            ]
            indicadores_ordenados = [i for i in ordem_prioritaria if i in indicadores_disponiveis]
            indicadores_restantes = [i for i in indicadores_disponiveis.keys() if i not in indicadores_ordenados]
            indicadores_ordenados.extend(indicadores_restantes)

            # Mini-glossário para popovers inline nos Rankings
            _RANKINGS_GLOSSARIO = {
                'Ativo Total': 'Padrão COSIF. Soma de todos os ativos do conglomerado prudencial.',
                'Carteira de Crédito*': 'Soma do Valor Contábil Bruto (e1+f1+g1+h1) no Relatório de Ativo (Rel. 2).',
                'Core Funding*': 'Captações (e) no Relatório de Passivo; a partir de 2025, soma-se Dívida Subordinada (h).',
                'Patrimônio Líquido': 'Padrão COSIF.',
                'Índice de Capital Principal (CET1)': 'Capital Principal ÷ RWA Total. Indicador de solidez patrimonial regulatório (mínimo exigido: 4,5% + ACPs).',
                'Índice de Capital T1 (%)': 'Patrimônio de Referência Nível I ÷ RWA Total. Equivale a (CET1 + AT1) ÷ RWA Total.',
                'Índice de Basileia Total (%)': 'Patrimônio de Referência ÷ RWA Total. Índice global de adequação de capital.',
                'Lucro Líquido Acumulado YTD': 'Lucro líquido acumulado no ano-calendário até o final do período (Jan–Set, Jan–Jun etc.).',
                'Lucro Líquido Trimestral': 'Lucro líquido do trimestre de referência (isolado).',
                'ROE Trim. Anualizado (%)': 'ROE trimestral anualizado: (LL Trimestral × 4) ÷ PL Médio × 100. PL Médio = (PL período + PL Dez anterior) / 2.',
                'ROE Ac. Anualizado (%)': '(LL YTD × fator de anualização) ÷ PL Médio.\nPL Médio = (PL período + PL Dez anterior) / 2.\nFatores: Mar=4×, Jun=2×, Set≈1,33×, Dez=1×.',
            }

            col_periodo, col_indicador = st.columns([1.2, 1.9])
            with col_periodo:
                _idx_periodo_rank = 0
                _p_set25 = _encontrar_periodo(periodos, 3, 2025)
                if _p_set25 and _p_set25 in periodos:
                    _idx_periodo_rank = periodos.index(_p_set25)
                periodo_resumo = st.multiselect(
                    "períodos",
                    periodos,
                    default=[periodos[_idx_periodo_rank]] if periodos else [],
                    key="periodos_resumo_v2",
                    format_func=periodo_para_exibicao
                )
                if not periodo_resumo:
                    periodo_resumo = [periodos[0]] if periodos else []
            with col_indicador:
                indicador_label = st.selectbox(
                    "indicador",
                    indicadores_ordenados,
                    key="indicador_resumo"
                )
            coluna_peso_resumo = None
            tipo_media_label = "Média simples"
            modo_ordenacao = "Ordenar por valor"
            # Evita regressão de parsing em deploy: manter ajuda inline (sem st.popover neste bloco).
            _def = _RANKINGS_GLOSSARIO.get(indicador_label)
            if _def:
                st.caption(f"info — {indicador_label}: {_def}")
            else:
                st.caption("info — definição não disponível; consulte o Glossário.")

            periodo_pool_ref = periodo_resumo[0] if periodo_resumo else None
            df_periodo = df[df['Período'] == periodo_pool_ref].copy() if periodo_pool_ref else pd.DataFrame()
            periodo_resumo_base = periodo_pool_ref

            bancos_todos = df_periodo['Instituição'].dropna().unique().tolist()
            dict_aliases = st.session_state.get('dict_aliases', {})
            bancos_todos = ordenar_bancos_com_alias(bancos_todos, dict_aliases)

            indicador_col = indicadores_disponiveis[indicador_label]

            _default_bancos_rank = _encontrar_bancos_default(bancos_todos)
            col_pool, col_bancos, col_ordem = st.columns([1.1, 2.2, 1.2])
            with col_pool:
                pool_base = st.selectbox(
                    "pool base",
                    ["Top 5", "Top 10", "Top 20", "Manual"],
                    index=1,
                    key="ranking_pool_base_v2"
                )
                top_map = {"Top 5": 5, "Top 10": 10, "Top 20": 20}
                bancos_pool = _obter_top_instituicoes_por_ativo(df_periodo, top_map.get(pool_base, 0)) if pool_base != "Manual" else []
            with col_bancos:
                bancos_manualmente_adicionados = st.multiselect(
                    "adicionar instituições (manual)",
                    bancos_todos,
                    default=[] if pool_base != "Manual" else _default_bancos_rank,
                    key="bancos_resumo_v2",
                    max_selections=40
                )
                bancos_selecionados = list(dict.fromkeys((bancos_pool or []) + (bancos_manualmente_adicionados or [])))
                if len(bancos_selecionados) > 5 and len(periodo_resumo) > 4:
                    st.warning("com mais de 5 IFs, limite de 4 períodos aplicado para legibilidade.")
                    periodo_resumo = periodo_resumo[:4]
            with col_ordem:
                direcao_top = st.radio(
                    "ordem",
                    ["Maior → Menor", "Menor → Maior"],
                    horizontal=True,
                    key="ordem_resumo"
                )
                _indicador_toggle_key = "ranking_data_labels_last_indicator"
                if st.session_state.get(_indicador_toggle_key) != indicador_label:
                    st.session_state["ranking_data_labels_toggle"] = True
                    st.session_state[_indicador_toggle_key] = indicador_label
                mostrar_data_labels = st.toggle(
                    "Exibir valores",
                    value=st.session_state.get("ranking_data_labels_toggle", True),
                    key="ranking_data_labels_toggle",
                    help="Mostra/oculta os valores diretamente nas barras do gráfico.",
                )

            format_info = get_axis_format(indicador_col)
            if indicador_label == "Índice de Capital Principal (CET1)":
                format_info = {**format_info, 'tickformat': '.2f'}

            paleta_itau_bba = ["#1A1A1A", "#EE7203", "#6D6E71", "#B0B0B0", "#D9C8A9"]
            cor_unica_cross_section = "#1A1A1A"

            def _casas_decimais_unicas(valores: list[float], casas_iniciais: int = 1, max_casas: int = 6) -> int:
                valores_validos = [float(v) for v in valores if pd.notna(v)]
                if len(valores_validos) <= 1:
                    return casas_iniciais
                distintos = sorted(set(valores_validos))
                if len(distintos) <= 1:
                    return casas_iniciais
                for casas in range(casas_iniciais, max_casas + 1):
                    formatados = [f"{v:.{casas}f}" for v in distintos]
                    if len(formatados) == len(set(formatados)):
                        return casas
                return max_casas

            def _formatar_br(valor: float, casas: int, sufixo: str = "", incluir_sinal: bool = False) -> str:
                if valor is None or pd.isna(valor):
                    return "N/D"
                base = f"{float(valor):+,.{casas}f}" if incluir_sinal else f"{float(valor):,.{casas}f}"
                base = base.replace(",", "X").replace(".", ",").replace("X", ".")
                return f"{base}{sufixo}"

            def _escala_monetaria_display(valores: list[float]) -> tuple[float, str]:
                vals = [abs(float(v)) for v in valores if v is not None and pd.notna(v)]
                if not vals:
                    return 1.0, "MM"
                vmax = max(vals)
                if vmax >= 1_000_000:
                    return 1_000_000.0, "tri"
                if vmax >= 1_000:
                    return 1_000.0, "bi"
                return 1.0, "MM"

            def _formatar_valor_ranking(valor: float, variavel_ref: str, valores_contexto: Optional[list[float]] = None, incluir_sinal: bool = False) -> str:
                if valor is None or pd.isna(valor):
                    return "N/D"
                if _is_variavel_percentual(variavel_ref):
                    valor_display = _calcular_valores_display(
                        pd.Series([valor]),
                        variavel_ref,
                        get_axis_format(variavel_ref),
                    ).iloc[0]
                    return _formatar_br(valor_display, 2, "%", incluir_sinal=incluir_sinal)
                if variavel_ref in VARS_MOEDAS:
                    div, unidade = _escala_monetaria_display(valores_contexto or [valor])
                    return f"R$ {_formatar_br(float(valor) / div, 2, f' {unidade}', incluir_sinal=incluir_sinal)}"
                return _formatar_br(valor, 2, incluir_sinal=incluir_sinal)

            def _usar_escala_dinamica_memoria(indicador_ref: str | None, coluna_ref: str | None = None) -> bool:
                texto = " ".join([str(indicador_ref or ""), str(coluna_ref or "")]).lower()
                if not texto:
                    return False
                alvos = (
                    "ativo total",
                    "carteira de crédito",
                    "crowdfunding",
                    "patrimônio líquido",
                    "lucro líquido acumulado ytd",
                    "lucro líquido trimestral",
                    "roe ac. anualizado",
                    "roe acumulado anualizado",
                    "roi ac anualizado",
                )
                return any(chave in texto for chave in alvos)

            def formatar_numero(valor, fmt_info, incluir_sinal=False, variavel_ref: Optional[str] = None):
                if valor is None or pd.isna(valor):
                    return "N/D"
                try:
                    valor_display = float(valor)
                except Exception:
                    return "N/D"
                if variavel_ref:
                    return _formatar_valor_ranking(valor_display, variavel_ref, [valor_display], incluir_sinal=incluir_sinal)
                valor_formatado = format(valor_display, fmt_info['tickformat'])
                if incluir_sinal and valor_display > 0:
                    valor_formatado = f"+{valor_formatado}"
                valor_formatado = valor_formatado.replace(",", "X").replace(".", ",").replace("X", ".")
                return f"{valor_formatado}{fmt_info['ticksuffix']}"

            def _renderizar_memoria_roe_rankings(
                df_base_rankings: pd.DataFrame,
                bancos_alvo: list[str],
                periodos_alvo: list[str],
                indicador_atual: str,
            ) -> None:
                if indicador_atual != "ROE Trim. Anualizado (%)":
                    return
                if not bancos_alvo or not periodos_alvo:
                    return

                df_memoria = _build_memoria_calculo_roe_rankings(df_base_rankings, bancos_alvo, periodos_alvo)
                if df_memoria.empty:
                    st.info("memória de cálculo indisponível para os filtros atuais.")
                    return

                ordem_componentes = [
                    "LL acumulado YTD (R$)",
                    "LL trimestral (R$)",
                    "LL trimestral × 4 (R$)",
                    "PL data-base (R$)",
                    "PL dez/anterior (R$)",
                    "PL médio (R$)",
                    "= (LL trim × 4) / PL médio",
                ]

                with st.expander("Memória de cálculo — ROE Trim. Anualizado (%)", expanded=False):
                    _mem_tabs = st.tabs(bancos_alvo)
                    for _mem_tab, banco in zip(_mem_tabs, bancos_alvo):
                        with _mem_tab:
                            df_inst = df_memoria[df_memoria["Instituição"] == banco].copy()
                            if df_inst.empty:
                                st.caption("sem dados para esta instituição nos períodos selecionados.")
                                continue

                            pivot = (
                                df_inst.pivot_table(
                                    index="componente",
                                    columns="Período",
                                    values="valor",
                                    aggfunc="first",
                                )
                                .reindex(ordem_componentes)
                                .reset_index()
                            )
                            colunas_periodo = [p for p in periodos_alvo if p in pivot.columns]
                            mapa_periodos = {p: formatar_periodo_mm_yyyy(p) for p in colunas_periodo}
                            pivot = pivot.rename(columns=mapa_periodos)
                            colunas_fmt = [mapa_periodos[p] for p in colunas_periodo]

                            for col_fmt in colunas_fmt:
                                pivot[col_fmt] = pivot.apply(
                                    lambda row: _formatar_ptbr_memoria_roe(
                                        row[col_fmt],
                                        "percentual" if row["componente"] == "= (LL trim × 4) / PL médio" else "monetario",
                                    ),
                                    axis=1,
                                )

                            linhas_negativas = set(
                                df_inst[
                                    (df_inst["componente"] == "LL trimestral (R$)")
                                    & (pd.to_numeric(df_inst["valor"], errors="coerce") < 0)
                                ]["Período"].tolist()
                            )
                            colunas_negativas = {mapa_periodos[p] for p in linhas_negativas if p in mapa_periodos}

                            def _style_memoria_row(row):
                                estilos = [""] * len(row)
                                componente = row.iloc[0]
                                for i, col in enumerate(row.index):
                                    if col == "componente":
                                        if componente == "= (LL trim × 4) / PL médio":
                                            estilos[i] = "font-family: monospace; color: #666666; border-bottom: 2px solid #D9D9D9;"
                                        else:
                                            estilos[i] = "padding-left: 24px; font-style: italic; color: #666666; background-color: #f7f7f7;"
                                        continue
                                    valor_txt = row[col]
                                    style_parts = []
                                    if isinstance(valor_txt, str) and valor_txt.startswith("-"):
                                        style_parts.append("color: #B42318;")
                                    if componente == "LL trimestral (R$)" and col in colunas_negativas:
                                        style_parts.append("background-color: #FFF4CE;")
                                    if componente == "= (LL trim × 4) / PL médio":
                                        style_parts.append("font-weight: 600;")
                                        style_parts.append("border-bottom: 2px solid #D9D9D9;")
                                    elif not style_parts:
                                        style_parts.append("background-color: #f7f7f7;")
                                    estilos[i] = " ".join(style_parts)
                                return estilos

                            st.dataframe(
                                pivot.style.apply(_style_memoria_row, axis=1),
                                use_container_width=True,
                                hide_index=True,
                            )

                            st.caption("= (LL trim × 4) / PL médio")

            def _renderizar_memoria_detalhada_pivot(
                df_memoria: pd.DataFrame,
                bancos_alvo: list[str],
                periodos_alvo: list[str],
                titulo: str,
                ordem_componentes: list[str],
                componente_formula: str,
                componente_fator: str | None = None,
            ) -> None:
                """Renderiza memória de cálculo detalhada no formato pivot (componente × período).

                Mesmo padrão visual do ROE Trim. Anualizado.
                """
                with st.expander(f"Memória de cálculo — {titulo}", expanded=False):
                    _mem_tabs = st.tabs(bancos_alvo)
                    for _mem_tab, banco in zip(_mem_tabs, bancos_alvo):
                        with _mem_tab:
                            df_inst = df_memoria[df_memoria["Instituição"] == banco].copy()
                            if df_inst.empty:
                                st.caption("sem dados para esta instituição nos períodos selecionados.")
                                continue

                            pivot = (
                                df_inst.pivot_table(
                                    index="componente",
                                    columns="Período",
                                    values="valor",
                                    aggfunc="first",
                                )
                                .reindex(ordem_componentes)
                                .reset_index()
                            )
                            colunas_periodo = [p for p in periodos_alvo if p in pivot.columns]
                            mapa_periodos = {p: formatar_periodo_mm_yyyy(p) for p in colunas_periodo}
                            pivot = pivot.rename(columns=mapa_periodos)
                            colunas_fmt = [mapa_periodos[p] for p in colunas_periodo]

                            _comp_formula = componente_formula
                            _comp_fator = componente_fator

                            for col_fmt in colunas_fmt:
                                pivot[col_fmt] = pivot.apply(
                                    lambda row, _cf=col_fmt: (
                                        _formatar_ptbr_memoria_roe(row[_cf], "percentual")
                                        if row["componente"] == _comp_formula
                                        else (
                                            f"{float(row[_cf]):.2f}×".replace(".", ",")
                                            if _comp_fator and row["componente"] == _comp_fator and pd.notna(row[_cf])
                                            else _formatar_ptbr_memoria_roe(row[_cf], "monetario")
                                        )
                                    ),
                                    axis=1,
                                )

                            def _style_memoria_detail(row):
                                estilos = [""] * len(row)
                                componente = row.iloc[0]
                                for i, col in enumerate(row.index):
                                    if col == "componente":
                                        if componente == _comp_formula:
                                            estilos[i] = "font-family: monospace; color: #666666; border-bottom: 2px solid #D9D9D9;"
                                        else:
                                            estilos[i] = "padding-left: 24px; font-style: italic; color: #666666; background-color: #f7f7f7;"
                                        continue
                                    valor_txt = row[col]
                                    style_parts = []
                                    if isinstance(valor_txt, str) and valor_txt.startswith("-"):
                                        style_parts.append("color: #B42318;")
                                    if componente == _comp_formula:
                                        style_parts.append("font-weight: 600;")
                                        style_parts.append("border-bottom: 2px solid #D9D9D9;")
                                    elif not style_parts:
                                        style_parts.append("background-color: #f7f7f7;")
                                    estilos[i] = " ".join(style_parts)
                                return estilos

                            st.dataframe(
                                pivot.style.apply(_style_memoria_detail, axis=1),
                                use_container_width=True,
                                hide_index=True,
                            )

                            st.caption(componente_formula)

            def _renderizar_memoria_indicador_rankings(
                df_base_rankings: pd.DataFrame,
                bancos_alvo: list[str],
                periodos_alvo: list[str],
                indicador_atual: str,
                coluna_indicador: str,
                mapa_glossario: dict[str, str],
            ) -> None:
                if not bancos_alvo or not periodos_alvo:
                    return

                # --- Indicadores com memória detalhada (pivot componente × período) ---

                if indicador_atual == "Índice de Capital Principal (CET1)":
                    df_memoria = _build_memoria_calculo_cet1_rankings(df_base_rankings, bancos_alvo, periodos_alvo)
                    if not df_memoria.empty:
                        _renderizar_memoria_detalhada_pivot(
                            df_memoria, bancos_alvo, periodos_alvo,
                            titulo=indicador_atual,
                            ordem_componentes=[
                                "Capital Principal (R$ MM)",
                                "RWA Total (R$ MM)",
                                "= Capital Principal ÷ RWA Total",
                            ],
                            componente_formula="= Capital Principal ÷ RWA Total",
                        )
                        return

                if indicador_atual == "Índice de Basileia Total (%)":
                    df_memoria = _build_memoria_calculo_basileia_rankings(df_base_rankings, bancos_alvo, periodos_alvo)
                    if not df_memoria.empty:
                        _renderizar_memoria_detalhada_pivot(
                            df_memoria, bancos_alvo, periodos_alvo,
                            titulo=indicador_atual,
                            ordem_componentes=[
                                "Capital Principal (R$ MM)",
                                "Capital Complementar (R$ MM)",
                                "Capital Nível II (R$ MM)",
                                "PR = CP + CC + N2 (R$ MM)",
                                "RWA Total (R$ MM)",
                                "= PR ÷ RWA Total",
                            ],
                            componente_formula="= PR ÷ RWA Total",
                        )
                        return

                if indicador_atual == "ROE Ac. Anualizado (%)":
                    df_memoria = _build_memoria_calculo_roe_ac_rankings(df_base_rankings, bancos_alvo, periodos_alvo)
                    if not df_memoria.empty:
                        _renderizar_memoria_detalhada_pivot(
                            df_memoria, bancos_alvo, periodos_alvo,
                            titulo=indicador_atual,
                            ordem_componentes=[
                                "LL acumulado YTD (R$)",
                                "Fator de anualização",
                                "LL YTD × fator (R$)",
                                "PL data-base (R$)",
                                "PL dez/anterior (R$)",
                                "PL médio (R$)",
                                "= (LL YTD × fator) / PL médio",
                            ],
                            componente_formula="= (LL YTD × fator) / PL médio",
                            componente_fator="Fator de anualização",
                        )
                        return

                # --- Fallback: indicadores simples (valor final + regra) ---
                df_mem = df_base_rankings[
                    (df_base_rankings["Instituição"].isin(bancos_alvo))
                    & (df_base_rankings["Período"].isin(periodos_alvo))
                ].copy()
                if df_mem.empty or coluna_indicador not in df_mem.columns:
                    return

                with st.expander(f"Memória de cálculo — {indicador_atual}", expanded=False):
                    tabs_mem = st.tabs(bancos_alvo)
                    for aba_mem, banco_mem in zip(tabs_mem, bancos_alvo):
                        with aba_mem:
                            rec = df_mem[df_mem["Instituição"] == banco_mem][["Período", coluna_indicador]].copy()
                            if rec.empty:
                                st.caption("sem dados para esta instituição nos períodos selecionados.")
                                continue
                            rec["valor_num"] = pd.to_numeric(rec[coluna_indicador], errors="coerce")
                            valores_ctx = rec["valor_num"].dropna().tolist()
                            usar_escala_dinamica = _usar_escala_dinamica_memoria(indicador_atual, coluna_indicador)
                            rec["valor_formatado"] = rec["valor_num"].apply(
                                lambda v: (
                                    _formatar_ptbr_memoria_roe(v, "monetario")
                                    if usar_escala_dinamica
                                    else _formatar_valor_ranking(v, coluna_indicador, valores_ctx)
                                )
                            )
                            rec["Período"] = rec["Período"].map(formatar_periodo_mm_yyyy)
                            rec["Passo"] = "Valor final do indicador"
                            rec["Regra"] = mapa_glossario.get(indicador_atual, "Regra não disponível.")
                            st.dataframe(
                                rec[["Período", "Passo", "valor_formatado", "Regra"]].rename(
                                    columns={"valor_formatado": "Valor"}
                                ),
                                use_container_width=True,
                                hide_index=True,
                            )

            def _renderizar_memoria_delta_rankings(
                dados_delta: list[dict],
                indicador_atual: str,
                periodo_inicial: str,
                periodo_subsequente: str,
                coluna_variavel_delta: str | None = None,
            ) -> None:
                if not dados_delta:
                    return
                bancos_delta = [d.get("instituicao") for d in dados_delta if d.get("instituicao")]
                if not bancos_delta:
                    return
                _col_ref = coluna_variavel_delta or indicador_col
                with st.expander(f"Memória de cálculo — Deltas ({indicador_atual})", expanded=False):
                    tabs_delta = st.tabs(bancos_delta)
                    for tab_delta, banco_delta in zip(tabs_delta, bancos_delta):
                        with tab_delta:
                            linha = next((d for d in dados_delta if d.get("instituicao") == banco_delta), None)
                            if not linha:
                                st.caption("sem dados para esta instituição.")
                                continue
                            mem_df = pd.DataFrame(
                                [
                                    {"Passo": f"Valor {formatar_periodo_mm_yyyy(periodo_inicial)}", "Valor": linha.get("valor_ini")},
                                    {"Passo": f"Valor {formatar_periodo_mm_yyyy(periodo_subsequente)}", "Valor": linha.get("valor_sub")},
                                    {"Passo": "Δ absoluto", "Valor": linha.get("delta_texto")},
                                    {"Passo": "Δ %", "Valor": linha.get("variacao_texto")},
                                ]
                            )
                            usar_escala_dinamica = _usar_escala_dinamica_memoria(indicador_atual, _col_ref)
                            mem_df["Valor"] = mem_df["Valor"].apply(
                                lambda v: (
                                    _formatar_ptbr_memoria_roe(v, "monetario")
                                    if (usar_escala_dinamica and isinstance(v, (int, float, np.number)))
                                    else (_formatar_valor_ranking(v, _col_ref) if isinstance(v, (int, float, np.number)) else v)
                                )
                            )
                            st.dataframe(mem_df, use_container_width=True, hide_index=True)

            def _adicionar_labels_basileia_v2(
                fig: go.Figure,
                df_labels: pd.DataFrame,
                periodo_ref: str | None = None,
                mostrar_cet1: bool = True,
                mostrar_total: bool = True,
            ) -> None:
                """Data labels em trilhos fixos para CET1/AT1/T2/Total no gráfico empilhado."""
                if df_labels.empty:
                    return

                label_size = 12

                for _, row in df_labels.iterrows():
                    inst = row.get("Instituição")
                    cet1 = pd.to_numeric(row.get("CET1 (%)"), errors="coerce")
                    at1 = pd.to_numeric(row.get("AT1 (%)"), errors="coerce")
                    t2 = pd.to_numeric(row.get("T2 (%)"), errors="coerce")
                    total = pd.to_numeric(row.get("Índice de Basileia Total (%)"), errors="coerce")
                    if pd.isna(inst) or any(pd.isna(v) for v in (cet1, at1, t2, total)):
                        continue

                    if mostrar_cet1:
                        # CET1 — label no centro do segmento (barra laranja)
                        fig.add_annotation(
                            x=inst,
                            y=float(cet1) / 2,
                            text=_formatar_br(cet1, 1, "%"),
                            showarrow=False,
                            font=dict(size=label_size, color="#FFFFFF"),
                            xanchor="center",
                            yanchor="middle",
                        )

                        # AT1 — label no centro do segmento
                        fig.add_annotation(
                            x=inst,
                            y=float(cet1) + (float(at1) / 2),
                            text=_formatar_br(at1, 1, "%"),
                            showarrow=False,
                            font=dict(size=label_size, color="#FFFFFF"),
                            xanchor="center",
                            yanchor="middle",
                        )

                        # T2 — label acima da barra (topo do segmento T2)
                        fig.add_annotation(
                            x=inst,
                            y=float(cet1) + float(at1) + float(t2),
                            text=_formatar_br(t2, 1, "%"),
                            showarrow=False,
                            font=dict(size=label_size, color="#2C2C2A"),
                            yshift=18,
                            xanchor="center",
                            yanchor="bottom",
                        )

                    if mostrar_total:
                        # Total — label acima do T2, no topo da barra
                        fig.add_annotation(
                            x=inst,
                            y=float(total),
                            text=f"<b>{_formatar_br(total, 1, '%')}</b>",
                            showarrow=False,
                            font=dict(size=label_size, color="#185FA5"),
                            yshift=38,
                            xanchor="center",
                            yanchor="bottom",
                            name=(periodo_ref or ""),
                        )

            if bancos_selecionados:
                df_selecionado = df_periodo[df_periodo['Instituição'].isin(bancos_selecionados)].copy()
            else:
                df_selecionado = pd.DataFrame()

            if indicador_col in df_selecionado.columns:
                df_selecionado = df_selecionado.dropna(subset=[indicador_col])
            else:
                df_selecionado = pd.DataFrame()

            if grafico_base == "Ranking":
                if indicador_label == "Índice de Basileia Total (%)":
                    df_capital_base = _preparar_df_capital_base()
                    if df_capital_base.empty:
                        st.info("dados de capital não disponíveis para o ranking.")
                    else:
                        colunas_encontradas_cap, _, _, _ = _mapear_colunas_capital(df_capital_base)
                        periodos_capital = periodo_resumo if len(periodo_resumo) > 1 else [periodo_resumo_base]
                        lista_df_capital = []
                        for periodo_cap in periodos_capital:
                            df_periodo_cap_i, basileia_info = _calcular_basileia_periodo(
                                df_capital_base,
                                periodo_cap,
                                colunas_encontradas_cap,
                            )
                            if basileia_info.get("mensagem") and df_periodo_cap_i.empty:
                                st.error(basileia_info["mensagem"])
                                continue
                            if not df_periodo_cap_i.empty:
                                df_periodo_cap_i = df_periodo_cap_i.copy()
                                df_periodo_cap_i["Período"] = periodo_cap
                                lista_df_capital.append(df_periodo_cap_i)

                        df_periodo_cap = (
                            pd.concat(lista_df_capital, ignore_index=True)
                            if lista_df_capital
                            else pd.DataFrame()
                        )

                        if not df_periodo_cap.empty:
                            colunas_peso_possiveis = [v for v in VARIAVEIS_PONDERACAO.values() if v is not None]
                            colunas_peso = ['Instituição'] + colunas_peso_possiveis
                            colunas_disponiveis = [c for c in colunas_peso if c in df_periodo.columns]
                            if len(colunas_disponiveis) > 1:
                                df_peso = df_periodo[colunas_disponiveis].drop_duplicates(subset=['Instituição'])
                                df_periodo_cap = df_periodo_cap.merge(df_peso, on='Instituição', how='left')

                        if bancos_selecionados:
                            df_selecionado_cap = df_periodo_cap[
                                df_periodo_cap['Instituição'].isin(bancos_selecionados)
                            ].copy()
                        else:
                            df_selecionado_cap = pd.DataFrame()

                        df_selecionado_cap = df_selecionado_cap.dropna(subset=['Índice de Basileia Total (%)'])

                        if df_selecionado_cap.empty:
                            st.info("selecione instituições ou ajuste os filtros para visualizar o ranking.")
                        else:
                            comparar_periodos_basileia = len(periodo_resumo) > 1
                            if comparar_periodos_basileia:
                                ordem_base = (
                                    df_selecionado_cap[df_selecionado_cap["Período"] == periodo_resumo_base]
                                    .sort_values(
                                        "Índice de Basileia Total (%)",
                                        ascending=(direcao_top == "Menor → Maior")
                                    )["Instituição"]
                                    .tolist()
                                )
                                if not ordem_base and bancos_selecionados:
                                    ordem_base = bancos_selecionados
                                if ordem_base:
                                    df_selecionado_cap["Instituição"] = pd.Categorical(
                                        df_selecionado_cap["Instituição"], categories=ordem_base, ordered=True
                                    )
                                    df_selecionado_cap = df_selecionado_cap.sort_values(["Instituição", "Período"])
                            else:
                                if modo_ordenacao == "Ordenar por valor":
                                    ordenar_asc = direcao_top == "Menor → Maior"
                                    df_selecionado_cap = df_selecionado_cap.sort_values(
                                        'Índice de Basileia Total (%)', ascending=ordenar_asc
                                    )
                                elif bancos_selecionados:
                                    ordem = bancos_selecionados
                                    df_selecionado_cap['ordem'] = pd.Categorical(
                                        df_selecionado_cap['Instituição'], categories=ordem, ordered=True
                                    )
                                    df_selecionado_cap = df_selecionado_cap.sort_values('ordem')

                            media_basileia = calcular_media_ponderada(
                                df_selecionado_cap, 'Índice de Basileia Total (%)', coluna_peso_resumo
                            )
                            media_sfn_basileia = (
                                df_periodo_cap['Índice de Basileia Total (%)']
                                .dropna()
                                .mean()
                                if 'Índice de Basileia Total (%)' in df_periodo_cap.columns
                                else None
                            )
                            media_cet1 = calcular_media_ponderada(
                                df_selecionado_cap, 'CET1 (%)', coluna_peso_resumo
                            )
                            media_at1 = calcular_media_ponderada(
                                df_selecionado_cap, 'AT1 (%)', coluna_peso_resumo
                            )
                            media_t2 = calcular_media_ponderada(
                                df_selecionado_cap, 'T2 (%)', coluna_peso_resumo
                            )
                            label_media = get_label_media(coluna_peso_resumo)

                            if comparar_periodos_basileia:
                                df_selecionado_cap['Ranking'] = (
                                    df_selecionado_cap
                                    .groupby('Período')['Índice de Basileia Total (%)']
                                    .rank(method='first', ascending=False)
                                    .astype(int)
                                )
                            else:
                                df_selecionado_cap['Ranking'] = df_selecionado_cap['Índice de Basileia Total (%)'].rank(
                                    method='first', ascending=False
                                ).astype(int)
                            df_selecionado_cap['Diferença vs Média (%)'] = (
                                df_selecionado_cap['Índice de Basileia Total (%)'] - media_basileia
                            )

                            n_bancos = df_selecionado_cap['Instituição'].nunique()
                            eixo_instituicoes = df_selecionado_cap['Instituição'].drop_duplicates()
                            # Paleta inspirada no Itaú BBA: laranja, preto/grafite e cinza.
                            cores_componentes = {
                                'CET1 (%)': '#ff5a00',  # laranja base
                                'AT1 (%)': '#111111',   # preto/grafite
                                'T2 (%)': '#b7b7b7'     # cinza intermediário
                            }

                            fig_basileia = go.Figure()
                            cores_label_componentes = {
                                'CET1 (%)': '#ffffff',
                                'AT1 (%)': '#ffffff',
                                'T2 (%)': '#111111',
                            }
                            for componente, cor in cores_componentes.items():
                                nome_display = componente.replace(' (%)', '')
                                if comparar_periodos_basileia:
                                    for idx_p, p in enumerate(periodo_resumo):
                                        df_comp = df_selecionado_cap[df_selecionado_cap["Período"] == p].copy()
                                        if df_comp.empty:
                                            continue
                                        customdata_comp = np.stack(
                                            [
                                                df_comp["Período"].apply(periodo_para_exibicao).values,
                                                df_comp["CET1 (%)"].round(2).values,
                                                df_comp["AT1 (%)"].round(2).values,
                                                df_comp["T2 (%)"].round(2).values,
                                                df_comp["Índice de Basileia Total (%)"].round(2).values,
                                            ],
                                            axis=-1,
                                        )
                                        fig_basileia.add_trace(go.Bar(
                                            x=df_comp['Instituição'],
                                            y=df_comp[componente],
                                            name=nome_display,
                                            legendgroup=componente,
                                            showlegend=(idx_p == 0),
                                            offsetgroup=p,
                                            marker_color=cor,
                                            text=None,
                                            textposition='none',
                                            textfont=dict(size=11, color=cores_label_componentes.get(componente, '#111111')),
                                            customdata=customdata_comp,
                                            meta={"periodo": p, "componente": componente},
                                            hovertemplate=(
                                                "<b>%{x}</b><br>"
                                                "Período: %{customdata[0]}<br>"
                                                "CET1: %{customdata[1]:.2f}%<br>"
                                                "AT1: %{customdata[2]:.2f}%<br>"
                                                "T2: %{customdata[3]:.2f}%<br>"
                                                "Total: %{customdata[4]:.2f}%<extra></extra>"
                                            )
                                        ))
                                else:
                                    customdata_comp = np.stack(
                                        [
                                            df_selecionado_cap["Período"].fillna(periodo_resumo_base).apply(formatar_periodo_mm_yyyy).values,
                                            df_selecionado_cap["CET1 (%)"].round(2).values,
                                            df_selecionado_cap["AT1 (%)"].round(2).values,
                                            df_selecionado_cap["T2 (%)"].round(2).values,
                                            df_selecionado_cap["Índice de Basileia Total (%)"].round(2).values,
                                        ],
                                        axis=-1,
                                    )
                                    fig_basileia.add_trace(go.Bar(
                                        x=df_selecionado_cap['Instituição'],
                                        y=df_selecionado_cap[componente],
                                        name=nome_display,
                                        marker_color=cor,
                                        text=None,
                                        textposition='none',
                                        textfont=dict(size=11, color=cores_label_componentes.get(componente, '#111111')),
                                        customdata=customdata_comp,
                                        meta={"periodo": periodo_resumo_base, "componente": componente},
                                        hovertemplate=(
                                            "<b>%{x}</b><br>"
                                            "Período: %{customdata[0]}<br>"
                                            "CET1: %{customdata[1]:.2f}%<br>"
                                            "AT1: %{customdata[2]:.2f}%<br>"
                                            "T2: %{customdata[3]:.2f}%<br>"
                                            "Total: %{customdata[4]:.2f}%<extra></extra>"
                                        )
                                    ))

                            if comparar_periodos_basileia:
                                periodos_ordenados = ordenar_periodos(periodo_resumo)
                                periodo_mais_recente = periodos_ordenados[-1] if periodos_ordenados else None
                                mostrar_total_periodo = set(periodo_resumo)
                                mostrar_cet1_periodo = set()
                                if len(periodo_resumo) >= 3 and periodo_mais_recente:
                                    mostrar_total_periodo = {periodo_mais_recente}
                                    mostrar_cet1_periodo = set()
                                elif len(periodo_resumo) == 2:
                                    mostrar_cet1_periodo = set(periodo_resumo) if n_bancos <= 8 else set()
                                else:
                                    mostrar_cet1_periodo = set(periodo_resumo)

                                if mostrar_data_labels:
                                    for p in periodo_resumo:
                                        df_total = df_selecionado_cap[df_selecionado_cap["Período"] == p].copy()
                                        if df_total.empty:
                                            continue
                                        _adicionar_labels_basileia_v2(
                                            fig_basileia,
                                            df_total,
                                            periodo_ref=p,
                                            mostrar_cet1=(p in mostrar_cet1_periodo),
                                            mostrar_total=(p in mostrar_total_periodo),
                                        )

                            MINIMO_REGULATORIO = 10.5

                            fig_basileia.update_layout(
                                title=(
                                    f"Índice de Basileia Total (%) - comparação por períodos ({n_bancos} instituições)"
                                    if comparar_periodos_basileia
                                    else f"Índice de Basileia Total (%) - {formatar_periodo_mm_yyyy(periodo_resumo_base)} ({n_bancos} instituições)"
                                ),
                                xaxis_title="instituições",
                                yaxis_title="índice (%)",
                                plot_bgcolor='#f8f9fa',
                                paper_bgcolor='white',
                                height=max(650, n_bancos * 24),
                                barmode='relative' if comparar_periodos_basileia else 'stack',
                                showlegend=True,
                                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                                xaxis=dict(tickangle=-45),
                                yaxis=dict(tickformat='.0f', ticksuffix='%'),
                                separators=',.',
                                font=dict(family='IBM Plex Sans'),
                                uniformtext_minsize=12,
                                uniformtext_mode='show'
                            )
                            fig_basileia.update_traces(cliponaxis=False, selector=dict(type='bar'))
                            y_max_raw = pd.to_numeric(df_selecionado_cap['Índice de Basileia Total (%)'], errors='coerce').max() * 1.25
                            y_max = int(math.ceil((y_max_raw if pd.notna(y_max_raw) else 0) / 5.0) * 5.0)
                            y_max = max(y_max, 15)
                            fig_basileia.update_yaxes(range=[0, y_max])

                            if mostrar_data_labels and not comparar_periodos_basileia:
                                _adicionar_labels_basileia_v2(
                                    fig_basileia,
                                    df_selecionado_cap,
                                    periodo_ref=periodo_resumo_base,
                                    mostrar_cet1=True,
                                    mostrar_total=True,
                                )

                            fig_basileia.add_hline(
                                y=media_basileia,
                                line_dash='dash',
                                line_color='#555555',
                                line_width=1,
                                annotation_text=f"{label_media}: {_formatar_br(media_basileia, 1, '%')}",
                                annotation_position='right',
                            )
                            if media_sfn_basileia is not None and pd.notna(media_sfn_basileia):
                                fig_basileia.add_hline(
                                    y=media_sfn_basileia,
                                    line_dash='dash',
                                    line_color='#1f77b4',
                                    line_width=1,
                                    annotation_text=f"Média SFN: {_formatar_br(media_sfn_basileia, 1, '%')}",
                                    annotation_position='right',
                                )
                            fig_basileia.add_hline(
                                y=MINIMO_REGULATORIO,
                                line_dash='solid',
                                line_color='#E24B4A',
                                line_width=1,
                                annotation_text=f"Mín. reg.: {_formatar_br(MINIMO_REGULATORIO, 1, '%')}",
                                annotation_position='right',
                            )

                            st.plotly_chart(fig_basileia, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})

                            df_export_capital = df_selecionado_cap[[
                                'Período',
                                'Instituição', 'CET1 (%)', 'AT1 (%)', 'T2 (%)',
                                'Índice de Basileia Total (%)', 'Ranking', 'Diferença vs Média (%)'
                            ]].copy()
                            df_export_capital['Período'] = df_export_capital['Período'].fillna(periodo_resumo_base)
                            df_export_capital['Tipo de Média'] = tipo_media_label
                            df_export_capital['Média CET1 (%)'] = round(media_cet1, 2)
                            df_export_capital['Média AT1 (%)'] = round(media_at1, 2)
                            df_export_capital['Média T2 (%)'] = round(media_t2, 2)
                            df_export_capital['Média Basileia (%)'] = round(media_basileia, 2)
                            df_export_capital['Mínimo Regulatório (%)'] = MINIMO_REGULATORIO

                            for col in ['CET1 (%)', 'AT1 (%)', 'T2 (%)', 'Índice de Basileia Total (%)', 'Diferença vs Média (%)']:
                                df_export_capital[col] = df_export_capital[col].apply(
                                    lambda x: round(x, 2) if pd.notna(x) else None
                                )

                            with st.expander("Tabela dos dados do gráfico", expanded=False):
                                df_tabela_capital = df_export_capital.copy()
                                if "Período" in df_tabela_capital.columns:
                                    df_tabela_capital["Período"] = df_tabela_capital["Período"].apply(formatar_periodo_mm_yyyy)
                                for col_fmt in ['CET1 (%)', 'AT1 (%)', 'T2 (%)', 'Índice de Basileia Total (%)', 'Diferença vs Média (%)', 'Média CET1 (%)', 'Média AT1 (%)', 'Média T2 (%)', 'Média Basileia (%)', 'Mínimo Regulatório (%)']:
                                    if col_fmt in df_tabela_capital.columns:
                                        df_tabela_capital[col_fmt] = df_tabela_capital[col_fmt].apply(
                                            lambda v: _formatar_br(v, 2, "%") if pd.notna(v) else "N/D"
                                        )
                                st.dataframe(df_tabela_capital, use_container_width=True, hide_index=True)

                            st.markdown("#### Exportar")
                            buffer_excel = BytesIO()
                            with pd.ExcelWriter(buffer_excel, engine='xlsxwriter') as writer:
                                df_export_capital.to_excel(writer, index=False, sheet_name='indice_basileia')
                            buffer_excel.seek(0)

                            col_export_a, col_export_b = st.columns(2)
                            with col_export_a:
                                st.download_button(
                                    label="Download Excel",
                                    data=buffer_excel,
                                    file_name=f"indice_basileia_{periodo_resumo_base.replace('/', '-')}.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key="exportar_resumo_excel_basileia",
                                    use_container_width=False,
                                )
                            with col_export_b:
                                png_bytes = _plotly_fig_to_png_bytes(fig_basileia)
                                if png_bytes:
                                    st.download_button(
                                        label="exportar gráfico PNG",
                                        data=png_bytes,
                                        file_name=f"indice_basileia_{periodo_resumo_base.replace('/', '-')}.png",
                                        mime="image/png",
                                        key="exportar_grafico_png_basileia",
                                        use_container_width=True,
                                    )
                else:
                    if df_selecionado.empty:
                        st.info("selecione instituições ou ajuste os filtros para visualizar o ranking.")
                    else:
                        df_multiperiodo = df[
                            (df["Período"].isin(periodo_resumo))
                            & (df["Instituição"].isin(bancos_selecionados))
                        ].copy()
                        df_multiperiodo = df_multiperiodo.dropna(subset=[indicador_col])
                        df_multiperiodo["valor_display"] = _calcular_valores_display(
                            df_multiperiodo[indicador_col],
                            indicador_col,
                            format_info,
                        )

                        if len(periodo_resumo) > 1:
                            df_plot = df_multiperiodo.copy()
                            ordem_base = (
                                df_plot[df_plot["Período"] == periodo_resumo_base]
                                .sort_values("valor_display", ascending=(direcao_top == "Menor → Maior"))["Instituição"]
                                .tolist()
                            )
                            if ordem_base:
                                df_plot["Instituição"] = pd.Categorical(df_plot["Instituição"], categories=ordem_base, ordered=True)
                                df_plot = df_plot.sort_values(["Instituição", "Período"])

                            fig_resumo = go.Figure()
                            media_display = calcular_media_ponderada(df_multiperiodo, 'valor_display', coluna_peso_resumo)
                            media_sfn_display = (
                                df_periodo.assign(
                                    valor_display=_calcular_valores_display(df_periodo[indicador_col], indicador_col, format_info)
                                )["valor_display"].dropna().mean()
                                if indicador_col in df_periodo.columns else None
                            )
                            casas_labels = 2
                            sufixo = format_info.get('ticksuffix', '')
                            for idx_p, p in enumerate(periodo_resumo):
                                dfx = df_plot[df_plot["Período"] == p].copy()
                                if dfx.empty:
                                    continue
                                valores_contexto = dfx["valor_display"].dropna().tolist()
                                textos_labels = dfx["valor_display"].apply(
                                    lambda v: _formatar_valor_ranking(v, indicador_col, valores_contexto)
                                )
                                fig_resumo.add_trace(go.Bar(
                                    x=dfx["Instituição"],
                                    y=dfx["valor_display"],
                                    name=periodo_para_exibicao(p),
                                    marker=dict(color=paleta_itau_bba[idx_p % len(paleta_itau_bba)], opacity=0.88),
                                    text=textos_labels if mostrar_data_labels else None,
                                    textposition='auto',
                                    hovertemplate="<b>%{x}</b><br>Período: " + f"{periodo_para_exibicao(p)}" + "<br>Valor: %{y:,.2f}<extra></extra>"
                                ))

                            fig_resumo.add_hline(y=media_display, line_dash='dash', line_color='#555555')
                            if media_sfn_display is not None and pd.notna(media_sfn_display):
                                fig_resumo.add_hline(y=media_sfn_display, line_dash='dash', line_color='#1f77b4')
                            media_sel_txt = _formatar_valor_ranking(media_display, indicador_col, df_plot["valor_display"].dropna().tolist())
                            fig_resumo.add_annotation(
                                x=0.98, y=0.06, xref="paper", yref="paper",
                                text=f"Média seleção: {media_sel_txt}",
                                showarrow=False, xanchor="right", yanchor="bottom",
                                font=dict(color="#1A1A1A", size=14),
                                bgcolor="rgba(255,255,255,0.82)", bordercolor="rgba(26,26,26,0.25)", borderwidth=1,
                            )
                            if media_sfn_display is not None and pd.notna(media_sfn_display):
                                media_sfn_txt = _formatar_valor_ranking(media_sfn_display, indicador_col, df_plot["valor_display"].dropna().tolist())
                                fig_resumo.add_annotation(
                                    x=0.98, y=0.14, xref="paper", yref="paper",
                                    text=f"Média SFN: {media_sfn_txt}",
                                    showarrow=False, xanchor="right", yanchor="bottom",
                                    font=dict(color="#1f77b4", size=14),
                                    bgcolor="rgba(255,255,255,0.82)", bordercolor="rgba(31,119,180,0.30)", borderwidth=1,
                                )

                            fig_resumo.update_layout(
                                title=f"{indicador_label} - comparação por períodos",
                                barmode="group",
                                xaxis_title="instituições",
                                yaxis_title=indicador_label,
                                plot_bgcolor="#f8f9fa",
                                paper_bgcolor="white",
                                xaxis=dict(tickangle=-35),
                                font=dict(family="IBM Plex Sans"),
                                separators=',.',
                                yaxis=dict(tickformat=format_info['tickformat'], ticksuffix=format_info['ticksuffix']),
                            )
                            st.plotly_chart(fig_resumo, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})
                            tabela_wide = (
                                df_plot[["Período", "Instituição", "valor_display"]]
                                .pivot_table(index="Instituição", columns="Período", values="valor_display", aggfunc="first")
                                .reset_index()
                            )
                            colunas_periodo = [c for c in tabela_wide.columns if c != "Instituição"]
                            mapa_colunas = {c: formatar_periodo_mm_yyyy(c) for c in colunas_periodo}
                            tabela_wide = tabela_wide.rename(columns=mapa_colunas)
                            for col_fmt in [c for c in tabela_wide.columns if c != "Instituição"]:
                                tabela_wide[col_fmt] = tabela_wide[col_fmt].apply(
                                    lambda v: _formatar_br(v, casas_labels, format_info.get('ticksuffix', ''))
                                )
                            with st.expander("Dados do gráfico", expanded=False):
                                st.dataframe(tabela_wide, use_container_width=True, hide_index=True)
                            _renderizar_memoria_indicador_rankings(
                                df,
                                bancos_selecionados,
                                periodo_resumo,
                                indicador_label,
                                indicador_col,
                                _RANKINGS_GLOSSARIO,
                            )
                            _renderizar_memoria_roe_rankings(df, bancos_selecionados, periodo_resumo, indicador_label)
                        else:
                            df_selecionado = df_multiperiodo.copy()
                            media_display = calcular_media_ponderada(df_selecionado, 'valor_display', coluna_peso_resumo)
                            media_sfn_display = (
                                df_periodo.assign(
                                    valor_display=_calcular_valores_display(df_periodo[indicador_col], indicador_col, format_info)
                                )["valor_display"].dropna().mean()
                                if indicador_col in df_periodo.columns else None
                            )
                            label_media = get_label_media(coluna_peso_resumo)

                            if modo_ordenacao == "Ordenar por valor":
                                ordenar_asc = direcao_top == "Menor → Maior"
                                df_selecionado = df_selecionado.sort_values('valor_display', ascending=ordenar_asc)
                            elif bancos_selecionados:
                                ordem = bancos_selecionados
                                df_selecionado['ordem'] = pd.Categorical(df_selecionado['Instituição'], categories=ordem, ordered=True)
                                df_selecionado = df_selecionado.sort_values('ordem')

                            df_selecionado['ranking'] = df_selecionado['valor_display'].rank(method='first', ascending=False).astype(int)
                            df_selecionado['diff_media'] = df_selecionado['valor_display'] - media_display

                            if media_display and media_display != 0:
                                df_selecionado['diff_pct'] = (df_selecionado['valor_display'] / media_display - 1) * 100
                                df_selecionado['diff_pct_text'] = df_selecionado['diff_pct'].map(lambda v: f"{v:,.1f}%".replace(",", "X").replace(".", ",").replace("X", "."))
                            else:
                                df_selecionado['diff_pct_text'] = "N/D"

                            df_selecionado['valor_text'] = df_selecionado['valor_display'].map(
                                lambda v: formatar_numero(v, format_info, variavel_ref=indicador_col)
                            )
                            df_selecionado['diff_text'] = df_selecionado['diff_media'].map(
                                lambda v: formatar_numero(v, format_info, incluir_sinal=True, variavel_ref=indicador_col)
                            )

                            n_bancos = len(df_selecionado)
                            orientacao_horizontal = True
                            altura_grafico = max(760, n_bancos * 30)
                            df_plot_chart = df_selecionado.iloc[::-1].copy()
                            casas_labels = 2
                            sufixo = format_info.get('ticksuffix', '')
                            cores_barras = (
                                [cor_unica_cross_section] * len(df_plot_chart)
                                if len(periodo_resumo) == 1
                                else [paleta_itau_bba[idx % len(paleta_itau_bba)] for idx, _ in enumerate(df_plot_chart['Instituição'])]
                            )
                            valores_contexto_labels = df_plot_chart["valor_display"].dropna().tolist()
                            textos_labels = df_plot_chart['valor_display'].apply(
                                lambda v: _formatar_valor_ranking(v, indicador_col, valores_contexto_labels)
                            )

                            fig_resumo = go.Figure()
                            banco_hover = "%{y}" if orientacao_horizontal else "%{x}"
                            max_valor_abs = float(df_plot_chart['valor_display'].abs().max()) if not df_plot_chart.empty else 0.0
                            limiar_label_interno = max_valor_abs * 0.15
                            posicoes_labels = [
                                'inside' if abs(v) >= limiar_label_interno else 'outside'
                                for v in df_plot_chart['valor_display']
                            ]
                            fig_resumo.add_trace(go.Bar(
                                x=df_plot_chart['valor_display'] if orientacao_horizontal else df_plot_chart['Instituição'],
                                y=df_plot_chart['Instituição'] if orientacao_horizontal else df_plot_chart['valor_display'],
                                marker=dict(color=cores_barras, opacity=0.85),
                                name=indicador_label,
                                orientation='h' if orientacao_horizontal else 'v',
                                text=textos_labels if mostrar_data_labels else None,
                                textposition=posicoes_labels if mostrar_data_labels else 'none',
                                textfont=dict(size=12),
                                insidetextfont=dict(color='#FFFFFF', size=12),
                                outsidetextfont=dict(color='#1A1A1A', size=12),
                                cliponaxis=False,
                                customdata=np.stack([
                                    df_plot_chart['ranking'],
                                    df_plot_chart['diff_text'],
                                    df_plot_chart['diff_pct_text'],
                                    df_plot_chart['valor_text'],
                                ], axis=-1),
                                hovertemplate=(
                                    f"<b>{banco_hover}</b><br>"
                                    f"{indicador_label}: %{{customdata[3]}}<br>"
                                    "Ranking: %{customdata[0]}<br>"
                                    "Diferença vs média: %{customdata[1]}<br>"
                                    "Diferença vs média (%): %{customdata[2]}"
                                    "<extra></extra>"
                                )
                            ))

                            fig_resumo.add_vline(
                                x=media_display,
                                line_dash='dash',
                                line_color='#555555',
                                annotation_text=f"Média selecionadas: {formatar_numero(media_display, format_info, variavel_ref=indicador_col)}",
                                annotation_position='top'
                            )
                            if media_sfn_display is not None and pd.notna(media_sfn_display):
                                fig_resumo.add_vline(
                                    x=media_sfn_display,
                                    line_dash='dash',
                                    line_color='#1f77b4',
                                    annotation_text=f"Média SFN: {formatar_numero(media_sfn_display, format_info, variavel_ref=indicador_col)}",
                                    annotation_position='bottom'
                                )

                            media_sel_text = _formatar_valor_ranking(media_display, indicador_col, valores_contexto_labels)
                            media_sfn_text = (
                                _formatar_valor_ranking(media_sfn_display, indicador_col, valores_contexto_labels)
                                if media_sfn_display is not None and pd.notna(media_sfn_display)
                                else None
                            )
                            valores_media = [float(media_display)]
                            if media_sfn_display is not None and pd.notna(media_sfn_display):
                                valores_media.append(float(media_sfn_display))
                            amplit = max(df_plot_chart["valor_display"]) - min(df_plot_chart["valor_display"]) if not df_plot_chart.empty else 0
                            proximas = len(valores_media) == 2 and abs(valores_media[0] - valores_media[1]) <= max(abs(amplit) * 0.03, 1e-9)
                            # Renderiza labels das médias no canto inferior direito.
                            fig_resumo.add_annotation(
                                x=0.98,
                                y=0.06,
                                xref="paper",
                                yref="paper",
                                text=f"Média seleção: {media_sel_text}",
                                showarrow=False,
                                xanchor="right",
                                yanchor="bottom",
                                align="right",
                                font=dict(color="#1A1A1A", size=14),
                                bgcolor="rgba(255,255,255,0.82)",
                                bordercolor="rgba(26,26,26,0.25)",
                                borderwidth=1,
                            )
                            if media_sfn_text is not None:
                                fig_resumo.add_annotation(
                                    x=0.98,
                                    y=0.14 if not proximas else 0.20,
                                    xref="paper",
                                    yref="paper",
                                    text=f"Média SFN: {media_sfn_text}",
                                    showarrow=False,
                                    xanchor="right",
                                    yanchor="bottom",
                                    align="right",
                                    font=dict(color="#1f77b4", size=14),
                                    bgcolor="rgba(255,255,255,0.82)",
                                    bordercolor="rgba(31,119,180,0.30)",
                                    borderwidth=1,
                                )

                            periodos_header = ", ".join(formatar_periodo_mm_yyyy(p) for p in periodo_resumo)
                            fig_resumo.update_layout(
                                title=f"{indicador_label} - {periodos_header} ({len(df_selecionado)} instituições)",
                                xaxis_title=indicador_label if orientacao_horizontal else "instituições",
                                yaxis_title="instituições" if orientacao_horizontal else indicador_label,
                                plot_bgcolor='#f8f9fa',
                                paper_bgcolor='white',
                                height=altura_grafico,
                                showlegend=True,
                                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                                xaxis=dict(
                                    tickangle=-45 if not orientacao_horizontal else 0,
                                    tickformat=format_info['tickformat'] if orientacao_horizontal else None,
                                    ticksuffix=format_info['ticksuffix'] if orientacao_horizontal else None
                                ),
                                yaxis=dict(
                                    tickformat=format_info['tickformat'] if not orientacao_horizontal else None,
                                    ticksuffix=format_info['ticksuffix'] if not orientacao_horizontal else None
                                ),
                                separators=',.',
                                font=dict(family='IBM Plex Sans'),
                                margin=dict(l=40, r=20, t=90, b=120 if not orientacao_horizontal else 60)
                            )

                            st.plotly_chart(fig_resumo, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})

                            media_grupo_raw = calcular_media_ponderada(df_selecionado, indicador_col, coluna_peso_resumo)
                            df_export = df_selecionado.copy()
                            df_export['Período'] = ", ".join(periodo_resumo)
                            df_export['Indicador'] = indicador_label
                            df_export['Valor'] = df_export[indicador_col]
                            df_export['Média do Grupo'] = media_grupo_raw
                            df_export['Tipo de Média'] = tipo_media_label
                            df_export['Diferença vs Média'] = df_export['Valor'] - media_grupo_raw
                            df_export = df_export[[
                                'Período',
                                'Instituição',
                                'Indicador',
                                'Valor',
                                'ranking',
                                'Média do Grupo',
                                'Tipo de Média',
                                'Diferença vs Média'
                            ]].rename(columns={'ranking': 'Ranking'})

                            df_plotado = df_selecionado[[
                                'Instituição',
                                'ranking',
                                'valor_display',
                                'diff_media',
                                'diff_pct_text',
                            ]].rename(columns={
                                'ranking': 'Ranking',
                                'valor_display': 'Valor Plotado',
                                'diff_media': 'Diferença vs Média',
                                'diff_pct_text': 'Diferença vs Média (%)',
                            })
                            tabela_wide = (
                                df_multiperiodo[["Período", "Instituição", "valor_display"]]
                                .pivot_table(index="Instituição", columns="Período", values="valor_display", aggfunc="first")
                                .reset_index()
                            )
                            colunas_periodo = [c for c in tabela_wide.columns if c != "Instituição"]
                            mapa_colunas = {c: formatar_periodo_mm_yyyy(c) for c in colunas_periodo}
                            tabela_wide = tabela_wide.rename(columns=mapa_colunas)
                            for col_fmt in [c for c in tabela_wide.columns if c != "Instituição"]:
                                contexto_col = pd.to_numeric(tabela_wide[col_fmt], errors="coerce").dropna().tolist()
                                tabela_wide[col_fmt] = tabela_wide[col_fmt].apply(
                                    lambda v: _formatar_valor_ranking(v, indicador_col, contexto_col)
                                )
                            with st.expander("Dados do gráfico", expanded=False):
                                st.dataframe(tabela_wide, use_container_width=True, hide_index=True)
                            _renderizar_memoria_indicador_rankings(
                                df,
                                bancos_selecionados,
                                periodo_resumo,
                                indicador_label,
                                indicador_col,
                                _RANKINGS_GLOSSARIO,
                            )
                            _renderizar_memoria_roe_rankings(df, bancos_selecionados, periodo_resumo, indicador_label)

                            st.markdown(
                                "**Nota metodológica:**\n\n"
                                "**Média seleção:** média aritmética simples dos valores das instituições "
                                "atualmente selecionadas no filtro, para a variável e período exibidos.\n\n"
                                "**Média SFN:** média aritmética simples dos valores de todas as instituições "
                                "disponíveis no dataset para a variável e período exibidos. Não considera "
                                "ponderação por ativo total ou qualquer outro critério de escala."
                            )

                            st.markdown("#### Exportar")
                            buffer_excel = BytesIO()
                            with pd.ExcelWriter(buffer_excel, engine='xlsxwriter') as writer:
                                df_export.to_excel(writer, index=False, sheet_name='ranking')
                            buffer_excel.seek(0)

                            col_export_a, col_export_b = st.columns(2)
                            with col_export_a:
                                st.download_button(
                                    label="Download Excel",
                                    data=buffer_excel,
                                    file_name=f"ranking_{periodo_resumo_base.replace('/', '-')}.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key="exportar_resumo_excel",
                                    use_container_width=False,
                                )
                            with col_export_b:
                                png_bytes = _plotly_fig_to_png_bytes(fig_resumo)
                                if png_bytes:
                                    st.download_button(
                                        label="exportar gráfico PNG",
                                        data=png_bytes,
                                        file_name=f"ranking_{periodo_resumo_base.replace('/', '-')}.png",
                                        mime="image/png",
                                        key="exportar_grafico_png_ranking",
                                        use_container_width=True,
                                    )

            if grafico_base == "Deltas (antes e depois)":
                st.markdown("---")

                st.markdown("### deltas (antes e depois)")
                variaveis_selecionadas_delta = [indicador_label]
                delta_colunas_map = {label: col for label, col in indicadores_disponiveis.items()}

                periodos_delta_ordenados = ordenar_periodos(periodo_resumo, reverso=True)
                periodo_subsequente_delta = periodos_delta_ordenados[0] if periodos_delta_ordenados else None
                periodo_inicial_delta = periodos_delta_ordenados[-1] if periodos_delta_ordenados else None
                periodo_valido = (
                    bool(periodo_inicial_delta)
                    and bool(periodo_subsequente_delta)
                    and periodo_inicial_delta != periodo_subsequente_delta
                )

                # ===== Classificação inteligente do par de períodos =====
                tipo_par = None
                _indicador_incompativel = False
                if periodo_valido:
                    tipo_par = _classificar_par_periodos(periodo_inicial_delta, periodo_subsequente_delta)

                col_tipo_comp, col_tipo_var = st.columns([1.2, 1.0])
                with col_tipo_comp:
                    if tipo_par == 'consecutivo':
                        tipo_comparacao_delta = "Tri vs tri anterior"
                        st.info("períodos consecutivos — comparação trimestral")
                    elif tipo_par == 'nao_consecutivo':
                        tipo_comparacao_delta = "Acumulado vs acumulado anterior"
                        st.info("períodos não-consecutivos — comparação acumulada")
                    else:
                        tipo_comparacao_delta = st.radio(
                            "comparação",
                            ["Tri vs tri anterior", "Acumulado vs acumulado anterior"],
                            index=0,
                            key="tipo_comparacao_delta_v2",
                            horizontal=False
                        )

                # Verificar compatibilidade indicador × modo de comparação
                _delta_modo_tri = tipo_comparacao_delta == "Tri vs tri anterior"
                _indicador_incompativel = False
                if _delta_modo_tri and indicador_label in _INDICADORES_SOMENTE_ACUM:
                    _indicador_incompativel = True
                    st.warning(
                        f"⚠ O indicador **{indicador_label}** é acumulado e não é compatível com "
                        f"comparação trimestral. Selecione um indicador trimestral ou altere os períodos."
                    )
                elif not _delta_modo_tri and indicador_label in _INDICADORES_SOMENTE_TRI:
                    _indicador_incompativel = True
                    st.warning(
                        f"⚠ O indicador **{indicador_label}** é trimestral e não é compatível com "
                        f"comparação acumulada. Selecione um indicador acumulado ou altere os períodos."
                    )

                with col_tipo_var:
                    tipo_variacao = st.radio(
                        "ordenar por",
                        ["Δ absoluto", "Δ %"],
                        index=1,
                        key="tipo_variacao_delta",
                        horizontal=True
                    )
                if periodo_subsequente_delta and periodo_inicial_delta:
                    periodo_inicial_delta_fmt = formatar_periodo_mm_yyyy(periodo_inicial_delta)
                    periodo_subsequente_delta_fmt = formatar_periodo_mm_yyyy(periodo_subsequente_delta)
                    st.caption(
                        f"comparação automática: {periodo_inicial_delta_fmt} → "
                        f"{periodo_subsequente_delta_fmt} "
                        "(mais antigo vs mais recente da multisseleção)"
                    )
                bancos_selecionados_delta = bancos_selecionados

                if periodo_valido and variaveis_selecionadas_delta and bancos_selecionados_delta and not _indicador_incompativel:
                    df_inicial = df[df['Período'] == periodo_inicial_delta].copy()
                    df_subsequente = df[df['Período'] == periodo_subsequente_delta].copy()


                    for variavel in variaveis_selecionadas_delta:
                        coluna_variavel = delta_colunas_map.get(variavel, variavel)
                        if tipo_comparacao_delta == "Acumulado vs acumulado anterior":
                            mapa_acumulado = {
                                "Lucro Líquido Trimestral": "Lucro Líquido Acumulado YTD",
                                "ROE Trim. Anualizado (%)": "ROE Ac. Anualizado (%)",
                            }
                            coluna_variavel = mapa_acumulado.get(coluna_variavel, coluna_variavel)
                        if coluna_variavel not in df.columns:
                            st.warning(f"variável '{variavel}' não encontrada nos dados")
                            continue

                        format_info = get_axis_format(coluna_variavel)

                        dados_grafico = []
                        for instituicao in bancos_selecionados_delta:
                            v_ini = _selecionar_valor_delta(df_inicial, instituicao, coluna_variavel)
                            v_sub = _selecionar_valor_delta(df_subsequente, instituicao, coluna_variavel)

                            if pd.isna(v_ini) or pd.isna(v_sub):
                                continue

                            delta_absoluto = v_sub - v_ini

                            if _is_variavel_percentual(coluna_variavel):
                                delta_texto = f"{delta_absoluto * 100:+.2f} p.p.".replace(".", ",")
                            elif coluna_variavel in VARS_MOEDAS:
                                delta_texto = f"R$ {delta_absoluto/1e6:+,.0f}MM".replace(",", ".")
                            else:
                                delta_texto = f"{delta_absoluto:+.2f}"

                            # Para indicadores percentuais, variação é em p.p. (não % sobre %)
                            if _is_variavel_percentual(coluna_variavel):
                                variacao_pct = delta_absoluto * 100  # p.p.
                                variacao_texto = delta_texto  # mesma representação em p.p.
                            elif v_ini == 0:
                                if delta_absoluto > 0:
                                    variacao_pct = float('inf')
                                    variacao_texto = "Valor Inicial 0 - ∞"
                                elif delta_absoluto < 0:
                                    variacao_pct = float('-inf')
                                    variacao_texto = "Valor Inicial 0 - ∞"
                                else:
                                    variacao_pct = 0
                                    variacao_texto = "0,0%"
                            elif v_ini < 0 and v_sub > 0:
                                variacao_pct = ((v_sub - v_ini) / abs(v_ini)) * 100
                                variacao_texto = f"{variacao_pct:+.1f}% (inversão)"
                            elif v_ini > 0 and v_sub < 0:
                                variacao_pct = ((v_sub - v_ini) / abs(v_ini)) * 100
                                variacao_texto = f"{variacao_pct:+.1f}% (inversão)"
                            else:
                                variacao_pct = ((v_sub - v_ini) / abs(v_ini)) * 100
                                variacao_texto = f"{variacao_pct:+.1f}%"

                            if _is_variavel_percentual(coluna_variavel):
                                memoria_calculo = (
                                    f"{periodo_subsequente_delta}: {v_sub * 100:.2f}%\n"
                                    f"{periodo_inicial_delta}: {v_ini * 100:.2f}%\n"
                                    f"Δ: {delta_texto}\n"
                                ).replace(".", ",")
                            else:
                                memoria_calculo = (
                                    f"{periodo_subsequente_delta}: R$ {v_sub/1e6:,.1f}MM\n"
                                    f"{periodo_inicial_delta}: R$ {v_ini/1e6:,.1f}MM\n"
                                    f"Δ abs: {delta_texto}\n"
                                    f"Δ %: {variacao_texto}"
                                ).replace(',', '.')

                            dados_grafico.append({
                                'instituicao': instituicao,
                                'valor_ini': v_ini,
                                'valor_sub': v_sub,
                                'delta': delta_absoluto,
                                'delta_texto': delta_texto,
                                'variacao_pct': variacao_pct if not (variacao_pct == float('inf') or variacao_pct == float('-inf')) else (1e10 if variacao_pct > 0 else -1e10),
                                'variacao_texto': variacao_texto,
                                'memoria_calculo': memoria_calculo
                            })

                        if not dados_grafico:
                            st.info(f"sem dados disponíveis para '{variavel}' nos períodos selecionados")
                            continue

                        if tipo_variacao == "Δ %":
                            dados_grafico = sorted(dados_grafico, key=lambda x: x['variacao_pct'], reverse=True)
                        else:
                            dados_grafico = sorted(dados_grafico, key=lambda x: x['delta'], reverse=True)

                        valores_finitos = []
                        for dado in dados_grafico:
                            if tipo_variacao == "Δ %":
                                if np.isfinite(dado['variacao_pct']):
                                    valores_finitos.append(abs(dado['variacao_pct']))

                        cap_visual = (max(valores_finitos) * 1.2) if valores_finitos else 1

                        for dado in dados_grafico:
                            if tipo_variacao == "Δ %":
                                if np.isfinite(dado['variacao_pct']):
                                    dado['valor_plot'] = dado['variacao_pct']
                                else:
                                    dado['valor_plot'] = cap_visual if dado['variacao_pct'] > 0 else -cap_visual
                            else:
                                delta_plot = _normalizar_valor_indicador(dado['delta'], coluna_variavel)
                                if _is_variavel_percentual(coluna_variavel):
                                    dado['valor_plot'] = delta_plot * 100
                                else:
                                    dado['valor_plot'] = delta_plot * format_info['multiplicador']

                        n_bancos = len(dados_grafico)
                        orientacao_horizontal = n_bancos > 15

                        insts = [d['instituicao'] for d in dados_grafico]
                        valores_plot = [d['valor_plot'] for d in dados_grafico]
                        cores_barras = ['#2E7D32' if d['delta'] > 0 else '#7B1E3A' for d in dados_grafico]

                        if tipo_variacao == "Δ %" and _is_variavel_percentual(coluna_variavel):
                            eixo_tickformat = '.2f'
                            eixo_ticksuffix = ' p.p.'
                            eixo_titulo = "Δ (p.p.)"
                        elif tipo_variacao == "Δ %":
                            eixo_tickformat = '.1f'
                            eixo_ticksuffix = '%'
                            eixo_titulo = "Δ %"
                        elif _is_variavel_percentual(coluna_variavel):
                            eixo_tickformat = '.2f'
                            eixo_ticksuffix = ' p.p.'
                            eixo_titulo = "Δ absoluto (p.p.)"
                        else:
                            eixo_tickformat = format_info['tickformat']
                            eixo_ticksuffix = format_info['ticksuffix']
                            eixo_titulo = "Δ absoluto"

                        labels_barras_delta = [
                            d['variacao_texto'] if tipo_variacao == "Δ %" else d['delta_texto']
                            for d in dados_grafico
                        ]

                        fig_barras = go.Figure()
                        fig_barras.add_trace(go.Bar(
                            x=valores_plot if orientacao_horizontal else insts,
                            y=insts if orientacao_horizontal else valores_plot,
                            orientation='h' if orientacao_horizontal else 'v',
                            marker=dict(color=cores_barras, opacity=0.9),
                            text=labels_barras_delta if mostrar_data_labels else None,
                            textposition='outside' if mostrar_data_labels else 'none',
                            textfont=dict(size=12, color='#1A1A1A'),
                            cliponaxis=False,
                            customdata=np.stack([
                                [d['delta_texto'] for d in dados_grafico],
                                [d['variacao_texto'] for d in dados_grafico],
                                [d['memoria_calculo'] for d in dados_grafico],
                            ], axis=-1),
                            hovertemplate=(
                                "<b>%{y}</b><br>" if orientacao_horizontal else "<b>%{x}</b><br>"
                            ) + "Δ: %{customdata[0]}<br>Variação: %{customdata[1]}<br>%{customdata[2]}<extra></extra>"
                        ))

                        fig_barras.update_layout(
                            title=dict(
                                text=(
                                    f"{variavel}: "
                                    f"{formatar_periodo_mm_yyyy(periodo_inicial_delta)} → "
                                    f"{formatar_periodo_mm_yyyy(periodo_subsequente_delta)}"
                                ),
                                font=dict(size=16, family='IBM Plex Sans')
                            ),
                            height=max(450, len(dados_grafico) * 25 + 160),
                            plot_bgcolor='#f8f9fa',
                            paper_bgcolor='white',
                            showlegend=False,
                            xaxis=dict(
                                showgrid=True if not orientacao_horizontal else True,
                                zeroline=True,
                                zerolinecolor='#444',
                                tickformat=eixo_tickformat if orientacao_horizontal else None,
                                ticksuffix=eixo_ticksuffix if orientacao_horizontal else None,
                                title=eixo_titulo if orientacao_horizontal else None
                            ),
                            yaxis=dict(
                                showgrid=False if orientacao_horizontal else True,
                                zeroline=True,
                                zerolinecolor='#444',
                                tickformat=eixo_tickformat if not orientacao_horizontal else None,
                                ticksuffix=eixo_ticksuffix if not orientacao_horizontal else None,
                                title=eixo_titulo if not orientacao_horizontal else None
                            ),
                            separators=',.',
                            font=dict(family='IBM Plex Sans'),
                            margin=dict(l=60, r=20, t=80, b=100)
                        )

                        st.markdown(f"### {variavel}")
                        st.plotly_chart(fig_barras, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})
                        _renderizar_memoria_delta_rankings(
                            dados_grafico,
                            variavel,
                            periodo_inicial_delta,
                            periodo_subsequente_delta,
                            coluna_variavel_delta=coluna_variavel,
                        )

                        if bancos_selecionados_delta:
                            idx_ini_hist = periodos_disponiveis.index(periodo_inicial_delta)
                            idx_fin_hist = periodos_disponiveis.index(periodo_subsequente_delta)
                            if idx_ini_hist > idx_fin_hist:
                                idx_ini_hist, idx_fin_hist = idx_fin_hist, idx_ini_hist
                            periodos_hist = periodos_disponiveis[idx_ini_hist:idx_fin_hist + 1]

                            df_hist = df[
                                df['Período'].isin(periodos_hist)
                                & df['Instituição'].isin(bancos_selecionados_delta)
                            ].copy()

                            if not df_hist.empty and coluna_variavel in df_hist.columns:
                                format_hist = get_axis_format(coluna_variavel)
                                fig_hist = go.Figure()
                                for instituicao in bancos_selecionados_delta:
                                    df_banco = df_hist[df_hist['Instituição'] == instituicao].copy()
                                    if df_banco.empty:
                                        continue
                                    df_banco['ano'] = df_banco['Período'].str.split('/').str[1].astype(int)
                                    df_banco['trimestre'] = df_banco['Período'].str.split('/').str[0].astype(int)
                                    df_banco = df_banco.sort_values(['ano', 'trimestre'])
                                    y_values = df_banco[coluna_variavel] * format_hist['multiplicador']
                                    cor_banco = obter_cor_banco(instituicao) or None

                                    if coluna_variavel == 'Lucro Líquido Acumulado YTD':
                                        fig_hist.add_trace(go.Bar(
                                            x=df_banco['Período'],
                                            y=y_values,
                                            name=instituicao,
                                            marker=dict(color=cor_banco),
                                            hovertemplate=(
                                                f'<b>{instituicao}</b><br>%{{x}}<br>'
                                                f'%{{y:{format_hist["tickformat"]}}}{format_hist["ticksuffix"]}<extra></extra>'
                                            )
                                        ))
                                    elif coluna_variavel == 'Lucro Líquido Trimestral':
                                        df_w = df_banco.dropna(subset=[coluna_variavel]).copy()
                                        if not df_w.empty:
                                            y_w = df_w[coluna_variavel] * format_hist['multiplicador']
                                            medida = ['relative'] * len(df_w) + ['total']
                                            x_w = df_w['Período'].tolist() + ['Total Acumulado']
                                            y_total = y_w.sum()
                                            y_vals = y_w.tolist() + [y_total]
                                            fig_hist.add_trace(go.Waterfall(
                                                x=x_w,
                                                y=y_vals,
                                                measure=medida,
                                                name=instituicao,
                                                increasing={'marker': {'color': '#2E7D32'}},
                                                decreasing={'marker': {'color': '#C62828'}},
                                                totals={'marker': {'color': '#1f77b4'}},
                                                customdata=[[instituicao]] * len(x_w),
                                                hovertemplate='<b>%{customdata[0]}</b><br>%{x}<br>%{y:,.0f}MM<extra></extra>'
                                            ))
                                    else:
                                        fig_hist.add_trace(go.Scatter(
                                            x=df_banco['Período'],
                                            y=y_values,
                                            mode='lines',
                                            name=instituicao,
                                            line=dict(width=2, color=cor_banco),
                                            hovertemplate=(
                                                f'<b>{instituicao}</b><br>%{{x}}<br>'
                                                f'%{{y:{format_hist["tickformat"]}}}{format_hist["ticksuffix"]}<extra></extra>'
                                            )
                                        ))

                                st.markdown("### evolução histórica (dados brutos)")
                                fig_hist.update_layout(
                                    height=320,
                                    margin=dict(l=10, r=10, t=40, b=30),
                                    plot_bgcolor='#f8f9fa',
                                    paper_bgcolor='white',
                                    showlegend=True,
                                    legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
                                    xaxis=dict(
                                        showgrid=False,
                                        tickmode='array' if coluna_variavel in ['Lucro Líquido Acumulado YTD', 'Lucro Líquido Trimestral'] else None,
                                        tickvals=(periodos_hist + ['Total Acumulado']) if coluna_variavel == 'Lucro Líquido Trimestral' else (periodos_hist if coluna_variavel == 'Lucro Líquido Acumulado YTD' else None),
                                        ticktext=(periodos_hist + ['Total']) if coluna_variavel == 'Lucro Líquido Trimestral' else (periodos_hist if coluna_variavel == 'Lucro Líquido Acumulado YTD' else None),
                                        categoryorder='array' if coluna_variavel in ['Lucro Líquido Acumulado YTD', 'Lucro Líquido Trimestral'] else None,
                                        categoryarray=(periodos_hist + ['Total Acumulado']) if coluna_variavel == 'Lucro Líquido Trimestral' else (periodos_hist if coluna_variavel == 'Lucro Líquido Acumulado YTD' else None)
                                    ),
                                    yaxis=dict(
                                        showgrid=True,
                                        gridcolor='#e0e0e0',
                                        tickformat=format_hist['tickformat'],
                                        ticksuffix=format_hist['ticksuffix']
                                    ),
                                    font=dict(family='IBM Plex Sans'),
                                    barmode='group' if coluna_variavel == 'Lucro Líquido Acumulado YTD' else ('overlay' if coluna_variavel == 'Lucro Líquido Trimestral' else None)
                                )

                                st.plotly_chart(fig_hist, width='stretch', config={'displayModeBar': 'hover', 'displaylogo': False})

                                st.caption("histórico exibido apenas para conferência visual (sem exportação nesta seção).")

                        st.markdown("#### dados brutos comparados")
                        df_resumo = pd.DataFrame(dados_grafico)
                        df_resumo = df_resumo.rename(columns={
                            'instituicao': 'Instituição',
                            'valor_ini': periodo_inicial_delta,
                            'valor_sub': periodo_subsequente_delta,
                            'delta_texto': 'Delta',
                            'variacao_texto': 'Variação %'
                        })
                        df_resumo = df_resumo[['Instituição', periodo_inicial_delta, periodo_subsequente_delta, 'Delta', 'Variação %']]
                        df_resumo_exibicao = df_resumo.copy()
                        for col_periodo in [periodo_inicial_delta, periodo_subsequente_delta]:
                            df_resumo_exibicao[col_periodo] = df_resumo_exibicao[col_periodo].apply(
                                lambda v: _formatar_br(v, 2)
                            )
                        with st.expander("Tabela de dados brutos (delta)", expanded=False):
                            st.dataframe(df_resumo_exibicao, use_container_width=True)
                        st.caption("exportação disponível apenas na visão tabela.")
                elif _indicador_incompativel:
                    pass  # Warning já exibido acima
                elif not periodo_valido:
                    pass  # Já exibiu warning acima
                elif not variaveis_selecionadas_delta:
                    st.info("selecione ao menos uma variável para análise")
                else:
                    st.info("selecione instituições para comparar")

            # =====================================================================
            # VISÃO TABELA — Posicionamento rápido por pool
            # =====================================================================
            if grafico_base == "Tabela":
                st.markdown("---")
                st.markdown("### visão tabela (posicionamento)")

                # --- Controles ---
                col_tab_periodo, col_tab_pool, col_tab_modo = st.columns([1.2, 1.0, 1.0])

                with col_tab_periodo:
                    periodo_tabela = st.selectbox(
                        "período",
                        periodos,
                        index=0,
                        key="periodo_tabela_v1",
                        format_func=periodo_para_exibicao,
                    )

                with col_tab_pool:
                    pool_tabela = st.selectbox(
                        "pool",
                        ["Top 5", "Top 10", "Top 15", "Top 20"],
                        index=1,
                        key="pool_tabela_v1",
                    )

                with col_tab_modo:
                    modo_tabela = st.radio(
                        "modo",
                        ["Trimestral", "Acumulado"],
                        index=0,
                        key="modo_tabela_v1",
                        horizontal=True,
                    )

                # Seleção individual de IFs adicionais
                df_tab_periodo = df[df['Período'] == periodo_tabela].copy() if periodo_tabela else pd.DataFrame()
                bancos_tab_todos = df_tab_periodo['Instituição'].dropna().unique().tolist() if not df_tab_periodo.empty else []
                bancos_tab_todos = ordenar_bancos_com_alias(bancos_tab_todos, dict_aliases)

                top_map_tab = {"Top 5": 5, "Top 10": 10, "Top 15": 15, "Top 20": 20}
                bancos_pool_tab = _obter_top_instituicoes_por_ativo(df_tab_periodo, top_map_tab.get(pool_tabela, 10))

                # Filtrar opções do multiselect para excluir IFs já no pool
                bancos_fora_pool = [b for b in bancos_tab_todos if b not in bancos_pool_tab]
                bancos_adicionados = st.multiselect(
                    "adicionar instituições ao ranking",
                    bancos_fora_pool,
                    default=[],
                    key="bancos_tabela_add_v1",
                    help="Selecione instituições fora do pool para encaixá-las na posição real do ranking.",
                )

                # --- Definir colunas conforme modo ---
                if modo_tabela == "Trimestral":
                    colunas_tabela = {
                        'Ativo Total': 'Ativo Total',
                        'Carteira de Crédito': next((c for c in ['Carteira de Crédito*', 'Carteira de Crédito Bruta', 'Carteira de Crédito'] if c in df.columns), None),
                        'Core Funding': next((c for c in ['Core Funding*', 'Core Funding', 'Captações'] if c in df.columns), None),
                        'Patrimônio Líquido': 'Patrimônio Líquido' if 'Patrimônio Líquido' in df.columns else None,
                        'CET1 (%)': next((c for c in ['Índice de Capital Principal (CET1)', 'Índice de Capital Principal'] if c in df.columns), None),
                        'Basileia (%)': 'Índice de Basileia' if 'Índice de Basileia' in df.columns else None,
                        'Lucro Líquido Tri.': 'Lucro Líquido Trimestral' if 'Lucro Líquido Trimestral' in df.columns else None,
                        'ROE Tri. An. (%)': next((c for c in ['ROE Trim. Anualizado (%)', 'ROE trimestral anualizado (%)', 'ROE Trimestral An. (%)'] if c in df.columns), None),
                    }
                else:
                    colunas_tabela = {
                        'Ativo Total': 'Ativo Total',
                        'Carteira de Crédito': next((c for c in ['Carteira de Crédito*', 'Carteira de Crédito Bruta', 'Carteira de Crédito'] if c in df.columns), None),
                        'Core Funding': next((c for c in ['Core Funding*', 'Core Funding', 'Captações'] if c in df.columns), None),
                        'Patrimônio Líquido': 'Patrimônio Líquido' if 'Patrimônio Líquido' in df.columns else None,
                        'CET1 (%)': next((c for c in ['Índice de Capital Principal (CET1)', 'Índice de Capital Principal'] if c in df.columns), None),
                        'Basileia (%)': 'Índice de Basileia' if 'Índice de Basileia' in df.columns else None,
                        'Lucro Líquido Ac.': 'Lucro Líquido Acumulado YTD' if 'Lucro Líquido Acumulado YTD' in df.columns else None,
                        'ROE Ac. An. (%)': next((c for c in ['ROE Ac. Anualizado (%)', 'ROE Ac. YTD an. (%)'] if c in df.columns), None),
                    }

                # Filtrar colunas disponíveis
                colunas_tabela = {k: v for k, v in colunas_tabela.items() if v is not None and v in df.columns}

                if not colunas_tabela or df_tab_periodo.empty:
                    st.warning("dados insuficientes para montar a tabela neste período.")
                else:
                    # --- Calcular ranking global por ativo total ---
                    col_ativo = 'Ativo Total'
                    df_ranking_global = df_tab_periodo[['Instituição', col_ativo]].copy()
                    df_ranking_global[col_ativo] = pd.to_numeric(df_ranking_global[col_ativo], errors='coerce')
                    df_ranking_global = df_ranking_global.dropna(subset=[col_ativo])
                    df_ranking_global = df_ranking_global.drop_duplicates(subset=['Instituição'], keep='first')
                    df_ranking_global = df_ranking_global.sort_values(col_ativo, ascending=False).reset_index(drop=True)
                    df_ranking_global['#'] = range(1, len(df_ranking_global) + 1)
                    rank_map = dict(zip(df_ranking_global['Instituição'], df_ranking_global['#']))

                    # --- Montar lista de IFs: pool + adicionados ---
                    bancos_tabela = list(bancos_pool_tab or [])
                    for b in (bancos_adicionados or []):
                        if b not in bancos_tabela:
                            bancos_tabela.append(b)

                    if not bancos_tabela:
                        st.info("nenhuma instituição selecionada.")
                    else:
                        # --- Filtrar dados ---
                        df_tab = df_tab_periodo[df_tab_periodo['Instituição'].isin(bancos_tabela)].copy()
                        df_tab = df_tab.drop_duplicates(subset=['Instituição'], keep='first')

                        # --- Montar tabela de exibição ---
                        linhas = []
                        for inst in bancos_tabela:
                            row_data = df_tab[df_tab['Instituição'] == inst]
                            if row_data.empty:
                                continue
                            row = row_data.iloc[0]
                            linha = {'#': rank_map.get(inst, '—'), 'Instituição': inst}
                            for label_col, col_real in colunas_tabela.items():
                                val_raw = row.get(col_real, None)
                                if val_raw is not None:
                                    val_raw = pd.to_numeric(val_raw, errors='coerce')
                                linha[label_col] = val_raw
                            linhas.append(linha)

                        if not linhas:
                            st.info("sem dados para as instituições selecionadas neste período.")
                        else:
                            df_display = pd.DataFrame(linhas)

                            # Ordenar por Ativo Total desc
                            if 'Ativo Total' in df_display.columns:
                                df_display = df_display.sort_values('Ativo Total', ascending=False, na_position='last')
                                df_display = df_display.reset_index(drop=True)

                            # --- Criar versão formatada ---
                            df_formatado = df_display.copy()
                            for label_col, col_real in colunas_tabela.items():
                                if label_col not in df_formatado.columns:
                                    continue
                                if _is_variavel_percentual(col_real):
                                    df_formatado[label_col] = df_formatado[label_col].apply(
                                        lambda v: formatar_percentual_br(v * 100, casas=2) if pd.notna(v) and abs(v) <= 1 else (
                                            formatar_percentual_br(v, casas=2) if pd.notna(v) else "N/D"
                                        )
                                    )
                                elif col_real in VARS_MOEDAS:
                                    df_formatado[label_col] = df_formatado[label_col].apply(
                                        lambda v: formatar_monetario_br_auto_reais(v) if pd.notna(v) else "N/D"
                                    )
                                else:
                                    df_formatado[label_col] = df_formatado[label_col].apply(
                                        lambda v: formatar_numero_br(v, casas=2) if pd.notna(v) else "N/D"
                                    )

                            # --- Destacar IFs adicionadas individualmente ---
                            bancos_adicionados_set = set(bancos_adicionados or [])

                            def _style_tabela(row):
                                if row['Instituição'] in bancos_adicionados_set:
                                    return ['background-color: #f5f5f0; font-style: italic'] * len(row)
                                return [''] * len(row)

                            st.caption(
                                f"**{pool_tabela}** por Ativo Total — "
                                f"período: {periodo_para_exibicao(periodo_tabela)} — "
                                f"modo: {modo_tabela}"
                            )

                            styled_df = df_formatado.style.apply(_style_tabela, axis=1)
                            st.dataframe(
                                styled_df,
                                use_container_width=True,
                                hide_index=True,
                            )

                            if bancos_adicionados_set:
                                st.caption("linhas em *itálico* = instituições adicionadas individualmente (fora do pool).")

                            # --- Exportação ---
                            st.markdown("#### exportar")
                            df_export_tab = df_display.copy()
                            df_export_tab.insert(0, 'Período', formatar_periodo_mm_yyyy(periodo_tabela))

                            buffer_tab = BytesIO()
                            with pd.ExcelWriter(buffer_tab, engine='xlsxwriter') as writer:
                                df_export_tab.to_excel(writer, index=False, sheet_name='ranking_tabela')
                            buffer_tab.seek(0)

                            st.download_button(
                                label="Download Excel",
                                data=buffer_tab,
                                file_name=f"ranking_tabela_{formatar_periodo_mm_yyyy(periodo_tabela).replace('/', '-')}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key="exportar_tabela_excel_v1",
                                use_container_width=False,
                            )

    else:
        st.info("carregando dados automaticamente do github...")
        st.markdown("por favor, aguarde alguns segundos e recarregue a página")

elif menu == "Contribuições FGC/FGCoop":
    st.markdown("### contribuições fgc/fgcoop")
    st.caption("Conta COSIF 8118500009: usamos o acumulado até o mês final e, no 2º semestre, somamos também o valor de junho do mesmo ano.")

    periodos_yyyymm = _listar_periodos_bloprudencial_disponiveis(_cache_version_token("bloprudencial"))
    if not periodos_yyyymm:
        st.warning("não foi possível identificar períodos BLOPRUDENCIAL disponíveis.")
    else:
        periodos_yyyymm_desc = sorted(periodos_yyyymm, reverse=True)
        idx_default_end = 0
        idx_default_start = min(2, len(periodos_yyyymm_desc) - 1)

        col_start, col_end, col_topn = st.columns([1.2, 1.2, 1])
        with col_start:
            start_period = st.selectbox(
                "período inicial (yyyymm)",
                periodos_yyyymm_desc,
                index=idx_default_start,
                format_func=_yyyymm_para_periodo_exibicao,
                key="fgc_start_period",
            )
        with col_end:
            end_period = st.selectbox(
                "período final (yyyymm)",
                periodos_yyyymm_desc,
                index=idx_default_end,
                format_func=_yyyymm_para_periodo_exibicao,
                key="fgc_end_period",
            )
        with col_topn:
            top_n = st.selectbox("top n", [10, 20, 50], index=0, key="fgc_top_n")

        if start_period > end_period:
            st.error("o período inicial deve ser menor ou igual ao período final.")
        else:
            mes_end = int(end_period[4:6])
            periodos_necessarios = {start_period, end_period}
            if mes_end > 6:
                periodos_necessarios.add(f"{end_period[:4]}06")

            st.caption(
                "LOG regra aplicada: Opção B (YTD reconstruído sempre pelo período final). "
                f"Meses carregados: {', '.join(sorted(periodos_necessarios))}."
            )

            df_fgc = _carregar_fgc_8118500009_por_periodos(tuple(sorted(periodos_necessarios)), loader_version="v1")
            if df_fgc.empty:
                st.warning("sem dados da conta 8118500009 para os períodos selecionados.")
            else:
                df_fgc = _aplicar_aliases_df(df_fgc, st.session_state.get("dict_aliases", {}))

                bancos_todos = sorted(df_fgc["Instituição"].dropna().astype(str).unique().tolist())
                bancos_todos = ordenar_bancos_com_alias(bancos_todos, st.session_state.get("dict_aliases", {}))
                default_bancos = _encontrar_bancos_default(bancos_todos)
                bancos_selecionados = st.multiselect(
                    "selecionar instituições",
                    bancos_todos,
                    default=default_bancos,
                    key="fgc_bancos",
                    max_selections=60,
                )

                if bancos_selecionados:
                    df_fgc = df_fgc[df_fgc["Instituição"].isin(bancos_selecionados)].copy()

                if df_fgc.empty:
                    st.info("selecione instituições para visualizar o ranking.")
                else:
                    piv = (
                        df_fgc.pivot_table(index="Instituição", columns="DATA_BASE", values="FGC_8118500009", aggfunc="sum")
                        .reset_index()
                    )

                    linhas = []
                    for _, row in piv.iterrows():
                        inst = row["Instituição"]
                        valores_por_mes = {
                            c: row[c]
                            for c in piv.columns
                            if c != "Instituição"
                        }
                        ytd_val, componentes = _calcular_ytd_customizado_fgc(start_period, end_period, valores_por_mes)
                        if ytd_val is None:
                            continue
                        linhas.append({
                            "Instituição": inst,
                            "FGC YTD": float(ytd_val),
                            "FGC YTD (abs)": abs(float(ytd_val)),
                            "Componente End": componentes.get("end"),
                            "Componente Junho": componentes.get("jun"),
                        })

                    df_rank = pd.DataFrame(linhas)
                    if df_rank.empty:
                        st.warning("não há instituições com dados suficientes para cálculo do YTD customizado.")
                    else:
                        df_rank = df_rank.sort_values("FGC YTD (abs)", ascending=False)
                        df_top = df_rank.head(int(top_n)).copy()
                        total_exibido = float(df_top["FGC YTD (abs)"].sum())
                        if total_exibido > 0:
                            df_top["% do Total Exibido"] = (df_top["FGC YTD (abs)"] / total_exibido) * 100.0
                        else:
                            df_top["% do Total Exibido"] = 0.0
                        df_top["Ranking"] = range(1, len(df_top) + 1)

                        titulo = f"Contribuições FGC/FGCoop (abs) - {_yyyymm_para_periodo_exibicao(end_period)}"
                        fig_fgc = px.bar(
                            df_top.sort_values("FGC YTD (abs)", ascending=True),
                            x="FGC YTD (abs)",
                            y="Instituição",
                            orientation="h",
                            text="FGC YTD (abs)",
                            title=titulo,
                        )
                        fig_fgc.update_traces(
                            marker_color="#FF6200",
                            texttemplate="%{text:,.0f}",
                            textposition="outside",
                            textfont=dict(size=16),
                            cliponaxis=False,
                        )
                        fig_fgc.update_layout(
                            xaxis_title="Contribuição FGC YTD (abs)",
                            yaxis_title="Instituição",
                            height=max(420, min(980, 34 * len(df_top) + 220)),
                            plot_bgcolor="#f8f9fa",
                            paper_bgcolor="white",
                            font=dict(family="IBM Plex Sans"),
                            margin=dict(r=160),
                        )
                        st.plotly_chart(fig_fgc, width='stretch', config={'displayModeBar': False})

                        st.markdown("#### validação rápida")
                        amostra = df_top.iloc[0]
                        st.caption(
                            f"Instituição amostra: {amostra['Instituição']} | "
                            f"End={amostra['Componente End']:.2f} | "
                            f"Jun={amostra['Componente Junho'] if pd.notna(amostra['Componente Junho']) else 'N/A'} | "
                            f"YTD={amostra['FGC YTD']:.2f} | abs={amostra['FGC YTD (abs)']:.2f}"
                        )
                        if end_period == "202509":
                            row_25 = df_rank.iloc[0]
                            st.caption(
                                "Teste 9M25 (regra): 202506 + 202509 => "
                                f"{row_25['Componente Junho']} + {row_25['Componente End']} = {row_25['FGC YTD']}"
                            )
                        if end_period == "202505":
                            row_25 = df_rank.iloc[0]
                            st.caption(
                                "Teste 5M25 (regra): usa apenas 202505 => "
                                f"{row_25['Componente End']}"
                            )

                        df_show = df_top[["Ranking", "Instituição", "FGC YTD", "FGC YTD (abs)", "% do Total Exibido", "Componente End", "Componente Junho"]].copy()

                        st.markdown("#### Exportar")
                        buffer_excel = BytesIO()
                        with pd.ExcelWriter(buffer_excel, engine='xlsxwriter') as writer:
                            df_show.to_excel(writer, index=False, sheet_name='fgc_ranking')
                            workbook = writer.book
                            worksheet = writer.sheets['fgc_ranking']

                            fmt_header = workbook.add_format({
                                'bold': True,
                                'bg_color': '#F2F2F2',
                                'border': 1,
                                'align': 'center',
                                'valign': 'vcenter'
                            })
                            fmt_num = workbook.add_format({'num_format': '#,##0'})
                            fmt_pct = workbook.add_format({'num_format': '0.00"%"'})
                            fmt_text = workbook.add_format({'align': 'left'})

                            for col_idx, col_name in enumerate(df_show.columns):
                                worksheet.write(0, col_idx, col_name, fmt_header)
                                tamanho_base = max(len(str(col_name)), 12)
                                if col_name == "Instituição":
                                    largura = max(tamanho_base, int(df_show[col_name].astype(str).str.len().max()) + 2)
                                    worksheet.set_column(col_idx, col_idx, min(largura, 45), fmt_text)
                                elif col_name == "% do Total Exibido":
                                    worksheet.set_column(col_idx, col_idx, max(tamanho_base, 18), fmt_pct)
                                else:
                                    worksheet.set_column(col_idx, col_idx, max(tamanho_base, 16), fmt_num)

                            worksheet.freeze_panes(1, 0)
                            worksheet.autofilter(0, 0, len(df_show), len(df_show.columns) - 1)
                        buffer_excel.seek(0)
                        st.download_button(
                            label="Download Excel",
                            data=buffer_excel,
                            file_name=f"fgc_ranking_{end_period}.xlsx",
                            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                            key="exportar_fgc_excel",
                            use_container_width=True,
                        )

elif menu == "DRE" or (menu == "DRE (Ind. e Congl.)" and dre_consolidada_tipo == "Conglomerado prudencial"):
    st.markdown("### Demonstração de Resultado (DRE)")
    st.caption("Tabela DRE a partir de Mar/25, com marcadores ▲/▼ (quando há base comparável no ano anterior) em relação ao mesmo período acumulado")

    DRE_ANO_EXIBICAO_INICIAL = 2025
    DRE_MES_EXIBICAO_INICIAL = 3

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_dre_data():
        manager = get_cache_manager()
        resultado = manager.carregar("dre")
        if resultado.sucesso and resultado.dados is not None:
            return resultado.dados, None
        return None, resultado.mensagem

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_principal_captacoes_data():
        manager = get_cache_manager()
        resultado = manager.carregar("principal")
        if not resultado.sucesso or resultado.dados is None:
            return pd.DataFrame(), resultado.mensagem

        df_principal = resultado.dados.copy()
        col_inst = find_column(df_principal, "Instituição") or find_column(df_principal, "Instituicao")
        col_periodo = find_column(df_principal, "Período") or find_column(df_principal, "Periodo")
        col_capt = find_column(df_principal, "Captações") or find_column(df_principal, "Captação")
        if not col_inst or not col_periodo or not col_capt:
            return pd.DataFrame(), "Colunas de Captações não encontradas no cache principal"

        df_principal = df_principal[[col_inst, col_periodo, col_capt]].rename(
            columns={col_inst: "Instituicao", col_periodo: "Periodo", col_capt: "Captacoes"}
        )
        df_principal["Instituicao"] = df_principal["Instituicao"].astype(str).str.strip()
        df_principal["Periodo"] = df_principal["Periodo"].astype(str).str.strip()
        df_principal["Captacoes"] = pd.to_numeric(df_principal["Captacoes"], errors="coerce")
        return df_principal, None

    def normalize_sources(value):
        if value is None:
            return []
        if isinstance(value, list):
            return [v for v in value if isinstance(v, str) and v.strip()]
        if isinstance(value, str):
            parts = [p.strip() for p in value.replace("|", ";").split(";")]
            return [p for p in parts if p]
        return []

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_dre_cosif_mapping():
        """Carrega mapeamento COSIF da DRE (etapa 0+) a partir de arquivo versionado."""
        caminho = Path("data/dre_cosif_mapping.json")
        if not caminho.exists():
            return {}
        try:
            payload = json.loads(caminho.read_text(encoding="utf-8"))
        except Exception:
            return {}

        mappings = payload.get("mappings", []) if isinstance(payload, dict) else []
        mapa = {}
        for item in mappings:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()
            if not label:
                continue
            contas = [
                str(c).strip() for c in item.get("cosif_accounts", [])
                if str(c).strip()
            ]
            depara = []
            for linha in item.get("cosif_depara", []) if isinstance(item.get("cosif_depara", []), list) else []:
                if not isinstance(linha, dict):
                    continue
                conta = str(linha.get("account") or "").strip()
                desc = str(linha.get("description") or "").strip()
                if not conta:
                    continue
                depara.append({"account": conta, "description": desc})

            # Backward compatibility: se vier apenas cosif_accounts, converte para de-para sem descrição.
            if not depara and contas:
                depara = [{"account": c, "description": ""} for c in contas]

            mapa[label] = {
                "ifdata_label": str(item.get("ifdata_label") or "").strip(),
                "contas": contas,
                "depara": depara,
                "formula": str(item.get("cosif_formula") or "").strip(),
                "status": str(item.get("status") or "").strip(),
                "source": str(item.get("source") or "").strip(),
            }
        return mapa

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_cosif_pdf_description_map():
        """Carrega mapa COSIF (código numérico -> descrição) extraído do PDF oficial em cache."""
        try:
            return get_cosif_description_map_cached()
        except Exception:
            return {}

    @st.cache_data(ttl=86400, show_spinner=False)
    def load_cosif_metadata_batch_cached(accounts_tuple):
        """Carrega metadados COSIF (título/função/base normativa) com cache persistido em disco."""
        try:
            return get_cosif_metadata_for_accounts(list(accounts_tuple), force_refresh=False)
        except Exception:
            return {}

    def load_dre_mapping():
        return [
            {
                "label": "Resultado de Intermediação Financeira Bruto",
                "sources": [
                    "Rendas de Aplicações Interfinanceiras de Liquidez (a)",
                    "Rendas de Títulos e Valores Mobiliários (b)",
                    "Rendas de Operações de Crédito (c)",
                    "Rendas de Arrendamento Financeiro (d)",
                    "Rendas de Outras Operações com Características de Concessão de Crédito (e)",
                ],
                "concept": "Resultado de intermediação financeira bruto (a+b+c+d+e).",
                "original_label": "Resultado de Intermediação Financeira Bruto",
            },
            {
                "label": "Rec. Aplicações Interfinanceiras Liquidez",
                "sources": ["Rendas de Aplicações Interfinanceiras de Liquidez (a)"],
                "concept": "Receitas de aplicações interfinanceiras de liquidez.",
                "original_label": "Rendas de Aplicações Interfinanceiras de Liquidez (a)",
                "is_child": True,
            },
            {
                "label": "Rec. TVMs",
                "sources": ["Rendas de Títulos e Valores Mobiliários (b)"],
                "concept": "Receitas de títulos e valores mobiliários.",
                "original_label": "Rendas de Títulos e Valores Mobiliários (b)",
                "is_child": True,
            },
            {
                "label": "Rec. Crédito",
                "sources": ["Rendas de Operações de Crédito (c)"],
                "concept": "Receitas de operações de crédito.",
                "original_label": "Rendas de Operações de Crédito (c)",
                "is_child": True,
            },
            {
                "label": "Rec. Arrendamento Financeiro",
                "sources": ["Rendas de Arrendamento Financeiro (d)"],
                "concept": "Receitas de arrendamento financeiro.",
                "original_label": "Rendas de Arrendamento Financeiro (d)",
                "is_child": True,
            },
            {
                "label": "Rec. Outras Operações c/ Características de Crédito",
                "sources": ["Rendas de Outras Operações com Características de Concessão de Crédito (e)"],
                "concept": "Receitas de outras operações com características de crédito.",
                "original_label": "Rendas de Outras Operações com Características de Concessão de Crédito (e)",
                "is_child": True,
            },
            {
                "label": "Desp. PDD",
                "sources": ["Resultado com Perda Esperada (f)"],
                "concept": "Despesa com perdas esperadas (PDD).",
                "original_label": "Resultado com Perda Esperada (f)",
            },
            {
                "label": "Desp. Captação",
                "sources": ["Despesas de Captações (g)"],
                "concept": "Despesas de captação.",
                "original_label": "Despesas de Captações (g)",
            },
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
            {
                "label": "Desp. Dívida Elegível a Capital",
                "sources": ["Despesas de Instrumentos de Dívida Elegíveis a Capital (h)"],
                "concept": "Despesas com dívida elegível a capital.",
                "original_label": "Despesas de Instrumentos de Dívida Elegíveis a Capital (h)",
            },
            {
                "label": "Res. Derivativos",
                "sources": ["Resultado com Derivativos (i)"],
                "concept": "Resultado com derivativos.",
                "original_label": "Resultado com Derivativos (i)",
            },
            {
                "label": "Outros Res. Intermediação Financeira",
                "sources": ["Outros Resultados de Intermediação Financeira (j)"],
                "concept": "Outros resultados de intermediação financeira.",
                "original_label": "Outros Resultados de Intermediação Financeira (j)",
            },
            {
                "label": "Resultado Int. Financeira Líquido",
                "sources": [
                    "Rendas de Aplicações Interfinanceiras de Liquidez (a)",
                    "Rendas de Títulos e Valores Mobiliários (b)",
                    "Rendas de Operações de Crédito (c)",
                    "Rendas de Arrendamento Financeiro (d)",
                    "Rendas de Outras Operações com Características de Concessão de Crédito (e)",
                    "Resultado com Perda Esperada (f)",
                    "Despesas de Captações (g)",
                    "Despesas de Instrumentos de Dívida Elegíveis a Capital (h)",
                    "Resultado com Derivativos (i)",
                    "Outros Resultados de Intermediação Financeira (j)",
                ],
                "concept": "Resultado de intermediação financeira líquido.",
                "original_label": "Resultado de Intermediação Financeira (k) = (a) + (b) + (c) + (d) + (e) + (f) + (g) + (h) + (i) + (j)",
            },
            {
                "label": "Resultado Transações Pgto",
                "sources": ["Resultado com Transações de Pagamento (l)"],
                "concept": "Resultado com transações de pagamento.",
                "original_label": "Resultado com Transações de Pagamento (l)",
            },
            {
                "label": "Renda Tarifas Bancárias",
                "sources": ["Rendas de Tarifas Bancárias (m)"],
                "concept": "Receitas de tarifas bancárias.",
                "original_label": "Rendas de Tarifas Bancárias (m)",
            },
            {
                "label": "Outras Prestações de Serviços",
                "sources": ["Outras Rendas de Prestação de Serviços (n)"],
                "concept": "Outras receitas de prestação de serviços.",
                "original_label": "Outras Rendas de Prestação de Serviços (n)",
            },
            {
                "label": "Desp. Pessoal",
                "sources": ["Despesas de Pessoal (o)"],
                "concept": "Despesas com pessoal.",
                "original_label": "Despesas de Pessoal (o)",
            },
            {
                "label": "Desp. Adm",
                "sources": ["Despesas Administrativas (p)"],
                "concept": "Despesas administrativas.",
                "original_label": "Despesas Administrativas (p)",
            },
            {
                "label": "Desp. PDD Outras Operações",
                "sources": ["Resultado com Perdas Esperadas de Outras Operações (q)"],
                "concept": "Perdas esperadas de outras operações.",
                "original_label": "Resultado com Perdas Esperadas de Outras Operações (q)",
            },
            {
                "label": "Desp. JSCP Cooperativas",
                "sources": ["Despesas de Juros Sobre Capital Próprio de Cooperativas (r)"],
                "concept": "Juros sobre capital próprio (cooperativas).",
                "original_label": "Despesas de Juros Sobre Capital Próprio de Cooperativas (r)",
            },
            {
                "label": "Desp. Tributárias",
                "sources": ["Despesas Tributárias (s)"],
                "concept": "Despesas tributárias.",
                "original_label": "Despesas Tributárias (s)",
            },
            {
                "label": "Res. Participação Controladas",
                "sources": ["Resultado de Participações (t)"],
                "concept": "Resultado de participações em controladas/coligadas.",
                "original_label": "Resultado de Participações (t)",
            },
            {
                "label": "Outras Receitas",
                "sources": ["Outras Receitas (u)"],
                "concept": "Outras receitas.",
                "original_label": "Outras Receitas (u)",
            },
            {
                "label": "Outras Despesas",
                "sources": ["Outras Despesas (v)"],
                "concept": "Outras despesas.",
                "original_label": "Outras Despesas (v)",
            },
            {
                "label": "IR/CSLL",
                "sources": ["Imposto de Renda e Contribuição Social (y)"],
                "concept": "Imposto de renda e contribuição social.",
                "original_label": "Imposto de Renda e Contribuição Social (y)",
            },
            {
                "label": "Res. Participação Lucro",
                "sources": ["Participações no Lucro (z)"],
                "concept": "Participações no lucro.",
                "original_label": "Participações no Lucro (z)",
            },
            {
                "label": "Lucro Líquido Período Acumulado",
                "sources": ["Lucro Líquido (aa) = (x) + (y) + (z)"],
                "concept": "Lucro líquido acumulado no período.",
                "original_label": "Lucro Líquido (aa) = (x) + (y) + (z)",
            },
        ]

    def find_column(df, source_name: str):
        if source_name in df.columns:
            return source_name
        target = source_name.strip().lower()
        for col in df.columns:
            if str(col).strip().lower() == target:
                return col
        for col in df.columns:
            if target in str(col).strip().lower():
                return col
        return None

    def coerce_numeric(series: pd.Series) -> pd.Series:
        if series is None:
            return series
        if series.dtype == object:
            cleaned = (
                series.astype(str)
                .str.replace(".", "", regex=False)
                .str.replace(",", ".", regex=False)
            )
            return pd.to_numeric(cleaned, errors="coerce")
        return pd.to_numeric(series, errors="coerce")

    def detectar_colunas_basicas(df: pd.DataFrame):
        col_periodo = None
        for candidato in ["Período", "Periodo", "PERIODO", "PERÍODO"]:
            if candidato in df.columns:
                col_periodo = candidato
                break
        if col_periodo is None:
            for col in df.columns:
                if "period" in str(col).lower():
                    col_periodo = col
                    break
        col_inst = None
        for candidato in ["Instituição", "Instituicao", "INSTITUICAO", "INSTITUIÇÃO"]:
            if candidato in df.columns:
                col_inst = candidato
                break
        if col_inst is None:
            for col in df.columns:
                if "institu" in str(col).lower():
                    col_inst = col
                    break
        return col_periodo, col_inst

    def parse_periodo(periodo_val):
        if periodo_val is None:
            return None, None
        texto = str(periodo_val).strip()
        if "/" in texto:
            partes = texto.split("/")
            if len(partes) >= 2 and partes[0].isdigit() and partes[1].isdigit():
                parte1 = int(partes[0])
                ano = int(partes[1])
                if 1 <= parte1 <= 4:
                    mes = {1: 3, 2: 6, 3: 9, 4: 12}.get(parte1)
                else:
                    mes = parte1
                return ano, mes
        if texto.isdigit():
            if len(texto) == 6:
                ano = int(texto[:4])
                mes = int(texto[4:])
                return ano, mes
            if len(texto) == 8:
                ano = int(texto[:4])
                mes = int(texto[4:6])
                return ano, mes
        return None, None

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

    def compute_ytd_irregular(df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        df[["ano", "mes"]] = extrair_ano_mes_periodo(df["Periodo"])
        df["valor"] = pd.to_numeric(df["valor"], errors="coerce")

        keys = ["Instituicao", "Label", "ano"]
        jun = (
            df[df["mes"] == 6][keys + ["valor"]]
            .rename(columns={"valor": "valor_jun"})
            .drop_duplicates(subset=keys)
        )
        df = df.merge(jun, on=keys, how="left")

        mask_set_dez = df["mes"].isin([9, 12])
        df["ytd"] = df["valor"]
        df.loc[mask_set_dez, "ytd"] = df.loc[mask_set_dez, "valor"] + df.loc[mask_set_dez, "valor_jun"]
        df.loc[mask_set_dez & df["valor_jun"].isna(), "ytd"] = np.nan
        return df.drop(columns=["valor_jun"])

    def anualizar_ytd_por_mes(df: pd.DataFrame, labels: list[str]) -> pd.DataFrame:
        """Anualiza YTD (ytd * 12/mes) para labels informados."""
        if df.empty or "mes" not in df.columns or "Label" not in df.columns:
            return df
        out = df.copy()
        mask_label = out["Label"].isin(labels)
        if not mask_label.any():
            return out
        meses = pd.to_numeric(out.loc[mask_label, "mes"], errors="coerce")
        fator = 12 / meses
        fator[(meses <= 0) | meses.isna()] = np.nan
        out.loc[mask_label, "ytd"] = pd.to_numeric(out.loc[mask_label, "ytd"], errors="coerce") * fator
        return out

    def compute_yoy(df: pd.DataFrame) -> pd.DataFrame:
        df = df.copy()
        df["ytd"] = pd.to_numeric(df["ytd"], errors="coerce")

        prev = df[["Instituicao", "Label", "mes", "ano", "ytd"]].copy()
        prev["ano"] = prev["ano"] + 1
        prev = prev.rename(columns={"ytd": "ytd_prev"})

        df = df.merge(prev, on=["Instituicao", "Label", "mes", "ano"], how="left")
        df["yoy"] = (df["ytd"] / df["ytd_prev"]) - 1
        df.loc[df["ytd_prev"].isna() | (df["ytd_prev"] == 0), "yoy"] = np.nan
        return df.drop(columns=["ytd_prev"])

    @st.cache_data(ttl=3600, show_spinner=False)
    def _build_dre_base(cache_token: str) -> tuple[pd.DataFrame, str, pd.DataFrame, pd.DataFrame]:
        """Pré-processa a base DRE uma vez por versão de cache para acelerar a aba."""
        _ = cache_token
        df_dre, dre_msg = load_dre_data()
        if df_dre is None or df_dre.empty:
            return pd.DataFrame(), dre_msg, pd.DataFrame(), pd.DataFrame()

        col_periodo, col_inst = detectar_colunas_basicas(df_dre)
        if col_periodo is None:
            return pd.DataFrame(), "Coluna de período não encontrada nos dados DRE.", pd.DataFrame(), pd.DataFrame()

        mapping_entries = load_dre_mapping()
        if not mapping_entries:
            return pd.DataFrame(), "Mapeamento DRE não encontrado ou vazio.", pd.DataFrame(), pd.DataFrame()

        colunas_necessarias = {col_periodo}
        if col_inst:
            colunas_necessarias.add(col_inst)

        fonte_para_coluna = {}
        for entry in mapping_entries:
            for fonte in entry.get("sources", []):
                if fonte in fonte_para_coluna:
                    continue
                col_encontrada = find_column(df_dre, fonte)
                if col_encontrada:
                    fonte_para_coluna[fonte] = col_encontrada
                    colunas_necessarias.add(col_encontrada)

        colunas_necessarias = [c for c in df_dre.columns if c in colunas_necessarias]
        df_base = df_dre[colunas_necessarias].copy() if colunas_necessarias else df_dre.copy()
        if col_inst is None:
            df_base["Instituicao"] = df_base.get("CodInst", "Instituição")
        else:
            df_base = df_base.rename(columns={col_inst: "Instituicao"})
        df_base = df_base.rename(columns={col_periodo: "Periodo"})

        df_base[["ano", "mes"]] = extrair_ano_mes_periodo(df_base["Periodo"])
        # Mantém um ano anterior para cálculo YoY (marcadores ▲/▼),
        # mas a exibição ao usuário continua a partir de Mar/25.
        ano_min_calculo = DRE_ANO_EXIBICAO_INICIAL - 1
        df_new = df_base[df_base["ano"].fillna(0) >= ano_min_calculo].copy()

        numericas = {col: coerce_numeric(df_new[col]) for col in set(fonte_para_coluna.values())}
        df_values = []
        for entry in mapping_entries:
            if entry.get("derived_metric"):
                continue
            fontes = normalize_sources(entry.get("sources", []))
            colunas = [fonte_para_coluna[f] for f in fontes if f in fonte_para_coluna]
            if not colunas:
                continue
            valores = pd.concat([numericas[col] for col in colunas], axis=1).sum(axis=1, min_count=1)
            df_entry = df_new[["Instituicao", "Periodo"]].copy()
            df_entry["Label"] = entry["label"]
            df_entry["valor"] = valores
            df_values.append(df_entry)

        if not df_values:
            return pd.DataFrame(), "Nenhuma linha DRE foi encontrada com o mapeamento atual.", df_base, pd.DataFrame()

        df_valores = pd.concat(df_values, ignore_index=True)
        df_ytd = compute_ytd_irregular(df_valores)
        df_ytd = anualizar_ytd_por_mes(df_ytd, ["Resultado de Intermediação Financeira Bruto"])
        df_ytd = compute_yoy(df_ytd)
        df_ytd["PeriodoExib"] = df_ytd["Periodo"].apply(periodo_para_exibicao)
        return df_ytd, dre_msg, df_base, df_valores

    def compute_line_values(df_base: pd.DataFrame, entry: dict) -> pd.DataFrame:
        if entry.get("derived_metric"):
            return pd.DataFrame()
        fontes = normalize_sources(entry.get("sources", []))
        colunas = []
        for fonte in fontes:
            col = find_column(df_base, fonte)
            if col:
                colunas.append(col)
        if not colunas:
            return pd.DataFrame()
        series_list = [coerce_numeric(df_base[col]) for col in colunas]
        valores = pd.concat(series_list, axis=1).sum(axis=1, min_count=1)
        df_out = df_base[["Instituicao", "Periodo"]].copy()
        df_out["Label"] = entry["label"]
        df_out["valor"] = valores
        return df_out

    def formatar_valor_br(valor, decimais=0):
        if pd.isna(valor) or valor is None:
            return "—"
        try:
            if decimais == 0:
                return f"{valor:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
            return f"{valor:,.{decimais}f}".replace(",", "X").replace(".", ",").replace("X", ".")
        except Exception:
            return "—"

    def formatar_percentual(valor, decimais=1):
        if pd.isna(valor) or valor is None:
            return "—"
        try:
            return f"{valor * 100:.{decimais}f}%".replace(".", ",")
        except Exception:
            return "—"

    def render_table_like_carteira_4966(
        df_linhas: pd.DataFrame,
        entradas: list,
        periodos: list,
        formato_por_label: dict,
        tooltip_por_label: dict,
        tooltip_celula: Optional[dict] = None,
    ):
        html_tabela = """
        <style>
        .carteira-table {
            width: max-content;
            max-width: 100%;
            margin: 10px auto 0 auto;
            border-collapse: collapse;
            font-size: 14px;
            table-layout: auto;
        }
        .carteira-table th, .carteira-table td {
            border: 1px solid #ddd;
            padding: 6px 10px;
            text-align: right;
            vertical-align: top;
        }
        .carteira-table th {
            background-color: #f5f5f5;
            font-weight: 600;
        }
        .carteira-table td:first-child {
            text-align: left;
            font-weight: 500;
            white-space: nowrap;
            width: 1%;
            padding-right: 8px;
        }
        .carteira-table thead tr:first-child th {
            background-color: #111111;
            color: white;
            text-align: center;
        }
        .carteira-table thead tr:nth-child(2) th {
            background-color: #6E6E6E;
            color: white;
        }
        .dre-info {
            font-size: 12px;
            color: #666;
            margin-left: 6px;
            cursor: help;
        }
        .dre-cell.has-tip {
            position: relative;
            cursor: help;
        }
        .dre-cell .tip-text {
            display: none;
            position: absolute;
            bottom: 100%;
            left: 50%;
            transform: translateX(-50%);
            background: #333;
            color: #fff;
            padding: 8px 10px;
            border-radius: 4px;
            font-size: 11px;
            white-space: normal;
            z-index: 9999;
            min-width: 220px;
            max-width: 360px;
            text-align: left;
            box-shadow: 0 2px 8px rgba(0,0,0,0.25);
            pointer-events: none;
            line-height: 1.5;
        }
        .dre-cell.has-tip:hover .tip-text {
            display: block;
        }
        .dre-subitem {
            font-size: 12px;
        }
        .dre-subitem td:first-child {
            padding-left: 18px;
        }
        .dre-negative {
            color: #7a1e2b;
            font-weight: 600;
        }
        .dre-delta-up {
            color: #28a745;
            margin-left: 4px;
            font-weight: 600;
        }
        .dre-delta-down {
            color: #dc3545;
            margin-left: 4px;
            font-weight: 600;
        }
        </style>
        <div style="width:100%;overflow-x:auto;"><table class="carteira-table">
        <thead>
        <tr>
        <th rowspan="2">Item</th>
        """

        for periodo in periodos:
            html_tabela += f'<th>{periodo}</th>'
        html_tabela += "</tr><tr>"
        for _ in periodos:
            html_tabela += "<th>YTD</th>"
        html_tabela += "</tr></thead><tbody>"

        for entry in entradas:
            label = entry["label"]
            label_exib = entry.get("label_exib", label)
            tooltip = tooltip_por_label.get(label, "")
            if tooltip:
                tip_html = _html_mod.escape(str(tooltip)).replace("\n", "<br>")
                info_html = f'<span class="dre-info">ⓘ</span><span class="tip-text tip-main">{tip_html}</span>'
            else:
                info_html = ""
            row_class = "dre-subitem" if entry.get("is_child") else ""
            label_cell_class = "dre-cell has-tip" if tooltip else "dre-cell"
            html_tabela += f"<tr class=\"{row_class}\"><td class=\"{label_cell_class}\">{label_exib} {info_html}</td>"
            linha = df_linhas[df_linhas["Label"] == label]
            for periodo in periodos:
                cell = linha[linha["PeriodoExib"] == periodo]
                if not cell.empty:
                    ytd_val = cell["ytd"].iloc[0]
                    yoy_val = pd.to_numeric(cell["yoy"].iloc[0], errors="coerce")
                else:
                    ytd_val = pd.NA
                    yoy_val = pd.NA
                formato = formato_por_label.get(label, "num")
                if formato == "pct":
                    ytd_fmt = formatar_percentual(ytd_val, decimais=2)
                    ytd_neg = False
                else:
                    ytd_fmt = formatar_valor_br(ytd_val)
                    ytd_neg = pd.notna(ytd_val) and ytd_val < 0
                ytd_span = f"<span class=\"dre-negative\">{ytd_fmt}</span>" if ytd_neg else ytd_fmt
                marcador = ""
                if pd.notna(yoy_val):
                    if yoy_val > 0:
                        marcador = '<span class="dre-delta-up">▲</span>'
                    elif yoy_val < 0:
                        marcador = '<span class="dre-delta-down">▼</span>'
                tip_celula = (tooltip_celula or {}).get((label, periodo), "") if tooltip_celula else ""
                if tip_celula:
                    tip_celula_html = _html_mod.escape(str(tip_celula)).replace("\n", "<br>")
                    html_tabela += f'<td class="dre-cell has-tip">{ytd_span}{marcador}<span class="tip-text">{tip_celula_html}</span></td>'
                else:
                    html_tabela += f"<td>{ytd_span}{marcador}</td>"
            html_tabela += "</tr>"

        html_tabela += "</tbody></table></div>"
        st.markdown(html_tabela, unsafe_allow_html=True)

    dre_cache_token = _cache_version_token("dre")
    df_ytd_base, dre_msg, df_base, df_valores = _build_dre_base(dre_cache_token)

    if df_ytd_base.empty:
        detalhe = f" ({dre_msg})" if dre_msg else ""
        st.warning(f"Dados DRE não disponíveis no cache. Atualize a base no menu 'Atualizar Base'.{detalhe}")
        with st.expander("Limites de recursos do Streamlit Community Cloud"):
            st.markdown(
                """
                Os limites atuais (fev/2024) são aproximadamente:
                - CPU: 0,078 cores mínimo, 2 cores máximo
                - Memória: 690MB mínimo, 2,7GB máximo
                - Armazenamento: sem mínimo, 50GB máximo

                Sintomas comuns de limite excedido:
                - App lento (throttling)
                - Mensagem "🤯 This app has gone over its resource limits."
                - Mensagem "😦 Oh no."

                Apps educacionais, open-source ou de impacto social podem solicitar aumento de recursos.
                """
            )
    else:
        mapping_entries = load_dre_mapping()
        instit_col = "Instituicao"
        _dict_aliases_dre = st.session_state.get('dict_aliases', {})

        def _alias_instituicao_dre(nome):
            if pd.isna(nome):
                return nome
            nome_str = str(nome).strip()
            if not _dict_aliases_dre:
                return nome_str
            nome_norm = normalizar_nome_instituicao(nome_str)
            return _dict_aliases_dre.get(nome_str, _dict_aliases_dre.get(nome_norm, nome_str))

        def _chave_instituicao_dre(nome):
            if pd.isna(nome):
                return ""
            txt = normalizar_nome_instituicao(str(nome).strip()).upper().strip()
            for sufixo in [" - PRUDENCIAL", " PRUDENCIAL", " S.A.", " SA", " S A"]:
                if txt.endswith(sufixo):
                    txt = txt[: -len(sufixo)].strip()
            return " ".join(txt.split())

        df_base = df_base.copy()
        df_ytd_base = df_ytd_base.copy()
        df_base[instit_col] = df_base[instit_col].astype(str).str.strip()
        df_ytd_base[instit_col] = df_ytd_base[instit_col].astype(str).str.strip()
        df_base["InstituicaoRaw"] = df_base[instit_col]
        df_ytd_base["InstituicaoRaw"] = df_ytd_base[instit_col]
        df_base["InstituicaoExib"] = df_base[instit_col].apply(_alias_instituicao_dre)
        df_ytd_base["InstituicaoExib"] = df_ytd_base[instit_col].apply(_alias_instituicao_dre)
        df_base["InstituicaoKey"] = df_base[instit_col].apply(_chave_instituicao_dre)
        df_ytd_base["InstituicaoKey"] = df_ytd_base[instit_col].apply(_chave_instituicao_dre)

        # Combinar instituições do DRE (Rel. 4) com as do principal (Rel. 1)
        # para que IFs presentes no dados principal (ex.: DOCK IP) apareçam no dropdown
        # mesmo quando não possuem dados no Relatório 4.
        _instituicoes_dre_raw = set(df_base["InstituicaoRaw"].dropna().unique().tolist())
        _instituicoes_principal = set()
        _manager_dre_inst = get_cache_manager()
        _principal_result = _manager_dre_inst.carregar("principal") if _manager_dre_inst else None
        _df_principal_inst = _principal_result.dados if (_principal_result and _principal_result.sucesso) else None
        if _df_principal_inst is not None and not _df_principal_inst.empty:
            for _col_inst in ["Instituição", "Instituicao", "Instituição Financeira", "IF"]:
                if _col_inst in _df_principal_inst.columns:
                    _instituicoes_principal.update(
                        _df_principal_inst[_col_inst].dropna().astype(str).str.strip().tolist()
                    )
        _instituicoes_combinadas = {
            str(_inst).strip() for _inst in (_instituicoes_dre_raw | _instituicoes_principal) if str(_inst).strip()
        }
        instituicoes_raw = ordenar_bancos_com_alias(
            list(_instituicoes_combinadas), _dict_aliases_dre
        )
        alias_counts = pd.Series(
            [_alias_instituicao_dre(inst_raw) for inst_raw in instituicoes_raw], dtype="object"
        ).value_counts()

        def _formatar_opcao_instituicao_dre(inst_raw: str) -> str:
            alias = _alias_instituicao_dre(inst_raw)
            if alias != inst_raw and alias_counts.get(alias, 0) > 1:
                return f"{alias} ({inst_raw})"
            return alias

        anos_disponiveis = sorted(
            [
                ano for ano in df_base["ano"].dropna().unique().astype(int).tolist()
                if ano >= DRE_ANO_EXIBICAO_INICIAL
            ]
        )

        if not instituicoes_raw or not anos_disponiveis:
            st.warning("Dados DRE sem instituições ou períodos válidos.")
            st.stop()

        instituicoes_label = [_formatar_opcao_instituicao_dre(inst_raw) for inst_raw in instituicoes_raw]
        _default_dre = _encontrar_bancos_default(instituicoes_label, [("itau", "itaú")])
        _idx_dre = instituicoes_label.index(_default_dre[0]) if _default_dre else 0

        col_inst, col_ano, col_base = st.columns([1, 1, 1])
        with col_inst:
            instituicao_selecionada_raw = st.selectbox(
                "Instituição",
                instituicoes_raw,
                format_func=_formatar_opcao_instituicao_dre,
                index=_idx_dre,
                key="dre_instituicao"
            )
        with col_ano:
            ano_selecionado = st.selectbox(
                "Ano",
                anos_disponiveis[::-1],
                index=0,
                key="dre_ano"
            )
        with col_base:
            base_comparacao = st.selectbox(
                "Base lucro",
                ["Lucro Líquido Acumulado", "Lucro Líquido Trimestral"],
                index=0,
                key="dre_base_comparacao_lucro",
            )

        instituicao_selecionada = _formatar_opcao_instituicao_dre(instituicao_selecionada_raw)
        instituicao_alias_selecionada = _alias_instituicao_dre(instituicao_selecionada_raw)

        # Exibir ratios no final da tabela (sem quebrar a ordem dos demais itens)
        _labels_ratio_dre = {
            "Desp PDD / Resultado Intermediação Fin. Bruto",
            "Desp Captação / Captação",
        }
        mapping_entries_ordenado = [e for e in mapping_entries if e.get("label") not in _labels_ratio_dre] + [
            e for e in mapping_entries if e.get("label") in _labels_ratio_dre
        ]
        for _entry in mapping_entries_ordenado:
            if _entry.get("label") in _labels_ratio_dre:
                _entry["is_ratio_footer"] = True

        formato_por_label = {entry["label"]: entry.get("format", "num") for entry in mapping_entries_ordenado}
        dre_cosif_map = load_dre_cosif_mapping()
        cosif_desc_pdf_map = load_cosif_pdf_description_map()
        tooltip_por_label = {}
        entradas_com_label = []
        for entry in mapping_entries_ordenado:
            fonte_original = entry.get("original_label")
            fontes = [fonte_original] if fonte_original else entry.get("sources", [])
            fontes_fmt = ", ".join([f for f in fontes if f])
            tooltip_parts = []
            if entry.get("concept"):
                tooltip_parts.append(entry["concept"])
            if entry.get("derived_metric"):
                formula = DERIVED_METRICS_FORMULAS.get(entry["label"])
                if formula:
                    tooltip_parts.append(f"Fórmula: {formula}")
            if fontes_fmt:
                tooltip_parts.append(f"Denominação IFData: {fontes_fmt}")
                tooltip_parts.append(f"Fontes: {fontes_fmt}")
            if entry.get("ytd_note"):
                tooltip_parts.append("Nota YTD: no BC o DRE é semestral acumulado; aqui exibimos acumulado do ano (YTD).")

            cosif_info = dre_cosif_map.get(entry["label"])
            if cosif_info:
                if cosif_info.get("ifdata_label"):
                    tooltip_parts.append(f"IFData (reconciliação): {cosif_info['ifdata_label']}")

                depara = cosif_info.get("depara") or []
                if depara:
                    tooltip_parts.append("De-para COSIF (conta → descrição):")
                    for item_depara in depara:
                        conta = str(item_depara.get("account") or "").strip()
                        desc = str(item_depara.get("description") or "").strip()
                        desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                        desc_final = desc_pdf or desc
                        if conta and desc_final:
                            tooltip_parts.append(f"[{conta}] {desc_final}")
                        elif conta:
                            tooltip_parts.append(f"[{conta}]")
                elif cosif_info.get("contas"):
                    contas_txt = " + ".join([f"[{c}]" for c in cosif_info["contas"]])
                    tooltip_parts.append(f"Contas COSIF (IFData): {contas_txt}")

                if cosif_info.get("formula"):
                    tooltip_parts.append(cosif_info["formula"])
                if cosif_info.get("status"):
                    tooltip_parts.append(f"Status do mapeamento: {cosif_info['status']}")

            tooltip_por_label[entry["label"]] = "\n".join(tooltip_parts)

            label_exib = entry["label"]
            if (
                entry.get("label") == "Lucro Líquido Período Acumulado"
                and base_comparacao == "Lucro Líquido Trimestral"
            ):
                label_exib = "Lucro Líquido Trimestral"
                tooltip_por_label[entry["label"]] = (
                    (tooltip_por_label.get(entry["label"], "") + "\n").strip()
                    + "Exibição trimestral (Rel. 4): Lucro Líquido (aa) = (x) + (y) + (z)."
                ).strip()
            entrada_copy = entry.copy()
            entrada_copy["label_exib"] = label_exib
            entradas_com_label.append(entrada_copy)

        _ano_sel = int(ano_selecionado)
        _inst_key_sel = _chave_instituicao_dre(instituicao_selecionada_raw)
        _filtro_ano_ytd = df_ytd_base["ano"] == _ano_sel
        df_filtrado = df_ytd_base[
            _filtro_ano_ytd & (df_ytd_base["InstituicaoRaw"] == instituicao_selecionada_raw)
        ].copy()
        if df_filtrado.empty and instituicao_alias_selecionada:
            df_filtrado = df_ytd_base[
                _filtro_ano_ytd & (df_ytd_base["InstituicaoExib"] == instituicao_alias_selecionada)
            ].copy()
        if df_filtrado.empty and _inst_key_sel:
            df_filtrado = df_ytd_base[
                _filtro_ano_ytd & (df_ytd_base["InstituicaoKey"] == _inst_key_sel)
            ].copy()
        df_filtrado_base = df_filtrado.copy()
        lucro_label_dre = "Lucro Líquido Período Acumulado"
        usar_lucro_trimestral = base_comparacao == "Lucro Líquido Trimestral"

        diag_info = {}
        if st.session_state.get("modo_diagnostico"):
            diag_info["df_base_mb"] = _df_mem_mb(df_base)
            diag_info["df_valores_mb"] = _df_mem_mb(df_valores)
            diag_info["df_ytd_mb"] = _df_mem_mb(df_ytd_base)

        _perf_start("dre_derived_load")
        df_derived_slice = carregar_metricas_derivadas_slice(
            instituicoes=[instituicao_selecionada_raw, instituicao_alias_selecionada],
            metricas=DERIVED_METRICS,
        )
        df_principal_capt, _ = load_principal_captacoes_data()
        tempo_derived = _perf_end("dre_derived_load")

        tooltip_celula = {}

        if not df_derived_slice.empty:
            df_derived_slice = df_derived_slice.rename(
                columns={"Métrica": "Label", "Valor": "valor", "Instituição": "Instituicao", "Período": "Periodo"}
            )
            df_derived_slice["Instituicao"] = df_derived_slice["Instituicao"].astype(str).str.strip()
            df_derived_slice["InstituicaoRaw"] = df_derived_slice["Instituicao"]
            df_derived_slice["InstituicaoExib"] = df_derived_slice["Instituicao"].apply(_alias_instituicao_dre)
            df_derived_slice["InstituicaoKey"] = df_derived_slice["Instituicao"].apply(_chave_instituicao_dre)
            df_derived_slice["Periodo"] = df_derived_slice["Periodo"].astype(str)
            # Métricas derivadas já são gravadas no cache em base anualizada/YTD.
            # Reaplicar a regra semestral (somar jun em set/dez) aqui duplica
            # o acumulado e distorce o número exibido na DRE.
            df_derived_slice[["ano", "mes"]] = extrair_ano_mes_periodo(df_derived_slice["Periodo"])
            df_derived_slice["ytd"] = pd.to_numeric(df_derived_slice["valor"], errors="coerce")
            df_derived_slice = compute_yoy(df_derived_slice)
            df_derived_slice["PeriodoExib"] = df_derived_slice["Periodo"].apply(periodo_para_exibicao)

            _colunas_calculo = [
                "Resultado com Perda Esperada (f)",
                "Rendas de Operações de Crédito (c)",
                "Rendas de Arrendamento Financeiro (d)",
                "Rendas de Outras Operações com Características de Concessão de Crédito (e)",
                "Rendas de Aplicações Interfinanceiras de Liquidez (a)",
                "Rendas de Títulos e Valores Mobiliários (b)",
                "Despesas de Captações (g)",
            ]
            _df_calc_base = df_base[
                (df_base["InstituicaoRaw"] == instituicao_selecionada_raw)
                & (df_base["ano"] == int(ano_selecionado))
            ].copy()
            if not _df_calc_base.empty:
                _df_calc_base["Periodo"] = _df_calc_base["Periodo"].astype(str)
                _df_calc_base["PeriodoExib"] = _df_calc_base["Periodo"].apply(periodo_para_exibicao)
                _cols_existentes = [c for c in _colunas_calculo if c in _df_calc_base.columns]
                for _col in _cols_existentes:
                    _df_calc_base[_col] = pd.to_numeric(_df_calc_base[_col], errors="coerce")

                def _fmt_mm_tip(_v):
                    if pd.isna(_v):
                        return "—"
                    return formatar_valor_br(_v)

                for _, _r in _df_calc_base.iterrows():
                    _periodo_exib = _r.get("PeriodoExib")
                    if not _periodo_exib:
                        continue
                    _mes_periodo = _r.get("mes", pd.NA)
                    _mes_periodo = int(_mes_periodo) if pd.notna(_mes_periodo) and _mes_periodo else None
                    _fator_anual = (12 / _mes_periodo) if _mes_periodo else None

                    _desp_pdd = pd.to_numeric(_r.get("Resultado com Perda Esperada (f)"), errors="coerce")
                    _rec_cred = pd.to_numeric(_r.get("Rendas de Operações de Crédito (c)"), errors="coerce")
                    _rec_arr = pd.to_numeric(_r.get("Rendas de Arrendamento Financeiro (d)"), errors="coerce")
                    _rec_out = pd.to_numeric(_r.get("Rendas de Outras Operações com Características de Concessão de Crédito (e)"), errors="coerce")
                    _rec_liq = pd.to_numeric(_r.get("Rendas de Aplicações Interfinanceiras de Liquidez (a)"), errors="coerce")
                    _rec_tvm = pd.to_numeric(_r.get("Rendas de Títulos e Valores Mobiliários (b)"), errors="coerce")
                    _desp_capt_periodo = pd.to_numeric(_r.get("Despesas de Captações (g)"), errors="coerce")
                    _desp_capt = _desp_capt_periodo
                    if _mes_periodo in (9, 12):
                        _jun_mask = _df_calc_base["mes"] == 6
                        _jun_series = pd.to_numeric(
                            _df_calc_base.loc[_jun_mask, "Despesas de Captações (g)"],
                            errors="coerce",
                        )
                        _desp_capt_jun = _jun_series.iloc[-1] if not _jun_series.empty else pd.NA
                        if pd.notna(_desp_capt_jun) and pd.notna(_desp_capt_periodo):
                            _desp_capt = _desp_capt_jun + _desp_capt_periodo

                    _nim = _rec_cred + _rec_arr + _rec_out if pd.notna(_rec_cred) and pd.notna(_rec_arr) and pd.notna(_rec_out) else pd.NA
                    _interm = _rec_liq + _rec_tvm + _rec_cred + _rec_arr + _rec_out if all(pd.notna(v) for v in [_rec_liq, _rec_tvm, _rec_cred, _rec_arr, _rec_out]) else pd.NA
                    _desp_capt_anual = _desp_capt * _fator_anual if pd.notna(_desp_capt) and _fator_anual else pd.NA

                    _cap = pd.NA
                    _per = str(_r.get("Periodo") or "").strip()
                    if _per and not df_principal_capt.empty:
                        _m_cap_raw = df_principal_capt[
                            (df_principal_capt["Instituicao"] == instituicao_selecionada_raw)
                            & (df_principal_capt["Periodo"] == _per)
                        ]
                        _m_cap = _m_cap_raw
                        if _m_cap.empty and instituicao_alias_selecionada:
                            _m_cap = df_principal_capt[
                                (df_principal_capt["Instituicao"] == instituicao_alias_selecionada)
                                & (df_principal_capt["Periodo"] == _per)
                            ]
                        if _m_cap.empty and _inst_key_sel:
                            _chaves_cap = df_principal_capt["Instituicao"].astype(str).apply(_chave_instituicao_dre)
                            _m_cap = df_principal_capt[
                                (_chaves_cap == _inst_key_sel)
                                & (df_principal_capt["Periodo"] == _per)
                            ]
                        if not _m_cap.empty:
                            _cap = _m_cap["Captacoes"].iloc[0]

                    _ratio_pdd_interm = (_desp_pdd / _interm) if pd.notna(_desp_pdd) and pd.notna(_interm) and _interm != 0 else pd.NA
                    _ratio_capt = (_desp_capt_anual / _cap) if pd.notna(_desp_capt_anual) and pd.notna(_cap) and _cap != 0 else pd.NA

                    tooltip_celula[("Desp PDD / Resultado Intermediação Fin. Bruto", _periodo_exib)] = (
                        f"Memória de cálculo\n"
                        f"Desp. PDD: {_fmt_mm_tip(_desp_pdd)}\n"
                        f"Resultado Interm. Fin. Bruto = Rec. AIL ({_fmt_mm_tip(_rec_liq)}) + Rec. TVM ({_fmt_mm_tip(_rec_tvm)}) + Rec. Crédito ({_fmt_mm_tip(_rec_cred)}) + Rec. Arrendamento ({_fmt_mm_tip(_rec_arr)}) + Rec. Outras Op. Crédito ({_fmt_mm_tip(_rec_out)}) = {_fmt_mm_tip(_interm)}\n"
                        f"Desp PDD / Resultado Interm. Fin. Bruto = {_fmt_mm_tip(_desp_pdd)} ÷ {_fmt_mm_tip(_interm)} = {formatar_percentual(_ratio_pdd_interm, decimais=2)}"
                    )
                    _fator_txt = f"12/{_mes_periodo}" if _mes_periodo else "12/mes"
                    _desp_capt_memoria = _fmt_mm_tip(_desp_capt)
                    if _mes_periodo in (9, 12):
                        _desp_capt_memoria = f"{_fmt_mm_tip(_desp_capt_jun)} + {_fmt_mm_tip(_desp_capt_periodo)} = {_fmt_mm_tip(_desp_capt)}"
                    tooltip_celula[("Desp Captação / Captação", _periodo_exib)] = (
                        f"Memória de cálculo\n"
                        f"Desp. Captação (YTD): {_desp_capt_memoria}\n"
                        f"Desp. Captação anualizada = {_fmt_mm_tip(_desp_capt)} × ({_fator_txt}) = {_fmt_mm_tip(_desp_capt_anual)}\n"
                        f"Captações: {_fmt_mm_tip(_cap)}\n"
                        f"Desp Captação / Captação = {_fmt_mm_tip(_desp_capt_anual)} ÷ {_fmt_mm_tip(_cap)} = {formatar_percentual(_ratio_capt, decimais=2)}"
                    )
            _filtro_ano = df_derived_slice["ano"] == int(ano_selecionado)
            df_derived_filtrado_raw = df_derived_slice[
                _filtro_ano & (df_derived_slice["InstituicaoRaw"] == instituicao_selecionada_raw)
            ].copy()
            if not df_derived_filtrado_raw.empty:
                df_derived_filtrado = df_derived_filtrado_raw
            else:
                df_derived_filtrado = df_derived_slice[
                    _filtro_ano & (df_derived_slice["InstituicaoExib"] == instituicao_alias_selecionada)
                ].copy()
                if df_derived_filtrado.empty and _inst_key_sel:
                    df_derived_filtrado = df_derived_slice[
                        _filtro_ano & (df_derived_slice["InstituicaoKey"] == _inst_key_sel)
                    ].copy()
            df_derived_filtrado = (
                df_derived_filtrado
                .sort_values(["Label", "ano", "mes", "Periodo"], na_position="last")
                .drop_duplicates(subset=["Label", "Periodo"], keep="last")
            )
            df_filtrado = pd.concat([df_filtrado, df_derived_filtrado], ignore_index=True)

        if st.session_state.get("modo_diagnostico"):
            diag_info["derived_slice_mb"] = _df_mem_mb(df_derived_slice)
            diag_info["derived_slice_rows"] = len(df_derived_slice)
            diag_info["derived_load_s"] = round(tempo_derived, 3)

        if usar_lucro_trimestral:
            df_filtrado = _aplicar_lucro_trimestral_dre(df_filtrado, label_lucro=lucro_label_dre)

        # Os períodos exibidos/baixados devem refletir apenas publicações da DRE-base,
        # sem ser "forçados" por métricas derivadas que possam existir no trimestre.
        meses_com_publicacao = (
            df_filtrado_base.loc[df_filtrado_base["ytd"].notna(), "mes"]
            .dropna()
            .astype(int)
            .unique()
            .tolist()
        )
        if int(ano_selecionado) == DRE_ANO_EXIBICAO_INICIAL:
            meses_com_publicacao = [m for m in meses_com_publicacao if m >= DRE_MES_EXIBICAO_INICIAL]
        meses_ordenados = sorted([m for m in meses_com_publicacao if m in [3, 6, 9, 12]], reverse=True)
        periodos_disponiveis = [periodo_para_exibicao(f"{int(mes/3)}/{ano_selecionado}") for mes in meses_ordenados]
        if not periodos_disponiveis:
            st.warning("Não há períodos publicados para os filtros selecionados.")
            st.stop()

        render_table_like_carteira_4966(
            df_filtrado,
            entradas_com_label,
            periodos_disponiveis,
            formato_por_label,
            tooltip_por_label,
            tooltip_celula,
        )

        if st.session_state.get("modo_diagnostico"):
            with st.expander("diagnóstico DRE"):
                st.caption(f"Memória df_base: {diag_info.get('df_base_mb', 0):.2f} MB")
                st.caption(f"Memória df_valores: {diag_info.get('df_valores_mb', 0):.2f} MB")
                st.caption(f"Memória df_ytd: {diag_info.get('df_ytd_mb', 0):.2f} MB")
                st.caption(f"Memória recorte derivado: {diag_info.get('derived_slice_mb', 0):.2f} MB")
                st.caption(f"Linhas recorte derivado: {diag_info.get('derived_slice_rows', 0)}")
                st.caption(f"Tempo recorte derivado: {diag_info.get('derived_load_s', 0):.3f}s")

        st.markdown("#### Exportar DRE (layout da tabela)")

        DRE_GLOSSARIO_EXPORT_ORDER = [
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
            "Desp PDD / Resultado Intermediação Fin. Bruto",
            "Desp Captação / Captação",
        ]

        DRE_GLOSSARIO_LABEL_ALIAS = {
            "Lucro Líquido Período Acumulado": "Lucro Líquido Período",
        }

        def _montar_glossario_export_rows():
            rows = []
            mapa_entries = {e.get("label"): e for e in mapping_entries_ordenado if e.get("label")}

            all_accounts = []
            for label_export in DRE_GLOSSARIO_EXPORT_ORDER:
                label_lookup = DRE_GLOSSARIO_LABEL_ALIAS.get(label_export, label_export)
                cosif_info = dre_cosif_map.get(label_lookup, {})
                for item_depara in (cosif_info.get("depara") or []):
                    conta = str(item_depara.get("account") or "").strip()
                    if conta:
                        all_accounts.append(conta)

            cosif_metadata_map = load_cosif_metadata_batch_cached(tuple(sorted(set(all_accounts))))

            for ordem, label_export in enumerate(DRE_GLOSSARIO_EXPORT_ORDER, start=1):
                label_lookup = DRE_GLOSSARIO_LABEL_ALIAS.get(label_export, label_export)
                entry = mapa_entries.get(label_lookup, {})
                cosif_info = dre_cosif_map.get(label_lookup, {})
                depara = cosif_info.get("depara") or []

                contas = []
                descricoes = []
                for item_depara in depara:
                    conta = str(item_depara.get("account") or "").strip()
                    desc = str(item_depara.get("description") or "").strip()
                    desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                    desc_final = desc_pdf or desc
                    if conta:
                        contas.append(f"[{conta}]")
                    if desc_final:
                        descricoes.append(desc_final)

                ifdata_ref = str(cosif_info.get("ifdata_label") or "").strip()
                if not ifdata_ref:
                    ifdata_ref = str(entry.get("original_label") or "").strip()

                nivel = "Principal"
                if entry.get("is_child"):
                    nivel = "Filho"
                elif entry.get("is_ratio_footer"):
                    nivel = "Rodapé (ratio)"

                status_mapeamento = str(cosif_info.get("status") or "").strip() or ("mapeado" if depara else "não mapeado")

                # linha mãe
                rows.append({
                    "Ordem": ordem,
                    "Nível": nivel,
                    "Linha DRE": label_export,
                    "Referência IFData": ifdata_ref or "N/D",
                    "Contas COSIF": " | ".join(contas) if contas else "N/D",
                    "Descrição COSIF": " | ".join(descricoes) if descricoes else "N/D",
                    "Fórmula COSIF": str(cosif_info.get("formula") or "").strip() or "N/D",
                    "Título": "",
                    "Função": "",
                    "Base normativa": "",
                    "Status Mapeamento": status_mapeamento,
                })

                # sublinhas filhas (uma por conta)
                for item_depara in depara:
                    conta = str(item_depara.get("account") or "").strip()
                    if not conta:
                        continue
                    desc = str(item_depara.get("description") or "").strip()
                    desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                    desc_final = desc_pdf or desc
                    meta = cosif_metadata_map.get(normalize_cosif_code_digits(conta), {}) if cosif_metadata_map else {}

                    conta_cosif_formatada = ""
                    try:
                        conta_cosif_formatada = ifdata_to_cosif_code(conta)
                    except Exception:
                        conta_cosif_formatada = ""

                    rows.append({
                        "Ordem": ordem,
                        "Nível": "Filho COSIF",
                        "Linha DRE": f"↳ [{conta}]",
                        "Referência IFData": ifdata_ref or "N/D",
                        "Contas COSIF": f"[{conta}]" + (f" ({conta_cosif_formatada})" if conta_cosif_formatada else ""),
                        "Descrição COSIF": desc_final or "N/D",
                        "Fórmula COSIF": "N/D",
                        "Título": str(meta.get("titulo") or "").strip() or (desc_final or "N/D"),
                        "Função": str(meta.get("funcao") or "").strip() or "N/D",
                        "Base normativa": str(meta.get("base_normativa") or "").strip(),
                        "Status Mapeamento": "metadata_ok" if str(meta.get("source_status") or "") == "ok" else "metadata_pendente",
                    })

            return rows

        buffer_excel = BytesIO()
        with pd.ExcelWriter(buffer_excel, engine="xlsxwriter") as writer:
            workbook = writer.book
            worksheet = workbook.add_worksheet("DRE")
            writer.sheets["DRE"] = worksheet

            fmt_head_dark = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#111111", "align": "center", "valign": "vcenter", "border": 1})
            fmt_head_mid = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#6E6E6E", "align": "center", "valign": "vcenter", "border": 1})
            fmt_item = workbook.add_format({"align": "left", "valign": "vcenter", "border": 1})
            fmt_item_child = workbook.add_format({"align": "left", "valign": "vcenter", "border": 1, "indent": 1})
            fmt_num = workbook.add_format({"align": "right", "valign": "vcenter", "border": 1, "num_format": "#,##0"})
            fmt_pct = workbook.add_format({"align": "right", "valign": "vcenter", "border": 1, "num_format": "0.00%"})

            worksheet.merge_range(0, 0, 1, 0, "Item", fmt_head_dark)
            for idx, periodo in enumerate(periodos_disponiveis):
                col_idx = 1 + idx
                worksheet.write(0, col_idx, periodo, fmt_head_dark)
                worksheet.write(1, col_idx, "YTD", fmt_head_mid)

            row_idx = 2
            for entry in entradas_com_label:
                label = entry["label"]
                worksheet.write(row_idx, 0, entry.get("label_exib", label), fmt_item_child if entry.get("is_child") else fmt_item)
                for idx, periodo in enumerate(periodos_disponiveis):
                    cell = df_filtrado[
                        (df_filtrado["Label"] == label)
                        & (df_filtrado["PeriodoExib"] == periodo)
                    ]
                    valor = pd.NA
                    yoy_val = pd.NA
                    if not cell.empty:
                        valor = cell["ytd"].iloc[0]
                        yoy_val = pd.to_numeric(cell["yoy"].iloc[0], errors="coerce")

                    if pd.isna(valor):
                        worksheet.write_blank(row_idx, 1 + idx, None, fmt_num)
                        continue

                    formato = formato_por_label.get(label, "num")
                    base_fmt = fmt_pct if formato == "pct" else fmt_num
                    if pd.notna(yoy_val):
                        marcador = "▲" if yoy_val > 0 else "▼" if yoy_val < 0 else ""
                        valor_exib = formatar_percentual(valor, decimais=2) if formato == "pct" else formatar_valor_br(valor)
                        worksheet.write(row_idx, 1 + idx, f"{valor_exib} {marcador}".strip(), base_fmt)
                    else:
                        worksheet.write_number(row_idx, 1 + idx, float(valor), base_fmt)
                row_idx += 1

            worksheet.set_column(0, 0, 52)
            worksheet.set_column(1, len(periodos_disponiveis), 16)
            worksheet.freeze_panes(2, 1)

            # Aba obrigatória de glossário exportável (de-para DRE -> COSIF)
            ws_gloss = workbook.add_worksheet("Glossário COSIF")
            writer.sheets["Glossário COSIF"] = ws_gloss
            gloss_headers = [
                "Ordem",
                "Nível",
                "Linha DRE",
                "Referência IFData",
                "Contas COSIF",
                "Descrição COSIF",
                "Fórmula COSIF",
                "Título",
                "Função",
                "Base normativa",
                "Status Mapeamento",
            ]
            for col_idx, head in enumerate(gloss_headers):
                ws_gloss.write(0, col_idx, head, fmt_head_dark)

            gloss_rows = _montar_glossario_export_rows()
            for row_idx_gl, row_data in enumerate(gloss_rows, start=1):
                ws_gloss.write_number(row_idx_gl, 0, int(row_data["Ordem"]))
                ws_gloss.write(row_idx_gl, 1, row_data["Nível"])
                ws_gloss.write(row_idx_gl, 2, row_data["Linha DRE"])
                ws_gloss.write(row_idx_gl, 3, row_data["Referência IFData"])
                ws_gloss.write(row_idx_gl, 4, row_data["Contas COSIF"])
                ws_gloss.write(row_idx_gl, 5, row_data["Descrição COSIF"])
                ws_gloss.write(row_idx_gl, 6, row_data["Fórmula COSIF"])
                ws_gloss.write(row_idx_gl, 7, row_data["Título"])
                ws_gloss.write(row_idx_gl, 8, row_data["Função"])
                ws_gloss.write(row_idx_gl, 9, row_data["Base normativa"])
                ws_gloss.write(row_idx_gl, 10, row_data["Status Mapeamento"])

            ws_gloss.set_column(0, 0, 8)
            ws_gloss.set_column(1, 1, 18)
            ws_gloss.set_column(2, 2, 50)
            ws_gloss.set_column(3, 3, 50)
            ws_gloss.set_column(4, 4, 45)
            ws_gloss.set_column(5, 5, 90)
            ws_gloss.set_column(6, 6, 55)
            ws_gloss.set_column(7, 7, 45)
            ws_gloss.set_column(8, 8, 80)
            ws_gloss.set_column(9, 9, 22)
            ws_gloss.set_column(10, 10, 22)
            ws_gloss.freeze_panes(1, 0)
            ws_gloss.autofilter(0, 0, max(1, len(gloss_rows)), len(gloss_headers) - 1)

        buffer_excel.seek(0)

        st.download_button(
            label="Download Excel",
            data=buffer_excel,
            file_name=f"DRE_{instituicao_selecionada.replace(' ', '_')}_{ano_selecionado}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            key="dre_download_excel"
        )

        with st.expander("Mini-glossário", expanded=False):
            st.markdown(
                f"""
                <div style="font-size: 12px; color: #666; margin-top: 6px;">
                    <strong>Base BC (Rel. 4):</strong> o Banco Central divulga o DRE de forma semestral acumulada; nesta aba exibimos o acumulado no ano (YTD) por período.<br>
                    <strong>Memória de cálculo por conceito:</strong> passe o cursor no ícone ⓘ de cada linha para ver conceito, fórmula e fontes usadas.<br>
                    <strong>Cobertura COSIF atual:</strong> {len(dre_cosif_map)} linha(s) com mapeamento explícito no arquivo versionado.<br>
                    <strong>Etapa 0 (mapeamento COSIF):</strong> o tooltip ⓘ exibe o de-para IFData ↔ COSIF (conta e descrição) para as linhas já reconciliadas no arquivo <code>data/dre_cosif_mapping.json</code>, com enriquecimento de descrições pela base oficial <code>completo_contas.pdf</code> quando disponível em cache.<br>
                    <strong>Marcadores ▲/▼:</strong> indicam crescimento ou queda em relação ao mesmo período acumulado do ano imediatamente anterior.<br>
                    <strong>Set/Dez:</strong> quando necessário, o acumulado considera a composição semestral publicada pelo BC para manter comparabilidade anual.<br>
                </div>
                """,
                unsafe_allow_html=True,
            )

elif menu == "DRE Individual" or (menu == "DRE (Ind. e Congl.)" and dre_consolidada_tipo == "DRE Individual"):
    st.markdown("### Demonstração de Resultado (DRE Individual)")
    st.caption("Visão por instituições individuais do IFData, com seleção direta por instituição e análise de soma das partes.")

    DRE_ANO_EXIBICAO_INICIAL = 2025
    DRE_MES_EXIBICAO_INICIAL = 3

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_dre_individual_data():
        manager = get_cache_manager()
        resultado = manager.carregar("dre_individual")
        if resultado.sucesso and resultado.dados is not None:
            return resultado.dados, None
        return None, resultado.mensagem

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_principal_individual_data():
        manager = get_cache_manager()
        resultado = manager.carregar("principal_individual")
        if resultado.sucesso and resultado.dados is not None:
            return resultado.dados, None
        return pd.DataFrame(), resultado.mensagem

    def normalize_sources(value):
        if value is None:
            return []
        if isinstance(value, list):
            return [v for v in value if isinstance(v, str) and v.strip()]
        if isinstance(value, str):
            parts = [p.strip() for p in value.replace("|", ";").split(";")]
            return [p for p in parts if p]
        return []

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_dre_cosif_mapping():
        caminho = Path("data/dre_cosif_mapping.json")
        if not caminho.exists():
            return {}
        try:
            payload = json.loads(caminho.read_text(encoding="utf-8"))
        except Exception:
            return {}

        mappings = payload.get("mappings", []) if isinstance(payload, dict) else []
        mapa = {}
        for item in mappings:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()
            if not label:
                continue
            contas = [
                str(c).strip() for c in item.get("cosif_accounts", [])
                if str(c).strip()
            ]
            depara = []
            for linha in item.get("cosif_depara", []) if isinstance(item.get("cosif_depara", []), list) else []:
                if not isinstance(linha, dict):
                    continue
                conta = str(linha.get("account") or "").strip()
                desc = str(linha.get("description") or "").strip()
                if not conta:
                    continue
                depara.append({"account": conta, "description": desc})
            if not depara and contas:
                depara = [{"account": c, "description": ""} for c in contas]
            mapa[label] = {
                "ifdata_label": str(item.get("ifdata_label") or "").strip(),
                "contas": contas,
                "depara": depara,
                "formula": str(item.get("cosif_formula") or "").strip(),
                "status": str(item.get("status") or "").strip(),
                "source": str(item.get("source") or "").strip(),
            }
        return mapa

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_cosif_pdf_description_map():
        try:
            return get_cosif_description_map_cached()
        except Exception:
            return {}

    @st.cache_data(ttl=86400, show_spinner=False)
    def load_cosif_metadata_batch_cached(accounts_tuple):
        try:
            return get_cosif_metadata_for_accounts(list(accounts_tuple), force_refresh=False)
        except Exception:
            return {}

    def load_dre_mapping_individual():
        caminho = Path("data/dre_mapping.json")
        if not caminho.exists():
            return []
        try:
            payload = json.loads(caminho.read_text(encoding="utf-8"))
        except Exception:
            return []

        payload_map = {str(item.get("label") or "").strip(): item for item in payload if isinstance(item, dict)}
        ordered_labels = [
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
        child_labels = {
            "Rec. Aplicações Interfinanceiras Liquidez",
            "Rec. TVMs",
            "Rec. Crédito",
            "Rec. Arrendamento Financeiro",
            "Rec. Outras Operações c/ Características de Crédito",
        }
        alias_lookup = {
            "Lucro Líquido Período Acumulado": "Lucro Líquido Período",
        }
        entries = []
        for label in ordered_labels:
            lookup = alias_lookup.get(label, label)
            base_item = payload_map.get(lookup, {})
            sources = base_item.get("sources_new") or []
            entries.append({
                "label": label,
                "sources": sources,
                "concept": str(base_item.get("concept") or "").strip(),
                "original_label": sources[0] if sources else lookup,
                "is_child": label in child_labels,
            })

        entries.extend([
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
        ])
        return entries

    def find_column(df, source_name: str):
        if source_name in df.columns:
            return source_name
        target = source_name.strip().lower()
        for col in df.columns:
            if str(col).strip().lower() == target:
                return col
        for col in df.columns:
            if target in str(col).strip().lower():
                return col
        return None

    def coerce_numeric(series: pd.Series) -> pd.Series:
        if series is None:
            return series
        if series.dtype == object:
            cleaned = (
                series.astype(str)
                .str.replace(".", "", regex=False)
                .str.replace(",", ".", regex=False)
            )
            return pd.to_numeric(cleaned, errors="coerce")
        return pd.to_numeric(series, errors="coerce")

    def detectar_colunas_basicas(df: pd.DataFrame):
        col_periodo = None
        for candidato in ["Período", "Periodo", "PERIODO", "PERÍODO"]:
            if candidato in df.columns:
                col_periodo = candidato
                break
        if col_periodo is None:
            for col in df.columns:
                if "period" in str(col).lower():
                    col_periodo = col
                    break
        col_inst = None
        for candidato in ["Instituição", "Instituicao", "INSTITUICAO", "INSTITUIÇÃO"]:
            if candidato in df.columns:
                col_inst = candidato
                break
        if col_inst is None:
            for col in df.columns:
                if "institu" in str(col).lower():
                    col_inst = col
                    break
        col_cod = None
        for candidato in ["CodInst", "CODINST", "codinst"]:
            if candidato in df.columns:
                col_cod = candidato
                break
        return col_periodo, col_inst, col_cod

    def parse_periodo(periodo_val):
        if periodo_val is None:
            return None, None
        texto = str(periodo_val).strip()
        if "/" in texto:
            partes = texto.split("/")
            if len(partes) >= 2 and partes[0].isdigit() and partes[1].isdigit():
                parte1 = int(partes[0])
                ano = int(partes[1])
                if 1 <= parte1 <= 4:
                    mes = {1: 3, 2: 6, 3: 9, 4: 12}.get(parte1)
                else:
                    mes = parte1
                return ano, mes
        if texto.isdigit():
            if len(texto) == 6:
                return int(texto[:4]), int(texto[4:])
            if len(texto) == 8:
                return int(texto[:4]), int(texto[4:6])
        return None, None

    def extrair_ano_mes_periodo(serie_periodo: pd.Series) -> pd.DataFrame:
        parsed = serie_periodo.apply(parse_periodo)
        return pd.DataFrame(parsed.tolist(), columns=["ano", "mes"], index=serie_periodo.index)

    def compute_ytd_irregular(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df.copy()
        out = df.copy()
        out[["ano", "mes"]] = extrair_ano_mes_periodo(out["Periodo"])
        out = out.sort_values(["Instituicao", "Label", "ano", "mes", "Periodo"], na_position="last")
        out["ytd"] = out["valor"]
        mask = out["mes"].isin([9, 12])
        if mask.any():
            prev = (
                out[out["mes"] == 6][["Instituicao", "Label", "ano", "ytd"]]
                .rename(columns={"ytd": "ytd_jun"})
                .drop_duplicates(subset=["Instituicao", "Label", "ano"], keep="last")
            )
            out = out.merge(prev, on=["Instituicao", "Label", "ano"], how="left")
            out.loc[mask, "ytd"] = out.loc[mask, "valor"] + out.loc[mask, "ytd_jun"].fillna(0)
            out = out.drop(columns=["ytd_jun"])
        return out

    def anualizar_ytd_por_mes(df: pd.DataFrame, labels: list[str]) -> pd.DataFrame:
        if df.empty:
            return df.copy()
        out = df.copy()
        mask = out["Label"].isin(labels) & out["mes"].notna() & (out["mes"] > 0)
        out.loc[mask, "ytd"] = out.loc[mask, "ytd"] * (12 / out.loc[mask, "mes"])
        return out

    def compute_yoy(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df.copy()
        prev = df[["Instituicao", "Label", "ano", "mes", "ytd"]].copy()
        prev["ano"] = prev["ano"] + 1
        prev = prev.rename(columns={"ytd": "ytd_prev"})
        df = df.merge(prev, on=["Instituicao", "Label", "mes", "ano"], how="left")
        df["yoy"] = (df["ytd"] / df["ytd_prev"]) - 1
        df.loc[df["ytd_prev"].isna() | (df["ytd_prev"] == 0), "yoy"] = np.nan
        return df.drop(columns=["ytd_prev"])

    def formatar_valor_br(valor, decimais=0):
        if pd.isna(valor) or valor is None:
            return "—"
        try:
            if decimais == 0:
                return f"{valor:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
            return f"{valor:,.{decimais}f}".replace(",", "X").replace(".", ",").replace("X", ".")
        except Exception:
            return "—"

    def formatar_percentual(valor, decimais=1):
        if pd.isna(valor) or valor is None:
            return "—"
        try:
            return f"{valor * 100:.{decimais}f}%".replace(".", ",")
        except Exception:
            return "—"

    def render_table_like_carteira_4966(
        df_linhas: pd.DataFrame,
        entradas: list,
        periodos: list,
        formato_por_label: dict,
        tooltip_por_label: dict,
        tooltip_celula: Optional[dict] = None,
    ):
        html_tabela = """
        <style>
        .carteira-table {width: max-content; max-width: 100%; margin: 10px auto 0 auto; border-collapse: collapse; font-size: 14px; table-layout: auto;}
        .carteira-table th, .carteira-table td {border: 1px solid #ddd; padding: 6px 10px; text-align: right; vertical-align: top;}
        .carteira-table th {background-color: #f5f5f5; font-weight: 600;}
        .carteira-table td:first-child {text-align: left; font-weight: 500; white-space: nowrap; width: 1%; padding-right: 8px;}
        .carteira-table thead tr:first-child th {background-color: #111111; color: white; text-align: center;}
        .carteira-table thead tr:nth-child(2) th {background-color: #6E6E6E; color: white;}
        .dre-info {font-size: 12px; color: #666; margin-left: 6px; cursor: help;}
        .dre-cell.has-tip {position: relative; cursor: help;}
        .dre-cell .tip-text {display: none; position: absolute; bottom: 100%; left: 50%; transform: translateX(-50%); background: #333; color: #fff; padding: 8px 10px; border-radius: 4px; font-size: 11px; white-space: normal; z-index: 9999; min-width: 220px; max-width: 360px; text-align: left; box-shadow: 0 2px 8px rgba(0,0,0,0.25); pointer-events: none; line-height: 1.5;}
        .dre-cell.has-tip:hover .tip-text {display: block;}
        .dre-subitem {font-size: 12px;}
        .dre-subitem td:first-child {padding-left: 18px;}
        .dre-negative {color: #7a1e2b; font-weight: 600;}
        .dre-delta-up {color: #28a745; margin-left: 4px; font-weight: 600;}
        .dre-delta-down {color: #dc3545; margin-left: 4px; font-weight: 600;}
        </style>
        <div style="width:100%;overflow-x:auto;"><table class="carteira-table"><thead><tr><th rowspan="2">Item</th>
        """
        for periodo in periodos:
            html_tabela += f'<th>{periodo}</th>'
        html_tabela += "</tr><tr>" + "".join(["<th>YTD</th>" for _ in periodos]) + "</tr></thead><tbody>"
        for entry in entradas:
            label = entry["label"]
            label_exib = entry.get("label_exib", label)
            tooltip = tooltip_por_label.get(label, "")
            if tooltip:
                tip_html = _html_mod.escape(str(tooltip)).replace("\n", "<br>")
                info_html = f'<span class="dre-info">ⓘ</span><span class="tip-text tip-main">{tip_html}</span>'
            else:
                info_html = ""
            row_class = "dre-subitem" if entry.get("is_child") else ""
            label_cell_class = "dre-cell has-tip" if tooltip else "dre-cell"
            html_tabela += f'<tr class="{row_class}"><td class="{label_cell_class}">{label_exib} {info_html}</td>'
            linha = df_linhas[df_linhas["Label"] == label]
            for periodo in periodos:
                cell = linha[linha["PeriodoExib"] == periodo]
                if not cell.empty:
                    ytd_val = cell["ytd"].iloc[0]
                    yoy_val = pd.to_numeric(cell["yoy"].iloc[0], errors="coerce")
                else:
                    ytd_val = pd.NA
                    yoy_val = pd.NA
                formato = formato_por_label.get(label, "num")
                if formato == "pct":
                    ytd_fmt = formatar_percentual(ytd_val, decimais=2)
                    ytd_neg = False
                else:
                    ytd_fmt = formatar_valor_br(ytd_val)
                    ytd_neg = pd.notna(ytd_val) and ytd_val < 0
                ytd_span = f'<span class="dre-negative">{ytd_fmt}</span>' if ytd_neg else ytd_fmt
                marcador = ''
                if pd.notna(yoy_val):
                    if yoy_val > 0:
                        marcador = '<span class="dre-delta-up">▲</span>'
                    elif yoy_val < 0:
                        marcador = '<span class="dre-delta-down">▼</span>'
                tip_celula = (tooltip_celula or {}).get((label, periodo), '') if tooltip_celula else ''
                if tip_celula:
                    tip_celula_html = _html_mod.escape(str(tip_celula)).replace("\n", "<br>")
                    html_tabela += f'<td class="dre-cell has-tip">{ytd_span}{marcador}<span class="tip-text">{tip_celula_html}</span></td>'
                else:
                    html_tabela += f'<td>{ytd_span}{marcador}</td>'
            html_tabela += "</tr>"
        html_tabela += "</tbody></table></div>"
        st.markdown(html_tabela, unsafe_allow_html=True)

    def _agrupar_instituicoes(df_raw: pd.DataFrame, codinsts: list[int], nome_visao: str) -> pd.DataFrame:
        if df_raw is None or df_raw.empty:
            return pd.DataFrame()
        if "CodInst" not in df_raw.columns:
            return pd.DataFrame()
        codinsts_norm = {int(str(c)) for c in codinsts}
        recorte = df_raw[df_raw["CodInst"].astype(str).str.extract(r"(\d+)")[0].fillna("0").astype(int).isin(codinsts_norm)].copy()
        if recorte.empty:
            return recorte
        if len(codinsts_norm) == 1:
            return recorte
        col_periodo = find_column(recorte, "Período") or find_column(recorte, "Periodo")
        col_inst = find_column(recorte, "Instituição") or find_column(recorte, "Instituicao")
        if not col_periodo or not col_inst:
            return pd.DataFrame()
        base = recorte[[col_periodo]].copy()
        numeric_cols = []
        for col in recorte.columns:
            if col in {"CodInst", col_periodo, col_inst}:
                continue
            serie = coerce_numeric(recorte[col])
            if serie.notna().any():
                base[col] = serie
                numeric_cols.append(col)
        if not numeric_cols:
            return pd.DataFrame()
        agrupado = base.groupby(col_periodo, as_index=False).sum(min_count=1)
        agrupado.insert(0, "CodInst", -1)
        agrupado.insert(1, "Instituição", nome_visao)
        agrupado = agrupado.rename(columns={col_periodo: "Período"})
        return agrupado

    def _build_dre_base_from_df(df_dre_raw: pd.DataFrame) -> tuple[pd.DataFrame, str, pd.DataFrame, pd.DataFrame]:
        if df_dre_raw is None or df_dre_raw.empty:
            return pd.DataFrame(), "Sem dados DRE para a visão selecionada.", pd.DataFrame(), pd.DataFrame()
        col_periodo, col_inst, col_cod = detectar_colunas_basicas(df_dre_raw)
        if col_periodo is None:
            return pd.DataFrame(), "Coluna de período não encontrada nos dados DRE.", pd.DataFrame(), pd.DataFrame()
        mapping_entries = load_dre_mapping_individual()
        if not mapping_entries:
            return pd.DataFrame(), "Mapeamento DRE não encontrado ou vazio.", pd.DataFrame(), pd.DataFrame()
        colunas_necessarias = {col_periodo}
        if col_inst:
            colunas_necessarias.add(col_inst)
        if col_cod:
            colunas_necessarias.add(col_cod)
        fonte_para_coluna = {}
        for entry in mapping_entries:
            for fonte in entry.get("sources", []):
                if fonte in fonte_para_coluna:
                    continue
                col_encontrada = find_column(df_dre_raw, fonte)
                if col_encontrada:
                    fonte_para_coluna[fonte] = col_encontrada
                    colunas_necessarias.add(col_encontrada)
        colunas_necessarias = [c for c in df_dre_raw.columns if c in colunas_necessarias]
        df_base = df_dre_raw[colunas_necessarias].copy() if colunas_necessarias else df_dre_raw.copy()
        if col_inst is None:
            df_base["Instituicao"] = df_base.get("CodInst", "Instituição")
        else:
            df_base = df_base.rename(columns={col_inst: "Instituicao"})
        if col_cod and col_cod in df_base.columns:
            df_base = df_base.rename(columns={col_cod: "CodInst"})
        df_base = df_base.rename(columns={col_periodo: "Periodo"})
        df_base[["ano", "mes"]] = extrair_ano_mes_periodo(df_base["Periodo"])
        df_new = df_base[df_base["ano"].fillna(0) >= (DRE_ANO_EXIBICAO_INICIAL - 1)].copy()
        numericas = {col: coerce_numeric(df_new[col]) for col in set(fonte_para_coluna.values())}
        df_values = []
        for entry in mapping_entries:
            if entry.get("derived_metric"):
                continue
            colunas = [fonte_para_coluna[f] for f in normalize_sources(entry.get("sources", [])) if f in fonte_para_coluna]
            if not colunas:
                continue
            valores = pd.concat([numericas[col] for col in colunas], axis=1).sum(axis=1, min_count=1)
            cols_saida = [c for c in ["CodInst", "Instituicao", "Periodo"] if c in df_new.columns]
            df_entry = df_new[cols_saida].copy()
            df_entry["Label"] = entry["label"]
            df_entry["valor"] = valores
            df_values.append(df_entry)
        if not df_values:
            return pd.DataFrame(), "Nenhuma linha DRE foi encontrada com o mapeamento atual.", df_base, pd.DataFrame()
        df_valores = pd.concat(df_values, ignore_index=True)
        if "CodInst" not in df_valores.columns:
            df_valores["CodInst"] = pd.NA
        df_ytd = compute_ytd_irregular(df_valores)
        df_ytd = anualizar_ytd_por_mes(df_ytd, ["Resultado de Intermediação Financeira Bruto"])
        df_ytd = compute_yoy(df_ytd)
        df_ytd["PeriodoExib"] = df_ytd["Periodo"].apply(periodo_para_exibicao)
        return df_ytd, None, df_base, df_valores

    df_dre_individual_raw, dre_msg = load_dre_individual_data()
    df_principal_individual_raw, principal_msg = load_principal_individual_data()
    if df_dre_individual_raw is None or df_dre_individual_raw.empty:
        detalhe = f" ({dre_msg})" if dre_msg else ""
        st.warning(f"Dados DRE individual não disponíveis no cache. Atualize 'dre_individual' e 'principal_individual' no menu 'Atualizar Base'.{detalhe}")
        st.stop()

    if df_principal_individual_raw.empty:
        detalhe = f" ({principal_msg})" if principal_msg else ""
        st.warning(f"Dados do resumo individual não disponíveis no cache. Atualize 'principal_individual' no menu 'Atualizar Base'.{detalhe}")
        st.stop()

    df_dre_individual_raw = df_dre_individual_raw.copy()
    df_principal_individual_raw = df_principal_individual_raw.copy()
    col_periodo_dre, col_inst_dre, col_cod_dre = detectar_colunas_basicas(df_dre_individual_raw)
    col_periodo_pr, col_inst_pr, col_cod_pr = detectar_colunas_basicas(df_principal_individual_raw)
    if not col_cod_dre or not col_periodo_dre or not col_inst_dre:
        st.warning("O cache dre_individual precisa conter CodInst, Instituição e Período para esta aba.")
        st.stop()
    if not col_cod_pr or not col_periodo_pr or not col_inst_pr:
        st.warning("O cache principal_individual precisa conter CodInst, Instituição e Período para esta aba.")
        st.stop()

    df_dre_individual_raw = df_dre_individual_raw.rename(columns={col_cod_dre: "CodInst", col_inst_dre: "Instituição", col_periodo_dre: "Período"})
    df_principal_individual_raw = df_principal_individual_raw.rename(columns={col_cod_pr: "CodInst", col_inst_pr: "Instituição", col_periodo_pr: "Período"})
    df_dre_individual_raw["CodInst"] = pd.to_numeric(df_dre_individual_raw["CodInst"], errors="coerce").astype("Int64")
    df_principal_individual_raw["CodInst"] = pd.to_numeric(df_principal_individual_raw["CodInst"], errors="coerce").astype("Int64")
    df_dre_individual_raw["Instituição"] = df_dre_individual_raw["Instituição"].astype(str).str.strip()
    df_principal_individual_raw["Instituição"] = df_principal_individual_raw["Instituição"].astype(str).str.strip()
    df_dre_individual_raw[["ano", "mes"]] = extrair_ano_mes_periodo(df_dre_individual_raw["Período"])
    df_principal_individual_raw[["ano", "mes"]] = extrair_ano_mes_periodo(df_principal_individual_raw["Período"])

    anos_dre_cache = sorted(df_dre_individual_raw["ano"].dropna().astype(int).unique().tolist())
    anos_principal_cache = sorted(df_principal_individual_raw["ano"].dropna().astype(int).unique().tolist())
    ano_max_dre_cache = max(anos_dre_cache) if anos_dre_cache else None
    ano_max_principal_cache = max(anos_principal_cache) if anos_principal_cache else None
    if ano_max_dre_cache is None:
        st.warning("O cache dre_individual não possui anos válidos após o parse de período.")
        st.stop()
    if ano_max_dre_cache < DRE_ANO_EXIBICAO_INICIAL:
        detalhe_principal = (
            f" O cache principal_individual vai até {ano_max_principal_cache}."
            if ano_max_principal_cache is not None
            else ""
        )
        st.warning(
            f"O cache dre_individual está desatualizado para esta aba: último ano disponível {ano_max_dre_cache}, "
            f"mas a visão exige dados a partir de {DRE_ANO_EXIBICAO_INICIAL}.{detalhe_principal} "
            "Reextraia 'dre_individual' antes de usar esta tela."
        )
        st.stop()

    _dict_aliases_dre = st.session_state.get('dict_aliases', {})
    def _alias_instituicao_dre(nome):
        if pd.isna(nome):
            return nome
        nome_str = str(nome).strip()
        if not _dict_aliases_dre:
            return nome_str
        nome_norm = normalizar_nome_instituicao(nome_str)
        return _dict_aliases_dre.get(nome_str, _dict_aliases_dre.get(nome_norm, nome_str))

    catalogo = (
        df_dre_individual_raw[["CodInst", "Instituição"]]
        .dropna(subset=["CodInst"])
        .drop_duplicates(subset=["CodInst", "Instituição"])
        .sort_values(["Instituição", "CodInst"])
    )
    catalogo["CodInst"] = catalogo["CodInst"].astype(int)
    catalogo["InstituicaoExib"] = catalogo["Instituição"].apply(_alias_instituicao_dre)
    ultimo_ano_por_codinst = (
        df_dre_individual_raw.dropna(subset=["CodInst", "ano"])
        .groupby("CodInst", as_index=False)["ano"]
        .max()
        .rename(columns={"ano": "UltimoAnoDRE"})
    )
    ultimo_ano_por_codinst["CodInst"] = ultimo_ano_por_codinst["CodInst"].astype(int)
    catalogo = catalogo.merge(ultimo_ano_por_codinst, on="CodInst", how="left")
    catalogo = catalogo.sort_values(["UltimoAnoDRE", "InstituicaoExib", "CodInst"], ascending=[False, True, True])

    def _label_instituicao_dre(nome_exib: str, codinst: int) -> str:
        nome_str = str(nome_exib or "").strip()
        match_if = re.fullmatch(r"\[IF\s+([A-Za-z0-9]+)\]", nome_str)
        if match_if:
            codigo_label = match_if.group(1)
            codigo_sem_zero = re.sub(r"^0+", "", codigo_label) or "0"
            if codigo_sem_zero == str(int(codinst)):
                return f"CodInst {codigo_label}"
        return f"{nome_str} [{codinst}]"

    instituicoes_disponiveis = [
        {
            "codinst": int(row.CodInst),
            "nome": str(row.Instituição),
            "nome_exib": str(row.InstituicaoExib),
            "ultimo_ano_dre": int(row.UltimoAnoDRE) if pd.notna(row.UltimoAnoDRE) else None,
        }
        for row in catalogo.itertuples(index=False)
    ]
    labels_instituicoes = [
        _label_instituicao_dre(item["nome_exib"], item["codinst"])
        for item in instituicoes_disponiveis
    ]
    mapa_label_instituicao = {
        label: item for label, item in zip(labels_instituicoes, instituicoes_disponiveis)
    }
    default_labels = labels_instituicoes[:1]
    selecionadas_labels = st.multiselect(
        "Instituições individuais",
        options=labels_instituicoes,
        default=default_labels,
        key="dre_individual_instituicoes",
    )
    if not selecionadas_labels:
        st.warning("Selecione ao menos uma instituição individual.")
        st.stop()

    codinsts_selecionados = [mapa_label_instituicao[label]["codinst"] for label in selecionadas_labels]
    recorte_anos = df_dre_individual_raw[df_dre_individual_raw["CodInst"].isin(codinsts_selecionados)].copy()
    anos_disponiveis = sorted([ano for ano in recorte_anos["ano"].dropna().astype(int).unique().tolist() if ano >= DRE_ANO_EXIBICAO_INICIAL])
    if not anos_disponiveis:
        ano_max_selecao = None
        if not recorte_anos.empty and recorte_anos["ano"].notna().any():
            ano_max_selecao = int(recorte_anos["ano"].dropna().astype(int).max())
        detalhe = (
            f" Último ano disponível para a seleção: {ano_max_selecao}."
            if ano_max_selecao is not None
            else ""
        )
        st.warning(
            "Não há anos publicados para as instituições selecionadas dentro da janela mínima desta aba."
            + detalhe
        )
        st.stop()

    visoes = ["Soma das Partes"] + selecionadas_labels
    col_ano, col_visao, col_base = st.columns([1, 2, 1])
    with col_ano:
        ano_selecionado = st.selectbox("Ano", anos_disponiveis[::-1], index=0, key="dre_individual_ano")
    with col_visao:
        visao_sel = st.selectbox("Visão exibida", options=visoes, index=0, key="dre_individual_visao")
    with col_base:
        base_comparacao = st.selectbox(
            "Base lucro",
            ["Lucro Líquido Acumulado", "Lucro Líquido Trimestral"],
            index=0,
            key="dre_individual_base_comparacao_lucro",
        )

    if visao_sel == "Soma das Partes":
        nome_visao = "Soma das Partes — Seleção Atual"
        df_dre_visao = _agrupar_instituicoes(df_dre_individual_raw, codinsts_selecionados, nome_visao)
        df_principal_visao = _agrupar_instituicoes(df_principal_individual_raw, codinsts_selecionados, nome_visao)
        st.caption(f"Agregando {len(codinsts_selecionados)} instituições individuais selecionadas.")
    else:
        inst_sel = mapa_label_instituicao[visao_sel]
        nome_visao = inst_sel["nome_exib"]
        cod_sel = inst_sel["codinst"]
        df_dre_visao = df_dre_individual_raw[df_dre_individual_raw["CodInst"] == cod_sel].copy()
        df_principal_visao = df_principal_individual_raw[df_principal_individual_raw["CodInst"] == cod_sel].copy()
        st.caption(f"Instituição individual: {inst_sel['nome']} (CodInst {cod_sel}).")

    df_ytd_base, dre_msg_visao, df_base, df_valores = _build_dre_base_from_df(df_dre_visao)
    if df_ytd_base.empty:
        detalhe = f" ({dre_msg_visao})" if dre_msg_visao else ""
        st.warning(f"Não foi possível montar a DRE para a visão selecionada.{detalhe}")
        st.stop()

    col_den_dre = "Captação" if "Captação" in df_principal_visao.columns else ("Captações" if "Captações" in df_principal_visao.columns else None)
    label_desp_capt_dre = _label_desp_captacao_por_denominador(col_den_dre)
    aliases_desp_capt_dre = _aliases_metrica_desp_captacao(label_desp_capt_dre)

    mapping_entries = load_dre_mapping_individual()
    for _entry in mapping_entries:
        if _entry.get("label") in aliases_desp_capt_dre:
            _entry["label"] = label_desp_capt_dre
        if _entry.get("derived_metric") in aliases_desp_capt_dre:
            _entry["derived_metric"] = label_desp_capt_dre
        if _entry.get("concept") == "Desp. Captação anualizada dividida por Captações.":
            _entry["concept"] = f"{label_desp_capt_dre}."
    _labels_ratio_dre = {
        "Desp PDD / Resultado Intermediação Fin. Bruto",
        label_desp_capt_dre,
    }
    mapping_entries_ordenado = [e for e in mapping_entries if e.get("label") not in _labels_ratio_dre] + [e for e in mapping_entries if e.get("label") in _labels_ratio_dre]
    for _entry in mapping_entries_ordenado:
        if _entry.get("label") in _labels_ratio_dre:
            _entry["is_ratio_footer"] = True
    formato_por_label = {entry["label"]: entry.get("format", "num") for entry in mapping_entries_ordenado}
    dre_cosif_map = load_dre_cosif_mapping()
    cosif_desc_pdf_map = load_cosif_pdf_description_map()
    tooltip_por_label = {}
    entradas_com_label = []
    for entry in mapping_entries_ordenado:
        fonte_original = entry.get("original_label")
        fontes = [fonte_original] if fonte_original else entry.get("sources", [])
        fontes_fmt = ", ".join([f for f in fontes if f])
        tooltip_parts = []
        if entry.get("concept"):
            tooltip_parts.append(entry["concept"])
        if entry.get("derived_metric"):
            formula = DERIVED_METRICS_FORMULAS.get(entry["label"])
            if formula:
                tooltip_parts.append(f"Fórmula: {formula}")
        if fontes_fmt:
            tooltip_parts.append(f"Denominação IFData: {fontes_fmt}")
            tooltip_parts.append(f"Fontes: {fontes_fmt}")
        cosif_info = dre_cosif_map.get(entry["label"])
        if cosif_info:
            if cosif_info.get("ifdata_label"):
                tooltip_parts.append(f"IFData (reconciliação): {cosif_info['ifdata_label']}")
            depara = cosif_info.get("depara") or []
            if depara:
                tooltip_parts.append("De-para COSIF (conta → descrição):")
                for item_depara in depara:
                    conta = str(item_depara.get("account") or "").strip()
                    desc = str(item_depara.get("description") or "").strip()
                    desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                    desc_final = desc_pdf or desc
                    if conta and desc_final:
                        tooltip_parts.append(f"[{conta}] {desc_final}")
                    elif conta:
                        tooltip_parts.append(f"[{conta}]")
            if cosif_info.get("formula"):
                tooltip_parts.append(cosif_info["formula"])
            if cosif_info.get("status"):
                tooltip_parts.append(f"Status do mapeamento: {cosif_info['status']}")
        tooltip_por_label[entry["label"]] = "\n".join(tooltip_parts)
        entrada_copy = entry.copy()
        label_exib = entry["label"]
        if (
            entry.get("label") == "Lucro Líquido Período Acumulado"
            and base_comparacao == "Lucro Líquido Trimestral"
        ):
            label_exib = "Lucro Líquido Trimestral"
            tooltip_por_label[entry["label"]] = (
                (tooltip_por_label.get(entry["label"], "") + "\n").strip()
                + "Exibição trimestral (Rel. 4): Lucro Líquido (aa) = (x) + (y) + (z)."
            ).strip()
        entrada_copy["label_exib"] = label_exib
        entradas_com_label.append(entrada_copy)

    df_filtrado = df_ytd_base[df_ytd_base["ano"] == int(ano_selecionado)].copy()
    if df_filtrado.empty:
        st.warning("Não há dados DRE para o ano selecionado.")
        st.stop()
    df_filtrado_base = df_filtrado.copy()
    lucro_label_dre = "Lucro Líquido Período Acumulado"
    usar_lucro_trimestral = base_comparacao == "Lucro Líquido Trimestral"

    tooltip_celula = {}
    try:
        df_derived_view, _ = build_derived_metrics(df_dre_visao.copy(), df_principal_visao.copy())
    except Exception:
        df_derived_view = pd.DataFrame()
    if not df_derived_view.empty:
        df_derived_view = df_derived_view.rename(columns={"Métrica": "Label", "Valor": "valor", "Instituição": "Instituicao", "Período": "Periodo"})
        df_derived_view["Label"] = df_derived_view["Label"].where(
            ~df_derived_view["Label"].isin(aliases_desp_capt_dre),
            label_desp_capt_dre,
        )
        df_derived_view["Periodo"] = df_derived_view["Periodo"].astype(str)
        df_derived_view[["ano", "mes"]] = extrair_ano_mes_periodo(df_derived_view["Periodo"])
        df_derived_view["ytd"] = pd.to_numeric(df_derived_view["valor"], errors="coerce")
        df_derived_view = compute_yoy(df_derived_view)
        df_derived_view["PeriodoExib"] = df_derived_view["Periodo"].apply(periodo_para_exibicao)
        df_derived_view = (
            df_derived_view[df_derived_view["ano"] == int(ano_selecionado)]
            .sort_values(["Label", "ano", "mes", "Periodo"], na_position="last")
            .drop_duplicates(subset=["Label", "Periodo"], keep="last")
        )
        df_filtrado = pd.concat([df_filtrado, df_derived_view], ignore_index=True)

        if not df_base.empty:
            _df_calc_base = df_base[df_base["ano"] == int(ano_selecionado)].copy()
            if not _df_calc_base.empty:
                _df_calc_base["Periodo"] = _df_calc_base["Periodo"].astype(str)
                _df_calc_base["PeriodoExib"] = _df_calc_base["Periodo"].apply(periodo_para_exibicao)
                _colunas_calculo = [
                    "Resultado com Perda Esperada (f)",
                    "Rendas de Operações de Crédito (c)",
                    "Rendas de Arrendamento Financeiro (d)",
                    "Rendas de Outras Operações com Características de Concessão de Crédito (e)",
                    "Rendas de Aplicações Interfinanceiras de Liquidez (a)",
                    "Rendas de Títulos e Valores Mobiliários (b)",
                    "Despesas de Captações (g)",
                ]
                for _col in [c for c in _colunas_calculo if c in _df_calc_base.columns]:
                    _df_calc_base[_col] = pd.to_numeric(_df_calc_base[_col], errors="coerce")
                df_principal_calc = df_principal_visao.copy()
                col_den_calc = "Captações" if "Captações" in df_principal_calc.columns else ("Captação" if "Captação" in df_principal_calc.columns else None)
                if col_den_calc:
                    df_principal_calc[col_den_calc] = pd.to_numeric(df_principal_calc[col_den_calc], errors="coerce")
                def _fmt_mm_tip(_v):
                    if pd.isna(_v):
                        return "—"
                    return formatar_valor_br(_v)
                for _, _r in _df_calc_base.iterrows():
                    _periodo_exib = _r.get("PeriodoExib")
                    if not _periodo_exib:
                        continue
                    _mes_periodo = _r.get("mes", pd.NA)
                    _mes_periodo = int(_mes_periodo) if pd.notna(_mes_periodo) and _mes_periodo else None
                    _fator_anual = (12 / _mes_periodo) if _mes_periodo else None
                    _desp_pdd = pd.to_numeric(_r.get("Resultado com Perda Esperada (f)"), errors="coerce")
                    _rec_cred = pd.to_numeric(_r.get("Rendas de Operações de Crédito (c)"), errors="coerce")
                    _rec_arr = pd.to_numeric(_r.get("Rendas de Arrendamento Financeiro (d)"), errors="coerce")
                    _rec_out = pd.to_numeric(_r.get("Rendas de Outras Operações com Características de Concessão de Crédito (e)"), errors="coerce")
                    _rec_liq = pd.to_numeric(_r.get("Rendas de Aplicações Interfinanceiras de Liquidez (a)"), errors="coerce")
                    _rec_tvm = pd.to_numeric(_r.get("Rendas de Títulos e Valores Mobiliários (b)"), errors="coerce")
                    _desp_capt_periodo = pd.to_numeric(_r.get("Despesas de Captações (g)"), errors="coerce")
                    _desp_capt = _desp_capt_periodo
                    _desp_capt_jun = pd.NA
                    if _mes_periodo in (9, 12):
                        _jun_series = pd.to_numeric(_df_calc_base.loc[_df_calc_base["mes"] == 6, "Despesas de Captações (g)"], errors="coerce")
                        _desp_capt_jun = _jun_series.iloc[-1] if not _jun_series.empty else pd.NA
                        if pd.notna(_desp_capt_jun) and pd.notna(_desp_capt_periodo):
                            _desp_capt = _desp_capt_jun + _desp_capt_periodo
                    _interm = _rec_liq + _rec_tvm + _rec_cred + _rec_arr + _rec_out if all(pd.notna(v) for v in [_rec_liq, _rec_tvm, _rec_cred, _rec_arr, _rec_out]) else pd.NA
                    _desp_capt_anual = _desp_capt * _fator_anual if pd.notna(_desp_capt) and _fator_anual else pd.NA
                    _cap = pd.NA
                    _per = str(_r.get("Periodo") or "").strip()
                    if _per and not df_principal_calc.empty:
                        _m_cap = df_principal_calc[df_principal_calc["Período"].astype(str) == _per]
                        if not _m_cap.empty and col_den_calc in _m_cap.columns:
                            _cap = _m_cap[col_den_calc].iloc[0]
                    _ratio_pdd_interm = (_desp_pdd / _interm) if pd.notna(_desp_pdd) and pd.notna(_interm) and _interm != 0 else pd.NA
                    _ratio_capt = (_desp_capt_anual / _cap) if pd.notna(_desp_capt_anual) and pd.notna(_cap) and _cap != 0 else pd.NA
                    tooltip_celula[("Desp PDD / Resultado Intermediação Fin. Bruto", _periodo_exib)] = (
                        f"Memória de cálculo\n"
                        f"Desp. PDD: {_fmt_mm_tip(_desp_pdd)}\n"
                        f"Resultado Interm. Fin. Bruto = Rec. AIL ({_fmt_mm_tip(_rec_liq)}) + Rec. TVM ({_fmt_mm_tip(_rec_tvm)}) + Rec. Crédito ({_fmt_mm_tip(_rec_cred)}) + Rec. Arrendamento ({_fmt_mm_tip(_rec_arr)}) + Rec. Outras Op. Crédito ({_fmt_mm_tip(_rec_out)}) = {_fmt_mm_tip(_interm)}\n"
                        f"Desp PDD / Resultado Interm. Fin. Bruto = {_fmt_mm_tip(_desp_pdd)} ÷ {_fmt_mm_tip(_interm)} = {formatar_percentual(_ratio_pdd_interm, decimais=2)}"
                    )
                    _fator_txt = f"12/{_mes_periodo}" if _mes_periodo else "12/mes"
                    _desp_capt_memoria = _fmt_mm_tip(_desp_capt)
                    if _mes_periodo in (9, 12):
                        _desp_capt_memoria = f"{_fmt_mm_tip(_desp_capt_jun)} + {_fmt_mm_tip(_desp_capt_periodo)} = {_fmt_mm_tip(_desp_capt)}"
                    tooltip_celula[(label_desp_capt_dre, _periodo_exib)] = (
                        f"Memória de cálculo\n"
                        f"Desp. Captação (YTD): {_desp_capt_memoria}\n"
                        f"Desp. Captação anualizada = {_fmt_mm_tip(_desp_capt)} × ({_fator_txt}) = {_fmt_mm_tip(_desp_capt_anual)}\n"
                        f"Volume captação: {_fmt_mm_tip(_cap)}\n"
                        f"{label_desp_capt_dre} = {_fmt_mm_tip(_desp_capt_anual)} ÷ {_fmt_mm_tip(_cap)} = {formatar_percentual(_ratio_capt, decimais=2)}"
                    )

    if usar_lucro_trimestral:
        df_filtrado = _aplicar_lucro_trimestral_dre(df_filtrado, label_lucro=lucro_label_dre)

    meses_com_publicacao = (
        df_filtrado_base.loc[df_filtrado_base["ytd"].notna(), "mes"]
        .dropna()
        .astype(int)
        .unique()
        .tolist()
    )
    if int(ano_selecionado) == DRE_ANO_EXIBICAO_INICIAL:
        meses_com_publicacao = [m for m in meses_com_publicacao if m >= DRE_MES_EXIBICAO_INICIAL]
    meses_ordenados = sorted([m for m in meses_com_publicacao if m in [3, 6, 9, 12]], reverse=True)
    periodos_disponiveis = [periodo_para_exibicao(f"{int(mes/3)}/{ano_selecionado}") for mes in meses_ordenados]
    if not periodos_disponiveis:
        st.warning("Não há períodos publicados para os filtros selecionados.")
        st.stop()

    render_table_like_carteira_4966(df_filtrado, entradas_com_label, periodos_disponiveis, formato_por_label, tooltip_por_label, tooltip_celula)

    st.markdown("#### Exportar DRE Individual (layout da tabela)")
    DRE_GLOSSARIO_LABEL_ALIAS = {"Lucro Líquido Período Acumulado": "Lucro Líquido Período"}
    def _montar_glossario_export_rows():
        rows = []
        mapa_entries = {e.get("label"): e for e in mapping_entries_ordenado if e.get("label")}
        all_accounts = []
        for entry in mapping_entries_ordenado:
            label_export = entry["label"]
            label_lookup = DRE_GLOSSARIO_LABEL_ALIAS.get(label_export, label_export)
            cosif_info = dre_cosif_map.get(label_lookup, {})
            for item_depara in (cosif_info.get("depara") or []):
                conta = str(item_depara.get("account") or "").strip()
                if conta:
                    all_accounts.append(conta)
        cosif_metadata_map = load_cosif_metadata_batch_cached(tuple(sorted(set(all_accounts))))
        for ordem, entry in enumerate(mapping_entries_ordenado, start=1):
            label_export = entry["label"]
            label_lookup = DRE_GLOSSARIO_LABEL_ALIAS.get(label_export, label_export)
            cosif_info = dre_cosif_map.get(label_lookup, {})
            depara = cosif_info.get("depara") or []
            contas = []
            descricoes = []
            for item_depara in depara:
                conta = str(item_depara.get("account") or "").strip()
                desc = str(item_depara.get("description") or "").strip()
                desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                desc_final = desc_pdf or desc
                if conta:
                    contas.append(f"[{conta}]")
                if desc_final:
                    descricoes.append(desc_final)
            ifdata_ref = str(cosif_info.get("ifdata_label") or "").strip() or str(entry.get("original_label") or "").strip() or "N/D"
            nivel = "Principal"
            if entry.get("is_child"):
                nivel = "Filho"
            elif entry.get("is_ratio_footer"):
                nivel = "Rodapé (ratio)"
            status_mapeamento = str(cosif_info.get("status") or "").strip() or ("mapeado" if depara else "não mapeado")
            rows.append({
                "Ordem": ordem,
                "Nível": nivel,
                "Linha DRE": label_export,
                "Referência IFData": ifdata_ref,
                "Contas COSIF": " | ".join(contas) if contas else "N/D",
                "Descrição COSIF": " | ".join(descricoes) if descricoes else "N/D",
                "Fórmula COSIF": str(cosif_info.get("formula") or "").strip() or "N/D",
                "Título": "",
                "Função": "",
                "Base normativa": "",
                "Status Mapeamento": status_mapeamento,
            })
            for item_depara in depara:
                conta = str(item_depara.get("account") or "").strip()
                if not conta:
                    continue
                desc = str(item_depara.get("description") or "").strip()
                desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                desc_final = desc_pdf or desc
                meta = cosif_metadata_map.get(normalize_cosif_code_digits(conta), {}) if cosif_metadata_map else {}
                conta_cosif_formatada = ""
                try:
                    conta_cosif_formatada = ifdata_to_cosif_code(conta)
                except Exception:
                    conta_cosif_formatada = ""
                rows.append({
                    "Ordem": ordem,
                    "Nível": "Filho COSIF",
                    "Linha DRE": f"↳ [{conta}]",
                    "Referência IFData": ifdata_ref,
                    "Contas COSIF": f"[{conta}]" + (f" ({conta_cosif_formatada})" if conta_cosif_formatada else ""),
                    "Descrição COSIF": desc_final or "N/D",
                    "Fórmula COSIF": "N/D",
                    "Título": str(meta.get("titulo") or "").strip() or (desc_final or "N/D"),
                    "Função": str(meta.get("funcao") or "").strip() or "N/D",
                    "Base normativa": str(meta.get("base_normativa") or "").strip(),
                    "Status Mapeamento": "metadata_ok" if str(meta.get("source_status") or "") == "ok" else "metadata_pendente",
                })
        return rows

    buffer_excel = BytesIO()
    with pd.ExcelWriter(buffer_excel, engine="xlsxwriter") as writer:
        workbook = writer.book
        worksheet = workbook.add_worksheet("DRE Individual")
        writer.sheets["DRE Individual"] = worksheet
        fmt_head_dark = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#111111", "align": "center", "valign": "vcenter", "border": 1})
        fmt_head_mid = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#6E6E6E", "align": "center", "valign": "vcenter", "border": 1})
        fmt_item = workbook.add_format({"align": "left", "valign": "vcenter", "border": 1})
        fmt_item_child = workbook.add_format({"align": "left", "valign": "vcenter", "border": 1, "indent": 1})
        fmt_num = workbook.add_format({"align": "right", "valign": "vcenter", "border": 1, "num_format": "#,##0"})
        fmt_pct = workbook.add_format({"align": "right", "valign": "vcenter", "border": 1, "num_format": "0.00%"})
        worksheet.merge_range(0, 0, 1, 0, "Item", fmt_head_dark)
        for idx, periodo in enumerate(periodos_disponiveis):
            col_idx = 1 + idx
            worksheet.write(0, col_idx, periodo, fmt_head_dark)
            worksheet.write(1, col_idx, "YTD", fmt_head_mid)
        row_idx = 2
        for entry in entradas_com_label:
            label = entry["label"]
            worksheet.write(row_idx, 0, entry.get("label_exib", label), fmt_item_child if entry.get("is_child") else fmt_item)
            for idx, periodo in enumerate(periodos_disponiveis):
                cell = df_filtrado[(df_filtrado["Label"] == label) & (df_filtrado["PeriodoExib"] == periodo)]
                valor = pd.NA
                yoy_val = pd.NA
                if not cell.empty:
                    valor = cell["ytd"].iloc[0]
                    yoy_val = pd.to_numeric(cell["yoy"].iloc[0], errors="coerce")
                if pd.isna(valor):
                    worksheet.write_blank(row_idx, 1 + idx, None, fmt_num)
                    continue
                formato = formato_por_label.get(label, "num")
                base_fmt = fmt_pct if formato == "pct" else fmt_num
                if pd.notna(yoy_val):
                    marcador = "▲" if yoy_val > 0 else "▼" if yoy_val < 0 else ""
                    valor_exib = formatar_percentual(valor, decimais=2) if formato == "pct" else formatar_valor_br(valor)
                    worksheet.write(row_idx, 1 + idx, f"{valor_exib} {marcador}".strip(), base_fmt)
                else:
                    worksheet.write_number(row_idx, 1 + idx, float(valor), base_fmt)
            row_idx += 1
        worksheet.set_column(0, 0, 52)
        worksheet.set_column(1, len(periodos_disponiveis), 16)
        worksheet.freeze_panes(2, 1)
        ws_gloss = workbook.add_worksheet("Glossário COSIF")
        writer.sheets["Glossário COSIF"] = ws_gloss
        gloss_headers = ["Ordem", "Nível", "Linha DRE", "Referência IFData", "Contas COSIF", "Descrição COSIF", "Fórmula COSIF", "Título", "Função", "Base normativa", "Status Mapeamento"]
        for col_idx, head in enumerate(gloss_headers):
            ws_gloss.write(0, col_idx, head, fmt_head_dark)
        gloss_rows = _montar_glossario_export_rows()
        for row_idx_gl, row_data in enumerate(gloss_rows, start=1):
            ws_gloss.write_number(row_idx_gl, 0, int(row_data["Ordem"]))
            ws_gloss.write(row_idx_gl, 1, row_data["Nível"])
            ws_gloss.write(row_idx_gl, 2, row_data["Linha DRE"])
            ws_gloss.write(row_idx_gl, 3, row_data["Referência IFData"])
            ws_gloss.write(row_idx_gl, 4, row_data["Contas COSIF"])
            ws_gloss.write(row_idx_gl, 5, row_data["Descrição COSIF"])
            ws_gloss.write(row_idx_gl, 6, row_data["Fórmula COSIF"])
            ws_gloss.write(row_idx_gl, 7, row_data["Título"])
            ws_gloss.write(row_idx_gl, 8, row_data["Função"])
            ws_gloss.write(row_idx_gl, 9, row_data["Base normativa"])
            ws_gloss.write(row_idx_gl, 10, row_data["Status Mapeamento"])
        ws_gloss.set_column(0, 0, 8)
        ws_gloss.set_column(1, 1, 18)
        ws_gloss.set_column(2, 2, 50)
        ws_gloss.set_column(3, 3, 50)
        ws_gloss.set_column(4, 4, 45)
        ws_gloss.set_column(5, 5, 90)
        ws_gloss.set_column(6, 6, 55)
        ws_gloss.set_column(7, 7, 45)
        ws_gloss.set_column(8, 8, 80)
        ws_gloss.set_column(9, 9, 22)
        ws_gloss.set_column(10, 10, 22)
        ws_gloss.freeze_panes(1, 0)
        ws_gloss.autofilter(0, 0, max(1, len(gloss_rows)), len(gloss_headers) - 1)
    buffer_excel.seek(0)
    nome_arquivo = re.sub(r"[^A-Za-z0-9_\-]+", "_", nome_visao)[:80]
    st.download_button(
        label="Download Excel",
        data=buffer_excel,
        file_name=f"DRE_Individual_{nome_arquivo}_{ano_selecionado}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="dre_individual_download_excel"
    )

    with st.expander("Mini-glossário", expanded=False):
        st.markdown(
            f"""
            <div style="font-size: 12px; color: #666; margin-top: 6px;">
                <strong>Base BC (Rel. 4 individual):</strong> a visão de instituições individuais também é tratada aqui em acumulado do ano (YTD), recompondo set/dez com a base de junho quando necessário.<br>
                <strong>Seleção de instituições:</strong> a seleção superior usa diretamente as instituições disponíveis no cache individual, identificadas por nome exibido e CodInst.<br>
                <strong>Soma das Partes:</strong> a visão agregada soma as instituições individuais selecionadas antes do cálculo de YTD/YoY e das métricas derivadas.<br>
                <strong>Cobertura COSIF atual:</strong> {len(dre_cosif_map)} linha(s) com mapeamento explícito no arquivo versionado.<br>
            </div>
            """,
            unsafe_allow_html=True,
        )

elif menu == "__deprecated__Carteira 4.966 (bloco legado DRE-1)":
    # =========================================================================
    # ABA CARTEIRA 4.966 - Classificação de Instrumentos Financeiros (Res. 4.966)
    # =========================================================================

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_dre_individual_data():
        manager = get_cache_manager()
        resultado = manager.carregar("dre_individual")
        if resultado.sucesso and resultado.dados is not None:
            return resultado.dados, None
        return None, resultado.mensagem

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_principal_individual_data():
        manager = get_cache_manager()
        resultado = manager.carregar("principal_individual")
        if resultado.sucesso and resultado.dados is not None:
            return resultado.dados, None
        return pd.DataFrame(), resultado.mensagem

    def normalize_sources(value):
        if value is None:
            return []
        if isinstance(value, list):
            return [v for v in value if isinstance(v, str) and v.strip()]
        if isinstance(value, str):
            parts = [p.strip() for p in value.replace("|", ";").split(";")]
            return [p for p in parts if p]
        return []

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_dre_cosif_mapping():
        caminho = Path("data/dre_cosif_mapping.json")
        if not caminho.exists():
            return {}
        try:
            payload = json.loads(caminho.read_text(encoding="utf-8"))
        except Exception:
            return {}

        mappings = payload.get("mappings", []) if isinstance(payload, dict) else []
        mapa = {}
        for item in mappings:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()
            if not label:
                continue
            contas = [
                str(c).strip() for c in item.get("cosif_accounts", [])
                if str(c).strip()
            ]
            depara = []
            for linha in item.get("cosif_depara", []) if isinstance(item.get("cosif_depara", []), list) else []:
                if not isinstance(linha, dict):
                    continue
                conta = str(linha.get("account") or "").strip()
                desc = str(linha.get("description") or "").strip()
                if not conta:
                    continue
                depara.append({"account": conta, "description": desc})
            if not depara and contas:
                depara = [{"account": c, "description": ""} for c in contas]
            mapa[label] = {
                "ifdata_label": str(item.get("ifdata_label") or "").strip(),
                "contas": contas,
                "depara": depara,
                "formula": str(item.get("cosif_formula") or "").strip(),
                "status": str(item.get("status") or "").strip(),
                "source": str(item.get("source") or "").strip(),
            }
        return mapa

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_cosif_pdf_description_map():
        try:
            return get_cosif_description_map_cached()
        except Exception:
            return {}

    @st.cache_data(ttl=86400, show_spinner=False)
    def load_cosif_metadata_batch_cached(accounts_tuple):
        try:
            return get_cosif_metadata_for_accounts(list(accounts_tuple), force_refresh=False)
        except Exception:
            return {}

    def load_dre_mapping_individual():
        caminho = Path("data/dre_mapping.json")
        if not caminho.exists():
            return []
        try:
            payload = json.loads(caminho.read_text(encoding="utf-8"))
        except Exception:
            return []

        payload_map = {str(item.get("label") or "").strip(): item for item in payload if isinstance(item, dict)}
        ordered_labels = [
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
        child_labels = {
            "Rec. Aplicações Interfinanceiras Liquidez",
            "Rec. TVMs",
            "Rec. Crédito",
            "Rec. Arrendamento Financeiro",
            "Rec. Outras Operações c/ Características de Crédito",
        }
        alias_lookup = {
            "Lucro Líquido Período Acumulado": "Lucro Líquido Período",
        }
        entries = []
        for label in ordered_labels:
            lookup = alias_lookup.get(label, label)
            base_item = payload_map.get(lookup, {})
            sources = base_item.get("sources_new") or []
            entries.append({
                "label": label,
                "sources": sources,
                "concept": str(base_item.get("concept") or "").strip(),
                "original_label": sources[0] if sources else lookup,
                "is_child": label in child_labels,
            })

        entries.extend([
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
        ])
        return entries

    def find_column(df, source_name: str):
        if source_name in df.columns:
            return source_name
        target = source_name.strip().lower()
        for col in df.columns:
            if str(col).strip().lower() == target:
                return col
        for col in df.columns:
            if target in str(col).strip().lower():
                return col
        return None

    def coerce_numeric(series: pd.Series) -> pd.Series:
        if series is None:
            return series
        if series.dtype == object:
            cleaned = (
                series.astype(str)
                .str.replace(".", "", regex=False)
                .str.replace(",", ".", regex=False)
            )
            return pd.to_numeric(cleaned, errors="coerce")
        return pd.to_numeric(series, errors="coerce")

    def detectar_colunas_basicas(df: pd.DataFrame):
        col_periodo = None
        for candidato in ["Período", "Periodo", "PERIODO", "PERÍODO"]:
            if candidato in df.columns:
                col_periodo = candidato
                break
        if col_periodo is None:
            for col in df.columns:
                if "period" in str(col).lower():
                    col_periodo = col
                    break
        col_inst = None
        for candidato in ["Instituição", "Instituicao", "INSTITUICAO", "INSTITUIÇÃO"]:
            if candidato in df.columns:
                col_inst = candidato
                break
        if col_inst is None:
            for col in df.columns:
                if "institu" in str(col).lower():
                    col_inst = col
                    break
        col_cod = None
        for candidato in ["CodInst", "CODINST", "codinst"]:
            if candidato in df.columns:
                col_cod = candidato
                break
        return col_periodo, col_inst, col_cod

    def parse_periodo(periodo_val):
        if periodo_val is None:
            return None, None
        texto = str(periodo_val).strip()
        if "/" in texto:
            partes = texto.split("/")
            if len(partes) >= 2 and partes[0].isdigit() and partes[1].isdigit():
                parte1 = int(partes[0])
                ano = int(partes[1])
                if 1 <= parte1 <= 4:
                    mes = {1: 3, 2: 6, 3: 9, 4: 12}.get(parte1)
                else:
                    mes = parte1
                return ano, mes
        if texto.isdigit():
            if len(texto) == 6:
                return int(texto[:4]), int(texto[4:])
            if len(texto) == 8:
                return int(texto[:4]), int(texto[4:6])
        return None, None

    def extrair_ano_mes_periodo(serie_periodo: pd.Series) -> pd.DataFrame:
        parsed = serie_periodo.apply(parse_periodo)
        return pd.DataFrame(parsed.tolist(), columns=["ano", "mes"], index=serie_periodo.index)

    def compute_ytd_irregular(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df.copy()
        out = df.copy()
        out[["ano", "mes"]] = extrair_ano_mes_periodo(out["Periodo"])
        out = out.sort_values(["Instituicao", "Label", "ano", "mes", "Periodo"], na_position="last")
        out["ytd"] = out["valor"]
        mask = out["mes"].isin([9, 12])
        if mask.any():
            prev = (
                out[out["mes"] == 6][["Instituicao", "Label", "ano", "ytd"]]
                .rename(columns={"ytd": "ytd_jun"})
                .drop_duplicates(subset=["Instituicao", "Label", "ano"], keep="last")
            )
            out = out.merge(prev, on=["Instituicao", "Label", "ano"], how="left")
            out.loc[mask, "ytd"] = out.loc[mask, "valor"] + out.loc[mask, "ytd_jun"].fillna(0)
            out = out.drop(columns=["ytd_jun"])
        return out

    def anualizar_ytd_por_mes(df: pd.DataFrame, labels: list[str]) -> pd.DataFrame:
        if df.empty:
            return df.copy()
        out = df.copy()
        mask = out["Label"].isin(labels) & out["mes"].notna() & (out["mes"] > 0)
        out.loc[mask, "ytd"] = out.loc[mask, "ytd"] * (12 / out.loc[mask, "mes"])
        return out

    def compute_yoy(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df.copy()
        prev = df[["Instituicao", "Label", "ano", "mes", "ytd"]].copy()
        prev["ano"] = prev["ano"] + 1
        prev = prev.rename(columns={"ytd": "ytd_prev"})
        df = df.merge(prev, on=["Instituicao", "Label", "mes", "ano"], how="left")
        df["yoy"] = (df["ytd"] / df["ytd_prev"]) - 1
        df.loc[df["ytd_prev"].isna() | (df["ytd_prev"] == 0), "yoy"] = np.nan
        return df.drop(columns=["ytd_prev"])

    def formatar_valor_br(valor, decimais=0):
        if pd.isna(valor) or valor is None:
            return "—"
        try:
            if decimais == 0:
                return f"{valor:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
            return f"{valor:,.{decimais}f}".replace(",", "X").replace(".", ",").replace("X", ".")
        except Exception:
            return "—"

    def formatar_percentual(valor, decimais=1):
        if pd.isna(valor) or valor is None:
            return "—"
        try:
            return f"{valor * 100:.{decimais}f}%".replace(".", ",")
        except Exception:
            return "—"

    def render_table_like_carteira_4966(
        df_linhas: pd.DataFrame,
        entradas: list,
        periodos: list,
        formato_por_label: dict,
        tooltip_por_label: dict,
        tooltip_celula: Optional[dict] = None,
    ):
        html_tabela = """
        <style>
        .carteira-table {width: max-content; max-width: 100%; margin: 10px auto 0 auto; border-collapse: collapse; font-size: 14px; table-layout: auto;}
        .carteira-table th, .carteira-table td {border: 1px solid #ddd; padding: 6px 10px; text-align: right; vertical-align: top;}
        .carteira-table th {background-color: #f5f5f5; font-weight: 600;}
        .carteira-table td:first-child {text-align: left; font-weight: 500; white-space: nowrap; width: 1%; padding-right: 8px;}
        .carteira-table thead tr:first-child th {background-color: #111111; color: white; text-align: center;}
        .carteira-table thead tr:nth-child(2) th {background-color: #6E6E6E; color: white;}
        .dre-info {font-size: 12px; color: #666; margin-left: 6px; cursor: help;}
        .dre-cell.has-tip {position: relative; cursor: help;}
        .dre-cell .tip-text {display: none; position: absolute; bottom: 100%; left: 50%; transform: translateX(-50%); background: #333; color: #fff; padding: 8px 10px; border-radius: 4px; font-size: 11px; white-space: normal; z-index: 9999; min-width: 220px; max-width: 360px; text-align: left; box-shadow: 0 2px 8px rgba(0,0,0,0.25); pointer-events: none; line-height: 1.5;}
        .dre-cell.has-tip:hover .tip-text {display: block;}
        .dre-subitem {font-size: 12px;}
        .dre-subitem td:first-child {padding-left: 18px;}
        .dre-negative {color: #7a1e2b; font-weight: 600;}
        .dre-delta-up {color: #28a745; margin-left: 4px; font-weight: 600;}
        .dre-delta-down {color: #dc3545; margin-left: 4px; font-weight: 600;}
        </style>
        <div style="width:100%;overflow-x:auto;"><table class="carteira-table"><thead><tr><th rowspan="2">Item</th>
        """
        for periodo in periodos:
            html_tabela += f'<th>{periodo}</th>'
        html_tabela += "</tr><tr>" + "".join(["<th>YTD</th>" for _ in periodos]) + "</tr></thead><tbody>"
        for entry in entradas:
            label = entry["label"]
            label_exib = entry.get("label_exib", label)
            tooltip = tooltip_por_label.get(label, "")
            if tooltip:
                tip_html = _html_mod.escape(str(tooltip)).replace("\n", "<br>")
                info_html = f'<span class="dre-info">ⓘ</span><span class="tip-text tip-main">{tip_html}</span>'
            else:
                info_html = ""
            row_class = "dre-subitem" if entry.get("is_child") else ""
            label_cell_class = "dre-cell has-tip" if tooltip else "dre-cell"
            html_tabela += f'<tr class="{row_class}"><td class="{label_cell_class}">{label_exib} {info_html}</td>'
            linha = df_linhas[df_linhas["Label"] == label]
            for periodo in periodos:
                cell = linha[linha["PeriodoExib"] == periodo]
                if not cell.empty:
                    ytd_val = cell["ytd"].iloc[0]
                    yoy_val = pd.to_numeric(cell["yoy"].iloc[0], errors="coerce")
                else:
                    ytd_val = pd.NA
                    yoy_val = pd.NA
                formato = formato_por_label.get(label, "num")
                if formato == "pct":
                    ytd_fmt = formatar_percentual(ytd_val, decimais=2)
                    ytd_neg = False
                else:
                    ytd_fmt = formatar_valor_br(ytd_val)
                    ytd_neg = pd.notna(ytd_val) and ytd_val < 0
                ytd_span = f'<span class="dre-negative">{ytd_fmt}</span>' if ytd_neg else ytd_fmt
                marcador = ''
                if pd.notna(yoy_val):
                    if yoy_val > 0:
                        marcador = '<span class="dre-delta-up">▲</span>'
                    elif yoy_val < 0:
                        marcador = '<span class="dre-delta-down">▼</span>'
                tip_celula = (tooltip_celula or {}).get((label, periodo), '') if tooltip_celula else ''
                if tip_celula:
                    tip_celula_html = _html_mod.escape(str(tip_celula)).replace("\n", "<br>")
                    html_tabela += f'<td class="dre-cell has-tip">{ytd_span}{marcador}<span class="tip-text">{tip_celula_html}</span></td>'
                else:
                    html_tabela += f'<td>{ytd_span}{marcador}</td>'
            html_tabela += "</tr>"
        html_tabela += "</tbody></table></div>"
        st.markdown(html_tabela, unsafe_allow_html=True)

    def _agrupar_instituicoes(df_raw: pd.DataFrame, codinsts: list[int], nome_visao: str) -> pd.DataFrame:
        if df_raw is None or df_raw.empty:
            return pd.DataFrame()
        if "CodInst" not in df_raw.columns:
            return pd.DataFrame()
        codinsts_norm = {int(str(c)) for c in codinsts}
        recorte = df_raw[df_raw["CodInst"].astype(str).str.extract(r"(\d+)")[0].fillna("0").astype(int).isin(codinsts_norm)].copy()
        if recorte.empty:
            return recorte
        if len(codinsts_norm) == 1:
            return recorte
        col_periodo = find_column(recorte, "Período") or find_column(recorte, "Periodo")
        col_inst = find_column(recorte, "Instituição") or find_column(recorte, "Instituicao")
        if not col_periodo or not col_inst:
            return pd.DataFrame()
        base = recorte[[col_periodo]].copy()
        numeric_cols = []
        for col in recorte.columns:
            if col in {"CodInst", col_periodo, col_inst}:
                continue
            serie = coerce_numeric(recorte[col])
            if serie.notna().any():
                base[col] = serie
                numeric_cols.append(col)
        if not numeric_cols:
            return pd.DataFrame()
        agrupado = base.groupby(col_periodo, as_index=False).sum(min_count=1)
        agrupado.insert(0, "CodInst", -1)
        agrupado.insert(1, "Instituição", nome_visao)
        agrupado = agrupado.rename(columns={col_periodo: "Período"})
        return agrupado

    def _build_dre_base_from_df(df_dre_raw: pd.DataFrame) -> tuple[pd.DataFrame, str, pd.DataFrame, pd.DataFrame]:
        if df_dre_raw is None or df_dre_raw.empty:
            return pd.DataFrame(), "Sem dados DRE para a visão selecionada.", pd.DataFrame(), pd.DataFrame()
        col_periodo, col_inst, col_cod = detectar_colunas_basicas(df_dre_raw)
        if col_periodo is None:
            return pd.DataFrame(), "Coluna de período não encontrada nos dados DRE.", pd.DataFrame(), pd.DataFrame()
        mapping_entries = load_dre_mapping_individual()
        if not mapping_entries:
            return pd.DataFrame(), "Mapeamento DRE não encontrado ou vazio.", pd.DataFrame(), pd.DataFrame()
        colunas_necessarias = {col_periodo}
        if col_inst:
            colunas_necessarias.add(col_inst)
        if col_cod:
            colunas_necessarias.add(col_cod)
        fonte_para_coluna = {}
        for entry in mapping_entries:
            for fonte in entry.get("sources", []):
                if fonte in fonte_para_coluna:
                    continue
                col_encontrada = find_column(df_dre_raw, fonte)
                if col_encontrada:
                    fonte_para_coluna[fonte] = col_encontrada
                    colunas_necessarias.add(col_encontrada)
        colunas_necessarias = [c for c in df_dre_raw.columns if c in colunas_necessarias]
        df_base = df_dre_raw[colunas_necessarias].copy() if colunas_necessarias else df_dre_raw.copy()
        if col_inst is None:
            df_base["Instituicao"] = df_base.get("CodInst", "Instituição")
        else:
            df_base = df_base.rename(columns={col_inst: "Instituicao"})
        if col_cod and col_cod in df_base.columns:
            df_base = df_base.rename(columns={col_cod: "CodInst"})
        df_base = df_base.rename(columns={col_periodo: "Periodo"})
        df_base[["ano", "mes"]] = extrair_ano_mes_periodo(df_base["Periodo"])
        df_new = df_base[df_base["ano"].fillna(0) >= (DRE_ANO_EXIBICAO_INICIAL - 1)].copy()
        numericas = {col: coerce_numeric(df_new[col]) for col in set(fonte_para_coluna.values())}
        df_values = []
        for entry in mapping_entries:
            if entry.get("derived_metric"):
                continue
            colunas = [fonte_para_coluna[f] for f in normalize_sources(entry.get("sources", [])) if f in fonte_para_coluna]
            if not colunas:
                continue
            valores = pd.concat([numericas[col] for col in colunas], axis=1).sum(axis=1, min_count=1)
            cols_saida = [c for c in ["CodInst", "Instituicao", "Periodo"] if c in df_new.columns]
            df_entry = df_new[cols_saida].copy()
            df_entry["Label"] = entry["label"]
            df_entry["valor"] = valores
            df_values.append(df_entry)
        if not df_values:
            return pd.DataFrame(), "Nenhuma linha DRE foi encontrada com o mapeamento atual.", df_base, pd.DataFrame()
        df_valores = pd.concat(df_values, ignore_index=True)
        if "CodInst" not in df_valores.columns:
            df_valores["CodInst"] = pd.NA
        df_ytd = compute_ytd_irregular(df_valores)
        df_ytd = anualizar_ytd_por_mes(df_ytd, ["Resultado de Intermediação Financeira Bruto"])
        df_ytd = compute_yoy(df_ytd)
        df_ytd["PeriodoExib"] = df_ytd["Periodo"].apply(periodo_para_exibicao)
        return df_ytd, None, df_base, df_valores

    df_dre_individual_raw, dre_msg = load_dre_individual_data()
    df_principal_individual_raw, principal_msg = load_principal_individual_data()
    if df_dre_individual_raw is None or df_dre_individual_raw.empty:
        detalhe = f" ({dre_msg})" if dre_msg else ""
        st.warning(f"Dados DRE individual não disponíveis no cache. Atualize 'dre_individual' e 'principal_individual' no menu 'Atualizar Base'.{detalhe}")
        st.stop()

    if df_principal_individual_raw.empty:
        detalhe = f" ({principal_msg})" if principal_msg else ""
        st.warning(f"Dados do resumo individual não disponíveis no cache. Atualize 'principal_individual' no menu 'Atualizar Base'.{detalhe}")
        st.stop()

    df_dre_individual_raw = df_dre_individual_raw.copy()
    df_principal_individual_raw = df_principal_individual_raw.copy()
    col_periodo_dre, col_inst_dre, col_cod_dre = detectar_colunas_basicas(df_dre_individual_raw)
    col_periodo_pr, col_inst_pr, col_cod_pr = detectar_colunas_basicas(df_principal_individual_raw)
    if not col_cod_dre or not col_periodo_dre or not col_inst_dre:
        st.warning("O cache dre_individual precisa conter CodInst, Instituição e Período para esta aba.")
        st.stop()
    if not col_cod_pr or not col_periodo_pr or not col_inst_pr:
        st.warning("O cache principal_individual precisa conter CodInst, Instituição e Período para esta aba.")
        st.stop()

    df_dre_individual_raw = df_dre_individual_raw.rename(columns={col_cod_dre: "CodInst", col_inst_dre: "Instituição", col_periodo_dre: "Período"})
    df_principal_individual_raw = df_principal_individual_raw.rename(columns={col_cod_pr: "CodInst", col_inst_pr: "Instituição", col_periodo_pr: "Período"})
    df_dre_individual_raw["CodInst"] = pd.to_numeric(df_dre_individual_raw["CodInst"], errors="coerce").astype("Int64")
    df_principal_individual_raw["CodInst"] = pd.to_numeric(df_principal_individual_raw["CodInst"], errors="coerce").astype("Int64")
    df_dre_individual_raw["Instituição"] = df_dre_individual_raw["Instituição"].astype(str).str.strip()
    df_principal_individual_raw["Instituição"] = df_principal_individual_raw["Instituição"].astype(str).str.strip()
    df_dre_individual_raw[["ano", "mes"]] = extrair_ano_mes_periodo(df_dre_individual_raw["Período"])
    df_principal_individual_raw[["ano", "mes"]] = extrair_ano_mes_periodo(df_principal_individual_raw["Período"])

    _dict_aliases_dre = st.session_state.get('dict_aliases', {})
    def _alias_instituicao_dre(nome):
        if pd.isna(nome):
            return nome
        nome_str = str(nome).strip()
        if not _dict_aliases_dre:
            return nome_str
        nome_norm = normalizar_nome_instituicao(nome_str)
        return _dict_aliases_dre.get(nome_str, _dict_aliases_dre.get(nome_norm, nome_str))

    catalogo = (
        df_dre_individual_raw[["CodInst", "Instituição"]]
        .dropna(subset=["CodInst"])
        .drop_duplicates(subset=["CodInst", "Instituição"])
        .sort_values(["Instituição", "CodInst"])
    )
    catalogo["CodInst"] = catalogo["CodInst"].astype(int)
    catalogo["InstituicaoExib"] = catalogo["Instituição"].apply(_alias_instituicao_dre)
    catalogo = catalogo.sort_values(["InstituicaoExib", "CodInst"])
    instituicoes_disponiveis = [
        {
            "codinst": int(row.CodInst),
            "nome": str(row.Instituição),
            "nome_exib": str(row.InstituicaoExib),
        }
        for row in catalogo.itertuples(index=False)
    ]
    labels_instituicoes = [
        f"{item['nome_exib']} [{item['codinst']}]"
        for item in instituicoes_disponiveis
    ]
    mapa_label_instituicao = {
        label: item for label, item in zip(labels_instituicoes, instituicoes_disponiveis)
    }
    default_labels = labels_instituicoes[:1]
    selecionadas_labels = st.multiselect(
        "Instituições individuais",
        options=labels_instituicoes,
        default=default_labels,
        key="dre_individual_instituicoes",
    )
    if not selecionadas_labels:
        st.warning("Selecione ao menos uma instituição individual.")
        st.stop()

    codinsts_selecionados = [mapa_label_instituicao[label]["codinst"] for label in selecionadas_labels]
    recorte_anos = df_dre_individual_raw[df_dre_individual_raw["CodInst"].isin(codinsts_selecionados)].copy()
    anos_disponiveis = sorted([ano for ano in recorte_anos["ano"].dropna().astype(int).unique().tolist() if ano >= DRE_ANO_EXIBICAO_INICIAL])
    if not anos_disponiveis:
        st.warning("Não há anos publicados para as instituições selecionadas.")
        st.stop()

    visoes = ["Soma das Partes"] + selecionadas_labels
    col_ano, col_visao, col_base = st.columns([1, 2, 1])
    with col_ano:
        ano_selecionado = st.selectbox("Ano", anos_disponiveis[::-1], index=0, key="dre_individual_ano")
    with col_visao:
        visao_sel = st.selectbox("Visão exibida", options=visoes, index=0, key="dre_individual_visao")
    with col_base:
        base_comparacao = st.selectbox(
            "Base lucro",
            ["Lucro Líquido Acumulado", "Lucro Líquido Trimestral"],
            index=0,
            key="dre_individual_base_comparacao_lucro",
        )

    if visao_sel == "Soma das Partes":
        nome_visao = "Soma das Partes — Seleção Atual"
        df_dre_visao = _agrupar_instituicoes(df_dre_individual_raw, codinsts_selecionados, nome_visao)
        df_principal_visao = _agrupar_instituicoes(df_principal_individual_raw, codinsts_selecionados, nome_visao)
        st.caption(f"Agregando {len(codinsts_selecionados)} instituições individuais selecionadas.")
    else:
        inst_sel = mapa_label_instituicao[visao_sel]
        nome_visao = inst_sel["nome_exib"]
        cod_sel = inst_sel["codinst"]
        df_dre_visao = df_dre_individual_raw[df_dre_individual_raw["CodInst"] == cod_sel].copy()
        df_principal_visao = df_principal_individual_raw[df_principal_individual_raw["CodInst"] == cod_sel].copy()
        st.caption(f"Instituição individual: {inst_sel['nome']} (CodInst {cod_sel}).")

    df_ytd_base, dre_msg_visao, df_base, df_valores = _build_dre_base_from_df(df_dre_visao)
    if df_ytd_base.empty:
        detalhe = f" ({dre_msg_visao})" if dre_msg_visao else ""
        st.warning(f"Não foi possível montar a DRE para a visão selecionada.{detalhe}")
        st.stop()

    col_den_dre = "Captação" if "Captação" in df_principal_visao.columns else ("Captações" if "Captações" in df_principal_visao.columns else None)
    label_desp_capt_dre = _label_desp_captacao_por_denominador(col_den_dre)
    aliases_desp_capt_dre = _aliases_metrica_desp_captacao(label_desp_capt_dre)

    mapping_entries = load_dre_mapping_individual()
    for _entry in mapping_entries:
        if _entry.get("label") in aliases_desp_capt_dre:
            _entry["label"] = label_desp_capt_dre
        if _entry.get("derived_metric") in aliases_desp_capt_dre:
            _entry["derived_metric"] = label_desp_capt_dre
        if _entry.get("concept") == "Desp. Captação anualizada dividida por Captações.":
            _entry["concept"] = f"{label_desp_capt_dre}."
    _labels_ratio_dre = {
        "Desp PDD / Resultado Intermediação Fin. Bruto",
        label_desp_capt_dre,
    }
    mapping_entries_ordenado = [e for e in mapping_entries if e.get("label") not in _labels_ratio_dre] + [e for e in mapping_entries if e.get("label") in _labels_ratio_dre]
    for _entry in mapping_entries_ordenado:
        if _entry.get("label") in _labels_ratio_dre:
            _entry["is_ratio_footer"] = True
    formato_por_label = {entry["label"]: entry.get("format", "num") for entry in mapping_entries_ordenado}
    dre_cosif_map = load_dre_cosif_mapping()
    cosif_desc_pdf_map = load_cosif_pdf_description_map()
    tooltip_por_label = {}
    entradas_com_label = []
    for entry in mapping_entries_ordenado:
        fonte_original = entry.get("original_label")
        fontes = [fonte_original] if fonte_original else entry.get("sources", [])
        fontes_fmt = ", ".join([f for f in fontes if f])
        tooltip_parts = []
        if entry.get("concept"):
            tooltip_parts.append(entry["concept"])
        if entry.get("derived_metric"):
            formula = DERIVED_METRICS_FORMULAS.get(entry["label"])
            if formula:
                tooltip_parts.append(f"Fórmula: {formula}")
        if fontes_fmt:
            tooltip_parts.append(f"Denominação IFData: {fontes_fmt}")
            tooltip_parts.append(f"Fontes: {fontes_fmt}")
        cosif_info = dre_cosif_map.get(entry["label"])
        if cosif_info:
            if cosif_info.get("ifdata_label"):
                tooltip_parts.append(f"IFData (reconciliação): {cosif_info['ifdata_label']}")
            depara = cosif_info.get("depara") or []
            if depara:
                tooltip_parts.append("De-para COSIF (conta → descrição):")
                for item_depara in depara:
                    conta = str(item_depara.get("account") or "").strip()
                    desc = str(item_depara.get("description") or "").strip()
                    desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                    desc_final = desc_pdf or desc
                    if conta and desc_final:
                        tooltip_parts.append(f"[{conta}] {desc_final}")
                    elif conta:
                        tooltip_parts.append(f"[{conta}]")
            if cosif_info.get("formula"):
                tooltip_parts.append(cosif_info["formula"])
            if cosif_info.get("status"):
                tooltip_parts.append(f"Status do mapeamento: {cosif_info['status']}")
        tooltip_por_label[entry["label"]] = "\n".join(tooltip_parts)
        entrada_copy = entry.copy()
        label_exib = entry["label"]
        if (
            entry.get("label") == "Lucro Líquido Período Acumulado"
            and base_comparacao == "Lucro Líquido Trimestral"
        ):
            label_exib = "Lucro Líquido Trimestral"
            tooltip_por_label[entry["label"]] = (
                (tooltip_por_label.get(entry["label"], "") + "\n").strip()
                + "Exibição trimestral (Rel. 4): Lucro Líquido (aa) = (x) + (y) + (z)."
            ).strip()
        entrada_copy["label_exib"] = label_exib
        entradas_com_label.append(entrada_copy)

    df_filtrado = df_ytd_base[df_ytd_base["ano"] == int(ano_selecionado)].copy()
    if df_filtrado.empty:
        st.warning("Não há dados DRE para o ano selecionado.")
        st.stop()
    df_filtrado_base = df_filtrado.copy()
    lucro_label_dre = "Lucro Líquido Período Acumulado"
    usar_lucro_trimestral = base_comparacao == "Lucro Líquido Trimestral"

    tooltip_celula = {}
    try:
        df_derived_view, _ = build_derived_metrics(df_dre_visao.copy(), df_principal_visao.copy())
    except Exception:
        df_derived_view = pd.DataFrame()
    if not df_derived_view.empty:
        df_derived_view = df_derived_view.rename(columns={"Métrica": "Label", "Valor": "valor", "Instituição": "Instituicao", "Período": "Periodo"})
        df_derived_view["Label"] = df_derived_view["Label"].where(
            ~df_derived_view["Label"].isin(aliases_desp_capt_dre),
            label_desp_capt_dre,
        )
        df_derived_view["Periodo"] = df_derived_view["Periodo"].astype(str)
        df_derived_view[["ano", "mes"]] = extrair_ano_mes_periodo(df_derived_view["Periodo"])
        df_derived_view["ytd"] = pd.to_numeric(df_derived_view["valor"], errors="coerce")
        df_derived_view = compute_yoy(df_derived_view)
        df_derived_view["PeriodoExib"] = df_derived_view["Periodo"].apply(periodo_para_exibicao)
        df_derived_view = (
            df_derived_view[df_derived_view["ano"] == int(ano_selecionado)]
            .sort_values(["Label", "ano", "mes", "Periodo"], na_position="last")
            .drop_duplicates(subset=["Label", "Periodo"], keep="last")
        )
        df_filtrado = pd.concat([df_filtrado, df_derived_view], ignore_index=True)

        if not df_base.empty:
            _df_calc_base = df_base[df_base["ano"] == int(ano_selecionado)].copy()
            if not _df_calc_base.empty:
                _df_calc_base["Periodo"] = _df_calc_base["Periodo"].astype(str)
                _df_calc_base["PeriodoExib"] = _df_calc_base["Periodo"].apply(periodo_para_exibicao)
                _colunas_calculo = [
                    "Resultado com Perda Esperada (f)",
                    "Rendas de Operações de Crédito (c)",
                    "Rendas de Arrendamento Financeiro (d)",
                    "Rendas de Outras Operações com Características de Concessão de Crédito (e)",
                    "Rendas de Aplicações Interfinanceiras de Liquidez (a)",
                    "Rendas de Títulos e Valores Mobiliários (b)",
                    "Despesas de Captações (g)",
                ]
                for _col in [c for c in _colunas_calculo if c in _df_calc_base.columns]:
                    _df_calc_base[_col] = pd.to_numeric(_df_calc_base[_col], errors="coerce")
                df_principal_calc = df_principal_visao.copy()
                col_den_calc = "Captações" if "Captações" in df_principal_calc.columns else ("Captação" if "Captação" in df_principal_calc.columns else None)
                if col_den_calc:
                    df_principal_calc[col_den_calc] = pd.to_numeric(df_principal_calc[col_den_calc], errors="coerce")
                def _fmt_mm_tip(_v):
                    if pd.isna(_v):
                        return "—"
                    return formatar_valor_br(_v)
                for _, _r in _df_calc_base.iterrows():
                    _periodo_exib = _r.get("PeriodoExib")
                    if not _periodo_exib:
                        continue
                    _mes_periodo = _r.get("mes", pd.NA)
                    _mes_periodo = int(_mes_periodo) if pd.notna(_mes_periodo) and _mes_periodo else None
                    _fator_anual = (12 / _mes_periodo) if _mes_periodo else None
                    _desp_pdd = pd.to_numeric(_r.get("Resultado com Perda Esperada (f)"), errors="coerce")
                    _rec_cred = pd.to_numeric(_r.get("Rendas de Operações de Crédito (c)"), errors="coerce")
                    _rec_arr = pd.to_numeric(_r.get("Rendas de Arrendamento Financeiro (d)"), errors="coerce")
                    _rec_out = pd.to_numeric(_r.get("Rendas de Outras Operações com Características de Concessão de Crédito (e)"), errors="coerce")
                    _rec_liq = pd.to_numeric(_r.get("Rendas de Aplicações Interfinanceiras de Liquidez (a)"), errors="coerce")
                    _rec_tvm = pd.to_numeric(_r.get("Rendas de Títulos e Valores Mobiliários (b)"), errors="coerce")
                    _desp_capt_periodo = pd.to_numeric(_r.get("Despesas de Captações (g)"), errors="coerce")
                    _desp_capt = _desp_capt_periodo
                    _desp_capt_jun = pd.NA
                    if _mes_periodo in (9, 12):
                        _jun_series = pd.to_numeric(_df_calc_base.loc[_df_calc_base["mes"] == 6, "Despesas de Captações (g)"], errors="coerce")
                        _desp_capt_jun = _jun_series.iloc[-1] if not _jun_series.empty else pd.NA
                        if pd.notna(_desp_capt_jun) and pd.notna(_desp_capt_periodo):
                            _desp_capt = _desp_capt_jun + _desp_capt_periodo
                    _interm = _rec_liq + _rec_tvm + _rec_cred + _rec_arr + _rec_out if all(pd.notna(v) for v in [_rec_liq, _rec_tvm, _rec_cred, _rec_arr, _rec_out]) else pd.NA
                    _desp_capt_anual = _desp_capt * _fator_anual if pd.notna(_desp_capt) and _fator_anual else pd.NA
                    _cap = pd.NA
                    _per = str(_r.get("Periodo") or "").strip()
                    if _per and not df_principal_calc.empty:
                        _m_cap = df_principal_calc[df_principal_calc["Período"].astype(str) == _per]
                        if not _m_cap.empty and col_den_calc in _m_cap.columns:
                            _cap = _m_cap[col_den_calc].iloc[0]
                    _ratio_pdd_interm = (_desp_pdd / _interm) if pd.notna(_desp_pdd) and pd.notna(_interm) and _interm != 0 else pd.NA
                    _ratio_capt = (_desp_capt_anual / _cap) if pd.notna(_desp_capt_anual) and pd.notna(_cap) and _cap != 0 else pd.NA
                    tooltip_celula[("Desp PDD / Resultado Intermediação Fin. Bruto", _periodo_exib)] = (
                        f"Memória de cálculo\n"
                        f"Desp. PDD: {_fmt_mm_tip(_desp_pdd)}\n"
                        f"Resultado Interm. Fin. Bruto = Rec. AIL ({_fmt_mm_tip(_rec_liq)}) + Rec. TVM ({_fmt_mm_tip(_rec_tvm)}) + Rec. Crédito ({_fmt_mm_tip(_rec_cred)}) + Rec. Arrendamento ({_fmt_mm_tip(_rec_arr)}) + Rec. Outras Op. Crédito ({_fmt_mm_tip(_rec_out)}) = {_fmt_mm_tip(_interm)}\n"
                        f"Desp PDD / Resultado Interm. Fin. Bruto = {_fmt_mm_tip(_desp_pdd)} ÷ {_fmt_mm_tip(_interm)} = {formatar_percentual(_ratio_pdd_interm, decimais=2)}"
                    )
                    _fator_txt = f"12/{_mes_periodo}" if _mes_periodo else "12/mes"
                    _desp_capt_memoria = _fmt_mm_tip(_desp_capt)
                    if _mes_periodo in (9, 12):
                        _desp_capt_memoria = f"{_fmt_mm_tip(_desp_capt_jun)} + {_fmt_mm_tip(_desp_capt_periodo)} = {_fmt_mm_tip(_desp_capt)}"
                    tooltip_celula[(label_desp_capt_dre, _periodo_exib)] = (
                        f"Memória de cálculo\n"
                        f"Desp. Captação (YTD): {_desp_capt_memoria}\n"
                        f"Desp. Captação anualizada = {_fmt_mm_tip(_desp_capt)} × ({_fator_txt}) = {_fmt_mm_tip(_desp_capt_anual)}\n"
                        f"Volume captação: {_fmt_mm_tip(_cap)}\n"
                        f"{label_desp_capt_dre} = {_fmt_mm_tip(_desp_capt_anual)} ÷ {_fmt_mm_tip(_cap)} = {formatar_percentual(_ratio_capt, decimais=2)}"
                    )

    if usar_lucro_trimestral:
        df_filtrado = _aplicar_lucro_trimestral_dre(df_filtrado, label_lucro=lucro_label_dre)

    meses_com_publicacao = (
        df_filtrado_base.loc[df_filtrado_base["ytd"].notna(), "mes"]
        .dropna()
        .astype(int)
        .unique()
        .tolist()
    )
    if int(ano_selecionado) == DRE_ANO_EXIBICAO_INICIAL:
        meses_com_publicacao = [m for m in meses_com_publicacao if m >= DRE_MES_EXIBICAO_INICIAL]
    meses_ordenados = sorted([m for m in meses_com_publicacao if m in [3, 6, 9, 12]], reverse=True)
    periodos_disponiveis = [periodo_para_exibicao(f"{int(mes/3)}/{ano_selecionado}") for mes in meses_ordenados]
    if not periodos_disponiveis:
        st.warning("Não há períodos publicados para os filtros selecionados.")
        st.stop()

    render_table_like_carteira_4966(df_filtrado, entradas_com_label, periodos_disponiveis, formato_por_label, tooltip_por_label, tooltip_celula)

    st.markdown("#### Exportar DRE Individual (layout da tabela)")
    DRE_GLOSSARIO_LABEL_ALIAS = {"Lucro Líquido Período Acumulado": "Lucro Líquido Período"}
    def _montar_glossario_export_rows():
        rows = []
        mapa_entries = {e.get("label"): e for e in mapping_entries_ordenado if e.get("label")}
        all_accounts = []
        for entry in mapping_entries_ordenado:
            label_export = entry["label"]
            label_lookup = DRE_GLOSSARIO_LABEL_ALIAS.get(label_export, label_export)
            cosif_info = dre_cosif_map.get(label_lookup, {})
            for item_depara in (cosif_info.get("depara") or []):
                conta = str(item_depara.get("account") or "").strip()
                if conta:
                    all_accounts.append(conta)
        cosif_metadata_map = load_cosif_metadata_batch_cached(tuple(sorted(set(all_accounts))))
        for ordem, entry in enumerate(mapping_entries_ordenado, start=1):
            label_export = entry["label"]
            label_lookup = DRE_GLOSSARIO_LABEL_ALIAS.get(label_export, label_export)
            cosif_info = dre_cosif_map.get(label_lookup, {})
            depara = cosif_info.get("depara") or []
            contas = []
            descricoes = []
            for item_depara in depara:
                conta = str(item_depara.get("account") or "").strip()
                desc = str(item_depara.get("description") or "").strip()
                desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                desc_final = desc_pdf or desc
                if conta:
                    contas.append(f"[{conta}]")
                if desc_final:
                    descricoes.append(desc_final)
            ifdata_ref = str(cosif_info.get("ifdata_label") or "").strip() or str(entry.get("original_label") or "").strip() or "N/D"
            nivel = "Principal"
            if entry.get("is_child"):
                nivel = "Filho"
            elif entry.get("is_ratio_footer"):
                nivel = "Rodapé (ratio)"
            status_mapeamento = str(cosif_info.get("status") or "").strip() or ("mapeado" if depara else "não mapeado")
            rows.append({
                "Ordem": ordem,
                "Nível": nivel,
                "Linha DRE": label_export,
                "Referência IFData": ifdata_ref,
                "Contas COSIF": " | ".join(contas) if contas else "N/D",
                "Descrição COSIF": " | ".join(descricoes) if descricoes else "N/D",
                "Fórmula COSIF": str(cosif_info.get("formula") or "").strip() or "N/D",
                "Título": "",
                "Função": "",
                "Base normativa": "",
                "Status Mapeamento": status_mapeamento,
            })
            for item_depara in depara:
                conta = str(item_depara.get("account") or "").strip()
                if not conta:
                    continue
                desc = str(item_depara.get("description") or "").strip()
                desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                desc_final = desc_pdf or desc
                meta = cosif_metadata_map.get(normalize_cosif_code_digits(conta), {}) if cosif_metadata_map else {}
                conta_cosif_formatada = ""
                try:
                    conta_cosif_formatada = ifdata_to_cosif_code(conta)
                except Exception:
                    conta_cosif_formatada = ""
                rows.append({
                    "Ordem": ordem,
                    "Nível": "Filho COSIF",
                    "Linha DRE": f"↳ [{conta}]",
                    "Referência IFData": ifdata_ref,
                    "Contas COSIF": f"[{conta}]" + (f" ({conta_cosif_formatada})" if conta_cosif_formatada else ""),
                    "Descrição COSIF": desc_final or "N/D",
                    "Fórmula COSIF": "N/D",
                    "Título": str(meta.get("titulo") or "").strip() or (desc_final or "N/D"),
                    "Função": str(meta.get("funcao") or "").strip() or "N/D",
                    "Base normativa": str(meta.get("base_normativa") or "").strip(),
                    "Status Mapeamento": "metadata_ok" if str(meta.get("source_status") or "") == "ok" else "metadata_pendente",
                })
        return rows

    buffer_excel = BytesIO()
    with pd.ExcelWriter(buffer_excel, engine="xlsxwriter") as writer:
        workbook = writer.book
        worksheet = workbook.add_worksheet("DRE Individual")
        writer.sheets["DRE Individual"] = worksheet
        fmt_head_dark = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#111111", "align": "center", "valign": "vcenter", "border": 1})
        fmt_head_mid = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#6E6E6E", "align": "center", "valign": "vcenter", "border": 1})
        fmt_item = workbook.add_format({"align": "left", "valign": "vcenter", "border": 1})
        fmt_item_child = workbook.add_format({"align": "left", "valign": "vcenter", "border": 1, "indent": 1})
        fmt_num = workbook.add_format({"align": "right", "valign": "vcenter", "border": 1, "num_format": "#,##0"})
        fmt_pct = workbook.add_format({"align": "right", "valign": "vcenter", "border": 1, "num_format": "0.00%"})
        worksheet.merge_range(0, 0, 1, 0, "Item", fmt_head_dark)
        for idx, periodo in enumerate(periodos_disponiveis):
            col_idx = 1 + idx
            worksheet.write(0, col_idx, periodo, fmt_head_dark)
            worksheet.write(1, col_idx, "YTD", fmt_head_mid)
        row_idx = 2
        for entry in entradas_com_label:
            label = entry["label"]
            worksheet.write(row_idx, 0, entry.get("label_exib", label), fmt_item_child if entry.get("is_child") else fmt_item)
            for idx, periodo in enumerate(periodos_disponiveis):
                cell = df_filtrado[(df_filtrado["Label"] == label) & (df_filtrado["PeriodoExib"] == periodo)]
                valor = pd.NA
                yoy_val = pd.NA
                if not cell.empty:
                    valor = cell["ytd"].iloc[0]
                    yoy_val = pd.to_numeric(cell["yoy"].iloc[0], errors="coerce")
                if pd.isna(valor):
                    worksheet.write_blank(row_idx, 1 + idx, None, fmt_num)
                    continue
                formato = formato_por_label.get(label, "num")
                base_fmt = fmt_pct if formato == "pct" else fmt_num
                if pd.notna(yoy_val):
                    marcador = "▲" if yoy_val > 0 else "▼" if yoy_val < 0 else ""
                    valor_exib = formatar_percentual(valor, decimais=2) if formato == "pct" else formatar_valor_br(valor)
                    worksheet.write(row_idx, 1 + idx, f"{valor_exib} {marcador}".strip(), base_fmt)
                else:
                    worksheet.write_number(row_idx, 1 + idx, float(valor), base_fmt)
            row_idx += 1
        worksheet.set_column(0, 0, 52)
        worksheet.set_column(1, len(periodos_disponiveis), 16)
        worksheet.freeze_panes(2, 1)
        ws_gloss = workbook.add_worksheet("Glossário COSIF")
        writer.sheets["Glossário COSIF"] = ws_gloss
        gloss_headers = ["Ordem", "Nível", "Linha DRE", "Referência IFData", "Contas COSIF", "Descrição COSIF", "Fórmula COSIF", "Título", "Função", "Base normativa", "Status Mapeamento"]
        for col_idx, head in enumerate(gloss_headers):
            ws_gloss.write(0, col_idx, head, fmt_head_dark)
        gloss_rows = _montar_glossario_export_rows()
        for row_idx_gl, row_data in enumerate(gloss_rows, start=1):
            ws_gloss.write_number(row_idx_gl, 0, int(row_data["Ordem"]))
            ws_gloss.write(row_idx_gl, 1, row_data["Nível"])
            ws_gloss.write(row_idx_gl, 2, row_data["Linha DRE"])
            ws_gloss.write(row_idx_gl, 3, row_data["Referência IFData"])
            ws_gloss.write(row_idx_gl, 4, row_data["Contas COSIF"])
            ws_gloss.write(row_idx_gl, 5, row_data["Descrição COSIF"])
            ws_gloss.write(row_idx_gl, 6, row_data["Fórmula COSIF"])
            ws_gloss.write(row_idx_gl, 7, row_data["Título"])
            ws_gloss.write(row_idx_gl, 8, row_data["Função"])
            ws_gloss.write(row_idx_gl, 9, row_data["Base normativa"])
            ws_gloss.write(row_idx_gl, 10, row_data["Status Mapeamento"])
        ws_gloss.set_column(0, 0, 8)
        ws_gloss.set_column(1, 1, 18)
        ws_gloss.set_column(2, 2, 50)
        ws_gloss.set_column(3, 3, 50)
        ws_gloss.set_column(4, 4, 45)
        ws_gloss.set_column(5, 5, 90)
        ws_gloss.set_column(6, 6, 55)
        ws_gloss.set_column(7, 7, 45)
        ws_gloss.set_column(8, 8, 80)
        ws_gloss.set_column(9, 9, 22)
        ws_gloss.set_column(10, 10, 22)
        ws_gloss.freeze_panes(1, 0)
        ws_gloss.autofilter(0, 0, max(1, len(gloss_rows)), len(gloss_headers) - 1)
    buffer_excel.seek(0)
    nome_arquivo = re.sub(r"[^A-Za-z0-9_\-]+", "_", nome_visao)[:80]
    st.download_button(
        label="Download Excel",
        data=buffer_excel,
        file_name=f"DRE_Individual_{nome_arquivo}_{ano_selecionado}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="dre_individual_download_excel"
    )

    with st.expander("Mini-glossário", expanded=False):
        st.markdown(
            f"""
            <div style="font-size: 12px; color: #666; margin-top: 6px;">
                <strong>Base BC (Rel. 4 individual):</strong> a visão de instituições individuais também é tratada aqui em acumulado do ano (YTD), recompondo set/dez com a base de junho quando necessário.<br>
                <strong>Seleção de instituições:</strong> a seleção superior usa diretamente as instituições disponíveis no cache individual, identificadas por nome exibido e CodInst.<br>
                <strong>Soma das Partes:</strong> a visão agregada soma as instituições individuais selecionadas antes do cálculo de YTD/YoY e das métricas derivadas.<br>
                <strong>Cobertura COSIF atual:</strong> {len(dre_cosif_map)} linha(s) com mapeamento explícito no arquivo versionado.<br>
            </div>
            """,
            unsafe_allow_html=True,
        )

elif menu == "__deprecated__Carteira 4.966 (bloco legado DRE-2)":
    # =========================================================================
    # ABA CARTEIRA 4.966 - Classificação de Instrumentos Financeiros (Res. 4.966)
    # =========================================================================

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_dre_individual_data():
        manager = get_cache_manager()
        resultado = manager.carregar("dre_individual")
        if resultado.sucesso and resultado.dados is not None:
            return resultado.dados, None
        return None, resultado.mensagem

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_principal_individual_data():
        manager = get_cache_manager()
        resultado = manager.carregar("principal_individual")
        if resultado.sucesso and resultado.dados is not None:
            return resultado.dados, None
        return pd.DataFrame(), resultado.mensagem

    def normalize_sources(value):
        if value is None:
            return []
        if isinstance(value, list):
            return [v for v in value if isinstance(v, str) and v.strip()]
        if isinstance(value, str):
            parts = [p.strip() for p in value.replace("|", ";").split(";")]
            return [p for p in parts if p]
        return []

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_dre_cosif_mapping():
        caminho = Path("data/dre_cosif_mapping.json")
        if not caminho.exists():
            return {}
        try:
            payload = json.loads(caminho.read_text(encoding="utf-8"))
        except Exception:
            return {}

        mappings = payload.get("mappings", []) if isinstance(payload, dict) else []
        mapa = {}
        for item in mappings:
            if not isinstance(item, dict):
                continue
            label = str(item.get("label") or "").strip()
            if not label:
                continue
            contas = [
                str(c).strip() for c in item.get("cosif_accounts", [])
                if str(c).strip()
            ]
            depara = []
            for linha in item.get("cosif_depara", []) if isinstance(item.get("cosif_depara", []), list) else []:
                if not isinstance(linha, dict):
                    continue
                conta = str(linha.get("account") or "").strip()
                desc = str(linha.get("description") or "").strip()
                if not conta:
                    continue
                depara.append({"account": conta, "description": desc})
            if not depara and contas:
                depara = [{"account": c, "description": ""} for c in contas]
            mapa[label] = {
                "ifdata_label": str(item.get("ifdata_label") or "").strip(),
                "contas": contas,
                "depara": depara,
                "formula": str(item.get("cosif_formula") or "").strip(),
                "status": str(item.get("status") or "").strip(),
                "source": str(item.get("source") or "").strip(),
            }
        return mapa

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_cosif_pdf_description_map():
        try:
            return get_cosif_description_map_cached()
        except Exception:
            return {}

    @st.cache_data(ttl=86400, show_spinner=False)
    def load_cosif_metadata_batch_cached(accounts_tuple):
        try:
            return get_cosif_metadata_for_accounts(list(accounts_tuple), force_refresh=False)
        except Exception:
            return {}

    def load_dre_mapping_individual():
        caminho = Path("data/dre_mapping.json")
        if not caminho.exists():
            return []
        try:
            payload = json.loads(caminho.read_text(encoding="utf-8"))
        except Exception:
            return []

        payload_map = {str(item.get("label") or "").strip(): item for item in payload if isinstance(item, dict)}
        ordered_labels = [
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
        child_labels = {
            "Rec. Aplicações Interfinanceiras Liquidez",
            "Rec. TVMs",
            "Rec. Crédito",
            "Rec. Arrendamento Financeiro",
            "Rec. Outras Operações c/ Características de Crédito",
        }
        alias_lookup = {
            "Lucro Líquido Período Acumulado": "Lucro Líquido Período",
        }
        entries = []
        for label in ordered_labels:
            lookup = alias_lookup.get(label, label)
            base_item = payload_map.get(lookup, {})
            sources = base_item.get("sources_new") or []
            entries.append({
                "label": label,
                "sources": sources,
                "concept": str(base_item.get("concept") or "").strip(),
                "original_label": sources[0] if sources else lookup,
                "is_child": label in child_labels,
            })

        entries.extend([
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
        ])
        return entries

    def find_column(df, source_name: str):
        if source_name in df.columns:
            return source_name
        target = source_name.strip().lower()
        for col in df.columns:
            if str(col).strip().lower() == target:
                return col
        for col in df.columns:
            if target in str(col).strip().lower():
                return col
        return None

    def coerce_numeric(series: pd.Series) -> pd.Series:
        if series is None:
            return series
        if series.dtype == object:
            cleaned = (
                series.astype(str)
                .str.replace(".", "", regex=False)
                .str.replace(",", ".", regex=False)
            )
            return pd.to_numeric(cleaned, errors="coerce")
        return pd.to_numeric(series, errors="coerce")

    def detectar_colunas_basicas(df: pd.DataFrame):
        col_periodo = None
        for candidato in ["Período", "Periodo", "PERIODO", "PERÍODO"]:
            if candidato in df.columns:
                col_periodo = candidato
                break
        if col_periodo is None:
            for col in df.columns:
                if "period" in str(col).lower():
                    col_periodo = col
                    break
        col_inst = None
        for candidato in ["Instituição", "Instituicao", "INSTITUICAO", "INSTITUIÇÃO"]:
            if candidato in df.columns:
                col_inst = candidato
                break
        if col_inst is None:
            for col in df.columns:
                if "institu" in str(col).lower():
                    col_inst = col
                    break
        col_cod = None
        for candidato in ["CodInst", "CODINST", "codinst"]:
            if candidato in df.columns:
                col_cod = candidato
                break
        return col_periodo, col_inst, col_cod

    def parse_periodo(periodo_val):
        if periodo_val is None:
            return None, None
        texto = str(periodo_val).strip()
        if "/" in texto:
            partes = texto.split("/")
            if len(partes) >= 2 and partes[0].isdigit() and partes[1].isdigit():
                parte1 = int(partes[0])
                ano = int(partes[1])
                if 1 <= parte1 <= 4:
                    mes = {1: 3, 2: 6, 3: 9, 4: 12}.get(parte1)
                else:
                    mes = parte1
                return ano, mes
        if texto.isdigit():
            if len(texto) == 6:
                return int(texto[:4]), int(texto[4:])
            if len(texto) == 8:
                return int(texto[:4]), int(texto[4:6])
        return None, None

    def extrair_ano_mes_periodo(serie_periodo: pd.Series) -> pd.DataFrame:
        parsed = serie_periodo.apply(parse_periodo)
        return pd.DataFrame(parsed.tolist(), columns=["ano", "mes"], index=serie_periodo.index)

    def compute_ytd_irregular(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df.copy()
        out = df.copy()
        out[["ano", "mes"]] = extrair_ano_mes_periodo(out["Periodo"])
        out = out.sort_values(["Instituicao", "Label", "ano", "mes", "Periodo"], na_position="last")
        out["ytd"] = out["valor"]
        mask = out["mes"].isin([9, 12])
        if mask.any():
            prev = (
                out[out["mes"] == 6][["Instituicao", "Label", "ano", "ytd"]]
                .rename(columns={"ytd": "ytd_jun"})
                .drop_duplicates(subset=["Instituicao", "Label", "ano"], keep="last")
            )
            out = out.merge(prev, on=["Instituicao", "Label", "ano"], how="left")
            out.loc[mask, "ytd"] = out.loc[mask, "valor"] + out.loc[mask, "ytd_jun"].fillna(0)
            out = out.drop(columns=["ytd_jun"])
        return out

    def anualizar_ytd_por_mes(df: pd.DataFrame, labels: list[str]) -> pd.DataFrame:
        if df.empty:
            return df.copy()
        out = df.copy()
        mask = out["Label"].isin(labels) & out["mes"].notna() & (out["mes"] > 0)
        out.loc[mask, "ytd"] = out.loc[mask, "ytd"] * (12 / out.loc[mask, "mes"])
        return out

    def compute_yoy(df: pd.DataFrame) -> pd.DataFrame:
        if df.empty:
            return df.copy()
        prev = df[["Instituicao", "Label", "ano", "mes", "ytd"]].copy()
        prev["ano"] = prev["ano"] + 1
        prev = prev.rename(columns={"ytd": "ytd_prev"})
        df = df.merge(prev, on=["Instituicao", "Label", "mes", "ano"], how="left")
        df["yoy"] = (df["ytd"] / df["ytd_prev"]) - 1
        df.loc[df["ytd_prev"].isna() | (df["ytd_prev"] == 0), "yoy"] = np.nan
        return df.drop(columns=["ytd_prev"])

    def formatar_valor_br(valor, decimais=0):
        if pd.isna(valor) or valor is None:
            return "—"
        try:
            if decimais == 0:
                return f"{valor:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
            return f"{valor:,.{decimais}f}".replace(",", "X").replace(".", ",").replace("X", ".")
        except Exception:
            return "—"

    def formatar_percentual(valor, decimais=1):
        if pd.isna(valor) or valor is None:
            return "—"
        try:
            return f"{valor * 100:.{decimais}f}%".replace(".", ",")
        except Exception:
            return "—"

    def render_table_like_carteira_4966(
        df_linhas: pd.DataFrame,
        entradas: list,
        periodos: list,
        formato_por_label: dict,
        tooltip_por_label: dict,
        tooltip_celula: Optional[dict] = None,
    ):
        html_tabela = """
        <style>
        .carteira-table {width: max-content; max-width: 100%; margin: 10px auto 0 auto; border-collapse: collapse; font-size: 14px; table-layout: auto;}
        .carteira-table th, .carteira-table td {border: 1px solid #ddd; padding: 6px 10px; text-align: right; vertical-align: top;}
        .carteira-table th {background-color: #f5f5f5; font-weight: 600;}
        .carteira-table td:first-child {text-align: left; font-weight: 500; white-space: nowrap; width: 1%; padding-right: 8px;}
        .carteira-table thead tr:first-child th {background-color: #111111; color: white; text-align: center;}
        .carteira-table thead tr:nth-child(2) th {background-color: #6E6E6E; color: white;}
        .dre-info {font-size: 12px; color: #666; margin-left: 6px; cursor: help;}
        .dre-cell.has-tip {position: relative; cursor: help;}
        .dre-cell .tip-text {display: none; position: absolute; bottom: 100%; left: 50%; transform: translateX(-50%); background: #333; color: #fff; padding: 8px 10px; border-radius: 4px; font-size: 11px; white-space: normal; z-index: 9999; min-width: 220px; max-width: 360px; text-align: left; box-shadow: 0 2px 8px rgba(0,0,0,0.25); pointer-events: none; line-height: 1.5;}
        .dre-cell.has-tip:hover .tip-text {display: block;}
        .dre-subitem {font-size: 12px;}
        .dre-subitem td:first-child {padding-left: 18px;}
        .dre-negative {color: #7a1e2b; font-weight: 600;}
        .dre-delta-up {color: #28a745; margin-left: 4px; font-weight: 600;}
        .dre-delta-down {color: #dc3545; margin-left: 4px; font-weight: 600;}
        </style>
        <div style="width:100%;overflow-x:auto;"><table class="carteira-table"><thead><tr><th rowspan="2">Item</th>
        """
        for periodo in periodos:
            html_tabela += f'<th>{periodo}</th>'
        html_tabela += "</tr><tr>" + "".join(["<th>YTD</th>" for _ in periodos]) + "</tr></thead><tbody>"
        for entry in entradas:
            label = entry["label"]
            label_exib = entry.get("label_exib", label)
            tooltip = tooltip_por_label.get(label, "")
            if tooltip:
                tip_html = _html_mod.escape(str(tooltip)).replace("\n", "<br>")
                info_html = f'<span class="dre-info">ⓘ</span><span class="tip-text tip-main">{tip_html}</span>'
            else:
                info_html = ""
            row_class = "dre-subitem" if entry.get("is_child") else ""
            label_cell_class = "dre-cell has-tip" if tooltip else "dre-cell"
            html_tabela += f'<tr class="{row_class}"><td class="{label_cell_class}">{label_exib} {info_html}</td>'
            linha = df_linhas[df_linhas["Label"] == label]
            for periodo in periodos:
                cell = linha[linha["PeriodoExib"] == periodo]
                if not cell.empty:
                    ytd_val = cell["ytd"].iloc[0]
                    yoy_val = pd.to_numeric(cell["yoy"].iloc[0], errors="coerce")
                else:
                    ytd_val = pd.NA
                    yoy_val = pd.NA
                formato = formato_por_label.get(label, "num")
                if formato == "pct":
                    ytd_fmt = formatar_percentual(ytd_val, decimais=2)
                    ytd_neg = False
                else:
                    ytd_fmt = formatar_valor_br(ytd_val)
                    ytd_neg = pd.notna(ytd_val) and ytd_val < 0
                ytd_span = f'<span class="dre-negative">{ytd_fmt}</span>' if ytd_neg else ytd_fmt
                marcador = ''
                if pd.notna(yoy_val):
                    if yoy_val > 0:
                        marcador = '<span class="dre-delta-up">▲</span>'
                    elif yoy_val < 0:
                        marcador = '<span class="dre-delta-down">▼</span>'
                tip_celula = (tooltip_celula or {}).get((label, periodo), '') if tooltip_celula else ''
                if tip_celula:
                    tip_celula_html = _html_mod.escape(str(tip_celula)).replace("\n", "<br>")
                    html_tabela += f'<td class="dre-cell has-tip">{ytd_span}{marcador}<span class="tip-text">{tip_celula_html}</span></td>'
                else:
                    html_tabela += f'<td>{ytd_span}{marcador}</td>'
            html_tabela += "</tr>"
        html_tabela += "</tbody></table></div>"
        st.markdown(html_tabela, unsafe_allow_html=True)

    def _agrupar_instituicoes(df_raw: pd.DataFrame, codinsts: list[int], nome_visao: str) -> pd.DataFrame:
        if df_raw is None or df_raw.empty:
            return pd.DataFrame()
        if "CodInst" not in df_raw.columns:
            return pd.DataFrame()
        codinsts_norm = {int(str(c)) for c in codinsts}
        recorte = df_raw[df_raw["CodInst"].astype(str).str.extract(r"(\d+)")[0].fillna("0").astype(int).isin(codinsts_norm)].copy()
        if recorte.empty:
            return recorte
        if len(codinsts_norm) == 1:
            return recorte
        col_periodo = find_column(recorte, "Período") or find_column(recorte, "Periodo")
        col_inst = find_column(recorte, "Instituição") or find_column(recorte, "Instituicao")
        if not col_periodo or not col_inst:
            return pd.DataFrame()
        base = recorte[[col_periodo]].copy()
        numeric_cols = []
        for col in recorte.columns:
            if col in {"CodInst", col_periodo, col_inst}:
                continue
            serie = coerce_numeric(recorte[col])
            if serie.notna().any():
                base[col] = serie
                numeric_cols.append(col)
        if not numeric_cols:
            return pd.DataFrame()
        agrupado = base.groupby(col_periodo, as_index=False).sum(min_count=1)
        agrupado.insert(0, "CodInst", -1)
        agrupado.insert(1, "Instituição", nome_visao)
        agrupado = agrupado.rename(columns={col_periodo: "Período"})
        return agrupado

    def _build_dre_base_from_df(df_dre_raw: pd.DataFrame) -> tuple[pd.DataFrame, str, pd.DataFrame, pd.DataFrame]:
        if df_dre_raw is None or df_dre_raw.empty:
            return pd.DataFrame(), "Sem dados DRE para a visão selecionada.", pd.DataFrame(), pd.DataFrame()
        col_periodo, col_inst, col_cod = detectar_colunas_basicas(df_dre_raw)
        if col_periodo is None:
            return pd.DataFrame(), "Coluna de período não encontrada nos dados DRE.", pd.DataFrame(), pd.DataFrame()
        mapping_entries = load_dre_mapping_individual()
        if not mapping_entries:
            return pd.DataFrame(), "Mapeamento DRE não encontrado ou vazio.", pd.DataFrame(), pd.DataFrame()
        colunas_necessarias = {col_periodo}
        if col_inst:
            colunas_necessarias.add(col_inst)
        if col_cod:
            colunas_necessarias.add(col_cod)
        fonte_para_coluna = {}
        for entry in mapping_entries:
            for fonte in entry.get("sources", []):
                if fonte in fonte_para_coluna:
                    continue
                col_encontrada = find_column(df_dre_raw, fonte)
                if col_encontrada:
                    fonte_para_coluna[fonte] = col_encontrada
                    colunas_necessarias.add(col_encontrada)
        colunas_necessarias = [c for c in df_dre_raw.columns if c in colunas_necessarias]
        df_base = df_dre_raw[colunas_necessarias].copy() if colunas_necessarias else df_dre_raw.copy()
        if col_inst is None:
            df_base["Instituicao"] = df_base.get("CodInst", "Instituição")
        else:
            df_base = df_base.rename(columns={col_inst: "Instituicao"})
        if col_cod and col_cod in df_base.columns:
            df_base = df_base.rename(columns={col_cod: "CodInst"})
        df_base = df_base.rename(columns={col_periodo: "Periodo"})
        df_base[["ano", "mes"]] = extrair_ano_mes_periodo(df_base["Periodo"])
        df_new = df_base[df_base["ano"].fillna(0) >= (DRE_ANO_EXIBICAO_INICIAL - 1)].copy()
        numericas = {col: coerce_numeric(df_new[col]) for col in set(fonte_para_coluna.values())}
        df_values = []
        for entry in mapping_entries:
            if entry.get("derived_metric"):
                continue
            colunas = [fonte_para_coluna[f] for f in normalize_sources(entry.get("sources", [])) if f in fonte_para_coluna]
            if not colunas:
                continue
            valores = pd.concat([numericas[col] for col in colunas], axis=1).sum(axis=1, min_count=1)
            cols_saida = [c for c in ["CodInst", "Instituicao", "Periodo"] if c in df_new.columns]
            df_entry = df_new[cols_saida].copy()
            df_entry["Label"] = entry["label"]
            df_entry["valor"] = valores
            df_values.append(df_entry)
        if not df_values:
            return pd.DataFrame(), "Nenhuma linha DRE foi encontrada com o mapeamento atual.", df_base, pd.DataFrame()
        df_valores = pd.concat(df_values, ignore_index=True)
        if "CodInst" not in df_valores.columns:
            df_valores["CodInst"] = pd.NA
        df_ytd = compute_ytd_irregular(df_valores)
        df_ytd = anualizar_ytd_por_mes(df_ytd, ["Resultado de Intermediação Financeira Bruto"])
        df_ytd = compute_yoy(df_ytd)
        df_ytd["PeriodoExib"] = df_ytd["Periodo"].apply(periodo_para_exibicao)
        return df_ytd, None, df_base, df_valores

    df_dre_individual_raw, dre_msg = load_dre_individual_data()
    df_principal_individual_raw, principal_msg = load_principal_individual_data()
    if df_dre_individual_raw is None or df_dre_individual_raw.empty:
        detalhe = f" ({dre_msg})" if dre_msg else ""
        st.warning(f"Dados DRE individual não disponíveis no cache. Atualize 'dre_individual' e 'principal_individual' no menu 'Atualizar Base'.{detalhe}")
        st.stop()

    if df_principal_individual_raw.empty:
        detalhe = f" ({principal_msg})" if principal_msg else ""
        st.warning(f"Dados do resumo individual não disponíveis no cache. Atualize 'principal_individual' no menu 'Atualizar Base'.{detalhe}")
        st.stop()

    df_dre_individual_raw = df_dre_individual_raw.copy()
    df_principal_individual_raw = df_principal_individual_raw.copy()
    col_periodo_dre, col_inst_dre, col_cod_dre = detectar_colunas_basicas(df_dre_individual_raw)
    col_periodo_pr, col_inst_pr, col_cod_pr = detectar_colunas_basicas(df_principal_individual_raw)
    if not col_cod_dre or not col_periodo_dre or not col_inst_dre:
        st.warning("O cache dre_individual precisa conter CodInst, Instituição e Período para esta aba.")
        st.stop()
    if not col_cod_pr or not col_periodo_pr or not col_inst_pr:
        st.warning("O cache principal_individual precisa conter CodInst, Instituição e Período para esta aba.")
        st.stop()

    df_dre_individual_raw = df_dre_individual_raw.rename(columns={col_cod_dre: "CodInst", col_inst_dre: "Instituição", col_periodo_dre: "Período"})
    df_principal_individual_raw = df_principal_individual_raw.rename(columns={col_cod_pr: "CodInst", col_inst_pr: "Instituição", col_periodo_pr: "Período"})
    df_dre_individual_raw["CodInst"] = pd.to_numeric(df_dre_individual_raw["CodInst"], errors="coerce").astype("Int64")
    df_principal_individual_raw["CodInst"] = pd.to_numeric(df_principal_individual_raw["CodInst"], errors="coerce").astype("Int64")
    df_dre_individual_raw["Instituição"] = df_dre_individual_raw["Instituição"].astype(str).str.strip()
    df_principal_individual_raw["Instituição"] = df_principal_individual_raw["Instituição"].astype(str).str.strip()
    df_dre_individual_raw[["ano", "mes"]] = extrair_ano_mes_periodo(df_dre_individual_raw["Período"])
    df_principal_individual_raw[["ano", "mes"]] = extrair_ano_mes_periodo(df_principal_individual_raw["Período"])

    _dict_aliases_dre = st.session_state.get('dict_aliases', {})
    def _alias_instituicao_dre(nome):
        if pd.isna(nome):
            return nome
        nome_str = str(nome).strip()
        if not _dict_aliases_dre:
            return nome_str
        nome_norm = normalizar_nome_instituicao(nome_str)
        return _dict_aliases_dre.get(nome_str, _dict_aliases_dre.get(nome_norm, nome_str))

    catalogo = (
        df_dre_individual_raw[["CodInst", "Instituição"]]
        .dropna(subset=["CodInst"])
        .drop_duplicates(subset=["CodInst", "Instituição"])
        .sort_values(["Instituição", "CodInst"])
    )
    catalogo["CodInst"] = catalogo["CodInst"].astype(int)
    catalogo["InstituicaoExib"] = catalogo["Instituição"].apply(_alias_instituicao_dre)
    mapa_codinst = {int(row.CodInst): row for row in catalogo.itertuples(index=False)}
    mapa_nome = {}
    for row in catalogo.itertuples(index=False):
        chave_nome = normalizar_nome_instituicao_match(row.Instituição)
        mapa_nome.setdefault(chave_nome, []).append(int(row.CodInst))

    try:
        conglomerados = carregar_conglomerados()
    except Exception as exc:
        st.warning(f"Não foi possível carregar conglomerados: {exc}")
        st.stop()

    mapa_conglomerado = {}
    opcoes_conglomerado = []
    for item in conglomerados:
        codigo = str(item.get("codigo") or "").strip()
        nome = str(item.get("nome") or "SEM NOME").strip()
        if not codigo:
            continue
        chave = f"{codigo} - {nome}"
        mapa_conglomerado[chave] = item
        opcoes_conglomerado.append(chave)
    opcoes_conglomerado = sorted(opcoes_conglomerado)
    idx_default = opcoes_conglomerado.index("80099 - ITAU") if "80099 - ITAU" in opcoes_conglomerado else 0
    conglomerado_sel = st.selectbox("Conglomerado prudencial", options=opcoes_conglomerado, index=idx_default, key="dre_individual_conglomerado")
    conglomerado_obj = mapa_conglomerado.get(conglomerado_sel, {})

    instituicoes_match = []
    vistos_codinst = set()
    falhas_conciliacao = []
    for part in conglomerado_obj.get("participacoes", []) or []:
        codinst_match = None
        motivo_match = None
        id_bacen = re.sub(r"\D", "", str(part.get("idBacen") or "").strip())
        if id_bacen:
            cod_candidate = int(id_bacen)
            if cod_candidate in mapa_codinst:
                codinst_match = cod_candidate
                motivo_match = "idBacen"
        if codinst_match is None:
            nome_part = str(part.get("nome") or "").strip()
            chave_nome = normalizar_nome_instituicao_match(nome_part)
            cods = mapa_nome.get(chave_nome, [])
            if len(cods) == 1:
                codinst_match = cods[0]
                motivo_match = "nome"
        if codinst_match is None:
            falhas_conciliacao.append({
                "nome": str(part.get("nome") or "").strip() or "SEM NOME",
                "id_bacen": id_bacen or "—",
            })
            continue
        if codinst_match in vistos_codinst:
            continue
        vistos_codinst.add(codinst_match)
        row = mapa_codinst.get(codinst_match)
        instituicoes_match.append({
            "codinst": codinst_match,
            "nome": str(row.Instituição),
            "nome_exib": str(row.InstituicaoExib),
            "condicao": _normalizar_texto_sem_acento(part.get("condicao", "")) or "PARTICIPANTE",
            "origem_match": motivo_match or "desconhecida",
        })

    if not instituicoes_match:
        detalhes = ""
        if falhas_conciliacao:
            exemplos = "; ".join(
                f"{item['nome']} (idBacen: {item['id_bacen']})"
                for item in falhas_conciliacao[:5]
            )
            detalhes = f" Exemplos sem match: {exemplos}."
        st.warning(
            "Nenhuma instituição individual do conglomerado foi conciliada com o cache DRE individual."
            + detalhes
        )
        st.stop()

    labels_instituicoes = [f"{item['condicao']} • {item['nome_exib']} [{item['codinst']}]" for item in instituicoes_match]
    mapa_label_instituicao = {label: item for label, item in zip(labels_instituicoes, instituicoes_match)}
    selecionadas_labels = st.multiselect(
        "Instituições individuais do conglomerado",
        options=labels_instituicoes,
        default=labels_instituicoes,
        key="dre_individual_instituicoes",
    )
    if not selecionadas_labels:
        st.warning("Selecione ao menos uma instituição individual.")
        st.stop()

    codinsts_selecionados = [mapa_label_instituicao[label]["codinst"] for label in selecionadas_labels]
    recorte_anos = df_dre_individual_raw[df_dre_individual_raw["CodInst"].isin(codinsts_selecionados)].copy()
    anos_disponiveis = sorted([ano for ano in recorte_anos["ano"].dropna().astype(int).unique().tolist() if ano >= DRE_ANO_EXIBICAO_INICIAL])
    if not anos_disponiveis:
        st.warning("Não há anos publicados para as instituições selecionadas.")
        st.stop()

    visoes = ["Soma das Partes"] + selecionadas_labels
    col_ano, col_visao, col_base = st.columns([1, 2, 1])
    with col_ano:
        ano_selecionado = st.selectbox("Ano", anos_disponiveis[::-1], index=0, key="dre_individual_ano")
    with col_visao:
        visao_sel = st.selectbox("Visão exibida", options=visoes, index=0, key="dre_individual_visao")
    with col_base:
        base_comparacao = st.selectbox(
            "Base lucro",
            ["Lucro Líquido Acumulado", "Lucro Líquido Trimestral"],
            index=0,
            key="dre_individual_base_comparacao_lucro",
        )

    if visao_sel == "Soma das Partes":
        nome_visao = f"Soma das Partes — {conglomerado_sel}"
        df_dre_visao = _agrupar_instituicoes(df_dre_individual_raw, codinsts_selecionados, nome_visao)
        df_principal_visao = _agrupar_instituicoes(df_principal_individual_raw, codinsts_selecionados, nome_visao)
        st.caption(f"Agregando {len(codinsts_selecionados)} instituições individuais selecionadas.")
    else:
        inst_sel = mapa_label_instituicao[visao_sel]
        nome_visao = inst_sel["nome_exib"]
        cod_sel = inst_sel["codinst"]
        df_dre_visao = df_dre_individual_raw[df_dre_individual_raw["CodInst"] == cod_sel].copy()
        df_principal_visao = df_principal_individual_raw[df_principal_individual_raw["CodInst"] == cod_sel].copy()
        st.caption(f"Instituição individual: {inst_sel['nome']} (CodInst {cod_sel}).")

    df_ytd_base, dre_msg_visao, df_base, df_valores = _build_dre_base_from_df(df_dre_visao)
    if df_ytd_base.empty:
        detalhe = f" ({dre_msg_visao})" if dre_msg_visao else ""
        st.warning(f"Não foi possível montar a DRE para a visão selecionada.{detalhe}")
        st.stop()

    col_den_dre = "Captação" if "Captação" in df_principal_visao.columns else ("Captações" if "Captações" in df_principal_visao.columns else None)
    label_desp_capt_dre = _label_desp_captacao_por_denominador(col_den_dre)
    aliases_desp_capt_dre = _aliases_metrica_desp_captacao(label_desp_capt_dre)

    mapping_entries = load_dre_mapping_individual()
    for _entry in mapping_entries:
        if _entry.get("label") in aliases_desp_capt_dre:
            _entry["label"] = label_desp_capt_dre
        if _entry.get("derived_metric") in aliases_desp_capt_dre:
            _entry["derived_metric"] = label_desp_capt_dre
        if _entry.get("concept") == "Desp. Captação anualizada dividida por Captações.":
            _entry["concept"] = f"{label_desp_capt_dre}."
    _labels_ratio_dre = {
        "Desp PDD / Resultado Intermediação Fin. Bruto",
        label_desp_capt_dre,
    }
    mapping_entries_ordenado = [e for e in mapping_entries if e.get("label") not in _labels_ratio_dre] + [e for e in mapping_entries if e.get("label") in _labels_ratio_dre]
    for _entry in mapping_entries_ordenado:
        if _entry.get("label") in _labels_ratio_dre:
            _entry["is_ratio_footer"] = True
    formato_por_label = {entry["label"]: entry.get("format", "num") for entry in mapping_entries_ordenado}
    dre_cosif_map = load_dre_cosif_mapping()
    cosif_desc_pdf_map = load_cosif_pdf_description_map()
    tooltip_por_label = {}
    entradas_com_label = []
    for entry in mapping_entries_ordenado:
        fonte_original = entry.get("original_label")
        fontes = [fonte_original] if fonte_original else entry.get("sources", [])
        fontes_fmt = ", ".join([f for f in fontes if f])
        tooltip_parts = []
        if entry.get("concept"):
            tooltip_parts.append(entry["concept"])
        if entry.get("derived_metric"):
            formula = DERIVED_METRICS_FORMULAS.get(entry["label"])
            if formula:
                tooltip_parts.append(f"Fórmula: {formula}")
        if fontes_fmt:
            tooltip_parts.append(f"Denominação IFData: {fontes_fmt}")
            tooltip_parts.append(f"Fontes: {fontes_fmt}")
        cosif_info = dre_cosif_map.get(entry["label"])
        if cosif_info:
            if cosif_info.get("ifdata_label"):
                tooltip_parts.append(f"IFData (reconciliação): {cosif_info['ifdata_label']}")
            depara = cosif_info.get("depara") or []
            if depara:
                tooltip_parts.append("De-para COSIF (conta → descrição):")
                for item_depara in depara:
                    conta = str(item_depara.get("account") or "").strip()
                    desc = str(item_depara.get("description") or "").strip()
                    desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                    desc_final = desc_pdf or desc
                    if conta and desc_final:
                        tooltip_parts.append(f"[{conta}] {desc_final}")
                    elif conta:
                        tooltip_parts.append(f"[{conta}]")
            if cosif_info.get("formula"):
                tooltip_parts.append(cosif_info["formula"])
            if cosif_info.get("status"):
                tooltip_parts.append(f"Status do mapeamento: {cosif_info['status']}")
        tooltip_por_label[entry["label"]] = "\n".join(tooltip_parts)
        entrada_copy = entry.copy()
        label_exib = entry["label"]
        if (
            entry.get("label") == "Lucro Líquido Período Acumulado"
            and base_comparacao == "Lucro Líquido Trimestral"
        ):
            label_exib = "Lucro Líquido Trimestral"
            tooltip_por_label[entry["label"]] = (
                (tooltip_por_label.get(entry["label"], "") + "\n").strip()
                + "Exibição trimestral (Rel. 4): Lucro Líquido (aa) = (x) + (y) + (z)."
            ).strip()
        entrada_copy["label_exib"] = label_exib
        entradas_com_label.append(entrada_copy)

    df_filtrado = df_ytd_base[df_ytd_base["ano"] == int(ano_selecionado)].copy()
    if df_filtrado.empty:
        st.warning("Não há dados DRE para o ano selecionado.")
        st.stop()
    df_filtrado_base = df_filtrado.copy()
    lucro_label_dre = "Lucro Líquido Período Acumulado"
    usar_lucro_trimestral = base_comparacao == "Lucro Líquido Trimestral"

    tooltip_celula = {}
    try:
        df_derived_view, _ = build_derived_metrics(df_dre_visao.copy(), df_principal_visao.copy())
    except Exception:
        df_derived_view = pd.DataFrame()
    if not df_derived_view.empty:
        df_derived_view = df_derived_view.rename(columns={"Métrica": "Label", "Valor": "valor", "Instituição": "Instituicao", "Período": "Periodo"})
        df_derived_view["Label"] = df_derived_view["Label"].where(
            ~df_derived_view["Label"].isin(aliases_desp_capt_dre),
            label_desp_capt_dre,
        )
        df_derived_view["Periodo"] = df_derived_view["Periodo"].astype(str)
        df_derived_view[["ano", "mes"]] = extrair_ano_mes_periodo(df_derived_view["Periodo"])
        df_derived_view["ytd"] = pd.to_numeric(df_derived_view["valor"], errors="coerce")
        df_derived_view = compute_yoy(df_derived_view)
        df_derived_view["PeriodoExib"] = df_derived_view["Periodo"].apply(periodo_para_exibicao)
        df_derived_view = (
            df_derived_view[df_derived_view["ano"] == int(ano_selecionado)]
            .sort_values(["Label", "ano", "mes", "Periodo"], na_position="last")
            .drop_duplicates(subset=["Label", "Periodo"], keep="last")
        )
        df_filtrado = pd.concat([df_filtrado, df_derived_view], ignore_index=True)

        if not df_base.empty:
            _df_calc_base = df_base[df_base["ano"] == int(ano_selecionado)].copy()
            if not _df_calc_base.empty:
                _df_calc_base["Periodo"] = _df_calc_base["Periodo"].astype(str)
                _df_calc_base["PeriodoExib"] = _df_calc_base["Periodo"].apply(periodo_para_exibicao)
                _colunas_calculo = [
                    "Resultado com Perda Esperada (f)",
                    "Rendas de Operações de Crédito (c)",
                    "Rendas de Arrendamento Financeiro (d)",
                    "Rendas de Outras Operações com Características de Concessão de Crédito (e)",
                    "Rendas de Aplicações Interfinanceiras de Liquidez (a)",
                    "Rendas de Títulos e Valores Mobiliários (b)",
                    "Despesas de Captações (g)",
                ]
                for _col in [c for c in _colunas_calculo if c in _df_calc_base.columns]:
                    _df_calc_base[_col] = pd.to_numeric(_df_calc_base[_col], errors="coerce")
                df_principal_calc = df_principal_visao.copy()
                col_den_calc = "Captações" if "Captações" in df_principal_calc.columns else ("Captação" if "Captação" in df_principal_calc.columns else None)
                if col_den_calc:
                    df_principal_calc[col_den_calc] = pd.to_numeric(df_principal_calc[col_den_calc], errors="coerce")
                def _fmt_mm_tip(_v):
                    if pd.isna(_v):
                        return "—"
                    return formatar_valor_br(_v)
                for _, _r in _df_calc_base.iterrows():
                    _periodo_exib = _r.get("PeriodoExib")
                    if not _periodo_exib:
                        continue
                    _mes_periodo = _r.get("mes", pd.NA)
                    _mes_periodo = int(_mes_periodo) if pd.notna(_mes_periodo) and _mes_periodo else None
                    _fator_anual = (12 / _mes_periodo) if _mes_periodo else None
                    _desp_pdd = pd.to_numeric(_r.get("Resultado com Perda Esperada (f)"), errors="coerce")
                    _rec_cred = pd.to_numeric(_r.get("Rendas de Operações de Crédito (c)"), errors="coerce")
                    _rec_arr = pd.to_numeric(_r.get("Rendas de Arrendamento Financeiro (d)"), errors="coerce")
                    _rec_out = pd.to_numeric(_r.get("Rendas de Outras Operações com Características de Concessão de Crédito (e)"), errors="coerce")
                    _rec_liq = pd.to_numeric(_r.get("Rendas de Aplicações Interfinanceiras de Liquidez (a)"), errors="coerce")
                    _rec_tvm = pd.to_numeric(_r.get("Rendas de Títulos e Valores Mobiliários (b)"), errors="coerce")
                    _desp_capt_periodo = pd.to_numeric(_r.get("Despesas de Captações (g)"), errors="coerce")
                    _desp_capt = _desp_capt_periodo
                    _desp_capt_jun = pd.NA
                    if _mes_periodo in (9, 12):
                        _jun_series = pd.to_numeric(_df_calc_base.loc[_df_calc_base["mes"] == 6, "Despesas de Captações (g)"], errors="coerce")
                        _desp_capt_jun = _jun_series.iloc[-1] if not _jun_series.empty else pd.NA
                        if pd.notna(_desp_capt_jun) and pd.notna(_desp_capt_periodo):
                            _desp_capt = _desp_capt_jun + _desp_capt_periodo
                    _interm = _rec_liq + _rec_tvm + _rec_cred + _rec_arr + _rec_out if all(pd.notna(v) for v in [_rec_liq, _rec_tvm, _rec_cred, _rec_arr, _rec_out]) else pd.NA
                    _desp_capt_anual = _desp_capt * _fator_anual if pd.notna(_desp_capt) and _fator_anual else pd.NA
                    _cap = pd.NA
                    _per = str(_r.get("Periodo") or "").strip()
                    if _per and not df_principal_calc.empty:
                        _m_cap = df_principal_calc[df_principal_calc["Período"].astype(str) == _per]
                        if not _m_cap.empty and col_den_calc in _m_cap.columns:
                            _cap = _m_cap[col_den_calc].iloc[0]
                    _ratio_pdd_interm = (_desp_pdd / _interm) if pd.notna(_desp_pdd) and pd.notna(_interm) and _interm != 0 else pd.NA
                    _ratio_capt = (_desp_capt_anual / _cap) if pd.notna(_desp_capt_anual) and pd.notna(_cap) and _cap != 0 else pd.NA
                    tooltip_celula[("Desp PDD / Resultado Intermediação Fin. Bruto", _periodo_exib)] = (
                        f"Memória de cálculo\n"
                        f"Desp. PDD: {_fmt_mm_tip(_desp_pdd)}\n"
                        f"Resultado Interm. Fin. Bruto = Rec. AIL ({_fmt_mm_tip(_rec_liq)}) + Rec. TVM ({_fmt_mm_tip(_rec_tvm)}) + Rec. Crédito ({_fmt_mm_tip(_rec_cred)}) + Rec. Arrendamento ({_fmt_mm_tip(_rec_arr)}) + Rec. Outras Op. Crédito ({_fmt_mm_tip(_rec_out)}) = {_fmt_mm_tip(_interm)}\n"
                        f"Desp PDD / Resultado Interm. Fin. Bruto = {_fmt_mm_tip(_desp_pdd)} ÷ {_fmt_mm_tip(_interm)} = {formatar_percentual(_ratio_pdd_interm, decimais=2)}"
                    )
                    _fator_txt = f"12/{_mes_periodo}" if _mes_periodo else "12/mes"
                    _desp_capt_memoria = _fmt_mm_tip(_desp_capt)
                    if _mes_periodo in (9, 12):
                        _desp_capt_memoria = f"{_fmt_mm_tip(_desp_capt_jun)} + {_fmt_mm_tip(_desp_capt_periodo)} = {_fmt_mm_tip(_desp_capt)}"
                    tooltip_celula[(label_desp_capt_dre, _periodo_exib)] = (
                        f"Memória de cálculo\n"
                        f"Desp. Captação (YTD): {_desp_capt_memoria}\n"
                        f"Desp. Captação anualizada = {_fmt_mm_tip(_desp_capt)} × ({_fator_txt}) = {_fmt_mm_tip(_desp_capt_anual)}\n"
                        f"Volume captação: {_fmt_mm_tip(_cap)}\n"
                        f"{label_desp_capt_dre} = {_fmt_mm_tip(_desp_capt_anual)} ÷ {_fmt_mm_tip(_cap)} = {formatar_percentual(_ratio_capt, decimais=2)}"
                    )

    if usar_lucro_trimestral:
        df_filtrado = _aplicar_lucro_trimestral_dre(df_filtrado, label_lucro=lucro_label_dre)

    meses_com_publicacao = (
        df_filtrado_base.loc[df_filtrado_base["ytd"].notna(), "mes"]
        .dropna()
        .astype(int)
        .unique()
        .tolist()
    )
    if int(ano_selecionado) == DRE_ANO_EXIBICAO_INICIAL:
        meses_com_publicacao = [m for m in meses_com_publicacao if m >= DRE_MES_EXIBICAO_INICIAL]
    meses_ordenados = sorted([m for m in meses_com_publicacao if m in [3, 6, 9, 12]], reverse=True)
    periodos_disponiveis = [periodo_para_exibicao(f"{int(mes/3)}/{ano_selecionado}") for mes in meses_ordenados]
    if not periodos_disponiveis:
        st.warning("Não há períodos publicados para os filtros selecionados.")
        st.stop()

    render_table_like_carteira_4966(df_filtrado, entradas_com_label, periodos_disponiveis, formato_por_label, tooltip_por_label, tooltip_celula)

    st.markdown("#### Exportar DRE Individual (layout da tabela)")
    DRE_GLOSSARIO_LABEL_ALIAS = {"Lucro Líquido Período Acumulado": "Lucro Líquido Período"}
    def _montar_glossario_export_rows():
        rows = []
        mapa_entries = {e.get("label"): e for e in mapping_entries_ordenado if e.get("label")}
        all_accounts = []
        for entry in mapping_entries_ordenado:
            label_export = entry["label"]
            label_lookup = DRE_GLOSSARIO_LABEL_ALIAS.get(label_export, label_export)
            cosif_info = dre_cosif_map.get(label_lookup, {})
            for item_depara in (cosif_info.get("depara") or []):
                conta = str(item_depara.get("account") or "").strip()
                if conta:
                    all_accounts.append(conta)
        cosif_metadata_map = load_cosif_metadata_batch_cached(tuple(sorted(set(all_accounts))))
        for ordem, entry in enumerate(mapping_entries_ordenado, start=1):
            label_export = entry["label"]
            label_lookup = DRE_GLOSSARIO_LABEL_ALIAS.get(label_export, label_export)
            cosif_info = dre_cosif_map.get(label_lookup, {})
            depara = cosif_info.get("depara") or []
            contas = []
            descricoes = []
            for item_depara in depara:
                conta = str(item_depara.get("account") or "").strip()
                desc = str(item_depara.get("description") or "").strip()
                desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                desc_final = desc_pdf or desc
                if conta:
                    contas.append(f"[{conta}]")
                if desc_final:
                    descricoes.append(desc_final)
            ifdata_ref = str(cosif_info.get("ifdata_label") or "").strip() or str(entry.get("original_label") or "").strip() or "N/D"
            nivel = "Principal"
            if entry.get("is_child"):
                nivel = "Filho"
            elif entry.get("is_ratio_footer"):
                nivel = "Rodapé (ratio)"
            status_mapeamento = str(cosif_info.get("status") or "").strip() or ("mapeado" if depara else "não mapeado")
            rows.append({
                "Ordem": ordem,
                "Nível": nivel,
                "Linha DRE": label_export,
                "Referência IFData": ifdata_ref,
                "Contas COSIF": " | ".join(contas) if contas else "N/D",
                "Descrição COSIF": " | ".join(descricoes) if descricoes else "N/D",
                "Fórmula COSIF": str(cosif_info.get("formula") or "").strip() or "N/D",
                "Título": "",
                "Função": "",
                "Base normativa": "",
                "Status Mapeamento": status_mapeamento,
            })
            for item_depara in depara:
                conta = str(item_depara.get("account") or "").strip()
                if not conta:
                    continue
                desc = str(item_depara.get("description") or "").strip()
                desc_pdf = cosif_desc_pdf_map.get(normalize_cosif_code_digits(conta), "") if conta else ""
                desc_final = desc_pdf or desc
                meta = cosif_metadata_map.get(normalize_cosif_code_digits(conta), {}) if cosif_metadata_map else {}
                conta_cosif_formatada = ""
                try:
                    conta_cosif_formatada = ifdata_to_cosif_code(conta)
                except Exception:
                    conta_cosif_formatada = ""
                rows.append({
                    "Ordem": ordem,
                    "Nível": "Filho COSIF",
                    "Linha DRE": f"↳ [{conta}]",
                    "Referência IFData": ifdata_ref,
                    "Contas COSIF": f"[{conta}]" + (f" ({conta_cosif_formatada})" if conta_cosif_formatada else ""),
                    "Descrição COSIF": desc_final or "N/D",
                    "Fórmula COSIF": "N/D",
                    "Título": str(meta.get("titulo") or "").strip() or (desc_final or "N/D"),
                    "Função": str(meta.get("funcao") or "").strip() or "N/D",
                    "Base normativa": str(meta.get("base_normativa") or "").strip(),
                    "Status Mapeamento": "metadata_ok" if str(meta.get("source_status") or "") == "ok" else "metadata_pendente",
                })
        return rows

    buffer_excel = BytesIO()
    with pd.ExcelWriter(buffer_excel, engine="xlsxwriter") as writer:
        workbook = writer.book
        worksheet = workbook.add_worksheet("DRE Individual")
        writer.sheets["DRE Individual"] = worksheet
        fmt_head_dark = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#111111", "align": "center", "valign": "vcenter", "border": 1})
        fmt_head_mid = workbook.add_format({"bold": True, "font_color": "white", "bg_color": "#6E6E6E", "align": "center", "valign": "vcenter", "border": 1})
        fmt_item = workbook.add_format({"align": "left", "valign": "vcenter", "border": 1})
        fmt_item_child = workbook.add_format({"align": "left", "valign": "vcenter", "border": 1, "indent": 1})
        fmt_num = workbook.add_format({"align": "right", "valign": "vcenter", "border": 1, "num_format": "#,##0"})
        fmt_pct = workbook.add_format({"align": "right", "valign": "vcenter", "border": 1, "num_format": "0.00%"})
        worksheet.merge_range(0, 0, 1, 0, "Item", fmt_head_dark)
        for idx, periodo in enumerate(periodos_disponiveis):
            col_idx = 1 + idx
            worksheet.write(0, col_idx, periodo, fmt_head_dark)
            worksheet.write(1, col_idx, "YTD", fmt_head_mid)
        row_idx = 2
        for entry in entradas_com_label:
            label = entry["label"]
            worksheet.write(row_idx, 0, entry.get("label_exib", label), fmt_item_child if entry.get("is_child") else fmt_item)
            for idx, periodo in enumerate(periodos_disponiveis):
                cell = df_filtrado[(df_filtrado["Label"] == label) & (df_filtrado["PeriodoExib"] == periodo)]
                valor = pd.NA
                yoy_val = pd.NA
                if not cell.empty:
                    valor = cell["ytd"].iloc[0]
                    yoy_val = pd.to_numeric(cell["yoy"].iloc[0], errors="coerce")
                if pd.isna(valor):
                    worksheet.write_blank(row_idx, 1 + idx, None, fmt_num)
                    continue
                formato = formato_por_label.get(label, "num")
                base_fmt = fmt_pct if formato == "pct" else fmt_num
                if pd.notna(yoy_val):
                    marcador = "▲" if yoy_val > 0 else "▼" if yoy_val < 0 else ""
                    valor_exib = formatar_percentual(valor, decimais=2) if formato == "pct" else formatar_valor_br(valor)
                    worksheet.write(row_idx, 1 + idx, f"{valor_exib} {marcador}".strip(), base_fmt)
                else:
                    worksheet.write_number(row_idx, 1 + idx, float(valor), base_fmt)
            row_idx += 1
        worksheet.set_column(0, 0, 52)
        worksheet.set_column(1, len(periodos_disponiveis), 16)
        worksheet.freeze_panes(2, 1)
        ws_gloss = workbook.add_worksheet("Glossário COSIF")
        writer.sheets["Glossário COSIF"] = ws_gloss
        gloss_headers = ["Ordem", "Nível", "Linha DRE", "Referência IFData", "Contas COSIF", "Descrição COSIF", "Fórmula COSIF", "Título", "Função", "Base normativa", "Status Mapeamento"]
        for col_idx, head in enumerate(gloss_headers):
            ws_gloss.write(0, col_idx, head, fmt_head_dark)
        gloss_rows = _montar_glossario_export_rows()
        for row_idx_gl, row_data in enumerate(gloss_rows, start=1):
            ws_gloss.write_number(row_idx_gl, 0, int(row_data["Ordem"]))
            ws_gloss.write(row_idx_gl, 1, row_data["Nível"])
            ws_gloss.write(row_idx_gl, 2, row_data["Linha DRE"])
            ws_gloss.write(row_idx_gl, 3, row_data["Referência IFData"])
            ws_gloss.write(row_idx_gl, 4, row_data["Contas COSIF"])
            ws_gloss.write(row_idx_gl, 5, row_data["Descrição COSIF"])
            ws_gloss.write(row_idx_gl, 6, row_data["Fórmula COSIF"])
            ws_gloss.write(row_idx_gl, 7, row_data["Título"])
            ws_gloss.write(row_idx_gl, 8, row_data["Função"])
            ws_gloss.write(row_idx_gl, 9, row_data["Base normativa"])
            ws_gloss.write(row_idx_gl, 10, row_data["Status Mapeamento"])
        ws_gloss.set_column(0, 0, 8)
        ws_gloss.set_column(1, 1, 18)
        ws_gloss.set_column(2, 2, 50)
        ws_gloss.set_column(3, 3, 50)
        ws_gloss.set_column(4, 4, 45)
        ws_gloss.set_column(5, 5, 90)
        ws_gloss.set_column(6, 6, 55)
        ws_gloss.set_column(7, 7, 45)
        ws_gloss.set_column(8, 8, 80)
        ws_gloss.set_column(9, 9, 22)
        ws_gloss.set_column(10, 10, 22)
        ws_gloss.freeze_panes(1, 0)
        ws_gloss.autofilter(0, 0, max(1, len(gloss_rows)), len(gloss_headers) - 1)
    buffer_excel.seek(0)
    nome_arquivo = re.sub(r"[^A-Za-z0-9_\-]+", "_", nome_visao)[:80]
    st.download_button(
        label="Download Excel",
        data=buffer_excel,
        file_name=f"DRE_Individual_{nome_arquivo}_{ano_selecionado}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key="dre_individual_download_excel"
    )

    with st.expander("Mini-glossário", expanded=False):
        st.markdown(
            f"""
            <div style="font-size: 12px; color: #666; margin-top: 6px;">
                <strong>Base BC (Rel. 4 individual):</strong> a visão de instituições individuais também é tratada aqui em acumulado do ano (YTD), recompondo set/dez com a base de junho quando necessário.<br>
                <strong>Filtro por conglomerado:</strong> a seleção superior usa o cadastro de conglomerados para restringir as instituições individuais elegíveis.<br>
                <strong>Soma das Partes:</strong> a visão agregada soma as instituições individuais selecionadas antes do cálculo de YTD/YoY e das métricas derivadas.<br>
                <strong>Cobertura COSIF atual:</strong> {len(dre_cosif_map)} linha(s) com mapeamento explícito no arquivo versionado.<br>
            </div>
            """,
            unsafe_allow_html=True,
        )

elif menu == "Carteira 4.966":
    # =========================================================================
    # ABA CARTEIRA 4.966 - Classificação de Instrumentos Financeiros (Res. 4.966)
    # =========================================================================

    @st.cache_data(ttl=3600, show_spinner=False)
    def load_carteira_4966_data():
        """Carrega dados da Carteira 4.966 (Relatório 16) com cache."""
        from utils.ifdata_cache import get_manager
        manager = get_manager()
        resultado = manager.carregar("carteira_instrumentos")
        if resultado.sucesso and resultado.dados is not None:
            return resultado.dados
        return None

    def periodo_para_exibicao_mes(periodo_trimestre: str) -> str:
        """Wrapper local para manter padrão global de período (Mar/XX, Jun/XX, Set/XX, Dez/XX)."""
        return periodo_para_exibicao(periodo_trimestre)

    def formatar_valor_br(valor, decimais=0):
        """Formata valor numérico no padrão brasileiro (pontos como separador de milhar)."""
        if pd.isna(valor) or valor is None:
            return "-"
        try:
            if decimais == 0:
                return f"{valor:,.0f}".replace(",", "X").replace(".", ",").replace("X", ".")
            else:
                return f"{valor:,.{decimais}f}".replace(",", "X").replace(".", ",").replace("X", ".")
        except:
            return str(valor)

    def formatar_percentual(valor, decimais=1):
        """Formata percentual com casas decimais."""
        if pd.isna(valor) or valor is None:
            return "-"
        try:
            return f"{valor * 100:.{decimais}f}%".replace(".", ",")
        except:
            return "-"

    # Mapeamento das linhas da tabela para colunas da API
    LINHAS_CARTEIRA_4966 = [
        ("C1", "C1"),
        ("C2", "C2"),
        ("C3", "C3"),
        ("C4", "C4"),
        ("C5", "C5"),
        ("Carteira Não Informada", "Carteira não Informada ou não se Aplica"),
        ("Carteira no Exterior", "Total Exterior"),
        ("Total não Individualizado", "Total não Individualizado"),
        ("Carteira Total", "Total Geral"),
    ]

    df_carteira = load_carteira_4966_data()

    if df_carteira is not None and not df_carteira.empty:
        # Verificar colunas disponíveis
        colunas_disponiveis = df_carteira.columns.tolist()

        # Obter lista de instituições e períodos
        if 'Instituição' in df_carteira.columns:
            _dict_aliases_cart = st.session_state.get('dict_aliases', {})
            instituicoes = ordenar_bancos_com_alias(
                df_carteira['Instituição'].dropna().unique().tolist(), _dict_aliases_cart
            )
        else:
            instituicoes = []

        col_periodo = 'Período' if 'Período' in df_carteira.columns else 'Periodo'
        if col_periodo in df_carteira.columns:
            periodos_disponiveis = ordenar_periodos(df_carteira[col_periodo].dropna().unique(), reverso=True)
        else:
            periodos_disponiveis = []

        if instituicoes and periodos_disponiveis:
            st.markdown("### Carteira de Crédito por Instrumentos Financeiros (Res. 4.966)")
            st.caption("Classificação conforme estágios de risco de crédito - C1 a C5")

            # Seletores
            col_inst, col_periodos = st.columns([1, 2])

            with col_inst:
                instituicao_selecionada = st.selectbox(
                    "Instituição",
                    instituicoes,
                    key="carteira_4966_instituicao"
                )

            # Filtrar períodos disponíveis para a instituição selecionada
            df_inst = df_carteira[df_carteira['Instituição'] == instituicao_selecionada]
            periodos_inst = ordenar_periodos(df_inst[col_periodo].dropna().unique(), reverso=True)

            with col_periodos:
                periodos_selecionados = st.multiselect(
                    "Períodos (selecione 2 ou mais para comparação)",
                    periodos_inst,
                    default=periodos_inst[:2] if len(periodos_inst) >= 2 else periodos_inst,
                    key="carteira_4966_periodos",
                    help="Selecione múltiplos períodos para comparar. O delta será calculado em relação ao período anterior na lista."
                )

            if periodos_selecionados and len(periodos_selecionados) >= 1:
                # Ordenar períodos do mais antigo para o mais recente (para cálculo de deltas)
                periodos_ordenados = ordenar_periodos(periodos_selecionados, reverso=False)

                # Construir dados da tabela
                dados_tabela = []

                linha_colunas = {}
                for nome_linha, coluna_api in LINHAS_CARTEIRA_4966:
                    linha_dados = {"Tipo de Carteira": nome_linha}

                    # Verificar se a coluna existe nos dados
                    coluna_encontrada = None
                    for col in colunas_disponiveis:
                        if col.lower().strip() == coluna_api.lower().strip():
                            coluna_encontrada = col
                            break

                    if coluna_encontrada is None:
                        # Tentar busca parcial
                        for col in colunas_disponiveis:
                            if coluna_api.lower() in col.lower():
                                coluna_encontrada = col
                                break
                    linha_colunas[nome_linha] = coluna_encontrada

                    for periodo in periodos_ordenados:
                        df_periodo = df_inst[df_inst[col_periodo] == periodo]

                        if not df_periodo.empty and coluna_encontrada and coluna_encontrada in df_periodo.columns:
                            valor = df_periodo[coluna_encontrada].iloc[0]
                        else:
                            valor = None

                        # Obter Total Geral para calcular percentual
                        total_geral = None
                        for col in colunas_disponiveis:
                            if 'total geral' in col.lower():
                                if not df_periodo.empty and col in df_periodo.columns:
                                    total_geral = df_periodo[col].iloc[0]
                                break

                        periodo_exib = periodo_para_exibicao_mes(periodo)
                        linha_dados[f"{periodo_exib}"] = valor

                        # Calcular percentual
                        if valor is not None and total_geral is not None and total_geral != 0:
                            pct = valor / total_geral
                        else:
                            pct = None
                        linha_dados[f"{periodo_exib} %"] = pct

                    dados_tabela.append(linha_dados)

                df_resultado = pd.DataFrame(dados_tabela)

                # Criar tabela estilizada com HTML
                st.markdown("---")

                # Construir HTML da tabela
                html_tabela = """
                <style>
                .carteira-table {
                    width: max-content;
                    max-width: 100%;
                    border-collapse: collapse;
                    font-size: 14px;
                    margin-top: 10px;
                }
                .carteira-table th, .carteira-table td {
                    border: 1px solid #ddd;
                    padding: 8px 12px;
                    text-align: right;
                }
                .carteira-table th {
                    background-color: #f5f5f5;
                    font-weight: 600;
                }
                .carteira-table td:first-child {
                    text-align: left;
                    font-weight: 500;
                }
                .carteira-table tr.total-row {
                    background-color: #e8f4e8;
                    font-weight: bold;
                }
                .carteira-table tr.total-row td {
                    font-weight: bold;
                }
                .carteira-table thead tr:first-child th {
                    background-color: #111111;
                    color: white;
                    text-align: center;
                }
                .carteira-table thead tr:nth-child(2) th {
                    background-color: #6E6E6E;
                    color: white;
                }
                .delta-pos { color: #28a745; }
                .delta-neg { color: #dc3545; }
                </style>
                <div style="width:100%;overflow-x:auto;"><table class="carteira-table">
                <thead>
                <tr>
                <th rowspan="2">Tipo de Carteira</th>
                """

                # Cabeçalhos agrupados por período
                for periodo in periodos_ordenados:
                    periodo_exib = periodo_para_exibicao_mes(periodo)
                    html_tabela += f'<th colspan="2">{periodo_exib}</th>'

                html_tabela += "</tr><tr>"

                for _ in periodos_ordenados:
                    html_tabela += '<th>Valor</th><th>% Carteira Total</th>'

                html_tabela += "</tr></thead><tbody>"

                # Linhas de dados
                for idx, row in df_resultado.iterrows():
                    tipo = row["Tipo de Carteira"]
                    is_total = tipo == "Carteira Total"
                    row_class = 'class="total-row"' if is_total else ''

                    html_tabela += f"<tr {row_class}><td>{tipo}</td>"

                    for i, periodo in enumerate(periodos_ordenados):
                        periodo_exib = periodo_para_exibicao_mes(periodo)
                        valor = row.get(f"{periodo_exib}")
                        pct = row.get(f"{periodo_exib} %")

                        valor_fmt = formatar_valor_br(valor)
                        pct_fmt = formatar_percentual(pct) if pct is not None else "-"

                        # Adicionar delta visual se houver período anterior
                        delta_html = ""
                        periodo_base = _periodo_ano_anterior(periodo)
                        coluna_base = linha_colunas.get(tipo)
                        valor_base = None
                        if periodo_base and coluna_base:
                            df_base = df_inst[df_inst[col_periodo] == periodo_base]
                            if not df_base.empty and coluna_base in df_base.columns:
                                valor_base = df_base[coluna_base].iloc[0]
                        if valor_base is not None and valor is not None:
                            delta = valor - valor_base
                            if delta > 0:
                                delta_html = f' <span class="delta-pos">▲</span>'
                            elif delta < 0:
                                delta_html = f' <span class="delta-neg">▼</span>'

                        html_tabela += f"<td>{valor_fmt}{delta_html}</td><td>{pct_fmt}</td>"
                    html_tabela += "</tr>"

                html_tabela += "</tbody></table></div>"

                st.markdown(html_tabela, unsafe_allow_html=True)

                # Tabela de auditoria (dataframe simples)
                with st.expander("Dados para auditoria"):
                    st.dataframe(df_resultado, width='stretch')

                # Exportação Excel
                st.markdown("---")

                def criar_excel_carteira_4966(df, periodos):
                    """Cria arquivo Excel com layout similar ao visual da tabela."""
                    import io
                    buffer = io.BytesIO()
                    workbook = xlsxwriter.Workbook(buffer, {"in_memory": True})
                    worksheet = workbook.add_worksheet("Carteira 4.966")

                    n_cols = 1 + len(periodos) * 2
                    border = {"border": 1, "border_color": "#dddddd"}
                    header_fmt = workbook.add_format(
                        {"bold": True, "align": "center", "valign": "vcenter", "bg_color": "#111111", "font_color": "white", **border}
                    )
                    subheader_fmt = workbook.add_format(
                        {"bold": True, "align": "center", "valign": "vcenter", "bg_color": "#6E6E6E", "font_color": "white", **border}
                    )
                    row_even = workbook.add_format({"align": "right", "valign": "vcenter", "bg_color": "#f8f9fa", **border})
                    row_odd = workbook.add_format({"align": "right", "valign": "vcenter", "bg_color": "#ffffff", **border})
                    row_even_label = workbook.add_format({"align": "left", "valign": "vcenter", "bg_color": "#f8f9fa", **border})
                    row_odd_label = workbook.add_format({"align": "left", "valign": "vcenter", "bg_color": "#ffffff", **border})
                    total_row = workbook.add_format(
                        {"align": "right", "valign": "vcenter", "bg_color": "#e8f4e8", "bold": True, **border}
                    )
                    total_row_label = workbook.add_format(
                        {"align": "left", "valign": "vcenter", "bg_color": "#e8f4e8", "bold": True, **border}
                    )

                    worksheet.set_column(0, 0, 30)
                    worksheet.set_column(1, max(1, n_cols - 1), 16)

                    row_idx = 0
                    worksheet.write(row_idx, 0, "Tipo de Carteira", header_fmt)
                    col_idx = 1
                    for periodo in periodos:
                        periodo_exib = periodo_para_exibicao_mes(periodo)
                        worksheet.merge_range(row_idx, col_idx, row_idx, col_idx + 1, periodo_exib, header_fmt)
                        col_idx += 2
                    row_idx += 1

                    worksheet.write(row_idx, 0, "", subheader_fmt)
                    col_idx = 1
                    for _ in periodos:
                        worksheet.write(row_idx, col_idx, "Valor", subheader_fmt)
                        worksheet.write(row_idx, col_idx + 1, "% Carteira Total", subheader_fmt)
                        col_idx += 2
                    row_idx += 1

                    zebra_idx = 0
                    for _, row in df.iterrows():
                        tipo = row["Tipo de Carteira"]
                        is_total = tipo == "Carteira Total"
                        is_even = zebra_idx % 2 == 0
                        label_fmt = total_row_label if is_total else (row_even_label if is_even else row_odd_label)
                        cell_fmt = total_row if is_total else (row_even if is_even else row_odd)

                        worksheet.write(row_idx, 0, tipo, label_fmt)
                        col_idx = 1
                        for periodo in periodos:
                            periodo_exib = periodo_para_exibicao_mes(periodo)
                            valor = row.get(f"{periodo_exib}")
                            pct = row.get(f"{periodo_exib} %")
                            valor_fmt = formatar_valor_br(valor)
                            pct_fmt = formatar_percentual(pct) if pct is not None else "-"
                            worksheet.write(row_idx, col_idx, valor_fmt, cell_fmt)
                            worksheet.write(row_idx, col_idx + 1, pct_fmt, cell_fmt)
                            col_idx += 2
                        row_idx += 1
                        zebra_idx += 1

                    workbook.close()
                    buffer.seek(0)
                    return buffer.getvalue()

                col_btn1, col_btn2 = st.columns(2)

                with col_btn1:
                    excel_data = criar_excel_carteira_4966(df_resultado, periodos_ordenados)
                    periodos_str = "_".join([periodo_para_exibicao_mes(p).replace("/", "-") for p in periodos_ordenados])
                    st.download_button(
                        label="Download Excel",
                        data=excel_data,
                        file_name=f"Carteira_4966_{instituicao_selecionada.replace(' ', '_')[:30]}_{periodos_str}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="download_excel_carteira_4966"
                    )

                with col_btn2:
                    # Exportar dados brutos da instituição
                    df_inst_export = df_inst.copy()
                    buffer_raw = io.BytesIO()
                    with pd.ExcelWriter(buffer_raw, engine='openpyxl') as writer:
                        df_inst_export.to_excel(writer, index=False, sheet_name='Dados Brutos')
                    buffer_raw.seek(0)

                    st.download_button(
                        label="Download Dados Puros",
                        data=buffer_raw.getvalue(),
                        file_name=f"Carteira_4966_{instituicao_selecionada.replace(' ', '_')[:30]}_dados_brutos_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="download_excel_carteira_4966_raw"
                    )

            else:
                st.info("Selecione ao menos um período para visualizar os dados.")

        else:
            st.warning("Dados de Carteira 4.966 não contêm instituições ou períodos válidos.")
            st.caption(f"Colunas disponíveis: {colunas_disponiveis[:10]}...")

    else:
        st.warning("Dados da Carteira 4.966 (Relatório 16) não disponíveis.")
        st.info("Os dados precisam ser extraídos via 'Atualização Base' no painel de administração.")

        # Mostrar informações sobre o cache
        from utils.ifdata_cache import get_manager
        manager = get_manager()
        info = manager.info("carteira_instrumentos")
        if info and not info.get("erro"):
            st.caption(f"Status do cache: {info}")

elif menu == "Taxas de Juros por Produto":
    # =========================================================================
    # ABA TAXAS DE JUROS POR PRODUTO - Extração direta da API do BCB
    # Dropdowns cascateados: Segmento → Produto → Bancos
    # =========================================================================
    import requests

    # URL da API do BCB
    API_TAXAS_URL = "https://olinda.bcb.gov.br/olinda/servico/taxaJuros/versao/v2/odata/TaxasJurosDiariaPorInicioPeriodo"

    def formatar_modalidade(nome: str) -> str:
        """Formata nome da modalidade para exibição."""
        if not nome:
            return nome
        preposicoes = {'de', 'da', 'do', 'das', 'dos', 'e', 'em', 'para', 'com', 'sem', 'por'}
        palavras = nome.lower().split()
        resultado = []
        for i, palavra in enumerate(palavras):
            if i == 0 or palavra not in preposicoes:
                resultado.append(palavra.capitalize())
            else:
                resultado.append(palavra)
        return ' '.join(resultado)

    @st.cache_data(ttl=3600, show_spinner="Buscando dados do BCB (12 meses)...")
    def buscar_taxas_bcb_historico() -> pd.DataFrame:
        """Busca dados de taxas de juros dos últimos 12 meses da API do BCB.
        Retorna apenas a última data de cada mês para otimizar performance."""
        from datetime import date

        # Data de 13 meses atrás (para garantir 12 meses completos)
        data_inicio = (date.today() - timedelta(days=400)).strftime('%Y-%m-%d')

        # Tentar diferentes formatos de URL
        urls_tentar = [
            f"{API_TAXAS_URL}?$format=json&$top=500000",
            f"{API_TAXAS_URL}(dataInicioPeriodo=@dataInicioPeriodo)?$format=json&$top=500000&@dataInicioPeriodo='{data_inicio}'",
        ]

        response = None
        for url in urls_tentar:
            try:
                response = requests.get(url, timeout=120)
                if response.status_code == 200:
                    break
            except:
                continue

        if response is None or response.status_code != 200:
            return pd.DataFrame()

        try:
            dados = response.json()

            if 'value' not in dados or not dados['value']:
                return pd.DataFrame()

            df = pd.DataFrame(dados['value'])

            # Renomear colunas
            df = df.rename(columns={
                'InicioPeriodo': 'Início Período',
                'FimPeriodo': 'Fim Período',
                'Segmento': 'Segmento',
                'Modalidade': 'Produto',
                'Posicao': 'Posição',
                'InstituicaoFinanceira': 'Instituição Financeira',
                'TaxaJurosAoMes': 'Taxa Mensal (%)',
                'TaxaJurosAoAno': 'Taxa Anual (%)'
            })

            # Converter datas
            df['Fim Período'] = pd.to_datetime(df['Fim Período'])

            # Filtrar últimos 12 meses
            data_limite = pd.Timestamp.today() - pd.DateOffset(months=12)
            df = df[df['Fim Período'] >= data_limite]

            # Criar coluna Ano-Mês para agrupar
            df['AnoMes'] = df['Fim Período'].dt.to_period('M')

            # Para cada combinação (Segmento, Produto, Instituição, AnoMes), pegar a última data
            idx = df.groupby(['Segmento', 'Produto', 'Instituição Financeira', 'AnoMes'], observed=False)['Fim Período'].idxmax()
            df_mensal = df.loc[idx].copy()

            # Criar coluna de data formatada para o gráfico
            df_mensal['Mês'] = df_mensal['Fim Período'].dt.strftime('%b/%y')

            return df_mensal

        except Exception as e:
            return pd.DataFrame()

    st.markdown("### Taxas de Juros por Produto")
    st.caption("Histórico dos últimos 12 meses - API do Banco Central do Brasil")

    with st.expander("ℹ️ Sobre os dados", expanded=False):
        st.markdown("""
        **Fonte:** API do Banco Central do Brasil - Taxas de Juros

        **Histórico:** Última data disponível de cada mês (últimos 12 meses).

        **Posição:** Ranking da instituição para aquele produto/período.
        Posição 1 = menor taxa (melhor para o cliente).
        """)

    st.markdown("---")

    # =============================================================
    # BUSCAR DADOS HISTÓRICOS (12 MESES)
    # =============================================================
    df_taxas = buscar_taxas_bcb_historico()

    if df_taxas.empty:
        st.warning("Nenhum dado encontrado. A API do BCB pode estar indisponível.")
        st.info("Tente novamente em alguns minutos.")
    else:
        # Data mais recente disponível
        data_mais_recente = df_taxas['Fim Período'].max()
        meses_disponiveis = df_taxas['AnoMes'].nunique()

        st.success(f"✅ {len(df_taxas):,} registros | {meses_disponiveis} meses | Até: {data_mais_recente.strftime('%d/%m/%Y')}")

        st.markdown("---")

        # Usar dados da data mais recente para seleção de segmento/produto
        df_recente = df_taxas[df_taxas['Fim Período'] == data_mais_recente]

        # =============================================================
        # DROPDOWN 1: SEGMENTO (PF / PJ)
        # =============================================================
        segmentos = sorted(df_recente['Segmento'].dropna().unique().tolist())

        segmento_sel = st.selectbox(
            "1️⃣ Selecione o Segmento",
            options=segmentos,
            key="tj_segmento",
            help="PF = Pessoa Física, PJ = Pessoa Jurídica"
        )

        if segmento_sel:
            df_seg_recente = df_recente[df_recente['Segmento'] == segmento_sel]

            # =============================================================
            # DROPDOWN 2: PRODUTO (filtrado pelo segmento)
            # =============================================================
            produtos = sorted(df_seg_recente['Produto'].dropna().unique().tolist())

            produto_sel = st.selectbox(
                "2️⃣ Selecione o Produto",
                options=produtos,
                format_func=formatar_modalidade,
                key="tj_produto"
            )

            if produto_sel:
                # Filtrar dados históricos para o segmento e produto
                df_prod_hist = df_taxas[
                    (df_taxas['Segmento'] == segmento_sel) &
                    (df_taxas['Produto'] == produto_sel)
                ]

                st.markdown(f"#### {formatar_modalidade(produto_sel)}")

                # =============================================================
                # MULTISELECT 3: BANCOS (baseado na data mais recente)
                # =============================================================
                df_prod_recente = df_prod_hist[df_prod_hist['Fim Período'] == data_mais_recente]

                # Ordenar por posição (menor = melhor taxa)
                if 'Posição' in df_prod_recente.columns and not df_prod_recente.empty:
                    df_prod_ord = df_prod_recente.sort_values('Posição', ascending=True)
                else:
                    df_prod_ord = df_prod_recente.sort_values('Instituição Financeira')

                bancos_disponiveis = df_prod_ord['Instituição Financeira'].unique().tolist()

                # Top 10 como default
                top_10 = bancos_disponiveis[:10]

                # Ordenar lista com aliases primeiro
                dict_aliases = st.session_state.get('dict_aliases', {})
                bancos_ordenados = ordenar_bancos_com_alias(bancos_disponiveis, dict_aliases)

                bancos_sel = st.multiselect(
                    "3️⃣ Selecione os Bancos (máx 15)",
                    options=bancos_ordenados,
                    default=[b for b in top_10 if b in bancos_ordenados][:10],
                    max_selections=15,
                    key="tj_bancos",
                    help="Top 10 por menor taxa pré-selecionados"
                )

                if not bancos_sel:
                    st.warning("Selecione ao menos um banco.")
                else:
                    # =============================================================
                    # TIPO DE TAXA
                    # =============================================================
                    tipo_taxa = st.radio(
                        "Tipo de taxa",
                        ["Taxa Mensal (%)", "Taxa Anual (%)"],
                        horizontal=True,
                        key="tj_tipo_taxa"
                    )

                    # Filtrar dados históricos para os bancos selecionados
                    df_chart = df_prod_hist[df_prod_hist['Instituição Financeira'].isin(bancos_sel)].copy()
                    df_chart = df_chart.sort_values('Fim Período')

                    # =============================================================
                    # GRÁFICO DE LINHAS - HISTÓRICO 12 MESES
                    # =============================================================
                    fig = px.line(
                        df_chart,
                        x='Fim Período',
                        y=tipo_taxa,
                        color='Instituição Financeira',
                        title=f'{formatar_modalidade(produto_sel)} - {tipo_taxa} (Últimos 12 meses)',
                        labels={
                            'Fim Período': 'Data',
                            tipo_taxa: tipo_taxa,
                            'Instituição Financeira': 'Instituição'
                        },
                        template='plotly_white',
                        markers=True
                    )

                    fig.update_layout(
                        height=500,
                        legend=dict(
                            orientation="h",
                            yanchor="bottom",
                            y=-0.35,
                            xanchor="center",
                            x=0.5
                        ),
                        xaxis_title="",
                        yaxis_title=tipo_taxa,
                        hovermode='x unified',
                        margin=dict(b=100)
                    )

                    fig.update_xaxes(tickformat="%b/%y")
                    fig.update_traces(marker=dict(size=6))

                    st.plotly_chart(fig, width='stretch')

                    # =============================================================
                    # TABELA DE DADOS (data mais recente)
                    # =============================================================
                    with st.expander("📋 Ver ranking atual"):
                        df_rank = df_prod_recente[df_prod_recente['Instituição Financeira'].isin(bancos_sel)]
                        cols_mostrar = ['Posição', 'Instituição Financeira', 'Taxa Mensal (%)', 'Taxa Anual (%)']
                        cols_disp = [c for c in cols_mostrar if c in df_rank.columns]
                        df_display = df_rank[cols_disp].sort_values('Posição' if 'Posição' in cols_disp else tipo_taxa)
                        st.caption(f"Ranking em {data_mais_recente.strftime('%d/%m/%Y')}:")
                        st.dataframe(df_display, width='stretch', hide_index=True)

                    # =============================================================
                    # EXPORTAÇÃO
                    # =============================================================
                    with st.expander("📥 Exportar dados"):
                        csv_data = df_chart.to_csv(index=False, sep=';', decimal=',')
                        st.download_button(
                            label="⬇️ Baixar CSV (histórico)",
                            data=csv_data,
                            file_name=f"taxas_hist_{segmento_sel}_{produto_sel[:20]}.csv",
                            mime="text/csv",
                            key="tj_download_csv"
                        )

elif menu == "Crie sua métrica!":
    if _garantir_dados_principais("Crie sua métrica!"):
        dados_periodos_keys = tuple(sorted(st.session_state['dados_periodos'].keys()))
        primeiro_periodo = next(iter(st.session_state['dados_periodos'].values()))
        colunas_hash = tuple(sorted(primeiro_periodo.columns.tolist()))
        capital_mesclado = st.session_state.get('_dados_capital_mesclados', False)
        periodos_hash = str(hash((dados_periodos_keys, colunas_hash, capital_mesclado)))

        _perf_start("brincar_context")
        brincar_ctx = _get_crie_metrica_context(periodos_hash, dados_periodos_keys)
        print(_perf_log("brincar_context"))

        colunas_numericas = _ajustar_colunas_core_funding(brincar_ctx['colunas_numericas'])
        periodos_disponiveis = brincar_ctx['periodos_disponiveis']
        periodos_dropdown = brincar_ctx['periodos_dropdown']

        # Lista de todos os bancos disponíveis com ordenação por alias
        bancos_todos = brincar_ctx['bancos_todos']
        dict_aliases = st.session_state.get('dict_aliases', {})
        todos_bancos = ordenar_bancos_com_alias(bancos_todos, dict_aliases)

        st.markdown("### construtor de métricas derivadas")
        st.caption("monte uma métrica personalizada combinando variáveis com operações matemáticas")

        # ===== CONSTRUTOR DE FÓRMULA PASSO-A-PASSO =====
        # Inicializa session state para a fórmula
        if 'brincar_formula_steps' not in st.session_state:
            st.session_state['brincar_formula_steps'] = []
        if 'brincar_nome_metrica' not in st.session_state:
            st.session_state['brincar_nome_metrica'] = "Métrica Personalizada"

        col_nome, col_formato = st.columns([2, 1])
        with col_nome:
            nome_metrica = st.text_input(
                "nome da métrica",
                value=st.session_state['brincar_nome_metrica'],
                key="nome_metrica_input"
            )
            st.session_state['brincar_nome_metrica'] = nome_metrica

        with col_formato:
            formato_resultado = st.selectbox(
                "formato do resultado",
                ["Auto", "Valor bruto (R$)", "Percentual (%)", "Múltiplo (x)", "Número"],
                key="formato_resultado_brincar"
            )

        st.markdown("---")
        st.markdown("**construir fórmula**")

        # Interface de construção
        col_var, col_op, col_add = st.columns([2, 1, 1])

        with col_var:
            var_nova = st.selectbox(
                "variável",
                colunas_numericas,
                key="var_nova_brincar"
            )

        with col_op:
            operacao = st.selectbox(
                "operação seguinte",
                ["(fim)", "+", "-", "×", "÷"],
                key="operacao_brincar"
            )

        with col_add:
            st.markdown("<br>", unsafe_allow_html=True)
            if st.button("adicionar", key="btn_add_step", width='stretch'):
                st.session_state['brincar_formula_steps'].append({
                    'variavel': var_nova,
                    'operacao': operacao if operacao != "(fim)" else None
                })
                st.rerun()

        # Exibir fórmula atual
        if st.session_state['brincar_formula_steps']:
            formula_texto = ""
            for i, step in enumerate(st.session_state['brincar_formula_steps']):
                formula_texto += f"**{step['variavel']}**"
                if step['operacao']:
                    formula_texto += f" {step['operacao']} "

            col_formula, col_limpar = st.columns([3, 1])
            with col_formula:
                st.markdown(f"Fórmula: {formula_texto}")
            with col_limpar:
                if st.button("limpar fórmula", key="btn_limpar_formula"):
                    st.session_state['brincar_formula_steps'] = []
                    st.rerun()
        else:
            st.info("adicione variáveis para construir sua fórmula")

        # Função para calcular a métrica derivada
        def calcular_metrica_derivada(df_input, steps):
            if not steps:
                return None

            # Inicializa com a primeira variável
            resultado = df_input[steps[0]['variavel']].copy()

            for i in range(len(steps) - 1):
                op = steps[i]['operacao']
                proxima_var = steps[i + 1]['variavel']

                if op == '+':
                    resultado = resultado + df_input[proxima_var]
                elif op == '-':
                    resultado = resultado - df_input[proxima_var]
                elif op == '×':
                    resultado = resultado * df_input[proxima_var]
                elif op == '÷':
                    # Evita divisão por zero
                    resultado = resultado / df_input[proxima_var].replace(0, np.nan)

            return resultado

        # Função para detectar se é uma razão/divisão
        def formula_eh_divisao(steps):
            for step in steps:
                if step['operacao'] == '÷':
                    return True
            return False

        # ===== SELEÇÃO DE BANCOS =====
        st.markdown("---")
        st.markdown("**seleção de instituições**")

        col_modo, col_config = st.columns([1, 3])

        with col_modo:
            modo_selecao_brincar = st.radio(
                "modo de seleção",
                ["Top N", "Personalizado"],
                index=0,
                key="modo_selecao_brincar"
            )

        bancos_selecionados_brincar = []

        with col_config:
            if modo_selecao_brincar == "Top N":
                col_slider, col_var_ord = st.columns(2)
                with col_slider:
                    top_n_brincar = st.slider("quantidade de bancos", 5, 40, 15, key="top_n_brincar")
                with col_var_ord:
                    prefer_credito = _prefer_carteira_bruta(colunas_numericas)
                    var_ordenacao_brincar = st.selectbox(
                        "ordenar por",
                        colunas_numericas,
                        index=colunas_numericas.index(prefer_credito) if prefer_credito in colunas_numericas else 0,
                        key="var_ordenacao_brincar"
                    )
                # Obtém top N bancos do período mais recente
                periodo_mais_recente = periodos_disponiveis[-1]
                df_recente = get_df_periodo_brincar(periodo_mais_recente).copy()
                df_recente_valid = df_recente.dropna(subset=[var_ordenacao_brincar])
                bancos_top_n = df_recente_valid.nlargest(top_n_brincar, var_ordenacao_brincar)['Instituição'].tolist()
                bancos_selecionados_brincar = bancos_top_n

            else:  # Personalizado
                bancos_custom_brincar = st.multiselect(
                    "adicionar/remover bancos",
                    todos_bancos,
                    max_selections=40,
                    key="bancos_custom_brincar"
                )
                bancos_selecionados_brincar = bancos_custom_brincar

        # ===== TIPO DE VISUALIZAÇÃO =====
        st.markdown("---")
        st.markdown("**visualização**")

        tipo_visualizacao = st.radio(
            "tipo de gráfico",
            ["Scatter Plot", "Deltas", "Ranking (barras)"],
            horizontal=True,
            key="tipo_viz_brincar"
        )

        # ===== CALCULAR E VISUALIZAR =====
        if st.session_state['brincar_formula_steps'] and bancos_selecionados_brincar:
            steps = st.session_state['brincar_formula_steps']

            # Verifica se a fórmula está completa (última operação é None ou não tem operação pendente)
            formula_completa = steps[-1]['operacao'] is None

            if not formula_completa:
                st.warning("adicione mais uma variável ou selecione '(fim)' como operação para completar a fórmula")
            else:
                # ===== SCATTER PLOT =====
                if tipo_visualizacao == "Scatter Plot":
                    st.markdown("---")
                    col_periodo, col_eixo_x, col_eixo_y, col_tamanho = st.columns(4)

                    with col_periodo:
                        periodo_scatter_brincar = st.selectbox(
                            "período",
                            periodos_dropdown,
                            index=0,
                            key="periodo_scatter_brincar",
                            format_func=periodo_para_exibicao
                        )

                    with col_eixo_x:
                        opcoes_eixo = ['Métrica Derivada'] + colunas_numericas
                        eixo_x_brincar = st.selectbox(
                            "eixo X",
                            opcoes_eixo,
                            index=0,
                            key="eixo_x_brincar"
                        )

                    with col_eixo_y:
                        eixo_y_brincar = st.selectbox(
                            "eixo Y",
                            opcoes_eixo,
                            index=min(1, len(opcoes_eixo) - 1),
                            key="eixo_y_brincar"
                        )

                    with col_tamanho:
                        opcoes_tamanho = ['Tamanho Fixo', 'Métrica Derivada'] + colunas_numericas
                        var_tamanho_brincar = st.selectbox(
                            "tamanho",
                            opcoes_tamanho,
                            index=0,
                            key="var_tamanho_brincar"
                        )

                    # Filtrar dados para o período
                    df_periodo = get_df_periodo_brincar(periodo_scatter_brincar).copy()
                    # Garantir coluna canônica de Basileia (mesma normalização do Scatter Plot principal)
                    df_periodo = _garantir_indice_basileia_coluna(df_periodo)
                    df_scatter_brincar = df_periodo[df_periodo['Instituição'].isin(bancos_selecionados_brincar)].copy()

                    # Calcular métrica derivada
                    df_scatter_brincar['Métrica Derivada'] = calcular_metrica_derivada(df_scatter_brincar, steps)

                    # Remover linhas com NaN na métrica
                    df_scatter_brincar = df_scatter_brincar.dropna(subset=['Métrica Derivada'])

                    if len(df_scatter_brincar) > 0:
                        # Preparar dados para o gráfico
                        def get_format_for_var(var_name):
                            if var_name == 'Métrica Derivada':
                                if formato_resultado == "Percentual (%)":
                                    return {'tickformat': '.2f', 'ticksuffix': '%', 'multiplicador': 100}
                                elif formato_resultado == "Valor bruto (R$)":
                                    return {'tickformat': ',.0f', 'ticksuffix': 'M', 'multiplicador': 1/1e6}
                                elif formato_resultado == "Múltiplo (x)":
                                    return {'tickformat': '.2f', 'ticksuffix': 'x', 'multiplicador': 1}
                                elif formato_resultado == "Auto":
                                    if formula_eh_divisao(steps):
                                        return {'tickformat': '.2f', 'ticksuffix': 'x', 'multiplicador': 1}
                                    else:
                                        return {'tickformat': ',.0f', 'ticksuffix': 'M', 'multiplicador': 1/1e6}
                                else:
                                    return {'tickformat': '.2f', 'ticksuffix': '', 'multiplicador': 1}
                            else:
                                serie_ref = df_scatter_brincar[var_name] if var_name in df_scatter_brincar.columns else None
                                return get_axis_format(var_name, serie_ref)

                        format_x = get_format_for_var(eixo_x_brincar)
                        format_y = get_format_for_var(eixo_y_brincar)

                        df_scatter_brincar['x_display'] = _calcular_valores_display(
                            df_scatter_brincar[eixo_x_brincar], eixo_x_brincar, format_x
                        )
                        df_scatter_brincar['y_display'] = _calcular_valores_display(
                            df_scatter_brincar[eixo_y_brincar], eixo_y_brincar, format_y
                        )

                        if var_tamanho_brincar == 'Tamanho Fixo':
                            tamanho_constante = 25
                        else:
                            format_size = get_format_for_var(var_tamanho_brincar)
                            size_display = _calcular_valores_display(
                                df_scatter_brincar[var_tamanho_brincar], var_tamanho_brincar, format_size
                            )
                            df_scatter_brincar['size_display'] = size_display.abs()

                        fig_scatter_brincar = go.Figure()
                        cores_plotly = px.colors.qualitative.Plotly
                        idx_cor = 0

                        for instituicao in df_scatter_brincar['Instituição'].unique():
                            df_inst = df_scatter_brincar[df_scatter_brincar['Instituição'] == instituicao]
                            cor = obter_cor_banco(instituicao)
                            if not cor:
                                cor = cores_plotly[idx_cor % len(cores_plotly)]
                                idx_cor += 1

                            if var_tamanho_brincar == 'Tamanho Fixo':
                                marker_size = tamanho_constante
                            else:
                                max_size = df_scatter_brincar['size_display'].max()
                                if max_size > 0:
                                    marker_size = df_inst['size_display'] / max_size * 100
                                else:
                                    marker_size = 25

                            eixo_x_label = nome_metrica if eixo_x_brincar == 'Métrica Derivada' else eixo_x_brincar
                            eixo_y_label = nome_metrica if eixo_y_brincar == 'Métrica Derivada' else eixo_y_brincar

                            fig_scatter_brincar.add_trace(go.Scatter(
                                x=df_inst['x_display'],
                                y=df_inst['y_display'],
                                mode='markers',
                                name=instituicao,
                                marker=dict(size=marker_size, color=cor, opacity=1.0, line=dict(width=1, color='white')),
                                hovertemplate=f'<b>{instituicao}</b><br>{eixo_x_label}: %{{x:{format_x["tickformat"]}}}{format_x["ticksuffix"]}<br>{eixo_y_label}: %{{y:{format_y["tickformat"]}}}{format_y["ticksuffix"]}<extra></extra>'
                            ))

                        titulo_scatter = f'{nome_metrica}: {eixo_y_brincar} vs {eixo_x_brincar} - {periodo_scatter_brincar}'

                        fig_scatter_brincar.update_layout(
                            title=titulo_scatter,
                            xaxis_title=eixo_x_label,
                            yaxis_title=eixo_y_label,
                            height=650,
                            plot_bgcolor='#f8f9fa',
                            paper_bgcolor='white',
                            showlegend=True,
                            legend=dict(orientation="v", yanchor="top", y=1, xanchor="left", x=1.02),
                            xaxis=dict(tickformat=format_x['tickformat'], ticksuffix=format_x['ticksuffix']),
                            yaxis=dict(tickformat=format_y['tickformat'], ticksuffix=format_y['ticksuffix']),
                            font=dict(family='IBM Plex Sans')
                        )

                        st.plotly_chart(fig_scatter_brincar, width='stretch')

                        # Tabela e exportação
                        st.markdown("#### Exportar")
                        # Prepara dados para exportação
                        df_export = df_scatter_brincar[['Instituição', eixo_x_brincar, eixo_y_brincar]].copy()
                        df_export['Período'] = periodo_scatter_brincar

                        # Adiciona componentes da fórmula
                        componentes = list(set([s['variavel'] for s in steps]))
                        for comp in componentes:
                            if comp not in df_export.columns:
                                df_export[comp] = df_scatter_brincar[comp]

                        # Reordena colunas
                        cols_ordem = ['Período', 'Instituição', 'Métrica Derivada'] + [c for c in df_export.columns if c not in ['Período', 'Instituição', 'Métrica Derivada', eixo_x_brincar, eixo_y_brincar]]
                        if eixo_x_brincar != 'Métrica Derivada':
                            cols_ordem.append(eixo_x_brincar)
                        if eixo_y_brincar != 'Métrica Derivada' and eixo_y_brincar not in cols_ordem:
                            cols_ordem.append(eixo_y_brincar)

                        df_export['Métrica Derivada'] = df_scatter_brincar['Métrica Derivada']
                        df_export = df_export[[c for c in cols_ordem if c in df_export.columns]]

                        st.dataframe(df_export, width='stretch', hide_index=True)

                        col_excel, col_csv = st.columns(2)
                        with col_excel:
                            buffer_excel = BytesIO()
                            with pd.ExcelWriter(buffer_excel, engine='xlsxwriter') as writer:
                                df_export.to_excel(writer, index=False, sheet_name='dados')
                            buffer_excel.seek(0)
                            st.download_button(
                                label="Download Excel",
                                data=buffer_excel,
                                file_name=f"Brincar_Scatter_{nome_metrica.replace(' ', '_')}_{periodo_scatter_brincar.replace('/', '-')}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key="export_excel_scatter_brincar",
                                use_container_width=True,
                            )
                        with col_csv:
                            csv_data = df_export.to_csv(index=False)
                            st.download_button(
                                label="exportar CSV",
                                data=csv_data,
                                file_name=f"Brincar_Scatter_{nome_metrica.replace(' ', '_')}_{periodo_scatter_brincar.replace('/', '-')}.csv",
                                mime="text/csv",
                                key="export_csv_scatter_brincar",
                                use_container_width=True,
                            )
                    else:
                        st.warning("sem dados válidos para exibir no scatter plot")

                # ===== DELTAS =====
                elif tipo_visualizacao == "Deltas":
                    st.markdown("---")
                    col_p1, col_p2, col_tipo_var = st.columns([2, 2, 1])

                    with col_p1:
                        indice_inicial_brincar = 1 if len(periodos_dropdown) > 1 else 0
                        periodo_inicial_brincar = st.selectbox(
                            "período inicial",
                            periodos_dropdown,
                            index=indice_inicial_brincar,
                            key="periodo_inicial_brincar",
                            format_func=periodo_para_exibicao
                        )
                    with col_p2:
                        periodo_subsequente_brincar = st.selectbox(
                            "período subsequente",
                            periodos_dropdown,
                            index=0,
                            key="periodo_subsequente_brincar",
                            format_func=periodo_para_exibicao
                        )
                    with col_tipo_var:
                        tipo_variacao_brincar = st.radio(
                            "ordenar por",
                            ["Δ absoluto", "Δ %"],
                            index=1,
                            key="tipo_variacao_brincar",
                            horizontal=True
                        )

                    # Validação de períodos
                    idx_ini = periodos_disponiveis.index(periodo_inicial_brincar)
                    idx_sub = periodos_disponiveis.index(periodo_subsequente_brincar)
                    periodo_valido = idx_sub > idx_ini

                    if not periodo_valido:
                        st.warning("o período subsequente deve ser posterior ao período inicial")
                    else:
                        # Filtra dados para os dois períodos
                        df_inicial = get_df_periodo_brincar(periodo_inicial_brincar).copy()
                        df_subsequente = get_df_periodo_brincar(periodo_subsequente_brincar).copy()

                        # Calcular métrica derivada para ambos os períodos
                        df_inicial_calc = df_inicial[df_inicial['Instituição'].isin(bancos_selecionados_brincar)].copy()
                        df_subsequente_calc = df_subsequente[df_subsequente['Instituição'].isin(bancos_selecionados_brincar)].copy()

                        df_inicial_calc['Métrica Derivada'] = calcular_metrica_derivada(df_inicial_calc, steps)
                        df_subsequente_calc['Métrica Derivada'] = calcular_metrica_derivada(df_subsequente_calc, steps)

                        # Determinar formato
                        if formato_resultado == "Percentual (%)":
                            format_info = {'tickformat': '.2f', 'ticksuffix': '%', 'multiplicador': 100}
                        elif formato_resultado == "Valor bruto (R$)":
                            format_info = {'tickformat': ',.0f', 'ticksuffix': 'M', 'multiplicador': 1/1e6}
                        elif formato_resultado == "Múltiplo (x)":
                            format_info = {'tickformat': '.2f', 'ticksuffix': 'x', 'multiplicador': 1}
                        elif formato_resultado == "Auto":
                            if formula_eh_divisao(steps):
                                format_info = {'tickformat': '.2f', 'ticksuffix': 'x', 'multiplicador': 1}
                            else:
                                format_info = {'tickformat': ',.0f', 'ticksuffix': 'M', 'multiplicador': 1/1e6}
                        else:
                            format_info = {'tickformat': '.2f', 'ticksuffix': '', 'multiplicador': 1}

                        # Prepara dados para o gráfico (join vetorizado por instituição)
                        dados_grafico_brincar = []
                        serie_ini = df_inicial_calc.set_index('Instituição')['Métrica Derivada']
                        serie_sub = df_subsequente_calc.set_index('Instituição')['Métrica Derivada']

                        for instituicao in bancos_selecionados_brincar:
                            if instituicao not in serie_ini.index or instituicao not in serie_sub.index:
                                continue

                            v_ini = serie_ini.loc[instituicao]
                            v_sub = serie_sub.loc[instituicao]

                            if pd.isna(v_ini) or pd.isna(v_sub):
                                continue

                            delta_absoluto = v_sub - v_ini

                            # Formata delta texto
                            if formato_resultado == "Percentual (%)" or (formato_resultado == "Auto" and formula_eh_divisao(steps)):
                                delta_texto = f"{delta_absoluto * format_info['multiplicador']:+.2f}{format_info['ticksuffix']}"
                            elif formato_resultado == "Valor bruto (R$)" or (formato_resultado == "Auto" and not formula_eh_divisao(steps)):
                                delta_texto = f"R$ {delta_absoluto/1e6:+,.0f}MM".replace(",", ".")
                            else:
                                delta_texto = f"{delta_absoluto:+.2f}"

                            # Variação percentual
                            if v_ini == 0:
                                if delta_absoluto > 0:
                                    variacao_pct = float('inf')
                                    variacao_texto = "+∞"
                                elif delta_absoluto < 0:
                                    variacao_pct = float('-inf')
                                    variacao_texto = "-∞"
                                else:
                                    variacao_pct = 0
                                    variacao_texto = "0.0%"
                            else:
                                variacao_pct = ((v_sub - v_ini) / abs(v_ini)) * 100
                                variacao_texto = f"{variacao_pct:+.1f}%"

                            dados_grafico_brincar.append({
                                'instituicao': instituicao,
                                'valor_ini': v_ini,
                                'valor_sub': v_sub,
                                'delta': delta_absoluto,
                                'delta_texto': delta_texto,
                                'variacao_pct': variacao_pct if not (variacao_pct == float('inf') or variacao_pct == float('-inf')) else (1e10 if variacao_pct > 0 else -1e10),
                                'variacao_texto': variacao_texto
                            })

                        if dados_grafico_brincar:
                            # Ordena pela variação
                            if tipo_variacao_brincar == "Δ %":
                                dados_grafico_brincar = sorted(dados_grafico_brincar, key=lambda x: x['variacao_pct'], reverse=True)
                            else:
                                dados_grafico_brincar = sorted(dados_grafico_brincar, key=lambda x: x['delta'], reverse=True)

                            # Cria o gráfico estilo lollipop
                            fig_delta_brincar = go.Figure()

                            for i, dado in enumerate(dados_grafico_brincar):
                                inst = dado['instituicao']
                                y_ini = dado['valor_ini'] * format_info['multiplicador']
                                y_sub = dado['valor_sub'] * format_info['multiplicador']
                                delta_positivo = dado['delta'] > 0

                                cor_sub = '#2E7D32' if delta_positivo else '#C62828'

                                # Linha conectando os dois pontos
                                fig_delta_brincar.add_trace(go.Scatter(
                                    x=[inst, inst],
                                    y=[y_ini, y_sub],
                                    mode='lines',
                                    line=dict(color='#9E9E9E', width=2),
                                    showlegend=False,
                                    hoverinfo='skip'
                                ))

                                # Bolinha do período inicial
                                fig_delta_brincar.add_trace(go.Scatter(
                                    x=[inst],
                                    y=[y_ini],
                                    mode='markers',
                                    marker=dict(size=12, color='#424242', line=dict(width=1, color='white')),
                                    name=periodo_inicial_brincar if i == 0 else None,
                                    showlegend=(i == 0),
                                    legendgroup='inicial',
                                    hovertemplate=f'<b>{inst}</b><br>{periodo_inicial_brincar}: %{{y:{format_info["tickformat"]}}}{format_info["ticksuffix"]}<extra></extra>'
                                ))

                                # Bolinha do período subsequente
                                fig_delta_brincar.add_trace(go.Scatter(
                                    x=[inst],
                                    y=[y_sub],
                                    mode='markers',
                                    marker=dict(size=12, color=cor_sub, line=dict(width=1, color='white')),
                                    name=periodo_subsequente_brincar if i == 0 else None,
                                    showlegend=(i == 0),
                                    legendgroup='subsequente',
                                    customdata=[[dado['delta_texto'], dado['variacao_texto']]],
                                    hovertemplate=f'<b>{inst}</b><br>{periodo_subsequente_brincar}: %{{y:{format_info["tickformat"]}}}{format_info["ticksuffix"]}<br>Δ: %{{customdata[0]}}<br>Variação: %{{customdata[1]}}<extra></extra>'
                                ))

                            titulo_delta_brincar = f"{nome_metrica}: {periodo_inicial_brincar} → {periodo_subsequente_brincar}"

                            fig_delta_brincar.update_layout(
                                title=dict(
                                    text=titulo_delta_brincar,
                                    font=dict(size=16, family='IBM Plex Sans')
                                ),
                                height=max(400, len(dados_grafico_brincar) * 25 + 150),
                                plot_bgcolor='#f8f9fa',
                                paper_bgcolor='white',
                                showlegend=True,
                                legend=dict(
                                    orientation="h",
                                    yanchor="bottom",
                                    y=1.02,
                                    xanchor="left",
                                    x=0
                                ),
                                xaxis=dict(
                                    showgrid=False,
                                    tickangle=45 if len(dados_grafico_brincar) > 10 else 0,
                                    tickfont=dict(size=10)
                                ),
                                yaxis=dict(
                                    showgrid=True,
                                    gridcolor='#e0e0e0',
                                    tickformat=format_info['tickformat'],
                                    ticksuffix=format_info['ticksuffix'],
                                    title=nome_metrica
                                ),
                                font=dict(family='IBM Plex Sans'),
                                margin=dict(l=60, r=20, t=80, b=100)
                            )

                            st.plotly_chart(fig_delta_brincar, width='stretch', config={'displayModeBar': False})

                            # Tabela e exportação
                            st.markdown("#### Exportar")
                            df_resumo_brincar = pd.DataFrame(dados_grafico_brincar)
                            df_resumo_brincar = df_resumo_brincar.rename(columns={
                                'instituicao': 'Instituição',
                                'valor_ini': periodo_inicial_brincar,
                                'valor_sub': periodo_subsequente_brincar,
                                'delta_texto': 'Delta',
                                'variacao_texto': 'Variação %'
                            })

                            # Adiciona componentes da fórmula
                            componentes = list(set([s['variavel'] for s in steps]))
                            df_export_delta = df_resumo_brincar[['Instituição', periodo_inicial_brincar, periodo_subsequente_brincar, 'Delta', 'Variação %']].copy()

                            st.dataframe(df_export_delta, width='stretch', hide_index=True)

                            col_excel, col_csv, col_png = st.columns(3)
                            with col_excel:
                                buffer_excel = BytesIO()
                                with pd.ExcelWriter(buffer_excel, engine='xlsxwriter') as writer:
                                    df_export_delta.to_excel(writer, index=False, sheet_name='deltas')
                                buffer_excel.seek(0)
                                st.download_button(
                                    label="Download Excel",
                                    data=buffer_excel,
                                    file_name=f"Brincar_Deltas_{nome_metrica.replace(' ', '_')}_{periodo_inicial_brincar.replace('/', '-')}_{periodo_subsequente_brincar.replace('/', '-')}.xlsx",
                                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                    key="export_excel_delta_brincar",
                                    use_container_width=True,
                                )
                            with col_csv:
                                csv_data = df_export_delta.to_csv(index=False)
                                st.download_button(
                                    label="exportar CSV",
                                    data=csv_data,
                                    file_name=f"Brincar_Deltas_{nome_metrica.replace(' ', '_')}_{periodo_inicial_brincar.replace('/', '-')}_{periodo_subsequente_brincar.replace('/', '-')}.csv",
                                    mime="text/csv",
                                    key="export_csv_delta_brincar",
                                    use_container_width=True,
                                )
                            with col_png:
                                png_delta_brincar = _plotly_fig_to_png_bytes(fig_delta_brincar)
                                if png_delta_brincar:
                                    st.download_button(
                                        label="exportar gráfico PNG",
                                        data=png_delta_brincar,
                                        file_name=f"Brincar_Deltas_{nome_metrica.replace(' ', '_')}_{periodo_inicial_brincar.replace('/', '-')}_{periodo_subsequente_brincar.replace('/', '-')}.png",
                                        mime="image/png",
                                        key="export_png_delta_brincar",
                                        use_container_width=True,
                                    )
                        else:
                            st.info("sem dados válidos para exibir")

                # ===== RANKING (BARRAS) =====
                elif tipo_visualizacao == "Ranking (barras)":
                    st.markdown("---")
                    col_periodo_rank, col_ordem, col_media = st.columns([2, 1, 1])

                    with col_periodo_rank:
                        periodo_ranking = st.selectbox(
                            "período",
                            periodos_dropdown,
                            index=0,
                            key="periodo_ranking_brincar",
                            format_func=periodo_para_exibicao
                        )

                    with col_ordem:
                        ordem_ranking = st.radio(
                            "ordenação",
                            ["Maior → Menor", "Menor → Maior"],
                            horizontal=True,
                            key="ordem_ranking_brincar"
                        )

                    with col_media:
                        mostrar_media = st.checkbox("mostrar média do grupo", value=True, key="mostrar_media_brincar")

                    # Filtrar dados para o período
                    df_periodo_rank = get_df_periodo_brincar(periodo_ranking).copy()
                    df_ranking = df_periodo_rank[df_periodo_rank['Instituição'].isin(bancos_selecionados_brincar)].copy()

                    # Calcular métrica derivada
                    df_ranking['Métrica Derivada'] = calcular_metrica_derivada(df_ranking, steps)
                    df_ranking = df_ranking.dropna(subset=['Métrica Derivada'])

                    if len(df_ranking) > 0:
                        # Ordenar
                        ascending = ordem_ranking == "Menor → Maior"
                        df_ranking = df_ranking.sort_values('Métrica Derivada', ascending=ascending)

                        # Determinar formato
                        if formato_resultado == "Percentual (%)":
                            format_info = {'tickformat': '.2f', 'ticksuffix': '%', 'multiplicador': 100}
                        elif formato_resultado == "Valor bruto (R$)":
                            format_info = {'tickformat': ',.0f', 'ticksuffix': 'M', 'multiplicador': 1/1e6}
                        elif formato_resultado == "Múltiplo (x)":
                            format_info = {'tickformat': '.2f', 'ticksuffix': 'x', 'multiplicador': 1}
                        elif formato_resultado == "Auto":
                            if formula_eh_divisao(steps):
                                format_info = {'tickformat': '.2f', 'ticksuffix': 'x', 'multiplicador': 1}
                            else:
                                format_info = {'tickformat': ',.0f', 'ticksuffix': 'M', 'multiplicador': 1/1e6}
                        else:
                            format_info = {'tickformat': '.2f', 'ticksuffix': '', 'multiplicador': 1}

                        # Preparar valores para exibição
                        df_ranking['valor_display'] = df_ranking['Métrica Derivada'] * format_info['multiplicador']

                        # Cores por instituição
                        cores = []
                        cores_plotly = px.colors.qualitative.Plotly
                        idx_cor = 0
                        for inst in df_ranking['Instituição']:
                            cor = obter_cor_banco(inst)
                            if not cor:
                                cor = cores_plotly[idx_cor % len(cores_plotly)]
                                idx_cor += 1
                            cores.append(cor)

                        fig_ranking = go.Figure()

                        fig_ranking.add_trace(go.Bar(
                            x=df_ranking['Instituição'],
                            y=df_ranking['valor_display'],
                            marker=dict(color=cores, line=dict(width=1, color='white')),
                            hovertemplate='<b>%{x}</b><br>' + nome_metrica + ': %{y:' + format_info['tickformat'] + '}' + format_info['ticksuffix'] + '<extra></extra>'
                        ))

                        # Adicionar linha de média
                        if mostrar_media:
                            media_valor = df_ranking['valor_display'].mean()
                            fig_ranking.add_hline(
                                y=media_valor,
                                line_dash="dash",
                                line_color="#FF6B6B",
                                line_width=2,
                                annotation_text=f"Média: {media_valor:{format_info['tickformat']}}{format_info['ticksuffix']}",
                                annotation_position="top right",
                                annotation_font=dict(color="#FF6B6B", size=12)
                            )

                        titulo_ranking = f"{nome_metrica} - Ranking {periodo_ranking}"

                        fig_ranking.update_layout(
                            title=dict(
                                text=titulo_ranking,
                                font=dict(size=16, family='IBM Plex Sans')
                            ),
                            height=max(400, len(df_ranking) * 25 + 150),
                            plot_bgcolor='#f8f9fa',
                            paper_bgcolor='white',
                            showlegend=False,
                            xaxis=dict(
                                showgrid=False,
                                tickangle=45 if len(df_ranking) > 10 else 0,
                                tickfont=dict(size=10)
                            ),
                            yaxis=dict(
                                showgrid=True,
                                gridcolor='#e0e0e0',
                                tickformat=format_info['tickformat'],
                                ticksuffix=format_info['ticksuffix'],
                                title=nome_metrica
                            ),
                            font=dict(family='IBM Plex Sans'),
                            margin=dict(l=60, r=20, t=60, b=100)
                        )

                        st.plotly_chart(fig_ranking, width='stretch', config={'displayModeBar': False})

                        # Tabela e exportação
                        st.markdown("#### Exportar")
                        # Prepara dados para exportação
                        df_export_rank = df_ranking[['Instituição']].copy()
                        df_export_rank['Período'] = periodo_ranking
                        df_export_rank[nome_metrica] = df_ranking['Métrica Derivada']

                        # Adiciona componentes da fórmula
                        componentes = list(set([s['variavel'] for s in steps]))
                        for comp in componentes:
                            if comp in df_ranking.columns:
                                df_export_rank[comp] = df_ranking[comp].values

                        # Reordena colunas
                        cols_ordem = ['Período', 'Instituição', nome_metrica] + componentes
                        df_export_rank = df_export_rank[[c for c in cols_ordem if c in df_export_rank.columns]]

                        st.dataframe(df_export_rank, width='stretch', hide_index=True)

                        col_excel, col_csv = st.columns(2)
                        with col_excel:
                            buffer_excel = BytesIO()
                            with pd.ExcelWriter(buffer_excel, engine='xlsxwriter') as writer:
                                df_export_rank.to_excel(writer, index=False, sheet_name='ranking')
                            buffer_excel.seek(0)
                            st.download_button(
                                label="Download Excel",
                                data=buffer_excel,
                                file_name=f"Brincar_Ranking_{nome_metrica.replace(' ', '_')}_{periodo_ranking.replace('/', '-')}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                key="export_excel_ranking_brincar",
                                use_container_width=True,
                            )
                        with col_csv:
                            csv_data = df_export_rank.to_csv(index=False)
                            st.download_button(
                                label="exportar CSV",
                                data=csv_data,
                                file_name=f"Brincar_Ranking_{nome_metrica.replace(' ', '_')}_{periodo_ranking.replace('/', '-')}.csv",
                                mime="text/csv",
                                key="export_csv_ranking_brincar",
                                use_container_width=True,
                            )
                    else:
                        st.warning("sem dados válidos para exibir no ranking")

        elif not st.session_state['brincar_formula_steps']:
            st.info("construa uma fórmula adicionando variáveis para começar a análise")
        else:
            st.info("selecione instituições para comparar")

    else:
        st.caption("Use o botão de carregamento acima para iniciar a aba de métricas personalizadas.")

elif menu == "Atualizar Base":
    st.markdown("## Atualização Base")
    st.markdown("painel unificado para extração e publicação dos dados do IFData/BCB")
    st.markdown("---")

    # Importar o gerenciador de cache unificado
    from utils.ifdata_cache import CacheManager, CACHES_INFO, gerar_periodos_trimestrais as gerar_periodos_cache

    # Inicializar gerenciador
    if 'cache_manager' not in st.session_state:
        st.session_state['cache_manager'] = CacheManager()
    cache_manager = st.session_state['cache_manager']

    if 'df_aliases' in st.session_state:
        st.success(f"{len(st.session_state['df_aliases'])} aliases carregados")
    else:
        st.error("aliases não encontrados")

    st.markdown("### Extração de Dados (Admin)")

    senha_input = st.text_input("senha de administrador", type="password", key="senha_admin_atualizacao_nova")

    st.markdown("---")
    st.markdown("### Status dos Caches")

    # Verificar status no GitHub Releases
    github_status = verificar_caches_github()
    gh_caches = github_status.get('caches', {})
    caches_info = CACHES_INFO
    caches_disponiveis = _ordenar_opcoes_cache_atualizacao(cache_manager.listar_caches(), caches_info)

    status_data = []
    for tipo_cache in caches_disponiveis:
        info = cache_manager.info(tipo_cache)
        cache_info = caches_info.get(tipo_cache, {})
        gh_info = gh_caches.get(tipo_cache, {})
        existe_local = info.get("existe", False)
        existe_github = gh_info.get("existe", False)
        periodo_inicial, periodo_final = _intervalo_periodos_cache(info) if existe_local else ("-", "-")

        status_data.append({
            "Cache": cache_info.get("nome_exibicao", tipo_cache),
            "Status": _status_cache_atualizacao(info, gh_info),
            "Local": "Sim" if existe_local else "Não",
            "GitHub": "Sim" if existe_github else "Não",
            "Versão local": _versao_local_cache(info) if existe_local else "-",
            "Período inicial": periodo_inicial,
            "Período final": periodo_final,
            "Períodos": str(info.get("total_periodos", 0)) if existe_local else "-",
            "Registros": str(info.get("total_registros", 0)) if existe_local else "-",
            "Tamanho GH": gh_info.get("tamanho_fmt", "-") if existe_github else "-",
        })

    total_local = sum(1 for s in status_data if s["Local"] == "Sim")
    total_github = sum(1 for s in status_data if s["GitHub"] == "Sim")
    total_efemero = sum(1 for s in status_data if s["Status"] == "Somente local")

    col_r1, col_r2, col_r3 = st.columns(3)
    with col_r1:
        st.metric("Caches locais", f"{total_local}/{len(status_data)}")
    with col_r2:
        st.metric("Caches publicados", f"{total_github}/{len(status_data)}")
    with col_r3:
        st.metric("Somente local", total_efemero)

    if total_efemero > 0:
        caches_efemeros = [s["Cache"] for s in status_data if s["Status"] == "Somente local"]
        st.warning(
            "Caches salvos apenas localmente serão perdidos em restart do Streamlit Cloud. "
            f"Pendentes de publicação: {', '.join(caches_efemeros)}."
        )

    with st.expander("ver detalhes dos caches", expanded=False):
        df_status = pd.DataFrame(status_data)
        st.dataframe(df_status, width='stretch', hide_index=True)
        st.caption("Status publicado = persistido em GitHub Releases. Status somente local = efêmero no Streamlit Cloud.")
        if not github_status.get('release_existe'):
            st.error(f"Release não acessível: {github_status.get('erro', 'erro desconhecido')}")
        else:
            st.caption(f"Repositório: `{github_status.get('repo')}` | Tag: `{github_status.get('tag')}`")

    if senha_input == SENHA_ADMIN:

        # =============================================================
        # SELEÇÃO DO CACHE A ATUALIZAR
        # =============================================================
        st.markdown("#### 1. Selecione o cache a atualizar")

        # Opções de cache com descrição em ordem racional
        opcoes_cache = {
            "principal": "Resumo (Rel. 1) - variáveis selecionadas",
            "capital": "Capital Regulatório (Rel. 5) - variáveis selecionadas",
            "ativo": "Ativo (Rel. 2) - TODAS as variáveis",
            "passivo": "Passivo (Rel. 3) - TODAS as variáveis",
            "dre": "DRE (Rel. 4) - TODAS as variáveis",
            "principal_individual": "Resumo Individual (Rel. 1) - variáveis selecionadas",
            "dre_individual": "DRE Individual (Rel. 4) - TODAS as variáveis",
            "carteira_pf": "Carteira PF (Rel. 11) - TODAS as variáveis",
            "carteira_pj": "Carteira PJ (Rel. 13) - TODAS as variáveis",
            "carteira_instrumentos": "Carteira Instrumentos 4.966 (Rel. 16) - TODAS as variáveis",
            "taxas_juros": "Taxas de Juros (API BCB) - TODOS produtos/instituições",
            "bloprudencial": "Conglomerados Prudenciais (BLOPRUDENCIAL) - CSV mensal",
        }
        caches_dropdown = [cache for cache in caches_disponiveis if cache in opcoes_cache]

        cache_selecionado = st.selectbox(
            "cache para atualizar",
            options=caches_dropdown,
            format_func=lambda x: opcoes_cache[x],
            key="cache_selecionado"
        )

        # Flag para identificar tipo de extração
        is_taxas_juros = (cache_selecionado == "taxas_juros")
        is_bloprudencial = (cache_selecionado == "bloprudencial")

        # Mostrar status do cache selecionado
        if is_bloprudencial:
            base_bloprud = Path("data/cache/bcb_bloprudencial")
            zips_dir = base_bloprud / "zips"
            csv_dir = base_bloprud / "csv"
            total_zips = len(list(zips_dir.glob("*.zip"))) if zips_dir.exists() else 0
            total_csv = len(list(csv_dir.glob("*.csv"))) if csv_dir.exists() else 0
            if total_zips > 0 or total_csv > 0:
                st.info(f"Cache atual BLOPRUDENCIAL: {total_zips} ZIP(s), {total_csv} CSV(s)")
            else:
                st.warning("Cache BLOPRUDENCIAL ainda não existe")
        else:
            info_selecionado = cache_manager.info(cache_selecionado)
            if info_selecionado.get("existe"):
                st.info(f"Cache atual: {info_selecionado.get('total_periodos', 0)} períodos, {info_selecionado.get('total_registros', 0):,} registros")
            else:
                st.warning(f"Cache '{cache_selecionado}' não existe ainda")

        # =============================================================
        # MODO DE ATUALIZAÇÃO
        # =============================================================
        st.markdown("#### 2. Modo de atualização")

        modo_atualizacao = st.radio(
            "modo",
            options=["incremental", "overwrite"],
            format_func=lambda x: "Incremental (adiciona/atualiza períodos)" if x == "incremental" else "Overwrite (substitui todo o cache)",
            horizontal=True,
            key="modo_atualizacao"
        )

        if modo_atualizacao == "overwrite":
            st.warning("Modo OVERWRITE: todos os dados existentes serão substituídos!")

        # =============================================================
        # SELEÇÃO DE PERÍODOS
        # =============================================================
        st.markdown("#### 3. Selecione o período de extração")

        # Taxas de Juros usa seleção de data (diário), demais usam trimestral
        if is_taxas_juros:
            st.caption("⚠️ Taxas de Juros: extração completa de TODOS os produtos e TODAS as instituições")

            col_data1, col_data2 = st.columns(2)

            hoje = datetime.now()
            data_minima_tj = hoje - timedelta(days=365*3)  # 3 anos de histórico

            with col_data1:
                data_inicio_tj = st.date_input(
                    "Data inicial",
                    value=hoje - timedelta(days=365),  # 1 ano atrás por padrão
                    min_value=data_minima_tj.date(),
                    max_value=hoje.date(),
                    key="taxas_juros_data_inicio_extracao",
                    format="DD/MM/YYYY"
                )

            with col_data2:
                data_fim_tj = st.date_input(
                    "Data final",
                    value=hoje.date(),
                    min_value=data_minima_tj.date(),
                    max_value=hoje.date(),
                    key="taxas_juros_data_fim_extracao",
                    format="DD/MM/YYYY"
                )

            st.caption(f"Período selecionado: {data_inicio_tj.strftime('%d/%m/%Y')} até {data_fim_tj.strftime('%d/%m/%Y')}")
            st.info("A extração inclui paginação completa ($skip/$top) para garantir que todos os dados sejam capturados sem truncamento.")

            # Não precisa de periodos_extrair para taxas_juros
            periodos_extrair = None

        elif is_bloprudencial:
            st.caption("BLOPRUDENCIAL: extração mensal via GET estático no site do BCB")
            col1, col2 = st.columns(2)
            with col1:
                ano_i = st.selectbox("ano inicial", range(2015, 2031), index=10, key="ano_i_bloprudencial")
                mes_i = st.selectbox("mês inicial", [f"{m:02d}" for m in range(1, 13)], index=7, key="mes_i_bloprudencial")
            with col2:
                ano_f = st.selectbox("ano final", range(2015, 2031), index=11, key="ano_f_bloprudencial")
                mes_f = st.selectbox("mês final", [f"{m:02d}" for m in range(1, 13)], index=8, key="mes_f_bloprudencial")

            inicio = int(f"{ano_i}{mes_i}")
            fim = int(f"{ano_f}{mes_f}")
            if inicio > fim:
                st.error("Período inicial deve ser menor ou igual ao período final")
                periodos_extrair = []
            else:
                periodos_extrair = []
                ano_mes = inicio
                while ano_mes <= fim:
                    ym_str = str(ano_mes)
                    periodos_extrair.append(ym_str)
                    ano = int(ym_str[:4])
                    mes = int(ym_str[4:6])
                    if mes == 12:
                        ano += 1
                        mes = 1
                    else:
                        mes += 1
                    ano_mes = int(f"{ano}{mes:02d}")

            if periodos_extrair:
                st.caption(
                    f"Serão processadas {len(periodos_extrair)} competências: "
                    f"{periodos_extrair[0][4:6]}/{periodos_extrair[0][:4]} até {periodos_extrair[-1][4:6]}/{periodos_extrair[-1][:4]}"
                )

        else:
            info_cache_local = cache_manager.info(cache_selecionado)
            ultimo_periodo_local = None
            if info_cache_local.get("periodos"):
                try:
                    ultimo_periodo_local = sorted(
                        info_cache_local["periodos"],
                        key=lambda p: (int(p.split("/")[1]), int(p.split("/")[0])),
                    )[-1]
                except Exception:
                    ultimo_periodo_local = None

            prox_periodo_sugerido = _prox_periodo_api(ultimo_periodo_local) if ultimo_periodo_local else ""
            anos_trimestrais = list(range(2015, 2029))
            trimestres = ['03', '06', '09', '12']

            ano_i_default = 2023
            mes_i_default = '03'
            ano_f_default = 2025
            mes_f_default = '09'
            if prox_periodo_sugerido:
                try:
                    ano_sugerido = int(prox_periodo_sugerido[:4])
                    mes_sugerido = prox_periodo_sugerido[4:6]
                    if ano_sugerido in anos_trimestrais and mes_sugerido in trimestres:
                        ano_i_default = ano_f_default = ano_sugerido
                        mes_i_default = mes_f_default = mes_sugerido
                except Exception:
                    pass

            col1, col2 = st.columns(2)
            with col1:
                ano_i = st.selectbox("ano inicial", anos_trimestrais, index=anos_trimestrais.index(ano_i_default), key="ano_i_unificado")
                mes_i = st.selectbox("trimestre inicial", trimestres, index=trimestres.index(mes_i_default), key="mes_i_unificado")
            with col2:
                ano_f = st.selectbox("ano final", anos_trimestrais, index=anos_trimestrais.index(ano_f_default), key="ano_f_unificado")
                mes_f = st.selectbox("trimestre final", trimestres, index=trimestres.index(mes_f_default), key="mes_f_unificado")

            if prox_periodo_sugerido:
                st.caption(
                    f"Sugestão com base no cache local: próximo período após {periodo_para_exibicao(ultimo_periodo_local)} = "
                    f"{prox_periodo_sugerido[4:6]}/{prox_periodo_sugerido[:4]}."
                )

            periodos_extrair = gerar_periodos_cache(ano_i, mes_i, ano_f, mes_f)
            if periodos_extrair:
                st.caption(f"Serão extraídos {len(periodos_extrair)} períodos: {periodos_extrair[0][4:6]}/{periodos_extrair[0][:4]} até {periodos_extrair[-1][4:6]}/{periodos_extrair[-1][:4]}")

        # =============================================================
        # CONFIGURAÇÕES AVANÇADAS
        # =============================================================
        if not is_taxas_juros:
            with st.expander("configurações avançadas"):
                intervalo_save = st.slider(
                    "salvar a cada N períodos",
                    min_value=1,
                    max_value=10,
                    value=4,
                    help="O cache será salvo parcialmente a cada N períodos extraídos para evitar perda de dados",
                    key="intervalo_save"
                )

                if is_bloprudencial:
                    st.caption("Nota: BLOPRUDENCIAL usa endpoint estático por competência YYYYMM")
                else:
                    st.caption("Nota: a extração usa Tipo de Instituição 1 (Conglomerados Prudenciais e Instituições Independentes)")
        else:
            intervalo_save = 1  # Não usado para taxas de juros

        # =============================================================
        # CONFIGURAÇÃO DO TOKEN GITHUB (para publicação)
        # =============================================================
        st.markdown("#### Publicação no GitHub")

        token_auto, token_origem = _obter_token_github()
        release_repo = _resolver_release_repo()
        release_tag = _resolver_release_tag()
        token_validado = False
        st.caption(f"Destino de publicação: repositório `{release_repo}` | tag `{release_tag}`")
        st.caption(f"Ordem de detecção de token: `GITHUB_TOKEN` → `GH_TOKEN` → `GITHUB_PAT` (secrets/env)")

        if token_auto:
            st.success(f"Token GitHub configurado automaticamente ({token_origem})")
            ok_token, msg_token = _validar_token_release_github(release_repo, token_auto, tag=release_tag)
            token_validado = ok_token
            if ok_token:
                st.success(f"Pré-validação de upload: {msg_token}")
            else:
                st.error(f"Pré-validação de upload: {msg_token}")
            gh_token_final = token_auto
        else:
            st.info("Configure `GITHUB_TOKEN`, `GH_TOKEN` ou `GITHUB_PAT` nos Secrets do Streamlit Cloud para upload automático.")
            gh_token_manual = st.text_input(
                "ou insira token manualmente (permissão 'repo')",
                type="password",
                key="gh_token_unificado",
                help="Token com permissão 'repo'. Configure nos Secrets para não precisar digitar."
            )
            if gh_token_manual:
                ok_token, msg_token = _validar_token_release_github(release_repo, gh_token_manual, tag=release_tag)
                token_validado = ok_token
                if ok_token:
                    st.success(f"Pré-validação de upload: {msg_token}")
                else:
                    st.error(f"Pré-validação de upload: {msg_token}")
            gh_token_final = gh_token_manual if gh_token_manual else None

        # Armazenar no session_state para usar em outras partes
        st.session_state['_gh_token_unificado'] = gh_token_final
        st.session_state['_gh_token_unificado_validado'] = token_validado

        # =============================================================
        # BOTÃO DE EXTRAÇÃO
        # =============================================================
        st.markdown("#### 4. Executar extração")

        publicar_auto = st.checkbox(
            "publicar automaticamente no GitHub ao concluir (recomendado)",
            value=True if (gh_token_final and token_validado) else False,
            key="publicar_auto",
            help="mantém o cache persistido no GitHub Releases.",
        )

        # Para taxas de juros, não precisa de aliases; para outros, precisa
        pode_extrair = is_taxas_juros or ('dict_aliases' in st.session_state)
        if not is_taxas_juros and not is_bloprudencial and not periodos_extrair:
            st.error("nenhum período válido selecionado para extração.")
            pode_extrair = False

        if pode_extrair:
            checkpoint = _carregar_checkpoint_atualizacao()
            checkpoint_pendentes = checkpoint.get("pendentes") if checkpoint else None
            checkpoint_cache = checkpoint.get("cache_tipo")
            checkpoint_mesmo_cache = checkpoint_cache == cache_selecionado and bool(checkpoint_pendentes)
            retomar_checkpoint_inline = st.session_state.pop("_retomar_checkpoint_inline", None) == cache_selecionado

            status_job = _carregar_status_atualizacao()
            job_running = bool(status_job.get("running")) and status_job.get("cache_tipo") == cache_selecionado

            if checkpoint_mesmo_cache:
                st.info(f"Extração interrompida detectada para este cache: {len(checkpoint_pendentes)} período(s) pendente(s).")
                col_chk1, col_chk2 = st.columns(2)
                with col_chk1:
                    retomar = st.button("retomar extração", width='stretch', key="retomar_unificado")
                with col_chk2:
                    reiniciar = st.button("reiniciar extração", width='stretch', key="reiniciar_unificado")
                if reiniciar:
                    _limpar_checkpoint_atualizacao()
                    checkpoint = {}
                    checkpoint_pendentes = None
                    st.info("checkpoint limpo. pronto para nova extração.")
            else:
                retomar = False

            if retomar_checkpoint_inline and checkpoint_mesmo_cache:
                retomar = True

            status_encerrado_mesmo_cache = bool(status_job) and not job_running and status_job.get("cache_tipo") == cache_selecionado
            if status_encerrado_mesmo_cache:
                current_status = status_job.get("current", "-")
                if current_status == "concluído":
                    st.success("Última execução em background concluída.")
                elif current_status == "parcial":
                    st.warning("Última execução em background concluiu apenas o lote atual. Use retomar para continuar.")
                    if st.button("retomar agora", width='stretch', key="retomar_bg_inline"):
                        st.session_state["_retomar_checkpoint_inline"] = cache_selecionado
                        st.rerun()
                elif str(current_status).startswith("erro:"):
                    st.error(f"Última execução em background falhou: {current_status}")
                else:
                    st.info(f"Último status em background: {current_status}")
                st.caption(f"Última atualização registrada: {status_job.get('last_update', '-')}")
                if status_job.get("publish_message"):
                    st.caption(f"Publicação GitHub: {status_job.get('publish_message')}")

            if job_running:
                st.info("Extração em background em andamento.")
                if status_job:
                    st.caption(
                        f"progresso: {status_job.get('progress', 0):.1%} | "
                        f"atualizando: {status_job.get('current', '-')}"
                    )
                    st.caption(f"última atualização: {status_job.get('last_update', '-')}")
                if st.button("limpar status travado", width='stretch', key="limpar_status_unificado"):
                    _limpar_status_atualizacao()
                    st.success("status limpo. você pode iniciar novamente.")
                st.stop()

            modo_lotes = False
            if not is_taxas_juros and not is_bloprudencial and periodos_extrair and len(periodos_extrair) > 12:
                modo_lotes = st.checkbox(
                    "executar em lotes menores (recomendado para intervalos longos)",
                    value=True,
                    help="reduz risco de travamento na sessão. cada lote usa o mesmo N configurado em 'salvar a cada N períodos'.",
                    key="modo_lotes_unificado",
                )

            modo_bg = st.checkbox(
                "executar em background (melhor esforço)",
                value=True if (periodos_extrair and len(periodos_extrair) > 12) else False,
                help="pode sobreviver a recarregamentos simples da página, mas não substitui um job persistente do servidor.",
                key="modo_bg_unificado",
            )

            if modo_bg:
                st.caption(
                    "Diagnóstico: este modo usa thread local do Streamlit. É útil para recarregamentos simples da página, "
                    "mas não garante continuidade após restart, deploy ou queda do processo."
                )

            if st.button(f"Extrair dados de {opcoes_cache[cache_selecionado]}", type="primary", width='stretch', key="btn_extrair_unificado") or retomar:

                # Containers para UI
                progress_bar = st.progress(0)
                status_text = st.empty()
                save_status = st.empty()
                log_container = st.container()
                error_container = st.container()
                erros_encontrados = []
                logs_extracao = []

                if not is_taxas_juros and not is_bloprudencial:
                    periodos_totais = periodos_extrair
                    concluidos = set(checkpoint.get("concluidos") or [])
                    if retomar and checkpoint_pendentes:
                        periodos_exec = checkpoint_pendentes
                    else:
                        periodos_exec = [p for p in periodos_extrair if p not in concluidos]

                    tamanho_lote = max(int(intervalo_save), 1)
                    if modo_lotes and len(periodos_exec) > tamanho_lote:
                        periodos_lote = periodos_exec[:tamanho_lote]
                        periodos_restantes = periodos_exec[tamanho_lote:]
                    else:
                        periodos_lote = periodos_exec
                        periodos_restantes = []
                else:
                    periodos_totais = periodos_extrair
                    periodos_lote = periodos_extrair
                    periodos_restantes = []

                # =============================================================
                # EXTRAÇÃO ESPECIAL PARA TAXAS DE JUROS
                # =============================================================
                if is_bloprudencial:
                    from utils.ifdata_cache import load_bloprudencial_df_cached, preload_bloprudencial

                    try:
                        force_refresh_bloprud = (modo_atualizacao == "overwrite")
                        base_cache_bloprud = "data/cache/bcb_bloprudencial"
                        logs_bloprud = []
                        total = max(len(periodos_extrair), 1)

                        if not periodos_extrair:
                            st.error("Nenhuma competência válida selecionada para BLOPRUDENCIAL")
                        elif len(periodos_extrair) == 1:
                            ym = periodos_extrair[0]
                            status_text.text(f"Carregando BLOPRUDENCIAL {ym}...")
                            progress_bar.progress(0.5)
                            df_bloprud = load_bloprudencial_df_cached(
                                yyyymm=ym,
                                cache_dir=base_cache_bloprud,
                                force_refresh=force_refresh_bloprud,
                            )
                            progress_bar.progress(1.0)
                            inspect = (df_bloprud.attrs.get("bloprudencial") or {}).get("inspect", {})
                            logs_bloprud.append(
                                f"{ym}: linhas={len(df_bloprud):,} colunas={len(df_bloprud.columns)} sep={inspect.get('delimiter_guess')} enc={inspect.get('encoding_used')}"
                            )
                            st.session_state["bloprudencial_df"] = df_bloprud
                            st.session_state["bloprudencial_yyyymm"] = ym
                        else:
                            status_text.text("Pré-carregando múltiplas competências BLOPRUDENCIAL...")
                            preload_bloprudencial(periodos_extrair, cache_dir=base_cache_bloprud, force_refresh=force_refresh_bloprud)
                            dfs = {}
                            for idx, ym in enumerate(periodos_extrair, start=1):
                                status_text.text(f"[{idx}/{len(periodos_extrair)}] Carregando {ym}...")
                                progress_bar.progress(idx / total)
                                dfs[ym] = load_bloprudencial_df_cached(
                                    yyyymm=ym,
                                    cache_dir=base_cache_bloprud,
                                    force_refresh=force_refresh_bloprud,
                                )
                                inspect = (dfs[ym].attrs.get("bloprudencial") or {}).get("inspect", {})
                                logs_bloprud.append(
                                    f"{ym}: linhas={len(dfs[ym]):,} colunas={len(dfs[ym].columns)} sep={inspect.get('delimiter_guess')} enc={inspect.get('encoding_used')}"
                                )
                            st.session_state["bloprudencial_dfs"] = dfs
                            st.session_state["bloprudencial_yyyymm_list"] = periodos_extrair

                        progress_bar.empty()
                        status_text.empty()
                        save_status.empty()

                        st.success(f"Extração BLOPRUDENCIAL concluída para {len(periodos_extrair)} competência(s)")
                        with st.expander("📋 Log BLOPRUDENCIAL", expanded=False):
                            for line in logs_bloprud:
                                st.text(line)

                        # Persistir também no cache manager para permitir publicação/download pelo fluxo padrão
                        if len(periodos_extrair) == 1 and "bloprudencial_df" in st.session_state:
                            df_preview = st.session_state["bloprudencial_df"].copy()
                            ym_preview = st.session_state.get("bloprudencial_yyyymm", "")
                            if ym_preview and "Período" not in df_preview.columns:
                                df_preview["Período"] = ym_preview
                            cache_manager.salvar(
                                "bloprudencial",
                                df_preview,
                                fonte="bcb_bloprudencial",
                                info_extra={"competencias": [ym_preview]},
                            )
                            c1, c2, c3 = st.columns(3)
                            with c1:
                                st.metric("Competência", ym_preview or "-")
                            with c2:
                                st.metric("Linhas", f"{len(df_preview):,}")
                            with c3:
                                st.metric("Colunas", len(df_preview.columns))
                            st.dataframe(df_preview.head(20), width="stretch")
                        elif len(periodos_extrair) > 1 and "bloprudencial_dfs" in st.session_state:
                            df_merge = []
                            for ym, df_ym in st.session_state["bloprudencial_dfs"].items():
                                tmp = df_ym.copy()
                                if "Período" not in tmp.columns:
                                    tmp["Período"] = ym
                                df_merge.append(tmp)
                            if df_merge:
                                df_bloprud_all = pd.concat(df_merge, ignore_index=True)
                                cache_manager.salvar(
                                    "bloprudencial",
                                    df_bloprud_all,
                                    fonte="bcb_bloprudencial",
                                    info_extra={"competencias": periodos_extrair},
                                )

                    except Exception as e:
                        progress_bar.empty()
                        status_text.empty()
                        save_status.empty()
                        st.error(f"Erro na extração BLOPRUDENCIAL: {e}")

                elif is_taxas_juros:
                    from utils.ifdata_cache import TaxasJurosCache

                    def callback_progresso_tj(progress, message):
                        progress_bar.progress(min(progress, 1.0))
                        status_text.text(message)

                    def callback_log_tj(message):
                        logs_extracao.append(message)
                        with log_container:
                            st.caption(f"📝 {message}")

                    st.info(f"Iniciando extração de Taxas de Juros de {data_inicio_tj.strftime('%d/%m/%Y')} até {data_fim_tj.strftime('%d/%m/%Y')}")

                    try:
                        # Obter o cache de taxas de juros
                        cache_taxas = cache_manager.get_cache("taxas_juros")

                        if cache_taxas is None:
                            st.error("Cache de Taxas de Juros não configurado corretamente")
                        else:
                            # Executar extração completa com paginação
                            resultado = cache_taxas.extrair_completo(
                                data_inicio=data_inicio_tj.strftime('%Y-%m-%d'),
                                data_fim=data_fim_tj.strftime('%Y-%m-%d'),
                                progress_callback=callback_progresso_tj,
                                log_callback=callback_log_tj
                            )

                            # Limpar UI de progresso
                            progress_bar.empty()
                            status_text.empty()

                            if resultado.sucesso:
                                # Salvar cache
                                save_status.text("Salvando cache...")

                                # Se modo overwrite, limpar antes
                                if modo_atualizacao == "overwrite":
                                    cache_taxas.limpar_local()

                                # Salvar os dados
                                save_result = cache_taxas.salvar_local(resultado.dados, resultado.metadata)

                                save_status.empty()

                                if save_result.sucesso:
                                    st.success(f"✅ Extração e salvamento concluídos: {resultado.mensagem}")

                                    # Mostrar estatísticas
                                    meta = resultado.metadata or {}
                                    col_stat1, col_stat2, col_stat3, col_stat4 = st.columns(4)
                                    with col_stat1:
                                        st.metric("Total de linhas", f"{meta.get('total_registros', 0):,}")
                                    with col_stat2:
                                        st.metric("Produtos", meta.get('produtos_unicos', 0))
                                    with col_stat3:
                                        st.metric("Instituições", meta.get('instituicoes_unicas', 0))
                                    with col_stat4:
                                        st.metric("Períodos (datas)", meta.get('periodos_unicos', 0))

                                    # Verificar truncamento
                                    if meta.get('truncado'):
                                        st.warning("⚠️ AVISO: Possível truncamento detectado! Verifique se todos os dados foram extraídos.")
                                    else:
                                        st.success("✅ Extração completa sem truncamento")

                                    # Mostrar logs em expander
                                    with st.expander("📋 Log de extração", expanded=False):
                                        for log_line in logs_extracao:
                                            st.text(log_line)
                                else:
                                    st.error(f"Erro ao salvar cache: {save_result.mensagem}")
                            else:
                                st.error(f"Erro na extração: {resultado.mensagem}")

                    except Exception as e:
                        progress_bar.empty()
                        status_text.empty()
                        st.error(f"Erro durante extração: {e}")
                        import traceback
                        st.code(traceback.format_exc())

                # =============================================================
                # EXTRAÇÃO PADRÃO PARA OUTROS CACHES
                # =============================================================
                else:
                    def callback_progresso(i, total, periodo):
                        progress_bar.progress((i + 1) / total)
                        status_text.text(f"extraindo {periodo[4:6]}/{periodo[:4]} ({i + 1}/{total})")

                    def callback_salvamento(info):
                        save_status.text(f"salvando... {info}")

                    def callback_erro(periodo, mensagem):
                        erros_encontrados.append(f"{periodo[4:6]}/{periodo[:4]}: {mensagem}")
                        with error_container:
                            st.warning(f"Erro em {periodo[4:6]}/{periodo[:4]}: {mensagem[:100]}...")

                    st.info(
                        f"iniciando extração de {len(periodos_lote)} períodos para '{cache_selecionado}'. "
                        f"Salvamento a cada {intervalo_save} períodos."
                    )

                    try:
                        if modo_bg:
                            dict_aliases_bg = dict(st.session_state.get('dict_aliases', {}))
                            def _run_bg_unificado(
                                periodos_lote_bg,
                                periodos_restantes_bg,
                                periodos_totais_bg,
                                cache_tipo_bg,
                                modo_bg_local,
                                dict_aliases_local,
                                publicar_auto_bg,
                                gh_token_bg,
                            ):
                                total_bg = len(periodos_lote_bg)
                                _salvar_status_atualizacao({
                                    "running": True,
                                    "progress": 0.0,
                                    "current": "-",
                                    "total": total_bg,
                                    "cache_tipo": cache_tipo_bg,
                                    "last_update": datetime.now().isoformat(),
                                })

                                def callback_progresso_bg(i, total, periodo):
                                    _salvar_status_atualizacao({
                                        "running": True,
                                        "progress": (i + 1) / max(total, 1),
                                        "current": f"{periodo[4:6]}/{periodo[:4]}",
                                        "total": total,
                                        "cache_tipo": cache_tipo_bg,
                                        "last_update": datetime.now().isoformat(),
                                    })

                                def callback_salvamento_bg(info):
                                    _salvar_status_atualizacao({
                                        "running": True,
                                        "progress": _carregar_status_atualizacao().get("progress", 0),
                                        "current": "salvando",
                                        "total": total_bg,
                                        "cache_tipo": cache_tipo_bg,
                                        "last_update": datetime.now().isoformat(),
                                    })

                                resultado_bg = cache_manager.extrair_periodos_com_salvamento(
                                    tipo=cache_tipo_bg,
                                    periodos=periodos_lote_bg,
                                    modo=modo_bg_local,
                                    intervalo_salvamento=intervalo_save,
                                    callback_progresso=callback_progresso_bg,
                                    callback_salvamento=callback_salvamento_bg,
                                    callback_erro=None,
                                    dict_aliases=dict_aliases_local
                                )

                                pendentes_final_bg = periodos_restantes_bg or []
                                if resultado_bg.sucesso:
                                    concluidos_bg = set(checkpoint.get("concluidos") or [])
                                    concluidos_bg.update(periodos_lote_bg)
                                    pendentes_final_bg = [p for p in periodos_totais_bg if p not in concluidos_bg]
                                    if periodos_restantes_bg:
                                        pendentes_final_bg = periodos_restantes_bg + [p for p in pendentes_final_bg if p not in periodos_restantes_bg]

                                    if not pendentes_final_bg:
                                        _limpar_checkpoint_atualizacao()
                                        _salvar_status_atualizacao({
                                            "running": False,
                                            "progress": 1.0,
                                            "current": "concluído",
                                            "total": total_bg,
                                            "cache_tipo": cache_tipo_bg,
                                            "last_update": datetime.now().isoformat(),
                                        })
                                    else:
                                        _salvar_checkpoint_atualizacao({
                                            "cache_tipo": cache_tipo_bg,
                                            "periodos": periodos_totais_bg,
                                            "concluidos": sorted(concluidos_bg),
                                            "pendentes": pendentes_final_bg,
                                            "timestamp": datetime.now().isoformat(),
                                        })
                                        _salvar_status_atualizacao({
                                            "running": False,
                                            "progress": 0.0,
                                            "current": "parcial",
                                            "total": total_bg,
                                            "cache_tipo": cache_tipo_bg,
                                            "last_update": datetime.now().isoformat(),
                                        })

                                    if publicar_auto_bg and gh_token_bg and not pendentes_final_bg:
                                        sucesso_pub_bg, msg_pub_bg = upload_cache_github(cache_manager, cache_tipo_bg, gh_token_bg)
                                        _salvar_status_atualizacao({
                                            "running": False,
                                            "progress": 1.0,
                                            "current": "concluído" if sucesso_pub_bg else "publicação com falha",
                                            "total": total_bg,
                                            "cache_tipo": cache_tipo_bg,
                                            "last_update": datetime.now().isoformat(),
                                            "publish_message": msg_pub_bg,
                                        })
                                else:
                                    _salvar_status_atualizacao({
                                        "running": False,
                                        "progress": 0.0,
                                        "current": f"erro: {resultado_bg.mensagem}",
                                        "total": total_bg,
                                        "cache_tipo": cache_tipo_bg,
                                        "last_update": datetime.now().isoformat(),
                                    })

                            st.info("Extração iniciada em background. Você pode recarregar a página para acompanhar o status.")
                            th = threading.Thread(
                                target=_run_bg_unificado,
                                args=(
                                    periodos_lote,
                                    periodos_restantes,
                                    periodos_totais,
                                    cache_selecionado,
                                    modo_atualizacao,
                                    dict_aliases_bg,
                                    publicar_auto,
                                    gh_token_final,
                                ),
                                daemon=True,
                            )
                            th.start()
                            st.stop()

                        # Usar o gerenciador unificado para extração
                        resultado = cache_manager.extrair_periodos_com_salvamento(
                            tipo=cache_selecionado,
                            periodos=periodos_lote,
                            modo=modo_atualizacao,
                            intervalo_salvamento=intervalo_save,
                            callback_progresso=callback_progresso,
                            callback_salvamento=callback_salvamento,
                            callback_erro=callback_erro,
                            dict_aliases=st.session_state.get('dict_aliases', {})
                        )

                        # Limpar UI de progresso
                        progress_bar.empty()
                        status_text.empty()
                        save_status.empty()

                        if resultado.sucesso:
                            st.success(f"Extração concluída: {resultado.mensagem}")

                            # Mostrar estatísticas
                            metadata = resultado.metadata or {}
                            col_stat1, col_stat2, col_stat3 = st.columns(3)
                            with col_stat1:
                                st.metric("Períodos extraídos", f"{metadata.get('periodos_extraidos', 0)}/{metadata.get('periodos_total', 0)}")
                            with col_stat2:
                                st.metric("Registros totais", f"{metadata.get('total_registros', 0):,}")
                            with col_stat3:
                                st.metric("Modo", metadata.get('modo', 'N/A'))

                            # Mostrar erros se houver
                            if metadata.get('erros'):
                                with st.expander(f"erros encontrados ({len(metadata['erros'])})", expanded=False):
                                    for erro in metadata['erros']:
                                        st.caption(f"- {erro}")

                            # =============================================================
                            # DOWNLOAD IMEDIATO DO CACHE
                            # =============================================================
                            st.markdown("---")
                            st.markdown("#### Download do cache")
                            st.caption("Faça download imediato do cache para backup caso a publicação no GitHub falhe")

                            col_dl1, col_dl2 = st.columns(2)

                            with col_dl1:
                                # Download com fallback (parquet/csv/pickle)
                                download_payload = cache_manager.get_dados_para_download(cache_selecionado)
                                if download_payload:
                                    st.download_button(
                                        label=f"Download ({download_payload['label']})",
                                        data=download_payload["data"],
                                        file_name=f"{cache_selecionado}_cache{download_payload['ext']}",
                                        mime=download_payload["mime"],
                                        key="download_parquet"
                                    )
                                    if download_payload["label"].lower() != "parquet":
                                        st.caption("fallback usado por indisponibilidade do parquet")

                            with col_dl2:
                                # Download CSV
                                dados_csv = cache_manager.get_dados_para_download_csv(cache_selecionado)
                                if dados_csv:
                                    st.download_button(
                                        label="Download (CSV)",
                                        data=dados_csv,
                                        file_name=f"{cache_selecionado}_cache.csv",
                                        mime="text/csv",
                                        key="download_csv"
                                    )

                            # Atualizar session_state para caches principais
                            if cache_selecionado == "principal" and resultado.dados is not None:
                                # Converter para formato antigo se necessário
                                from utils.ifdata_cache import PrincipalCache
                                pc = PrincipalCache(cache_manager.base_dir)
                                dados_dict = pc.carregar_formato_antigo()
                                if dados_dict:
                                    if 'dados_periodos' in st.session_state and st.session_state['dados_periodos'] and modo_atualizacao == "incremental":
                                        st.session_state['dados_periodos'].update(dados_dict)
                                    else:
                                        st.session_state['dados_periodos'] = dados_dict
                                    st.session_state['cache_fonte'] = 'extração local'

                            elif cache_selecionado == "capital" and resultado.dados is not None:
                                from utils.ifdata_cache import CapitalCache
                                cc = CapitalCache(cache_manager.base_dir)
                                dados_dict = cc.carregar_formato_antigo()
                                if dados_dict:
                                    st.session_state['dados_capital'] = dados_dict

                            if not is_taxas_juros and not is_bloprudencial:
                                concluidos.update(periodos_lote)
                                pendentes_final = [p for p in periodos_totais if p not in concluidos]
                                if periodos_restantes:
                                    pendentes_final = periodos_restantes + [p for p in pendentes_final if p not in periodos_restantes]
                                if not pendentes_final:
                                    _limpar_checkpoint_atualizacao()
                                else:
                                    _salvar_checkpoint_atualizacao({
                                        "cache_tipo": cache_selecionado,
                                        "periodos": periodos_totais,
                                        "concluidos": sorted(concluidos),
                                        "pendentes": pendentes_final,
                                        "timestamp": datetime.now().isoformat(),
                                    })
                                    st.warning(f"extração parcial concluída. pendentes: {len(pendentes_final)}. clique em retomar para continuar.")
                                    if st.button("retomar agora", type="primary", width='stretch', key="retomar_inline_pos_parcial"):
                                        st.session_state["_retomar_checkpoint_inline"] = cache_selecionado
                                        st.rerun()

                            if publicar_auto and gh_token_final and token_validado:
                                with st.spinner("publicando cache no GitHub Releases..."):
                                    sucesso_pub, msg_pub = upload_cache_github(
                                        cache_manager,
                                        cache_selecionado,
                                        gh_token_final
                                    )
                                    if sucesso_pub:
                                        st.success(f"✅ {msg_pub}")
                                    else:
                                        st.warning(f"⚠️ falha ao publicar: {msg_pub}")
                            elif publicar_auto and gh_token_final and not token_validado:
                                st.warning("Publicação automática ignorada: pré-validação do token falhou. Corrija o erro exibido acima.")

                        else:
                            st.error(f"Extração falhou: {resultado.mensagem}")
                            if resultado.metadata and resultado.metadata.get('erros'):
                                with st.expander("detalhes dos erros"):
                                    for erro in resultado.metadata['erros']:
                                        st.caption(f"- {erro}")

                    except Exception as e:
                        progress_bar.empty()
                        status_text.empty()
                        save_status.empty()
                        st.error(f"Erro durante extração: {str(e)}")

                        import traceback
                        with st.expander("traceback completo"):
                            st.code(traceback.format_exc())

        else:
            st.warning("carregue os aliases primeiro (verifique a conexão com Google Sheets)")

        # =============================================================
        # SEÇÃO: PUBLICAR NO GITHUB
        # =============================================================
        with st.expander("publicação manual no GitHub", expanded=False):
            st.caption("Use esta ação apenas quando você não quiser depender da publicação automática.")

            # Recuperar token do session_state
            token_para_upload = st.session_state.get('_gh_token_unificado')
            token_para_upload_validado = bool(st.session_state.get('_gh_token_unificado_validado'))

            if not token_para_upload:
                st.warning("Nenhum token GitHub disponível. Configure nos Secrets ou insira manualmente acima.")
            elif not token_para_upload_validado:
                st.warning("Token disponível, mas com pré-validação falha. Corrija antes do envio manual.")

            col_pub1, col_pub2 = st.columns([3, 1])
            with col_pub1:
                if st.button(
                    f"Enviar '{cache_selecionado}' para GitHub",
                    width='stretch',
                    key="btn_enviar_github_unificado",
                    disabled=(not token_para_upload or not token_para_upload_validado)
                ):
                    with st.spinner(f"enviando cache '{cache_selecionado}' para github releases..."):
                        sucesso, mensagem = upload_cache_github(
                            cache_manager,
                            cache_selecionado,
                            token_para_upload
                        )
                        if sucesso:
                            st.toast(mensagem, icon="🚀")
                            st.balloons()
                        else:
                            st.toast(mensagem, icon="⚠️")
            with col_pub2:
                st.caption(f"Token: {'OK' if token_para_upload else 'Não'} | Pré-validação: {'OK' if token_para_upload_validado else 'Falhou'}")

    elif senha_input:
        st.error("senha incorreta")

elif menu == "Glossário":
    st.markdown("## Mapeamento de cachês por aba")
    _map_rows = []
    for _aba, _caches in CACHE_DEPENDENCIAS_POR_ABA.items():
        _map_rows.append({
            "Aba": _aba,
            "Cachês necessários": ", ".join(_caches),
        })
    st.dataframe(pd.DataFrame(_map_rows), width="stretch", hide_index=True)
    st.caption("Obs.: `derived_metrics` e `derived_metrics_individual` são recalculados a partir de DRE + Principal.")

    st.markdown("""
    ## **Sobre os Dados Apresentados**

    Os dados são obtidos via API Olinda do IFdata do Banco Central, na visão **Conglomerado**.

    **O que isso significa:**

    **Conglomerado Prudencial** é um grupo de instituições financeiras e entidades autorizadas, controladas por uma mesma instituição líder, que deve consolidar suas demonstrações contábeis para fins regulatórios.

    O Banco Central supervisiona o grupo como um todo, considerando o somatório das instituições, e decisões sobre liquidez ou insolvência afetam todas as entidades do conglomerado.

    **Exemplos:**
    - O Banco PAN faz parte do Conglomerado Prudencial BTG Pactual. O próprio PAN esclarece que, por estar consolidado no prudencial do BTG, o índice de Basileia "individual" deixou de ser formalmente reportado.
    - O Banco Digio faz parte do conglomerado financeiro do Bradesco, então em leituras "por conglomerado" você não verá o Digio como um grupo separado.
    - O Conglomerado Prudencial Original inclui Banco Original, PicPay Bank e a IP do PicPay (além de outros veículos do grupo). Dependendo do recorte, você verá o conglomerado (ou o líder) e não cada entidade isoladamente.

    Em caso de dúvidas, consulte o site do Banco Central.

    ---

    ## **Por que os dados do IFdata (balanço etc.) começam em Mar-2015?**

    A partir de **Mar-2015**, usamos a visão **Conglomerado Prudencial**, criada pelo Banco Central naquela data.
    Antes disso, os dados eram reportados na visão **Conglomerado Financeiro**.

    Para instituições com apenas um CNPJ, a comparação entre as duas visões pode até ser possível.
    Para conglomerados com muitas instituições, **não é comparável**.
    O mais adequado é usar a soma do todo: **Conglomerado Prudencial**.

    ---

    ## **Informações de Capital Regulatório**

    **Capital Principal:** Parcela do capital de melhor qualidade e imediatamente disponível para absorver perdas (base regulatória usada para comparação com o RWA).

    **Capital Complementar:** Instrumentos de capital e dívida perpétuos elegíveis como patrimônio regulatório (complementam o Capital Principal na formação do Nível I).

    **Capital Nível II:** Parcela do capital composta por instrumentos subordinados, elegíveis como patrimônio regulatório, aptos a absorver perdas durante o funcionamento da instituição.

    **Patrimônio de Referência:** Montante de capital regulatório total formado pela soma do Patrimônio de Referência Nível I e do Capital Nível II (usado para comparação com o RWA).

    **RWA Crédito:** Parcela dos ativos ponderados pelo risco (RWA) referente à exposição ao risco de crédito (pode ser apurado pela abordagem padronizada ou por modelo interno IRB, quando aplicável).

    **RWA Mercado:** Parcela do RWA referente à exposição ao risco de mercado, composta pela soma das parcelas de risco cambial, commodities, juros/cupons, ações e CVA (ajuste de valor de crédito da contraparte em derivativos), entre outras componentes do relatório.

    **RWA Operacional:** Parcela do RWA referente à exposição ao risco operacional.

    **RWA Total:** Soma das parcelas de RWA de Crédito, Mercado, Operacional e (quando existir no relatório) a parcela relativa a serviços de pagamento.

    **Exposição Total:** Exposição total sem ponderação de risco (definição regulatória usada no cálculo da razão de alavancagem, conforme Circular 3.748/2015).

    **Índice de Capital Principal (CET1):** Relação entre Capital Principal e RWA Total (Capital Principal / RWA Total).

    **Índice de Capital Nível I:** Relação entre Patrimônio de Referência Nível I e RWA Total (Nível I / RWA Total).

    **Índice de Basileia:** Relação entre Patrimônio de Referência e RWA Total (Patrimônio de Referência / RWA Total).

    **Adicional de Capital Principal:** Requerimento de adicional de capital principal (ACP), apurado pela soma de ACP Conservação, ACP Contracíclico e ACP Sistêmico.

    ---

    ## **Variáveis de Balanço**

    **Ativo Total:** Padrão COSIF.

    **Ativos Líquidos:** Disponibilidades (a) + Aplicações Interfinanceiras de Liquidez (b) + Títulos e Valores Mobiliários (c), no Relatório de Ativo (Rel. 2).

    **Carteira de Crédito Bruta:** Na Peers, segue a regra de apuração da tabela: até 2024 usa d1+e1+f (Rel. 2); a partir de 2025 usa Valor Contábil Bruto (e1+f1+g1+h1), com fallback para e+f+g+h quando necessário.

    **Carteira de Crédito*:** Na aba Peers (Tabela), é o mesmo valor de Carteira de Crédito Bruta.

    **Perda Esperada:** Soma das parcelas de perda esperada/ajustes de valor justo das bases e, f, g e h no Relatório de Ativo (Rel. 2), conforme as linhas disponíveis no período.

    **Depósitos Totais:** Depósitos do Relatório de Passivo (Rel. 3). Quando a linha agregada não está disponível, usa a soma dos subtipos de depósitos.

    **`Carteira de Crédito*`**: Na aba Peers (Tabela), corresponde à Carteira de Crédito Bruta.

    **Perda Esperada:** Soma de perdas esperadas e ajustes de valor justo das bases e/f/g/h no Relatório de Ativo (Rel. 2).

    **Depósitos Totais:** Depósitos do Relatório de Passivo (Rel. 3), com fallback para soma dos subtipos quando necessário.

    **Títulos e Valores Mobiliários:** Títulos de Renda Fixa + Aplicação em COEs + Cotas de Fundos de Curto Prazo e Fundos de Investimentos, já descontados de Perda Incorrida, Perda Esperada e Ajuste a Valor Justo.

    **Passivo Exigível:** Passivo Total, incluindo Depósitos, Compromissadas, Outros Instrumentos de Dívida, Relações Interfinanceiras, Relações Interdependências, Derivativos, Provisões (Cíveis, Fiscais, Trabalhistas) e Outras Obrigações.

    **Captações:** Linha de Captações (e) do Relatório de Passivo (Rel. 3), correspondente à soma de (a)+(b)+(c)+(d).

    **Core Funding:** Na Peers, usa Captações (e) até 2024; a partir de 2025, usa Captações (e) + Instrumentos de Dívida Elegíveis a Capital (h), no Relatório de Passivo.

    **Core Funding*:** Na aba Peers (Tabela), é o mesmo valor de Core Funding.

    **Core Funding:** Até 2024, usa Captações (e) no Rel. 3. A partir de 2025, soma Captações (e) e Dívida Subordinada (h).

    **`Core Funding*`**: Na aba Peers (Tabela), corresponde ao Core Funding.

    **Patrimônio Líquido:** Padrão COSIF.

    **Patrimônio Líquido (PL):** Na aba Peers (Tabela), corresponde ao Patrimônio Líquido.

    **Lucro Líquido Acumulado YTD:** Lucro líquido acumulado no ano até o fim do período de referência.

    ---

    ## **Índices e Percentuais**

    **Índice de Imobilização:** Ativo Permanente dividido pelo Patrimônio de Referência.

    **Índice de Basileia Total:** Na aba Peers (Tabela), corresponde ao Índice de Basileia (Patrimônio de Referência ÷ RWA Total).

    ---

    ## **Métricas Calculadas**

    **Ativo Total / PL:** Ativo Total dividido pelo Patrimônio Líquido.

    **ROE Ac. Anualizado (%):** (LL YTD × fator de anualização) ÷ PL Médio. PL Médio = (PL no período + PL em Dez do ano anterior) / 2. Fator: Mar=4, Jun=2, Set≈1,33, Dez=1. N/A se PL médio ≤ 0 ou dado faltante.

    **Carteira de Crédito Bruta / PL:** Carteira de Crédito Bruta dividida pelo Patrimônio Líquido.

    **Carteira de Crédito* / PL:** Na aba Peers (Tabela), corresponde à Carteira de Crédito Bruta / PL.

    **Perda Esperada / Carteira de Crédito*:** Na aba Peers (Tabela), corresponde a Perda Esperada / Carteira de Crédito Bruta.

    **Carteira de Crédito/Core Funding (%):** Carteira de Crédito Bruta dividida pelo Core Funding.

    **Crédito/Ativo (%):** Carteira de Crédito Bruta dividida pelo Ativo Total.

    **Lucro Líquido Acumulado:** Na aba Peers (Tabela), corresponde ao Lucro Líquido Acumulado YTD.

    **ROE Acumulado YTD (%):** Na aba Peers (Tabela), corresponde ao ROE Ac. Anualizado (%).

    **Desp PDD / Resultado Intermediação Fin. Bruto (%):** Desp. PDD dividido pelo Resultado de Intermediação Financeira Bruto. Fórmula: Desp. PDD / Resultado de Intermediação Financeira Bruto.

    **Ativos Estágio 2:** Saldo da conta 3312000001 no mês/período selecionado (Cadoc 4060).

    **Ativos Estágio 3:** Saldo da conta 3313000000 no mês/período selecionado (Cadoc 4060).

    **Perda Esperada / Estágio 3:** Relação entre Perda Esperada (Rel. 2) e Ativos Estágio 3 (Cadoc 4060) do mesmo mês/período.

    **Perda Esperada / Estágio 3 (%):** Mesmo indicador anterior, exibido em formato percentual quando aplicável.

    **Desp Captação / Captação (%):** Desp. Captação anualizada dividida por Captações. Fórmula: (Desp. Captação * (12 / meses_do_período)) / Captações.
    """)
