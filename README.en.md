# Vigia

**Fast, lightweight browser automation for Python.** Vigia drives Chrome directly, without chromedriver,
using the commands you already know from Selenium plus the features of Puppeteer and Playwright.

[Português](https://github.com/newvir/Vigia-Browser/blob/main/README.md) · [English](https://github.com/newvir/Vigia-Browser/blob/main/README.en.md) · [Español](https://github.com/newvir/Vigia-Browser/blob/main/README.es.md) · [Full reference (Portuguese)](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md)

## Why

| | RAM, idle | Peak on a heavy page | Start | Click | Find and read text |
|---|---|---|---|---|---|
| **Vigia** (default, "seguro" preset) | **159 MB** | **327 MB** | **0.08 s** | **5.3 ms** | 2.6 ms |
| Vigia, preset "leve" | 137 MB | 269 MB | 0.10 s | 6.6 ms | 3.2 ms |
| chromedp | 304 MB | 465 MB | 0.30 s | 7.5 ms | **2.3 ms** |
| Playwright | 294 MB | 466 MB | 0.43 s | 36.9 ms | 2.5 ms |
| Puppeteer | 312 MB | 477 MB | 0.25 s | 33.0 ms | 6.9 ms |
| Selenium | 310 MB | 478 MB | 0.45 s | 76.3 ms | 21.8 ms |
| SeleniumBase | 342 MB | 523 MB | 0.43 s | 112.7 ms | 46.2 ms |
| DrissionPage | 389 MB | 547 MB | 0.56 s | 264.9 ms | 9.7 ms |
| Helium | 364 MB | 534 MB | 0.62 s | 349.2 ms | 82.0 ms |

Median of 10 runs on the same machine (Linux, 4 cores, 16 GB, Chrome 159), each library with the browser it uses by default. The spread, the other numbers and the script to measure on your own machine are in [benchmarks/](https://github.com/newvir/Vigia-Browser/tree/main/benchmarks). Cypress was not measured.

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
- **Windows:** tested. The full test suite passes on GitHub Actions and on a real Windows machine.
- **Browsers:** Chrome and Chromium. Edge should work but is untested. Firefox and Safari are not supported.

## Good to know

- The default is `preset="seguro"` (safe): it keeps Chrome's sandbox and site isolation, with one process per tab.
- `preset="leve"` (light) uses less memory, but turns off site isolation, puts every tab in one process and, on Linux, removes the sandbox. Use it only on sites you trust.
- `limite_renderizadores=N` sets how many renderer processes Chrome may open.
- Requires Python 3.10 or newer.
- Vigia is for Chrome. If you need Firefox or Safari, Playwright is the better choice.

Every method and option is described in the [full reference](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md) (in Portuguese).

## License

MIT. Free to use, modify and distribute, including in commercial projects. See [LICENSE](https://github.com/newvir/Vigia-Browser/blob/main/LICENSE). Copyright (c) 2026 Newvir.
