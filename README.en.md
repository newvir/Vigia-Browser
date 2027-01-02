# Vigia

**Fast, lightweight browser automation for Python.** Vigia drives Chrome directly, without chromedriver,
using the commands you already know from Selenium plus the features of Puppeteer and Playwright.

[Português](https://github.com/newvir/Vigia-Browser/blob/main/README.md) · [English](https://github.com/newvir/Vigia-Browser/blob/main/README.en.md) · [Español](https://github.com/newvir/Vigia-Browser/blob/main/README.es.md) · [Full reference (Portuguese)](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md) · [Website](https://newvir.github.io/Vigia-Browser/)

## Why

| | RAM, idle | Peak on a heavy page | Start | Click | Find and read text |
|---|---|---|---|---|---|
| **Vigia** (default, "seguro" preset) | 163 MB | 332 MB | **0.08 s** | **4.1 ms** | **1.2 ms** |
| Vigia, preset "leve" | **142 MB** | **283 MB** | **0.08 s** | 4.2 ms | 1.4 ms |
| chromedp | 154 MB | 318 MB | 0.09 s | 5.1 ms | 1.6 ms |
| Selenium | 191 MB | 345 MB | 0.23 s | 61.6 ms | 17.4 ms |
| SeleniumBase | 224 MB | 389 MB | 0.37 s | 80.9 ms | 35.5 ms |
| Puppeteer | 230 MB | 391 MB | 0.10 s | 16.8 ms | 4.9 ms |
| Helium | 243 MB | 397 MB | 0.47 s | 316.7 ms | 48.8 ms |
| Playwright | 298 MB | 470 MB | 0.42 s | 33.4 ms | 2.1 ms |

Vigia numbers measured on version 0.5.0, on 12/24/2026. I measured 0.5.2 again on 12/25: RAM stayed the same (160 MB idle, 332 MB peak); timings went up, and finding and reading text rose more than in chromedp (2.5 vs 2.2 ms). 0.6.0 has not been measured yet. Every library on the same browser (chrome-headless-shell 159), median of 10 runs on the same machine (Linux, 4 cores, 16 GB). DrissionPage does not run on the headless shell and Cypress has not been measured yet. With each library on its default browser, Vigia uses 163 MB idle and 4.1 ms per click, and the ones on full Chrome use 390 to 475 MB. The spread, the default mode, the 10,000-navigation test and the script to measure on your own machine are in [benchmarks/](https://github.com/newvir/Vigia-Browser/tree/main/benchmarks).

## Install

```
pip install vigia-browser
vigia-instalar
```

The second command downloads a slim Chrome (chrome-headless-shell) just for Vigia. If you already have Chrome, Chromium or, on Windows, Edge, you can skip it: Vigia uses what is installed.

With lots of events (console, network), `pip install vigia-browser[rapido]` installs orjson, which reads Chrome's messages about 3 times faster. It's optional.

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

- **Locators:** `nav.get_by_role("button", name="Sign in").click()`, `get_by_label`, `get_by_text` and more, which wait for the element to be ready before acting. `expect(...)` retries until the check passes.
- **Contexts:** `nav.new_context()` runs several isolated accounts in the same Chrome, each with its own tabs, cookies and proxy.
- **HTTP with the session:** sign in through the page, then use `nav.http.get(url).json()` or `nav.http.download(url, "folder/")` without opening a tab.
- **Extraction:** `nav.extract_all(".news", {"title": "h2", "link": "a@href"})` returns a list of dicts, or of Pydantic or dataclass objects.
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

`get`, `find_element`, `click`, `send_keys`, `execute_script`, `title` and almost everything else keep the same names. The differences are in the [reference](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md#do-selenium) (in Portuguese).

## More examples

```python
# Mock an API response
nav.route("*/api/products", lambda req: req.fulfill(body='[]', content_type="application/json"))

# Save the login and reopen later
nav.save_storage_state("session.json")
nav2 = Navegador()
nav2.load_storage_state("session.json")
nav2.get("https://site.com")   # already signed in

# Mobile
nav.emulate_device("iPhone 13")
```

```python
# Sign in through the page, then call the API directly with the same session
from vigia import Navegador, expect

with Navegador() as nav:
    nav.get("https://site.com/login")
    nav.get_by_label("Email").fill("me@example.com")
    nav.get_by_label("Password").fill("...")
    nav.get_by_role("button", name="Sign in").click()
    expect(nav.get_by_text("Welcome")).to_be_visible()
    news = nav.http.get("https://site.com/api/news").json()

    # Two accounts at once, without mixing cookies
    account2 = nav.new_context()
    tab = account2.new_page("https://site.com/login")
```

```python
# pytest
def test_search(aba):
    aba.get("https://www.wikipedia.org")
    assert "Wikipedia" in aba.title
```

## If something goes wrong

- **`Chrome não encontrado` (Chrome not found):** run `vigia-instalar`.
- **A library is missing (`libnss3.so`...) on Linux or Docker:** the [reference](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md#docker) has the list and a Dockerfile.
- **An element is not found:** `find_element` does not wait on its own. Pass `timeout=10` or use a locator (`get_by_role`, `locator`).
- **A wait seems to never end:** timeouts are in seconds, not milliseconds.

More cases, the exception table and every default timeout: [Problemas comuns](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md#problemas-comuns) (in Portuguese).

## Platforms and browsers

- **Linux:** tested (496 tests pass, plus the 36 load and failure tests). WebGL is off by default to save resources; turn it on with `extra_flags=["--enable-unsafe-swiftshader"]`.
- **Windows:** tested. The full test suite passes on GitHub Actions and on a real Windows machine.
- **Browsers:** Chrome and Chromium. Edge should work but is untested. Firefox and Safari are not supported.

## Good to know

- The default is `preset="seguro"` (safe): it keeps Chrome's sandbox, with one process per tab. Full Chrome also puts each iframe from another site in a separate process; chrome-headless-shell does not. For pages you don't trust, prefer full Chrome (`binario="..."`).
- `preset="leve"` (light) uses less memory, but turns off site isolation, puts every tab in one process and, on Linux, removes the sandbox. Use it only on sites you trust.
- `route()` and `block_urls()` are for testing and saving bandwidth, not a security barrier: under extreme load a request can get through.
- `set_extra_headers()` sends the headers to every site the page calls. Do not put `Authorization` in it; for a single site, use `authenticate(user, password, origem=...)`.
- `limite_renderizadores=N` sets how many renderer processes Chrome may open.
- Requires Python 3.10 or newer.
- Vigia is for Chrome. If you need Firefox or Safari, Playwright is the better choice.
- `tests/ultimate` has 36 load, failure and security tests with an HTML report: `python tests/ultimate/rodar.py --chrome PATH`.

Every method and option is described in the [full reference](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md) (in Portuguese).

## License

MIT. Free to use, modify and distribute, including in commercial projects. See [LICENSE](https://github.com/newvir/Vigia-Browser/blob/main/LICENSE). Copyright (c) 2026 Newvir. The public suffix list in `vigia/sufixos_publicos.dat.gz` comes from Mozilla (publicsuffix.org) under the MPL 2.0.
