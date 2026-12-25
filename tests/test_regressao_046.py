#!/usr/bin/env python3
"""Testes de regressão da 0.4.6: a fila de entrada não acumula itens mortos, a fila normal não fica parada atrás da
prioritária, e as respostas dos comandos não atrasam segundos numa rajada de eventos.

    python tests/test_regressao_046.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, json, os, sys, threading, time, warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import Navegador  # noqa: E402
from vigia import cdp  # noqa: E402
from vigia.cdp import _Entrada  # noqa: E402


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def do_GET(self):
        b = b"<title>ok</title>"
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


def ev(method, **params):
    return {"method": method, "sessionId": "s", "params": params}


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
            r = fn(); ok = r is True; err = "" if ok else f"resultado: {r!r}"[:240]
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {str(e).splitlines()[0][:160]}"
        res[nome] = ok
        print(f"{'OK   ' if ok else 'FALHA'} {nome:48} {(time.perf_counter()-t0)*1000:8.1f} ms {err}", flush=True)

    # 1. milhares de prioritários consumidos com um crítico normal pendente: nada se acumula
    def sem_marcas_vazias():
        f = _Entrada(100)
        f.put(ev("Network.requestWillBeSent", requestId="pendente"))
        maior = 0
        for i in range(10000):
            f.put(ev("Page.lifecycleEvent", name="init", n=i))
            f.get()
            maior = max(maior, sum(v for k, v in f.estruturas().items() if k != "fila_mortos"))
        e = f.estruturas()
        return (maior <= 10 and sum(e.values()) <= 2) or (maior, e)
    t("1_prioritarios_consumidos_nao_acumulam", sem_marcas_vazias)

    def descartes_com_despacho_parado():
        f = _Entrada(100)
        for i in range(50000):  # ninguém consome: só descartes
            f.put(ev("Runtime.consoleAPICalled", n=i))
        e = f.estruturas()
        return (f.qsize() == 100 and e["fila"] <= 2200 and e["descartaveis"] <= 100
                and f.est["entrada_compactacoes"] > 0) or (f.qsize(), e, f.est)
    t("1_descartes_com_despacho_parado_compactam", descartes_com_despacho_parado)

    def teto_misturado():
        f = _Entrada(10)  # teto de críticos: 1000
        for i in range(3000):
            f.put(ev("Page.lifecycleEvent" if i % 2 else "Network.loadingFinished", n=i))
        e = f.estruturas(); saida = []
        f.fechar()
        while (m := f.get()) is not None:
            saida.append(m["params"]["n"])
        return (len(saida) == 1000 and min(saida) == 2000 and e["alta"] + e["criticos_normais"] <= 1000
                and f.est["entrada_criticos_descartados"] == 2000) or (len(saida), min(saida), e, f.est)
    t("1_teto_dos_criticos_tira_o_mais_antigo", teto_misturado)

    # 2. justiça entre prioritários e normais
    def justica():
        f = _Entrada(100)
        f.put(ev("Runtime.consoleAPICalled", n="normal"))
        f.put(ev("Network.loadingFinished", n="normal2"))
        saida = []
        for i in range(100):
            f.put(ev("Page.lifecycleEvent", name="init", n=i))
            saida.append(f.get()["params"]["n"])
        pos = [saida.index("normal"), saida.index("normal2")]
        return pos == [8, 17] or (pos, saida[:20])
    t("2_fila_normal_sai_a_cada_8_prioritarios", justica)

    def prioridade_continua():
        f = _Entrada(100)
        for i in range(3):
            f.put(ev("Runtime.consoleAPICalled", n=f"c{i}"))
        f.put(ev("Page.lifecycleEvent", name="load", n="load"))
        return f.get()["params"]["n"] == "load"
    t("2_prioritario_ainda_sai_primeiro", prioridade_continua)

    # 3. métricas das estruturas reais
    def metricas():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            n = Navegador(a.chrome)
        try:
            e = n.fila_eventos()["entrada_estruturas"]
            return set(e) == {"alta", "fila", "fila_mortos", "descartaveis", "criticos_normais", "chaves"} or e
        finally:
            n.quit()
    t("3_fila_eventos_mostra_as_estruturas", metricas)

    # 4. rajada de eventos: as respostas dos comandos não atrasam segundos
    def respostas_na_rajada():
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            n = Navegador(a.chrome)
        try:
            aba = n.current_tab
            aba._send("Runtime.enable")
            n._conn.on("Runtime.consoleAPICalled", lambda p: time.sleep(0.002), aba.session_id)
            n.get(base + "/")
            lat, para = [], threading.Event()
            def pingar():
                while not para.is_set():
                    t0 = time.perf_counter(); n._conn.send("Browser.getVersion"); lat.append((time.perf_counter() - t0) * 1000)
                    para.wait(0.02)
            th = threading.Thread(target=pingar, daemon=True); th.start()
            aba.execute_script("for(let i=0;i<30000;i++)console.log('evento '+i)")
            time.sleep(4); para.set(); th.join(10)
            print(f"      resposta de comando durante 30.000 eventos: máximo {max(lat):.0f} ms, "
                  f"orjson {'sim' if cdp._loads is not json.loads else 'não'}", flush=True)
            return max(lat) < 1000 or max(lat)   # na 0.4.5 passava de 3 s
        finally:
            n.quit()
    t("4_respostas_nao_atrasam_na_rajada", respostas_na_rajada)

    def json_sem_orjson():
        original = cdp._loads
        try:
            cdp._loads = json.loads
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                n = Navegador(a.chrome)
            try:
                n.get(base + "/")
                return n.title == "ok"
            finally:
                n.quit()
        finally:
            cdp._loads = original
    t("4_funciona_sem_o_orjson", json_sem_orjson)

    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram. Falhas: {falhas or 'nenhuma'}")
    srv.shutdown()
    return falhas


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
