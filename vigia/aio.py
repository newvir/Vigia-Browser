"""Versão assíncrona (asyncio) do vigia.

    import asyncio
    from vigia.aio import iniciar
    from vigia import By

    async def main():
        async with await iniciar() as nav:
            await nav.get("https://example.com")
            h1 = await nav.find_element(By.CSS_SELECTOR, "h1")
            print(await h1.text, await nav.title)
            abas = [await nav.new_incognito_tab() for _ in range(3)]
            await asyncio.gather(*(a.get(u) for a, u in zip(abas, urls)))   # 3 abas carregando juntas

    asyncio.run(main())

    async with nav.expect_navigation() as navegacao:      # e também expect_page(), da aba atual ou de um contexto
        await nav.get_by_role("link", name="Entrar").click()

Como funciona: cada chamada roda numa thread do vigia, por cima da mesma conexão CDP (que já aceita comandos de
várias threads ao mesmo tempo). Métodos e propriedades viram "awaitables"; nav.http e os localizadores são montados
na hora (`await nav.http.get(url)`). Os callbacks de route/on_request/on_response/on_page/expose_function podem ser
funções normais (rodam numa thread, com os objetos síncronos) ou `async def` (rodam no seu loop: `await req.abort()`).
Cancelar uma tarefa solta o loop na hora, mas o comando que já estava na thread vai até o fim ou até o timeout dele.
"""
import asyncio
import collections
from concurrent import futures
import functools
import inspect
import logging
import os
import threading

from . import localizador as _l
from . import navegador as _n
from . import recursos as _r

log = logging.getLogger("vigia")

_ENVOLVER = (_n.Navegador, _n.Tab, _n.Element, _n.Frame, _r.ShadowRoot, _r.Mouse, _r.Teclado, _r.Requisicao,
             _l.Locator, _l.FrameLocator, _l._Expect)
_TARDIOS = ("Contexto", "SessaoHTTP", "Resposta")   # carregados só quando usados
# Montar localizadores não fala com o Chrome: fica síncrono (nav.get_by_role(...) sem await).
_CONSTRUTORES = {"locator", "get_by_role", "get_by_text", "get_by_label", "get_by_placeholder", "get_by_alt_text",
                 "get_by_title", "get_by_test_id", "frame_locator", "filter", "nth", "first", "last", "or_", "and_",
                 "not_"}


class _Threads:
    """As threads onde as chamadas rodam. O executor padrão do asyncio não serve: ele tem só CPUs + 4 threads, então
    meia dúzia de esperas prendia todas as outras chamadas (até o clique que elas esperavam), e o asyncio.run() só
    voltava quando a última thread terminasse, mesmo com a tarefa cancelada. Aqui uma thread nasce quando nenhuma
    está livre, sai depois de um tempo parada e não segura o fim do programa (daemon)."""

    def __init__(self, maximo=256, ocioso=10):
        self.maximo, self.ocioso = maximo, ocioso
        self._zerar()

    def _zerar(self):
        self._pid = os.getpid()
        self._cv = threading.Condition()
        self._fila = collections.deque()
        self._livres = self._total = 0

    def enviar(self, fn):
        if self._pid != os.getpid():  # filho de os.fork(): as threads ficaram no pai
            self._zerar()
        fut = futures.Future()
        with self._cv:
            self._fila.append((fut, fn))
            if self._livres >= len(self._fila) or self._total >= self.maximo:
                self._cv.notify()
            else:
                try:
                    threading.Thread(target=self._trabalhar, daemon=True, name="vigia-aio").start()
                    self._total += 1
                except RuntimeError:  # o sistema não deixa criar mais threads: espera uma das que existem
                    if not self._total:
                        self._fila.pop()
                        raise
        return fut

    def _proximo(self):
        with self._cv:
            self._livres += 1
            try:
                while not self._fila:
                    if not self._cv.wait(self.ocioso) and not self._fila:
                        self._total -= 1
                        return None
                return self._fila.popleft()
            finally:
                self._livres -= 1

    def _trabalhar(self):
        while True:
            item = self._proximo()
            if item is None:
                return
            fut, fn = item
            if fut.set_running_or_notify_cancel():  # cancelada antes de começar: nem roda
                try:
                    fut.set_result(fn())
                except BaseException as e:  # noqa: BLE001  (quem espera com await recebe o erro)
                    fut.set_exception(e)
            del item, fut, fn  # não segura o resultado enquanto espera a próxima


_THREADS = _Threads()


def _nosso(v):
    return isinstance(v, _ENVOLVER) or type(v).__name__ in _TARDIOS and type(v).__module__.startswith("vigia.")


def _envolver(v):
    if _nosso(v):
        return Async(v)
    if isinstance(v, list) and v and all(_nosso(x) for x in v):
        return [Async(x) for x in v]
    return v


def _desembrulhar(a):
    return a._obj if isinstance(a, Async) else a


async def _rodar(fn, *args, **kw):
    args = [_desembrulhar(a) for a in args]
    kw = {k: _desembrulhar(v) for k, v in kw.items()}
    return _envolver(await asyncio.wrap_future(_THREADS.enviar(functools.partial(fn, *args, **kw))))


def _assincrona(fn):
    """É um callback async def (ou partial dele, ou objeto com __call__ async)?"""
    if isinstance(fn, (Async, type)) or not callable(fn):
        return False
    return inspect.iscoroutinefunction(fn) or inspect.iscoroutinefunction(getattr(fn, "__call__", None))


def _ponte(fn, esperar):
    """Transforma um callback async def na função normal que o núcleo chama de uma thread: o callback roda no loop
    de quem o registrou. esperar=False (on_request, on_response, on_page): a thread de eventos não espera o fim."""
    loop = asyncio.get_running_loop()

    def avisar(fut):
        if not fut.cancelled() and fut.exception() is not None:
            log.warning("erro no callback %s: %s", getattr(fn, "__name__", fn), fut.exception())

    def chamar(*args):
        co = fn(*[_envolver(a) for a in args])
        try:
            fut = asyncio.run_coroutine_threadsafe(co, loop)
        except RuntimeError:  # o loop já fechou
            co.close()
            raise
        if not esperar:
            fut.add_done_callback(avisar)
            return None
        parado = 0
        while not futures.wait([fut], timeout=0.5).done:
            parado = 0 if loop.is_running() else parado + 1
            if loop.is_closed() or parado > 10:  # ninguém mais vai rodar o callback: não prende a thread
                fut.cancel()
                raise RuntimeError("o loop do asyncio que registrou o callback terminou")
        return _desembrulhar(fut.result())
    return chamar


class Async:
    """Envolve qualquer objeto do vigia: métodos viram corrotinas e propriedades viram awaitables."""

    def __init__(self, obj):
        object.__setattr__(self, "_obj", obj)

    def __getattr__(self, nome):
        if nome == "_obj":  # objeto ainda vazio (copy, pickle)
            raise AttributeError(nome)
        obj = self._obj
        if isinstance(obj, _n.Navegador) and not hasattr(type(obj), nome) and nome not in obj.__dict__:
            return getattr(Async(obj.current_tab), nome)  # o navegador repassa para a aba atual
        if nome in _CONSTRUTORES and isinstance(obj, (_n._Scope, _l.Locator, _l.FrameLocator, _l._Expect, _n.Navegador)):
            v = getattr(obj, nome) if not isinstance(obj, _n.Navegador) else getattr(obj.current_tab, nome)
            if not callable(v) or isinstance(v, (_l.Locator, _l._Expect)):
                return _envolver(v)
            return lambda *a, **kw: _envolver(v(*[_desembrulhar(x) for x in a],
                                                 **{k: _desembrulhar(x) for k, x in kw.items()}))
        if nome == "locator" and isinstance(obj, _n.Element):
            return lambda *a, **kw: _Pronto(obj.locator(*a, **kw))
        prop = getattr(type(obj), nome, None)
        if nome == "http" and isinstance(prop, property):  # só monta o cliente: await nav.http.get(url)
            return _Pronto(prop.fget(obj))
        if isinstance(prop, property):
            return _rodar(prop.fget, obj)          # use: await el.text
        v = getattr(obj, nome)
        if nome.startswith("expect_") and callable(v):  # expect_navigation, expect_page: async with
            return lambda *a, **kw: _Espera(functools.partial(v, *a, **kw))
        if callable(v) and not isinstance(v, type):
            @functools.wraps(v)
            async def metodo(*a, **kw):
                esperar = not nome.startswith("on_")
                a = [_ponte(x, esperar) if _assincrona(x) else x for x in a]
                kw = {k: _ponte(x, esperar) if _assincrona(x) else x for k, x in kw.items()}
                return await _rodar(v, *a, **kw)
            return metodo
        return _envolver(v)

    def __setattr__(self, nome, valor):
        setattr(self._obj, nome, _desembrulhar(valor))

    def __repr__(self):
        return f"<Async {self._obj!r}>"

    def __eq__(self, outro):  # cada acesso cria um Async novo: nav.current_tab == aba, aba in nav.tabs
        return self._obj == _desembrulhar(outro)

    def __hash__(self):
        return hash(self._obj)

    def _fim(self):
        # Navegador fecha com quit(); Contexto (e o que mais tiver) com close().
        return getattr(self._obj, "quit", None) or getattr(self._obj, "close", None)

    async def __aenter__(self):
        if Async._fim(self) is None:
            raise TypeError(f"{type(self._obj).__name__} não pode ser usado com async with")
        return self

    async def __aexit__(self, *exc):
        await _rodar(Async._fim(self))


class _Pronto(Async):
    """Objeto montado na hora, sem falar com o Chrome. O await é opcional: nav.http.get(url) ou (await nav.http)."""

    def __await__(self):
        return Async(self._obj)
        yield  # noqa: unreachable  (faz desta função um gerador, como o await pede)


class _Espera:
    """async with nav.expect_navigation() as info: ... A entrada e a saída (que espera) rodam numa thread."""

    def __init__(self, criar):
        self._criar, self._cm = criar, None

    def __await__(self):  # a forma antiga, `with await nav.expect_page() as info`, que trava o loop na saída
        return _rodar(self._criar).__await__()

    async def __aenter__(self):
        def entrar():
            cm = self._criar()
            return cm, cm.__enter__()
        self._cm, info = await _rodar(entrar)
        return Async(info)

    async def __aexit__(self, *exc):
        return await _rodar(self._cm.__exit__, *exc)


def expect(alvo, mensagem=None):
    """await expect(nav.get_by_text('Pronto')).to_be_visible()"""
    return Async(_l.expect(_desembrulhar(alvo), mensagem))


async def _abrir(fn, *args, **kwargs):
    fut = _THREADS.enviar(functools.partial(fn, *args, **kwargs))
    try:
        return _envolver(await asyncio.wrap_future(fut))
    except asyncio.CancelledError:
        # O Chrome continua abrindo na thread e ninguém vai receber o objeto: fecha assim que ele ficar pronto.
        fut.add_done_callback(lambda f: None if f.cancelled() or f.exception() else f.result().quit())
        raise


async def iniciar(*args, **kwargs):
    """Abre o navegador sem travar o loop. Aceita os mesmos argumentos do Navegador."""
    # O Navegador é criado numa thread de trabalho, onde não dá para tratar sinais: o SIGTERM/SIGHUP fica tratado
    # aqui, na thread do loop (normalmente a principal).
    _n._tratar_sinais()
    return await _abrir(_n.Navegador, *args, **kwargs)


async def conectar(endereco, **kwargs):
    return await _abrir(_n.Navegador.conectar, endereco, **kwargs)
