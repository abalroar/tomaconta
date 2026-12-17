"""Monta uma prévia isolada a partir das bases públicas já aprovadas."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import shutil

from utils.ifdata_cache import CacheManager
from utils.ifdata_cache.financial_analysis_update import discover_source, update
from utils.ifdata_cache.public_actions import PublicError
from utils.ifdata_cache.public_impact import add_impact, preserve
from utils.ifdata_cache.public_revisions import Revisions, FILENAME
from utils.ifdata_cache.public_data import (
    FILE, GROUPS, QUARTERLY, REPO, REQUIRED, SOURCES, digest, download,
    download_package, unpack, validate_read, write_package,
)
from utils.ifdata_cache.update_backend import collect_official_artifacts
from utils.periodos import referencia

ROOT = Path(__file__).resolve().parents[1]


def inventory(gh):
    """Na primeira migração, bloquear se o código não representar a release real."""
    source = ROOT / "data/cache/manifest.json"
    previous = json.loads(source.read_bytes())
    def index(tag):
        release = gh.get(f"/releases/tags/{tag}")
        if release["tag_name"] != tag or release.get("draft"):
            raise PublicError("Não foi possível identificar a publicação anterior.")
        return {a["name"]: (a["size"], a["digest"].removeprefix("sha256:")) for a in release["assets"]}

    tag = previous["release"]["tag"]
    scr = previous["caches"]["scr_data"]
    general = index(tag)
    dedicated = index(scr["release_tag"])
    if (digest(source) != general["manifest.json"][1]
            or scr["sha256"] != dedicated["scr_data_dados.parquet"][1]
            or any(general[name][1] != r["sha256"] for name, r in previous["published_assets"].items())):
        raise PublicError("As releases mudaram. É preciso reconciliar a base inicial antes da publicação.")
    return previous, dedicated


def seed(gh, work: Path, *, fetch=download):
    previous, dedicated = inventory(gh)
    files = collect_official_artifacts(CacheManager(ROOT))
    # Não misturar tags. O SCR integral tem anexos homônimos na release geral.
    local = Counter(digest(path) for name, path in files.items() if name.startswith("data/cache/")
                    and "/institution_registry/" not in name)
    if local != Counter(a["sha256"] for a in previous["published_assets"].values()):
        raise PublicError("Os arquivos locais não coincidem com o inventário da release.")
    for name, src in files.items():
        dst = work / name
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    cache = CacheManager(work).get_cache("scr_data")
    paths = {"scr_data_dados.parquet": cache.arquivo_dados_runtime,
             "scr_data_metadata.json": cache.arquivo_metadata_runtime, "scr_data_manifest.json": cache.manifest_path}
    paths.update({f"scr_data_dim_{k}.parquet": p for k, p in cache.dimension_paths().items()})
    tag = previous["caches"]["scr_data"]["release_tag"]
    for name in dedicated:
        if name.startswith("scr_data_ano_"):
            year = int(Path(name).stem.removeprefix("scr_data_ano_"))
            paths[f"scr_data_ano_{year}.parquet"] = cache.annual_path(year)
    if set(paths) != set(dedicated):
        raise PublicError("O conjunto de arquivos do SCR mudou de formato.")
    for name, target in paths.items():
        target.parent.mkdir(parents=True, exist_ok=True)
        fetch(f"https://github.com/{REPO}/releases/download/{tag}/{name}", target, *dedicated[name])
    if set(collect_official_artifacts(CacheManager(work))) != set(files) | {
        p.relative_to(work).as_posix() for p in paths.values()
    }:
        raise PublicError("A importação do SCR não preservou todos os arquivos.")


def periods(record):
    return {referencia(p) or str(p) for p in record.get("periods", [])}


def compare(before, after, group):
    """Usar os períodos e o conteúdo efetivos. Datas de gravação não são novidades."""
    changed = []
    allowed = set(QUARTERLY) | {"bloprudencial", "balancete_individual", "cosif_4010", "critical_screens",
                               "derived_metrics", "derived_metrics_individual"} if group == "financeiro" else {SOURCES[group]}
    for key in REQUIRED:
        old, new = before[key], after[key]
        if (periods(old) - periods(new) or new["max_period_ref"] < old["max_period_ref"]
                or not new["record_count"]):
            raise PublicError(f"A carga de {key} perdeu períodos ou registros obrigatórios. A versão anterior foi mantida.")
        # Uma UF pode ter retificação compensada por outra na mesma região.
        if ((group, key) != ("scr", "scr_data") and old["sha256"] == new["sha256"]
                and old.get("dataset_hashes") == new.get("dataset_hashes")):
            continue
        if key not in allowed:
            raise PublicError("Houve uma alteração fora do escopo da consulta.")
        def period(row):
            if key == SOURCES["taxas"] and row.get("periods"):
                return max(row["periods"])
            return row["max_period_ref"]
        changed.append({"source": key, "before": period(old), "after": period(new),
                        "rows_before": old["record_count"], "rows_after": new["record_count"]})
    return changed


def financial(work, before):
    """Cada mês intermediário passa pelas mesmas validações, sem tocar a versão ativa."""
    newest, csv = discover_source(work / "captura")
    last = before["bloprudencial"]["max_period_ref"]
    if newest < last:
        raise PublicError("A última competência disponível está atrás da versão publicada. Tente mais tarde.")
    from tools.update_caches_cli import _gerar_periodos_mensais
    # Reconfere a competência mais recente, inclusive se o BCB a tiver retificado.
    months = _gerar_periodos_mensais(last, newest)
    if len(months) > 13:
        raise PublicError("Mais de doze meses pendentes. Revise a cobertura antes de prosseguir.")
    results = []
    for month in months:
        report, _ = update(work, period=month, csv=csv if month == newest else None,
                           complete=True, progress=lambda message: print(month, message, flush=True))
        if report["status"] == "failed":
            raise PublicError("A coleta ou a conciliação contábil falhou. Consulte os detalhes da execução.")
        checks = report["validation"]
        quarter_check = report.get("ifdata_validation") or {}
        warnings = [*checks["warnings"], *quarter_check.get("warnings", [])]
        pending = set(report.get("pending_review") or [])
        items = [item for item in checks["review"] if item["id"] in pending]
        summary = {"month": month, "quarter": report.get("ifdata_period"),
                   "institutions": checks["institutions"], "checks": checks["checks"] + quarter_check.get("checks", 0),
                   "warnings": len(warnings), "blocked": len(pending),
                   "warning_types": dict(Counter(w["check"] for w in warnings).most_common()),
                   "review": [{k: item.get(k) for k in ("kind", "period", "document", "account", "name", "total_brl", "previous_brl")}
                              for item in items[:50]]}
        results.append(summary)
        if pending or report["status"] == "needs_review":
            return results
        if not summary["quarter"] or report.get("individual", {}).get("status") == "unavailable":
            raise PublicError("Um relatório necessário ao fechamento ainda não pôde ser conferido. Consulte novamente mais tarde.")
    return results


def monthly_individual(work, before, checks):
    """O Explorador e os balanços usam os mesmos cinco ZIPs do 4010 no fechamento."""
    import pandas as pd
    from scripts.ingest_cosif_4010 import ingest
    from tools.update_caches_cli import _gerar_periodos_mensais
    from utils.ifdata_cache.balancete_individual import statement_rows
    from utils.ifdata_cache.financial_analysis_update import same_data
    from utils.ifdata_cache.update_service import run_adapter_update

    manager = CacheManager(work)
    cache = manager.get_cache("cosif_4010")
    last, newest = before["cosif_4010"]["max_period_ref"], checks[-1]["month"]
    months = set(_gerar_periodos_mensais(last, newest)) if last <= newest else set()
    quarters = {item["quarter"] for item in checks}
    months.update(quarters)
    if len(months) > 14:
        raise PublicError("Revise a cobertura dos balancetes individuais antes de atualizar.")
    print("Conferindo os cinco grupos de balancetes mensais 4010", flush=True)
    try:
        # Os ZIPs de fechamento já foram obtidos na consulta desta pasta isolada.
        run_adapter_update(manager, "cosif_4010", lambda: ingest(cache, sorted(months)),
                           options={"periodos": sorted(months)})
    except (ValueError, RuntimeError, OSError) as exc:
        raise PublicError("O caderno 4010 ainda não pôde ser conferido em todos os grupos. Repita mais tarde.") from exc
    individual = manager.get_cache("balancete_individual")
    for quarter in quarters:
        full = pd.read_parquet(cache.arquivo_dados, filters=[("DATA_BASE", "=", quarter)])
        if not same_data(statement_rows(full), individual.load_period(quarter)):
            raise PublicError("Os saldos do Explorador e do balanço individual divergem no fechamento.")


def other_source(work, group):
    from tools.update_caches_cli import _execute, cli_parser
    from utils.ifdata_cache.update_state import mutation_lock
    today = date.today()
    options = ["--tipo", SOURCES[group]]
    if group == "pagamentos":
        # O modo incremental nativo pula tabelas já presentes.
        # Atualize todas na pasta isolada e bloqueie perdas de períodos.
        options.extend(["--modo", "overwrite"])
    if group == "taxas":
        options.extend(["--taxas-inicio", (today - timedelta(days=90)).isoformat(), "--taxas-fim", today.isoformat()])
    if group in ("scr", "porte"):
        options.extend(["--scr-ano-inicial", str(today.year - 1)])
    args = cli_parser().parse_args(options)
    with mutation_lock(work):
        if _execute(args, CacheManager(work)) != 0:
            raise PublicError("A fonte não concluiu a atualização. A base anterior foi mantida.")


def prepare(gh, folder: Path, *, group, parent, active, version, commit):
    if group not in GROUPS:
        raise PublicError("Escolha uma das bases disponíveis.")
    work = folder / "trabalho"
    if active:
        download_package(active, folder / "anterior.zip")
        unpack(folder / "anterior.zip", active, work)
    else:
        seed(gh, work)
    before = validate_read(CacheManager(work))["caches"]
    preserve(CacheManager(work), group, folder / "antes")
    result = {"schema": 1, "group": group, "parent": parent, "previous": active["version"] if active else None,
              "version": version, "sequence": active["sequence"] + 1 if active else 1,
              "commit": commit, "created": datetime.now(timezone.utc).isoformat()}
    if group == "financeiro":
        result["checks"] = financial(work, before)
        if any(c["blocked"] for c in result["checks"]):
            return dict(result, status="review")
        monthly_individual(work, before, result["checks"])
    else:
        other_source(work, group)
    manager = CacheManager(work)
    after = validate_read(manager)["caches"]
    if group == "porte":
        metadata = json.loads(manager.get_cache(SOURCES[group]).arquivo_metadata.read_bytes())
        result["excluded"] = metadata.get("meses_incompletos", {})
    if group == "financeiro":
        last = result["checks"][-1]
        if (any(after[k]["max_period_ref"] != last["quarter"] for k in QUARTERLY)
                or after["bloprudencial"]["max_period_ref"] != last["month"]
                or after["cosif_4010"]["max_period_ref"] < last["month"]
                or after["balancete_individual"]["max_period_ref"] < last["quarter"]):
            raise PublicError("Os relatórios não cobrem o mesmo fechamento. A base anterior foi mantida.")
    revisions = Revisions()
    result["changes"] = add_impact(manager, group, folder / "antes", compare(before, after, group),
                                   revisions=revisions)
    if not result["changes"]:
        return dict(result, status="unchanged")
    if revisions.sheets:
        result["review_file"] = revisions.save(folder / FILENAME, version)
    files = collect_official_artifacts(manager, changed=[row["source"] for row in result["changes"]])
    result.update(write_package(files, folder / FILE))
    result.update(status="ready", files=len(files))
    # Validar os bytes que serão publicados em uma segunda pasta.
    restored = folder / "leitura"
    unpack(folder / FILE, result, restored)
    validate_read(CacheManager(restored))
    return result
