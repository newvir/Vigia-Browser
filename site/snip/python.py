from selenio_leve import Navegador, By

with Navegador() as nav:  # abre o headless-shell com o preset leve
    nav.get("https://example.com")
    print(nav.title, nav.find_element(By.CSS_SELECTOR, "h1").text)
    nav.save_screenshot("tela.png")
