#!/usr/bin/env python3
"""Testes de regressão do cliente HTTP (nav.http) na 0.6.0: gravação e envio de cookies, redirecionamentos, endereços
com acento, charset, proxy e download. Cada caso falha na 0.5.4.

    python tests/test_060_http.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, base64, gzip, http.server, io, json, os, re, shutil, sys, tempfile, threading, time, urllib.parse
import warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, ".."))
from vigia import Navegador, SessaoHTTP  # noqa: E402
from vigia.cliente_http import cookie_vale  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)
GRANDE = bytes(range(256)) * 1200  # 300 KB


class Site:
    """Responde o que o caso registrar em `rotas` (caminho -> função que recebe o handler); /eco devolve o pedido."""

    def __init__(self):
        dono = self
        self.rotas, self.vistos = {}, []

        class H(http.server.BaseHTTPRequestHandler):
            timeout = 20

            def log_message(self, *a):
                pass

            def responder(self, status=200, corpo=b"", *cabecalhos, tamanho=True):
                self.send_response(status)
                for k, v in cabecalhos:
                    # em bytes: um cabeçalho com acento sai em UTF-8, como nos servidores de verdade
                    self._headers_buffer.append(k.encode() + b": " + v.encode() + b"\r\n")
                if tamanho:
                    self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(corpo)

            def tudo(self):
                n = int(self.headers.get("Content-Length") or 0)
                corpo = self.rfile.read(n) if n else b""
                dono.vistos.append((self.command, self.path, dict(self.headers), corpo))
                fn = dono.rotas.get(self.path.split("?")[0])
                if fn:
                    return fn(self)
                eco = {"metodo": self.command, "caminho": self.path, "corpo": corpo.decode("latin-1"),
                       "headers": {k.lower(): v for k, v in self.headers.items()}}
                self.responder(200, json.dumps(eco).encode(), ("Content-Type", "application/json"))

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = tudo

        class S(http.server.ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, *a):
                pass

        self.srv = S(("127.0.0.1", 0), H)
        self.porta = self.srv.server_address[1]
        self.url = f"http://127.0.0.1:{self.porta}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def fixa(self, caminho, status=200, corpo=b"", *cabecalhos):
        self.rotas[caminho] = lambda h: h.responder(status, corpo, *cabecalhos)

    def fechar(self):
        self.srv.shutdown()
        self.srv.server_close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    site = Site()
    U = site.url
    nav = Navegador(a.chrome)
    nav.get(U + "/eco")
    h = nav.http
    pasta = tempfile.mkdtemp(prefix="vigia-http-")
    resultados, pulados = [], []
    LOJA = "https://www.loja.test/"

    def caso(nome, fn):
        t0 = time.monotonic()
        nav._conn.send("Storage.clearCookies")
        site.vistos.clear()
        try:
            motivo = fn()
            if motivo:
                pulados.append(nome)
                print(f"[PULADO] {nome}: {motivo}", flush=True)
                return
            resultados.append((nome, True))
            print(f"[OK]    {nome} ({time.monotonic() - t0:.1f} s)", flush=True)
        except Exception as e:
            resultados.append((nome, False))
            print(f"[FALHA] {nome}: {type(e).__name__}: {str(e)[:400]}", flush=True)

    def gravados():
        return {c["name"]: c for c in nav._conn.send("Storage.getCookies")["cookies"]}

    def receber(url, *linhas):
        """Entrega Set-Cookie ao cliente como se a URL tivesse respondido (o Chrome é o de verdade)."""
        h._guardar_cookies(url, list(linhas))
        return gravados()

    # ---- cookies ------------------------------------------------------------------------------------------
    def valores_de_cookie():
        # O SimpleCookie descartava o cookie com espaço ou JSON no valor, tirava as aspas e fazia de Priority um cookie.
        site.fixa("/c", 200, b"", ("Set-Cookie", 'j={"a":1,"b":[2]}; Path=/'), ("Set-Cookie", "e=um dois; Path=/"),
                  ("Set-Cookie", 'q="abc"; Path=/; Priority=High'), ("Set-Cookie", "a[x]=1; Path=/"),
                  ("Set-Cookie", "u=ação; Path=/"))
        h.get(U + "/c")
        v = {k: c["value"] for k, c in gravados().items()}
        assert v == {"j": '{"a":1,"b":[2]}', "e": "um dois", "q": '"abc"', "a[x]": "1", "u": "ação"}, v

    def cookie_partitioned():
        # Na 0.5.4, o cookie com Partitioned sumia inteiro.
        site.fixa("/p", 200, b"", ("Set-Cookie", "chips=1; Path=/; Secure; SameSite=None; Partitioned"))
        base = f"http://localhost:{site.porta}"
        try:
            h.get(base + "/p")
        except OSError:
            return "localhost não leva ao 127.0.0.1 nesta máquina"
        c = gravados().get("chips")
        assert c and c["partitionKey"]["topLevelSite"] == "http://localhost", c
        nav.get(base + "/eco")
        assert "chips=1" in nav.page_source, "a página não mandou o cookie"
        assert "chips=1" in h.get(base + "/eco").json()["headers"].get("cookie", "")

    def particao_de_outro_site():
        # Um cookie gravado dentro de um iframe no site A não vai num pedido direto ao site B.
        nav._conn.send("Storage.setCookies", {"cookies": [
            {"name": n, "value": "1", "url": LOJA, "path": "/", "secure": True, "sameSite": "None",
             "partitionKey": {"topLevelSite": s, "hasCrossSiteAncestor": x}}
            for n, s, x in (("meu", "https://loja.test", False), ("alheio", "https://outro.test", True))]})
        nomes = [c["name"] for c in h.cookies(LOJA)]
        assert nomes == ["meu"], nomes

    def cookie_apagado_com_data_antiga():
        # Uma data antes de 1970 virava número negativo, que para o Chrome é "sem validade": o logout não apagava.
        for validade in ("Expires=Wed, 31 Dec 1969 23:59:59 GMT", "Expires=Fri, 01-Jan-1960 00:00:00 GMT",
                         "Expires=Thu, 01 Jan 1970 00:00:00 GMT", "Max-Age=0", "Max-Age=-99999999999"):
            assert "s" in receber(LOJA, "s=1; Path=/; Secure")
            restou = receber(LOJA, "s=; Path=/; Secure; " + validade)
            assert "s" not in restou, f"{validade}: {restou['s']}"

    def prefixos_e_secure():
        # O CDP grava sem conferir; na 0.5.4 um site em http plantava cookies __Host- e Secure.
        v = receber("http://www.loja.test/", "sid=x; Path=/; Secure", "__Host-a=x; Path=/", "__Secure-b=x; Path=/",
                    "normal=1; Path=/")
        assert set(v) == {"normal"}, set(v)
        v = receber(LOJA, "__Host-c=x; Path=/", "__Host-d=x; Path=/conta; Secure", "__Secure-e=x; Path=/",
                    "__Host-f=1; Path=/; Secure")
        assert set(v) == {"normal", "__Host-f"}, set(v)
        receber(LOJA, "sessao=boa; Path=/; Secure")
        v = receber("http://www.loja.test/", "sessao=plantada; Path=/")
        assert v["sessao"]["value"] == "boa", "uma resposta http trocou o cookie Secure"
        v = receber(LOJA, "livre=1; Path=/")
        assert v["livre"]["secure"] is False and v["livre"]["domain"] == "www.loja.test", v["livre"]

    def cookie_recusado_nao_derruba():
        # Um cookie que o Chrome recusa (mais de 4096 bytes) fazia o pedido dar CDPError e perder os outros cookies.
        site.fixa("/g", 200, b"corpo", ("Set-Cookie", "g=" + "x" * 5000), ("Set-Cookie", "bom=1; Path=/"))
        r = h.get(U + "/g")
        assert r.content == b"corpo" and set(gravados()) == {"bom"}, set(gravados())

    def cookie_com_acento():
        # Gravado pela página: um emoji dava UnicodeEncodeError, e um acento ia em latin-1.
        nav.get(U + "/eco")
        nav.execute_script("document.cookie = 'n=ação✓; path=/'")
        mandado = h.get(U + "/eco").json()["headers"]["cookie"]
        assert mandado.encode("latin-1").decode() == "n=ação✓", mandado

    def ipv6():
        # O Chrome guarda o domínio com colchetes ("[::1]") e o cliente comparava sem eles: nenhum cookie ia.
        receber("http://[::1]:8080/", "seis=1; Path=/")
        receber("https://[2001:db8::1]/", "fora=1; Path=/")
        assert [c["name"] for c in h.cookies("http://[::1]:8080/")] == ["seis"]
        assert [c["name"] for c in h.cookies("https://[2001:db8::1]/")] == ["fora"]
        assert cookie_vale({"domain": "[::1]", "path": "/", "secure": True}, "http://[::1]/")

    # ---- endereços, redirecionamentos e cabeçalhos ----------------------------------------------------------
    def enderecos_com_acento():
        r = h.get(U + "/ação e reação?q=São Paulo").json()
        assert r["caminho"] == "/a%C3%A7%C3%A3o%20e%20rea%C3%A7%C3%A3o?q=S%C3%A3o%20Paulo", r["caminho"]
        site.fixa("/vai", 302, b"", ("Location", "/página nova?x=1"))
        assert h.get(U + "/vai").json()["caminho"] == "/p%C3%A1gina%20nova?x=1"
        assert h.get(U + "/a%20b?c=%2F").json()["caminho"] == "/a%20b?c=%2F", "escapou duas vezes"

    def usuario_na_url():
        r = h.get(f"http://eu:s%40nha@127.0.0.1:{site.porta}/eco")
        assert r.json()["headers"].get("authorization") == "Basic " + base64.b64encode(b"eu:s@nha").decode()
        assert "nha" not in r.url, r.url

    def redirecionamento_e_metodo():
        for cod in (301, 302, 303, 307, 308):
            site.fixa(f"/r{cod}", cod, b"", ("Location", "/eco"))
        ver = {(m, c): h.request(m, U + f"/r{c}", data=b"xyz").json() for m in ("POST", "DELETE")
               for c in (301, 302, 303, 307, 308)}
        metodos = {k: v["metodo"] for k, v in ver.items()}
        esperado = {("POST", 301): "GET", ("POST", 302): "GET", ("POST", 303): "GET", ("POST", 307): "POST",
                    ("POST", 308): "POST", ("DELETE", 301): "DELETE", ("DELETE", 302): "GET", ("DELETE", 303): "GET",
                    ("DELETE", 307): "DELETE", ("DELETE", 308): "DELETE"}
        assert metodos == esperado, {k: v for k, v in metodos.items() if esperado[k] != v}
        assert ver["DELETE", 301]["corpo"] == ver["POST", 308]["corpo"] == "xyz"

    def redirecionamento_sem_corpo():
        # O Content-Length que o usuário passou seguia no GET sem corpo, e o servidor esperava até o prazo.
        site.fixa("/r302", 302, b"", ("Location", "/eco"))
        r = h.post(U + "/r302", data=b"xyz", headers={"Content-Length": "3", "Content-Type": "text/plain"}, timeout=3)
        cab = r.json()["headers"]
        assert "content-length" not in cab and "content-type" not in cab, cab

    def cabecalho_com_outra_caixa():
        s = SessaoHTTP(nav, headers={"accept": "da/sessao"})
        assert s.get(U + "/eco", headers={"Accept": "do/pedido"}).json()["headers"]["accept"] == "do/pedido"

    def parametros_e_corpo():
        assert h.get(U + "/eco?z=1", params={"a": None, "b": 2}).json()["caminho"] == "/eco?z=1&b=2"
        assert h.get(U + "/eco", params="a=1&b=2").json()["caminho"] == "/eco?a=1&b=2"
        assert h.post(U + "/eco", data=[("a", 1), ("a", 2)]).json()["corpo"] == "a=1&a=2"
        assert h.post(U + "/eco", data=io.BytesIO(b"arquivo")).json()["corpo"] == "arquivo"
        try:
            h.post(U + "/eco", data=5)
        except TypeError:
            return
        raise AssertionError("data=5 mandou cinco bytes zero")

    def proxy_ignora_no_proxy():
        # Com NO_PROXY no sistema, o pedido saía direto mesmo com um proxy escolhido no código: vazava o IP.
        proxy = Site()
        antes = {k: os.environ.get(k) for k in ("NO_PROXY", "no_proxy")}
        os.environ["NO_PROXY"] = os.environ["no_proxy"] = "*"
        try:
            cam = SessaoHTTP(nav, proxy=f"http://u:s%40@127.0.0.1:{proxy.porta}").get(U + "/eco").json()
            assert cam["caminho"] == U + "/eco", f"não passou pelo proxy: {cam['caminho']}"
            assert cam["headers"]["proxy-authorization"] == "Basic " + base64.b64encode(b"u:s@").decode()
            assert not site.vistos
        finally:
            for k, v in antes.items():
                os.environ.pop(k, None)
                if v is not None:
                    os.environ[k] = v
            proxy.fechar()

    # ---- leitura da resposta --------------------------------------------------------------------------------
    def charset():
        texto = "ação “é” €"
        for ct, corpo in (('text/plain; charset="windows-1252"', texto.encode("cp1252")),
                          ("text/plain; charset=ISO-8859-1", texto.encode("cp1252")),
                          ("text/html", b"<html><meta charset=iso-8859-1>" + texto.encode("cp1252"))):
            site.fixa("/t", 200, corpo, ("Content-Type", ct))
            t = h.get(U + "/t").text
            assert t.endswith(texto), (ct, t)
        for ct, corpo in (("application/json", b"\xef\xbb\xbf" + '{"a": "é"}'.encode()),
                          ("application/json; charset=ISO-8859-1", '{"a": "é"}'.encode("latin-1")),
                          ("application/json; charset=ISO-8859-1", '{"a": "é"}'.encode()),
                          ("application/json; charset=utf8mb4", '{"a": "é"}'.encode())):
            site.fixa("/j", 200, corpo, ("Content-Type", ct))
            assert h.get(U + "/j").json() == {"a": "é"}, ct

    def compressao():
        site.fixa("/d", 200, b"", ("Content-Encoding", "deflate"))
        assert h.head(U + "/d").content == b""
        site.fixa("/x", 200, gzip.compress(b"oi"), ("Content-Encoding", "x-gzip"))
        assert h.get(U + "/x").content == b"oi"

    # ---- download -------------------------------------------------------------------------------------------
    def download_comprimido():
        # Na 0.5.4, um servidor que comprime deixava no disco um .csv que era um gzip.
        def rota(req):
            if "gzip" in req.headers.get("Accept-Encoding", "") or "forcar" in req.path:
                return req.responder(200, gzip.compress(b"a;b\n1;2\n"), ("Content-Encoding", "gzip"))
            req.responder(200, b"a;b\n1;2\n")
        site.rotas["/dados.csv"] = rota
        for url in (U + "/dados.csv", U + "/dados.csv?forcar"):
            with open(h.download(url, pasta), "rb") as f:
                assert f.read() == b"a;b\n1;2\n", url

    def download_nomes():
        ver = {}
        longo = "relatório " * 30
        for cd in ('attachment; filename="relatório.pdf"', 'attachment; filename="a; b.pdf"',
                   "attachment; filename*=iso-8859-1''a%E7%E3o.pdf", "attachment; filename*=UTF-8''..%2F..%2Ffora.txt",
                   f'attachment; filename="{longo}.pdf"', 'attachment; filename="nul.txt"'):
            site.fixa("/n", 200, b"x", ("Content-Disposition", cd))
            sub = tempfile.mkdtemp(dir=pasta)
            caminho = h.download(U + "/n", sub)
            assert os.path.dirname(caminho) == sub and os.listdir(sub) == [os.path.basename(caminho)], caminho
            ver[cd] = os.path.basename(caminho)
        nomes = list(ver.values())
        assert nomes[:4] + nomes[5:] == ["relatório.pdf", "a; b.pdf", "ação.pdf", "fora.txt", "_nul.txt"], nomes
        assert nomes[4].endswith(".pdf") and nomes[4].startswith("relatório relat"), nomes[4]

    def download_em_blocos_cortado():
        # Uma resposta em blocos que cai no meio dava IncompleteRead na primeira vez e deixava o .parcial na pasta.
        vezes = []

        def rota(req):
            vezes.append(1)
            req.protocol_version = "HTTP/1.1"
            req.close_connection = True
            req.responder(200, b"", ("Transfer-Encoding", "chunked"), tamanho=False)
            req.wfile.write(b"%x\r\n" % len(GRANDE) + (GRANDE[:5000] if len(vezes) == 1 else GRANDE + b"\r\n0\r\n\r\n"))
        site.rotas["/blocos"] = rota
        sub = tempfile.mkdtemp(dir=pasta)
        with open(h.download(U + "/blocos", sub, nome="b.bin"), "rb") as f:
            assert f.read() == GRANDE
        assert os.listdir(sub) == ["b.bin"], os.listdir(sub)

    def download_arquivo_trocado():
        # O arquivo muda no servidor entre a queda e a retomada: a 0.5.4 colava o fim do novo no começo do antigo.
        for com_etag in (True, False):
            velho, novo, vezes = b"V" * 200000, b"N" * 210000, []

            def rota(req):
                vezes.append(1)
                corpo = velho if len(vezes) == 1 else novo
                etag = [("ETag", f'"{corpo[:1].decode()}"')] if com_etag else []
                m = re.match(r"bytes=(\d+)-", req.headers.get("Range") or "")
                if m and req.headers.get("If-Range") in (None, '"N"'):
                    i = int(m.group(1))
                    return req.responder(206, corpo[i:], ("Content-Range", f"bytes {i}-{len(corpo) - 1}/{len(corpo)}"))
                if len(vezes) > 1:
                    return req.responder(200, corpo, *etag)
                req.responder(200, b"", ("Content-Length", str(len(corpo))), *etag, tamanho=False)
                req.wfile.write(corpo[:70000])
            site.rotas["/troca"] = rota
            with open(h.download(U + "/troca", tempfile.mkdtemp(dir=pasta)), "rb") as f:
                dados = f.read()
            assert dados == novo, f"etag={com_etag}: {len(dados)} bytes, {dados.count(b'V')} do arquivo antigo"

    def downloads_ao_mesmo_tempo():
        # O nome temporário vinha do relógio e o final era escolhido sem reservar: um download apagava o outro.
        site.rotas["/junto.bin"] = lambda req: req.responder(200, req.path.split("=")[1].encode() * 1000)
        sub, erros = tempfile.mkdtemp(dir=pasta), []
        largada = threading.Barrier(16)

        def um(i):
            try:
                largada.wait()
                for j in range(4):
                    h.download(U + f"/junto.bin?i={100 + i * 4 + j}", sub)
            except Exception as e:
                erros.append(repr(e))
        ts = [threading.Thread(target=um, args=(i,)) for i in range(16)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        conteudos = set()
        for n in os.listdir(sub):
            with open(os.path.join(sub, n), "rb") as f:
                d = f.read()
            assert d == d[:3] * 1000, f"{n} misturado"
            conteudos.add(d[:3])
        assert not erros and len(conteudos) == 64, f"{len(conteudos)} de 64 arquivos, erros: {erros[:2]}"

    caso("Set-Cookie com JSON, espaço, aspas, acento e Priority", valores_de_cookie)
    caso("Set-Cookie com Partitioned chega à página", cookie_partitioned)
    caso("cookie da partição de outro site não é mandado", particao_de_outro_site)
    caso("cookie com data antiga ou Max-Age negativo é apagado", cookie_apagado_com_data_antiga)
    caso("__Host-, __Secure- e Secure seguem as regras do navegador", prefixos_e_secure)
    caso("um cookie recusado pelo Chrome não derruba o pedido", cookie_recusado_nao_derruba)
    caso("cookie com acento ou emoji vai em UTF-8", cookie_com_acento)
    caso("cookies em endereço IPv6", ipv6)
    caso("URL e Location com acento e espaço", enderecos_com_acento)
    caso("usuario:senha@ na URL", usuario_na_url)
    caso("método e corpo em cada tipo de redirecionamento", redirecionamento_e_metodo)
    caso("POST que vira GET perde os cabeçalhos do corpo", redirecionamento_sem_corpo)
    caso("o cabeçalho do pedido vence o da sessão em qualquer caixa", cabecalho_com_outra_caixa)
    caso("params e data aceitam o que o requests aceita", parametros_e_corpo)
    caso("o proxy escolhido vale mesmo com NO_PROXY", proxy_ignora_no_proxy)
    caso("charset entre aspas, na página, latin-1 e BOM", charset)
    caso("HEAD com deflate e x-gzip", compressao)
    caso("download não grava o arquivo comprimido", download_comprimido)
    caso("nomes do Content-Disposition", download_nomes)
    caso("download em blocos cortado é repetido e não deixa resto", download_em_blocos_cortado)
    caso("arquivo trocado durante a retomada não sai misturado", download_arquivo_trocado)
    caso("64 downloads simultâneos com o mesmo nome", downloads_ao_mesmo_tempo)
    nav.quit()
    site.fechar()
    shutil.rmtree(pasta, ignore_errors=True)
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram" + (f", {len(pulados)} pulado(s)" if pulados else ""))
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
