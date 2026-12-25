#!/usr/bin/env python3
"""Testes de regressão da 0.4.5: a leitura do Chrome nunca espera, eventos críticos não se perdem,
eventos repetitivos são juntados e as métricas separam handlers rodando e esperando.

    python tests/test_regressao_045.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, os, sys, threading, time, warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import Navegador  # noqa: E402
from vigia.cdp import Connection, _Entrada  # noqa: E402


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        b = b"x" if self.path.startswith("/x") else b"<title>ok</title>"
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


def ev(method, sid="s", **params):
    return {"method": method, "sessionId": sid, "params": params}


def esvaziar(fila):
    fila.fechar(); saida = []
    while True:
        m = fila.get()
        if m is None:
            return saida
        saida.append(m)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--chrome")
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.handle_error = lambda *x: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    res = {}

    def t(nome, fn):
        t0 = time.perf_counter()
        try:
            r = fn(); ok = r is True; err = "" if ok else f"resultado: {r!r}"[:220]
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {str(e).splitlines()[0][:160]}"
        res[nome] = ok
        print(f"{'OK   ' if ok else 'FALHA'} {nome:46} {(time.perf_counter()-t0)*1000:8.1f} ms {err}", flush=True)

    def abrir(**kw):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return Navegador(a.chrome, **kw)

    # 1. com a thread de despacho presa, as respostas dos comandos continuam chegando na hora
    def leitura_nunca_espera():
        n = abrir()
        c = Connection(n._conn.ws_url, max_entrada=20)
        trava = threading.Event()
        try:
            sid = c.send("Target.attachToTarget", {"targetId": n.current_tab.target_id, "flatten": True})["sessionId"]
            c.on("Network.requestWillBeSent", lambda p: trava.wait(60), sid)
            cargas = []
            c.on("Page.lifecycleEvent", lambda p: cargas.append(p.get("loaderId")) if p["name"] == "load" else None, sid)
            for m in ("Network.enable", "Page.enable"):
                c.send(m, {}, sid)
            c.send("Page.setLifecycleEventsEnabled", {"enabled": True}, sid)
            n.get(base + "/")
            n.execute_script("for(let i=0;i<300;i++)fetch('/x?'+i)")
            time.sleep(0.5)
            lat = []
            for _ in range(5):
                t0 = time.perf_counter(); c.send("Browser.getVersion", timeout=10); lat.append((time.perf_counter() - t0) * 1000)
            n.get(base + "/?depois")
            loader = n.current_tab._loader
            f = c.fila()
            trava.set()
            fim = time.time() + 30
            while time.time() < fim and loader not in cargas:
                time.sleep(0.05)
            print(f"      resposta de comando: até {max(lat):.0f} ms; descartáveis na fila: {f['entrada_descartaveis']} "
                  f"(limite {f['entrada_limite']}), descartados: {f['entrada_descartados']}, críticos esperando: "
                  f"{f['entrada_criticos']}", flush=True)
            return (max(lat) < 200 and f["entrada_descartaveis"] <= 20 and loader in cargas
                    and f["entrada_criticos_descartados"] == 0) or (lat, f, loader in cargas)
        finally:
            trava.set(); c.close(); n.quit()
    t("1_leitura_nunca_espera_com_fila_cheia", leitura_nunca_espera)

    # 2. críticos nunca saem; descartáveis saem do mais antigo; a ordem fica
    def criticos_ficam():
        f = _Entrada(3)
        for i in range(10):
            f.put(ev("Network.responseReceived", requestId=str(i)))
            if i % 2 == 0:
                f.put(ev("Page.lifecycleEvent", name="load", n=i))
        saida = esvaziar(f)
        crit = [m["params"]["n"] for m in saida if m["method"] == "Page.lifecycleEvent"]
        desc = [m["params"]["requestId"] for m in saida if m["method"] == "Network.responseReceived"]
        return (crit == [0, 2, 4, 6, 8] and desc == ["7", "8", "9"] and f.est["entrada_descartados"] == 7) or (crit, desc, f.est)
    t("2_criticos_nunca_descartados_ordem_mantida", criticos_ficam)

    def teto_dos_criticos():
        f = _Entrada(10)
        for i in range(1500):
            f.put(ev("Page.lifecycleEvent", name="init", n=i))
        saida = esvaziar(f)
        return (len(saida) == 1000 and saida[0]["params"]["n"] == 500 and f.est["entrada_criticos_descartados"] == 500) or (len(saida), f.est)
    t("2_criticos_tem_teto_de_seguranca", teto_dos_criticos)

    # 3. eventos repetitivos são juntados
    def juntar():
        f = _Entrada(1000)
        for i in range(100):
            f.put(ev("Browser.downloadProgress", sid=None, guid="g1", state="inProgress", receivedBytes=i))
        f.put(ev("Browser.downloadProgress", sid=None, guid="g1", state="completed", receivedBytes=100))
        for _ in range(50):
            f.put(ev("Network.dataReceived", requestId="r1", dataLength=10, encodedDataLength=5))
        saida = esvaziar(f)
        prog = [m["params"] for m in saida if m["method"] == "Browser.downloadProgress"]
        dados = [m["params"] for m in saida if m["method"] == "Network.dataReceived"]
        return (len(prog) == 2 and prog[0]["receivedBytes"] == 99 and prog[1]["state"] == "completed"
                and len(dados) == 1 and dados[0]["dataLength"] == 500 and dados[0]["encodedDataLength"] == 250
                and f.est["entrada_juntados"] == 148) or (prog, dados, f.est)
    t("3_eventos_repetitivos_sao_juntados", juntar)

    def screencast_juntado_e_confirmado():
        confirmados = []
        f = _Entrada(1000, ao_descartar=lambda m: confirmados.append(m["params"]["sessionId"]))
        for i in range(5):
            f.put(ev("Page.screencastFrame", sid="aba", sessionId=i, data=""))
        saida = esvaziar(f)
        return (len(saida) == 1 and saida[0]["params"]["sessionId"] == 4 and confirmados == [0, 1, 2, 3]) or (saida, confirmados)
    t("3_quadro_de_screencast_juntado_e_confirmado", screencast_juntado_e_confirmado)

    # 4. limite configurável e métricas rodando/esperando
    def limite_configuravel():
        n = abrir(fila_entrada=50)
        try:
            return n.fila_eventos()["entrada_limite"] == 50 and n._conn._events.limite == 50
        finally:
            n.quit()
    t("4_limite_da_fila_de_entrada_configuravel", limite_configuravel)

    def rodando_e_esperando():
        n = abrir(fila_eventos=64)
        try:
            meio = {}
            def lento(req):
                time.sleep(0.3); req.continue_()
            n.route("*/x?*", lento)
            n.get(base + "/")
            n.execute_script("window.r=0;for(let i=0;i<60;i++)fetch('/x?'+i).then(()=>window.r++,()=>window.r++)")
            time.sleep(0.4); meio.update(n.fila_eventos())
            n.wait_for_function("window.r>=60", timeout=60)
            time.sleep(0.3); f = n.fila_eventos()
            return (meio["rodando"] <= meio["trabalhadores"] == 16 and meio["esperando"] > 0
                    and meio["rodando"] + meio["esperando"] == meio["em_uso"] and f["rodando_pico"] <= 16
                    and f["esperando_pico"] > 0 and f["em_uso"] == f["rodando"] == f["esperando"] == 0) or (meio, f)
        finally:
            n.quit()
    t("4_metricas_separam_rodando_e_esperando", rodando_e_esperando)

    # 5. com routes só de glob, o Chrome pausa só as URLs que casam (o resto nem passa pelo Python)
    def so_pausa_o_que_casa():
        n = abrir()
        try:
            pausadas = []
            n._conn.on("Fetch.requestPaused", lambda p: pausadas.append(p["request"]["url"]), n.current_tab.session_id)
            n.route("*/x?*", lambda req: req.fulfill(body="trocado"))
            n.get(base + "/")
            n.execute_script("window.r=[];Promise.all([fetch('/x?1').then(r=>r.text()),fetch('/y?1').then(r=>r.text())])"
                             ".then(v=>window.r=v)")
            n.wait_for_function("window.r.length==2", timeout=10)
            r = n.execute_script("return window.r")
            n.route(lambda url: url.endswith("/z"), lambda req: req.continue_())  # função: volta a pausar tudo
            ligado_tudo = n.current_tab._fetch_padroes == ["*"]
            return (r == ["trocado", "<title>ok</title>"] and len(pausadas) == 1 and pausadas[0].endswith("/x?1")
                    and ligado_tudo) or (r, pausadas, n.current_tab._fetch_padroes)
        finally:
            n.quit()
    t("5_route_de_glob_so_pausa_o_que_casa", so_pausa_o_que_casa)

    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram. Falhas: {falhas or 'nenhuma'}")
    srv.shutdown()
    return falhas


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
