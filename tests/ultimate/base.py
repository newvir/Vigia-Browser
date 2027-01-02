"""Base da suíte: registro dos testes, contexto de execução, medição e regras de aprovação.

Cada teste é uma função `fn(ctx)` registrada com @teste("T001", "A", "título"). Dentro dela:
    ctx.n(pequena, media, completa)  -> volume conforme a escala escolhida
    ctx.navegador(**kw)              -> Navegador que a suíte fecha e confere no fim
    ctx.op(fn)                       -> roda uma operação e mede a latência (sucesso ou falha)
    ctx.checar(nome, ok, detalhe)    -> critério de aprovação; qualquer um falso reprova o teste
    ctx.falha_esperada(motivo)       -> conta uma falha provocada pelo próprio teste (não reprova)
    ctx.inconclusivo(motivo)         -> não deu para rodar aqui (nunca conta como aprovado)
    ctx.metrica(nome, valor)         -> número extra para o relatório
"""
import gc
import os
import platform
import statistics
import sys
import threading
import time
import traceback

import psutil

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, "..", ".."))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)

import vigia  # noqa: E402

TESTES = {}
GRUPOS = {"A": "Interação e localizadores", "B": "Navegação e recursos", "C": "Concorrência",
          "D": "Requisições e eventos", "E": "Falhas e recuperação", "F": "Segurança e funcionalidades"}


def teste(codigo, grupo, titulo):
    def reg(fn):
        TESTES[codigo] = {"codigo": codigo, "grupo": grupo, "titulo": titulo, "fn": fn}
        return fn
    return reg


class Inconclusivo(Exception):
    pass


class LimiteDeRam(Exception):
    pass


# Marca no ambiente: todo Chrome aberto por esta rodada herda a variável, e só eles contam como da suíte. Sem isso, um
# Chrome de outro programa aberto durante o teste contaria como órfão (e seria encerrado no fim do teste).
MARCA = "VIGIA_SUITE_RODADA"
os.environ.setdefault(MARCA, f"{os.getpid()}-{time.time_ns()}")


def _da_suite(p):
    try:
        return p.environ().get(MARCA) == os.environ[MARCA]
    except (psutil.Error, OSError):
        return False


def navegadores_rodando():
    out = set()
    for p in psutil.process_iter(["pid", "name", "cmdline", "status"]):
        if p.info["status"] == psutil.STATUS_ZOMBIE:
            continue  # já saiu; só falta o sistema recolher (no contêiner, o PID 1 recolhe devagar)
        try:
            nome = os.path.basename((p.info["cmdline"] or [p.info["name"] or ""])[0]).lower()
        except (IndexError, TypeError):
            continue
        if ("chrome" in nome or "chromium" in nome) and "chromedriver" not in nome and _da_suite(p):
            out.add(p.info["pid"])
    return out


def _pss(procs):
    t = 0
    for p in procs:
        try:
            m = p.memory_full_info()
            t += getattr(m, "pss", None) or m.uss
        except psutil.AccessDenied:  # usuário comum: o kernel não deixa ler o PSS dos processos no sandbox do Chrome
            try:
                t += p.memory_info().rss
            except psutil.Error:
                pass
        except psutil.Error:
            pass
    return t / 2**20


def threads_do_vigia():
    """Threads que contam como do processo testado (fora as do servidor de teste e dos simuladores)."""
    return sum(1 for t in threading.enumerate()
               if "process_request_thread" not in t.name and "_repassar" not in t.name
               and "_atender" not in t.name and not t.name.startswith(("servidor-suite", "rede-ruim", "cdp-falso")))


def percentis(v):
    if not v:
        return {}
    s = sorted(v)

    def p(q):
        return s[min(len(s) - 1, int(round(q / 100 * (len(s) - 1))))]
    return {"n": len(s), "media_ms": round(statistics.fmean(s), 2), "p50_ms": round(p(50), 2),
            "p95_ms": round(p(95), 2), "p99_ms": round(p(99), 2), "max_ms": round(s[-1], 2)}


class Ctx:
    def __init__(self, info, cfg, servidor):
        self.info, self.cfg, self.srv = info, cfg, servidor
        self.chrome = cfg.chrome
        self.escala = cfg.escala
        self.lat, self.checagens, self.metricas = [], [], {}
        self.sucessos, self.falhas, self.esperadas = 0, 0, 0
        self.motivos = {}
        self.excecoes = []
        self.navs = []
        self.amostras = []
        self._parar = threading.Event()
        self._eu = psutil.Process()
        self.pico_python = self.pico_chrome = 0.0
        self.pico_threads = threading.active_count()
        self.estouro = None

    # -- volume --------------------------------------------------------------------------------------------
    def n(self, pequena, media, completa):
        return {"pequena": pequena, "media": media, "completa": completa}[self.escala]

    # -- navegador -----------------------------------------------------------------------------------------
    def navegador(self, **kw):
        kw.setdefault("binario", self.chrome)
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            nav = vigia.Navegador(**kw)
        self.navs.append(nav)
        return nav

    # -- medir ---------------------------------------------------------------------------------------------
    def op(self, fn, *a, esperada=False, **kw):
        t0 = time.perf_counter()
        try:
            r = fn(*a, **kw)
        except Exception as e:
            dt = (time.perf_counter() - t0) * 1000
            self.lat.append(dt)
            motivo = f"{type(e).__name__}: {str(e).splitlines()[0][:120] if str(e) else ''}"
            if esperada:
                self.esperadas += 1
            else:
                self.falhas += 1
            self.motivos[motivo] = self.motivos.get(motivo, 0) + 1
            raise
        self.lat.append((time.perf_counter() - t0) * 1000)
        self.sucessos += 1
        return r

    def checar(self, nome, ok, detalhe=None):
        self.checagens.append({"criterio": nome, "ok": bool(ok), "detalhe": detalhe})
        return bool(ok)

    def falha_esperada(self, motivo):
        self.esperadas += 1
        self.motivos["(esperada) " + motivo] = self.motivos.get("(esperada) " + motivo, 0) + 1

    def inconclusivo(self, motivo):
        raise Inconclusivo(motivo)

    def metrica(self, nome, valor):
        self.metricas[nome] = valor

    def verificar_ram(self, precisa_mb):
        livre = psutil.virtual_memory().available / 2**20
        if livre < precisa_mb + self.cfg.reserva_mb:
            raise Inconclusivo(f"RAM livre {livre:.0f} MB; o teste pede {precisa_mb} MB mais a reserva de "
                               f"{self.cfg.reserva_mb} MB (ajuste com --reserva-mb)")

    # -- amostrador ----------------------------------------------------------------------------------------
    def _amostrar(self):
        t0 = time.monotonic()
        while not self._parar.wait(0.5):
            filhos = self._eu.children(recursive=True)
            py = self._eu.memory_info().rss / 2**20
            ch = _pss(filhos)
            self.pico_python = max(self.pico_python, py)
            self.pico_chrome = max(self.pico_chrome, ch)
            self.pico_threads = max(self.pico_threads, threading.active_count())
            self.amostras.append({"s": round(time.monotonic() - t0, 1), "python_mb": round(py, 1),
                                  "chrome_mb": round(ch, 1), "threads": threading.active_count()})
            if len(self.amostras) > 4000:
                self.amostras = self.amostras[::2]
            if self.cfg.limite_chrome_mb and ch > self.cfg.limite_chrome_mb and not self.estouro:
                self.estouro = f"o Chrome passou de {self.cfg.limite_chrome_mb} MB ({ch:.0f} MB)"
                for nav in list(self.navs):  # para a carga: fechar o navegador derruba o teste com erro claro
                    try:
                        nav.quit()
                    except Exception:
                        pass

    def iniciar(self):
        gc.collect()
        self._antes = navegadores_rodando()
        self._threads_antes = threads_do_vigia()
        self._t0 = time.monotonic()
        self._cpu0 = self._eu.cpu_times()
        threading.Thread(target=self._amostrar, daemon=True, name="suite-amostra").start()

    def terminar(self):
        """Fecha o que o teste deixou aberto e confere órfãos (processos, threads, futures, ouvintes)."""
        dados = {}
        for nav in self.navs:
            try:
                c = nav._conn
                dados.setdefault("futures_pendentes_antes_de_fechar", 0)
                dados["futures_pendentes_antes_de_fechar"] += len(c._pending)
                dados.setdefault("ouvintes", 0)
                dados["ouvintes"] += len(c._listeners)
                f = c.fila()
                for k in ("entrada_pico", "entrada_descartados", "entrada_criticos_descartados", "em_uso_pico",
                          "eventos_sem_vaga"):
                    if k in f:
                        dados[k] = max(dados.get(k, 0), f[k])
            except Exception:
                pass
            try:
                nav.quit()
            except Exception:
                pass
        self._parar.set()
        time.sleep(0.6)
        fim = time.monotonic() + 5
        while navegadores_rodando() - self._antes and time.monotonic() < fim:
            time.sleep(0.2)
        orfaos = navegadores_rodando() - self._antes
        for pid in orfaos:
            try:
                psutil.Process(pid).kill()
            except psutil.Error:
                pass
        dados["processos_chrome_orfaos"] = len(orfaos)
        fim = time.monotonic() + 5
        while threads_do_vigia() > self._threads_antes and time.monotonic() < fim:
            time.sleep(0.1)
        dados["threads_a_mais_no_fim"] = max(0, threads_do_vigia() - self._threads_antes)
        cpu = self._eu.cpu_times()
        dur = time.monotonic() - self._t0
        dados["cpu_python_pct"] = round(((cpu.user - self._cpu0.user) + (cpu.system - self._cpu0.system))
                                        / max(dur, 0.001) * 100, 1)
        dados["duracao_s"] = round(dur, 1)
        return dados


def ambiente(chrome):
    import subprocess
    try:
        ver = subprocess.run([chrome, "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
    except Exception:
        ver = None
    cpu = platform.processor() or platform.machine()
    try:
        with open("/proc/cpuinfo") as f:
            for linha in f:
                if linha.startswith("model name"):
                    cpu = linha.split(":", 1)[1].strip()
                    break
    except OSError:
        pass
    return {"vigia": vigia.__version__, "python": platform.python_version(), "chromium": ver,
            "sistema": platform.platform(), "processador": cpu, "nucleos": psutil.cpu_count(),
            "ram_gb": round(psutil.virtual_memory().total / 2**30, 1)}


def rodar_um(info, cfg, servidor):
    ctx = Ctx(info, cfg, servidor)
    servidor.zerar()
    ctx.iniciar()
    status, erro = None, None
    try:
        info["fn"](ctx)
    except Inconclusivo as e:
        status, erro = "inconclusivo", str(e)
    except Exception as e:  # erro que o teste não esperava: reprova
        status, erro = "reprovado", f"{type(e).__name__}: {e}"
        ctx.excecoes.append(traceback.format_exc())
    fim = ctx.terminar()
    if ctx.estouro:
        status, erro = "inconclusivo", f"parado pelo limite de RAM: {ctx.estouro}"
    checks = ctx.checagens
    # regras gerais, valem para todos os testes
    gerais = [("sem processos do Chrome órfãos", fim["processos_chrome_orfaos"] == 0, fim["processos_chrome_orfaos"]),
              ("sem threads sobrando", fim["threads_a_mais_no_fim"] <= 1, fim["threads_a_mais_no_fim"]),
              ("sem falhas inesperadas", ctx.falhas == 0, ctx.falhas)]
    for nome, ok, det in gerais:
        if not any(c["criterio"] == nome for c in checks):
            checks.append({"criterio": nome, "ok": bool(ok), "detalhe": det})
    if status is None:
        if not ctx.checagens:
            status, erro = "inconclusivo", "o teste não registrou nenhum critério"
        else:
            status = "aprovado" if all(c["ok"] for c in checks) else "reprovado"
    total = ctx.sucessos + ctx.falhas + ctx.esperadas
    return {"codigo": info["codigo"], "grupo": info["grupo"], "titulo": info["titulo"], "status": status,
            "motivo": erro, "escala": cfg.escala, "operacoes": total, "sucessos": ctx.sucessos,
            "falhas_inesperadas": ctx.falhas, "falhas_esperadas": ctx.esperadas,
            "taxa_sucesso": round(ctx.sucessos / total, 4) if total else None,
            "taxa_falha_inesperada": round(ctx.falhas / total, 4) if total else None,
            "latencia": percentis(ctx.lat), "pico_python_mb": round(ctx.pico_python, 1),
            "pico_chrome_mb": round(ctx.pico_chrome, 1), "pico_threads": ctx.pico_threads,
            "criterios": checks, "metricas": ctx.metricas, "motivos_de_falha": ctx.motivos, "fim": fim,
            "amostras": ctx.amostras, "excecoes": ctx.excecoes}
