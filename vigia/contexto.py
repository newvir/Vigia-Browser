"""Contextos (como o BrowserContext do Playwright): grupos de abas com cookies e armazenamento próprios.

    conta1 = nav.new_context()
    conta2 = nav.new_context(proxy="http://outro-proxy:3128")
    a = conta1.new_page("https://site.com")      # a e b dividem o login
    b = conta1.new_page()
    c = conta2.new_page("https://site.com")      # c não vê nada de conta1
    conta1.close()                                # fecha as abas e apaga cookies e cache do contexto

Tudo o que se configura no contexto (cabeçalhos, scripts, rotas, permissões, localização, offline, user agent)
vale para as abas que já existem e para as que abrirem depois, inclusive popups (window.open, target=_blank).
"""
import contextlib
import json
import os
import threading
import time
import urllib.parse

from .cdp import CDPError


class _Popup:
    """O que expect_page() devolve; a aba nova fica em .value quando o bloco termina."""

    def __init__(self):
        self.value = None


class _Observador:
    """Vê abas novas (popups) e as entrega ao contexto certo. Liga a descoberta de alvos uma vez só."""

    def __init__(self, nav):
        self.nav = nav
        self.cv = threading.Condition()
        self.vistos = set()
        self.seq = 0
        self.ultimas = []           # (seq, contexto_id ou None, Tab)
        self.ao_abrir = {}          # contexto_id ou None -> [fn]
        nav._conn.on("Target.targetCreated", self._criado)
        nav._conn.on("Target.targetDestroyed", lambda p: self.esquecer(p.get("targetId")))
        nav._conn.send("Target.setDiscoverTargets", {"discover": True,
                                                     "filter": [{"type": "page", "exclude": False}]})

    def _criado(self, p):
        info = p.get("targetInfo", {})
        if info.get("type") != "page" or not info.get("openerId"):
            return  # abas que nós mesmos abrimos não têm opener: quem abriu já cuida delas
        tid = info["targetId"]
        with self.cv:
            if tid in self.vistos:
                return
            self.vistos.add(tid)
        # Criar a Tab manda comandos e espera resposta: não pode ser na thread que entrega os eventos.
        threading.Thread(target=self._adotar, args=(info,), daemon=True, name="vigia-popup").start()

    def esquecer(self, target_id):
        with self.cv:
            self.vistos.discard(target_id)

    def _adotar(self, info):
        nav = self.nav
        abridor = next((t for t in list(nav.tabs) if t.target_id == info["openerId"]), None)
        ctx_id = info.get("browserContextId")
        ctx = next((c for c in nav.contexts if c.id == ctx_id), None)
        try:
            from .navegador import Tab
            tab = Tab(nav, info["targetId"], contexto_id=info.get("browserContextId"))
        except CDPError:
            self.esquecer(info["targetId"])
            return  # o popup fechou antes de conectarmos
        tab.opener = abridor
        if ctx is not None:
            tab.browser_context_id, tab._contexto = ctx.id, ctx
            ctx._configurar(tab)
            ctx.pages.append(tab)
        elif abridor is not None and abridor.browser_context_id:
            tab.browser_context_id = abridor.browser_context_id
            tab._contexto = getattr(abridor, "_contexto", None)
            tab._contexto_emprestado = True  # é do contexto anônimo da aba que abriu; não apaga ao fechar
        nav.tabs.append(tab)
        if tab.session_id in nav._desligados:  # fechou enquanto era preparado: sai de tudo e ninguém é avisado
            nav._esquecer_aba(tab)
            return
        chave = ctx.id if ctx is not None else None
        with self.cv:
            self.seq += 1
            self.ultimas.append((self.seq, chave, tab))
            del self.ultimas[:-50]
            self.cv.notify_all()
        for fn in list(self.ao_abrir.get(chave, [])) + list(self.ao_abrir.get("*", [])):
            try:
                fn(tab)
            except Exception:
                import logging
                logging.getLogger("vigia").exception("erro no ouvinte de abas novas")

    @contextlib.contextmanager
    def esperar(self, chave, timeout):
        info = _Popup()
        with self.cv:
            inicio = self.seq
        yield info
        fim = time.monotonic() + timeout
        with self.cv:
            while True:
                for seq, c, tab in self.ultimas:
                    if seq > inicio and (chave == "*" or c == chave):
                        info.value = tab
                        return
                resto = fim - time.monotonic()
                if resto <= 0:
                    raise TimeoutError(f"nenhuma aba nova abriu em {timeout} s")
                self.cv.wait(resto)


def _observador(nav):
    if getattr(nav, "_observador", None) is None:
        nav._observador = _Observador(nav)
    return nav._observador


class Contexto:
    """Um perfil anônimo dentro do mesmo Chrome. Crie com nav.new_context()."""

    def __init__(self, nav, proxy=None, user_agent=None, locale=None, timezone=None, viewport=None,
                 extra_headers=None, geolocation=None, permissions=None, offline=False, storage_state=None,
                 http_credentials=None, color_scheme=None):
        self.nav = nav
        self.pages = []
        self._scripts, self._rotas, self._funcoes = [], [], []
        self._headers = dict(extra_headers or {})
        self._ua, self._locale, self._fuso = user_agent, locale, timezone
        self._viewport, self._geo, self._offline = viewport, geolocation, offline
        self._esquema = color_scheme
        self._auth, self._auth_origem = None, None
        if isinstance(http_credentials, dict):  # como o Playwright: {"username", "password", "origin"}
            self._auth = (http_credentials["username"], http_credentials["password"])
            self._auth_origem = http_credentials.get("origin")
        elif http_credentials:
            self._auth = tuple(http_credentials)
        self._proxy_url, self._auth_proxy = None, None
        params = {"disposeOnDetach": True}
        if proxy:
            u = urllib.parse.urlsplit(proxy)
            if u.username:  # só para o proxy deste contexto, nunca para os sites
                self._auth_proxy = (urllib.parse.unquote(u.username), urllib.parse.unquote(u.password or ""))
            params["proxyServer"] = f"{u.scheme}://{u.hostname}:{u.port}" if u.scheme else proxy
            self._proxy_url = proxy
        self.id = nav._conn.send("Target.createBrowserContext", params)["browserContextId"]
        self.fechado = False
        nav.contexts.append(self)
        _observador(nav)  # popups deste contexto entram em self.pages
        pasta = getattr(nav, "_pasta_download", None)
        if pasta:
            nav._conn.send("Browser.setDownloadBehavior", {"behavior": "allowAndName", "downloadPath": pasta,
                                                           "browserContextId": self.id, "eventsEnabled": True})
        if permissions:
            self.grant_permissions(permissions)
        if storage_state:
            self._carregar_estado(storage_state)

    # ---- abas ---------------------------------------------------------------------------------------------
    def new_page(self, url="about:blank"):
        from .navegador import Tab
        if self.fechado:
            raise RuntimeError("este contexto já foi fechado")
        tid = self.nav._conn.send("Target.createTarget", {"url": "about:blank", "browserContextId": self.id})["targetId"]
        tab = Tab(self.nav, tid, contexto_id=self.id)
        tab.browser_context_id, tab._contexto = self.id, self
        self._configurar(tab)
        self.pages.append(tab)
        self.nav.tabs.append(tab)
        if url and url != "about:blank":
            tab.get(url)
        return tab

    def _configurar(self, tab):
        """Aplica na aba tudo o que foi configurado no contexto."""
        if self._ua or self._locale:
            ua = self._ua or tab.execute_script("return navigator.userAgent")
            p = {"userAgent": ua}
            if self._locale:
                p["acceptLanguage"] = self._locale
            tab._send("Emulation.setUserAgentOverride", p)
        if self._locale:
            tab._send("Emulation.setLocaleOverride", {"locale": self._locale})
        if self._fuso:
            tab.set_timezone(self._fuso)
        if self._viewport:
            tab.set_viewport(*self._viewport)
        if self._geo:
            tab.set_geolocation(*self._geo)
        if self._offline:
            tab.set_offline(True)
        if self._esquema:
            tab.emulate_media(color_scheme=self._esquema)
        if self._headers:
            tab.set_extra_headers(self._headers)
        for js in self._scripts:
            tab.add_init_script(js)
        for nome, fn in self._funcoes:
            tab.expose_function(nome, fn)
        for padrao, h in self._rotas:
            tab.route(padrao, h)
        if self._auth:
            tab.authenticate(*self._auth, origem=self._auth_origem)

    def _todas(self):
        return [t for t in self.pages if t in self.nav.tabs]

    def on_page(self, fn):
        """fn(aba) a cada aba nova que abrir sozinha neste contexto (popup, target=_blank)."""
        _observador(self.nav).ao_abrir.setdefault(self.id, []).append(fn)

    def expect_page(self, timeout=30):
        """with ctx.expect_page() as info: botao.click()  -> info.value é a aba que abriu."""
        return _observador(self.nav).esperar(self.id, timeout)

    def close(self):
        """Fecha as abas e apaga o contexto (cookies, cache, armazenamento)."""
        if self.fechado:
            return
        self.fechado = True
        for t in list(self.pages):
            if t in self.nav.tabs:
                self.nav.close_tab(t)
        try:
            self.nav._conn.send("Target.disposeBrowserContext", {"browserContextId": self.id})
        except CDPError:
            pass
        if self in self.nav.contexts:
            self.nav.contexts.remove(self)
        obs = self.nav._observador
        if obs:
            obs.ao_abrir.pop(self.id, None)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- cookies e estado ---------------------------------------------------------------------------------
    def cookies(self, urls=None):
        cs = self.nav._conn.send("Storage.getCookies", {"browserContextId": self.id})["cookies"]
        if urls:
            from .cliente_http import cookie_vale
            urls = [urls] if isinstance(urls, str) else urls
            cs = [c for c in cs if any(cookie_vale(c, u) for u in urls)]
        return cs

    def add_cookies(self, cookies):
        """Cada cookie: {'name', 'value', 'url'} ou {'name', 'value', 'domain', 'path'}."""
        self.nav._conn.send("Storage.setCookies", {"cookies": list(cookies), "browserContextId": self.id})

    def clear_cookies(self):
        self.nav._conn.send("Storage.clearCookies", {"browserContextId": self.id})

    def storage_state(self, caminho=None):
        """Cookies e localStorage das origens abertas (como o storage_state do Playwright).
        Com caminho, grava o arquivo só para você ler (tem cookies de login)."""
        estado = {"cookies": self.cookies(), "origins": []}
        vistas = set()
        for t in self._todas():
            try:
                origem = t.execute_script("return location.origin")
                if origem and origem != "null" and origem not in vistas:
                    vistas.add(origem)
                    estado["origins"].append({"origin": origem,
                                              "localStorage": t.execute_script("return Object.assign({}, localStorage)")})
            except Exception:
                pass
        if caminho:
            from .recursos import _gravar_privado
            _gravar_privado(caminho, estado)
        return estado

    def _carregar_estado(self, estado):
        if isinstance(estado, (str, os.PathLike)):
            with open(estado, encoding="utf-8") as f:
                estado = json.load(f)
        cookies = []
        for c in estado.get("cookies", []):
            c = {k: v for k, v in c.items() if k in ("name", "value", "domain", "path", "secure", "httpOnly",
                                                      "sameSite", "expires")}
            if c.get("expires", -1) in (-1, None):
                c.pop("expires", None)
            cookies.append(c)
        if cookies:
            self.add_cookies(cookies)
        for o in estado.get("origins", []):
            self.add_init_script("if(location.origin===%s){const d=%s;for(const k in d){if(localStorage.getItem(k)===null)"
                                 "localStorage.setItem(k,d[k])}}" % (json.dumps(o["origin"]), json.dumps(o["localStorage"])))

    # ---- configurações que valem para todas as abas -------------------------------------------------------
    def _em_todas(self, guardar, fn):
        guardar()
        for t in self._todas():
            fn(t)

    def set_extra_headers(self, headers):
        self._em_todas(lambda: setattr(self, "_headers", dict(headers)), lambda t: t.set_extra_headers(headers))

    def add_init_script(self, js):
        self._em_todas(lambda: self._scripts.append(js), lambda t: t.add_init_script(js))

    def expose_function(self, nome, fn):
        self._em_todas(lambda: self._funcoes.append((nome, fn)), lambda t: t.expose_function(nome, fn))

    def route(self, padrao, handler):
        self._em_todas(lambda: self._rotas.append((padrao, handler)), lambda t: t.route(padrao, handler))

    def unroute(self, padrao=None):
        self._em_todas(lambda: setattr(self, "_rotas", [r for r in self._rotas if padrao is not None and r[0] != padrao]),
                       lambda t: t.unroute(padrao))

    def set_geolocation(self, latitude, longitude, precisao=10):
        self._em_todas(lambda: setattr(self, "_geo", (latitude, longitude, precisao)),
                       lambda t: t.set_geolocation(latitude, longitude, precisao))

    def set_offline(self, offline=True):
        self._em_todas(lambda: setattr(self, "_offline", offline), lambda t: t.set_offline(offline))

    def authenticate(self, usuario, senha, origem=None):
        def guardar():
            self._auth, self._auth_origem = (usuario, senha), origem
        self._em_todas(guardar, lambda t: t.authenticate(usuario, senha, origem=origem))

    def grant_permissions(self, permissions, origin=None):
        """Ex.: ['geolocation', 'notifications', 'clipboardReadWrite']. Sem origin, vale para todos os sites."""
        p = {"permissions": list(permissions), "browserContextId": self.id}
        if origin:
            p["origin"] = origin
        self.nav._conn.send("Browser.grantPermissions", p)

    def clear_permissions(self):
        self.nav._conn.send("Browser.resetPermissions", {"browserContextId": self.id})

    # ---- HTTP com a sessão do contexto --------------------------------------------------------------------
    @property
    def http(self):
        """Requisições HTTP com os cookies deste contexto (sem abrir aba). Veja SessaoHTTP."""
        if getattr(self, "_http", None) is None:
            from .cliente_http import SessaoHTTP
            self._http = SessaoHTTP(self)
        return self._http

    def __repr__(self):
        return f"<Contexto {self.id[:8]} abas={len(self._todas())}>"
