# grandes_bancos

Motor da tela Grandes Bancos: lê os sites de RI de Itaú, Bradesco, Santander, BB, Caixa, Nubank e BTG,
confere e publica `data/bundled/grandes_bancos/base.csv`. Não importa nada do resto do TomaConta; só
`tabs/grandes_bancos.py` o importa.

```bash
pip install -r grandes_bancos/requirements.txt
python -m grandes_bancos.gdes agenda             # quais bancos seriam consultados hoje e por quê
python -m grandes_bancos.gdes atualizar --todos  # baixa o que for novo, extrai, confere e publica
python -m grandes_bancos.gdes extrair            # relê os arquivos já baixados
python -m grandes_bancos.gdes acervo             # baixa o acervo do painel de crédito (3T22–3T25) e refaz a base
python -m grandes_bancos.gdes.painel --fim 2T25 --original   # painel de crédito no terminal
python -m pytest tests/grandes_bancos
```

Funcionamento, atualização automática, variáveis e tombamento: [docs/grandes_bancos.md](../docs/grandes_bancos.md).
