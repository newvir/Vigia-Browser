#!/usr/bin/env python3
"""Testes de regressão da 0.6.0: a versão assíncrona (vigia.aio) e o plugin do pytest.

    python tests/test_060_aio_pytest.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, asyncio, glob, http.server, importlib.metadata, os, subprocess, sys, tempfile, threading, time, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, ".."))
sys.path.insert(0, RAIZ)
from vigia import By, aio  # noqa: E402
from vigia import navegador as _nav  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)

PAGINA = ("<title>{}</title><a id=p target=_blank href=/popup>abrir</a><a id=l href=/destino>ir</a>"
          "<div id=d><b>oi</b></div>")


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        corpo = PAGINA.format(self.path).encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
        except OSError:
            pass


SUITE = '''
import pytest
H = "data:text/html,<title>x</title>"

@pytest.fixture
def entrada(aba):
    aba.get(H)
    raise RuntimeError("login falhou")

@pytest.fixture
def saida(aba):
    aba.get(H)
    yield aba
    raise RuntimeError("saida falhou")

def test_setup(entrada): pass
def test_teardown(saida): pass

@pytest.mark.parametrize("v", ["a/b", "a:b"])
def test_param(aba, v): assert 0

@pytest.mark.parametrize("v", [1, 2], ids=["x" * 180 + "1", "x" * 180 + "2"])
def test_longo(aba, v): assert 0

def test_chdir(aba, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert 0

def test_alerta(aba):
    aba.get(H)
    aba.execute_script("setTimeout(() => alert('oi'), 0)")
    aba.wait_alert()
    assert 0

def test_so_navegador(navegador):
    navegador.get(H)
    assert 0

def test_fecha_principal(aba, navegador): navegador.close_tab(navegador.tabs[0])
def test_depois(navegador): navegador.get(H)
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default=None)
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    U = f"http://127.0.0.1:{srv.server_port}"
    resultados = []

    def caso(nome, fn):
        t0 = time.monotonic()
        try:
            fn()
            resultados.append((nome, True, ""))
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False, f"{type(e).__name__}: {e}"))
        print(f"{'ok ' if resultados[-1][1] else 'ERRO'} {nome} ({time.monotonic() - t0:.1f} s) {resultados[-1][2]}",
              flush=True)

    def no_loop(corpo):
        async def m():
            async with await aio.iniciar(a.chrome) as nav:
                await nav.get(U + "/")
                await corpo(nav)
        return lambda: asyncio.run(m())

    async def navegacao(nav):
        async with nav.expect_navigation(timeout=15) as info:
            await nav.locator("#l").click()
        assert info.url == U + "/destino" and info.mesmo_documento is False, info

    async def navegacao_com_erro(nav):
        t0 = time.monotonic()
        try:
            async with nav.expect_navigation(timeout=15):
                raise KeyError("do bloco")
        except KeyError:
            pass
        assert time.monotonic() - t0 < 5, "esperou a navegação depois do erro do bloco"
        try:
            async with nav.expect_navigation(timeout=0.3):
                pass
        except TimeoutError:
            return
        raise AssertionError("não deu TimeoutError")

    async def pagina_nova(nav):
        async with nav.expect_page(timeout=15) as info:
            await nav.locator("#p").click()
        await info.value.wait_for_url("/popup")
        async with await nav.new_context() as ctx:
            pg = await ctx.new_page(U + "/")
            async with ctx.expect_page(timeout=15) as info:
                await pg.locator("#p").click()
            assert info.value in ctx.pages

    async def montagem(nav):
        assert (await nav.http.get(U + "/h")).status == 200
        assert (await (await nav.http).get(U + "/h")).status == 200   # a forma antiga continua valendo
        el = await nav.find_element(By.ID, "d")
        assert await el.locator("b").inner_text() == "oi"
        assert await (await el.locator("b")).inner_text() == "oi"
        async with await nav.new_context() as ctx:
            assert (await ctx.http.get(U + "/h")).status == 200

    async def igualdade(nav):
        assert nav.current_tab == nav.current_tab and nav.current_tab in nav.tabs
        outra = await nav.new_tab()
        assert nav.current_tab == outra and nav.tabs[0] != outra and len({outra, nav.current_tab}) == 1

    async def callbacks(nav):
        vistos = []

        async def rota(req):
            await asyncio.sleep(0.01)
            await req.fulfill(body="<title>falsa</title>", content_type="text/html")

        async def soma(x, y):
            await asyncio.sleep(0.01)
            return x + y

        async def resposta(r):
            vistos.append(r["url"])
        await nav.on_response(resposta)
        await nav.route("*rota*", rota)
        await nav.expose_function("soma", soma)
        await nav.get(U + "/rota")
        assert await nav.title == "falsa", await nav.title
        r = await nav.execute_async_script("const c = arguments[0]; soma(2, 3).then(c, e => c('erro ' + e))", timeout=5)
        assert r == 5, r
        assert U + "/rota" in vistos, vistos

    async def muitas_esperas(nav):
        esperas = [asyncio.ensure_future(nav.wait_for_function("window.pronto", timeout=20)) for _ in range(40)]
        await asyncio.sleep(0.5)
        t0 = time.monotonic()
        await nav.execute_script("window.pronto = 1")   # com as threads todas presas, esperava elas desistirem
        dt = time.monotonic() - t0
        r = await asyncio.gather(*esperas, return_exceptions=True)
        assert dt < 10 and r == [1] * 40, (dt, r[:3])

    def cancelada():
        async def m():
            async with await aio.iniciar(a.chrome) as nav:
                try:
                    await asyncio.wait_for(nav.wait_for_function("false", timeout=25), 0.5)
                except asyncio.TimeoutError:
                    pass
                return time.monotonic()
        fim = asyncio.run(m())
        dt = time.monotonic() - fim
        assert dt < 9, f"asyncio.run() só voltou {dt:.1f} s depois do fim"

    def iniciar_cancelado():
        abertos, original = [], _nav.subprocess.Popen

        class Espiao(original):
            def __init__(self, *x, **kw):
                super().__init__(*x, **kw)
                abertos.append(self)

        async def m():
            t = asyncio.ensure_future(aio.iniciar(a.chrome))
            while not abertos:
                await asyncio.sleep(0.001)
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                pass
            fim = time.monotonic() + 20
            while abertos[0].poll() is None and time.monotonic() < fim:
                await asyncio.sleep(0.1)
            return abertos[0].poll()
        _nav.subprocess.Popen = Espiao
        try:
            assert asyncio.run(m()) is not None, "o Chrome continuou aberto"
        finally:
            _nav.subprocess.Popen = original

    async def with_de_aba(nav):
        entrou = False
        try:
            async with await nav.new_tab():
                entrou = True
        except TypeError:
            pass
        assert not entrou, "só avisou na saída, depois de rodar o bloco"

    caso("aio: async with expect_navigation()", no_loop(navegacao))
    caso("aio: expect_navigation() com erro no bloco e sem navegação", no_loop(navegacao_com_erro))
    caso("aio: async with expect_page() no navegador e no contexto", no_loop(pagina_nova))
    caso("aio: nav.http e el.locator() sem await para montar", no_loop(montagem))
    caso("aio: nav.current_tab == aba", no_loop(igualdade))
    caso("aio: callbacks async def em route, expose_function e on_response", no_loop(callbacks))
    caso("aio: 40 esperas não prendem as outras chamadas", no_loop(muitas_esperas))
    caso("aio: uma tarefa cancelada não segura o asyncio.run()", cancelada)
    caso("aio: cancelar iniciar() fecha o Chrome", iniciar_cancelado)
    caso("aio: async with numa aba avisa antes de entrar", no_loop(with_de_aba))

    # -- pytest ----------------------------------------------------------------------------------------------
    instalado = any(e.value == "vigia.pytest_plugin" for e in importlib.metadata.entry_points(group="pytest11"))

    def rodar(pasta, *args):
        env = dict(os.environ, PYTHONPATH=RAIZ + os.pathsep + os.environ.get("PYTHONPATH", ""))
        cmd = [sys.executable, "-W", "ignore", "-m", "pytest", "-p", "no:cacheprovider", "-v", "--rootdir", pasta]
        cmd += [] if instalado else ["-p", "vigia.pytest_plugin"]
        cmd += ["--vigia-chrome", a.chrome] if a.chrome else []
        t0 = time.monotonic()
        r = subprocess.run(cmd + list(args), cwd=pasta, env=env, capture_output=True, text=True, timeout=300)
        return r.stdout + r.stderr, time.monotonic() - t0

    with tempfile.TemporaryDirectory() as pasta:
        with open(os.path.join(pasta, "test_x.py"), "w", encoding="utf-8") as f:
            f.write(SUITE)
        saida, _ = rodar(pasta, "--basetemp", os.path.join(pasta, "tmp"), "--deselect", "test_x.py::test_alerta")

        def tem(trecho, n=1):
            pngs = [p for p in glob.glob(os.path.join(pasta, "vigia-falhas", "*.png"))
                    if trecho in p and os.path.getsize(p)]
            assert len(pngs) == n, f"{len(pngs)} captura(s) de {trecho}\n{saida[-1500:]}"
            assert all(os.path.exists(p[:-4] + ".html") for p in pngs), pngs

        def depois():
            assert "test_depois PASSED" in saida, saida[-1500:]

        def alerta():
            s, dt = rodar(pasta, "-k", "test_alerta")
            tem("test_alerta")
            assert dt < 25 and "alerta aberto" in s, (dt, s[-800:])

        def pasta_invalida():
            with open(os.path.join(pasta, "arquivo"), "w"):
                pass
            s, _ = rodar(pasta, "-k", "so_navegador or a/b", "--vigia-capturas", "arquivo")
            assert "INTERNALERROR" not in s and "não deu para salvar a captura" in s and "2 failed" in s, s[-1500:]

        caso("pytest: captura quando o setup falha", lambda: tem("test_setup"))
        caso("pytest: captura quando o teardown falha", lambda: tem("test_teardown"))
        caso("pytest: a/b e a:b não gravam no mesmo arquivo", lambda: tem("test_param", 2))
        caso("pytest: nomes compridos não gravam no mesmo arquivo", lambda: tem("test_longo", 2))
        caso("pytest: a captura fica na pasta certa depois de chdir", lambda: tem("test_chdir"))
        caso("pytest: captura de teste que só usa a fixture navegador", lambda: tem("test_so_navegador"))
        caso("pytest: o teste que fecha a aba principal não quebra o seguinte", depois)
        caso("pytest: alerta aberto não trava a captura", alerta)
        caso("pytest: pasta de capturas inválida não derruba o pytest", pasta_invalida)

    srv.shutdown()
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram")
    sys.stdout.flush()
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
