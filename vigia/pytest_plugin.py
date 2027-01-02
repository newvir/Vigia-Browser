"""Plugin do pytest. Depois de `pip install vigia-browser[pytest]`, os testes ganham as fixtures:

    def test_titulo(aba):                  # aba nova e isolada (cookies próprios) para cada teste
        aba.get("https://example.com")
        assert "Example" in aba.title

    def test_algo(navegador):              # o navegador inteiro (um por sessão de testes)
        ...

Opções: --vigia-chrome CAMINHO, --vigia-preset leve|seguro, --vigia-capturas PASTA
(screenshot e HTML da página quando o teste, o setup ou o teardown falha),
--vigia-visivel (abre a janela; precisa do Chrome completo).
"""
import hashlib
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

    def fechar():
        try:
            navegador.close_tab(tab)
        except Exception:
            pass
    # Quem fecha é o pytest_runtest_makereport, depois do teardown: se a saída de outra fixture falhar, a página
    # ainda está aberta para a captura. Se ele não rodar (Ctrl+C), o quit() do navegador fecha.
    request.node._vigia_fechar = fechar
    yield tab
    if principal in navegador.tabs:  # o teste pode ter fechado a aba principal
        navegador.current_tab = principal
    else:  # sem outra aba, o close_tab abre uma em branco
        navegador.current_tab = next((t for t in reversed(navegador.tabs) if t is not tab), tab)


def _nome_captura(nodeid):
    """Nome de arquivo do teste. Um parâmetro com símbolos ou comprido demais ganha um código do nodeid inteiro:
    sem ele, test_x[a/b] e test_x[a:b] gravariam no mesmo arquivo."""
    nome = re.sub(r"[^\w.-]+", "_", nodeid)
    param = nodeid.partition("[")[2][:-1]
    if re.search(r"[^\w.-]", param) or len(nome.encode("utf-8")) > 150:
        curto = nome.encode("utf-8")[:150].decode("utf-8", "ignore")
        nome = f"{curto}-{hashlib.sha1(nodeid.encode('utf-8', 'replace')).hexdigest()[:8]}"
    return nome


def _capturar(tab, item):
    """Grava o screenshot e o HTML; devolve o texto para o relatório. Nunca deixa um erro daqui parar o pytest."""
    notas = []
    try:
        # A pasta é relativa a onde o pytest começou: o teste pode ter trocado de pasta (monkeypatch.chdir).
        pasta = os.path.join(str(item.config.invocation_params.dir), item.config.getoption("--vigia-capturas"))
        os.makedirs(pasta, exist_ok=True)
        base = os.path.join(pasta, _nome_captura(item.nodeid))
        if tab._dialog is not None:  # com um alerta aberto a página não responde, e cada comando esperaria 30 s
            notas.append(f"alerta aberto fechado para a captura: {tab.alert_text!r}")
            tab.dismiss_alert()
        png = tab.get_screenshot_as_png()
        with open(base + ".png", "wb") as f:
            f.write(png)
        notas.append(f"captura salva em {base}.png")
        with open(base + ".html", "w", encoding="utf-8", errors="replace") as f:
            f.write(tab.page_source)
    except Exception as e:
        notas.append(f"não deu para salvar a captura: {e}")
    return "\n".join(notas)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    out = yield
    rep = out.get_result()
    tab = getattr(item, "_vigia_aba", None)
    if rep.failed:
        nav = getattr(item, "funcargs", {}).get("navegador")
        if tab is None and nav is not None and rep.when != "teardown":  # teste que usa só a fixture navegador
            tab = nav.current_tab
        if tab is not None:
            rep.sections.append(("vigia", _capturar(tab, item)))
    fechar = getattr(item, "_vigia_fechar", None)
    if rep.when == "teardown" and fechar is not None:
        del item._vigia_fechar, item._vigia_aba
        fechar()
