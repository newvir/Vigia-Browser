# Tipos da API pública. Como atualizar: python tests/atualizar_stubs.py
from collections.abc import Iterable, Mapping, Sequence
from email.message import Message
from os import PathLike
from typing import Any, Literal, TypeAlias

from .contexto import Contexto
from .navegador import Navegador, Tab

__all__ = ["SessaoHTTP", "Resposta", "ErroHTTP", "cookie_vale"]

_Params: TypeAlias = Mapping[str, Any] | Sequence[tuple[str, Any]]
_Dados: TypeAlias = dict[str, Any] | str | bytes | bytearray | memoryview

class ErroHTTP(Exception):
    resposta: Resposta
    def __init__(self, resposta: Resposta) -> None: ...

class Resposta:
    status: int
    headers: Message
    content: bytes
    url: str
    historico: list[str]
    def __init__(self, status: int, headers: Message, content: bytes, url: str, historico: Iterable[str] = ()) -> None: ...
    @property
    def status_code(self) -> int: ...
    @property
    def ok(self) -> bool: ...
    @property
    def encoding(self) -> str: ...
    @property
    def text(self) -> str: ...
    def json(self) -> Any: ...
    def raise_for_status(self) -> Resposta: ...

def cookie_vale(c: Mapping[str, Any], url: str) -> bool: ...
def sufixo_publico(dominio: str | None) -> bool: ...
def dominio_cookie_ok(host: str | None, dominio: str | None) -> bool: ...

class SessaoHTTP:
    timeout: float
    sincronizar_cookies: bool
    headers: dict[str, str]
    # proxy=False vai direto, sem o proxy do navegador nem o do sistema
    def __init__(self, alvo: Navegador | Tab | Contexto, timeout: float = 30, sincronizar_cookies: bool = True,
                 headers: Mapping[str, str] | None = None, proxy: str | Literal[False] | None = None,
                 verificar_tls: bool = True) -> None: ...
    def cookies(self, url: str | None = None) -> list[dict[str, Any]]: ...
    def request(self, metodo: str, url: str, params: _Params | None = None, data: _Dados | None = None, json: Any = None,
                headers: Mapping[str, str] | None = None, timeout: float | None = None, allow_redirects: bool = True,
                max_redirects: int = 10) -> Resposta: ...
    def get(self, url: str, *, params: _Params | None = None, data: _Dados | None = None, json: Any = None,
            headers: Mapping[str, str] | None = None, timeout: float | None = None, allow_redirects: bool = True,
            max_redirects: int = 10) -> Resposta: ...
    def post(self, url: str, data: _Dados | None = None, json: Any = None, *, params: _Params | None = None,
             headers: Mapping[str, str] | None = None, timeout: float | None = None, allow_redirects: bool = True,
             max_redirects: int = 10) -> Resposta: ...
    def put(self, url: str, data: _Dados | None = None, json: Any = None, *, params: _Params | None = None,
            headers: Mapping[str, str] | None = None, timeout: float | None = None, allow_redirects: bool = True,
            max_redirects: int = 10) -> Resposta: ...
    def patch(self, url: str, data: _Dados | None = None, json: Any = None, *, params: _Params | None = None,
              headers: Mapping[str, str] | None = None, timeout: float | None = None, allow_redirects: bool = True,
              max_redirects: int = 10) -> Resposta: ...
    def delete(self, url: str, *, params: _Params | None = None, data: _Dados | None = None, json: Any = None,
               headers: Mapping[str, str] | None = None, timeout: float | None = None, allow_redirects: bool = True,
               max_redirects: int = 10) -> Resposta: ...
    def head(self, url: str, *, params: _Params | None = None, data: _Dados | None = None, json: Any = None,
             headers: Mapping[str, str] | None = None, timeout: float | None = None, allow_redirects: bool = True,
             max_redirects: int = 10) -> Resposta: ...
    def options(self, url: str, *, params: _Params | None = None, data: _Dados | None = None, json: Any = None,
                headers: Mapping[str, str] | None = None, timeout: float | None = None, allow_redirects: bool = True,
                max_redirects: int = 10) -> Resposta: ...
    def download(self, url: str, destino: str | PathLike[str] = ".", nome: str | None = None, retry: int = 3,
                 timeout: float | None = None, sobrescrever: bool = False, bloco: int = 1 << 16) -> str: ...
