#!/usr/bin/env python3
"""Testes de regressão da 0.4.4: a fila de entrada de eventos não cresce sem limite e eventos comuns
continuam andando enquanto os handlers estão saturados.

    python tests/test_regressao_044.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, json, os, sys, threading, time, warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import Navegador  # noqa: E402
from vigia.cdp import Connection  # noqa: E402


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        b = b"original" if self.path.startswith("/x") else b"<title>ok</title>"
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--chrome")
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.handle_error = lambda *a: None  # o Chrome fecha conexões no meio da rajada; não é erro do teste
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
        print(f"{'OK   ' if ok else 'FALHA'} {nome:44} {(time.perf_counter()-t0)*1000:8.1f} ms {err}", flush=True)

    def abrir(**kw):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return Navegador(a.chrome, **kw)

    # 1. rajada com handlers lentos: a fila de entrada fica pequena e outra aba continua navegando
    def rajada_sem_fila_de_entrada():
        n = abrir(fila_eventos=16)
        solta = threading.Event()
        try:
            aba1 = n.current_tab
            aba2 = n.new_tab(); n.switch_to_tab(aba1)
            aba2.get(base + "/")
            aba1.route("*/x?*", lambda req: (solta.wait(10), req.continue_()))
            aba1.get(base + "/")
            pico = [0]; para = threading.Event()
            def olhar():
                while not para.is_set():
                    pico[0] = max(pico[0], n._conn._events.qsize()); time.sleep(0.002)
            threading.Thread(target=olhar, daemon=True).start()
            aba1.execute_script("window.r=0;for(let i=0;i<600;i++)fetch('/x?'+i).then(()=>window.r++,()=>window.r++)")
            time.sleep(0.5)
            t0 = time.perf_counter(); aba2.get(base + "/?durante", timeout=10); dur = time.perf_counter() - t0
            f = n.fila_eventos()
            solta.set()
            aba1.wait_for_function("window.r>=600", timeout=60)
            para.set()
            print(f"      fila de entrada: pico {pico[0]} (registrado {f['entrada_pico']}); outra aba navegou em "
                  f"{dur*1000:.0f} ms; handlers ocupados no pico: {f['em_uso_pico']} de {f['limite']}", flush=True)
            return (pico[0] <= 50 and f["entrada_pico"] <= 50 and dur < 3 and f["em_uso_pico"] <= f["limite"]
                    and n.fila_eventos()["entrada_descartados"] == 0) or (pico[0], f, dur)
        finally:
            solta.set(); n.quit()
    t("1_rajada_nao_enche_a_fila_de_entrada", rajada_sem_fila_de_entrada)

    def despacho_nunca_espera_vaga():
        n = abrir(fila_eventos=4)
        solta = threading.Event()
        try:
            n.route("*/x?*", lambda req: (solta.wait(10), req.continue_()))
            n.get(base + "/")
            n.execute_script("for(let i=0;i<200;i++)fetch('/x?'+i).catch(()=>0)")
            time.sleep(0.5)
            # um evento comum (console.log) tem que chegar na hora, mesmo com todos os handlers ocupados
            n.capture_console()
            t0 = time.perf_counter(); n.execute_script("console.log('marca-044')")
            while time.perf_counter() - t0 < 3 and not any("marca-044" in str(x) for x in n.console_logs):
                time.sleep(0.005)
            dt = time.perf_counter() - t0
            return dt < 0.5 or dt
        finally:
            solta.set(); n.quit()
    t("2_evento_comum_chega_com_handlers_ocupados", despacho_nunca_espera_vaga)

    # 3. a fila de entrada tem limite: com a thread de despacho presa, descarta e conta, sem travar a leitura
    #    (desde a 0.4.5 só eventos descartáveis saem, e a leitura nem espera; veja test_regressao_045)
    def entrada_tem_limite():
        n = abrir()
        c = Connection(n._conn.ws_url, max_entrada=5)
        trava = threading.Event()
        try:
            c.on("Runtime.consoleAPICalled", lambda p: trava.wait(20))
            t0 = time.perf_counter()
            for i in range(10):
                c._handle_raw(json.dumps({"method": "Runtime.consoleAPICalled", "params": {"i": i}}))
            dt = time.perf_counter() - t0
            f = c.fila()
            versao = c.send("Browser.getVersion", timeout=5)  # a leitura continua respondendo
            trava.set()
            return (f["entrada_descartaveis"] <= 5 and f["entrada_descartados"] in (4, 5) and dt < 0.5
                    and "product" in versao) or (f, dt)
        finally:
            trava.set(); c.close(); n.quit()
    t("3_fila_de_entrada_tem_limite_e_conta_descartes", entrada_tem_limite)

    # 4. 2.000 requisições ao mesmo tempo com handlers lentos: nada pendurado, filas limitadas
    def duas_mil_requisicoes():
        n = abrir(prazo_route=5)
        try:
            n.route("*/x?*", lambda req: (time.sleep(0.2), req.continue_()))
            n.get(base + "/")
            n.execute_script("window.r=0;for(let i=0;i<2000;i++)fetch('/x?'+i).then(()=>window.r++,()=>window.r++)")
            n.wait_for_function("window.r>=2000", timeout=180)
            time.sleep(0.5)
            f = n.fila_eventos()
            print(f"      2.000 requisições: {f['eventos_sem_vaga']} sem vaga (seguiram sem o handler), "
                  f"pico de handlers {f['em_uso_pico']} de {f['limite']}, pico da fila de entrada {f['entrada_pico']}", flush=True)
            return (f["em_uso"] == 0 and f["em_uso_pico"] <= f["limite"] and f["entrada_pico"] <= 100
                    and f["prazos_ativos"] == 0) or f
        finally:
            n.quit()
    t("4_2000_requisicoes_simultaneas_handlers_lentos", duas_mil_requisicoes)

    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram. Falhas: {falhas or 'nenhuma'}")
    srv.shutdown()
    return falhas


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
