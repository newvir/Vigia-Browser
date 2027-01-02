#!/usr/bin/env python3
"""Testes de regressão da 0.6.0: downloads, sessão salva, cookies, emulação e captura de elemento.

    python tests/test_060_sessao.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, json, logging, os, shutil, struct, sys, tempfile, threading, time, traceback, warnings, zlib

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, ".."))
from vigia import Navegador  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)


class Manipulador(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def do_GET(self):
        extra, corpo = [], b"<title>ok</title><p>ok</p>"
        if self.path == "/lento":  # um download que leva cerca de 2 s
            self.send_response(200)
            self.send_header("Content-Disposition", "attachment; filename=lento.bin")
            self.send_header("Content-Length", "400000")
            self.end_headers()
            self.wfile.write(b"a" * 200000)
            self.wfile.flush()
            time.sleep(2)
            self.wfile.write(b"b" * 200000)
            return
        if self.path.startswith("/baixa/"):
            extra, corpo = [("Content-Disposition", f"attachment; filename={self.path.split('/')[-1]}")], b"dado"
        elif self.path == "/eco":
            corpo = json.dumps({k.lower(): v for k, v in self.headers.items()}).encode()
        elif self.path == "/cookies":
            extra = [("Set-Cookie", "proprio=1; Path=/"), ("Set-Cookie", "dominio=1; Domain=exemplo.test; Path=/"),
                     ("Set-Cookie", "fica=1; Path=/")]
        elif self.path == "/particionado":
            extra = [("Set-Cookie", "part=1; Path=/; Secure; SameSite=None; Partitioned")]
        elif self.path == "/com_iframe":
            corpo = (b"<body style='margin:0;height:3000px'><div style='height:900px;background:red'></div>"
                     b"<iframe style='border:7px solid red;width:300px;height:200px;margin-left:90px' src='/dentro'></iframe>")
        elif self.path == "/dentro":
            corpo = (b"<body style='margin:0;background:#ff0'><div style='height:500px'></div>"
                     b"<div id=alvo style='width:50px;height:40px;background:#00f'></div><div style='height:500px'></div>")
        elif self.path == "/suave":
            corpo = (b"<body style='margin:0'><div style='scroll-behavior:smooth;height:300px;overflow:auto'>"
                     b"<div style='height:5000px'></div><div id=alvo style='width:50px;height:40px;background:#00f'></div></div>")
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        for k, v in extra:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


def so_azul(png):
    """A imagem PNG (RGB ou RGBA) é toda azul (0, 0, 255)? Confere o primeiro pixel e que todos são iguais a ele."""
    larg, alt = struct.unpack(">II", png[16:24])
    bpp = {2: 3, 6: 4}[png[25]]
    i, dados = 8, b""
    while i < len(png):
        n = struct.unpack(">I", png[i:i + 4])[0]
        if png[i + 4:i + 8] == b"IDAT":
            dados += png[i + 8:i + 8 + n]
        i += 12 + n
    dados, passo = zlib.decompress(dados), larg * bpp
    antes = bytearray(passo)
    for y in range(alt):
        filtro, lin = dados[y * (passo + 1)], bytearray(dados[y * (passo + 1) + 1:(y + 1) * (passo + 1)])
        for x in range(passo):
            a, b, c = (lin[x - bpp], antes[x], antes[x - bpp]) if x >= bpp else (0, antes[x], 0)
            p = a + b - c
            paeth = min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2]
            lin[x] = (lin[x] + (0, a, b, (a + b) // 2, paeth)[filtro]) & 255
        if any(tuple(lin[x:x + 3]) != (0, 0, 255) for x in range(0, passo, bpp)):
            return False
        antes = lin
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Manipulador)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    P = srv.server_address[1]
    LOCAL, SITE, OUTRO = f"http://localhost:{P}", f"http://a.exemplo.test:{P}", f"http://outro.test:{P}"
    tmp = tempfile.mkdtemp(prefix="vigia-teste-")
    resultados = []

    def caso(nome, fn):
        nav = Navegador(a.chrome, extra_flags=["--host-resolver-rules=MAP *.test 127.0.0.1"])
        try:
            fn(nav)
            resultados.append((nome, True))
            print(f"  ok    {nome}", flush=True)
        except Exception as e:
            resultados.append((nome, False))
            print(f"  FALHA {nome}: {type(e).__name__}: {str(e)[:300]}", flush=True)
            if not isinstance(e, (AssertionError, TimeoutError)):
                traceback.print_exc()
        finally:
            nav.quit()

    def arquivo(nome, estado=None):
        caminho = os.path.join(tmp, nome)
        if estado is not None:
            with open(caminho, "w", encoding="utf-8") as f:
                json.dump(estado, f)
        return caminho

    def item(nav, chave):
        return nav.execute_script("return localStorage.getItem(arguments[0])", chave)

    def nome_longo(nav):
        nav.set_download_dir(os.path.join(tmp, "longo"))
        nav.get(SITE)
        for nome in ("n" * 300 + ".txt", "ç" * 200 + ".txt", "m" * 251 + ".txt", "m" * 251 + ".txt"):
            nav.execute_script("const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['x']));"
                               "a.download=arguments[0];document.body.append(a);a.click()", nome)
            p = nav.wait_download(6)
            assert os.path.isfile(p) and p.endswith(".txt"), p

    def troca_de_pasta(nav):
        velha, nova = os.path.join(tmp, "velha"), os.path.join(tmp, "nova")
        nav.set_download_dir(velha)
        nav.get(SITE)
        nav.execute_script("location.href='/lento'")
        fim = time.monotonic() + 5
        while not nav._downloads and time.monotonic() < fim:
            time.sleep(0.02)
        nav.set_download_dir(nova)
        p = nav.wait_download(10)
        assert os.path.isfile(p) and os.path.getsize(p) == 400000, f"o caminho não existe: {p}"
        assert os.path.basename(p) == "lento.bin", p

    def pasta_em_contexto_aberto(nav):
        anonima = nav.new_incognito_tab(SITE)
        aba = nav.new_context().new_page(SITE)
        nav.set_download_dir(os.path.join(tmp, "ctx"))
        for t, nome in ((anonima, "um.txt"), (aba, "dois.txt")):
            t.execute_script("location.href=arguments[0]", "/baixa/" + nome)
            p = nav.wait_download(6)
            assert os.path.basename(p) == nome and os.path.isfile(p), p

    def sessao_nao_vaza(nav):
        outra = nav.new_context().new_page()
        nav.load_storage_state(arquivo("v.json", {"cookies": [], "origins": [
            {"origin": SITE, "localStorage": {"token": "conta1"}}]}))
        nav.get(SITE)
        outra.get(SITE)
        assert item(nav, "token") == "conta1", "a aba não recebeu o token"
        assert item(outra, "token") is None, "o token foi para outro contexto"

    def logout_vale(nav):
        nav.load_storage_state(arquivo("l.json", {"cookies": [], "origins": [
            {"origin": SITE, "localStorage": {"token": "conta1"}}]}))
        nav.get(SITE)
        assert item(nav, "token") == "conta1"
        nav.execute_script("localStorage.clear()")
        nav.refresh()
        assert item(nav, "token") is None, "o token voltou depois do logout"

    def varias_origens(nav):
        nav.get(SITE)
        nav.execute_script("localStorage.setItem('a', '1')")
        nav.new_tab(OUTRO, switch=False).execute_script("localStorage.setItem('b', '2')")
        nav.save_storage_state(arquivo("o.json"))
        with open(arquivo("o.json"), encoding="utf-8") as f:
            orig = {o["origin"]: o["localStorage"] for o in json.load(f)["origins"]}
        assert orig == {SITE: {"a": "1"}, OUTRO: {"b": "2"}}, orig
        i = nav.new_incognito_tab()
        nav.load_storage_state(arquivo("o.json"))
        i.get(SITE)
        assert item(i, "a") == "1"
        i.get(OUTRO)
        assert item(i, "b") == "2"

    def meio_par_utf16(nav):
        js = "return [...(localStorage.getItem('z') || '')].map(c => c.codePointAt(0)).join()"
        nav.get(SITE)
        nav.execute_script("localStorage.setItem('z', 'x' + String.fromCharCode(0xD800) + 'yç')")
        antes = nav.execute_script(js)
        nav.save_storage_state(arquivo("z.json"))
        i = nav.new_incognito_tab()
        nav.load_storage_state(arquivo("z.json"))
        i.get(SITE)
        depois = i.execute_script(js)
        assert antes and depois == antes, f"era {antes}, voltou {depois!r}"

    def formato_playwright(nav):
        nav.load_storage_state(arquivo("p.json", {"cookies": [], "origins": [
            {"origin": SITE, "localStorage": [{"name": "k", "value": "v"}]}]}))
        nav.get(SITE)
        assert item(nav, "k") == "v" and nav.execute_script("return localStorage.length") == 1

    def cookie_particionado(nav):
        nav.get(LOCAL + "/particionado")
        assert nav.get_cookie("part").get("partitionKey"), "o Chrome não particionou"
        nav.save_storage_state(arquivo("c.json"))
        i = nav.new_incognito_tab()
        nav.load_storage_state(arquivo("c.json"))
        i.get(LOCAL)
        assert (i.get_cookie("part") or {}).get("partitionKey"), "o cookie voltou sem a partição"

    def apagar_cookie(nav):
        nav.get(SITE + "/cookies")
        nav.delete_cookie("dominio")
        nav.delete_cookie("proprio")
        nomes = [c["name"] for c in nav.get_cookies()]
        assert nomes == ["fica"], nomes
        nav.get(LOCAL + "/particionado")
        nav.delete_cookie("part")
        assert nav.get_cookie("part") is None, "o cookie particionado ficou"

    def cookie_recusado_avisa(nav):
        vistos = []
        h = logging.Handler()
        h.emit = lambda r: vistos.append(r.getMessage())
        logging.getLogger("vigia").addHandler(h)
        try:
            nav.get(SITE)
            nav.add_cookie({"name": "recusado", "value": "segredo", "sameSite": "None"})
        finally:
            logging.getLogger("vigia").removeHandler(h)
        assert nav.get_cookie("recusado") is None
        assert any("recusado" in m for m in vistos) and not any("segredo" in m for m in vistos), vistos

    def geolocalizacao(nav):
        js = ("const d=arguments[arguments.length-1];navigator.geolocation.getCurrentPosition("
              "p=>d(p.coords.latitude),e=>d(e.message))")
        i = nav.new_incognito_tab(LOCAL)
        i.set_geolocation(10, 20)
        r = i.execute_async_script(js, timeout=8)
        assert r == 10, r
        aba = nav.new_context(permissions=["notifications"], geolocation=(11, 20)).new_page(LOCAL)
        r = aba.execute_async_script(js, timeout=8)
        assert r == 11, r
        r = aba.execute_async_script("const d=arguments[arguments.length-1];"
                                     "navigator.permissions.query({name:'notifications'}).then(x=>d(x.state))", timeout=8)
        assert r == "granted", f"a outra permissão do contexto se perdeu: {r}"

    def idioma(nav):
        def ver():
            nav.get(SITE + "/eco")
            r = json.loads(nav.execute_script("return document.body.innerText"))
            return nav.execute_script("return navigator.language"), r.get("accept-language")
        nav.set_locale("pt-BR")
        assert ver() == ("pt-BR", "pt-BR"), ver()
        nav.set_locale("fr-FR")
        r = ver()
        assert r == ("fr-FR", "fr-FR"), f"trocar o idioma: {r}"
        nav.emulate_device("iPhone 13")
        r = ver()
        assert r == ("fr-FR", "fr-FR"), f"depois de emulate_device: {r}"

    def elemento_no_iframe(nav):
        nav.get(SITE + "/com_iframe")
        alvo = nav.frame(nav.find_element("css selector", "iframe")).find_element("css selector", "#alvo")
        assert so_azul(alvo.screenshot_as_png()), "a imagem é de outro ponto da página"

    def elemento_rolagem_suave(nav):
        nav.get(SITE + "/suave")
        assert so_azul(nav.find_element("css selector", "#alvo").screenshot_as_png()), "capturou antes de a rolagem chegar"

    caso("download com nome longo demais termina com um nome cortado", nome_longo)
    caso("trocar a pasta no meio de um download devolve o caminho certo", troca_de_pasta)
    caso("set_download_dir vale para contextos já abertos", pasta_em_contexto_aberto)
    caso("load_storage_state não leva o localStorage a outro contexto", sessao_nao_vaza)
    caso("o localStorage carregado não volta depois do logout", logout_vale)
    caso("save_storage_state guarda as origens de todas as abas do contexto", varias_origens)
    caso("localStorage com meio par UTF-16 vai e volta", meio_par_utf16)
    caso("load_storage_state lê o formato do Playwright", formato_playwright)
    caso("cookie particionado volta com a partição", cookie_particionado)
    caso("delete_cookie apaga o do domínio pai e o particionado", apagar_cookie)
    caso("add_cookie avisa quando o Chrome recusa o cookie", cookie_recusado_avisa)
    caso("set_geolocation em aba anônima e em contexto", geolocalizacao)
    caso("set_locale troca de novo e sobrevive a emulate_device", idioma)
    caso("captura de elemento dentro de iframe", elemento_no_iframe)
    caso("captura de elemento com rolagem suave", elemento_rolagem_suave)
    srv.shutdown()
    shutil.rmtree(tmp, ignore_errors=True)
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
