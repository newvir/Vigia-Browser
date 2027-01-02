"""vigia: controle o Chrome headless-shell direto pelo CDP, com API parecida com a do Selenium."""
from .navegador import (By, Element, Navegacao, ElementClickInterceptedException, ElementNotInteractableException,
                        JavascriptException, Keys, Navegador, NoSuchElementException,
                        StaleElementReferenceException, Tab)
from .cdp import CDPError, UnexpectedAlertOpenException
from .recursos import Requisicao, ShadowRoot
from .localizador import FrameLocator, Locator, StrictModeViolation, expect, set_expect_timeout

__all__ = ["Navegador", "Navegacao", "By", "Keys", "Element", "Tab", "NoSuchElementException", "ElementNotInteractableException",
           "ElementClickInterceptedException", "JavascriptException", "StaleElementReferenceException", "CDPError", "UnexpectedAlertOpenException", "Requisicao", "ShadowRoot",
           "Locator", "FrameLocator", "StrictModeViolation", "expect", "set_expect_timeout", "Contexto", "SessaoHTTP",
           "Resposta", "ErroHTTP"]
__version__ = "0.6.0"


def __getattr__(nome):  # carregados só quando usados, para não pesar no import
    if nome == "Contexto":
        from .contexto import Contexto
        return Contexto
    if nome in ("SessaoHTTP", "Resposta", "ErroHTTP"):
        from . import cliente_http
        return getattr(cliente_http, nome)
    raise AttributeError(f"module {__name__!r} has no attribute {nome!r}")


def __dir__():  # para o autocompletar do terminal mostrar também os carregados sob demanda
    return sorted({*globals(), *__all__})
