#!/usr/bin/env python3
"""Memória dos recursos da 0.5: quanto o import pesa e se localizadores, contextos e HTTP deixam sobras.

    python benchmarks/memoria_05.py --chrome CAMINHO --saida benchmarks/resultados/memoria_05.json

Mede o processo Python (RSS) e o Chrome inteiro (PSS) antes e depois de:
- 2.000 ações com localizadores (get_by_role, get_by_label, fill, click, expect);
- 500 pedidos HTTP com a sessão do navegador;
- 100 contextos abertos e fechados, cada um com 2 abas.
"""
import argparse, gc, http.server, json, os, platform, subprocess, sys, threading, time, warnings

import psutil

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import vigia  # noqa: E402
from vigia import Navegador, expect  # noqa: E402

PAG = b"""<!doctype html><meta charset=utf-8><title>m</title>
<label for=n>Nome</label><input id=n><button onclick="o.textContent=n.value">Salvar</button><p id=o></p>
<ul>""" + b"".join(b"<li class=i><h3>Item %d</h3><a href='/x/%d'>ver</a></li>" % (i, i) for i in range(200)) + b"</ul>"


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        b = PAG if self.path == "/" else json.dumps({"ok": True, "c": self.headers.get("Cookie")}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(b)))
        if self.path == "/login":
            self.send_header("Set-Cookie", "s=1; Path=/; HttpOnly")
        self.end_headers()
        self.wfile.write(b)


def pss(nav):
    tot = 0
    try:
        procs = [psutil.Process(nav.process.pid)] + psutil.Process(nav.process.pid).children(recursive=True)
    except psutil.Error:
        return None
    for p in procs:
        try:
            m = p.memory_full_info()
            tot += getattr(m, "pss", m.rss)
        except psutil.Error:
            pass
    return round(tot / 2**20, 1)


def rss():
    gc.collect()
    return round(psutil.Process().memory_info().rss / 2**20, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    ap.add_argument("--saida", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "resultados", "memoria_05.json"))
    a = ap.parse_args()
    warnings.simplefilter("ignore")
    # quanto pesa o import, num processo novo
    cod = ("import psutil,gc,sys;a=psutil.Process().memory_info().rss;import vigia;gc.collect();"
           "b=psutil.Process().memory_info().rss;print(round((b-a)/2**20,2), len([m for m in sys.modules if m.startswith('vigia')]))")
    imp = subprocess.run([sys.executable, "-c", cod], capture_output=True, text=True,
                         cwd=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")).stdout.split()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    r = {"versao_vigia": vigia.__version__, "sistema": f"{platform.system()} {platform.release()}",
         "import_mb": float(imp[0]) if imp else None, "modulos_vigia_no_import": int(imp[1]) if imp else None}
    with Navegador(binario=a.chrome) as nav:
        nav.get(base + "/")
        time.sleep(1)
        r["inicio"] = {"python_mb": rss(), "chrome_mb": pss(nav), "threads": threading.active_count()}
        t0 = time.perf_counter()
        for i in range(500):
            nav.get_by_label("Nome").fill(f"v{i}")
            nav.get_by_role("button", name="Salvar").click()
            expect(nav.locator("#o")).to_have_text(f"v{i}")
            nav.get_by_role("link", name="ver").nth(i % 200).get_attribute("href")
        r["localizadores"] = {"acoes": 2000, "segundos": round(time.perf_counter() - t0, 1), "python_mb": rss(),
                              "chrome_mb": pss(nav)}
        nav.get(base + "/login")
        t0 = time.perf_counter()
        for _ in range(500):
            assert nav.http.get(base + "/api").json()["c"] == "s=1"
        r["http"] = {"pedidos": 500, "segundos": round(time.perf_counter() - t0, 1), "python_mb": rss(),
                     "chrome_mb": pss(nav)}
        t0 = time.perf_counter()
        for _ in range(100):
            c = nav.new_context()
            c.new_page(base + "/")
            c.new_page()
            c.close()
        time.sleep(1)
        r["contextos"] = {"abertos_e_fechados": 100, "segundos": round(time.perf_counter() - t0, 1), "python_mb": rss(),
                          "chrome_mb": pss(nav), "threads": threading.active_count(), "abas": len(nav.tabs),
                          "contextos_vivos": len(nav.contexts),
                          "contextos_no_chrome": len(nav.cdp_browser("Target.getBrowserContexts")["browserContextIds"])}
        r["fila"] = {k: v for k, v in nav.fila_eventos().items() if k in ("entrada", "prazos_ativos", "em_uso")}
    srv.shutdown()
    os.makedirs(os.path.dirname(os.path.abspath(a.saida)), exist_ok=True)
    with open(a.saida, "w", encoding="utf-8") as f:
        json.dump(r, f, indent=1, ensure_ascii=False)
    print(json.dumps(r, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
