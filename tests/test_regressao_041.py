#!/usr/bin/env python3
"""Testes de regressão da 0.4.1: um teste para cada problema encontrado na auditoria da 0.4.0.

    python tests/test_regressao_041.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, json, os, shutil, stat, sys, tempfile, threading, time, warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import By, CDPError, Navegador, StaleElementReferenceException  # noqa: E402
from vigia.cdp import Connection  # noqa: E402
from vigia.flags import montar  # noqa: E402


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _s(self, b, t="text/html", extra=None):
        b = b.encode() if isinstance(b, str) else b
        self.send_response(200); self.send_header("Content-Type", t)
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        p = self.path
        if p.startswith("/img_lenta"): time.sleep(2.5); return self._s(b"x", "image/png")
        if p == "/lenta": return self._s("<title>lenta</title><img src=/img_lenta>")
        if p == "/rapida": return self._s("<title>rapida</title>")
        if p == "/dl": return self._s("<a id=a href=/arq>baixar</a>")
        if p == "/arq": return self._s("1", "text/csv", {"Content-Disposition": "attachment; filename=r.csv"})
        if p == "/cookie": return self._s("<title>c</title>", extra={"Set-Cookie": "anon=1; Max-Age=999; Path=/"})
        if p == "/vai": return self._s("<title>vai</title><a id=l href=/rapida>ir</a>"
                                       "<button id=t onclick=\"setTimeout(()=>location.href='/rapida',400)\">tarde</button>")
        if p.startswith("/a"): return self._s("a", "text/plain")
        return self._s("<title>ok</title><p id=x>texto</p>")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--chrome")
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    tmp = tempfile.mkdtemp(); res = {}

    def t(nome, fn):
        t0 = time.perf_counter()
        try:
            r = fn(); ok = r is True; err = "" if ok else f"resultado: {r!r}"[:160]
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {str(e).splitlines()[0][:160]}"
        res[nome] = ok
        print(f"{'OK   ' if ok else 'FALHA'} {nome:34} {(time.perf_counter()-t0)*1000:7.1f} ms {err}", flush=True)

    # 1. segurança: "seguro" é o padrão; "leve" só se pedir; limite de renderizadores configurável
    def flags_padrao():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            seg = montar(sistema="linux")
            leve = montar("leve", sistema="linux")
            win = montar("seguro", sistema="win32")
        sem_isolar = lambda f: any("site-isolation" in x or "site-per-process" in x for x in f)
        return (not sem_isolar(seg) and not any("renderer-process-limit" in x for x in seg)
                and "--no-sandbox" not in win and sem_isolar(leve) and "--renderer-process-limit=1" in leve
                and "--renderer-process-limit=4" in montar("leve", sistema="win32", limite_renderizadores=4)
                and "--renderer-process-limit=3" in montar("seguro", sistema="win32", limite_renderizadores=3))
    t("1_preset_seguro_padrao", flags_padrao)
    import inspect
    t("1_padrao_do_Navegador_e_seguro", lambda: inspect.signature(Navegador.__init__).parameters["preset"].default == "seguro")

    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        n = Navegador(a.chrome, pasta_download=os.path.join(tmp, "dl"))
    try:
        n.get(base + "/")

        # 2. fechar aba anônima apaga o contexto e os ouvintes
        def fechar_limpa():
            l0 = len(n._conn._listeners)
            c0 = len(n._conn.send("Target.getBrowserContexts")["browserContextIds"])
            for _ in range(5):
                ab = n.new_incognito_tab(base + "/"); ab.capture_console(); ab.on_request(lambda r: None); n.close_tab(ab)
            n.switch_to_tab(n.tabs[0])
            l1 = len(n._conn._listeners); c1 = len(n._conn.send("Target.getBrowserContexts")["browserContextIds"])
            return (l1, c1) == (l0, c0) or (l0, l1, c0, c1)
        t("2_fechar_aba_limpa_contexto_e_ouvintes", fechar_limpa)

        def fechar_ultima():
            nav2 = Navegador(a.chrome)
            try:
                nav2.close_tab(); nav2.get(base + "/rapida"); return nav2.title == "rapida" and len(nav2.tabs) == 1
            finally:
                nav2.quit()
        t("2_fechar_ultima_aba_continua_usavel", fechar_ultima)

        # 3. timeout de navegação lança erro; espera a navegação certa
        def get_timeout():
            try:
                n.get(base + "/lenta", timeout=0.8)
            except TimeoutError:
                return True
            return "não lançou TimeoutError"
        t("3_get_com_timeout_lanca_erro", get_timeout)
        time.sleep(2)

        def get_espera_a_certa():
            n.get(base + "/rapida"); t0 = time.monotonic(); n.get(base + "/lenta", timeout=10)
            return time.monotonic() - t0 > 2 and n.title == "lenta"   # não aceitou o 'load' da página anterior
        t("3_get_espera_o_load_da_propria_navegacao", get_espera_a_certa)

        def expect_nav():
            n.get(base + "/vai")
            with n.expect_navigation(timeout=5):
                n.find_element(By.ID, "t").click()       # a navegação só começa 400 ms depois
            return n.title == "rapida"
        t("3_expect_navigation_navegacao_atrasada", expect_nav)

        def wait_load_inicio():
            n.get(base + "/vai"); n.find_element(By.ID, "t").click(); n.wait_load(inicio=1.0)
            return n.title == "rapida"
        t("3_wait_load_com_inicio_maior", wait_load_inicio)

        def wait_load_timeout():
            n.get(base + "/rapida"); n.execute_script("location.href='/lenta'")
            try:
                n.wait_load(timeout=0.8)
            except TimeoutError:
                return True
            return "não lançou TimeoutError"
        t("3_wait_load_com_timeout_lanca_erro", wait_load_timeout)
        time.sleep(2)

        # 4. elemento removido do DOM vira "stale"
        def stale():
            n.get(base + "/"); el = n.find_element(By.ID, "x")
            n.execute_script("document.getElementById('x').remove()")
            try:
                el.text
            except StaleElementReferenceException:
                pass
            else:
                return "texto ainda acessível"
            try:
                el.click()
            except StaleElementReferenceException:
                return True
            return "clique não lançou"
        t("4_elemento_removido_e_stale", stale)

        # 5. download que termina antes de chamar wait_download
        def download_rapido():
            n.get(base + "/dl"); n.find_element(By.ID, "a").click(); time.sleep(1)
            p = n.wait_download(5)
            try:
                n.wait_download(0.5)
                return "entregou o mesmo download duas vezes"
            except TimeoutError:
                return os.path.basename(p) == "r.csv"
        t("5_download_rapido_nao_se_perde", download_rapido)

        def download_anonimo():
            ab = n.new_incognito_tab(base + "/dl"); ab.find_element(By.ID, "a").click()
            p = n.wait_download(5); n.close_tab(ab); n.switch_to_tab(n.tabs[0])
            return os.path.exists(p)
        t("5_download_em_aba_anonima", download_anonimo)

        # 6. sessão salva os cookies do contexto da aba atual, com arquivo só do dono
        def sessao_contexto():
            ab = n.new_incognito_tab(base + "/cookie"); f = os.path.join(tmp, "s.json"); n.save_storage_state(f)
            cookies = json.load(open(f, encoding="utf-8"))["cookies"]
            n.close_tab(ab); n.switch_to_tab(n.tabs[0])
            ok_perm = os.name == "nt" or stat.S_IMODE(os.stat(f).st_mode) == 0o600
            return any(c["name"] == "anon" for c in cookies) and ok_perm
        t("6_sessao_usa_contexto_da_aba", sessao_contexto)

        def carregar_no_contexto():
            ab = n.new_incognito_tab(base + "/rapida"); n.load_storage_state(os.path.join(tmp, "s.json"))
            ok = (n.get_cookie("anon") or {}).get("value") == "1"
            n.close_tab(ab); n.switch_to_tab(n.tabs[0]); return ok
        t("6_carregar_sessao_no_contexto_da_aba", carregar_no_contexto)

        # 8. um handler lento de route() não segura as outras requisições
        def handler_lento():
            n.get(base + "/")
            n.route("*/a1", lambda req: (time.sleep(1.5), req.continue_()))
            ms = n.execute_async_script("const cb=arguments[0];const t=performance.now();fetch('/a1');"
                                        "fetch('/a2').then(()=>cb(performance.now()-t))")
            n.unroute(); return ms < 700 or f"{ms:.0f} ms"
        t("8_handler_lento_nao_bloqueia", handler_lento)
    finally:
        n.quit()

    # 7. transporte CDP
    def json_invalido():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            nav = Navegador(a.chrome)
        try:
            nav._conn._handle_raw("isto não é json{"); nav._conn._handle_raw("[1,2]")
            return nav.execute_script("return 2") == 2 and nav._conn._reader.is_alive()
        finally:
            nav.quit()
    t("7_json_invalido_nao_derruba_leitor", json_invalido)

    def envio_falha():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            nav = Navegador(a.chrome)
        c = nav._conn
        c.ws.close(); time.sleep(0.2)
        try:
            c.send("Runtime.evaluate", {"expression": "1"}, timeout=5)
            return "não lançou"
        except CDPError:
            return not c._pending
        finally:
            try:
                nav.quit()
            except Exception:
                pass
    t("7_envio_falho_nao_deixa_pendente", envio_falha)

    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram. Falhas: {falhas or 'nenhuma'}")
    srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    return falhas


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
