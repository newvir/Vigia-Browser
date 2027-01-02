#!/usr/bin/env python3
"""Testes da interface do site (pasta site/), montado numa pasta temporária e aberto com o próprio Vigia:

- sem JavaScript as seções, os exemplos e a comparação continuam na página;
- <head> com endereços completos (canonical, og:image, hreflang, sitemap), e nada é pedido a outro servidor;
- nada estoura a largura da tela nem corta título, de 320 a 1280 px, nos 10 idiomas;
- teclado, leitor de tela, contraste, botão de copiar, redirecionamento por idioma e página 404.

    python tests/test_060_site_ui.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, functools, http.server, importlib.util, json, os, re, subprocess, sys, tempfile, threading, time, warnings
import xml.etree.ElementTree as ET

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
from vigia import Navegador, __version__  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)
BASE = "https://newvir.github.io/Vigia-Browser/"
PASTAS = ["", "pt/", "es/", "zh/", "ja/", "hi/", "ru/", "fr/", "de/", "ko/"]
PAGINAS = ["index.html", "about.html", "migrate.html"]
# elementos visíveis que passam da tela (fora de uma caixa que rola) e textos maiores que a própria caixa
MEDE = """
const W = document.documentElement.clientWidth, ruins = [];
const rola = e => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement)
  if (getComputedStyle(p).overflowX !== 'visible') return true; return false; };
for (const e of document.querySelectorAll('body *')) {
  const r = e.getBoundingClientRect();
  if (r.width && r.height && !e.closest('.so-leitor') && (r.right > W + 1 || r.left < -1) && !rola(e)) ruins.push('fora: ' + e.outerHTML.slice(0, 80));
}
for (const e of document.querySelectorAll('h1,h2,h3,p,li,dd'))
  if (e.clientWidth && e.scrollWidth > e.clientWidth + 1 && !e.closest('.so-leitor')) ruins.push('cortado: ' + e.scrollWidth + '>' + e.clientWidth + ' ' + e.textContent.slice(0, 40));
return ruins.slice(0, 4);"""
CONTRASTE = """
const lum = c => { const [r, g, b] = c.match(/[\\d.]+/g).slice(0, 3).map(x => (x /= 255) <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4);
  return .2126 * r + .7152 * g + .0722 * b; };
const fundo = e => { for (; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor; if (c !== 'rgba(0, 0, 0, 0)') return c; } return 'rgb(255,255,255)'; };
const e = document.querySelector(arguments[0]), a = lum(getComputedStyle(e).color), b = lum(fundo(e));
return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);"""


class Servidor:
    """Serve a pasta como o GitHub Pages: o que não existe recebe o 404.html, com status 404."""

    def __init__(self, pasta):
        class H(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def send_error(self, code, message=None, explain=None):
                if code != 404:
                    return super().send_error(code, message, explain)
                with open(os.path.join(pasta, "404.html"), "rb") as f:
                    corpo = f.read()
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=pasta))
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}/"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default=os.environ.get("VIGIA_CHROME"))
    a = ap.parse_args()
    if importlib.util.find_spec("openpyxl") is None:
        print("PULADO tudo: o build do site precisa do openpyxl (pip install openpyxl)\n0/0 passaram, 1 pulado(s)")
        return
    resultados = []
    tmp = tempfile.TemporaryDirectory()
    pasta = os.path.join(tmp.name, "site")
    r = subprocess.run([sys.executable, os.path.join(RAIZ, "site", "build.py"), pasta], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=300)
    assert r.returncode == 0, r.stderr[-800:]
    srv = Servidor(pasta)

    def ler(nome):
        with open(os.path.join(pasta, nome), encoding="utf-8") as f:
            return f.read()

    def caso(nome, fn):
        nav = Navegador(a.chrome, timeout=30)
        try:
            fn(nav)
            resultados.append((nome, True)); print(f"  ok  {nome}", flush=True)
        except Exception as e:
            resultados.append((nome, False)); print(f"FALHA {nome}: {type(e).__name__}: {str(e)[:600]}", flush=True)
        finally:
            nav.quit()

    def ate(nav, js, prazo=5):
        fim = time.monotonic() + prazo
        while time.monotonic() < fim:
            try:
                if nav.execute_script("return !!(" + js + ")"):
                    return True
            except Exception:  # a página trocou de endereço no meio da pergunta
                pass
            time.sleep(0.05)
        return False

    def sem_javascript(nav):
        nav.cdp("Emulation.setScriptExecutionDisabled", {"value": True})
        nav.get(srv.url + "pt/index.html")
        visto = nav.cdp("DOMSnapshot.captureSnapshot", {"computedStyles": []})
        texto = " ".join(visto["strings"])
        for t in ("Gravar e reproduzir HAR", "nav.switch_to_tab", "puppeteer-core 26.3.0", "chromiumoxide", "DrissionPage"):
            assert t in texto, f"sem JavaScript, falta: {t}"
        # cada painel de linguagem ocupa lugar na tela: não basta estar escondido no HTML
        raiz = nav.cdp("DOM.getDocument")["root"]["nodeId"]
        for p in ("py", "node", "rust", "go", "java", "cs"):
            no = nav.cdp("DOM.querySelector", {"nodeId": raiz, "selector": "#p-" + p})["nodeId"]
            assert nav.cdp("DOM.getBoxModel", {"nodeId": no})["model"]["height"] > 100, p
        nav.cdp("Emulation.setScriptExecutionDisabled", {"value": False})

    def cabeca(nav):
        for d in PASTAS:
            for p in PAGINAS:
                h = ler(d + p)
                url = BASE + d + ("" if p == "index.html" else p)
                assert f'<link rel="canonical" href="{url}">' in h, (d, p, "canonical")
                assert f'<meta property="og:image" content="{BASE}vigia-og.jpg">' in h, (d, p, "og:image")
                assert 'name="twitter:card" content="summary_large_image"' in h, (d, p, "twitter:card")
                assert h.count('rel="alternate" hreflang=') == 11, (d, p, "hreflang")
                fora = re.findall(r'<(?:script|img|link rel="(?:stylesheet|preload|preconnect|icon)")[^>]*(?:src|href)="(https?:[^"]+)"', h)
                assert not fora, f"{d}{p} pede a outro servidor: {fora}"
            ld = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', ler(d + "index.html"), re.S).group(1))
            assert ld["softwareVersion"] == __version__ and ld["url"] == BASE + d, ld
        locs = [e.text for e in ET.fromstring(ler("sitemap.xml")).iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
        assert len(locs) == len(set(locs)) == 30 and BASE + "pt/about.html" in locs, locs[:4]
        css = ler("vigia.css")
        for f in re.findall(r"url\(([^)]+)\)", css):
            assert os.path.exists(os.path.join(pasta, f)), f"o CSS pede {f}, que não está no site"

    def cabe_na_tela(nav):
        erros = []
        nav.execute_script("return 1")
        for larg in (320, 375, 768, 1280):
            nav.set_viewport(larg, 800, mobile=larg < 1000)
            for d in PASTAS:
                for p in PAGINAS:
                    nav.get(srv.url + d + p if d else srv.url + p + "#x")
                    if not d and "index" in p:
                        nav.execute_script("localStorage.setItem('vigia-idioma', 'en')")
                    nav.execute_async_script("document.fonts.ready.then(arguments[arguments.length - 1])")
                    ruins = nav.execute_script(MEDE)
                    if ruins:
                        erros.append(f"{larg} px {d}{p}: {ruins}")
        nav.set_viewport(320, 700, mobile=True)
        for tema in ("dark", "light"):
            nav.emulate_media(color_scheme=tema)
            nav.get(srv.url + "pt/index.html")
            alto = nav.execute_script("return document.querySelector('nav').offsetHeight")
            if alto > 100:
                erros.append(f"o menu ocupa {alto} px no celular, tema {tema}")
        assert not erros, f"{len(erros)} páginas; " + " | ".join(erros[:3])

    def estrutura(nav):
        for p in PAGINAS:
            nav.get(srv.url + "de/" + p)
            niveis = nav.execute_script("return [...document.querySelectorAll('h1,h2,h3,h4')].map(h => +h.tagName[1])")
            assert niveis.count(1) == 1 and niveis[0] == 1, (p, niveis)
            assert all(b <= a + 1 for a, b in zip(niveis, niveis[1:])), (p, niveis)
            assert nav.execute_script("return document.querySelectorAll('main').length") == 1, f"{p} sem <main>"
            vazios = nav.execute_script("return [...document.querySelectorAll('th')].filter(t => !t.textContent.trim()).length")
            assert not vazios, f"{p}: cabeçalho de tabela vazio"

    def teclado(nav):
        nav.get(srv.url + "pt/index.html")
        nav.press_key("Tab")
        assert nav.execute_script("return document.activeElement.getAttribute('href')") == "#conteudo", "sem atalho para o conteúdo"
        nav.execute_script("document.querySelector('.idioma summary').focus()")
        nav.press_key("Enter")
        assert ate(nav, "document.querySelector('.idioma').open")
        nav.press_key("Tab")
        nav.press_key("Escape")
        assert ate(nav, "!document.querySelector('.idioma').open"), "ESC não fecha o menu de idiomas"
        assert nav.execute_script("return document.activeElement.tagName") == "SUMMARY", "o foco se perdeu ao fechar o menu"
        nav.execute_script("document.querySelector('.idioma').open = true")
        nav.execute_script("document.querySelector('h1').click()")
        assert ate(nav, "!document.querySelector('.idioma').open"), "clicar fora não fecha o menu de idiomas"
        nav.execute_script("document.querySelector('#aba-py').focus()")
        for tecla, aba in (("ArrowRight", "node"), ("End", "cs"), ("ArrowRight", "py"), ("End", "cs"), ("Home", "py")):
            nav.press_key(tecla)
            assert ate(nav, f"document.activeElement.id === 'aba-{aba}' && !document.querySelector('#p-{aba}').hidden"), tecla

    def copiar(nav):
        nav.get(srv.url + "index.html#como-usar")
        nav.execute_script("Object.defineProperty(navigator, 'clipboard', {configurable: true, value: {writeText: t => {window.copiado = t; return Promise.resolve()}}})")
        b = "document.querySelector('#passos .copiar')"
        nav.execute_script(f"{b}.click()")
        assert ate(nav, f"{b}.textContent === 'Copied'")
        nav.execute_script(f"{b}.click()")
        time.sleep(2)
        assert nav.execute_script(f"return {b}.textContent") == "Copy", "dois cliques deixam o botão em 'Copied' para sempre"
        assert nav.execute_script("return window.copiado").startswith("from vigia import"), nav.execute_script("return window.copiado")
        nav.capture_console()
        nav.execute_script("Object.defineProperty(navigator, 'clipboard', {configurable: true, value: undefined})")
        nav.execute_script(f"{b}.click()")
        assert ate(nav, f"{b}.textContent === 'Select and copy'", 2), f"sem a área de transferência: {nav.page_errors[:1]}"

    def contraste(nav):
        for tema in ("dark", "light"):
            nav.emulate_media(color_scheme=tema)
            for p, seletores in (("index.html", (".cmp .g th", ".copiar", ".cmp .nm", ".cifra b")), ("about.html", (".trilho i", ".versoes b"))):
                nav.get(srv.url + "pt/" + p)
                for s in seletores:
                    c = nav.execute_script(CONTRASTE, s)
                    assert c >= 4.5, f"{p} {s} no tema {tema}: contraste {c:.2f}, e o mínimo é 4,5"

    def idioma(nav):
        nav.set_locale("pt-BR")
        # a página troca de endereço no <head>, antes de carregar: navega pelo script e espera o destino
        nav.get("about:blank")
        nav.execute_script("const u = arguments[0]; setTimeout(() => location.href = u, 0)", srv.url + "index.html?de=teste#tutorial")
        assert ate(nav, "location.pathname === '/pt/index.html' && location.search === '?de=teste' && location.hash === '#tutorial'"), nav.current_url
        # abrir o inglês por um link do site, sem o click do menu (como o "abrir em nova guia")
        nav.execute_script("const a = document.createElement('a'); a.href = '../index.html'; document.body.append(a); a.click()")
        time.sleep(1)
        assert nav.execute_script("return location.pathname") == "/index.html", "quem escolhe o inglês volta para o português"
        nav.execute_script("localStorage.setItem('vigia-idioma', 'ja')")
        nav.get("about:blank")
        nav.execute_script("const u = arguments[0]; setTimeout(() => location.href = u, 0)", srv.url + "index.html")
        assert ate(nav, "location.pathname === '/ja/index.html'"), f"o idioma escolhido não vale na volta: {nav.current_url}"

    def nao_achou(nav):
        nav.get(srv.url + "de/uma/pagina/que/nao/existe")
        assert ate(nav, "document.documentElement.lang === 'de'")
        estado = nav.execute_script("""return {css: getComputedStyle(document.querySelector('nav')).position,
            imgs: [...document.images].filter(i => i.complete && !i.naturalWidth && i.loading !== 'lazy').length,
            casa: document.querySelector('[data-e=e_inicio]').getAttribute('href'), robo: !!document.querySelector('meta[name=robots]')}""")
        assert estado == {"css": "sticky", "imgs": 0, "casa": "de/index.html", "robo": True}, estado

    def versao_e_referencia(nav):
        h = ler("index.html")
        assert f"vigia-browser {__version__}</span>" in h and "vigia-browser 0.4.0" not in h + ler("vigia.js"), "o selo do Python tem versão velha"
        assert "<dt>Navegador()</dt>" in h, "a referência rápida mostra o preset leve como o normal"

    def sem_erros(nav):
        nav.capture_console()
        for d in ("", "ja/"):
            for p in PAGINAS:
                nav.get(srv.url + d + p)
        ruins = [c for c in nav.console_logs if c["type"] in ("error", "warning")] + nav.page_errors
        assert not ruins, ruins

    caso("tudo aparece sem JavaScript", sem_javascript)
    caso("head, dados estruturados e sitemap com endereço completo, sem pedir nada a fora", cabeca)
    caso("nada estoura nem corta de 320 a 1280 px, nos 10 idiomas", cabe_na_tela)
    caso("um h1, títulos em ordem, <main> e tabelas com cabeçalho", estrutura)
    caso("menu de idiomas, atalho e abas pelo teclado", teclado)
    caso("o botão de copiar volta ao texto dele e avisa quando não dá", copiar)
    caso("contraste AA nos dois temas", contraste)
    caso("redirecionamento por idioma respeita a escolha", idioma)
    caso("404 com visual e idioma certos em qualquer pasta", nao_achou)
    caso("versão do pacote no selo e preset padrão na referência", versao_e_referencia)
    caso("console sem erros", sem_erros)
    srv.http.shutdown()
    tmp.cleanup()
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
