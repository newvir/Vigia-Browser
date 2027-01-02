#!/usr/bin/env python3
"""Testes de regressão da 0.6.0: iframes (também de outro site, com o isolamento de sites ligado), valores que vão e
voltam do JavaScript, busca de elementos e referências velhas.

    python tests/test_060_iframes.py --chrome CAMINHO

Serve para o chrome-headless-shell e para o Chrome completo. O isolamento de sites é ligado com --site-per-process
(no Chrome completo ele já é o padrão); o "outro site" é localhost, e a página de fora é 127.0.0.1.
"""
import argparse, http.server, math, os, struct, sys, threading, time, warnings, zlib

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, ".."))
from vigia import By, CDPError, Navegador  # noqa: E402
from vigia import navegador as _n  # noqa: E402
from vigia.localizador import expect  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)
Stale, Interceptado, ErroJS = _n.StaleElementReferenceException, _n.ElementClickInterceptedException, _n.JavascriptException

ALTO = "<div style='height:1500px'>x</div>"
CONTA = "onclick=\"this.dataset.n=+(this.dataset.n||0)+1\""
PAGINAS = {
    # o iframe fica longe do topo, com borda e padding; o alvo fica longe do topo dentro dele
    "/": "<title>fora</title><input id=ifora>" + ALTO + "<iframe id=f src='http://localhost:PORTA/f' "
         "style='border:5px solid;padding:40px;width:500px;height:300px'></iframe>" + ALTO,
    "/f": "<title>dentro</title><h1>de outro site</h1><div style='height:900px'>x</div>"
          f"<button id=b {CONTA}>vai</button><input id=i onkeydown=\"this.title+=event.key\" onchange=\"window.mudou=1\">"
          "<button id=al onclick=\"alert('oi');this.textContent='fechou'\">alerta</button><input type=file id=arq>"
          "<a id=link href='/f2'>outra</a>"
          f"<iframe id=g src='http://127.0.0.1:PORTA/g' style='border:3px solid;padding:20px'></iframe>"
          "<div style='height:900px'>x</div>",
    "/f2": "<title>dentro2</title><p id=p2>segunda</p>" + f"<button id=b {CONTA}>vai</button>",
    "/g": f"<title>neto</title><p id=p>neto</p><button id=n {CONTA}>n</button><input id=ni>"
          "<div id=host></div><script>host.attachShadow({mode:'open'}).innerHTML='<b class=s>sombra</b>'</script>",
    "/mesmo": ALTO + f"<iframe id=f src='/alvo' style='border:0;padding:60px;width:200px;height:100px'></iframe>"
              "<iframe id=e src='/alvo' style='border:4px solid;padding:10px;width:200px;height:100px;"
              "transform:scale(.5);display:block'></iframe>" + ALTO,
    "/alvo": f"<body style='margin:0'><button id=b {CONTA} style='width:60px;height:24px;border:0;background:#f00'>"
             "</button>",
    "/coberto": "<iframe id=f src='/alvo' style='border:0;width:300px;height:150px'></iframe>"
                "<div id=capa style='position:fixed;inset:0;background:#0008' onclick='this.dataset.n=1'></div>",
    "/busca": "<input name='a\\b' id=barra><input name='c\"d' id=aspas><input name='fim\\' id=fim>"
              "<svg><a id=sa href='#x'><text y=10>no svg</text></a></svg><a href='/alvo' id=ln>um link</a>"
              "<p id=p class='k1 k2'>texto <b>negrito</b></p>"
              "<div id=host></div><script>host.attachShadow({mode:'open'}).innerHTML='<b class=\"s t\">sombra</b>'</script>",
}


class Site:
    def __init__(self):
        dono = self
        self.vistos = []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                dono.vistos.append(self.path)
                if self.path.startswith("/lento"):
                    time.sleep(.4)
                corpo = PAGINAS.get(self.path.split("?")[0], "<p>ok</p>").replace("PORTA", str(dono.porta)).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.porta = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def url(self, caminho, host="127.0.0.1"):
        return f"http://{host}:{self.porta}{caminho}"


def cor_do_centro(png):
    """(largura, altura, RGB do pixel do centro) de um PNG sem entrelaçamento."""
    w, h, _, tipo = struct.unpack(">IIBB", png[16:26])
    n, dados, i = {2: 3, 6: 4}[tipo], b"", 8
    while i < len(png):
        tam, nome = struct.unpack(">I4s", png[i:i + 8])
        dados += png[i + 8:i + 8 + tam] if nome == b"IDAT" else b""
        i += 12 + tam
    cru, ant = zlib.decompress(dados), bytearray(w * n)
    for y in range(h // 2 + 1):
        f, lin = cru[y * (w * n + 1)], bytearray(cru[y * (w * n + 1) + 1:(y + 1) * (w * n + 1)])
        for x in range(w * n):
            a, b, c = (lin[x - n] if x >= n else 0), ant[x], (ant[x - n] if x >= n else 0)
            p = a + b - c
            paeth = min((a, b, c), key=lambda v: abs(p - v))
            lin[x] = (lin[x] + (0, a, b, (a + b) // 2, paeth)[f]) & 255
        ant = lin
    return w, h, tuple(ant[(w // 2) * n:(w // 2) * n + 3])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default=os.environ.get("VIGIA_CHROME"))
    ap.add_argument("--so", help="só os casos cujo nome contém este texto")
    args = ap.parse_args()
    site, resultados = Site(), []

    def caso(nome, fn):
        if args.so and args.so not in nome:
            return
        t0 = time.monotonic()
        try:
            fn()
            resultados.append(True)
            print(f"ok    {nome} ({time.monotonic() - t0:.1f} s)", flush=True)
        except Exception as e:  # noqa: BLE001
            resultados.append(False)
            print(f"FALHA {nome}: {type(e).__name__}: {str(e)[:300]}", flush=True)

    nav = Navegador(binario=args.chrome, extra_flags=["--site-per-process"])
    css = By.CSS_SELECTOR

    def dentro():
        nav.get(site.url("/"))
        return nav.frame(nav.find_element(css, "#f"))

    def toques(el):
        return el.get_attribute("data-n")

    def levanta(tipo, fn, trecho=""):
        try:
            r = fn()
        except tipo as e:
            assert trecho in str(e), str(e)
            return
        raise AssertionError(f"não levantou {tipo.__name__}: {r!r}")

    def esperar_no_iframe(f, js, valor):
        """O script pode chegar bem na troca de documento: aí o Chrome o cancela (CDPError) e vale tentar de novo."""
        fim = time.monotonic() + 8
        while True:
            try:
                if f.execute_script("return " + js) == valor:
                    return
            except CDPError:
                pass
            assert time.monotonic() < fim, f"{js} não chegou em {valor!r}"
            time.sleep(.02)

    # -- iframe de outro site -----------------------------------------------------------------------------------
    def outro_site_basico():
        f = dentro()
        assert nav.cdp("Page.getFrameTree")["frameTree"].get("childFrames") is None, "o iframe não está isolado"
        assert f.find_element(css, "h1").text == "de outro site"
        assert f.execute_script("return document.title") == "dentro"
        assert f.execute_script("return arguments[0].id + arguments[1]", f.find_element(css, "#b"), 5) == "b5"
        assert f.execute_async_script("arguments[0](location.hostname)") == "localhost"
        assert len(f.find_elements(css, "button")) == 2
        arq = f.find_element(css, "#arq")
        arq.send_keys(__file__)
        assert arq.get_property("value").endswith("test_060_iframes.py")

    def outro_site_clique():
        for _ in range(5):
            f = dentro()
            b = f.find_element(css, "#b")
            b.click()
            assert toques(b) == "1", "o clique não chegou no botão"
            f.locator("#b").click(timeout=10)
            assert toques(b) == "2", "o clique do locator não chegou no botão"
            b.context_click(); b.hover()

    def outro_site_digitar():
        f = dentro()
        i, fora = f.find_element(css, "#i"), nav.find_element(css, "#ifora")
        for n in range(10):  # o foco vai e volta entre os processos
            fora.fill(f"fora {n}")
            i.fill(f"dentro {n}")
            assert (fora.get_property("value"), i.get_property("value")) == (f"fora {n}", f"dentro {n}")
        f.locator("#i").fill("pelo locator")
        f.locator("#i").press("End")
        f.locator("#i").press_sequentially("!")
        assert i.get_property("value") == "pelo locator!" and "End" in i.get_property("title")

    def outro_site_aninhado():
        f = dentro()
        g = f.frame(f.find_element(css, "#g"))
        n = g.find_element(css, "#n")
        n.click()
        assert g.find_element(css, "#p").text == "neto" and toques(n) == "1"
        loc = nav.frame_locator("#f").frame_locator("#g")
        loc.locator("#n").click(timeout=10)
        loc.locator("#ni").fill("aninhado", timeout=10)
        assert toques(n) == "2" and g.find_element(css, "#ni").get_property("value") == "aninhado"
        assert g.find_element(css, "#host").shadow_root.find_element(css, ".s").text == "sombra"

    def outro_site_navega():
        f = dentro()
        velho = f.find_element(css, "#b")
        f.find_element(css, "#link").click()
        esperar_no_iframe(f, "document.title", "dentro2")
        assert f.find_element(css, "#p2", timeout=5).text == "segunda"
        levanta(Stale, lambda: velho.text)
        quadro = nav.find_element(css, "#f")
        for host, titulo in (("127.0.0.1", "neto"), ("localhost", "neto"), ("127.0.0.1", "neto"), ("localhost", "neto")):
            nav.execute_script("arguments[0].src = arguments[1]", quadro, site.url(f"/g?{time.monotonic()}", host))
            esperar_no_iframe(f, "location.hostname+document.title+document.readyState", host + titulo + "complete")
            b = f.find_element(css, "#n", timeout=5)
            b.click()
            assert toques(b) == "1", f"o iframe foi para {host} e o clique se perdeu"
        nav.execute_script("arguments[0].remove()", quadro)
        levanta(Stale, lambda: f.find_element(css, "#n"))
        nav._conn.sincronizar()
        assert not nav._iframes, "a conexão do iframe removido ficou guardada"

    def outro_site_alerta():
        f = dentro()
        al = f.find_element(css, "#al")
        al.click()
        assert nav.wait_alert() == "oi"
        nav.accept_alert()
        assert al.text == "fechou"

    def outro_site_caiu():
        f = dentro()
        f.find_element(css, "#b")
        nav._conn.send_async("Page.crash", {}, f._sid)
        t0 = time.monotonic()
        levanta(CDPError, lambda: (time.sleep(.5), f.find_element(css, "#b")), "caiu")
        assert time.monotonic() - t0 < 10, "esperou o prazo inteiro por um iframe que caiu"
        nav.refresh()
        assert nav.frame_locator("#f").locator("h1").inner_text(timeout=10) == "de outro site"

    def captura_dentro_do_iframe():
        for caminho in ("/mesmo", "/outro"):
            PAGINAS["/outro"] = PAGINAS["/mesmo"].replace("'/alvo'", "'http://localhost:PORTA/alvo'")
            nav.get(site.url(caminho))
            b = nav.frame(nav.find_element(css, "#f")).find_element(css, "#b")
            w, h, cor = cor_do_centro(b.screenshot_as_png())
            assert (w, h, cor) == (60, 24, (255, 0, 0)), f"{caminho}: {w}x{h} {cor}"

    # -- coordenadas --------------------------------------------------------------------------------------------
    def padding_e_escala():
        nav.get(site.url("/mesmo"))
        for s in ("#f", "#e"):
            b = nav.frame(nav.find_element(css, s)).find_element(css, "#b")
            b.click()
            assert toques(b) == "1", f"{s}: o clique caiu fora do botão"
            nav.frame_locator(s).locator("#b").click(timeout=5)
            assert toques(b) == "2", f"{s}: o clique do locator caiu fora do botão"

    def iframe_coberto():
        nav.get(site.url("/coberto"))
        b = nav.frame(nav.find_element(css, "#f")).find_element(css, "#b")
        levanta(Interceptado, b.click, "DIV")
        assert nav.find_element(css, "#capa").get_attribute("data-n") is None, "clicou no que estava por cima"
        levanta(TimeoutError, lambda: nav.frame_locator("#f").locator("#b").click(timeout=.5), "por cima")
        nav.execute_script("setTimeout(() => capa.remove(), 400)")
        nav.frame_locator("#f").locator("#b").click(timeout=5)
        assert toques(b) == "1"

    # -- FrameLocator -------------------------------------------------------------------------------------------
    def frame_locator_respeita_o_prazo():
        nav.get(site.url("/busca"))
        t0 = time.monotonic()
        alvo = nav.frame_locator("#nao").get_by_test_id("x")
        levanta(TimeoutError, lambda: alvo.click(timeout=.5))
        assert alvo.is_visible() is False and alvo.count() == 0
        levanta(AssertionError, lambda: expect(alvo).to_be_visible(timeout=.5))
        nav.set_default_timeout(.5)
        try:
            levanta(TimeoutError, alvo.inner_text)
        finally:
            nav.set_default_timeout(30)
        dt = time.monotonic() - t0
        assert dt < 8, f"levou {dt:.1f} s"
        nav.execute_script("setTimeout(()=>{const f=document.createElement('iframe');f.id='nao';f.src='/f2';"
                           "document.body.append(f)}, 500)")
        assert nav.frame_locator("#nao").locator("#p2").inner_text(timeout=10) == "segunda"

    # -- valores ------------------------------------------------------------------------------------------------
    def valores_do_js():
        nav.get(site.url("/busca"))
        js = nav.execute_script
        assert math.isnan(js("return NaN")) and js("return [1/0, -1/0]") == [math.inf, -math.inf]
        assert js("return -1/0") == -math.inf and js("return 123456789012345678901n") == 123456789012345678901
        assert js("return {n: 5n, s: [Symbol('x')]}") == {"n": 5, "s": [None]}
        assert js("return new Date(0)") == "1970-01-01T00:00:00.000Z"
        assert js("return {d: [new Date(0)], u: undefined, z: null}") == {"d": ["1970-01-01T00:00:00.000Z"], "z": None}
        assert js("return new Map([['a', 1], [2, new Set([3])]])") == {"a": 1, 2: [3]}
        assert js("return new Map([[{a: 1}, 2]])") == [({"a": 1}, 2)]
        assert js("return new Uint8Array([1, 2])") == [1, 2]
        assert js("return document.forms") == [] and js("return arguments", 1, "b") == [1, "b"]
        assert js("return document.createElement('p').getBoundingClientRect()")["width"] == 0
        # o que já funcionava continua igual
        assert js("return {a: [1, 'x', null, true, {b: 1.5}], f: () => 1}") == {"a": [1, "x", None, True, {"b": 1.5}], "f": {}}
        assert js("return undefined") is None and js("return []") == [] and js("return 'NaN'") == "NaN"

    def nos_misturados():
        nav.get(site.url("/busca"))
        r = nav.execute_script("const p=document.querySelector('#p');return {p, l: [1, p, {x: [p.firstElementChild, null]}]}")
        assert r["p"].get_attribute("id") == "p" and r["l"][0] == 1 and r["l"][1].tag_name == "p"
        assert r["l"][2]["x"][0].text == "negrito" and r["l"][2]["x"][1] is None
        r = nav.execute_script("return new Map([['n', document.querySelectorAll('input')]])")
        assert [e.get_attribute("id") for e in r["n"]] == ["barra", "aspas", "fim"]
        nav.get(site.url("/mesmo"))  # nós de outro documento também são nós
        fim = time.monotonic() + 5
        while time.monotonic() < fim:
            r = nav.execute_script("return [document.querySelector('#f').contentDocument.querySelector('#b'), 1]")
            if r[0]:
                break
        assert r[0].tag_name == "button"

    def ciclos():
        levanta(ErroJS, lambda: nav.execute_script("const a = {}; a.b = [a]; return a"), "circular")
        levanta(ErroJS, lambda: nav.execute_script("return window"), "window")
        assert nav.execute_script("const a = {x: 1}; return [a, a]") == [{"x": 1}, {"x": 1}]  # repetido não é ciclo

    def argumentos_especiais():
        nav.get(site.url("/busca"))
        p, b = nav.find_element(css, "#p"), nav.find_element(css, "#p b")
        antes, nav._conn.timeout = nav._conn.timeout, 4
        try:
            assert nav.execute_script("return String(arguments[0])", float("nan")) == "NaN"
            assert nav.execute_script("return arguments[0].map(String)", [float("inf"), float("-inf"), 1]) == \
                ["Infinity", "-Infinity", "1"]
            r = nav.execute_script("const [a, o, n] = arguments; return [a[1].id, o.x.y[0].tagName, n, a.length, this===window]",
                                   [0, p], {"x": {"y": (b,)}}, 7)
            assert r == ["p", "B", 7, 2, True], r
        finally:
            nav._conn.timeout = antes

    def script_nao_roda_duas_vezes():
        nav.get(site.url("/alvo"))
        for n in range(3):
            marca = f"/conta?{n}"
            try:
                nav.execute_async_script("navigator.sendBeacon ? 0 : 0; fetch(arguments[0]).then(() => location.href = '/lento')",
                                         marca, timeout=5)
            except CDPError:
                pass
            time.sleep(1.2)
            vezes = site.vistos.count(marca)
            assert vezes == 1, f"o script rodou {vezes} vezes"

    # -- busca --------------------------------------------------------------------------------------------------
    def busca_por_name():
        nav.get(site.url("/busca"))
        for valor, ident in (("a\\b", "barra"), ('c"d', "aspas"), ("fim\\", "fim")):
            assert nav.find_element(By.NAME, valor).get_attribute("id") == ident, valor
        assert nav.find_elements(By.NAME, '\\"],*,[x="') == [], "o valor saiu das aspas e virou seletor"

    def busca_por_link_em_svg():
        nav.get(site.url("/busca"))
        assert nav.find_element(By.LINK_TEXT, "um link").get_attribute("id") == "ln"
        assert nav.find_element(By.PARTIAL_LINK_TEXT, "no svg").get_attribute("id") == "sa"

    def busca_na_sombra():
        nav.get(site.url("/busca"))
        s = nav.find_element(css, "#host").shadow_root
        assert s.find_element(By.TAG_NAME, "b").text == "sombra"
        assert s.find_element(By.CLASS_NAME, "t s").text == "sombra"

    def xpath_sem_elementos():
        nav.get(site.url("/busca"))
        levanta(ErroJS, lambda: nav.find_elements(By.XPATH, "count(//p)"), "um número")
        levanta(ErroJS, lambda: nav.find_element(By.XPATH, "string(//p)"), "um texto")
        assert [a.text for a in nav.find_elements(By.XPATH, "//a/@href")] == ["/alvo"]
        assert nav.find_element(By.XPATH, "//p/text()").text == "texto "
        assert nav.find_element(By.XPATH, "//p/b").text == "negrito"

    def referencia_velha():
        nav.get(site.url("/busca"))
        p = nav.find_element(css, "#p")
        nav.execute_script("arguments[0].remove()", p)
        levanta(Stale, lambda: p.find_element(css, "b"))
        p = nav.find_element(css, "#host")
        nav.get(site.url("/alvo"))
        levanta(Stale, lambda: p.find_elements(css, "b"))
        levanta(Stale, lambda: nav.execute_script("return arguments[0]", p))
        levanta(Stale, lambda: p.text)
        # um erro que só fala em "object" não quer dizer que o elemento sumiu
        nav.execute_script("const a = {}; a.a = a; document.querySelector('#b').ciclo = a")
        levanta(CDPError, lambda: nav.find_element(css, "#b").get_property("ciclo"), "chain")

    def memoria_da_pagina():
        """Listas, dicionários e exceções devolvidos não podem ficar vivos na página."""
        nav.get(site.url("/alvo"))
        nav.execute_script("window.Coisa = class { constructor() { this.x = 1 } }")
        for _ in range(20):
            nav.execute_script("return new Coisa()")
            nav.execute_script("const c = new Coisa(); c.d = new Date(0); return c")
            nav.execute_script("return [new Coisa(), 1]")
            nav.find_elements(css, "nada")
            try:
                nav.execute_script("const e = new Error('x'); e.c = new Coisa(); throw e")
            except ErroJS:
                pass
        nav.execute_script("return 1")
        proto = nav.cdp("Runtime.evaluate", {"expression": "Coisa.prototype"})["result"]["objectId"]
        nav.cdp("HeapProfiler.collectGarbage")
        vivos = nav.cdp("Runtime.queryObjects", {"prototypeObjectId": proto})["objects"]["objectId"]
        n = nav.cdp("Runtime.callFunctionOn", {"objectId": vivos, "functionDeclaration": "function(){return this.length}",
                                               "returnByValue": True})["result"]["value"]
        assert n <= 2, f"{n} objetos ficaram vivos"

    caso("iframe de outro site: achar, ler, script e arquivo", outro_site_basico)
    caso("iframe de outro site: clique no lugar certo", outro_site_clique)
    caso("iframe de outro site: digitar e trocar de foco", outro_site_digitar)
    caso("iframe dentro de iframe de outro site", outro_site_aninhado)
    caso("o iframe navega e troca de processo", outro_site_navega)
    caso("alerta aberto por um iframe de outro site", outro_site_alerta)
    caso("iframe de outro site que cai avisa na hora", outro_site_caiu)
    caso("captura de um elemento dentro do iframe", captura_dentro_do_iframe)
    caso("clique em iframe com padding e com escala", padding_e_escala)
    caso("clique em iframe coberto pela página de fora", iframe_coberto)
    caso("frame_locator respeita o prazo pedido", frame_locator_respeita_o_prazo)
    caso("valores do JavaScript para o Python", valores_do_js)
    caso("nós misturados em listas e objetos", nos_misturados)
    caso("referência circular e window dão erro claro", ciclos)
    caso("NaN, infinito e elementos em listas como argumento", argumentos_especiais)
    caso("o script não roda de novo quando a página muda", script_nao_roda_duas_vezes)
    caso("busca por name com barra e aspas", busca_por_name)
    caso("busca por texto de link com <a> dentro de <svg>", busca_por_link_em_svg)
    caso("busca por tag e classe dentro do shadow root", busca_na_sombra)
    caso("XPath que não devolve elementos", xpath_sem_elementos)
    caso("elemento velho dá StaleElementReferenceException", referencia_velha)
    caso("valores devolvidos não ficam na memória da página", memoria_da_pagina)
    nav.quit()
    site.srv.shutdown()
    print(f"\n{sum(resultados)}/{len(resultados)} passaram")
    sys.exit(0 if all(resultados) else 1)


if __name__ == "__main__":
    main()
