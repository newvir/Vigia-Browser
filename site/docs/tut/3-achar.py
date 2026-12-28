nome = nav.find_element(By.ID, "nome")
plano = nav.find_element(By.CSS_SELECTOR, "select#plano")
titulo = nav.find_element(By.XPATH, "//h1")
botoes = nav.find_elements(By.TAG_NAME, "button")    # lista, pode vir vazia
lento = nav.find_element(By.ID, "enviar", timeout=5)  # espera até 5 s aparecer
