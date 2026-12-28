nav.find_element(By.ID, "enviar").click()
nav.wait_alert()
print(nav.alert_text)                      # 'Enviado, Ana Souza'
nav.accept_alert()

frame = nav.frame(nav.find_element(By.ID, "anuncio"))
print(frame.find_element(By.TAG_NAME, "h2").text)

aba = nav.new_tab("https://site.com/perfil")   # abre e já troca para ela
nav.close_tab(aba)
