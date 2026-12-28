"""Servidor HTTP local da suíte: páginas controladas e endpoints que falham de propósito.

Endpoints:
  /normal            resposta imediata
  /slow?s=30         responde depois de s segundos
  /never             aceita e nunca responde (até o servidor fechar)
  /partial           manda metade do corpo e para
  /random            atraso aleatório (0 a 2 s)
  /disconnect        fecha a conexão sem resposta
  /large?mb=50       corpo grande (com Range)
  /redirect?n=3&to=  cadeia de n redirecionamentos (to= destino final)
  /status/404        qualquer status
  /echo              devolve em JSON método, caminho, cabeçalhos e corpo
  /set-cookie?n=v    grava cookie (HttpOnly se httponly=1)
  /download/NOME?mb= arquivo para baixar, com Range e falha injetável (?falhar=N quebra as N primeiras)
  /upload            recebe multipart e devolve nome e tamanho
  /pagina/NOME       páginas de fixtures/pages/NOME.html
  /seq?i=            resposta pequena numerada (tempestade HTTP)
"""
import http.server
import json
import os
import random
import re
import socket
import threading
import time
import urllib.parse

AQUI = os.path.dirname(os.path.abspath(__file__))
PAGINAS = os.path.join(AQUI, "pages")


class Servidor:
    def __init__(self, host="127.0.0.1"):
        self.falhas = {}          # nome do download -> quantas tentativas ainda quebram
        self.contagem = {}        # caminho -> pedidos recebidos
        self.pedidos = []         # últimos pedidos (cabeçalhos), para os testes de segurança
        self._lock = threading.Lock()
        self._parar = threading.Event()
        dono = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True  # sem isso, cabeçalho e corpo em dois envios esperam o ACK atrasado (~40 ms)

            def log_message(self, *a):
                pass

            def handle_one_request(self):
                try:
                    super().handle_one_request()
                except (ConnectionError, socket.timeout, OSError):
                    self.close_connection = True

            def _enviar(self, corpo, tipo="text/html; charset=utf-8", status=200, extra=()):
                b = corpo.encode() if isinstance(corpo, str) else corpo
                self.send_response(status)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(b)))
                for k, v in extra:
                    self.send_header(k, v)
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(b)

            def _registrar(self):
                u = urllib.parse.urlsplit(self.path)
                with dono._lock:
                    dono.contagem[u.path] = dono.contagem.get(u.path, 0) + 1
                    dono.pedidos.append({"metodo": self.command, "caminho": self.path, "porta": dono.porta,
                                         "headers": {k.lower(): v for k, v in self.headers.items()}})
                    del dono.pedidos[:-300]  # só os últimos: o servidor roda no mesmo processo que mede a memória
                return u.path, dict(urllib.parse.parse_qsl(u.query))

            def do_HEAD(self):
                self.do_GET()

            def do_POST(self):
                self.do_GET()

            def do_PUT(self):
                self.do_GET()

            def do_PATCH(self):
                self.do_GET()

            def do_DELETE(self):
                self.do_GET()

            def do_GET(self):  # noqa: C901
                caminho, q = self._registrar()
                n = int(self.headers.get("Content-Length") or 0)
                corpo = self.rfile.read(n) if n else b""
                if caminho in ("/", "/normal"):
                    return self._enviar("<title>normal</title><p>ok</p>")
                if caminho == "/seq":
                    return self._enviar(json.dumps({"i": q.get("i")}), "application/json")
                if caminho == "/slow":
                    if dono._parar.wait(float(q.get("s", 30))):
                        return
                    return self._enviar("<title>lento</title>lento")
                if caminho == "/never":
                    dono._parar.wait()
                    return
                if caminho == "/partial":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", "1000")
                    self.end_headers()
                    self.wfile.write(b"x" * 500)
                    self.wfile.flush()
                    dono._parar.wait(float(q.get("s", 60)))
                    return
                if caminho == "/random":
                    time.sleep(random.random() * 2)
                    return self._enviar("<title>aleatorio</title>ok")
                if caminho == "/disconnect":
                    self.close_connection = True
                    try:
                        self.connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return
                if caminho == "/large":
                    tam = int(float(q.get("mb", 50)) * 2**20)
                    return self._corpo_grande(tam, "grande.bin")
                if caminho == "/redirect":
                    restam = int(q.get("n", 1))
                    destino = q.get("to") or "/echo"
                    codigo = int(q.get("code", 302))
                    if restam > 1:
                        q2 = dict(q, n=str(restam - 1))
                        destino = "/redirect?" + urllib.parse.urlencode(q2)
                    self.send_response(codigo)
                    self.send_header("Location", destino)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                m = re.fullmatch(r"/status/(\d{3})", caminho)
                if m:
                    return self._enviar(f"<title>{m.group(1)}</title>status {m.group(1)}", status=int(m.group(1)))
                if caminho == "/echo":
                    return self._enviar(json.dumps({"metodo": self.command, "caminho": self.path,
                                                    "headers": {k.lower(): v for k, v in self.headers.items()},
                                                    "corpo": corpo.decode("utf-8", "replace")}), "application/json")
                if caminho == "/set-cookie":
                    extra = []
                    for k, v in q.items():
                        if k in ("httponly", "path"):
                            continue
                        extra.append(("Set-Cookie", f"{k}={v}; Path=/" + ("; HttpOnly" if q.get("httponly") else "")))
                    return self._enviar("<title>cookie</title>ok", extra=extra)
                if caminho.startswith("/download/"):
                    nome = caminho.split("/", 2)[2] or "arquivo.bin"
                    tam = int(float(q.get("mb", 1)) * 2**20)
                    if "falhar" in q:
                        with dono._lock:
                            dono.falhas.setdefault(nome, int(q["falhar"]))
                    return self._corpo_grande(tam, nome, anexo=True)
                if caminho == "/upload":
                    return self._enviar(json.dumps({"tamanho": len(corpo),
                                                    "tipo": self.headers.get("Content-Type", "")}), "application/json")
                if caminho.startswith("/pagina/"):
                    nome = os.path.basename(caminho[8:]) or "index"
                    arq = os.path.join(PAGINAS, nome + ".html")
                    if os.path.exists(arq):
                        with open(arq, "rb") as f:
                            return self._enviar(f.read())
                return self._enviar("<title>404</title>nada", status=404)

            def _corpo_grande(self, tam, nome, anexo=False):
                rng = self.headers.get("Range")
                ini = 0
                if rng:
                    ini = int(re.match(r"bytes=(\d+)-", rng).group(1))
                quebrar = False
                with dono._lock:
                    if dono.falhas.get(nome, 0) > 0:
                        dono.falhas[nome] -= 1
                        quebrar = True
                self.send_response(206 if rng else 200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", str(tam - ini))
                if rng:
                    self.send_header("Content-Range", f"bytes {ini}-{tam - 1}/{tam}")
                if anexo:
                    self.send_header("Content-Disposition", f'attachment; filename="{nome}"')
                self.end_headers()
                if self.command == "HEAD":
                    return
                bloco = bytes(range(256)) * 256  # 64 KB, conteúdo previsível: byte i vale i % 256
                pos = ini
                limite = ini + (tam - ini) // 3 if quebrar else tam
                try:
                    while pos < limite:
                        off = pos % len(bloco)
                        parte = bloco[off:off + min(len(bloco) - off, limite - pos)]
                        self.wfile.write(parte)
                        pos += len(parte)
                    if quebrar:
                        self.wfile.flush()
                        self.close_connection = True
                        self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    self.close_connection = True

        class Srv(http.server.ThreadingHTTPServer):
            request_queue_size = 1024  # o padrão (5) recusa conexões quando o Chrome abre muitas de uma vez
        self.srv = Srv((host, 0), H)
        self.srv.daemon_threads = True
        self.srv.handle_error = lambda *x: None
        self.porta = self.srv.server_address[1]
        self.url = f"http://{host}:{self.porta}"
        threading.Thread(target=self.srv.serve_forever, daemon=True, name="servidor-suite").start()

    def zerar(self):
        with self._lock:
            self.contagem.clear()
            self.pedidos.clear()
            self.falhas.clear()

    def fechar(self):
        self._parar.set()
        self.srv.shutdown()
        self.srv.server_close()


def conteudo_esperado(tam, ini=0):
    """Os bytes que /large e /download mandam (para conferir arquivos baixados)."""
    return bytes((ini + i) % 256 for i in range(tam))
