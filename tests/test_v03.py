#!/usr/bin/env python3
"""Testes do que entrou na 0.3: HAR, versão assíncrona, elemento velho e gravador de ações.

    python tests/test_v03.py --chrome HEADLESS_SHELL [--chrome-completo CHROME_COM_JANELA]

O teste do gravador precisa do Chrome completo e de uma tela (no Linux sem tela, usa o Xvfb se existir).
"""
import argparse, asyncio, base64, http.server, json, os, shutil, subprocess, sys, tempfile, threading, time

AQUI = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, AQUI)
from vigia import By, Keys, Navegador, StaleElementReferenceException  # noqa: E402

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
FORM = """<meta charset=utf-8><title>loja</title><input id=nome><select name=cor><option value=a>Azul</option>
<option value=v>Verde</option></select><input type=checkbox id=aceito>
<button onclick="document.getElementById('ok').textContent='salvo:'+nome.value">Salvar</button><p id=ok></p>
<form action=/busca><input name=q></form>"""


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _s(self, b, t="text/html", code=200, extra=None):
        if isinstance(b, str): b = b.encode()
        self.send_response(code); self.send_header("Content-Type", t)
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        p = self.path
        if p == "/velho": return self._s("", code=302, extra={"Location": "/har"})
        if p == "/har": return self._s("<title>har</title><img id=i src=/p.png><p id=r></p>"
                                       "<script>fetch('/api').then(r=>r.json()).then(j=>r.textContent=j.n)</script>")
        if p == "/p.png": return self._s(PNG, "image/png")
        if p == "/api": return self._s('{"n":"original"}', "application/json")
        if p.startswith("/lento"): time.sleep(0.5); return self._s(f"<title>{p}</title>")
        if p.startswith("/busca"): return self._s(f"<title>busca</title><p>{p}</p><a href=/fim>Ver mais</a>")
        if p == "/fim": return self._s("<title>fim</title>")
        if p == "/form": return self._s(FORM)
        self._s("", code=404)


def servidor():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--chrome"); ap.add_argument("--chrome-completo")
    a = ap.parse_args()
    tmp = tempfile.mkdtemp(); res, pulados = {}, []

    def t(nome, fn):
        t0 = time.perf_counter()
        try:
            r = fn()
            if r is None:  # o caso avisou que não roda aqui: nem aprovado, nem falha
                pulados.append(nome); return
            ok = bool(r); err = "" if ok else f"resultado: {r!r}"[:150]
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {str(e).splitlines()[0][:150]}"
        res[nome] = ok
        print(f"{'OK   ' if ok else 'FALHA'} {nome:26} {(time.perf_counter()-t0)*1000:7.1f} ms {err}", flush=True)

    srv, base = servidor()
    har = os.path.join(tmp, "t.har")

    def gravar_har():
        with Navegador(a.chrome) as n:
            n.start_har(); n.get(base + "/velho"); n.wait_for_function("document.getElementById('r').textContent")
            q = n.stop_har(har)
        d = json.load(open(har, encoding="utf-8"))["log"]["entries"]
        st = [(e["request"]["url"].replace(base, ""), e["response"]["status"]) for e in d]
        return q == 4 and st == [("/velho", 302), ("/har", 200), ("/p.png", 200), ("/api", 200)]
    t("har_gravar", gravar_har)
    srv.shutdown(); srv.server_close()

    def reproduzir_har():  # o servidor já está desligado
        with Navegador(a.chrome) as n:
            n.route_from_har(har); n.get(base + "/velho")
            txt = n.wait_for_function("document.getElementById('r').textContent", timeout=5)
            return n.title == "har" and txt == "original" and n.execute_script("return document.getElementById('i').naturalWidth") == 1
    t("har_reproduzir_offline", reproduzir_har)

    srv, base = servidor()

    def assincrono():
        from vigia.aio import iniciar
        async def main_():
            async with await iniciar(a.chrome) as nav:
                await nav.get(base + "/fim")
                ok1 = await nav.title == "fim"
                abas = [await nav.new_incognito_tab() for _ in range(3)]
                t0 = time.perf_counter()
                await asyncio.gather(*(ab.get(f"{base}/lento{i}") for i, ab in enumerate(abas)))
                dt = time.perf_counter() - t0
                titulos = [await ab.title for ab in abas]
                el = await abas[0].find_element(By.TAG_NAME, "title")
                return ok1 and titulos == ["/lento0", "/lento1", "/lento2"] and dt < 1.2 and (await el.tag_name) == "title"
        return asyncio.run(main_())
    t("async_3_abas_juntas", assincrono)

    def elemento_velho():
        with Navegador(a.chrome) as n:
            n.get(base + "/form"); el = n.find_element(By.ID, "nome"); n.get(base + "/fim")
            try:
                el.text
            except StaleElementReferenceException:
                return True
            return False
    t("elemento_velho", elemento_velho)

    def fill_e_wait_load():
        with Navegador(a.chrome) as n:
            n.get(base + "/form"); q = n.find_element(By.NAME, "q"); q.fill("tenis"); q.send_keys(Keys.ENTER)
            n.wait_load(); return n.title == "busca" and "q=tenis" in n.current_url
    t("fill_enter_wait_load", fill_e_wait_load)

    def gravador():
        completo = a.chrome_completo
        if not completo:
            print("PULADO gravador (passe --chrome-completo)"); return None
        xvfb = None
        if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and shutil.which("Xvfb"):
            xvfb = subprocess.Popen(["Xvfb", ":97", "-screen", "0", "1366x768x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            os.environ["DISPLAY"] = ":97"; time.sleep(1)
        from vigia.gravar import Gravador
        saida = os.path.join(tmp, "gravado.py")
        try:
            nav = Navegador(completo, preset="seguro", headless=False)
            g = Gravador(nav, saida); g.iniciar(base + "/form")
            E = lambda by, v: nav.find_element(by, v, timeout=5)
            E(By.ID, "nome").click(); E(By.ID, "nome").send_keys("Ana"); E(By.ID, "aceito").click()
            E(By.NAME, "cor").select_option(value="v")
            E(By.XPATH, "//button[normalize-space()='Salvar']").click()
            q = E(By.NAME, "q"); q.click(); q.send_keys("tenis", Keys.ENTER); nav.wait_load()
            E(By.LINK_TEXT, "Ver mais").click(); nav.wait_for_url("*fim"); time.sleep(0.5)
            nav.quit()
        finally:
            if xvfb: xvfb.terminate()
        codigo = open(saida, encoding="utf-8").read()
        esperado = ["fill('Ana')", "By.ID, 'aceito'", "select_option(value='v')", "normalize-space()='Salvar'",
                    "fill('tenis')", "send_keys(Keys.ENTER)", "wait_load()", "'Ver mais'"]
        if not all(e in codigo for e in esperado):
            return False
        # roda o script gerado no headless-shell e confere onde termina
        roda = codigo + "    nav.wait_load()\n    print('FINAL', nav.title)\n"
        open(saida, "w", encoding="utf-8").write(roda)
        env = dict(os.environ, VIGIA_CHROME=a.chrome, PYTHONPATH=AQUI)
        r = subprocess.run([sys.executable, saida], capture_output=True, text=True, env=env, timeout=60)
        return "FINAL fim" in r.stdout
    t("gravador_gera_e_roda", gravador)

    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram"
          + (f", {len(pulados)} pulado(s)" if pulados else "") + f". Falhas: {falhas or 'nenhuma'}")
    srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    return falhas


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
