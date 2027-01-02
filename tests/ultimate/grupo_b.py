"""Grupo B: navegação e recursos (T006 a T010)."""
import gc
import glob
import os
import tempfile
import threading
import time
import warnings

import psutil

from base import navegadores_rodando, teste
import vigia


def _arquivos_abertos():
    try:
        return psutil.Process().num_fds() if os.name == "posix" else psutil.Process().num_handles()
    except psutil.Error:
        return 0


def _perfis_temp():
    return set(glob.glob(os.path.join(tempfile.gettempdir(), "vigia-*")))


@teste("T006", "B", "Ciclos de navegador")
def t006(ctx):
    n = ctx.n(30, 200, 500)
    for _ in range(2):  # aquecimento: o primeiro navegador carrega bibliotecas do sistema, que ficam abertas
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            vigia.Navegador(binario=ctx.chrome).quit()
    gc.collect()
    perfis0, fds0, threads0 = _perfis_temp(), _arquivos_abertos(), threading.active_count()
    procs0 = navegadores_rodando()
    for i in range(n):
        def ciclo():
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                nav = vigia.Navegador(binario=ctx.chrome)
            try:
                nav.get(ctx.srv.url + "/pagina/contador")
                nav.get_by_role("button", name="Somar").click()
                assert nav.get_by_test_id("valor").inner_text() == "1"
            finally:
                nav.quit()
        ctx.op(ciclo)
    time.sleep(1)
    sobras = navegadores_rodando() - procs0
    ctx.checar("nenhum Chrome sobrando depois dos ciclos", not sobras, len(sobras))
    perfis = _perfis_temp() - perfis0
    ctx.checar("perfis temporários apagados", not perfis, len(perfis))
    gc.collect()  # no Windows, cada Popen segura um handle até o coletor passar
    fds = _arquivos_abertos() - fds0
    ctx.checar("arquivos e sockets abertos não crescem (até 10 a mais)", fds <= 10, fds)
    ctx.checar("threads voltam ao normal", threading.active_count() - threads0 <= 1, threading.active_count() - threads0)
    ctx.metrica("ciclos", n)
    ctx.metrica("descritores_a_mais", fds)


@teste("T007", "B", "Ciclos de abas e contextos")
def t007(ctx):
    nav = ctx.navegador()
    n = ctx.n(50, 200, 500)
    ouvintes0 = len(nav._conn._listeners)
    for i in range(n):
        if i % 2:
            def ciclo():
                aba = nav.new_tab(ctx.srv.url + "/normal", switch=False)
                assert aba.title == "normal"
                nav.close_tab(aba)
        else:
            def ciclo():
                c = nav.new_context()
                p = c.new_page(ctx.srv.url + "/normal")
                assert p.title == "normal"
                c.close()
        ctx.op(ciclo)
    ctxs = nav.cdp_browser("Target.getBrowserContexts")["browserContextIds"]
    # Target.closeTarget responde antes de o Chrome tirar a aba da lista: espera até 3 s ela sumir.
    fim, espera = time.monotonic() + 3, time.monotonic()
    while True:
        alvos = [t for t in nav.cdp_browser("Target.getTargets")["targetInfos"] if t["type"] == "page"]
        if len(alvos) == 1 or time.monotonic() > fim:
            break
        time.sleep(0.05)
    ctx.metrica("ultima_aba_sumiu_em_s", round(time.monotonic() - espera, 2))
    ctx.checar("nenhum contexto sobrando no Chrome", not ctxs, len(ctxs))
    ctx.checar("só a aba inicial no Chrome e no Vigia", (len(alvos), len(nav.tabs)) == (1, 1), (len(alvos), len(nav.tabs)))
    ctx.checar("ouvintes não acumulam", len(nav._conn._listeners) <= ouvintes0 + 2,
               (ouvintes0, len(nav._conn._listeners)))


@teste("T008", "B", "Navegações consecutivas")
def t008(ctx):
    nav = ctx.navegador()
    n = ctx.n(1000, 5000, 10000)
    paginas = ["/normal", "/pagina/contador", "/pagina/noticias", "/pagina/formulario", "/status/404"]
    nav.get(ctx.srv.url + "/normal")
    proc = psutil.Process()
    py = []
    ouvintes0 = len(nav._conn._listeners)
    for i in range(n):
        ctx.op(nav.get, ctx.srv.url + paginas[i % len(paginas)] + f"?i={i}", timeout=30)
        if i % max(1, n // 20) == 0:
            py.append(proc.memory_info().rss / 2**20)
    titulo = nav.title
    ctx.checar("terminou numa página válida", titulo in ("normal", "Contador", "Notícias", "Formulário", "404"), titulo)
    if len(py) >= 6:
        # inclinação (mínimos quadrados) depois de aquecer: os primeiros 30% enchem caches e o alocador
        ys = py[int(len(py) * 0.3):]
        xs = [i * max(1, n // 20) for i in range(len(py) - len(ys), len(py))]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        cresc = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / max(1e-9, sum((x - mx) ** 2 for x in xs)) * 1000
        ctx.metrica("python_mb_por_1000_navegacoes", round(cresc, 3))
        ctx.checar("Python não cresce (< 0,5 MB por 1.000 navegações)", cresc < 0.5, round(cresc, 3))
    ctx.checar("ouvintes não acumulam", len(nav._conn._listeners) <= ouvintes0 + 1,
               (ouvintes0, len(nav._conn._listeners)))
    ctx.checar("nenhum comando pendente", len(nav._conn._pending) == 0, len(nav._conn._pending))


@teste("T009", "B", "Ciclos de contextos anônimos")
def t009(ctx):
    nav = ctx.navegador()
    n = ctx.n(300, 2000, 10000)
    ouvintes0 = len(nav._conn._listeners)
    nav.get(ctx.srv.url + "/normal")
    for i in range(n):
        def ciclo():
            c = nav.new_context()
            p = c.new_page(ctx.srv.url + f"/set-cookie?ctx={i}")
            assert c.cookies()[0]["value"] == str(i)
            c.close()
        ctx.op(ciclo)
    ctxs = nav.cdp_browser("Target.getBrowserContexts")["browserContextIds"]
    ctx.checar("nenhum contexto órfão no Chrome", not ctxs, len(ctxs))
    ctx.checar("nenhum contexto órfão no Vigia", not nav.contexts, len(nav.contexts))
    ctx.checar("só a aba inicial", len(nav.tabs) == 1, len(nav.tabs))
    obs = nav._observador
    ctx.checar("nenhuma aba guardada no observador", obs is None or not obs.vistos, obs and len(obs.vistos))
    ctx.checar("ouvintes não acumulam", len(nav._conn._listeners) <= ouvintes0 + 3,
               (ouvintes0, len(nav._conn._listeners)))
    ctx.checar("o cookie de um contexto não vazou para o normal", not nav.get_cookies(), nav.get_cookies()[:2])


@teste("T010", "B", "Popups e fechamento imediato")
def t010(ctx):
    nav = ctx.navegador()
    nav.get(ctx.srv.url + "/pagina/popup")
    ouvintes0 = len(nav._conn._listeners)
    n = ctx.n(20, 100, 300)
    abertos = 0
    for i in range(n):
        modo = i % 4
        if modo == 0:  # abre e fecha no mesmo instante, pelo JavaScript
            ctx.op(nav.execute_script, "const w = window.open('about:blank', '_blank'); w.close()")
            continue
        with nav.expect_page(timeout=10) as info:
            ctx.op(nav.execute_script, "window.open('/normal', '_blank')")
        p = info.value
        abertos += 1
        if modo == 1:      # a própria página fecha
            p.execute_script("window.close()")
        elif modo == 2:    # o Chrome fecha (de fora do Vigia)
            nav.cdp_browser("Target.closeTarget", {"targetId": p.target_id})
        else:              # o Vigia fecha
            nav.close_tab(p)
    fim = time.monotonic() + 5
    while (len(nav.tabs) > 1 or (nav._observador and nav._observador.vistos)) and time.monotonic() < fim:
        time.sleep(0.05)
    time.sleep(0.5)
    alvos = [t for t in nav.cdp_browser("Target.getTargets")["targetInfos"] if t["type"] == "page"]
    ctx.checar("nenhuma aba fechada continua na lista", len(nav.tabs) == 1, len(nav.tabs))
    ctx.checar("o Chrome também só tem uma aba", len(alvos) == 1, len(alvos))
    ctx.checar("observador sem IDs guardados", not nav._observador.vistos, len(nav._observador.vistos))
    ctx.checar("ouvintes voltam ao normal", len(nav._conn._listeners) <= ouvintes0 + 2,
               (ouvintes0, len(nav._conn._listeners)))
    ctx.checar("a aba atual continua usável", nav.execute_script("return 1 + 1") == 2)
    ctx.metrica("popups_abertos", abertos)
