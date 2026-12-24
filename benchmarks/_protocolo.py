"""Ajudante dos medidores em Python: conversa com o medir.py pela entrada e saída padrão."""
import json, os, statistics, sys, time

BASE = os.environ["BENCH_BASE"]
CHROME = os.environ.get("BENCH_CHROME")        # Chrome completo
SHELL = os.environ.get("BENCH_SHELL")          # chrome-headless-shell
DRIVER = os.environ.get("BENCH_DRIVER")        # chromedriver
MODO = os.environ.get("BENCH_MODO", "padrao")  # padrao = navegador que a biblioteca usa por padrão; shell = todos no headless-shell


def marca(nome):
    print("MARK " + nome, flush=True)
    sys.stdin.readline()


def medir(fn, n):
    ts = []
    for _ in range(n):
        t = time.perf_counter(); fn(); ts.append(time.perf_counter() - t)
    return statistics.median(ts) * 1000


def rodar(abrir, ops, fechar):
    """abrir() -> objeto; ops(obj) -> dict de funções; fechar(obj)."""
    t0 = time.perf_counter()
    obj = abrir()
    r = {"abrir_s": time.perf_counter() - t0}
    marca("parado")
    o = ops(obj)
    marca("pesada_ini")
    t = time.perf_counter(); o["navegar"](BASE + "/pesada"); r["pesada_load_s"] = time.perf_counter() - t
    marca("pesada_fim")
    o["navegar"](BASE + "/func")
    r["executar_js_ms"] = medir(o["js"], 200)
    r["achar_e_ler_ms"] = medir(o["ler"], 200)
    r["clicar_ms"] = medir(o["clicar"], 200)
    r["digitar_ms"] = medir(o["digitar"], 100)
    r["navegar_ms"] = medir(lambda: o["navegar"](BASE + "/frame"), 40)
    print("RESULT " + json.dumps(r), flush=True)
    marca("fim")
    fechar(obj)
