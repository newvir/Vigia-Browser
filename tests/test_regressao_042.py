#!/usr/bin/env python3
"""Testes de regressão da 0.4.2: um teste para cada ponto da segunda revisão da 0.4.1.

    python tests/test_regressao_042.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, glob, http.server, json, os, shutil, stat, sys, tempfile, threading, time, warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import By, Navegador  # noqa: E402
from vigia.cdp import _Relogio  # noqa: E402
from vigia.recursos import _gravar_privado  # noqa: E402

SPA = """<title>spa</title>
<button id=push onclick="history.pushState({}, '', '/spa/b')">push</button>
<button id=replace onclick="history.replaceState({}, '', '/spa/c')">replace</button>
<a id=hash href="#secao">hash</a>
<button id=nada onclick="1">nada</button>
<a id=doc href="/rapida">outra página</a>"""


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _s(self, b, t="text/html"):
        b = b.encode() if isinstance(b, str) else b
        self.send_response(200); self.send_header("Content-Type", t)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        p = self.path
        if p.startswith("/spa"): return self._s(SPA)
        if p == "/rapida": return self._s("<title>rapida</title>")
        if p.startswith("/muitas"):
            n = int(p.split("=")[1])
            return self._s("<script>window.feitas=0;for(let i=0;i<%d;i++)fetch('/x?'+i).then(r=>r.text())"
                           ".then(()=>window.feitas++).catch(()=>window.feitas++)</script>" % n)
        if p.startswith("/x"): return self._s("original", "text/plain")
        return self._s("<title>ok</title>")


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
        print(f"{'OK   ' if ok else 'FALHA'} {nome:38} {(time.perf_counter()-t0)*1000:7.1f} ms {err}", flush=True)

    def abrir(**kw):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return Navegador(a.chrome, **kw)

    # 1. arquivo de sessão: só do dono mesmo quando já existia, e sem ficar pela metade
    def gravar_por_cima_fica_0600():
        caminho = os.path.join(tmp, "sessao.json")
        with open(caminho, "w") as f:
            f.write("{}")
        os.chmod(caminho, 0o644)
        _gravar_privado(caminho, {"cookies": [1]})
        ok = json.load(open(caminho)) == {"cookies": [1]}
        if os.name != "nt":
            ok = ok and stat.S_IMODE(os.stat(caminho).st_mode) == 0o600
        return ok and not glob.glob(os.path.join(tmp, ".vigia-sessao-*"))
    t("1_sessao_existente_vira_0600", gravar_por_cima_fica_0600)

    def erro_nao_estraga_o_antigo():
        caminho = os.path.join(tmp, "sessao2.json")
        _gravar_privado(caminho, {"v": 1})
        try:
            _gravar_privado(caminho, {"v": object()})  # não vira JSON
            return "não lançou"
        except TypeError:
            pass
        return json.load(open(caminho)) == {"v": 1} and not glob.glob(os.path.join(tmp, ".vigia-sessao-*"))
    t("1_erro_ao_gravar_mantem_o_arquivo_antigo", erro_nao_estraga_o_antigo)

    nav = abrir(pasta_download=os.path.join(tmp, "dl"))
    try:
        def save_storage_state_por_cima():
            caminho = os.path.join(tmp, "sessao3.json")
            open(caminho, "w").write("{}"); os.chmod(caminho, 0o644)
            nav.get(base + "/"); nav.save_storage_state(caminho)
            ok = "cookies" in json.load(open(caminho))
            return ok and (os.name == "nt" or stat.S_IMODE(os.stat(caminho).st_mode) == 0o600)
        t("1_save_storage_state_por_cima_0600", save_storage_state_por_cima)

        # 2. navegação sem recarregar (SPA)
        def spa(bid, fim_url):
            def f():
                nav.get(base + "/spa/a")
                with nav.expect_navigation(timeout=5) as navegacao:
                    nav.find_element(By.ID, bid).click()
                return navegacao.mesmo_documento is True and navegacao.url.endswith(fim_url) \
                    and nav.current_url.endswith(fim_url)
            return f
        t("2_spa_pushState", spa("push", "/spa/b"))
        t("2_spa_replaceState", spa("replace", "/spa/c"))
        t("2_spa_hash", spa("hash", "/spa/a#secao"))

        def spa_sem_navegacao():
            nav.get(base + "/spa/a")
            try:
                with nav.expect_navigation(timeout=1):
                    nav.find_element(By.ID, "nada").click()
                return "não lançou"
            except TimeoutError:
                return True
        t("2_sem_navegacao_da_TimeoutError", spa_sem_navegacao)

        def documento_novo():
            nav.get(base + "/spa/a")
            with nav.expect_navigation(timeout=10) as navegacao:
                nav.find_element(By.ID, "doc").click()
            return navegacao.mesmo_documento is False and nav.title == "rapida" and navegacao.url.endswith("/rapida")
        t("2_pagina_nova_ainda_espera_o_load", documento_novo)

        # 3. downloads: a consulta usa a mesma trava das outras threads
        def download_usa_a_trava():
            fim = {}
            with nav._dl_cv:
                th = threading.Thread(target=lambda: fim.setdefault("t", (nav._download_desde("x", 0), time.monotonic())))
                th.start(); time.sleep(0.3); solto = time.monotonic()
            th.join(5)
            return "t" in fim and fim["t"][1] >= solto
        t("3_download_desde_espera_a_trava", download_usa_a_trava)
    finally:
        nav.quit()

    # 4. fila dos handlers: limite, resposta padrão e prazo
    def fila_tem_limite():
        n = abrir(fila_eventos=8, prazo_route=None)
        try:
            pico = [0]; para = threading.Event()
            def olhar():
                while not para.is_set():
                    pico[0] = max(pico[0], n.fila_eventos()["em_uso"]); time.sleep(0.01)
            threading.Thread(target=olhar, daemon=True).start()
            n.route("*/x?*", lambda req: (time.sleep(0.3), req.continue_()))
            n.get(base + "/muitas?n=100")
            n.wait_for_function("window.feitas>=100", timeout=60)
            para.set(); f = n.fila_eventos()
            return pico[0] <= f["limite"] == 24 and f["em_uso"] == 0 or (pico, f)
        finally:
            n.quit()
    t("4_fila_tem_limite_e_nada_pendura", fila_tem_limite)

    def prazo_vencido_segue():
        n = abrir(prazo_route=1)
        solta = threading.Event(); tarde = {}
        def travado(req):
            solta.wait(10)
            try:
                req.fulfill(body="tarde"); tarde["ok"] = True  # ignorado: a requisição já seguiu
            except Exception as e:  # noqa: BLE001
                tarde["erro"] = e
        try:
            n.route("*/x?trava*", travado)
            n.get(base + "/")
            t0 = time.monotonic()
            texto = n.execute_async_script("const ok=arguments[arguments.length-1];fetch('/x?trava').then(r=>r.text()).then(ok)") \
                if hasattr(n, "execute_async_script") else None
            if texto is None:
                n.execute_script("window.r=null;fetch('/x?trava').then(r=>r.text()).then(t=>window.r=t)")
                n.wait_for_function("window.r!==null", timeout=10); texto = n.execute_script("return window.r")
            dt = time.monotonic() - t0
            solta.set(); time.sleep(0.3)
            return texto == "original" and 0.8 < dt < 5 and n.fila_eventos()["prazos_vencidos"] == 1 and tarde == {"ok": True} \
                or (texto, dt, tarde, n.fila_eventos())
        finally:
            solta.set(); n.quit()
    t("4_prazo_vencido_requisicao_segue", prazo_vencido_segue)

    def handler_no_prazo_funciona():
        n = abrir(prazo_route=5)
        try:
            n.route("*/x?troca*", lambda req: req.fulfill(body="trocado", content_type="text/plain"))
            n.get(base + "/")
            n.execute_script("window.r=null;fetch('/x?troca').then(r=>r.text()).then(t=>window.r=t)")
            n.wait_for_function("window.r!==null", timeout=10)
            return n.execute_script("return window.r") == "trocado" and n.fila_eventos()["prazos_ativos"] == 0
        finally:
            n.quit()
    t("4_handler_rapido_continua_valendo", handler_no_prazo_funciona)

    def relogio_cancela():
        r = _Relogio(); chamou = []
        tok = r.agendar(0.2, lambda: chamou.append(1)); r.cancelar(tok)
        r.agendar(0.1, lambda: chamou.append(2))
        time.sleep(0.5); r.parar()
        return chamou == [2]
    t("4_relogio_cancela_prazo", relogio_cancela)

    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram. Falhas: {falhas or 'nenhuma'}")
    srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
