print(titulo.text)                         # 'Cadastro'
print(nome.get_attribute("value"))         # 'Ana Souza'
print(plano.is_displayed())                # True
total = nav.execute_script("return document.querySelectorAll('option').length")
