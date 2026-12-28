"""Proxy HTTP local com senha, para testes. Qualquer host pedido vai para 127.0.0.1 na mesma porta, então
'http://site-a.test:PORTA/' e 'http://site-b.test:PORTA/' chegam ao servidor de teste como origens diferentes.

    p = ProxySenha("ana", "s3gr3do")
    nav = Navegador(proxy=f"http://ana:s3gr3do@127.0.0.1:{p.porta}")
    ...
    p.pedidos    # [(metodo, url, tinha_senha_certa)]
    p.recusas    # quantas vezes respondeu 407
"""
import base64
import http.client
import http.server
import threading
import urllib.parse


class ProxySenha:
    def __init__(self, usuario, senha):
        esperado = "Basic " + base64.b64encode(f"{usuario}:{senha}".encode()).decode()
        dono = self
        self.pedidos, self.recusas = [], 0
        self._lock = threading.Lock()

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True

            def log_message(self, *a):
                pass

            def _tratar(self):
                ok = self.headers.get("Proxy-Authorization") == esperado
                with dono._lock:
                    dono.pedidos.append((self.command, self.path, ok))
                n = int(self.headers.get("Content-Length") or 0)
                corpo = self.rfile.read(n) if n else None
                if not ok:
                    with dono._lock:
                        dono.recusas += 1
                    b = b"senha do proxy"
                    self.send_response(407)
                    self.send_header("Proxy-Authenticate", 'Basic realm="proxy-teste"')
                    self.send_header("Content-Length", str(len(b)))
                    self.end_headers()
                    self.wfile.write(b)
                    return
                u = urllib.parse.urlsplit(self.path)
                c = http.client.HTTPConnection("127.0.0.1", u.port or 80, timeout=30)
                h = {k: v for k, v in self.headers.items() if k.lower() not in ("proxy-authorization", "proxy-connection")}
                c.request(self.command, u.path + (("?" + u.query) if u.query else ""), body=corpo, headers=h)
                r = c.getresponse()
                dados = r.read()
                self.send_response(r.status)
                for k, v in r.getheaders():
                    if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                        self.send_header(k, v)
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(dados)
                c.close()

            do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = _tratar

        class S(http.server.ThreadingHTTPServer):
            daemon_threads = True
            request_queue_size = 128

        self.srv = S(("127.0.0.1", 0), H)
        self.srv.handle_error = lambda *a: None
        self.porta = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True, name="proxy-senha").start()

    def zerar(self):
        with self._lock:
            self.pedidos.clear()
            self.recusas = 0

    def fechar(self):
        self.srv.shutdown()
        self.srv.server_close()
