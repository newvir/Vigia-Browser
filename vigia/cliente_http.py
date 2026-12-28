"""HTTP com a sessão do navegador: faça login pela página e consulte APIs ou baixe arquivos sem abrir aba.

    nav.get("https://site.com/login")
    nav.get_by_label("E-mail").fill("eu@exemplo.com")
    ...
    r = nav.http.get("https://site.com/api/noticias", params={"pagina": 2})
    dados = r.json()
    nav.http.download("https://site.com/relatorio.pdf", "baixados/")

Usa os cookies do contexto da aba (inclusive os HttpOnly), o mesmo User-Agent e idioma, os cabeçalhos extras e o
proxy do navegador. Cookies que o servidor mandar de volta entram no navegador, então a página e o HTTP continuam
com a mesma sessão. Só biblioteca padrão do Python: nenhuma dependência nova.
"""
import gzip
import http.cookies
import ipaddress
import logging
import json as _json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from email.message import Message

log = logging.getLogger("vigia")

__all__ = ["SessaoHTTP", "Resposta", "ErroHTTP", "cookie_vale"]


class ErroHTTP(Exception):
    def __init__(self, resposta):
        super().__init__(f"HTTP {resposta.status} em {resposta.url}")
        self.resposta = resposta


class Resposta:
    """Resposta de SessaoHTTP: status, headers, content (bytes), text, json(), url (depois dos redirecionamentos)."""

    def __init__(self, status, headers, content, url, historico=()):
        self.status, self.headers, self.content, self.url = status, headers, content, url
        self.historico = list(historico)

    status_code = property(lambda self: self.status)
    ok = property(lambda self: 200 <= self.status < 400)

    @property
    def encoding(self):
        ct = self.headers.get("Content-Type", "")
        m = re.search(r"charset=([\w.-]+)", ct, re.I)
        return m.group(1) if m else "utf-8"

    @property
    def text(self):
        try:
            return self.content.decode(self.encoding, "replace")
        except LookupError:
            return self.content.decode("utf-8", "replace")

    def json(self):
        return _json.loads(self.content.decode(self.encoding if self.encoding.lower() != "iso-8859-1" else "utf-8",
                                               "replace"))

    def raise_for_status(self):
        if self.status >= 400:
            raise ErroHTTP(self)
        return self

    def __repr__(self):
        return f"<Resposta [{self.status}] {self.url}>"


_SENSIVEIS = {"authorization", "proxy-authorization", "cookie"}


def _origem(url):
    u = urllib.parse.urlsplit(url)
    porta = u.port or {"http": 80, "https": 443}.get(u.scheme)
    return (u.scheme.lower(), (u.hostname or "").lower(), porta)


def _host(url):
    return (urllib.parse.urlsplit(url).hostname or "").lower()


def cookie_vale(c, url):
    """O cookie do Chrome (formato CDP) deve ir para esta URL? Domínio, caminho, secure e validade."""
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    dom = (c.get("domain") or "").lower()
    if dom.startswith("."):
        if not (host == dom[1:] or host.endswith(dom)):
            return False
    elif host != dom:
        return False
    caminho = u.path or "/"
    cp = c.get("path") or "/"
    if not (caminho == cp or caminho.startswith(cp.rstrip("/") + "/") or cp == "/"):
        return False
    if c.get("secure") and u.scheme != "https" and host not in ("localhost", "127.0.0.1", "[::1]"):
        return False
    exp = c.get("expires", -1)
    if exp not in (-1, None) and not c.get("session") and exp > 0 and exp < time.time():
        return False
    return True


_TLS = []


def _contexto_tls():
    if not _TLS:
        _TLS.append(ssl.create_default_context())
    return _TLS[0]


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # seguimos à mão, para trocar cookies a cada salto


def _so_http(url):
    """O cliente só fala http e https. Um site que redireciona para file://, ftp:// ou data: não lê nada desta máquina."""
    esquema = urllib.parse.urlsplit(url).scheme.lower()
    if esquema not in ("http", "https"):
        raise ValueError(f"o cliente HTTP só aceita http e https, não {esquema or 'uma URL sem esquema'}: {url[:200]}")


def _recusar(self, req):
    raise urllib.error.URLError("o cliente HTTP só aceita http e https")


# Os abridores padrão do urllib também abrem file://, ftp:// e data:. Estes trocam os padrão e recusam tudo.
_SemArquivo = type("_SemArquivo", (urllib.request.FileHandler,), {"file_open": _recusar})
_SemFTP = type("_SemFTP", (urllib.request.FTPHandler,), {"ftp_open": _recusar})
_SemData = type("_SemData", (urllib.request.DataHandler,), {"data_open": _recusar})

# Lista pública de sufixos da Mozilla (publicsuffix.org, MPL 2.0), sem comentários, em vigia/sufixos_publicos.dat.gz.
# É a mesma lista que o Chrome usa para recusar cookies em com.br, co.uk ou github.io.
_PSL = []
# Se o arquivo faltar (instalação mexida), ao menos estes ficam de fora.
_RESERVA = {"com.br", "net.br", "org.br", "gov.br", "edu.br", "co.uk", "org.uk", "ac.uk", "gov.uk", "com.au", "net.au",
            "org.au", "co.nz", "co.jp", "ne.jp", "or.jp", "co.kr", "com.cn", "com.mx", "com.ar", "co.in", "co.za",
            "com.tr", "com.pl", "github.io", "blogspot.com", "herokuapp.com", "vercel.app", "netlify.app", "pages.dev"}


def _idna(regra):
    try:
        return ".".join(r if r in ("*",) or r.startswith("!") or r.isascii() else r.encode("idna").decode()
                        for r in regra.split("."))
    except UnicodeError:
        return regra


def _sufixos():
    if not _PSL:
        regras, curingas, excecoes = set(), set(), set()
        caminho = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sufixos_publicos.dat.gz")
        try:
            with gzip.open(caminho, "rt", encoding="utf-8") as f:
                linhas = f.read().splitlines()
        except OSError:
            linhas, regras = [], set(_RESERVA)
        for linha in linhas:
            if not linha or linha.startswith("//"):
                continue
            for r in {linha, _idna(linha)}:
                if r.startswith("!"):
                    excecoes.add(r[1:])
                elif r.startswith("*."):
                    curingas.add(r[2:])
                else:
                    regras.add(r)
        _PSL[:] = [regras, curingas, excecoes]
    return _PSL


def sufixo_publico(dominio):
    """O domínio é um sufixo público, onde ninguém pode gravar cookie para todos (com, com.br, co.uk, github.io)?"""
    regras, curingas, excecoes = _sufixos()
    d = (dominio or "").lower().strip(".")
    if not d or d in excecoes:
        return not d
    if d in regras or "." not in d:  # um rótulo só (com, localhost, um TLD novo): a regra "*" da lista
        return True
    return d.split(".", 1)[1] in curingas


def dominio_cookie_ok(host, dominio):
    """O host pode gravar um cookie com este Domain? Regras do RFC 6265: o host tem de ser o próprio domínio ou
    um subdomínio dele, IP só vale para ele mesmo, e não se grava cookie para um sufixo público da lista da Mozilla
    (com, com.br, co.uk, github.io). web.de, blog.hu e go.pl não são sufixos públicos e valem."""
    host = (host or "").lower().rstrip(".")
    dom = (dominio or "").lower().strip(".")
    if not host or not dom:
        return False
    if host == dom:
        return True
    try:
        ipaddress.ip_address(host.strip("[]"))
        return False  # num IP, o Domain só pode ser o próprio IP
    except ValueError:
        pass
    if not host.endswith("." + dom):
        return False
    if sufixo_publico(dom):
        return False  # Domain=com, Domain=com.br, Domain=co.uk, Domain=github.io
    return True


class SessaoHTTP:
    """Cliente HTTP preso à sessão de uma aba, de um contexto ou do navegador (aba atual).

    sincronizar_cookies: grava no navegador os cookies que as respostas mandarem (padrão True).
    """

    def __init__(self, alvo, timeout=30, sincronizar_cookies=True, headers=None, proxy=None, verificar_tls=True):
        self._alvo = alvo
        self.timeout = timeout
        self.sincronizar_cookies = sincronizar_cookies
        self.headers = dict(headers or {})
        self._proxy = proxy
        self._ctx_ssl = None if verificar_tls else ssl._create_unverified_context()
        self._ua_cache = {}

    # ---- de onde vêm cookies, UA e proxy ------------------------------------------------------------------
    def _aba(self):
        a = self._alvo
        if hasattr(a, "current_tab"):        # Navegador: a aba atual na hora do pedido
            return a.current_tab
        if hasattr(a, "pages"):              # Contexto
            vivas = a._todas()
            return vivas[0] if vivas else None
        return a                             # Tab

    def _contexto_id(self):
        a = self._alvo
        if hasattr(a, "pages") and hasattr(a, "id"):
            return a.id
        aba = self._aba()
        return getattr(aba, "browser_context_id", None)

    def _nav(self):
        a = self._alvo
        if hasattr(a, "current_tab"):
            return a
        if hasattr(a, "nav"):
            return a.nav
        return a.browser

    def _conn(self):
        return self._nav()._conn

    def cookies(self, url=None):
        """Cookies do navegador (formato CDP); com url, só os que iriam para ela."""
        ctx = self._contexto_id()
        cs = self._conn().send("Storage.getCookies", {"browserContextId": ctx} if ctx else {})["cookies"]
        return [c for c in cs if cookie_vale(c, url)] if url else cs

    def _cabecalhos_base(self):
        aba = self._aba()
        # Guardado por aba e pela "versão" do User-Agent dela: set_user_agent, set_locale, emulate_device e
        # nav.cdp("Emulation.setUserAgentOverride", ...) mudam a versão, e o próximo pedido lê de novo.
        chave = (id(aba), getattr(aba, "_ua_versao", 0))
        ua, idioma = self._ua_cache.get(chave, (None, None))
        if ua is None:
            if aba is not None:
                try:
                    ua, idioma = aba.execute_script("return [navigator.userAgent, navigator.languages.join(',')]")
                except Exception:
                    pass
            if not ua:
                ua = self._conn().send("Browser.getVersion").get("userAgent")
            self._ua_cache = {k: v for k, v in self._ua_cache.items() if k[0] != chave[0]}
            self._ua_cache[chave] = (ua, idioma)
        h = {"User-Agent": ua, "Accept": "*/*", "Accept-Encoding": "gzip, deflate"}
        if idioma:
            h["Accept-Language"] = idioma
        for fonte in (getattr(self._alvo, "_headers", None), getattr(aba, "_extra_headers", None)):
            if isinstance(fonte, dict):
                h.update(fonte)
        h.update(self.headers)
        return h

    def _abridor(self):
        # Montar o opener carrega os certificados do sistema (vários MB e milissegundos): um por proxy, reaproveitado.
        chave = self._proxy_escolhido()
        cache = self.__dict__.setdefault("_abridores", {})
        if chave not in cache:
            cache[chave] = self._montar_abridor(chave)
        return cache[chave]

    def _proxy_escolhido(self):
        proxy = self._proxy
        if proxy is None:  # o proxy do contexto da aba, ou o do navegador (o contexto sem proxy usa o do navegador)
            ctx = self._alvo if hasattr(self._alvo, "pages") else getattr(self._aba(), "_contexto", None)
            proxy = getattr(ctx, "_proxy_url", None) or getattr(self._nav(), "_proxy_url", None)
        return proxy

    def _montar_abridor(self, proxy):
        handlers = [_SemRedirecionar(), _SemArquivo(), _SemFTP(), _SemData()]
        if proxy:
            if not proxy.lower().startswith(("http://", "https://")):
                raise ValueError("o cliente HTTP só usa proxy http(s); passe proxy=False para ir direto "
                                 "ou SessaoHTTP(..., proxy='http://...')")
            handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
        elif proxy is False:
            handlers.append(urllib.request.ProxyHandler({}))  # direto, sem o proxy do sistema
        handlers.append(urllib.request.HTTPSHandler(context=self._ctx_ssl or _contexto_tls()))
        return urllib.request.build_opener(*handlers)

    # ---- pedido -------------------------------------------------------------------------------------------
    def request(self, metodo, url, params=None, data=None, json=None, headers=None, timeout=None,
                allow_redirects=True, max_redirects=10, _stream=False):
        """Como o requests: params na URL, data (dict, str ou bytes) ou json no corpo."""
        metodo = metodo.upper()
        if params:  # entra antes do #fragmento, junto da query que já existir
            u = urllib.parse.urlsplit(url)
            q = urllib.parse.urlencode(params, doseq=True)
            url = urllib.parse.urlunsplit(u._replace(query=f"{u.query}&{q}" if u.query else q))
        url = urllib.parse.urldefrag(url)[0]  # o fragmento nunca vai ao servidor
        corpo, tipo = None, None
        if json is not None:
            corpo, tipo = _json.dumps(json).encode(), "application/json"
        elif isinstance(data, dict):
            corpo, tipo = urllib.parse.urlencode(data, doseq=True).encode(), "application/x-www-form-urlencoded"
        elif isinstance(data, str):
            corpo = data.encode()
        elif data is not None:
            corpo = bytes(data)
        abridor = self._abridor()
        historico = []
        origem = _origem(url)
        saiu = False  # depois de sair da origem, as credenciais não voltam nem se a cadeia retornar a ela
        for _ in range(max_redirects + 1):
            _so_http(url)  # a cada salto: o primeiro endereço e cada redirecionamento
            h = self._cabecalhos_base()
            if tipo:
                h["Content-Type"] = tipo
            h.update(headers or {})
            saiu = saiu or _origem(url) != origem
            if saiu:
                # Redirecionou para outra origem (esquema, host ou porta): credenciais não vão junto.
                # Os cookies do navegador para o destino são calculados de novo logo abaixo.
                h = {k: v for k, v in h.items() if k.lower() not in _SENSIVEIS}
            if not any(k.lower() == "cookie" for k in h):
                cs = self.cookies(url)
                if cs:
                    h["Cookie"] = "; ".join(f"{c['name']}={c['value']}" for c in cs)
            req = urllib.request.Request(url, data=corpo, headers=h, method=metodo)
            try:
                resp = abridor.open(req, timeout=timeout or self.timeout)
            except urllib.error.HTTPError as e:
                resp = e  # 3xx (não seguido) e 4xx/5xx também são respostas
            if self.sincronizar_cookies:
                self._guardar_cookies(url, resp.headers.get_all("Set-Cookie") or [])
            status = resp.status if hasattr(resp, "status") else resp.code
            local = resp.headers.get("Location")
            if allow_redirects and status in (301, 302, 303, 307, 308) and local:
                resp.close()
                historico.append(url)
                url = urllib.parse.urljoin(url, local)
                if status in (301, 302, 303) and metodo not in ("GET", "HEAD"):
                    metodo, corpo, tipo = "GET", None, None
                continue
            if _stream:
                return resp, status, url, historico
            try:
                conteudo = resp.read()
            finally:
                resp.close()
            return Resposta(status, resp.headers, _descomprimir(conteudo, resp.headers), url, historico)
        raise ErroHTTP(Resposta(310, Message(), b"", url, historico))

    def get(self, url, **kw):
        return self.request("GET", url, **kw)

    def post(self, url, data=None, json=None, **kw):
        return self.request("POST", url, data=data, json=json, **kw)

    def put(self, url, data=None, json=None, **kw):
        return self.request("PUT", url, data=data, json=json, **kw)

    def patch(self, url, data=None, json=None, **kw):
        return self.request("PATCH", url, data=data, json=json, **kw)

    def delete(self, url, **kw):
        return self.request("DELETE", url, **kw)

    def head(self, url, **kw):
        return self.request("HEAD", url, **kw)

    def options(self, url, **kw):
        return self.request("OPTIONS", url, **kw)

    def _guardar_cookies(self, url, linhas):
        if not linhas:
            return
        u = urllib.parse.urlsplit(url)
        novos = []
        for linha in linhas:
            sc = http.cookies.SimpleCookie()
            try:
                sc.load(linha)
            except http.cookies.CookieError:
                continue
            for nome, m in sc.items():
                c = {"name": nome, "value": m.value, "path": m["path"] or (u.path.rsplit("/", 1)[0] or "/")}
                if m["domain"]:
                    if not dominio_cookie_ok(u.hostname, m["domain"]):
                        log.warning("cookie %r de %s ignorado: Domain=%s não pertence a esse site",
                                    nome, u.hostname, m["domain"][:100])
                        continue
                    c["domain"] = "." + m["domain"].lstrip(".")
                else:
                    c["url"] = f"{u.scheme}://{u.netloc}"
                if m["secure"]:
                    c["secure"] = True
                if m["httponly"]:
                    c["httpOnly"] = True
                if m["samesite"]:
                    c["sameSite"] = m["samesite"].capitalize()
                if m["max-age"]:
                    try:
                        c["expires"] = time.time() + int(m["max-age"])
                    except ValueError:
                        pass
                elif m["expires"]:
                    try:
                        from email.utils import parsedate_to_datetime
                        c["expires"] = parsedate_to_datetime(m["expires"]).timestamp()
                    except (TypeError, ValueError):
                        pass
                novos.append(c)
        if novos:
            ctx = self._contexto_id()
            p = {"cookies": novos}
            if ctx:
                p["browserContextId"] = ctx
            self._conn().send("Storage.setCookies", p)

    # ---- baixar -------------------------------------------------------------------------------------------
    def download(self, url, destino=".", nome=None, retry=3, timeout=None, sobrescrever=False, bloco=1 << 16):
        """Baixa para a pasta `destino` (criada se faltar). Se a conexão cair, tenta de novo continuando de onde
        parou quando o servidor aceita (Range). Nome: o do Content-Disposition, o da URL, ou `nome`.
        Não sobrescreve: se já existe, vira 'arquivo (1).pdf'. Devolve o caminho do arquivo."""
        os.makedirs(destino, exist_ok=True)
        parcial = os.path.join(destino, ".vigia-%d-%d.parcial" % (os.getpid(), int(time.time() * 1000)))
        feito, final, ultimo_erro = 0, None, None
        for tentativa in range(retry + 1):
            hdr = {"Range": f"bytes={feito}-"} if feito else {}
            try:
                resp, status, url_final, _ = self.request("GET", url, headers=hdr, timeout=timeout, _stream=True)
                try:
                    if status >= 400:
                        if status == 416 and feito:
                            break  # já temos tudo
                        raise ErroHTTP(Resposta(status, resp.headers, b"", url_final))
                    if feito and status != 206:
                        feito = 0  # o servidor ignorou o Range: recomeça
                    if final is None:
                        final = nome or _nome_do_arquivo(resp.headers, url_final)
                    with open(parcial, "ab" if feito else "wb") as f:
                        while True:
                            parte = resp.read(bloco)
                            if not parte:
                                break
                            f.write(parte)
                            feito += len(parte)
                    total = resp.headers.get("Content-Length")
                    if status == 206:
                        m = re.search(r"/(\d+)$", resp.headers.get("Content-Range", ""))
                        total = m.group(1) if m else None
                        if total is not None and feito < int(total):
                            raise ConnectionError("a transferência parou antes do fim")
                    elif total is not None and feito < int(total) and not resp.headers.get("Content-Encoding"):
                        raise ConnectionError("a transferência parou antes do fim")
                finally:
                    resp.close()
                break
            except ErroHTTP as e:
                if e.resposta.status < 500 or tentativa == retry:
                    _apagar(parcial)
                    raise
                ultimo_erro = e
            except (OSError, ConnectionError) as e:
                ultimo_erro = e
                if tentativa == retry:
                    _apagar(parcial)
                    raise
            time.sleep(min(2 ** tentativa * 0.5, 8))
        else:
            _apagar(parcial)
            raise ultimo_erro
        caminho = _livre(os.path.join(destino, final), sobrescrever)
        os.replace(parcial, caminho)
        return caminho


def _descomprimir(dados, headers):
    enc = (headers.get("Content-Encoding") or "").lower()
    if enc == "gzip":
        return gzip.decompress(dados)
    if enc == "deflate":
        try:
            return zlib.decompress(dados)
        except zlib.error:
            return zlib.decompress(dados, -zlib.MAX_WBITS)
    return dados


def _nome_do_arquivo(headers, url):
    cd = headers.get("Content-Disposition") or ""
    m = re.search(r"filename\*\s*=\s*[^']*''([^;]+)", cd, re.I)
    nome = urllib.parse.unquote(m.group(1)) if m else None
    if not nome:
        m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
        nome = m.group(1) if m else None
    if not nome:
        nome = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1]) or "download"
    nome = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", os.path.basename(nome)).strip(". ") or "download"
    return nome[:200]


def _livre(caminho, sobrescrever):
    if sobrescrever or not os.path.exists(caminho):
        return caminho
    base, ext = os.path.splitext(caminho)
    i = 1
    while os.path.exists(f"{base} ({i}){ext}"):
        i += 1
    return f"{base} ({i}){ext}"


def _apagar(p):
    try:
        os.remove(p)
    except OSError:
        pass
