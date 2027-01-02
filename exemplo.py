"""Exemplo de uso do Vigia. Antes: pip install vigia-browser && vigia-instalar"""
from vigia import By, Keys, Navegador

with Navegador() as nav:                      # acha o Chrome instalado e usa o preset "seguro"
    nav.get("https://www.wikipedia.org")
    caixa = nav.find_element(By.NAME, "search", timeout=10)   # timeout espera o elemento aparecer
    caixa.send_keys("selenium", Keys.ENTER)
    nav.wait_load()
    print(nav.title)
    nav.save_screenshot("resultado.png")
