#!/usr/bin/env python3
"""Testes de regressão da 0.4.3: os três pontos da terceira revisão e testes de estresse dos handlers.

    python tests/test_regressao_043.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, os, random, shutil, sys, tempfile, threading, time, warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import Navegador  # noqa: E402
from vigia.cdp import CDPError, _Relogio  # noqa: E402
from vigia.recursos import Requisicao  # noqa: E402


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b = (b"original" if self.path.startswith("/x") else b"<title>ok</title>")
        self.send_response(200); self.send_header("Content-Type", "text/plain" if self.path.startswith("/x") else "text/html")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


class _ConnFalsa:
    def __init__(self): self.enviados, self.estatisticas = [], {"prazos_vencidos": 0}
    def send_async(self, m, p, sid): self.enviados.append(m)


class _AbaFalsa:
    """Aba de mentira: o envio falha as `falhas` primeiras vezes."""
    session_id = "s"
    def __init__(self, falhas): self.falhas, self._conn, self.enviados = falhas, _ConnFalsa(), []
    def _send(self, m, p=None, timeout=None):
        if self.falhas > 0:
            self.falhas -= 1; raise CDPError("falha simulada no envio")
        self.enviados.append(m)


def _req(aba):
    return Requisicao(aba, {"requestId": "1", "request": {"url": "http://exemplo/", "method": "GET"}})


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--chrome")
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    tmp = tempfile.mkdtemp(); res = {}

    def t(nome, fn):
        t0 = time.perf_counter()
        try:
            r = fn(); ok = r is True; err = "" if ok else f"resultado: {r!r}"[:200]
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {str(e).splitlines()[0][:160]}"
        res[nome] = ok
        print(f"{'OK   ' if ok else 'FALHA'} {nome:40} {(time.perf_counter()-t0)*1000:8.1f} ms {err}", flush=True)

    def abrir(**kw):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return Navegador(a.chrome, **kw)

    # 1. relógio dos prazos
    def cancelar_depois_de_vencer():
        r = _Relogio()
        toks = [r.agendar(0.01, lambda: None) for _ in range(10)]
        time.sleep(0.3)
        for tok in toks:
            r.cancelar(tok); r.cancelar(tok)
        ok = r.pendentes() == 0 and r.tamanho() == 0
        r.parar()
        return ok or (r.pendentes(), r.tamanho())
    t("1_cancelar_prazo_vencido_nao_acumula", cancelar_depois_de_vencer)

    def muitos_cancelados_nao_crescem():
        r = _Relogio(); maior = 0
        for _ in range(20000):
            r.cancelar(r.agendar(30, lambda: None)); maior = max(maior, r.tamanho())
        ok = r.pendentes() == 0 and maior <= 130
        r.parar()
        return ok or (r.pendentes(), maior)
    t("1_20000_prazos_cancelados_memoria_fixa", muitos_cancelados_nao_crescem)

    def relogio_com_threads():
        r = _Relogio(); chamados = []; trava = threading.Lock()
        def trabalho():
            for i in range(2000):
                tok = r.agendar(random.choice((0.001, 0.05, 5)), lambda: (trava.acquire(), chamados.append(1), trava.release()))
                if i % 2: r.cancelar(tok)
        ths = [threading.Thread(target=trabalho) for _ in range(8)]
        [x.start() for x in ths]; [x.join() for x in ths]
        time.sleep(0.3)
        pend = r.pendentes(); r.parar()
        return pend >= 0 and pend <= 8 * 1000 or pend
    t("1_relogio_com_8_threads_nunca_negativo", relogio_com_threads)

    # 3. estado da requisição quando o envio falha
    def falha_com_prazo_vencido():
        aba = _AbaFalsa(falhas=1); req = _req(aba)
        try:
            req.continue_()
        except CDPError:
            pass
        req._prazo_vencido(1)
        return req.respondida and aba._conn.enviados == ["Fetch.continueRequest"] or (req.estado, aba._conn.enviados)
    t("3_envio_falho_prazo_ainda_solta", falha_com_prazo_vencido)

    def falha_e_nova_tentativa():
        aba = _AbaFalsa(falhas=1); req = _req(aba)
        try:
            req.fulfill(body="x"); return "não lançou"
        except CDPError:
            pass
        livre = req.estado == "livre"
        req.continue_()
        return livre and req.respondida and aba.enviados == ["Fetch.continueRequest"]
    t("3_envio_falho_requisicao_volta_livre", falha_e_nova_tentativa)

    def resposta_dupla_ignorada():
        aba = _AbaFalsa(falhas=0); req = _req(aba)
        req.continue_(); req.abort(); req._prazo_vencido(1)
        return aba.enviados == ["Fetch.continueRequest"] and aba._conn.enviados == []
    t("3_segunda_resposta_e_ignorada", resposta_dupla_ignorada)

    # 2. expose_function com a fila cheia
    def expose_fila_cheia_rejeita():
        n = abrir(fila_eventos=4)
        try:
            n.expose_function("lenta", lambda x: (time.sleep(4), x)[1])  # mais que a espera por vaga (2 s)
            n.get(base + "/")
            n.execute_script("window.ok=0;window.erro=0;window.msg='';for(let i=0;i<80;i++)"
                             "window.lenta(i).then(()=>window.ok++,e=>{window.erro++;window.msg=String(e)})")
            n.wait_for_function("window.ok+window.erro>=80", timeout=60)
            ok, erro, msg = n.execute_script("return [window.ok, window.erro, window.msg]")
            return ok >= 20 and erro > 0 and "fila" in msg or (ok, erro, msg)
        finally:
            n.quit()
    t("2_expose_function_fila_cheia_nao_pendura", expose_fila_cheia_rejeita)

    # 4. estresse dos handlers
    def estresse_route():
        n = abrir(prazo_route=1)  # fila padrão (1024): a rajada inteira cabe na fila de espera
        solta = threading.Event()
        def handler(req):
            i = int(req.url.split("?")[1])
            if i % 5 == 0: req.fulfill(body="trocado", content_type="text/plain")
            elif i % 5 == 1: time.sleep(0.2); req.continue_()
            elif i % 5 == 2: raise ValueError("handler com erro")
            elif i % 5 == 3: solta.wait(2.5)               # passa do prazo
            else: pass                                    # não responde: o Vigia deixa seguir
        try:
            threads_antes = threading.active_count()
            n.route("*/x?*", handler)
            n.get(base + "/")
            n.execute_script("window.r={};for(let i=0;i<500;i++)fetch('/x?'+i).then(r=>r.text()).then(t=>window.r[i]=t,()=>window.r[i]='erro')")
            n.wait_for_function("Object.keys(window.r).length>=500", timeout=120)
            r = n.execute_script("return window.r")
            solta.set(); time.sleep(1.5)
            f = n.fila_eventos()
            # com a fila cheia por muito tempo, a requisição segue sem o handler ("original"); nenhuma fica pendurada
            trocados = sum(1 for k, v in r.items() if int(k) % 5 == 0 and v == "trocado")
            originais = sum(1 for k, v in r.items() if v == "original")
            print(f"      500 requisições: {trocados} trocadas pelo handler, {originais} seguiram, "
                  f"{f['eventos_sem_vaga']} sem vaga, {f['prazos_vencidos']} prazos vencidos", flush=True)
            ok = (trocados + originais == 500 and trocados >= 50 and f["em_uso"] == 0 and f["prazos_ativos"] == 0
                  and f["prazos_guardados"] <= 200 and threading.active_count() <= threads_antes + 20)
            return ok or (trocados, originais, f, threading.active_count() - threads_antes)
        finally:
            solta.set(); n.quit()
    t("4_estresse_500_requisicoes_misturadas", estresse_route)

    def estresse_expose():
        n = abrir(fila_eventos=16)
        try:
            n.expose_function("dobro", lambda x: 2 * x)
            n.get(base + "/")
            # fila cheia rejeita a promessa (caso 2), mas quem volta tem de trazer o resultado da própria chamada
            n.execute_script("window.f=0;window.ok=0;window.errado=0;window.outro=[];for(let i=0;i<1000;i++)window.dobro(i)"
                             ".then(v=>{v===2*i?window.ok++:window.errado++},e=>{if(!/fila/.test(e))window.outro.push(String(e))})"
                             ".finally(()=>window.f++)")
            n.wait_for_function("window.f>=1000", timeout=60)
            ok, errado, outro = n.execute_script("return [window.ok, window.errado, window.outro.slice(0, 3)]")
            return (ok >= 16 and errado == 0 and not outro and n.fila_eventos()["em_uso"] == 0) or (ok, errado, outro)
        finally:
            n.quit()
    t("4_estresse_1000_chamadas_expose_function", estresse_expose)

    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram. Falhas: {falhas or 'nenhuma'}")
    srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    return falhas


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
