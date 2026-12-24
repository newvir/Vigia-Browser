"""Plugin do pytest. Depois de `pip install vigia`, os testes ganham as fixtures:

    def test_titulo(aba):                  # aba nova e isolada (cookies próprios) para cada teste
        aba.get("https://example.com")
        assert "Example" in aba.title

    def test_algo(navegador):              # o navegador inteiro (um por sessão de testes)
        ...

Opções: --vigia-chrome CAMINHO, --vigia-preset leve|seguro, --vigia-capturas PASTA
(screenshot e HTML da página quando um teste falha), --vigia-visivel (abre a janela; precisa do Chrome completo).
"""
import os
import re

import pytest


def pytest_addoption(parser):
    g = parser.getgroup("vigia")
    g.addoption("--vigia-chrome", default=None, help="binário do Chrome/headless-shell")
    g.addoption("--vigia-preset", default="seguro", choices=("seguro", "leve"))
    g.addoption("--vigia-capturas", default="vigia-falhas", help="pasta para screenshots de testes que falharam")
    g.addoption("--vigia-visivel", action="store_true", help="abre a janela do navegador (Chrome completo)")


@pytest.fixture(scope="session")
def navegador(request):
    from vigia import Navegador
    c = request.config
    nav = Navegador(c.getoption("--vigia-chrome"), preset=c.getoption("--vigia-preset"),
                    headless=not c.getoption("--vigia-visivel"))
    yield nav
    nav.quit()


@pytest.fixture
def aba(navegador, request):
    principal = navegador.current_tab
    tab = navegador.new_incognito_tab()
    request.node._vigia_aba = tab
    yield tab
    try:
        navegador.close_tab(tab)
    except Exception:
        pass
    navegador.current_tab = principal


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    out = yield
    rep = out.get_result()
    tab = getattr(item, "_vigia_aba", None)
    if rep.when == "call" and rep.failed and tab is not None:
        pasta = item.config.getoption("--vigia-capturas")
        os.makedirs(pasta, exist_ok=True)
        nome = re.sub(r"[^\w.-]+", "_", item.nodeid)[:150]
        try:
            tab.save_screenshot(os.path.join(pasta, nome + ".png"))
            with open(os.path.join(pasta, nome + ".html"), "w", encoding="utf-8") as f:
                f.write(tab.page_source)
            rep.sections.append(("vigia", f"captura salva em {os.path.join(pasta, nome)}.png"))
        except Exception as e:
            rep.sections.append(("vigia", f"não deu para salvar a captura: {e}"))
