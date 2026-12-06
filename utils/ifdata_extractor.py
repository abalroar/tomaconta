import requests
import pandas as pd
import time
import logging
import re
from pathlib import Path
from datetime import datetime
from typing import Optional

# =============================================================================
# CONFIGURAÇÃO DE LOGGING PARA DEPURAÇÃO DE NOMES DE INSTITUIÇÕES
# =============================================================================
LOG_DIR = Path(__file__).parent.parent / "data" / "logs"
LOG_FILE = None

# Configurar logger
logger = logging.getLogger("ifdata_extractor")
logger.setLevel(logging.DEBUG)

# Handler para console (sempre funciona)
console_handler = logging.StreamHandler()
console_handler.setLevel(logging.INFO)
console_format = logging.Formatter('%(levelname)s: %(message)s')
console_handler.setFormatter(console_format)
logger.addHandler(console_handler)

# Handler para arquivo (opcional - pode falhar em ambientes read-only como Streamlit Cloud)
try:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    LOG_FILE = LOG_DIR / f"ifdata_extraction_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
    file_handler = logging.FileHandler(LOG_FILE, encoding='utf-8')
    file_handler.setLevel(logging.DEBUG)
    file_format = logging.Formatter('%(asctime)s | %(levelname)s | %(funcName)s | %(message)s')
    file_handler.setFormatter(file_format)
    logger.addHandler(file_handler)
except (OSError, PermissionError):
    # Em ambientes read-only, usar apenas console
    pass

# =============================================================================
# CONFIGURAÇÕES E CONSTANTES
# =============================================================================
BASE_URL = "https://olinda.bcb.gov.br/olinda/servico/IFDATA/versao/v1/odata"
FALLBACK_FILE = Path(__file__).parent.parent / "data" / "instituicoes_fallback.json"

# Cache de lucros por período (otimização de chamadas)
cache_lucros = {}

# CACHE GLOBAL DE NOMES DE INSTITUIÇÕES
# Mapeia CodInst (várias variantes) -> NomeInstituicao "humano" (limpo)
# Este cache é preenchido progressivamente conforme dados são extraídos
_cache_nomes_instituicoes = {}
_cache_nomes_carregado = False
_fallback_carregado = False

# Período de referência para cadastro de nomes (será atualizado dinamicamente)
_periodo_referencia_cadastro = None


def _carregar_fallback_nomes():
    """Carrega mapeamento de nomes do arquivo de fallback estático."""
    global _cache_nomes_instituicoes, _fallback_carregado

    if _fallback_carregado:
        return

    if not FALLBACK_FILE.exists():
        logger.warning(f"[FALLBACK] Arquivo não encontrado: {FALLBACK_FILE}")
        _fallback_carregado = True
        return

    try:
        import json
        with open(FALLBACK_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)

        count = 0
        for codigo, nome in data.items():
            if codigo.startswith('_'):  # Ignorar metadados
                continue
            # Adicionar variantes do código
            _adicionar_ao_cache_nomes(codigo, nome)
            count += 1

        logger.info(f"[FALLBACK] Carregadas {count} instituições do arquivo de fallback")
        _fallback_carregado = True

    except Exception as e:
        logger.error(f"[FALLBACK] Erro ao carregar arquivo: {e}")
        _fallback_carregado = True


# =============================================================================
# FUNÇÕES DE LOGGING E DIAGNÓSTICO
# =============================================================================
def log_api_request(endpoint: str, params: dict, status_code: int = None,
                    error: str = None, response_count: int = None):
    """Registra detalhes de uma chamada à API do Olinda."""
    msg = f"[API] {endpoint}"
    if params:
        msg += f" | params={params}"
    if status_code is not None:
        msg += f" | status={status_code}"
    if response_count is not None:
        msg += f" | registros={response_count}"
    if error:
        msg += f" | ERRO: {error}"
        logger.error(msg)
    else:
        logger.debug(msg)


def log_nome_resolution(codinst: str, nome_original: str, nome_final: str,
                        fonte: str, periodo: str = None):
    """Registra o processo de resolução de nome de uma instituição."""
    mudou = nome_original != nome_final
    status = "ALTERADO" if mudou else "mantido"
    periodo_str = f" (período {periodo})" if periodo else ""
    logger.debug(f"[NOME] CodInst={codinst}{periodo_str} | original='{nome_original}' | final='{nome_final}' | fonte={fonte} | {status}")


def log_nome_warning(codinst: str, nome: str, motivo: str, periodo: str = None):
    """Registra aviso sobre nome problemático (código no lugar de nome)."""
    periodo_str = f" (período {periodo})" if periodo else ""
    logger.warning(f"[NOME SUSPEITO] CodInst={codinst}{periodo_str} | valor='{nome}' | motivo={motivo}")


# =============================================================================
# FUNÇÕES DE DETECÇÃO E NORMALIZAÇÃO
# =============================================================================
def parece_codigo_instituicao(valor) -> bool:
    """Verifica se um valor parece ser um código em vez de um nome de instituição.

    Códigos típicos:
    - Números puros: "123", "1234567"
    - C-prefixados: "C123", "C0001234"
    - Zero-padded: "0000123"
    - Combinações: "123_nome", "CODINST:123"
    """
    if pd.isna(valor):
        return True

    s = str(valor).strip()

    # Vazio = suspeito
    if not s:
        return True

    # Número puro
    if s.isdigit():
        return True

    # Padrão C + dígitos (com ou sem zeros à esquerda)
    if re.match(r'^C\d+$', s, re.IGNORECASE):
        return True

    # Separadores técnicos após um prefixo numérico costumam indicar um código.
    # Espaço não entra aqui: nomes oficiais como "321 SOCIEDADE DE CRÉDITO..."
    # são válidos no cadastro do IFData.
    if re.match(r'^\d+[_\-\.:]', s):
        return True

    # String muito curta (menos de 3 chars) e numérica
    if len(s) <= 3 and any(c.isdigit() for c in s):
        return True

    # Predominantemente numérico (>70% dígitos)
    digitos = sum(c.isdigit() for c in s)
    if len(s) > 0 and digitos / len(s) > 0.7:
        return True

    return False


def normalizar_nome_coluna(valor: str) -> str:
    """Normaliza nome de coluna removendo espaços extras."""
    if not isinstance(valor, str):
        return valor
    return " ".join(valor.split())


def obter_coluna_nome_instituicao(df: pd.DataFrame) -> Optional[str]:
    """Encontra a coluna que contém o nome da instituição no DataFrame."""
    candidatos = {
        "NomeInstituicao",
        "NomeInstituição",
        "Nome Instituicao",
        "Nome Instituição",
        "Nome da Instituicao",
        "Nome da Instituição",
    }
    for coluna in df.columns:
        if coluna in candidatos:
            return coluna
        if normalizar_nome_coluna(str(coluna)) in candidatos:
            return coluna
    return None


# =============================================================================
# CACHE GLOBAL DE NOMES DE INSTITUIÇÕES
# =============================================================================
def _adicionar_ao_cache_nomes(codinst, nome: str):
    """Adiciona um mapeamento CodInst -> Nome ao cache global.

    Gera múltiplas variantes de chave para o mesmo código:
    - Número puro: "123"
    - Zero-padded 7 dígitos: "0000123"
    - C-prefixado: "C123"
    - C-prefixado + padded: "C0000123"
    """
    global _cache_nomes_instituicoes

    if pd.isna(codinst) or pd.isna(nome):
        return

    cod_str = str(codinst).strip()
    nome_str = str(nome).strip()

    # Não cachear se o "nome" parece ser um código
    if parece_codigo_instituicao(nome_str):
        return

    # Gerar variantes de chave
    chaves = {cod_str}

    # Extrair número base se for C-prefixado
    if cod_str.upper().startswith('C'):
        num_base = cod_str[1:]
        chaves.add(num_base)
    else:
        num_base = cod_str

    # Se for numérico, gerar variantes
    if num_base.isdigit():
        cod_pad = num_base.zfill(7)
        chaves.update({
            num_base,           # "123"
            cod_pad,            # "0000123"
            f"C{num_base}",     # "C123"
            f"C{cod_pad}",      # "C0000123"
        })

    # Adicionar ao cache
    for chave in chaves:
        if chave not in _cache_nomes_instituicoes:
            _cache_nomes_instituicoes[chave] = nome_str
            logger.debug(f"[CACHE] Adicionado: '{chave}' -> '{nome_str}'")


def _buscar_no_cache_nomes(codinst) -> Optional[str]:
    """Busca um nome no cache global a partir do CodInst."""
    if pd.isna(codinst):
        return None

    cod_str = str(codinst).strip()

    # Tentar lookup direto
    if cod_str in _cache_nomes_instituicoes:
        return _cache_nomes_instituicoes[cod_str]

    # Tentar variantes
    chaves_tentativas = [cod_str]

    if cod_str.upper().startswith('C'):
        num_base = cod_str[1:]
        chaves_tentativas.append(num_base)
    else:
        num_base = cod_str

    if num_base.isdigit():
        cod_pad = num_base.zfill(7)
        chaves_tentativas.extend([
            num_base, cod_pad, f"C{num_base}", f"C{cod_pad}"
        ])

    for chave in chaves_tentativas:
        if chave in _cache_nomes_instituicoes:
            return _cache_nomes_instituicoes[chave]

    return None


def carregar_cache_nomes_de_cadastro(ano_mes: str = None) -> int:
    """Carrega o cache de nomes a partir do endpoint de cadastro.

    Args:
        ano_mes: Período no formato YYYYMM. Se None, usa o período mais recente disponível.

    Returns:
        Número de instituições carregadas no cache.
    """
    global _cache_nomes_carregado, _periodo_referencia_cadastro

    if ano_mes is None:
        # Tentar período atual ou recente
        from datetime import datetime
        now = datetime.now()
        # Usar último trimestre disponível
        if now.month >= 10:
            ano_mes = f"{now.year}09"
        elif now.month >= 7:
            ano_mes = f"{now.year}06"
        elif now.month >= 4:
            ano_mes = f"{now.year}03"
        else:
            ano_mes = f"{now.year - 1}12"

    logger.info(f"[CACHE] Carregando cache de nomes a partir do cadastro período {ano_mes}")

    df_cad = extrair_cadastro(ano_mes)
    if df_cad.empty:
        logger.warning(f"[CACHE] Cadastro vazio para período {ano_mes}")
        return 0

    coluna_nome = obter_coluna_nome_instituicao(df_cad)
    if not coluna_nome or "CodInst" not in df_cad.columns:
        logger.warning(f"[CACHE] Colunas necessárias não encontradas no cadastro")
        return 0

    count = 0
    for _, row in df_cad.iterrows():
        codinst = row.get("CodInst")
        nome = row.get(coluna_nome)
        if pd.notna(codinst) and pd.notna(nome) and not parece_codigo_instituicao(nome):
            _adicionar_ao_cache_nomes(codinst, nome)
            count += 1

    _cache_nomes_carregado = True
    _periodo_referencia_cadastro = ano_mes
    logger.info(f"[CACHE] Cache de nomes carregado: {count} instituições de {ano_mes}")

    return count


def construir_mapa_codinst(ano_mes: str) -> dict:
    """Constrói mapa de CodInst -> Nome para resolução de códigos.

    Este mapa é usado para converter códigos numéricos em nomes de instituições.
    Combina dados do cache global com dados frescos do período especificado.
    """
    global _cache_nomes_instituicoes

    logger.info(f"[MAPA] Construindo mapa CodInst para período {ano_mes}")

    # Garantir que o cache global está preenchido
    if not _cache_nomes_carregado:
        carregar_cache_nomes_de_cadastro(ano_mes)

    # Também carregar dados específicos do período solicitado
    df_cad = extrair_cadastro(ano_mes)
    if not df_cad.empty:
        coluna_nome = obter_coluna_nome_instituicao(df_cad)
        if coluna_nome and "CodInst" in df_cad.columns:
            for _, row in df_cad.iterrows():
                _adicionar_ao_cache_nomes(row.get("CodInst"), row.get(coluna_nome))

    # Retornar cópia do cache
    mapa = dict(_cache_nomes_instituicoes)
    logger.info(f"[MAPA] Mapa construído com {len(mapa)} entradas")

    return mapa


def resolver_nome_instituicao(codinst, nome_atual: str = None, periodo: str = None) -> str:
    """Resolve o nome "humano" de uma instituição a partir do código.

    Ordem de resolução:
    1. Se nome_atual já é um nome válido (não parece código), mantém
    2. Busca no cache global de nomes (inclui fallback estático)
    3. Se não encontrar, retorna placeholder com logging para diagnóstico

    IMPORTANTE: Nunca retorna o CodInst como nome. Se não conseguir resolver,
    retorna "[IF {codigo}]" com logging para diagnóstico.
    """
    # Se nome atual é válido, usar
    if nome_atual and not parece_codigo_instituicao(nome_atual):
        log_nome_resolution(str(codinst), nome_atual, nome_atual, "original_valido", periodo)
        return nome_atual

    # Garantir que o fallback está carregado
    _carregar_fallback_nomes()

    # Tentar cache (agora inclui dados do fallback)
    nome_cache = _buscar_no_cache_nomes(codinst)
    if nome_cache:
        log_nome_resolution(str(codinst), str(nome_atual), nome_cache, "cache_global", periodo)
        return nome_cache

    # Não encontrou - logar aviso e retornar placeholder
    log_nome_warning(str(codinst), str(nome_atual), "nome_nao_resolvido", periodo)

    # Retornar placeholder descritivo em vez de código
    return f"[IF {codinst}]"


# =============================================================================
# FUNÇÕES DE EXTRAÇÃO DE DADOS DA API OLINDA
# =============================================================================
def _fetch_json(url: str, timeout: int, retries: int = 3, backoff: float = 2.0):
    """Faz requisição HTTP com retry e backoff exponencial.

    Args:
        url: URL completa da API
        timeout: Timeout em segundos para a requisição
        retries: Número máximo de tentativas (padrão: 3)
        backoff: Fator de backoff exponencial (padrão: 2.0)

    Returns:
        JSON parseado da resposta ou None em caso de erro

    Raises:
        requests.RequestException: Se todas as tentativas falharem
    """
    last_error = None

    for attempt in range(retries + 1):
        try:
            logger.debug(f"[HTTP] Tentativa {attempt + 1}/{retries + 1}: {url[:100]}...")
            response = requests.get(url, timeout=timeout)

            log_api_request(
                endpoint=url.split('?')[0].split('/')[-1],
                params={"url_truncated": url[:150]},
                status_code=response.status_code
            )

            # Rate limit (429) - esperar mais tempo
            if response.status_code == 429:
                wait_time = backoff * (2 ** attempt) * 2  # Dobrar o tempo para rate limit
                logger.warning(f"[HTTP] Rate limit (429). Aguardando {wait_time:.1f}s...")
                time.sleep(wait_time)
                continue

            # Erros de servidor (5xx) - retry com backoff
            if response.status_code >= 500:
                wait_time = backoff * (2 ** attempt)
                logger.warning(f"[HTTP] Erro servidor ({response.status_code}). Aguardando {wait_time:.1f}s...")
                time.sleep(wait_time)
                continue

            response.raise_for_status()
            data = response.json()

            record_count = len(data.get("value", [])) if isinstance(data, dict) else 0
            log_api_request(
                endpoint=url.split('?')[0].split('/')[-1],
                params={},
                status_code=response.status_code,
                response_count=record_count
            )

            return data

        except requests.Timeout as e:
            last_error = e
            wait_time = backoff * (2 ** attempt)
            logger.warning(f"[HTTP] Timeout. Tentativa {attempt + 1}/{retries + 1}. Aguardando {wait_time:.1f}s...")
            time.sleep(wait_time)

        except requests.RequestException as e:
            last_error = e
            log_api_request(
                endpoint=url.split('?')[0].split('/')[-1],
                params={"url_truncated": url[:150]},
                error=str(e)
            )
            if attempt >= retries:
                raise
            wait_time = backoff * (2 ** attempt)
            logger.warning(f"[HTTP] Erro: {e}. Aguardando {wait_time:.1f}s...")
            time.sleep(wait_time)

        except ValueError as e:
            # JSON decode error
            last_error = e
            logger.error(f"[HTTP] Erro ao decodificar JSON: {e}")
            if attempt >= retries:
                raise
            time.sleep(backoff * (attempt + 1))

    if last_error:
        raise last_error
    return None


def extrair_cadastro(ano_mes: str) -> pd.DataFrame:
    """Usa o cadastro validado compartilhado entre todos os extratores."""
    from .ifdata_cache.extractor import extrair_cadastro as shared_registry
    return shared_registry(ano_mes)


# =============================================================================
# FUNÇÕES DE CÁLCULO E PROCESSAMENTO
# =============================================================================


# =============================================================================
# FUNÇÕES DE GERAÇÃO DE PERÍODOS E PROCESSAMENTO EM LOTE
# =============================================================================
def gerar_periodos(ano_inicial, mes_inicial, ano_final, mes_final):
    """Gera lista de períodos trimestrais entre datas especificadas."""
    PERIODOS = []
    ano_atual = ano_inicial
    mes_atual = mes_inicial

    while True:
        periodo = f"{ano_atual}{mes_atual}"
        PERIODOS.append(periodo)

        if ano_atual == ano_final and mes_atual == mes_final:
            break

        if mes_atual == '03':
            mes_atual = '06'
        elif mes_atual == '06':
            mes_atual = '09'
        elif mes_atual == '09':
            mes_atual = '12'
        elif mes_atual == '12':
            mes_atual = '03'
            ano_atual += 1

    return PERIODOS


# =============================================================================
# FUNÇÕES AUXILIARES PARA CORES (mantidas do original)
# =============================================================================
