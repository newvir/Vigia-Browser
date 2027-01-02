# Tipos da API pública. Como atualizar: python tests/atualizar_stubs.py
from collections.abc import Callable
from concurrent.futures import Future
from typing import Any

EVENTOS_PARALELOS: set[str]
DESCARTAVEIS: set[str]
PRIORIDADE_ALTA: tuple[str, ...]

class CDPError(Exception): ...

class UnexpectedAlertOpenException(Exception):
    alert_text: str | None
    tipo: str | None
    durante: bool
    def __init__(self, mensagem: str = "há um diálogo aberto na aba", alert_text: str | None = None,
                 tipo: str | None = None, durante: bool = False) -> None: ...

def recebido_agora() -> float | None: ...

class Connection:
    AVISO_A_CADA: float
    ws: Any
    timeout: float
    ws_url: str
    max_entrada: int
    workers: int
    max_fila: int
    ao_lotar: dict[str, Callable[[dict[str, Any], str | None], object]]
    estatisticas: dict[str, Any]
    relogio: Any
    def __init__(self, ws_url: str, timeout: float = 30, workers: int = 16, max_fila: int = 1024,
                 max_entrada: int = 10000) -> None: ...
    def send(self, method: str, params: dict[str, Any] | None = None, session_id: str | None = None,
             timeout: float | None = None) -> dict[str, Any]: ...
    def send_async(self, method: str, params: dict[str, Any] | None = None,
                   session_id: str | None = None) -> Future[dict[str, Any]]: ...
    def falhar_sessao(self, session_id: str, motivo: str | None, erro: Callable[[str | None], BaseException] = CDPError,
                      antes: float | None = None) -> int: ...
    def fila(self) -> dict[str, Any]: ...
    def sincronizar(self, timeout: float = 2.0) -> bool: ...
    # com method="*", o callback recebe (method, params)
    def on(self, method: str, callback: Callable[..., object],
           session_id: str | None = None) -> tuple[str, str | None, Callable[..., object]]: ...
    def off(self, item: tuple[str, str | None, Callable[..., object]]) -> None: ...
    def off_session(self, session_id: str) -> None: ...
    def wait_event(self, method: str, session_id: str | None = None, timeout: float = 30,
                   predicate: Callable[[dict[str, Any]], object] | None = None,
                   trigger: Callable[[], object] | None = None) -> tuple[dict[str, Any], Any]: ...
    def close(self) -> None: ...
    PRAZO_DESPEDIDA: float
