nav.switch_to_tab(nav.tabs[0])
nav.save_screenshot("tela.png")                    # só o que aparece
nav.save_screenshot("inteira.png", full_page=True) # a página toda
with open("pagina.pdf", "wb") as f:
    f.write(nav.print_page())
