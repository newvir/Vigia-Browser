"""Exemplo de testes com o plugin do pytest do vigia.

    pip install ./vigia[pytest]
    pytest tests/test_com_pytest.py --vigia-chrome CAMINHO

Se um teste falhar, o screenshot e o HTML da página vão para a pasta vigia-falhas/.
"""
import http.server
import threading

import pytest

from vigia import By


@pytest.fixture(scope="module")
def site():
    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<title>B</title>")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}/"
    srv.shutdown()
    srv.server_close()


def test_titulo_e_texto(aba):
    aba.get("data:text/html;charset=utf-8,<title>Oi</title><h1>Olá</h1>")
    assert aba.title == "Oi"
    assert aba.find_element(By.TAG_NAME, "h1").text == "Olá"


@pytest.mark.parametrize("vez", [1, 2])
def test_cada_teste_tem_cookies_proprios(aba, site, vez):
    # roda duas vezes: se a aba não fosse isolada, a segunda veria o que a primeira gravou
    aba.get(site)
    assert aba.title == "B"
    ver = "return [document.cookie, localStorage.getItem('x')]"
    assert aba.execute_script(ver) == ["", None]
    aba.execute_script("document.cookie = 'x=1'; localStorage.setItem('x', '1')")
    assert aba.execute_script(ver) == ["x=1", "1"]


def test_navegador_compartilhado(navegador):
    assert navegador.current_tab is not None
