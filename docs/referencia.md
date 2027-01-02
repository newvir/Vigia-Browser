# Vigia: referência completa (0.6.1)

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

Também existem `vigia-browser[rapido]` (orjson) e `vigia-browser[extrair]` (Pydantic). `vigia-instalar` é o mesmo que
`python -m vigia.instalar` e aceita `--versao`, `--destino`, `--idiomas`, `--plataforma` e `--sem-gl`. Num destino
diferente de `~/.vigia`, aponte o caminho com `VIGIA_CHROME`.

No Windows os comandos são os mesmos (`py -m vigia.instalar`). Também dá para apontar um Chrome que você já tem:
`Navegador(binario="...")` ou a variável `VIGIA_CHROME`. Sem nada disso, ele procura o headless-shell instalado,
depois Chrome, Chromium e Edge (no Windows, nas pastas padrão do Program Files). O Edge no Linux não é achado sozinho:
passe o caminho dele.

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
botao.click(); botao.dblclick(); botao.hover(); botao.press("Enter"); botao.focus()
botao.click(button="right", modifiers=["Shift"], position=(5, 5))
campo.fill("x"); campo.clear(); campo.press_sequentially("abc"); campo.set_input_files("foto.png")
caixa.check(); caixa.uncheck(); caixa.set_checked(True)
lista.select_option("v"); lista.select_option(label="Visível"); lista.select_option(index=0)
loc.inner_text(); loc.text_content(); loc.inner_html(); loc.input_value(); loc.get_attribute("href")
loc.count(); loc.first; loc.last; loc.all(); loc.all_inner_texts(); loc.all_text_contents()
loc.is_visible(); loc.is_hidden(); loc.is_enabled(); loc.is_disabled(); loc.is_checked()
loc.evaluate("e => e.dataset.id"); loc.scroll_into_view_if_needed(); loc.screenshot("botao.png")
loc.element_handle(); loc.element_handles()       # os elementos do jeito antigo (Element)

expect(botao).to_be_visible()                     # tenta de novo até 5 s (set_expect_timeout muda)
expect(nav.locator(".erro")).not_to_be_visible()
expect(itens).to_have_count(3); expect(titulo).to_have_text("Pedido feito"); expect(campo).to_have_value("x")
expect(nav).to_have_url(re.compile("/painel")); expect(nav).to_have_title("Painel")
expect(itens).to_have_text(["Um", "Dois", "Três"])  # com lista, confere todos os elementos
```

Os outros do `expect`: `to_be_hidden`, `to_be_attached`, `to_be_enabled`, `to_be_disabled`, `to_be_checked`,
`to_be_editable`, `to_be_focused`, `to_contain_text`, `to_have_attribute` e `to_have_class`. Para negar, use
`expect(x).not_to_be_visible()` ou `expect(x).not_.to_be_visible()`.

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
`nav.extract(seletor, campos)` devolve só o primeiro item, ou `None`.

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
`nav.on_page(fn)` fazem o mesmo para qualquer contexto, inclusive o normal. A aba nova não vira a atual: use
`info.value` ou `nav.switch_to_tab(info.value)`. Um popup que abre sem `expect_page`, `on_page` ou `new_context` antes não
entra em `nav.tabs`. As permissões têm os nomes do CDP (`clipboardReadWrite`, e não `clipboard-read`).

### HTTP com a sessão do navegador

```python
r = nav.http.get("https://site.com/api/noticias", params={"pagina": 2})
r.status, r.ok, r.headers, r.text, r.content, r.json(), r.url   # r.raise_for_status() lança ErroHTTP se for 400 ou mais
nav.http.post(url, json={...}); nav.http.post(url, data={"campo": "x"})   # também put, patch, delete, head e options
nav.http.request("GET", url, headers={"X-Time": "a"}, timeout=10, allow_redirects=False)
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

urls = ["https://example.com/1", "https://example.com/2", "https://example.com/3"]

async def main():
    async with await iniciar() as nav:
        await nav.get("https://example.com")
        print(await nav.title, await (await nav.find_element(By.TAG_NAME, "h1")).text)
        abas = [await nav.new_incognito_tab() for _ in range(3)]
        await asyncio.gather(*(aba.get(url) for aba, url in zip(abas, urls)))  # carregam juntas

asyncio.run(main())
```

Métodos viram `await nav.metodo(...)` e propriedades viram `await el.text`. Por baixo, cada chamada roda numa thread
própria do Vigia sobre a mesma conexão (não é um núcleo assíncrono reescrito), o que já basta para várias abas ao mesmo tempo.

Na versão assíncrona, montar localizadores não espera: `b = nav.get_by_role("button", name="Ok")` e depois
`await b.click()`. Use `from vigia.aio import expect` para `await expect(b).to_be_visible()`, e
`r = await nav.http.get(url)` para o cliente HTTP. Para esperar uma navegação ou uma aba nova, `async with`:

```python
async with nav.expect_navigation() as n:
    await nav.get_by_role("link", name="Próxima").click()
print(n.url)

async def responder(req):              # route, on_request, expose_function... aceitam funções async
    await req.fulfill(body="[]", content_type="application/json")

await nav.route("*/api/*", responder)
```

Para um Chrome já aberto, `from vigia.aio import conectar` e `await conectar("http://127.0.0.1:9222")`.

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
`send_keys(Keys.ENTER)` e `expect_navigation()`; iframes viram `frame_locator(...)` e abas que o site abre,
`expect_page()`. Para terminar, feche a janela ou aperte Ctrl+C. Ele escolhe seletores por id, `data-testid`, `name`,
`aria-label` ou texto do botão/link, e só então um caminho CSS. Revise o script antes de usar.

Senhas nunca vão para o script: no lugar sai `os.environ["VIGIA_SENHA"]`. Antes de rodar, defina a variável
(`export VIGIA_SENHA=...` no Linux e no Mac, `$env:VIGIA_SENHA="..."` no PowerShell).

### pytest

```python
from vigia import By

def test_login(aba):                   # aba nova, com cookies próprios, para cada teste
    aba.get("https://site.com/login")
    aba.find_element(By.NAME, "user").fill("ana")
    assert "Entrar" in aba.page_source
```

`pytest --vigia-chrome CAMINHO` (preset "seguro"; `--vigia-preset leve` para gastar menos RAM). Quando um teste falha (também no setup ou no teardown), o screenshot e o HTML da página vão
para `vigia-falhas/` (mude com `--vigia-capturas`). `--vigia-visivel` abre a janela (precisa do Chrome completo). A fixture `navegador` dá o navegador inteiro (um por sessão).

### Do Selenium

| Selenium | vigia |
|---|---|
| `webdriver.Chrome(options=...)` | `Navegador()` (preset "seguro") ou `Navegador(preset="leve")` |
| `get`, `title`, `current_url`, `page_source`, `back`, `forward`, `refresh` | iguais; `back`, `forward` e `refresh` esperam o `load` da página (aceitam `timeout`) |
| `find_element(By..., ...)`, `find_elements` | iguais, mais `timeout=` para esperar |
| `implicitly_wait(s)` | igual (vale para achar e clicar), menos em `el.find_element(...)`, que só espera com `timeout=` |
| `WebDriverWait(...).until(visibility_of...)` | `nav.wait_visible(By.ID, "x", timeout=10)` |
| `click`, `send_keys`, `clear`, `text`, `get_attribute`, `is_displayed`, `submit` | iguais, mais `el.fill(texto)`, que limpa e põe o texto de uma vez. `send_keys` manda os eventos de cada tecla (cerca de 1 ms por letra): para texto longo, use `fill` |
| `StaleElementReferenceException` | igual (o elemento sumiu porque a página mudou) |
| `ActionChains`: `double_click`, `context_click`, `move_to_element`, `drag_and_drop` | `el.double_click()`, `el.context_click()`, `el.hover()`, `el.drag_to(alvo)` |
| `Select(el).select_by_visible_text(...)` | `el.select_option(text=...)` (ou `value=`, `index=`); `el.selected_options` dá os textos escolhidos |
| `execute_script("arguments[0].scrollIntoView()", el)` | `el.scroll_into_view()` |
| `send_keys(caminho)` em `<input type=file>` | igual, ou `el.upload(arq1, arq2)` |
| `el.shadow_root.find_element(...)` | igual |
| `el.rect`, `location`, `size`, `value_of_css_property`, `tag_name`, `is_enabled`, `is_selected`, `get_property` | iguais |
| `Keys.ENTER`, `DELETE`, `HOME`, `F5`, `NUMPAD0`... | iguais: todas as teclas do Selenium |
| `send_keys(Keys.CONTROL, "a")` | igual (o modificador vale até `Keys.NULL` ou o fim da chamada), ou `nav.press_key("Control+A")` |
| `execute_script`, `execute_async_script` | iguais (aceitam elementos como argumento) |
| `get_screenshot_as_png`, `save_screenshot`, `print_page` | iguais; `full_page=True` nos dois primeiros pega a página toda, e `print_page` devolve os bytes do PDF |
| `el.screenshot_as_png` | `el.screenshot_as_png()`, com parênteses |
| `add_cookie`, `get_cookie`, `get_cookies`, `delete_cookie`, `delete_all_cookies` | iguais |
| `switch_to.frame(el)` | `f = nav.frame(el)` e use `f.find_element(...)` |
| `switch_to.alert.accept()` | `nav.wait_alert()`, `nav.accept_alert()`, `nav.dismiss_alert()`; o texto fica em `nav.alert_text`. Com um alerta aberto, os comandos que dependem da página lançam `UnexpectedAlertOpenException` na hora |
| `switch_to.new_window("tab")` | `nav.new_tab(url)`, `nav.switch_to_tab(aba)`, `nav.close_tab()` |
| `window_handles`, `switch_to.window(h)` | `nav.tabs` e `nav.switch_to_tab(aba)`; a propriedade `fechada` da aba diz se ela já fechou; para um popup, `nav.expect_page()` |
| `close()`, `quit()` | `nav.close_tab()`, `nav.quit()` |
| `execute_cdp_cmd` | `nav.cdp(metodo, params)` |

### Do Puppeteer e do Playwright

| Recurso | vigia |
|---|---|
| Teclado e mouse em baixo nível | `nav.keyboard.press("Control+A")`, `down/up/type`, `insert_text(texto)` (de uma vez, sem eventos de tecla); `nav.mouse.move/down/up/click/wheel`; `nav.scroll(dy=500)` |
| Interceptar requisições | `nav.route("*/api/*", lambda r: r.fulfill(body=..., content_type=...))`, `r.abort()`, `r.continue_(headers=...)`; `nav.unroute()`. Cada handler tem `Navegador(prazo_route=30)` segundos para responder; passou, a requisição segue sem mudança. A fila de espera desses eventos tem limite (`Navegador(fila_eventos=1024)`); cheia, a requisição segue na hora sem passar pelo handler e uma chamada de `expose_function()` tem a Promise rejeitada. Nenhuma thread espera vaga, então navegação, downloads e console continuam andando mesmo com todos os handlers ocupados. Com routes só de glob (`*` e `?`), o Chrome pausa só as URLs que casam; com regex ou função, pausa todas. Os outros eventos esperam a thread de despacho numa fila com limite (`Navegador(fila_entrada=10000)`): eventos de navegação, abas, alertas e downloads nunca são descartados e saem primeiro; detalhes de rede e console saem do mais antigo quando o limite passa. Numa VPS pequena, um limite menor (ex.: 2000) segura a memória. `nav.fila_eventos()` mostra o uso e os contadores: picos de descartáveis e de críticos guardados com os limites de cada um, descartes por evento (`entrada_descartados_por_metodo`) e quanto os eventos de handler esperaram um trabalhador (`espera_trabalhador_ms_max`). Dentro do handler, `r.recebida_em` é o momento (`time.monotonic()`) em que o Chrome avisou da requisição, e `r.post_data_bytes` traz o corpo enviado em bytes. No Chrome completo, `route()` não alcança as requisições de um iframe de outro site. |
| Ouvir rede | `nav.on_request(fn)`, `nav.on_response(fn)`, `nav.response_body(request_id)`. `fn` recebe um dicionário com `url`, `headers`, `resource_type` e `request_id`, mais `method` e `post_data` (requisição) ou `status` e `mime_type` (resposta). |
| Bloquear imagens e anúncios | `nav.block_urls(["*.png", "*doubleclick*"])`, ou `Navegador(bloquear_imagens=True)`; economiza rede, não é barreira de segurança |
| Headers extras, login HTTP, proxy com senha | `nav.set_extra_headers({...})` (vai para todos os sites que a página chamar: não use para `Authorization`), `nav.authenticate(u, s, origem="https://site:443")` (só para sites), `Navegador(proxy="http://u:s@host:porta")` ou `nav.authenticate_proxy(u, s)` (só para o proxy, em todas as abas) |
| Offline e internet lenta | `nav.set_offline(True)`, `nav.throttle(download_kbps, upload_kbps, latencia_ms)` |
| Esperas | `wait_for_function(js)`, `wait_for_url(padrao)`, `wait_for_network_idle()`, `wait_load()`, e `with nav.expect_navigation() as n: el.click()` para esperar a navegação que um clique provocar, inclusive sem recarregar (hash, `history.pushState()` e `replaceState()`, comuns em SPA); depois, `n.url` e `n.mesmo_documento` dizem o que aconteceu. `get()`, `wait_load()` e `expect_navigation()` lançam `TimeoutError` quando passam do prazo. |
| Console e erros da página | `nav.capture_console()`, depois `nav.console_logs` e `nav.page_errors`. Mensagens de console e detalhes de rede são descartáveis: se a página gerar mais do que o ouvinte consegue tratar e a fila de entrada lotar (`fila_entrada`, 10.000 por padrão), as mais antigas são descartadas e contadas em `nav.fila_eventos()["entrada_descartados"]`. Para guardar tudo numa rajada, aumente `fila_entrada` ou deixe o ouvinte mais rápido. Navegação, abas, alertas e downloads nunca são descartados. |
| Emulação | `set_viewport`, `emulate_device("iPhone 13")` (também `"Pixel 7"` e `"iPad"`), `set_geolocation`, `set_timezone`, `set_locale`, `emulate_media(color_scheme="dark")`, `set_user_agent` |
| Scripts antes da página e funções Python na página | `nav.add_init_script(js)`, `nav.expose_function("nome", fn)` |
| Downloads | `Navegador(pasta_download=...)` ou `nav.set_download_dir(pasta)`, e `nav.wait_download()` (dois downloads com o mesmo nome viram `arquivo.pdf` e `arquivo (1).pdf`) |
| Sessão logada | `nav.save_storage_state("sessao.json")`, `nav.load_storage_state(...)`, `Navegador(perfil="pasta")`. Guarda os cookies e o `localStorage` das origens abertas nas abas do contexto atual, e só preenche esse contexto. O arquivo é gravado de uma vez e só para o dono (0600 no Linux e no Mac, mesmo se já existia); no Windows ele herda as permissões da pasta. |
| Contexto anônimo isolado | `nav.new_context()` com várias abas (veja Contextos), ou `nav.new_incognito_tab(url)` para uma aba só |
| Conectar num Chrome já aberto | `Navegador.conectar("http://127.0.0.1:9222")` |
| Diagnóstico | `nav.metrics()`, `nav.accessibility_tree()`, `nav.start_screencast(pasta)`/`stop_screencast()`, `nav.start_tracing()`/`stop_tracing(arq)` |

### Opções do `Navegador`

| Opção | Padrão | O que faz |
|---|---|---|
| `binario` | `None` | caminho do Chrome; sem ele, procura na ordem descrita em Instalar |
| `preset` | `"seguro"` | `"leve"` gasta menos RAM, com menos proteção (veja "O que muda em relação ao Selenium") |
| `headless` | `True` | `False` abre a janela; precisa do Chrome completo |
| `tamanho_janela` | `(1366, 768)` | largura e altura |
| `perfil` | `None` | pasta para guardar o login entre execuções; sem ela, o perfil é temporário |
| `proxy` | `None` | `"http://usuario:senha@host:porta"` ou `"socks5://host:porta"` |
| `pasta_download` | `None` | pasta dos downloads; necessária para `wait_download()` |
| `bloquear_imagens` | `False` | não carrega imagens |
| `espera_implicita` | `0` | o mesmo que `implicitly_wait(segundos)` |
| `timeout` | `30` | segundos para o Chrome abrir e para ele responder cada comando |
| `limite_renderizadores` | `None` | processos de renderização: o Chrome decide no "seguro", 1 no "leve" |
| `js_heap_mb` | `None` | limite de memória do JavaScript por processo, em MB. Sem valor, o "seguro" não limita e o "leve" usa 256. Com limite, uma página que passa dele derruba a aba; numa VPS pequena, `js_heap_mb=256` segura a RAM |
| `js_compacto` | `True` | liga `--optimize-for-size`; só tem efeito no preset "leve" |
| `extra_flags` | `()` | outras flags do Chrome, ex.: `["--lang=pt-BR"]` |
| `prazo_route` | `30` | segundos que um handler de `route()` tem para responder |
| `fila_eventos` | `1024` | eventos de handler que podem esperar |
| `fila_entrada` | `10000` | eventos de rede e console que podem esperar |

### Tempos de espera

Todos em **segundos** (no Playwright são milissegundos). `timeout=` muda numa chamada.

| Método | Padrão |
|---|---|
| `get` | 60 |
| `wait_load`, `expect_navigation`, `back`, `forward`, `refresh` | 30 |
| `expect_page`, `wait_download`, `wait_for_network_idle`, `execute_async_script` | 30 |
| Localizadores (`click`, `fill`, `wait_for`...) | 30; `nav.set_default_timeout(s)` muda |
| `wait_visible`, `wait_for_function`, `wait_for_url` | 10 |
| `wait_alert` | 5 |
| `expect(...)` | 5; `set_expect_timeout(s)` muda |
| `find_element`, `find_elements` | 0, não espera; `nav.implicitly_wait(s)` muda |

### Exceções

Todas se importam de `vigia`, menos `TimeoutError` e `AssertionError`, que são do próprio Python.

| Exceção | Quando acontece |
|---|---|
| `NoSuchElementException` | `find_element` não achou (no prazo, se você passou `timeout=`) |
| `ElementNotInteractableException` | `el.click()` num elemento escondido, ou digitar num campo desabilitado ou somente leitura |
| `ElementClickInterceptedException` | outro elemento está por cima do alvo |
| `StaleElementReferenceException` | a página mudou e o elemento não existe mais: ache de novo ou use um localizador |
| `UnexpectedAlertOpenException` | há um `alert`, `confirm`, `prompt` ou aviso de saída aberto; o texto está em `e.alert_text`, e ele continua aberto para `accept_alert()` ou `dismiss_alert()` |
| `StrictModeViolation` | um localizador achou mais de um elemento |
| `JavascriptException` | erro no JavaScript que você mandou rodar |
| `CDPError` | o Chrome recusou o comando, a página não abriu (`net::ERR_...`) ou a aba caiu |
| `ErroHTTP` | `raise_for_status()` ou `download()` com status 400 ou mais, ou redirecionamentos demais; a resposta está em `e.resposta` |
| `TimeoutError` | uma espera passou do prazo; num localizador, a mensagem diz o motivo |
| `AssertionError` | um `expect(...)` não passou no prazo |

`nav.get()` não lança erro num 404 ou 500, como no Selenium. Sem conexão, `nav.http` lança `urllib.error.URLError`.

### Fechar o Chrome

Use `with Navegador() as nav:` ou chame `nav.quit()`. Se o script terminar sem isso, sair com erro ou o
construtor falhar no meio, o Chrome e o perfil temporário são fechados na saída do Python. No Linux e no Mac, SIGTERM
(`docker stop`, systemd) e SIGHUP viram `SystemExit` quando o programa não trata esses sinais e o navegador é criado na
thread principal ou por `aio.iniciar()`; `VIGIA_SINAIS=0` desliga. Um `Navegador` criado numa thread sua não instala o
tratamento: trate o sinal no programa ou chame `quit()`. Num filho de `os.fork()`, `quit()` e a limpeza da saída não fazem
nada, porque o Chrome é do processo pai. Um Python morto com `kill -9` deixa o Chrome aberto.

## Comparação com outras bibliotecas

✓ tem, ◐ tem em parte ou com limitação, ✗ não tem.

| Recurso | Selenium | Puppeteer (Node) | Playwright | Vigia |
|---|---|---|---|---|
| Navegadores | Chrome, Firefox, Edge, Safari | Chrome, Firefox | Chromium, Firefox, WebKit | Chrome, Chromium (Edge deve funcionar, não testei) |
| Sistemas | Windows, Linux, Mac | Windows, Linux, Mac | Windows, Linux, Mac | Linux e Windows |
| Linguagens | Python, Java, C#, JS, Ruby... | JS/TS | JS/TS, Python, Java, C# | Python |
| Precisa de driver separado | ✓ (chromedriver) | ✗ | ✗ | ✗ |
| Achar, clicar, digitar, JS, screenshot, PDF, cookies, iframes, alertas, abas | ✓ | ✓ | ✓ | ✓ |
| Esperas automáticas antes de agir | ◐ (implícita/explícita) | ◐ (locators) | ✓ | ✓ (localizadores; no `find_element`, só com `timeout=`) |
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
- O instalador baixa o pacote certo de cada sistema (`win64`, `win32`, `linux64`, `linux-arm64`, `mac-x64`, `mac-arm64`) e dá para
  preparar a pasta de outro sistema com `--plataforma win64`.
- **O que foi testado de verdade:** Linux e Windows. Todos os testes rodam nos dois sistemas no GitHub Actions
  (`.github/workflows/testes.yml`), e o Vigia também foi usado num Windows de verdade. O macOS ainda não foi testado.

## Segurança

- **Perfil guardado e sessão salva valem como senha.** No Linux, o Vigia abre o Chrome com `--password-store=basic`:
  cookies e senhas de `perfil="pasta"` ficam no disco com uma chave fixa, que qualquer um conhece. O que protege é a
  permissão da pasta (só o dono lê). Não copie, não envie para o git e não deixe em backup aberto. O mesmo vale para o
  arquivo de `save_storage_state()` e para o HAR.
- **Para usar o cofre do sistema (Linux com GNOME):** `Navegador(perfil="pasta", extra_flags=["--password-store=gnome-libsecret"])`,
  sempre com a mesma flag. Abrir esse perfil sem ela, ou onde o cofre não existe (cron, SSH, Docker), **apaga os logins
  salvos**. É por isso que o cofre não é o padrão.
- **A porta de controle do Chrome dá acesso total** ao navegador: páginas, cookies e JavaScript. Mantenha em `127.0.0.1`,
  nunca publique na rede, e nunca passe para `Navegador.conectar()` um endereço vindo de um usuário do seu serviço.
  Numa máquina compartilhada, outro usuário local também pode achar essa porta.
- **URLs de terceiros num servidor:** `nav.get()`, `nav.http` e `download()` abrem qualquer endereço http(s), inclusive
  `localhost`, a rede interna e o endereço de metadados da nuvem, e seguem redirecionamentos. Se a URL vem de um usuário,
  use uma lista de domínios permitidos e bloqueie a rede interna no firewall ou no container. Conferir só a primeira URL
  não basta, porque o redirecionamento e o DNS podem levar a outro lugar.
- **Preset "leve" só em sites confiáveis:** no Linux ele tira o sandbox do Chrome. Para páginas desconhecidas, use o
  "seguro" e não rode como root.

## Docker

```dockerfile
FROM python:3.12-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    libnss3 libatk1.0-0 libatk-bridge2.0-0 libatspi2.0-0 libdbus-1-3 libx11-6 libxcb1 libxcomposite1 libxdamage1 \
    libxext6 libxfixes3 libxrandr2 libxkbcommon0 libgbm1 libexpat1 libudev1 libasound2 fonts-liberation \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir vigia-browser && vigia-instalar
COPY script.py .
CMD ["python", "script.py"]
```

Rode com `docker run --init imagem`. A lista traz as bibliotecas que o headless-shell 159 carrega; a imagem em si ainda
não faz parte dos testes. Dentro do contêiner o script roda como root, então o Chrome abre sem o sandbox e o Vigia avisa
com um `RuntimeWarning`: abra só sites em que você confia. Se trocar de usuário com `USER`, rode o `vigia-instalar` já
como ele, porque o Chrome vai para a pasta pessoal. `--shm-size` não é necessário: o Vigia já usa `--disable-dev-shm-usage`.

## Problemas comuns

| O que aparece | O que fazer |
|---|---|
| `Chrome não encontrado` | rode `vigia-instalar`, ou passe `Navegador(binario="...")` |
| `error while loading shared libraries: libnss3.so` | faltam bibliotecas do sistema: instale as da seção Docker (no Ubuntu 24.04, alguns nomes terminam em `t64`, como `libasound2t64`) |
| `o Chrome não conseguiu ligar o sandbox` | no Ubuntu 23.10 ou mais novo é a regra do AppArmor; a mensagem traz o comando que libera |
| `o chrome-headless-shell não abre janela` | `headless=False` precisa do Chrome completo: `vigia-instalar --completo` e `binario=` com o caminho que ele mostrar |
| Linux em ARM (Raspberry Pi, por exemplo) | em ARM de 64 bits o `vigia-instalar` baixa a versão certa (Chrome 153 ou mais novo; ainda não testamos numa máquina ARM). Em ARM de 32 bits, instale o Chromium da distribuição e passe o caminho em `binario=` |
| `NoSuchElementException` logo depois do `get()` | a página monta o conteúdo com JavaScript: use `timeout=10` ou um localizador. Num iframe, use `nav.frame_locator(...)` |
| `StrictModeViolation` | escolha um com `.first`, `.nth(i)`, `.filter(...)` ou `exact=True` |
| Espera longa demais antes do erro | os tempos são em segundos, não em milissegundos |
| A aba que o clique abriu não aparece em `nav.tabs` | abra dentro de `with nav.expect_page() as info:` e use `info.value` |
| O login salvo não volta | `save_storage_state()` guarda todos os cookies, mas o `localStorage` só dos sites abertos nas abas do contexto na hora; para guardar tudo, use `Navegador(perfil="pasta")` |
| `wait_for_network_idle()` volta cedo demais | ele só conta as requisições depois da primeira chamada: chame uma vez antes do `get()` |

Ainda com problema? Abra uma [issue](https://github.com/newvir/Vigia-Browser/issues) com a mensagem completa, o sistema e a
versão (`python -c "import vigia; print(vigia.__version__)"`).

## Firefox e WebKit

Ficaram de fora de propósito. O Firefox não aceita mais o protocolo do Chrome (CDP); ele usa o WebDriver BiDi, então
seria escrever um segundo motor inteiro para a biblioteca, e o motor leve deste projeto é o headless-shell do Chrome.
O WebKit só dá para automatizar com as versões modificadas que o Playwright mantém. Se precisar desses navegadores,
o Playwright é a melhor escolha.

## O que muda em relação ao Selenium

- Desde a 0.4.1 o padrão é o preset "seguro": sandbox ligado e um processo por aba (o Chrome decide). O isolamento de sites depende do navegador: o Chrome completo põe um iframe de outro site num processo separado, e o chrome-headless-shell, não. Para páginas em que você não confia, prefira o Chrome completo (`binario="..."`).
- `route()` e `block_urls()` não são barreira de segurança: sob carga extrema (fila cheia, prazo do handler vencido), a requisição pode passar. Para impedir mesmo um acesso, use um proxy ou o firewall.
- `set_extra_headers()` vale para todos os sites que a página chamar, inclusive anúncios e CDNs. Não use para `Authorization`: prefira `authenticate(u, s, origem=...)`, ou `nav.http` com `headers=`.
- O preset "leve" é opcional: no Linux roda **sem o sandbox**; nos dois sistemas desliga o isolamento de sites, junta rede e GPU no processo principal e põe todas as abas num processo só (uma aba travada derruba as outras). Use só em sites em que você confia.
- Como root no Linux, o Chrome só abre sem o sandbox mesmo no "seguro"; o Vigia avisa com um `RuntimeWarning`.
- `execute_script` dentro de um iframe roda num "mundo isolado": vê o DOM do iframe, mas não as variáveis JS da página.
- No preset "leve", todas as abas dividem um processo de renderização (`--renderer-process-limit=1`): se uma travar, as
  outras vão junto. O "seguro" (o padrão) usa o comportamento normal do Chrome, com processos separados por aba;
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
python tests/test_regressao_054.py --chrome CAMINHO   # correções de cada versão: test_regressao_041 a 054
python tests/test_060_docs.py --chrome CAMINHO        # confere esta documentação contra o código
python tests/rodar_todos.py --chrome CAMINHO --chrome-completo CHROME_COM_JANELA --saida logs   # todos os funcionais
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
