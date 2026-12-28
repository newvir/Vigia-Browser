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

Como funciona: cada chamada roda numa thread do executor do asyncio, por cima da mesma conexão CDP
(que já aceita comandos de várias threads ao mesmo tempo). Métodos e propriedades viram "awaitables";
os callbacks de route/on_request/on_response/expose_function continuam sendo funções normais.
"""
import asyncio
import functools

from . import localizador as _l
from . import navegador as _n
from . import recursos as _r

_ENVOLVER = (_n.Navegador, _n.Tab, _n.Element, _n.Frame, _r.ShadowRoot, _r.Mouse, _r.Teclado,
             _l.Locator, _l.FrameLocator, _l._Expect)
_TARDIOS = ("Contexto", "SessaoHTTP", "Resposta")   # carregados só quando usados
# Montar localizadores não fala com o Chrome: fica síncrono (nav.get_by_role(...) sem await).
_CONSTRUTORES = {"locator", "get_by_role", "get_by_text", "get_by_label", "get_by_placeholder", "get_by_alt_text",
                 "get_by_title", "get_by_test_id", "frame_locator", "filter", "nth", "first", "last", "or_", "and_",
                 "not_"}


def _envolver(v):
    if isinstance(v, _ENVOLVER) or type(v).__name__ in _TARDIOS and type(v).__module__.startswith("vigia."):
        return Async(v)
    if isinstance(v, list) and v and all(isinstance(x, _ENVOLVER) for x in v):
        return [Async(x) for x in v]
    return v


def _desembrulhar(a):
    return a._obj if isinstance(a, Async) else a


async def _rodar(fn, *args, **kw):
    loop = asyncio.get_running_loop()
    args = [_desembrulhar(a) for a in args]
    kw = {k: _desembrulhar(v) for k, v in kw.items()}
    return _envolver(await loop.run_in_executor(None, functools.partial(fn, *args, **kw)))


class Async:
    """Envolve qualquer objeto do vigia: métodos viram corrotinas e propriedades viram awaitables."""

    def __init__(self, obj):
        object.__setattr__(self, "_obj", obj)

    def __getattr__(self, nome):
        obj = self._obj
        if isinstance(obj, _n.Navegador) and not hasattr(type(obj), nome) and nome not in obj.__dict__:
            return getattr(Async(obj.current_tab), nome)  # o navegador repassa para a aba atual
        if nome in _CONSTRUTORES and isinstance(obj, (_n._Scope, _l.Locator, _l.FrameLocator, _l._Expect, _n.Navegador)):
            v = getattr(obj, nome) if not isinstance(obj, _n.Navegador) else getattr(obj.current_tab, nome)
            if not callable(v) or isinstance(v, (_l.Locator, _l._Expect)):
                return _envolver(v)
            return lambda *a, **kw: _envolver(v(*[_desembrulhar(x) for x in a],
                                                 **{k: _desembrulhar(x) for k, x in kw.items()}))
        prop = getattr(type(obj), nome, None)
        if isinstance(prop, property):
            return _rodar(prop.fget, obj)          # use: await el.text
        v = getattr(obj, nome)
        if callable(v) and not isinstance(v, type):
            @functools.wraps(v)
            async def metodo(*a, **kw):
                return await _rodar(v, *a, **kw)
            return metodo
        return _envolver(v)

    def __setattr__(self, nome, valor):
        setattr(self._obj, nome, _desembrulhar(valor))

    def __repr__(self):
        return f"<Async {self._obj!r}>"

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        # Navegador fecha com quit(); Contexto (e o que mais tiver) com close().
        fim = getattr(self._obj, "quit", None) or getattr(self._obj, "close", None)
        if fim is None:
            raise TypeError(f"{type(self._obj).__name__} não pode ser usado com async with")
        await _rodar(fim)


def expect(alvo, mensagem=None):
    """await expect(nav.get_by_text('Pronto')).to_be_visible()"""
    return Async(_l.expect(_desembrulhar(alvo), mensagem))


async def iniciar(*args, **kwargs):
    """Abre o navegador sem travar o loop. Aceita os mesmos argumentos do Navegador."""
    # O Navegador é criado numa thread de trabalho, onde não dá para tratar sinais: o SIGTERM/SIGHUP fica tratado
    # aqui, na thread do loop (normalmente a principal).
    _n._tratar_sinais()
    return await _rodar(_n.Navegador, *args, **kwargs)


async def conectar(endereco, **kwargs):
    return await _rodar(_n.Navegador.conectar, endereco, **kwargs)
