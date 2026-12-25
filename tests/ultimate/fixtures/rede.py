"""Rede ruim de mentira: um repasse TCP entre o cliente e o servidor local que atrasa, oscila, perde e cai.

    r = RedeRuim(destino_porta)
    r.latencia_ms, r.oscilacao_ms = 500, 0      # 500 ms em cada sentido, por bloco
    r.perda = 0.05                               # 5% das conexões caem no meio
    r.fora_do_ar = True                          # recusa conexões novas e derruba as abertas
    url = r.url + "/normal"

TCP não perde pacote de verdade (o kernel reenvia); a "perda" aqui é a conexão que cai no meio, que é o que o
cliente enxerga. Para perda de pacotes dentro do Chrome, use Network.emulateNetworkConditions(packetLoss=...).
"""
import random
import socket
import threading
import time


class RedeRuim:
    def __init__(self, destino_porta, destino_host="127.0.0.1"):
        self.destino = (destino_host, destino_porta)
        self.latencia_ms = 0
        self.oscilacao_ms = 0
        self.perda = 0.0
        self.fora_do_ar = False
        self.conexoes = 0
        self.derrubadas = 0
        self._abertas = set()
        self._lock = threading.Lock()
        self._srv = socket.socket()
        self._srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._srv.bind(("127.0.0.1", 0))
        self._srv.listen(256)
        self.porta = self._srv.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.porta}"
        threading.Thread(target=self._aceitar, daemon=True, name="rede-ruim").start()

    def cair(self, segundos):
        """Fica fora do ar por alguns segundos e volta sozinha."""
        self.fora_do_ar = True
        self._derrubar_todas()
        threading.Timer(segundos, lambda: setattr(self, "fora_do_ar", False)).start()

    def _derrubar_todas(self):
        with self._lock:
            socks = list(self._abertas)
        for s in socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def _atraso(self):
        if not self.latencia_ms and not self.oscilacao_ms:
            return
        time.sleep((self.latencia_ms + random.uniform(0, self.oscilacao_ms)) / 1000)

    def _aceitar(self):
        while True:
            try:
                c, _ = self._srv.accept()
            except OSError:
                return
            if self.fora_do_ar:
                c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")
                c.close()  # RST: "conexão recusada" do ponto de vista do cliente
                continue
            self.conexoes += 1
            threading.Thread(target=self._repassar, args=(c,), daemon=True).start()

    def _repassar(self, c):
        try:
            d = socket.create_connection(self.destino, timeout=10)
        except OSError:
            c.close()
            return
        cair = random.random() < self.perda
        with self._lock:
            self._abertas.update((c, d))

        def bombear(a, b, sentido):
            enviados = 0
            try:
                while True:
                    dados = a.recv(16384)
                    if not dados:
                        break
                    self._atraso()
                    if self.fora_do_ar:
                        break
                    if cair and sentido == "volta" and enviados > 0:
                        self.derrubadas += 1
                        break
                    b.sendall(dados)
                    enviados += len(dados)
            except OSError:
                pass
            for s in (a, b):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        t = threading.Thread(target=bombear, args=(c, d, "ida"), daemon=True)
        t.start()
        bombear(d, c, "volta")
        t.join(1)
        with self._lock:
            self._abertas.discard(c)
            self._abertas.discard(d)
        c.close()
        d.close()

    def fechar(self):
        self._srv.close()
        self._derrubar_todas()
