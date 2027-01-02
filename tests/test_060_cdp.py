#!/usr/bin/env python3
"""Testes de regressão da 0.6.0 na conexão com o Chrome (vigia/cdp.py): fechamento, filas, ouvintes e mensagens.

A maior parte usa o Chrome falso de tests/ultimate/fixtures; só os casos "com o Chrome" precisam de um de verdade.

    python tests/test_060_cdp.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, os, signal, socket, subprocess, sys, textwrap, threading, time, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.join(AQUI, "..")
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(AQUI, "ultimate"))
from fixtures.cdp_falso import CDPFalso  # noqa: E402
from vigia import CDPError, Navegador, cdp  # noqa: E402
from vigia.cdp import Connection  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)


class Pulado(Exception):
    """O caso não roda nesta máquina. Não conta como aprovado nem como falha."""


class Falso:
    """with Falso() as (srv, conn): um Chrome falso e uma conexão com ele, fechados no fim."""

    def __init__(self, **kw):
        self.kw = dict({"timeout": 3}, **kw)

    def __enter__(self):
        self.srv = CDPFalso()
        self.conn = Connection(self.srv.url, **self.kw)
        return self.srv, self.conn

    def __exit__(self, *exc):
        for c in list(self.srv.clientes):  # primeiro o lado do Chrome: no código antigo close() podia travar
            c.fechar()
        com_prazo(self.conn.close, 5)
        self.srv.fechar()


def com_prazo(fn, limite):
    """Roda fn em outra thread. Devolve (resultado ou exceção, segundos); reprova se passar do limite."""
    r = {}

    def alvo():
        try:
            r["v"] = fn()
        except BaseException as e:  # noqa: BLE001
            r["v"] = e
    t0 = time.monotonic()
    th = threading.Thread(target=alvo, daemon=True)
    th.start()
    th.join(limite)
    assert not th.is_alive(), f"preso há mais de {limite} s"
    return r["v"], time.monotonic() - t0


def esperar(cond, limite=5):
    fim = time.monotonic() + limite
    while time.monotonic() < fim:
        if cond():
            return True
        time.sleep(0.01)
    return bool(cond())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    resultados, pulados = [], []

    def caso(nome, fn):
        t0 = time.monotonic()
        try:
            fn()
            ok, err = True, ""
        except Pulado as e:
            pulados.append(nome)
            print(f"PULADO {nome}: {e}", flush=True)
            return
        except BaseException as e:  # noqa: BLE001
            ok, err = False, f"{type(e).__name__}: {str(e)[:300]}"
        resultados.append((nome, ok))
        print(f"{'OK    ' if ok else 'FALHA '} {nome} ({time.monotonic() - t0:.1f} s) {err}", flush=True)

    # -- fechamento --------------------------------------------------------------------------------------
    def close_com_chrome_mudo():
        with Falso() as (srv, c):
            srv.regra("Nunca.x", "nunca")
            cli = srv.clientes[0]
            cli.fechar = lambda: None  # recebe a despedida e não responde nem desliga
            pend = c.send_async("Nunca.x")
            _, s = com_prazo(c.close, 6)
            assert s < 3, f"close() demorou {s:.1f} s"
            assert isinstance(pend.exception(1), CDPError), pend
            assert esperar(lambda: not c._reader.is_alive() and not c._dispatcher.is_alive()), "sobrou thread"
            _, s = com_prazo(c.close, 1)  # a segunda vez não faz nada
            assert s < 0.2
            del cli.fechar

    def quit_com_chrome_congelado():
        if os.name != "posix":
            raise Pulado("usa SIGSTOP")
        nav = Navegador(a.chrome)
        pg = nav.process.pid
        os.killpg(pg, signal.SIGSTOP)
        try:
            r, s = com_prazo(nav.quit, 15)  # 3 s do Browser.close + 1 s da despedida + 3 s do processo
            assert r is None and nav.process.poll() is not None, (r, nav.process.poll())
        finally:
            try:
                os.killpg(pg, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def handlers_na_fila_nao_seguram_a_saida():
        codigo = textwrap.dedent("""
            import sys, time
            sys.path[:0] = [%r, %r]
            from fixtures.cdp_falso import CDPFalso
            from vigia.cdp import Connection
            srv = CDPFalso(); c = Connection(srv.url, workers=2)

            c.on("Fetch.requestPaused", lambda p: time.sleep(0.5))
            for i in range(40):
                srv.evento("Fetch.requestPaused", {"requestId": str(i)})
            c.send("Ok.x")
            c.close()
        """) % (RAIZ, os.path.join(AQUI, "ultimate"))
        t0 = time.monotonic()
        subprocess.run([sys.executable, "-c", codigo], check=True, timeout=60)
        s = time.monotonic() - t0
        assert s < 7, f"o Python só saiu depois de {s:.1f} s (40 handlers de 0,5 s em 2 threads)"

    def conectar_em_servidor_mudo():
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)  # aceita a conexão e nunca responde
        try:
            r, s = com_prazo(lambda: Connection(f"ws://127.0.0.1:{srv.getsockname()[1]}/x", timeout=1), 5)
            assert isinstance(r, TimeoutError) and s < 3, (r, s)
        finally:
            srv.close()

    # -- Futures e esperas ---------------------------------------------------------------------------------
    def envio_durante_a_queda():
        # A conexão cai entre o teste de "fechada" e o registro do Future: ele ficava pendurado para sempre.
        with Falso() as (srv, c):
            class WS:  # o primeiro envio depois da queda ainda "funciona" no TCP
                def __init__(self, ws): self._ws = ws
                def __getattr__(self, n): return getattr(self._ws, n)
                def send(self, *x): return 1
            c.ws = WS(c.ws)
            ids = c._ids

            class Ids:
                def __next__(self):
                    srv.clientes[0].fechar()
                    assert esperar(lambda: not c._reader.is_alive())
                    return next(ids)
            c._ids = Ids()
            try:
                f = c.send_async("Ok.x")
            except CDPError:
                return
            assert f.done(), "Future pendurado depois da queda"

    def esperas_falham_na_queda():
        with Falso() as (srv, c):
            threading.Timer(0.3, lambda: srv.clientes[0].fechar()).start()
            r, s = com_prazo(lambda: c.wait_event("Nunca.chega", timeout=8), 10)
            assert isinstance(r, CDPError) and s < 3, (r, s)
            r, s = com_prazo(c.sincronizar, 5)
            assert r is False and s < 0.5, (r, s)

    def wait_event_entrega():
        with Falso() as (srv, c):
            def gatilho():
                [srv.evento("A.b", {"n": n}) for n in (1, 2, 3)]
                c.send("Ok.x"), c.sincronizar()  # os três já passaram: vale o primeiro que serve, não o último
                return "ok"
            p, t = c.wait_event("A.b", timeout=3, predicate=lambda p: p["n"] >= 2, trigger=gatilho)
            assert (p, t) == ({"n": 2}, "ok"), (p, t)
            r, s = com_prazo(lambda: c.wait_event("A.b", timeout=0.3), 3)
            assert type(r) is TimeoutError and "A.b" in str(r), r
            assert not c._listeners and not c._esperas

    def prazo_do_comando():
        with Falso() as (srv, c):  # no Python 3.10 saía um concurrent.futures.TimeoutError sem mensagem
            srv.regra("Nunca.x", "nunca")
            r, _ = com_prazo(lambda: c.send("Nunca.x", timeout=0.2), 3)
            assert isinstance(r, TimeoutError) and "Nunca.x" in str(r), repr(r)
            assert not c._pending

    def send_na_leitura():
        # ao_lotar roda na thread de leitura: esperar uma resposta ali parava todos os comandos até o prazo.
        with Falso(workers=1, max_fila=0) as (srv, c):
            solta, erros = threading.Event(), []

            def padrao(p, sid):
                try:
                    c.send("Ok.y")
                except Exception as e:  # noqa: BLE001
                    erros.append(e)
            c.ao_lotar["Fetch.requestPaused"] = padrao
            c.on("Fetch.requestPaused", lambda p: solta.wait(10))
            for _ in range(2):
                srv.evento("Fetch.requestPaused", {"requestId": "1"})
            r, s = com_prazo(lambda: c.send("Ok.x"), 5)
            solta.set()
            assert isinstance(r, dict) and s < 1, (r, s)
            assert erros and isinstance(erros[0], CDPError), erros

    # -- sincronizar() e ouvintes ----------------------------------------------------------------------------
    def sincronizar_espera_todos():
        # A marca ia na fila normal e, com mais de 8 eventos prioritários esperando, passava na frente deles.
        with Falso() as (srv, c):
            vistos = []
            c.on("Page.x", lambda p: (time.sleep(0.01), vistos.append(p["i"])))
            todos = []
            c.on("*", lambda m, p: todos.append(m))
            for i in range(60):
                srv.evento("Page.x", {"i": i})
            c.send("Ok.x")
            assert c.sincronizar(5) is True
            assert vistos == list(range(60)), f"voltou com {len(vistos)} de 60 eventos tratados"
            assert set(todos) == {"Page.x"}, f"evento interno entregue ao ouvinte: {set(todos)}"

    def sincronizar_dentro_do_ouvinte():
        with Falso() as (srv, c):
            r = []

            def ouvinte(p):
                t0 = time.monotonic()
                r.append((c.sincronizar(), time.monotonic() - t0, c.send("Ok.x")["ok"]))
            c.on("A.b", ouvinte)
            srv.evento("A.b")
            assert esperar(lambda: r), "o ouvinte não voltou"
            assert r[0][0] is False and r[0][1] < 0.5 and r[0][2], r

    def on_e_off_session_juntos():
        # off_session() trocava a lista inteira: um on() de outra thread, logo antes da troca, sumia com ela.
        ths = []

        class Conexao(Connection):
            armada = False

            def __setattr__(self, nome, valor):
                if self.armada and nome in ("_listeners", "_ouvintes"):  # a lista nova está pronta, falta trocar
                    type(self).armada = False
                    ths.append(threading.Thread(target=self.on, args=("A.b", print, "minha"), daemon=True))
                    ths[-1].start()
                    ths[-1].join(0.3)
                super().__setattr__(nome, valor)
        with Falso() as (srv, _):
            c = Conexao(srv.url, timeout=3)
            try:
                c.on("Fixo.x", print, "outra")
                Conexao.armada = True
                c.off_session("outra")
                [t.join(3) for t in ths]
                assert len(ths) == 1 and [l[1] for l in c._listeners] == ["minha"], f"ficou {c._listeners}"
            finally:
                com_prazo(c.close, 5)

    def saida_num_ouvinte():
        # sys.exit() e pytest.fail() não são Exception: matavam a thread de despacho, e nenhum evento chegava mais.
        with Falso() as (srv, c):
            vistos = []
            c.on("A.b", lambda p: sys.exit(1))
            c.on("A.b", vistos.append)
            srv.evento("A.b")
            srv.evento("A.b")
            assert esperar(lambda: len(vistos) == 2, 3), f"{len(vistos)} de 2 eventos depois de sys.exit() num ouvinte"

    def ordem_dos_ouvintes():
        with Falso() as (srv, c):
            r = []
            c.on("A.b", lambda p: r.append(1))
            c.on("*", lambda m, p: r.append(2))
            i3 = c.on("A.b", lambda p: r.append(3), "s1")
            c.on("A.b", lambda p: r.append(4), "s2")
            srv.evento("A.b", session_id="s1")
            c.send("Ok.x"), c.sincronizar()
            c.off(i3)
            c.off(i3)
            srv.evento("A.b", session_id="s1")
            c.send("Ok.x"), c.sincronizar()
            c.off_session("s2")
            srv.evento("A.b", session_id="s2")
            c.send("Ok.x"), c.sincronizar()
            assert r == [1, 2, 3, 1, 2, 1, 2], r

    # -- mensagens -------------------------------------------------------------------------------------------
    def emoji_cortado():
        vistos = []
        with Falso() as (srv, c):
            c.on("A.b", vistos.append)
            srv.evento("A.b", {"t": "a\ud83d"})
            c.send("Ok.x"), c.sincronizar()
        assert vistos == [{"t": "a\ud83d"}], f"evento com meio emoji perdido (leitor: {cdp._loads.__module__})"

    def mensagem_estranha_nao_derruba():
        with Falso() as (srv, c):
            cli = srv.clientes[0]
            cli.enviar({"id": [1], "result": {}})
            cli.enviar({"method": "Network.dataReceived", "params": [1]})
            srv.regra("Nunca.x", "nunca")
            r, s = com_prazo(lambda: c.send("Ok.x"), 5)
            assert isinstance(r, dict), f"{r!r} depois de {s:.1f} s"
            f = c.send_async("Nunca.x")
            c._handle_raw('{"id":%d,"result":{quebrado' % next(iter(c._pending)))
            assert f.done() and isinstance(f.exception(), CDPError), "resposta ilegível deixou o comando esperando"

    def nan_falha_na_hora():
        with Falso() as (srv, c):
            for v in (float("nan"), float("inf")):
                r, s = com_prazo(lambda: c.send("Ok.x", {"v": v}), 5)
                assert isinstance(r, CDPError) and s < 0.5, (r, s)
            assert not srv.recebidos and not c._pending, srv.recebidos

    def chrome_mensagens():
        nav = Navegador(a.chrome, timeout=4)
        try:
            assert nav.execute_script("return 'a\\ud83d'") == "a\ud83d"
            r, s = com_prazo(lambda: nav.cdp("Runtime.evaluate", {"expression": "1", "timeout": float("nan")}), 8)
            assert isinstance(r, CDPError) and s < 1, (r, s)
            assert nav.execute_script("return 2") == 2
        finally:
            nav.quit()

    def custo_dos_pendentes():
        # Contagem, não tempo: send() não pode percorrer os comandos pendentes dos outros.
        with Falso() as (srv, c):
            srv.regra("Nunca.x", "nunca")
            [c.send_async("Nunca.x") for _ in range(50)]
            voltas = []

            class Contado(dict):
                def items(self):
                    voltas.append(1)
                    return super().items()
            c._pending = Contado(c._pending)
            c.send("Ok.x")
            assert not voltas and len(c._pending) == 50, (voltas, len(c._pending))

    caso("close() não trava com o Chrome mudo, e pode repetir", close_com_chrome_mudo)
    caso("handlers na fila não seguram a saída do Python", handlers_na_fila_nao_seguram_a_saida)
    caso("conectar num servidor que não responde respeita o prazo", conectar_em_servidor_mudo)
    caso("comando enviado durante a queda não fica pendurado", envio_durante_a_queda)
    caso("wait_event() e sincronizar() falham logo se a conexão cai", esperas_falham_na_queda)
    caso("wait_event() entrega o evento certo e limpa tudo", wait_event_entrega)
    caso("o prazo do comando vira TimeoutError com o nome dele", prazo_do_comando)
    caso("send() na thread de leitura é recusado na hora", send_na_leitura)
    caso("sincronizar() espera todos os eventos que já chegaram", sincronizar_espera_todos)
    caso("sincronizar() dentro de um ouvinte volta na hora", sincronizar_dentro_do_ouvinte)
    caso("on() durante off_session() não perde o ouvinte", on_e_off_session_juntos)
    caso("sys.exit() num ouvinte não para os eventos", saida_num_ouvinte)
    caso("ordem e filtro dos ouvintes", ordem_dos_ouvintes)
    caso("texto com emoji cortado no meio não é perdido", emoji_cortado)
    caso("uma mensagem estranha não derruba a leitura", mensagem_estranha_nao_derruba)
    caso("NaN e Infinity falham na hora", nan_falha_na_hora)
    caso("send() não percorre os pendentes dos outros", custo_dos_pendentes)
    caso("com o Chrome: emoji cortado e NaN", chrome_mensagens)
    caso("com o Chrome congelado, quit() termina", quit_com_chrome_congelado)
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram" + (f", {len(pulados)} pulado(s)" if pulados else ""),
          flush=True)
    os._exit(1 if falhas else 0)  # sem esperar threads presas de um caso que falhou


if __name__ == "__main__":
    main()
