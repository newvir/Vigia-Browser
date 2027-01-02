#!/usr/bin/env python3
"""Testes de regressão da 0.6.0, área de rede: route(), espera de rede parada, HAR, cabeçalhos, offline e throttle.

    python tests/test_060_rede.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, json, os, sys, tempfile, threading, time, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, ".."))
from vigia import Navegador  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)


class Site:
    """Servidor de teste; `vistos` guarda (método, caminho, cabeçalhos) do que chegou nele."""

    def __init__(self):
        dono = self
        self.vistos = []

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def responder(self, status, corpo=b"", extra=(), tipo="text/html"):
                self.send_response(status)
                for k, v in [("Content-Type", tipo), *extra]:
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_GET(self):
                corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                dono.vistos.append((self.command, self.path, dict(self.headers)))
                p = self.path
                cors = [("Access-Control-Allow-Origin", "*"), ("Access-Control-Allow-Headers", "x-a"),
                        ("Access-Control-Max-Age", "600")]
                try:
                    if p.startswith("/nunca"):
                        time.sleep(20)
                        self.close_connection = True
                    elif p.startswith("/aos-poucos"):  # o documento chega em duas partes, com uma pausa longa
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html")
                        self.send_header("Connection", "close")
                        self.end_headers()
                        self.wfile.write(b"<title>parte</title>" + b"<p>x</p>" * 500)
                        self.wfile.flush()
                        time.sleep(2.5)
                        self.wfile.write(b"<i id=fim></i>")
                        self.close_connection = True
                    elif p.startswith("/partes"):
                        self.send_response(200)
                        self.send_header("Content-Length", "10")
                        self.end_headers()
                        self.wfile.write(b"12345")
                        self.wfile.flush()
                        time.sleep(0.7)
                        self.wfile.write(b"67890")
                    elif p.startswith("/lento"):
                        time.sleep(1.2)
                        self.responder(200, b"lento")
                    elif p.startswith("/redir"):
                        self.responder(302, extra=[("Location", "/final")])
                    elif p.startswith("/520"):
                        self.responder(520, b"fora")
                    elif p.startswith("/senha"):
                        ok = self.headers.get("Authorization")
                        self.responder(200 if ok else 401, b"x", [] if ok else [("WWW-Authenticate", 'Basic realm="s"')])
                    elif p.startswith("/worker.js"):
                        self.responder(200, b"postMessage('pronto')", tipo="text/javascript")
                    elif p.startswith("/eco"):
                        self.responder(200, b"eco:" + corpo)
                    elif p.startswith("/api"):
                        self.responder(200, b"api", cors)
                    else:
                        self.responder(200, b"<title>ok</title>")
                except OSError:
                    pass
            do_POST = do_OPTIONS = do_GET

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.porta = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def caminhos(self):
        return [v[1] for v in self.vistos if v[1] != "/favicon.ico"]  # só o Chrome completo pede o favicon


def js(nav, corpo, limite_ms=6000):
    """Roda um corpo async na página; devolve 'PENDURADA' se ele não terminar e 'ERRO ...' se ele falhar."""
    return nav.execute_async_script(
        "const cb=arguments[arguments.length-1];Promise.race([(async()=>{%s})(),"
        "new Promise(r=>setTimeout(()=>r('PENDURADA'),%d))]).then(cb,e=>cb('ERRO '+e))" % (corpo, limite_ms))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    site = Site()
    base = f"http://127.0.0.1:{site.porta}"
    outra = f"http://localhost:{site.porta}"  # outra origem, mesmo servidor
    pasta = tempfile.TemporaryDirectory(prefix="vigia-rede-")
    har = os.path.join(pasta.name, "t.har")
    resultados = []

    def caso(nome, fn):
        t0 = time.monotonic()
        nav = None
        try:
            nav = Navegador(a.chrome, timeout=15)
            nav.get(base + "/")
            site.vistos.clear()
            fn(nav)
            resultados.append((nome, True, ""))
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False, f"{type(e).__name__}: {e}"))
        finally:
            if nav:
                nav.quit()
        print(f"{'ok ' if resultados[-1][1] else 'ERRO'} {nome} ({time.monotonic() - t0:.1f} s) {resultados[-1][2]}",
              flush=True)

    def igual(v, esperado):
        assert v == esperado, f"{v!r} != {esperado!r}"

    STATUS = "return (await fetch('%s')).status"
    TEXTO = "return await (await fetch('%s')).text()"

    def padrao_que_falha(nav):
        nav.route(lambda u: u.split("?")[1] == "x", lambda r: r.abort())
        igual(js(nav, STATUS % "/a"), 200)

    def handler_com_sys_exit(nav):
        nav.route("*/a", lambda r: sys.exit(1))
        igual(js(nav, STATUS % "/a"), 200)

    def glob_com_colchetes(nav):
        nav.route("*/a?filtro[nome]=x", lambda r: r.fulfill(body="simulada"))
        nav.route("*/b[12]", lambda r: r.fulfill(body="conjunto"))
        igual(js(nav, TEXTO % "/a?filtro[nome]=x"), "simulada")
        igual(js(nav, TEXTO % "/b2"), "conjunto")

    def status_fora_da_lista(nav):
        nav.route("*/a", lambda r: r.fulfill(status=520, body="x"))
        igual(js(nav, STATUS % "/a"), 520)
        assert "/a" not in site.caminhos(), "a requisição simulada foi à rede"

    def cabecalhos_repetidos(nav):
        nav.route("*/a", lambda r: r.fulfill(body="x", headers={"Set-Cookie": ["a=1", "b=2"], "content-type": "text/plain"},
                                             content_type="application/json"))
        igual(js(nav, "return (await fetch('/a')).headers.get('content-type')"), "application/json")
        igual(nav.execute_script("return document.cookie"), "a=1; b=2")

    def corpo_binario(nav):
        vistos = []
        nav.route("*/a", lambda r: (vistos.append(r.post_data_bytes), r.continue_()))
        js(nav, "await fetch('/a',{method:'POST',body:new Uint8Array([0,255,254,65,128])});await fetch('/a')")
        igual(vistos, [b"\x00\xff\xfeA\x80", None])

    def consulta_cors(nav):
        nav.route("*/api/*", lambda r: r.fulfill(body="simulada", headers={"Access-Control-Allow-Origin": "*"}))
        igual(js(nav, "return await (await fetch('%s/api/x',{method:'PUT',headers:{'X-A':'1'},body:'{}'})).text()" % outra),
              "simulada")

    def cabecalho_extra_numero(nav):
        nav.set_extra_headers({"X-N": 7})
        nav.get(base + "/h")
        pedido = next(v for v in site.vistos if v[1] == "/h")  # o Chrome completo também pede o favicon
        igual(pedido[2].get("X-N"), "7")

    def senha_numerica(nav):
        nav.authenticate("ana", 1234)
        igual(js(nav, STATUS % "/senha"), 200)

    def parada_com_worker(nav):
        nav.wait_for_network_idle()
        igual(js(nav, "const w=new Worker('/worker.js');return await new Promise(r=>w.onmessage=e=>r(e.data))"), "pronto")
        nav.wait_for_network_idle(timeout=8)

    def parada_documento_aos_poucos(nav):
        nav.wait_for_network_idle()
        nav.execute_script("location.href='/aos-poucos'")
        fim = time.monotonic() + 10
        while nav.title != "parte" and time.monotonic() < fim:
            time.sleep(0.05)
        nav.wait_for_network_idle()
        assert nav.execute_script("return !!document.getElementById('fim')"), "voltou com o documento pela metade"

    def parada_na_primeira_chamada(nav):
        time.sleep(0.8)
        t0 = time.monotonic()
        nav.wait_for_network_idle(ocioso_ms=500)
        dt = time.monotonic() - t0
        assert dt >= 0.45, f"voltou em {dt:.3f} s sem observar a rede"

    def resposta_de_redirecionamento(nav):
        vistos = []
        nav.on_response(lambda r: vistos.append((r["status"], r["url"].rsplit("/", 1)[1])))
        js(nav, STATUS % "/redir")
        time.sleep(0.3)
        igual([v for v in vistos if v[1] != "favicon.ico"], [(302, "redir"), (200, "final")])

    def corpo_dentro_do_on_response(nav):
        corpos = []

        def ver(r):
            if not r["url"].endswith("/partes"):
                return
            try:
                corpos.append(nav.response_body(r["request_id"]))
            except Exception as e:  # noqa: BLE001
                corpos.append(str(e))
        nav.on_response(ver)
        js(nav, TEXTO % "/partes")
        time.sleep(0.5)
        igual(corpos, [b"1234567890"])

    def offline_guarda_o_throttle(nav):
        nav.throttle(latencia_ms=500)
        nav.set_offline(True)
        nav.set_offline(False)
        dt = js(nav, "const t=performance.now();await fetch('/a');return performance.now()-t")
        assert dt > 400, f"o throttle se perdeu: {dt:.0f} ms"
        nav.set_offline(True)
        nav.throttle(latencia_ms=1)
        v = js(nav, STATUS % "/b")
        assert str(v).startswith("ERRO"), f"throttle() religou a internet: {v}"

    def har_valido(nav):
        nav.start_har()
        js(nav, "await fetch('/eco?vazio=&y=1',{method:'POST',headers:{'content-type':'text/plain'},body:'é'})")
        nav.stop_har(har)
        with open(har, encoding="utf-8") as f:
            e = next(x for x in json.load(f)["log"]["entries"] if "/eco" in x["request"]["url"])
        igual(e["request"]["queryString"], [{"name": "vazio", "value": ""}, {"name": "y", "value": "1"}])
        igual(e["request"]["bodySize"], 2)
        igual(e["request"]["postData"], {"mimeType": "text/plain", "text": "é"})
        t = e["timings"]
        assert abs(e["time"] - t["send"] - t["wait"] - t["receive"]) < 0.001 and min(t.values()) >= 0, (e["time"], t)

    def har_fiel(nav):
        nav.start_har()
        js(nav, "await fetch('/520');const c=new AbortController();setTimeout(()=>c.abort(),200);"
                "await fetch('/nunca',{signal:c.signal}).catch(e=>0);"
                "await fetch('/eco',{method:'POST',body:'um'});await fetch('/eco',{method:'POST',body:'dois'})")
        nav.stop_har(har)
        site.vistos.clear()
        nav.route_from_har(har)
        igual(js(nav, STATUS % "/520"), 520)
        v = js(nav, STATUS % "/nunca")
        assert str(v).startswith("ERRO"), f"uma requisição que falhou na gravação virou {v}"
        for corpo in ("dois", "um", "dois"):
            igual(js(nav, "return await (await fetch('/eco',{method:'POST',body:'%s'})).text()" % corpo), "eco:" + corpo)
        igual(site.caminhos(), [])

    def har_cors(nav):
        pedir = "return await (await fetch('%s/api/x',{headers:{'X-A':'1'}})).text()" % outra
        igual(js(nav, pedir), "api")  # a consulta OPTIONS fica guardada no Chrome e não entra na gravação
        nav.start_har()
        igual(js(nav, pedir), "api")
        nav.stop_har(har)
        nav2 = Navegador(a.chrome, timeout=15)
        try:
            nav2.get(base + "/")
            site.vistos.clear()
            nav2.route_from_har(har)
            igual(js(nav2, pedir), "api")
            igual(site.caminhos(), [])
        finally:
            nav2.quit()

    def har_sem_comecar(nav):
        try:
            nav.stop_har(har)
        except RuntimeError as e:
            assert "start_har" in str(e), e
        else:
            raise AssertionError("stop_har() sem start_har() não avisou")

    caso("um padrão (função) que levanta exceção não pendura a requisição", padrao_que_falha)
    caso("sys.exit() no handler não pendura a requisição", handler_com_sys_exit)
    caso("glob com colchetes casa com a URL que tem colchetes", glob_com_colchetes)
    caso("fulfill(status=520) funciona e não vai à rede", status_fora_da_lista)
    caso("fulfill() com cabeçalho repetido e um só Content-Type", cabecalhos_repetidos)
    caso("post_data_bytes traz o corpo binário exato", corpo_binario)
    caso("API simulada em outra origem passa pela consulta de CORS", consulta_cors)
    caso("set_extra_headers() aceita número", cabecalho_extra_numero)
    caso("authenticate() com senha numérica não pendura a página", senha_numerica)
    caso("wait_for_network_idle() numa página com Worker", parada_com_worker)
    caso("wait_for_network_idle() espera o documento que chega aos poucos", parada_documento_aos_poucos)
    caso("a primeira chamada de wait_for_network_idle() observa a rede", parada_na_primeira_chamada)
    caso("on_response() avisa dos redirecionamentos", resposta_de_redirecionamento)
    caso("response_body() dentro de on_response() espera o corpo", corpo_dentro_do_on_response)
    caso("set_offline() e throttle() não desfazem um ao outro", offline_guarda_o_throttle)
    caso("HAR: tempos, query vazia, tamanho e tipo do corpo", har_valido)
    caso("HAR: reproduz status 520, falhas e POSTs pelo corpo, sem rede", har_fiel)
    caso("HAR: consulta de CORS que não foi gravada", har_cors)
    caso("stop_har() sem start_har() explica o erro", har_sem_comecar)
    site.srv.shutdown()
    site.srv.server_close()
    pasta.cleanup()
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
