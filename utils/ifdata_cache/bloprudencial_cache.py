"""CacheManager adapter para BLOPRUDENCIAL mensal (arquivo estático BCB)."""

from __future__ import annotations

import json

from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Optional, Sequence

import pandas as pd

from utils.periodos import referencia

from .base import BaseCache, CacheConfig, CacheResult
from .bloprudencial import load_bloprudencial_df
from .release_config import get_release_config


BLOPRUDENCIAL_CONFIG = CacheConfig(
    nome="bloprudencial",
    descricao="Conglomerados Prudenciais (BLOPRUDENCIAL) - CSV mensal",
    subdir="bloprudencial",
    arquivo_dados="dados.parquet",
    arquivo_metadata="metadata.json",
    github_url_base=None,
    max_idade_horas=168.0,
    colunas_obrigatorias=["Período", "DATA_BASE"],
)


def row_overrides(decisions) -> dict[str, str]:
    """Conta → linha da DRE; a decisão mais recente prevalece."""
    return {item["account"]: item["row"] for item in decisions if item.get("account") and item.get("row")}


class BloprudencialCache(BaseCache):
    """Cache parquet para dados BLOPRUDENCIAL carregados do módulo dedicado."""

    def __init__(self, base_dir: Path):
        release_config = get_release_config()
        runtime_config = replace(BLOPRUDENCIAL_CONFIG, github_url_base=release_config.release_base_url)
        super().__init__(runtime_config, base_dir)

    @property
    def read_data_file(self) -> Path:
        """Arquivo lido hoje, para conferência contra a release."""
        return self.arquivo_dados

    def cosif_decisions(self) -> list[dict]:
        """Decisões da revisão de contas, guardadas no metadata e publicadas com os dados."""
        try:
            return list(json.loads(self.arquivo_metadata.read_text(encoding="utf-8")).get("cosif_decisions") or [])
        except (OSError, ValueError):
            return []

    def row_overrides(self) -> dict[str, str]:
        return row_overrides(self.cosif_decisions())

    def salvar_local(self, dados, *args, metadata_extra=None, **kwargs):
        # Toda gravação, inclusive a extração avulsa, conserva as decisões já tomadas.
        extra = dict(metadata_extra or {})
        decisions = self.cosif_decisions()
        if decisions:
            extra.setdefault("cosif_decisions", decisions)
        return super().salvar_local(dados, *args, metadata_extra=extra, **kwargs)

    def baixar_remoto(self) -> CacheResult:
        # Sem artefato remoto publicado por padrão; o fluxo principal é extração local.
        return CacheResult(
            sucesso=False,
            mensagem="Cache BLOPRUDENCIAL remoto não configurado",
            fonte="nenhum",
        )

    def extrair_periodo(self, periodo: str, **kwargs) -> CacheResult:
        force_refresh = bool(kwargs.get("force_refresh", False))
        base_cache_dir = kwargs.get("cache_dir", self.base_dir / "data" / "cache" / "bcb_bloprudencial")

        try:
            df = load_bloprudencial_df(periodo, cache_dir=base_cache_dir, force_refresh=force_refresh)
            if "Período" not in df.columns:
                df["Período"] = str(periodo)
            return CacheResult(
                sucesso=True,
                mensagem=f"Extração BLOPRUDENCIAL concluída para {periodo}",
                dados=df,
                fonte="api",
            )
        except Exception as exc:
            return CacheResult(
                sucesso=False,
                mensagem=f"Erro ao extrair BLOPRUDENCIAL {periodo}: {exc}",
                fonte="nenhum",
            )

@lru_cache(maxsize=8)
def _pares_mes_documento(caminho: str, _versao: tuple) -> frozenset:
    """Pares (mês, documento) do parquet, lidos uma vez por versão do arquivo."""
    import pyarrow.parquet as pq

    nomes = pq.read_schema(caminho).names
    periodo = next((n for n in ("DATA_BASE", "Data_Base", "data_base", "Período") if n in nomes), None)
    documento = next((n for n in ("DOCUMENTO", "Documento", "doc", "cadoc") if n in nomes), None)
    if periodo is None or documento is None:
        return frozenset()
    pares = pq.read_table(caminho, columns=[periodo, documento]).group_by([periodo, documento]).aggregate([])
    return frozenset(
        (referencia(mes), "".join(ch for ch in str(doc) if ch.isdigit()))
        for mes, doc in zip(pares[periodo].to_pylist(), pares[documento].to_pylist())
    )


def competencias_cobertas(cache: BaseCache, documento: Optional[str] = None) -> set[str]:
    """Meses em que o parquet já traz o documento.

    O parquet guarda o arquivo mensal inteiro do BCB. Conta sem linha num desses meses
    não existe naquele mês, e reler o ZIP só repetiria a resposta vazia.
    """
    caminho = cache.arquivo_dados
    if not caminho.exists():
        return set()
    info = caminho.stat()
    pares = _pares_mes_documento(str(caminho), (info.st_ino, info.st_size, info.st_mtime_ns))
    alvo = "".join(ch for ch in str(documento or "") if ch.isdigit())
    cobertas = {mes for mes, doc in pares if mes and (not alvo or doc == alvo)}
    if alvo == "4066":
        # Balanço semestral: o BCB só publica em junho e dezembro.
        cobertas |= {mes for mes, _ in pares if mes and mes[4:] not in {"06", "12"}}
    return cobertas


def load_bloprudencial_parquet_slice(
    cache: BaseCache,
    *,
    periodos_yyyymm: Sequence[str],
    contas_cosif: Optional[Sequence[str]] = None,
    documentos: Optional[Sequence[str]] = None,
    codigos_congl: Optional[Sequence[str]] = None,
    columns: Optional[Sequence[str]] = None,
    batch_size: int = 32_768,
) -> pd.DataFrame:
    """Lê um recorte do parquet BLOPRUDENCIAL sem materializar o arquivo inteiro.

    O parquet histórico pode ocupar centenas de MiB quando convertido para
    pandas, apesar de ser pequeno em disco. A leitura em batches mantém apenas
    as competências/contas/cadernos pedidos e também aceita colunas numéricas
    ou strings canônicas nos parquets legados.
    """
    parquet_path = cache.arquivo_dados
    requested_periods = {referencia(item) for item in periodos_yyyymm} - {""}
    requested_accounts = tuple(
        value
        for value in ("".join(ch for ch in str(item) if ch.isdigit()) for item in (contas_cosif or ()))
        if value
    )
    requested_documents = tuple(
        value
        for value in ("".join(ch for ch in str(item) if ch.isdigit()) for item in (documentos or ()))
        if value
    )

    if not requested_periods:
        raise ValueError("periodos_yyyymm deve conter ao menos uma competência YYYYMM")
    if not parquet_path.exists():
        return pd.DataFrame(columns=list(columns or ()))

    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq

    parquet_file = pq.ParquetFile(parquet_path)
    schema = parquet_file.schema_arrow
    schema_names = set(schema.names)
    period_column = next(
        (name for name in ("DATA_BASE", "Data_Base", "data_base", "Período") if name in schema_names),
        None,
    )
    account_column = next(
        (name for name in ("CONTA", "Conta", "codigo_conta", "COD_CONTA") if name in schema_names),
        None,
    )
    document_column = next(
        (name for name in ("DOCUMENTO", "Documento", "doc", "cadoc") if name in schema_names),
        None,
    )
    if period_column is None:
        raise ValueError("parquet BLOPRUDENCIAL sem coluna de competência")
    if requested_accounts and account_column is None:
        return pd.DataFrame(columns=list(columns or ()))
    if requested_documents and document_column is None:
        return pd.DataFrame(columns=list(columns or ()))

    requested_columns = schema.names if columns is None else list(columns)
    output_columns = [name for name in requested_columns if name in schema_names]
    if codigos_congl is not None and "COD_CONGL" not in schema_names:
        return pd.DataFrame(columns=output_columns)
    filter_columns = [period_column]
    if requested_accounts and account_column is not None:
        filter_columns.append(account_column)
    if requested_documents and document_column is not None:
        filter_columns.append(document_column)
    if codigos_congl is not None:
        filter_columns.append("COD_CONGL")
    read_columns = list(dict.fromkeys([*output_columns, *filter_columns]))
    if not output_columns:
        return pd.DataFrame(columns=list(columns or ()))

    def _digits_mask(
        batch: pa.RecordBatch,
        column_name: str,
        accepted: Sequence[str],
    ):
        values = batch.column(batch.schema.get_field_index(column_name))
        as_text = pc.cast(values, pa.string())
        canonical = pc.replace_substring_regex(as_text, pattern=r"\D", replacement="")
        return pc.is_in(canonical, value_set=pa.array(list(accepted), type=pa.string()))

    codes = {str(code).strip() for code in codigos_congl or ()}

    def _codes_mask(batch: pa.RecordBatch):
        values = batch.column(batch.schema.get_field_index("COD_CONGL"))
        accepted = [v for v in pc.unique(values).to_pylist() if v is not None and str(v).strip() in codes]
        return pc.is_in(values, value_set=pa.array(accepted, type=values.type))

    frames: list[pd.DataFrame] = []
    for batch in parquet_file.iter_batches(
        batch_size=max(1, int(batch_size)),
        columns=read_columns,
        use_threads=False,
    ):
        # Converter apenas as competências distintas. A máscara mantém o tipo físico do parquet.
        valores = batch.column(batch.schema.get_field_index(period_column))
        aceitos = [v for v in pc.unique(valores).to_pylist() if referencia(v) in requested_periods]
        if not aceitos:
            continue
        mask = pc.is_in(valores, value_set=pa.array(aceitos, type=valores.type))
        if requested_accounts and account_column is not None:
            mask = pc.and_(mask, _digits_mask(batch, account_column, requested_accounts))
        if requested_documents and document_column is not None:
            mask = pc.and_(mask, _digits_mask(batch, document_column, requested_documents))
        if codigos_congl is not None:
            mask = pc.and_(mask, _codes_mask(batch))
        filtered = batch.filter(pc.fill_null(mask, False))
        if filtered.num_rows == 0:
            continue
        frame = filtered.select(output_columns).to_pandas()
        if not frame.empty:
            frames.append(frame)

    if not frames:
        return pd.DataFrame(columns=output_columns)
    return pd.concat(frames, ignore_index=True, copy=False)
