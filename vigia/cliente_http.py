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
import base64
import calendar
import gzip
import http.client
import ipaddress
import logging
import json as _json
import os
import re
import shutil
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib
from email.message import Message

from .cdp import CDPError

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
        ct = self.headers.get("Content-Type") or ""
        m = re.search(r"charset\s*=\s*[\"']?([\w.:-]+)", ct, re.I)
        if m:
            return m.group(1)
        if re.search(r"html|xml", ct, re.I) and not self.content.startswith(b"\xef\xbb\xbf"):
            # Sem charset no cabeçalho, vale o que a própria página declara, como no navegador.
            m = re.search(rb"<(?:meta[^>]+?charset|\?xml[^>]+?encoding)\s*=\s*[\"']?([\w.:-]+)",
                          self.content[:4096], re.I)
            if m and not m.group(1).lower().startswith(b"utf-16"):
                return m.group(1).decode("ascii", "replace")
        return "utf-8"

    @property
    def text(self):
        return self._decodificar(self.encoding)

    def _decodificar(self, enc):
        if enc.lower() in _LATIN1:
            enc = "cp1252"  # é o que os navegadores fazem: aspas curvas, travessão e euro vêm assim
        try:
            texto = self.content.decode(enc, "replace")
        except LookupError:
            texto = self.content.decode("utf-8", "replace")
        return texto[1:] if texto.startswith("\ufeff") else texto  # sem a marca BOM, que o json recusa

    def json(self):
        enc = self.encoding
        if enc.lower() in _LATIN1:  # JSON costuma ser UTF-8 mesmo anunciado como latin-1
            try:
                self.content.decode("utf-8")
                enc = "utf-8"
            except UnicodeDecodeError:
                pass
        return _json.loads(self._decodificar(enc))

    def raise_for_status(self):
        if self.status >= 400:
            raise ErroHTTP(self)
        return self

    def __repr__(self):
        return f"<Resposta [{self.status}] {self.url}>"


_LATIN1 = {"iso-8859-1", "iso8859-1", "iso_8859-1", "latin-1", "latin1", "us-ascii", "ascii"}
_SENSIVEIS = {"authorization", "proxy-authorization", "cookie"}
_DO_CORPO = {"content-type", "content-length", "content-encoding", "transfer-encoding"}


def _juntar(h, novos):
    """h.update(novos) sem diferenciar maiúsculas: 'accept' troca 'Accept' em vez de os dois disputarem."""
    for k, v in novos.items():
        for antigo in [x for x in h if x.lower() == k.lower()]:
            del h[antigo]
        h[k] = v


def _utf8(texto):
    """Um cabeçalho chega do http.client lido como latin-1; se os bytes eram UTF-8, devolve o texto certo."""
    try:
        return texto.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return texto


def _endereco(url):
    """Deixa a URL como o navegador a manda: acentos e espaços em %XX e domínio com acento em punycode. Devolve
    (url, credenciais), com o usuario:senha@ que estava nela já fora do endereço (ou None)."""
    u = urllib.parse.urlsplit(url.strip())
    cred, local = None, u.netloc
    if "@" in local:
        quem, local = local.rsplit("@", 1)
        cred = ":".join(urllib.parse.unquote(x) for x in quem.split(":", 1)) + ("" if ":" in quem else ":")
    if not local.isascii():
        host, dois, porta = local.partition(":")
        local = host.encode("idna").decode() + dois + porta

    def escapar(parte):
        return re.sub(r"[^\x21-\x7e]+", lambda m: urllib.parse.quote(m.group()), parte)

    return urllib.parse.urlunsplit(u._replace(netloc=local, path=escapar(u.path), query=escapar(u.query))), cred


def _origem(url):
    u = urllib.parse.urlsplit(url)
    porta = u.port or {"http": 80, "https": 443}.get(u.scheme)
    return (u.scheme.lower(), (u.hostname or "").lower(), porta)


def _host(url):
    return (urllib.parse.urlsplit(url).hostname or "").lower()


def _confiavel(url):
    """https, ou um endereço desta máquina: onde o Chrome aceita e manda cookies Secure."""
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    if u.scheme == "https" or host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def cookie_vale(c, url):
    """O cookie do Chrome (formato CDP) deve ir para esta URL? Domínio, caminho, secure e validade."""
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    if ":" in host:
        host = f"[{host}]"  # o Chrome guarda o domínio do IPv6 com colchetes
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
    if c.get("secure") and not _confiavel(url):
        return False
    exp = c.get("expires", -1)
    if exp not in (-1, None) and not c.get("session") and exp > 0 and exp < time.time():
        return False
    return True


_MESES = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def _data_cookie(texto):
    """A data de um Expires em segundos, pelas regras do RFC 6265 (5.1.1), que aceitam os formatos que os servidores
    mandam de verdade, sempre em UTC. None se não der para ler."""
    hora = dia = mes = ano = None
    for t in re.split(r"[\t\x20-\x2f\x3b-\x40\x5b-\x60\x7b-\x7e]+", texto):
        m = re.match(r"(\d{1,2}):(\d{1,2}):(\d{1,2})(?!\d)", t)
        if hora is None and m:
            hora = tuple(map(int, m.groups()))
        elif dia is None and re.match(r"\d{1,2}(?!\d)", t):
            dia = int(re.match(r"\d+", t).group())
        elif mes is None and t[:3].lower() in _MESES:
            mes = _MESES.index(t[:3].lower()) + 1
        elif ano is None and re.match(r"\d{2,4}(?!\d)", t):
            ano = int(re.match(r"\d+", t).group())
    if None in (hora, dia, mes, ano) or not 1 <= dia <= 31 or hora[0] > 23 or hora[1] > 59 or hora[2] > 59:
        return None
    ano += 1900 if 70 <= ano <= 99 else 2000 if ano < 70 else 0
    try:
        return float(calendar.timegm((ano, mes, dia, *hora)))
    except (ValueError, OverflowError):
        return None


def _ler_set_cookie(linha):
    """(nome, valor, atributos) de um Set-Cookie, lido como os navegadores leem (RFC 6265, 5.2). O SimpleCookie do
    Python não serve: descarta o cookie inteiro se o valor tem espaço ou JSON, ou se há um atributo que ele não
    conhece (Partitioned), tira as aspas do valor e faz de "Priority=High" outro cookie. None se for inválido."""
    linha = _utf8(re.sub(r"\r?\n[ \t]+", " ", linha))
    if re.search(r"[\x00-\x08\x0a-\x1f\x7f]", linha):
        return None
    par, *resto = linha.split(";")
    nome, igual, valor = par.partition("=")
    if not igual:
        nome, valor = "", par
    nome, valor = nome.strip(" \t"), valor.strip(" \t")
    attrs = {}
    for r in resto:
        k, _, v = r.partition("=")
        attrs[k.strip(" \t").lower()] = v.strip(" \t")
    if not nome and (not valor or valor.lower().startswith(("__host-", "__secure-"))):
        return None
    return nome, valor, attrs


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


class _ProxyFixo(urllib.request.BaseHandler):
    """O proxy escolhido no navegador, para todo endereço. O ProxyHandler do urllib obedece à variável NO_PROXY do
    sistema mesmo com um proxy explícito, e o pedido saía direto, com o IP real."""
    handler_order = 100

    def __init__(self, proxy):
        u = urllib.parse.urlsplit(proxy)
        self._tipo, self._destino = u.scheme.lower(), u.netloc.rpartition("@")[2]
        self._senha = None
        if u.username:
            par = f"{urllib.parse.unquote(u.username)}:{urllib.parse.unquote(u.password or '')}"
            self._senha = "Basic " + base64.b64encode(par.encode()).decode()

    def http_open(self, req):
        if req.has_proxy():
            return None
        if self._senha:
            req.add_header("Proxy-authorization", self._senha)
        tipo = req.type
        req.set_proxy(self._destino, self._tipo)
        if tipo == "https" or tipo == self._tipo:
            return None  # o abridor comum segue daqui, já com o proxy
        return self.parent.open(req, timeout=req.timeout)

    https_open = http_open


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


def _site(url):
    """O "site" de uma URL como o Chrome o conta nos cookies Partitioned: esquema e domínio registrável."""
    u = urllib.parse.urlsplit(url)
    host = (u.hostname or "").lower()
    try:
        ipaddress.ip_address(host)
        return f"{u.scheme}://[{host}]" if ":" in host else f"{u.scheme}://{host}"
    except ValueError:
        pass
    partes = host.split(".")
    for i in range(len(partes)):
        if sufixo_publico(".".join(partes[i:])):
            return f"{u.scheme}://{'.'.join(partes[max(i - 1, 0):])}"
    return f"{u.scheme}://{host}"


def _particao_vale(c, url):
    """Um cookie Partitioned só vale quando o site de topo é o da partição; aqui, o topo é o próprio endereço."""
    p = c.get("partitionKey")
    if c.get("partitionKeyOpaque"):
        return False
    if not p:
        return True
    if isinstance(p, dict):
        return p.get("topLevelSite") == _site(url) and not p.get("hasCrossSiteAncestor")
    return p == _site(url)  # Chrome antigo: a partição é só o texto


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
        return [c for c in cs if cookie_vale(c, url) and _particao_vale(c, url)] if url else cs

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
                _juntar(h, fonte)
        _juntar(h, self.headers)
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
        if proxy and "://" not in proxy and not any(c in proxy for c in "=;,"):
            proxy = "http://" + proxy  # "host:porta", como o Chrome entende
        return proxy

    def _montar_abridor(self, proxy):
        handlers = [_SemRedirecionar(), _SemArquivo(), _SemFTP(), _SemData()]
        if proxy:
            if not proxy.lower().startswith(("http://", "https://")):
                raise ValueError("o cliente HTTP só usa proxy http(s); passe proxy=False para ir direto "
                                 "ou SessaoHTTP(..., proxy='http://...')")
            handlers += [urllib.request.ProxyHandler({}), _ProxyFixo(proxy)]
        elif proxy is False:
            handlers.append(urllib.request.ProxyHandler({}))  # direto, sem o proxy do sistema
        handlers.append(urllib.request.HTTPSHandler(context=self._ctx_ssl or _contexto_tls()))
        return urllib.request.build_opener(*handlers)

    # ---- pedido -------------------------------------------------------------------------------------------
    def request(self, metodo, url, params=None, data=None, json=None, headers=None, timeout=None,
                allow_redirects=True, max_redirects=10, _stream=False):
        """Como o requests: params na URL, data (dict, lista de pares, str, bytes ou arquivo aberto) ou json no corpo.
        Nos params, um valor None fica de fora. timeout vale para cada espera da rede, não para o pedido inteiro."""
        metodo = metodo.upper()
        if params:  # entra antes do #fragmento, junto da query que já existir
            u = urllib.parse.urlsplit(url)
            if isinstance(params, (str, bytes)):
                q = params if isinstance(params, str) else params.decode()
            else:
                pares = params.items() if hasattr(params, "items") else params
                q = urllib.parse.urlencode([(k, v) for k, v in pares if v is not None], doseq=True)
            url = urllib.parse.urlunsplit(u._replace(query=f"{u.query}&{q}" if u.query and q else u.query or q))
        url, cred = _endereco(urllib.parse.urldefrag(url)[0])  # o fragmento nunca vai ao servidor
        headers = dict(headers or {})
        if cred and cred != ":" and not any(k.lower() == "authorization" for k in headers):
            headers["Authorization"] = "Basic " + base64.b64encode(cred.encode()).decode()
        corpo, tipo = None, None
        if json is not None:
            corpo, tipo = _json.dumps(json).encode(), "application/json"
        elif isinstance(data, (dict, list, tuple)):
            corpo, tipo = urllib.parse.urlencode(data, doseq=True).encode(), "application/x-www-form-urlencoded"
        elif isinstance(data, str):
            corpo = data.encode()
        elif hasattr(data, "read"):
            corpo = data.read()
            corpo = corpo.encode() if isinstance(corpo, str) else corpo
        elif data is not None:
            corpo = bytes(memoryview(data))  # bytes(5) viraria cinco zeros; assim um int dá TypeError
        abridor = self._abridor()
        historico = []
        origem = _origem(url)
        saiu = False  # depois de sair da origem, as credenciais não voltam nem se a cadeia retornar a ela
        for _ in range(max_redirects + 1):
            _so_http(url)  # a cada salto: o primeiro endereço e cada redirecionamento
            h = self._cabecalhos_base()
            if tipo:
                _juntar(h, {"Content-Type": tipo})
            _juntar(h, headers)
            saiu = saiu or _origem(url) != origem
            if saiu:
                # Redirecionou para outra origem (esquema, host ou porta): credenciais não vão junto.
                # Os cookies do navegador para o destino são calculados de novo logo abaixo.
                h = {k: v for k, v in h.items() if k.lower() not in _SENSIVEIS}
            if not any(k.lower() == "cookie" for k in h):
                cs = self.cookies(url)
                if cs:
                    par = "; ".join(f"{c['name']}={c['value']}" if c["name"] else c["value"] for c in cs)
                    h["Cookie"] = par.encode().decode("latin-1")  # o http.client grava em latin-1: vão os bytes UTF-8
            req = urllib.request.Request(url, data=corpo, headers=h, method=metodo)
            try:
                resp = abridor.open(req, timeout=timeout or self.timeout)
            except urllib.error.HTTPError as e:
                resp = e  # 3xx (não seguido) e 4xx/5xx também são respostas
            if self.sincronizar_cookies:
                try:
                    self._guardar_cookies(url, resp.headers.get_all("Set-Cookie") or [])
                except BaseException:
                    resp.close()
                    raise
            status = resp.status if hasattr(resp, "status") else resp.code
            local = resp.headers.get("Location")
            if allow_redirects and status in (301, 302, 303, 307, 308) and local:
                resp.close()
                historico.append(url)
                url = _endereco(urllib.parse.urljoin(url, _utf8(local)))[0]
                # Como no requests, no 301 só o POST vira GET: um DELETE que virasse GET pareceria ter dado certo.
                if (status == 301 and metodo == "POST") or (status in (302, 303) and metodo not in ("GET", "HEAD")):
                    metodo, corpo, tipo = "GET", None, None
                    # Um Content-Length sem corpo deixaria o servidor esperando até o prazo.
                    headers = {k: v for k, v in headers.items() if k.lower() not in _DO_CORPO}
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
        host, confiavel = (u.hostname or "").lower(), _confiavel(url)
        novos, seguros = [], None
        for linha in linhas:
            lido = _ler_set_cookie(linha)
            if lido is None:
                continue
            nome, valor, m = lido
            caminho = m.get("path") or ""
            if not caminho.startswith("/"):
                caminho = u.path.rsplit("/", 1)[0] or "/"
            c = {"name": nome, "value": valor, "path": caminho}
            dom, seguro, prefixo = m.get("domain"), "secure" in m, nome.lower()
            if dom and not dominio_cookie_ok(host, dom):
                log.warning("cookie %r de %s ignorado: Domain=%s não pertence a esse site", nome, host, dom[:100])
                continue
            # As regras abaixo são do navegador; o CDP grava sem conferir, então quem confere é o cliente.
            if seguro and not confiavel:
                log.warning("cookie %r de %s ignorado: Secure numa resposta sem https", nome, host)
                continue
            if (prefixo.startswith(("__secure-", "__host-")) and not seguro
                    or prefixo.startswith("__host-") and (dom or m.get("path") != "/")):
                log.warning("cookie %r de %s ignorado: não cumpre o que o prefixo do nome exige", nome, host)
                continue
            if "partitioned" in m and not seguro:
                log.warning("cookie %r de %s ignorado: Partitioned sem Secure", nome, host)
                continue
            if not confiavel:  # http não troca um cookie Secure já gravado pelo https
                if seguros is None:
                    https = urllib.parse.urlunsplit(("https", u.netloc, "/", "", ""))
                    seguros = {k["name"] for k in self.cookies() if k.get("secure")
                               and cookie_vale({**k, "path": "/"}, https)}
                if nome in seguros:
                    log.warning("cookie %r de %s ignorado: já existe um Secure com esse nome", nome, host)
                    continue
            if dom:
                c["domain"] = "." + dom.lower().lstrip(".")
            elif u.scheme == "https" and not seguro:
                c["domain"] = f"[{host}]" if ":" in host else host  # com "url" https, o Chrome marcaria Secure sozinho
            else:
                c["url"] = f"{u.scheme}://{u.netloc}"
            if seguro:
                c["secure"] = True
            if "httponly" in m:
                c["httpOnly"] = True
            if (m.get("samesite") or "").lower() in ("strict", "lax", "none"):
                c["sameSite"] = m["samesite"].capitalize()
            if "partitioned" in m:
                c["partitionKey"] = {"topLevelSite": _site(url), "hasCrossSiteAncestor": False}
            exp = None
            if re.fullmatch(r"-?\d+", m.get("max-age") or "", re.A):
                seg = m["max-age"]
                exp = 0 if seg.startswith("-") else time.time() + int(seg[:10])  # o Chrome corta em 400 dias
            elif m.get("expires"):
                exp = _data_cookie(m["expires"])
            if exp is not None:
                c["expires"] = max(exp, 0)  # negativo, para o Chrome, é "sem validade", e o cookie não seria apagado
            novos.append(c)
        if novos:
            ctx = self._contexto_id()
            p = {"browserContextId": ctx} if ctx else {}
            try:
                self._conn().send("Storage.setCookies", {"cookies": novos, **p})
            except CDPError:
                # Um cookie que o Chrome não aceita (com mais de 4096 bytes, por exemplo) derruba a lista inteira.
                for c in novos:
                    try:
                        self._conn().send("Storage.setCookies", {"cookies": [c], **p})
                    except CDPError as e:
                        if self._conn()._closed:
                            raise
                        log.warning("cookie %r de %s recusado pelo navegador: %s", c["name"], host, e)

    # ---- baixar -------------------------------------------------------------------------------------------
    def download(self, url, destino=".", nome=None, retry=3, timeout=None, sobrescrever=False, bloco=1 << 16):
        """Baixa para a pasta `destino` (criada se faltar). Se a conexão cair, tenta de novo continuando de onde
        parou quando o servidor aceita (Range). Nome: o do Content-Disposition, o da URL, ou `nome`.
        Não sobrescreve: se já existe, vira 'arquivo (1).pdf'. Devolve o caminho do arquivo."""
        os.makedirs(destino, exist_ok=True)
        parcial = os.path.join(destino, f".vigia-{uuid.uuid4().hex}.parcial")
        try:
            return self._baixar(url, destino, nome, retry, timeout, sobrescrever, bloco, parcial)
        finally:
            _apagar(parcial)  # já virou o arquivo final, ou algo falhou

    def _baixar(self, url, destino, nome, retry, timeout, sobrescrever, bloco, parcial):
        feito, final, ultimo_erro = 0, None, None
        versao, tamanho, codificado = None, None, ""
        for tentativa in range(retry + 1):
            # identity: o arquivo é gravado como chega, então não pode vir comprimido.
            hdr = {"Accept-Encoding": "identity"}
            if feito:
                hdr["Range"] = f"bytes={feito}-"
                if versao:
                    hdr["If-Range"] = versao  # se o arquivo mudou no servidor, ele manda o novo inteiro
            try:
                resp, status, url_final, _ = self.request("GET", url, headers=hdr, timeout=timeout, _stream=True)
                try:
                    if status >= 400:
                        if status == 416 and feito:
                            m = re.search(r"/(\d+)$", resp.headers.get("Content-Range", ""))
                            if not m or int(m.group(1)) == feito:
                                break  # já temos tudo
                            feito = 0
                            raise ConnectionError("o arquivo mudou no servidor durante o download")
                        raise ErroHTTP(Resposta(status, resp.headers, b"", url_final))
                    if feito and status != 206:
                        feito = 0  # o servidor ignorou o Range, ou o arquivo mudou: recomeça
                    if feito:
                        m = re.match(r"bytes (\d+)-\d+/(\d+|\*)", resp.headers.get("Content-Range", ""))
                        if m and (int(m.group(1)) != feito or tamanho and m.group(2) not in ("*", tamanho)):
                            feito = 0
                            raise ConnectionError("o arquivo mudou no servidor durante o download")
                    else:
                        etag = resp.headers.get("ETag") or ""
                        versao = etag if etag.startswith('"') else resp.headers.get("Last-Modified")
                        tamanho = resp.headers.get("Content-Length")
                        codificado = (resp.headers.get("Content-Encoding") or "").strip().lower()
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
                    raise
                ultimo_erro = e
            except (OSError, http.client.HTTPException) as e:  # HTTPException: corte no meio de uma resposta em blocos
                ultimo_erro = e
                if tentativa == retry:
                    raise
            time.sleep(min(2 ** tentativa * 0.5, 8))
        else:
            raise ultimo_erro
        if codificado in ("gzip", "x-gzip") and not final.lower().endswith((".gz", ".tgz", ".svgz")):
            _abrir_gzip(parcial)  # o servidor comprimiu mesmo sem ninguém pedir
        caminho = _livre(os.path.join(destino, final), sobrescrever)
        try:
            os.replace(parcial, caminho)
        except OSError:
            if not sobrescrever:
                _apagar(caminho)  # o lugar que _livre reservou
            raise
        return caminho


def _descomprimir(dados, headers):
    if not dados:  # HEAD, 204 e 304 anunciam a compressão sem mandar corpo
        return dados
    for enc in reversed((headers.get("Content-Encoding") or "").lower().split(",")):
        enc = enc.strip()
        if enc in ("gzip", "x-gzip"):
            dados = gzip.decompress(dados)
        elif enc == "deflate":
            try:
                dados = zlib.decompress(dados)
            except zlib.error:
                dados = zlib.decompress(dados, -zlib.MAX_WBITS)
        elif enc not in ("", "identity"):
            break  # br, zstd: só vêm se alguém os pediu nos cabeçalhos; ficam como chegaram
    return dados


def _abrir_gzip(caminho):
    """Troca o arquivo pelo conteúdo descomprimido, sem pôr tudo na memória. Se não for gzip, fica como está."""
    aberto = caminho + ".aberto"
    try:
        with gzip.open(caminho, "rb") as de, open(aberto, "wb") as para:
            shutil.copyfileobj(de, para)
        os.replace(aberto, caminho)
    except (gzip.BadGzipFile, EOFError, zlib.error):
        pass
    finally:
        _apagar(aberto)


def _nome_do_arquivo(headers, url):
    cd = _utf8(headers.get("Content-Disposition") or "")
    nome = None
    m = re.search(r"filename\*\s*=\s*([^']*)'[^']*'([^;]+)", cd, re.I)
    if m:
        try:
            nome = urllib.parse.unquote(m.group(2).strip(' "'), encoding=m.group(1).strip() or "utf-8")
        except LookupError:
            nome = urllib.parse.unquote(m.group(2).strip(' "'))
    if not nome:
        m = re.search(r'filename\s*=\s*(?:"((?:[^"\\]|\\.)*)"|([^";]+))', cd, re.I)
        if m:
            nome = re.sub(r'\\(["\\])', r"\1", m.group(1)) if m.group(1) is not None else m.group(2)
    if not nome:
        nome = urllib.parse.unquote(urllib.parse.urlsplit(url).path.rsplit("/", 1)[-1]) or "download"
    nome = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "_", os.path.basename(nome)).strip(". ") or "download"
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", nome, re.I):
        nome = "_" + nome  # nomes de dispositivo do Windows
    # O limite dos sistemas de arquivos é em bytes (255), e a extensão precisa sobrar. Há folga para o " (1)".
    base, ext = os.path.splitext(nome)
    if len(ext.encode()) > 20:
        base, ext = nome, ""
    base = base.encode("utf-8", "replace")[:200 - len(ext.encode())].decode("utf-8", "ignore").rstrip(". ")
    return base + ext


def _livre(caminho, sobrescrever):
    """Um caminho livre, já reservado com um arquivo vazio: dois downloads simultâneos não disputam o nome."""
    if sobrescrever:
        return caminho
    base, ext = os.path.splitext(caminho)
    i = 0
    while True:
        tentativa = f"{base} ({i}){ext}" if i else caminho
        if not os.path.exists(tentativa):
            try:
                os.close(os.open(tentativa, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return tentativa
            except FileExistsError:
                pass
        i += 1


def _apagar(p):
    try:
        os.remove(p)
    except OSError:
        pass
