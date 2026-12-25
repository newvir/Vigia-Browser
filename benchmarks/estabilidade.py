#!/usr/bin/env python3
"""Teste de estabilidade: muitas navegações seguidas num navegador só, olhando se a memória, as threads,
os ouvintes de eventos e as filas crescem.

    python benchmarks/estabilidade.py --navegacoes 10000
    python benchmarks/estabilidade.py --horas 8 --amostra 1000      (teste longo; salva o parcial no caminho)

Em cada navegação: abre uma página, clica, e a página faz uma requisição que um route() responde.
A cada 10: navegação sem recarregar (pushState). A cada 100: uma página pesada. A cada 500: abre e fecha
uma aba anônima. As amostras caem longe da página pesada e da aba anônima, para medir o estado normal. A cada --amostra navegações, guarda RAM (PSS no Linux, USS no Windows e no Mac) do
Python e do Chrome, threads, ouvintes e o estado das filas. Salva em benchmarks/resultados/estabilidade.json.
"""
import argparse, gc, http.server, json, os, platform, statistics, sys, threading, time, warnings

import psutil

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))
import paginas  # noqa: E402
import vigia  # noqa: E402
from vigia import By, Navegador  # noqa: E402

PAGINA = ("<title>n{i}</title><button id=b onclick=\"this.dataset.c=(+this.dataset.c||0)+1\">b</button>"
          "<a id=spa onclick=\"history.pushState({{}},'','/n?{i}&spa')\">spa</a>"
          "<script>fetch('/api?{i}').then(r=>r.json()).then(j=>document.title='ok'+j.i)</script>")


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/pesada"):
            b = paginas.pesada().encode()
        else:
            i = self.path.split("?")[1].split("&")[0] if "?" in self.path else "0"
            b = PAGINA.format(i=i).encode()
        self.send_response(200); self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


def _mem(p):
    try:
        m = p.memory_full_info()
        return (getattr(m, "pss", None) or m.uss) / 2**20
    except psutil.Error:
        return 0.0


def medir_memoria():
    eu = psutil.Process()
    filhos = eu.children(recursive=True)
    return round(_mem(eu), 1), round(sum(_mem(p) for p in filhos), 1), len(filhos)


def inclinacao(xs, ys):
    """MB a cada 1.000 navegações (mínimos quadrados)."""
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    den = sum((x - mx) ** 2 for x in xs)
    return 0.0 if not den else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den * 1000


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--navegacoes", type=int, default=10000)
    ap.add_argument("--horas", type=float, help="roda por este tempo em vez de um número fixo de navegações")
    ap.add_argument("--amostra", type=int, default=200)
    ap.add_argument("--chrome", help="chrome-headless-shell (padrão: o instalado pelo vigia-instalar)")
    ap.add_argument("--preset", default="seguro")
    ap.add_argument("--saida", default=os.path.join(AQUI, "resultados", "estabilidade.json"))
    a = ap.parse_args()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        nav = Navegador(a.chrome, preset=a.preset, prazo_route=5)
    respostas = [0]

    def api(req):
        respostas[0] += 1
        req.fulfill(body=json.dumps({"i": req.url.split("?")[1]}), content_type="application/json")
    nav.route("*/api?*", api)

    amostras, erros, t0 = [], [], time.monotonic()

    def amostra(n):
        gc.collect()
        py, chrome, procs = medir_memoria()
        f = nav.fila_eventos()
        amostras.append({"navegacoes": n, "segundos": round(time.monotonic() - t0, 1), "python_mb": py, "chrome_mb": chrome,
                         "total_mb": round(py + chrome, 1), "processos_chrome": procs, "threads": threading.active_count(),
                         "ouvintes": len(nav._conn._listeners), "abas": len(nav.tabs), "pendentes_cdp": len(nav._conn._pending),
                         "fila_em_uso": f["em_uso"], "prazos_ativos": f["prazos_ativos"], "prazos_guardados": f["prazos_guardados"],
                         "eventos_sem_vaga": f["eventos_sem_vaga"], "eventos_na_fila": nav._conn._events.qsize(),
                         "respostas_route": respostas[0], "erros": len(erros)})
        s = amostras[-1]
        print(f"{n:6d} nav · {s['segundos']:7.1f} s · Python {py:6.1f} MB · Chrome {chrome:6.1f} MB ({procs} proc) · "
              f"threads {s['threads']} · ouvintes {s['ouvintes']} · fila {s['fila_em_uso']} · prazos {s['prazos_ativos']} · erros {len(erros)}",
              flush=True)

    try:
        nav.get(base + "/n?0")
        amostra(0)
        limite_t = time.monotonic() + a.horas * 3600 if a.horas else None
        i = 0
        while (i < a.navegacoes) if limite_t is None else (time.monotonic() < limite_t):
            i += 1
            try:
                if i % 100 == 50:
                    nav.get(base + f"/pesada?{i}")
                else:
                    nav.get(base + f"/n?{i}")
                    nav.find_element(By.ID, "b").click()
                    if i % 10 == 0:
                        with nav.expect_navigation(timeout=10):
                            nav.find_element(By.ID, "spa").click()
                if i % 500 == 250:
                    aba = nav.new_incognito_tab()
                    nav.switch_to_tab(aba); nav.get(base + f"/n?{i}&anon"); nav.close_tab()
                    nav.switch_to_tab(nav.tabs[0])
            except Exception as e:  # noqa: BLE001
                erros.append({"navegacao": i, "erro": f"{type(e).__name__}: {e}"[:300]})
                if len(erros) > 50:
                    print("muitos erros; parando", flush=True); break
            if i % a.amostra == 0:
                amostra(i)
                if len(amostras) % 10 == 0:  # salva o parcial, para não perder um teste longo interrompido
                    os.makedirs(os.path.dirname(a.saida), exist_ok=True)
                    with open(a.saida + ".parcial", "w", encoding="utf-8") as f:
                        json.dump({"amostras": amostras, "erros": erros}, f, ensure_ascii=False)
        a.navegacoes = i
        time.sleep(1); amostra(a.navegacoes)
        # Depois de liberar o que o Chrome guarda por opção (caches e lixo do JavaScript), quanto sobra?
        # Se a RAM volta perto do começo, o crescimento era cache; se não volta, é sinal de vazamento.
        for metodo, params in (("HeapProfiler.collectGarbage", None), ("Memory.forciblyPurgeJavaScriptMemory", None),
                               ("Network.clearBrowserCache", None),
                               ("Memory.simulatePressureNotification", {"level": "critical"})):
            try:
                nav.current_tab._send(metodo, params)
            except Exception:  # noqa: BLE001
                pass
        time.sleep(5); amostra(a.navegacoes); amostras[-1]["depois_de_liberar"] = True
    finally:
        nav.quit(); srv.shutdown()

    # resumo: compara o começo (depois do aquecimento) com o fim
    aquecido = [s for s in amostras[:-1] if s["navegacoes"] >= max(a.amostra * 2, a.navegacoes // 10)] or amostras
    xs = [s["navegacoes"] for s in aquecido]
    resumo = {
        "versao_vigia": vigia.__version__, "preset": a.preset, "navegacoes": a.navegacoes, "duracao_s": amostras[-1]["segundos"],
        "erros": len(erros), "total_mb_inicio": aquecido[0]["total_mb"], "total_mb_fim": aquecido[-1]["total_mb"],
        "total_mb_depois_de_liberar": amostras[-1]["total_mb"], "chrome_mb_depois_de_liberar": amostras[-1]["chrome_mb"],
        "total_mb_max": max(s["total_mb"] for s in aquecido),
        "inclinacao_total_mb_por_1000": round(inclinacao(xs, [s["total_mb"] for s in aquecido]), 2),
        "inclinacao_python_mb_por_1000": round(inclinacao(xs, [s["python_mb"] for s in aquecido]), 2),
        "threads_inicio_fim": [aquecido[0]["threads"], aquecido[-1]["threads"]],
        "ouvintes_inicio_fim": [aquecido[0]["ouvintes"], aquecido[-1]["ouvintes"]],
        "fila_em_uso_max": max(s["fila_em_uso"] for s in amostras),
        "prazos_guardados_max": max(s["prazos_guardados"] for s in amostras),
        "pendentes_cdp_fim": amostras[-1]["pendentes_cdp"],
    }
    maquina = {"sistema": platform.platform(), "cpu": platform.processor() or platform.machine(),
               "nucleos": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
               "python": platform.python_version()}
    os.makedirs(os.path.dirname(a.saida), exist_ok=True)
    with open(a.saida, "w", encoding="utf-8") as f:
        json.dump({"maquina": maquina, "resumo": resumo, "amostras": amostras, "erros": erros}, f, indent=1, ensure_ascii=False)
    print("\nResumo:", json.dumps(resumo, ensure_ascii=False))
    try:
        os.remove(a.saida + ".parcial")
    except OSError:
        pass
    print("Salvo em", a.saida)
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
