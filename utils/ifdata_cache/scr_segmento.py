"""Cache do SCR.data por segmento prudencial (S1–S5).

O SCR.data v2 (``scrdata_{ano}.zip``), usado pelo cache ``scr_data``, troca o
segmento prudencial pelo tipo de instituição. O BCB continua publicando o
leiaute anterior em ``planilha_{ano}.zip``, com a coluna ``sr`` (S1 a S5), a
carteira inadimplida arrastada e o ativo problemático. É a mesma fonte do
painel "Credit by Bank Size" do IBBA Financials Hub.

Grão materializado, igual ao do Hub::

    data_base x sr x cliente x modalidade x porte

Cada CSV mensal tem ~300 MB; a agregação cai para ~550 linhas por mês. O
arquivo anual é baixado para um diretório temporário, lido mês a mês e
descartado, então o app só carrega o parquet agregado.

Alguns meses chegam incompletos da fonte: em 2026, maio, agosto e setembro
vieram sem S1 e S2. Esses meses ficam fora do parquet e são listados em
``meses_incompletos`` no metadado, em vez de aparecerem como queda de 90% da
carteira.
"""

from __future__ import annotations

import json
import tempfile
import zipfile
from dataclasses import replace
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence

import pandas as pd
import requests

from .base import BaseCache, CacheConfig, CacheResult
from .release_config import add_release_cache_buster, build_release_asset_url, get_release_config
from .update_state import locked_cache_update, mutation_lock


PLANILHA_URL_TEMPLATE = "https://www.bcb.gov.br/pda/desig/planilha_{ano}.zip"
SCR_PAGINA_URL = "https://www.bcb.gov.br/estabilidadefinanceira/scrdata"
# O WAF do BCB rejeita o User-Agent padrão do requests em alguns caminhos.
REQUEST_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; TomaConta/1.0)"}
REQUEST_TIMEOUT = 300
DOWNLOAD_CHUNK = 1 << 20

# O Hub começa em jan/2020; é também o início da janela que usamos.
PRIMEIRO_ANO = 2020

SEGMENTOS = ("S1", "S2", "S3", "S4", "S5")
DIMENSOES = ["data_base", "sr", "cliente", "modalidade", "porte"]
METRICAS = ["carteira_ativa", "carteira_inadimplida_arrastada", "ativo_problematico"]
COLUNAS = [*DIMENSOES, *METRICAS]
CSV_USECOLS = [*DIMENSOES, *METRICAS]

# Um segmento com menos da metade da carteira do mês completo anterior indica
# arquivo truncado na fonte (os meses incompletos de 2026 ficaram abaixo de 10%).
LIMIAR_SEGMENTO_INCOMPLETO = 0.5


SCR_SEGMENTO_CONFIG = CacheConfig(
    nome="scr_segmento",
    descricao="SCR.data por segmento prudencial S1–S5 (BCB, leiaute planilha)",
    subdir="scr_segmento",
    arquivo_dados="dados.parquet",
    arquivo_metadata="metadata.json",
    github_url_base=None,
    max_idade_horas=24.0 * 35,
    colunas_obrigatorias=COLUNAS,
    api_url=None,
)


# =============================================================================
# LEITURA E AGREGAÇÃO
# =============================================================================


def _sem_prefixo(valores: pd.Series) -> pd.Series:
    """Tira o "PF - "/"PJ - " e o preenchimento com espaços do leiaute antigo."""
    return valores.astype(str).str.replace(r"^P[FJ] - ", "", regex=True).str.strip()


def _numero(valores: pd.Series) -> pd.Series:
    texto = valores.astype(str).str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    return pd.to_numeric(texto, errors="coerce")


def agregar_csv_mensal(arquivo) -> pd.DataFrame:
    """Lê um ``planilha_AAAAMM.csv`` e agrega no grão do painel."""
    bruto = pd.read_csv(
        arquivo,
        sep=";",
        encoding="utf-8-sig",
        dtype=str,
        usecols=CSV_USECOLS,
        keep_default_na=False,
    )
    if bruto.empty:
        return pd.DataFrame(columns=COLUNAS)
    bruto["data_base"] = bruto["data_base"].str[:7]
    for coluna in ("cliente", "sr"):
        bruto[coluna] = bruto[coluna].str.strip()
    for coluna in ("modalidade", "porte"):
        bruto[coluna] = _sem_prefixo(bruto[coluna])
    for coluna in METRICAS:
        bruto[coluna] = _numero(bruto[coluna])
    bruto = bruto[bruto["sr"].isin(SEGMENTOS) & bruto["cliente"].isin(("PF", "PJ"))]
    return (
        bruto.groupby(DIMENSOES, as_index=False, sort=True)[METRICAS]
        .sum(min_count=1)
        .astype({coluna: "float64" for coluna in METRICAS})
    )


def meses_incompletos(dados: pd.DataFrame, limiar: float = LIMIAR_SEGMENTO_INCOMPLETO) -> Dict[str, List[str]]:
    """Meses em que algum segmento falta ou caiu abaixo do limiar.

    A referência de cada segmento é o último mês anterior considerado
    completo, para que dois meses truncados seguidos não se validem entre si.
    """
    if dados.empty:
        return {}
    por_segmento = (
        dados.groupby(["data_base", "sr"])["carteira_ativa"].sum().unstack("sr").reindex(columns=SEGMENTOS)
    ).sort_index()
    problemas: Dict[str, List[str]] = {}
    referencia: Optional[pd.Series] = None
    for data_base, linha in por_segmento.iterrows():
        faltantes = [seg for seg in SEGMENTOS if pd.isna(linha[seg]) or linha[seg] <= 0]
        if referencia is not None:
            faltantes += [
                seg for seg in SEGMENTOS
                if seg not in faltantes and linha[seg] < limiar * referencia[seg]
            ]
        if faltantes:
            problemas[str(data_base)] = sorted(faltantes)
        else:
            referencia = linha
    return problemas


# =============================================================================
# CACHE
# =============================================================================


class SCRSegmentoCache(BaseCache):
    """Materializa o SCR.data por segmento prudencial num parquet pequeno."""

    def __init__(self, base_dir: Path, *, session: Optional[requests.Session] = None):
        release = get_release_config()
        config = replace(SCR_SEGMENTO_CONFIG, github_url_base=release.release_base_url)
        super().__init__(config, base_dir)
        self.session = session

    # -- fonte -------------------------------------------------------------

    def _baixar_zip(self, ano: int, destino: Path) -> None:
        http = self.session or requests
        url = PLANILHA_URL_TEMPLATE.format(ano=ano)
        with http.get(url, headers=REQUEST_HEADERS, timeout=REQUEST_TIMEOUT, stream=True) as resposta:
            if resposta.status_code != 200:
                raise RuntimeError(f"{url}: HTTP {resposta.status_code}")
            with destino.open("wb") as arquivo:
                for bloco in resposta.iter_content(DOWNLOAD_CHUNK):
                    arquivo.write(bloco)

    def agregar_ano(self, ano: int, *, zip_path: Optional[Path] = None,
                    progress: Optional[Callable[[str], None]] = None) -> pd.DataFrame:
        """Baixa (ou reaproveita) o ZIP do ano e agrega todos os meses."""
        with tempfile.TemporaryDirectory(prefix="scr_segmento_") as tmp:
            caminho = zip_path or Path(tmp) / f"planilha_{ano}.zip"
            if zip_path is None:
                if progress:
                    progress(f"{ano}: baixando {PLANILHA_URL_TEMPLATE.format(ano=ano)}")
                self._baixar_zip(ano, caminho)
            partes = []
            with zipfile.ZipFile(caminho) as pacote:
                nomes = sorted(nome for nome in pacote.namelist() if nome.lower().endswith(".csv"))
                for nome in nomes:
                    if progress:
                        progress(f"{ano}: agregando {nome}")
                    with pacote.open(nome) as arquivo:
                        partes.append(agregar_csv_mensal(arquivo))
        partes = [parte for parte in partes if not parte.empty]
        return pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=COLUNAS)

    @locked_cache_update
    def materialize_history(
        self,
        *,
        ano_inicial: Optional[int] = PRIMEIRO_ANO,
        ano_final: Optional[int] = None,
        overwrite: bool = False,
        progress_callback: Callable[[float, str], None] | None = None,
        zips: Optional[Dict[int, Path]] = None,
    ) -> CacheResult:
        ano_final = ano_final or date.today().year
        anos = list(range(int(ano_inicial or PRIMEIRO_ANO), int(ano_final) + 1))
        if not anos:
            return CacheResult(False, "Ano inicial posterior ao final", fonte="nenhum")

        anterior = pd.DataFrame(columns=COLUNAS)
        incompletos_anteriores: Dict[str, list] = {}
        if not overwrite and self.existe_leitura():
            carregado = self.carregar_local()
            if not carregado.sucesso:
                return CacheResult(False, f"Base existente não pôde ser preservada: {carregado.mensagem}", fonte="nenhum")
            anterior = carregado.dados
            # Meses truncados de anos não reextraídos continuam fora da base e no aviso.
            incompletos_anteriores = {
                mes: segmentos for mes, segmentos in ((carregado.metadata or {}).get("meses_incompletos") or {}).items()
                if int(str(mes)[:4]) not in anos
            }

        partes = []
        for posicao, ano in enumerate(anos):
            def avisar(mensagem: str, _p=posicao) -> None:
                if progress_callback:
                    progress_callback(_p / len(anos), mensagem)
            try:
                partes.append(self.agregar_ano(ano, zip_path=(zips or {}).get(ano), progress=avisar))
            except Exception as exc:  # noqa: BLE001 - a base anterior fica intacta
                return CacheResult(False, f"{ano}: {exc}; base anterior preservada", fonte="nenhum")

        novos = pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=COLUNAS)
        if novos.empty:
            return CacheResult(False, "Nenhum mês extraído", fonte="nenhum")
        # Meses reextraídos substituem os anteriores por inteiro.
        meses_novos = set(novos["data_base"])
        anterior = anterior[~anterior["data_base"].isin(meses_novos)] if not anterior.empty else anterior
        combinado = pd.concat([anterior, novos], ignore_index=True) if not anterior.empty else novos

        incompletos = meses_incompletos(combinado)
        completos = combinado[~combinado["data_base"].isin(incompletos)]
        incompletos = dict(sorted({**incompletos_anteriores, **incompletos}.items()))
        completos = completos.sort_values(DIMENSOES).reset_index(drop=True)
        if completos.empty:
            return CacheResult(False, "Nenhum mês completo na fonte", fonte="nenhum")

        meses = sorted(completos["data_base"].unique().tolist())
        salvo = self.salvar_local(
            completos,
            fonte="SCR.data (planilha) / BCB",
            metadata_extra={
                "periodos": [mes.replace("-", "") for mes in meses],
                "total_periodos": len(meses),
                "primeira_data_base": meses[0],
                "ultima_data_base": meses[-1],
                "meses_incompletos": incompletos,
                "fonte_url": PLANILHA_URL_TEMPLATE.format(ano="{ano}"),
                "pagina_fonte": SCR_PAGINA_URL,
                "baseline_publication_id": self._publication_metadata().get("publication_id"),
            },
            info_extra={"anos_extraidos": anos},
        )
        if salvo.sucesso:
            aviso = (
                f"; {len(incompletos)} mês(es) incompletos na fonte fora da base: {', '.join(sorted(incompletos))}"
                if incompletos else ""
            )
            salvo.mensagem = f"{len(meses)} meses ({meses[0]} a {meses[-1]}), {len(completos)} linhas{aviso}"
        return salvo

    # -- leitura -----------------------------------------------------------

    def baixar_remoto(self) -> CacheResult:
        data_url = add_release_cache_buster(
            build_release_asset_url(f"{self.config.nome}_dados.parquet"), self.config.nome, "parquet",
        )
        metadata_url = add_release_cache_buster(
            build_release_asset_url(f"{self.config.nome}_metadata.json"), self.config.nome, "metadata",
        )
        headers = {"Cache-Control": "no-cache", "Pragma": "no-cache"}
        try:
            resposta = requests.get(data_url, timeout=120, headers=headers)
            if resposta.status_code != 200:
                return CacheResult(False, f"Asset remoto indisponível ({resposta.status_code})", fonte="nenhum")
            frame = pd.read_parquet(BytesIO(resposta.content))
            metadata = None
            resposta_meta = requests.get(metadata_url, timeout=30, headers=headers)
            if resposta_meta.status_code == 200:
                metadata = resposta_meta.json()
            return CacheResult(True, f"{len(frame)} linhas", dados=frame, metadata=metadata,
                               fonte="github_releases")
        except Exception as exc:  # noqa: BLE001
            return CacheResult(False, f"Falha ao baixar o cache remoto: {exc}", fonte="nenhum")

    def carregar(self, forcar_remoto: bool = False) -> CacheResult:
        # A base publicada vai junto com o código (data/bundled); a leitura local
        # não expira e não depende de asset no release.
        if not forcar_remoto and self.existe_leitura():
            local = self.carregar_local()
            if local.sucesso:
                return local
        resultado = super().carregar(forcar_remoto=forcar_remoto)
        if resultado.sucesso and resultado.fonte == "github_releases" and resultado.metadata:
            with mutation_lock(self.base_dir):
                local = json.loads(self.arquivo_metadata_runtime.read_text(encoding="utf-8"))
                metadata = {**resultado.metadata, **{chave: local[chave] for chave in (
                    "integridade", "total_registros", "colunas", "formato",
                ) if chave in local}}
                self._write_json_atomic(self.arquivo_metadata_runtime, metadata)
                resultado.metadata = metadata
        return resultado

    def extrair_periodo(self, periodo: str, **kwargs) -> CacheResult:
        try:
            mes = pd.Period(str(periodo), freq="M")
        except Exception:  # noqa: BLE001
            return CacheResult(False, "Período deve ser YYYYMM ou YYYY-MM", fonte="nenhum")
        try:
            dados = self.agregar_ano(mes.year, zip_path=kwargs.get("zip_path"))
        except Exception as exc:  # noqa: BLE001
            return CacheResult(False, str(exc), fonte="nenhum")
        dados = dados[dados["data_base"] == mes.strftime("%Y-%m")]
        return CacheResult(not dados.empty, f"{len(dados)} linhas para {mes}", dados=dados, fonte="api")
