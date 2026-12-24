"""vigia: controle o Chrome headless-shell direto pelo CDP, com API parecida com a do Selenium."""
from .navegador import (By, Element, ElementClickInterceptedException, ElementNotInteractableException,
                        JavascriptException, Keys, Navegador, NoSuchElementException,
                        StaleElementReferenceException, Tab)
from .cdp import CDPError
from .recursos import Requisicao, ShadowRoot

__all__ = ["Navegador", "By", "Keys", "Element", "Tab", "NoSuchElementException", "ElementNotInteractableException",
           "ElementClickInterceptedException", "JavascriptException", "StaleElementReferenceException", "CDPError", "Requisicao", "ShadowRoot"]
__version__ = "0.4.1"
