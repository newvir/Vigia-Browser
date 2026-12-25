#!/usr/bin/env python3
"""Testes de regressão da 0.5.1: credenciais não seguem redirecionamento para outra origem, abas fechadas fora do Vigia
saem das listas, fill/is_editable respeitam o tipo do campo, async with fecha contextos, params antes do #fragmento e
User-Agent novo no cliente HTTP.

    python tests/test_regressao_051.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, asyncio, http.server, os, sys, threading, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import Navegador  # noqa: E402

RECEBIDO = {}


def servidor(nome, extra=None):
    class H(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_GET(self):
            RECEBIDO.setdefault(nome, []).append({"path": self.path, "auth": self.headers.get("Authorization"),
                                                  "proxy": self.headers.get("Proxy-Authorization"),
                                                  "cookie": self.headers.get("Cookie"),
                                                  "ua": self.headers.get("User-Agent")})
            if extra and extra(self):
                return
            b = b"<title>ok</title>ok"
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    s.handle_error = lambda *x: None
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    sb = servidor("B")
    pb = sb.server_address[1]

    def redirecionar(h):
        if h.path.startswith("/ir-fora"):      # outra origem: localhost em vez de 127.0.0.1
            destino = f"http://localhost:{pb}/destino"
        elif h.path.startswith("/ir-porta"):   # mesmo host, outra porta
            destino = f"http://127.0.0.1:{pb}/destino"
        elif h.path.startswith("/ir-dentro"):  # mesma origem
            destino = "/final"
        else:
            return False
        h.send_response(302)
        h.send_header("Location", destino)
        h.send_header("Content-Length", "0")
        h.end_headers()
        return True
    sa = servidor("A", redirecionar)
    pa = sa.server_address[1]
    A = f"http://127.0.0.1:{pa}"
    res = {}

    def t(nome, fn):
        t0 = time.perf_counter()
        try:
            r = fn()
            ok = r is True
            err = "" if ok else f"resultado: {r!r}"[:300]
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {str(e)[:200]}"
        res[nome] = ok
        print(f"{'OK   ' if ok else 'FALHA'} {nome:48} {(time.perf_counter()-t0)*1000:8.1f} ms {err}", flush=True)

    nav = Navegador(binario=a.chrome)
    segredo = {"Authorization": "Bearer SECRETO", "proxy-authorization": "Basic X", "cookie": "sid=SECRETO"}
    try:
        # 1. credenciais não seguem para outra origem
        def credenciais():
            RECEBIDO.clear()
            nav.http.get(A + "/ir-fora", headers=segredo)
            fora = RECEBIDO["B"][-1]
            nav.http.get(A + "/ir-porta", headers=segredo)
            porta = RECEBIDO["B"][-1]
            nav.http.get(A + "/ir-dentro", headers=segredo)
            dentro = RECEBIDO["A"][-1]
            r = (fora["auth"], fora["proxy"], fora["cookie"], porta["auth"], porta["cookie"],
                 dentro["path"], dentro["auth"], dentro["cookie"])
            return r == (None, None, None, None, None, "/final", "Bearer SECRETO", "sid=SECRETO") or r
        t("1_credenciais_nao_vao_para_outra_origem", credenciais)

        def cookies_do_destino():
            # no destino, valem os cookies que o navegador tem para ele (não os da origem)
            nav.get(f"http://localhost:{pb}/")
            nav.add_cookie({"name": "do_destino", "value": "1"})
            nav.get(A + "/")
            nav.add_cookie({"name": "da_origem", "value": "1"})
            RECEBIDO.clear()
            nav.http.get(A + "/ir-fora")
            return RECEBIDO["B"][-1]["cookie"] == "do_destino=1" or RECEBIDO["B"][-1]
        t("1b_cookies_recalculados_no_destino", cookies_do_destino)

        # 2. aba fechada fora do Vigia sai de todas as listas
        def abas_fechadas():
            c = nav.new_context()
            for _ in range(30):
                p = c.new_page()  # o Chrome só deixa o script fechar a aba que não navegou (ou que ele abriu)
                p.execute_script("window.close()")
            fim = time.monotonic() + 5
            while (c.pages or len(nav.tabs) > 1) and time.monotonic() < fim:
                time.sleep(0.05)
            r = (len(c.pages), len(nav.tabs), len(nav._observador.vistos))
            c.close()
            return r == (0, 1, 0) or r
        t("2_window_close_sai_das_listas", abas_fechadas)

        def popups_fechados():
            nav.get(A + "/")
            for _ in range(20):
                with nav.expect_page(timeout=10) as info:
                    nav.execute_script("window.open('/','_blank')")
                info.value.execute_script("window.close()")
            fim = time.monotonic() + 5
            while (len(nav.tabs) > 1 or nav._observador.vistos) and time.monotonic() < fim:
                time.sleep(0.05)
            return (len(nav.tabs), len(nav._observador.vistos)) == (1, 0) or (len(nav.tabs), nav._observador.vistos)
        t("2b_popups_fechados_nao_acumulam", popups_fechados)

        def ciclos():
            for _ in range(200):
                c = nav.new_context()
                c.new_page()
                c.new_page()
                c.close()
            ctxs = nav.cdp_browser("Target.getBrowserContexts")["browserContextIds"]
            r = (len(nav.tabs), len(nav.contexts), len(ctxs), len(nav._observador.vistos),
                 len(nav._conn._listeners) < 40)
            return r == (1, 0, 0, 0, True) or (r, len(nav._conn._listeners))
        t("2c_200_contextos_sem_sobra", ciclos)

        def ultima_aba():
            # a última aba fechada por window.close(): o navegador abre outra em branco e continua usável
            t_ = nav.new_tab()
            for velha in [x for x in nav.tabs if x is not t_]:
                nav.close_tab(velha)
            t_.execute_script("window.close()")
            fim = time.monotonic() + 5
            while (not nav.tabs or nav.tabs[0].target_id == t_.target_id) and time.monotonic() < fim:
                time.sleep(0.05)
            if not nav.tabs or nav.tabs[0].target_id == t_.target_id:
                return "a aba fechada continuou na lista"
            time.sleep(0.3)
            nav.current_tab = nav.tabs[-1]
            nav.get(A + "/")
            return (len(nav.tabs), nav.title) == (1, "ok") or (len(nav.tabs), nav.title)
        t("2d_ultima_aba_fechada_abre_outra", ultima_aba)

        # 3. fill e is_editable por tipo
        def tipos():
            nav.get("data:text/html,<input type=checkbox id=c><input type=radio id=r><input type=file id=f>"
                    "<input type=range id=g><input type=color id=k><input type=submit id=s><select id=l><option>a"
                    "</select><input id=t><input type=email id=e><input type=date id=d><textarea id=a></textarea>"
                    "<input id=ro readonly><input id=x type=foo><div id=ce contenteditable>x</div>")
            ed = {i: nav.locator("#" + i).is_editable() for i in ("c", "r", "f", "g", "k", "s", "l", "t", "e", "d", "a",
                                                                    "ro", "x", "ce")}
            esperado = {"c": False, "r": False, "f": False, "g": False, "k": False, "s": False, "l": False, "t": True,
                        "e": True, "d": True, "a": True, "ro": False, "x": True, "ce": True}
            erros = {}
            for i, dica in (("c", "check()"), ("f", "set_input_files()"), ("l", "select_option()"), ("g", "não aceita")):
                t0 = time.monotonic()
                try:
                    nav.locator("#" + i).fill("1", timeout=5)
                    erros[i] = "aceitou"
                except ValueError as e:
                    erros[i] = dica in str(e) and time.monotonic() - t0 < 1   # falha na hora, sem esperar 5 s
            nav.locator("#d").fill("2026-12-25")
            nav.locator("#e").fill("eu@x.com")
            vals = (nav.locator("#d").input_value(), nav.locator("#e").input_value())
            r = (ed == esperado, erros, vals)
            return r == (True, {"c": True, "f": True, "l": True, "g": True}, ("2026-12-25", "eu@x.com")) or (ed, r)
        t("3_fill_e_is_editable_por_tipo", tipos)

        # 4. params antes do fragmento
        def fragmento():
            RECEBIDO.clear()
            nav.http.get(f"http://127.0.0.1:{pb}/pagina#secao", params={"q": "notícias"})
            nav.http.get(f"http://127.0.0.1:{pb}/pagina?a=1#secao", params={"q": "x"})
            r = [x["path"] for x in RECEBIDO["B"]]
            return r == ["/pagina?q=not%C3%ADcias", "/pagina?a=1&q=x"] or r
        t("4_params_antes_do_fragmento", fragmento)

        # 6. User-Agent alterado vale no pedido seguinte
        def ua_novo():
            RECEBIDO.clear()
            nav.http.get(f"http://127.0.0.1:{pb}/x")
            nav.set_user_agent("Teste/1")
            nav.http.get(f"http://127.0.0.1:{pb}/x")
            nav.emulate_device("iPhone 13")
            nav.http.get(f"http://127.0.0.1:{pb}/x")
            nav.cdp("Emulation.setUserAgentOverride", {"userAgent": "Teste/3"})
            nav.http.get(f"http://127.0.0.1:{pb}/x")
            uas = [x["ua"] for x in RECEBIDO["B"]]
            r = ("HeadlessChrome" in uas[0], uas[1], "iPhone" in uas[2], uas[3])
            return r == (True, "Teste/1", True, "Teste/3") or uas
        t("6_user_agent_novo_no_http", ua_novo)
    finally:
        nav.quit()

    # 5. async with fecha o contexto
    def assincrono():
        from vigia.aio import iniciar

        async def m():
            async with await iniciar(binario=a.chrome) as n:
                async with await n.new_context() as ctx:
                    await ctx.new_page(A + "/")
                fechado = ctx._obj.fechado
                restam = len((await n.cdp_browser("Target.getBrowserContexts"))["browserContextIds"])
                return fechado, restam
        r = asyncio.run(m())
        return r == (True, 0) or r
    t("5_async_with_fecha_contexto", assincrono)

    sa.shutdown()
    sb.shutdown()
    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram. Falhas: {falhas or 'nenhuma'}")
    return not falhas


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
