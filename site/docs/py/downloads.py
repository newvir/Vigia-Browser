from vigia import Navegador, By

with Navegador(pasta_download="baixados") as nav:
    nav.get("https://site.com/relatorios")
    nav.find_element(By.ID, "exportar").click()
    arquivo = nav.wait_download(timeout=30)    # devolve o caminho do arquivo
    print(arquivo)
