"""Grupo D: requisições e eventos em massa (T016 a T020)."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from base import teste


# Dispara `total` fetch com no máximo `conc` ao mesmo tempo, misturando tipos. Cada um tem id único e é contado
# uma vez só quando termina (bem ou mal). Devolve o resumo por tipo e os ids repetidos ou que nunca terminaram.
_TEMPESTADE = r"""async function(total, conc, prazoMs){
  const tipos = ['get200', 'post200', 'redir', 'e404', 'e500', 'abort', 'grande', 'echo'];
  const res = new Map(), por = {}, dup = [], lat = {}, seg = [];
  const t0 = performance.now();
  const um = async (i) => {
    const ini = performance.now();
    const t = (i % 100 === 0) ? 'lento' : tipos[i % tipos.length];
    const ctl = new AbortController();
    let url = '/seq?i=' + i, op = {signal: ctl.signal};
    if (t === 'post200') { op.method = 'POST'; op.body = JSON.stringify({i}); op.headers = {'Content-Type': 'application/json'}; url = '/echo?i=' + i; }
    if (t === 'redir') url = '/redirect?n=1&code=301&to=' + encodeURIComponent('/seq?i=' + i);
    if (t === 'e404') url = '/status/404?i=' + i;
    if (t === 'e500') url = '/status/500?i=' + i;
    if (t === 'grande') url = '/large?mb=0.05&i=' + i;
    if (t === 'lento') url = '/slow?s=0.3&i=' + i;
    if (t === 'echo') url = '/echo?mod=1&i=' + i;
    if (t === 'abort') setTimeout(() => ctl.abort(), 1);
    const tempo = setTimeout(() => ctl.abort(), prazoMs);
    let r;
    try {
      const resp = await fetch(url, op);
      const corpo = await resp.text();
      r = {t, st: resp.status, ok: true, red: resp.redirected,
           mod: t === 'echo' ? JSON.parse(corpo).headers['x-vigia-mod'] || null : undefined, tam: corpo.length};
    } catch (e) { r = {t, err: e.name}; }
    clearTimeout(tempo);
    const fim = performance.now();
    (lat[t] = lat[t] || []).push(fim - ini);              // latência desta requisição
    const s = Math.floor((fim - t0) / 1000); seg[s] = (seg[s] || 0) + 1;   // terminadas em cada segundo
    if (res.has(i)) dup.push(i); else res.set(i, r);
    por[t] = por[t] || {}; const k = r.err ? 'err:' + r.err : String(r.st); por[t][k] = (por[t][k] || 0) + 1;
    if (t === 'echo' && r.mod !== '1') { por.semMod = (por.semMod || 0) + 1; }
  };
  let prox = 0;
  const trab = async () => { while (prox < total) { const i = prox++; await um(i); } };
  await Promise.all(Array.from({length: conc}, trab));
  const pct = (v, p) => v[Math.min(v.length - 1, Math.floor(p / 100 * v.length))];
  const latencias = {};
  for (const [t, v] of Object.entries(lat)) {
    v.sort((a, b) => a - b);
    latencias[t] = {n: v.length, p50: +pct(v, 50).toFixed(1), p95: +pct(v, 95).toFixed(1), p99: +pct(v, 99).toFixed(1),
                    max: +v[v.length - 1].toFixed(1)};
  }
  const porSeg = Array.from(seg, x => x || 0);
  const amostras = [].concat(...Object.values(lat)).map(x => Math.round(x * 10) / 10);
  return {terminaram: res.size, duplicados: dup.length, por, latencias, por_segundo: porSeg, amostras};
}"""


@teste("T016", "D", "Tempestade de requisições")
def t016(ctx):
    rodadas = [(1000, 50), (5000, 100), (10000, 200), (25000, 250), (50000, 500)][:ctx.n(2, 3, 5)]
    nav = ctx.navegador()
    nav.get(ctx.srv.url + "/normal")
    chamadas = [0]
    tempos, trava = {"espera": [], "handler": [], "continuar": []}, threading.Lock()

    def mudar_cabecalho(req):  # interceptação que muda o cabeçalho de /echo?mod=1
        ini = time.monotonic()
        chamadas[0] += 1
        h = dict(req.headers, **{"X-Vigia-Mod": "1"})
        antes = time.monotonic()
        req.continue_(headers=h)
        fim = time.monotonic()
        with trava:
            if req.recebida_em is not None:  # do aviso do Chrome até o handler começar (espera por um trabalhador)
                tempos["espera"].append((ini - req.recebida_em) * 1000)
            tempos["handler"].append((fim - ini) * 1000)
            tempos["continuar"].append((fim - antes) * 1000)  # mandar a resposta ao Chrome (depois do handler)

    def resumir(v):
        v = sorted(v)
        if not v:
            return None
        p = lambda q: round(v[min(len(v) - 1, int(q / 100 * len(v)))], 2)  # noqa: E731
        return {"n": len(v), "p50": p(50), "p95": p(95), "p99": p(99), "max": round(v[-1], 2)}
    nav.route("*/echo?mod=1*", mudar_cabecalho)
    resumo, lat_requisicoes = [], []
    for total, conc in rodadas:
        ctx.verificar_ram(600)
        f0 = dict(nav._conn.fila())
        t0 = time.monotonic()
        r = ctx.op(nav.execute_async_script, f"(async () => arguments[0](await ({_TEMPESTADE})({total}, {conc}, 20000)))()",
                   timeout=600)
        seg = time.monotonic() - t0
        por = r["por"]
        esperado = {"get200": "200", "post200": "200", "redir": "200", "e404": "404", "e500": "500", "grande": "200",
                    "echo": "200", "lento": "200"}
        errados = {t: v for t, v in por.items() if t in esperado and set(v) != {esperado[t]}}
        abort = por.get("abort", {})
        echo_total = sum(por.get("echo", {}).values())
        sem_vaga = nav._conn.fila()["eventos_sem_vaga"] - f0["eventos_sem_vaga"]
        with trava:
            interc = {k: resumir(v) for k, v in tempos.items()}
            for v in tempos.values():
                v.clear()
        ps = r["por_segundo"]
        resumo.append({"total": total, "concorrencia": conc, "segundos": round(seg, 1), "por_s": round(total / seg),
                       "por_tipo": por, "latencia_ms_por_tipo": r["latencias"],
                       "vazao_por_segundo": {"media": round(sum(ps) / max(1, len(ps))), "min": min(ps or [0]),
                                             "max": max(ps or [0]), "serie": ps},
                       "interceptacao_ms": interc})
        lat_requisicoes.extend(r["amostras"])
        ctx.checar(f"{total}: todas terminaram, nenhuma pendurada", r["terminaram"] == total, r["terminaram"])
        ctx.checar(f"{total}: nenhuma resposta duplicada", r["duplicados"] == 0, r["duplicados"])
        ctx.checar(f"{total}: cada tipo teve o status certo", not errados, errados)
        ctx.checar(f"{total}: abortadas terminam como AbortError ou 200 (se a resposta chegou antes)",
                   set(abort) <= {"err:AbortError", "200"}, abort)
        ctx.checar(f"{total}: o cabeçalho trocado pela interceptação chegou em todas",
                   por.get("semMod", 0) == 0, por.get("semMod"))
        ctx.checar(f"{total}: cada /echo passou pelo handler ou pela resposta padrão de fila cheia",
                   chamadas[0] + sem_vaga >= echo_total, (chamadas[0], sem_vaga, echo_total))
        chamadas[0] = 0
    f = nav._conn.fila()
    ctx.checar("fila de entrada dentro do limite", f["entrada_pico"] <= f["entrada_limite"] * 10 + 100, f["entrada_pico"])
    ctx.checar("nenhum evento crítico descartado", f["entrada_criticos_descartados"] == 0)
    ctx.checar("nenhum handler pendurado no fim", nav._conn.fila()["em_uso"] == 0)
    ctx.metrica("rodadas", resumo)
    # os percentis do teste (JSON, CSV e HTML) passam a ser os de cada requisição, não a duração das rodadas
    ctx.lat[:] = lat_requisicoes
    ctx.metrica("latencia_e_por_requisicao", True)


@teste("T017", "D", "Tempestade de console")
def t017(ctx):
    volumes = [1000, 10000, 50000, 100000][:ctx.n(2, 3, 4)]
    nav = ctx.navegador()
    nav.get(ctx.srv.url + "/normal")
    nav.capture_console()
    resumo = []
    for total in volumes:
        nav.console_logs.clear()
        nav.page_errors.clear()
        d0 = nav._conn.fila()["entrada_descartados"]
        longa = "x" * 100_000
        nav.execute_script(r"""
            console.log('Mensagem normal'); console.info('Informação'); console.warn('Aviso'); console.error('Erro');
            console.debug('Debug'); console.table({usuario: 'Teste', pagina: 10, ativo: true});
            console.time('operacao'); console.timeEnd('operacao');
            console.log('LONGA', arguments[1]); console.log('OBJ', {a: 1, b: [1, 2]});
            console.error(new Error('com pilha'));
            for (let i = 0; i < arguments[0]; i++) console.log('EVENTO', i);
            console.log('FIM');""", total, longa)
        especiais = 11  # as mensagens antes e depois do laço (console.time sozinho não gera mensagem)
        fim = time.monotonic() + 120
        ultimo, parado = -1, time.monotonic()
        while time.monotonic() < fim:  # espera parar de chegar
            n = len(nav.console_logs) + nav._conn.fila()["entrada_descartados"] - d0
            if n != ultimo:
                ultimo, parado = n, time.monotonic()
            elif time.monotonic() - parado > 1.5:
                break
            time.sleep(0.1)
        logs = list(nav.console_logs)
        desc = nav._conn.fila()["entrada_descartados"] - d0
        idx = [int(l["text"].split()[1]) for l in logs if l["text"].startswith("EVENTO ")]
        recebidos = len(logs)
        resumo.append({"geradas": total + especiais, "recebidas": recebidos, "descartadas_e_contadas": desc})
        ctx.checar(f"{total}: recebidas + descartadas contadas = geradas (nada some em silêncio)",
                   recebidos + desc == total + especiais, (recebidos, desc, total + especiais))
        ctx.checar(f"{total}: em ordem", idx == sorted(idx), idx[:3])
        ctx.checar(f"{total}: sem duplicadas", len(idx) == len(set(idx)), len(idx) - len(set(idx)))
        if total == volumes[0]:  # sem descarte nesse volume: confere o conteúdo das especiais
            tipos = {l["type"] for l in logs}
            longa_ok = any(l["text"].startswith("LONGA") and len(l["text"]) >= 100_000 for l in logs)
            pilha = any(l["type"] == "error" and "com pilha" in l["text"] and " at " in l["text"] for l in logs)
            ctx.checar("tipos log, info, warning, error, debug, table e timeEnd chegam",
                       {"log", "info", "warning", "error", "debug", "table", "timeEnd"} <= tipos, sorted(tipos))
            ctx.checar("mensagem de 100 mil caracteres chega inteira", longa_ok)
            ctx.checar("erro chega com a pilha", pilha)
    ctx.checar("nenhum evento crítico descartado", nav._conn.fila()["entrada_criticos_descartados"] == 0)
    ctx.checar("a página continua respondendo", nav.execute_script("return 40 + 2") == 42)
    ctx.metrica("rodadas", resumo)


@teste("T018", "D", "Eventos CDP em massa")
def t018(ctx):
    f = {"pequena": 0.1, "media": 0.5, "completa": 1.0}[ctx.escala]
    n_req, n_falha, n_exc = int(10000 * f), int(1000 * f), int(2000 * f)
    n_nav, n_alvo, n_pausa = int(2000 * f), int(1000 * f), int(5000 * f)
    nav = ctx.navegador()
    conn = nav._conn
    cont, lock = {}, threading.Lock()

    def contar(nome):
        def fn(p):
            with lock:
                cont[nome] = cont.get(nome, 0) + 1
        return fn
    for ev in ("Network.requestWillBeSent", "Network.responseReceived", "Network.loadingFinished",
               "Network.loadingFailed", "Runtime.exceptionThrown", "Page.lifecycleEvent", "Target.targetCreated",
               "Target.targetDestroyed", "Page.frameNavigated"):
        conn.on(ev, contar(ev))
    aba = nav.current_tab
    nav.get(ctx.srv.url + "/normal")
    aba._ligar_rede()
    aba._send("Runtime.enable")
    pausas = [0]

    def pausa(req):
        pausas[0] += 1
        req.continue_()
    nav.route("*/seq?p=*", pausa)
    d0 = conn.fila()["entrada_descartados"]
    with lock:
        cont.clear()
    # Network: n_req pedidos bons, n_falha que falham, n_pausa interceptados
    # no máximo 200 pedidos abertos por vez: acima de ~1.400 (ou ~1.200 com interceptação) o próprio Chrome
    # recusa com net::ERR_INSUFFICIENT_RESOURCES, que é limite dele e não do Vigia
    nav.execute_async_script(
        "const [n, nf, np, cb] = arguments; const fila = [];"
        "for (let i = 0; i < n; i++) fila.push(() => fetch('/seq?i=' + i).then(r => r.text()));"
        "for (let i = 0; i < nf; i++) fila.push(() => fetch('http://127.0.0.1:9/x' + i).catch(() => 0));"
        "for (let i = 0; i < np; i++) fila.push(() => fetch('/seq?p=' + i).then(r => r.text()));"
        "let k = 0; const trab = async () => { while (k < fila.length) { const f = fila[k++]; await f(); } };"
        "Promise.all(Array.from({length: 200}, trab)).then(() => cb(1));", n_req, n_falha, n_pausa, timeout=600)
    # Runtime.exceptionThrown
    nav.execute_async_script("const [n, cb] = arguments; for (let i = 0; i < n; i++) setTimeout(() => { throw new Error('e' + i) });"
                             "setTimeout(() => cb(1), 50);", n_exc, timeout=120)
    # Page: navegações (cada uma gera vários lifecycleEvent e um frameNavigated)
    for i in range(n_nav):
        ctx.op(nav.get, ctx.srv.url + f"/normal?n={i}")
    # Target: abas criadas e fechadas pelo Chrome
    conn.send("Target.setDiscoverTargets", {"discover": True})
    for i in range(n_alvo):
        tid = conn.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        conn.send("Target.closeTarget", {"targetId": tid})
    fim = time.monotonic() + 30
    while time.monotonic() < fim and (cont.get("Target.targetDestroyed", 0) < n_alvo
                                      or cont.get("Page.frameNavigated", 0) < n_nav):
        time.sleep(0.2)
    time.sleep(1)
    desc = conn.fila()["entrada_descartados"] - d0
    c = dict(cont)
    ctx.metrica("recebidos", c)
    ctx.metrica("descartaveis_descartados", desc)
    total_req = n_req + n_falha + n_pausa
    ctx.checar("requestWillBeSent (crítico): um por pedido", c.get("Network.requestWillBeSent", 0) >= total_req,
               (c.get("Network.requestWillBeSent"), total_req))
    ctx.checar("loadingFinished (crítico): um por pedido que terminou",
               c.get("Network.loadingFinished", 0) >= n_req + n_pausa, c.get("Network.loadingFinished"))
    ctx.checar("loadingFailed (crítico): um por pedido que falhou", c.get("Network.loadingFailed", 0) >= n_falha,
               c.get("Network.loadingFailed"))
    ctx.checar("responseReceived (descartável): recebidos + descartados cobrem os pedidos",
               c.get("Network.responseReceived", 0) + desc >= n_req + n_pausa, (c.get("Network.responseReceived"), desc))
    ctx.checar("exceptionThrown (descartável): recebidos + descartados cobrem os erros",
               c.get("Runtime.exceptionThrown", 0) + desc >= n_exc, c.get("Runtime.exceptionThrown"))
    ctx.checar("frameNavigated (crítico): um por navegação", c.get("Page.frameNavigated", 0) >= n_nav,
               (c.get("Page.frameNavigated"), n_nav))
    ctx.checar("lifecycleEvent (crítico): vários por navegação", c.get("Page.lifecycleEvent", 0) >= n_nav * 3,
               c.get("Page.lifecycleEvent"))
    ctx.checar("targetCreated e targetDestroyed: um por aba", (c.get("Target.targetCreated", 0) >= n_alvo,
                                                                c.get("Target.targetDestroyed", 0) >= n_alvo) == (True, True),
               (c.get("Target.targetCreated"), c.get("Target.targetDestroyed")))
    ctx.checar("Fetch.requestPaused: o handler ou a resposta padrão tratou cada um",
               pausas[0] + conn.fila()["eventos_sem_vaga"] >= n_pausa, (pausas[0], n_pausa))
    ctx.checar("nenhum evento crítico descartado", conn.fila()["entrada_criticos_descartados"] == 0)


@teste("T019", "D", "Carga mista extrema")
def t019(ctx):
    etapas = [10, 30, 50][:ctx.n(1, 2, 3)]
    f = {"pequena": 0.05, "media": 0.3, "completa": 1.0}[ctx.escala]
    nav = ctx.navegador()
    nav.set_default_timeout(60)
    resumo = []
    for n_abas in etapas:
        ctx.verificar_ram(n_abas * 50 + 400)
        por = lambda total: max(1, int(total * f / n_abas))  # noqa: E731
        abas = [nav.new_tab(switch=False) for _ in range(n_abas)]
        for a in abas:
            a.capture_console()
            a.route("*/seq?r=*", lambda req: req.continue_())
        ruins, lock = [], threading.Lock()

        def trabalhar(i, aba):
            aba.get(ctx.srv.url + "/pagina/spa")
            # até 100 pedidos abertos por aba: com 1.500 de uma vez numa aba o próprio Chrome recusa os excedentes
            # (net::ERR_INSUFFICIENT_RESOURCES, limite dele; veja o T018)
            falhas_fetch = aba.execute_async_script(
                "const [n, nc, ne, ni, cb] = arguments; const fila = []; let falhas = 0, k = 0;"
                "for (let i = 0; i < n; i++) fila.push('/seq?i=' + i);"
                "for (let i = 0; i < ni; i++) fila.push('/seq?r=' + i);"
                "const trab = async () => { while (k < fila.length) { const u = fila[k++];"
                "  try { await (await fetch(u)).text(); } catch (e) { falhas++; } } };"
                "const ps = Array.from({length: 100}, trab);"
                "for (let i = 0; i < nc; i++) console.log('c', i);"
                "for (let i = 0; i < ne; i++) setTimeout(() => { throw new Error('e' + i) });"
                "Promise.all(ps).then(() => cb(falhas));", por(10000), por(50000), por(2000), por(5000), timeout=300)
            if falhas_fetch:
                raise RuntimeError(f"{falhas_fetch} fetch falharam")
            spa = por(1000)
            for k in range(spa):
                ctx.op(aba.get_by_role("link", name="Próxima").click)
            ok_spa = aba.locator("#conteudo").inner_text() == f"página {spa}"
            aba.get(ctx.srv.url + "/pagina/contador")
            cliques = por(1000)
            for k in range(cliques):
                ctx.op(aba.get_by_role("button", name="Somar").click)
            leituras = [ctx.op(aba.get_by_test_id("valor").inner_text) for _ in range(por(5000))]
            if not ok_spa or int(leituras[-1]) != cliques:
                with lock:
                    ruins.append((i, ok_spa, leituras[-1], cliques))
        t0 = time.monotonic()
        with ThreadPoolExecutor(max_workers=n_abas) as ex:
            erros = [e for e in ex.map(lambda a: _pegar(trabalhar, *a), enumerate(abas)) if e]
        seg = time.monotonic() - t0
        fila = nav._conn.fila()
        resumo.append({"abas": n_abas, "segundos": round(seg, 1), "erros": erros[:3],
                       "entrada_pico": fila["entrada_pico"], "descartados": fila["entrada_descartados"]})
        ctx.checar(f"{n_abas} abas: todas terminaram sem exceção", not erros, erros[:3])
        ctx.checar(f"{n_abas} abas: cliques e navegações SPA contaram certo", not ruins, ruins[:3])
        ctx.checar(f"{n_abas} abas: nenhum evento crítico descartado", fila["entrada_criticos_descartados"] == 0)
        for a in abas:
            nav.close_tab(a)
    ctx.metrica("etapas", resumo)


def _pegar(fn, *a):
    try:
        fn(*a)
    except Exception as e:
        return f"{type(e).__name__}: {str(e)[:100]}"


@teste("T020", "D", "Saturação das filas")
def t020(ctx):
    nav = ctx.navegador(fila_eventos=8, fila_entrada=200, prazo_route=5)
    nav.get(ctx.srv.url + "/normal")
    nav.capture_console()
    nav._conn.on("Runtime.consoleAPICalled", lambda p: time.sleep(0.002))  # ouvinte lento: a fila de entrada enche
    lento = threading.Event()

    def handler(req):
        lento.wait(0.1)  # cada handler demora 100 ms: 16 trabalhadores + 8 na fila lotam rápido
        req.continue_()
    nav.route("*/seq?s=*", handler)
    n_req, n_log = ctx.n(500, 2000, 5000), ctx.n(5000, 20000, 50000)
    t0 = time.monotonic()
    r = ctx.op(nav.execute_async_script,
               # 200 pedidos abertos por vez, como no T018: acima de ~1.200 com interceptação o próprio Chrome recusa
               # (net::ERR_INSUFFICIENT_RESOURCES). 200 ainda lotam os 16 trabalhadores e as 8 vagas da fila.
               "const [n, nl, cb] = arguments; const v = []; let k = 0;"
               "const trab = async () => { while (k < n) { const i = k++;"
               "  v.push(await fetch('/seq?s=' + i).then(r => r.status).catch(e => 'erro')); } };"
               "const ps = Array.from({length: 200}, trab);"
               "for (let i = 0; i < nl; i++) console.log('x', i);"
               "Promise.all(ps).then(() => cb(v.filter(x => x === 200).length));", n_req, n_log, timeout=300)
    seg = time.monotonic() - t0
    f = nav._conn.fila()
    ctx.metrica("fila", {k: f[k] for k in ("eventos_sem_vaga", "em_uso_pico", "rodando_pico", "esperando_pico",
                                            "entrada_pico", "entrada_descartaveis_pico", "entrada_criticos_pico",
                                            "entrada_descartados", "entrada_criticos_descartados", "entrada_limite",
                                            "entrada_limite_criticos", "limite", "espera_trabalhador_ms_max")})
    ctx.checar("a fila de handlers lotou de verdade (o teste satura)", f["eventos_sem_vaga"] > 0, f["eventos_sem_vaga"])
    ctx.checar("todas as requisições terminaram com 200 (com ou sem handler)", r == n_req, (r, n_req))
    ctx.checar("handlers ao mesmo tempo nunca passaram do limite", f["em_uso_pico"] <= f["limite"],
               (f["em_uso_pico"], f["limite"]))
    # cada tipo contra o próprio limite: descartáveis (200, configurado) e críticos (teto de segurança, 10 vezes)
    ctx.checar("pico de descartáveis guardados <= limite dos descartáveis (200)",
               f["entrada_descartaveis_pico"] <= f["entrada_limite"], (f["entrada_descartaveis_pico"], f["entrada_limite"]))
    ctx.checar("pico de críticos guardados <= limite dos críticos",
               f["entrada_criticos_pico"] <= f["entrada_limite_criticos"],
               (f["entrada_criticos_pico"], f["entrada_limite_criticos"]))
    ctx.checar("a fila de descartáveis encheu e o descarte foi contado", f["entrada_descartados"] > 0,
               f["entrada_descartados"])
    ctx.checar("nenhum evento crítico perdido", f["entrada_criticos_descartados"] == 0, f["entrada_criticos_descartados"])
    # todo console.log gerado ou chegou ao ouvinte ou foi contado como descartado ou juntado (nada some sem conta)
    fim = time.monotonic() + 30
    while nav._conn.fila()["entrada"] and time.monotonic() < fim:
        time.sleep(0.05)
    f2 = nav._conn.fila()
    recebidos = sum(1 for m in list(nav.console_logs) if m["text"].startswith("x "))
    desc_console = f2["entrada_descartados_por_metodo"].get("Runtime.consoleAPICalled", 0)
    ctx.metrica("console", {"gerados": n_log, "recebidos": recebidos, "descartados": desc_console,
                            "descartados_por_evento": f2["entrada_descartados_por_metodo"]})
    ctx.checar("console: nenhuma mensagem recebida duas vezes", recebidos <= n_log, (recebidos, n_log))
    ctx.checar("console: recebidos + descartados contados = gerados (nada some sem conta)",
               recebidos + desc_console == n_log, (recebidos, desc_console, n_log))
    t1 = time.monotonic()
    fim = time.monotonic() + 20
    while nav._conn.fila()["em_uso"] and time.monotonic() < fim:
        time.sleep(0.05)
    ctx.checar("os handlers esvaziam depois da carga", nav._conn.fila()["em_uso"] == 0)
    t1 = time.monotonic()
    nav.get(ctx.srv.url + "/pagina/contador")
    nav.get_by_role("button", name="Somar").click()
    rec = time.monotonic() - t1
    ctx.checar("navegar e clicar funcionam logo depois (< 2 s)", rec < 2 and nav.get_by_test_id("valor").inner_text() == "1",
               round(rec, 2))
    ctx.metrica("segundos_da_carga", round(seg, 1))
