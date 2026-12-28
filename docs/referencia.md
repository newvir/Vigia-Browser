# Vigia: referência completa (0.5.4)

Controla o Chrome direto pelo DevTools Protocol (CDP), sem chromedriver, com uma API parecida com a do Selenium
e recursos que vieram do Puppeteer e do Playwright.
Usa o chrome-headless-shell e as flags que mais economizaram nas medições (combo H + `--optimize-for-size` do V8).
Única dependência: `websocket-client`. Feito para Linux e Windows (Mac deve funcionar, mas não é o foco).
Testado no Linux e no Windows (Chrome 159); o macOS ainda não foi testado. Veja "Linux e Windows" abaixo.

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

### Localizadores (como os do Playwright)

Um localizador procura de novo a cada uso, então não fica "velho" quando a página muda. Antes de agir, ele espera o
elemento existir, ser um só, ficar visível, parar de se mexer, estar habilitado e receber o clique (nada por cima). Se
o tempo acabar, o erro diz o motivo (ex.: `outro elemento está por cima: div#capa`). As buscas atravessam shadow DOM aberto.

```python
from vigia import expect
import re

nav.get_by_role("button", name="Entrar").click(timeout=10)
nav.get_by_label("E-mail").fill("eu@exemplo.com")
nav.get_by_placeholder("Pesquisar").fill("notícias")
nav.get_by_text("Continuar").click()
nav.get_by_test_id("login").click()             # data-testid; troque com nav.set_test_id_attribute("data-qa")
nav.get_by_alt_text("Logo"); nav.get_by_title("Ajuda")
nav.get_by_role("heading", level=2); nav.get_by_role("checkbox", name="Lembrar", checked=False)
nav.get_by_text(re.compile(r"^Total: \d+$"))     # regex; texto comum casa por parte e sem maiúsculas, exact=True exige igual

itens = nav.locator("li.produto")                 # CSS, "xpath=..." ou "text=..."
itens.filter(has_text="Promoção").first.click()
itens.filter(has=nav.locator(".esgotado")).count()
itens.nth(2).locator("button").click()
nav.get_by_role("button").and_(nav.get_by_title("Salvar")); a.or_(b)
nav.frame_locator("iframe#pagamento").get_by_label("Cartão").fill("...")
el.locator("a")                                   # a partir de um elemento achado do jeito antigo

botao = nav.get_by_role("button", name="Enviar")
botao.wait_for(state="visible")                   # attached, visible, hidden, detached
botao.click(); botao.dblclick(); botao.hover(); botao.press("Enter")
campo.fill("x"); campo.press_sequentially("abc"); caixa.check(); caixa.uncheck(); lista.select_option("v")
loc.inner_text(); loc.input_value(); loc.get_attribute("href"); loc.count(); loc.all(); loc.all_inner_texts()
loc.is_visible(); loc.is_enabled(); loc.is_checked(); loc.evaluate("e => e.dataset.id")

expect(botao).to_be_visible()                     # tenta de novo até 5 s (set_expect_timeout muda)
expect(nav.locator(".erro")).not_to_be_visible()
expect(itens).to_have_count(3); expect(titulo).to_have_text("Pedido feito"); expect(campo).to_have_value("x")
expect(nav).to_have_url(re.compile("/painel")); expect(nav).to_have_title("Painel")
```

Uma ação que acha vários elementos lança `StrictModeViolation`: escolha com `.first`, `.nth(i)` ou `.filter()`.
`fill()` e `is_editable()` só valem para campos de texto, número e data, `<textarea>` e contenteditable. Em
checkbox, radio, arquivo, range, cor, botão ou `<select>`, `fill()` falha na hora e diz o método certo (`check()`,
`set_input_files()`, `select_option()`).
O tempo padrão é 30 s (`nav.set_default_timeout(segundos)`). `force=True` pula as conferências.

### Extração estruturada

```python
nav.extract_all(".noticia", {"titulo": "h2", "autor": ".autor", "data": "time@datetime",
                             "link": "a@href", "tags": [".tags li"]})
# [{'titulo': ..., 'link': 'https://site.com/n/1' (URL absoluta), 'tags': ['clima', 'sp']}, ...]
```

Seletores dos campos: `"h2"` (texto), `"a@href"` (atributo; `href` e `src` vêm absolutos), `"@data-id"` (do próprio
item), `"div::html"` (HTML), `[".tags li"]` (lista). Campo que não existe vira `None`. Tudo sai numa chamada só.

Com `schema=`, cada linha vira um objeto. Funciona com Pydantic (se instalado; `pip install vigia-browser[extrair]`) e
com dataclasses da biblioteca padrão. Os seletores podem ficar no próprio modelo:

```python
from pydantic import BaseModel, Field

class Noticia(BaseModel):
    titulo: str = Field(json_schema_extra={"seletor": "h2"})
    link: str = Field(json_schema_extra={"seletor": "a@href"})
    autor: str            # sem seletor: procura [itemprop=autor], [data-campo=autor] ou .autor

noticias = nav.extract_all(".noticia", schema=Noticia, ignorar_invalidos=True)   # pula as que não validam
```

### Contextos (como o BrowserContext do Playwright)

```python
conta1 = nav.new_context()
conta2 = nav.new_context(proxy="http://u:s@outro-proxy:3128", locale="en-US", user_agent="...",
                         viewport=(390, 844), extra_headers={"X-Time": "a"}, permissions=["geolocation"],
                         geolocation=(-23.5, -46.6), storage_state="conta2.json")
a = conta1.new_page("https://site.com"); b = conta1.new_page()     # a e b dividem o login
c = conta2.new_page("https://site.com")                             # c não vê nada de conta1
with conta1.expect_page() as info:
    a.get_by_text("Abrir em nova janela").click()
popup = info.value                                  # popups e target=_blank entram em conta1.pages
conta1.cookies(); conta1.add_cookies([...]); conta1.clear_cookies(); conta1.storage_state("conta1.json")
conta1.grant_permissions(["clipboardReadWrite"]); conta1.clear_permissions()
conta1.add_init_script(js); conta1.route("*/api/*", h); conta1.set_offline(True); conta1.on_page(fn)
conta1.close()                                      # fecha as abas e apaga cookies, cache e armazenamento
```

O que você configura no contexto vale para as abas abertas e para as que abrirem depois. `nav.expect_page()` e
`nav.on_page(fn)` fazem o mesmo para qualquer contexto, inclusive o normal.

### HTTP com a sessão do navegador

```python
r = nav.http.get("https://site.com/api/noticias", params={"pagina": 2})
r.status, r.ok, r.headers, r.text, r.json(), r.url        # r.raise_for_status()
nav.http.post(url, json={...}); nav.http.post(url, data={"campo": "x"}); put, patch, delete, head
nav.http.download("https://site.com/relatorio.pdf", "baixados/", retry=3)   # devolve o caminho
conta1.http.get(url)                                       # com os cookies do contexto
```

Usa os cookies do contexto da aba (inclusive HttpOnly), o mesmo User-Agent e idioma da página, os cabeçalhos extras e
o proxy do navegador. Num redirecionamento para outra origem (outro esquema, host ou porta), `Authorization`,
`Proxy-Authorization` e `Cookie` que você passou não vão junto, nem se a cadeia voltar depois à origem do pedido; cada
destino recebe só os cookies que o navegador tem para ele. Cookies que o servidor mandar voltam para o navegador, inclusive nos redirecionamentos, então a
página e o HTTP continuam na mesma sessão. O download não sobrescreve (vira `arquivo (1).pdf`), cria a pasta, e se a
conexão cair continua de onde parou quando o servidor aceita. Só biblioteca padrão: nenhuma dependência nova. Proxy
SOCKS não funciona no cliente HTTP (use `SessaoHTTP(..., proxy="http://...")` ou `proxy=False`). O cliente só aceita
http e https, também nos redirecionamentos: um site que redireciona para `file://`, `ftp://` ou `data:` dá `ValueError`.
Um `Set-Cookie` cujo Domain não é o host nem um domínio acima dele, ou é um sufixo público da lista da Mozilla (`com.br`, `co.uk`, `github.io`), é ignorado.

### Três camadas

- **Localizadores, contextos, HTTP e extração** (`get_by_*`, `new_context`, `http`, `extract_all`): o jeito mais curto.
- **Abas, DOM, rede e eventos** (`find_element`, `route`, `on_request`, `expect_navigation`...): controle fino.
- **CDP direto** (`nav.cdp(metodo, params)`, `nav.cdp_browser(...)`): tudo o que o Chrome oferece.

Os módulos novos só carregam quando usados: `import vigia` não importa o cliente HTTP nem o Pydantic.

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

Na versão assíncrona, montar localizadores não espera: `b = nav.get_by_role("button", name="Ok")` e depois
`await b.click()`. Use `from vigia.aio import expect` para `await expect(b).to_be_visible()`.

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
| `get`, `title`, `current_url`, `page_source`, `back`, `forward`, `refresh` | iguais; `back`, `forward` e `refresh` esperam o `load` da página (aceitam `timeout`) |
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
| Interceptar requisições | `nav.route("*/api/*", lambda r: r.fulfill(body=..., content_type=...))`, `r.abort()`, `r.continue_(headers=...)`; `nav.unroute()`. Cada handler tem `Navegador(prazo_route=30)` segundos para responder; passou, a requisição segue sem mudança. A fila de espera desses eventos tem limite (`Navegador(fila_eventos=1024)`); cheia, a requisição segue na hora sem passar pelo handler e uma chamada de `expose_function()` tem a Promise rejeitada. Nenhuma thread espera vaga, então navegação, downloads e console continuam andando mesmo com todos os handlers ocupados. Com routes só de glob (`*` e `?`), o Chrome pausa só as URLs que casam; com regex ou função, pausa todas. Os outros eventos esperam a thread de despacho numa fila com limite (`Navegador(fila_entrada=10000)`): eventos de navegação, abas, alertas e downloads nunca são descartados e saem primeiro; detalhes de rede e console saem do mais antigo quando o limite passa. Numa VPS pequena, um limite menor (ex.: 2000) segura a memória. `nav.fila_eventos()` mostra o uso e os contadores: picos de descartáveis e de críticos guardados com os limites de cada um, descartes por evento (`entrada_descartados_por_metodo`) e quanto os eventos de handler esperaram um trabalhador (`espera_trabalhador_ms_max`). Dentro do handler, `r.recebida_em` é o momento (`time.monotonic()`) em que o Chrome avisou da requisição. |
| Ouvir rede | `nav.on_request(fn)`, `nav.on_response(fn)`, `nav.response_body(request_id)` |
| Headers extras, login HTTP, proxy com senha | `nav.set_extra_headers({...})`, `nav.authenticate(u, s, origem="https://site:443")` (só para sites), `Navegador(proxy="http://u:s@host:porta")` ou `nav.authenticate_proxy(u, s)` (só para o proxy, em todas as abas) |
| Offline e internet lenta | `nav.set_offline(True)`, `nav.throttle(download_kbps, upload_kbps, latencia_ms)` |
| Esperas | `wait_for_function(js)`, `wait_for_url(padrao)`, `wait_for_network_idle()`, `wait_load()`, e `with nav.expect_navigation() as n: el.click()` para esperar a navegação que um clique provocar, inclusive sem recarregar (hash, `history.pushState()` e `replaceState()`, comuns em SPA); depois, `n.url` e `n.mesmo_documento` dizem o que aconteceu. `get()`, `wait_load()` e `expect_navigation()` lançam `TimeoutError` quando passam do prazo. |
| Console e erros da página | `nav.capture_console()`, depois `nav.console_logs` e `nav.page_errors`. Mensagens de console e detalhes de rede são descartáveis: se a página gerar mais do que o ouvinte consegue tratar e a fila de entrada lotar (`fila_entrada`, 10.000 por padrão), as mais antigas são descartadas e contadas em `nav.fila_eventos()["entrada_descartados"]`. Para guardar tudo numa rajada, aumente `fila_entrada` ou deixe o ouvinte mais rápido. Navegação, abas, alertas e downloads nunca são descartados. |
| Emulação | `set_viewport`, `emulate_device("iPhone 13")`, `set_geolocation`, `set_timezone`, `set_locale`, `emulate_media(color_scheme="dark")`, `set_user_agent` |
| Scripts antes da página e funções Python na página | `nav.add_init_script(js)`, `nav.expose_function("nome", fn)` |
| Downloads | `Navegador(pasta_download=...)` e `nav.wait_download()` (dois downloads com o mesmo nome viram `arquivo.pdf` e `arquivo (1).pdf`) |
| Sessão logada | `nav.save_storage_state("sessao.json")`, `nav.load_storage_state(...)`, `Navegador(perfil="pasta")`. O arquivo é gravado de uma vez e só para o dono (0600 no Linux e no Mac, mesmo se já existia); no Windows ele herda as permissões da pasta. |
| Contexto anônimo isolado | `nav.new_context()` com várias abas (veja Contextos), ou `nav.new_incognito_tab(url)` para uma aba só |
| Conectar num Chrome já aberto | `Navegador.conectar("http://127.0.0.1:9222")` |
| Diagnóstico | `nav.metrics()`, `nav.accessibility_tree()`, `nav.start_screencast(pasta)`/`stop_screencast()`, `nav.start_tracing()`/`stop_tracing(arq)` |

Opções do `Navegador`: `preset` ("seguro", o padrão, ou "leve"), `limite_renderizadores` (processos de renderização; padrão do Chrome no "seguro", 1 no "leve"), `js_heap_mb` (256), `js_compacto` (True liga `--optimize-for-size`),
`bloquear_imagens`, `extra_flags`, `pasta_download`, `tamanho_janela`, `timeout`, `perfil`, `proxy`, `espera_implicita`,
`headless` (False abre a janela; precisa do Chrome completo).

Fechar o Chrome: use `with Navegador() as nav:` ou chame `nav.quit()`. Se o script terminar sem isso, sair com erro ou o
construtor falhar no meio, o Chrome e o perfil temporário são fechados na saída do Python. No Linux e no Mac, SIGTERM
(`docker stop`, systemd) e SIGHUP viram `SystemExit` quando o programa não trata esses sinais e o navegador é criado na
thread principal ou por `aio.iniciar()`; `VIGIA_SINAIS=0` desliga. Um `Navegador` criado numa thread sua não instala o
tratamento: trate o sinal no programa ou chame `quit()`. Num filho de `os.fork()`, `quit()` e a limpeza da saída não fazem
nada, porque o Chrome é do processo pai. Um Python morto com `kill -9` deixa o Chrome aberto.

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
| RAM parada (mediana de 10 rodadas, Chrome + driver + runtime, cada um no navegador padrão dele) | 406 MB | 400 MB | 300 MB | 163 MB (142 MB no preset "leve") |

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
- No preset "leve", todas as abas dividem um processo de renderização (`--renderer-process-limit=1`): se uma travar, as
  outras vão junto. O "seguro" (o padrão) usa o comportamento normal do Chrome, com processos separados por site;
  `limite_renderizadores=N` muda isso em qualquer preset.
- No drag and drop HTML5, o Chrome não inicia o arrasto nativo a partir de eventos sintéticos de mouse, então o `drag_to` dispara a sequência de eventos de arrasto (dragstart, dragenter, dragover, drop, dragend) com um DataTransfer compartilhado. Arrastos feitos com mousedown/mousemove/mouseup usam o mouse de verdade.
- Os callbacks de `route`, `on_request` e `on_response` rodam numa thread separada.

## Testes

```
python tests/test_funcoes.py --chrome CAMINHO     # 26 testes básicos (25 passam; WebGL não existe no headless-shell)
python tests/test_recursos.py --chrome CAMINHO    # 43 testes dos recursos da 0.2 (todos passam no Linux)
python tests/test_v03.py --chrome CAMINHO --chrome-completo CHROME_COM_JANELA   # 6 testes da 0.3
pytest tests/test_com_pytest.py --vigia-chrome CAMINHO                         # 3 testes do plugin
python tests/test_050.py --chrome CAMINHO    # 21 testes da 0.5: localizadores, contextos, HTTP e extração
python tests/test_regressao_052.py --chrome CAMINHO   # 9 testes das correções da 0.5.2
python tests/rodar_todos.py --chrome CAMINHO --saida logs   # todos acima, com o log de cada um
```

### Suíte completa (tests/ultimate)

36 testes em seis grupos: interação (T001 a T005), navegação e recursos (T006 a T010), concorrência (T011 a T015),
carga (T016 a T020), falhas e recuperação (T021 a T028 e T036, perda real de pacotes TCP) e segurança e
funcionalidades (T029 a T035). Usa só servidores
locais, um simulador de Chrome que falha de propósito e um proxy que deixa a rede lenta ou cai. Precisa do `psutil`.

```
pip install psutil
python tests/ultimate/rodar.py --chrome CAMINHO                         # tudo, escala pequena (minutos)
python tests/ultimate/rodar.py --chrome CAMINHO --teste T013 --escala media
python tests/ultimate/rodar.py --chrome CAMINHO --grupo E --saida pasta --comparar pasta_anterior
```

As escalas são `pequena`, `media` e `completa`. Antes de cada teste pesado, a suíte confere a RAM livre e marca o
teste como inconclusivo se faltar; `--limite-chrome-mb` para o teste se o Chrome passar do limite. Cada teste grava um
JSON, e a rodada grava `csv/consolidado.csv`, `raw/excecoes.log` e `final_report.html` com gráficos de memória e
latência e a comparação com a rodada anterior. Um teste só é aprovado se passar nos critérios dele e não deixar
processo do Chrome, thread a mais ou falha inesperada; falhas provocadas de propósito são contadas à parte. Teste que
não roda na máquina fica como inconclusivo, nunca como aprovado.
