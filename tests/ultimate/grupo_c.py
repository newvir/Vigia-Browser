"""Grupo C: concorrência (T011 a T015). Cada aba roda na sua thread, ao mesmo tempo."""
import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from base import teste
from vigia import expect


def _abas_trabalhando(ctx, n_abas, cliques, pausa_max=0.0, navegar=False):
    ctx.verificar_ram(n_abas * 40 + 300)
    nav = ctx.navegador()
    nav.set_default_timeout(60)
    abas = [nav.new_tab(switch=False) for _ in range(n_abas)]
    erros, certos, lock = [], [0], threading.Lock()

    def trabalhar(i, aba):
        rnd = random.Random(i)
        ctx.op(aba.get, ctx.srv.url + f"/pagina/contador?aba={i}", timeout=60)
        for k in range(cliques):
            ctx.op(aba.get_by_role("button", name="Somar").click)
            if pausa_max:
                time.sleep(rnd.uniform(0, pausa_max))
            if navegar and k % 10 == 9:  # troca o conteúdo da página e volta, sem perder a conta
                aba.execute_script("document.title = 'aba %d passo %d'" % (i, k))
                ctx.op(aba.get_by_label("Nome").fill, f"aba {i} passo {k}")
                ctx.op(aba.get_by_role("button", name="Salvar").click)
                ctx.op(expect(aba.locator("#saida")).to_have_text, f"aba {i} passo {k}")
        v = int(ctx.op(aba.get_by_test_id("valor").inner_text))
        if navegar:
            ctx.op(aba.get, ctx.srv.url + f"/pagina/noticias?aba={i}", timeout=60)
            ok_nav = aba.title == "Notícias"
        else:
            ok_nav = True
        with lock:
            if v == cliques and ok_nav:
                certos[0] += 1
            else:
                erros.append((i, v, aba.title))

    t0 = time.monotonic()
    with ThreadPoolExecutor(max_workers=n_abas) as ex:
        list(ex.map(lambda a: _seguro(trabalhar, *a), enumerate(abas)))
    ctx.metrica("segundos", round(time.monotonic() - t0, 1))
    ctx.checar(f"as {n_abas} abas contaram certo, cada uma a sua", certos[0] == n_abas, erros[:5])
    ctx.checar("nenhuma fila de eventos lotou", nav._conn.fila()["entrada_criticos_descartados"] == 0)
    return nav


def _seguro(fn, *a):
    try:
        fn(*a)
    except Exception:
        pass  # já contado por ctx.op


@teste("T011", "C", "10 abas simultâneas")
def t011(ctx):
    _abas_trabalhando(ctx, 10, ctx.n(10, 50, 200))


@teste("T012", "C", "30 abas simultâneas com durações diferentes")
def t012(ctx):
    _abas_trabalhando(ctx, 30, ctx.n(10, 30, 100), pausa_max=0.05)


@teste("T013", "C", "50 abas mudando de conteúdo e navegando")
def t013(ctx):
    _abas_trabalhando(ctx, 50, ctx.n(10, 20, 60), pausa_max=0.02, navegar=True)


@teste("T014", "C", "Comandos paralelos em abas diferentes")
def t014(ctx):
    nav = ctx.navegador()
    n_abas, n_cmd = ctx.n(10, 20, 30), ctx.n(100, 300, 1000)
    abas = [nav.new_tab(ctx.srv.url + "/normal", switch=False) for _ in range(n_abas)]
    for i, a in enumerate(abas):
        a.execute_script(f"window.__aba = {i}")
    trocados, lock = [], threading.Lock()

    def rodar(i, aba):
        for k in range(n_cmd):
            token = f"{i}-{k}-{random.random()}"
            r = ctx.op(aba.execute_script, "return [window.__aba, arguments[0]]", token)
            if r != [i, token]:
                with lock:
                    trocados.append((i, k, r))
    with ThreadPoolExecutor(max_workers=n_abas) as ex:
        list(ex.map(lambda a: rodar(*a), enumerate(abas)))
    ctx.checar("cada resposta veio da aba e do comando certos", not trocados, trocados[:3])
    ctx.checar("nenhum comando ficou pendente", len(nav._conn._pending) == 0, len(nav._conn._pending))
    ctx.metrica("comandos", n_abas * n_cmd)


@teste("T015", "C", "Contextos isolados")
def t015(ctx):
    nav = ctx.navegador()
    n = 10
    ctxs = [nav.new_context() for _ in range(n)]
    abas = [c.new_page(ctx.srv.url + f"/set-cookie?conta={i}&httponly=1") for i, c in enumerate(ctxs)]
    for i, a in enumerate(abas):
        a.get(ctx.srv.url + "/pagina/contador")
        a.execute_script(f"localStorage.setItem('conta', '{i}'); sessionStorage.setItem('s', '{i}')")
    vazou = []
    for i, (c, a) in enumerate(zip(ctxs, abas)):
        outra = c.new_page(ctx.srv.url + "/pagina/contador")  # segunda aba do mesmo contexto: vê o mesmo login
        ls = outra.execute_script("return localStorage.getItem('conta')")
        ck = [x["value"] for x in c.cookies() if x["name"] == "conta"]
        http = c.http.get(ctx.srv.url + "/echo").json()["headers"].get("cookie")
        if (ls, ck, http) != (str(i), [str(i)], f"conta={i}"):
            vazou.append((i, ls, ck, http))
    ctx.checar("cada contexto só vê o próprio cookie, localStorage e HTTP", not vazou, vazou[:3])
    ctx.checar("o contexto normal não recebeu nada", not nav.get_cookies(), nav.get_cookies()[:2])
    ctx.checar("sessionStorage é por aba", abas[0].execute_script("return sessionStorage.getItem('s')") == "0")
    for c in ctxs:
        c.close()
    ctx.checar("todos os contextos fechados", not nav.cdp_browser("Target.getBrowserContexts")["browserContextIds"])
