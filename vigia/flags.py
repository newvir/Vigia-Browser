"""Conjuntos de flags medidos nas etapas 1 a 3 (veja o README da pasta selenium-otimizado)."""
import sys

_DISABLE_FEATURES = [
    "Translate", "OptimizationHints", "MediaRouter", "InterestFeedContentSuggestions",
    "CalculateNativeWinOcclusion", "AutofillServerCommunication",
    "CertificateTransparencyComponentUpdater",
]

ECO = [
    "--disable-gpu", "--disable-extensions", "--disable-dev-shm-usage",
    "--disable-background-networking", "--disable-component-update",
    "--disable-default-apps", "--disable-sync", "--no-first-run",
    "--mute-audio", "--disable-breakpad", "--disable-crash-reporter",
    "--metrics-recording-only", "--password-store=basic", "--use-mock-keychain",
    "--renderer-process-limit=1",
]


def montar(preset="leve", js_heap_mb=256, extra=(), headless_new=False, bloquear_imagens=False, js_compacto=True,
           sistema=None):
    """Devolve a lista de flags. --enable-features, --disable-features e --js-flags
    só valem uma vez cada (a última apaga as anteriores), por isso são juntadas aqui."""
    flags = list(ECO)
    disable = list(_DISABLE_FEATURES)
    enable = []
    js = [f"--max-old-space-size={js_heap_mb}"]
    if preset == "leve":
        # combo H + V8 optimize-for-size (etapas 2 e 3): 2 processos, ~144 MB parado
        sistema = sistema or sys.platform
        if sistema.startswith("linux"):
            # zygote só existe no Linux; sem ele o Chrome exige --no-sandbox
            flags += ["--no-zygote", "--no-sandbox"]
        flags += ["--in-process-gpu",
                  "--disable-site-isolation-trials", "--disk-cache-size=1",
                  "--disable-back-forward-cache", "--aggressive-cache-discard"]
        disable += ["IsolateOrigins", "site-per-process"]
        enable += ["NetworkServiceInProcess2"]
        if js_compacto:  # ~40 MB a menos no pico; JS puro fica um pouco mais lento
            js += ["--optimize-for-size"]
    elif preset != "seguro":
        raise ValueError("preset deve ser 'leve' ou 'seguro'")
    if headless_new:
        flags.append("--headless=new")
    if bloquear_imagens:
        flags.append("--blink-settings=imagesEnabled=false")
    extra = list(extra)
    for f in list(extra):  # junta features/js-flags que o usuário passar
        if f.startswith("--disable-features="):
            disable += f.split("=", 1)[1].split(","); extra.remove(f)
        elif f.startswith("--enable-features="):
            enable += f.split("=", 1)[1].split(","); extra.remove(f)
        elif f.startswith("--js-flags="):
            js += f.split("=", 1)[1].split(); extra.remove(f)
    flags += extra
    flags.append("--disable-features=" + ",".join(dict.fromkeys(disable)))
    if enable:
        flags.append("--enable-features=" + ",".join(dict.fromkeys(enable)))
    flags.append("--js-flags=" + " ".join(js))
    return flags
