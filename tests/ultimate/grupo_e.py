"""Grupo E: falhas e recuperação (T021 a T028). Aqui as falhas são provocadas: o que reprova é operação pendurada,
estado inconsistente ou falha que não devia acontecer."""
import os
import signal
import socket
import tempfile
import threading
import time
import urllib.error

from base import teste
from fixtures.cdp_falso import CDPFalso
from fixtures.rede import RedeRuim
from vigia import cdp
from vigia.cdp import CDPError


def _prazo(fn, limite, *a, **kw):
    """Roda fn e devolve (resultado ou exceção, segundos). Reprova quem passar muito do limite (pendurado)."""
    t0 = time.monotonic()
    try:
        r = fn(*a, **kw)
    except BaseException as e:  # noqa: BLE001
        r = e
    return r, time.monotonic() - t0


@teste("T021", "E", "Handler lento ou que nunca termina")
def t021(ctx):
    prazo = ctx.n(3, 5, 8)
    nav = ctx.navegador(prazo_route=prazo)
    a = nav.current_tab
    b = nav.new_tab(switch=False)
    a.get(ctx.srv.url + "/normal")
    nunca = threading.Event()
    tempos = {"rapido": 0, "lento": ctx.n(2, 5, 5), "muito_lento": ctx.n(5, 15, 30)}

    def h(nome):
        def fn(req):
            if nome == "nunca":
                nunca.wait()           # só volta no fim do teste
            else:
                time.sleep(tempos[nome])
            try:
                req.continue_()
            except Exception:
                pass
        return fn
    for nome in ("rapido", "lento", "muito_lento", "nunca"):
        a.route(f"*/seq?h={nome}*", h(nome))
    t0 = time.monotonic()
    res = {}
    th = threading.Thread(target=lambda: res.__setitem__("v", a.execute_async_script(
        "const cb = arguments[0]; const ps = []; const t0 = performance.now();"
        "for (const n of ['rapido','lento','muito_lento','nunca']) for (let i = 0; i < 4; i++)"
        "  ps.push(fetch('/seq?h=' + n + '&i=' + i).then(r => [n, r.status, Math.round(performance.now() - t0)]));"
        "Promise.all(ps).then(cb);", timeout=120)), daemon=True)
    th.start()
    lat_b = []
    while th.is_alive() and time.monotonic() - t0 < 60:  # a outra aba navega e roda comandos enquanto isso
        t1 = time.monotonic()
        ctx.op(b.get, ctx.srv.url + f"/normal?b={len(lat_b)}")
        ctx.op(b.execute_script, "return 1")
        lat_b.append((time.monotonic() - t1) * 1000)
    th.join(5)
    r = res.get("v") or []
    por = {}
    for nome, st, ms in r:
        por.setdefault(nome, []).append((st, ms))
    ctx.metrica("respostas", por)
    ctx.metrica("outra_aba_ms_max", round(max(lat_b), 1) if lat_b else None)
    ctx.checar("as 16 requisições terminaram", len(r) == 16, len(r))
    ctx.checar("todas com 200 (o prazo deixa seguir sem mudança)", all(st == 200 for _, st, _ in r))
    nunca_ms = [ms for st, ms in por.get("nunca", [])]
    ctx.checar(f"o handler que nunca volta é liberado pelo prazo de {prazo} s",
               nunca_ms and max(nunca_ms) < (prazo + 3) * 1000, nunca_ms)
    ctx.checar("a outra aba nunca ficou presa (< 1 s por navegação + comando)", lat_b and max(lat_b) < 1000,
               round(max(lat_b), 1) if lat_b else None)
    f = nav._conn.fila()
    ctx.checar("prazos vencidos foram contados", f["prazos_vencidos"] >= 4, f["prazos_vencidos"])
    ctx.checar("trabalhadores ocupados nunca passam do limite", f["em_uso_pico"] <= f["limite"])
    nunca.set()  # solta os handlers presos
    fim = time.monotonic() + 40
    while nav._conn.fila()["em_uso"] and time.monotonic() < fim:
        time.sleep(0.1)
    ctx.checar("os trabalhadores voltam a zero depois", nav._conn.fila()["em_uso"] == 0, nav._conn.fila()["em_uso"])


def _conexao(srv, timeout=1):
    return cdp.Connection(srv.url, timeout=timeout)


@teste("T022", "E", "Comando CDP sem resposta (CDP falso)")
def t022(ctx):
    srv = CDPFalso()
    conn = _conexao(srv)
    try:
        srv.regra("Lento.nunca", "nunca")
        r, s = _prazo(conn.send, 3, "Lento.nunca")
        ctx.falha_esperada("sem resposta")
        ctx.checar("comando sem resposta expira no prazo (1 s)", isinstance(r, TimeoutError) and s < 1.5, (type(r), s))
        ctx.checar("o Future expirado sai da lista de pendentes", len(conn._pending) == 0, len(conn._pending))
        srv.regra("Lento.atrasado", "atrasar", 1.5)
        r, s = _prazo(conn.send, 3, "Lento.atrasado")
        ctx.falha_esperada("resposta depois do prazo")
        outro = conn.send("Normal.x")                     # enquanto a resposta atrasada não chega
        time.sleep(1.0)                                   # a atrasada chega agora
        depois = conn.send("Normal.y")
        ctx.checar("resposta atrasada não vai para outro comando",
                   (outro.get("metodo"), depois.get("metodo")) == ("Normal.x", "Normal.y"), (outro, depois))
        srv.regra("Dup.x", "duplicar")
        r1 = conn.send("Dup.x")
        r2 = conn.send("Normal.z")
        ctx.checar("resposta duplicada é usada uma vez só", (r1["metodo"], r2["metodo"]) == ("Dup.x", "Normal.z"))
        srv.regra("Id.errado", "id_errado")
        r, s = _prazo(conn.send, 3, "Id.errado")
        ctx.falha_esperada("id inexistente")
        ctx.checar("resposta com id que ninguém pediu é ignorada (o comando expira)", isinstance(r, TimeoutError))
        ctx.checar("a conexão continua boa depois", conn.send("Normal.w")["metodo"] == "Normal.w")
        srv.regra("Erro.x", "erro", "falhou de propósito")
        r, _ = _prazo(conn.send, 3, "Erro.x")
        ctx.falha_esperada("erro do CDP")
        ctx.checar("erro do CDP vira CDPError com a mensagem", isinstance(r, CDPError) and "de propósito" in str(r))
        srv.regra("Lixo.x", "lixo")
        ctx.checar("mensagem inválida é ignorada", conn.send("Lixo.x")["metodo"] == "Lixo.x")
        # muitos comandos ao mesmo tempo, metade sem resposta: nada fica pendente
        srv.regra("Talvez.nunca", "nunca")
        futs = [conn.send_async("Talvez.nunca" if i % 2 else f"Ok.{i}") for i in range(ctx.n(200, 1000, 2000))]
        oks = sum(1 for i, f in enumerate(futs) if i % 2 == 0 and f.result(5)["metodo"] == f"Ok.{i}")
        ctx.checar("respostas certas para cada um de muitos comandos", oks == len(futs) // 2 + len(futs) % 2, oks)
        ctx.checar("send_async sem resposta fica pendente (quem chamou é que espera)", len(conn._pending) >= len(futs) // 2)
        # desconexão durante a espera: todos os pendentes falham na hora
        srv.regra("Cai.agora", "desconectar", 0.2)
        pend = conn.send_async("Talvez.nunca")
        r, s = _prazo(conn.send, 10, "Cai.agora", timeout=10)
        ctx.falha_esperada("desconexão")
        ctx.checar("desconexão durante a espera falha logo (não espera os 10 s)", isinstance(r, CDPError) and s < 2,
                   (type(r).__name__, round(s, 2)))
        ctx.checar("os outros pendentes também falham", pend.done() and isinstance(pend.exception(), CDPError))
        ctx.checar("nenhum Future pendente depois da queda", len(conn._pending) == 0, len(conn._pending))
        r, s = _prazo(conn.send, 1, "Depois.x")
        ctx.falha_esperada("enviar com a conexão fechada")
        ctx.checar("enviar depois da queda falha na hora", isinstance(r, CDPError) and s < 0.2)
    finally:
        conn.close()
        srv.fechar()


@teste("T023", "E", "Chrome encerrado à força")
def t023(ctx):
    nav = ctx.navegador()
    nav.get(ctx.srv.url + "/normal")
    pid = nav.process.pid
    em_voo = {}
    th = threading.Thread(target=lambda: em_voo.__setitem__("r", _prazo(
        nav.execute_async_script, 60, "setTimeout(arguments[0], 20000)", timeout=30)), daemon=True)
    th.start()
    time.sleep(0.5)
    t0 = time.monotonic()
    os.kill(pid, signal.SIGKILL)
    th.join(10)
    r, s = em_voo.get("r", (None, 99))
    ctx.falha_esperada("Chrome morto")
    ctx.checar("a operação em andamento falha logo (< 3 s), sem pendurar", isinstance(r, CDPError) and s < 3,
               (type(r).__name__, round(s, 2)))
    r, s = _prazo(nav.execute_script, 2, "return 1")
    ctx.falha_esperada("comando depois da queda")
    ctx.checar("comando depois da queda falha na hora", isinstance(r, CDPError) and s < 0.5, (type(r).__name__, s))
    ctx.checar("a conexão aparece como fechada", nav._conn._closed)
    r, s = _prazo(nav.quit, 10)
    ctx.checar("quit() funciona mesmo com o Chrome morto", not isinstance(r, BaseException) and s < 8, (r, round(s, 2)))
    ctx.metrica("detectou_em_s", round(time.monotonic() - t0, 2))
    novo = ctx.navegador()  # recuperação: um navegador novo funciona
    novo.get(ctx.srv.url + "/normal")
    ctx.checar("um navegador novo funciona depois", novo.title == "normal")


@teste("T024", "E", "Renderizador derrubado")
def t024(ctx):
    nav = ctx.navegador()
    a = nav.current_tab
    a.get(ctx.srv.url + "/pagina/contador")
    b = nav.new_tab(ctx.srv.url.replace("127.0.0.1", "localhost") + "/pagina/contador", switch=False)  # outro site
    caiu = threading.Event()
    nav._conn.on("Inspector.targetCrashed", lambda p: caiu.set(), a.session_id)
    a._send("Inspector.enable")
    try:
        a._conn.send_async("Page.crash", None, a.session_id)
    except CDPError:
        pass
    ctx.falha_esperada("aba derrubada")
    ctx.checar("o Chrome avisa que a aba caiu", caiu.wait(10))
    r, s = _prazo(a.execute_script, 35, "return 1")
    ctx.checar("comando na aba caída não pendura (falha em até 5 s)", isinstance(r, BaseException) and s < 5,
               (type(r).__name__ if isinstance(r, BaseException) else r, round(s, 2)))
    b.get_by_role("button", name="Somar").click()
    ctx.checar("a outra aba continua funcionando", b.get_by_test_id("valor").inner_text() == "1")
    r, s = _prazo(a.get, 30, ctx.srv.url + "/normal")
    ctx.checar("a aba caída volta a funcionar ao navegar de novo", not isinstance(r, BaseException) and a.title == "normal",
               (type(r).__name__ if isinstance(r, BaseException) else "ok", round(s, 2)))


@teste("T025", "E", "Desconexão do websocket CDP")
def t025(ctx):
    nav = ctx.navegador()
    nav.get(ctx.srv.url + "/normal")
    em_voo = {}
    th = threading.Thread(target=lambda: em_voo.__setitem__("r", _prazo(
        nav.execute_async_script, 60, "setTimeout(arguments[0], 20000)", timeout=30)), daemon=True)
    th.start()
    time.sleep(0.5)
    nav._conn.ws.sock.shutdown(socket.SHUT_RDWR)  # derruba o transporte por baixo do websocket
    th.join(10)
    r, s = em_voo.get("r", (None, 99))
    ctx.falha_esperada("websocket derrubado")
    ctx.checar("a operação pendente termina com erro logo (< 2 s)", isinstance(r, CDPError) and s < 2,
               (type(r).__name__, round(s, 2)))
    ctx.checar("nenhum Future pendente", len(nav._conn._pending) == 0, len(nav._conn._pending))
    r, s = _prazo(nav.get, 5, ctx.srv.url + "/normal")
    ctx.falha_esperada("navegar sem conexão")
    ctx.checar("comandos novos falham na hora", isinstance(r, CDPError) and s < 0.5, (type(r).__name__, round(s, 2)))
    r, s = _prazo(nav.quit, 15)
    ctx.checar("quit() fecha o Chrome mesmo sem a conexão", s < 10 and nav.process.poll() is not None,
               (round(s, 2), nav.process.poll()))


@teste("T026", "E", "Rede lenta e instável")
def t026(ctx):
    nav = ctx.navegador()
    aba = nav.current_tab
    aba._ligar_rede()
    cen = {}

    def emular(latencia=0, perda=0.0, offline=False):
        p = {"offline": offline, "latency": latencia, "downloadThroughput": -1, "uploadThroughput": -1}
        if perda:
            p["packetLoss"] = perda
        aba._send("Network.emulateNetworkConditions", p)

    # O packetLoss do Network.emulateNetworkConditions só vale para WebRTC (diz o próprio protocolo do Chrome), então
    # não simula perda de pacotes em HTTP. A perda real de pacotes TCP é o T036.
    for nome, lat, perda in (("lenta 500 ms", 500, 0), ("muito lenta 2 s", 2000, 0)):
        try:
            emular(lat, perda)
        except CDPError as e:
            cen[nome] = f"não emulou: {e}"
            ctx.checar(f"{nome}: o Chrome aceitou a emulação", False, str(e)[:120])  # sem rodar não conta como aprovado
            continue
        t0 = time.monotonic()
        try:
            nav.get(ctx.srv.url + f"/pagina/contador?c={nome}", timeout=30)
            nav.get_by_role("button", name="Somar").click()
            ok = nav.get_by_test_id("valor").inner_text() == "1"
            cen[nome] = {"ok": ok, "s": round(time.monotonic() - t0, 2)}
            ctx.checar(f"{nome}: navega e clica", ok)
            if lat >= 500:
                ctx.checar(f"{nome}: a latência foi aplicada", time.monotonic() - t0 >= lat / 1000)
        except Exception as e:
            cen[nome] = f"erro: {type(e).__name__}"
            ctx.checar(f"{nome}: navega e clica", False, cen[nome])
    emular()
    # oscilação e quedas com o repasse de rede ruim (HTTP do Vigia e navegação)
    rede = RedeRuim(ctx.srv.porta)
    try:
        rede.latencia_ms, rede.oscilacao_ms = 100, 1900
        t0 = time.monotonic()
        r = nav.http.get(rede.url + "/echo", timeout=20)
        ctx.checar("oscilação 100 a 2.000 ms: o HTTP do Vigia completa", r.status == 200)
        nav.get(rede.url + "/normal", timeout=30)
        ctx.checar("oscilação: a navegação completa", nav.title == "normal")
        rede.latencia_ms = rede.oscilacao_ms = 0
        rede.perda = 0.3
        pasta = tempfile.mkdtemp()
        caminho = nav.http.download(rede.url + "/download/instavel.bin?mb=4", pasta, retry=8, timeout=10)
        tam = os.path.getsize(caminho)
        from fixtures.servidor import conteudo_esperado
        with open(caminho, "rb") as f:
            certo = f.read() == conteudo_esperado(tam)
        ctx.checar("conexões caindo (30%): o download retoma e termina íntegro", tam == 4 * 2**20 and certo,
                   (tam, certo, rede.derrubadas))
        ctx.metrica("conexoes_derrubadas", rede.derrubadas)
        rede.perda = 0
        segundos = ctx.n(3, 10, 10)
        rede.cair(segundos)
        r, s = _prazo(nav.http.get, 3, rede.url + "/normal", timeout=2)
        ctx.falha_esperada("rede fora do ar")
        ctx.checar("fora do ar: o HTTP falha com erro, sem pendurar", isinstance(r, (OSError, urllib.error.URLError)) and s < 3,
                   (type(r).__name__, round(s, 2)))
        r, s = _prazo(nav.get, 15, rede.url + "/normal", timeout=10)
        ctx.checar("fora do ar: a navegação mostra erro ou dá timeout, sem pendurar", s < 12, round(s, 2))
        time.sleep(segundos + 0.5)
        ctx.checar("a rede volta: HTTP funciona de novo", nav.http.get(rede.url + "/normal", timeout=5).status == 200)
        nav.get(rede.url + "/normal", timeout=10)
        ctx.checar("a rede volta: navegação funciona de novo", nav.title == "normal")
    finally:
        rede.fechar()
    emular(offline=True)
    r, s = _prazo(nav.get, 15, ctx.srv.url + "/normal?off=1", timeout=10)
    ctx.falha_esperada("offline")
    emular()
    nav.get(ctx.srv.url + "/normal?on=1")
    ctx.checar("offline e de volta: navegação recupera", nav.title == "normal")
    r, s = _prazo(nav.http.get, 15, "http://nao-existe.invalid/", timeout=5)
    ctx.falha_esperada("DNS")
    ctx.checar("DNS que não resolve: erro claro no HTTP, sem pendurar", isinstance(r, OSError) and s < 10,
               (type(r).__name__, round(s, 2)))
    r, s = _prazo(nav.get, 20, "http://nao-existe.invalid/", timeout=15)
    ctx.checar("DNS que não resolve: a navegação não pendura", s < 16, round(s, 2))
    ctx.metrica("cenarios", cen)


@teste("T027", "E", "Servidor que nunca responde")
def t027(ctx):
    nav = ctx.navegador()
    u = ctx.srv.url
    for caminho, esperado in (("/never", "timeout"), ("/slow?s=30", "timeout"), ("/partial", "timeout"),
                              ("/disconnect", "qualquer"), ("/random", "ok"), ("/large?mb=20", "qualquer"),
                              ("/redirect?n=3&to=/normal", "ok")):
        r, s = _prazo(nav.get, 10, u + caminho, timeout=3)
        if esperado == "timeout":
            ctx.falha_esperada("página sem resposta")
            ctx.checar(f"get {caminho}: TimeoutError no prazo de 3 s", isinstance(r, TimeoutError) and s < 4.5,
                       (type(r).__name__, round(s, 2)))
        elif esperado == "ok":
            ctx.checar(f"get {caminho}: carrega", not isinstance(r, BaseException) and s < 4, (type(r).__name__, round(s, 2)))
        else:
            # /disconnect vira página de erro; /large (binário) vira download, e o get() avisa com CDPError
            ctx.checar(f"get {caminho}: termina (erro, download ou página de erro) sem pendurar", s < 4.5, round(s, 2))
    nav.get(u + "/normal")
    ctx.checar("o navegador continua bom depois", nav.title == "normal")
    for metodo in ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"):
        for caminho in ("/never", "/partial"):
            if metodo == "HEAD" and caminho == "/partial":
                continue  # HEAD não tem corpo: o cabeçalho chega inteiro e a resposta está certa
            r, s = _prazo(nav.http.request, 5, metodo, u + caminho, timeout=2)
            ctx.falha_esperada("HTTP sem resposta")
            ctx.checar(f"http {metodo} {caminho}: erro no prazo de 2 s", isinstance(r, BaseException) and s < 3,
                       (type(r).__name__, round(s, 2)))
        r, s = _prazo(nav.http.request, 5, metodo, u + "/disconnect", timeout=2)
        ctx.falha_esperada("HTTP desconectado")
        ctx.checar(f"http {metodo} /disconnect: erro claro", isinstance(r, BaseException) and s < 3, type(r).__name__)
    r = nav.http.get(u + "/large?mb=20", timeout=30)
    ctx.checar("http /large 20 MB completo", len(r.content) == 20 * 2**20)
    r = nav.http.get(u + "/redirect?n=5&to=/echo")
    ctx.checar("http /redirect com 5 saltos", r.status == 200 and len(r.historico) == 5)
    pasta = tempfile.mkdtemp()
    r, s = _prazo(nav.http.download, 20, u + "/partial", pasta, retry=1, timeout=2)
    ctx.falha_esperada("download sem fim")
    ctx.checar("download que para no meio: erro depois das tentativas, sem pendurar",
               isinstance(r, BaseException) and s < 10, (type(r).__name__, round(s, 2)))
    ctx.checar("download que falhou não deixa .parcial", not [f for f in os.listdir(pasta) if f.endswith(".parcial")])
    r, s = _prazo(nav.execute_async_script, 15,
                  "fetch('/never', {signal: AbortSignal.timeout(2000)}).then(r => arguments[0]('ok'))"
                  ".catch(e => arguments[0](e.name))", timeout=10)
    ctx.checar("fetch da página com AbortSignal.timeout termina no prazo", r == "TimeoutError" and s < 3, (r, round(s, 2)))


@teste("T028", "E", "Respostas fora de ordem (CDP falso)")
def t028(ctx):
    srv = CDPFalso()
    conn = _conexao(srv, timeout=5)
    try:
        n = ctx.n(100, 500, 1000)
        srv.regra("Ordem.x", "segurar")
        futs = [(i, conn.send_async("Ordem.x", {"i": i})) for i in range(n)]
        time.sleep(0.5)
        srv.soltar_segurados(ordem_inversa=True)
        ids = [f.result(5)["id"] for _, f in futs]  # o falso devolve o id do pedido dentro do resultado
        ctx.checar("cada Future recebeu a resposta do seu próprio id, mesmo chegando ao contrário",
                   ids == sorted(ids) and len(set(ids)) == n, ids[:5])
        # embaralhado, misturado com respostas normais e eventos
        import random
        srv.regra("Ordem.x", "segurar")
        futs = [conn.send_async("Ordem.x") for _ in range(n)]
        normais = [conn.send_async("Normal.x") for _ in range(n)]
        time.sleep(0.3)
        random.shuffle(srv.segurados)
        for k in range(50):
            srv.evento("Teste.evento", {"k": k})
        srv.soltar_segurados(ordem_inversa=False)
        ok = all(f.result(5)["metodo"] == "Ordem.x" for f in futs) and all(f.result(5)["metodo"] == "Normal.x"
                                                                          for f in normais)
        ctx.checar("embaralhadas e misturadas com eventos: cada uma no lugar certo", ok)
        ctx.checar("nenhum pendente no fim", len(conn._pending) == 0, len(conn._pending))
        ctx.op(lambda: None)
    finally:
        conn.close()
        srv.fechar()


def _iptables(*args):
    import subprocess
    return subprocess.run(["iptables", *args], capture_output=True, text=True, timeout=10)


@teste("T036", "E", "Perda real de pacotes TCP")
def t036(ctx):
    """Complemento do T026: descarta de verdade uma fração dos pacotes TCP de e para um servidor local (iptables,
    módulo statistic), nos dois sentidos. O TCP retransmite; o Vigia, o Chrome e o cliente HTTP têm de terminar certo."""
    import shutil as _sh
    if os.name != "posix" or os.geteuid() != 0 or not _sh.which("iptables"):
        ctx.inconclusivo("precisa de Linux, root e iptables para descartar pacotes de verdade")
    if _iptables("-L", "INPUT", "-n").returncode != 0:
        ctx.inconclusivo("o iptables não pode ser usado aqui (sem permissão de rede)")
    from fixtures.servidor import Servidor, conteudo_esperado
    srv = Servidor()
    porta = str(srv.porta)
    marca = ["-m", "comment", "--comment", "vigia-suite-T036"]
    regras = []

    def perder(fracao):
        for r in regras:
            _iptables("-D", *r)
        regras.clear()
        if fracao:
            for sentido in ("--dport", "--sport"):
                r = ["INPUT", "-p", "tcp", sentido, porta, "-m", "statistic", "--mode", "random",
                     "--probability", str(fracao), *marca, "-j", "DROP"]
                if _iptables("-I", *r).returncode != 0:
                    ctx.inconclusivo("o iptables recusou a regra de descarte")
                regras.append(r)

    def descartados():
        out = _iptables("-L", "INPUT", "-v", "-n", "-x").stdout
        return sum(int(l.split()[0]) for l in out.splitlines() if "vigia-suite-T036" in l)

    nav = ctx.navegador()
    pasta = tempfile.mkdtemp(prefix="suite-perda-")
    etapas = []
    try:
        for fracao in (0.01, 0.05, 0.10)[:ctx.n(2, 3, 3)]:
            perder(fracao)
            nome = f"{fracao:.0%}"
            t0 = time.monotonic()
            n_nav, n_fetch, n_http = ctx.n(5, 20, 50), ctx.n(50, 200, 500), ctx.n(20, 100, 300)
            for i in range(n_nav):
                ctx.op(nav.get, srv.url + f"/pagina/contador?perda={nome}&i={i}", timeout=60)
            nav.get_by_role("button", name="Somar").click()
            ctx.checar(f"perda {nome}: {n_nav} navegações e o clique", nav.get_by_test_id("valor").inner_text() == "1")
            r = ctx.op(nav.execute_async_script,
                       "const [n, cb] = arguments; let ok = 0, k = 0;"
                       "const trab = async () => { while (k < n) { const i = k++;"
                       "  try { const r = await fetch('/seq?i=' + i); if ((await r.json()).i == i) ok++; } catch (e) {} } };"
                       "Promise.all(Array.from({length: 20}, trab)).then(() => cb(ok));", n_fetch, timeout=300)
            ctx.checar(f"perda {nome}: {n_fetch} fetch da página com a resposta certa", r == n_fetch, (r, n_fetch))
            certos = sum(1 for i in range(n_http)
                         if ctx.op(nav.http.get, srv.url + f"/seq?i={i}", timeout=30).json()["i"] == str(i))
            ctx.checar(f"perda {nome}: {n_http} pedidos do HTTP do Vigia certos", certos == n_http, (certos, n_http))
            c = ctx.op(nav.http.download, srv.url + "/download/perda.bin?mb=8", pasta, retry=5, timeout=60,
                       sobrescrever=True)
            with open(c, "rb") as f:
                integro = f.read() == conteudo_esperado(8 * 2**20)
            ctx.checar(f"perda {nome}: download de 8 MB íntegro", integro)
            etapas.append({"perda": nome, "segundos": round(time.monotonic() - t0, 1),
                           "pacotes_descartados": descartados()})
        perder(0)
        nav.get(srv.url + "/normal")
        ctx.checar("sem perda de novo: volta ao normal", nav.title == "normal")
    finally:
        perder(0)
        srv.fechar()
        import shutil
        shutil.rmtree(pasta, ignore_errors=True)
    ctx.metrica("etapas", etapas)
    ctx.checar("os pacotes foram mesmo descartados", all(e["pacotes_descartados"] > 0 for e in etapas),
               [e["pacotes_descartados"] for e in etapas])
