# Vigia

**Automatización de navegador en Python, ligera y rápida.** Vigia controla Chrome directamente, sin chromedriver,
con los comandos que ya conoces de Selenium y las funciones de Puppeteer y Playwright.

[Português](https://github.com/newvir/Vigia-Browser/blob/main/README.md) · [English](https://github.com/newvir/Vigia-Browser/blob/main/README.en.md) · [Español](https://github.com/newvir/Vigia-Browser/blob/main/README.es.md) · [Referencia completa (en portugués)](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md)

## Por qué usarlo

| | Selenium + Chrome | **Vigia** |
|---|---|---|
| RAM con el navegador en reposo | 408 MB | **146 MB** |
| RAM en el pico de una página pesada | 582 MB | **274 MB** |
| Hacer clic en un elemento | 53 ms | **3,9 ms** |
| Encontrar un elemento y leer su texto | 14 ms | **1,7 ms** |
| Abrir el navegador | 0,45 s | **0,20 s** |

Medido en Linux (4 núcleos, 16 GB), Chrome 159, mediana de 3 ejecuciones.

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
- **Windows:** preparado. El instalador y las flags fueron revisados; las pruebas completas corren en GitHub Actions del repositorio.
- **Navegadores:** Chrome y Chromium. Edge debería funcionar, pero no fue probado. Firefox y Safari no son compatibles.

## Bueno saber

- En Linux, el modo por defecto (`preset="leve"`) ejecuta Chrome sin su sandbox de seguridad para gastar menos memoria. Para sitios en los que no confías, usa `Navegador(preset="seguro")`.
- Vigia es para Chrome. Si necesitas Firefox o Safari, Playwright es la mejor opción.

Cada método y opción está en la [referencia completa](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md) (en portugués).

## Licencia

MIT. Puedes usarlo, modificarlo y distribuirlo, incluso en proyectos comerciales. Mira el archivo [LICENSE](https://github.com/newvir/Vigia-Browser/blob/main/LICENSE). Copyright (c) 2026 Newvir.
