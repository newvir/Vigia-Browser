from vigia import Navegador, By, Keys

# "seguro" é o padrão; "leve" gasta menos RAM, mas desliga proteções do Chrome: só para sites confiáveis
with Navegador(preset="seguro", tamanho_janela=(1366, 768)) as nav:
    ...  # todo o resto do tutorial vai aqui dentro
# saiu do with: o navegador fechou
