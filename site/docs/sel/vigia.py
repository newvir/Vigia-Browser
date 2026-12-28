from vigia import Navegador, By


with Navegador() as nav:
    nav.get("https://site.com/form")
    nav.wait_visible(By.ID, "nome", timeout=10)
    nav.find_element(By.ID, "nome").send_keys("Ana")
    nav.find_element(By.ID, "plano").select_option(text="Pro")
    nav.find_element(By.ID, "enviar").click()
    nav.wait_alert()
    print(nav.alert_text)
    nav.accept_alert()
    frame = nav.frame(nav.find_element(By.ID, "anuncio"))
    print(frame.find_element(By.TAG_NAME, "h2").text)
    nav.save_screenshot("tela.png")
