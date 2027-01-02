# Vigia

**Automatización de navegador en Python, ligera y rápida.** Vigia controla Chrome directamente, sin chromedriver,
con los comandos que ya conoces de Selenium y las funciones de Puppeteer y Playwright.

[Português](https://github.com/newvir/Vigia-Browser/blob/main/README.md) · [English](https://github.com/newvir/Vigia-Browser/blob/main/README.en.md) · [Español](https://github.com/newvir/Vigia-Browser/blob/main/README.es.md) · [Referencia completa (en portugués)](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md) · [Sitio web](https://newvir.github.io/Vigia-Browser/)

## Por qué usarlo

| | RAM en reposo | Pico en una página pesada | Abrir | Clic | Encontrar y leer texto |
|---|---|---|---|---|---|
| **Vigia** (predeterminado, preset "seguro") | 163 MB | 332 MB | **0,08 s** | **4,1 ms** | **1,2 ms** |
| Vigia, preset "leve" | **142 MB** | **283 MB** | **0,08 s** | 4,2 ms | 1,4 ms |
| chromedp | 154 MB | 318 MB | 0,09 s | 5,1 ms | 1,6 ms |
| Selenium | 191 MB | 345 MB | 0,23 s | 61,6 ms | 17,4 ms |
| SeleniumBase | 224 MB | 389 MB | 0,37 s | 80,9 ms | 35,5 ms |
| Puppeteer | 230 MB | 391 MB | 0,10 s | 16,8 ms | 4,9 ms |
| Helium | 243 MB | 397 MB | 0,47 s | 316,7 ms | 48,8 ms |
| Playwright | 298 MB | 470 MB | 0,42 s | 33,4 ms | 2,1 ms |

Números del Vigia medidos en la versión 0.5.0, el 24/12/2026. En la 0.5.2 lo medí de nuevo el 25/12: la RAM quedó igual (160 MB en reposo y 332 MB de pico); los tiempos subieron, y encontrar y leer texto subió más que en chromedp (2,5 frente a 2,2 ms). La 0.6.0 todavía no se midió. Todas las bibliotecas en el mismo navegador (chrome-headless-shell 159), mediana de 10 ejecuciones en la misma máquina (Linux, 4 núcleos, 16 GB). DrissionPage no funciona con el headless-shell y Cypress todavía no se midió. Con cada biblioteca en su navegador por defecto, Vigia usa 163 MB en reposo y 4,1 ms por clic, y las que usan el Chrome completo usan entre 390 y 475 MB. La variación, el modo por defecto, la prueba de 10.000 navegaciones y el script para medir en tu máquina están en [benchmarks/](https://github.com/newvir/Vigia-Browser/tree/main/benchmarks).

## Instalar

```
pip install vigia-browser
vigia-instalar
```

El segundo comando descarga un Chrome reducido (chrome-headless-shell) solo para Vigia. Si ya tienes Chrome, Chromium o, en Windows, Edge, puedes saltarte ese paso: usa el que esté instalado.

Con muchos eventos (consola, red), `pip install vigia-browser[rapido]` instala orjson, que lee los mensajes de Chrome unas 3 veces más rápido. Es opcional.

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

- **Localizadores:** `nav.get_by_role("button", name="Entrar").click()`, `get_by_label`, `get_by_text` y otros, que esperan a que el elemento esté listo antes de actuar. `expect(...)` reintenta hasta que la comprobación pasa.
- **Contextos:** `nav.new_context()` abre varias cuentas aisladas en el mismo Chrome, cada una con sus pestañas, cookies y proxy.
- **HTTP con la sesión:** inicia sesión en la página y usa `nav.http.get(url).json()` o `nav.http.download(url, "carpeta/")` sin abrir pestaña.
- **Extracción:** `nav.extract_all(".noticia", {"titulo": "h2", "link": "a@href"})` devuelve una lista de diccionarios, o de objetos Pydantic o dataclass.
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

`get`, `find_element`, `click`, `send_keys`, `execute_script`, `title` y casi todo lo demás tienen el mismo nombre. Lo que cambia está en la [referencia](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md#do-selenium) (en portugués).

## Más ejemplos

```python
# Simular la respuesta de una API
nav.route("*/api/productos", lambda req: req.fulfill(body='[]', content_type="application/json"))

# Guardar el inicio de sesión y volver a abrir después
nav.save_storage_state("sesion.json")
nav2 = Navegador()
nav2.load_storage_state("sesion.json")
nav2.get("https://sitio.com")   # ya conectado

# Móvil
nav.emulate_device("iPhone 13")
```

```python
# Inicia sesión en la página y luego llama a la API con la misma sesión
from vigia import Navegador, expect

with Navegador() as nav:
    nav.get("https://sitio.com/login")
    nav.get_by_label("Correo").fill("yo@ejemplo.com")
    nav.get_by_label("Contraseña").fill("...")
    nav.get_by_role("button", name="Entrar").click()
    expect(nav.get_by_text("Bienvenido")).to_be_visible()
    noticias = nav.http.get("https://sitio.com/api/noticias").json()

    # Dos cuentas a la vez, sin mezclar cookies
    cuenta2 = nav.new_context()
    pestana = cuenta2.new_page("https://sitio.com/login")
```

```python
# pytest
def test_busqueda(aba):
    aba.get("https://www.wikipedia.org")
    assert "Wikipedia" in aba.title
```

## Si algo sale mal

- **`Chrome não encontrado` (no se encontró Chrome):** ejecuta `vigia-instalar`.
- **Falta una biblioteca (`libnss3.so`...) en Linux o Docker:** la [referencia](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md#docker) tiene la lista y un Dockerfile.
- **No se encuentra el elemento:** `find_element` no espera por sí solo. Pasa `timeout=10` o usa un localizador (`get_by_role`, `locator`).
- **La espera parece no terminar:** los tiempos son en segundos, no en milisegundos.

Más casos, la tabla de excepciones y todos los tiempos por defecto: [Problemas comuns](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md#problemas-comuns) (en portugués).

## Sistemas y navegadores

- **Linux:** probado (495 pruebas pasan, más las 36 de carga y fallos). WebGL viene desactivado para gastar menos; actívelo con `extra_flags=["--enable-unsafe-swiftshader"]`.
- **Windows:** probado. Las pruebas completas pasan en GitHub Actions y en una máquina Windows real.
- **Navegadores:** Chrome y Chromium. Edge debería funcionar, pero no fue probado. Firefox y Safari no son compatibles.

## Bueno saber

- El modo por defecto es `preset="seguro"`: mantiene el sandbox de Chrome, con un proceso por pestaña. El Chrome completo también pone cada iframe de otro sitio en un proceso separado; chrome-headless-shell, no. Para páginas en las que no confías, prefiere el Chrome completo (`binario="..."`).
- `preset="leve"` gasta menos memoria, pero desactiva el aislamiento de sitios, pone todas las pestañas en un solo proceso y, en Linux, quita el sandbox. Úsalo solo en sitios de confianza.
- `route()` y `block_urls()` sirven para pruebas y para ahorrar red, no como barrera de seguridad: con carga extrema, una petición puede pasar.
- `set_extra_headers()` envía las cabeceras a todos los sitios que llame la página. No pongas `Authorization` ahí; para un solo sitio, usa `authenticate(usuario, clave, origem=...)`.
- `limite_renderizadores=N` define cuántos procesos de renderizado puede abrir Chrome.
- Requiere Python 3.10 o más reciente.
- Vigia es para Chrome. Si necesitas Firefox o Safari, Playwright es la mejor opción.
- `tests/ultimate` tiene 36 pruebas de carga, fallos y seguridad, con informe en HTML: `python tests/ultimate/rodar.py --chrome RUTA`.

Cada método y opción está en la [referencia completa](https://github.com/newvir/Vigia-Browser/blob/main/docs/referencia.md) (en portugués).

## Licencia

MIT. Puedes usarlo, modificarlo y distribuirlo, incluso en proyectos comerciales. Mira el archivo [LICENSE](https://github.com/newvir/Vigia-Browser/blob/main/LICENSE). Copyright (c) 2026 Newvir. La lista pública de sufijos en `vigia/sufixos_publicos.dat.gz` es de Mozilla (publicsuffix.org), bajo la licencia MPL 2.0.
