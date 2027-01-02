"""Conjuntos de flags do Chrome usados pelo Vigia.

Presets:
- "seguro" (padrão desde a 0.4.1): mantém o sandbox e o isolamento de sites do Chrome,
  com um processo de renderização por aba. Só corta serviços de fundo que não mudam a segurança.
- "leve": gasta menos RAM e abre mais rápido, mas desliga o isolamento de sites, junta rede e GPU no
  processo principal, e no Linux tira o sandbox (--no-zygote exige --no-sandbox). Use só em sites confiáveis.
"""
import os
import sys
import warnings

_DISABLE_FEATURES = [
    "Translate", "OptimizationHints", "MediaRouter", "InterestFeedContentSuggestions",
    "CalculateNativeWinOcclusion", "AutofillServerCommunication",
    "CertificateTransparencyComponentUpdater",
]

# Serviços de fundo e telemetria: nada aqui enfraquece a segurança das páginas abertas.
# --password-store=basic (Linux) e --use-mock-keychain (Mac) são outra coisa: o Chrome não usa o cofre de senhas do
# sistema, e os cookies e senhas de um perfil guardado ficam no disco com uma chave fixa, conhecida. É de propósito: com
# o cofre, um perfil gravado no desktop perde o login ao abrir no cron, por SSH ou no Docker (os cookies são apagados).
# Quem quer o cofre no Linux passa extra_flags=["--password-store=gnome-libsecret"]: vale a última flag.
ECO = [
    "--disable-gpu", "--disable-extensions", "--disable-dev-shm-usage",
    "--disable-background-networking", "--disable-component-update",
    "--disable-default-apps", "--disable-sync", "--no-first-run",
    "--mute-audio", "--disable-breakpad", "--disable-crash-reporter",
    "--metrics-recording-only", "--password-store=basic", "--use-mock-keychain",
]


def _root_linux(sistema):
    return sistema.startswith("linux") and hasattr(os, "geteuid") and os.geteuid() == 0


def montar(preset="seguro", js_heap_mb=None, extra=(), headless_new=False, bloquear_imagens=False, js_compacto=True,
           sistema=None, limite_renderizadores=None):
    """Devolve a lista de flags.

    js_heap_mb: teto, em MB, da memória do JS de cada página; quem passa dele derruba a aba.
    None = padrão do preset ("seguro": o do Chrome, até ~4 GB; "leve": 256). Numa página comum o teto não muda a RAM.
    Numa página com muito JS vivo ele segura: com 155 MB vivos e criando lixo sem parar, pico de ~430 MB com 256 e
    ~900 MB sem teto, com metade da velocidade do JS. Mas com 256 a página cai antes de chegar a ~280 MB vivos.

    limite_renderizadores: quantos processos de renderização o Chrome pode abrir no total.
    None = padrão do preset ("seguro": o Chrome decide, normalmente um por aba; "leve": 1).
    Com 1, todas as abas dividem um processo: gasta menos RAM, mas uma aba travada derruba as outras.

    --enable-features, --disable-features, --js-flags e --blink-settings só valem uma vez cada (a última apaga as anteriores),
    por isso são juntadas aqui."""
    sistema = sistema or sys.platform
    extra = [extra] if isinstance(extra, str) else list(extra)  # uma flag só, sem lista: extra_flags="--x"
    flags = list(ECO)
    disable = list(_DISABLE_FEATURES)
    enable = []
    if js_heap_mb is None and preset == "leve":
        js_heap_mb = 256
    js = [f"--max-old-space-size={int(js_heap_mb)}"] if js_heap_mb is not None else []
    if preset == "leve":
        if sistema.startswith("linux"):
            # zygote só existe no Linux; sem ele o Chrome exige --no-sandbox
            flags += ["--no-zygote", "--no-sandbox"]
        flags += ["--in-process-gpu", "--disable-site-isolation-trials", "--disk-cache-size=1",
                  "--disable-back-forward-cache", "--aggressive-cache-discard"]
        disable += ["IsolateOrigins", "site-per-process"]
        enable += ["NetworkServiceInProcess2"]
        if js_compacto:  # ~40 MB a menos no pico; JS puro fica um pouco mais lento
            js += ["--optimize-for-size"]
        if limite_renderizadores is None:
            limite_renderizadores = 1
    elif preset == "seguro":
        if _root_linux(sistema) and "--no-sandbox" not in extra:  # quem já passou a flag sabe do risco
            # O Chrome se recusa a abrir como root com o sandbox. Não há como manter: avisamos.
            warnings.warn("rodando como root no Linux: o Chrome só abre sem o sandbox (--no-sandbox). "
                          "Rode como um usuário comum para manter a proteção.", RuntimeWarning, stacklevel=3)
            flags.append("--no-sandbox")
    else:
        raise ValueError("preset deve ser 'seguro' ou 'leve'")
    if limite_renderizadores is not None:
        if int(limite_renderizadores) < 1:
            raise ValueError("limite_renderizadores precisa ser 1 ou mais")
        flags.append(f"--renderer-process-limit={int(limite_renderizadores)}")
    if headless_new:
        flags.append("--headless=new")
    blink = ["imagesEnabled=false"] if bloquear_imagens else []
    for f in list(extra):  # junta features/js-flags que o usuário passar
        if f.startswith("--disable-features="):
            disable += f.split("=", 1)[1].split(","); extra.remove(f)
        elif f.startswith("--enable-features="):
            enable += f.split("=", 1)[1].split(","); extra.remove(f)
        elif f.startswith("--js-flags="):
            js += f.split("=", 1)[1].split(); extra.remove(f)
        elif f.startswith("--blink-settings="):
            blink += f.split("=", 1)[1].split(","); extra.remove(f)
    flags += extra
    if blink:
        flags.append("--blink-settings=" + ",".join(blink))
    flags.append("--disable-features=" + ",".join(dict.fromkeys(disable)))
    if enable:
        flags.append("--enable-features=" + ",".join(dict.fromkeys(enable)))
    if js:
        flags.append("--js-flags=" + " ".join(js))
    return flags
