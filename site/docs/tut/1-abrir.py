from vigia import Navegador, By, Keys

# preset "leve" é o padrão; "seguro" mantém o sandbox do Chrome
with Navegador(preset="leve", tamanho_janela=(1366, 768)) as nav:
    ...  # todo o resto do tutorial vai aqui dentro
# saiu do with: o navegador fechou
