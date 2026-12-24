"""Conexão mínima com o Chrome pelo DevTools Protocol (CDP), sem chromedriver."""
import itertools
import json
import queue
import threading
from concurrent.futures import Future

import websocket  # pacote websocket-client


class CDPError(Exception):
    pass


class Connection:
    """Um websocket para o navegador inteiro. Cada aba é uma 'sessão' dentro dele
    (Target.attachToTarget com flatten=True), então um único socket serve tudo."""

    def __init__(self, ws_url, timeout=30):
        self.ws = websocket.create_connection(ws_url, suppress_origin=True,
                                              http_no_proxy=["127.0.0.1", "localhost"],
                                              enable_multithread=True)
        self.timeout = timeout
        self._ids = itertools.count(1)
        self._pending = {}
        self._listeners = []          # (method, session_id, callback)
        self._lock = threading.Lock()
        self._closed = False
        # Eventos vão para uma fila tratada por outra thread: assim quem recebe um evento
        # (ex.: interceptar uma requisição) pode mandar comandos sem travar a leitura.
        self._events = queue.Queue()
        self._reader = threading.Thread(target=self._read_loop, daemon=True)
        self._reader.start()
        self._dispatcher = threading.Thread(target=self._dispatch_loop, daemon=True)
        self._dispatcher.start()

    # -- envio/recebimento -------------------------------------------------
    def send(self, method, params=None, session_id=None, timeout=None):
        fut = self.send_async(method, params, session_id)
        res = fut.result(timeout if timeout is not None else self.timeout)
        return res

    def send_async(self, method, params=None, session_id=None):
        mid = next(self._ids)
        fut = Future()
        with self._lock:
            self._pending[mid] = fut
        msg = {"id": mid, "method": method, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        self.ws.send(json.dumps(msg))
        return fut

    def _read_loop(self):
        while not self._closed:
            try:
                raw = self.ws.recv()
            except Exception:
                break
            if not raw:
                continue
            msg = json.loads(raw)
            if "id" in msg:
                with self._lock:
                    fut = self._pending.pop(msg["id"], None)
                if fut:
                    if "error" in msg:
                        fut.set_exception(CDPError(f"{msg['error'].get('message')} ({msg['error'].get('data', '')})"))
                    else:
                        fut.set_result(msg.get("result", {}))
            else:
                self._events.put(msg)
        self._closed = True
        self._events.put(None)
        with self._lock:
            for fut in self._pending.values():
                if not fut.done():
                    fut.set_exception(CDPError("conexão com o navegador fechada"))
            self._pending.clear()

    def _dispatch_loop(self):
        while True:
            msg = self._events.get()
            if msg is None:
                return
            method, sid, params = msg.get("method"), msg.get("sessionId"), msg.get("params", {})
            for m, s, cb in list(self._listeners):
                if (m == method or m == "*") and (s is None or s == sid):
                    try:
                        cb(params) if m != "*" else cb(method, params)
                    except Exception as e:  # um erro num ouvinte não derruba os outros
                        import sys
                        print(f"[vigia] erro ao tratar {method}: {e}", file=sys.stderr)

    # -- eventos -------------------------------------------------------------
    def on(self, method, callback, session_id=None):
        item = (method, session_id, callback)
        self._listeners.append(item)
        return item

    def off(self, item):
        try:
            self._listeners.remove(item)
        except ValueError:
            pass

    def wait_event(self, method, session_id=None, timeout=30, predicate=None, trigger=None):
        """Espera um evento. `trigger` roda depois de registrar o ouvinte (evita perder o evento)."""
        done = threading.Event()
        box = {}

        def cb(params):
            if predicate is None or predicate(params):
                box["p"] = params
                done.set()
        item = self.on(method, cb, session_id)
        try:
            if trigger:
                box["trigger_result"] = trigger()
            if not done.wait(timeout):
                raise TimeoutError(f"evento {method} não chegou em {timeout}s")
            return box.get("p"), box.get("trigger_result")
        finally:
            self.off(item)

    def close(self):
        self._closed = True
        try:
            self.ws.close()
        except Exception:
            pass
