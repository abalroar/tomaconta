"""GitHub Actions. Consultar nunca ativa dados. Publicar nunca repete a extração."""
from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import tempfile
import time

import requests

from utils.ifdata_cache.public_actions import GitHub, PublicError, confirmation
from utils.ifdata_cache.public_data import (
    BRANCH, FILE, GROUPS, REPO, check_version, digest, download_package, restore_code,
)


def head(gh):
    result = gh.request("GET", f"/git/ref/heads/{BRANCH}", ok=(200, 404))
    if result.status_code == 404:
        return None, None
    sha = result.json()["object"]["sha"]
    return sha, at_commit(gh, sha)


def at_commit(gh, sha):
    current = gh.get("/contents/ativa.json", params={"ref": sha})
    data = json.loads(base64.b64decode(current["content"]))
    check_version(data)
    return data


def activate(gh, pointer, parent):
    """Criar um commit com um único arquivo na branch de dados, sem tocar na main."""
    check_version(pointer)
    content = json.dumps(pointer, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    tree = gh.request("POST", "/git/trees", ok=(201,), json={"tree": [
        {"path": "ativa.json", "mode": "100644", "type": "blob", "content": content},
    ]}).json()
    commit = gh.request("POST", "/git/commits", ok=(201,), json={
        "tree": tree["sha"], "parents": [parent] if parent else [],
        "message": "Ativa " + pointer["version"],
    }).json()
    if parent:
        gh.request("PATCH", f"/git/refs/heads/{BRANCH}", json={"sha": commit["sha"], "force": False})
    else:
        gh.request("POST", "/git/refs", ok=(201,), json={"ref": f"refs/heads/{BRANCH}", "sha": commit["sha"]})
    if head(gh) != (commit["sha"], pointer):
        raise PublicError("O envio terminou, mas a leitura da referência não foi confirmada. Confira o histórico.")


def release(gh, info, archive, verification):
    """O envio não apaga anexos. Uma tentativa interrompida pode reaproveitar o mesmo ZIP."""
    version = info["version"]
    found = gh.request("GET", f"/releases/tags/{version}", ok=(200, 404))
    if found.status_code == 404:
        # O endpoint por tag pode omitir rascunhos.
        drafts = [r for r in gh.get("/releases", params={"per_page": 30})
                  if r["tag_name"] == version and r["draft"]]
        record = drafts[0] if drafts else gh.request("POST", "/releases", ok=(201,), json={
            "tag_name": version, "target_commitish": info["commit"], "name": f"Base pública · {version}",
            "body": f"Pacote conferido de {GROUPS[info['group']][0]}.\n\nSHA-256: {info['sha256']}",
            "draft": True, "prerelease": True, "make_latest": "false",
        }).json()
    else:
        record = found.json()
    release_id = int(record["id"])
    assets = record["assets"]
    if not assets and record["draft"]:
        with archive.open("rb") as stream:
            assets = [gh.request("POST", f"/releases/{release_id}/assets", upload=True, ok=(201,),
                                 params={"name": FILE}, data=stream).json()]
    if (len(assets) != 1 or assets[0]["name"] != FILE or assets[0]["size"] != info["size"]
            or assets[0].get("digest") != "sha256:" + info["sha256"]):
        raise PublicError("A release ficou incompleta ou divergiu da prévia. A referência foi preservada.")
    if record["draft"]:
        gh.request("PATCH", f"/releases/{release_id}",
                   json={"draft": False, "prerelease": True, "make_latest": "false"})
    # A distribuição do anexo público pode demorar após a publicação do rascunho.
    for wait in (0, 3, 9):
        if wait:
            time.sleep(wait)
        try:
            download_package(info, verification)
            return
        except requests.RequestException:
            verification.unlink(missing_ok=True)
    raise PublicError("O pacote ainda não pôde ser relido. Confira o histórico antes de repetir a publicação.")


def publish(gh, *, approval, group, commit, folder, now=None):
    now = now or datetime.now(timezone.utc)
    if not re.fullmatch(r"[1-9]\d{0,19}-[1-9]\d{0,5}-[0-9a-f]{64}", approval):
        raise PublicError("Copie a confirmação de uma consulta concluída.")
    run = gh.run(int(approval.split("-")[0]))
    draft = gh.artifact(run, "previa")
    if approval != confirmation(run, draft) or draft["group"] != group:
        raise PublicError("A confirmação não corresponde à prévia selecionada.")
    parent, active = head(gh)
    if (active and active["version"] == draft["version"] and active["sha256"] == draft["sha256"]
            and active["sequence"] == draft["sequence"]):
        return dict(draft, status="published")
    if parent != draft["parent"] or draft["sequence"] != (active["sequence"] if active else 0) + 1:
        raise PublicError("Outra publicação foi concluída. Consulte o BCB novamente para comparar com a versão em uso.")
    if commit != draft["commit"] or not timedelta(0) <= now - datetime.fromisoformat(draft["created"]) <= timedelta(hours=24):
        raise PublicError("O código mudou ou a prévia tem mais de 24 horas. Faça uma nova consulta.")
    if not active:
        from tools.prepare_public_base import inventory
        inventory(gh)
    archive = folder / FILE
    gh.artifact(run, "pacote", target=archive)
    if archive.stat().st_size != draft["size"] or digest(archive) != draft["sha256"]:
        raise PublicError("O arquivo não corresponde à prévia conferida.")
    release(gh, draft, archive, folder / "verificado.zip")
    if head(gh)[0] != parent or gh.get("/git/ref/heads/main")["object"]["sha"] != commit:
        raise PublicError("A referência ou o código mudaram durante o envio. A publicação não foi ativada.")
    pointer = {k: draft[k] for k in ("schema", "version", "sequence", "previous", "size", "sha256", "commit", "group", "created")}
    pointer["published"] = datetime.now(timezone.utc).isoformat()
    activate(gh, pointer, parent)
    return dict(draft, status="published")


def restore(gh, *, approval, group, commit, folder, now=None):
    """A ação manual só admite o pai imediato da ativação corrente."""
    parent, active = head(gh)
    if not active or group != active["group"] or not approval or approval != restore_code(active):
        raise PublicError("Confira o grupo e a confirmação da versão em uso. A restauração não foi realizada.")
    parents = gh.get(f"/git/commits/{parent}")["parents"]
    if len(parents) != 1:
        raise PublicError("Não há uma única versão anterior identificada.")
    previous = at_commit(gh, parents[0]["sha"])
    if previous["version"] != active["previous"] or previous["sequence"] + 1 != active["sequence"]:
        raise PublicError("O histórico das versões diverge da confirmação.")
    from utils.ifdata_cache import CacheManager
    from utils.ifdata_cache.public_data import unpack, validate_read
    path = folder / FILE
    download_package(previous, path)
    unpack(path, previous, folder / "leitura")
    validate_read(CacheManager(folder / "leitura"))
    if head(gh)[0] != parent or gh.get("/git/ref/heads/main")["object"]["sha"] != commit:
        raise PublicError("A versão ativa ou o código mudaram. Confira o histórico.")
    restored = dict(previous, sequence=active["sequence"] + 1, previous=active["version"], group=group,
                    restored=True, published=(now or datetime.now(timezone.utc)).isoformat())
    activate(gh, restored, parent)
    return dict(restored, status="restored")


def summary(data, run, attempt):
    state = data["status"]
    text = {"ready": "Prévia pronta", "published": "Versão publicada no GitHub",
            "restored": "Versão anterior restaurada no GitHub",
            "review": "Revisão necessária", "unchanged": "Sem alterações", "blocked": "Atualização interrompida"}[state]
    lines = ["## " + text, "", GROUPS[data["group"]][0], ""]
    if data.get("excluded"):
        lines += ["Competências incompletas fora da prévia " + ", ".join(sorted(data["excluded"])), ""]
    if data.get("message"):
        lines += [data["message"], ""]
    for check in data.get("checks", []):
        lines += [f"- {check['month']} · {check['checks']} conferências · {check.get('warnings', 0)} avisos · {check['blocked']} pendências"]
    if data.get("changes"):
        lines += ["", "| Base | Em uso | Prévia | Registros antes | Registros depois |",
                  "|---|---|---|---:|---:|"]
        for row in data["changes"]:
            lines.append("| {source} | {before} | {after} | {rows_before} | {rows_after} |".format(**row))
        for row in data["changes"]:
            if "added" in row:
                lines.append("\n- {source} · {added} inclusões, {modified} alterações, {removed} exclusões".format(**row))
            for year, delta in row.get("years", {}).items():
                lines.append(f"  - SCR por UF {year} · {delta['added']} inclusões, "
                             f"{delta['modified']} alterações, {delta['removed']} exclusões")
            if row.get("revisions"):
                lines.append("  - Confira as retificações em " + ", ".join(row["revisions"]))
    if state == "ready":
        if data.get("review_file"):
            message = "Confira o Excel de revisões nos artefatos desta execução."
            if data["review_file"]["partial"]:
                message += " Há tabelas com amostra de até 10 mil registros."
            lines += ["", message]
        lines += ["", "Confira as alterações. Para publicar esta cópia, execute a mesma automação na main, "
                  "selecione a mesma base e escolha **publicar**. Cole a confirmação abaixo no campo indicado.",
                  "", "    " + f"{run}-{attempt}-{data['sha256']}"]
    if state in {"published", "restored"}:
        lines += ["", f"Versão {data['version']}. Confirme a leitura em Atualizar base no Toma Conta."]
        if restore_code(data):
            lines += ["", "Somente para desfazer esta troca, selecione **restaurar** no GitHub, base "
                      f"**{data['group']}**. A restauração abrange o pacote inteiro. Confirmação", "",
                      "    " + restore_code(data)]
    return "\n".join(lines) + "\n"


def main():
    env = os.environ
    if (env["GITHUB_REPOSITORY"] != REPO or env["GITHUB_REF"] != "refs/heads/main"
            or env["GITHUB_EVENT_NAME"] != "workflow_dispatch"):
        raise SystemExit("A atualização só é permitida na main do repositório original.")
    mode, group = env["TC_MODE"], env["TC_GROUP"]
    if group not in GROUPS or mode not in ("consultar", "publicar", "restaurar"):
        raise SystemExit("Pedido inválido.")
    run, attempt, commit = int(env["GITHUB_RUN_ID"]), int(env["GITHUB_RUN_ATTEMPT"]), env["GITHUB_SHA"]
    client = GitHub(os.environ.pop("TC_TOKEN"))
    out = Path(env["RUNNER_TEMP"]) / "tc-publicacao"
    out.mkdir(exist_ok=False)
    try:
        with tempfile.TemporaryDirectory(dir=out) as tmp:
            folder = Path(tmp)
            if mode == "consultar":
                from tools.prepare_public_base import prepare
                parent, active = head(client)
                report = prepare(client, folder, group=group, parent=parent, active=active,
                                 version=f"tc-base-{run}-{attempt}", commit=commit)
                if report["status"] == "ready":
                    (folder / FILE).rename(out / FILE)
                    if report.get("review_file"):
                        (folder / "revisoes.xlsx").rename(out / "revisoes.xlsx")
            else:
                operation = publish if mode == "publicar" else restore
                report = operation(client, approval=env["TC_APPROVAL"], group=group, commit=commit, folder=folder)
    except PublicError as exc:
        report = {"status": "blocked", "message": str(exc), "group": group}
    except Exception as exc:
        # Nunca enviar ao log tokens, URLs de objetos assinadas ou dados recebidos de terceiros.
        print("Falha de processamento", type(exc).__name__)
        report = {"status": "blocked", "message": "O processamento não terminou. Confira o histórico antes de repetir.", "group": group}
    (out / "previa.json").write_text(json.dumps(report, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    Path(env["GITHUB_STEP_SUMMARY"]).write_text(summary(report, run, attempt), encoding="utf-8")
    with Path(env["GITHUB_OUTPUT"]).open("a") as f:
        print("status=" + report["status"], file=f)
        print("revisoes=" + str((out / "revisoes.xlsx").is_file()).lower(), file=f)


if __name__ == "__main__":
    main()
