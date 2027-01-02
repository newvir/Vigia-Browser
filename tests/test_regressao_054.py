#!/usr/bin/env python3
"""Testes de regressão da 0.5.4 (falhas de segurança e de proxy apontadas na revisão da 0.5.3):

- a senha do proxy não vai para um site que responde 401, e uma senha errada não é repetida sem fim;
- a senha de authenticate() pode ficar presa a uma origem;
- o proxy com senha funciona em toda aba: nova, anônima, de contexto e popup;
- nav.http não segue redirecionamento para file://, ftp:// ou data:;
- um Set-Cookie com Domain de outro site é ignorado;
- o Chrome não sobra quando o script termina sem quit(), sai com erro ou o construtor falha no meio.

    python tests/test_regressao_054.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, base64, http.server, os, subprocess, sys, tempfile, textwrap, threading, time, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.join(AQUI, "..")
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(AQUI, "ultimate"))
from fixtures.proxy import ProxySenha  # noqa: E402
from vigia import Navegador  # noqa: E402
from vigia.cdp import CDPError  # noqa: E402
from vigia.cliente_http import dominio_cookie_ok  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)


class Pulado(Exception):
    """O caso não roda nesta máquina. Não conta como aprovado nem como falha."""


class Site:
    """Servidor de teste. /pede responde 401 pedindo senha (e 200 com a senha 'site:certa'); /vai?para=URL
    redireciona; /cookie manda um Set-Cookie com o Domain pedido; o resto responde uma página simples."""

    def __init__(self):
        dono = self
        self.vistos, self._lock = [], threading.Lock()

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                with dono._lock:
                    dono.vistos.append((self.headers.get("Host"), self.path, self.headers.get("Authorization")))
                extra = []
                if self.path.startswith("/pede"):
                    ok = self.headers.get("Authorization") == "Basic " + base64.b64encode(b"site:certa").decode()
                    status, corpo = (200, b"<title>entrou</title>") if ok else (401, b"<title>senha</title>")
                    if not ok:
                        extra.append(("WWW-Authenticate", 'Basic realm="site"'))
                elif self.path.startswith("/lento"):
                    time.sleep(1.5)
                    status, corpo = 200, f"<title>lento {time.monotonic()}</title>".encode()
                    extra.append(("Cache-Control", "no-store"))
                elif self.path.startswith("/nunca"):
                    time.sleep(60)  # um recurso que nunca responde (anúncio pendurado)
                    return
                elif self.path.startswith("/pendura"):
                    status, corpo = 200, b"<title>pendura</title><img src='/nunca.png'><a id=ir href='/'>ir</a>"
                elif self.path.startswith("/lista"):
                    status, corpo = 200, b"<title>lista</title><a id=ir href='/destino'>ir</a>"
                elif self.path.startswith("/destino"):
                    status, corpo = 200, b"<title>destino</title>"
                elif self.path.startswith("/vai?para="):
                    status, corpo = 302, b""
                    extra.append(("Location", self.path.split("=", 1)[1]))
                elif self.path.startswith("/cookie?dominio="):
                    status, corpo = 200, b"ok"
                    extra.append(("Set-Cookie", f"alheio=1; Domain={self.path.split('=', 1)[1]}; Path=/"))
                    extra.append(("Set-Cookie", "proprio=1; Path=/"))
                else:
                    status, corpo = 200, b"<title>ok</title><p>ok</p>"
                self.send_response(status)
                for k, v in extra:
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        self.porta = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def pedidos(self, prefixo):
        with self._lock:
            return [v for v in self.vistos if v[1].startswith(prefixo)]

    def zerar(self):
        with self._lock:
            self.vistos.clear()

    def fechar(self):
        self.srv.shutdown()
        self.srv.server_close()


def chrome_do_grupo(pid):
    """Processos vivos (não zumbis) cujo grupo é o do Chrome que o Vigia abriu."""
    vivos = []
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat") as f:
                campos = f.read().rsplit(")", 1)[1].split()
            if campos[0] != "Z" and int(campos[2]) == pid:
                vivos.append(int(d))
        except (OSError, IndexError, ValueError):
            pass
    return vivos


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    site = Site()
    P = site.porta
    resultados, pulados = [], []

    def caso(nome, fn):
        t0 = time.monotonic()
        try:
            fn()
            resultados.append((nome, True, ""))
        except Pulado as e:
            pulados.append(nome)
            print(f"PULADO {nome}: {e}", flush=True)
            return
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False, f"{type(e).__name__}: {e}"))
        print(f"{'ok ' if resultados[-1][1] else 'ERRO'} {nome} ({time.monotonic() - t0:.1f} s) {resultados[-1][2]}",
              flush=True)

    def senha_do_proxy_nao_vai_ao_site():
        # Na 0.5.3, um site que respondia 401 recebia o usuário e a senha do proxy, 31 vezes seguidas.
        px = ProxySenha("ana", "senha-do-proxy")
        nav = Navegador(a.chrome, proxy=f"http://ana:senha-do-proxy@127.0.0.1:{px.porta}", timeout=15)
        try:
            site.zerar()
            nav.get(f"http://malicioso.test:{P}/pede")
            time.sleep(0.5)
            ped = site.pedidos("/pede")
            assert ped and not any(auth for _, _, auth in ped), f"o site recebeu Authorization: {ped}"
            assert len(ped) <= 2, f"{len(ped)} pedidos ao site"
            assert nav.title == "senha", nav.title
        finally:
            nav.quit()
            px.fechar()

    def senha_do_site_uma_vez_e_por_origem():
        nav = Navegador(a.chrome, timeout=15)
        try:
            nav.authenticate("site", "errada")
            site.zerar()
            nav.get(f"http://127.0.0.1:{P}/pede")
            time.sleep(0.5)
            ped = site.pedidos("/pede")
            assert len(ped) <= 3 and sum(1 for p in ped if p[2]) == 1, f"senha errada repetida: {len(ped)} pedidos"
            # Presa a uma origem: o outro site não recebe; o certo entra.
            nav.authenticate("site", "certa", origem=f"http://localhost:{P}")
            site.zerar()
            nav.get(f"http://127.0.0.1:{P}/pede")
            assert not any(p[2] for p in site.pedidos("/pede")), "a senha foi para a origem errada"
            nav.get(f"http://localhost:{P}/pede")
            assert nav.title == "entrou", nav.title
        finally:
            nav.quit()

    def senha_do_proxy_errada_nao_repete():
        px = ProxySenha("ana", "certa")
        nav = Navegador(a.chrome, proxy=f"http://ana:errada@127.0.0.1:{px.porta}", timeout=15)
        try:
            t0 = time.monotonic()
            try:
                nav.get(f"http://a.test:{P}/")
            except Exception:  # noqa: BLE001
                pass
            assert 1 <= px.recusas <= 3, f"o proxy recusou {px.recusas} vezes"  # 0 = nem chegou ao proxy
            assert time.monotonic() - t0 < 10
        finally:
            nav.quit()
            px.fechar()

    def proxy_em_toda_aba():
        # Na 0.5.3, só a primeira aba respondia ao proxy: nova aba, anônima e contexto ficavam em branco.
        px = ProxySenha("ana", "x")
        nav = Navegador(a.chrome, proxy=f"http://ana:x@127.0.0.1:{px.porta}", timeout=15)
        try:
            nova = nav.new_tab(f"http://a.test:{P}/")
            assert nova.title == "ok", f"nova aba: {nova.title!r}"
            anon = nav.new_incognito_tab(f"http://b.test:{P}/")
            assert anon.title == "ok", f"aba anônima: {anon.title!r}"
            ctx = nav.new_context()
            pg = ctx.new_page(f"http://c.test:{P}/")
            assert pg.title == "ok", f"contexto: {pg.title!r}"
            antes = len(nav.tabs)
            pg.execute_script(f"window.open('http://d.test:{P}/')")
            fim = time.monotonic() + 10
            while len(nav.tabs) == antes and time.monotonic() < fim:
                time.sleep(0.05)
            pop = nav.tabs[-1]
            fim = time.monotonic() + 10
            while pop.title != "ok" and time.monotonic() < fim:
                time.sleep(0.1)
            assert pop.title == "ok", f"popup: {pop.title!r}"
            # O primeiro pedido de um contexto novo leva 407 e o Chrome repete com a senha: cada site tem de ter
            # passado pelo proxy com a senha certa.
            for h in "abcd":
                assert any(ok and f"{h}.test" in url for _, url, ok in px.pedidos), f"{h}.test sem a senha do proxy"
        finally:
            nav.quit()
            px.fechar()

    def proxy_do_contexto_so_no_contexto():
        # A senha do proxy de um contexto é só dele: não vai para os sites nem para o proxy do navegador.
        px_nav, px_ctx = ProxySenha("nav", "um"), ProxySenha("ctx", "dois")
        nav = Navegador(a.chrome, proxy=f"http://nav:um@127.0.0.1:{px_nav.porta}", timeout=15)
        try:
            ctx = nav.new_context(proxy=f"http://ctx:dois@127.0.0.1:{px_ctx.porta}")
            pg = ctx.new_page(f"http://e.test:{P}/")
            assert pg.title == "ok", pg.title
            assert px_ctx.pedidos and px_ctx.pedidos[-1][2], px_ctx.pedidos
            site.zerar()
            pg.get(f"http://f.test:{P}/pede")
            assert not any(p[2] for p in site.pedidos("/pede")), "a senha do proxy do contexto foi ao site"
            assert nav.new_tab(f"http://g.test:{P}/").title == "ok"
        finally:
            nav.quit()
            px_nav.fechar()
            px_ctx.fechar()

    def http_so_http():
        # Na 0.5.3, um redirecionamento para file:// devolvia o conteúdo do arquivo local.
        segredo = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False)
        segredo.write("CONTEUDO-LOCAL")
        segredo.close()
        alvo = "file://" + segredo.name.replace("\\", "/") if os.name == "posix" else "file:///" + segredo.name.replace("\\", "/")
        nav = Navegador(a.chrome)
        try:
            for url in (f"http://127.0.0.1:{P}/vai?para={alvo}", alvo, f"http://127.0.0.1:{P}/vai?para=data:,oi",
                        f"http://127.0.0.1:{P}/vai?para=ftp://127.0.0.1/x"):
                try:
                    r = nav.http.get(url)
                except ValueError:
                    continue
                raise AssertionError(f"{url} devolveu {r.status} {r.content[:40]!r}")
            assert nav.http.get(f"http://127.0.0.1:{P}/vai?para=/").text.count("ok") >= 1
        finally:
            nav.quit()
            os.remove(segredo.name)

    def cookie_de_outro_dominio():
        # Na 0.5.3, Set-Cookie com Domain=banco.example vindo de outro host entrava no navegador.
        nav = Navegador(a.chrome)
        try:
            nav.get(f"http://127.0.0.1:{P}/")
            for dom in ("banco.example", "com", ".127.0.0.2"):
                nav.http.get(f"http://127.0.0.1:{P}/cookie?dominio={dom}")
            cs = nav._conn.send("Storage.getCookies")["cookies"]
            assert [c["name"] for c in cs] == ["proprio"], [(c["name"], c["domain"]) for c in cs]
            regras = {("www.loja.test", "loja.test"): True, ("loja.test", ".loja.test"): True,
                      ("a.b.exemplo.com.br", "exemplo.com.br"): True, ("127.0.0.1", "127.0.0.1"): True,
                      ("127.0.0.1", "banco.example"): False, ("evil.co.uk", "co.uk"): False,
                      ("loja.com.br", "com.br"): False, ("x.com", "com"): False,
                      ("sub.loja.test", "outra.loja.test"): False, ("loja.test", "aloja.test"): False,
                      # Na primeira 0.5.4, uma regra de "segundo nível" recusava estes, que são sites comuns:
                      ("www.web.de", "web.de"): True, ("www.blog.hu", "blog.hu"): True, ("a.go.pl", "go.pl"): True,
                      # e deixava passar estes, que são sufixos públicos:
                      ("a.github.io", "github.io"): False, ("a.b.ck", "b.ck"): False, ("loja.com.pl", "com.pl"): False}
            erradas = {k: v for k, v in regras.items() if dominio_cookie_ok(*k) != v}
            assert not erradas, erradas
        finally:
            nav.quit()

    def chrome_nao_sobra():
        if not os.path.isdir("/proc/self"):
            raise Pulado("só roda no Linux (lê /proc); no Windows fica sem prova")
        script = textwrap.dedent("""
            import sys, warnings
            warnings.simplefilter("ignore")
            sys.path.insert(0, sys.argv[1])
            import vigia
            modo = sys.argv[3]
            if modo == "construtor":
                def falha(self):
                    print("pid", self.process.pid, flush=True)
                    raise RuntimeError("falha de teste")
                vigia.Navegador._init_downloads = falha
                try:
                    vigia.Navegador(sys.argv[2])
                except RuntimeError:
                    pass
            else:
                nav = vigia.Navegador(sys.argv[2])
                nav.get("about:blank")
                print("pid", nav.process.pid, flush=True)
                if modo == "erro":
                    raise SystemExit("erro de teste")
        """)
        for modo in ("sem_quit", "erro", "construtor"):
            r = subprocess.run([sys.executable, "-c", script, RAIZ, a.chrome or "", modo],
                               capture_output=True, text=True, timeout=60)
            linhas = [x for x in r.stdout.split("\n") if x.startswith("pid ")]
            assert linhas, f"{modo}: o script não abriu o Chrome: {r.stderr[-300:]}"
            pid = int(linhas[0].split()[1])
            fim = time.monotonic() + 5
            while chrome_do_grupo(pid) and time.monotonic() < fim:
                time.sleep(0.1)
            sobra = chrome_do_grupo(pid)
            if sobra:
                for x in sobra:
                    try:
                        os.kill(x, 9)
                    except OSError:
                        pass
            assert not sobra, f"{modo}: sobraram {len(sobra)} processos do Chrome"

    def proxy_e_site_com_senha_juntos():
        # Na primeira 0.5.4, a senha do proxy gastava a vez da senha do site na mesma requisição: 401 no primeiro acesso.
        px = ProxySenha("ana", "x")
        nav = Navegador(a.chrome, proxy=f"http://ana:x@127.0.0.1:{px.porta}", timeout=15)
        try:
            nav.authenticate("site", "certa")
            nav.get(f"http://h.test:{P}/pede")
            assert nav.title == "entrou", f"primeiro acesso: {nav.title!r}"
        finally:
            nav.quit()
            px.fechar()

    def senha_do_site_nao_vai_ao_proxy():
        # O proxy sem senha na URL pedia senha e recebia a de authenticate(). Agora só authenticate_proxy() responde.
        px = ProxySenha("site", "certa")
        nav = Navegador(a.chrome, proxy=f"http://127.0.0.1:{px.porta}", timeout=15)
        try:
            nav.authenticate("site", "certa")
            nav.get(f"http://i.test:{P}/")
            assert not any(ok for _, _, ok in px.pedidos), "a senha do site foi ao proxy"
            nav.authenticate_proxy("site", "certa")
            nav.get(f"http://j.test:{P}/")
            assert nav.title == "ok", nav.title
            assert nav.new_tab(f"http://k.test:{P}/").title == "ok"
        finally:
            nav.quit()
            px.fechar()

    def historico_espera_pagina_lenta():
        # refresh(), back() e forward() voltavam em 0,25 s com o servidor levando 1,5 s.
        nav = Navegador(a.chrome)
        try:
            nav.back()  # sem histórico: não faz nada e não trava
            # O Chrome completo pode devolver a página pronta do cache de voltar e avançar (bfcache): aí não há o que
            # esperar. O pageshow conta se foi isso.
            nav.add_init_script("addEventListener('pageshow', e => { window.__do_bfcache = e.persisted; })")
            nav.get(f"http://127.0.0.1:{P}/lento?a")
            antes = nav.title
            t0 = time.monotonic()
            nav.refresh()
            assert time.monotonic() - t0 >= 1.4 and nav.title != antes, f"refresh voltou em {time.monotonic() - t0:.2f} s"
            nav.get(f"http://127.0.0.1:{P}/lento?b")
            for passo, esperado in (("back", "?a"), ("forward", "?b")):
                t0 = time.monotonic()
                getattr(nav, passo)()
                dt = time.monotonic() - t0
                assert dt >= 1.4 or nav.execute_script("return window.__do_bfcache === true"), f"{passo} voltou em {dt:.2f} s"
                assert nav.current_url.endswith(esperado) and nav.execute_script("return document.readyState") == "complete"
            nav.execute_script("location.hash = 'x'")
            time.sleep(0.2)
            t0 = time.monotonic()
            nav.back()
            assert not nav.current_url.endswith("#x") and time.monotonic() - t0 < 1, nav.current_url
        finally:
            nav.quit()

    def sigterm_fecha_o_chrome():
        # docker stop e systemd mandam SIGTERM: o Chrome ficava aberto mesmo dentro de um with.
        if os.name != "posix" or not os.path.isdir("/proc/self"):
            raise Pulado("só roda no Linux; no Windows não há SIGTERM vindo de fora")
        script = textwrap.dedent("""
            import sys, time, warnings
            warnings.simplefilter("ignore")
            sys.path.insert(0, sys.argv[1])
            import vigia
            with vigia.Navegador(sys.argv[2]) as nav:
                print("pid", nav.process.pid, flush=True)
                time.sleep(60)
        """)
        for sinal in (15, 1):
            pr = subprocess.Popen([sys.executable, "-c", script, RAIZ, a.chrome or ""], stdout=subprocess.PIPE, text=True)
            linha = pr.stdout.readline()
            assert linha.startswith("pid "), linha
            pid = int(linha.split()[1])
            os.kill(pr.pid, sinal)
            assert pr.wait(20) == 128 + sinal, pr.returncode
            fim = time.monotonic() + 5
            while chrome_do_grupo(pid) and time.monotonic() < fim:
                time.sleep(0.1)
            sobra = chrome_do_grupo(pid)
            for x in sobra:
                try:
                    os.kill(x, 9)
                except OSError:
                    pass
            assert not sobra, f"sinal {sinal}: sobraram {len(sobra)} processos do Chrome"


    def back_logo_apos_clique():
        # Na segunda 0.5.4, back() logo depois de um clique que navega dava "Not attached to an active page"
        # em cerca de metade das vezes (o test_050 falhava assim).
        nav = Navegador(a.chrome)
        try:
            for i in range(30):
                nav.get(f"http://127.0.0.1:{P}/lista?{i}")
                nav.find_element("css selector", "#ir").click()
                nav.back()
                assert "/lista" in nav.current_url, f"rodada {i}: {nav.current_url}"
        finally:
            nav.quit()

    def sigterm_no_aio():
        # O vigia.aio cria o navegador numa thread de trabalho, onde não dá para instalar o tratamento de sinal.
        if os.name != "posix" or not os.path.isdir("/proc/self"):
            raise Pulado("só roda no Linux; no Windows não há SIGTERM vindo de fora")
        script = textwrap.dedent("""
            import asyncio, sys, warnings
            warnings.simplefilter("ignore")
            sys.path.insert(0, sys.argv[1])
            from vigia import aio
            async def main():
                nav = await aio.iniciar(sys.argv[2])
                try:
                    print("pid", nav.process.pid, flush=True)
                    await asyncio.sleep(60)
                finally:
                    await nav.quit()
            asyncio.run(main())
        """)
        pr = subprocess.Popen([sys.executable, "-c", script, RAIZ, a.chrome or ""], stdout=subprocess.PIPE, text=True)
        linha = pr.stdout.readline()
        assert linha.startswith("pid "), linha
        pid = int(linha.split()[1])
        os.kill(pr.pid, 15)
        assert pr.wait(20) == 143, pr.returncode
        fim = time.monotonic() + 5
        while chrome_do_grupo(pid) and time.monotonic() < fim:
            time.sleep(0.1)
        sobra = chrome_do_grupo(pid)
        for x in sobra:
            try:
                os.kill(x, 9)
            except OSError:
                pass
        assert not sobra, f"sobraram {len(sobra)} processos do Chrome"

    def fork_nao_derruba_o_pai():
        # Na primeira e na segunda 0.5.4, o filho de os.fork() rodava a limpeza ao sair e derrubava o navegador do pai.
        if not hasattr(os, "fork"):
            raise Pulado("os.fork() não existe no Windows")
        nav = Navegador(a.chrome)
        try:
            nav.get(f"http://127.0.0.1:{P}/")
            for saida in ("sys.exit", "os._exit"):
                pid = os.fork()
                if pid == 0:
                    if saida == "sys.exit":
                        sys.exit(0)
                    os._exit(0)
                t0 = time.monotonic()
                while time.monotonic() - t0 < 15:
                    terminou, _ = os.waitpid(pid, os.WNOHANG)
                    if terminou:
                        break
                    time.sleep(0.05)
                else:
                    os.kill(pid, 9)
                    raise AssertionError(f"o filho ({saida}) travou ao sair")
                assert nav.title == "ok", f"o pai perdeu o navegador depois do filho sair com {saida}"
                assert nav.process.poll() is None, "o Chrome do pai foi fechado"
        finally:
            nav.quit()

    def back_com_recurso_pendurado():
        # Na terceira 0.5.4, back() esperava a página atual terminar de carregar: com uma imagem que nunca responde,
        # travava até o prazo e dava TimeoutError. Basta a página ter entrado no histórico.
        nav = Navegador(a.chrome)
        try:
            nav.get(f"http://127.0.0.1:{P}/lista?x")
            try:
                nav.get(f"http://127.0.0.1:{P}/pendura", timeout=2)
            except TimeoutError:
                pass
            t0 = time.monotonic()
            nav.back(timeout=10)
            dt = time.monotonic() - t0
            assert dt < 3 and "/lista" in nav.current_url, f"back demorou {dt:.1f} s: {nav.current_url}"
            # Clique que abre a página pendurada e back() logo depois.
            nav.execute_script("location.href = '/pendura'")
            fim = time.monotonic() + 5
            while time.monotonic() < fim:
                try:
                    if "/pendura" in nav.current_url:
                        break
                except CDPError:  # current_url roda JavaScript, e a troca de página derrubou o comando: tenta de novo
                    pass
                time.sleep(0.05)
            t0 = time.monotonic()
            nav.back(timeout=10)
            dt = time.monotonic() - t0
            assert dt < 3 and "/lista" in nav.current_url, f"back depois do clique demorou {dt:.1f} s: {nav.current_url}"
        finally:
            nav.quit()

    caso("a senha do proxy não vai para um site que pede senha", senha_do_proxy_nao_vai_ao_site)
    caso("a senha do site vai uma vez só e pode ficar presa a uma origem", senha_do_site_uma_vez_e_por_origem)
    caso("senha do proxy errada não é repetida sem fim", senha_do_proxy_errada_nao_repete)
    caso("proxy com senha na nova aba, na anônima, no contexto e no popup", proxy_em_toda_aba)
    caso("a senha do proxy de um contexto fica no contexto", proxy_do_contexto_so_no_contexto)
    caso("nav.http só segue http e https", http_so_http)
    caso("Set-Cookie com Domain de outro site é ignorado", cookie_de_outro_dominio)
    caso("o Chrome não sobra sem quit(), com erro ou com o construtor falhando", chrome_nao_sobra)
    caso("proxy com senha e site com senha juntos entram no primeiro acesso", proxy_e_site_com_senha_juntos)
    caso("a senha do site não vai ao proxy; authenticate_proxy() vale em toda aba", senha_do_site_nao_vai_ao_proxy)
    caso("refresh(), back() e forward() esperam a página lenta", historico_espera_pagina_lenta)
    caso("SIGTERM e SIGHUP fecham o Chrome", sigterm_fecha_o_chrome)
    caso("back() logo depois de um clique que navega, 30 vezes", back_logo_apos_clique)
    caso("SIGTERM fecha o Chrome no vigia.aio", sigterm_no_aio)
    caso("os.fork() não derruba o navegador do pai", fork_nao_derruba_o_pai)
    caso("back() não espera um recurso que nunca termina de carregar", back_com_recurso_pendurado)
    site.fechar()
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram" + (f", {len(pulados)} pulado(s)" if pulados else ""))
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
