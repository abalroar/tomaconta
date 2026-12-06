"""Onde o motor lê e grava. Único lugar com caminhos; o resto do pacote importa daqui.

Dentro do TomaConta:
  CFG  grandes_bancos/config            configuração por banco (versionada)
  OUT  data/bundled/grandes_bancos      base pronta que a tela lê (versionada, ~1 MB)
  RAW  data/cache/grandes_bancos/raw    PDFs e planilhas baixados dos RIs (fora do git, ~200 MB/ano)

Variáveis de ambiente para rodar em outro lugar (AWS, servidor do banco):
  GDES_OUT, GDES_RAW   apontam cada pasta separadamente
  GDES_DADOS           compatibilidade com o repositório antigo: usa <GDES_DADOS>/out e <GDES_DADOS>/raw
"""
from __future__ import annotations

import os
from pathlib import Path

MODULO = Path(__file__).resolve().parents[1]          # grandes_bancos/
RAIZ = MODULO.parent                                   # raiz do repositório TomaConta
CFG = MODULO / "config"
TESTES = RAIZ / "tests" / "grandes_bancos"

_legado = os.environ.get("GDES_DADOS")
OUT = Path(os.environ.get("GDES_OUT") or (Path(_legado) / "out" if _legado else RAIZ / "data" / "bundled" / "grandes_bancos"))
RAW = Path(os.environ.get("GDES_RAW") or (Path(_legado) / "raw" if _legado else RAIZ / "data" / "cache" / "grandes_bancos" / "raw"))
