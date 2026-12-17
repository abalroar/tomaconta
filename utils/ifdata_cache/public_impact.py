"""Mede o impacto das mudanças no conteúdo e preserva as competências existentes."""
from __future__ import annotations

from pathlib import Path
import shutil

import pandas as pd
import pyarrow.parquet as pq

from .public_actions import PublicError
from .public_data import QUARTERLY, SOURCES, digest

KEYS = {
    "bloprudencial": ["DATA_BASE", "DOCUMENTO", "COD_CONGL", "CONTA"],
    "balancete_individual": ["DATA_BASE", "CNPJ", "CONTA"],
    "cosif_4010": ["DATA_BASE", "DOCUMENTO", "CNPJ", "CONTA"],
    "mercado_credito_sgs": ["data", "serie"],
    "mercado_imobiliario": ["data", "info"],
    "scr_segmento": ["data_base", "sr", "cliente", "modalidade", "porte"],
    "scr_uf": ["data_base", "uf", "segmento", "cliente", "porte", "modalidade", "submodalidade", "modalidade_bcb"],
    "scr_data": ["data_base", "regiao", "cliente", "porte", "modalidade", "submodalidade", "modalidade_bcb"],
    "taxas_juros_historico": ["inicio_periodo", "codigo_segmento", "codigo_modalidade", "institution_key"],
    **{name: ["Período", "CodInst"] for name in QUARTERLY},
}


def source_files(manager, group):
    if group == "pagamentos":
        return manager.get_cache(SOURCES[group]).dataset_paths()
    names = (*QUARTERLY, "bloprudencial", "balancete_individual", "cosif_4010") if group == "financeiro" else (SOURCES[group],)
    return {k: manager.get_cache(k).arquivo_dados for k in names}


def preserve(manager, group, folder):
    folder.mkdir()
    if group == "scr":
        cache = manager.get_cache("scr_data")
        for year in cache.anos_locais():
            shutil.copyfile(cache.annual_path(year), folder / f"{year}.parquet")
    for key, path in source_files(manager, group).items():
        shutil.copyfile(path, folder / (key + ".parquet"))


def _fingerprints(path: Path, keys):
    # Hashes vetoriais para comparação de linhas. A proteção dos bytes do
    # pacote usa SHA-256, calculado separadamente antes e depois do envio.
    parquet = pq.ParquetFile(path)
    columns = sorted(set(parquet.schema_arrow.names) - {"run_id", "ingested_at"})
    chunks = []
    for batch in parquet.iter_batches(columns=columns, batch_size=100_000):
        frame = batch.to_pandas()
        if frame[keys].isna().any().any():
            raise PublicError("Uma fonte contém chaves incompletas. A versão atual foi mantida.")
        chunks.append(pd.DataFrame({
            "key": pd.util.hash_pandas_object(frame[keys], index=False),
            "value": pd.util.hash_pandas_object(frame, index=False),
            "period": frame[keys[0]].astype(str),
        }))
    return pd.concat(chunks, ignore_index=True).set_index("key")


def _span(values):
    def calendar(item):
        if "/" in item and len(item) == 6:
            return item[2:] + "-" + str(3 * int(item[0])).zfill(2)
        return item
    dates = sorted(set(values), key=calendar)
    if len(dates) <= 6:
        return dates
    return [dates[0], "…", dates[-1]]


def row_delta(key, original: Path | None, candidate: Path, *, revisions=None, sheet=None):
    keys = KEYS[key]
    right = _fingerprints(candidate, keys)
    left = _fingerprints(original, keys) if original else right.iloc[:0]
    if not set(left.period).issubset(set(right.period)):
        raise PublicError(f"A atualização de {key} deixou de fora uma competência anterior.")
    if not left.index.is_unique or not right.index.is_unique:
        raise PublicError(f"A chave de instituição, conta ou série se repetiu em {key}. É preciso revisar a fonte.")
    missing = left[~left.index.isin(right.index)]
    added = right[~right.index.isin(left.index)]
    common = left.index.intersection(right.index)
    diff = left.loc[common, "value"] != right.loc[common, "value"]
    revised = left.loc[common[diff]]
    same_period = added[added.period.isin(left.period.unique())]
    if revisions is not None:
        revisions.add(sheet or key, original, candidate,
                      left.index.get_indexer(missing.index), right.index.get_indexer(same_period.index),
                      left.index.get_indexer(revised.index), right.index.get_indexer(revised.index))
    revised_dates = set(revised.period) | set(missing.period) | set(same_period.period)
    return {"added": len(added), "removed": len(missing), "modified": len(revised),
            "revisions": _span(revised_dates), "new_periods": _span(set(added.period) - set(left.period))}


def payment_delta(original, candidate, *, name=None, revisions=None):
    old, new = pd.read_parquet(original), pd.read_parquet(candidate)
    period = "trimestre" if "trimestre" in old else "ano_mes"
    if old[period].isna().any() or new[period].isna().any():
        raise PublicError("Há registros de pagamentos sem período. A base foi preservada.")
    if not set(old[period]).issubset(set(new[period])):
        raise PublicError("Uma das tabelas de pagamentos perdeu períodos. A base foi preservada.")
    def groups(data):
        return {str(key): pd.util.hash_pandas_object(group[sorted(group.columns)], index=False).sort_values().tolist()
                for key, group in data.groupby(period)}
    a, b = groups(old), groups(new)
    if revisions is not None:
        # O SPB não possui uma chave única comum. Mostrar as linhas que saíram e
        # entraram em cada período, incluindo repetições legítimas da mesma linha.
        def index(frame):
            hashes = pd.util.hash_pandas_object(frame[sorted(frame.columns)], index=False)
            return pd.MultiIndex.from_arrays([hashes, hashes.groupby(hashes).cumcount()])
        left, right = index(old), index(new)
        removed = (~left.isin(right)).nonzero()[0]
        added = (~right.isin(left) & new[period].isin(old[period]).to_numpy()).nonzero()[0]
        revisions.add(name, original, candidate, removed, added)
    return {"revisions": _span([p for p in a if a[p] != b[p]]), "new_periods": _span(set(b) - set(a))}


def _annual_deltas(manager, folder, revisions):
    cache = manager.get_cache("scr_data")
    original = {int(path.stem): path for path in folder.glob("[0-9][0-9][0-9][0-9].parquet")}
    current = {year: cache.annual_path(year) for year in cache.anos_locais()}
    if original.keys() - current.keys():
        raise PublicError("Faltam arquivos anuais do SCR na prévia.")
    changes = {}
    for year, path in current.items():
        old = original.get(year)
        if old and digest(old) == digest(path):
            continue
        delta = row_delta("scr_uf", old, path, revisions=revisions, sheet=f"scr_uf_{year}")
        if delta["modified"] or delta["added"] or delta["removed"]:
            changes[str(year)] = delta
    return changes


def add_impact(manager, group, folder, changes, *, revisions=None):
    paths = source_files(manager, group)
    keep = []
    for change in changes:
        key = change["source"]
        if group == "pagamentos":
            impacts = {name: payment_delta(folder / (name + ".parquet"), path, name=name, revisions=revisions)
                       for name, path in paths.items()}
            impacts = {k: v for k, v in impacts.items() if v["revisions"] or v["new_periods"]}
            if impacts:
                keep.append(dict(change, datasets=impacts, revisions=_span(
                    p for v in impacts.values() for p in v["revisions"])))
        elif key in paths:
            impact = row_delta(key, folder / (key + ".parquet"), paths[key], revisions=revisions)
            if group == "scr":
                impact["years"] = _annual_deltas(manager, folder, revisions)
            if impact["added"] or impact["removed"] or impact["modified"] or impact.get("years"):
                keep.append(dict(change, **impact))
        else:
            # Indicadores calculados e tabelas de leitura rápida.
            keep.append(change)
    return keep
