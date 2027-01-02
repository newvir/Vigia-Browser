#!/usr/bin/env python3
"""Testes de regressão da 0.6.0 (navegação, diálogos e abas):

- com um alert, confirm, prompt ou beforeunload aberto, um comando que precisa da página falha na hora com
  UnexpectedAlertOpenException em vez de esperar o timeout, e accept_alert()/dismiss_alert() continuam valendo;
- get(), e quem espera o 'load', segue a página que manda para outra por JavaScript;
- get() de um download volta normalmente;
- alertas em sequência, popup que já abre com alerta e switch_to_tab() para uma aba fechada.

    python tests/test_060_navegacao.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, os, sys, tempfile, threading, time, warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import vigia  # noqa: E402
from vigia import By, CDPError, Keys, Navegador, expect  # noqa: E402

# No código antigo a exceção não existe: o teste tem de falhar, não parar.
Alerta = getattr(vigia, "UnexpectedAlertOpenException", type("SemExcecao", (Exception,), {}))
warnings.simplefilter("ignore", RuntimeWarning)

PAGINAS = {
    "/ok": "<title>ok</title><p id=p>ok</p>",
    "/fim": "<title>fim</title>",
    "/js": "<title>js</title><script>location.href='/fim'</script>",
    "/js2": "<title>js2</title><script>location.replace('/js')</script>",
    "/alerta": "<title>alerta</title><script>alert('ao carregar')</script><p id=p>p</p>",
    "/botoes": "<title>botoes</title><button id=b style='width:200px;height:60px'>b</button>"
               "<button id=m style='width:200px;height:60px' onmousedown=\"alert('mouse')\">m</button>"
               "<input id=i onkeydown=\"if(event.key=='Enter')window.r=confirm('enviar?')\">",
    "/sair": "<title>sair</title><button id=b style='width:200px;height:60px'>b</button>"
             "<script>onbeforeunload=e=>{e.preventDefault();return 'x'}</script>",
}


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        p = self.path.split("?")[0]
        if p == "/204":
            self.send_response(204); self.end_headers(); return
        if p == "/lento":
            time.sleep(1)
        corpo = PAGINAS.get(p, "<title>outra</title>").encode()
        self.send_response(200)
        if p == "/arquivo":
            self.send_header("Content-Disposition", "attachment; filename=a.bin")
        self.send_header("Content-Type", "application/octet-stream" if p == "/arquivo" else "text/html")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        try:
            self.wfile.write(corpo)
        except OSError:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default=os.environ.get("VIGIA_CHROME"))
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    B = f"http://127.0.0.1:{srv.server_port}"
    resultados = []
    tmp = tempfile.TemporaryDirectory()
    nav = Navegador(a.chrome, pasta_download=tmp.name)
    nav._conn.timeout = 8  # no código antigo cada comando preso espera isto; no padrão seriam 30 s
    RAPIDO = 4             # com folga para máquina lenta; o normal é menos de 0,5 s

    def caso(nome, fn):
        aba = nav.new_tab()
        t0 = time.monotonic()
        try:
            fn(aba)
            ok, erro = True, ""
        except Exception as e:  # noqa: BLE001
            ok, erro = False, f" -> {type(e).__name__}: {e}"
        resultados.append(ok)
        print(f"{'OK   ' if ok else 'FALHA'} {nome} ({time.monotonic() - t0:.1f} s){erro}", flush=True)
        for t in list(nav.tabs):
            if t is not nav.tabs[0]:
                nav.close_tab(t)

    def levanta(fn, tipo=Alerta):
        t0 = time.monotonic()
        try:
            r = fn()
        except tipo as e:
            dt = time.monotonic() - t0
            assert dt < RAPIDO, f"demorou {dt:.1f} s"
            return e
        raise AssertionError(f"não levantou {tipo.__name__}: {r!r}")

    def abrir_alerta(aba, js="alert('oi')"):
        aba.execute_script(f"setTimeout(()=>{{window.r={js}}},0)")
        aba.wait_alert(5)

    def comandos_falham_na_hora(aba):
        aba.get(B + "/botoes")
        abrir_alerta(aba)
        for fn in (lambda: aba.title, lambda: aba.execute_script("return 1"), lambda: aba.find_element(By.ID, "b"),
                   lambda: aba.get_screenshot_as_png(), lambda: aba.locator("#b").click(timeout=6),
                   lambda: expect(aba.locator("#b")).to_be_visible(timeout=6),
                   lambda: aba.get(B + "/ok"), lambda: aba.refresh(), lambda: aba.back()):
            e = levanta(fn)
            assert e.alert_text == "oi" and e.tipo == "alert" and "accept_alert" in str(e), e
        assert aba.cdp("Network.getCookies")["cookies"] == []  # o navegador responde sozinho
        assert aba.alert_text == "oi", "o alerta tinha de continuar aberto"
        aba.accept_alert()
        assert aba.title == "botoes" and aba.alert_text is None

    def script_que_abre_alerta(aba):
        aba.get(B + "/ok")
        t0 = time.monotonic()
        assert aba.execute_script("alert('do script'); return 5") is None
        assert time.monotonic() - t0 < RAPIDO, "o execute_script esperou o timeout"
        assert aba.alert_text == "do script"
        levanta(lambda: aba.title)
        aba.dismiss_alert()
        assert aba.execute_script("return 7") == 7
        abrir_alerta(aba, "prompt('nome?','x')")
        aba.accept_alert("Ana")
        assert aba.execute_script("return r") == "Ana"

    def alerta_no_meio_de_um_comando(aba):
        aba.get(B + "/ok")
        e = levanta(lambda: aba.execute_async_script("setTimeout(()=>alert('meio'),100)", timeout=20))
        assert e.alert_text == "meio"
        aba.accept_alert()
        # Quem responde ao alerta em outra thread não perde o comando em andamento.
        th = threading.Thread(target=lambda: (aba.wait_alert(5), aba.accept_alert()))
        th.start()
        r = aba.execute_async_script("const f=arguments[0];setTimeout(()=>{alert('x');setTimeout(()=>f(9),600)},50)")
        th.join()
        assert r == 9, r

    def mouse_e_teclado(aba):
        aba.get(B + "/botoes")
        t0 = time.monotonic()
        aba.find_element(By.ID, "m").click()
        assert aba.wait_alert(2) == "mouse"
        aba.accept_alert()
        aba.find_element(By.ID, "i").send_keys(Keys.ENTER)
        assert aba.wait_alert(2) == "enviar?"
        aba.accept_alert()
        assert aba.execute_script("return r") is True
        assert time.monotonic() - t0 < 2 * RAPIDO, "esperou o timeout"

    def beforeunload(aba):
        aba.get(B + "/sair")
        aba.find_element(By.ID, "b").click()  # o Chrome só pergunta se a pessoa já mexeu na página
        for responder, titulo in (("dismiss_alert", "sair"), ("accept_alert", "ok")):
            e = levanta(lambda: aba.get(B + "/ok"))
            assert e.tipo == "beforeunload", e.tipo
            if responder == "accept_alert":
                with aba.expect_navigation(10):
                    aba.accept_alert()
            else:
                aba.dismiss_alert()
            assert aba.title == titulo, aba.title

    def alertas_em_sequencia(aba):
        # O segundo alerta podia abrir antes de accept_alert() voltar, e o Vigia esquecia dele.
        aba.get(B + "/ok")
        original = aba._conn.send

        def lento(metodo, *args, **kw):
            r = original(metodo, *args, **kw)
            if metodo == "Page.handleJavaScriptDialog":
                time.sleep(0.3)  # o aviso do segundo alerta chega antes de accept_alert() continuar
            return r
        abrir_alerta(aba, "(alert(1),alert(2))")
        aba._conn.send = lento
        try:
            aba.accept_alert()
        finally:
            del aba._conn.send
        assert aba.wait_alert(2) == "2"
        aba.accept_alert()
        assert aba.title == "ok"

    def alerta_fechado_por_cdp(aba):
        # Fechado sem accept_alert(), o aviso antigo fazia a espera seguinte voltar antes da página carregar.
        aba.get(B + "/ok")
        abrir_alerta(aba)
        aba.cdp("Page.handleJavaScriptDialog", {"accept": True})
        aba._conn.sincronizar()
        assert not aba._dialog_event.is_set(), "o aviso do alerta ficou ligado"
        assert aba.title == "ok"

    def popup_com_alerta(aba):
        aba.get(B + "/ok")
        with nav.expect_page(6) as info:
            aba.execute_script("setTimeout(()=>{window.p=open('/alerta')},0)")
        assert info.value.wait_alert(5) == "ao carregar"
        info.value.accept_alert()
        assert info.value.title == "alerta"

    def redireciona_por_js(aba):
        for p in ("/js", "/js2"):
            aba.get(B + p, timeout=8)
            fim = time.monotonic() + 5
            while aba.title != "fim" and time.monotonic() < fim:
                time.sleep(0.05)
            assert aba.current_url == B + "/fim", aba.current_url
        aba.get(B + "/ok")
        with aba.expect_navigation(8):
            aba.execute_script("location.href='/js'")

    def get_de_download(aba):
        aba.get(B + "/ok")
        aba.get(B + "/arquivo")
        assert os.path.basename(nav.wait_download(10)) == "a.bin" and aba.title == "ok"
        e = levanta(lambda: aba.get(B + "/204"), CDPError)
        assert "204" in str(e).split("ERR_ABORTED")[1], e
        assert aba.title == "ok"

    def switch_para_aba_fechada(aba):
        outra = nav.new_tab(B + "/fim")
        nav.close_tab(outra)
        aba.get(B + "/ok")
        nav.switch_to_tab(aba)
        levanta(lambda: nav.switch_to_tab(outra), CDPError)
        assert nav.title == "ok"

    try:
        caso("alerta aberto: os comandos falham na hora e o alerta continua lá", comandos_falham_na_hora)
        caso("execute_script que abre alerta ou prompt volta na hora", script_que_abre_alerta)
        caso("alerta que abre no meio de um comando", alerta_no_meio_de_um_comando)
        caso("alerta aberto no mousedown e no Enter", mouse_e_teclado)
        caso("beforeunload: get() avisa, aceitar sai e recusar fica", beforeunload)
        caso("alert seguido de alert: o segundo não se perde", alertas_em_sequencia)
        caso("alerta fechado por cdp() não deixa aviso antigo", alerta_fechado_por_cdp)
        caso("popup que abre com alerta é entregue", popup_com_alerta)
        caso("get() segue redirecionamento por JavaScript", redireciona_por_js)
        caso("get() de um download volta; de um 204 explica", get_de_download)
        caso("switch_to_tab() para aba fechada mantém a atual", switch_para_aba_fechada)
    finally:
        nav.quit()
        srv.shutdown()
        tmp.cleanup()
    print(f"\n{sum(resultados)}/{len(resultados)} passaram")
    sys.exit(0 if all(resultados) else 1)


if __name__ == "__main__":
    main()
