from _protocolo import *  # noqa
from playwright.sync_api import sync_playwright


def abrir():
    pw = sync_playwright().start()
    # o modo sem janela padrão do Playwright já usa o chrome-headless-shell
    b = pw.chromium.launch(executable_path=SHELL, args=["--no-sandbox"])
    page = b.new_page()
    return pw, b, page


def ops(o):
    p = o[2]
    return {"js": lambda: p.evaluate("1"),
            "ler": lambda: p.locator("#b").inner_text(),
            "clicar": lambda: p.locator("#b").click(),
            "digitar": lambda: p.locator("#i").fill("abc"),     # forma recomendada de digitar num campo
            "navegar": lambda u: p.goto(u, wait_until="load")}


def fechar(o):
    o[1].close(); o[0].stop()


rodar(abrir, ops, fechar)
