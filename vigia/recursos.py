"""Recursos extras (no estilo de Puppeteer/Playwright/Selenium) adicionados às classes principais."""
import base64
import collections
import logging
import fnmatch
import http.client
import json
import os
import tempfile
import threading
import time
import unicodedata
import urllib.parse
from concurrent import futures

from .cdp import CDPError, UnexpectedAlertOpenException

log = logging.getLogger("vigia")

# -- teclado ----------------------------------------------------------------------
_MOD = {"Alt": 1, "Control": 2, "Ctrl": 2, "Meta": 4, "Command": 4, "Shift": 8}
_NOMES = {  # nome -> (key, code, keyCode, texto)
    "Enter": ("Enter", "Enter", 13, "\r"), "Tab": ("Tab", "Tab", 9, ""), "Backspace": ("Backspace", "Backspace", 8, ""),
    "Delete": ("Delete", "Delete", 46, ""), "Escape": ("Escape", "Escape", 27, ""), "Space": (" ", "Space", 32, " "),
    "ArrowUp": ("ArrowUp", "ArrowUp", 38, ""), "ArrowDown": ("ArrowDown", "ArrowDown", 40, ""),
    "ArrowLeft": ("ArrowLeft", "ArrowLeft", 37, ""), "ArrowRight": ("ArrowRight", "ArrowRight", 39, ""),
    "Home": ("Home", "Home", 36, ""), "End": ("End", "End", 35, ""), "PageUp": ("PageUp", "PageUp", 33, ""),
    "PageDown": ("PageDown", "PageDown", 34, ""), "Insert": ("Insert", "Insert", 45, ""),
    "Shift": ("Shift", "ShiftLeft", 16, ""), "Control": ("Control", "ControlLeft", 17, ""),
    "Alt": ("Alt", "AltLeft", 18, ""), "Meta": ("Meta", "MetaLeft", 91, ""),
}
for _i in range(1, 13):
    _NOMES[f"F{_i}"] = (f"F{_i}", f"F{_i}", 111 + _i, "")

# Teclas que escrevem, no teclado americano: caractere -> (code, keyCode, precisa de Shift)
_TECLAS = {" ": ("Space", 32, False)}
_COM_SHIFT = {}  # o que a tecla escreve com o Shift apertado: "1" -> "!"
for _c in "abcdefghijklmnopqrstuvwxyz":
    _TECLAS[_c], _TECLAS[_c.upper()] = ("Key" + _c.upper(), ord(_c) - 32, False), ("Key" + _c.upper(), ord(_c) - 32, True)
    _COM_SHIFT[_c] = _c.upper()
for _par, _code, _kc in [(d + s, "Digit" + d, ord(d)) for d, s in zip("0123456789", ")!@#$%^&*(")] + [
        ("`~", "Backquote", 192), ("-_", "Minus", 189), ("=+", "Equal", 187), ("[{", "BracketLeft", 219),
        ("]}", "BracketRight", 221), ("\\|", "Backslash", 220), (";:", "Semicolon", 186), ("'\"", "Quote", 222),
        (",<", "Comma", 188), (".>", "Period", 190), ("/?", "Slash", 191)]:
    _TECLAS[_par[0]], _TECLAS[_par[1]] = (_code, _kc, False), (_code, _kc, True)
    _COM_SHIFT[_par[0]] = _par[1]

# Teclas especiais do send_keys (os mesmos códigos do Keys do Selenium) -> (key, code, keyCode, texto)
_KEYS = {
    "\ue001": ("Cancel", "Abort", 3, ""), "\ue002": ("Help", "Help", 47, ""), "\ue003": _NOMES["Backspace"],
    "\ue004": _NOMES["Tab"], "\ue005": ("Clear", "NumLock", 12, ""), "\ue006": _NOMES["Enter"], "\ue007": _NOMES["Enter"],
    "\ue008": _NOMES["Shift"], "\ue009": _NOMES["Control"], "\ue00a": _NOMES["Alt"], "\ue00b": ("Pause", "Pause", 19, ""),
    "\ue00c": _NOMES["Escape"], "\ue00d": _NOMES["Space"], "\ue00e": _NOMES["PageUp"], "\ue00f": _NOMES["PageDown"],
    "\ue010": _NOMES["End"], "\ue011": _NOMES["Home"], "\ue012": _NOMES["ArrowLeft"], "\ue013": _NOMES["ArrowUp"],
    "\ue014": _NOMES["ArrowRight"], "\ue015": _NOMES["ArrowDown"], "\ue016": _NOMES["Insert"], "\ue017": _NOMES["Delete"],
    "\ue018": (";", "Semicolon", 186, ";"), "\ue019": ("=", "Equal", 187, "="),
    "\ue024": ("*", "NumpadMultiply", 106, "*"), "\ue025": ("+", "NumpadAdd", 107, "+"),
    "\ue026": (",", "NumpadComma", 108, ","), "\ue027": ("-", "NumpadSubtract", 109, "-"),
    "\ue028": (".", "NumpadDecimal", 110, "."), "\ue029": ("/", "NumpadDivide", 111, "/"),
    "\ue03d": _NOMES["Meta"], "\ue040": ("ZenkakuHankaku", "Backquote", 244, ""),
    "\ue050": ("Shift", "ShiftRight", 16, ""), "\ue051": ("Control", "ControlRight", 17, ""),
    "\ue052": ("Alt", "AltRight", 18, ""), "\ue053": ("Meta", "MetaRight", 92, ""),
    "\n": _NOMES["Enter"], "\r": _NOMES["Enter"], "\t": _NOMES["Tab"],
}
for _i in range(10):
    _KEYS[chr(0xe01a + _i)] = (str(_i), f"Numpad{_i}", 96 + _i, str(_i))
for _i in range(1, 13):
    _KEYS[chr(0xe030 + _i)] = _NOMES[f"F{_i}"]
_SOLTAR = "\ue000"  # Keys.NULL: solta os modificadores apertados no send_keys


def _def_tecla(nome):
    nome = {"Ctrl": "Control", "Command": "Meta", "Esc": "Escape"}.get(nome, nome)
    if nome in _NOMES:
        return _NOMES[nome]
    if len(nome) == 1:
        code, kc, _ = _TECLAS.get(nome, ("", 0, False))  # fora do teclado americano (ç, ã): só o caractere
        return (nome, code, kc, nome)
    raise ValueError(f"tecla desconhecida: {nome}")


def _tem_tecla(texto, i):
    """O caractere texto[i] vira uma tecla? Emoji, chinês, japonês e letra com acento separado (a + U+0301) não: eles
    entram inteiros, como o texto que um teclado de celular ou um IME insere."""
    def junta(c):  # gruda no caractere anterior
        return c == "\u200d" or unicodedata.category(c)[0] == "M"
    c = texto[i]
    return c in _TECLAS or (c.isprintable() and ord(c) < 0x2000 and not junta(c)) if (
        i + 1 >= len(texto) or not junta(texto[i + 1])) else False


def _enviar_entrada(tab, metodo, eventos, exigir=True):
    """Manda eventos de teclado ou mouse em sequência, sem esperar a resposta de cada um, e espera todas no fim.
    Se um deles abrir um alert(), o Chrome só responde depois que o alerta for fechado: então volta na hora, com False.
    Passou do prazo: TimeoutError (ou False, com exigir=False)."""
    if getattr(tab, "_caiu", False):
        tab._send(metodo, eventos[0])  # lança o erro de aba caída
    if tab._dialog is not None:  # já havia um alerta aberto: o Chrome não responderia
        for p in eventos:
            tab._send(metodo, p)  # lança UnexpectedAlertOpenException, menos ao soltar tecla ou botão
        return False
    tab._dialog_event.clear()
    futs = [tab._conn.send_async(metodo, p, tab.session_id) for p in eventos]
    fim = time.monotonic() + tab._conn.timeout
    while True:
        faltam = futures.wait(futs, timeout=0.02).not_done
        if not faltam:
            try:
                for f in futs:
                    f.result()
            except UnexpectedAlertOpenException:  # o alerta que um destes eventos abriu
                return False
            return True
        if tab._dialog_event.is_set():
            if tab._dialog is not None:
                return False
            tab._dialog_event.clear()  # outra thread já fechou o alerta: a resposta vem
        if time.monotonic() >= fim:
            if exigir:
                raise TimeoutError(f"o Chrome não respondeu {metodo} em {tab._conn.timeout}s")
            return False


class Teclado:
    """tab.keyboard.press("Control+A"), down/up, type("texto"), insert_text("texto")."""

    def __init__(self, tab):
        self.tab, self.mods = tab, 0

    def _params(self, tipo, tecla, mods=0):
        key, code, kc, txt = tecla
        mods |= self.mods
        if mods & 8 and not code.startswith("Numpad"):
            key, txt = _COM_SHIFT.get(key, key), _COM_SHIFT.get(txt, txt)
        if mods & ~8 and txt:  # com Ctrl/Alt/Meta não insere texto
            txt = ""
        p = {"type": ("keyDown" if txt else "rawKeyDown") if tipo == "down" else "keyUp", "key": key, "code": code,
             "windowsVirtualKeyCode": kc, "nativeVirtualKeyCode": kc, "modifiers": mods}
        if code.startswith("Numpad"):
            p["isKeypad"] = True
        elif key in _MOD:
            p["location"] = 2 if code.endswith("Right") else 1
        if tipo == "down" and txt:
            p["text"] = p["unmodifiedText"] = txt
        # Atalhos de edição comuns (no Linux/Windows o Chrome headless não os aplica sozinho)
        if tipo == "down" and mods & 6 and len(key) == 1:
            cmd = {"a": "selectAll", "c": "copy", "x": "cut", "v": "paste", "z": "redo" if mods & 8 else "undo",
                   "y": "redo"}.get(key.lower())
            if cmd:
                p["commands"] = [cmd]
        return p

    def _ev(self, tipo, nome):
        return _enviar_entrada(self.tab, "Input.dispatchKeyEvent", [self._params(tipo, _def_tecla(nome))])

    def down(self, nome):
        _def_tecla(nome)  # nome errado não pode deixar o modificador apertado
        if nome in _MOD:
            self.mods |= _MOD[nome]
        self._ev("down", nome)

    def up(self, nome):
        if nome in _MOD:
            self.mods &= ~_MOD[nome]
        self._ev("up", nome)

    def press(self, combo):
        partes = combo[:-2].split("+") + ["+"] if combo.endswith("++") else combo.split("+") if combo != "+" else ["+"]
        for p in partes:
            _def_tecla(p)
        try:
            for p in partes[:-1]:
                self.down(p)
            self.down(partes[-1]); self.up(partes[-1])
        finally:
            for p in reversed(partes[:-1]):
                self.up(p)

    def type(self, texto):
        """Digita tecla por tecla, com keydown, keypress, input e keyup. Aceita as teclas de Keys, e os modificadores
        (Keys.CONTROL + "a") valem até Keys.NULL ou o fim do texto, como no send_keys do Selenium."""
        texto = str(texto).replace("\r\n", "\n")
        antes, fila, solto = self.mods, [], ""

        def soltar_fila():  # insertText e teclas vão por caminhos diferentes no Chrome: um espera o outro
            nonlocal fila, solto
            ok = True
            if fila:
                ok = _enviar_entrada(self.tab, "Input.dispatchKeyEvent", fila)
                fila = []
            if ok and solto:
                ok = _enviar_entrada(self.tab, "Input.insertText", [{"text": solto}])
                solto = ""
            return ok

        def tecla(def_, mods=0):
            fila.extend((self._params("down", def_, mods), self._params("up", def_, mods)))

        ok, i = True, 0
        try:
            for i, c in enumerate(texto):
                especial = _KEYS.get(c)
                if c == _SOLTAR:
                    fila += self._soltar_mods(antes)
                elif especial or _tem_tecla(texto, i):
                    if solto:
                        ok = soltar_fila()
                    if especial and especial[0] in _MOD:
                        m = _MOD[especial[0]]  # a mesma tecla de novo solta o modificador, como no chromedriver
                        self.mods ^= m
                        fila.append(self._params("down" if self.mods & m else "up", especial))
                    elif especial:
                        tecla(especial)
                        ok = ok and soltar_fila()  # Enter e Tab mudam de página ou de campo: espera antes de seguir
                    else:
                        code, kc, shift = _TECLAS.get(c, ("", 0, False))
                        tecla((c, code, kc, c), 8 if shift and not self.mods else 0)
                else:
                    if fila:
                        ok = soltar_fila()
                    solto += c
                if len(fila) >= 64:
                    ok = ok and soltar_fila()
                if not ok:
                    break
            ok = ok and soltar_fila()
            if not ok and i + 1 < len(texto):
                log.warning("um alerta abriu durante a digitação: %d caracteres não foram digitados", len(texto) - i - 1)
        finally:
            soltas = self._soltar_mods(antes)
            if soltas:
                if ok:
                    _enviar_entrada(self.tab, "Input.dispatchKeyEvent", soltas)
                else:  # com o alerta aberto o Chrome não responde: as teclas soltam quando ele fechar
                    for p in soltas:
                        self.tab._conn.send_async("Input.dispatchKeyEvent", p, self.tab.session_id)

    def _soltar_mods(self, antes):
        """Eventos que soltam os modificadores apertados desde `antes`."""
        evs = []
        for nome in ("Shift", "Control", "Alt", "Meta"):
            if self.mods & ~antes & _MOD[nome]:
                self.mods &= ~_MOD[nome]
                evs.append(self._params("up", _NOMES[nome]))
        return evs

    def insert_text(self, texto):
        """Insere o texto de uma vez, sem eventos de teclado (só beforeinput e input), como colar."""
        _enviar_entrada(self.tab, "Input.insertText", [{"text": str(texto)}])


class Mouse:
    """tab.mouse.move(x, y, steps), down(), up(), click(x, y), wheel(dx, dy)."""

    def __init__(self, tab):
        self.tab, self.x, self.y = tab, 0.0, 0.0

    def _ev(self, tipo, **kw):
        p = {"type": tipo, "x": self.x, "y": self.y, "modifiers": self.tab.keyboard.mods}
        p.update(kw)
        return _enviar_entrada(self.tab, "Input.dispatchMouseEvent", [p])

    def move(self, x, y, steps=1):
        x0, y0 = self.x, self.y
        for i in range(1, steps + 1):
            self.x, self.y = x0 + (x - x0) * i / steps, y0 + (y - y0) * i / steps
            self._ev("mouseMoved", buttons=getattr(self, "_buttons", 0))

    def down(self, button="left", clicks=1):
        self._buttons = {"left": 1, "right": 2, "middle": 4}[button]
        return self._ev("mousePressed", button=button, clickCount=clicks, buttons=self._buttons)

    def up(self, button="left", clicks=1):
        self._buttons = 0
        return self._ev("mouseReleased", button=button, clickCount=clicks)

    def click(self, x, y, button="left", clicks=1):
        self.x, self.y = x, y
        for c in range(1, clicks + 1):
            self.down(button, c); self.up(button, c)

    def wheel(self, dx=0, dy=0):
        self._ev("mouseWheel", deltaX=dx, deltaY=dy)


# -- elemento -----------------------------------------------------------------------
class ElementoExtras:
    def _xy(self):
        """O ponto do clique; espera o elemento ficar visível e livre, pelo prazo do implicitly_wait."""
        return self._esperar_interagir(self._center)

    def double_click(self):
        x, y = self._xy()
        self._clicar_xy(x, y, cliques=2)

    def context_click(self):
        x, y = self._xy()
        self._clicar_xy(x, y, button="right")

    def focus(self):
        self._value("function(){this.focus()}")

    def scroll_into_view(self):
        self._value("function(){this.scrollIntoView({block:'center',inline:'center'})}")

    @property
    def rect(self):
        return self._value("function(){const r=this.getBoundingClientRect();"
                           "return {x:r.left+scrollX,y:r.top+scrollY,width:r.width,height:r.height}}")

    @property
    def location(self):
        r = self.rect
        return {"x": r["x"], "y": r["y"]}

    @property
    def size(self):
        r = self.rect
        return {"width": r["width"], "height": r["height"]}

    def value_of_css_property(self, nome):
        return self._value("function(n){return getComputedStyle(this).getPropertyValue(n)}", nome)

    def inner_html(self):
        return self._value("function(){return this.innerHTML}")

    def drag_to(self, alvo, steps=5):
        """Arrastar e soltar. Funciona com drag-and-drop do HTML5 (draggable=true) e com
        arrastos feitos à mão em JS (mousedown/mousemove/mouseup), como sliders e listas ordenáveis."""
        t = self._tab
        if self._value("function(){return this.draggable===true||this.getAttribute('draggable')==='true'}"):
            # HTML5: o Chrome não inicia arrasto nativo a partir de eventos sintéticos de mouse,
            # então disparamos a sequência de eventos de arrasto com um DataTransfer compartilhado.
            self.scroll_into_view()
            ok = self._scope._send("Runtime.callFunctionOn", {"objectId": self._oid, "returnByValue": True, "arguments": [{"objectId": alvo._oid}],
                "functionDeclaration": """function(alvo){
                const dt=new DataTransfer(); const r1=this.getBoundingClientRect(), r2=alvo.getBoundingClientRect();
                const ev=(el,tipo,r)=>el.dispatchEvent(new DragEvent(tipo,{bubbles:true,cancelable:true,composed:true,
                    dataTransfer:dt,clientX:r.left+r.width/2,clientY:r.top+r.height/2}));
                ev(this,'dragstart',r1); ev(alvo,'dragenter',r2); const aceitou=!ev(alvo,'dragover',r2);
                if(aceitou){ev(alvo,'drop',r2)}else{ev(alvo,'dragleave',r2)} ev(this,'dragend',r2); return aceitou}"""})
            # <img> e <a> são draggable por padrão: sem o atributo, a página pode arrastar com eventos de mouse
            if ok["result"].get("value") or self._value("function(){return this.getAttribute('draggable')==='true'}"):
                return bool(ok["result"].get("value"))
        x1, y1 = self._center()
        t.mouse.move(x1, y1)
        t.mouse.down()
        try:
            x2, y2 = alvo._center()
            t.mouse.move(x2, y2, steps=steps)
        finally:  # se o alvo não servir, o botão não pode ficar apertado
            t.mouse.up()
        return True

    def upload(self, *caminhos):
        """Escolhe arquivos num <input type=file> (como send_keys(caminho) no Selenium)."""
        arqs = [os.path.abspath(c) for c in caminhos]
        for a in arqs:
            if not os.path.exists(a):
                raise FileNotFoundError(a)
        self._scope._send("DOM.setFileInputFiles", {"files": arqs, "objectId": self._oid})

    def select_option(self, value=None, text=None, index=None):
        """Escolhe uma opção de um <select> por valor, texto visível ou posição (como o Select do Selenium)."""
        ok = self._value("""function(v,t,i){
            const o=Array.from(this.options).find((o,k)=> v!==null? o.value===String(v) : t!==null? o.text.trim()===t : k===i);
            if(!o) return false; o.selected=true;
            this.dispatchEvent(new Event('input',{bubbles:true}));this.dispatchEvent(new Event('change',{bubbles:true}));
            return true}""", value, text, index)
        if not ok:
            raise ValueError("opção não encontrada")

    @property
    def selected_options(self):
        return self._value("function(){return Array.from(this.selectedOptions).map(o=>o.text)}")

    @property
    def shadow_root(self):
        ro = self._scope._send("Runtime.callFunctionOn", {"functionDeclaration": "function(){return this.shadowRoot}",
                                                         "objectId": self._oid})["result"]
        if ro.get("subtype") == "null" or "objectId" not in ro:
            raise ValueError("o elemento não tem shadow root aberto")
        return ShadowRoot(self._scope, ro["objectId"])


class ShadowRoot:
    def __init__(self, scope, oid):
        self._scope, self._oid = scope, oid

    def find_element(self, by="css selector", value=None, timeout=0):
        return self._scope._find(by, value, False, root_oid=self._oid, timeout=timeout)

    def find_elements(self, by="css selector", value=None, timeout=0):
        return self._scope._find(by, value, True, root_oid=self._oid, timeout=timeout)


# -- rede: interceptar requisições ----------------------------------------------------------
def _cabecalhos(headers):
    """dict ou lista de pares -> lista do CDP. Um valor que é lista vira um cabeçalho por item (vários Set-Cookie)."""
    saida = []
    for k, v in (headers.items() if hasattr(headers, "items") else headers or ()):
        saida += [{"name": k, "value": str(x)} for x in (v if isinstance(v, (list, tuple)) else (v,))]
    return saida


def _cabecalho(headers, nome, padrao=""):
    """Valor de um cabeçalho de um dict, sem diferenciar maiúsculas."""
    return next((v for k, v in headers.items() if k.lower() == nome.lower()), padrao)


def _corpo_enviado(r):
    """Os bytes exatos do corpo de uma requisição do CDP (postData perde os bytes que não são texto), ou None."""
    partes = r.get("postDataEntries")
    if partes and all("bytes" in x for x in partes):
        return b"".join(base64.b64decode(x["bytes"]) for x in partes)
    return r["postData"].encode("utf-8", "surrogatepass") if r.get("postData") is not None else None


class Requisicao:
    """O que o seu handler de route() recebe. Chame um de: continue_(), abort(), fulfill().
    Só a primeira resposta que o Chrome aceita vale. Se o envio falhar, a requisição volta a ficar livre: o Vigia
    ainda a deixa seguir (ou o prazo faz isso), e nada fica pendurado.
    Se o handler passar do prazo (Navegador(prazo_route=...)), a requisição segue sem mudança e as respostas que o
    handler der depois são ignoradas (com aviso no log)."""

    LIVRE, ENVIANDO, RESPONDIDA = "livre", "enviando", "respondida"

    def __init__(self, tab, p):
        self._tab, self._p = tab, p
        from .cdp import recebido_agora
        self.recebida_em = recebido_agora()  # time.monotonic() de quando o Chrome avisou; None fora de um handler
        self._trava = threading.Lock()
        self._estado, self._vencido = self.LIVRE, False
        r = p["request"]
        self.url, self.method, self.headers = r["url"], r["method"], r.get("headers", {})
        self.post_data, self.resource_type = r.get("postData"), p.get("resourceType")

    @property
    def post_data_bytes(self):
        """O corpo enviado, em bytes (None se não há). Use para corpo binário: em post_data os bytes que não são
        texto se perdem."""
        return _corpo_enviado(self._p["request"])

    def _preflight(self):
        """É a consulta OPTIONS que o Chrome faz sozinho antes de uma requisição a outra origem (CORS)?"""
        return self.method == "OPTIONS" and bool(_cabecalho(self.headers, "Access-Control-Request-Method"))

    @property
    def respondida(self):
        return self._estado == self.RESPONDIDA

    @property
    def estado(self):
        """'livre', 'enviando' (resposta a caminho do Chrome) ou 'respondida'."""
        return self._estado

    def _enviar(self, metodo, params):
        with self._trava:
            if self._estado != self.LIVRE:
                log.warning("resposta ignorada: a requisição %s já foi respondida (o prazo do route venceu?)", self.url)
                return False
            self._estado = self.ENVIANDO
        try:
            self._tab._send(metodo, params)
        except Exception:
            with self._trava:
                self._estado = self.LIVRE
                vencido = self._vencido
            if vencido:  # o prazo venceu enquanto enviava: a resposta de contingência sai agora
                self._seguir_sem_mudanca()
            raise
        with self._trava:
            self._estado = self.RESPONDIDA
        return True

    def continue_(self, url=None, method=None, headers=None, post_data=None):
        q = {"requestId": self._p["requestId"]}
        if url: q["url"] = url
        if method: q["method"] = method
        if headers is not None: q["headers"] = _cabecalhos(headers)
        if post_data is not None: q["postData"] = base64.b64encode(post_data.encode() if isinstance(post_data, str) else post_data).decode()
        self._enviar("Fetch.continueRequest", q)

    def abort(self, motivo="Failed"):
        self._enviar("Fetch.failRequest", {"requestId": self._p["requestId"], "errorReason": motivo})

    def fulfill(self, status=200, body=b"", headers=None, content_type=None):
        """headers: dict ou lista de pares; um valor que é lista repete o cabeçalho ({"Set-Cookie": ["a=1", "b=2"]}).
        Numa consulta prévia de CORS (OPTIONS), os Access-Control-* que faltarem são completados, para a resposta
        simulada valer também para requisições a outra origem com cabeçalhos próprios ou JSON."""
        h = _cabecalhos(headers)
        if content_type:
            h = [x for x in h if x["name"].lower() != "content-type"] + _cabecalhos({"Content-Type": content_type})
        if self._preflight():
            tem = {x["name"].lower() for x in h}
            if "access-control-allow-origin" not in tem:
                h += _cabecalhos({"Access-Control-Allow-Origin": _cabecalho(self.headers, "Origin", "*"),
                                  "Access-Control-Allow-Credentials": "true"})
            for falta, pedido in (("Access-Control-Allow-Methods", "Access-Control-Request-Method"),
                                  ("Access-Control-Allow-Headers", "Access-Control-Request-Headers")):
                if falta.lower() not in tem and _cabecalho(self.headers, pedido):
                    h += _cabecalhos({falta: _cabecalho(self.headers, pedido)})
        if isinstance(body, str): body = body.encode()
        q = {"requestId": self._p["requestId"], "responseCode": status, "responseHeaders": h,
             "body": base64.b64encode(body).decode()}
        if status not in http.client.responses:  # sem uma frase, o Chrome recusa códigos como 520 e 599
            q["responsePhrase"] = "Unknown"
        self._enviar("Fetch.fulfillRequest", q)

    def _seguir_sem_mudanca(self):
        """Resposta de contingência: a requisição segue como estava, sem esperar a resposta do Chrome."""
        with self._trava:
            if self._estado != self.LIVRE:
                return
            self._estado = self.ENVIANDO
        try:
            self._tab._conn.send_async("Fetch.continueRequest", {"requestId": self._p["requestId"]}, self._tab.session_id)
        except Exception as e:  # noqa: BLE001  (a conexão caiu: não há mais requisição para soltar)
            log.warning("não deu para soltar a requisição %s: %s", self.url, e)
            with self._trava:
                self._estado = self.LIVRE
            return
        with self._trava:
            self._estado = self.RESPONDIDA

    def _prazo_vencido(self, prazo):
        """Chamado pelo relógio quando o handler passa do prazo: a requisição segue sem mudança."""
        with self._trava:
            self._vencido = True
            estado = self._estado
        if estado == self.RESPONDIDA:
            return
        self._tab._conn.estatisticas["prazos_vencidos"] += 1
        if estado == self.ENVIANDO:
            return  # uma resposta está a caminho; se ela falhar, _enviar solta a requisição
        log.warning("o handler de route para %s passou de %s s; a requisição seguiu sem mudança", self.url, prazo)
        self._seguir_sem_mudanca()


def _gravar_privado(caminho, dados):
    """Grava JSON num arquivo só do dono (0600 no Linux e no Mac), mesmo se ele já existia com outra permissão.
    Escreve num temporário na mesma pasta e troca de uma vez (os.replace): quem lê nunca vê o arquivo pela metade.
    No Windows o arquivo herda as permissões da pasta."""
    pasta = os.path.dirname(os.path.abspath(caminho))
    fd, tmp = tempfile.mkstemp(prefix=".vigia-sessao-", suffix=".tmp", dir=pasta)
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dados, f, indent=1)  # só ASCII: um valor com meio par UTF-16 (lz-string) não cabe em UTF-8
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, caminho)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


_JS_LER_LOCAL_STORAGE = """(()=>{const d=[];for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);
d.push([k,localStorage.getItem(k)])}return JSON.stringify([location.origin,d])})()"""


def _ler_local_storage(tab):
    """(origem, {chave: valor}) do localStorage da página da aba, ou None se ela não tem (about:blank, data:).
    O valor vem como texto JSON, que escapa meio par UTF-16: solto na resposta do Chrome, ele se perdia."""
    r = tab._send("Runtime.evaluate", {"expression": _JS_LER_LOCAL_STORAGE, "returnByValue": True}, timeout=10)
    texto = r.get("result", {}).get("value")
    if not isinstance(texto, str):
        return None
    origem, pares = json.loads(texto)
    return (origem, dict(pares)) if origem and origem != "null" else None


def _js_local_storage(origem, dados):
    """Script que põe no localStorage da origem só as chaves que ainda não existem."""
    if isinstance(dados, dict):
        pares = list(dados.items())
    else:  # arquivo do Playwright: [{"name": ..., "value": ...}]
        pares = [(d["name"], d["value"]) for d in dados or []]
    return ("if(location.origin===%s){for(const [k,v] of %s){if(localStorage.getItem(k)===null)"
            "localStorage.setItem(k,v)}}" % (json.dumps(origem), json.dumps(pares)))


def _cookies_do_estado(cookies):
    """Cookies de um arquivo de sessão no formato que Storage.setCookies aceita."""
    out = []
    for c in cookies:
        if c.get("partitionKeyOpaque"):
            continue  # é de uma partição que não dá para recriar; sem ela, valeria onde não devia
        n = {k: v for k, v in c.items() if k in ("name", "value", "domain", "path", "secure", "httpOnly",
                                                 "sameSite", "expires", "partitionKey")}
        if n.get("expires", -1) in (-1, None):
            n.pop("expires", None)
        pk = n.get("partitionKey")
        if isinstance(pk, str) and pk:  # o Playwright grava só o site
            n["partitionKey"] = {"topLevelSite": pk, "hasCrossSiteAncestor": bool(c.get("_crHasCrossSiteAncestor"))}
        elif not pk:
            n.pop("partitionKey", None)
        out.append(n)
    return out


def _casa(padrao, url):
    if hasattr(padrao, "search"):
        return bool(padrao.search(url))
    if callable(padrao):
        return bool(padrao(url))
    # "[" também vale como texto comum: '*?filtro[nome]=x' casa com essa URL, além do sentido de conjunto do glob
    return fnmatch.fnmatch(url, padrao) or ("[" in padrao and fnmatch.fnmatch(url, padrao.replace("[", "[[]")))


def _origem_de(url):
    """'https://Site.com/x' -> 'https://site.com:443'. Para comparar a origem de um pedido de senha."""
    u = urllib.parse.urlsplit(url if "://" in url else "https://" + url)
    porta = u.port or {"http": 80, "https": 443}.get(u.scheme.lower())
    return f"{u.scheme.lower()}://{(u.hostname or '').lower()}:{porta}"


class TabExtras:
    def _init_extras(self):
        self.mouse, self.keyboard = Mouse(self), Teclado(self)
        self._routes, self._auth, self._fetch_on = [], None, False
        self._auth_origem, self._auth_proxy = None, None
        self._senhas_dadas = collections.OrderedDict()  # requestIds que já receberam usuário e senha
        self._net_on, self._last_net = False, time.monotonic()
        self._inflight = {}  # requestId -> loaderId (o documento que pediu) das requisições sem resposta completa
        self._rede_cond = {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1}
        self.console_logs, self.page_errors = [], []
        self._bindings = {}

    # ---- clique/teclas em coordenadas --------------------------------------------------
    @property
    def http(self):
        """Requisições HTTP com a sessão desta aba (cookies, User-Agent, cabeçalhos e proxy), sem renderizar.
        Ex.: nav.http.get(url).json(); nav.http.download(url, 'pasta/'). Veja vigia.cliente_http."""
        h = self.__dict__.get("_http")
        if h is None:
            from .cliente_http import SessaoHTTP
            h = self._http = SessaoHTTP(self)
        return h

    def press_key(self, combo):
        self.keyboard.press(combo)

    # ---- esperas -------------------------------------------------------------------------
    def wait_for_function(self, js, timeout=10, intervalo=0.05):
        """Espera uma expressão JS ficar verdadeira e devolve o valor. Ex.: 'document.querySelectorAll("li").length>3'."""
        fim = time.monotonic() + timeout
        while True:
            erro = None
            try:
                v = self.execute_script(f"return ({js})")
                if v:
                    return v
            except UnexpectedAlertOpenException:
                raise
            except Exception as e:  # noqa: BLE001  (variável que ainda não existe, página trocando)
                if self._conn._closed:
                    raise
                erro = e
            if time.monotonic() > fim:
                raise TimeoutError(f"a condição não ficou verdadeira: {js}" + (f" (erro: {erro})" if erro else ""))
            time.sleep(intervalo)

    def wait_for_url(self, padrao, timeout=10):
        """Espera a URL conter o texto, casar com o padrão glob (*) ou com uma regex compilada."""
        fim = time.monotonic() + timeout
        while True:
            u = self.current_url
            if (hasattr(padrao, "search") and padrao.search(u)) or (isinstance(padrao, str) and
                                                                     (padrao in u or fnmatch.fnmatch(u, padrao))):
                return u
            if time.monotonic() > fim:
                raise TimeoutError(f"a URL não chegou em {padrao!r} (está em {u})")
            time.sleep(0.05)

    def _ligar_rede(self):
        if self._net_on:
            return
        self._net_on, self._last_net = True, time.monotonic()  # não sabemos nada de antes: a contagem começa agora
        c, s = self._conn, self.session_id

        def ini(p):
            if p.get("type") in ("WebSocket", "EventSource") or p["request"]["url"].startswith("data:"):
                return
            if p.get("type") == "Script" and p.get("frameId") and not p.get("loaderId"):
                return  # o script principal de um worker: o Chrome avisa o fim dele ao worker, nunca à aba
            self._inflight[p["requestId"]] = p.get("loaderId"); self._last_net = time.monotonic()

        def fim(p):
            self._inflight.pop(p["requestId"], None); self._last_net = time.monotonic()

        def navegou(p):  # esquece o que era da página anterior, mas não o documento novo, que ainda está chegando
            f = p["frame"]
            if not f.get("parentId"):
                self._inflight = {r: d for r, d in list(self._inflight.items()) if d and d == f.get("loaderId")}
        c.on("Network.requestWillBeSent", ini, s)
        c.on("Network.loadingFinished", fim, s)
        c.on("Network.loadingFailed", fim, s)
        c.on("Network.requestServedFromCache", fim, s)
        c.on("Page.frameNavigated", navegou, s)
        self._send("Network.enable")

    def wait_for_network_idle(self, ocioso_ms=500, timeout=30):
        """Espera a página ficar sem requisições pendentes por `ocioso_ms` (como o networkidle do Playwright).
        Chame uma vez antes de navegar para que as requisições sejam contadas."""
        self._ligar_rede()
        fim = time.monotonic() + timeout
        self._conn.sincronizar(min(2.0, timeout))  # conta as requisições que o Chrome já avisou (ex.: as de um clique)
        while time.monotonic() < fim:
            if not self._inflight and (time.monotonic() - self._last_net) * 1000 >= ocioso_ms:
                return
            time.sleep(0.05)
        raise TimeoutError(f"a rede não ficou parada ({len(self._inflight)} requisições pendentes)")

    # ---- eventos de rede, console e erros --------------------------------------------------
    def on_request(self, fn):
        """fn(dict) para cada requisição: url, method, headers, resource_type, request_id."""
        self._ligar_rede()
        self._conn.on("Network.requestWillBeSent", lambda p: fn({
            "url": p["request"]["url"], "method": p["request"]["method"], "headers": p["request"].get("headers", {}),
            "resource_type": p.get("type"), "request_id": p["requestId"], "post_data": p["request"].get("postData")}),
            self.session_id)

    def on_response(self, fn):
        """fn(dict) para cada resposta: url, status, headers, mime_type, request_id (use response_body(request_id)).
        Inclui as respostas de redirecionamento (301, 302...), que não têm corpo."""
        self._ligar_rede()

        def avisar(p, r):
            fn({"url": r["url"], "status": r["status"], "headers": r.get("headers", {}), "mime_type": r.get("mimeType"),
                "request_id": p["requestId"], "resource_type": p.get("type")})
        self._conn.on("Network.responseReceived", lambda p: avisar(p, p["response"]), self.session_id)
        self._conn.on("Network.requestWillBeSent", lambda p: avisar(p, p["redirectResponse"])
                      if p.get("redirectResponse") else None, self.session_id)

    def response_body(self, request_id, timeout=2):
        """Os bytes do corpo da resposta. Se ele ainda está chegando (comum dentro de on_response, que avisa quando
        chegam os cabeçalhos), espera até `timeout` segundos."""
        fim = time.monotonic() + timeout
        while True:
            pendente = request_id in self._inflight
            try:
                r = self._send("Network.getResponseBody", {"requestId": request_id})
                break
            except CDPError as e:
                if "No data found" not in str(e) or not pendente or time.monotonic() > fim:
                    raise
            time.sleep(0.05)
        return base64.b64decode(r["body"]) if r.get("base64Encoded") else r["body"].encode()

    def capture_console(self):
        """Começa a guardar console.log e erros de JS em tab.console_logs e tab.page_errors."""
        if getattr(self, "_console_on", False):
            return
        self._console_on = True

        def val(a):
            return a.get("value", a.get("description", a.get("type")))
        self._conn.on("Runtime.consoleAPICalled", lambda p: self.console_logs.append(
            {"type": p["type"], "text": " ".join(str(val(a)) for a in p.get("args", []))}), self.session_id)
        self._conn.on("Runtime.exceptionThrown", lambda p: self.page_errors.append(
            p["exceptionDetails"].get("exception", {}).get("description") or p["exceptionDetails"].get("text")),
            self.session_id)
        self._send("Runtime.enable")

    def set_extra_headers(self, headers):
        self._extra_headers = {k: str(v) for k, v in headers.items()}
        self._ligar_rede()
        self._send("Network.setExtraHTTPHeaders", {"headers": self._extra_headers})

    # ---- interceptar (route) e autenticação ------------------------------------------------
    def _ligar_fetch(self):
        if not getattr(self, "_fetch_ouvindo", False):
            self._fetch_ouvindo = True
            self._conn.on("Fetch.requestPaused", self._pausada, self.session_id)
            self._conn.on("Fetch.authRequired", self._pediu_senha, self.session_id)
        padroes = self._padroes_fetch()
        if not self._fetch_on or padroes != getattr(self, "_fetch_padroes", None):
            self._fetch_on, self._fetch_padroes = True, padroes
            self._send("Fetch.enable", {"patterns": [{"urlPattern": x} for x in padroes], "handleAuthRequests": True})

    def _padroes_fetch(self):
        """Quais URLs o Chrome deve pausar. Se todos os routes são globs simples (só * e ?), pausa só essas:
        as outras requisições (imagens, scripts...) nem passam pelo Python. Com regex, função ou login HTTP: todas."""
        if self._auth or self._auth_proxy or not self._routes:
            return ["*"]
        globs = []
        for padrao, _ in self._routes:
            if not isinstance(padrao, str) or any(ch in padrao for ch in "[]\\"):
                return ["*"]
            globs.append(padrao)
        return sorted(set(globs))

    def _pausada(self, p):
        if not self._fetch_on:
            return
        req = Requisicao(self, p)
        prazo = getattr(self.browser, "prazo_route", 30)
        tok = self._conn.relogio.agendar(prazo, lambda: req._prazo_vencido(prazo)) if prazo else None
        try:
            for padrao, fn in reversed(self._routes):
                # BaseException: um sys.exit() ou pytest.fail() no handler, ou um erro na função usada como padrão,
                # não pode deixar a requisição parada para sempre
                try:
                    if not _casa(padrao, req.url):
                        continue
                    fn(req)
                except BaseException as e:  # noqa: BLE001
                    log.warning("erro no route para %s: %s: %s", req.url, type(e).__name__, e)
                if req.respondida:
                    return
            try:
                req.continue_()
            except Exception:
                pass  # a requisição já foi cancelada pela página
        finally:
            self._conn.relogio.cancelar(tok)

    def _pediu_senha(self, p):
        """Responde um pedido de login. A senha do proxy só vai para o proxy e a do site só para os sites
        (e só para a origem escolhida, se houver). Cada requisição recebe cada senha uma vez: se o mesmo servidor
        pedir de novo, a senha estava errada e o pedido é cancelado, em vez de repetir até o Chrome desistir."""
        rid = p["requestId"]
        desafio = p.get("authChallenge") or {}
        fonte = "Proxy" if desafio.get("source") == "Proxy" else "Server"
        cred = None
        if fonte == "Proxy":
            cred = self._auth_proxy
        elif self._auth and (self._auth_origem is None or
                             _origem_de(desafio.get("origin") or p.get("request", {}).get("url", "")) == self._auth_origem):
            cred = self._auth
        chave = (rid, fonte)  # a mesma requisição pode pedir a senha do proxy e depois a do site
        if cred and chave not in self._senhas_dadas:
            self._senhas_dadas[chave] = True
            while len(self._senhas_dadas) > 4096:
                self._senhas_dadas.popitem(last=False)
            resp = {"response": "ProvideCredentials", "username": cred[0], "password": cred[1]}
        else:
            self._senhas_dadas.pop(chave, None)
            resp = {"response": "CancelAuth"}
        self._send("Fetch.continueWithAuth", {"requestId": rid, "authChallengeResponse": resp})

    def route(self, padrao, handler):
        """Intercepta requisições cuja URL casa com `padrao` (glob '*', regex compilada ou função).
        handler(req) chama req.abort(), req.fulfill(...) ou req.continue_(...)."""
        self._routes.append((padrao, handler))
        self._ligar_fetch()

    def unroute(self, padrao=None):
        self._routes = [r for r in self._routes if padrao is not None and r[0] != padrao]
        if not self._routes and not self._auth and not self._auth_proxy and self._fetch_on:
            self._send("Fetch.disable"); self._fetch_on = False; self._fetch_padroes = None
        elif self._fetch_on:
            self._ligar_fetch()

    def authenticate(self, usuario, senha, origem=None):
        """Responde pedidos de login HTTP (Basic/Digest) dos sites com este usuário e senha.
        origem='https://intranet.exemplo:443' limita a senha a esse site; sem ela, qualquer site que pedir recebe.
        Ela nunca vai para o proxy: a senha do proxy vem da URL do proxy ou de nav.authenticate_proxy()."""
        self._auth = (str(usuario), str(senha))  # o Chrome recusa números, e a página ficaria esperando
        self._auth_origem = _origem_de(origem) if origem else None
        self._ligar_fetch()

    def _autenticar_proxy(self, cred):
        """Usuário e senha que só respondem ao proxy (vem da URL do proxy do navegador ou do contexto)."""
        self._auth_proxy = tuple(cred) if cred else None
        if self._auth_proxy:
            self._ligar_fetch()
        elif self._fetch_on:
            self.unroute("\0nenhum")

    # ---- emulação -------------------------------------------------------------------------
    def set_viewport(self, largura, altura, escala=1, mobile=False, toque=False):
        self._send("Emulation.setDeviceMetricsOverride", {"width": largura, "height": altura,
                                                          "deviceScaleFactor": escala, "mobile": mobile})
        self._send("Emulation.setTouchEmulationEnabled", {"enabled": toque or mobile})

    DISPOSITIVOS = {
        "iPhone 13": (390, 844, 3, "Mozilla/5.0 (iPhone; CPU iPhone OS 15_0 like Mac OS X) AppleWebKit/605.1.15 "
                                   "(KHTML, like Gecko) Version/15.0 Mobile/15E148 Safari/604.1"),
        "Pixel 7": (412, 915, 2.625, "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) "
                                     "Chrome/120.0.0.0 Mobile Safari/537.36"),
        "iPad": (820, 1180, 2, "Mozilla/5.0 (iPad; CPU OS 15_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
                               "Version/15.0 Mobile/15E148 Safari/604.1"),
    }

    def emulate_device(self, nome):
        w, h, esc, ua = self.DISPOSITIVOS[nome]
        self.set_viewport(w, h, esc, mobile=True)
        self.set_user_agent(ua)

    def set_geolocation(self, latitude, longitude, precisao=10):
        # Só esta permissão (grantPermissions nega todas as que não estão na lista) e só no contexto desta aba.
        p = {"permission": {"name": "geolocation"}, "setting": "granted"}
        if self.browser_context_id:
            p["browserContextId"] = self.browser_context_id
        self.browser._conn.send("Browser.setPermission", p)
        self._send("Emulation.setGeolocationOverride", {"latitude": latitude, "longitude": longitude,
                                                        "accuracy": precisao})

    def set_timezone(self, fuso):
        self._send("Emulation.setTimezoneOverride", {"timezoneId": fuso})

    def set_locale(self, locale):
        self._send("Emulation.setLocaleOverride", {"locale": locale})
        self._send("Network.setUserAgentOverride", {"userAgent": self.execute_script("return navigator.userAgent"),
                                                    "acceptLanguage": locale})  # muda também navigator.language(s)

    def set_offline(self, offline=True):
        """Liga ou desliga a internet da aba. Os limites de throttle() continuam valendo quando ela volta."""
        self._condicoes_rede(offline=bool(offline))

    def throttle(self, download_kbps=-1, upload_kbps=-1, latencia_ms=0):
        """Simula internet lenta. -1 = sem limite. Não muda o set_offline()."""
        f = lambda k: k * 1024 / 8 if k > 0 else -1
        self._condicoes_rede(latency=latencia_ms, downloadThroughput=f(download_kbps), uploadThroughput=f(upload_kbps))

    def _condicoes_rede(self, **mudancas):
        self._ligar_rede()
        novas = dict(self._rede_cond, **mudancas)
        self._send("Network.emulateNetworkConditions", novas)
        self._rede_cond = novas

    def emulate_media(self, color_scheme=None, media=None, reduced_motion=None):
        feats = []
        if color_scheme: feats.append({"name": "prefers-color-scheme", "value": color_scheme})
        if reduced_motion: feats.append({"name": "prefers-reduced-motion", "value": reduced_motion})
        self._send("Emulation.setEmulatedMedia", {"media": media or "", "features": feats})

    # ---- scripts na página --------------------------------------------------------------
    def add_init_script(self, js):
        """Roda `js` em toda página antes dos scripts dela (evaluateOnNewDocument)."""
        return self._send("Page.addScriptToEvaluateOnNewDocument", {"source": js})["identifier"]

    def expose_function(self, nome, fn):
        """Cria window.<nome>(...) na página que chama a função Python `fn` e devolve uma Promise com o resultado."""
        canal = "__sl_" + nome
        self._bindings[canal] = fn
        if not getattr(self, "_binding_on", False):
            self._binding_on = True
            self._conn.on("Runtime.bindingCalled", self._binding, self.session_id)
        self._send("Runtime.addBinding", {"name": canal})
        self._send("Runtime.enable")  # sem isto o Chrome não avisa quando a página chama a função
        js = ("(()=>{window.__sl_cb=window.__sl_cb||{};let n=0;window[%s]=(...a)=>new Promise((ok,erro)=>{"
              "const id=++n+'_'+Math.random();window.__sl_cb[id]=[ok,erro];window[%s](JSON.stringify({id,a}))})})()"
              % (json.dumps(nome), json.dumps(canal)))
        self.add_init_script(js)
        self._send("Runtime.evaluate", {"expression": js})

    def _binding(self, p):
        fn = self._bindings.get(p["name"])
        if not fn:
            return
        dados = json.loads(p["payload"])
        try:
            r, ok = fn(*dados["a"]), 0
        except Exception as e:
            r, ok = str(e), 1
        try:
            self._send("Runtime.evaluate", {"expression": "(()=>{const c=window.__sl_cb[%s];delete window.__sl_cb[%s];c[%d](%s)})()"
                                            % (json.dumps(dados["id"]), json.dumps(dados["id"]), ok, json.dumps(r)),
                                            "contextId": p["executionContextId"]})
        except Exception:
            pass  # a página já mudou (ex.: o clique abriu outra página); não há quem receber a resposta

    # ---- cookies e armazenamento ---------------------------------------------------------
    def delete_cookie(self, nome):
        """Apaga os cookies com esse nome que get_cookies() mostra, também os do domínio pai (Domain=.site.com)
        e os particionados (CHIPS)."""
        for c in self.get_cookies():
            if c["name"] == nome:
                self._send("Network.deleteCookies", {k: c[k] for k in ("name", "domain", "path", "partitionKey") if k in c})

    # ---- HAR (gravar e reproduzir o tráfego) ----------------------------------------------
    def start_har(self, conteudo=True):
        """Começa a gravar as requisições desta aba no formato HAR (abre no DevTools, Charles, etc.).
        conteudo=True guarda também o corpo das respostas (necessário para reproduzir depois)."""
        self._ligar_rede()
        self._har = {"entradas": {}, "ordem": [], "conteudo": conteudo}
        if getattr(self, "_har_ouvindo", False):
            return
        self._har_ouvindo = True
        c, sid = self._conn, self.session_id

        def h():
            return getattr(self, "_har", None)

        def fechar_resposta(e, resp):
            e["response"] = {
                "status": resp["status"], "statusText": resp.get("statusText", ""),
                "httpVersion": resp.get("protocol", "http/1.1").upper(),
                "headers": [{"name": k, "value": v} for k, v in resp.get("headers", {}).items()],
                "cookies": [], "content": {"size": 0, "mimeType": resp.get("mimeType", "")},
                "redirectURL": resp.get("headers", {}).get("location", resp.get("headers", {}).get("Location", "")),
                "headersSize": -1, "bodySize": -1}
            e["_remote"] = resp.get("remoteIPAddress")

        def ini(p):
            har = h()
            if not har or p["request"]["url"].startswith("data:"):
                return
            rid = p["requestId"]
            if p.get("redirectResponse") and rid in har["entradas"]:  # redirecionamento: fecha a anterior
                ant = har["entradas"].pop(rid)
                fechar_resposta(ant, p["redirectResponse"])
                ant["time"] = (p["timestamp"] - ant["_t0"]) * 1000
                har["ordem"][har["ordem"].index(ant)] = ant
                har["ordem"].append(None)
            r = p["request"]
            from urllib.parse import parse_qsl, urlsplit
            e = {"_t0": p["timestamp"], "_tipo": p.get("type"),
                 "startedDateTime": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(p["wallTime"])) +
                 ".%03dZ" % int((p["wallTime"] % 1) * 1000),
                 "request": {"method": r["method"], "url": r["url"], "httpVersion": "HTTP/1.1",
                             "headers": [{"name": k, "value": v} for k, v in r.get("headers", {}).items()],
                             "queryString": [{"name": k, "value": v} for k, v in
                                             parse_qsl(urlsplit(r["url"]).query, keep_blank_values=True)],
                             "cookies": [], "headersSize": -1, "bodySize": len(_corpo_enviado(r) or b"")},
                 "cache": {}, "timings": {"send": 0, "wait": 0, "receive": 0}, "time": 0}
            if r.get("postData"):
                e["request"]["postData"] = {"mimeType": _cabecalho(r.get("headers", {}), "Content-Type"),
                                            "text": r["postData"]}
            har["entradas"][rid] = e
            har["ordem"] = [x for x in har["ordem"] if x is not None] + [e]

        def resp(p):
            har = h()
            e = har and har["entradas"].get(p["requestId"])
            if e:
                fechar_resposta(e, p["response"])
                e["_t_resp"] = p["timestamp"]

        def fim(p):
            har = h()
            e = har and har["entradas"].get(p["requestId"])
            if not e or "response" not in e:
                return
            e["time"] = max(0, (p["timestamp"] - e["_t0"]) * 1000)
            # o aviso da resposta pode vir com hora depois do fim; no HAR 1.2 o total é a soma das partes
            w = min(e["time"], max(0, (e.get("_t_resp", p["timestamp"]) - e["_t0"]) * 1000))
            e["timings"] = {"send": 0, "wait": w, "receive": e["time"] - w}
            e["response"]["bodySize"] = int(p.get("encodedDataLength", -1))
            if har["conteudo"]:
                try:
                    b = self._send("Network.getResponseBody", {"requestId": p["requestId"]})
                    e["response"]["content"]["text"] = b["body"]
                    if b.get("base64Encoded"):
                        e["response"]["content"]["encoding"] = "base64"
                        e["response"]["content"]["size"] = len(base64.b64decode(b["body"]))
                    else:
                        e["response"]["content"]["size"] = len(b["body"].encode())
                except Exception:
                    pass

        def falhou(p):
            har = h()
            e = har and har["entradas"].get(p["requestId"])
            if e and "response" not in e:
                e["response"] = {"status": 0, "statusText": p.get("errorText", ""), "httpVersion": "", "headers": [],
                                 "cookies": [], "content": {"size": 0, "mimeType": ""}, "redirectURL": "",
                                 "headersSize": -1, "bodySize": -1, "_error": p.get("errorText")}
        c.on("Network.requestWillBeSent", ini, sid)
        c.on("Network.responseReceived", resp, sid)
        c.on("Network.loadingFinished", fim, sid)
        c.on("Network.loadingFailed", falhou, sid)

    def stop_har(self, caminho, espera=0.3):
        """Para a gravação e salva o arquivo .har. Devolve quantas requisições foram gravadas."""
        if not getattr(self, "_har", None):
            raise RuntimeError("nenhuma gravação em andamento: chame start_har() antes de stop_har()")
        time.sleep(espera)  # deixa as últimas respostas chegarem
        self._conn.sincronizar()
        har, self._har = self._har, None
        entradas = []
        for e in har["ordem"]:
            if e is None or "response" not in e:
                continue
            entradas.append({k: v for k, v in e.items() if not k.startswith("_")})
        doc = {"log": {"version": "1.2", "creator": {"name": "vigia", "version": __import__("vigia").__version__},
                       "pages": [], "entries": entradas}}
        _gravar_privado(caminho, doc)  # tem tokens, formulários enviados e o corpo das respostas
        return len(entradas)

    def route_from_har(self, caminho, padrao="*", nao_encontrado="abort"):
        """Responde as requisições com o que está gravado no HAR (sem ir à rede), como o routeFromHAR do Playwright.
        Várias gravações da mesma URL saem na ordem em que foram gravadas; num POST, as de mesmo corpo têm preferência.
        Uma requisição que falhou na gravação falha também aqui.
        nao_encontrado: 'abort' (bloqueia) ou 'continue' (vai à rede de verdade)."""
        with open(caminho, encoding="utf-8") as f:
            ents = json.load(f)["log"]["entries"]
        mapa = {}
        for e in ents:
            mapa.setdefault((e["request"]["method"], e["request"]["url"]), []).append(e)
        sem_corpo = sum(1 for e in ents if "text" not in e["response"].get("content", {})
                        and max(e["response"].get("bodySize", 0), e["response"].get("content", {}).get("size", 0)) > 0
                        and e["response"]["status"] not in (204, 304) and e["request"]["method"] != "HEAD")
        if sem_corpo:
            log.warning("%s: %d respostas foram gravadas sem o corpo e vão sair vazias (grave com "
                        "start_har(conteudo=True))", caminho, sem_corpo)
        usados = {}
        tirar = {"content-encoding", "content-length", "transfer-encoding"}

        def responder(req):
            lista = mapa.get((req.method, req.url))
            pedido = _cabecalho(req.headers, "Access-Control-Request-Method")
            if not lista and req._preflight() and (pedido, req.url) in mapa:
                return req.fulfill(status=204)  # o Chrome guarda a consulta de CORS: ela pode não estar na gravação
            if not lista:
                return req.abort() if nao_encontrado == "abort" else req.continue_()
            corpo_req = req.post_data or None
            if corpo_req:
                lista = [e for e in lista if (e["request"].get("postData") or {}).get("text") == corpo_req] or lista
            chave = (req.method, req.url, corpo_req)
            i = usados.get(chave, 0)
            usados[chave] = i + 1
            r = lista[min(i, len(lista) - 1)]["response"]
            if not r["status"] or r["status"] < 0:  # falhou na gravação (cancelada, sem conexão...)
                return req.abort()
            c = r.get("content", {})
            corpo = base64.b64decode(c.get("text", "")) if c.get("encoding") == "base64" else c.get("text", "").encode()
            # o Chrome junta com quebra de linha os cabeçalhos repetidos
            hs = [(h["name"], h["value"].split("\n")) for h in r.get("headers", [])
                  if h["name"].lower() not in tirar and not h["name"].startswith(":")]
            req.fulfill(status=r["status"], body=corpo, headers=hs)

        def sem_ir_a_rede(req):
            """Uma entrada inválida no HAR não pode fazer a requisição sair para a rede de verdade."""
            try:
                responder(req)
            except Exception as e:  # noqa: BLE001
                log.warning("entrada inválida no HAR para %s: %s; a requisição foi bloqueada", req.url, e)
                req.abort()
        self.route(padrao, sem_ir_a_rede if nao_encontrado == "abort" else responder)

    # ---- diagnóstico -----------------------------------------------------------------------
    def metrics(self):
        """Métricas da página (memória do JS, nós do DOM, tempo de script...), como page.metrics() do Puppeteer."""
        self._send("Performance.enable")
        return {m["name"]: m["value"] for m in self._send("Performance.getMetrics")["metrics"]}

    def accessibility_tree(self):
        """Árvore de acessibilidade simplificada: lista de {role, name}."""
        # Logo depois de carregar, o Chrome às vezes devolve só a raiz (a árvore é montada sob demanda):
        # tenta de novo por até 1 s antes de aceitar uma árvore vazia.
        fim = time.monotonic() + 1
        while True:
            nos = self._send("Accessibility.getFullAXTree")["nodes"]
            if len(nos) > 1 or time.monotonic() >= fim:
                break
            time.sleep(0.05)
        out = []
        for n in nos:
            if n.get("ignored"):
                continue
            role, nome = n.get("role", {}).get("value"), n.get("name", {}).get("value")
            if role not in ("none", "generic", "InlineTextBox", "StaticText") or nome:
                out.append({"role": role, "name": nome})
        return out

    def start_screencast(self, pasta, qualidade=80, a_cada=1):
        """Grava os quadros da página como imagens JPEG numeradas em `pasta` (junte com ffmpeg para virar vídeo)."""
        os.makedirs(pasta, exist_ok=True)
        self._sc = {"pasta": pasta, "n": 0}

        def quadro(p):
            sc = getattr(self, "_sc", None)
            if sc:
                sc["n"] += 1
                with open(os.path.join(sc["pasta"], f"quadro_{sc['n']:05d}.jpg"), "wb") as f:
                    f.write(base64.b64decode(p["data"]))
            try:
                self._send("Page.screencastFrameAck", {"sessionId": p["sessionId"]})
            except Exception:
                pass
        if not getattr(self, "_sc_ouvindo", False):
            self._sc_ouvindo = True
            self._conn.on("Page.screencastFrame", quadro, self.session_id)
        self._send("Page.startScreencast", {"format": "jpeg", "quality": qualidade, "everyNthFrame": a_cada})

    def stop_screencast(self):
        """Para a gravação e devolve quantos quadros foram salvos."""
        self._send("Page.stopScreencast")
        n = self._sc["n"] if getattr(self, "_sc", None) else 0
        self._sc = None
        return n

    def scroll(self, dx=0, dy=0):
        self.execute_script("window.scrollBy(arguments[0], arguments[1])", dx, dy)


class NavegadorExtras:
    def _init_downloads(self):
        self._downloads = {}          # guid -> dados, na ordem em que começaram
        self._dl_entregues = set()    # guids já devolvidos por wait_download
        self._dl_cv = threading.Condition()

        def comecou(p):
            with self._dl_cv:
                self._downloads[p["guid"]] = {"arquivo": p["suggestedFilename"], "url": p["url"], "estado": "começou",
                                              "pasta": getattr(self, "_pasta_download", None),
                                              "frame": p.get("frameId"), "t": time.monotonic()}
                self._dl_cv.notify_all()

        def progresso(p):
            with self._dl_cv:
                d = self._downloads.get(p["guid"])
                if d is None:
                    return
                if p["state"] == "completed" and d["estado"] != "completed":
                    # O Chrome grava com o guid como nome (allowAndName); aqui ganha o nome sugerido, sem
                    # sobrescrever outro download que tenha o mesmo nome: 'arquivo (1).pdf'. A pasta é a de quando
                    # ele começou, que o Chrome informa: set_download_dir() pode ter mudado a atual no meio.
                    if p.get("filePath"):
                        d["pasta"] = os.path.dirname(p["filePath"]) or d["pasta"]
                    d["arquivo"] = _renomear_download(d["pasta"], p["guid"], d["arquivo"])
                d["estado"] = p["state"]
                self._dl_cv.notify_all()
        self._conn.on("Browser.downloadWillBegin", comecou)
        self._conn.on("Browser.downloadProgress", progresso)

    def _download_desde(self, frame_id, t):
        """Algum download começou nesta aba depois de `t`? (uma navegação que vira download não dá 'load')"""
        with self._dl_cv:
            return any(d.get("frame") == frame_id and d["t"] >= t for d in self._downloads.values())

    def wait_download(self, timeout=30):
        """Devolve o caminho do próximo download terminado que ainda não foi entregue, mesmo que ele
        tenha terminado antes desta chamada. Cada download é entregue uma vez só."""
        if not getattr(self, "_pasta_download", None):
            raise RuntimeError("defina a pasta antes: Navegador(pasta_download=...) ou set_download_dir()")
        fim = time.monotonic() + timeout
        with self._dl_cv:
            while True:
                for g, d in self._downloads.items():
                    if g in self._dl_entregues:
                        continue
                    if d["estado"] == "completed":
                        self._dl_entregues.add(g)
                        return os.path.join(d["pasta"] or self._pasta_download, d["arquivo"])
                    if d["estado"] == "canceled":
                        self._dl_entregues.add(g)
                        raise RuntimeError(f"download cancelado: {d['url']}")
                resto = fim - time.monotonic()
                if resto <= 0:
                    raise TimeoutError("nenhum download terminou no prazo")
                self._dl_cv.wait(min(resto, 0.2))

    def _contexto_atual(self):
        return getattr(self.current_tab, "browser_context_id", None)

    def save_storage_state(self, caminho):
        """Salva os cookies do contexto da aba atual (o normal ou o anônimo dela) e o localStorage das origens
        abertas nas abas desse contexto, para reabrir logado depois (como o storageState do Playwright).
        Não guarda sessionStorage nem IndexedDB. O arquivo tem cookies de login: guarde-o com cuidado."""
        ctx = self._contexto_atual()
        estado = {"cookies": self._conn.send("Storage.getCookies", {"browserContextId": ctx} if ctx else {})["cookies"],
                  "origins": []}
        vistas = set()
        for t in [self.current_tab] + [t for t in list(self.tabs) if t is not self.current_tab]:
            if t.browser_context_id != ctx or t._dialog is not None:  # com alerta aberto a página não responde
                continue
            try:
                lido = _ler_local_storage(t)
            except Exception as e:
                log.warning("save_storage_state: não deu para ler o localStorage de uma aba: %s", e)
                continue
            if lido and lido[0] not in vistas:
                vistas.add(lido[0])
                estado["origins"].append({"origin": lido[0], "localStorage": lido[1]})
        _gravar_privado(caminho, estado)

    def load_storage_state(self, caminho):
        """Carrega cookies e localStorage salvos por save_storage_state (ou pelo Playwright) no contexto da aba atual.
        Uma chave do localStorage que já existe fica como está. Os outros contextos não recebem nada."""
        with open(caminho, encoding="utf-8") as f:
            estado = json.load(f)
        ctx = self._contexto_atual()
        cookies = _cookies_do_estado(estado.get("cookies", []))
        if cookies:
            self._conn.send("Storage.setCookies", dict({"cookies": cookies}, **({"browserContextId": ctx} if ctx else {})))
        origens = [(o["origin"], _js_local_storage(o["origin"], o["localStorage"]))
                   for o in estado.get("origins", []) if o.get("localStorage")]
        if origens:
            self._semear_local_storage(origens, ctx)

    def _semear_local_storage(self, origens, ctx):
        """Grava o localStorage de cada origem uma vez só, numa aba temporária do contexto que responde uma página
        vazia no lugar do site (nada vai à rede). Um script em toda página traria o login de volta depois de um logout."""
        from .navegador import Tab
        tid = self._conn.send("Target.createTarget", dict({"url": "about:blank", "background": True},
                                                          **({"browserContextId": ctx} if ctx else {})))["targetId"]
        tab = None
        try:
            tab = Tab(self, tid, contexto_id=ctx)
            tab._send("Network.enable")
            tab._send("Network.setBypassServiceWorker", {"bypass": True})
            tab.route("*", lambda r: r.fulfill(body="<!doctype html>", content_type="text/html"))
            for origem, js in origens:
                try:
                    if not origem.startswith(("http://", "https://")):
                        raise ValueError("só http e https abrem na aba temporária")
                    tab.get(origem + "/", timeout=15)
                    r = tab._send("Runtime.evaluate", {"expression": js + ";location.origin", "returnByValue": True})
                    if "exceptionDetails" in r or r["result"].get("value") != origem:
                        raise RuntimeError("a página não aceitou o localStorage")
                except Exception as e:
                    # file:// e outros casos raros: grava quando uma aba de agora, deste contexto, abrir a origem.
                    log.debug("localStorage de %s fica para quando a página abrir: %s", origem, e)
                    for t in list(self.tabs):
                        if t.browser_context_id == ctx:
                            t.add_init_script(js)
        finally:
            if tab is not None:
                self._conn.off_session(tab.session_id)
            self._conn.send("Target.closeTarget", {"targetId": tid})

    def start_tracing(self, categorias=None):
        """Grava um trace de desempenho do Chrome (abra o arquivo em https://ui.perfetto.dev)."""
        cats = categorias or ["devtools.timeline", "v8.execute", "disabled-by-default-devtools.timeline", "blink.user_timing"]
        self._conn.send("Tracing.start", {"transferMode": "ReturnAsStream",
                                          "traceConfig": {"includedCategories": cats}})

    def stop_tracing(self, caminho):
        p, _ = self._conn.wait_event("Tracing.tracingComplete", timeout=60, trigger=lambda: self._conn.send("Tracing.end"))
        h, partes = p["stream"], []
        while True:
            r = self._conn.send("IO.read", {"handle": h, "size": 1 << 20})
            partes.append(base64.b64decode(r["data"]) if r.get("base64Encoded") else r["data"].encode())
            if r.get("eof"):
                break
        self._conn.send("IO.close", {"handle": h})
        with open(caminho, "wb") as f:
            f.write(b"".join(partes))
        return caminho

    def new_incognito_tab(self, url="about:blank"):
        """Aba num contexto separado (cookies e armazenamento próprios), como o newContext do Playwright."""
        from .navegador import Tab
        ctx = self._conn.send("Target.createBrowserContext", {"disposeOnDetach": True})["browserContextId"]
        tid = self._conn.send("Target.createTarget", {"url": "about:blank", "browserContextId": ctx})["targetId"]
        tab = Tab(self, tid, contexto_id=ctx)
        tab.browser_context_id = ctx
        if getattr(self, "_pasta_download", None):  # o contexto novo também baixa para a pasta escolhida
            self._conn.send("Browser.setDownloadBehavior", {"behavior": "allowAndName", "downloadPath": self._pasta_download,
                                                            "browserContextId": ctx, "eventsEnabled": True})
        self.tabs.append(tab)
        self.current_tab = tab
        if url != "about:blank":
            tab.get(url)
        return tab


def _cortar(texto, limite):
    """Corta o texto para caber em `limite` bytes UTF-8, sem partir um caractere."""
    return texto.encode("utf-8", "replace")[:limite].decode("utf-8", "ignore")


def _renomear_download(pasta, guid, sugerido):
    """Move o arquivo que o Chrome salvou com o nome do guid para um nome livre baseado no sugerido. Se o sistema não
    aceita o nome (longo demais, por exemplo), corta o nome e mantém a extensão; em último caso, fica o guid."""
    if not pasta:
        return sugerido
    origem = os.path.join(pasta, guid)
    nome = os.path.basename(sugerido or "") or "download"
    base, ext = os.path.splitext(nome)
    if len(ext.encode("utf-8", "replace")) > 40:  # não é uma extensão de verdade
        base, ext = nome, ""
    limites = [200, 100, 40]  # bytes do nome sem a extensão, a cada recusa do sistema
    i = 0
    while True:
        alvo = os.path.join(pasta, f"{base}{ext}" if i == 0 else f"{base} ({i}){ext}")
        try:
            fd = os.open(alvo, os.O_CREAT | os.O_EXCL | os.O_WRONLY)  # reserva o nome sem corrida
            os.close(fd)
        except FileExistsError:
            i += 1
            continue
        except (OSError, ValueError):
            if not limites:
                return guid
            base, i = _cortar(base, limites.pop(0)), 0
            continue
        try:
            os.replace(origem, alvo)
        except OSError:
            os.remove(alvo)
            return guid if os.path.exists(origem) else nome
        return os.path.basename(alvo)
