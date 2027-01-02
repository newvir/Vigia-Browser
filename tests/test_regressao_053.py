#!/usr/bin/env python3
"""Testes de regressão da 0.5.3: avisos de fila cheia limitados por tempo (não atrasam a leitura do Chrome), picos da
fila medidos por tipo, descartes contados por evento, espera dos handlers medida e Requisicao.recebida_em.

    python tests/test_regressao_053.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, logging, os, sys, threading, time, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, ".."))
sys.path.insert(0, os.path.join(AQUI, "ultimate"))
from fixtures.servidor import Servidor  # noqa: E402
from vigia import Navegador  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)


class Contador(logging.Handler):
    def __init__(self):
        super().__init__()
        self.msgs = []

    def emit(self, r):
        self.msgs.append(r.getMessage())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    srv = Servidor()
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

    def avisos_limitados():
        # 30.000 mensagens de console com um ouvinte lento: na 0.5.2 saíam ~190 avisos, um a cada 100 descartes,
        # escritos pela thread que lê o Chrome. Agora sai no máximo um a cada 5 s.
        log = logging.getLogger("vigia")
        cont = Contador()
        log.addHandler(cont)
        nav = Navegador(a.chrome, fila_entrada=1000)
        try:
            aba = nav.current_tab
            aba._send("Runtime.enable")
            nav._conn.on("Runtime.consoleAPICalled", lambda p: time.sleep(0.002), aba.session_id)
            nav.get(srv.url + "/normal")
            lat, para = [], threading.Event()

            def pingar():
                while not para.is_set():
                    t0 = time.perf_counter()
                    nav._conn.send("Browser.getVersion")
                    lat.append((time.perf_counter() - t0) * 1000)
                    para.wait(0.02)
            th = threading.Thread(target=pingar, daemon=True)
            th.start()
            t_ini = time.monotonic()
            nav.execute_script("for (let i = 0; i < 30000; i++) console.log('evento ' + i)")
            time.sleep(3)
            durou = time.monotonic() - t_ini
            para.set()
            th.join(10)
            f = nav.fila_eventos()
            cheia = [m for m in cont.msgs if "fila de entrada cheia" in m]
            print(f"      descartados {f['entrada_descartados']}, avisos {len(cheia)}, resposta máxima {max(lat):.0f} ms",
                  flush=True)
            assert f["entrada_descartados"] > 1000, f["entrada_descartados"]
            assert 1 <= len(cheia) <= 2 + durou // 5, (len(cheia), durou)  # no máximo um a cada 5 s
            # Uma máquina ocupada (o CI) pode atrasar uma resposta ou outra; a fila cheia não pode atrasar todas.
            lat.sort()
            assert lat[int(len(lat) * 0.9)] < 1000 and lat[-1] < 5000, (lat[int(len(lat) * 0.9)], lat[-1])
        finally:
            log.removeHandler(cont)
            nav.quit()

    def picos_por_tipo():
        nav = Navegador(a.chrome, fila_entrada=200)
        try:
            aba = nav.current_tab
            nav.capture_console()
            nav._conn.on("Runtime.consoleAPICalled", lambda p: time.sleep(0.002), aba.session_id)
            nav.get(srv.url + "/normal")
            nav.execute_script("for (let i = 0; i < 3000; i++) console.log('x ' + i)")
            fim = time.monotonic() + 30
            while nav.fila_eventos()["entrada"] and time.monotonic() < fim:
                time.sleep(0.05)
            f = nav.fila_eventos()
            assert f["entrada_descartaveis_pico"] <= f["entrada_limite"] == 200, f["entrada_descartaveis_pico"]
            assert f["entrada_criticos_pico"] <= f["entrada_limite_criticos"], f["entrada_criticos_pico"]
            por = f["entrada_descartados_por_metodo"]
            assert sum(por.values()) == f["entrada_descartados"], (por, f["entrada_descartados"])
            recebidos = sum(1 for m in nav.console_logs if m["text"].startswith("x "))
            assert recebidos + por.get("Runtime.consoleAPICalled", 0) == 3000, (recebidos, por)
        finally:
            nav.quit()

    def espera_dos_handlers():
        nav = Navegador(a.chrome)
        try:
            vistos = []

            def h(req):
                vistos.append((req.recebida_em, time.monotonic()))
                req.continue_()
            nav.route("*/seq*", h)
            nav.get(srv.url + "/normal")
            nav.execute_async_script("const cb = arguments[0]; Promise.all(Array.from({length: 20}, (_, i) =>"
                                     " fetch('/seq?i=' + i))).then(() => cb(1))")
            assert len(vistos) == 20 and all(r is not None and 0 <= t - r < 5 for r, t in vistos), vistos[:3]
            f = nav.fila_eventos()
            assert f["handlers_iniciados"] >= 20 and f["espera_trabalhador_ms_max"] >= 0, f
        finally:
            nav.quit()

    caso("avisos de fila cheia limitados por tempo, respostas abaixo de 1 s", avisos_limitados)
    caso("picos de descartáveis e críticos por tipo, descartes por evento", picos_por_tipo)
    caso("espera dos handlers medida e Requisicao.recebida_em", espera_dos_handlers)
    srv.fechar()
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
