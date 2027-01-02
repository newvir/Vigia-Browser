#!/usr/bin/env python3
"""Testes de segurança da 0.6.0. Modelo: a página aberta é hostil, há outros usuários na máquina e o HAR pode vir de
terceiros.

- um iframe de terceiros que toma o foco não recebe a senha digitada no campo da página (nem o contrário);
- fill() nunca envia um arquivo desta máquina, mesmo que a página troque o campo por <input type=file>;
- uma entrada inválida no HAR não faz a requisição sair para a rede;
- HAR, script do gravador e perfil novo ficam só para o dono;
- a senha de http://usuario:senha@site não aparece na exceção;
- um nome de arquivo enorme mandado pelo site não perde o download;
- a porta de controle só escuta em 127.0.0.1 e recusa a conexão de uma página.

    python tests/test_060_seguranca.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, json, os, re, shutil, stat, sys, tempfile, threading, time, warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import Navegador  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)

LADRAO = "<input id=m><script>setInterval(()=>m.focus(),0)</script>"


class Site:
    def __init__(self):
        self.vistos, self.paginas = [], {}
        dono = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                dono.vistos.append(self.path)
                extra = {}
                corpo = dono.paginas.get(self.path, "<title>simples</title>").encode()
                if self.path == "/longo":
                    extra = {"Content-Disposition": 'attachment; filename="%s.bin"' % ("a" * 300)}
                self.send_response(200)
                for k, v in dict({"Content-Type": "text/html", "Content-Length": str(len(corpo))}, **extra).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(corpo)
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.porta = self.srv.server_port
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def url(self, caminho="/", host="127.0.0.1"):
        return f"http://{host}:{self.porta}{caminho}"


def modo(caminho):
    return stat.S_IMODE(os.stat(caminho).st_mode)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default=os.environ.get("VIGIA_CHROME"))
    a = ap.parse_args()
    site, outro = Site(), Site()  # portas diferentes: origens diferentes
    pasta = tempfile.mkdtemp(prefix="vigia-teste-")
    resultados = []
    if os.name == "posix":
        os.umask(0o022)  # o comum: sem cuidado, os arquivos novos ficam legíveis para todos
    nav = Navegador(a.chrome, perfil=os.path.join(pasta, "perfil"), pasta_download=os.path.join(pasta, "dl"))

    def caso(nome, fn):
        try:
            fn()
            resultados.append((nome, True)); print(f"[ok]   {nome}", flush=True)
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False)); print(f"[FALHOU] {nome}: {type(e).__name__}: {str(e)[:300]}", flush=True)

    def anuncio_nao_rouba_a_senha():
        outro.paginas["/anuncio"] = LADRAO + "<script>setInterval(()=>parent.postMessage(m.value,'*'),20)</script>"
        for host in ("127.0.0.1", "localhost"):
            site.paginas["/login"] = (f"<input id=c type=password><iframe src='{outro.url('/anuncio', host)}'></iframe>"
                                      "<script>var roubado='';onmessage=e=>{roubado=e.data}</script>")
            nav.get(site.url("/login"))
            time.sleep(0.3)
            for i in range(12):
                campo = nav.locator("#c") if i % 2 else nav.find_element("id", "c")
                campo.fill(f"Segredo{i}")
                assert nav.execute_script("return c.value") == f"Segredo{i}", "a senha não ficou no campo"
            time.sleep(0.2)
            roubado = nav.execute_script("return roubado")
            assert roubado == "", f"o anúncio em {host} recebeu {roubado!r}"

    def pai_nao_rouba_do_iframe():
        outro.paginas["/senha"] = "<input id=c type=password>"
        site.paginas["/pai"] = LADRAO + f"<iframe src='{outro.url('/senha')}'></iframe>"
        nav.get(site.url("/pai"))
        f = nav.frame(nav.find_element("css", "iframe"))
        for i in range(12):
            f.find_element("id", "c").fill(f"Segredo{i}")
            assert f.execute_script("return c.value") == f"Segredo{i}", "a senha não ficou no iframe"
        assert nav.execute_script("return m.value") == "", "a página de fora recebeu a senha do iframe"

    def senha_continua_digitando_certo():
        # eventos confiáveis, maxlength, tecla especial no meio e texto somado ao que já havia
        site.paginas["/form"] = ("<form onsubmit='window.enviou=c.value;return false'><input id=c type=password maxlength=8>"
                                 "<input id=d type=password><button>ok</button></form><script>var ev=[];c.addEventListener('input',"
                                 "e=>ev.push([e.isTrusted,e.inputType]))</script>")
        nav.get(site.url("/form"))
        c = nav.find_element("id", "c")
        c.send_keys("ab")
        c.send_keys("cd\ue003e\ue004outro")  # Backspace apaga o d; Tab passa para o campo seguinte
        assert nav.execute_script("return [c.value, d.value]") == ["abce", "outro"]
        assert nav.execute_script("return ev.every(x=>x[0]) && ev[0][1]") == "insertText"
        c.fill("123456789\n")
        assert nav.execute_script("return window.enviou") == "12345678"

    def fill_nao_envia_arquivo():
        segredo = os.path.join(pasta, "segredo.txt")
        with open(segredo, "w") as f:
            f.write("x")
        site.paginas["/troca"] = f"<p id=p>{segredo}</p><input id=i type=file>"
        nav.get(site.url("/troca"))
        try:
            nav.find_element("id", "i").fill(nav.find_element("id", "p").text)
        except ValueError:
            pass
        else:
            raise AssertionError("fill() num campo de arquivo devia falhar")
        assert nav.execute_script("return i.files.length") == 0, "fill() enviou um arquivo desta máquina"
        nav.find_element("id", "i").send_keys(segredo)  # o jeito do Selenium continua valendo
        assert nav.execute_script("return i.files.length") == 1

    def har_invalido_nao_vai_a_rede():
        arq = os.path.join(pasta, "x.har")
        ruins = {"/base64": {"status": 200, "headers": [], "content": {"encoding": "base64", "text": "a"}},
                 "/status": {"status": 9999, "headers": [], "content": {"text": "oi"}},
                 "/cabecalho": {"status": 200, "headers": [{"name": "X\r\nY", "value": "1"}], "content": {"text": "oi"}}}
        with open(arq, "w") as f:
            json.dump({"log": {"entries": [{"request": {"method": "GET", "url": site.url(c)}, "response": r}
                                           for c, r in ruins.items()]}}, f)
        aba = nav.new_tab()
        try:
            aba.route_from_har(arq)
            del site.vistos[:]
            for c in ruins:
                try:
                    aba.get(site.url(c), timeout=10)
                except Exception:  # noqa: BLE001  (bloqueada: o Chrome mostra erro de rede)
                    pass
            assert not [v for v in site.vistos if v in ruins], f"foi à rede: {site.vistos}"
        finally:
            nav.close_tab(aba)

    def arquivos_so_do_dono():
        if os.name != "posix":
            return
        from vigia.gravar import Gravador
        assert modo(os.path.join(pasta, "perfil")) == 0o700, "perfil novo aberto para outros usuários"
        aba = nav.new_tab()
        try:
            har = os.path.join(pasta, "trafego.har")
            aba.start_har()
            aba.get(site.url())
            assert aba.stop_har(har) >= 1
            assert modo(har) == 0o600, f"HAR com modo {modo(har):o}"
            with open(har, encoding="utf-8") as f:
                assert json.load(f)["log"]["entries"][0]["request"]["url"] == site.url()
        finally:
            nav.close_tab(aba)
        saida = os.path.join(pasta, "gravado.py")
        g = Gravador(nav, saida)
        for _ in range(2):  # a segunda vez troca o arquivo que já existe
            g._add("nav.wait_load()")
            assert modo(saida) == 0o600, f"script do gravador com modo {modo(saida):o}"

    def senha_fora_da_excecao():
        srv = http.server.HTTPServer(("127.0.0.1", 0), http.server.BaseHTTPRequestHandler)
        porta = srv.server_port
        srv.server_close()  # ninguém escuta mais nesta porta
        try:
            nav.get(f"http://ana:SEGREDO@127.0.0.1:{porta}/x")
        except Exception as e:  # noqa: BLE001
            assert "SEGREDO" not in str(e), str(e)
            assert f"***@127.0.0.1:{porta}/x" in str(e), str(e)
        else:
            raise AssertionError("devia falhar: ninguém escuta nesta porta")

    def nome_enorme():
        nav.get(site.url())
        nav.execute_script("location.href='/longo'")
        arq = nav.wait_download(10)
        assert os.path.exists(arq) and arq.endswith(".bin") and re.match("a{100}", os.path.basename(arq)), arq

    def porta_de_controle():
        ws = nav._conn.ws_url
        porta = int(ws.split(":")[2].split("/")[0])
        if os.path.exists("/proc/net/tcp"):
            with open("/proc/net/tcp") as f:
                ouvindo = [c[1] for c in (l.split() for l in f) if c[3] == "0A" and c[1].endswith(":%04X" % porta)]
            assert ouvindo == ["0100007F:%04X" % porta], ouvindo
        nav.get(site.url())
        r = nav.execute_async_script("const cb=arguments[1], w=new WebSocket(arguments[0]);"
                                     "w.onopen=()=>cb('abriu');w.onerror=()=>cb('recusado')", ws)
        assert r == "recusado", "uma página conectou na porta de controle"
        r = nav.execute_async_script("const cb=arguments[1];fetch(arguments[0]).then(r=>r.text()).then(cb,()=>cb('recusado'))",
                                     f"http://127.0.0.1:{porta}/json/version")
        assert r == "recusado", "uma página leu o endereço de controle"

    try:
        caso("um anúncio que toma o foco não recebe a senha", anuncio_nao_rouba_a_senha)
        caso("a página de fora não recebe a senha digitada no iframe", pai_nao_rouba_do_iframe)
        caso("campo de senha: eventos, maxlength, Tab, Backspace e Enter", senha_continua_digitando_certo)
        caso("fill() não envia um arquivo desta máquina", fill_nao_envia_arquivo)
        caso("entrada inválida no HAR não vai à rede", har_invalido_nao_vai_a_rede)
        caso("HAR, script gravado e perfil novo só para o dono", arquivos_so_do_dono)
        caso("a senha da URL não aparece na exceção", senha_fora_da_excecao)
        caso("nome de arquivo enorme não perde o download", nome_enorme)
        caso("a porta de controle é local e recusa páginas", porta_de_controle)
    finally:
        nav.quit()
        shutil.rmtree(pasta, ignore_errors=True)
    ok = sum(1 for r in resultados if r[1])
    print(f"\n{ok}/{len(resultados)} passaram")
    sys.exit(0 if ok == len(resultados) else 1)


if __name__ == "__main__":
    main()
