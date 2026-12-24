# Vigia: referência completa (0.4.1)

Controla o Chrome direto pelo DevTools Protocol (CDP), sem chromedriver, com uma API parecida com a do Selenium
e recursos que vieram do Puppeteer e do Playwright.
Usa o chrome-headless-shell e as flags que mais economizaram nas medições (combo H + `--optimize-for-size` do V8).
Única dependência: `websocket-client`. Feito para Linux e Windows (Mac deve funcionar, mas não é o foco).
Testado de verdade só no Linux (Chrome 159): veja "Linux e Windows" abaixo.

## Instalar

```
pip install vigia-browser          # ou vigia-browser[pytest] para o plugin do pytest
python -m vigia.instalar         # baixa o chrome-headless-shell para ~/.vigia (só en-US e pt-BR)
python -m vigia.instalar --completo   # opcional: Chrome com janela, usado pelo recorder
```

No Windows os comandos são os mesmos (`py -m vigia.instalar`). Também dá para apontar um Chrome que você já tem:
`Navegador(binario="...")` ou a variável `VIGIA_CHROME`. Sem nada disso, ele procura o headless-shell instalado,
depois Chrome, Chromium e Edge (no Windows, nas pastas padrão do Program Files).

## Usar

```python
from vigia import Navegador, By, Keys

with Navegador() as nav:
    nav.get("https://example.com")
    print(nav.title, nav.find_element(By.CSS_SELECTOR, "h1").text)
    nav.find_element(By.NAME, "q", timeout=5).send_keys("texto", Keys.ENTER)  # timeout espera aparecer
    nav.save_screenshot("tela.png")
```

### Versão assíncrona (asyncio)

```python
import asyncio
from vigia import By
from vigia.aio import iniciar

async def main():
    async with await iniciar() as nav:
        await nav.get("https://example.com")
        print(await nav.title, await (await nav.find_element(By.TAG_NAME, "h1")).text)
        abas = [await nav.new_incognito_tab() for _ in range(3)]
        await asyncio.gather(*(aba.get(url) for aba, url in zip(abas, urls)))  # carregam juntas

asyncio.run(main())
```

Métodos viram `await nav.metodo(...)` e propriedades viram `await el.text`. Por baixo, cada chamada roda numa thread
do asyncio sobre a mesma conexão (não é um núcleo assíncrono reescrito), o que já basta para várias abas ao mesmo tempo.

### Gravar e reproduzir o tráfego (HAR)

```python
nav.start_har()                       # grava requisições e respostas (com o conteúdo)
nav.get("https://site.com")
nav.stop_har("site.har")              # abre no DevTools do Chrome, Charles, etc.

nav.route_from_har("site.har")        # depois: responde tudo pelo arquivo, sem rede
nav.route_from_har("site.har", nao_encontrado="continue")   # o que não estiver gravado vai à rede
```

### Recorder (gera o script)

```
python -m vigia.gravar https://site.com --saida meu_script.py
```

Abre uma janela do Chrome; você usa o site e ele escreve o script com `find_element`, `fill`, `click`, `select_option`,
`send_keys(Keys.ENTER)` e `wait_load()`. Para terminar, feche a janela ou aperte Ctrl+C. Ele escolhe seletores por id,
`data-testid`, `name`, `aria-label` ou texto do botão/link, e só então um caminho CSS. Revise o script antes de usar.

### pytest

```python
def test_login(aba):                   # aba nova, com cookies próprios, para cada teste
    aba.get("https://site.com/login")
    aba.find_element(By.NAME, "user").fill("ana")
    assert "Entrar" in aba.page_source
```

`pytest --vigia-chrome CAMINHO` (preset "seguro"; `--vigia-preset leve` para gastar menos RAM). Quando um teste falha, o screenshot e o HTML da página vão
para `vigia-falhas/` (mude com `--vigia-capturas`). A fixture `navegador` dá o navegador inteiro (um por sessão).

### Do Selenium

| Selenium | vigia |
|---|---|
| `webdriver.Chrome(options=...)` | `Navegador()` (preset "seguro") ou `Navegador(preset="leve")` |
| `get`, `title`, `current_url`, `page_source`, `back`, `forward`, `refresh` | iguais |
| `find_element(By..., ...)`, `find_elements` | iguais, mais `timeout=` para esperar |
| `implicitly_wait(s)` | igual (vale para achar e clicar) |
| `WebDriverWait(...).until(visibility_of...)` | `nav.wait_visible(By.ID, "x", timeout=10)` |
| `click`, `send_keys`, `clear`, `text`, `get_attribute`, `is_displayed`, `submit` | iguais, mais `el.fill(texto)` (limpa e digita) |
| `StaleElementReferenceException` | igual (o elemento sumiu porque a página mudou) |
| `ActionChains`: `double_click`, `context_click`, `move_to_element`, `drag_and_drop` | `el.double_click()`, `el.context_click()`, `el.hover()`, `el.drag_to(alvo)` |
| `Select(el).select_by_visible_text(...)` | `el.select_option(text=...)` (ou `value=`, `index=`) |
| `send_keys(caminho)` em `<input type=file>` | igual, ou `el.upload(arq1, arq2)` |
| `el.shadow_root.find_element(...)` | igual |
| `el.rect`, `location`, `size`, `value_of_css_property` | iguais |
| `execute_script`, `execute_async_script` | iguais (aceitam elementos como argumento) |
| `get_screenshot_as_png`, `save_screenshot`, `el.screenshot_as_png`, `print_page` | iguais (`print_page` devolve bytes do PDF) |
| `add_cookie`, `get_cookie(s)`, `delete_cookie`, `delete_all_cookies` | iguais |
| `switch_to.frame(el)` | `f = nav.frame(el)` e use `f.find_element(...)` |
| `switch_to.alert.accept()` | `nav.wait_alert()`, `nav.accept_alert()`, `nav.dismiss_alert()` |
| `switch_to.new_window("tab")` | `nav.new_tab(url)`, `nav.switch_to_tab(aba)`, `nav.close_tab()` |
| `execute_cdp_cmd` | `nav.cdp(metodo, params)` |

### Do Puppeteer e do Playwright

| Recurso | vigia |
|---|---|
| Teclado e mouse em baixo nível | `nav.keyboard.press("Control+A")`, `down/up/type`; `nav.mouse.move/down/up/click/wheel` |
| Interceptar requisições | `nav.route("*/api/*", lambda r: r.fulfill(body=..., content_type=...))`, `r.abort()`, `r.continue_(headers=...)`; `nav.unroute()` |
| Ouvir rede | `nav.on_request(fn)`, `nav.on_response(fn)`, `nav.response_body(request_id)` |
| Headers extras, login HTTP, proxy com senha | `nav.set_extra_headers({...})`, `nav.authenticate(u, s)`, `Navegador(proxy="http://u:s@host:porta")` |
| Offline e internet lenta | `nav.set_offline(True)`, `nav.throttle(download_kbps, upload_kbps, latencia_ms)` |
| Esperas | `wait_for_function(js)`, `wait_for_url(padrao)`, `wait_for_network_idle()`, `wait_load()`, e `with nav.expect_navigation(): el.click()` para esperar a navegação que um clique provocar. `get()`, `wait_load()` e `expect_navigation()` lançam `TimeoutError` quando passam do prazo. |
| Console e erros da página | `nav.capture_console()`, depois `nav.console_logs` e `nav.page_errors` |
| Emulação | `set_viewport`, `emulate_device("iPhone 13")`, `set_geolocation`, `set_timezone`, `set_locale`, `emulate_media(color_scheme="dark")`, `set_user_agent` |
| Scripts antes da página e funções Python na página | `nav.add_init_script(js)`, `nav.expose_function("nome", fn)` |
| Downloads | `Navegador(pasta_download=...)` e `nav.wait_download()` |
| Sessão logada | `nav.save_storage_state("sessao.json")`, `nav.load_storage_state(...)`, `Navegador(perfil="pasta")` |
| Contexto anônimo isolado | `nav.new_incognito_tab(url)` |
| Conectar num Chrome já aberto | `Navegador.conectar("http://127.0.0.1:9222")` |
| Diagnóstico | `nav.metrics()`, `nav.accessibility_tree()`, `nav.start_screencast(pasta)`/`stop_screencast()`, `nav.start_tracing()`/`stop_tracing(arq)` |

Opções do `Navegador`: `preset` ("seguro", o padrão, ou "leve"), `limite_renderizadores` (processos de renderização; padrão do Chrome no "seguro", 1 no "leve"), `js_heap_mb` (256), `js_compacto` (True liga `--optimize-for-size`),
`bloquear_imagens`, `extra_flags`, `pasta_download`, `tamanho_janela`, `timeout`, `perfil`, `proxy`, `espera_implicita`,
`headless` (False abre a janela; precisa do Chrome completo).

## Comparação com outras bibliotecas

✓ tem, ◐ tem em parte ou com limitação, ✗ não tem.

| Recurso | Selenium | Puppeteer (Node) | Playwright | Vigia 0.4 |
|---|---|---|---|---|
| Navegadores | Chrome, Firefox, Edge, Safari | Chrome, Firefox | Chromium, Firefox, WebKit | Chrome, Chromium (Edge deve funcionar, não testei) |
| Sistemas | Windows, Linux, Mac | Windows, Linux, Mac | Windows, Linux, Mac | Linux (testado), Windows (preparado) |
| Linguagens | Python, Java, C#, JS, Ruby... | JS/TS | JS/TS, Python, Java, C# | Python |
| Precisa de driver separado | ✓ (chromedriver) | ✗ | ✗ | ✗ |
| Achar, clicar, digitar, JS, screenshot, PDF, cookies, iframes, alertas, abas | ✓ | ✓ | ✓ | ✓ |
| Esperas automáticas antes de agir | ◐ (implícita/explícita) | ◐ (locators) | ✓ | ◐ (implícita + `timeout=`) |
| Drag and drop HTML5 | ◐ (não dispara HTML5) | ◐ (experimental) | ✓ | ✓ |
| Upload, select, shadow DOM, hover, duplo clique, botão direito | ✓ | ✓ | ✓ | ✓ |
| Interceptar e simular respostas | ◐ (BiDi/CDP, só alguns casos) | ✓ | ✓ | ✓ |
| Login HTTP e proxy com senha | ◐ | ✓ | ✓ | ✓ |
| Emulação (celular, GPS, fuso, idioma, modo escuro, offline) | ◐ (via CDP no Chrome) | ✓ | ✓ | ✓ |
| Console e erros da página | ◐ | ✓ | ✓ | ✓ |
| Salvar sessão logada | ✗ (manual) | ◐ (manual) | ✓ | ✓ |
| Contextos isolados (anônimo) | ✗ | ✓ | ✓ | ✓ |
| Conectar num navegador aberto | ◐ | ✓ | ✓ | ✓ |
| Gravar vídeo | ✗ | ✓ | ✓ | ◐ (quadros em JPEG) |
| Trace de desempenho | ✗ | ✓ | ✓ (trace viewer) | ◐ (trace do Chrome) |
| Gravar e reproduzir HAR | ✗ | ✗ | ✓ | ✓ |
| Recorder (codegen) | ◐ (Selenium IDE) | ✗ | ✓ | ✓ |
| API assíncrona | ✗ | ✓ | ✓ | ◐ (asyncio sobre threads) |
| Integração com executor de testes | ◐ (via pytest, à mão) | ✗ | ✓ (próprio e plugin pytest) | ✓ (plugin pytest) |
| Rodar em várias máquinas (grid) | ✓ | ✗ | ◐ | ✗ |
| RAM parada (mediana de 10 rodadas, Chrome + driver + runtime) | 310 MB | 312 MB | 294 MB | 159 MB (137 MB no preset "leve") |

A RAM das quatro foi medida na mesma máquina com `python benchmarks/run.py --runs 10` (veja [benchmarks/](../benchmarks/README.md)). As outras linhas de Puppeteer e Playwright vêm da documentação de cada um.

## Linux e Windows

- O preset "leve" muda sozinho conforme o sistema: no Linux usa `--no-zygote` e `--no-sandbox` (o zygote só existe lá);
  no Windows mantém o sandbox do Chrome.
- No Windows o Chrome abre sem janela de console e, se não fechar sozinho, a árvore de processos é encerrada com `taskkill`.
- O instalador baixa o pacote certo de cada sistema (`win64`, `win32`, `linux64`, `mac-x64`, `mac-arm64`) e dá para
  preparar a pasta de outro sistema com `--plataforma win64`.
- **O que foi testado de verdade:** Linux e Windows. Todos os testes rodam nos dois sistemas no GitHub Actions
  (`.github/workflows/testes.yml`), e o Vigia também foi usado num Windows de verdade. O macOS ainda não foi testado.

## Firefox e WebKit

Ficaram de fora de propósito. O Firefox não aceita mais o protocolo do Chrome (CDP); ele usa o WebDriver BiDi, então
seria escrever um segundo motor inteiro para a biblioteca, e o motor leve deste projeto é o headless-shell do Chrome.
O WebKit só dá para automatizar com as versões modificadas que o Playwright mantém. Se precisar desses navegadores,
o Playwright é a melhor escolha.

## O que muda em relação ao Selenium

- Desde a 0.4.1 o padrão é o preset "seguro": sandbox e isolamento de sites ligados, um processo por aba (o Chrome decide).
- O preset "leve" é opcional: no Linux roda **sem o sandbox**; nos dois sistemas desliga o isolamento de sites, junta rede e GPU no processo principal e põe todas as abas num processo só (uma aba travada derruba as outras). Use só em sites em que você confia.
- Como root no Linux, o Chrome só abre sem o sandbox mesmo no "seguro"; o Vigia avisa com um `RuntimeWarning`.
- `execute_script` dentro de um iframe roda num "mundo isolado": vê o DOM do iframe, mas não as variáveis JS da página.
- Todas as abas dividem um processo de renderização (`--renderer-process-limit=1`); se uma travar, as outras vão junto.
- No drag and drop HTML5, o Chrome não inicia o arrasto nativo a partir de eventos sintéticos de mouse, então o `drag_to` dispara a sequência de eventos de arrasto (dragstart, dragenter, dragover, drop, dragend) com um DataTransfer compartilhado. Arrastos feitos com mousedown/mousemove/mouseup usam o mouse de verdade.
- Os callbacks de `route`, `on_request` e `on_response` rodam numa thread separada.

## Testes

```
python tests/test_funcoes.py --chrome CAMINHO     # 26 testes básicos (25 passam; WebGL não existe no headless-shell)
python tests/test_recursos.py --chrome CAMINHO    # 43 testes dos recursos da 0.2 (todos passam no Linux)
python tests/test_v03.py --chrome CAMINHO --chrome-completo CHROME_COM_JANELA   # 6 testes da 0.3
pytest tests/test_com_pytest.py --vigia-chrome CAMINHO                         # 3 testes do plugin
```
