import json
from vigia import Navegador, By

with Navegador() as nav:
    # responde a API com dados falsos, sem tocar no servidor
    nav.route("*/api/produtos*", lambda req: req.fulfill(
        body=json.dumps([{"nome": "Produto de teste"}]), content_type="application/json"))
    # bloqueia imagens e fontes para carregar mais rápido
    nav.route("*.png", lambda req: req.abort())
    nav.get("https://site.com/produtos")
    print(nav.find_element(By.CSS_SELECTOR, "#lista li", timeout=10).text)
