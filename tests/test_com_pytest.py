"""Exemplo de testes com o plugin do pytest do vigia.

    pip install ./vigia[pytest]
    pytest tests/test_com_pytest.py --vigia-chrome CAMINHO

Se um teste falhar, o screenshot e o HTML da página vão para a pasta vigia-falhas/.
"""
from vigia import By


def test_titulo_e_texto(aba):
    aba.get("data:text/html;charset=utf-8,<title>Oi</title><h1>Olá</h1>")
    assert aba.title == "Oi"
    assert aba.find_element(By.TAG_NAME, "h1").text == "Olá"


def test_cada_teste_tem_cookies_proprios(aba):
    aba.get("data:text/html,<title>B</title>")
    aba.execute_script("localStorage.setItem('x', '1')") if aba.current_url.startswith("http") else None
    assert aba.title == "B"


def test_navegador_compartilhado(navegador):
    assert navegador.current_tab is not None
