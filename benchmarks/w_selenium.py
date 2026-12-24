from _protocolo import *  # noqa
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By


def abrir():
    o = Options()
    o.binary_location = SHELL if MODO == "shell" else CHROME
    if MODO != "shell":
        o.add_argument("--headless=new")
    o.add_argument("--no-sandbox")
    return webdriver.Chrome(options=o, service=Service(DRIVER))


def ops(d):
    return {"js": lambda: d.execute_script("return 1"),
            "ler": lambda: d.find_element(By.ID, "b").text,
            "clicar": lambda: d.find_element(By.ID, "b").click(),
            "digitar": lambda: d.find_element(By.ID, "i").send_keys("abc"),
            "navegar": d.get}


rodar(abrir, ops, lambda d: d.quit())
