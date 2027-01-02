#!/usr/bin/env python3
"""Testes dos localizadores da 0.6.0: papel, nome acessível, estados, rótulos, regex, combinação e espera de ação.
O resultado esperado de cada caso foi conferido com o Playwright 1.63 na mesma página.

    python tests/test_060_localizadores.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, os, re, sys, tempfile, threading, warnings

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import Navegador  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)

PAGINA = r"""<!doctype html><html lang=pt><meta charset=utf-8><title>t</title>
<body style="margin:20px;font:16px monospace"><script>window.log=[];const L=x=>log.push(x)</script>
<main>
<button id=svg><svg width=9 height=9><title>Fechar janela</title><path d=""/></svg></button>
<button id=br>Salvar<br>tudo</button>
<button id=ic><i title="Excluir"></i></button>
<button id=badge><span style="display:inline-block">Entrada</span><span style="display:inline-block">3</span></button>
<button id=cont><span style="display:contents">Contido</span></button>
<button id=refo aria-labelledby=esc>x</button><span id=esc hidden><i>Nome escondido</i></span>
<button id=refi><span aria-labelledby=esc>y</span></button>
<button id=oculto style="display:none"><span>Oculto dentro</span></button>
<button id=hifen>Configu&shy;ração</button><button id=zw>zero&#8203;largura</button>
<button id=papeis role="naoexiste button">Papel reserva</button><button id=desconhecido role=naoexiste>Papel da tag</button>
<button id=focavel role=none>Focável</button>
<ul id=lc style="display:contents"><li>um</li></ul>
<label>Senha <input type=password id=senha></label>
<label>Apelido <input id=apelido></label>
<label>Aceito os termos <input type=checkbox id=cx></label>
<input type=checkbox id=velho checked aria-checked=false aria-label=Velho>
<div role=switch id=sw>Chave</div>
<button id=abre aria-expanded=false>Menu</button>
<button id=pm aria-pressed=mixed>Negrito</button>
<select id=sel aria-label=Cor><option id=o1>Azul</option><option id=o2 selected>Verde</option></select>
<table><tr><th id=thl>Nome</th><td>Ana</td></tr></table>
<table role=grid><tr><td id=gc>célula</td></tr></table>
<table role=presentation><tr id=leiaute><td>leiaute</td></tr></table>
<div aria-disabled=true><button id=g1>no grupo</button><div aria-disabled=false><button id=g2>reativado</button></div></div>
<ul id=u1><li id=l1>a<ul><li id=l1a>b</li></ul></li></ul><ul id=u2><li id=l2>c</li></ul>
<p id=pa>ação</p><p id=pb>acao 7</p>
<div id=hosp></div>
<x-b id=xb><span>Web comp</span></x-b>
</main>
<p style="width:230px">aaaaaaaaaaaaaaa <a id=quebra href="javascript:void 0" onclick="L('quebra')">link que quebra</a> bbb bbbbbbb</p>
<button id=bd disabled><span>Enviar pedido</span></button>
<input type=date id=dt><div style="position:fixed;left:-500px;top:9px;width:50px" id=fora onclick="L('fora')">fora</div>
<div style="height:1500px"></div>
<div id=longe style="position:relative;width:200px;height:60px" onclick="L(event.offsetX+','+event.offsetY)">l</div>
<i id=tampa style="position:relative;display:block;left:0;top:-60px;width:40px;height:0;background:red"></i>
<div id=alto style="height:4000px" onclick="L('alto')">alto</div>
<script>
document.getElementById('hosp').attachShadow({mode:'open'}).innerHTML='<p>Texto na sombra</p>';
const xb=document.getElementById('xb');xb.attachShadow({mode:'open'}).innerHTML='<button id=xi><slot></slot></button>';
xb.onclick=()=>L('xb');const bd=document.getElementById('bd');bd.onclick=()=>L('enviar');
</script></body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default=None)
    a = ap.parse_args()
    resultados = []
    arq = os.path.join(tempfile.mkdtemp(), "p.html")
    with open(arq, "w", encoding="utf-8") as f:
        f.write(PAGINA)
    nav = Navegador(a.chrome)

    def ids(loc):
        return [e._value("function(){return this.id}") for e in loc.element_handles()]

    def igual(obtido, esperado):
        assert obtido == esperado, f"esperado {esperado!r}, veio {obtido!r}"

    def erro(tipo, f):
        try:
            f()
        except tipo as e:
            return str(e)
        raise AssertionError(f"devia dar {tipo.__name__}")

    def caso(nome, f):
        try:
            nav.get("file://" + arq)
            f()
            resultados.append(True)
            print("ok   ", nome)
        except Exception as e:
            resultados.append(False)
            print("FALHOU", nome, "->", type(e).__name__, str(e)[:300])

    papel, log = nav.get_by_role, lambda: nav.execute_script("return window.log")

    def nomes():
        for nome, id_ in (("Fechar janela", "svg"), ("Salvar tudo", "br"), ("Excluir", "ic"), ("Entrada 3", "badge"),
                          ("Contido", "cont")):
            igual(ids(papel("button", name=nome, exact=True)), [id_])
        igual(ids(papel("button", name="Nome escondido", exact=True)), ["refo", "refi"])
        igual(ids(papel("button", name="Oculto dentro", include_hidden=True)), ["oculto"])

    def invisiveis():
        igual(ids(papel("button", name="Configuração", exact=True)), ["hifen"])
        igual(ids(nav.get_by_text("zerolargura")), ["zw"])

    def papeis():
        igual(ids(papel("button", name="Papel")), ["papeis", "desconhecido"])
        igual(ids(papel("button", name="Focável")), ["focavel"])
        assert "lc" in ids(papel("list")), "lista com display:contents"
        igual(ids(papel("textbox", name="Senha")), ["senha"])
        igual(ids(papel("option", name="Verde", selected=True)), ["o2"])

    def tabelas():
        igual(ids(papel("rowheader", name="Nome")), ["thl"])
        igual((ids(papel("gridcell")), ids(papel("cell", name="célula"))), (["gc"], ["gc"]))
        igual(papel("row", name="leiaute").count(), 0)

    def estados():
        igual(ids(papel("button", expanded=False)), ["abre"])
        igual((ids(papel("button", name="Negrito", pressed=False)), ids(papel("button", pressed="mixed"))), ([], ["pm"]))
        igual(ids(papel("switch", checked=False)), ["sw"])
        igual(ids(papel("checkbox", checked=True)), ["velho"])
        igual((ids(papel("button", name="no grupo", disabled=True)), ids(papel("button", name="reativado", disabled=False))),
              (["g1"], ["g2"]))

    def rotulo_sem_valor():
        c = nav.get_by_label("Apelido", exact=True)
        c.fill("Zé")
        igual(c.input_value(timeout=1), "Zé")
        igual(papel("textbox", name="Apelido", exact=True).count(), 1)

    def regex():
        igual(ids(nav.get_by_text(re.compile(r"^\w+$")).and_(nav.locator("#pa"))), ["pa"])
        igual(ids(nav.get_by_text(re.compile(r"(?i)\AAÇÃO\Z"))), ["pa"])
        igual(ids(nav.get_by_text(re.compile(r"(?P<p>acao) [\w]"))), ["pb"])
        igual(ids(nav.get_by_text(re.compile(r"\bção"))), [])
        erro(ValueError, lambda: nav.get_by_text(re.compile("a b", re.X)))
        assert "regex" in erro(Exception, lambda: nav.get_by_text(re.compile("a(?#nota)")).count())

    def combinar():
        igual(ids(nav.locator("#pb").or_(nav.locator("#pa"))), ["pa", "pb"])
        igual(ids(nav.locator("#u1, #u2").locator(nav.locator("li").first)), ["l1", "l2"])
        igual(ids(nav.locator("#u1").locator(nav.locator("li").or_(nav.locator("#pa")))), ["l1", "l1a"])
        igual(ids(nav.locator("#u1").locator("> li")), ["l1"])
        igual(ids(nav.locator("#u2").locator("//li")), ["l2"])
        igual(ids(nav.locator("#l2").locator("..")), ["u2"])
        el = nav.find_element("css selector", "#u2")
        igual(ids(el.locator("li").or_(nav.locator("#pa"))), ["l2", "pa"])
        igual(ids(nav.locator("div").filter(has_text="Texto na sombra")), ["hosp"])

    def posicao_com_rolagem():
        alvo = nav.locator("#longe")
        alvo.click(timeout=2, position=(7, 9))
        igual(log(), ["7,9"])
        nav.execute_script("document.getElementById('tampa').style.height='40px'")
        msg = erro(TimeoutError, lambda: alvo.click(timeout=0.4, position=(20, 20)))
        assert "por cima" in msg, msg

    def filho_de_desabilitado():
        nav.execute_script("setTimeout(()=>{bd.disabled=false},500)")
        span = nav.get_by_text("Enviar pedido")
        igual(span.is_enabled(), False)
        span.click(timeout=5)
        igual(log(), ["enviar"])
        assert "desabilitado" in erro(TimeoutError, lambda: nav.locator("#g1").click(timeout=0.3))

    def marcar():
        nav.locator("#velho").check(timeout=2)
        igual(nav.execute_script("return document.getElementById('velho').checked"), True)
        nav.get_by_text("Aceito os termos").check(timeout=2)
        igual(nav.execute_script("return document.getElementById('cx').checked"), True)

    def ponto_do_clique():
        nav.locator("#quebra").click(timeout=2)
        papel("button", name="Web comp").click(timeout=2)
        igual(log(), ["quebra", "xb"])
        nav.execute_script("document.getElementById('alto').scrollIntoView()")
        nav.locator("#alto").click(timeout=2)
        igual(log(), ["quebra", "xb", "alto"])
        assert "fora" in erro(TimeoutError, lambda: nav.locator("#fora").click(timeout=0.4))

    def data():
        d = nav.locator("#dt")
        d.fill("2026-12-30")
        erro(ValueError, lambda: d.fill("31/12/2026"))
        igual(d.input_value(), "2026-12-30")
        # Como o React: troca o setter da instância e ignora o evento se o valor passou por ele.
        nav.execute_script("""const d=document.getElementById('dt'),p=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value');
            let visto=d.value;Object.defineProperty(d,'value',{get(){return p.get.call(this)},set(v){visto=v;p.set.call(this,v)}});
            d.addEventListener('input',()=>{if(p.get.call(d)!==visto)L('mudou')})""")
        d.fill("2026-12-31")
        igual(log(), ["mudou"])

    def contents_visivel():
        igual(nav.locator("#lc").is_visible(), True)

    def navegacao_no_meio():
        # Dez páginas que se redirecionam sozinhas enquanto o localizador procura: a busca recomeça na página nova.
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                n = int(self.path[1:]) if self.path[1:].isdigit() else 0
                resto = "<p>Pronto</p>" if n == 10 else f"<script>setTimeout(()=>location.href='/{n + 1}',{20 + n * 3})</script>"
                corpo = f"<h1>{n}</h1>{resto}".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            for _ in range(12):
                nav.execute_script(f"location.href='http://127.0.0.1:{srv.server_address[1]}/0'")
                nav.get_by_text("Pronto").click(timeout=20)
                nav.get("about:blank")
        finally:
            srv.shutdown()
            srv.server_close()

    try:
        caso("nome acessível: svg, <br>, title do filho, inline-block, display:contents, aria-labelledby", nomes)
        caso("hífen opcional e espaço de largura zero não atrapalham", invisiveis)
        caso("papel: reserva, none em focável, display:contents, senha, option de lista fechada", papeis)
        caso("papel em tabelas: rowheader, gridcell, leiaute", tabelas)
        caso("estados: expanded, pressed, checked, disabled", estados)
        caso("o valor digitado não entra no rótulo do próprio campo", rotulo_sem_valor)
        caso("regex do Python: \\w com acento, \\A \\Z, (?i), (?P<>), e erro claro", regex)
        caso("or_ na ordem da página, locator(locator), '> li', '//li', '..'", combinar)
        caso("click(position=) com a página rolada e com algo por cima do ponto", posicao_com_rolagem)
        caso("texto dentro de botão desabilitado espera o botão", filho_de_desabilitado)
        caso("check() em rótulo e com aria-checked velho", marcar)
        caso("ponto do clique: link quebrado, <slot>, elemento alto, fora da janela", ponto_do_clique)
        caso("fill() de data: formato errado avisa; evento chega ao React", data)
        caso("display:contents é visível", contents_visivel)
        caso("a página navega no meio da busca", navegacao_no_meio)
    finally:
        nav.quit()
    print(f"\n{sum(resultados)}/{len(resultados)} passaram")
    sys.exit(0 if all(resultados) else 1)


if __name__ == "__main__":
    main()
