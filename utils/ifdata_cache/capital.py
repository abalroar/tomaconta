"""
capital.py - Cache de dados de capital regulatório (Relatório 5)

Implementa cache para o Relatório 5 do IFData com variáveis de capital.
Produz dados no formato exato que os gráficos do app1.py esperam.
"""

import logging
from dataclasses import replace
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import requests

from .base import BaseCache, CacheConfig, CacheResult
from .extractor import CAMPOS_CAPITAL as CAMPOS_RELATORIO_5
from .release_config import add_release_cache_buster, get_release_config

logger = logging.getLogger("ifdata_cache")

# A API legada expõe dois rótulos abreviados.
CAMPOS_CAPITAL = {
    chave: nome.removesuffix(" Capital") if nome.startswith("Índice de ") else nome
    for chave, nome in CAMPOS_RELATORIO_5.items()
}


def normalizar_capital(df: pd.DataFrame) -> pd.DataFrame:
    """Normaliza por linha o Relatório 5 e calcula razões em decimal."""
    dados = df.copy()
    aliases = {
        **CAMPOS_RELATORIO_5,
        "Ativos Ponderados pelo Risco (RWA) (i)": "RWA Total",
        "Ativos Ponderados pelo Risco (RWA) (j)": "RWA Total",
        "RWA": "RWA Total",
        "Capital Nivel II": "Capital Nível II",
        "Índice de Basileia": "Índice de Basileia Capital",
    }
    origens = {}
    for coluna in dados.columns:
        nome = " ".join(str(coluna).split())
        canonico = aliases.get(nome, nome)
        origens.setdefault(canonico, []).append(coluna)

    for nome in (
        "Capital Principal", "Capital Complementar", "Capital Nível II",
        "Patrimônio de Referência Nível I", "Patrimônio de Referência", "RWA Total",
        "Índice de Capital Principal", "Índice de Capital Nível I", "Índice de Basileia Capital",
    ):
        serie = pd.Series(index=dados.index, dtype="float64")
        for coluna in sorted(origens.get(nome, ()), key=lambda col: col != nome):
            serie = serie.fillna(pd.to_numeric(dados[coluna], errors="coerce"))
        dados[nome] = serie

    rwa = dados["RWA Total"].where(dados["RWA Total"] > 0)
    principal = dados["Capital Principal"]
    nivel1 = dados["Patrimônio de Referência Nível I"].fillna(principal + dados["Capital Complementar"])
    pr = dados["Patrimônio de Referência"].fillna(nivel1 + dados["Capital Nível II"])
    dados["Índice de Capital Principal (CET1)"] = (principal / rwa).fillna(dados["Índice de Capital Principal"])
    dados["Índice de Capital T1 (%)"] = (nivel1 / rwa).fillna(dados["Índice de Capital Nível I"])
    dados["Índice de Basileia Total (%)"] = (pr / rwa).fillna(dados["Índice de Basileia Capital"])
    return dados


# Configuração do cache de capital
CAPITAL_CONFIG = CacheConfig(
    nome="capital",
    descricao="Dados de capital regulatório (Relatório 5)",
    subdir="capital",
    arquivo_dados="dados.parquet",
    arquivo_metadata="metadata.json",
    github_url_base=None,
    max_idade_horas=720.0,
    colunas_obrigatorias=["Período"],
    campos_mapeamento=CAMPOS_CAPITAL,
    api_url="https://olinda.bcb.gov.br/olinda/servico/IFDATA/versao/v1/odata",
    relatorio_tipo=5,
)


class CapitalCache(BaseCache):
    """Cache de dados de capital regulatório do IFData.

    Produz dados com:
    - Coluna "Instituição" (nome da instituição)
    - Coluna "Período" no formato "1/2024" (trimestre/ano)
    - Métricas de capital no formato esperado pelos gráficos
    """

    def __init__(self, base_dir: Path, manter_codinst: bool = True):
        release_config = get_release_config()
        runtime_config = replace(CAPITAL_CONFIG, github_url_base=release_config.release_base_url)
        super().__init__(runtime_config, base_dir)
        self.manter_codinst = manter_codinst
        self.release_repo = release_config.repo
        self.release_tag = release_config.tag
        release_base = release_config.release_base_url

        # URLs em ordem de prioridade:
        # 1. Parquet do repositório raw (configurável)
        self.github_raw_url = f"https://raw.githubusercontent.com/{release_config.raw_repo}/main/data/cache/capital/dados.parquet"
        # 2. Parquet dos releases (prod por padrão)
        self.github_release_parquet_url = f"{release_base}/capital_dados.parquet"
        # 3. Pickle dos releases (compat legado)
        self.github_release_url = f"{release_base}/capital_cache.pkl"
        self.repo_raw_enabled = False

    def baixar_remoto(self) -> CacheResult:
        """Baixa dados do GitHub (tenta múltiplas fontes em ordem de prioridade)."""
        self._log("info", f"Tentando baixar do GitHub (repo={self.release_repo}, tag={self.release_tag})...")

        # 1. Tentar parquet do repositório raw
        if self.repo_raw_enabled:
            resultado = self._baixar_parquet_repo()
            if resultado.sucesso:
                return resultado

        # 2. Tentar parquet dos releases
        resultado = self._baixar_parquet_release()
        if resultado.sucesso:
            return resultado

        # 3. Fallback: pickle dos releases
        resultado = self._baixar_pickle_releases(self.github_release_url, "releases")
        if resultado.sucesso:
            return resultado

        return CacheResult(
            sucesso=False,
            mensagem="Cache de capital não encontrado no GitHub (tentou repositório raw e releases)",
            fonte="nenhum"
        )

    def _baixar_parquet_repo(self) -> CacheResult:
        """Baixa parquet do repositório GitHub."""
        try:
            self._log("info", f"Tentando parquet do repositório: {self.github_raw_url}")
            response = requests.get(self.github_raw_url, timeout=30)

            if response.status_code == 404:
                self._log("warning", "Parquet não encontrado no repositório")
                return CacheResult(sucesso=False, mensagem="Parquet não existe no repositório", fonte="nenhum")

            response.raise_for_status()

            import io
            try:
                df = pd.read_parquet(io.BytesIO(response.content))
                self._log("info", f"Baixado parquet do repositório: {len(df)} registros")
                return CacheResult(
                    sucesso=True,
                    mensagem=f"Baixado do repositório: {len(df)} registros",
                    dados=df,
                    fonte="github_repo"
                )
            except ImportError:
                self._log("warning", "pyarrow não disponível para ler parquet")
                return CacheResult(sucesso=False, mensagem="pyarrow não disponível", fonte="nenhum")

        except requests.RequestException as e:
            self._log("error", f"Erro ao baixar do repositório: {e}")
            return CacheResult(sucesso=False, mensagem=str(e), fonte="nenhum")
        except Exception as e:
            self._log("error", f"Erro: {e}")
            return CacheResult(sucesso=False, mensagem=str(e), fonte="nenhum")

    def _baixar_parquet_release(self) -> CacheResult:
        """Baixa parquet do GitHub Releases."""
        try:
            asset_url = add_release_cache_buster(
                self.github_release_parquet_url,
                self.release_tag,
                self.config.nome,
                "parquet",
            )
            self._log("info", f"Tentando parquet dos releases: {asset_url}")
            response = requests.get(
                asset_url,
                timeout=30,
                headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
            )

            if response.status_code == 404:
                self._log("warning", "Parquet não encontrado nos releases")
                return CacheResult(sucesso=False, mensagem="Parquet não existe nos releases", fonte="nenhum")

            response.raise_for_status()

            import io
            try:
                df = pd.read_parquet(io.BytesIO(response.content))
                self._log("info", f"Baixado parquet dos releases: {len(df)} registros")
                return CacheResult(
                    sucesso=True,
                    mensagem=f"Baixado dos releases: {len(df)} registros",
                    dados=df,
                    fonte="github_releases"
                )
            except ImportError:
                self._log("warning", "pyarrow não disponível para ler parquet")
                return CacheResult(sucesso=False, mensagem="pyarrow não disponível", fonte="nenhum")

        except requests.RequestException as e:
            self._log("error", f"Erro de rede: {e}")
            return CacheResult(sucesso=False, mensagem=f"Erro de rede: {e}", fonte="nenhum")
        except Exception as e:
            self._log("error", f"Erro: {e}")
            return CacheResult(sucesso=False, mensagem=str(e), fonte="nenhum")

    def _baixar_pickle_releases(self, url: str, repo_nome: str = "") -> CacheResult:
        """Baixa pickle do GitHub Releases (formato antigo)."""
        try:
            asset_url = add_release_cache_buster(
                url,
                self.release_tag,
                self.config.nome,
                "pickle",
            )
            self._log("info", f"Tentando pickle dos releases ({repo_nome}): {asset_url}")
            response = requests.get(
                asset_url,
                timeout=30,
                headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
            )

            if response.status_code == 404:
                self._log("warning", f"Cache de capital não encontrado nos releases ({repo_nome})")
                return CacheResult(sucesso=False, mensagem=f"Cache não existe nos releases ({repo_nome})", fonte="nenhum")

            response.raise_for_status()

            import pickle
            import io

            dados_dict = pickle.load(io.BytesIO(response.content))

            # Converter para DataFrame único
            if isinstance(dados_dict, dict):
                dfs = []
                for periodo, df in dados_dict.items():
                    if isinstance(df, pd.DataFrame) and not df.empty:
                        if "Período" not in df.columns:
                            df = df.copy()
                            df["Período"] = str(periodo)
                        dfs.append(df)

                if dfs:
                    df_final = pd.concat(dfs, ignore_index=True)
                else:
                    return CacheResult(sucesso=False, mensagem="Arquivo do GitHub vazio", fonte="nenhum")
            elif isinstance(dados_dict, pd.DataFrame):
                df_final = dados_dict
            else:
                return CacheResult(sucesso=False, mensagem=f"Formato inesperado: {type(dados_dict)}", fonte="nenhum")

            self._log("info", f"Baixado pickle dos releases ({repo_nome}): {len(df_final)} registros")

            return CacheResult(
                sucesso=True,
                mensagem=f"Baixado dos releases ({repo_nome}): {len(df_final)} registros",
                dados=df_final,
                fonte=f"github_releases_{repo_nome}"
            )

        except requests.RequestException as e:
            self._log("error", f"Erro de rede: {e}")
            return CacheResult(sucesso=False, mensagem=f"Erro de rede: {e}", fonte="nenhum")
        except Exception as e:
            self._log("error", f"Erro: {e}")
            return CacheResult(sucesso=False, mensagem=f"Erro: {e}", fonte="nenhum")

    def extrair_periodo(
        self,
        periodo: str,
        dict_aliases: Optional[Dict[str, str]] = None,
        **kwargs
    ) -> CacheResult:
        """Extrai dados de capital de um período da API do BCB.

        Usa o extrator autônomo para produzir dados no formato dos gráficos.

        Args:
            periodo: Período no formato YYYYMM (ex: "202312")
            dict_aliases: Dicionário de aliases para instituições

        Returns:
            CacheResult com DataFrame ou erro
        """
        self._log("info", f"Extraindo período {periodo}...")

        try:
            # Usar extrator autônomo
            from .extractor import extrair_capital

            _ = dict_aliases
            df = extrair_capital(periodo, manter_codinst=self.manter_codinst)

            if df is None or df.empty:
                return CacheResult(
                    sucesso=False,
                    mensagem=f"Sem dados de capital para {periodo}",
                    fonte="nenhum"
                )

            self._log("info", f"Período {periodo}: {len(df)} instituições")

            return CacheResult(
                sucesso=True,
                mensagem=f"Extraído {periodo}: {len(df)} registros",
                dados=df,
                metadata={
                    "periodo": periodo,
                    "n_registros": len(df),
                    "colunas": list(df.columns)
                },
                fonte="api"
            )

        except Exception as e:
            self._log("error", f"Erro ao extrair {periodo}: {e}")
            return CacheResult(
                sucesso=False,
                mensagem=f"Erro: {e}",
                fonte="nenhum"
            )

    # =========================================================================
    # COMPATIBILIDADE COM SISTEMA ANTIGO
    # =========================================================================

    def carregar_formato_antigo(self) -> Optional[dict]:
        """Carrega e retorna no formato antigo {periodo: DataFrame}."""
        resultado = self.carregar()
        if not resultado.sucesso or resultado.dados is None:
            return None

        df = resultado.dados
        if "Período" not in df.columns:
            return None

        dados_dict = {}
        for periodo in df["Período"].unique():
            dados_dict[str(periodo)] = df[df["Período"] == periodo].copy()

        return dados_dict

    def salvar_formato_antigo(
        self,
        dados_dict: dict,
        fonte: str = "api",
        info_extra: Optional[dict] = None
    ) -> CacheResult:
        """Salva a partir do formato antigo {periodo: DataFrame}."""
        if not dados_dict:
            return CacheResult(
                sucesso=False,
                mensagem="Dicionário vazio",
                fonte="nenhum"
            )

        dfs = []
        for periodo, df in dados_dict.items():
            if isinstance(df, pd.DataFrame) and not df.empty:
                df_copy = df.copy()
                if "Período" not in df_copy.columns:
                    df_copy["Período"] = str(periodo)
                dfs.append(df_copy)

        if not dfs:
            return CacheResult(
                sucesso=False,
                mensagem="Nenhum DataFrame válido",
                fonte="nenhum"
            )

        df_final = pd.concat(dfs, ignore_index=True)
        return self.salvar_local(df_final, fonte=fonte, info_extra=info_extra)


def gerar_periodos_trimestrais(
    ano_ini: int,
    mes_ini: int,
    ano_fin: int,
    mes_fin: int
) -> List[str]:
    """Gera lista de períodos trimestrais.

    Args:
        ano_ini: Ano inicial
        mes_ini: Mês inicial (3, 6, 9, ou 12)
        ano_fin: Ano final
        mes_fin: Mês final (3, 6, 9, ou 12)

    Returns:
        Lista de períodos no formato YYYYMM
    """
    meses_validos = [3, 6, 9, 12]
    periodos = []

    for ano in range(ano_ini, ano_fin + 1):
        for mes in meses_validos:
            if ano == ano_ini and mes < mes_ini:
                continue
            if ano == ano_fin and mes > mes_fin:
                continue
            periodos.append(f"{ano}{mes:02d}")

    return periodos
