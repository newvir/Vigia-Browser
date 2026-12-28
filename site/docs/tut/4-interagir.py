nome.fill("Ana")                       # limpa e digita
nome.send_keys(" Souza", Keys.TAB)     # digita e aperta Tab
plano.select_option(text="Pro")        # ou value="pro", ou index=1
nav.find_element(By.ID, "arquivo").upload("foto.png")
