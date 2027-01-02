# Tipos da API pública. Como atualizar: python tests/atualizar_stubs.py
from .cdp import CDPError as CDPError, UnexpectedAlertOpenException as UnexpectedAlertOpenException
from .cliente_http import ErroHTTP as ErroHTTP, Resposta as Resposta, SessaoHTTP as SessaoHTTP
from .contexto import Contexto as Contexto
from .localizador import (FrameLocator as FrameLocator, Locator as Locator, StrictModeViolation as StrictModeViolation,
                          expect as expect, set_expect_timeout as set_expect_timeout)
from .navegador import (By as By, Element as Element, ElementClickInterceptedException as ElementClickInterceptedException,
                        ElementNotInteractableException as ElementNotInteractableException,
                        JavascriptException as JavascriptException, Keys as Keys, Navegacao as Navegacao,
                        Navegador as Navegador, NoSuchElementException as NoSuchElementException,
                        StaleElementReferenceException as StaleElementReferenceException, Tab as Tab)
from .recursos import Requisicao as Requisicao, ShadowRoot as ShadowRoot

__all__ = ["Navegador", "Navegacao", "By", "Keys", "Element", "Tab", "NoSuchElementException", "ElementNotInteractableException",
           "ElementClickInterceptedException", "JavascriptException", "StaleElementReferenceException", "CDPError", "UnexpectedAlertOpenException", "Requisicao", "ShadowRoot",
           "Locator", "FrameLocator", "StrictModeViolation", "expect", "set_expect_timeout", "Contexto", "SessaoHTTP",
           "Resposta", "ErroHTTP"]
__version__: str
