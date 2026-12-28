import os
from vigia import Navegador, By

with Navegador() as nav:  # abre o navegador leve (fecha sozinho no fim do with)
    nav.get("https://site.com/login")
    nav.find_element(By.ID, "usuario").fill("ana")
    nav.find_element(By.ID, "senha").fill(os.environ["SITE_SENHA"])
    nav.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
    painel = nav.wait_visible(By.CSS_SELECTOR, ".painel", timeout=10)
    print(painel.text)
    nav.save_screenshot("painel.png")
