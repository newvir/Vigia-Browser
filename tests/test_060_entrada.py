#!/usr/bin/env python3
"""Testes de regressão da entrada do usuário (0.6.0): teclado, mouse, clique, limpar e preencher.

    python tests/test_060_entrada.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, http.server, os, sys, threading, time, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, ".."))
from vigia import By, ElementNotInteractableException, Keys, Navegador  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)

PAGINA = """<!doctype html><meta charset=utf-8><style>*{font:16px monospace}</style><body>
<input id=i><input id=pre value=abc><input id=em type=email value="a@b"><input id=nu type=number value=12>
<textarea id=ta></textarea><div id=ce contenteditable>base</div><ul><li id=li contenteditable>item</li></ul>
<input id=dis disabled value=x><input id=ro readonly value=fixo>
<input id=dt type=date><input id=rg type=range value=3><input id=co type=color><div id=dv>div comum</div>
<form id=f onsubmit="return false"><input id=f1><input id=f2><button>ok</button></form>
<input id=al><button id=md>md</button><button id=db>db</button>
<select id=se><option>Alfa<option>Beta<option value=3>Gama</select>
<div style="width:215px" onclick="window.quem=event.target.id"><span id=antes>aaaaaaaaaaaaaa </span><a id=inl
href="#x">linkum linkdois</a> zzzz</div>
<div id=sh></div><div style="position:fixed;left:-500px;top:0;width:50px"><button id=fora>f</button></div>
<img id=im width=40 height=40 src="data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' width='40' height='40'/>">
<div id=esc style="display:none">e</div>
<script>
const $ = (x) => document.getElementById(x);
window.ev = [];
for (const t of ['keydown', 'keypress', 'keyup', 'input'])
  document.addEventListener(t, e => ev.push([t, e.key, e.code, e.keyCode, e.shiftKey, e.ctrlKey, e.location]), true);
document.addEventListener('mousedown', e => window.mdn = [e.shiftKey, e.clientX, e.clientY], true);
document.addEventListener('mouseup', e => window.mup = 1);
$('al').onkeydown = e => { if (e.key === 'Enter') alert('enter'); };
$('md').onmousedown = () => alert('md'); $('db').ondblclick = () => alert('db');
$('im').onmousedown = e => { e.preventDefault(); window.arrastou = 1; };
$('sh').attachShadow({mode: 'open'}).innerHTML = '<button id=sb>s</button>';
$('sh').shadowRoot.getElementById('sb').onclick = () => { window.sombra = 1; };
// Como o React faz num input controlado: troca o value do próprio elemento para saber o último valor que ele pôs.
// Um 'input' com o mesmo valor que já está guardado é ignorado.
const r = $('pre'), d = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value');
let guardado = r.value; window.estado = r.value;
Object.defineProperty(r, 'value', {configurable: true, get() { return d.get.call(this); },
                                   set(v) { guardado = '' + v; d.set.call(this, v); }});
r.addEventListener('input', () => { const v = d.get.call(r); if (v !== guardado) { guardado = v; window.estado = v; } });
</script>""".encode()


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(PAGINA)))
        self.end_headers()
        self.wfile.write(PAGINA)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", required=True)
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    resultados = []
    nav = Navegador(a.chrome)
    nav._conn.timeout = 10  # um alerta não tratado trava o comando até este prazo
    js = nav.execute_script

    def E(i):
        return nav.find_element(By.ID, i)

    def valor(i):
        return js("return document.getElementById(arguments[0]).value", i)

    def igual(obtido, esperado):
        assert obtido == esperado, f"{obtido!r} (esperado {esperado!r})"

    def recusa(fn, erro=ElementNotInteractableException):
        try:
            fn()
        except erro:
            return
        raise AssertionError(f"não lançou {erro.__name__}")

    def caso(nome, fn):
        t0 = time.monotonic()
        try:
            nav.get(url)
            fn()
            resultados.append((nome, True))
            print(f"  ok   {nome} ({time.monotonic() - t0:.1f} s)", flush=True)
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False))
            print(f"  ERRO {nome}: {type(e).__name__}: {str(e)[:250]}", flush=True)
            nav.keyboard.mods = 0
            if nav.current_tab._dialog:
                nav.accept_alert()

    def eventos_por_tecla():
        E("i").send_keys("a.Ç")
        ev = js("return ev")
        igual([e[0] for e in ev], ["keydown", "keypress", "input", "keyup"] * 3)
        igual([e[1:5] for e in ev if e[0] == "keydown"],
              [["a", "KeyA", 65, False], [".", "Period", 190, False], ["Ç", "", 0, False]])
        igual(valor("i"), "a.Ç")
        js("ev.length = 0")
        nav.keyboard.type("b")
        igual([e[0] for e in js("return ev")], ["keydown", "keypress", "input", "keyup"])

    def teclas_do_selenium():
        for nome, cod in dict(NULL=0xe000, CONTROL=0xe009, SHIFT=0xe008, ALT=0xe00a, HOME=0xe011, END=0xe010, DELETE=0xe017,
                              ARROW_LEFT=0xe012, ARROW_RIGHT=0xe014, PAGE_UP=0xe00e, PAGE_DOWN=0xe00f, INSERT=0xe016,
                              SPACE=0xe00d, NUMPAD0=0xe01a, NUMPAD9=0xe023, DIVIDE=0xe029, F1=0xe031, F12=0xe03c,
                              META=0xe03d).items():
            igual(ord(getattr(Keys, nome)), cod)
        E("i").send_keys("abcd", Keys.HOME, Keys.DELETE, Keys.ARROW_RIGHT, "X", Keys.END, Keys.ARROW_LEFT, "Y", Keys.NUMPAD5)
        igual(valor("i"), "bXcY5d")
        js("ev.length = 0")
        E("i").send_keys(Keys.F12, Keys.NUMPAD5)
        igual([e[1:4] + e[6:] for e in js("return ev") if e[0] == "keydown"],
              [["F12", "F12", 123, 0], ["5", "Numpad5", 101, 3]])

    def modificadores():
        i = E("i")
        i.send_keys("velho")
        i.send_keys(Keys.CONTROL, "a")
        i.send_keys("novo")
        igual(valor("i"), "novo")
        i.send_keys(Keys.CONTROL + "a" + Keys.NULL + "fim")
        igual(valor("i"), "fim")
        i.send_keys(Keys.SHIFT, "ab1", Keys.SHIFT, "c")
        igual(valor("i"), "fimAB!c")
        igual(nav.keyboard.mods, 0)

    def cursor_no_fim():
        for i, texto, esperado in (("pre", "d", "abcd"), ("em", ".c", "a@b.c"), ("nu", "3", "123")):
            E(i).send_keys(texto)
            igual(valor(i), esperado)
        E("ce").send_keys("X")
        igual(E("ce").text, "baseX")
        E("pre").send_keys(Keys.HOME)
        E("pre").send_keys("0")  # já tem o foco: o cursor fica onde está
        igual(valor("pre"), "0abcd")

    def nao_digita_no_campo_errado():
        for alvo in ("dis", "dv"):
            E("i").focus()
            recusa(lambda: E(alvo).send_keys("segredo"))
            igual(valor("i"), "")

    def nao_apaga_campo_travado():
        for alvo, v in (("ro", "fixo"), ("dis", "x")):
            recusa(E(alvo).clear)
            recusa(lambda: E(alvo).fill("novo"))
            igual(valor(alvo), v)

    def fill_por_tipo():
        for i, v in (("dt", "2026-12-25"), ("rg", "70"), ("co", "#ff0000")):
            E(i).fill(v)
            igual(valor(i), v)
        recusa(lambda: E("dt").fill("25/12/2026"), ValueError)
        E("i").fill(0)
        igual(valor("i"), "0")
        E("dt").clear()
        E("dt").send_keys("12252026")
        assert valor("dt"), "digitar a data não preencheu o campo"

    def fill_de_varias_linhas():
        js("$('ta').onkeydown = e => { window.teclas = (window.teclas || 0) + 1 }")
        E("ta").fill("a\tb\nc")
        igual(valor("ta"), "a\tb\nc")
        igual(js("return window.teclas || 0"), 0)  # num chat, Enter mandaria a mensagem pela metade
        E("ta").clear()
        E("ta").send_keys("a\r\nb\nc")
        igual(valor("ta"), "a\nb\nc")

    def clear_em_campo_controlado():
        E("pre").clear()
        igual(js("return [estado, $('pre').value]"), ["", ""])
        E("li").clear()
        igual(E("li").text, "")

    def emoji_e_acento():
        txt = "é👩\u200d👩\u200d👧❤️a\u0301ção 日本"
        for i in ("i", "ta"):
            E(i).send_keys(txt)
            igual(valor(i), txt)
        js("ev.length = 0")
        E("i").send_keys("x👍y")
        igual([e[0] for e in js("return ev")], ["keydown", "keypress", "input", "keyup", "input",
                                               "keydown", "keypress", "input", "keyup"])

    def alerta_nao_trava():
        for nome, fn in (("enter", lambda: E("al").send_keys("a", Keys.ENTER)), ("md", lambda: E("md").click()),
                         ("db", lambda: E("db").double_click())):
            t0 = time.monotonic()
            fn()
            assert time.monotonic() - t0 < 5, f"{nome}: esperou o prazo inteiro"
            igual(nav.current_tab._dialog["message"], nome)
            nav.accept_alert()
        E("i").click()

    def atalhos():
        recusa(lambda: nav.keyboard.press("Control+Nada"), ValueError)
        igual(nav.keyboard.mods, 0)
        E("i").focus()
        nav.keyboard.press("Control++")
        nav.keyboard.press("Shift+1"); nav.keyboard.press("Shift+a")
        igual(valor("i"), "!A")
        igual([e[1] for e in js("return ev") if e[0] == "keydown"], ["Control", "+", "Shift", "!", "Shift", "A"])

    def mouse_usa_o_teclado():
        nav.keyboard.down("Shift")
        nav.mouse.click(5, 5)
        nav.keyboard.up("Shift")
        igual(js("return mdn[0]"), True)
        E("i").click()
        igual([nav.mouse.x, nav.mouse.y][0] > 5, True)  # a roda do mouse rola onde foi o clique

    def link_em_duas_linhas():
        igual(js("return $('inl').getClientRects().length"), 2)
        E("inl").click()
        igual(js("return window.quem"), "inl")

    def clique_no_shadow_dom():
        E("sh").shadow_root.find_element(By.ID, "sb").click()
        igual(js("return window.sombra"), 1)

    def clique_fora_da_janela():
        recusa(E("fora").click)

    def arrastar():
        igual(E("im").drag_to(E("dv")), True)
        igual(js("return [window.arrastou, window.mup]"), [1, 1])
        recusa(lambda: E("dv").drag_to(E("esc")))
        igual(nav.mouse._buttons, 0)

    def select():
        E("se").select_option(3)
        igual(valor("se"), "3")
        E("se").send_keys("Be")
        igual(valor("se"), "Beta")

    caso("send_keys e keyboard.type mandam keydown, keypress, input e keyup", eventos_por_tecla)
    caso("Keys tem as teclas e os códigos do Selenium", teclas_do_selenium)
    caso("modificadores no send_keys", modificadores)
    caso("send_keys escreve no fim do campo", cursor_no_fim)
    caso("send_keys num elemento sem foco não escreve em outro campo", nao_digita_no_campo_errado)
    caso("clear e fill não mexem em campo desabilitado ou somente leitura", nao_apaga_campo_travado)
    caso("fill em data, range, cor e com número", fill_por_tipo)
    caso("fill com várias linhas não aperta Enter nem Tab", fill_de_varias_linhas)
    caso("clear avisa um campo controlado (React) e limpa <li contenteditable>", clear_em_campo_controlado)
    caso("emoji, acento separado e japonês entram inteiros", emoji_e_acento)
    caso("alert() aberto por tecla, mousedown ou duplo clique não trava", alerta_nao_trava)
    caso("atalhos: erro não prende o Ctrl, Control++ e Shift+1", atalhos)
    caso("o mouse usa os modificadores do teclado e sabe onde foi o clique", mouse_usa_o_teclado)
    caso("clique em link quebrado em duas linhas", link_em_duas_linhas)
    caso("clique dentro de shadow DOM", clique_no_shadow_dom)
    caso("clique em elemento fora da janela dá erro", clique_fora_da_janela)
    caso("drag_to em <img> com eventos de mouse e com alvo escondido", arrastar)
    caso("select: valor numérico e digitar a opção", select)
    nav.quit()
    srv.shutdown()
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
