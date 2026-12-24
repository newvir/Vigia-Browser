"""Baixa o chrome-headless-shell (Chrome for Testing) para a pasta do usuário e tira o que não precisa.

    python -m vigia.instalar                 # última versão estável
    python -m vigia.instalar --versao 159.0.8154.36
    python -m vigia.instalar --idiomas en-US,pt-BR --destino C:\\chrome
"""
import argparse
import io
import json
import os
import platform
import shutil
import stat
import sys
import urllib.request
import zipfile

PASTA_PADRAO = os.path.join(os.path.expanduser("~"), ".vigia")
JSON_VERSOES = "https://googlechromelabs.github.io/chrome-for-testing/last-known-good-versions-with-downloads.json"
URL = "https://storage.googleapis.com/chrome-for-testing-public/{v}/{p}/{prod}-{p}.zip"


def plataforma():
    s, m = sys.platform, platform.machine().lower()
    if s.startswith("linux"):
        return "linux64"
    if s == "darwin":
        return "mac-arm64" if m in ("arm64", "aarch64") else "mac-x64"
    if s.startswith("win"):
        return "win64" if sys.maxsize > 2**32 else "win32"
    raise RuntimeError(f"sistema não suportado: {s}")


def _nome_binario(p, completo=False):
    if completo == "driver":
        return "chromedriver.exe" if p.startswith("win") else "chromedriver"
    if completo:
        if p.startswith("win"):
            return "chrome.exe"
        if p.startswith("mac"):
            return os.path.join("Google Chrome for Testing.app", "Contents", "MacOS", "Google Chrome for Testing")
        return "chrome"
    return "chrome-headless-shell.exe" if p.startswith("win") else "chrome-headless-shell"


def _prod(completo):
    return {True: "chrome", False: "chrome-headless-shell", "driver": "chromedriver"}[completo]


def binario_instalado(destino=PASTA_PADRAO, plat=None, completo=False):
    p = plat or plataforma()
    b = os.path.join(destino, f"{_prod(completo)}-{p}", _nome_binario(p, completo))
    return b if os.path.exists(b) else None


_GL = {"linux": ("libvk_swiftshader.so", "libvulkan.so.1", "vk_swiftshader_icd.json", "libEGL.so", "libGLESv2.so"),
       "win": ("vk_swiftshader.dll", "vulkan-1.dll", "vk_swiftshader_icd.json", "libEGL.dll", "libGLESv2.dll"),
       "mac": ()}


def instalar(destino=PASTA_PADRAO, versao=None, idiomas=("en-US", "pt-BR"), sem_gl=False, plat=None, completo=False):
    """plat: força a plataforma (linux64, win64, win32, mac-x64, mac-arm64), ex.: para preparar
    uma pasta do Windows a partir do Linux."""
    p = plat or plataforma()
    if not versao:
        with urllib.request.urlopen(JSON_VERSOES, timeout=30) as r:
            versao = json.load(r)["channels"]["Stable"]["version"]
    url = URL.format(v=versao, p=p, prod=_prod(completo))
    print(f"Baixando {_prod(completo)} {versao} ({p})...")
    with urllib.request.urlopen(url, timeout=300) as r:
        dados = r.read()
    pasta = os.path.join(destino, f"{_prod(completo)}-{p}")
    shutil.rmtree(pasta, ignore_errors=True)
    os.makedirs(destino, exist_ok=True)
    zipfile.ZipFile(io.BytesIO(dados)).extractall(destino)
    b = os.path.join(pasta, _nome_binario(p, completo))
    if not p.startswith("win"):  # o zipfile do Python não guarda a permissão de executar
        for raiz, _, arqs in os.walk(pasta):
            for a in arqs:
                f = os.path.join(raiz, a)
                if (f == b or a.endswith((".so", ".dylib")) or "crashpad" in a or a in ("chrome", "chrome_sandbox")
                        or os.sep + "MacOS" + os.sep in f or a.endswith("Helper")):
                    os.chmod(f, os.stat(f).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    # Idiomas: o en-US é obrigatório; os outros só ocupam espaço (~50 MB no total)
    loc = os.path.join(pasta, "locales")
    if idiomas and os.path.isdir(loc):
        manter = set(idiomas) | {"en-US"}
        for a in os.listdir(loc):
            if a.split(".")[0] not in manter:
                os.remove(os.path.join(loc, a))
    if sem_gl:  # sem WebGL possível; screenshot e PDF continuam funcionando (testado no Linux)
        for a in _GL["win" if p.startswith("win") else "mac" if p.startswith("mac") else "linux"]:
            f = os.path.join(pasta, a)
            if os.path.exists(f):
                os.remove(f)
    tam = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(pasta) for f in fs) / 2**20
    print(f"Pronto: {b} ({tam:.0f} MB)")
    return b


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--destino", default=PASTA_PADRAO)
    ap.add_argument("--versao")
    ap.add_argument("--idiomas", default="en-US,pt-BR", help="separados por vírgula; vazio mantém todos")
    ap.add_argument("--sem-gl", action="store_true", help="remove as bibliotecas de GL/Vulkan (WebGL deixa de existir)")
    ap.add_argument("--plataforma", help="linux64, win64, win32, mac-x64 ou mac-arm64 (padrão: a desta máquina)")
    ap.add_argument("--completo", action="store_true", help="baixa o Chrome completo (com janela), usado pelo gravador")
    ap.add_argument("--driver", action="store_true", help="baixa o chromedriver da mesma versão (só para comparar com o Selenium)")
    a = ap.parse_args()
    instalar(a.destino, a.versao, [i for i in a.idiomas.split(",") if i], a.sem_gl, a.plataforma,
             "driver" if a.driver else a.completo)


if __name__ == "__main__":
    main()
