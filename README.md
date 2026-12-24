# Vigia

**Automação de navegador em Python, leve e rápida.** O Vigia controla o Chrome direto, sem chromedriver,
com os comandos que você já conhece do Selenium e os recursos do Puppeteer e do Playwright.

[Português](https://github.com/newvir/Vigia-Browser/blob/main/README.md) · [English](https://github.com/newvir/Vigia-Browser/blob/main/README.en.md) · [Español](https://github.com/newvir/Vigia-Browser/blob/main/README.es.md) · [Referência completa](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md)

## Por que usar

| | RAM parado | Pico numa página pesada | Abrir | Clicar | Achar e ler texto |
|---|---|---|---|---|---|
| **Vigia** (padrão, preset "seguro") | **159 MB** | **327 MB** | **0,08 s** | **5,3 ms** | 2,6 ms |
| Vigia, preset "leve" | 137 MB | 269 MB | 0,10 s | 6,6 ms | 3,2 ms |
| chromedp | 304 MB | 465 MB | 0,30 s | 7,5 ms | **2,3 ms** |
| Playwright | 294 MB | 466 MB | 0,43 s | 36,9 ms | 2,5 ms |
| Puppeteer | 312 MB | 477 MB | 0,25 s | 33,0 ms | 6,9 ms |
| Selenium | 310 MB | 478 MB | 0,45 s | 76,3 ms | 21,8 ms |
| SeleniumBase | 342 MB | 523 MB | 0,43 s | 112,7 ms | 46,2 ms |
| DrissionPage | 389 MB | 547 MB | 0,56 s | 264,9 ms | 9,7 ms |
| Helium | 364 MB | 534 MB | 0,62 s | 349,2 ms | 82,0 ms |

Mediana de 10 rodadas na mesma máquina (Linux, 4 núcleos, 16 GB, Chrome 159), cada biblioteca com o navegador que usa por padrão. A variação, os outros números e o script para medir na sua máquina estão em [benchmarks/](https://github.com/newvir/Vigia-Browser/tree/main/benchmarks). O Cypress não foi medido.

## Instalar

```
pip install vigia-browser
vigia-instalar
```

O segundo comando baixa um Chrome enxuto (o chrome-headless-shell) só para o Vigia. Se você já tem Chrome ou Edge, ele usa o que estiver instalado.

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

`get`, `find_element`, `click`, `send_keys`, `execute_script`, `title` e o resto têm o mesmo nome.

## Mais exemplos

```python
# Simular a resposta de uma API
nav.route("*/api/produtos", lambda req: req.fulfill(body='[]', content_type="application/json"))

# Salvar o login e reabrir depois
nav.save_storage_state("sessao.json")
Navegador().load_storage_state("sessao.json")

# Celular
nav.emulate_device("iPhone 13")
```

```python
# pytest
def test_busca(aba):
    aba.get("https://www.wikipedia.org")
    assert "Wikipedia" in aba.title
```

## Sistemas e navegadores

- **Linux:** testado (77 de 78 testes; só o WebGL falha, porque o Chrome enxuto não tem).
- **Windows:** testado. Os testes completos passam no GitHub Actions e numa máquina Windows de verdade.
- **Navegadores:** Chrome e Chromium. O Edge deve funcionar, mas não foi testado. Firefox e Safari não são suportados.

## Bom saber

- O modo padrão é o `preset="seguro"`: mantém o sandbox e o isolamento de sites do Chrome, com um processo por aba.
- O `preset="leve"` gasta menos memória, mas desliga o isolamento de sites, coloca todas as abas num processo só e, no Linux, tira o sandbox. Use só em sites em que você confia.
- `limite_renderizadores=N` escolhe quantos processos de renderização o Chrome pode abrir.
- Requer Python 3.10 ou mais novo.
- O Vigia é para o Chrome. Se você precisa de Firefox ou Safari, o Playwright é a melhor escolha.

Tudo em detalhe, com cada método e opção: [docs/referencia.md](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md).

## Licença

MIT. Pode usar, modificar e distribuir, inclusive em projetos comerciais. Veja o arquivo [LICENSE](https://github.com/newvir/Vigia-Browser/blob/main/LICENSE). Copyright (c) 2026 Newvir.
