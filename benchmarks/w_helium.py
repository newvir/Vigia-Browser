from _protocolo import *  # noqa
import helium
from selenium.webdriver import ChromeOptions


def abrir():
    o = ChromeOptions()
    o.binary_location = SHELL if MODO == "shell" else CHROME
    o.add_argument("--no-sandbox")
    return helium.start_chrome(headless=MODO != "shell", options=o)


def ops(d):
    S = helium.S
    return {"js": lambda: d.execute_script("return 1"),
            "ler": lambda: S("#b").web_element.text,
            "clicar": lambda: helium.click(S("#b")),
            "digitar": lambda: helium.write("abc", into=S("#i")),
            "navegar": helium.go_to}


rodar(abrir, ops, lambda d: helium.kill_browser())
