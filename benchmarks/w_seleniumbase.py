from _protocolo import *  # noqa
from seleniumbase import Driver


def abrir():
    return Driver(browser="chrome", headless=MODO != "shell", headless2=False,
                  binary_location=SHELL if MODO == "shell" else CHROME, no_sandbox=True)


def ops(d):
    return {"js": lambda: d.execute_script("return 1"),
            "ler": lambda: d.get_text("#b"),
            "clicar": lambda: d.click("#b"),
            "digitar": lambda: d.send_keys("#i", "abc"),
            "navegar": d.get}


rodar(abrir, ops, lambda d: d.quit())
