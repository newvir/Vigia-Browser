nav.implicitly_wait(5)                             # vale para todas as buscas
painel = nav.wait_visible(By.ID, "enviar", timeout=10)
nav.wait_for_function("document.readyState === 'complete'")
nav.wait_for_url("*/form*")
