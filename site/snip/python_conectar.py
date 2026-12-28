from selenio_leve import Navegador, By

nav = Navegador.conectar("http://127.0.0.1:9222")  # um navegador do Vigia já aberto
nav.get("https://example.com")
print(nav.find_element(By.TAG_NAME, "h1").text)
nav.quit()  # só desconecta; o navegador continua aberto
