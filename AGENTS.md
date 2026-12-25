# Comandos para agentes

- **Testes:** `python -m pytest -q -n 4 tests` (111 s em 4 núcleos; em série, 271 s). O `-n` vem do `pytest-xdist`,
  que não está no `requirements.txt`: instale com `pip install pytest-xdist`. Durante a edição, rode só os arquivos de
  teste afetados. Uma suíte completa por vez na máquina: ela já ocupa os quatro núcleos.
- **CI:** `gh pr checks <n> --watch --interval 10` em segundo plano. Não use `sleep` com tempo chutado.
- **App local:** suba o Streamlit em segundo plano e espere com
  `curl -sf --retry 60 --retry-delay 1 --retry-connrefused -o /dev/null http://localhost:<porta>/_stcore/health`.
- **Navegador:** espere por um texto da tela (`until_text`), não por segundos fixos.
- **Arquitetura e convenções:** `docs/arquitetura.md`.
