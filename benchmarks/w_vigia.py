from _protocolo import *  # noqa
from vigia import By, Navegador


import os
import warnings


def abrir():
    # Vigia no headless-shell, com o preset padrão ("seguro") ou o que VIGIA_PRESET pedir ("leve")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return Navegador(SHELL, preset=os.environ.get("VIGIA_PRESET", "seguro"))


def ops(n):
    return {"js": lambda: n.execute_script("return 1"),
            "ler": lambda: n.find_element(By.ID, "b").text,
            "clicar": lambda: n.find_element(By.ID, "b").click(),
            "digitar": lambda: n.find_element(By.ID, "i").send_keys("abc"),
            "navegar": n.get}


rodar(abrir, ops, lambda n: n.quit())
