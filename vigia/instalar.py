"""Baixa o chrome-headless-shell (Chrome for Testing) para a pasta do usuário e tira o que não precisa.

    python -m vigia.instalar                 # última versão estável
    python -m vigia.instalar --versao 159.0.8154.36
    python -m vigia.instalar --idiomas en-US,pt-BR --destino C:\\chrome
"""
import argparse
import contextlib
import http.client
import json
import os
import platform
import re
import shutil
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import zlib

PASTA_PADRAO = os.path.join(os.path.expanduser("~"), ".vigia")
JSON_VERSOES = "https://googlechromelabs.github.io/chrome-for-testing/last-known-good-versions-with-downloads.json"
URL = "https://storage.googleapis.com/chrome-for-testing-public/{v}/{p}/{prod}-{p}.zip"
PLATAFORMAS = ("linux64", "linux-arm64", "mac-x64", "mac-arm64", "win32", "win64")
ARM64_DESDE = (153, 0, 8001, 0)  # primeira versão do Chrome for Testing com linux-arm64
TENTATIVAS, ESPERA = 3, 2        # do download; a espera (em segundos) cresce a cada tentativa
_TEMP = ".vigia-temp-"


def plataforma():
    s, m = sys.platform, platform.machine().lower()
    if s.startswith("linux"):
        if m in ("aarch64", "arm64"):
            return "linux-arm64"
        if m in ("x86_64", "amd64", ""):
            return "linux64"
        raise RuntimeError(f"o Chrome for Testing não existe para Linux {m} (só x86_64 e arm64). Instale o chromium da "
                           "sua distribuição: o Vigia acha sozinho, ou passe binario=... / defina VIGIA_CHROME.")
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
    try:
        p = plat or plataforma()
    except RuntimeError:  # sistema sem Chrome for Testing: quem chama procura outro Chrome
        return None
    b = os.path.join(destino, f"{_prod(completo)}-{p}", _nome_binario(p, completo))
    return b if os.path.exists(b) else None


_GL = {"linux": ("libvk_swiftshader.so", "libvulkan.so.1", "vk_swiftshader_icd.json", "libEGL.so", "libGLESv2.so"),
       "win": ("vk_swiftshader.dll", "vulkan-1.dll", "vk_swiftshader_icd.json", "libEGL.dll", "libGLESv2.dll"),
       "mac": ()}


def _tentar(acao, oque):
    """Faz `acao()` de novo quando a rede falha; erro 4xx do servidor não se repete."""
    for n in range(1, TENTATIVAS + 1):
        try:
            return acao()
        except (urllib.error.URLError, http.client.HTTPException, ConnectionError, TimeoutError) as e:
            if (isinstance(e, urllib.error.HTTPError) and e.code < 500) or n == TENTATIVAS:
                raise RuntimeError(f"não deu para baixar {oque}: {e}. Atrás de um proxy, defina HTTPS_PROXY; se ele troca o "
                                   "certificado, aponte SSL_CERT_FILE para o da empresa.") from e
            print(f"Falha na rede ({e}); tentando de novo ({n + 1}/{TENTATIVAS})...")
            time.sleep(ESPERA * n)


def _versao_estavel():
    def ler():
        with urllib.request.urlopen(JSON_VERSOES, timeout=30) as r:
            return r.read()
    dados = _tentar(ler, "a lista de versões")
    try:
        return json.loads(dados)["channels"]["Stable"]["version"]
    except (ValueError, KeyError, TypeError) as e:
        raise RuntimeError(f"a resposta de {JSON_VERSOES} não é a lista de versões (rede com página de login?)") from e


def _baixar(url, arq):
    """Baixa para o disco, aos pedaços (o zip passa de 100 MB), e confere o tamanho anunciado pelo servidor."""
    with urllib.request.urlopen(url, timeout=60) as r, open(arq, "wb") as f:
        total = r.headers.get("Content-Length")
        shutil.copyfileobj(r, f, 2**20)
        if total and f.tell() != int(total):  # read(n) não acusa a conexão cortada no meio
            raise ConnectionError(f"download incompleto, {f.tell()} de {total} bytes")


def _extrair(arq, destino):
    """Extrai conferindo o CRC e recupera o que o zipfile do Python perde: a permissão de executar e, no Mac, os links."""
    links = []
    with zipfile.ZipFile(arq) as z:
        for i in z.infolist():
            modo = i.external_attr >> 16
            f = z.extract(i, destino)
            if stat.S_ISLNK(modo) and os.name == "posix":
                links.append((f, z.read(i).decode()))
            elif modo & 0o111 and not i.is_dir():
                os.chmod(f, os.stat(f).st_mode | (modo & 0o111))
    raiz = os.path.realpath(destino)
    for f, alvo in links:  # só no fim, para nenhum arquivo ser escrito através de um link
        if not os.path.realpath(os.path.join(os.path.dirname(f), alvo)).startswith(raiz + os.sep):
            raise RuntimeError(f"o zip tem um link para fora da pasta: {alvo}")
        os.remove(f)
        os.symlink(alvo, f)


@contextlib.contextmanager
def _trava(destino):
    """Uma troca de pasta por vez entre processos. O sistema solta a trava se o processo morrer."""
    with open(os.path.join(destino, ".vigia-trava"), "a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl
                fcntl.flock(f, fcntl.LOCK_EX)
        except OSError:  # sistema de arquivos sem trava: segue sem ela
            pass
        yield  # fechar o arquivo solta a trava


def _renomear(de, para):
    for n in range(10):
        try:
            return os.rename(de, para)
        except PermissionError:  # no Windows o antivírus segura por um instante os arquivos novos
            if os.name != "nt" or n == 9:
                raise
            time.sleep(0.3)


def _trocar(nova, pasta, temp):
    """Põe a pasta `nova` no lugar de `pasta`. Se não der, a antiga volta."""
    antiga = os.path.join(temp, "antiga")
    with _trava(os.path.dirname(pasta)):
        tinha = os.path.lexists(pasta)
        try:
            if tinha:
                _renomear(pasta, antiga)
            _renomear(nova, pasta)
        except BaseException as e:
            if os.path.lexists(antiga) and not os.path.lexists(pasta):
                _renomear(antiga, pasta)
            if isinstance(e, PermissionError):
                raise RuntimeError(f"não deu para trocar {pasta}: sem permissão ou Chrome em uso. Feche os programas que "
                                   "usam esse Chrome e rode de novo; o que estava instalado continua lá.") from e
            raise


def _limpar_sobras(destino):
    """Apaga pastas temporárias de instalações mortas (kill, queda de energia) há mais de um dia."""
    for a in os.listdir(destino):
        f = os.path.join(destino, a)
        try:
            if a.startswith(_TEMP) and time.time() - os.path.getmtime(f) > 86400:
                shutil.rmtree(f, ignore_errors=True)
        except OSError:
            pass


def _ajustar(pasta, p, completo, idiomas, sem_gl):
    b = os.path.join(pasta, _nome_binario(p, completo))
    if not p.startswith("win"):  # garante a permissão de executar mesmo se o zip não trouxer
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


def instalar(destino=PASTA_PADRAO, versao=None, idiomas=("en-US", "pt-BR"), sem_gl=False, plat=None, completo=False):
    """plat: força a plataforma (linux64, linux-arm64, win64, win32, mac-x64, mac-arm64), ex.: para preparar
    uma pasta do Windows a partir do Linux.

    O Chrome que já estava na pasta só sai depois que o novo foi baixado, conferido e extraído. Se algo
    der errado, levanta RuntimeError (ou OSError, como disco cheio) e o antigo continua no lugar."""
    p = plat or plataforma()
    if p not in PLATAFORMAS:
        raise RuntimeError(f"plataforma desconhecida: {p} (use {', '.join(PLATAFORMAS)})")
    if versao and not re.fullmatch(r"\d+(\.\d+){3}", versao):
        raise RuntimeError(f"versão inválida: {versao} (use os quatro números, ex.: 159.0.8154.36)")
    versao = versao or _versao_estavel()
    if p == "linux-arm64" and tuple(map(int, versao.split("."))) < ARM64_DESDE:
        raise RuntimeError(f"o Chrome for Testing {versao} não existe para Linux ARM: só a partir da "
                           f"{'.'.join(map(str, ARM64_DESDE))}. Peça uma versão mais nova ou use o chromium da distribuição.")
    nome = f"{_prod(completo)}-{p}"
    destino = os.path.abspath(destino)
    os.makedirs(destino, exist_ok=True)
    _limpar_sobras(destino)
    temp = tempfile.mkdtemp(prefix=_TEMP, dir=destino)  # no mesmo disco, para a troca ser só um rename
    try:
        print(f"Baixando {_prod(completo)} {versao} ({p})...")
        arq, extraido = os.path.join(temp, "chrome.zip"), os.path.join(temp, "novo")
        _tentar(lambda: _baixar(URL.format(v=versao, p=p, prod=_prod(completo)), arq), f"{_prod(completo)} {versao} ({p})")
        try:
            _extrair(arq, extraido)
        except (zipfile.BadZipFile, zlib.error, EOFError) as e:
            raise RuntimeError(f"o zip baixado está corrompido ({e}); rode de novo") from e
        os.remove(arq)
        nova = os.path.join(extraido, nome)
        if not os.path.isfile(os.path.join(nova, _nome_binario(p, completo))):
            raise RuntimeError(f"o zip baixado não tem {nome}/{_nome_binario(p, completo)}")
        _ajustar(nova, p, completo, idiomas, sem_gl)
        pasta = os.path.join(destino, nome)
        # antes da troca: depois dela, outra instalação ao mesmo tempo pode trocar a pasta no meio da conta
        tam = sum(os.path.getsize(os.path.join(r, f)) for r, _, fs in os.walk(nova) for f in fs) / 2**20
        _trocar(nova, pasta, temp)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    b = os.path.join(pasta, _nome_binario(p, completo))
    print(f"Pronto: {b} ({tam:.0f} MB)")
    return b


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--destino", default=PASTA_PADRAO)
    ap.add_argument("--versao")
    ap.add_argument("--idiomas", default="en-US,pt-BR", help="separados por vírgula; vazio mantém todos")
    ap.add_argument("--sem-gl", action="store_true", help="remove as bibliotecas de GL/Vulkan (WebGL deixa de existir)")
    ap.add_argument("--plataforma", help="linux64, linux-arm64, win64, win32, mac-x64 ou mac-arm64 (padrão: a desta máquina)")
    ap.add_argument("--completo", action="store_true", help="baixa o Chrome completo (com janela), usado pelo gravador")
    ap.add_argument("--driver", action="store_true", help="baixa o chromedriver da mesma versão (só para comparar com o Selenium)")
    a = ap.parse_args()
    try:
        instalar(a.destino, a.versao, [i.strip() for i in a.idiomas.split(",") if i.strip()], a.sem_gl, a.plataforma,
                 "driver" if a.driver else a.completo)
    except (RuntimeError, OSError) as e:
        sys.exit(f"Erro: {e}")
    except KeyboardInterrupt:
        sys.exit("Cancelado.")


if __name__ == "__main__":
    main()
