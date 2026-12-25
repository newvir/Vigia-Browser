#!/usr/bin/env python3
"""Milhares de eventos: a página gera dezenas de milhares de console.log e requisições enquanto um ouvinte lento
segura a thread de despacho. Mede se os comandos continuam respondendo na hora, se outra aba continua navegando
(os eventos de navegação são críticos e não podem se perder) e quanto a fila de entrada cresce.

    python benchmarks/estresse_eventos.py --eventos 50000 --ouvinte-ms 2

Salva em benchmarks/resultados/estresse_eventos.json.
"""
import argparse, http.server, json, os, platform, statistics, sys, threading, time, warnings

import psutil

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
import vigia  # noqa: E402
from vigia import Navegador  # noqa: E402
from vigia import cdp as cdp_mod  # noqa: E402


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        b = b"x" if self.path.startswith("/x") else b"<title>ok</title>"
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


def _mem(p):
    try:
        m = p.memory_full_info()
        return (getattr(m, "pss", None) or m.uss) / 2**20
    except psutil.Error:
        return 0.0


def pct(v, q):
    v = sorted(v)
    return round(v[min(len(v) - 1, int(len(v) * q))], 1) if v else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--eventos", type=int, default=50000, help="console.log que a página gera")
    ap.add_argument("--requisicoes", type=int, default=5000, help="fetch que a página faz (eventos de rede)")
    ap.add_argument("--ouvinte-ms", type=float, default=2.0, help="quanto o seu ouvinte de console demora por evento")
    ap.add_argument("--fila-entrada", type=int, default=10000)
    ap.add_argument("--chrome")
    ap.add_argument("--saida", default=os.path.join(AQUI, "resultados", "estresse_eventos.json"))
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.handle_error = lambda *x: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        nav = Navegador(a.chrome, fila_entrada=a.fila_entrada)
    eu = psutil.Process()
    recebidos = [0]
    try:
        aba1 = nav.current_tab
        aba2 = nav.new_tab(); nav.switch_to_tab(aba1)
        aba2.get(base + "/")
        aba1._send("Runtime.enable"); aba1._send("Network.enable")
        def ouvinte(p):  # ouvinte lento do usuário, roda na thread de despacho
            recebidos[0] += 1
            time.sleep(a.ouvinte_ms / 1000)
        nav._conn.on("Runtime.consoleAPICalled", ouvinte, aba1.session_id)
        aba1.get(base + "/")
        para = threading.Event(); pings, navs, mem = [], [], []
        def pingar():
            while not para.is_set():
                # comando ao navegador (não à aba que está ocupada rodando o JavaScript da rajada)
                t = time.perf_counter(); nav._conn.send("Browser.getVersion"); pings.append((time.perf_counter() - t) * 1000)
                mem.append(_mem(eu)); para.wait(0.05)
        def navegar():
            i = 0
            while not para.is_set():
                i += 1; t = time.perf_counter()
                try:
                    aba2.get(base + f"/?n{i}", timeout=30); navs.append((time.perf_counter() - t) * 1000)
                except TimeoutError:
                    navs.append(None)
                para.wait(1)
        ths = [threading.Thread(target=pingar, daemon=True), threading.Thread(target=navegar, daemon=True)]
        [x.start() for x in ths]
        t0 = time.monotonic()
        aba1.execute_script("for(let i=0;i<%d;i++)console.log('evento '+i);for(let i=0;i<%d;i++)fetch('/x?'+i).catch(()=>0)"
                            % (a.eventos, a.requisicoes))
        time.sleep(10)
        para.set(); [x.join(35) for x in ths]
        f = nav.fila_eventos()
    finally:
        nav.quit(); srv.shutdown()
    ok = [x for x in navs if x is not None]
    resumo = {"versao_vigia": vigia.__version__,
              "leitor_json": "orjson" if cdp_mod._loads is not json.loads else "json (biblioteca padrão)", "eventos_console": a.eventos, "requisicoes": a.requisicoes,
              "ouvinte_ms": a.ouvinte_ms, "segundos": round(time.monotonic() - t0, 1),
              "comando_ms_mediana": pct(pings, 0.5), "comando_ms_p95": pct(pings, 0.95), "comando_ms_max": pct(pings, 1),
              "navegacoes_outra_aba": len(navs), "navegacoes_com_timeout": navs.count(None),
              "navegacao_ms_mediana": round(statistics.median(ok), 1) if ok else None,
              "ouvinte_recebeu": recebidos[0], "python_mb_max": round(max(mem), 1) if mem else None,
              "fila": {k: f[k] for k in ("entrada_pico", "entrada_limite", "entrada_descartados", "entrada_juntados",
                                         "entrada_criticos_pico", "entrada_criticos_descartados")}}
    maquina = {"sistema": platform.platform(), "nucleos": psutil.cpu_count(),
               "ram_gb": round(psutil.virtual_memory().total / 2**30, 1), "python": platform.python_version()}
    os.makedirs(os.path.dirname(a.saida), exist_ok=True)
    json.dump({"maquina": maquina, "resumo": resumo}, open(a.saida, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(json.dumps(resumo, ensure_ascii=False, indent=1)); print("Salvo em", a.saida)
    return 0 if resumo["navegacoes_com_timeout"] == 0 and resumo["fila"]["entrada_criticos_descartados"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
