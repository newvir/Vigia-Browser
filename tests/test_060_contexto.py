#!/usr/bin/env python3
"""Testes de regressão da 0.6.0 para contextos (new_context) e popups:

- cabeçalhos, user agent, idioma, scripts, rotas e login do contexto valem já no primeiro pedido de um popup;
- um contexto com locale recebe os popups que dividem o processo com a página que os abriu;
- a localização de um contexto funciona nele e não libera a permissão nos outros;
- opção inválida não deixa contexto nem aba para trás; várias threads dividem um observador só.

    python tests/test_060_contexto.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, base64, http.server, logging, os, sys, tempfile, threading, time, warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import Navegador  # noqa: E402
from vigia.cdp import CDPError  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)
logging.getLogger("vigia").setLevel(logging.ERROR)
threading.excepthook = lambda a: print(f"  (thread {a.thread.name}: {a.exc_type.__name__}: {a.exc_value})", flush=True)


class Site:
    """Guarda os cabeçalhos de cada pedido. /pede exige a senha site:certa."""

    def __init__(self):
        dono = self
        self.vistos = []

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                dono.vistos.append((self.path, dict(self.headers)))
                status = 200
                if self.path.startswith("/pede"):
                    certa = "Basic " + base64.b64encode(b"site:certa").decode()
                    status = 200 if self.headers.get("Authorization") == certa else 401
                corpo = (f"<title>{status}{self.path}</title><script>window.visto=window.__ini||null</script>"
                         "<a id=normal target=_blank href=/normal>a</a>"
                         "<a id=noopener rel=noopener target=_blank href=/noopener>b</a>").encode()
                self.send_response(status)
                if status == 401:
                    self.send_header("WWW-Authenticate", 'Basic realm="site"')
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def pedidos(self, caminho):
        return [h for p, h in list(self.vistos) if p == caminho]


def permissao(aba, nome):
    return aba.execute_async_script("const cb=arguments[1];navigator.permissions.query({name:arguments[0]})"
                                    ".then(r=>cb(r.state))", nome)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    site = Site()
    U = site.url
    resultados = []

    def caso(nome, fn, **opcoes):
        t0 = time.monotonic()
        try:
            nav = Navegador(a.chrome, timeout=15, **opcoes)
            try:
                fn(nav)
            finally:
                nav.quit()
            resultados.append((nome, True, ""))
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False, f"{type(e).__name__}: {e}"))
        print(f"{'ok ' if resultados[-1][1] else 'ERRO'} {nome} ({time.monotonic() - t0:.1f} s) {resultados[-1][2]}",
              flush=True)

    def abrir(ctx, aba, js):
        with ctx.expect_page(timeout=10) as info:
            aba.execute_script(js)
        info.value.wait_load()
        return info.value

    ABRIR = {"/janela": "window.open('/janela')", "/normal": "document.querySelector('#normal').click()",
             "/noopener": "document.querySelector('#noopener').click()"}

    def primeiro_pedido(nav):
        ctx = nav.new_context(extra_headers={"X-Time": "a"}, user_agent="Agente-X", timezone="Asia/Tokyo",
                              viewport=(500, 400))
        ctx.add_init_script("window.__ini = 7")
        pausados = []
        ctx.route("*", lambda r: (pausados.append(r.url), r.continue_()))
        p = ctx.new_page(U + "/")
        for caminho, js in ABRIR.items():
            pop = abrir(ctx, p, js)
            h = site.pedidos(caminho)[0]
            assert h.get("X-Time") == "a" and h["User-Agent"] == "Agente-X", f"{caminho}: {h}"
            assert U + caminho in pausados, f"{caminho} não passou pelo route"
            r = pop.execute_script("return [window.visto, innerWidth, new Date().getTimezoneOffset()].join()")
            assert r == "7,500,-540", f"{caminho}: {r}"
            assert pop in ctx.pages and pop in nav.tabs and pop.opener is p

    def rota_responde_popup(nav):
        ctx = nav.new_context()
        ctx.route("*/falsa", lambda r: r.fulfill(body="<title>da rota</title>", content_type="text/html"))
        pop = abrir(ctx, ctx.new_page(U + "/"), "window.open('/falsa')")
        assert pop.title == "da rota" and not site.pedidos("/falsa"), (pop.title, site.pedidos("/falsa"))

    def login_no_popup(nav):
        ctx = nav.new_context(http_credentials=("site", "certa"))
        pop = abrir(ctx, ctx.new_page(U + "/"), "window.open('/pede')")
        assert pop.title == "200/pede", pop.title

    def popup_com_locale(nav):
        # O popup divide o processo com quem o abriu; o Chrome recusava o segundo locale e a aba nunca chegava.
        ctx = nav.new_context(locale="pt-BR")
        pop = abrir(ctx, ctx.new_page(U + "/"), "window.open('/idioma')")
        assert pop.execute_script("return Intl.NumberFormat().resolvedOptions().locale") == "pt-BR"
        assert site.pedidos("/idioma")[0].get("Accept-Language", "").startswith("pt-BR"), site.pedidos("/idioma")

    def locale_no_leve(nav):
        ctx = nav.new_context(locale="pt-BR")
        ctx.new_page(U + "/")
        outra = ctx.new_page(U + "/")
        assert outra.execute_script("return Intl.NumberFormat().resolvedOptions().locale") == "pt-BR"
        ja = nav.new_context(locale="ja-JP").new_page(U + "/")
        assert ja.execute_script("return Intl.NumberFormat().resolvedOptions().locale") == "ja-JP"

    def localizacao_isolada(nav):
        ctx = nav.new_context(geolocation=(-23.5, -46.6))
        p = ctx.new_page(U + "/")
        nav.get(U + "/")
        estado = permissao(nav.current_tab, "geolocation")
        assert estado != "granted", "liberou a localização fora do contexto"
        lat = p.execute_async_script("const cb=arguments[0];navigator.geolocation.getCurrentPosition("
                                     "p=>cb(p.coords.latitude),e=>cb(e.message))")
        assert lat == -23.5, lat

    def permissoes_somam(nav):
        ctx = nav.new_context(permissions=["notifications"], geolocation=(1, 2))
        p = ctx.new_page(U + "/")
        ctx.grant_permissions(["clipboardReadWrite"])
        r = [permissao(p, n) for n in ("notifications", "geolocation", "clipboard-read")]
        assert r == ["granted"] * 3, r
        ctx.clear_permissions()
        assert permissao(p, "notifications") != "granted"

    def construtor_invalido(nav):
        for opcoes in ({"storage_state": "/nao/existe.json"}, {"permissions": ["inventada"]}):
            try:
                nav.new_context(**opcoes)
            except (OSError, CDPError):
                pass
            else:
                raise AssertionError(f"aceitou {opcoes}")
        no_chrome = nav._conn.send("Target.getBrowserContexts")["browserContextIds"]
        assert not nav.contexts and not no_chrome, (len(nav.contexts), len(no_chrome))

    def new_page_invalida(nav):
        ctx = nav.new_context(timezone="Nada/Nada")
        antes = len(nav._conn._listeners)
        for _ in range(3):
            try:
                ctx.new_page()
            except CDPError:
                pass
        alvos = lambda: len(nav._conn.send("Target.getTargets")["targetInfos"])  # noqa: E731
        fim = time.monotonic() + 5
        while alvos() > 1 and time.monotonic() < fim:
            time.sleep(0.05)
        assert alvos() == 1 and len(nav._conn._listeners) == antes, (alvos(), antes, len(nav._conn._listeners))

    def observador_unico(nav):
        barreira, ctxs = threading.Barrier(8), []

        def criar():
            barreira.wait()
            ctxs.append(nav.new_context())
        ths = [threading.Thread(target=criar) for _ in range(8)]
        [t.start() for t in ths]
        [t.join() for t in ths]
        p = ctxs[0].new_page(U + "/")
        abrir(ctxs[0], p, "window.open('/')")
        time.sleep(1)
        assert len(ctxs[0].pages) == 2, f"um popup entrou {len(ctxs[0].pages) - 1} vezes"

    def threads_sem_vazar(nav):
        nav.new_context().close()
        antes, erros = len(nav._conn._listeners), []

        def usar(i):
            try:
                for _ in range(3):
                    with nav.new_context(extra_headers={"X-N": str(i)}) as ctx:
                        p = ctx.new_page(U + "/")
                        p.add_cookie({"name": "n", "value": str(i)})
                        pop = abrir(ctx, p, f"window.open('/fio{i}')")
                        assert pop.execute_script("return document.cookie") == f"n={i}"
                assert {h.get("X-N") for h in site.pedidos(f"/fio{i}")} == {str(i)}, "cabeçalho de outro contexto"
            except Exception as e:  # noqa: BLE001
                erros.append(repr(e))
        ths = [threading.Thread(target=usar, args=(i,)) for i in range(5)]
        [t.start() for t in ths]
        [t.join() for t in ths]
        assert not erros, erros
        fim = time.monotonic() + 5
        while nav._observador.vistos and time.monotonic() < fim:
            time.sleep(0.05)
        sobra = (len(nav.tabs), len(nav.contexts), len(nav._observador.vistos), len(nav._observador.ultimas),
                 len(nav._conn._listeners) - antes)
        assert sobra == (1, 0, 0, 0, 0), sobra

    def download_em_contexto_aberto(nav):
        ctx = nav.new_context()
        with tempfile.TemporaryDirectory() as pasta:
            nav.set_download_dir(pasta)
            ctx.new_page(U + "/").execute_script("const a=document.createElement('a');a.href='data:text/plain,oi';"
                                                 "a.download='x.txt';document.body.append(a);a.click()")
            with open(nav.wait_download(timeout=8)) as f:
                assert f.read() == "oi"

    def proxy_sem_esquema(nav):
        ctx = nav.new_context(proxy="localhost:1")
        try:
            ctx.new_page("http://exemplo.test/")
        except CDPError as e:
            assert "ERR_PROXY_CONNECTION_FAILED" in str(e), e  # usou o proxy pedido (que não existe)

    caso("opções do contexto valem no primeiro pedido do popup", primeiro_pedido)
    caso("route() do contexto responde o popup", rota_responde_popup)
    caso("http_credentials entra no primeiro pedido do popup", login_no_popup)
    caso("contexto com locale recebe o popup", popup_com_locale)
    caso("duas abas com o mesmo locale no preset leve", locale_no_leve, preset="leve")
    caso("localização vale no contexto e só nele", localizacao_isolada)
    caso("grant_permissions() soma com as anteriores", permissoes_somam)
    caso("new_context() com opção inválida não deixa contexto", construtor_invalido)
    caso("new_page() com opção inválida não deixa aba", new_page_invalida)
    caso("contextos criados em threads não duplicam popups", observador_unico)
    caso("15 contextos com popup em 5 threads não vazam", threads_sem_vazar)
    caso("set_download_dir() vale em contexto já aberto", download_em_contexto_aberto)
    caso("proxy 'host:porta' sem esquema", proxy_sem_esquema)
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
