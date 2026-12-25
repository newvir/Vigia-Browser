#!/usr/bin/env python3
"""Muitas abas: RAM com 1, 10 e 50 abas abertas, e depois todas navegando ao mesmo tempo por alguns minutos.

    python benchmarks/abas.py --abas 1,10,50 --minutos 10
    python benchmarks/abas.py --abas 1,10,50 --minutos 10 --preset leve

Em cada etapa abre abas até o número pedido, carrega uma página em cada e mede, depois de 2 s, a RAM do Python e do
Chrome (PSS no Linux, USS no Windows e no Mac) e quantos processos o Chrome tem. Na fase ativa, cada aba navega,
clica e faz uma requisição interceptada por um route(), numa thread própria; mede navegações por segundo, a latência
(mediana e p95), erros e a RAM ao longo do tempo. Salva em benchmarks/resultados/abas.json.
"""
import argparse, http.server, json, os, platform, statistics, sys, threading, time, warnings

import psutil

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))
import paginas  # noqa: E402
import vigia  # noqa: E402
from vigia import By, Navegador  # noqa: E402

PAGINA = ("<title>a{i}</title><button id=b onclick=\"this.dataset.c=(+this.dataset.c||0)+1\">b</button>"
          "<script>fetch('/api?{i}').then(r=>r.json()).then(j=>document.title='ok'+j.i)</script>")


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/pesada"):
            b = paginas.pesada().encode()
        else:
            i = self.path.split("?")[1] if "?" in self.path else "0"
            b = PAGINA.format(i=i).encode()
        self.send_response(200); self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


def _mem(p):
    try:
        m = p.memory_full_info()
        return (getattr(m, "pss", None) or m.uss) / 2**20
    except psutil.Error:
        return 0.0


def memoria():
    eu = psutil.Process()
    filhos = eu.children(recursive=True)
    return round(_mem(eu), 1), round(sum(_mem(p) for p in filhos), 1), len(filhos)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--abas", default="1,10,50", help="etapas, separadas por vírgula")
    ap.add_argument("--minutos", type=float, default=10, help="duração da fase com todas as abas navegando")
    ap.add_argument("--pesada-a-cada", type=int, default=50, help="a cada N navegações de uma aba, uma página pesada")
    ap.add_argument("--chrome")
    ap.add_argument("--preset", default="seguro")
    ap.add_argument("--saida", default=os.path.join(AQUI, "resultados", "abas.json"))
    a = ap.parse_args()
    etapas = sorted(int(x) for x in a.abas.split(","))

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.handle_error = lambda *x: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        nav = Navegador(a.chrome, preset=a.preset)
    resultado = {"etapas": [], "ativa": None}

    def api(req):
        req.fulfill(body=json.dumps({"i": req.url.split("?")[1]}), content_type="application/json")

    try:
        abas = [nav.current_tab]
        abas[0].route("*/api?*", api)
        abas[0].get(base + "/?0")
        for alvo in etapas:
            while len(abas) < alvo:
                t = nav.new_tab(); t.route("*/api?*", api); t.get(base + f"/?{len(abas)}"); abas.append(t)
            time.sleep(2)
            py, ch, procs = memoria()
            resultado["etapas"].append({"abas": alvo, "python_mb": py, "chrome_mb": ch, "total_mb": round(py + ch, 1),
                                        "processos_chrome": procs, "mb_por_aba": round((py + ch) / alvo, 1)})
            print(f"{alvo:3d} abas paradas: Python {py:.1f} MB · Chrome {ch:.1f} MB ({procs} processos) · "
                  f"{(py + ch) / alvo:.1f} MB por aba", flush=True)

        # fase ativa: todas as abas navegando ao mesmo tempo
        fim = time.monotonic() + a.minutos * 60
        lat, erros, trava = [], [], threading.Lock()
        def trabalho(k, aba):
            j = 0
            while time.monotonic() < fim:
                j += 1
                t0 = time.perf_counter()
                try:
                    # a página pesada cai em momentos diferentes em cada aba, como num uso real
                    if a.pesada_a_cada and j % a.pesada_a_cada == k % a.pesada_a_cada:
                        aba.get(base + f"/pesada?{k}_{j}", timeout=60)
                    else:
                        aba.get(base + f"/?{k}_{j}", timeout=60)
                        aba.find_element(By.ID, "b").click()
                    with trava:
                        lat.append((time.perf_counter() - t0) * 1000)
                except Exception as e:  # noqa: BLE001
                    with trava:
                        erros.append(f"aba {k}: {type(e).__name__}: {e}"[:200])
        ths = [threading.Thread(target=trabalho, args=(k, aba), daemon=True) for k, aba in enumerate(abas)]
        t0 = time.monotonic()
        [x.start() for x in ths]
        amostras = []
        while any(x.is_alive() for x in ths):
            time.sleep(5)
            py, ch, procs = memoria(); f = nav.fila_eventos()
            with trava:
                n = len(lat)
            amostras.append({"s": round(time.monotonic() - t0), "navegacoes": n, "python_mb": py, "chrome_mb": ch,
                             "processos_chrome": procs, "threads": threading.active_count(), "erros": len(erros),
                             "handlers_rodando": f["rodando"], "handlers_esperando": f["esperando"], "entrada": f["entrada"]})
            print(f"  {amostras[-1]['s']:5d} s · {n} navegações · Python {py:.1f} MB · Chrome {ch:.1f} MB · erros {len(erros)}",
                  flush=True)
        [x.join() for x in ths]
        dur = time.monotonic() - t0
        lat.sort()
        resultado["ativa"] = {
            "abas": len(abas), "segundos": round(dur), "navegacoes": len(lat), "navegacoes_por_s": round(len(lat) / dur, 1),
            "latencia_mediana_ms": round(statistics.median(lat), 1) if lat else None,
            "latencia_p95_ms": round(lat[int(len(lat) * 0.95) - 1], 1) if lat else None,
            "erros": len(erros), "exemplos_de_erro": erros[:10],
            "chrome_mb_max": max((x["chrome_mb"] for x in amostras), default=None),
            "total_mb_inicio": round(amostras[0]["python_mb"] + amostras[0]["chrome_mb"], 1) if amostras else None,
            "total_mb_fim": round(amostras[-1]["python_mb"] + amostras[-1]["chrome_mb"], 1) if amostras else None,
            "fila_no_fim": nav.fila_eventos(), "amostras": amostras}
    finally:
        nav.quit(); srv.shutdown()
    saida = {"versao_vigia": vigia.__version__, "preset": a.preset,
             "maquina": {"sistema": platform.platform(), "nucleos": psutil.cpu_count(),
                         "ram_gb": round(psutil.virtual_memory().total / 2**30, 1), "python": platform.python_version()},
             **resultado}
    os.makedirs(os.path.dirname(a.saida), exist_ok=True)
    json.dump(saida, open(a.saida, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    at = resultado["ativa"]
    print(f"\nFase ativa: {at['abas']} abas, {at['navegacoes']} navegações em {at['segundos']} s "
          f"({at['navegacoes_por_s']}/s), latência mediana {at['latencia_mediana_ms']} ms, p95 {at['latencia_p95_ms']} ms, "
          f"erros {at['erros']}")
    print("Salvo em", a.saida)
    return 1 if at["erros"] else 0


if __name__ == "__main__":
    sys.exit(main())
