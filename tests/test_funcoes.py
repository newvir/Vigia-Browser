#!/usr/bin/env python3
"""Os mesmos testes de funções usados no Selenium (bench_extra.py), agora no vigia.

    python tests/test_funcoes.py [--chrome CAMINHO] [--preset leve|seguro]
"""
import argparse, base64, http.server, os, subprocess, sys, tempfile, threading, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import By, Keys, Navegador  # noqa: E402

FUNC = """<!doctype html><html><head><meta charset=utf-8><title>Funcoes</title></head><body>
<button id=b onclick="this.textContent='clicado'">clique</button>
<input id=i name=campo>
<button id=al onclick="alert('oi')">alerta</button>
<a id=dl href="/download">baixar</a>
<canvas id=c width=50 height=50></canvas>
<iframe id=f src="http://localhost:{port}/frame" width=200 height=80></iframe>
<form id=fm onsubmit="event.preventDefault();document.getElementById('r').textContent='enviado:'+this.q.value">
<input name=q id=q></form><p id=r></p>
<div id=atraso></div>
<script>setTimeout(()=>{{const d=document.createElement('p');d.id='tarde';d.textContent='apareceu';document.getElementById('atraso').append(d)}},400)</script>
<img id=im src="/img.png">
</body></html>"""
FRAME = "<!doctype html><p id=t>dentro do iframe de outro site</p><button id=fb onclick=\"this.textContent='ok'\">botao</button>"
WEBGL = "return !!document.createElement('canvas').getContext('webgl')"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")


class H(http.server.BaseHTTPRequestHandler):
    port = 0
    hits = {}
    def log_message(self, *a): pass
    def _s(self, b, t, extra=None):
        self.send_response(200); self.send_header("Content-Type", t)
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        p = self.path.split("?")[0]; H.hits[p] = H.hits.get(p, 0) + 1
        if p == "/func": self._s(FUNC.format(port=H.port).encode(), "text/html")
        elif p == "/frame": self._s(FRAME.encode(), "text/html")
        elif p == "/api": self._s(b'{"ok":true}', "application/json")
        elif p == "/img.png": self._s(PNG, "image/png")
        elif p == "/download": self._s(b"a,b\n1,2\n", "text/csv", {"Content-Disposition": "attachment; filename=teste.csv"})
        else: self.send_response(404); self.end_headers()


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--chrome"); ap.add_argument("--preset", default="leve")
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H); H.port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{H.port}"
    dl = tempfile.mkdtemp()
    res, pulados = {}, []

    def t(nome, fn):
        t0 = time.perf_counter()
        try:
            ok = bool(fn()); err = ""
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {str(e).splitlines()[0][:150]}"
        res[nome] = ok
        print(f"{'OK   ' if ok else 'FALHA'} {nome:22} {(time.perf_counter()-t0)*1000:7.1f} ms {err}", flush=True)

    with Navegador(a.chrome, preset=a.preset, pasta_download=dl) as n:
        n.get(base + "/func")
        t("titulo", lambda: n.title == "Funcoes")
        t("clicar", lambda: (n.find_element(By.ID, "b").click(), n.find_element(By.ID, "b").text == "clicado")[1])
        t("digitar", lambda: (n.find_element(By.ID, "i").send_keys("olá"), n.find_element(By.NAME, "campo").get_attribute("value") == "olá")[1])
        t("enter_envia_form", lambda: (n.find_element(By.ID, "q").send_keys("abc", Keys.ENTER), n.find_element(By.ID, "r").text == "enviado:abc")[1])
        t("limpar", lambda: (n.find_element(By.ID, "i").clear(), n.find_element(By.ID, "i").get_attribute("value") == "")[1])
        t("xpath", lambda: n.find_element(By.XPATH, "//button[@id='al']").text == "alerta")
        t("link_text", lambda: n.find_element(By.LINK_TEXT, "baixar").get_attribute("id") == "dl")
        t("esperar_elemento", lambda: n.wait_visible(By.ID, "tarde", timeout=3).text == "apareceu")
        t("executar_js", lambda: n.execute_script("return 2+2") == 4)
        t("js_com_elemento", lambda: n.execute_script("return arguments[0].tagName", n.find_element(By.ID, "b")) == "BUTTON")
        t("js_async", lambda: n.execute_async_script("const cb=arguments[0];setTimeout(()=>cb('ok'),50)") == "ok")
        t("screenshot", lambda: len(n.get_screenshot_as_png()) > 1000)
        t("screenshot_elemento", lambda: n.find_element(By.ID, "b").screenshot_as_png()[:4] == b"\x89PNG")
        t("cookies", lambda: (n.add_cookie({"name": "k", "value": "v"}), n.get_cookie("k")["value"] == "v")[1])
        t("localStorage", lambda: n.execute_script("localStorage.setItem('a','1');return localStorage.getItem('a')") == "1")
        t("fetch", lambda: n.execute_async_script("fetch('/api').then(r=>r.json()).then(j=>arguments[0](j.ok)).catch(e=>arguments[0](false))") is True)
        t("canvas_2d", lambda: len(n.execute_script("const c=document.getElementById('c').getContext('2d');c.fillRect(0,0,9,9);return document.getElementById('c').toDataURL()")) > 100)
        t("web_worker", lambda: n.execute_async_script(
            "const cb=arguments[0];const w=new Worker(URL.createObjectURL(new Blob(['postMessage(6*7)'])));w.onmessage=e=>cb(e.data);setTimeout(()=>cb(0),3000)") == 42)
        def iframe():
            f = n.frame(n.find_element(By.ID, "f"))
            b = f.find_element(By.ID, "fb"); b.click()
            return "iframe" in f.find_element(By.ID, "t").text and b.text == "ok"
        t("iframe_outro_site", iframe)
        def alerta():
            n.find_element(By.ID, "al").click()
            ok = n.wait_alert(3) == "oi"; n.accept_alert(); return ok and n.execute_script("return 1") == 1
        t("alerta", alerta)
        def nova_aba():
            principal = n.current_tab; aba = n.new_tab(base + "/frame")
            ok = "iframe" in n.page_source; n.close_tab(aba); n.switch_to_tab(principal)
            return ok and n.title == "Funcoes"
        t("nova_aba", nova_aba)
        t("imprimir_pdf", lambda: n.print_page()[:4] == b"%PDF")
        t("cdp", lambda: "metrics" in n.cdp("Performance.getMetrics"))
        def download():
            n.find_element(By.ID, "dl").click()
            for _ in range(50):
                if os.path.exists(os.path.join(dl, "teste.csv")): return True
                time.sleep(0.1)
            return False
        t("download", download)
        def bloquear():
            n.block_urls(["*.png"]); antes = H.hits.get("/img.png", 0)
            n.get(base + "/func"); n.block_urls([])
            return H.hits.get("/img.png", 0) == antes
        t("bloquear_urls", bloquear)
        webgl = n.execute_script(WEBGL)
        sem_gpu = "--disable-gpu" in n.flags
    if webgl or not sem_gpu:
        t("webgl", lambda: webgl)
    else:  # escolha do Vigia para gastar menos RAM, não defeito do navegador: o caso seguinte prova
        pulados.append("webgl")
        print("PULADO webgl: o Vigia abre o Chrome com --disable-gpu, que desliga o WebGL")
    def webgl_por_software():
        with Navegador(a.chrome, preset=a.preset, extra_flags=["--enable-unsafe-swiftshader"]) as n2:
            n2.get(base + "/frame")
            return n2.execute_script(WEBGL)
    t("webgl_por_software", webgl_por_software)
    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram"
          + (f", {len(pulados)} pulado(s)" if pulados else "") + f". Falhas: {falhas or 'nenhuma'}")
    srv.shutdown()
    return falhas


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
