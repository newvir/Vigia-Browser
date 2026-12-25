#!/usr/bin/env python3
"""Estresse dos handlers: muitas requisições ao mesmo tempo, todas interceptadas por um route() lento.

    python benchmarks/estresse_handlers.py --requisicoes 10000 --simultaneas 1000 --handler-ms 200

Mede, durante a rajada: o pico das filas (entrada e handlers), a RAM do Python e do Chrome, quantas requisições
passaram pelo handler e quantas seguiram sem ele (fila cheia), e se uma navegação comum em outra aba continua
rápida. Salva em benchmarks/resultados/estresse_handlers.json.
"""
import argparse, http.server, json, os, platform, sys, threading, time, warnings

import psutil

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
import vigia  # noqa: E402
from vigia import Navegador  # noqa: E402


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        b = b"original" if self.path.startswith("/x") else b"<title>ok</title>"
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


def _mem(p):
    try:
        m = p.memory_full_info()
        return (getattr(m, "pss", None) or m.uss) / 2**20
    except psutil.Error:
        return 0.0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--requisicoes", type=int, default=10000)
    ap.add_argument("--handler-ms", type=int, default=200)
    ap.add_argument("--fila", type=int, default=1024, help="Navegador(fila_eventos=...)")
    ap.add_argument("--simultaneas", type=int, default=1000,
                    help="quantas requisições a página mantém abertas ao mesmo tempo (o próprio Chrome falha a maior parte "
                         "acima de alguns milhares, mesmo sem interceptar)")
    ap.add_argument("--chrome")
    ap.add_argument("--saida", default=os.path.join(AQUI, "resultados", "estresse_handlers.json"))
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.handle_error = lambda *x: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        nav = Navegador(a.chrome, fila_eventos=a.fila, prazo_route=30)
    eu = psutil.Process()
    tratadas = [0]; trava = threading.Lock()

    def handler(req):
        time.sleep(a.handler_ms / 1000)
        req.fulfill(body="tratada", content_type="text/plain")
        with trava:
            tratadas[0] += 1

    amostras, para = [], threading.Event()
    def olhar(t0):
        while not para.is_set():
            f = nav.fila_eventos()
            amostras.append({"s": round(time.monotonic() - t0, 2), "python_mb": round(_mem(eu), 1),
                             "chrome_mb": round(sum(_mem(p) for p in eu.children(recursive=True)), 1),
                             "entrada": f["entrada"], "handlers": f["em_uso"], "threads": threading.active_count()})
            para.wait(0.5)
    try:
        aba1 = nav.current_tab
        aba2 = nav.new_tab(); nav.switch_to_tab(aba1)
        aba2.get(base + "/")
        aba1.route("*/x?*", handler)
        aba1.get(base + "/")
        antes = {"python_mb": round(_mem(eu), 1), "chrome_mb": round(sum(_mem(p) for p in eu.children(recursive=True)), 1)}
        t0 = time.monotonic()
        threading.Thread(target=olhar, args=(t0,), daemon=True).start()
        aba1.execute_script("window.ok=0;window.trat=0;window.erro=0;let i=0;const N=%d;"
                            "function prox(){if(i>=N)return;const k=i++;fetch('/x?'+k).then(r=>r.text())"
                            ".then(t=>{window.ok++;if(t==='tratada')window.trat++},()=>window.erro++).finally(prox)}"
                            "for(let j=0;j<%d;j++)prox()" % (a.requisicoes, a.simultaneas))
        time.sleep(1)
        navs = []
        for i in range(5):  # navegação comum em outra aba no meio da rajada
            t = time.perf_counter(); aba2.get(base + f"/?durante{i}", timeout=30); navs.append(round((time.perf_counter() - t) * 1000))
        aba1.wait_for_function("window.ok+window.erro>=%d" % a.requisicoes, timeout=1800)
        dur = time.monotonic() - t0
        time.sleep(1); para.set()
        ok, trat, erro = aba1.execute_script("return [window.ok, window.trat, window.erro]")
        f = nav.fila_eventos()
    finally:
        para.set(); nav.quit(); srv.shutdown()
    resumo = {"versao_vigia": vigia.__version__, "requisicoes": a.requisicoes, "simultaneas": a.simultaneas,
              "handler_ms": a.handler_ms, "fila_eventos": a.fila,
              "duracao_s": round(dur, 1), "terminaram": ok, "erros": erro, "passaram_pelo_handler": trat,
              "seguiram_sem_handler": ok - trat, "eventos_sem_vaga": f["eventos_sem_vaga"],
              "pico_handlers": f["em_uso_pico"], "limite_handlers": f["limite"], "pico_fila_entrada": f["entrada_pico"],
              "descartados_entrada": f["entrada_descartados"], "navegacao_outra_aba_ms": navs,
              "ram_antes": antes, "python_mb_pico": max(x["python_mb"] for x in amostras),
              "chrome_mb_pico": max(x["chrome_mb"] for x in amostras), "threads_pico": max(x["threads"] for x in amostras),
              "handlers_no_fim": f["em_uso"], "prazos_ativos_no_fim": f["prazos_ativos"]}
    maquina = {"sistema": platform.platform(), "nucleos": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
               "python": platform.python_version()}
    os.makedirs(os.path.dirname(a.saida), exist_ok=True)
    json.dump({"maquina": maquina, "resumo": resumo, "amostras": amostras}, open(a.saida, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(json.dumps(resumo, ensure_ascii=False, indent=1))
    print("Salvo em", a.saida)
    return 0 if ok + erro == a.requisicoes and f["em_uso"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
