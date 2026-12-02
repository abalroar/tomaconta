"""Reconcile published third-quarter statements against the BCB ZIPs, in integer cents."""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from decimal import Decimal
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
GROUP = re.compile(r"([1245678])0{8}\d")
EXAMPLES = {"individual": {"60701190"}, "prudential": {"C0080099"}}


def read_groups(folder, sources, document, period):
    id_column = "CNPJ" if document == "4010" else "COD_CONGL"
    entities = {}
    for source in sources:
        if source["period"] != period or source["document"].split("/")[0] != document:
            continue
        path = folder / source["url"].rsplit("/", 1)[-1]
        if hashlib.sha256(path.read_bytes()).hexdigest() != source["sha256"]:
            raise ValueError(f"ZIP divergente do recibo BCB: {path.name}")
        with ZipFile(path) as archive, archive.open(archive.namelist()[0]) as contents:
            stream = io.TextIOWrapper(contents, encoding="latin1")
            for line in stream:
                if line.lstrip("#").startswith("DATA_BASE;"):
                    columns = line.strip().lstrip("#").split(";")
                    break
            else:
                raise ValueError(f"Arquivo sem cabeçalho COSIF: {path.name}")
            for row in csv.DictReader(stream, fieldnames=columns, delimiter=";"):
                if row["DOCUMENTO"] != document:
                    continue
                if row["DATA_BASE"] != period:
                    raise ValueError(f"Data-base divergente: {path.name}")
                entity = entities.setdefault(row[id_column], {})
                match = GROUP.fullmatch(row["CONTA"])
                if match:
                    group = match[1]
                    if group in entity or not re.fullmatch(r"-?\d+,\d\d", row["SALDO"]):
                        raise ValueError(f"Grupo duplicado ou saldo inválido: {row[id_column]}, {period}, {group}")
                    entity[group] = int(row["SALDO"].replace(",", ""))
    if not entities:
        raise ValueError(f"Documento {document} ausente em {period}")
    return entities


def total(groups, prefixes):
    values = [groups[key] for key in prefixes if key in groups]
    return sum(values) if values else None


def read_amount(table, row, period):
    cell = next(item for item in table["rows"] if item["id"] == row)["cells"][period]["amount"]
    return None if cell["value"] is None else round(Decimal(str(cell["value"])) * 100_000_000)


def validate(index_path, source_dir, receipt):
    index = json.loads(index_path.read_text())
    period = receipt["period"]
    if not re.fullmatch(r"\d{4}09", period):
        raise ValueError("Conferência de nove meses exige a competência de setembro")
    june = period[:4] + "06"
    output = {}
    for scope, doc in (("individual", "4010"), ("prudential", "4060")):
        first = read_groups(source_dir, receipt["sources"], doc, june)
        last = read_groups(source_dir, receipt["sources"], doc, period)
        entities = {i["code"]: i for i in index["institutions"] if i["scope"] == scope and period in i["periods"]}
        if set(entities) != set(last):
            raise ValueError(f"Universo do índice difere do BCB para {doc}")
        report = {"institutions": len(last), "ytd_numeric": 0, "ytd_missing": [], "examples_brl": {},
                  "max_difference_cents": {}, "checks": Counter(), "one_sided_result_reconciled": []}
        for code, entity in entities.items():
            packet_path = index_path.parent / Path(entity["path"]).name
            raw = packet_path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != entity["snapshotSha256"]:
                raise ValueError(f"Hash divergente para {code}")
            packet = json.loads(gzip.decompress(raw))
            if packet["scope"] != scope or packet["code"] != code:
                raise ValueError(f"Perímetro ou identidade divergente para {code}")
            tables = {t["name"]: t for t in packet["tables"]}
            now, before = last[code], first.get(code, {})
            first_half, third_quarter = total(before, "78"), total(now, "78")
            ytd = None if first_half is None or third_quarter is None else first_half + third_quarter
            if ytd is None:
                report["ytd_missing"].append({"code": code, "name": entity["name"], "missing_document":
                    [june] if code not in first else [], "missing_result": [
                    p for p, value in [(june, first_half), (period, third_quarter)] if value is None]})
                if any(row["cells"][period]["amount"]["value"] is not None for row in tables["DRE"]["rows"]):
                    raise ValueError(f"DRE parcial sem base {doc} {code}")
            else:
                report["ytd_numeric"] += 1
            def check(label, expected, observed):
                if (expected is None) != (observed is None):
                    raise ValueError(f"N/D divergente {label} {doc} {code}: {expected} x {observed}")
                if observed is not None:
                    diff = abs(int(observed) - expected)
                    if diff > 100:
                        raise ValueError(f"Saldo divergente {label} {doc} {code}: {diff} centavos")
                    report["max_difference_cents"][label] = max(report["max_difference_cents"].get(label, 0), diff)
                report["checks"][label] += 1
            check("net_ytd", ytd, read_amount(tables["DRE"], "net", period))
            check("net_in_balance", ytd, read_amount(tables["Balanço"], "net", period))
            assets = total(now, "12")
            check("assets_at_date", assets, read_amount(tables["Balanço"], "assets", period))
            if "6" in now:
                check("equity_at_date", now["6"] + (third_quarter or 0), read_amount(tables["Balanço"], "equity", period))
            for p, groups in [(june, before), (period, now)]:
                # One reported side can determine profit when the independent accounting equation closes.
                if ("7" in groups) != ("8" in groups):
                    assets_check, liabilities, capital = total(groups, "12"), total(groups, "45"), groups.get("6")
                    if assets_check is None or capital is None:
                        raise ValueError(f"Resultado unilateral sem controle patrimonial: {doc} {code} {p}")
                    check("one_sided_result", total(groups, "78"), assets_check - (liabilities or 0) - capital)
                    report["one_sided_result_reconciled"].append([code, p])
            if code in EXAMPLES[scope]:
                report["examples_brl"][code] = {k: format(Decimal(v) / 100, ".2f") for k,v in
                    [("jan_jun", first_half), ("jul_set", third_quarter), ("jan_set", ytd)]}
        output[scope] = report
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("source_dir", type=Path)
    parser.add_argument("--index", type=Path, default=ROOT / "web/public/data/statements/index.json")
    args = parser.parse_args()
    print(json.dumps(validate(args.index, args.source_dir, json.loads(args.receipt.read_bytes())),
                     ensure_ascii=False, indent=2))
