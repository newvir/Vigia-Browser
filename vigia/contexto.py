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
import logging
import os
import threading
import time
import urllib.parse

from .cdp import CDPError

log = logging.getLogger("vigia")
_trava = threading.Lock()  # dois contextos criados ao mesmo tempo dividem um observador só


class _Popup:
    """O que expect_page() devolve; a aba nova fica em .value quando o bloco termina."""

    def __init__(self):
        self.value = None


class _Observador:
    """Vê abas novas (popups) e as entrega ao contexto certo. Liga a descoberta de alvos uma vez só.

    O Chrome segura cada aba nova antes do primeiro pedido (Target.setAutoAttach com waitForDebuggerOnStart). O popup
    recebe cabeçalhos, user agent, scripts e rotas do contexto e só então é solto; as outras abas são soltas na hora."""

    def __init__(self, nav):
        self.nav = nav
        self.cv = threading.Condition()
        self.vistos = set()
        self.seq = 0                # sobe a cada popup que abre
        self.ultimas = []           # (seq, contexto_id ou None, Tab)
        self.ao_abrir = {}          # contexto_id ou None -> [fn]
        nav._conn.on("Target.targetDestroyed", lambda p: self.esquecer(p.get("targetId")))
        nav._conn.send("Target.setDiscoverTargets", {"discover": True,
                                                     "filter": [{"type": "page", "exclude": False}]})
        extras = []  # sessões que o Chrome abre agora nas abas que já existiam
        anotar = nav._conn.on("Target.attachedToTarget", extras.append)
        nav._conn.on("Target.attachedToTarget", self._anexado)
        try:
            nav._conn.send("Target.setAutoAttach", {"autoAttach": True, "waitForDebuggerOnStart": True, "flatten": True,
                                                    "filter": [{"type": "page", "exclude": False}]})
            nav._conn.sincronizar()
        except CDPError as e:  # Chrome sem este comando: adota o popup depois que ele abre
            log.warning("o Chrome não deixa preparar popups antes do primeiro pedido: %s", e)
            nav._conn.on("Target.targetCreated", self._criado)
        finally:
            nav._conn.off(anotar)
        sessoes = {t.target_id: t.session_id for t in list(nav.tabs)}
        for p in extras:
            tid = p.get("targetInfo", {}).get("targetId")
            if not p.get("waitingForDebugger") and tid in sessoes and p["sessionId"] != sessoes[tid]:
                nav._conn.send_async("Target.detachFromTarget", {"sessionId": p["sessionId"]})

    def _anexado(self, p):
        info, sessao, pausada = p.get("targetInfo", {}), p.get("sessionId"), bool(p.get("waitingForDebugger"))
        if info.get("type") != "page":
            return  # iframes e workers não são daqui
        if self._criado(p, sessao, pausada) or not pausada:
            return  # sem pausa, pode ser a sessão que um Tab acabou de abrir: não é nossa para fechar
        # Aba que o próprio Vigia (ou a pessoa, na janela) abriu: quem abriu já cuida dela. Solta e sai.
        if self._soltar(sessao):
            self.nav._conn.send_async("Target.detachFromTarget", {"sessionId": sessao})

    def _criado(self, p, sessao=None, pausada=False):
        """Manda adotar o alvo, se for um popup novo. Devolve se mandou."""
        info = p.get("targetInfo", {})
        if info.get("type") != "page" or not info.get("openerId"):
            return False  # abas que nós mesmos abrimos não têm opener: quem abriu já cuida delas
        tid = info["targetId"]
        with self.cv:
            if tid in self.vistos or any(t.target_id == tid for t in list(self.nav.tabs)):
                return False
            self.vistos.add(tid)
            self.seq += 1
            seq = self.seq
        # Criar a Tab manda comandos e espera resposta: não pode ser na thread que entrega os eventos.
        threading.Thread(target=self._adotar, args=(info, seq, sessao, pausada), daemon=True, name="vigia-popup").start()
        return True

    def esquecer(self, target_id):
        with self.cv:
            self.vistos.discard(target_id)

    def _adotar(self, info, seq, sessao=None, pausada=False):
        nav = self.nav
        abridor = next((t for t in list(nav.tabs) if t.target_id == info["openerId"]), None)
        ctx_id = info.get("browserContextId")
        ctx = next((c for c in nav.contexts if c.id == ctx_id), None)
        try:
            from .navegador import Tab
            tab = Tab(nav, info["targetId"], contexto_id=info.get("browserContextId"), sessao=sessao, pausada=pausada)
        except (CDPError, TimeoutError):
            self.esquecer(info["targetId"])
            if pausada:  # nunca deixa a página que abriu o popup esperando por nós
                self._soltar(sessao)
            return  # o popup fechou antes de conectarmos
        tab.opener = abridor
        if ctx is not None:
            tab.browser_context_id, tab._contexto = ctx.id, ctx
            try:
                ctx._configurar(tab)
            except Exception as e:  # noqa: BLE001  (o popup existe: entrega mesmo sem uma das opções)
                if not self._fechou(tab, e):
                    log.warning("o popup abriu sem todas as opções do contexto: %s", e)
        elif abridor is not None and abridor.browser_context_id:
            tab.browser_context_id = abridor.browser_context_id
            tab._contexto = getattr(abridor, "_contexto", None)
            tab._contexto_emprestado = True  # é do contexto anônimo da aba que abriu; não apaga ao fechar
        lote, tab._lote = tab._lote, None
        if ctx is not None:
            ctx.pages.append(tab)
        nav.tabs.append(tab)
        if pausada and not self._soltar_e_esperar(tab, lote):
            nav._esquecer_aba(tab)
            return
        if tab.session_id in nav._desligados:  # fechou enquanto era preparado: sai de tudo e ninguém é avisado
            nav._esquecer_aba(tab)
            return
        chave = ctx.id if ctx is not None else None
        with self.cv:
            self.ultimas.append((seq, chave, tab))
            del self.ultimas[:-50]
            self.cv.notify_all()
        for fn in list(self.ao_abrir.get(chave, [])) + list(self.ao_abrir.get("*", [])):
            try:
                fn(tab)
            except Exception:
                log.exception("erro no ouvinte de abas novas")

    def _soltar(self, sessao):
        try:
            return self.nav._conn.send_async("Runtime.runIfWaitingForDebugger", None, sessao)
        except CDPError:
            return None  # a conexão fechou

    def _fechou(self, tab, erro=None):
        return (getattr(tab, "fechada", False) or tab.session_id in self.nav._desligados
                or "a aba foi fechada" in str(erro) or "Session with given id not found" in str(erro))

    def _soltar_e_esperar(self, tab, lote):
        """Solta o popup pausado, confere as respostas da preparação e espera (no máximo 1 s) a página dele começar,
        para quem recebe a aba não ver só o documento em branco de antes do primeiro pedido. Devolve False se o popup
        fechou antes disso."""
        conn, comecou = self.nav._conn, threading.Event()
        ouvintes = [conn.on(ev, lambda p: comecou.set() if (p.get("frame") or {}).get("id", p.get("frameId"))
                            == tab.target_id else None, tab.session_id)
                    for ev in ("Page.frameNavigated", "Page.frameStoppedLoading")]
        fut = self._soltar(tab.session_id)
        fim = time.monotonic() + conn.timeout
        for metodo, f in lote + ([("Runtime.runIfWaitingForDebugger", fut)] if fut else []):
            try:
                f.result(max(0.0, fim - time.monotonic()))
            except Exception as e:  # noqa: BLE001
                if self._fechou(tab, e):
                    break
                if "locale override is already" not in str(e):  # o popup divide o processo (e o idioma) com quem o abriu
                    log.warning("o popup abriu sem uma das opções do contexto (%s): %s", metodo, e or "sem resposta")
        fim = time.monotonic() + 1.0
        while not comecou.wait(0.02) and time.monotonic() < fim:
            if self._fechou(tab) or tab._dialog_event.is_set():
                break
        for o in ouvintes:
            conn.off(o)
        return comecou.is_set() or not self._fechou(tab)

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
    with _trava:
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
        self._permissoes = {None: ["geolocation"]} if geolocation else {}  # origem ou None -> o que já foi liberado
        params = {"disposeOnDetach": True}
        if proxy:
            from .navegador import _separar_proxy
            # A senha é só para o proxy deste contexto, nunca para os sites.
            params["proxyServer"], self._auth_proxy = _separar_proxy(proxy)
            self._proxy_url = proxy
        self.id = nav._conn.send("Target.createBrowserContext", params)["browserContextId"]
        self.fechado = False
        nav.contexts.append(self)
        try:
            self._preparar(permissions, storage_state)
        except BaseException:
            self.close()  # opção inválida (arquivo que não existe, permissão desconhecida): não deixa o contexto aberto
            raise

    def _preparar(self, permissions, storage_state):
        nav = self.nav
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
        tab = None
        try:
            tab = Tab(self.nav, tid, contexto_id=self.id)
            tab.browser_context_id, tab._contexto = self.id, self
            self._configurar(tab)
        except BaseException:  # opção inválida (ex.: fuso que não existe): não deixa a aba aberta fora das listas
            if tab is not None:
                self.nav._esquecer_aba(tab)
            try:
                self.nav._conn.send("Target.closeTarget", {"targetId": tid})
            except (CDPError, TimeoutError):
                pass
            raise
        self.pages.append(tab)
        self.nav.tabs.append(tab)
        if url and url != "about:blank":
            tab.get(url)
        return tab

    def _configurar(self, tab):
        """Aplica na aba tudo o que foi configurado no contexto."""
        if self._ua or self._locale:
            ua = self._ua or self.nav._conn.send("Browser.getVersion")["userAgent"]
            p = {"userAgent": ua}
            if self._locale:
                p["acceptLanguage"] = self._locale
            tab._send("Emulation.setUserAgentOverride", p)
        if self._locale:
            self._aplicar_locale(tab)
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

    def _aplicar_locale(self, tab):
        """O Chrome guarda o idioma do JS por processo e recusa o segundo pedido, mesmo igual. Abas que dividem o
        processo (popups, preset "leve") já estão com o idioma certo: só é erro se for outro."""
        try:
            tab._send("Emulation.setLocaleOverride", {"locale": self._locale})
        except CDPError as e:
            if "locale override is already" not in str(e):
                raise
            atual = tab.execute_script("return new Intl.NumberFormat().resolvedOptions().locale")
            if atual.lower() != self._locale.replace("_", "-").lower():
                raise CDPError(f"esta aba divide o processo com outra de idioma {atual!r} e não pode usar "
                               f"{self._locale!r}; use o preset 'seguro' (um processo por aba)") from e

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
            with obs.cv:  # as abas fechadas (e este contexto) não ficam presas na memória
                obs.ultimas = [u for u in obs.ultimas if u[1] != self.id]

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
        from .recursos import _gravar_privado, _ler_local_storage
        estado = {"cookies": self.cookies(), "origins": []}
        vistas = set()
        for t in self._todas():
            if t._dialog is not None:  # com alerta aberto a página não responde
                continue
            try:
                lido = _ler_local_storage(t)
            except Exception as e:  # noqa: BLE001
                log.warning("storage_state: não deu para ler o localStorage de uma aba: %s", e)
                continue
            if lido and lido[0] not in vistas:
                vistas.add(lido[0])
                estado["origins"].append({"origin": lido[0], "localStorage": lido[1]})
        if caminho:
            _gravar_privado(caminho, estado)
        return estado

    def _carregar_estado(self, estado):
        if isinstance(estado, (str, os.PathLike)):
            with open(estado, encoding="utf-8") as f:
                estado = json.load(f)
        from .recursos import _cookies_do_estado, _js_local_storage
        cookies = _cookies_do_estado(estado.get("cookies", []))
        if cookies:
            self.add_cookies(cookies)
        origens = [(o["origin"], _js_local_storage(o["origin"], o["localStorage"]))
                   for o in estado.get("origins", []) if o.get("localStorage")]
        if origens:  # grava uma vez só: um script em toda página traria o login de volta depois de um logout
            self.nav._semear_local_storage(origens, self.id)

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
        self._permissoes[None] = list({*self._permissoes.get(None, ()), "geolocation"})
        self._em_todas(lambda: setattr(self, "_geo", (latitude, longitude, precisao)),
                       lambda t: t.set_geolocation(latitude, longitude, precisao))

    def set_offline(self, offline=True):
        self._em_todas(lambda: setattr(self, "_offline", offline), lambda t: t.set_offline(offline))

    def authenticate(self, usuario, senha, origem=None):
        def guardar():
            self._auth, self._auth_origem = (usuario, senha), origem
        self._em_todas(guardar, lambda t: t.authenticate(usuario, senha, origem=origem))

    def grant_permissions(self, permissions, origin=None):
        """Ex.: ['geolocation', 'notifications', 'clipboardReadWrite']. Sem origin, vale para todos os sites.
        Soma com as que já foram liberadas; clear_permissions() tira todas."""
        # O Chrome nega tudo o que não está na lista: manda também o que já foi liberado antes.
        todas = list(dict.fromkeys([*self._permissoes.get(origin, ()), *permissions]))
        p = {"permissions": todas, "browserContextId": self.id}
        if origin:
            p["origin"] = origin
        self.nav._conn.send("Browser.grantPermissions", p)
        self._permissoes[origin] = todas

    def clear_permissions(self):
        self.nav._conn.send("Browser.resetPermissions", {"browserContextId": self.id})
        self._permissoes = {}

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
