"""Agenda do robô: decide, sem rede e sem dependências, se vale consultar os sites de RI hoje e quais bancos.

Regra (por banco):
  • o próximo trimestre fica "devido" 20 dias depois de fechar (3T: 20/out) e continua devido até sair;
    a partir de 100 dias sem sair, o banco aparece como atrasado (e continua sendo consultado);
  • fora da janela, uma varredura semanal (segunda-feira) pega arquivo republicado ou corrigido.
Com isso o robô consulta duas vezes por dia só na temporada de resultados (fim de jan a mar, fim de abr a mai,
fim de jul a ago, fim de out a nov) e uma vez por semana no resto do ano.

Só usa a biblioteca padrão: roda antes de instalar dependências (no GitHub Actions, num Lambda ou no ECS).

    python -m grandes_bancos.gdes.agenda            # explica o plano de hoje
    python -m grandes_bancos.gdes.agenda --saida    # rodar=true|false e bancos=... (para $GITHUB_OUTPUT)
"""
from __future__ import annotations

import csv
import datetime as dt
import sys
from pathlib import Path

from .periodo import deslocar, eh_trimestre, ordem

from .caminhos import CFG, OUT
INICIO_JANELA, ATRASO = 20, 100           # dias depois do fim do trimestre
VARREDURA = 0                             # segunda-feira


def fim_trimestre(tri: str) -> dt.date:
    ano, q = ordem(tri)
    return dt.date(ano, 3 * q, 31 if q in (1, 4) else 30)


def bancos() -> list[str]:
    return sorted(p.stem for p in (CFG / "bancos").glob("*.yaml"))


def ultimos(base_csv: Path | None = None) -> dict[str, str]:
    """Último trimestre (safra) que cada banco tem na base."""
    arq = base_csv or OUT / "base.csv"
    out: dict[str, str] = {}
    if arq.exists():
        with arq.open() as f:
            for r in csv.DictReader(f):
                s = r["safra"]
                if eh_trimestre(s) and (r["banco"] not in out or ordem(s) > ordem(out[r["banco"]])):
                    out[r["banco"]] = s
    return out


def plano(hoje: dt.date | None = None, base_csv: Path | None = None) -> dict[str, str]:
    """{banco: motivo} dos bancos a consultar hoje. Vazio = não precisa rodar."""
    hoje = hoje or dt.date.today()
    ult = ultimos(base_csv)
    out = {}
    for b in bancos():
        if b not in ult:
            out[b] = "sem dados na base"
            continue
        prox = deslocar(ult[b], 1)
        dias = (hoje - fim_trimestre(prox)).days
        if dias >= ATRASO:
            out[b] = f"{prox} atrasado ({dias} dias após o fim do trimestre)"
        elif dias >= INICIO_JANELA:
            out[b] = f"{prox} devido ({dias} dias após o fim do trimestre)"
        elif hoje.weekday() == VARREDURA:
            out[b] = "varredura semanal (arquivo republicado)"
    return out


def main() -> None:
    p = plano()
    if "--saida" in sys.argv:
        print(f"rodar={'true' if p else 'false'}")
        print(f"bancos={','.join(p)}")
        return
    if not p:
        print("Nada devido hoje: nenhum banco na janela de resultados e não é dia de varredura.")
    for b, motivo in p.items():
        print(f"{b:10} {motivo}")


if __name__ == "__main__":
    main()
