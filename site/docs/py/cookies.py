from vigia import Navegador

with Navegador() as nav:
    nav.get("https://site.com/login")
    nav.get_by_label("Usuário").fill("ana")
    nav.get_by_role("button", name="Entrar").click()
    nav.save_storage_state("sessao.json")             # cookies + localStorage
    # o HTTP usa os cookies da página (inclusive HttpOnly), sem abrir outra aba
    print(nav.http.get("https://site.com/api/pedidos").json())

    # outra conta no mesmo navegador: cookies e armazenamento separados
    outra = nav.new_context(storage_state="outra-conta.json")
    aba = outra.new_page("https://site.com/perfil")
    print(aba.get_by_test_id("quem").inner_text())
    outra.close()
