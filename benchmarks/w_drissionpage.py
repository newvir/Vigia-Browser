from _protocolo import *  # noqa
from DrissionPage import ChromiumOptions, ChromiumPage


def abrir():
    co = ChromiumOptions().set_browser_path(SHELL if MODO == "shell" else CHROME).headless().auto_port()
    co.set_argument("--no-sandbox")
    return ChromiumPage(co)


def ops(p):
    return {"js": lambda: p.run_js("return 1"),
            "ler": lambda: p.ele("#b").text,
            "clicar": lambda: p.ele("#b").click(),
            "digitar": lambda: p.ele("#i").input("abc", clear=False),
            "navegar": p.get}


rodar(abrir, ops, lambda p: p.quit())
