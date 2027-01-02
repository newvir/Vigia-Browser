from vigia import Navegador, By

with Navegador() as nav:  # abre o headless-shell com o preset padrão ("seguro")
    nav.get("https://example.com")
    print(nav.title, nav.find_element(By.CSS_SELECTOR, "h1").text)
    nav.save_screenshot("tela.png")
