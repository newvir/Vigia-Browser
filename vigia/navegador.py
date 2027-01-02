"""API parecida com a do Selenium, falando direto com o Chrome pelo CDP."""
import base64
import collections
import contextlib
import json
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import warnings
import weakref

from . import flags as _flags
from .cdp import CDPError, Connection, UnexpectedAlertOpenException
from .localizador import Locator, LocalizadorMixin, _passo_seletor, _soltar
from .recursos import ElementoExtras, NavegadorExtras, ShadowRoot, TabExtras, _KEYS, _enviar_entrada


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


_ESTRATEGIAS = {v for k, v in vars(By).items() if k.isupper()}


class Keys:
    """Teclas especiais para o send_keys, com os mesmos nomes e códigos do Selenium."""
    NULL = "\ue000"
    CANCEL = "\ue001"
    HELP = "\ue002"
    BACKSPACE = "\ue003"
    BACK_SPACE = "\ue003"
    TAB = "\ue004"
    CLEAR = "\ue005"
    RETURN = "\ue006"
    ENTER = "\ue007"
    SHIFT = "\ue008"
    LEFT_SHIFT = "\ue008"
    CONTROL = "\ue009"
    LEFT_CONTROL = "\ue009"
    ALT = "\ue00a"
    LEFT_ALT = "\ue00a"
    PAUSE = "\ue00b"
    ESCAPE = "\ue00c"
    SPACE = "\ue00d"
    PAGE_UP = "\ue00e"
    PAGE_DOWN = "\ue00f"
    END = "\ue010"
    HOME = "\ue011"
    LEFT = "\ue012"
    ARROW_LEFT = "\ue012"
    UP = "\ue013"
    ARROW_UP = "\ue013"
    RIGHT = "\ue014"
    ARROW_RIGHT = "\ue014"
    DOWN = "\ue015"
    ARROW_DOWN = "\ue015"
    INSERT = "\ue016"
    DELETE = "\ue017"
    SEMICOLON = "\ue018"
    EQUALS = "\ue019"
    NUMPAD0 = "\ue01a"
    NUMPAD1 = "\ue01b"
    NUMPAD2 = "\ue01c"
    NUMPAD3 = "\ue01d"
    NUMPAD4 = "\ue01e"
    NUMPAD5 = "\ue01f"
    NUMPAD6 = "\ue020"
    NUMPAD7 = "\ue021"
    NUMPAD8 = "\ue022"
    NUMPAD9 = "\ue023"
    MULTIPLY = "\ue024"
    ADD = "\ue025"
    SEPARATOR = "\ue026"
    SUBTRACT = "\ue027"
    DECIMAL = "\ue028"
    DIVIDE = "\ue029"
    F1 = "\ue031"
    F2 = "\ue032"
    F3 = "\ue033"
    F4 = "\ue034"
    F5 = "\ue035"
    F6 = "\ue036"
    F7 = "\ue037"
    F8 = "\ue038"
    F9 = "\ue039"
    F10 = "\ue03a"
    F11 = "\ue03b"
    F12 = "\ue03c"
    META = "\ue03d"
    COMMAND = "\ue03d"
    LEFT_META = "\ue03d"
    LEFT_COMMAND = "\ue03d"
    LEFT_OPTION = "\ue00a"
    RIGHT_SHIFT = "\ue050"
    RIGHT_CONTROL = "\ue051"
    RIGHT_ALT = "\ue052"
    RIGHT_OPTION = "\ue052"
    RIGHT_META = "\ue053"
    ZENKAKU_HANKAKU = "\ue040"


# Achar elementos: roda dentro da página. `root` é document ou um elemento.
_FIND_JS = r"""function(by, value, all){
  const root = (this && this.nodeType) ? this : document;
  if (root.nodeType === 1 && !root.isConnected) throw new Error('__vigia_stale__');
  const doc = root.ownerDocument || root;
  const xp = (expr) => {
    const tipo = doc.evaluate(expr, root, null, XPathResult.ANY_TYPE, null).resultType;
    if (tipo >= 1 && tipo <= 3) throw new Error('o XPath ' + expr + ' devolve ' + ['', 'um número', 'um texto', 'um booleano'][tipo]
      + ', não elementos; para ler esse valor use execute_script com document.evaluate');
    const r = doc.evaluate(expr, root, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
    const out = []; for (let i = 0; i < r.snapshotLength; i++) out.push(r.snapshotItem(i)); return out; };
  const texto = a => a.innerText ?? a.textContent;  // um <a> dentro de <svg> não tem innerText
  let list;
  switch (by) {
    case 'id': list = Array.from(root.querySelectorAll('#' + CSS.escape(value))); break;
    case 'name': list = Array.from(root.querySelectorAll('[name="' + CSS.escape(value) + '"]')); break;
    case 'tag name': list = Array.from(root.getElementsByTagName ? root.getElementsByTagName(value)
                                       : root.querySelectorAll(value === '*' ? '*' : CSS.escape(value))); break;
    case 'class name': list = Array.from(root.getElementsByClassName ? root.getElementsByClassName(value)
                                         : root.querySelectorAll(value.trim().split(/\s+/).map(c => '.' + CSS.escape(c)).join(''))); break;
    case 'xpath': list = xp(value); break;
    case 'link text': list = Array.from(root.querySelectorAll('a')).filter(a => texto(a).trim() === value); break;
    case 'partial link text': list = Array.from(root.querySelectorAll('a')).filter(a => texto(a).includes(value)); break;
    default: list = Array.from(root.querySelectorAll(value));
  }
  return all ? list : (list[0] || null);
}"""


# Foca e digita na mesma tarefa da página. Com Input.insertText, um iframe de terceiros que chama focus() entre o
# nosso foco e o texto recebe a senha no lugar do campo. execCommand não dispara beforeinput: por isso só em senhas.
_DIGITAR_SENHA_JS = ("function(t){this.focus();try{return this.ownerDocument.execCommand('insertText',false,t)}"
                     "catch(e){return false}}")


def _url_sem_senha(url):
    """'http://ana:segredo@site/' -> 'http://***@site/', para a senha não aparecer em exceções e logs."""
    return re.sub(r"^([A-Za-z][\w+.-]*://)[^/?#]*@", r"\1***@", str(url))


# Valor de um script -> Python. Roda na página com o objeto em `this` e devolve {t, v}:
# t=0: v é o próprio objeto (nada especial dentro; o Chrome copia direto); t=1: v tem marcas {$vigia: tipo, x: valor}
# para o que o JSON não leva (NaN, BigInt, Date, Map, nós da página...); t=2: lista só de nós.
# Com modo='nos', devolve os nós encontrados, na ordem em que as marcas 'e' os numeram.
_VALOR_JS = r"""function(modo){
  const nt = Object.getOwnPropertyDescriptor(Node.prototype, 'nodeType').get;
  const no = v => { try { return (v instanceof Node || typeof v.nodeType === 'number') && nt.call(v) > 0; } catch (e) { return false; } };
  const tag = v => Object.prototype.toString.call(v).slice(8, -1);
  const LISTA = /^(NodeList|RadioNodeList|HTMLCollection|HTMLOptionsCollection|HTMLFormControlsCollection|HTMLAllCollection|FileList|Arguments|(Big)?(Int|Uint|Float)\d+(Clamped)?Array)$/;
  const lista = v => Array.isArray(v) || LISTA.test(tag(v));
  const nos = [], pais = new Set();
  let esp = false;
  const marca = (k, x) => { esp = true; return {$vigia: k, x}; };
  const ler = (v, k) => { try { return v[k]; } catch (e) { return undefined; } };
  const cod = v => {
    switch (typeof v) {
      case 'number': return Number.isFinite(v) ? v : marca('n', String(v));
      case 'bigint': return marca('i', String(v));
      case 'symbol': return marca('z', null);
      case 'undefined': return null;
      case 'function': return {};
      case 'object': break;
      default: return v;
    }
    if (v === null) return null;
    if (no(v)) { nos.push(v); return marca('e', nos.length - 1); }
    if (ler(v, 'window') === v) throw new Error('o objeto window não pode ser devolvido para o Python');
    if (pais.has(v)) throw new Error('o valor tem referência circular e não pode ser devolvido para o Python');
    pais.add(v);
    let r;
    const t = tag(v);
    if (lista(v)) {
      if (!Array.isArray(v)) esp = true;
      r = []; const n = v.length; for (let i = 0; i < n; i++) r.push(cod(ler(v, i)));
    } else if (t === 'Map') { r = []; v.forEach((x, k) => r.push([cod(k), cod(x)])); r = marca('m', r); }
    else if (t === 'Set') { esp = true; r = []; v.forEach(x => r.push(cod(x))); }
    else if (typeof ler(v, 'toJSON') === 'function') { esp = true; r = cod(v.toJSON()); }
    else {
      r = {};
      for (const k of Object.keys(v)) { const x = ler(v, k); if (x !== undefined) r[k] = cod(x); }
    }
    pais.delete(v);
    return r;
  };
  if (modo !== 'nos' && lista(this)) {
    let i = 0; const n = this.length; while (i < n && this[i] && no(this[i])) i++;
    if (n > 0 && i === n) return {t: 2};
  }
  const v = cod(this);
  if (modo === 'nos') return nos;
  return esp ? {t: 1, v, n: nos.length} : {t: 0, v: this};
}"""

_MSG_VELHO = "o elemento não está mais na página (ela mudou); ache de novo"
# Erros que o Chrome dá ANTES de rodar o script, porque a página ou o iframe mudou: repetir é seguro.
_NAO_RODOU = ("Cannot find context", "Could not find object", "Session with given id not found")


def _sumiu(e):
    """O erro do CDP quer dizer que o objeto não existe mais (página, iframe ou contexto trocado)?"""
    m = str(e)
    return any(x in m for x in _NAO_RODOU) or "context was destroyed" in m or _SessaoIframe.MSG_TROCOU in m


def _nao_finito(a):
    return isinstance(a, float) and not math.isfinite(a)


def _js_nao_finito(a):
    return "NaN" if a != a else "Infinity" if a > 0 else "-Infinity"


def _cdp_arg(a):
    if isinstance(a, (Element, ShadowRoot)):
        return {"objectId": a._oid}
    if _nao_finito(a):  # o JSON não tem NaN nem infinito: o Chrome nem responderia ao comando
        return {"unserializableValue": _js_nao_finito(a)}
    return {"value": a}


def _especial_dentro(a):
    """Há um elemento, NaN ou infinito dentro desta lista ou deste dicionário?"""
    if isinstance(a, dict):
        a = a.values()
    elif not isinstance(a, (list, tuple)):
        return False
    return any(isinstance(x, (Element, ShadowRoot)) or _nao_finito(x) or _especial_dentro(x) for x in a)


def _preparar_args(fn, args):
    """Argumentos para o Runtime.callFunctionOn. O Chrome só aceita elementos soltos; os que estão dentro de listas
    e dicionários vão como argumentos a mais e são postos no lugar por uma função em volta."""
    if not any(_especial_dentro(a) for a in args):
        return fn, [_cdp_arg(a) for a in args]
    extras = []

    def trocar(a):
        if isinstance(a, (Element, ShadowRoot)) or _nao_finito(a):
            extras.append(_cdp_arg(a))
            return {"$vigia": len(extras) - 1}
        if isinstance(a, dict):
            return {k: trocar(v) for k, v in a.items()}
        if isinstance(a, (list, tuple)):
            return [trocar(v) for v in a]
        return a
    prontos = [{"value": trocar(a)} if _especial_dentro(a) else _cdp_arg(a) for a in args]
    fn = ("function(...a){const x=a.splice(%d);const t=v=>{if(!v||typeof v!=='object'||v.nodeType)return v;"
          "if(typeof v.$vigia==='number')return x[v.$vigia];for(const k of Object.keys(v))v[k]=t(v[k]);return v};"
          "return (%s).apply(this,a.map((v,i)=>%s.includes(i)?t(v):v))}"
          % (len(prontos), fn, json.dumps([i for i, a in enumerate(args) if _especial_dentro(a)])))
    return fn, prontos + extras


def _nao_serializavel(txt):
    """'NaN', 'Infinity', '-0' e '123n' do Chrome -> float ou int do Python."""
    if txt is None:
        return None
    return int(txt[:-1]) if txt.endswith("n") else float(txt.replace("Infinity", "inf"))


class _SessaoIframe:
    """Conexão do CDP com um iframe que o Chrome pôs em outro processo."""
    MSG_CAIU = "o iframe caiu (o processo dele terminou); recarregue a página"
    MSG_TROCOU = "o iframe saiu da página ou trocou de processo"

    def __init__(self, conn, session_id):
        self.id, self._conn, self.caiu, self.tab = session_id, conn, False, None
        conn.on("Inspector.targetCrashed", self._ao_cair, session_id)

    def _ao_cair(self, p):
        self.caiu = True
        self._conn.falhar_sessao(self.id, self.MSG_CAIU)


class _Scope(LocalizadorMixin):
    """Algo onde dá para achar elementos e rodar JS: a aba (frame principal) ou um iframe."""
    tab = None
    context_id = None

    @property
    def _sid(self):
        """Sessão do CDP onde vivem os objetos deste escopo."""
        return self.tab.session_id

    # -- JS -----------------------------------------------------------------
    def _window_oid(self):
        cache = getattr(self, "_win_cache", None)
        if cache:
            return cache
        oid = self._send("Runtime.evaluate", {"expression": "window"})["result"]["objectId"]
        self._win_cache = oid  # some quando a página navega (Page.frameNavigated)
        return oid

    def _renovar(self):
        """A página mudou desde o último comando: pega o window novo."""
        self._win_cache = None

    def _erro_js(self, res):
        """A exceção do Python para uma resposta do Chrome com exceptionDetails."""
        d = res["exceptionDetails"]
        exc = d.get("exception") or {}
        _soltar(self, exc.get("objectId"), res.get("result", {}).get("objectId"))  # o erro vem nos dois lugares
        msg = exc.get("description") or d.get("text") or ""
        if "__vigia_stale__" in msg:
            return StaleElementReferenceException("o elemento não está mais na página; ache de novo")
        if not exc.get("description") and "value" in exc:  # throw 'texto'
            msg = f"{msg} {exc['value']}"
        return JavascriptException(msg)

    def _call(self, fn, args=(), this_oid=None, await_promise=False, by_value=False, timeout=None, repetir=True):
        """Chama uma função JS e devolve o RemoteObject do resultado. timeout: quanto esperar a resposta do Chrome
        (padrão: o timeout do Navegador); scripts assíncronos longos passam um maior. repetir=False (scripts do
        usuário): se a página mudar, só tenta de novo quando é certo que o script não chegou a rodar."""
        fn, argumentos = _preparar_args(fn, args)
        params = {"functionDeclaration": fn, "arguments": argumentos,
                  "awaitPromise": await_promise, "returnByValue": by_value, "userGesture": True}
        try:
            try:
                res = self._send("Runtime.callFunctionOn", dict(params, objectId=this_oid or self._window_oid()), timeout)
            except CDPError as e:
                if this_oid or not (repetir or any(x in str(e) for x in _NAO_RODOU)):
                    raise
                self._renovar()
                res = self._send("Runtime.callFunctionOn", dict(params, objectId=self._window_oid()), timeout)
        except CDPError as e:
            if "Could not find object" in str(e) or (this_oid and _sumiu(e)):
                raise StaleElementReferenceException(_MSG_VELHO) from e
            if "same JavaScript world" in str(e):  # elemento de outro documento: da página anterior ou de um iframe?
                for a in args:
                    if isinstance(a, Element):
                        a._value("function(){return 1}")  # da página anterior: StaleElementReferenceException
            raise
        if "exceptionDetails" in res:
            raise self._erro_js(res)
        return res["result"]

    def _to_python(self, ro):
        t = ro.get("type")
        if t == "undefined" or ro.get("subtype") == "null":
            return None
        if t != "object" and t != "function":
            return ro["value"] if "value" in ro else _nao_serializavel(ro.get("unserializableValue"))
        oid = ro["objectId"]
        if ro.get("subtype") == "node":
            return Element(self, oid)
        try:
            r = self._no_objeto(oid, _VALOR_JS, by_value=True)["value"]
            if r["t"] == 0:
                return r.get("v")
            if r["t"] == 2:
                return self._elementos(oid)
            if not r["n"]:
                return self._desmarcar(r["v"], ())
            nos = self._no_objeto(oid, _VALOR_JS, "nos")["objectId"]
            try:
                return self._desmarcar(r["v"], self._elementos(nos))
            finally:
                _soltar(self, nos)
        finally:
            _soltar(self, oid)  # só era preciso para ler o valor; sem isto ficaria na memória da página

    def _no_objeto(self, oid, fn, *args, by_value=False):
        res = self._send("Runtime.callFunctionOn", {"functionDeclaration": fn, "objectId": oid, "returnByValue": by_value,
                                                    "arguments": [{"value": a} for a in args]})
        if "exceptionDetails" in res:
            raise self._erro_js(res)
        return res["result"]

    def _elementos(self, oid):
        """Os nós de uma lista da página, na ordem."""
        res = self._send("Runtime.getProperties", {"objectId": oid, "ownProperties": True})
        els, sobras = [], []
        for p in res.get("result", []) + res.get("internalProperties", []):
            v = p.get("value") or {}
            if p["name"].isdigit() and v.get("subtype") == "node":
                els.append((int(p["name"]), Element(self, v["objectId"])))
            else:
                sobras.append(v.get("objectId"))  # o [[Prototype]] da lista
        _soltar(self, *sobras)
        return [e for _, e in sorted(els, key=lambda x: x[0])]

    def _desmarcar(self, v, nos):
        """Troca as marcas do _VALOR_JS pelos valores do Python."""
        if isinstance(v, list):
            return [self._desmarcar(x, nos) for x in v]
        if not isinstance(v, dict):
            return v
        tipo = v.get("$vigia")
        if tipo is None or "x" not in v:
            return {k: self._desmarcar(x, nos) for k, x in v.items()}
        x = v["x"]
        if tipo == "e":
            return nos[x]
        if tipo == "n":
            return _nao_serializavel(x)
        if tipo == "i":
            return int(x)
        if tipo == "m":
            pares = [(self._desmarcar(k, nos), self._desmarcar(y, nos)) for k, y in x]
            try:
                return dict(pares)
            except TypeError:  # chave que o dict não aceita (um objeto): fica a lista de pares
                return pares
        return None

    def execute_script(self, script, *args):
        """Igual ao Selenium: o script é o corpo de uma função, com `return` e `arguments`.
        Se um alerta abrir enquanto ele roda, volta None e o próximo comando avisa (UnexpectedAlertOpenException)."""
        try:
            return self._rodar_js(script, *args)
        except UnexpectedAlertOpenException as e:
            if not e.durante:
                raise
            return None

    def _rodar_js(self, script, *args):
        """execute_script() que também falha quando o alerta abre no meio (title, current_url e page_source)."""
        if not args and not self.context_id:
            res = self._send("Runtime.evaluate", {"expression": f"(function(){{{script}\n}})()",
                                                  "returnByValue": False, "userGesture": True})
            if "exceptionDetails" in res:
                raise self._erro_js(res)
            return self._to_python(res["result"])
        return self._to_python(self._call(f"function(){{{script}\n}}", args, repetir=False))

    def execute_async_script(self, script, *args, timeout=30):
        """Igual ao Selenium: o último argumento é a função de retorno (callback)."""
        fn = ("function(){const a=Array.from(arguments);return new Promise((res,rej)=>{"
              "const t=setTimeout(()=>rej(new Error('script assíncrono passou do tempo')),%d);"
              "a.push(v=>{clearTimeout(t);res(v)});(function(){%s\n}).apply(this,a)})}" % (timeout * 1000, script))
        # o Chrome só responde quando o script termina: espera o prazo do script, com folga, e não o padrão de 30 s
        return self._to_python(self._call(fn, args, await_promise=True, timeout=timeout + 10, repetir=False))

    # -- achar elementos ----------------------------------------------------
    def _find(self, by, value, all_, root_oid=None, timeout=0):
        by = {"css": "css selector"}.get(by, by)
        if value is None:  # find_element("h1"): um argumento só é um seletor CSS
            if by in _ESTRATEGIAS:
                raise TypeError(f"faltou o valor a procurar: find_element({by!r}, 'valor')")
            by, value = "css selector", by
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
        """Entra num iframe, do mesmo site ou de outro. Devolve um objeto com find_element/execute_script dentro dele,
        que continua valendo se o iframe navegar (os elementos achados antes, não).
        Obs.: o JS roda num 'mundo isolado' do frame: vê o DOM, mas não as variáveis da página."""
        sessao, ctx, win = _entrar_iframe(element)
        return Frame(self.tab, ctx, element._scope, element, sessao, win)

    def _offset(self):
        return 0.0, 0.0

    def _para_aba(self, x, y, conferir=False, assentar=False):
        """Ponto do viewport deste escopo -> ponto do viewport da aba, que é o que o mouse usa."""
        return x, y


def _entrar_iframe(element, prazo=5):
    """Cria o 'mundo isolado' no iframe. Devolve (sessão própria ou None, id do contexto, objectId do window).
    Com o isolamento de sites, um iframe de outro site roda em outro processo: a sessão do documento de fora não o
    conhece, e é preciso uma conexão só dele. Enquanto o iframe navega ele pode trocar de processo; por isso tenta
    de novo por um prazo curto."""
    esc = element._scope
    try:
        frame_id = esc._send("DOM.describeNode", {"objectId": element._oid})["node"].get("frameId")
    except CDPError as e:
        if _sumiu(e):
            raise StaleElementReferenceException(_MSG_VELHO) from e
        raise
    if not frame_id:
        element._value("function(){return 1}")  # um iframe removido da página: StaleElementReferenceException
        raise ValueError("o elemento não é um iframe/frame")
    fim = time.monotonic() + prazo
    while True:
        sessao, erro = None, None
        for propria in (False, True):
            try:
                if propria:
                    sessao = esc.tab.browser._sessao_iframe(frame_id)
                    if sessao.caiu:
                        raise CDPError(_SessaoIframe.MSG_CAIU)
                enviar = _enviar_para(esc, sessao)
                ctx = enviar("Page.createIsolatedWorld", {"frameId": frame_id, "worldName": "vigia",
                                                          "grantUniveralAccess": True})["executionContextId"]
                # O window é pego agora e guardado: os números de contexto são pequenos e se repetem entre processos,
                # então usar um antigo depois de uma navegação poderia cair num contexto errado.
                win = enviar("Runtime.evaluate", {"expression": "window", "contextId": ctx})["result"]["objectId"]
                return sessao, ctx, win
            except CDPError as e:
                erro = e
        if _SessaoIframe.MSG_CAIU in str(erro) or time.monotonic() >= fim or getattr(esc.tab, "fechada", False):
            raise CDPError(f"não deu para entrar no iframe ({erro})") from erro
        if sessao is not None and "Session with given id" in str(erro):  # encerrada antes de ser anotada
            esc.tab.browser._esquecer_iframe(sessao.id)
        element._value("function(){return 1}")  # se o iframe saiu da página, StaleElementReferenceException
        time.sleep(0.05)


def _enviar_para(esc, sessao):
    if sessao is None:
        return esc._send
    sessao.tab = tab = esc.tab

    def enviar(method, params=None, timeout=None):
        if tab._dialog is not None and method.startswith(tab._PRECISAM_DA_PAGINA):  # o alerta trava o iframe também
            raise tab._erro_dialogo(tab._dialog)
        return tab._conn.send(method, params, sessao.id, timeout)
    return enviar


class Frame(_Scope):
    def __init__(self, tab, context_id, parent, iframe_el, sessao=None, win=None):
        self.tab, self.context_id, self.parent, self.iframe_el = tab, context_id, parent, iframe_el
        self._sessao, self._win_cache = sessao, win  # sessão própria só se o iframe roda em outro processo

    @property
    def _sid(self):
        return self._sessao.id if self._sessao else self.parent._sid

    def _send(self, method, params=None, timeout=None):
        if self._sessao is not None and self._sessao.caiu:
            raise CDPError(_SessaoIframe.MSG_CAIU)
        return _enviar_para(self.parent, self._sessao)(method, params, timeout)

    def _window_oid(self):
        if not self._win_cache:
            self._renovar()
        return self._win_cache

    def _renovar(self):
        """O iframe navegou: entra de novo (ele pode até ter mudado de processo)."""
        self._sessao, self.context_id, self._win_cache = _entrar_iframe(self.iframe_el)

    def _offset(self):
        return self._para_aba(0.0, 0.0)

    def _ponto(self, x, y):
        """(x, y, o que está por cima do iframe ou None, está fora da área visível?) nas coordenadas da aba. Conta
        borda, padding e escala (transform: scale) do iframe."""
        x, y, por_cima, fora = self.iframe_el._value("""function(x,y){
            const r=this.getBoundingClientRect(), c=getComputedStyle(this);
            const ex=this.offsetWidth?r.width/this.offsetWidth:1, ey=this.offsetHeight?r.height/this.offsetHeight:1;
            const X=r.left+(parseFloat(c.borderLeftWidth)+parseFloat(c.paddingLeft)+x)*ex;
            const Y=r.top+(parseFloat(c.borderTopWidth)+parseFloat(c.paddingTop)+y)*ey;
            const raiz=this.getRootNode(), t=(raiz.elementFromPoint?raiz:document).elementFromPoint(X,Y);
            return [X,Y,!t||t===this?null:t.tagName,!t]}""", x, y)
        if not isinstance(self.parent, Frame):
            return x, y, por_cima, fora
        px, py, pc, pf = self.parent._ponto(x, y)
        return px, py, por_cima or pc, fora or pf

    def _outro_processo(self):
        return self._sessao is not None or (isinstance(self.parent, Frame) and self.parent._outro_processo())

    def _para_aba(self, x, y, conferir=False, assentar=False):
        """conferir: ElementClickInterceptedException se algo da página de fora cobre o iframe nesse ponto.
        assentar: espera a rolagem terminar. Um iframe em outro processo rola a página de fora sem esperar por ela:
        só vale o ponto que se repete dois quadros depois."""
        p = self._ponto(x, y)
        if (conferir or assentar) and self._outro_processo():
            fim = time.monotonic() + 1
            while True:
                self.iframe_el._value_promise("function(){return new Promise(r=>{requestAnimationFrame(()=>"
                                              "requestAnimationFrame(()=>r()));setTimeout(r,100)})}")
                antes, p = p, self._ponto(x, y)
                if (p == antes and not p[3]) or time.monotonic() >= fim:
                    break
        if conferir and p[2]:
            raise ElementClickInterceptedException(f"outro elemento ({p[2]}) está por cima do iframe")
        if conferir and self._outro_processo():
            self._esperar_mouse(p[0], p[1])
        return p[0], p[1]

    def _esperar_mouse(self, x, y, prazo=1.0):
        """Logo depois de uma rolagem, o Chrome ainda pode entregar o mouse ao processo errado, e o clique se perderia.
        Move o mouse até o ponto e só volta quando o iframe recebe o movimento (ou quando o prazo acaba)."""
        fim = time.monotonic() + prazo
        self._call("function(){window.__vigia_mouse=0;addEventListener('mousemove',()=>{window.__vigia_mouse=1},"
                   "{capture:true,once:true})}")
        while True:
            self.tab._send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
            if self._call("function(){return window.__vigia_mouse}", by_value=True).get("value") \
                    or time.monotonic() >= fim:
                return
            time.sleep(0.02)


class Element(ElementoExtras):
    def __init__(self, scope, object_id):
        self._scope, self._oid = scope, object_id

    @property
    def _tab(self):
        return self._scope.tab

    def _value_promise(self, fn, *args):
        """Como _value, mas espera a Promise que a função devolver."""
        res = self._scope._send("Runtime.callFunctionOn", {
            "functionDeclaration": fn, "objectId": self._oid, "arguments": [_cdp_arg(a) for a in args],
            "returnByValue": True, "awaitPromise": True, "userGesture": True})
        if "exceptionDetails" in res:
            raise self._scope._erro_js(res)
        return res["result"].get("value")

    def locator(self, seletor):
        """Localizador que procura dentro deste elemento (CSS, 'xpath=...' ou 'text=...')."""
        return Locator(self._scope, [_passo_seletor(seletor)], raiz=self)

    def _value(self, fn, *args):
        # Confere se o nó ainda está na página antes de usar (como o "stale element" do Selenium).
        # Um atributo (XPath '//a/@href') nunca está "conectado": vale o elemento dono dele.
        fn = ("function(...a){const n=this.nodeType===2?this.ownerElement:this;"
              "if(!n||!n.isConnected)throw new Error('__vigia_stale__');return (%s).apply(this,a)}" % fn)
        try:
            res = self._scope._send("Runtime.callFunctionOn", {
                "functionDeclaration": fn, "objectId": self._oid,
                "arguments": [_cdp_arg(a) for a in args], "returnByValue": True, "userGesture": True})
        except CDPError as e:
            if _sumiu(e):
                raise StaleElementReferenceException(_MSG_VELHO) from e
            raise
        if "exceptionDetails" in res:
            raise self._scope._erro_js(res)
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
            const raiz=this.getRootNode().elementFromPoint?this.getRootNode():document;  // dentro de shadow DOM
            const dentro=t=>{for(;t;t=t.parentNode||t.host)if(t===this)return true;return false};
            const ponto=q=>{const x=q.left+q.width/2, y=q.top+q.height/2; return {x,y,top:raiz.elementFromPoint(x,y)}};
            let p=ponto(r);
            if(vis&&!dentro(p.top))  // link quebrado em várias linhas: o meio da caixa pode cair fora do texto
              for(const q of this.getClientRects()) if(q.width>0&&q.height>0){
                const outro=ponto(q); if(dentro(outro.top)){p=outro;break} }
            const ok=!p.top||dentro(p.top)||p.top.contains(this);
            const fora=p.x<0||p.y<0||p.x>=innerWidth||p.y>=innerHeight;
            return {vis, ok, fora, x:p.x, y:p.y, top: p.top? p.top.tagName : null}}""")
        if not r["vis"]:
            raise ElementNotInteractableException("elemento não está visível para clicar")
        if r["fora"] and not r["top"]:
            raise ElementNotInteractableException("o elemento está fora da janela e a rolagem não chega nele")
        if not r["ok"]:
            raise ElementClickInterceptedException(f"outro elemento ({r['top']}) está por cima do alvo")
        return self._scope._para_aba(r["x"], r["y"], conferir=True)

    def _esperar_interagir(self, fn):
        """Roda fn até ela parar de reclamar que o elemento não está pronto, pelo prazo do implicitly_wait."""
        fim = time.monotonic() + self._tab.browser._espera
        while True:
            try:
                return fn()
            except (ElementNotInteractableException, ElementClickInterceptedException):
                if time.monotonic() >= fim:
                    raise
                time.sleep(0.05)

    def hover(self):
        """Move o mouse até o elemento (dispara mousemove/mouseover)."""
        x, y = self._center()
        self._tab.mouse.move(x, y)

    def click(self, mover_mouse=False):
        """Clique de verdade (eventos de mouse), como o do Selenium.
        O Chrome só responde o 'mouseMoved' no próximo quadro (~16 ms), então ele fica opcional:
        sem ele a página ainda recebe mouseover, mouseenter, mousedown, mouseup e click."""
        x, y = self._xy()
        self._clicar_xy(x, y, mover_mouse=mover_mouse)

    def _clicar_xy(self, x, y, button="left", cliques=1, modificadores=None, mover_mouse=False):
        t = self._tab
        mods = t.keyboard.mods
        for m in (modificadores or ()):
            mods |= {"alt": 1, "control": 2, "ctrl": 2, "meta": 4, "shift": 8}[m.lower()]
        base = {"x": x, "y": y, "button": button, "modifiers": mods}
        t.mouse.x, t.mouse.y = x, y
        if mover_mouse:
            t._send("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y, "modifiers": mods})
        for n in range(1, cliques + 1):
            if not _enviar_entrada(t, "Input.dispatchMouseEvent", [dict(base, type="mousePressed", clickCount=n)]):
                # um alert() no mousedown: o botão solta quando o alerta fechar
                t._conn.send_async("Input.dispatchMouseEvent", dict(base, type="mouseReleased", clickCount=n), t.session_id)
                return
            if not _enviar_entrada(t, "Input.dispatchMouseEvent", [dict(base, type="mouseReleased", clickCount=n)],
                                   exigir=False):
                return

    def _conferir_editavel(self):
        """Limpar ou preencher um campo desabilitado ou somente leitura não é algo que o usuário da página consiga."""
        motivo = self._value("""function(){
            if(this.matches(':disabled')) return 'está desabilitado';
            if(/^(INPUT|TEXTAREA)$/.test(this.tagName)) return this.readOnly ? 'é somente leitura' : null;
            return this.isContentEditable||typeof this.value==='string' ? null : 'não é um campo de texto'}""")
        if motivo:
            raise ElementNotInteractableException(f"não dá para preencher: o elemento {motivo}")

    def _por_valor(self, valor):
        """Põe o valor direto no campo e avisa a página. Usa o setter do navegador, e não o que o React troca no
        próprio elemento: com o dele, o React acha que nada mudou e ignora o evento."""
        return self._value("""function(v){
            this.focus();
            const proto={INPUT:HTMLInputElement,TEXTAREA:HTMLTextAreaElement}[this.tagName];
            if(proto) Object.getOwnPropertyDescriptor(proto.prototype,'value').set.call(this,v);
            else if(typeof this.value==='string'&&!this.isContentEditable) this.value=v;
            else this.textContent=v;
            this.dispatchEvent(new Event('input',{bubbles:true}));this.dispatchEvent(new Event('change',{bubbles:true}));
            return proto?this.value:v}""", valor)

    def clear(self):
        self._esperar_interagir(self._conferir_editavel)
        self._por_valor("")

    def _focar_para_digitar(self):
        """Foca o elemento e põe o cursor no fim, como o Selenium. Se ele já tem o foco, o cursor fica onde está.
        Num campo de arquivo não faz nada e devolve 'arquivo'."""
        motivo = self._value("""function(){
            if(this.tagName==='INPUT'&&this.type==='file') return 'arquivo';
            if(this.matches(':disabled')) return 'está desabilitado';
            const raiz=this.getRootNode(), ativo=()=>raiz.activeElement;
            const ja=ativo()===this&&this!==document.body;
            this.focus();  // mesmo já ativo: o foco da janela pode estar em outro iframe
            if(ja) return null;
            const a=ativo();
            if(a!==this&&this!==document.body&&this!==document.documentElement&&!(a&&a!==document.body&&this.contains(a))
               &&!(this.isContentEditable&&a&&a.contains(this)))
              return 'não recebe foco (não é um campo ou está escondido)';
            if(this.tagName==='INPUT'||this.tagName==='TEXTAREA'){
              try{const n=this.value.length;this.setSelectionRange(n,n)}
              catch(e){  // email e number não têm setSelectionRange
                if(/^(email|number)$/.test(this.type)){this.select();getSelection().modify('move','forward','line')} }
            }else if(this.isContentEditable){
              const s=getSelection(); s.selectAllChildren(this); s.collapseToEnd() }
            return null}""")
        if motivo and motivo != "arquivo":
            raise ElementNotInteractableException(f"não dá para digitar: o elemento {motivo}")
        return motivo

    def send_keys(self, *values):
        """Digita no elemento, tecla por tecla (keydown, keypress, input e keyup), como o do Selenium. Aceita as teclas
        de Keys; um modificador vale até Keys.NULL ou o fim da chamada: send_keys(Keys.CONTROL, "a").
        Num campo de senha o texto entra de uma vez (input, sem keydown), para nenhum iframe tomar o foco no meio."""
        if self._esperar_interagir(self._focar_para_digitar) == "arquivo":
            return self.upload(*"\n".join(str(v) for v in values).split("\n"))  # igual ao Selenium
        self._digitar("".join(str(v) for v in values), self._value(self._TIPO_JS) == "password")

    _TIPO_JS = "function(){return this.tagName==='INPUT'?this.type:this.tagName}"

    def _digitar(self, texto, senha=False):
        """Digita no elemento. Nunca escolhe arquivos: num <input type=file> dá ValueError."""
        if self._focar_para_digitar() == "arquivo":
            raise ValueError("digitar não escolhe arquivos; num <input type=file> use upload()")
        if senha:  # o texto até a primeira tecla especial vai de uma vez, sem chance de outro frame tomar o foco
            n = next((i for i, ch in enumerate(texto) if ch in _KEYS), len(texto))
            if n and self._value(_DIGITAR_SENHA_JS, texto[:n]) is not False:
                texto = texto[n:]
        if texto:
            self._tab.keyboard.type(texto)

    def fill(self, texto):
        """Limpa o campo e põe o texto de uma vez (como o fill do Playwright), sem eventos de teclado. Data, hora, cor
        e range recebem o valor pronto ("2026-12-25"). Para a página ver cada tecla, use clear() e send_keys()."""
        texto = "" if texto is None else str(texto)
        tipo = self._value(self._TIPO_JS)
        if tipo == "file":  # um texto lido da página não pode virar o envio de um arquivo desta máquina
            raise ValueError("fill() não escolhe arquivos; num <input type=file> use upload()")
        if tipo in ("date", "time", "datetime-local", "month", "week", "color", "range"):
            self._esperar_interagir(self._conferir_editavel)
            ficou = self._por_valor(texto)
            if texto and ficou.lower() != texto.lower():
                raise ValueError(f"o campo do tipo {tipo} não aceitou o valor {texto!r}")
            return
        self.clear()
        if tipo == "password" or any(c in _KEYS and c not in "\t\r\n" for c in texto) or (tipo.islower() and "\n" in texto):
            if texto:  # senha, ou tem Keys.ENTER (ou um Enter num campo de uma linha): aperta a tecla
                self._digitar(texto, tipo == "password")
        elif texto:
            if self._focar_para_digitar() == "arquivo":  # a página trocou o tipo do campo agora
                raise ValueError("fill() não escolhe arquivos; num <input type=file> use upload()")
            self._tab.keyboard.insert_text(texto)
        self._value("function(){this.dispatchEvent(new Event('change',{bubbles:true}))}")

    def submit(self):
        self._value("function(){const f=this.form||this.closest('form');if(f)f.requestSubmit?f.requestSubmit():f.submit()}")

    def screenshot_as_png(self):
        r = self._value("function(){this.scrollIntoView({block:'center',behavior:'instant'});const r=this.getBoundingClientRect();"
                        "return [r.left+scrollX,r.top+scrollY,r.width,r.height]}")
        if self._scope is not self._tab:  # dentro de um iframe: o recorte é em coordenadas da página, não do iframe
            x, y, w, h = self._value("function(){const r=this.getBoundingClientRect();return [r.left,r.top,r.width,r.height]}")
            x1, y1 = self._scope._para_aba(x, y, assentar=True)
            x2, y2 = self._scope._para_aba(x + w, y + h)
            sx, sy = self._tab.execute_script("return [scrollX, scrollY]")
            r = [x1 + sx, y1 + sy, x2 - x1, y2 - y1]
        data = self._tab._send("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True,
                                                          "clip": {"x": r[0], "y": r[1], "width": max(r[2], 1),
                                                                   "height": max(r[3], 1), "scale": 1}})["data"]
        return base64.b64decode(data)

    def __repr__(self):
        return f"<Element {self.tag_name}>"


def _rejeitar_binding(conn):
    """Fila cheia numa chamada de expose_function(): rejeita a Promise na página, para ela não ficar pendurada."""
    def rejeitar(p, sid):
        if not str(p.get("name", "")).startswith("__sl_"):
            return
        try:
            cid = json.loads(p["payload"])["id"]
        except (ValueError, KeyError, TypeError):
            return
        msg = "Vigia: fila de eventos cheia; a chamada de %s foi recusada" % p["name"][5:]
        js = ("(()=>{const t=window.__sl_cb,c=t&&t[%s];if(c){delete t[%s];c[1](new Error(%s))}})()"
              % (json.dumps(cid), json.dumps(cid), json.dumps(msg)))
        conn.send_async("Runtime.evaluate", {"expression": js, "contextId": p["executionContextId"]}, sid)
    return rejeitar


class Navegacao:
    """O que expect_navigation() devolve: a URL nova e se a navegação foi sem recarregar (hash, pushState)."""

    def __init__(self):
        self.url, self.mesmo_documento = None, None

    def __repr__(self):
        return f"Navegacao(url={self.url!r}, mesmo_documento={self.mesmo_documento})"


class Tab(TabExtras, _Scope):
    """Uma aba. O Navegador repassa para a aba atual os métodos que você chamar nele."""

    fechada = False  # True depois que a aba fecha
    _lote = None  # lista de respostas pendentes enquanto um popup pausado é preparado (veja _send)

    def __init__(self, browser, target_id, contexto_id=None, sessao=None, pausada=False):
        """sessao: sessão que o Chrome já abriu para esta aba; pausada: ela espera Runtime.runIfWaitingForDebugger."""
        self.browser, self._conn, self.target_id, self.tab = browser, browser._conn, target_id, self
        if pausada:
            self._lote = []
        self.session_id = sessao or self._conn.send("Target.attachToTarget",
                                                    {"targetId": target_id, "flatten": True})["sessionId"]
        try:
            self._preparar(browser)
            # A senha do proxy vale para toda aba: a primeira, as novas, as anônimas, os contextos e os popups.
            cred = browser._proxy_auth_para(contexto_id) if hasattr(browser, "_proxy_auth_para") else None
            if cred:
                self._autenticar_proxy(cred)
        except BaseException:
            # A aba fechou no meio da preparação (um popup que abre e fecha na hora): solta os ouvintes que já
            # foram registrados, senão ficam para sempre.
            self._conn.off_session(self.session_id)
            raise

    def _preparar(self, browser):
        self._dialog = None
        self._dialog_event = threading.Event()
        self._conn.on("Page.javascriptDialogOpening", self._on_dialog, self.session_id)
        self._conn.on("Page.javascriptDialogClosed", lambda p: self._dialogo_fechou(self._dialog), self.session_id)
        self._conn.on("Page.frameNavigated", self._on_nav, self.session_id)
        # Navegações: cada uma tem um loaderId. Guardamos qual é o atual e quais já terminaram de
        # carregar, para esperar a navegação certa (e não um evento 'load' antigo).
        self._nav_cv = threading.Condition()
        self._loader = None
        self._loaders_vistos = collections.deque(maxlen=50)  # documentos que já entraram na aba, na ordem
        self._carregados = []
        self._nav_seq = 0              # sobe a cada navegação do frame principal, com ou sem recarregar
        self._nav_url_mesmo_doc = None
        self.browser_context_id = None
        self._contexto, self.opener = None, None
        self._conn.on("Page.lifecycleEvent", self._ev_ciclo, self.session_id)
        # hash, history.pushState() e replaceState(): navegação sem recarregar (comum em SPA)
        self._conn.on("Page.navigatedWithinDocument", self._ev_mesmo_doc, self.session_id)
        # Navegação pedida (um clique num link) e carregamento em andamento no frame principal, para back(),
        # forward() e refresh() logo depois de um clique esperarem a página nova antes de mexer no histórico.
        self._nav_pedida, self._carregando = None, False
        self._conn.on("Page.frameRequestedNavigation", self._ev_pedida, self.session_id)
        self._conn.on("Page.frameStartedLoading", lambda p: self._ev_carregando(p, True), self.session_id)
        self._conn.on("Page.frameStoppedLoading", lambda p: self._ev_carregando(p, False), self.session_id)
        self._init_extras()
        # Se o processo da página cair, o Chrome avisa por aqui; sem isso, cada comando esperaria o timeout inteiro.
        self._caiu = False
        self._conn.on("Inspector.targetCrashed", self._ao_cair, self.session_id)
        preparo = [lambda: self._send("Inspector.enable"), lambda: self._send("Page.enable"),
                   lambda: self._send("Page.setLifecycleEventsEnabled", {"enabled": True}),
                   lambda: self._send("Page.setInterceptFileChooserDialog", {"enabled": False})]
        preparo += [lambda js=js: self.add_init_script(js) for js in getattr(browser, "_init_scripts", [])]
        for passo in preparo:
            try:
                passo()
            except UnexpectedAlertOpenException:
                pass  # um popup que já abriu com um alerta: o comando foi enviado e vale quando o alerta fechar

    _MUDAM_UA = ("Network.setUserAgentOverride", "Emulation.setUserAgentOverride", "Emulation.setLocaleOverride")
    _RECUPERAM = ("Page.navigate", "Page.reload", "Page.enable", "Page.setLifecycleEventsEnabled", "Inspector.enable",
                  "Page.stopLoading", "Page.getNavigationHistory", "Page.navigateToHistoryEntry")
    _MSG_CAIU = "a aba caiu (o processo da página terminou); use get() ou refresh() para carregar de novo"

    def _ao_cair(self, p):
        self._caiu = True
        self._dialogo_fechou(self._dialog)
        self._conn.falhar_sessao(self.session_id, self._MSG_CAIU)

    def _send(self, method, params=None, timeout=None):
        if getattr(self, "_caiu", False) and method not in self._RECUPERAM:
            raise CDPError(self._MSG_CAIU)
        if self._dialog is not None and method.startswith(self._PRECISAM_DA_PAGINA):
            if (params or {}).get("type") in ("keyUp", "mouseReleased"):
                # a tecla ou o botão que abriu o diálogo: o Chrome solta quando ele fechar
                self._conn.send_async(method, params, self.session_id)
                return {}
            raise self._erro_dialogo(self._dialog)
        if method in self._MUDAM_UA:  # o cliente HTTP relê o User-Agent e o idioma no próximo pedido
            self._ua_versao = getattr(self, "_ua_versao", 0) + 1
            if (params or {}).get("acceptLanguage"):
                self._idioma = params["acceptLanguage"]
        if self._lote is not None:
            # Popup pausado: a página dele ainda pode não existir, e vários comandos só respondem depois que ele for
            # solto. Manda sem esperar; o Chrome os aplica na ordem, antes do primeiro pedido.
            self._lote.append((method, self._conn.send_async(method, params, self.session_id)))
            return {"identifier": None}
        try:
            return self._conn.send(method, params, self.session_id, timeout)
        except UnexpectedAlertOpenException:
            if method.startswith("Input."):  # a tecla ou o clique abriu o diálogo: a ação foi feita, como no click()
                return {}
            raise

    # Comandos que a página precisa atender (ou que a tiram do lugar): com um diálogo aberto não adianta mandar. O Chrome
    # só responderia depois que ele fechasse, e então o comando rodaria atrasado. No headless-shell, navegar com um
    # alerta aberto ainda deixa a aba sem responder para sempre.
    _PRECISAM_DA_PAGINA = ("Runtime.", "DOM.", "Input.", "Page.captureScreenshot", "Page.printToPDF", "Page.navigate",
                           "Page.reload")
    _FOLGA_DIALOGO = 0.3  # quanto um comando já enviado ainda pode levar para responder com um diálogo aberto

    def _erro_dialogo(self, d, durante=False):
        tipo, texto = d.get("type"), d.get("message")
        dica = ("a página pede confirmação para sair: accept_alert() sai e dismiss_alert() fica" if tipo == "beforeunload"
                else "use accept_alert() ou dismiss_alert() antes de continuar")
        return UnexpectedAlertOpenException(f"há um diálogo aberto na aba ({tipo}: {texto!r}); {dica}", texto, tipo, durante)

    def _vigiar_dialogo(self, d):
        """Enquanto o diálogo `d` estiver aberto, faz falhar os comandos que ficaram sem resposta por causa dele, em vez
        de cada um esperar o timeout inteiro. Os que o navegador responde sozinho (cookies, rede) seguem normais."""
        if self._dialog is not d or getattr(self, "fechada", False) or self._conn._closed:
            return
        for sid in [self.session_id] + [f.id for f in list(self.browser._iframes.values()) if f.tab is self]:
            self._conn.falhar_sessao(sid, None, lambda _: self._erro_dialogo(d, durante=True),
                                     antes=time.monotonic() - self._FOLGA_DIALOGO)
        self._conn.relogio.agendar(0.1, lambda: self._vigiar_dialogo(d))

    def _dialogo_fechou(self, d):
        """O diálogo `d` fechou. Se outro já abriu no lugar dele (alert seguido de alert), fica o novo."""
        with self._nav_cv:
            if self._dialog is d:
                self._dialog = None
                self._dialog_event.clear()

    def _on_nav(self, p):
        f = p.get("frame", {})
        if not f.get("parentId"):
            self._win_cache = None
            self._caiu = False  # carregou de novo: a página tem um processo novo
            with self._nav_cv:
                novo = f.get("loaderId")
                if novo and novo != self._loader:
                    self._loader = novo
                    self._loaders_vistos.append(novo)
                    self._nav_seq += 1
                    self._carregando, self._nav_pedida = False, None
                self._nav_cv.notify_all()

    def _ev_ciclo(self, p):
        if p.get("frameId") != self.target_id:  # só o frame principal (tem o mesmo id do alvo)
            return
        with self._nav_cv:
            if p["name"] == "init":
                if p.get("loaderId") != self._loader:
                    self._nav_seq += 1
                    self._loaders_vistos.append(p.get("loaderId"))
                    # O documento novo já entrou no histórico: back() não precisa esperar ele terminar de carregar
                    # (uma imagem ou iframe que nunca responde o deixaria carregando para sempre).
                    self._carregando, self._nav_pedida = False, None
                self._loader = p.get("loaderId")
            elif p["name"] == "load":
                self._carregados.append(p.get("loaderId"))
                del self._carregados[:-50]
            self._nav_cv.notify_all()

    def _ev_pedida(self, p):
        if p.get("frameId") == self.target_id and p.get("disposition", "currentTab") == "currentTab":
            with self._nav_cv:
                self._nav_pedida = time.monotonic()
                self._nav_cv.notify_all()

    def _ev_carregando(self, p, carregando):
        if p.get("frameId") == self.target_id:
            with self._nav_cv:
                self._carregando, self._nav_pedida = carregando, None
                self._nav_cv.notify_all()

    def _esperar_navegacao_pendente(self, fim):
        """Uma navegação que um clique acabou de pedir ainda não está no histórico: espera ela terminar de
        carregar. Uma navegação pedida que não começou a carregar em 1 s (cancelada, virou download) é ignorada."""
        self._conn.sincronizar()
        with self._nav_cv:
            while True:
                pedida = self._nav_pedida is not None and time.monotonic() - self._nav_pedida < 1.0
                if not (self._carregando or pedida) or self._dialog_event.is_set():
                    return
                resto = fim - time.monotonic()
                if resto <= 0:
                    raise TimeoutError("a página anterior não terminou de carregar no prazo")
                self._nav_cv.wait(min(resto, 0.05))

    def _ev_mesmo_doc(self, p):
        if p.get("frameId") != self.target_id:
            return
        with self._nav_cv:
            self._nav_seq += 1
            self._nav_url_mesmo_doc = p.get("url")
            self._nav_cv.notify_all()

    def _on_dialog(self, p):
        with self._nav_cv:
            self._dialog = p
            self._dialog_event.set()
            self._nav_cv.notify_all()
        self._conn.relogio.agendar(self._FOLGA_DIALOGO, lambda: self._vigiar_dialogo(p))

    # -- navegação ------------------------------------------------------------
    def _esperar_carregar(self, loader, fim, descricao):
        """Espera o evento 'load' da navegação `loader`. Sai antes se um alerta abrir ou se a
        navegação virar um download. Se a página mandar para outra antes do 'load' dela (location.href ou
        location.replace num script), espera a outra. Passou do prazo: TimeoutError."""
        t_ini = time.monotonic()
        with self._nav_cv:
            while loader not in self._carregados:
                if loader != self._loader and loader in self._loaders_vistos:
                    loader = self._loader  # foi trocada no meio: o 'load' dela não vem mais
                    continue
                if self._dialog_event.is_set():
                    return
                if self.browser._download_desde(self.target_id, t_ini - 1):
                    return
                resto = fim - time.monotonic()
                if resto <= 0:
                    raise TimeoutError(f"{descricao} não terminou de carregar no prazo")
                self._nav_cv.wait(min(resto, 0.1))

    def get(self, url, timeout=60):
        """Abre a URL e espera o 'load' desta navegação. Passou de `timeout`: TimeoutError.
        Uma URL que vira download não muda a página: volta assim que ele começa (veja wait_download())."""
        t_ini = time.monotonic()
        fim = t_ini + timeout
        self._dialog_event.clear() if self._dialog is None else None
        res = self._send("Page.navigate", {"url": url}, timeout=timeout)
        if res.get("errorText") == "net::ERR_ABORTED":  # download, resposta 204/205 ou navegação cancelada
            limite = min(fim, time.monotonic() + 0.3)  # o aviso do download pode chegar logo depois da resposta
            while not self.browser._download_desde(self.target_id, t_ini):
                if time.monotonic() >= limite:
                    raise CDPError(f"falha ao abrir {_url_sem_senha(url)}: net::ERR_ABORTED (o servidor não mandou uma página, como numa "
                                   "resposta 204, ou a navegação foi cancelada; a aba continua na página anterior)")
                time.sleep(0.01)
            return
        if res.get("errorText"):
            raise CDPError(f"falha ao abrir {_url_sem_senha(url)}: {res['errorText']}")
        if res.get("loaderId"):  # sem loaderId = navegação dentro da mesma página (#âncora)
            self._esperar_carregar(res["loaderId"], fim, _url_sem_senha(url))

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

            with nav.expect_navigation() as navegacao:
                nav.find_element(By.ID, "entrar").click()
            print(navegacao.url, navegacao.mesmo_documento)

        Vale para uma página nova (espera o 'load' dela) e para navegação sem recarregar, comum em SPA:
        mudança de #hash, history.pushState() e history.replaceState() (aí volta assim que a URL muda).
        Nenhuma navegação no prazo: TimeoutError."""
        info = Navegacao()
        with self._nav_cv:
            antes_seq, antes_loader = self._nav_seq, self._loader
        yield info
        fim = time.monotonic() + timeout
        with self._nav_cv:
            while self._nav_seq == antes_seq:
                resto = fim - time.monotonic()
                if resto <= 0:
                    raise TimeoutError("nenhuma navegação começou no prazo")
                self._nav_cv.wait(min(resto, 0.1))
            loader = self._loader
            info.mesmo_documento = loader == antes_loader
            if info.mesmo_documento:
                info.url = self._nav_url_mesmo_doc
        if not info.mesmo_documento:
            self._esperar_carregar(loader, fim, "a navegação")
            try:
                info.url = self.current_url
            except Exception:  # noqa: BLE001
                pass

    def _navegar_e_esperar(self, acao, descricao, timeout):
        """Dispara a navegação e espera por ela como o expect_navigation(): primeiro a navegação começar (o Chrome
        trocar de documento ou de URL), depois o 'load' do documento novo. Não depende de tempo, então uma página
        lenta é esperada até o fim. Sai antes se um alerta abrir."""
        fim = time.monotonic() + timeout
        self._dialog_event.clear() if self._dialog is None else None
        with self._nav_cv:
            antes_seq, antes_loader = self._nav_seq, self._loader
        acao()
        with self._nav_cv:
            while self._nav_seq == antes_seq:
                if self._dialog_event.is_set():
                    return
                resto = fim - time.monotonic()
                if resto <= 0:
                    raise TimeoutError(f"{descricao}: nenhuma navegação começou no prazo")
                self._nav_cv.wait(min(resto, 0.1))
            loader = self._loader
        if loader != antes_loader:
            self._esperar_carregar(loader, fim, descricao)

    def _send_na_troca(self, method, params=None, prazo=5):
        """Comando que pode chegar enquanto a página troca de documento (logo depois de um clique que navega). Nesse
        instante o Chrome responde "Not attached to an active page"; repete por um prazo curto até a página nova
        estar pronta para receber comandos."""
        fim = time.monotonic() + prazo
        while True:
            try:
                return self._send(method, params)
            except CDPError as e:
                if "Not attached to an active page" not in str(e) or time.monotonic() >= fim or self._caiu:
                    raise
                time.sleep(0.02)

    def _ir_no_historico(self, passo, descricao, timeout):
        # Um clique num link agenda a navegação numa tarefa da página: ela só é pedida ao navegador depois que o
        # clique já voltou. Um comando que roda na página entra na fila depois dessa tarefa; quando ele responde,
        # o pedido de navegação já foi feito e o evento dele já chegou.
        try:
            self._send("Runtime.evaluate", {"expression": "0"}, timeout=2)
        except Exception:  # noqa: BLE001  (a página pode estar trocando de documento)
            pass
        self._esperar_navegacao_pendente(time.monotonic() + timeout)
        h = self._send_na_troca("Page.getNavigationHistory")
        i = h["currentIndex"] + passo
        if not 0 <= i < len(h["entries"]):
            return  # nada para trás (ou para frente): como no Selenium, não faz nada
        entrada = h["entries"][i]["id"]
        self._navegar_e_esperar(lambda: self._send_na_troca("Page.navigateToHistoryEntry", {"entryId": entrada}),
                                descricao, timeout)

    def back(self, timeout=30):
        """Volta uma página no histórico e espera ela carregar (ou só a URL mudar, se for #hash ou pushState)."""
        self._ir_no_historico(-1, "voltar", timeout)

    def forward(self, timeout=30):
        """Avança uma página no histórico e espera ela carregar."""
        self._ir_no_historico(1, "avançar", timeout)

    def refresh(self, timeout=30):
        """Recarrega a página e espera o 'load' do documento novo, mesmo se o servidor demorar."""
        self._navegar_e_esperar(lambda: self._send_na_troca("Page.reload"), "recarregar", timeout)

    def _ler_pagina(self, script):
        """Lê algo da página; se ela troca de documento bem nessa hora, lê de novo da página nova (ler não muda nada)."""
        fim = time.monotonic() + 5
        while True:
            try:
                return self._rodar_js(script)
            except CDPError as e:
                if not re.search(r"navigated or closed|context", str(e)) or self._caiu or time.monotonic() >= fim:
                    raise
            time.sleep(0.02)

    @property
    def title(self):
        return self._ler_pagina("return document.title")

    @property
    def current_url(self):
        return self._ler_pagina("return location.href")

    @property
    def page_source(self):
        return self._ler_pagina("return document.documentElement.outerHTML")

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
        if self._send("Network.setCookie", c).get("success") is False:
            from .recursos import log
            log.warning("o Chrome recusou o cookie %r (SameSite=None sem Secure, por exemplo)", c.get("name"))

    def delete_all_cookies(self):
        self._send("Network.clearBrowserCookies")

    # -- alertas ------------------------------------------------------------------
    def wait_alert(self, timeout=5):
        fim = time.monotonic() + timeout
        while True:
            d = self._dialog
            if d is not None:
                return d["message"]
            if time.monotonic() > fim:
                raise TimeoutError("nenhum alerta apareceu")
            time.sleep(0.01)

    @property
    def alert_text(self):
        d = self._dialog
        return d["message"] if d else None

    def accept_alert(self, prompt_text=None):
        p = {"accept": True}
        if prompt_text is not None:
            p["promptText"] = prompt_text
        self._responder_dialogo(p)

    def dismiss_alert(self):
        self._responder_dialogo({"accept": False})

    def _responder_dialogo(self, p):
        d = self._dialog
        self._send("Page.handleJavaScriptDialog", p)
        if d is not None:
            self._dialogo_fechou(d)

    # -- rede -------------------------------------------------------------------------
    def block_urls(self, patterns):
        """Bloqueia downloads de URLs (ex.: ['*.png', '*.jpg', '*doubleclick*'])."""
        self._send("Network.enable")
        self._send("Network.setBlockedURLs", {"urls": list(patterns)})

    def set_user_agent(self, ua):
        p = {"userAgent": ua}
        if getattr(self, "_idioma", None):  # sem isto, o Chrome esqueceria o idioma de set_locale()
            p["acceptLanguage"] = self._idioma
        self._send("Network.setUserAgentOverride", p)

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


def _separar_proxy(proxy):
    """Devolve (valor de --proxy-server, (usuário, senha) ou None). Aceita 'host:porta' sem esquema, endereço sem porta
    (o Chrome usa a padrão do esquema) e IPv6 entre colchetes. As outras formas do Chrome ('http=a:80;https=b:80',
    'a:80,direct://') passam como vieram."""
    import urllib.parse
    if proxy.startswith("direct://") or ("@" not in proxy and any(c in proxy for c in "=;,")):
        return proxy, None
    tem_esquema = "://" in proxy
    try:
        u = urllib.parse.urlsplit(proxy if tem_esquema else "http://" + proxy)
        host, porta = u.hostname, u.port
    except ValueError:
        host = None
    if not host:  # sem repetir o texto recebido, que pode ter a senha
        raise ValueError("proxy inválido: use 'http://host:porta' ou 'http://usuario:senha@host:porta' "
                         "(na senha, troque caracteres como / # e @ por %2F, %23 e %40)")
    servidor = (f"{u.scheme}://" if tem_esquema else "") + (f"[{host}]" if ":" in host else host)
    if porta is not None:
        servidor += f":{porta}"
    cred = (urllib.parse.unquote(u.username), urllib.parse.unquote(u.password or "")) if u.username else None
    return servidor, cred


def _sem_despejo_de_memoria(pid):
    """No Linux, pede que o Chrome e os processos que ele criar não gravem a memória quando caem (core dump).
    Onde um programa recolhe essas quedas (o apport do Ubuntu, por exemplo), o processo só termina depois que a memória
    toda foi lida: o Chrome demorava a saber que a aba caiu, e os comandos nela esperavam o prazo. Além disso, a memória
    de uma aba pode ter senhas."""
    if not sys.platform.startswith("linux"):
        return
    try:
        import resource
        # 1, e não 0: com core_pattern em pipe o kernel ignora o limite, menos quando ele é exatamente 1.
        resource.prlimit(pid, resource.RLIMIT_CORE, (1, 1))
    except (ImportError, AttributeError, OSError, ValueError):
        pass
    try:
        with open(f"/proc/{pid}/coredump_filter", "w") as f:  # se ainda assim gravar, que seja quase nada
            f.write("0")
    except OSError:
        pass


def _perfil_em_uso(pasta):
    """Outro Chrome está aberto neste perfil? Olha se a porta de controle que ele anotou ainda responde."""
    try:
        with open(os.path.join(pasta, "DevToolsActivePort"), encoding="utf-8") as f:
            porta = int(f.readline())
        socket.create_connection(("127.0.0.1", porta), 0.5).close()
        return True
    except (OSError, ValueError, OverflowError):
        return False


def _membros_vivos(pg):
    """PIDs do grupo de processos `pg` que ainda não saíram (lendo /proc; zumbis não contam)."""
    vivos = []
    for nome in os.listdir("/proc"):
        if not nome.isdigit():
            continue
        try:
            with open(f"/proc/{nome}/stat", "rb") as f:
                campos = f.read().rsplit(b")", 1)[1].split()
            if int(campos[2]) == pg and campos[0] != b"Z":
                vivos.append(int(nome))
        except (OSError, IndexError, ValueError):
            pass
    return vivos


_SINAIS_INSTALADOS = {}


def _ao_sinal(sig, frame):
    """SIGTERM (docker stop, systemd, kill) e SIGHUP (terminal fechado) viram SystemExit, como o Ctrl+C vira
    KeyboardInterrupt: os blocos with e finally rodam, quit() fecha o Chrome, e o que sobrar fecha na saída."""
    raise SystemExit(128 + sig)


def _tratar_sinais():
    """Instala o tratamento só onde o sinal ainda tem o comportamento padrão (o programa não escolheu outro),
    só na thread principal e só no Linux e no Mac. VIGIA_SINAIS=0 desliga."""
    if os.name != "posix" or os.environ.get("VIGIA_SINAIS", "1") == "0":
        return
    if threading.current_thread() is not threading.main_thread():
        return
    for nome in ("SIGTERM", "SIGHUP"):
        sig = getattr(signal, nome, None)
        if sig is None or sig in _SINAIS_INSTALADOS:
            continue
        try:
            if signal.getsignal(sig) is signal.SIG_DFL:
                signal.signal(sig, _ao_sinal)
                _SINAIS_INSTALADOS[sig] = True
        except (ValueError, OSError):
            pass


def _encerrar_chrome(processo, pasta_temp, log_nome, extra):
    """Fecha um Chrome que ficou para trás: o script terminou sem quit(), o objeto foi coletado ou o construtor
    falhou no meio. Roda uma vez só (weakref.finalize), também na saída do Python. Num filho de os.fork() não faz
    nada: o Chrome e a conexão são do processo pai, que continua usando."""
    if extra.get("pid_dono") not in (None, os.getpid()):
        return
    conn = extra.get("conn")
    try:
        if extra.get("perfil_do_usuario") and conn is not None and processo.poll() is None:
            # Perfil guardado: morto de uma vez, o Chrome perderia os cookies e o localStorage ainda não gravados.
            try:
                conn.send_async("Browser.close")
                processo.wait(3)
            except Exception:  # noqa: BLE001
                pass
        if processo.poll() is None:
            if os.name == "posix":
                try:
                    os.killpg(processo.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
            else:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(processo.pid)], capture_output=True)
            try:
                processo.wait(5)
            except Exception:  # noqa: BLE001
                pass
        if os.name == "posix" and os.path.isdir("/proc/self"):
            for pid in _membros_vivos(processo.pid):  # filhos que sobraram no grupo
                try:
                    os.kill(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
    except Exception:  # noqa: BLE001
        pass
    if conn is not None:  # depois do Chrome: com ele congelado, fechar a conexão antes ficaria preso
        try:
            conn.close()
        except Exception:  # noqa: BLE001
            pass
    if log_nome:
        try:
            os.remove(log_nome)
        except OSError:
            pass
    if pasta_temp:
        for _ in range(20):
            shutil.rmtree(pasta_temp, ignore_errors=True)
            if not os.path.exists(pasta_temp):
                break
            time.sleep(0.1)


class Navegador(NavegadorExtras):
    """Abre um Chrome (de preferência o chrome-headless-shell) e controla pelo CDP.

    Exemplo:
        with Navegador() as nav:
            nav.get("https://example.com")
            print(nav.find_element(By.CSS_SELECTOR, "h1").text)
    """

    def __init__(self, binario=None, preset="seguro", js_heap_mb=None, bloquear_imagens=False, js_compacto=True,
                 extra_flags=(), pasta_download=None, tamanho_janela=(1366, 768), timeout=30,
                 perfil=None, proxy=None, espera_implicita=0, headless=True, limite_renderizadores=None,
                 prazo_route=30, fila_eventos=1024, fila_entrada=10000):
        """perfil: pasta para guardar logins entre execuções (None = perfil temporário).
        js_heap_mb: teto da memória do JS de cada página, em MB; quem passa dele derruba a aba (None = o do Chrome no
        preset "seguro", 256 no "leve").
        proxy: 'http://host:porta', 'socks5://host:porta' ou 'http://usuario:senha@host:porta'.
        prazo_route: segundos que um handler de route() tem para responder; passou, a requisição segue sem mudança
        (None = sem prazo). fila_eventos: quantos eventos de route/autenticação/expose_function podem esperar por um
        handler livre; acima disso a requisição segue sem passar pelo handler (e a Promise do expose_function é
        rejeitada), sem nenhuma thread esperar e com a memória previsível. fila_entrada: quantos eventos descartáveis
        (rede, console, quadros de screencast) podem esperar a thread de despacho; acima disso o mais antigo sai e é
        contado. Eventos de navegação, alertas, abas e downloads nunca são descartados."""
        self.prazo_route, self._fila_eventos = prazo_route, fila_eventos
        self._espera = espera_implicita
        self._iniciar_05()
        self._proxy_url = proxy
        self._dono = True
        self.binario = _achar_binario(binario)
        shell = "headless-shell" in os.path.basename(self.binario)
        if not headless and shell:
            raise ValueError("o chrome-headless-shell não abre janela; use o Chrome completo com headless=False")
        self.flags = _flags.montar(preset, js_heap_mb, extra_flags, headless_new=headless and not shell,
                                   bloquear_imagens=bloquear_imagens, js_compacto=js_compacto,
                                   limite_renderizadores=limite_renderizadores)
        self.flags.append(f"--window-size={tamanho_janela[0]},{tamanho_janela[1]}")
        self._proxy_auth = None
        if proxy:
            servidor, self._proxy_auth = _separar_proxy(proxy)
            self.flags.append(f"--proxy-server={servidor}")
        self._perfil_temp = perfil is None
        self._udd = tempfile.mkdtemp(prefix="vigia-") if perfil is None else os.path.abspath(os.path.expanduser(perfil))
        os.makedirs(self._udd, mode=0o700, exist_ok=True)  # perfil novo só para o dono: tem cookies de login
        if not self._perfil_temp and _perfil_em_uso(self._udd):
            # O Chrome completo se recusa a abrir; o chrome-headless-shell abre assim mesmo, sem trava nenhuma.
            warnings.warn(f"o perfil {self._udd} já está aberto em outro Chrome: dois ao mesmo tempo podem perder ou "
                          "estragar os dados dele. Use um perfil por navegador.", RuntimeWarning, stacklevel=2)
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
        try:
            self.process = subprocess.Popen(cmd, **kw)
        except OSError as e:
            self._log_chrome.close()
            os.remove(self._log_chrome.name)
            if self._perfil_temp:
                shutil.rmtree(self._udd, ignore_errors=True)
            raise type(e)(e.errno, f"não deu para abrir o Chrome em {self.binario!r} ({e.strerror}). Confira binario=... "
                          "ou VIGIA_CHROME, ou rode `python -m vigia.instalar`") from e
        _sem_despejo_de_memoria(self.process.pid)
        self._log_chrome.close()  # o Chrome tem a cópia dele; aberto aqui, o Windows não deixaria apagar o arquivo
        self._fim_extra = {"pid_dono": os.getpid(), "perfil_do_usuario": not self._perfil_temp}
        _tratar_sinais()
        self._finalizador = weakref.finalize(self, _encerrar_chrome, self.process,
                                             self._udd if self._perfil_temp else None, self._log_chrome.name,
                                             self._fim_extra)
        try:
            ws = self._esperar_porta(timeout)
            self._conn = Connection(ws, timeout=timeout, max_fila=fila_eventos, max_entrada=fila_entrada)
            self._fim_extra["conn"] = self._conn
            self._preparar_conexao()
            self._init_downloads()
            self.tabs = []
            pages = [t for t in self._conn.send("Target.getTargets")["targetInfos"] if t["type"] == "page"]
            if not pages:
                pages = [{"targetId": self._conn.send("Target.createTarget", {"url": "about:blank"})["targetId"]}]
            self.current_tab = Tab(self, pages[0]["targetId"])
            self.tabs.append(self.current_tab)
            if pasta_download:
                self.set_download_dir(pasta_download)
        except BaseException:
            # O construtor falhou no meio (porta que não abriu, aba que caiu...): não deixa o Chrome aberto.
            self._fechando = True
            self._finalizador()
            raise

    def _preparar_conexao(self):
        """Resposta padrão quando a fila de eventos lota: a requisição segue sem mudança e a autenticação
        fica com o comportamento padrão do Chrome, para nada ficar pendurado."""
        c = self._conn
        c.ao_lotar["Fetch.requestPaused"] = lambda p, sid: c.send_async(
            "Fetch.continueRequest", {"requestId": p["requestId"]}, sid)
        c.ao_lotar["Fetch.authRequired"] = lambda p, sid: c.send_async(
            "Fetch.continueWithAuth", {"requestId": p["requestId"], "authChallengeResponse": {"response": "Default"}}, sid)
        c.ao_lotar["Runtime.bindingCalled"] = _rejeitar_binding(c)
        # Aba fechada fora do Vigia (window.close(), o próprio Chrome, o contexto apagado): sai das listas.
        c.on("Target.detachedFromTarget", self._ao_desligar)

    def _ao_desligar(self, p):
        if getattr(self, "_fechando", False):
            return
        if self._esquecer_iframe(p.get("sessionId")):
            return
        # A aba sumiu: comandos que esperavam resposta dela falham agora (o Chrome não responde mais por essa sessão,
        # e um popup que fecha enquanto é preparado ficaria 30 s com os ouvintes presos esperando o prazo).
        if p.get("sessionId"):
            self._conn.falhar_sessao(p["sessionId"], "a aba foi fechada")
        tab = next((t for t in list(self.tabs) if t.session_id == p.get("sessionId")), None)
        if tab is None:  # ainda não entrou na lista (popup sendo adotado): quem adota confere isto depois
            self._desligados.append(p.get("sessionId"))
            return
        if not getattr(tab, "_fechando", False):
            self._esquecer_aba(tab)
            if not self.tabs:  # como no close_tab: o navegador continua com uma aba usável
                threading.Thread(target=self._aba_reserva, daemon=True, name="vigia-aba").start()

    def _sessao_iframe(self, frame_id):
        """Conexão com um iframe que roda em outro processo (outro site, com o isolamento de sites do Chrome). Só é
        aberta quando alguém entra no iframe, e some sozinha quando ele sai da página ou volta para o mesmo processo."""
        with self._trava_iframes:
            s = self._iframes.get(frame_id)
            if s is not None and not s.caiu:
                return s
            if s is not None:  # caiu: o Chrome só responde de novo depois que o iframe recarregar
                del self._iframes[frame_id]
                self._conn.off_session(s.id)
                self._conn.send_async("Target.detachFromTarget", {"sessionId": s.id})
            alvo = {"targetId": frame_id, "flatten": True}
            try:
                sid = self._conn.send("Target.attachToTarget", alvo)["sessionId"]
            except CDPError:  # o Chrome só registra o alvo de um iframe quando alguém pede a lista
                self._conn.send("Target.getTargets")
                sid = self._conn.send("Target.attachToTarget", alvo)["sessionId"]
            s = self._iframes[frame_id] = _SessaoIframe(self._conn, sid)
        self._conn.send("Inspector.enable", None, sid)  # avisa se o processo do iframe cair (ou se já tinha caído)
        self._conn.sincronizar()
        return s

    def _esquecer_iframe(self, session_id):
        """O Chrome encerrou a conexão de um iframe. Devolve False se a sessão não era de um iframe."""
        for fid, s in list(self._iframes.items()):
            if s.id == session_id:
                self._iframes.pop(fid, None)
                self._conn.off_session(session_id)
                self._conn.falhar_sessao(session_id, _SessaoIframe.MSG_TROCOU)
                return True
        return False

    def _aba_reserva(self):
        try:
            if not self.tabs and not getattr(self, "_fechando", False):
                self.new_tab()
        except Exception:
            pass

    def _esquecer_aba(self, tab):
        """Tira a aba de todas as listas e solta os ouvintes dela."""
        tab.fechada = True
        self._conn.off_session(tab.session_id)
        ctx = getattr(tab, "_contexto", None)
        if ctx is not None and tab in ctx.pages:
            ctx.pages.remove(tab)
        obs = getattr(self, "_observador", None)
        if obs is not None:
            obs.esquecer(tab.target_id)
        if tab in self.tabs:
            self.tabs.remove(tab)
        if self.current_tab is tab and self.tabs:
            self.current_tab = self.tabs[-1]

    def fila_eventos(self):
        """Estado das filas de eventos: handlers rodando e esperando (e os picos), a fila de entrada (críticos,
        descartáveis, juntados, descartados) e os prazos. Veja Connection.fila()."""
        return self._conn.fila()

    @classmethod
    def conectar(cls, endereco, timeout=30, prazo_route=30, fila_eventos=1024, fila_entrada=10000):
        """Conecta num Chrome já aberto com --remote-debugging-port (ex.: 'http://127.0.0.1:9222' ou a URL ws://).
        O 'http://' pode faltar. quit() só desconecta; o Chrome continua aberto."""
        import urllib.request
        nav = cls.__new__(cls)
        nav._espera, nav._dono, nav.process, nav._udd, nav._perfil_temp = 0, False, None, None, False
        nav._iniciar_05()
        nav._proxy_url = None
        nav._fim_extra = {"pid_dono": os.getpid()}  # num filho de os.fork(), quit() não mexe na conexão do pai
        nav.binario, nav.flags = None, []
        ws = endereco
        if not endereco.startswith(("ws://", "wss://")):
            if "://" not in endereco:
                endereco = "http://" + endereco
            op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            ws = json.loads(op.open(endereco.rstrip("/") + "/json/version", timeout=timeout).read())["webSocketDebuggerUrl"]
        nav.prazo_route = prazo_route
        nav._conn = Connection(ws, timeout=timeout, max_fila=fila_eventos, max_entrada=fila_entrada)
        try:
            nav._preparar_conexao()
            nav._init_downloads()
            nav.tabs = []
            pages = [t for t in nav._conn.send("Target.getTargets")["targetInfos"] if t["type"] == "page"]
            if not pages:
                pages = [{"targetId": nav._conn.send("Target.createTarget", {"url": "about:blank"})["targetId"]}]
            nav.current_tab = Tab(nav, pages[0]["targetId"])
            nav.tabs.append(nav.current_tab)
        except BaseException:
            nav._conn.close()  # falhou no meio: não deixa a conexão e as threads dela para trás
            raise
        return nav

    def _iniciar_05(self):
        self.contexts, self._observador = [], None
        self._iframes, self._trava_iframes = {}, threading.Lock()  # frameId -> _SessaoIframe (iframes de outro processo)
        self._desligados = collections.deque(maxlen=256)  # sessões que fecharam antes de entrar em self.tabs
        self._timeout_padrao, self._atributo_test_id = 30, "data-testid"

    def set_default_timeout(self, segundos):
        """Quanto os localizadores (click, fill, wait_for...) esperam por padrão. Começa em 30 s."""
        self._timeout_padrao = segundos

    def set_test_id_attribute(self, nome):
        """Atributo usado por get_by_test_id (padrão 'data-testid')."""
        self._atributo_test_id = nome

    # -- contextos e abas novas ------------------------------------------------------
    def new_context(self, **opcoes):
        """Contexto isolado (cookies, armazenamento e cache próprios), com várias abas. Veja vigia.contexto.Contexto.
        Opções: proxy, user_agent, locale, timezone, viewport=(largura, altura), extra_headers,
        geolocation=(lat, lon), permissions=[...], offline, storage_state (arquivo ou dict), http_credentials,
        color_scheme."""
        from .contexto import Contexto
        return Contexto(self, **opcoes)

    def on_page(self, fn):
        """fn(aba) a cada aba que abrir sozinha (popup, target=_blank), em qualquer contexto."""
        from .contexto import _observador
        _observador(self).ao_abrir.setdefault("*", []).append(fn)

    def expect_page(self, timeout=30):
        """with nav.expect_page() as info: nav.get_by_text('Abrir').click()  ->  info.value é a aba nova."""
        from .contexto import _observador
        return _observador(self).esperar("*", timeout)

    def implicitly_wait(self, segundos):
        """Igual ao Selenium: find_element e click esperam até `segundos` pelo elemento."""
        self._espera = segundos

    def _log_do_chrome(self):
        try:
            with open(self._log_chrome.name, encoding="utf-8", errors="replace") as f:
                return f.read()[-2000:].strip()
        except OSError:
            return ""

    def _esperar_porta(self, timeout):
        arq = os.path.join(self._udd, "DevToolsActivePort")
        fim = time.monotonic() + timeout
        while time.monotonic() < fim:
            if self.process.poll() is not None:
                saida = self._log_do_chrome()
                if self.process.returncode == 21 or "SingletonLock" in saida:  # 21: RESULT_CODE_PROFILE_IN_USE
                    raise RuntimeError(
                        f"o perfil {self._udd} já está em uso por outro Chrome. Feche o outro ou use um perfil por "
                        "navegador. Se ele veio de outra máquina ou de um contêiner que foi morto e nenhum Chrome o usa, "
                        f"apague o arquivo SingletonLock dessa pasta.\nMensagem do Chrome: {saida[-600:]}")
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
        raise TimeoutError("o Chrome não abriu a porta de controle a tempo"
                           f" ({timeout} s). Numa máquina muito ocupada, aumente Navegador(timeout=...).\n"
                           f"Mensagem do Chrome: {self._log_do_chrome()[-600:] or '(nenhuma)'}")

    # Repassa para a aba atual tudo o que não é do navegador (get, find_element, title...)
    def __getattr__(self, name):
        if name.startswith("_") or "current_tab" not in self.__dict__:
            raise AttributeError(name)
        return getattr(self.current_tab, name)

    def __dir__(self):  # autocompletar no terminal e no Jupyter: inclui os métodos da aba
        return sorted({*super().__dir__(), *dir(self.__dict__.get("current_tab"))})

    # -- abas ----------------------------------------------------------------------
    def authenticate_proxy(self, usuario, senha):
        """Usuário e senha do proxy do navegador, para quando a URL do proxy não traz a senha (por exemplo, proxy
        passado em extra_flags). Vale para todas as abas, menos as de um contexto com proxy próprio, e só responde ao
        proxy, nunca a um site. Para a senha de um site, use authenticate()."""
        self._proxy_auth = (usuario, senha)
        for t in list(self.tabs):
            ctx = getattr(t, "_contexto", None)
            if not (ctx is not None and getattr(ctx, "_proxy_url", None)):
                t._autenticar_proxy(self._proxy_auth)

    def _proxy_auth_para(self, contexto_id):
        """A senha do proxy que vale para uma aba: a do contexto, se ele tem proxy próprio; senão, a do navegador."""
        ctx = next((c for c in getattr(self, "contexts", ()) if c.id == contexto_id), None) if contexto_id else None
        if ctx is not None and getattr(ctx, "_proxy_url", None):
            return ctx._auth_proxy
        return getattr(self, "_proxy_auth", None)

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
        self._conn.send("Target.activateTarget", {"targetId": tab.target_id})
        self.current_tab = tab  # só depois: se a aba já fechou, a atual continua valendo

    def close_tab(self, tab=None):
        """Fecha a aba, remove os ouvintes dela e, se era anônima, apaga o contexto (cookies etc.).
        Se era a última aba, abre uma em branco para o navegador continuar usável."""
        tab = tab or self.current_tab
        tab._fechando = True  # o aviso de "aba fechada" que o Chrome manda agora fica com a gente, não com _ao_desligar
        try:
            self._conn.send("Target.closeTarget", {"targetId": tab.target_id})
        except CDPError:
            pass  # já estava fechada
        ctx = getattr(tab, "_contexto", None)
        self._esquecer_aba(tab)
        if tab.browser_context_id and ctx is None and not getattr(tab, "_contexto_emprestado", False):
            try:
                self._conn.send("Target.disposeBrowserContext", {"browserContextId": tab.browser_context_id})
            except CDPError:
                pass
        if not self.tabs:
            self.new_tab()

    # -- downloads -----------------------------------------------------------------
    def set_download_dir(self, path):
        os.makedirs(path, exist_ok=True)
        self._pasta_download = os.path.abspath(path)
        # Vale também para os contextos e as abas anônimas que já existem (os novos recebem a pasta ao nascer).
        ids = [c.id for c in self.contexts] + [t.browser_context_id for t in list(self.tabs)]
        for ctx in dict.fromkeys([None] + ids):
            p = {"behavior": "allowAndName", "downloadPath": self._pasta_download, "eventsEnabled": True}
            try:
                self._conn.send("Browser.setDownloadBehavior", dict(p, browserContextId=ctx) if ctx else p)
            except CDPError:
                if ctx is None:
                    raise  # o contexto anônimo pode ter fechado agora; o normal, não

    def cdp_browser(self, method, params=None):
        """Comando CDP no nível do navegador (não de uma aba)."""
        return self._conn.send(method, params)

    # -- fechar ----------------------------------------------------------------------
    def _esperar_grupo(self, segundos=3):
        """O processo principal saiu, mas os filhos (zigoto, GPU, renderizadores) ainda podem estar fechando.
        No Linux, espera o grupo inteiro sair (um zumbi já saiu: só falta o sistema recolher), para quit() só voltar
        com o Chrome todo fechado; quem passar do prazo é morto."""
        if not os.path.isdir("/proc/self"):
            return
        pg = self.process.pid
        fim = time.monotonic() + segundos
        while True:
            vivos = _membros_vivos(pg)
            if not vivos:
                return
            if time.monotonic() >= fim:
                for pid in vivos:
                    try:
                        os.kill(pid, signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        pass
                return
            time.sleep(0.02)

    def quit(self):
        dono = getattr(self, "_fim_extra", {}).get("pid_dono")
        if dono is not None and dono != os.getpid():
            # Filho de os.fork() saindo por um with ou finally: o Chrome e a conexão são do processo pai, que
            # continua usando. Mandar Browser.close daqui fecharia o navegador do pai.
            return
        self._fechando = True
        if not self._dono:  # conectado com conectar(): só desconecta
            self._conn.close()
            return
        try:
            self._conn.send("Browser.close", timeout=3)
        except Exception:
            pass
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
        self._conn.close()  # só depois do Chrome: com ele congelado, fechar a conexão antes prendia quit() por minutos
        if os.name == "posix":
            self._esperar_grupo()
        try:
            os.remove(self._log_chrome.name)
        except (AttributeError, OSError):
            pass
        if self._perfil_temp:
            for _ in range(20):  # no Windows os arquivos podem ficar presos alguns instantes
                shutil.rmtree(self._udd, ignore_errors=True)
                if not os.path.exists(self._udd):
                    break
                time.sleep(0.1)
        fin = getattr(self, "_finalizador", None)
        if fin is not None:
            fin.detach()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.quit()
