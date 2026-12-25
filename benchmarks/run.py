#!/usr/bin/env python3
"""
Benchmark reproduzível: Vigia contra Selenium, Playwright, Puppeteer, SeleniumBase, chromedp,
DrissionPage e Helium, na mesma máquina e com o mesmo Chrome.

    python benchmarks/run.py --runs 10            # ou: python -m benchmarks --runs 10

Mede cada biblioteca que estiver instalada (as outras são puladas com aviso). Veja benchmarks/README.md.

Como mede: cada biblioteca roda num processo separado (w_*.py, w_puppeteer.js, chromedp/). Este script mede
de fora a RAM de toda a árvore de processos (o Python/Node/Go, o driver e todos os processos do Chrome):
PSS no Linux, USS no Windows e no Mac. O próprio processo mede por dentro o tempo de abrir e de cada comando.
"""
import argparse, csv, importlib.util, json, os, platform, shutil, statistics
import subprocess, sys, threading, time

import psutil

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.dirname(AQUI))  # para usar o vigia da pasta do repositório
import paginas  # noqa: E402

METRICAS = ["abrir_s", "parado_mb", "parado_runtime_mb", "parado_driver_mb", "parado_chrome_mb", "procs",
            "parado_cpu_pct", "pesada_pico_mb", "pesada_load_s",
            "executar_js_ms", "achar_e_ler_ms", "clicar_ms", "digitar_ms", "navegar_ms"]
WIN = os.name == "nt"

# biblioteca -> (módulo Python ou None, distribuição no PyPI/npm, arquivo do medidor)
LIBS = {
    "vigia": ("vigia", "vigia-browser", "w_vigia.py"),          # preset padrão ("seguro")
    "vigia-leve": ("vigia", "vigia-browser", "w_vigia.py"),     # preset "leve"
    "selenium": ("selenium", "selenium", "w_selenium.py"),
    "playwright": ("playwright", "playwright", "w_playwright.py"),
    "puppeteer": (None, "puppeteer-core", "w_puppeteer.js"),
    "seleniumbase": ("seleniumbase", "seleniumbase", "w_seleniumbase.py"),
    "chromedp": (None, "github.com/chromedp/chromedp", "chromedp"),
    "drissionpage": ("DrissionPage", "DrissionPage", "w_drissionpage.py"),
    "helium": ("helium", "helium", "w_helium.py"),
    "cypress": (None, "cypress", "w_cypress.js"),                # só no modo padrão (usa o Electron dele)
}


# ---------------------------------------------------------------- medição de processos
def _mem(p):
    try:
        m = p.memory_full_info()
        return getattr(m, "pss", None) or m.uss
    except psutil.Error:
        try:
            return p.memory_info().rss
        except psutil.Error:
            return 0


def arvore(pid):
    try:
        r = psutil.Process(pid)
        return [r] + r.children(recursive=True)
    except psutil.Error:
        return []


def _tipo(p, raiz):
    if p.pid == raiz:
        return "runtime"
    try:
        nome = os.path.basename(p.cmdline()[0]).lower()
    except (psutil.Error, IndexError):
        nome = ""
    navegador = ("chrome" in nome or "chromium" in nome or "cypress" in nome or "electron" in nome) and "chromedriver" not in nome
    return "chrome" if navegador else "driver"  # o Cypress roda o navegador dele (Electron) no próprio processo


def memoria(raiz):
    out = {"runtime": 0.0, "driver": 0.0, "chrome": 0.0, "procs": 0}
    for p in arvore(raiz):
        t = _tipo(p, raiz)
        out[t] += _mem(p) / 2**20
        out["procs"] += t == "chrome"
    out["total"] = out["runtime"] + out["driver"] + out["chrome"]
    return out


def cpu(raiz, seg):
    def soma():
        s = 0.0
        for p in arvore(raiz):
            try:
                t = p.cpu_times(); s += t.user + t.system
            except psutil.Error:
                pass
        return s
    a = soma(); time.sleep(seg); return (soma() - a) / seg * 100


def _navegadores():
    """PIDs de navegadores rodando na máquina (qualquer dono do processo)."""
    out = set()
    for q in psutil.process_iter(["pid", "name", "cmdline"]):
        try:
            nome = os.path.basename((q.info["cmdline"] or [q.info["name"] or ""])[0]).lower()
        except (IndexError, TypeError):
            continue
        if any(x in nome for x in ("chrome", "chromium", "electron", "cypress")) and "chromedriver" not in nome:
            out.add(q.info["pid"])
    return out


def _matar_sobras(antes):
    """Alguns medidores deixam o navegador aberto fora da árvore de processos (o DrissionPage faz isso quando falha).
    Um navegador sobrando divide as páginas compartilhadas e baixa o PSS de quem é medido depois, então fecha."""
    fim = time.monotonic() + 3  # dá tempo de quem está fechando normalmente terminar
    while _navegadores() - antes and time.monotonic() < fim:
        time.sleep(0.1)
    sobras = []
    for x in _navegadores() - antes:
        try:
            sobras.append(psutil.Process(x))
        except psutil.Error:
            pass
    for q in sobras:
        try:
            q.kill()
        except psutil.Error:
            pass
    return len(sobras)


def uma_rodada(cmd, env):
    antes = _navegadores()
    p = subprocess.Popen(cmd, cwd=AQUI, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True, bufsize=1, encoding="utf-8", errors="replace")
    r, pico, para, err = {}, [0.0], threading.Event(), []
    threading.Thread(target=lambda: err.extend(p.stderr), daemon=True).start()

    def amostrar():
        while not para.is_set():
            pico[0] = max(pico[0], memoria(p.pid)["total"]); para.wait(0.15)
    th = None
    try:
        for linha in p.stdout:
            linha = linha.strip()
            if linha == "MARK parado":
                time.sleep(1.5)
                m = memoria(p.pid)
                r.update(parado_mb=m["total"], parado_runtime_mb=m["runtime"], parado_driver_mb=m["driver"],
                         parado_chrome_mb=m["chrome"], procs=m["procs"], parado_cpu_pct=cpu(p.pid, 2.0))
            elif linha == "MARK pesada_ini":
                para.clear(); pico[0] = 0.0; th = threading.Thread(target=amostrar, daemon=True); th.start()
            elif linha == "MARK pesada_fim":
                para.set(); th.join(); r["pesada_pico_mb"] = pico[0]
            elif linha.startswith("RESULT "):
                r.update(json.loads(linha[7:]))
            elif linha != "MARK fim":
                continue
            p.stdin.write("GO\n"); p.stdin.flush()
        p.wait(60)
    finally:
        para.set()
        for q in arvore(p.pid)[::-1]:
            try:
                q.kill()
            except psutil.Error:
                pass
        n = _matar_sobras(antes)
        if n:
            print(f"    (fechei {n} processos de navegador que o medidor deixou abertos)", flush=True)
    if "navegar_ms" not in r:
        raise RuntimeError("".join(err)[-1000:] or "o medidor terminou sem resultado")
    return r


# ---------------------------------------------------------------- tamanho de instalação
from _tamanho import tamanho_mb as tamanho_python, versao as _versao  # noqa: E402


def tamanho_pasta(c):
    if not c or not os.path.exists(c):
        return None
    if os.path.isfile(c):
        return round(os.path.getsize(c) / 2**20, 1)
    return round(sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(c) for f in fs
                     if not os.path.islink(os.path.join(r, f))) / 2**20, 1)


# ---------------------------------------------------------------- descobrir o que está instalado
def _info_python(py, mod, dist):
    """Pergunta ao Python `py` se o módulo existe, a versão e o tamanho instalado (com dependências)."""
    if py == sys.executable:
        if importlib.util.find_spec(mod) is None:
            return None
        return {"versao": _versao(dist) or "?", "mb": tamanho_python(dist)}
    try:
        out = subprocess.run([py, os.path.join(AQUI, "_tamanho.py"), mod, dist], capture_output=True, text=True,
                             timeout=120).stdout.strip().splitlines()
        return json.loads(out[-1]) if out else None
    except Exception:
        return None


def preparar(args):
    """Monta a lista de bibliotecas que dá para medir nesta máquina."""
    libs, pulados = {}, {}
    pythons = dict(x.split("=", 1) for x in (args.python or []))
    for nome, (mod, dist, arq) in LIBS.items():
        if args.only and nome not in args.only.split(","):
            continue
        if mod:
            py = pythons.get(nome) or pythons.get(nome.split("-")[0]) or sys.executable
            inf = _info_python(py, mod, dist)
            if inf is None:
                pulados[nome] = f"não instalado (pip install {dist})"; continue
            libs[nome] = {"cmd": [py, os.path.join(AQUI, arq)], "versao": inf["versao"], "instalacao_mb": inf["mb"]}
            if nome == "vigia-leve":
                libs[nome]["env"] = {"VIGIA_PRESET": "leve"}
        elif nome == "puppeteer":
            node = shutil.which("node")
            nm = args.node_modules or os.path.join(AQUI, "node_modules")
            mod_dir = os.path.join(nm, "puppeteer-core")
            if not node or not os.path.isdir(mod_dir):
                pulados[nome] = "precisa do Node e de `npm install puppeteer-core` dentro de benchmarks/"; continue
            v = json.load(open(os.path.join(mod_dir, "package.json"), encoding="utf-8"))["version"]
            libs[nome] = {"cmd": [node, os.path.join(AQUI, arq)], "versao": v,
                          "instalacao_mb": tamanho_pasta(nm),
                          "env": {"PUPPETEER_PATH": mod_dir}}
        elif nome == "cypress":
            node = shutil.which("node")
            pasta = os.path.join(AQUI, "cypress")
            mod_dir = os.path.join(pasta, "node_modules", "cypress")
            if not node or not os.path.isdir(mod_dir):
                pulados[nome] = "precisa do Node e de `npm install` dentro de benchmarks/cypress"; continue
            v = json.load(open(os.path.join(mod_dir, "package.json"), encoding="utf-8"))["version"]
            cache = os.environ.get("CYPRESS_CACHE_FOLDER") or (
                os.path.join(os.environ.get("LOCALAPPDATA", ""), "Cypress", "Cache") if WIN else
                os.path.expanduser("~/Library/Caches/Cypress") if sys.platform == "darwin" else
                os.path.expanduser("~/.cache/Cypress"))
            binario = os.path.join(cache, v)
            if not os.path.isdir(binario):
                pulados[nome] = f"o binário do Cypress {v} não está instalado (rode `npx cypress install` em benchmarks/cypress)"; continue
            libs[nome] = {"cmd": [node, os.path.join(AQUI, arq)], "versao": v, "so_padrao": True,
                          "instalacao_mb": tamanho_pasta(os.path.join(pasta, "node_modules")) + tamanho_pasta(binario)}
        elif nome == "chromedp":
            # o executável fica fora do repositório (na pasta de cache do usuário)
            cache = os.path.join(os.path.expanduser("~"), ".cache", "vigia-bench")
            os.makedirs(cache, exist_ok=True)
            exe = os.path.join(cache, "bench_chromedp" + (".exe" if WIN else ""))
            go = shutil.which("go")
            if go and (not os.path.exists(exe) or args.recompilar):
                print("compilando o medidor do chromedp...", flush=True)
                subprocess.run([go, "build", "-o", exe, "."], cwd=os.path.join(AQUI, "chromedp"), check=False)
            if not os.path.exists(exe):
                pulados[nome] = "precisa do Go (go.dev) para compilar benchmarks/chromedp"; continue
            v = "?"
            try:
                for l in open(os.path.join(AQUI, "chromedp", "go.mod"), encoding="utf-8"):
                    if "chromedp/chromedp " in l:
                        v = l.split()[-1].lstrip("v")
            except OSError:
                pass
            libs[nome] = {"cmd": [exe], "versao": v, "instalacao_mb": tamanho_pasta(exe)}
    return libs, pulados


def achar_navegadores(args):
    from vigia.instalar import binario_instalado
    shell = args.shell or binario_instalado()
    chrome = args.chrome or binario_instalado(completo=True)
    driver = args.driver or binario_instalado(completo="driver") or shutil.which("chromedriver")
    falta = [n for n, v in (("chrome-headless-shell", shell), ("Chrome completo", chrome), ("chromedriver", driver)) if not v]
    if falta:
        sys.exit("Falta: " + ", ".join(falta) + ".\nInstale os três da mesma versão:\n"
                 "  vigia-instalar --versao X && vigia-instalar --completo --versao X && vigia-instalar --driver --versao X\n"
                 "ou passe --shell, --chrome e --driver.")
    versoes = {}
    for nome, b in (("shell", shell), ("chrome", chrome), ("driver", driver)):
        try:
            out = subprocess.run([b, "--version"], capture_output=True, text=True, timeout=30).stdout
            versoes[nome] = next((w for w in out.split() if w[:1].isdigit()), "?")
        except Exception:
            versoes[nome] = "?"
    if len({v.split(".")[0] for v in versoes.values()}) > 1:
        print(f"AVISO: versões diferentes {versoes}; os números podem não ser comparáveis.", flush=True)
    return shell, chrome, driver, versoes


def resumo_estat(vals):
    vals = sorted(vals)
    q = statistics.quantiles(vals, n=4) if len(vals) >= 2 else [vals[0]] * 3
    return {"mediana": statistics.median(vals), "p25": q[0], "p75": q[2], "min": vals[0], "max": vals[-1], "n": len(vals)}


def maquina(versoes):
    info = {"sistema": platform.platform(), "cpu": platform.processor() or platform.machine(),
            "nucleos": psutil.cpu_count(), "ram_gb": round(psutil.virtual_memory().total / 2**30, 1),
            "python": platform.python_version(), "chrome": versoes,
            "medida_ram": "PSS" if sys.platform.startswith("linux") else "USS"}
    if sys.platform.startswith("linux"):
        try:
            info["cpu"] = next(l.split(":", 1)[1].strip() for l in open("/proc/cpuinfo") if l.startswith("model name"))
        except (OSError, StopIteration):
            pass
    return info


def main():
    ap = argparse.ArgumentParser(description="Benchmark do Vigia contra outras bibliotecas.")
    ap.add_argument("--runs", type=int, default=10, help="rodadas medidas por biblioteca (padrão 10)")
    ap.add_argument("--aquecer", type=int, default=1, help="rodadas descartadas antes (disco frio)")
    ap.add_argument("--modo", default="padrao", choices=["padrao", "shell", "ambos"],
                    help="padrao: cada biblioteca com o navegador que ela usa por padrão; shell: todas no headless-shell")
    ap.add_argument("--only", help="só estas, separadas por vírgula (ex.: vigia,selenium,playwright)")
    ap.add_argument("--shell"); ap.add_argument("--chrome"); ap.add_argument("--driver")
    ap.add_argument("--recompilar", action="store_true", help="recompila o medidor do chromedp")
    ap.add_argument("--node-modules", help="pasta node_modules com o puppeteer-core (padrão: benchmarks/node_modules)")
    ap.add_argument("--python", action="append", metavar="LIB=CAMINHO",
                    help="usa outro Python para uma biblioteca (ex.: playwright=venvs/pw/bin/python); pode repetir")
    ap.add_argument("--saida", default=os.path.join(AQUI, "resultados"))
    a = ap.parse_args()
    ja = _navegadores()
    if ja:
        print(f"AVISO: {len(ja)} processos de navegador já estão rodando. Eles dividem a memória compartilhada com os "
              "medidos e deixam o PSS menor do que é. Feche-os antes de medir.", flush=True)

    shell, chrome, driver, versoes = achar_navegadores(a)
    info = maquina(versoes)
    print("Máquina:", json.dumps(info, ensure_ascii=False), flush=True)
    libs, pulados = preparar(a)
    for n, motivo in pulados.items():
        print(f"pulando {n}: {motivo}", flush=True)
    srv, base = paginas.iniciar()
    modos = ["padrao", "shell"] if a.modo == "ambos" else [a.modo]
    os.makedirs(a.saida, exist_ok=True)
    for modo in modos:
        env0 = dict(os.environ, BENCH_BASE=base, BENCH_MODO=modo, BENCH_CHROME=chrome, BENCH_SHELL=shell,
                    BENCH_DRIVER=driver, NO_PROXY="127.0.0.1,localhost", PYTHONWARNINGS="ignore")
        brutos, linhas = {}, []
        for nome, lib in libs.items():
            if modo == "shell" and lib.get("so_padrao"):
                print(f"[{modo}] pulando {nome}: não roda no chrome-headless-shell", flush=True); continue
            env = dict(env0, **lib.get("env", {}))
            for _ in range(a.aquecer):
                try:
                    uma_rodada(lib["cmd"], env)
                except Exception:
                    pass
            runs = []
            for i in range(a.runs):
                try:
                    r = uma_rodada(lib["cmd"], env); runs.append(r)
                    print(f"[{modo}] {nome} {i+1}/{a.runs}: parado {r['parado_mb']:.0f} MB, clique {r['clicar_ms']:.1f} ms", flush=True)
                except Exception as e:
                    print(f"[{modo}] {nome} ERRO: {str(e)[-500:]}", flush=True); break
            brutos[nome] = runs
            l = {"biblioteca": nome, "versao": lib["versao"], "modo": modo, "rodadas": len(runs),
                 "instalacao_mb": lib["instalacao_mb"]}
            if runs:
                for k in METRICAS:
                    e = resumo_estat([r[k] for r in runs])
                    l[k] = round(e["mediana"], 2)
                    l[k + "_p25"], l[k + "_p75"] = round(e["p25"], 2), round(e["p75"], 2)
                    l[k + "_min"], l[k + "_max"] = round(e["min"], 2), round(e["max"], 2)
            linhas.append(l)
        nomearq = os.path.join(a.saida, f"concorrentes_{modo}")
        json.dump({"maquina": info, "modo": modo, "rodadas": a.runs, "pulados": pulados, "resumo": linhas,
                   "bruto": brutos}, open(nomearq + ".json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
        chaves = list(dict.fromkeys(k for l in linhas for k in l))
        with open(nomearq + ".csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=chaves); w.writeheader()
            for l in linhas:
                w.writerow(l)
        print(f"\nModo {modo}: mediana de {a.runs} rodadas (entre colchetes: do 1º ao 3º quartil)")
        print(f"{'biblioteca':13}{'parado MB':>16}{'pico MB':>16}{'abrir s':>16}{'clique ms':>18}{'achar ms':>16}{'instal MB':>10}")
        fmt = lambda l, k, d=0: f"{l[k]:.{d}f} [{l[k+'_p25']:.{d}f}-{l[k+'_p75']:.{d}f}]" if k in l else "-"
        for l in linhas:
            print(f"{l['biblioteca']:13}{fmt(l,'parado_mb'):>16}{fmt(l,'pesada_pico_mb'):>16}{fmt(l,'abrir_s',2):>16}"
                  f"{fmt(l,'clicar_ms',1):>18}{fmt(l,'achar_e_ler_ms',1):>16}{l['instalacao_mb'] or 0:>10.1f}")
        print("Salvo em", nomearq + ".json e .csv", flush=True)
    srv.shutdown()


if __name__ == "__main__":
    main()
