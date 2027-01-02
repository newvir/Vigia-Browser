# Vigia

**Automação de navegador em Python, leve e rápida.** O Vigia controla o Chrome direto, sem chromedriver,
com os comandos que você já conhece do Selenium e os recursos do Puppeteer e do Playwright.

[Português](https://github.com/newvir/Vigia-Browser/blob/main/README.md) · [English](https://github.com/newvir/Vigia-Browser/blob/main/README.en.md) · [Español](https://github.com/newvir/Vigia-Browser/blob/main/README.es.md) · [Referência completa](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md) · [Site](https://newvir.github.io/Vigia-Browser/)

## Por que usar

| | RAM parado | Pico numa página pesada | Abrir | Clicar | Achar e ler texto |
|---|---|---|---|---|---|
| **Vigia** (padrão, preset "seguro") | 163 MB | 332 MB | **0,08 s** | **4,1 ms** | **1,2 ms** |
| Vigia, preset "leve" | **142 MB** | **283 MB** | **0,08 s** | 4,2 ms | 1,4 ms |
| chromedp | 154 MB | 318 MB | 0,09 s | 5,1 ms | 1,6 ms |
| Selenium | 191 MB | 345 MB | 0,23 s | 61,6 ms | 17,4 ms |
| SeleniumBase | 224 MB | 389 MB | 0,37 s | 80,9 ms | 35,5 ms |
| Puppeteer | 230 MB | 391 MB | 0,10 s | 16,8 ms | 4,9 ms |
| Helium | 243 MB | 397 MB | 0,47 s | 316,7 ms | 48,8 ms |
| Playwright | 298 MB | 470 MB | 0,42 s | 33,4 ms | 2,1 ms |

Números do Vigia medidos na versão 0.5.0, em 24/12/2026. Na 0.5.2 medi de novo em 25/12: a RAM ficou igual (160 MB parado e 332 MB de pico); os tempos subiram, e achar e ler texto subiu mais que no chromedp (2,5 contra 2,2 ms). A 0.6.0 ainda não foi medida. Todas as bibliotecas no mesmo navegador (o chrome-headless-shell 159), mediana de 10 rodadas na mesma máquina (Linux, 4 núcleos, 16 GB). O DrissionPage não roda no headless-shell e o Cypress ainda não foi medido. Com cada biblioteca no navegador que usa por padrão, o Vigia fica em 163 MB parado e 4,1 ms por clique, e as que usam o Chrome completo ficam entre 390 e 475 MB. A variação, o modo padrão, o teste de 10.000 navegações e o script para medir na sua máquina estão em [benchmarks/](https://github.com/newvir/Vigia-Browser/tree/main/benchmarks).

## Instalar

```
pip install vigia-browser
vigia-instalar
```

O segundo comando baixa um Chrome enxuto (o chrome-headless-shell) só para o Vigia. Se você já tem Chrome, Chromium ou, no Windows, Edge, pode pular esse passo: ele usa o que estiver instalado.

Com muitos eventos (console, rede), `pip install vigia-browser[rapido]` instala o orjson, que lê as mensagens do Chrome cerca de 3 vezes mais rápido. É opcional.

## Primeiro script

```python
from vigia import Navegador, By, Keys

with Navegador() as nav:
    nav.get("https://www.wikipedia.org")
    busca = nav.find_element(By.NAME, "search", timeout=10)
    busca.fill("Python")
    busca.send_keys(Keys.ENTER)
    nav.wait_load()
    print(nav.title)
    nav.save_screenshot("resultado.png")
```

## O que ele faz

- **Localizadores:** `nav.get_by_role("button", name="Entrar").click()`, `get_by_label`, `get_by_text` e outros, que esperam o elemento ficar pronto antes de agir. `expect(...)` confere repetindo até passar.
- **Contextos:** `nav.new_context()` abre várias contas isoladas no mesmo Chrome, cada uma com várias abas, cookies e proxy próprios.
- **HTTP com a sessão:** faça login pela página e use `nav.http.get(url).json()` ou `nav.http.download(url, "pasta/")` sem abrir aba.
- **Extração:** `nav.extract_all(".noticia", {"titulo": "h2", "link": "a@href"})` devolve uma lista de dicionários, ou de objetos Pydantic ou dataclass.
- **Tudo do Selenium:** achar, clicar, digitar, JavaScript, screenshot, PDF, cookies, iframes, alertas, abas, downloads e upload.
- **Interação completa:** drag and drop, hover, duplo clique, botão direito, atalhos de teclado e shadow DOM.
- **Rede:** interceptar e simular respostas, bloquear anúncios e imagens, gravar e reproduzir HAR, proxy com senha.
- **Emulação:** celular, GPS, fuso horário, idioma, modo escuro e internet lenta.
- **Sessão:** salve o login num arquivo e reabra já logado, ou use abas anônimas isoladas.
- **Recorder:** `vigia-gravar https://site.com` abre o Chrome e escreve o script enquanto você navega.
- **Assíncrono:** `from vigia.aio import iniciar` para várias abas ao mesmo tempo.
- **pytest:** a fixture `aba` dá uma aba limpa por teste e salva o screenshot quando um teste falha.

## Vindo do Selenium

| Selenium | Vigia |
|---|---|
| `webdriver.Chrome()` | `Navegador()` |
| `WebDriverWait(d, 10).until(...)` | `find_element(..., timeout=10)` ou `wait_visible(...)` |
| `Select(el).select_by_value("x")` | `el.select_option(value="x")` |
| `ActionChains(d).drag_and_drop(a, b)` | `a.drag_to(b)` |
| `switch_to.frame(el)` | `f = nav.frame(el)` |
| `switch_to.alert.accept()` | `nav.accept_alert()` |

`get`, `find_element`, `click`, `send_keys`, `execute_script`, `title` e quase todo o resto têm o mesmo nome. O que muda está na [referência](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md#do-selenium).

## Mais exemplos

```python
# Simular a resposta de uma API
nav.route("*/api/produtos", lambda req: req.fulfill(body='[]', content_type="application/json"))

# Salvar o login e reabrir depois
nav.save_storage_state("sessao.json")
nav2 = Navegador()
nav2.load_storage_state("sessao.json")
nav2.get("https://site.com")   # já logado

# Celular
nav.emulate_device("iPhone 13")
```

```python
# Login pela página, depois a API direto, com a mesma sessão
from vigia import Navegador, expect

with Navegador() as nav:
    nav.get("https://site.com/login")
    nav.get_by_label("E-mail").fill("eu@exemplo.com")
    nav.get_by_label("Senha").fill("...")
    nav.get_by_role("button", name="Entrar").click()
    expect(nav.get_by_text("Bem-vindo")).to_be_visible()
    noticias = nav.http.get("https://site.com/api/noticias").json()

    # Duas contas ao mesmo tempo, sem misturar cookies
    conta2 = nav.new_context()
    aba = conta2.new_page("https://site.com/login")
```

```python
# pytest
def test_busca(aba):
    aba.get("https://www.wikipedia.org")
    assert "Wikipedia" in aba.title
```

## Se algo der errado

- **`Chrome não encontrado`:** rode `vigia-instalar`.
- **Falta uma biblioteca (`libnss3.so`...) no Linux ou no Docker:** a [referência](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md#docker) tem a lista e um Dockerfile.
- **O elemento não é achado:** `find_element` não espera sozinho. Passe `timeout=10` ou use um localizador (`get_by_role`, `locator`).
- **A espera parece não acabar:** os tempos são em segundos, não em milissegundos.

Mais casos, a tabela de exceções e todos os tempos padrão: [Problemas comuns](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md#problemas-comuns).

## Sistemas e navegadores

- **Linux:** testado (495 testes passam, mais os 36 da suíte de carga e falhas). O WebGL vem desligado para gastar menos; ligue com `extra_flags=["--enable-unsafe-swiftshader"]`.
- **Windows:** testado. Os testes completos passam no GitHub Actions e numa máquina Windows de verdade.
- **Navegadores:** Chrome e Chromium. O Edge deve funcionar, mas não foi testado. Firefox e Safari não são suportados.

## Bom saber

- O modo padrão é o `preset="seguro"`: mantém o sandbox do Chrome, com um processo por aba. O Chrome completo também põe cada iframe de outro site num processo separado; o chrome-headless-shell, não. Para páginas em que você não confia, prefira o Chrome completo (`binario="..."`).
- O `preset="leve"` gasta menos memória, mas desliga o isolamento de sites, coloca todas as abas num processo só e, no Linux, tira o sandbox. Use só em sites em que você confia.
- `route()` e `block_urls()` servem para testes e para economizar rede, não como barreira de segurança: sob carga extrema, uma requisição pode passar.
- `set_extra_headers()` manda os cabeçalhos para todos os sites que a página chamar. Não ponha `Authorization` nele; para um site só, use `authenticate(usuario, senha, origem=...)`.
- `limite_renderizadores=N` escolhe quantos processos de renderização o Chrome pode abrir.
- Requer Python 3.10 ou mais novo.
- O Vigia é para o Chrome. Se você precisa de Firefox ou Safari, o Playwright é a melhor escolha.
- `tests/ultimate` tem 36 testes de carga, falhas e segurança, com relatório em HTML: `python tests/ultimate/rodar.py --chrome CAMINHO`.

Tudo em detalhe, com cada método e opção: [docs/referencia.md](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md).

## Licença

MIT. Pode usar, modificar e distribuir, inclusive em projetos comerciais. Veja o arquivo [LICENSE](https://github.com/newvir/Vigia-Browser/blob/main/LICENSE). Copyright (c) 2026 Newvir. A lista pública de sufixos em `vigia/sufixos_publicos.dat.gz` é da Mozilla (publicsuffix.org), sob a licença MPL 2.0.
