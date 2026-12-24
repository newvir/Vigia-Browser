"""API parecida com a do Selenium, falando direto com o Chrome pelo CDP."""
import base64
import contextlib
from concurrent import futures
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time

from . import flags as _flags
from .cdp import CDPError, Connection
from .recursos import ElementoExtras, NavegadorExtras, TabExtras


class NoSuchElementException(Exception):
    pass


class ElementNotInteractableException(Exception):
    pass


class ElementClickInterceptedException(Exception):
    pass


class JavascriptException(Exception):
    pass


class StaleElementReferenceException(Exception):
    """O elemento não existe mais (a página mudou ou ele foi removido). Ache de novo."""


class By:
    ID = "id"
    XPATH = "xpath"
    LINK_TEXT = "link text"
    PARTIAL_LINK_TEXT = "partial link text"
    NAME = "name"
    TAG_NAME = "tag name"
    CLASS_NAME = "class name"
    CSS_SELECTOR = "css selector"


class Keys:
    ENTER = "\ue007"
    RETURN = "\ue006"
    TAB = "\ue004"
    BACKSPACE = "\ue003"
    ESCAPE = "\ue00c"
    ARROW_DOWN = "\ue015"
    ARROW_UP = "\ue013"


_KEYS = {  # tecla especial -> (key, code, keyCode, text)
    "\ue007": ("Enter", "Enter", 13, "\r"), "\ue006": ("Enter", "Enter", 13, "\r"), "\n": ("Enter", "Enter", 13, "\r"),
    "\ue004": ("Tab", "Tab", 9, ""), "\t": ("Tab", "Tab", 9, ""), "\ue003": ("Backspace", "Backspace", 8, ""),
    "\ue00c": ("Escape", "Escape", 27, ""), "\ue015": ("ArrowDown", "ArrowDown", 40, ""),
    "\ue013": ("ArrowUp", "ArrowUp", 38, ""),
}

# Achar elementos: roda dentro da página. `root` é document ou um elemento.
_FIND_JS = r"""function(by, value, all){
  const root = (this && this.nodeType) ? this : document;
  const doc = root.ownerDocument || root;
  const xp = (expr) => {
    const r = doc.evaluate(expr, root, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
    const out = []; for (let i = 0; i < r.snapshotLength; i++) out.push(r.snapshotItem(i)); return out; };
  let list;
  switch (by) {
    case 'id': list = Array.from(root.querySelectorAll('#' + CSS.escape(value))); break;
    case 'name': list = Array.from(root.querySelectorAll('[name="' + value.replace(/"/g,'\\"') + '"]')); break;
    case 'tag name': list = Array.from(root.getElementsByTagName(value)); break;
    case 'class name': list = Array.from(root.getElementsByClassName(value)); break;
    case 'xpath': list = xp(value); break;
    case 'link text': list = Array.from(root.querySelectorAll('a')).filter(a => a.innerText.trim() === value); break;
    case 'partial link text': list = Array.from(root.querySelectorAll('a')).filter(a => a.innerText.includes(value)); break;
    default: list = Array.from(root.querySelectorAll(value));
  }
  return all ? list : (list[0] || null);
}"""


def _cdp_arg(a):
    if isinstance(a, Element):
        return {"objectId": a._oid}
    return {"value": a}


class _Scope:
    """Algo onde dá para achar elementos e rodar JS: a aba (frame principal) ou um iframe."""
    tab = None
    context_id = None

    # -- JS -----------------------------------------------------------------
    def _window_oid(self):
        cache = getattr(self, "_win_cache", None)
        if cache:
            return cache
        p = {"expression": "window"}
        if self.context_id:
            p["contextId"] = self.context_id
        oid = self.tab._send("Runtime.evaluate", p)["result"]["objectId"]
        self._win_cache = oid  # some quando a página navega (Page.frameNavigated)
        return oid

    def _call(self, fn, args=(), this_oid=None, await_promise=False):
        """Chama uma função JS e devolve o RemoteObject do resultado."""
        params = {"functionDeclaration": fn, "arguments": [_cdp_arg(a) for a in args],
                  "awaitPromise": await_promise, "returnByValue": False, "userGesture": True}
        try:
            res = self.tab._send("Runtime.callFunctionOn", dict(params, objectId=this_oid or self._window_oid()))
        except CDPError:
            if this_oid:
                raise
            self._win_cache = None  # a página mudou desde o último comando: pega o window novo
            res = self.tab._send("Runtime.callFunctionOn", dict(params, objectId=self._window_oid()))
        if "exceptionDetails" in res:
            d = res["exceptionDetails"]
            msg = d.get("exception", {}).get("description") or d.get("text")
            raise JavascriptException(msg)
        return res["result"]

    def _to_python(self, ro):
        t, st = ro.get("type"), ro.get("subtype")
        if t in ("undefined",) or st == "null":
            return None
        if t != "object" and t != "function":
            return ro.get("value", ro.get("unserializableValue"))
        if st == "node":
            return Element(self, ro["objectId"])
        if st in ("array", "nodelist"):
            is_nodes = self.tab._send("Runtime.callFunctionOn", {
                "functionDeclaration": "function(){return this.length>0 && Array.prototype.every.call(this, x=>x instanceof Node)}",
                "objectId": ro["objectId"], "returnByValue": True})["result"].get("value")
            if is_nodes:
                props = self.tab._send("Runtime.getProperties", {"objectId": ro["objectId"], "ownProperties": True})
                els = [(int(p["name"]), Element(self, p["value"]["objectId"]))
                       for p in props["result"] if p["name"].isdigit() and "value" in p]
                return [e for _, e in sorted(els, key=lambda x: x[0])]
        return self.tab._send("Runtime.callFunctionOn", {
            "functionDeclaration": "function(){return this instanceof NodeList ? [] : this}", "objectId": ro["objectId"],
            "returnByValue": True})["result"].get("value")

    def execute_script(self, script, *args):
        """Igual ao Selenium: o script é o corpo de uma função, com `return` e `arguments`."""
        if not args and not self.context_id:
            res = self.tab._send("Runtime.evaluate", {"expression": f"(function(){{{script}\n}})()",
                                                       "returnByValue": False, "userGesture": True})
            if "exceptionDetails" in res:
                d = res["exceptionDetails"]
                raise JavascriptException(d.get("exception", {}).get("description") or d.get("text"))
            return self._to_python(res["result"])
        return self._to_python(self._call(f"function(){{{script}\n}}", args))

    def execute_async_script(self, script, *args, timeout=30):
        """Igual ao Selenium: o último argumento é a função de retorno (callback)."""
        fn = ("function(){const a=Array.from(arguments);return new Promise((res,rej)=>{"
              "const t=setTimeout(()=>rej(new Error('script assíncrono passou do tempo')),%d);"
              "a.push(v=>{clearTimeout(t);res(v)});(function(){%s\n}).apply(this,a)})}" % (timeout * 1000, script))
        return self._to_python(self._call(fn, args, await_promise=True))

    # -- achar elementos ----------------------------------------------------
    def _find(self, by, value, all_, root_oid=None, timeout=0):
        by = {"css": "css selector"}.get(by, by)
        fim = time.monotonic() + timeout
        while True:
            ro = self._call(_FIND_JS, (by, value, all_), this_oid=root_oid)
            r = self._to_python(ro)
            if all_:
                r = r or []
                if r or time.monotonic() >= fim:
                    return r
            elif r is not None:
                return r
            elif time.monotonic() >= fim:
                raise NoSuchElementException(f"elemento não encontrado: {by}={value!r}")
            time.sleep(0.05)

    def find_element(self, by=By.CSS_SELECTOR, value=None, timeout=None):
        """`timeout` > 0 espera o elemento aparecer. Sem timeout, usa o implicitly_wait do navegador (padrão 0)."""
        return self._find(by, value, False, timeout=self.tab.browser._espera if timeout is None else timeout)

    def find_elements(self, by=By.CSS_SELECTOR, value=None, timeout=None):
        return self._find(by, value, True, timeout=self.tab.browser._espera if timeout is None else timeout)

    def wait_visible(self, by, value, timeout=10):
        fim = time.monotonic() + timeout
        while True:
            try:
                el = self.find_element(by, value)
                if el.is_displayed():
                    return el
            except NoSuchElementException:
                pass
            if time.monotonic() >= fim:
                raise TimeoutError(f"elemento não ficou visível: {by}={value!r}")
            time.sleep(0.05)

    def frame(self, element):
        """Entra num iframe. Devolve um objeto com find_element/execute_script dentro dele.
        Obs.: o JS roda num 'mundo isolado' do frame: vê o DOM, mas não as variáveis da página."""
        node = self.tab._send("DOM.describeNode", {"objectId": element._oid})["node"]
        frame_id = node.get("frameId")
        if not frame_id:
            raise ValueError("o elemento não é um iframe/frame")
        try:
            ctx = self.tab._send("Page.createIsolatedWorld", {"frameId": frame_id, "worldName": "vigia",
                                                              "grantUniveralAccess": True})["executionContextId"]
        except CDPError as e:
            raise CDPError(f"não deu para entrar no iframe ({e}). Se ele é de outro site, use o preset 'leve', "
                           "que desliga o isolamento de sites e deixa o iframe no mesmo processo.") from e
        return Frame(self.tab, ctx, self, element)

    def _offset(self):
        return 0.0, 0.0


class Frame(_Scope):
    def __init__(self, tab, context_id, parent, iframe_el):
        self.tab, self.context_id, self.parent, self.iframe_el = tab, context_id, parent, iframe_el

    def _offset(self):
        r = self.iframe_el._value("function(){const r=this.getBoundingClientRect();"
                                  "return [r.left+this.clientLeft, r.top+this.clientTop]}")
        px, py = self.parent._offset()
        return px + r[0], py + r[1]


class Element(ElementoExtras):
    def __init__(self, scope, object_id):
        self._scope, self._oid = scope, object_id

    @property
    def _tab(self):
        return self._scope.tab

    def _value(self, fn, *args):
        # Confere se o nó ainda está na página antes de usar (como o "stale element" do Selenium).
        fn = ("function(...a){if(!this.isConnected)throw new Error('__vigia_stale__');return (%s).apply(this,a)}" % fn)
        try:
            res = self._tab._send("Runtime.callFunctionOn", {
                "functionDeclaration": fn, "objectId": self._oid,
                "arguments": [_cdp_arg(a) for a in args], "returnByValue": True, "userGesture": True})
        except CDPError as e:
            if "context" in str(e) or "object" in str(e).lower():
                raise StaleElementReferenceException("o elemento não está mais na página (ela mudou); ache de novo") from e
            raise
        if "exceptionDetails" in res:
            d = res["exceptionDetails"]
            msg = d.get("exception", {}).get("description") or d.get("text") or ""
            if "__vigia_stale__" in msg:
                raise StaleElementReferenceException("o elemento não está mais na página; ache de novo")
            raise JavascriptException(msg)
        return res["result"].get("value")

    @property
    def text(self):
        return self._value("function(){return this.innerText ?? this.textContent}")

    @property
    def tag_name(self):
        return self._value("function(){return this.tagName.toLowerCase()}")

    def get_attribute(self, name):
        return self._value("function(n){const v=this[n];if(v!==undefined&&v!==null&&typeof v!=='object'&&"
                           "typeof v!=='function')return v;return this.getAttribute(n)}", name)

    def get_property(self, name):
        return self._value("function(n){return this[n]}", name)

    def is_displayed(self):
        return bool(self._value("function(){const r=this.getBoundingClientRect();"
                                "return (this.checkVisibility?this.checkVisibility({visibilityProperty:true,opacityProperty:true}):true)"
                                "&&r.width>0&&r.height>0}"))

    def is_enabled(self):
        return not self._value("function(){return !!this.disabled}")

    def is_selected(self):
        return bool(self._value("function(){return !!(this.checked||this.selected)}"))

    def find_element(self, by=By.CSS_SELECTOR, value=None, timeout=0):
        return self._scope._find(by, value, False, root_oid=self._oid, timeout=timeout)

    def find_elements(self, by=By.CSS_SELECTOR, value=None, timeout=0):
        return self._scope._find(by, value, True, root_oid=self._oid, timeout=timeout)

    def _center(self):
        r = self._value("""function(){
            this.scrollIntoView({block:'center',inline:'center',behavior:'instant'});
            const r=this.getBoundingClientRect();
            const vis=(this.checkVisibility?this.checkVisibility({visibilityProperty:true}):true)&&r.width>0&&r.height>0;
            const x=r.left+r.width/2, y=r.top+r.height/2;
            const top=document.elementFromPoint(x,y);
            const ok=!top||top===this||this.contains(top)||top.contains(this);
            return {vis, ok, x, y, top: top? top.tagName : null}}""")
        if not r["vis"]:
            raise ElementNotInteractableException("elemento não está visível para clicar")
        if not r["ok"]:
            raise ElementClickInterceptedException(f"outro elemento ({r['top']}) está por cima do alvo")
        ox, oy = self._scope._offset()
        return r["x"] + ox, r["y"] + oy

    def hover(self):
        """Move o mouse até o elemento (dispara mousemove/mouseover)."""
        x, y = self._center()
        self._tab._send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})

    def click(self, mover_mouse=False):
        """Clique de verdade (eventos de mouse), como o do Selenium.
        O Chrome só responde o 'mouseMoved' no próximo quadro (~16 ms), então ele fica opcional:
        sem ele a página ainda recebe mouseover, mouseenter, mousedown, mouseup e click."""
        fim = time.monotonic() + self._tab.browser._espera
        while True:  # espera o elemento ficar visível e livre (com implicitly_wait > 0)
            try:
                x, y = self._center(); break
            except (ElementNotInteractableException, ElementClickInterceptedException):
                if time.monotonic() >= fim:
                    raise
                time.sleep(0.05)
        t = self._tab
        if mover_mouse:
            t._send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
        t._send("Input.dispatchMouseEvent", {"type": "mousePressed", "x": x, "y": y, "button": "left", "clickCount": 1})
        # Se o clique abrir um alert(), o Chrome só responde depois que o alerta for fechado:
        # então não esperamos a resposta quando um diálogo abre.
        t._dialog_event.clear()
        fut = t._conn.send_async("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": x, "y": y,
                                                              "button": "left", "clickCount": 1}, t.session_id)
        fim = time.monotonic() + t._conn.timeout
        while not fut.done() and not t._dialog_event.is_set() and time.monotonic() < fim:
            futures.wait([fut], timeout=0.02)
        if fut.done():
            fut.result()

    def clear(self):
        self._value("function(){this.focus();if('value' in this){this.value=''}else{this.textContent=''}"
                    "this.dispatchEvent(new Event('input',{bubbles:true}));this.dispatchEvent(new Event('change',{bubbles:true}))}")

    def send_keys(self, *values):
        if self._value("function(){return this.tagName==='INPUT'&&this.type==='file'}"):
            return self.upload(*"\n".join(str(v) for v in values).split("\n"))  # igual ao Selenium
        self._value("function(){this.focus()}")
        t = self._tab
        buf = ""
        for ch in "".join(str(v) for v in values):
            if ch in _KEYS:
                if buf:
                    t._send("Input.insertText", {"text": buf}); buf = ""
                key, code, kc, txt = _KEYS[ch]
                down = {"type": "keyDown" if txt else "rawKeyDown", "key": key, "code": code,
                        "windowsVirtualKeyCode": kc, "nativeVirtualKeyCode": kc}
                if txt:
                    down["text"] = txt
                t._send("Input.dispatchKeyEvent", down)
                t._send("Input.dispatchKeyEvent", {"type": "keyUp", "key": key, "code": code,
                                                   "windowsVirtualKeyCode": kc, "nativeVirtualKeyCode": kc})
            else:
                buf += ch
        if buf:
            t._send("Input.insertText", {"text": buf})

    def fill(self, texto):
        """Limpa o campo e digita o texto (como o fill do Playwright)."""
        self.clear()
        if texto:
            self.send_keys(texto)
        self._value("function(){this.dispatchEvent(new Event('change',{bubbles:true}))}")

    def submit(self):
        self._value("function(){const f=this.form||this.closest('form');if(f)f.requestSubmit?f.requestSubmit():f.submit()}")

    def screenshot_as_png(self):
        r = self._value("function(){this.scrollIntoView({block:'center'});const r=this.getBoundingClientRect();"
                        "return [r.left+scrollX,r.top+scrollY,r.width,r.height]}")
        data = self._tab._send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True,
                                                          "clip": {"x": r[0], "y": r[1], "width": max(r[2], 1),
                                                                   "height": max(r[3], 1), "scale": 1}})["data"]
        return base64.b64decode(data)

    def __repr__(self):
        return f"<Element {self.tag_name}>"


class Tab(TabExtras, _Scope):
    """Uma aba. O Navegador repassa para a aba atual os métodos que você chamar nele."""

    def __init__(self, browser, target_id):
        self.browser, self._conn, self.target_id, self.tab = browser, browser._conn, target_id, self
        self.session_id = self._conn.send("Target.attachToTarget", {"targetId": target_id, "flatten": True})["sessionId"]
        self._dialog = None
        self._dialog_event = threading.Event()
        self._conn.on("Page.javascriptDialogOpening", self._on_dialog, self.session_id)
        self._conn.on("Page.javascriptDialogClosed", lambda p: setattr(self, "_dialog", None), self.session_id)
        self._conn.on("Page.frameNavigated", self._on_nav, self.session_id)
        # Navegações: cada uma tem um loaderId. Guardamos qual é o atual e quais já terminaram de
        # carregar, para esperar a navegação certa (e não um evento 'load' antigo).
        self._nav_cv = threading.Condition()
        self._loader = None
        self._carregados = []
        self.browser_context_id = None
        self._conn.on("Page.lifecycleEvent", self._ev_ciclo, self.session_id)
        self._init_extras()
        self._send("Page.enable")
        self._send("Page.setLifecycleEventsEnabled", {"enabled": True})
        self._send("Page.setInterceptFileChooserDialog", {"enabled": False})
        for js in getattr(browser, "_init_scripts", []):
            self.add_init_script(js)

    def _send(self, method, params=None, timeout=None):
        return self._conn.send(method, params, self.session_id, timeout)

    def _on_nav(self, p):
        f = p.get("frame", {})
        if not f.get("parentId"):
            self._win_cache = None
            with self._nav_cv:
                self._loader = f.get("loaderId") or self._loader
                self._nav_cv.notify_all()

    def _ev_ciclo(self, p):
        if p.get("frameId") != self.target_id:  # só o frame principal (tem o mesmo id do alvo)
            return
        with self._nav_cv:
            if p["name"] == "init":
                self._loader = p.get("loaderId")
            elif p["name"] == "load":
                self._carregados.append(p.get("loaderId"))
                del self._carregados[:-50]
            self._nav_cv.notify_all()

    def _on_dialog(self, p):
        self._dialog = p
        self._dialog_event.set()

    # -- navegação ------------------------------------------------------------
    def _esperar_carregar(self, loader, fim, descricao):
        """Espera o evento 'load' da navegação `loader`. Sai antes se um alerta abrir ou se a
        navegação virar um download. Passou do prazo: TimeoutError."""
        t_ini = time.monotonic()
        with self._nav_cv:
            while loader not in self._carregados:
                if self._dialog_event.is_set():
                    return
                if self.browser._download_desde(self.target_id, t_ini - 1):
                    return
                resto = fim - time.monotonic()
                if resto <= 0:
                    raise TimeoutError(f"{descricao} não terminou de carregar no prazo")
                self._nav_cv.wait(min(resto, 0.1))

    def get(self, url, timeout=60):
        """Abre a URL e espera o 'load' desta navegação. Passou de `timeout`: TimeoutError."""
        fim = time.monotonic() + timeout
        self._dialog_event.clear() if self._dialog is None else None
        res = self._send("Page.navigate", {"url": url}, timeout=timeout)
        if res.get("errorText"):
            raise CDPError(f"falha ao abrir {url}: {res['errorText']}")
        if res.get("loaderId"):  # sem loaderId = navegação dentro da mesma página (#âncora)
            self._esperar_carregar(res["loaderId"], fim, url)

    def wait_load(self, timeout=30, inicio=0.15):
        """Espera a página atual terminar de carregar (depois de um clique ou Enter que abre outra página).
        Espera até `inicio` segundos uma navegação nova começar; se começar, espera o 'load' dela.
        Para não depender do tempo, prefira `with nav.expect_navigation(): el.click()`."""
        fim = time.monotonic() + timeout
        with self._nav_cv:
            antes = self._loader
            limite = time.monotonic() + inicio
            while self._loader == antes and time.monotonic() < limite:
                self._nav_cv.wait(max(0.0, limite - time.monotonic()))
            loader = self._loader
        if loader is None:
            return
        self._esperar_carregar(loader, fim, "a página")

    @contextlib.contextmanager
    def expect_navigation(self, timeout=30):
        """Espera a navegação que o bloco provocar, sem depender de tempo:

            with nav.expect_navigation():
                nav.find_element(By.ID, "entrar").click()
        """
        with self._nav_cv:
            antes = self._loader
        yield
        fim = time.monotonic() + timeout
        with self._nav_cv:
            while self._loader == antes:
                resto = fim - time.monotonic()
                if resto <= 0:
                    raise TimeoutError("nenhuma navegação começou no prazo")
                self._nav_cv.wait(min(resto, 0.1))
            loader = self._loader
        self._esperar_carregar(loader, fim, "a navegação")

    def back(self):
        self.execute_script("history.back()"); time.sleep(0.1); self.wait_load()

    def forward(self):
        self.execute_script("history.forward()"); time.sleep(0.1); self.wait_load()

    def refresh(self):
        self._send("Page.reload"); time.sleep(0.1); self.wait_load()

    @property
    def title(self):
        return self.execute_script("return document.title")

    @property
    def current_url(self):
        return self.execute_script("return location.href")

    @property
    def page_source(self):
        return self.execute_script("return document.documentElement.outerHTML")

    # -- imagens e PDF ----------------------------------------------------------
    def get_screenshot_as_png(self, full_page=False):
        return base64.b64decode(self._send("Page.captureScreenshot",
                                           {"format": "png", "captureBeyondViewport": full_page})["data"])

    def save_screenshot(self, path, full_page=False):
        with open(path, "wb") as f:
            f.write(self.get_screenshot_as_png(full_page))
        return True

    def print_page(self, **opts):
        """PDF da página, em bytes."""
        return base64.b64decode(self._send("Page.printToPDF", opts)["data"])

    # -- cookies e armazenamento -------------------------------------------------
    def get_cookies(self):
        return self._send("Network.getCookies", {"urls": [self.current_url]})["cookies"]

    def get_cookie(self, name):
        return next((c for c in self.get_cookies() if c["name"] == name), None)

    def add_cookie(self, cookie):
        c = dict(cookie)
        if "domain" not in c and "url" not in c:
            c["url"] = self.current_url
        if "expiry" in c:
            c["expires"] = c.pop("expiry")
        self._send("Network.setCookie", c)

    def delete_all_cookies(self):
        self._send("Network.clearBrowserCookies")

    # -- alertas ------------------------------------------------------------------
    def wait_alert(self, timeout=5):
        fim = time.monotonic() + timeout
        while self._dialog is None:
            if time.monotonic() > fim:
                raise TimeoutError("nenhum alerta apareceu")
            time.sleep(0.01)
        return self._dialog["message"]

    @property
    def alert_text(self):
        return self._dialog["message"] if self._dialog else None

    def accept_alert(self, prompt_text=None):
        p = {"accept": True}
        if prompt_text is not None:
            p["promptText"] = prompt_text
        self._send("Page.handleJavaScriptDialog", p)
        self._dialog = None
        self._dialog_event.clear()

    def dismiss_alert(self):
        self._send("Page.handleJavaScriptDialog", {"accept": False})
        self._dialog = None
        self._dialog_event.clear()

    # -- rede -------------------------------------------------------------------------
    def block_urls(self, patterns):
        """Bloqueia downloads de URLs (ex.: ['*.png', '*.jpg', '*doubleclick*'])."""
        self._send("Network.enable")
        self._send("Network.setBlockedURLs", {"urls": list(patterns)})

    def set_user_agent(self, ua):
        self._send("Network.setUserAgentOverride", {"userAgent": ua})

    def cdp(self, method, params=None):
        """Manda qualquer comando CDP para esta aba."""
        return self._send(method, params)


def _CAMINHOS_COMUNS():
    """Onde o Chrome e o Edge (que também é Chromium) costumam ficar instalados."""
    if os.name == "nt":
        raizes = [os.environ.get(v) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        rel = [r"Google\Chrome\Application\chrome.exe", r"Chromium\Application\chrome.exe",
               r"Microsoft\Edge\Application\msedge.exe"]
        return [os.path.join(r, x) for x in rel for r in raizes if r]
    if sys.platform == "darwin":
        return ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                "/Applications/Chromium.app/Contents/MacOS/Chromium",
                "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    return ["/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser", "/snap/bin/chromium"]


def _achar_binario(binario):
    if binario:
        return binario
    env = os.environ.get("VIGIA_CHROME")
    if env:
        return env
    from .instalar import binario_instalado
    b = binario_instalado()
    if b:
        return b
    for n in ("chrome-headless-shell", "chromium", "chromium-browser", "google-chrome", "chrome", "msedge"):
        p = shutil.which(n)
        if p:
            return p
    for p in _CAMINHOS_COMUNS():
        if os.path.exists(p):
            return p
    raise FileNotFoundError("Chrome não encontrado. Rode `python -m vigia.instalar` "
                            "ou passe binario=... / defina VIGIA_CHROME.")


class Navegador(NavegadorExtras):
    """Abre um Chrome (de preferência o chrome-headless-shell) e controla pelo CDP.

    Exemplo:
        with Navegador() as nav:
            nav.get("https://example.com")
            print(nav.find_element(By.CSS_SELECTOR, "h1").text)
    """

    def __init__(self, binario=None, preset="seguro", js_heap_mb=256, bloquear_imagens=False, js_compacto=True,
                 extra_flags=(), pasta_download=None, tamanho_janela=(1366, 768), timeout=30,
                 perfil=None, proxy=None, espera_implicita=0, headless=True, limite_renderizadores=None):
        """perfil: pasta para guardar logins entre execuções (None = perfil temporário).
        proxy: 'http://host:porta', 'socks5://host:porta' ou 'http://usuario:senha@host:porta'."""
        self._espera = espera_implicita
        self._dono = True
        self.binario = _achar_binario(binario)
        shell = "headless-shell" in os.path.basename(self.binario)
        if not headless and shell:
            raise ValueError("o chrome-headless-shell não abre janela; use o Chrome completo com headless=False")
        self.flags = _flags.montar(preset, js_heap_mb, extra_flags, headless_new=headless and not shell,
                                   bloquear_imagens=bloquear_imagens, js_compacto=js_compacto,
                                   limite_renderizadores=limite_renderizadores)
        self.flags.append(f"--window-size={tamanho_janela[0]},{tamanho_janela[1]}")
        proxy_auth = None
        if proxy:
            import urllib.parse
            u = urllib.parse.urlsplit(proxy)
            if u.username:
                proxy_auth = (urllib.parse.unquote(u.username), urllib.parse.unquote(u.password or ""))
            self.flags.append(f"--proxy-server={u.scheme}://{u.hostname}:{u.port}" if u.scheme else f"--proxy-server={proxy}")
        self._perfil_temp = perfil is None
        self._udd = tempfile.mkdtemp(prefix="vigia-") if perfil is None else os.path.abspath(perfil)
        os.makedirs(self._udd, exist_ok=True)
        try:
            os.remove(os.path.join(self._udd, "DevToolsActivePort"))
        except OSError:
            pass
        cmd = [self.binario, *self.flags, "--remote-debugging-port=0", f"--user-data-dir={self._udd}", "about:blank"]
        self._log_chrome = tempfile.NamedTemporaryFile(prefix="vigia-chrome-", suffix=".log", delete=False)
        kw = {"stdout": subprocess.DEVNULL, "stderr": self._log_chrome}
        if os.name == "posix":
            kw["start_new_session"] = True
        else:  # Windows: grupo próprio (para encerrar a árvore) e sem janela de console
            kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        self.process = subprocess.Popen(cmd, **kw)
        ws = self._esperar_porta(timeout)
        self._conn = Connection(ws, timeout=timeout)
        self._init_downloads()
        self.tabs = []
        pages = [t for t in self._conn.send("Target.getTargets")["targetInfos"] if t["type"] == "page"]
        if not pages:
            pages = [{"targetId": self._conn.send("Target.createTarget", {"url": "about:blank"})["targetId"]}]
        self.current_tab = Tab(self, pages[0]["targetId"])
        self.tabs.append(self.current_tab)
        if pasta_download:
            self.set_download_dir(pasta_download)
        if proxy_auth:
            self.current_tab.authenticate(*proxy_auth)

    @classmethod
    def conectar(cls, endereco, timeout=30):
        """Conecta num Chrome já aberto com --remote-debugging-port (ex.: 'http://127.0.0.1:9222' ou a URL ws://).
        quit() só desconecta; o Chrome continua aberto."""
        import urllib.request
        nav = cls.__new__(cls)
        nav._espera, nav._dono, nav.process, nav._udd, nav._perfil_temp = 0, False, None, None, False
        nav.binario, nav.flags = None, []
        ws = endereco
        if not endereco.startswith("ws"):
            op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            ws = json.loads(op.open(endereco.rstrip("/") + "/json/version", timeout=timeout).read())["webSocketDebuggerUrl"]
        nav._conn = Connection(ws, timeout=timeout)
        nav._init_downloads()
        nav.tabs = []
        pages = [t for t in nav._conn.send("Target.getTargets")["targetInfos"] if t["type"] == "page"]
        if not pages:
            pages = [{"targetId": nav._conn.send("Target.createTarget", {"url": "about:blank"})["targetId"]}]
        nav.current_tab = Tab(nav, pages[0]["targetId"])
        nav.tabs.append(nav.current_tab)
        return nav

    def implicitly_wait(self, segundos):
        """Igual ao Selenium: find_element e click esperam até `segundos` pelo elemento."""
        self._espera = segundos

    def _esperar_porta(self, timeout):
        arq = os.path.join(self._udd, "DevToolsActivePort")
        fim = time.monotonic() + timeout
        while time.monotonic() < fim:
            if self.process.poll() is not None:
                try:
                    with open(self._log_chrome.name, encoding="utf-8", errors="replace") as f:
                        saida = f.read()[-2000:]
                except OSError:
                    saida = ""
                if "sandbox" in saida.lower() and "--no-sandbox" not in self.flags:
                    raise RuntimeError(
                        "o Chrome não conseguiu ligar o sandbox neste sistema. No Ubuntu 23.10 ou mais novo, "
                        "isso costuma ser a regra do AppArmor; libere com "
                        "`sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0`, ou, se aceitar o risco, use "
                        "Navegador(..., extra_flags=['--no-sandbox']).\nMensagem do Chrome: " + saida.strip()[-600:])
                raise RuntimeError(f"o Chrome fechou ao abrir (código {self.process.returncode}).\n"
                                   f"Mensagem do Chrome: {saida.strip()[-600:]}\nFlags: {self.flags}")
            try:
                with open(arq, encoding="utf-8") as f:
                    linhas = f.read().split()
                if len(linhas) >= 2:
                    return f"ws://127.0.0.1:{linhas[0]}{linhas[1]}"
            except OSError:
                pass
            time.sleep(0.01)
        raise TimeoutError("o Chrome não abriu a porta de controle a tempo")

    # Repassa para a aba atual tudo o que não é do navegador (get, find_element, title...)
    def __getattr__(self, name):
        if name.startswith("_") or "current_tab" not in self.__dict__:
            raise AttributeError(name)
        return getattr(self.current_tab, name)

    # -- abas ----------------------------------------------------------------------
    def new_tab(self, url="about:blank", switch=True):
        tid = self._conn.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        tab = Tab(self, tid)
        self.tabs.append(tab)
        if switch:
            self.current_tab = tab
        if url != "about:blank":
            tab.get(url)
        return tab

    def switch_to_tab(self, tab):
        self.current_tab = tab
        self._conn.send("Target.activateTarget", {"targetId": tab.target_id})

    def close_tab(self, tab=None):
        """Fecha a aba, remove os ouvintes dela e, se era anônima, apaga o contexto (cookies etc.).
        Se era a última aba, abre uma em branco para o navegador continuar usável."""
        tab = tab or self.current_tab
        try:
            self._conn.send("Target.closeTarget", {"targetId": tab.target_id})
        except CDPError:
            pass  # já estava fechada
        self._conn.off_session(tab.session_id)
        if tab.browser_context_id:
            try:
                self._conn.send("Target.disposeBrowserContext", {"browserContextId": tab.browser_context_id})
            except CDPError:
                pass
        if tab in self.tabs:
            self.tabs.remove(tab)
        if not self.tabs:
            self.new_tab()
        elif self.current_tab is tab:
            self.current_tab = self.tabs[-1]

    # -- downloads -----------------------------------------------------------------
    def set_download_dir(self, path):
        os.makedirs(path, exist_ok=True)
        self._pasta_download = os.path.abspath(path)
        self._conn.send("Browser.setDownloadBehavior", {"behavior": "allow", "downloadPath": os.path.abspath(path),
                                                        "eventsEnabled": True})

    def cdp_browser(self, method, params=None):
        """Comando CDP no nível do navegador (não de uma aba)."""
        return self._conn.send(method, params)

    # -- fechar ----------------------------------------------------------------------
    def quit(self):
        if not self._dono:  # conectado com conectar(): só desconecta
            self._conn.close()
            return
        try:
            self._conn.send("Browser.close", timeout=3)
        except Exception:
            pass
        self._conn.close()
        try:
            self.process.wait(3)
        except subprocess.TimeoutExpired:
            if os.name == "posix":
                try:
                    os.killpg(self.process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.process.pid)], capture_output=True)
            self.process.wait(3)
        try:
            self._log_chrome.close(); os.remove(self._log_chrome.name)
        except (AttributeError, OSError):
            pass
        if self._perfil_temp:
            for _ in range(20):  # no Windows os arquivos podem ficar presos alguns instantes
                shutil.rmtree(self._udd, ignore_errors=True)
                if not os.path.exists(self._udd):
                    break
                time.sleep(0.1)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.quit()
