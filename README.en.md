# Vigia

**Fast, lightweight browser automation for Python.** Vigia drives Chrome directly, without chromedriver,
using the commands you already know from Selenium plus the features of Puppeteer and Playwright.

[Português](https://github.com/newvir/Vigia-Browser/blob/main/README.md) · [English](https://github.com/newvir/Vigia-Browser/blob/main/README.en.md) · [Español](https://github.com/newvir/Vigia-Browser/blob/main/README.es.md) · [Full reference (Portuguese)](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md)

## Why

| | Selenium + Chrome | **Vigia** |
|---|---|---|
| RAM, browser idle | 408 MB | **146 MB** |
| RAM, peak on a heavy page | 582 MB | **274 MB** |
| Click an element | 53 ms | **3.9 ms** |
| Find an element and read its text | 14 ms | **1.7 ms** |
| Start the browser | 0.45 s | **0.20 s** |

Measured on Linux (4 cores, 16 GB), Chrome 159, median of 3 runs.

## Install

```
pip install vigia-browser
vigia-instalar
```

The second command downloads a slim Chrome (chrome-headless-shell) just for Vigia. If you already have Chrome or Edge, it uses that.

## First script

```python
from vigia import Navegador, By, Keys

with Navegador() as nav:              # Navegador = browser
    nav.get("https://www.wikipedia.org")
    search = nav.find_element(By.NAME, "search", timeout=10)
    search.fill("Python")
    search.send_keys(Keys.ENTER)
    nav.wait_load()
    print(nav.title)
    nav.save_screenshot("result.png")
```

## What it does

- **Everything Selenium does:** find, click, type, JavaScript, screenshots, PDF, cookies, iframes, alerts, tabs, downloads and uploads.
- **Full interaction:** drag and drop, hover, double click, right click, keyboard shortcuts and shadow DOM.
- **Network:** intercept and mock responses, block ads and images, record and replay HAR, authenticated proxies.
- **Emulation:** mobile devices, geolocation, time zone, locale, dark mode and slow networks.
- **Sessions:** save a login to a file and reopen already signed in, or use isolated incognito tabs.
- **Recorder:** `vigia-gravar https://site.com` opens Chrome and writes the script while you browse.
- **Async:** `from vigia.aio import iniciar` to drive many tabs at once.
- **pytest:** the `aba` fixture gives each test a clean tab and saves a screenshot when a test fails.

## Coming from Selenium

| Selenium | Vigia |
|---|---|
| `webdriver.Chrome()` | `Navegador()` |
| `WebDriverWait(d, 10).until(...)` | `find_element(..., timeout=10)` or `wait_visible(...)` |
| `Select(el).select_by_value("x")` | `el.select_option(value="x")` |
| `ActionChains(d).drag_and_drop(a, b)` | `a.drag_to(b)` |
| `switch_to.frame(el)` | `f = nav.frame(el)` |
| `switch_to.alert.accept()` | `nav.accept_alert()` |

`get`, `find_element`, `click`, `send_keys`, `execute_script`, `title` and the rest keep the same names.

## More examples

```python
# Mock an API response
nav.route("*/api/products", lambda req: req.fulfill(body='[]', content_type="application/json"))

# Save the login and reopen later
nav.save_storage_state("session.json")
Navegador().load_storage_state("session.json")

# Mobile
nav.emulate_device("iPhone 13")
```

```python
# pytest
def test_search(aba):
    aba.get("https://www.wikipedia.org")
    assert "Wikipedia" in aba.title
```

## Platforms and browsers

- **Linux:** tested (77 of 78 tests pass; only WebGL fails, because the slim Chrome has none).
- **Windows:** supported. The installer and flags were checked; the full test suite runs on the repository's GitHub Actions.
- **Browsers:** Chrome and Chromium. Edge should work but is untested. Firefox and Safari are not supported.

## Good to know

- On Linux the default mode (`preset="leve"`) runs Chrome without its security sandbox to save memory. For sites you don't trust, use `Navegador(preset="seguro")`.
- Vigia is for Chrome. If you need Firefox or Safari, Playwright is the better choice.

Every method and option is described in the [full reference](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md) (in Portuguese).

## License

MIT. Free to use, modify and distribute, including in commercial projects. See [LICENSE](https://github.com/newvir/Vigia-Browser/blob/main/LICENSE). Copyright (c) 2026 Newvir.
