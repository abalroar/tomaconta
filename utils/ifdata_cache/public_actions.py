"""Cliente restrito à automação de bases do repositório público."""
from __future__ import annotations

import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from zipfile import ZipFile

import requests

from .public_data import GROUPS, REPO, WORKFLOW, check_version

API = f"https://api.github.com/repos/{REPO}"
LINK = f"https://github.com/{REPO}/actions/workflows/{WORKFLOW}"
PATH = ".github/workflows/" + WORKFLOW
WORKFLOW_SUSEP = "atualizar_susep.yml"
LINK_SUSEP = f"https://github.com/{REPO}/actions/workflows/{WORKFLOW_SUSEP}"


class PublicError(Exception):
    """Mensagem segura para a tela. Não inclui cabecalhos nem conteúdo HTTP."""


class GitHub:
    def __init__(self, token):
        if not token:
            raise PublicError("O acesso à automação ainda precisa ser configurado.")
        self._token = token

    def request(self, method, path, *, ok=(200,), upload=False, **kwargs):
        base = f"https://uploads.github.com/repos/{REPO}" if upload else API
        headers = {"Authorization": "Bearer " + self._token, "X-GitHub-Api-Version": "2026-03-10",
                   "Accept": "application/vnd.github+json"}
        if upload:
            headers["Content-Type"] = "application/zip"
        try:
            response = requests.request(method, base + path, headers=headers, allow_redirects=False,
                                        timeout=(8, 300 if upload else 22), **kwargs)
        except requests.RequestException:
            raise PublicError("A conexão com o GitHub foi interrompida. Confira o histórico antes de repetir.") from None
        if response.status_code not in ok:
            if response.status_code in {401, 403, 404}:
                raise PublicError("Confira a automação na main e a permissão de acesso ao GitHub Actions.")
            if response.status_code in {409, 422}:
                raise PublicError("O GitHub recusou a mudança. Consulte outra vez para ver a versão em uso.")
            raise PublicError("O GitHub não confirmou a operação. Confira o histórico antes de repetir.")
        return response

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs).json()

    def dispatch(self, group, approval=""):
        if group not in GROUPS or (approval and not re.fullmatch(r"[1-9]\d{0,19}-[1-9]\d{0,5}-[0-9a-f]{64}", approval)):
            raise PublicError("Pedido de atualização inválido.")
        payload = {"ref": "main", "inputs": {"base": group, "operacao": "publicar" if approval else "consultar",
                                            "confirmacao": approval}}
        result = self.request("POST", f"/actions/workflows/{WORKFLOW}/dispatches", json=payload, ok=(200, 204))
        if result.status_code == 204:
            raise PublicError("Pedido recebido. Abra o histórico para acompanhar a execução.")
        return int(result.json()["workflow_run_id"])

    def history(self):
        response = self.get(f"/actions/workflows/{WORKFLOW}/runs",
                            params={"branch": "main", "event": "workflow_dispatch", "per_page": 20})
        return [row for row in response["workflow_runs"] if valid_run(row)]

    def run(self, number):
        data = self.get(f"/actions/runs/{int(number)}")
        if not valid_run(data) or int(number) != data["id"]:
            raise PublicError("O pedido não pertence à atualização de bases na main.")
        return data

    def susep_start(self, accept=False):
        """Aciona o robô de seguros na main. Devolve o número da execução, ou None se o GitHub não informar."""
        payload = {"ref": "main", "inputs": {"motivo": "tela Atualizar Base", "aceitar_revisao": "true" if accept else "false"}}
        result = self.request("POST", f"/actions/workflows/{WORKFLOW_SUSEP}/dispatches", json=payload, ok=(200, 204))
        return int(result.json()["workflow_run_id"]) if result.status_code == 200 else None

    def susep_run(self, number=None):
        """Execução pedida ou, sem número, a última do robô de seguros na main (agendada ou manual)."""
        if number:
            rows = [self.get(f"/actions/runs/{int(number)}")]
        else:
            rows = self.get(f"/actions/workflows/{WORKFLOW_SUSEP}/runs", params={"branch": "main", "per_page": 5})["workflow_runs"]
        path = ".github/workflows/" + WORKFLOW_SUSEP
        return next((row for row in rows if valid_run(row, path, ("workflow_dispatch", "schedule"))), None)

    def motivo(self, run):
        """Mensagem de erro que o robô registrou; vazio se o GitHub não a entregar."""
        try:
            jobs = self.get(f"/actions/runs/{int(run['id'])}/jobs")["jobs"]
            notes = [note for item in jobs for note in self.get(f"/check-runs/{int(item['id'])}/annotations")]
        except (PublicError, KeyError, ValueError):
            return ""
        texts = [n["message"] for n in notes if n.get("annotation_level") == "failure" and "exit code" not in n.get("message", "")]
        return texts[0][:600] if texts else ""

    def artifact(self, run, name, *, target: Path | None = None):
        """Só lê artefatos de execução autorizada. Não envia o token à URL assinada."""
        if not valid_run(run) or (run["conclusion"] != "success" and not (
                name == "previa" and target is None and run["conclusion"] == "failure")):
            raise PublicError("A execução ainda não terminou com sucesso.")
        run_id = int(run["id"])
        listing = self.get(f"/actions/runs/{run_id}/artifacts")
        matches = [a for a in listing["artifacts"] if a["name"] == f"{name}-{run['run_attempt']}" and not a["expired"]]
        limit = 1_510_000_000 if target else 31_000_000 if name == "revisoes" else 1_000_000
        if len(matches) != 1 or not 0 < matches[0]["size_in_bytes"] <= limit:
            raise PublicError("A prévia expirou ou ficou incompleta. Faça uma nova consulta.")
        item = matches[0]
        reply = self.request("GET", f"/actions/artifacts/{int(item['id'])}/zip", ok=(302,))
        url = reply.headers["Location"]
        if not url.startswith("https://"):
            raise PublicError("O GitHub não enviou um endereço HTTPS.")
        path = target.with_suffix(".artifact") if target else None
        stream = path.open("xb") if path else BytesIO()
        sha = hashlib.sha256()
        with stream:
            with requests.get(url, stream=True, timeout=(8, 90)) as response:
                response.raise_for_status()
                for chunk in response.iter_content(1024 * 1024):
                    if stream.tell() + len(chunk) > limit:
                        raise PublicError("O pacote excede o tamanho permitido.")
                    sha.update(chunk)
                    stream.write(chunk)
            if "sha256:" + sha.hexdigest() != item.get("digest"):
                raise PublicError("O resumo SHA-256 do arquivo difere do registro da execução.")
            if not target:
                data = BytesIO(stream.getvalue())
        with ZipFile(path or data) as package:
            expected = "base.zip" if target else "revisoes.xlsx" if name == "revisoes" else "previa.json"
            if package.namelist() != [expected] or package.getinfo(expected).file_size > limit:
                raise PublicError("O arquivo recebido está incompleto ou em formato inesperado.")
            if target:
                import shutil
                with package.open(expected) as source, target.open("xb") as out:
                    shutil.copyfileobj(source, out, 1024 * 1024)
                return
            if name == "revisoes":
                return package.read(expected)
            return json.loads(package.read(expected))


def valid_run(run: dict, path: str = PATH, events: tuple = ("workflow_dispatch",)) -> bool:
    return (run.get("event") in events and run.get("head_branch") == "main"
            and run.get("path") == path and (run.get("head_repository") or {}).get("full_name") == REPO
            and (run.get("repository") or {}).get("full_name") == REPO)


def confirmation(run, report):
    if report.get("status") != "ready" or report.get("group") not in GROUPS:
        raise PublicError("A consulta não liberou a publicação.")
    check_version(report)
    if (report["version"] != f"tc-base-{run['id']}-{run['run_attempt']}"
            or report["commit"] != run["head_sha"] or not valid_run(run) or run["conclusion"] != "success"):
        raise PublicError("A prévia não corresponde à execução concluída.")
    return f"{run['id']}-{run['run_attempt']}-{report['sha256']}"
