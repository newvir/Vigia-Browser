#!/usr/bin/env python3
"""Testes da 0.5: localizadores (get_by_*, espera automática, expect), contextos e HTTP com a sessão do navegador.

    python tests/test_050.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, dataclasses, http.server, json, os, re, shutil, sys, tempfile, threading, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import Navegador, StrictModeViolation, expect, By  # noqa: E402

PAGINA = r"""<!doctype html><html lang="pt"><head><meta charset="utf-8"><title>Loja</title>
<style>#movel{position:relative;left:0;transition:left .6s linear}</style></head><body>
<h1>Loja do Vigia</h1>
<form onsubmit="return false">
  <label for="email">E-mail</label><input id="email" type="email" placeholder="seu e-mail">
  <label>Senha <input type="password" id="senha"></label>
  <label><input type="checkbox" id="lembrar"> Lembrar de mim</label>
  <input id="busca" aria-label="Pesquisar no site">
  <button type="button" id="entrar" data-testid="botao-entrar" onclick="saida.textContent='entrou:'+email.value">Entrar</button>
  <button type="button" disabled>Desabilitado</button>
  <input type="submit" value="Enviar">
  <select id="cor" aria-label="Cor"><option value="r">Vermelho</option><option value="g">Verde</option></select>
</form>
<p id="saida"></p>
<img alt="Logo da loja" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=" width="10" height="10">
<span title="Ajuda do site">?</span>
<div aria-hidden="true"><button>Oculto</button></div>
<h2 id="t2">Notícias de hoje</h2>
<ul>
  <li class="noticia"><h3>Chuva em <b>São Paulo</b></h3><span class="autor">Ana</span><time datetime="2026-12-24">hoje</time>
      <a href="/n/1">ler</a><ul class="tags"><li>clima</li><li>sp</li></ul></li>
  <li class="noticia"><h3>Feira de livros</h3><span class="autor">Bia</span><time datetime="2026-12-23">ontem</time>
      <a href="/n/2">ler</a><ul class="tags"><li>cultura</li></ul></li>
  <li class="noticia"><h3>Sem autor</h3><time datetime="2026-12-22">antes</time><a href="/n/3">ler</a></li>
</ul>
<my-cartao></my-cartao>
<button id="tarde" style="display:none" onclick="saida.textContent='tarde'">Aparece depois</button>
<button id="movel" onclick="saida.textContent='movel'">Movendo</button>
<button id="atras" onclick="saida.textContent='atras'">Atrás da capa</button>
<div id="capa" style="position:fixed;inset:0;background:rgba(0,0,0,.2)"></div>
<button id="pop" onclick="window.open('/popup','_blank')">Abrir janela</button>
<iframe id="quadro" srcdoc="<button onclick=&quot;this.textContent='clicado no iframe'&quot;>No iframe</button>" width="300" height="80"></iframe>
<script>
customElements.define('my-cartao', class extends HTMLElement { constructor(){ super();
  const r = this.attachShadow({mode:'open'});
  r.innerHTML = '<button onclick="this.textContent=\'sombra ok\'">Sombra</button>'; } });
</script>
</body></html>"""

ESTADO = {"falhas_download": 0}


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _enviar(self, corpo, tipo="text/html; charset=utf-8", status=200, extra=()):
        b = corpo.encode() if isinstance(corpo, str) else corpo
        self.send_response(status)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(b)))
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(b)

    def _cookies(self):
        out = {}
        for parte in (self.headers.get("Cookie") or "").split(";"):
            if "=" in parte:
                k, v = parte.strip().split("=", 1)
                out[k] = v
        return out

    def do_GET(self):
        p = self.path
        if p == "/":
            return self._enviar(PAGINA)
        if p == "/popup":
            return self._enviar("<title>Janela</title><h1>janela nova</h1>")
        if p.startswith("/login?u="):
            return self._enviar("<title>logado</title>ok", extra=[("Set-Cookie", f"sessao={p[9:]}; Path=/; HttpOnly")])
        if p == "/api/eu":
            c = self._cookies()
            return self._enviar(json.dumps({"sessao": c.get("sessao"), "ua": self.headers.get("User-Agent"),
                                            "x": self.headers.get("X-Teste"), "lang": self.headers.get("Accept-Language")}),
                                "application/json")
        if p == "/api/marca":
            return self._enviar("{}", "application/json", extra=[("Set-Cookie", "marca=azul; Path=/")])
        if p == "/redir":
            self.send_response(302)
            self.send_header("Location", "/api/eu")
            self.send_header("Set-Cookie", "saltou=1; Path=/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if p == "/arquivo.bin":
            dados = bytes(range(256)) * 4096  # 1 MB
            rng = self.headers.get("Range")
            if ESTADO["falhas_download"] > 0 and not rng:
                ESTADO["falhas_download"] -= 1
                self.send_response(200)
                self.send_header("Content-Length", str(len(dados)))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                self.wfile.write(dados[:300000])
                self.wfile.flush()
                self.close_connection = True
                import socket
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return
            if rng:
                ini = int(re.match(r"bytes=(\d+)-", rng).group(1))
                parte = dados[ini:]
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {ini}-{len(dados)-1}/{len(dados)}")
                self.send_header("Content-Length", str(len(parte)))
                self.end_headers()
                self.wfile.write(parte)
                return
            return self._enviar(dados, "application/octet-stream",
                                extra=[("Content-Disposition", 'attachment; filename="relatorio.bin"')])
        return self._enviar("nada", status=404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        corpo = self.rfile.read(n)
        return self._enviar(json.dumps({"recebi": json.loads(corpo or b"null"),
                                        "tipo": self.headers.get("Content-Type"),
                                        "sessao": self._cookies().get("sessao")}), "application/json")


class Pulado(Exception):
    """O caso não roda nesta máquina. Não conta como aprovado nem como falha."""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.handle_error = lambda *x: None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    res, pulados = {}, []

    def t(nome, fn):
        t0 = time.perf_counter()
        try:
            r = fn()
            ok = r is True
            err = "" if ok else f"resultado: {r!r}"[:300]
        except Pulado as e:
            pulados.append(nome)
            print(f"PULADO {nome}: {e}", flush=True)
            return
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {str(e).splitlines()[0][:220] if str(e) else ''}"
        res[nome] = ok
        print(f"{'OK   ' if ok else 'FALHA'} {nome:46} {(time.perf_counter()-t0)*1000:8.1f} ms {err}", flush=True)

    nav = Navegador(binario=a.chrome)
    nav.set_default_timeout(5)

    def abrir():
        nav.get(base + "/")
        nav.execute_script("""
            setTimeout(()=>document.getElementById('tarde').style.display='', 500);
            setTimeout(()=>document.getElementById('capa').remove(), 500);
            const m=document.getElementById('movel'); requestAnimationFrame(()=>m.style.left='200px');""")

    try:
        abrir()

        # ---- localizadores -------------------------------------------------------------------------------
        def por_papel():
            nav.get_by_role("button", name="Entrar").click()
            ok1 = nav.find_element(By.ID, "saida").text == "entrou:"
            ocultos = nav.get_by_role("button", name="Oculto").count(), nav.get_by_role("button", name="Oculto",
                                                                                         include_hidden=True).count()
            titulo = nav.get_by_role("heading", level=1).inner_text()
            enviar = nav.get_by_role("button", name="Enviar").count()
            cx = nav.get_by_role("checkbox", name="Lembrar de mim").count()
            combo = nav.get_by_role("combobox", name="Cor").count()
            link = nav.get_by_role("link", name="ler").count()
            sombra = nav.get_by_role("button", name="Sombra").count()
            r = (ok1, ocultos, titulo, enviar, cx, combo, link, sombra)
            return r == (True, (0, 1), "Loja do Vigia", 1, 1, 1, 3, 1) or r
        t("1_get_by_role_nome_estado_nivel", por_papel)

        def por_rotulo_etc():
            nav.get_by_label("E-mail").fill("eu@x.com")
            nav.get_by_label("Senha").fill("123")
            nav.get_by_label("Pesquisar no site").fill("chuva")
            v = (nav.find_element(By.ID, "email").get_property("value"), nav.find_element(By.ID, "senha").get_property("value"),
                 nav.find_element(By.ID, "busca").get_property("value"))
            outros = (nav.get_by_placeholder("seu e-mail").count(), nav.get_by_alt_text("Logo").count(),
                      nav.get_by_title("Ajuda do site").count(), nav.get_by_test_id("botao-entrar").count(),
                      nav.get_by_test_id("botao").count())
            r = (v, outros)
            return r == (("eu@x.com", "123", "chuva"), (1, 1, 1, 1, 0)) or r
        t("2_get_by_label_placeholder_alt_title_testid", por_rotulo_etc)

        def por_texto():
            a1 = nav.get_by_text("Chuva em São Paulo").evaluate("e => e.tagName")   # texto dividido entre tags
            a2 = nav.get_by_text("feira").count()                                   # parte, sem maiúsculas
            a3 = nav.get_by_text("feira", exact=True).count()
            a4 = nav.get_by_text(re.compile(r"^Sem\s+autor$")).count()
            a5 = nav.locator("text=Feira de livros").count()
            r = (a1, a2, a3, a4, a5)
            return r == ("H3", 1, 0, 1, 1) or r
        t("3_get_by_text_parte_exato_regex", por_texto)

        def estrito():
            try:
                nav.get_by_role("button").click(timeout=1)
                return "não reclamou de vários"
            except StrictModeViolation:
                pass
            nav.locator("li.noticia").first.locator("a").click()   # navega para /n/1
            nav.back()
            abrir()
            return nav.locator("li.noticia").last.locator("h3").inner_text() == "Sem autor"
        t("4_modo_estrito_first_last", estrito)

        def espera_automatica():
            abrir()
            t0 = time.monotonic()
            nav.get_by_role("button", name="Aparece depois").click()     # está escondido por 0,5 s
            d1 = time.monotonic() - t0
            r1 = nav.find_element(By.ID, "saida").text
            nav.get_by_role("button", name="Atrás da capa").click()      # uma capa fica por cima por 0,5 s
            r2 = nav.find_element(By.ID, "saida").text
            nav.get_by_role("button", name="Movendo").click()            # anda por 0,6 s
            r3 = nav.find_element(By.ID, "saida").text
            r = (d1 >= 0.3, r1, r2, r3)
            return r == (True, "tarde", "atras", "movel") or r
        t("5_espera_visivel_capa_animacao", espera_automatica)

        def motivos():
            abrir()
            try:
                nav.get_by_role("button", name="Desabilitado").click(timeout=0.4)
                return "clicou num botão desabilitado"
            except TimeoutError as e:
                m1 = "desabilitado" in str(e)
            nav.execute_script("const c=document.createElement('div');c.id='capa2';"
                               "c.style.cssText='position:fixed;inset:0';document.body.append(c)")
            try:
                nav.get_by_role("button", name="Entrar").click(timeout=0.3)   # uma capa fica por cima
                m2 = "não reclamou da capa"
            except TimeoutError as e:
                m2 = "por cima" in str(e) and "#capa2" in str(e)
            nav.execute_script("document.getElementById('capa2').remove()")
            try:
                nav.get_by_text("não existe nada assim").click(timeout=0.3)
                m3 = False
            except TimeoutError as e:
                m3 = "não achou" in str(e)
            return (m1, m2, m3) == (True, True, True) or (m1, m2, m3)
        t("6_erro_diz_o_motivo", motivos)

        def filtros():
            abrir()
            n1 = nav.locator("li.noticia").filter(has_text="livros").locator("span.autor").inner_text()
            n2 = nav.locator("li.noticia").filter(has=nav.locator("span.autor")).count()
            n3 = nav.locator("li.noticia").filter(has_not=nav.locator("span.autor")).count()
            n4 = nav.locator("li.noticia").nth(1).locator("h3").inner_text()
            n5 = nav.locator("li.noticia", has_text="Chuva").count()
            n6 = nav.get_by_role("button").filter(visible=True).and_(nav.get_by_text("Entrar")).count()
            n7 = nav.get_by_text("Feira de livros").or_(nav.get_by_text("Chuva em")).count()
            r = (n1, n2, n3, n4, n5, n6, n7)
            return r == ("Bia", 2, 1, "Feira de livros", 1, 1, 2) or r
        t("7_filter_has_nth_and_or", filtros)

        def sombra_iframe():
            nav.get_by_role("button", name="Sombra").click()
            s = nav.execute_script("return document.querySelector('my-cartao').shadowRoot.querySelector('button').textContent")
            f = nav.frame_locator("#quadro").get_by_role("button", name="No iframe")
            f.click()
            return (s, f.inner_text()) == ("sombra ok", "clicado no iframe") or (s, f.inner_text())
        t("8_shadow_dom_e_iframe", sombra_iframe)

        def marcar_escolher():
            c = nav.get_by_label("Lembrar de mim")
            c.check()
            a1 = c.is_checked()
            c.uncheck()
            a2 = c.is_checked()
            nav.get_by_label("Cor").select_option("g")
            a3 = nav.get_by_label("Cor").input_value()
            nav.get_by_label("E-mail").fill("")
            nav.get_by_label("E-mail").press_sequentially("abc")
            nav.get_by_label("E-mail").press("Backspace")
            a4 = nav.get_by_label("E-mail").input_value()
            return (a1, a2, a3, a4) == (True, False, "g", "ab") or (a1, a2, a3, a4)
        t("9_check_select_press", marcar_escolher)

        def esperas_e_expect():
            abrir()
            nav.locator("#capa").wait_for(state="detached", timeout=3)
            expect(nav.get_by_role("button", name="Aparece depois")).to_be_visible()
            expect(nav.locator("#capa")).not_to_be_attached()
            expect(nav.locator("li.noticia")).to_have_count(3)
            expect(nav.locator("li.noticia h3")).to_have_text(["Chuva em São Paulo", "Feira de livros", "Sem autor"])
            expect(nav.get_by_role("heading", level=1)).to_contain_text("Vigia")
            expect(nav).to_have_url(re.compile(r"127\.0\.0\.1:\d+/$"))
            expect(nav).to_have_title("Loja")
            expect(nav.get_by_role("button", name="Desabilitado")).to_be_disabled()
            t0 = time.monotonic()
            try:
                expect(nav.locator("#saida")).to_have_text("nunca", timeout=0.5)
                return "o expect passou com texto errado"
            except AssertionError as e:
                ok = "nunca" in str(e) and 0.4 < time.monotonic() - t0 < 2
            return ok
        t("10_wait_for_e_expect", esperas_e_expect)

        # ---- extração --------------------------------------------------------------------------------------
        def extrair_dict():
            r = nav.extract_all(".noticia", {"titulo": "h3", "autor": ".autor", "data": "time@datetime",
                                             "link": "a@href", "tags": [".tags li"]})
            ok = (len(r) == 3 and r[0] == {"titulo": "Chuva em São Paulo", "autor": "Ana", "data": "2026-12-24",
                                            "link": base + "/n/1", "tags": ["clima", "sp"]}
                  and r[2]["autor"] is None and r[2]["tags"] == [])
            return ok or r
        t("11_extract_all_dict", extrair_dict)

        def extrair_dataclass():
            @dataclasses.dataclass
            class Noticia:
                titulo: str = dataclasses.field(metadata={"seletor": "h3"})
                link: str = dataclasses.field(metadata={"seletor": "a@href"})
                autor: str = None
            r = nav.extract_all(".noticia", schema=Noticia)   # autor: sem seletor, usa .autor
            return (len(r) == 3 and r[1] == Noticia("Feira de livros", base + "/n/2", "Bia")) or r
        t("12_extract_all_dataclass", extrair_dataclass)

        def extrair_pydantic():
            try:
                from pydantic import BaseModel, Field
            except ImportError:
                if os.environ.get("VIGIA_EXIGIR_PYDANTIC"):
                    return "o Pydantic não está instalado (pip install .[extrair])"
                raise Pulado("pydantic não instalado")
            from typing import Optional

            class Noticia(BaseModel):
                titulo: str = Field(json_schema_extra={"seletor": "h3"})
                autor: str
                data: str = Field(json_schema_extra={"seletor": "time@datetime"})
                link: str = Field(json_schema_extra={"seletor": "a@href"})

            ok = nav.extract_all(".noticia", schema=Noticia, ignorar_invalidos=True)   # o 3º não tem autor
            try:
                nav.extract_all(".noticia", schema=Noticia)
                erro = False
            except Exception as e:
                erro = "autor" in str(e)
            um = nav.locator(".noticia").first.extract(schema=Noticia)
            return (len(ok) == 2 and ok[0].autor == "Ana" and ok[1].data == "2026-12-23" and erro
                    and um.titulo == "Chuva em São Paulo") or (ok, erro, um)
        t("13_extract_all_pydantic", extrair_pydantic)

        # ---- contextos -------------------------------------------------------------------------------------
        def contextos_isolados():
            c1, c2 = nav.new_context(), nav.new_context()
            a = c1.new_page(base + "/login?u=ana")
            b = c1.new_page(base + "/")
            c = c2.new_page(base + "/")
            ver = lambda tab: tab.http.get(base + "/api/eu").json()["sessao"]
            r = (ver(a), ver(b), ver(c), len(c1.pages), len(c2.pages), len(c1.cookies()), len(c2.cookies()),
                 len(nav.http.cookies(base)))
            c1.close()
            fechou = (a not in nav.tabs, c1 not in nav.contexts)
            c2.close()
            return (r, fechou) == (("ana", "ana", None, 2, 1, 1, 0, 0), (True, True)) or (r, fechou)
        t("14_contextos_isolados_e_compartilhados", contextos_isolados)

        def contexto_configurado():
            c = nav.new_context(user_agent="VigiaTeste/1.0", locale="en-US", extra_headers={"X-Teste": "sim"},
                                viewport=(500, 400), permissions=["geolocation"])
            p = c.new_page(base + "/")
            ua = p.execute_script("return navigator.userAgent")
            larg = p.execute_script("return innerWidth")
            perm = p.execute_async_script("navigator.permissions.query({name:'geolocation'}).then(s=>arguments[0](s.state))")
            api = p.http.get(base + "/api/eu").json()
            c.add_init_script("window.__marca = 42")
            p2 = c.new_page(base + "/")
            m = p2.execute_script("return window.__marca")
            c.clear_permissions()
            perm2 = p.execute_async_script("navigator.permissions.query({name:'geolocation'}).then(s=>arguments[0](s.state))")
            c.close()
            r = (ua, larg, perm, api["ua"], api["x"], (api["lang"] or "")[:5], m, perm2)
            return r == ("VigiaTeste/1.0", 500, "granted", "VigiaTeste/1.0", "sim", "en-US", 42, "prompt") or r
        t("15_contexto_ua_locale_headers_permissoes", contexto_configurado)

        def popups():
            c = nav.new_context()
            p = c.new_page(base + "/")
            p.execute_script("document.getElementById('capa').remove()")
            with c.expect_page(timeout=10) as info:
                p.get_by_role("button", name="Abrir janela").click()
            novo = info.value
            novo.wait_load()
            r = (novo.title, novo in c.pages, novo.opener is p, novo.browser_context_id == c.id)
            nav.get(base + "/")
            nav.execute_script("document.getElementById('capa').remove()")
            with nav.expect_page(timeout=10) as info2:
                nav.get_by_role("button", name="Abrir janela").click()
            r2 = info2.value.browser_context_id is None and info2.value in nav.tabs
            nav.close_tab(info2.value)
            c.close()
            return (r, r2) == (("Janela", True, True, True), True) or (r, r2)
        t("16_popups_entram_no_contexto", popups)

        def estado_salvo():
            c = nav.new_context()
            p = c.new_page(base + "/login?u=bia")
            p.get(base + "/")
            p.execute_script("localStorage.setItem('tema','escuro')")
            pasta = tempfile.mkdtemp()
            arq = os.path.join(pasta, "estado.json")
            c.storage_state(arq)
            c.close()
            d = nav.new_context(storage_state=arq)
            q = d.new_page(base + "/")
            r = (q.http.get(base + "/api/eu").json()["sessao"], q.execute_script("return localStorage.getItem('tema')"),
                 oct(os.stat(arq).st_mode & 0o777) if os.name == "posix" else "0o600")
            d.close()
            shutil.rmtree(pasta, ignore_errors=True)
            return r == ("bia", "escuro", "0o600") or r
        t("17_storage_state_do_contexto", estado_salvo)

        # ---- HTTP com a sessão -----------------------------------------------------------------------------
        def http_sessao():
            nav.get(base + "/login?u=caio")      # login pela página: cookie HttpOnly
            nav.get(base + "/")
            r1 = nav.http.get(base + "/api/eu").json()
            ua_pag = nav.execute_script("return navigator.userAgent")
            nav.http.get(base + "/api/marca")    # o servidor manda um cookie pelo HTTP: vai para a página
            r2 = nav.execute_script("return document.cookie")
            r3 = nav.http.get(base + "/redir")   # cookie no meio do redirecionamento
            r4 = nav.http.post(base + "/api/x", json={"a": 1}).json()
            r5 = nav.http.get(base + "/nao-existe")
            r = (r1["sessao"], r1["ua"] == ua_pag, "marca=azul" in r2, r3.json()["sessao"], r3.url.endswith("/api/eu"),
                 "saltou=1" in nav.execute_script("return document.cookie"), r4, r5.status, r5.ok)
            esperado = ("caio", True, True, "caio", True, True,
                        {"recebi": {"a": 1}, "tipo": "application/json", "sessao": "caio"}, 404, False)
            return r == esperado or r
        t("18_http_usa_e_atualiza_a_sessao", http_sessao)

        def http_download():
            pasta = tempfile.mkdtemp()
            try:
                c1 = nav.http.download(base + "/arquivo.bin", os.path.join(pasta, "sub"))
                c2 = nav.http.download(base + "/arquivo.bin", os.path.join(pasta, "sub"))
                ESTADO["falhas_download"] = 1      # a primeira tentativa cai no meio
                c3 = nav.http.download(base + "/arquivo.bin", pasta, nome="retomado.bin", retry=2)
                tam = [os.path.getsize(x) for x in (c1, c2, c3)]
                certo = open(c3, "rb").read() == bytes(range(256)) * 4096
                sobras = [f for f in os.listdir(pasta) if f.endswith(".parcial")]
                r = ([os.path.basename(x) for x in (c1, c2, c3)], tam, certo, sobras)
                return r == (["relatorio.bin", "relatorio (1).bin", "retomado.bin"], [1048576] * 3, True, []) or r
            finally:
                shutil.rmtree(pasta, ignore_errors=True)
        t("19_http_download_retoma_e_nao_sobrescreve", http_download)

        def element_locator_e_antigo():
            nav.get(base + "/")
            li = nav.find_element(By.CSS_SELECTOR, "li.noticia")
            a1 = li.locator("h3").inner_text()
            a2 = nav.find_element(By.CSS_SELECTOR, "h1").text      # a API antiga continua igual
            return (a1, a2) == ("Chuva em São Paulo", "Loja do Vigia") or (a1, a2)
        t("20_element_locator_e_api_antiga", element_locator_e_antigo)

        def leve():
            import subprocess
            r = subprocess.run([sys.executable, "-c", "import sys,vigia;print(','.join(m for m in "
                                "('vigia.contexto','vigia.cliente_http','pydantic','urllib.request') if m in sys.modules))"],
                               capture_output=True, text=True, cwd=os.path.join(os.path.dirname(__file__), ".."))
            # sem conferir o código de saída, um import quebrado (saída vazia) passaria no teste
            return (r.returncode == 0 and r.stdout.strip() in ("", "urllib.request")) or (r.stdout, r.stderr[-200:])
        t("21_import_nao_carrega_extras", leve)
    finally:
        nav.quit()
        srv.shutdown()
    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram" + (f", {len(pulados)} pulado(s)" if pulados else "")
          + (f"; falharam: {falhas}" if falhas else ""))
    return not falhas


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
