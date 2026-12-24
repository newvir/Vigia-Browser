"""Exemplo de uso do Vigia. Antes: pip install vigia-browser && vigia-instalar"""
from vigia import By, Keys, Navegador

with Navegador() as nav:                      # acha o headless-shell instalado e usa o preset "leve"
    nav.get("https://www.google.com")
    caixa = nav.find_element(By.NAME, "q", timeout=10)   # timeout espera o elemento aparecer
    caixa.send_keys("selenium", Keys.ENTER)
    nav.wait_load()
    print(nav.title)
    nav.save_screenshot("resultado.png")
