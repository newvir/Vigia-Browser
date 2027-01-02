#!/usr/bin/env python3
"""Testes de regressão da 0.6.0, área de processo: abrir, conectar, fechar e flags do Chrome.

- sair sem quit() não perde os cookies e o localStorage de um perfil guardado;
- quit() não fica preso com o Chrome congelado, e um filho de os.fork() não mexe na conexão de conectar();
- proxy sem esquema, sem porta e IPv6; extra_flags como texto; --blink-settings juntado; --no-sandbox sem repetir;
- uma página com mais de 300 MB de JS não cai no preset padrão;
- as mensagens de quando o Chrome não abre, sem deixar arquivos para trás.

    python tests/test_060_processo.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, os, shutil, signal, subprocess, sys, tempfile, threading, time, warnings

RAIZ = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, RAIZ)
from vigia import Navegador, flags  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)


class Pulado(Exception):
    """O caso não roda nesta máquina. Não conta como aprovado nem como falha."""


def servidor(titulo):
    """Responde sempre a mesma página, também quando é usado como proxy."""
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            corpo = f"<title>{titulo}</title>".encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s.server_address[1]


def erro_de(fn):
    try:
        fn()
    except Exception as e:  # noqa: BLE001
        return e
    raise AssertionError("era para dar erro")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    temp = os.path.realpath(tempfile.mkdtemp(prefix="t055-"))
    tempfile.tempdir = temp  # tudo o que o Vigia cria cai aqui: dá para ver o que sobrou
    resultados, pulados = [], []

    def caso(nome, fn):
        t0 = time.monotonic()
        try:
            fn()
            resultados.append((nome, True))
            print(f"PASSOU  {nome} ({time.monotonic() - t0:.1f} s)", flush=True)
        except Pulado as e:
            pulados.append(nome)
            print(f"PULADO  {nome}: {e}", flush=True)
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False))
            print(f"FALHOU  {nome}: {type(e).__name__}: {str(e)[:400]}", flush=True)

    def so_posix():
        if os.name != "posix":
            raise Pulado("só no Linux e no Mac")

    def perfil_guardado_sem_quit():
        url, perfil = f"http://127.0.0.1:{servidor('ok')}/", os.path.join(temp, "perfil")
        codigo = (f"import sys, warnings; warnings.simplefilter('ignore'); sys.path.insert(0, {RAIZ!r})\n"
                  f"from vigia import Navegador\nnav = Navegador({a.chrome!r}, perfil={perfil!r})\nnav.get({url!r})\n"
                  "nav.execute_script(\"document.cookie = 'login=1; max-age=99999'; localStorage.a = 'guardado'\")\n")
        p = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, timeout=90)
        assert p.returncode == 0, p.stderr[-400:]
        with Navegador(a.chrome, perfil=perfil) as nav:
            nav.get(url)
            tem = nav.execute_script("return document.cookie + '|' + localStorage.a")
        assert tem == "login=1|guardado", f"o perfil voltou com {tem!r}"

    def quit_com_chrome_congelado():
        so_posix()
        nav = Navegador(a.chrome)
        pid = nav.process.pid
        os.killpg(pid, signal.SIGSTOP)
        t = threading.Thread(target=nav.quit, daemon=True)
        t.start()
        t.join(20)
        preso = t.is_alive()
        if preso:
            os.killpg(pid, signal.SIGKILL)
            t.join(10)
        assert not preso, "quit() passou de 20 s"
        assert nav.process.poll() is not None, "o Chrome congelado continuou aberto"

    def fork_com_conectar():
        if not hasattr(os, "fork"):
            raise Pulado("sem os.fork()")
        with Navegador(a.chrome) as nav:
            outro = Navegador.conectar(nav._conn.ws_url)
            filho = os.fork()
            if filho == 0:
                try:
                    outro.quit()
                finally:
                    os._exit(0)
            fim, saiu = time.monotonic() + 8, False
            while time.monotonic() < fim and not saiu:
                saiu = os.waitpid(filho, os.WNOHANG)[0] == filho
                time.sleep(0.05)
            if not saiu:
                os.kill(filho, signal.SIGKILL)
                os.waitpid(filho, 0)
            assert saiu, "quit() no filho ficou preso"
            assert outro.execute_script("return 1 + 1") == 2, "o filho derrubou a conexão do pai"
            outro.quit()

    def conectar_sem_esquema():
        with Navegador(a.chrome) as nav:
            outro = Navegador.conectar(nav._conn.ws_url.split("/")[2], timeout=10)
            assert outro.execute_script("return 1 + 1") == 2
            outro.quit()

    def proxy_sem_esquema():
        proxy, site = servidor("veio do proxy"), servidor("veio direto")
        with Navegador(a.chrome, proxy=f"localhost:{proxy}", extra_flags=["--proxy-bypass-list=<-loopback>"]) as nav:
            nav.get(f"http://127.0.0.1:{site}/", timeout=15)
            assert nav.title == "veio do proxy", nav.title

    def formas_de_proxy():
        from vigia.navegador import _separar_proxy
        for entrada, servidor_, cred in (
                ("http://h:1", "http://h:1", None), ("http://h", "http://h", None), ("h:1", "h:1", None),
                ("u:s%40@h:1", "h:1", ("u", "s@")), ("socks5://u:s@h", "socks5://h", ("u", "s")),
                ("http://[::1]:80", "http://[::1]:80", None), ("http=a:1;https=b:2", "http=a:1;https=b:2", None),
                ("direct://", "direct://", None)):
            assert _separar_proxy(entrada) == (servidor_, cred), (entrada, _separar_proxy(entrada))
        e = erro_de(lambda: _separar_proxy("http://u:segre#do@h:1"))
        assert isinstance(e, ValueError) and "segre" not in str(e), e

    def juntar_flags():
        uma = flags.montar(sistema="win32", extra="--lang=pt-BR")
        assert "--lang=pt-BR" in uma and "-" not in uma, uma
        blink = [f for f in flags.montar(sistema="win32", bloquear_imagens=True, extra=["--blink-settings=minimumFontSize=9"])
                 if f.startswith("--blink-settings=")]
        assert blink == ["--blink-settings=imagesEnabled=false,minimumFontSize=9"], blink
        so_posix()
        euid, os.geteuid = os.geteuid, lambda: 0
        try:
            with warnings.catch_warnings(record=True) as avisos:
                warnings.simplefilter("always")
                root = flags.montar(sistema="linux", extra=["--no-sandbox"])
            assert root.count("--no-sandbox") == 1 and not avisos, (root, avisos)
        finally:
            os.geteuid = euid

    def teto_do_js():
        def teto(**k):
            js = " ".join(f for f in flags.montar(sistema="win32", **k) if f.startswith("--js-flags="))
            return js.split("max-old-space-size=")[1].split()[0] if "max-old" in js else None
        assert (teto(), teto(preset="leve"), teto(js_heap_mb=300)) == (None, "256", "300"), (teto(), teto(preset="leve"))

    def pagina_pesada_nao_cai():
        with Navegador(a.chrome, timeout=60) as nav:
            usado, voltas = 0, 0
            while usado < 330 and voltas < 60:
                nav.execute_script("window.g = window.g || []; for (let k = 0; k < 10; k++) { const v = new Array(1e5);"
                                   "for (let i = 0; i < 1e5; i++) v[i] = {i, a: i + .5}; g.push(v) }")
                usado, voltas = nav.cdp("Runtime.getHeapUsage")["usedSize"] / 2**20, voltas + 1
            assert usado >= 330, f"parou em {usado:.0f} MB"

    def perfil_aberto_duas_vezes():
        perfil = os.path.join(temp, "dividido")
        with Navegador(a.chrome, perfil=perfil), warnings.catch_warnings(record=True) as avisos:
            warnings.simplefilter("always")
            try:
                Navegador(a.chrome, perfil=perfil, timeout=15).quit()
            except RuntimeError as e:  # o Chrome completo se recusa a abrir
                assert "já está em uso" in str(e), e
            assert any("já está aberto" in str(w.message) for w in avisos), "abriu o mesmo perfil sem avisar"

    def perfil_com_til():
        antes = {v: os.environ.get(v) for v in ("HOME", "USERPROFILE")}
        os.environ["HOME"] = os.environ["USERPROFILE"] = temp
        try:
            with Navegador(a.chrome, perfil="~/meu-perfil") as nav:
                assert nav._udd == os.path.join(temp, "meu-perfil"), nav._udd
        finally:
            shutil.rmtree("~", ignore_errors=True)  # a pasta chamada "~" que a versão antiga criava aqui
            for k, v in antes.items():
                os.environ.pop(k) if v is None else os.environ.__setitem__(k, v)

    def nao_abriu():
        antes = set(os.listdir(temp))
        e = erro_de(lambda: Navegador(os.path.join(temp, "nao-existe")))
        sobrou = set(os.listdir(temp)) - antes
        assert isinstance(e, FileNotFoundError) and "vigia.instalar" in str(e), e
        assert not sobrou, f"sobrou {sobrou}"
        so_posix()
        falso = os.path.join(temp, "falso.sh")
        with open(falso, "w") as f:
            f.write("#!/bin/sh\necho 'motivo do chrome' >&2\nexec sleep 60\n")
        os.chmod(falso, 0o755)
        e = erro_de(lambda: Navegador(falso, timeout=2))
        assert isinstance(e, TimeoutError) and "motivo do chrome" in str(e), e

    os.chdir(temp)
    caso("perfil guardado não perde o login quando o script sai sem quit()", perfil_guardado_sem_quit)
    caso("quit() com o Chrome congelado não fica preso", quit_com_chrome_congelado)
    caso("os.fork() com conectar() não prende o filho nem derruba o pai", fork_com_conectar)
    caso("conectar('host:porta') sem http://", conectar_sem_esquema)
    caso("proxy 'host:porta' sem esquema é usado", proxy_sem_esquema)
    caso("proxy sem porta, com senha, IPv6 e lista", formas_de_proxy)
    def sem_despejo():
        """A memória de uma aba que cai não pode ir para um arquivo, e o aviso da queda não pode esperar por isso."""
        if not sys.platform.startswith("linux"):
            raise Pulado("só no Linux")
        with Navegador(a.chrome) as nav:
            nav.get("data:text/html,ok")
            pids = [int(d) for d in os.listdir("/proc") if d.isdigit() and _pai(int(d), nav.process.pid)]
            abas = []
            for pid in [nav.process.pid] + pids:
                try:
                    with open(f"/proc/{pid}/cmdline") as f, open(f"/proc/{pid}/limits") as g:
                        cmd, lim = f.read(), [x for x in g if x.startswith("Max core file size")][0].split()
                except OSError:
                    continue
                assert lim[4:6] in (["1", "1"], ["0", "0"], ["0", "1"]), (cmd[:80], lim)
                abas += ["--type=renderer" in cmd]
            assert any(abas), "nenhuma aba conferida"

    def _pai(pid, avo):
        while pid > 1:
            try:
                with open(f"/proc/{pid}/stat") as f:
                    pid = int(f.read().rsplit(")", 1)[1].split()[1])
            except (OSError, ValueError, IndexError):
                return False
            if pid == avo:
                return True
        return False
    caso("o Chrome e as abas não gravam a memória quando caem", sem_despejo)
    caso("extra_flags em texto, --blink-settings e --no-sandbox", juntar_flags)
    def cofre_do_sistema():
        """O padrão não usa o cofre (o login do perfil se perderia no cron), e a flag de quem quer o cofre vence."""
        cofre = "--password-store=gnome-libsecret"
        for preset in ("seguro", "leve"):
            fs = [f for f in flags.montar(preset, extra=[cofre], sistema="linux") if f.startswith("--password-store")]
            assert fs == ["--password-store=basic", cofre], fs  # no Chrome vale a última
    caso("cofre de senhas: basic por padrão, e extra_flags vence", cofre_do_sistema)
    caso("js_heap_mb: sem teto no seguro, 256 no leve", teto_do_js)
    caso("página com 330 MB de JS não cai no preset padrão", pagina_pesada_nao_cai)
    caso("o mesmo perfil em dois navegadores avisa", perfil_aberto_duas_vezes)
    caso("perfil='~/pasta' fica na pasta do usuário", perfil_com_til)
    caso("Chrome que não abre: mensagem clara e nada para trás", nao_abriu)
    os.chdir(RAIZ)
    shutil.rmtree(temp, ignore_errors=True)
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram" + (f", {len(pulados)} pulado(s)" if pulados else ""))
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
