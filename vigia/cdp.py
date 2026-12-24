"""Conexão mínima com o Chrome pelo DevTools Protocol (CDP), sem chromedriver."""
import itertools
import json
import logging
import queue
import threading
from concurrent.futures import Future, ThreadPoolExecutor

import websocket  # pacote websocket-client

log = logging.getLogger("vigia.cdp")

# Eventos cujo tratamento pode demorar (o código do usuário roda neles). Vão para um grupo de
# threads, para que um handler lento não atrase os outros eventos nem as outras requisições.
EVENTOS_PARALELOS = {"Fetch.requestPaused", "Fetch.authRequired", "Runtime.bindingCalled"}


class CDPError(Exception):
    pass


class Connection:
    """Um websocket para o navegador inteiro. Cada aba é uma 'sessão' dentro dele
    (Target.attachToTarget com flatten=True), então um único socket serve tudo."""

    def __init__(self, ws_url, timeout=30, workers=16):
        self.ws = websocket.create_connection(ws_url, suppress_origin=True,
                                              http_no_proxy=["127.0.0.1", "localhost"],
                                              enable_multithread=True)
        self.timeout = timeout
        self._ids = itertools.count(1)
        self._pending = {}
        self._listeners = []          # (method, session_id, callback)
        self._lock = threading.Lock()
        self._closed = False
        self._events = queue.Queue()
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="vigia-evento")
        self._reader = threading.Thread(target=self._read_loop, daemon=True, name="vigia-leitor")
        self._reader.start()
        self._dispatcher = threading.Thread(target=self._dispatch_loop, daemon=True, name="vigia-eventos")
        self._dispatcher.start()

    # -- envio/recebimento -------------------------------------------------
    def send(self, method, params=None, session_id=None, timeout=None):
        fut = self.send_async(method, params, session_id)
        t = timeout if timeout is not None else self.timeout
        try:
            return fut.result(t)
        except TimeoutError:
            raise TimeoutError(f"o Chrome não respondeu {method} em {t}s") from None
        finally:
            with self._lock:
                for k, f in list(self._pending.items()):
                    if f is fut:
                        del self._pending[k]

    def send_async(self, method, params=None, session_id=None):
        if self._closed:
            raise CDPError("conexão com o navegador fechada")
        mid = next(self._ids)
        fut = Future()
        with self._lock:
            self._pending[mid] = fut
        msg = {"id": mid, "method": method, "params": params or {}}
        if session_id:
            msg["sessionId"] = session_id
        try:
            self.ws.send(json.dumps(msg))
        except Exception as e:  # não deixa o Future pendurado para sempre
            with self._lock:
                self._pending.pop(mid, None)
            raise CDPError(f"não deu para enviar {method}: {e}") from e
        return fut

    def _handle_raw(self, raw):
        """Trata uma mensagem do Chrome. Uma mensagem inválida é ignorada (com aviso no log)."""
        try:
            msg = json.loads(raw)
        except (ValueError, TypeError) as e:
            log.warning("mensagem inválida do Chrome ignorada: %s", e)
            return
        if not isinstance(msg, dict):
            return
        if "id" in msg:
            with self._lock:
                fut = self._pending.pop(msg["id"], None)
            if fut and not fut.done():
                if "error" in msg:
                    err = msg["error"] if isinstance(msg["error"], dict) else {"message": str(msg["error"])}
                    fut.set_exception(CDPError(f"{err.get('message')} ({err.get('data', '')})"))
                else:
                    fut.set_result(msg.get("result", {}))
        else:
            self._events.put(msg)

    def _read_loop(self):
        while not self._closed:
            try:
                raw = self.ws.recv()
            except Exception:
                break
            if raw:
                self._handle_raw(raw)
        self._closed = True
        self._events.put(None)
        with self._lock:
            pend, self._pending = list(self._pending.values()), {}
        for fut in pend:
            if not fut.done():
                fut.set_exception(CDPError("conexão com o navegador fechada"))

    def _chamar(self, method, cb, params, todos=False):
        try:
            cb(method, params) if todos else cb(params)
        except Exception as e:  # um erro num ouvinte não derruba os outros
            log.warning("erro ao tratar %s: %s", method, e)

    def _dispatch_loop(self):
        while True:
            msg = self._events.get()
            if msg is None:
                return
            method, sid, params = msg.get("method"), msg.get("sessionId"), msg.get("params", {})
            for m, s, cb in list(self._listeners):
                if (m == method or m == "*") and (s is None or s == sid):
                    if method in EVENTOS_PARALELOS:
                        try:
                            self._pool.submit(self._chamar, method, cb, params, m == "*")
                        except RuntimeError:  # o grupo de threads já foi fechado
                            pass
                    else:
                        self._chamar(method, cb, params, m == "*")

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

    def off_session(self, session_id):
        """Remove todos os ouvintes de uma aba (chamado ao fechar a aba)."""
        self._listeners = [l for l in self._listeners if l[1] != session_id]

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
        self._pool.shutdown(wait=False)

