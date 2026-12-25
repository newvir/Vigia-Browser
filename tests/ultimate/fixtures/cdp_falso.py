"""Um "Chrome" falso que fala CDP por websocket e se comporta mal de propósito.

    srv = CDPFalso()
    srv.regra("Lento.nunca", "nunca")            # nunca responde
    srv.regra("Lento.atrasado", "atrasar", 2.0)  # responde depois de 2 s
    srv.regra("Dup.x", "duplicar")               # manda a resposta duas vezes
    srv.regra("Id.errado", "id_errado")          # responde com um id que ninguém pediu
    srv.regra("Ordem.a", "segurar")              # guarda a resposta até soltar_segurados()
    srv.regra("Cai.agora", "desconectar")        # derruba o websocket
    conn = vigia.cdp.Connection(srv.url, timeout=1)

Sem regra, responde {"ok": true, "metodo": ..., "id": ...} na hora. Só a biblioteca padrão.
"""
import base64
import hashlib
import json
import socket
import struct
import threading
import time

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


class _Cliente:
    def __init__(self, sock, dono):
        self.sock, self.dono = sock, dono
        self.lock = threading.Lock()
        self.vivo = True

    def enviar(self, obj):
        dados = json.dumps(obj).encode()
        n = len(dados)
        if n < 126:
            cab = struct.pack("!BB", 0x81, n)
        elif n < 65536:
            cab = struct.pack("!BBH", 0x81, 126, n)
        else:
            cab = struct.pack("!BBQ", 0x81, 127, n)
        with self.lock:
            if self.vivo:
                try:
                    self.sock.sendall(cab + dados)
                except OSError:
                    self.vivo = False

    def ler_quadro(self):
        def ler(n):
            b = b""
            while len(b) < n:
                p = self.sock.recv(n - len(b))
                if not p:
                    raise ConnectionError
                b += p
            return b
        b1, b2 = ler(2)
        op, tam = b1 & 0x0F, b2 & 0x7F
        if tam == 126:
            tam = struct.unpack("!H", ler(2))[0]
        elif tam == 127:
            tam = struct.unpack("!Q", ler(8))[0]
        mascara = ler(4) if b2 & 0x80 else None
        dados = ler(tam)
        if mascara:
            dados = bytes(c ^ mascara[i % 4] for i, c in enumerate(dados))
        return op, dados

    def fechar(self):
        self.vivo = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


class CDPFalso:
    def __init__(self):
        self.regras = {}
        self.recebidos = []
        self.segurados = []
        self.clientes = []
        self._srv = socket.socket()
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(16)
        self.porta = self._srv.getsockname()[1]
        self.url = f"ws://127.0.0.1:{self.porta}/devtools/browser/falso"
        threading.Thread(target=self._aceitar, daemon=True, name="cdp-falso").start()

    def regra(self, metodo, acao, valor=None):
        self.regras[metodo] = (acao, valor)

    def evento(self, metodo, params=None, session_id=None):
        """Manda um evento para todos os clientes."""
        msg = {"method": metodo, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        for c in list(self.clientes):
            c.enviar(msg)

    def soltar_segurados(self, ordem_inversa=True):
        itens, self.segurados = self.segurados, []
        for c, resp in (reversed(itens) if ordem_inversa else itens):
            c.enviar(resp)
        return len(itens)

    def _aceitar(self):
        while True:
            try:
                s, _ = self._srv.accept()
            except OSError:
                return
            threading.Thread(target=self._atender, args=(s,), daemon=True).start()

    def _atender(self, s):
        req = b""
        while b"\r\n\r\n" not in req:
            p = s.recv(4096)
            if not p:
                s.close()
                return
            req += p
        chave = ""
        for linha in req.decode("latin-1").split("\r\n"):
            if linha.lower().startswith("sec-websocket-key:"):
                chave = linha.split(":", 1)[1].strip()
        aceite = base64.b64encode(hashlib.sha1((chave + GUID).encode()).digest()).decode()
        s.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Accept: {aceite}\r\n\r\n").encode())
        c = _Cliente(s, self)
        self.clientes.append(c)
        try:
            while True:
                op, dados = c.ler_quadro()
                if op == 8:
                    break
                if op != 1:
                    continue
                msg = json.loads(dados)
                self.recebidos.append(msg)
                self._responder(c, msg)
        except (ConnectionError, OSError, ValueError):
            pass
        finally:
            c.fechar()
            if c in self.clientes:
                self.clientes.remove(c)

    def _responder(self, c, msg):
        acao, valor = self.regras.get(msg.get("method"), ("normal", None))
        resp = {"id": msg["id"], "result": {"ok": True, "metodo": msg.get("method"), "id": msg["id"]}}
        if msg.get("sessionId"):
            resp["sessionId"] = msg["sessionId"]
        if acao == "normal":
            c.enviar(resp)
        elif acao == "nunca":
            pass
        elif acao == "atrasar":
            threading.Timer(valor, c.enviar, args=(resp,)).start()
        elif acao == "duplicar":
            c.enviar(resp)
            c.enviar(resp)
        elif acao == "id_errado":
            c.enviar(dict(resp, id=msg["id"] + 1_000_000))
        elif acao == "erro":
            c.enviar({"id": msg["id"], "error": {"code": -32000, "message": valor or "erro simulado"}})
        elif acao == "segurar":
            self.segurados.append((c, resp))
        elif acao == "lixo":
            with c.lock:
                c.sock.sendall(struct.pack("!BB", 0x81, 5) + b"{lixo")
            c.enviar(resp)
        elif acao == "desconectar":
            time.sleep(valor or 0)
            c.fechar()

    def fechar(self):
        for c in list(self.clientes):
            c.fechar()
        self._srv.close()
