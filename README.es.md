# Vigia

**Automatización de navegador en Python, ligera y rápida.** Vigia controla Chrome directamente, sin chromedriver,
con los comandos que ya conoces de Selenium y las funciones de Puppeteer y Playwright.

[Português](https://github.com/newvir/Vigia-Browser/blob/main/README.md) · [English](https://github.com/newvir/Vigia-Browser/blob/main/README.en.md) · [Español](https://github.com/newvir/Vigia-Browser/blob/main/README.es.md) · [Referencia completa (en portugués)](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md)

## Por qué usarlo

| | RAM en reposo | Pico en una página pesada | Abrir | Clic | Encontrar y leer texto |
|---|---|---|---|---|---|
| **Vigia** (predeterminado, preset "seguro") | **159 MB** | **327 MB** | **0,08 s** | **5,3 ms** | 2,6 ms |
| Vigia, preset "leve" | 137 MB | 269 MB | 0,10 s | 6,6 ms | 3,2 ms |
| chromedp | 304 MB | 465 MB | 0,30 s | 7,5 ms | **2,3 ms** |
| Playwright | 294 MB | 466 MB | 0,43 s | 36,9 ms | 2,5 ms |
| Puppeteer | 312 MB | 477 MB | 0,25 s | 33,0 ms | 6,9 ms |
| Selenium | 310 MB | 478 MB | 0,45 s | 76,3 ms | 21,8 ms |
| SeleniumBase | 342 MB | 523 MB | 0,43 s | 112,7 ms | 46,2 ms |
| DrissionPage | 389 MB | 547 MB | 0,56 s | 264,9 ms | 9,7 ms |
| Helium | 364 MB | 534 MB | 0,62 s | 349,2 ms | 82,0 ms |

Mediana de 10 ejecuciones en la misma máquina (Linux, 4 núcleos, 16 GB, Chrome 159), cada biblioteca con el navegador que usa por defecto. La variación, los demás números y el script para medir en tu máquina están en [benchmarks/](https://github.com/newvir/Vigia-Browser/tree/main/benchmarks). Cypress no se midió.

## Instalar

```
pip install vigia-browser
vigia-instalar
```

El segundo comando descarga un Chrome reducido (chrome-headless-shell) solo para Vigia. Si ya tienes Chrome o Edge, usa el que esté instalado.

## Primer script

```python
from vigia import Navegador, By, Keys

with Navegador() as nav:
    nav.get("https://www.wikipedia.org")
    busqueda = nav.find_element(By.NAME, "search", timeout=10)
    busqueda.fill("Python")
    busqueda.send_keys(Keys.ENTER)
    nav.wait_load()
    print(nav.title)
    nav.save_screenshot("resultado.png")
```

## Qué hace

- **Todo lo de Selenium:** encontrar, hacer clic, escribir, JavaScript, capturas, PDF, cookies, iframes, alertas, pestañas, descargas y subida de archivos.
- **Interacción completa:** drag and drop, hover, doble clic, clic derecho, atajos de teclado y shadow DOM.
- **Red:** interceptar y simular respuestas, bloquear anuncios e imágenes, grabar y reproducir HAR, proxy con contraseña.
- **Emulación:** móvil, geolocalización, zona horaria, idioma, modo oscuro e internet lenta.
- **Sesión:** guarda el inicio de sesión en un archivo y vuelve a abrir ya conectado, o usa pestañas de incógnito aisladas.
- **Grabador:** `vigia-gravar https://sitio.com` abre Chrome y escribe el script mientras navegas.
- **Asíncrono:** `from vigia.aio import iniciar` para varias pestañas a la vez.
- **pytest:** la fixture `aba` da una pestaña limpia por prueba y guarda una captura cuando una prueba falla.

## Si vienes de Selenium

| Selenium | Vigia |
|---|---|
| `webdriver.Chrome()` | `Navegador()` |
| `WebDriverWait(d, 10).until(...)` | `find_element(..., timeout=10)` o `wait_visible(...)` |
| `Select(el).select_by_value("x")` | `el.select_option(value="x")` |
| `ActionChains(d).drag_and_drop(a, b)` | `a.drag_to(b)` |
| `switch_to.frame(el)` | `f = nav.frame(el)` |
| `switch_to.alert.accept()` | `nav.accept_alert()` |

`get`, `find_element`, `click`, `send_keys`, `execute_script`, `title` y el resto tienen el mismo nombre.

## Más ejemplos

```python
# Simular la respuesta de una API
nav.route("*/api/productos", lambda req: req.fulfill(body='[]', content_type="application/json"))

# Guardar el inicio de sesión y volver a abrir después
nav.save_storage_state("sesion.json")
Navegador().load_storage_state("sesion.json")

# Móvil
nav.emulate_device("iPhone 13")
```

```python
# pytest
def test_busqueda(aba):
    aba.get("https://www.wikipedia.org")
    assert "Wikipedia" in aba.title
```

## Sistemas y navegadores

- **Linux:** probado (77 de 78 pruebas; solo falla WebGL, porque el Chrome reducido no lo tiene).
- **Windows:** probado. Las pruebas completas pasan en GitHub Actions y en una máquina Windows real.
- **Navegadores:** Chrome y Chromium. Edge debería funcionar, pero no fue probado. Firefox y Safari no son compatibles.

## Bueno saber

- El modo por defecto es `preset="seguro"`: mantiene el sandbox y el aislamiento de sitios de Chrome, con un proceso por pestaña.
- `preset="leve"` gasta menos memoria, pero desactiva el aislamiento de sitios, pone todas las pestañas en un solo proceso y, en Linux, quita el sandbox. Úsalo solo en sitios de confianza.
- `limite_renderizadores=N` define cuántos procesos de renderizado puede abrir Chrome.
- Requiere Python 3.10 o más reciente.
- Vigia es para Chrome. Si necesitas Firefox o Safari, Playwright es la mejor opción.

Cada método y opción está en la [referencia completa](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md) (en portugués).

## Licencia

MIT. Puedes usarlo, modificarlo y distribuirlo, incluso en proyectos comerciales. Mira el archivo [LICENSE](https://github.com/newvir/Vigia-Browser/blob/main/LICENSE). Copyright (c) 2026 Newvir.
