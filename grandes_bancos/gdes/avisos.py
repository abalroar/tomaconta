"""Entrega os avisos de data/bundled/grandes_bancos/avisos.json. O robô só escreve o arquivo; quem roda escolhe o canal.

    python -m grandes_bancos.gdes.avisos github                 # uma issue por banco e trimestre: abre, atualiza e fecha sozinha (gh CLI + GH_TOKEN)
    python -m grandes_bancos.gdes.avisos sns --topico <arn>     # AWS: publica o resumo num tópico SNS (e-mail, Teams via assinatura); precisa de boto3
    python -m grandes_bancos.gdes.avisos texto                  # só imprime

Sem pendência não manda nada (e no GitHub fecha as issues que estavam abertas).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
import sys

from .caminhos import OUT
ROTULO = "gdes-aviso"


def carregar() -> list[dict]:
    arq = OUT / "avisos.json"
    return json.loads(arq.read_text()) if arq.exists() else []


def _gh(*args: str) -> str:
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def github() -> None:
    avisos = carregar()
    _gh("label", "create", ROTULO, "--color", "5B616E", "--description", "Pendência do robô de atualização", "--force")
    abertas = {}
    for i in json.loads(_gh("issue", "list", "--label", ROTULO, "--state", "open", "--json", "number,body", "--limit", "200")):
        m = re.match(r"<!-- gdes:(\S+) -->", i["body"] or "")
        if m:
            abertas[m[1]] = i["number"]
    for a in avisos:
        corpo = f"<!-- gdes:{a['chave']} -->\n{a['corpo']}"
        if a["chave"] in abertas:
            _gh("issue", "edit", str(abertas[a["chave"]]), "--title", a["titulo"], "--body", corpo)
            print(f"atualizada #{abertas[a['chave']]}: {a['titulo']}")
        else:
            print("aberta:", _gh("issue", "create", "--title", a["titulo"], "--body", corpo, "--label", ROTULO).strip())
    for chave, n in abertas.items():
        if chave not in {a["chave"] for a in avisos}:
            _gh("issue", "close", str(n), "--comment", f"Resolvido na rodada de {dt.date.today():%d/%m/%Y}: tudo confere.")
            print(f"fechada #{n} ({chave})")


def sns(topico: str) -> None:
    avisos = carregar()
    if not avisos:
        return
    import boto3   # só na imagem da AWS (requirements-aws.txt)

    texto = "\n\n".join(f"{a['titulo']}\n{a['corpo']}" for a in avisos)
    assunto = avisos[0]["titulo"] if len(avisos) == 1 else f"Grandes bancos: {len(avisos)} bancos com pontos a conferir"
    boto3.client("sns").publish(TopicArn=topico, Subject=assunto[:100], Message=texto)


def main() -> None:
    canal = sys.argv[1] if len(sys.argv) > 1 else "texto"
    if canal == "github":
        github()
    elif canal == "sns":
        sns(sys.argv[sys.argv.index("--topico") + 1] if "--topico" in sys.argv else os.environ["GDES_SNS_TOPICO"])
    else:
        print((OUT / "avisos.md").read_text() if (OUT / "avisos.md").exists() else "Sem avisos.")


if __name__ == "__main__":
    main()
