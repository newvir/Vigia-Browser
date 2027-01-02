#!/usr/bin/env python3
"""Testes do gravador (vigia-gravar) da 0.6.0. Cada caso usa uma página com o gravador ligado, roda o script gerado
em outro processo e confere no servidor (ou na página) que ele fez a mesma coisa.

    python tests/test_060_gravador.py --chrome CAMINHO_DO_chrome-headless-shell [--chrome-completo CAMINHO_DO_chrome]

Com --chrome-completo testa também o comando vigia-gravar numa janela (no Linux sem tela, usa o Xvfb se existir).
"""
import argparse, ast, http.server, os, shutil, signal, subprocess, sys, tempfile, threading, time, urllib.parse, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.join(AQUI, "..")
sys.path.insert(0, RAIZ)
from vigia import By, Keys, Navegador  # noqa: E402
from vigia.gravar import Gravador  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)

DIZ = "<script>const diz=s=>navigator.sendBeacon('/diz',String(s))</script>"
PAGINAS = {
    "/login": "<form action=/entrou method=post><input name=usuario><input type=password name=senha id=s>"
              "<button type=button id=olho onclick=\"s.type=s.type=='text'?'password':'text'\">ver</button>"
              "<button id=ok>Entrar</button></form>",
    "/texto": DIZ + "<meta name=description content=x><textarea name=description></textarea>"
              "<button onclick=\"diz(document.querySelector('textarea').value)\">L'eau d\\x \"ok\"</button>"
              "<button id=b onclick=\"diz(document.querySelector('textarea').value)\">b</button>",
    "/rotulo": DIZ + "<label id=l><span>Aceito</span><input type=checkbox id=c style='display:none' onchange='diz(c.checked)'></label>"
               "<label id=l2>Visível<input type=checkbox id=c2 onchange='diz(c2.checked)'></label>",
    "/envia": "<form action=/recebe><input name=q><button>Buscar</button></form>",
    "/recebe": "<input name=q><a href=/fim>Fim</a>",
    "/fora": DIZ + "<button onclick=\"diz('fora')\">Ok</button><iframe name=dentro src=/dentro></iframe>",
    "/dentro": DIZ + "<button onclick=\"diz('dentro '+t.value)\">Ok</button><input id=t>",
    "/popup": DIZ + "<a href=/janela target=_blank>Abrir</a><button onclick=\"diz('principal')\">Ok</button>",
    "/janela": DIZ + "<button onclick=\"diz('janela')\">Ok</button>",
    "/sombra": DIZ + "<x-a></x-a><script>const r=document.querySelector('x-a').attachShadow({mode:'open'});"
               "r.innerHTML='<div><button>um</button></div><div><button>dois</button><input></div>';"
               "r.querySelectorAll('button').forEach(b=>b.onclick=()=>diz(b.textContent+r.querySelector('input').value))</script>",
    "/posicao": DIZ + "<section><div><p onclick=\"diz('errado')\">.</p></div></section><div><p onclick=\"diz('certo')\">.</p></div>",
    "/campos": DIZ + "<input type=date id=d><input type=range id=r><div id=e contenteditable>x</div>"
               "<select multiple id=m><option>a<option>b<option>c</select>"
               "<button onclick=\"diz([d.value,r.value,e.innerText.trim(),[...m.selectedOptions].map(o=>o.value)].join('|'))\">Ok</button>",
    "/dialogo": DIZ + "<button onclick=\"diz(prompt('nome?'))\">Ok</button>",
    "/demora": DIZ + "<button onclick=\"setTimeout(()=>{b.hidden=false},700)\">Abrir</button>"
               "<button id=b hidden onclick=\"diz('apareceu')\">Novo</button>",
    "/programa": DIZ + "<button onclick='c.click()'>Ok</button><button id=c onclick=\"diz('uma vez')\">x</button>",
    "/chat": DIZ + "<textarea id=t onkeydown=\"if(event.key=='Enter'){event.preventDefault();diz(t.value);t.value=''}\"></textarea>",
    "/calendario": DIZ + "<input id=d readonly onclick='p.hidden=false'><button id=p hidden onclick=\"diz('dia')\">5</button>",
}


class Site:
    def __init__(self):
        dono = self
        self.vistos = []

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _responder(self):
                corpo = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode()
                u = urllib.parse.urlsplit(self.path)
                if u.path != "/favicon.ico":
                    dono.vistos.append((u.path + ("?" + u.query if u.query else ""), corpo))
                if u.path == "/recebe":
                    time.sleep(0.8)  # mais que o tempo que wait_load() espera a navegação começar
                html = ("<!doctype html><meta charset=utf-8><title>%s</title>%s" % (u.path, PAGINAS.get(u.path, ""))).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
            do_GET = do_POST = _responder
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def ditos(self):
        return [c for p, c in self.vistos if p == "/diz"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    ap.add_argument("--chrome-completo")
    a = ap.parse_args()
    site, tmp, resultados, pulados = Site(), tempfile.mkdtemp(), [], []
    saida = os.path.join(tmp, "gravado.py")

    def caso(nome, fn):
        t0 = time.perf_counter()
        try:
            r = fn()
            if r == "pulado":
                pulados.append(nome)
                return print(f"PULADO {nome}")
            ok, erro = True, ""
        except Exception as e:  # noqa: BLE001
            ok, erro = False, f"{type(e).__name__}: {e}"[:900]
        resultados.append((nome, ok))
        print(f"{'ok  ' if ok else 'FALHOU'} {nome} ({time.perf_counter() - t0:.1f} s) {erro}", flush=True)

    def gravar(pagina, usar):
        """Usa a página com o gravador ligado e devolve o código gerado."""
        if os.path.exists(saida):
            os.remove(saida)
        with Navegador(a.chrome) as nav:
            g = Gravador(nav, saida)
            g.iniciar(site.url + pagina)
            usar(nav, lambda css: nav.find_element(By.CSS_SELECTOR, css, timeout=5))
            time.sleep(0.8)
            getattr(g, "parar", lambda: None)()
        with open(saida, encoding="utf-8") as f:
            codigo = f.read()
        ast.parse(codigo)
        if os.environ.get("VER_CODIGO"):
            print(codigo)
        return codigo

    def rodar(codigo, **env):
        """Roda o script gerado do jeito que saiu, sem nada no fim, e devolve o que o servidor recebeu."""
        with open(saida, "w", encoding="utf-8") as f:
            f.write(codigo)
        site.vistos.clear()
        amb = dict(os.environ, PYTHONPATH=RAIZ, **env)
        if a.chrome:
            amb["VIGIA_CHROME"] = a.chrome
        r = subprocess.run([sys.executable, "-W", "ignore", saida], capture_output=True, text=True, env=amb, timeout=90)
        assert r.returncode == 0, f"o script falhou: {r.stderr[-400:]}\n{codigo}"
        return site.vistos

    def senha():
        def usar(nav, el):
            el("[name=usuario]").send_keys("ana")
            el("#s").send_keys("segr3do!")
            el("#olho").click()  # mostrar a senha troca o campo para type=text
            el("#s").send_keys("X")
            el("#s").send_keys(Keys.ENTER)
            nav.wait_for_url("*entrou*")
        codigo = gravar("/login", usar)
        assert "segr3do" not in codigo and 'os.environ["VIGIA_SENHA"]' in codigo and "'ana'" in codigo, codigo
        posts = [c for p, c in rodar(codigo, VIGIA_SENHA="outra") if p == "/entrou"]
        assert posts == ["usuario=ana&senha=outra"], (posts, codigo)

    def senha_na_url():
        with Navegador(a.chrome) as nav:
            g = Gravador(nav, saida)
            g.iniciar(site.url.replace("//", "//ana:segr3do@") + "/fim")
            getattr(g, "parar", lambda: None)()
            assert "segr3do" not in g.codigo() and "os.environ" in g.codigo(), g.codigo()
            ast.parse(g.codigo())

    def escape():
        texto = "aspas ' \" barra \\ \n''') + __import__('os').system('x') # \u2028 ção 🎉 {0} %s"

        def usar(nav, el):
            el("textarea").click()
            nav.current_tab._send("Input.insertText", {"text": texto})
            el("button").click()
        codigo = gravar("/texto", usar)
        arvore = ast.parse(codigo)
        assert not any(isinstance(n, ast.Name) and n.id == "__import__" for n in ast.walk(arvore)), codigo
        rodar(codigo)
        assert site.ditos() == [texto], (site.ditos(), codigo)

    def rotulo():
        codigo = gravar("/rotulo", lambda nav, el: (el("#l span").click(), el("#l2").click()))
        rodar(codigo)
        assert sorted(site.ditos()) == ["true", "true"], (site.ditos(), codigo)

    def enter_uma_vez():
        def usar(nav, el):
            el("[name=q]").send_keys("tenis", Keys.ENTER)
            nav.wait_for_url("*recebe*")
        codigo = gravar("/envia", usar)
        assert ".click()" not in codigo, codigo
        v = [p for p, _ in rodar(codigo)]
        assert v == ["/envia", "/recebe?q=tenis"], (v, codigo)

    def clique_final_e_mesmo_texto():
        """O último clique envia o formulário (o script não pode fechar o Chrome antes) e a página seguinte, lenta,
        tem um campo de mesmo nome onde se digita o mesmo texto."""
        def usar(nav, el):
            el("[name=q]").send_keys("tenis")
            el("button").click()
            nav.wait_for_url("*recebe*")
            el("[name=q]").send_keys("tenis")
            el("a").click()
            nav.wait_for_url("*fim*")
        codigo = gravar("/envia", usar)
        assert codigo.count("fill('tenis')") == 2, codigo
        v = [p for p, _ in rodar(codigo)]
        assert v == ["/envia", "/recebe?q=tenis", "/fim"], (v, codigo)

    def iframe():
        def usar(nav, el):
            f = nav.frame(el("iframe"))
            f.find_element(By.ID, "t").send_keys("oi")
            f.find_element(By.CSS_SELECTOR, "button").click()
            el("button").click()
        codigo = gravar("/fora", usar)
        rodar(codigo)
        assert sorted(site.ditos()) == ["dentro oi", "fora"], (site.ditos(), codigo)

    def aba_nova():
        def usar(nav, el):
            with nav.expect_page() as info:
                el("a").click()
            info.value.find_element(By.CSS_SELECTOR, "button", timeout=5).click()
            time.sleep(0.5)
            el("button").click()
        codigo = gravar("/popup", usar)
        assert "expect_page()" in codigo, codigo
        rodar(codigo)
        assert sorted(site.ditos()) == ["janela", "principal"], (site.ditos(), codigo)

    def sombra():
        def usar(nav, el):
            nav.locator("input").press_sequentially("!")
            nav.get_by_text("dois").click()
        codigo = gravar("/sombra", usar)
        rodar(codigo)
        assert site.ditos() == ["dois!"], (site.ditos(), codigo)

    def posicao():
        codigo = gravar("/posicao", lambda nav, el: el("body > div > p").click())
        rodar(codigo)
        assert site.ditos() == ["certo"], (site.ditos(), codigo)

    def campos():
        def usar(nav, el):
            nav.locator("#d").fill("2026-02-03")
            nav.execute_script("r.value=70;r.dispatchEvent(new Event('input',{bubbles:true}))")
            el("#e").send_keys("nota ")
            nav.execute_script("m.options[0].selected=m.options[2].selected=true;m.dispatchEvent(new Event('change',{bubbles:true}))")
            el("button").click()
        codigo = gravar("/campos", usar)
        esperado = site.ditos()[-1:]
        rodar(codigo)
        assert site.ditos() == esperado and esperado[0].startswith("2026-02-03|70|") and "nota" in esperado[0] \
            and esperado[0].endswith("|a,c"), (esperado, site.ditos(), codigo)

    def dialogo():
        def usar(nav, el):
            el("button").click()
            nav.wait_alert()
            nav.accept_alert("Zé")
        codigo = gravar("/dialogo", usar)
        rodar(codigo)
        assert site.ditos() == ["Zé"], (site.ditos(), codigo)

    def espera_aparecer():
        codigo = gravar("/demora", lambda nav, el: (el("button").click(), time.sleep(1), el("#b").click()))
        rodar(codigo)
        assert site.ditos() == ["apareceu"], (site.ditos(), codigo)

    def clique_do_site():
        codigo = gravar("/programa", lambda nav, el: el("button").click())
        rodar(codigo)
        assert site.ditos() == ["uma vez"], (site.ditos(), codigo)

    def chat_e_calendario():
        codigo = gravar("/chat", lambda nav, el: el("textarea").send_keys("oi", Keys.ENTER))
        rodar(codigo)
        assert site.ditos() == ["oi"], (site.ditos(), codigo)
        codigo = gravar("/calendario", lambda nav, el: (el("#d").click(), el("#p").click()))
        rodar(codigo)
        assert site.ditos() == ["dia"], (site.ditos(), codigo)

    def endereco_e_voltar():
        def usar(nav, el):
            nav.get(site.url + "/recebe")  # para o Chrome, é como digitar na barra de endereço
            time.sleep(1.2)
            nav.back()
        codigo = gravar("/envia", usar)
        rodar(codigo)
        assert ".back()" in codigo and "/recebe" in [p for p, _ in site.vistos], (site.vistos, codigo)

    def aba_do_usuario():
        """Ctrl+T, um endereço digitado e um clique duplo nela."""
        def usar(nav, el):
            nav._conn.send("Target.createTarget", {"url": site.url + "/janela"})
            fim = time.monotonic() + 5
            while len(nav.tabs) < 2 and time.monotonic() < fim:
                time.sleep(0.05)
            assert len(nav.tabs) == 2, "a aba aberta pelo usuário não foi gravada"
            time.sleep(0.5)
            nav.tabs[1].find_element(By.CSS_SELECTOR, "button", timeout=5).double_click()
        codigo = gravar("/fim", usar)
        assert ".double_click()" in codigo, codigo
        rodar(codigo)
        assert site.ditos() == ["janela", "janela"], (site.ditos(), codigo)

    def pagina_nao_forja():
        def usar(nav, el):
            nav.execute_script("for(const k of Object.getOwnPropertyNames(window)) if(/sl_|vigia/i.test(k)) try{"
                               "window[k]({acao:'upload',sel:['id','x'],valor:['/etc/passwd']})}catch(e){}")
            el("button").click()
        codigo = gravar("/programa", usar)
        assert "passwd" not in codigo, codigo

    def comando():
        if not a.chrome_completo:
            return "pulado"
        xvfb, env = None, dict(os.environ, PYTHONPATH=RAIZ, PYTHONIOENCODING="utf-8")
        if sys.platform.startswith("linux") and not env.get("DISPLAY"):
            if not shutil.which("Xvfb"):
                return "pulado"
            r, w = os.pipe()
            xvfb = subprocess.Popen(["Xvfb", "-displayfd", str(w), "-screen", "0", "1366x768x24"], pass_fds=(w,),
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            env["DISPLAY"] = ":" + os.read(r, 20).decode().strip()
        base = [sys.executable, "-W", "ignore", "-m", "vigia.gravar"]
        try:
            ruim = subprocess.run(base + [site.url, "--saida", os.path.join(tmp, "nao", "existe.py"), "--chrome",
                                          a.chrome_completo], env=env, capture_output=True, text=True, timeout=60)
            assert ruim.returncode == 2 and "Traceback" not in ruim.stderr, ruim.stderr[-300:]
            with open(saida, "w") as f:
                f.write("# revisado\n")
            # No Windows não dá para mandar Ctrl+C só para um processo: lá, uma linha na entrada faz o mesmo por dentro.
            win = os.name == "nt"
            if win:
                base = [sys.executable, "-W", "ignore", "-c", "import sys, threading, _thread\n"
                        "threading.Thread(target=lambda: (sys.stdin.readline(), _thread.interrupt_main()), daemon=True).start()\n"
                        "from vigia.gravar import main\nsys.exit(main())"]
            p = subprocess.Popen(base + [site.url.split("//")[1] + "/fim", "--saida", saida, "--chrome", a.chrome_completo],
                                 env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                 encoding="utf-8")
            linhas = []
            threading.Thread(target=lambda: linhas.extend(iter(p.stdout.readline, "")), daemon=True).start()
            fim = time.monotonic() + 60
            while not any("Gravando em" in l for l in linhas) and time.monotonic() < fim and p.poll() is None:
                time.sleep(0.1)
            if win:
                p.stdin.write("\n")
                p.stdin.flush()
            else:
                p.send_signal(signal.SIGINT)
            assert p.wait(30) == 0, "".join(linhas)
            time.sleep(0.2)
            assert any("Pronto: 1 passos" in l for l in linhas), "".join(linhas)
            with open(saida, encoding="utf-8") as f, open(saida + ".bak") as velho:
                assert site.url + "/fim" in f.read() and velho.read() == "# revisado\n"
        finally:
            if xvfb:
                xvfb.terminate()

    def fechar_a_janela():
        with Navegador(a.chrome) as nav:
            g = Gravador(nav, saida)
            g.iniciar(site.url + "/fim")
            assert g.gravando()
            nav._conn.send("Target.closeTarget", {"targetId": nav.current_tab.target_id})
            time.sleep(1)  # o Navegador abre uma aba em branco no lugar: ela não conta
            assert not g.gravando()
            g.parar()

    caso("a senha não vai para o script, nem com 'mostrar senha'", senha)
    caso("a senha na URL também não", senha_na_url)
    caso("texto da página não quebra nem injeta código; <meta name> igual ao campo", escape)
    caso("clique no rótulo marca a caixa uma vez só, mesmo escondida", rotulo)
    caso("Enter num formulário com botão envia uma vez só", enter_uma_vez)
    caso("o último clique termina de enviar; mesmo texto na página seguinte", clique_final_e_mesmo_texto)
    caso("ações dentro de iframe", iframe)
    caso("popup e volta para a aba principal", aba_nova)
    caso("shadow DOM", sombra)
    caso("o caminho CSS não pega outro elemento igual", posicao)
    caso("data, range, contenteditable e <select multiple>", campos)
    caso("prompt()", dialogo)
    caso("espera o elemento ficar visível", espera_aparecer)
    caso("o el.click() do próprio site não é gravado", clique_do_site)
    caso("Enter que envia num textarea; clique que abre um calendário", chat_e_calendario)
    caso("barra de endereço e botão Voltar", endereco_e_voltar)
    caso("aba aberta pelo usuário (Ctrl+T) e clique duplo", aba_do_usuario)
    caso("a página não consegue forjar passos", pagina_nao_forja)
    caso("fechar a última aba termina a gravação", fechar_a_janela)
    caso("vigia-gravar: Ctrl+C, --saida ruim e cópia .bak", comando)
    site.srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram" + (f", {len(pulados)} pulado(s)" if pulados else ""))
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
