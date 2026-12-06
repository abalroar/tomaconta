"""Análise de grandes bancos: números trimestrais lidos dos sites de RI (Itaú, Bradesco, Santander, BB, Caixa, Nubank, BTG).

Módulo isolado do resto do TomaConta: não importa `utils/` nem `tabs/`, e só `tabs/grandes_bancos.py` o importa.
Assim o tombamento pode levar a parte de dados públicos do BC sem este módulo, e trazê-lo depois sem mexer no resto.
Ver docs/grandes_bancos.md.
"""
