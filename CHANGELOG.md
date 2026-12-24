# Mudanças

## 0.4.1 (versão corretiva)

Corrige os problemas apontados numa auditoria do código da 0.4.0. A API continua a mesma; só o preset padrão mudou.
Cada correção tem um teste em `tests/test_regressao_041.py`.

### Segurança
- **O preset padrão agora é `"seguro"`**: mantém o sandbox e o isolamento de sites do Chrome.
  O `"leve"` (menos RAM, sem isolamento de sites e, no Linux, sem o sandbox) só é usado quando você pede: `Navegador(preset="leve")`.
- **Limite de processos de renderização configurável**: `Navegador(limite_renderizadores=N)`. No "seguro" o padrão é o do Chrome
  (normalmente um processo por aba); no "leve" é 1. O `--renderer-process-limit=1` não vem mais em todos os presets.
- Rodando como root no Linux, o Chrome só abre sem o sandbox; agora o Vigia avisa (`RuntimeWarning`) em vez de tirar em silêncio.
- O arquivo de `save_storage_state()` é criado com permissão só do dono (0600) no Linux e no Mac.

### Abas e contextos
- `close_tab()` agora apaga o contexto anônimo (`Target.disposeBrowserContext`) e remove todos os ouvintes de eventos da aba.
  Antes, cada aba anônima fechada deixava o contexto e os ouvintes para trás (a fixture `aba` do pytest acumulava um por teste).
- Fechar a última aba abre uma em branco, para o navegador continuar usável.

### Navegação
- `get(url, timeout=...)` lança `TimeoutError` quando passa do prazo (antes seguia em frente em silêncio).
- A espera agora segue o `loaderId` da própria navegação (eventos de ciclo de vida do Chrome), então um "load" de uma página
  anterior não encerra a espera antes da hora.
- `wait_load()` também lança `TimeoutError` e acompanha a navegação certa.
- Novo `expect_navigation()`: `with nav.expect_navigation(): botao.click()` espera a navegação que o clique provocar, sem depender de tempo.

### Elementos
- Um elemento removido da página agora lança `StaleElementReferenceException` em qualquer uso (antes o texto continuava acessível).

### Downloads e sessão
- `wait_download()` não perde mais um download que terminou antes da chamada; cada download é entregue uma vez só.
- Downloads em abas anônimas vão para a mesma pasta.
- `save_storage_state()` e `load_storage_state()` usam os cookies do contexto da aba atual (o normal ou o anônimo).
  Eles não guardam sessionStorage nem IndexedDB; isso agora está documentado.

### Conexão com o Chrome (CDP)
- Se o envio de um comando falha, ele lança `CDPError` na hora e não deixa nada pendurado.
- Uma mensagem inválida do Chrome é ignorada (com aviso no log) em vez de derrubar a leitura.
- Handlers lentos de `route()`, autenticação e `expose_function()` rodam num grupo de threads: um handler lento não atrasa
  mais os outros eventos nem as outras requisições.
- Os avisos internos usam o módulo `logging` (logger `vigia`) em vez de `print`.

### Projeto
- Python 3.10 ou mais novo (o GitHub Actions não tem mais o 3.9 no Ubuntu); testes em 3.10 e 3.13, no Linux e no Windows.
- `vigia-instalar --driver` baixa o chromedriver da mesma versão (só para comparar com o Selenium).
- Pasta `benchmarks/` com o benchmark completo: `python benchmarks/run.py --runs 10`. Mede o Vigia contra Selenium, Playwright,
  Puppeteer, SeleniumBase, chromedp, DrissionPage e Helium; os resultados ficam em `benchmarks/resultados/`.
- Tabelas do README e do site refeitas com essa medição (mediana de 10 rodadas, preset padrão "seguro").
- O CI libera o sandbox do Chrome no Ubuntu (AppArmor) antes dos testes.

## 0.4.0
- Primeira versão publicada como `vigia-browser`.
