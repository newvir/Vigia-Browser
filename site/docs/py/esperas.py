from vigia import Navegador, expect

with Navegador() as nav:
    nav.get("https://site.com/produtos")
    # localizadores esperam o elemento ficar visível, parado e habilitado antes de agir
    nav.get_by_role("button", name="Carregar mais").click()
    nav.get_by_label("Buscar").fill("cadeira")
    # expect() repete a verificação até passar (5 s por padrão)
    expect(nav.locator("#lista li")).to_have_count(20)
    expect(nav.get_by_test_id("status")).to_have_text("pronto")
    # ler tudo de uma vez, já como dicionários
    print(nav.extract_all("#lista li", {"nome": "h3", "preco": ".preco", "link": "a@href"}))
