#!/usr/bin/env python3
"""Testes de regressão do instalador (vigia/instalar.py), do pacote e do CI. Não abre o Chrome nem usa a internet: um
servidor local entrega zips falsos. --chrome é aceito, para rodar junto com os outros, e ignorado.

    python tests/test_060_instalar.py
"""
import argparse, contextlib, glob, http.server, importlib.util, io, json, os, re, shutil, stat, subprocess, sys, tarfile
import tempfile, threading, time, tracemalloc, zipfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, ".."))
sys.path.insert(0, RAIZ)
from vigia import instalar as I  # noqa: E402

V = "159.0.1.1"
PASTA = "chrome-headless-shell-linux64"
BIN = PASTA + "/chrome-headless-shell"


class Pulado(Exception):
    """O caso não roda nesta máquina. Não conta como aprovado nem como falha."""


def zip_falso(conteudo=b"novo", extras=(), sem_binario=False, pasta=PASTA):
    """extras: lista de (nome, conteúdo, modo). O binário vai com a permissão 0755, como no zip do Google."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        itens = [] if sem_binario else [(pasta + "/chrome-headless-shell", conteudo, 0o100755)]
        for nome, dados, modo in itens + [(pasta + "/locales/en-US.pak", b"en", 0o100644)] + list(extras):
            i = zipfile.ZipInfo(nome)
            i.external_attr, i.create_system = modo << 16, 3
            z.writestr(i, dados)
    return b.getvalue()


class Servidor:
    """Responde a lista de versões em /json e, no resto, `corpo`. Nos primeiros `cortar` pedidos, manda só a metade."""

    def __init__(self):
        dono = self
        self.corpo, self.cortar, self.pedidos, self.lista = b"", 0, [], None

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                dono.pedidos.append(self.path)
                if "404" in self.path:
                    return self.send_error(404)
                corpo = dono.corpo
                if self.path == "/json":
                    corpo = dono.lista or json.dumps({"channels": {"Stable": {"version": V}}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                if dono.cortar > 0 and self.path != "/json":
                    dono.cortar -= 1
                    corpo = corpo[:len(corpo) // 2]
                with contextlib.suppress(OSError):
                    self.wfile.write(corpo)

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", help="ignorado")
    ap.parse_args()
    srv = Servidor()
    I.JSON_VERSOES, I.URL, I.ESPERA = srv.base + "/json", srv.base + "/{v}/{p}/{prod}-{p}.zip", 0.01
    resultados, pulados = [], []

    def caso(nome, fn):
        t0 = time.monotonic()
        srv.corpo, srv.cortar, srv.pedidos, srv.lista = zip_falso(), 0, [], None
        d = tempfile.mkdtemp(prefix="vigia-teste-")
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                fn(d)
            resultados.append((nome, True, ""))
        except Pulado as e:
            pulados.append(nome)
            print(f"PULADO {nome}: {e}", flush=True)
            return
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False, f"{type(e).__name__}: {e}"))
        finally:
            tracemalloc.stop()
            shutil.rmtree(d, ignore_errors=True)
        print(f"{'ok ' if resultados[-1][1] else 'ERRO'} {nome} ({time.monotonic() - t0:.1f} s) {resultados[-1][2]}",
              flush=True)

    def conteudo(d):
        with open(os.path.join(d, BIN), "rb") as f:
            return f.read()

    def instalar(d, **k):
        return I.instalar(d, V, plat="linux64", **k)

    def com_antigo(d):
        srv.corpo = zip_falso(b"antigo")
        instalar(d)
        assert conteudo(d) == b"antigo"

    def falha_e_mantem(d, trecho):
        try:
            instalar(d)
        except RuntimeError as e:
            assert trecho in str(e), e
        else:
            raise AssertionError("instalou sem acusar erro")
        assert conteudo(d) == b"antigo", "o Chrome antigo sumiu"
        sobras = [a for a in os.listdir(d) if a not in (PASTA, ".vigia-trava")]
        assert not sobras, f"sobrou lixo: {sobras}"

    def zip_corrompido(d):
        com_antigo(d)
        srv.corpo = zip_falso(b"A" * 5000).replace(b"A" * 5000, b"A" * 4999 + b"B")  # CRC errado
        falha_e_mantem(d, "corrompido")
        srv.corpo = b"<html>pagina de login</html>"
        falha_e_mantem(d, "corrompido")

    def zip_sem_binario(d):
        com_antigo(d)
        srv.corpo = zip_falso(sem_binario=True)
        falha_e_mantem(d, "não tem")

    def troca_falha(d):
        # Simula o Chrome em uso no Windows: a pasta nova não consegue entrar no lugar.
        com_antigo(d)
        srv.corpo = zip_falso()
        real = os.rename

        def rename(de, para):
            if os.path.basename(para) == PASTA and "novo" in de:
                raise PermissionError(13, "em uso", de)
            return real(de, para)
        os.rename = rename
        try:
            falha_e_mantem(d, "em uso")
        finally:
            os.rename = real

    def download_cortado(d):
        com_antigo(d)
        srv.corpo, srv.cortar = zip_falso(b"n" * 300000), 99
        falha_e_mantem(d, "incompleto")
        srv.cortar = 1
        instalar(d)
        assert conteudo(d) == b"n" * 300000

    def so_a_pasta_do_chrome(d):
        vizinho = os.path.join(d, "chrome-linux64")
        os.makedirs(vizinho)
        with open(os.path.join(vizinho, "chrome"), "wb") as f:
            f.write(b"vizinho")
        srv.corpo = zip_falso(extras=[("chrome-linux64/chrome", b"x", 0o100644), ("../solto", b"x", 0o100644)])
        instalar(d)
        with open(os.path.join(vizinho, "chrome"), "rb") as f:
            assert f.read() == b"vizinho", "o zip sobrescreveu a pasta vizinha"
        assert not os.path.exists(os.path.join(d, "solto"))

    def memoria(d):
        srv.corpo = zip_falso(os.urandom(2**20) * 40)
        tracemalloc.start()
        instalar(d)
        pico = tracemalloc.get_traced_memory()[1] / 2**20
        assert pico < 15, f"pico de {pico:.0f} MB para um zip de 40 MB"

    def simultaneas(d):
        srv.corpo = zip_falso(extras=[(f"{PASTA}/f{n}", b"x" * 2000, 0o100644) for n in range(300)])
        cod = ("import sys; from vigia import instalar as I; I.URL = sys.argv[1]\n"
               f"for _ in range(6): I.instalar(sys.argv[2], {V!r}, plat='linux64')")
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, sys.path)), PYTHONIOENCODING="utf-8")
        ps = [subprocess.Popen([sys.executable, "-c", cod, I.URL, d], env=env, stdout=subprocess.DEVNULL,
                               stderr=subprocess.PIPE) for _ in range(4)]
        erros = [p.communicate(timeout=120)[1].decode(errors="replace")[-300:] for p in ps]
        assert all(p.returncode == 0 for p in ps), erros
        assert len(os.listdir(os.path.join(d, PASTA))) == 302

    def linux_arm(d):
        real = sys.platform, I.platform.machine
        try:
            sys.platform = "linux"
            for m, esperado in (("aarch64", "linux-arm64"), ("x86_64", "linux64")):
                I.platform.machine = lambda m=m: m
                assert I.plataforma() == esperado, I.plataforma()
            I.platform.machine = lambda: "armv7l"
            try:
                I.plataforma()
                raise AssertionError("aceitou armv7l")
            except RuntimeError as e:
                assert "armv7l" in str(e) and "chromium" in str(e), e
            assert I.binario_instalado(d) is None  # quem procura o Chrome segue para os outros lugares
        finally:
            sys.platform, I.platform.machine = real
        try:
            I.instalar(d, "152.0.7900.1", plat="linux-arm64")
            raise AssertionError("aceitou uma versão sem linux-arm64")
        except RuntimeError as e:
            assert "153.0.8001.0" in str(e), e
        assert not srv.pedidos
        srv.corpo = zip_falso(pasta="chrome-headless-shell-linux-arm64")
        b = I.instalar(d, plat="linux-arm64")
        assert os.path.isfile(b) and srv.pedidos[-1] == f"/{V}/linux-arm64/chrome-headless-shell-linux-arm64.zip"

    def permissoes_e_links(d):
        if os.name != "posix":
            raise Pulado("só no Linux e no Mac")
        srv.corpo = zip_falso(extras=[(PASTA + "/xdg-settings", b"#!", 0o100755), (PASTA + "/dados", b"d", 0o100644),
                                      (PASTA + "/Atual", b"locales", 0o120777)])
        instalar(d)
        p = os.path.join(d, PASTA)
        assert os.access(os.path.join(p, "chrome-headless-shell"), os.X_OK)
        assert os.stat(os.path.join(p, "xdg-settings")).st_mode & stat.S_IXUSR, "perdeu a permissão de executar"
        assert not os.stat(os.path.join(p, "dados")).st_mode & stat.S_IXUSR
        assert os.path.islink(os.path.join(p, "Atual")) and os.path.isfile(os.path.join(p, "Atual", "en-US.pak"))
        srv.corpo = zip_falso(extras=[(PASTA + "/fora", b"../../../../etc", 0o120777)])
        try:
            instalar(d)
            raise AssertionError("aceitou um link para fora da pasta")
        except RuntimeError as e:
            assert "link" in str(e), e

    def mensagens(d):
        cod = "import sys; from vigia import instalar as I; I.JSON_VERSOES, I.URL = sys.argv.pop(1), sys.argv.pop(1); I.main()"
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(filter(None, sys.path)), PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        for args, lista, trecho in ((["--versao", "404.0.0.0"], None, "404"), (["--versao", "159"], None, "versão inválida"),
                                    (["--plataforma", "linux"], None, "plataforma desconhecida"),
                                    ([], b"<html>login</html>", "lista de versões")):
            srv.lista = lista
            r = subprocess.run([sys.executable, "-c", cod, I.JSON_VERSOES, I.URL, "--destino", d] + args, env=env,
                               capture_output=True, text=True, encoding="utf-8", timeout=60)
            assert r.returncode == 1 and trecho in r.stderr and "Traceback" not in r.stderr, f"{args}: {r.stderr[-300:]}"

    def sobras_antigas(d):
        velha, nova = os.path.join(d, ".vigia-temp-velha"), os.path.join(d, ".vigia-temp-nova")
        os.makedirs(velha), os.makedirs(nova)
        os.utime(velha, (time.time() - 2 * 86400,) * 2)
        instalar(d)
        assert not os.path.exists(velha) and os.path.exists(nova)

    def pacote(d):
        if not importlib.util.find_spec("build"):
            raise Pulado("sem o pacote build (pip install build)")
        fonte = os.path.join(d, "fonte")
        shutil.copytree(RAIZ, fonte, ignore=shutil.ignore_patterns(".git", "site", "benchmarks", "reports", "build", "dist",
                                                                   "*.egg-info", "__pycache__"))
        for n in ("py.typed", "extra.pyi"):
            open(os.path.join(fonte, "vigia", n), "w").close()
        r = subprocess.run([sys.executable, "-m", "build", "--outdir", d, fonte], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", cwd=d, timeout=600)
        if r.returncode:
            raise Pulado("python -m build não rodou aqui (sem internet?): " + (r.stdout + r.stderr)[-200:])
        with zipfile.ZipFile(glob.glob(os.path.join(d, "*.whl"))[0]) as z:
            roda = z.namelist()
        with tarfile.open(glob.glob(os.path.join(d, "*.tar.gz"))[0]) as t:
            sdist = [n.split("/", 1)[-1] for n in t.getnames()]
        for n in ("vigia/sufixos_publicos.dat.gz", "vigia/py.typed", "vigia/extra.pyi"):
            assert n in roda and n in sdist, f"falta {n}"
        for n in ("licenses/LICENSE", "licenses/LICENSES/MPL-2.0.txt"):
            assert any(x.endswith(".dist-info/" + n) for x in roda), f"falta {n} na wheel"
        assert not [x for x in roda if not x.startswith(("vigia/", "vigia_browser-"))], roda
        for n in ("LICENSES/MPL-2.0.txt", "CHANGELOG.md", "tests/ultimate/fixtures/proxy.py",
                  "tests/ultimate/fixtures/pages/spa.html", "tests/test_060_instalar.py"):
            assert n in sdist, f"falta {n} no sdist"

    def fluxos_do_ci(d):
        textos = {}
        for f in glob.glob(os.path.join(RAIZ, ".github", "workflows", "*.yml")):
            with open(f, encoding="utf-8") as g:
                textos[os.path.basename(f)] = t = g.read()
            soltas = [u for u in re.findall(r"uses:\s*(\S+)", t) if not u.startswith("./")
                      and not re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", u)]
            assert not soltas, f"{os.path.basename(f)}: ações sem commit fixo: {soltas}"
            assert re.search(r"^permissions:\n  contents: read\n(?! )", t, re.M), f"{os.path.basename(f)}: permissões"
        if not textos:
            raise Pulado("sem .github (sdist)")
        assert "needs: [testes, build]" in textos["publicar.yml"] and "workflow_call" in textos["testes.yml"]

    caso("zip corrompido não apaga o Chrome instalado", zip_corrompido)
    caso("zip sem o binário não apaga o Chrome instalado", zip_sem_binario)
    caso("se a troca falha, o Chrome antigo volta", troca_falha)
    caso("download cortado é repetido, e acusado se continuar", download_cortado)
    caso("o zip só mexe na pasta do próprio Chrome", so_a_pasta_do_chrome)
    caso("o download não fica inteiro na memória", memoria)
    caso("quatro instalações ao mesmo tempo", simultaneas)
    caso("Linux ARM baixa o linux-arm64, e o que não existe é explicado", linux_arm)
    caso("permissões e links do zip", permissoes_e_links)
    caso("mensagens claras na linha de comando", mensagens)
    caso("sobras de instalações mortas são apagadas", sobras_antigas)
    caso("sdist e wheel com os arquivos certos", pacote)
    caso("CI com ações fixadas, permissões mínimas e testes antes de publicar", fluxos_do_ci)
    srv.srv.shutdown()
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram" + (f", {len(pulados)} pulado(s)" if pulados else ""))
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
