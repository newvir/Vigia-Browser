# Vigia

**Automação de navegador em Python, leve e rápida.** O Vigia controla o Chrome direto, sem chromedriver,
com os comandos que você já conhece do Selenium e os recursos do Puppeteer e do Playwright.

[Português](https://github.com/newvir/Vigia-Browser/blob/main/README.md) · [English](https://github.com/newvir/Vigia-Browser/blob/main/README.en.md) · [Español](https://github.com/newvir/Vigia-Browser/blob/main/README.es.md) · [Referência completa](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md)

## Por que usar

| | Selenium + Chrome | **Vigia** |
|---|---|---|
| RAM com o navegador parado | 408 MB | **146 MB** |
| RAM no pico de uma página pesada | 582 MB | **274 MB** |
| Clicar num elemento | 53 ms | **3,9 ms** |
| Achar um elemento e ler o texto | 14 ms | **1,7 ms** |
| Abrir o navegador | 0,45 s | **0,20 s** |

Medido no Linux (4 núcleos, 16 GB), Chrome 159, mediana de 3 rodadas.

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
- **Windows:** preparado. O instalador e as flags foram conferidos; os testes completos rodam pelo GitHub Actions do repositório.
- **Navegadores:** Chrome e Chromium. O Edge deve funcionar, mas não foi testado. Firefox e Safari não são suportados.

## Bom saber

- No Linux, o modo padrão (`preset="leve"`) roda o Chrome sem o sandbox para gastar menos memória. Para sites em que você não confia, use `Navegador(preset="seguro")`.
- O Vigia é para o Chrome. Se você precisa de Firefox ou Safari, o Playwright é a melhor escolha.

Tudo em detalhe, com cada método e opção: [docs/referencia.md](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md).

## Licença

MIT. Pode usar, modificar e distribuir, inclusive em projetos comerciais. Veja o arquivo [LICENSE](https://github.com/newvir/Vigia-Browser/blob/main/LICENSE). Copyright (c) 2026 Newvir.
