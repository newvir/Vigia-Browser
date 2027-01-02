#!/usr/bin/env python3
"""Testes de regressão da 0.6.0: expect() e extração estruturada.

- verificações negadas que passavam sem ter lido nada (elemento ausente, Chrome sem responder, lista onde não cabe);
- verificações que passavam com o estado errado (atributo ausente, valor com espaços a mais, botão desabilitado);
- o prazo do expect() com o iframe ausente;
- extract: '@' dentro do seletor, href ausente, valores padrão e alias do modelo, campos init=False.

    python tests/test_060_expect.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, dataclasses, http.server, os, re, sys, threading, time, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, ".."))
from vigia import Navegador, expect  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)

PAGINA = """<!doctype html><meta charset=utf-8><title>t</title>
<p id=p class="aviso grande">Pedido feito</p>
<input id=campo value="a  b "><input id=cb type=checkbox><label id=rot for=cb>Aceito</label>
<div id=div>texto</div>
<button id=des disabled><span id=dentro>Enviar</span></button>
<div aria-disabled=true><button id=aria>Ir</button></div><button id=ok><span id=livre>Livre</span></button>
<fieldset disabled><input id=fs></fieldset>
<ul><li class=i>Erro um</li><li class=i>meio</li><li class=i>Falha dois</li></ul>
<div class=n><h2>Um</h2><a href="/n/1">ver</a><a class=m href="mailto:eu@x.com">escreva</a><b class=nota>7</b>
  <i class=vazio title="">x</i><input class=q></div>
<div class=n><h2>Dois</h2><a>sem link</a></div>
<iframe id=f srcdoc="<p id=dentro_f>oi</p>"></iframe>
<script>setTimeout(() => { const d = document.createElement('p'); d.id = 'tarde'; d.textContent = 'certo';
  document.body.append(d); }, 600)</script>"""


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        corpo = PAGINA.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)


class Pulado(Exception):
    """O caso não roda nesta máquina. Não conta como aprovado nem como falha."""


def reprova(fn, *a, erro=AssertionError, **kw):
    """fn deve falhar. Junta as que passaram, para um caso mostrar todas."""
    try:
        fn(*a, **kw)
    except erro as e:
        return str(e)
    raise RuntimeError(f"{fn.__self__._alvo}: {'not_' if fn.__self__._negado else ''}{fn.__name__}{a} passou e devia falhar")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    resultados, pulados = [], []
    nav = Navegador(a.chrome, timeout=30)
    T = 0.3

    def caso(nome, fn):
        t0 = time.monotonic()
        try:
            fn()
            resultados.append((nome, True, ""))
        except Pulado as e:
            pulados.append(nome)
            print(f"PULADO {nome}: {e}", flush=True)
            return
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False, f"{type(e).__name__}: {e}"))
        print(f"{'ok ' if resultados[-1][1] else 'ERRO'} {nome} ({time.monotonic() - t0:.1f} s) {resultados[-1][2]}",
              flush=True)

    def negada_com_elemento_ausente():
        # Um seletor com erro de digitação fazia toda verificação negada passar na hora.
        nao = expect(nav.locator("#nao-existe")).not_
        for m, args in (("to_have_text", ("x",)), ("to_contain_text", ("x",)), ("to_have_value", ("x",)),
                        ("to_have_attribute", ("x",)), ("to_have_class", ("x",)), ("to_be_enabled", ()),
                        ("to_be_disabled", ()), ("to_be_checked", ()), ("to_be_editable", ()), ("to_be_focused", ())):
            assert "não achou" in reprova(getattr(nao, m), *args, timeout=0.1), m
        # Perguntar se existe continua valendo para o que não existe.
        nao.to_be_visible(timeout=T)
        nao.to_be_attached(timeout=T)
        expect(nav.locator("#nao-existe")).to_be_hidden(timeout=T)
        expect(nav.locator("#nao-existe")).to_have_count(0, timeout=T)

    def negada_espera_o_elemento():
        nav.refresh()
        reprova(expect(nav.locator("#tarde")).not_to_have_text, "certo", timeout=2)
        expect(nav.locator("#tarde")).not_to_have_text("errado", timeout=5)

    def chrome_sem_responder():
        # O TimeoutError de um Chrome ocupado contava como "não está": o botão visível passava em not_to_be_visible.
        n2 = Navegador(a.chrome, timeout=8)
        try:
            n2.get(base)
            n2._conn.timeout = 1
            loc = n2.locator("#ok")
            n2.execute_script("setTimeout(() => { const f = Date.now() + 4000; while (Date.now() < f); }, 50)")
            time.sleep(0.3)
            t0 = time.monotonic()
            reprova(expect(loc).not_to_be_visible, timeout=0.5)
            assert time.monotonic() - t0 < 4, "a página não estava ocupada: o teste não provou nada"
        finally:
            n2.quit()

    def atributo_ausente_nao_e_vazio():
        reprova(expect(nav.locator("#ok")).to_have_attribute, "disabled", "", timeout=T)
        reprova(expect(nav.locator("#ok")).to_have_attribute, "disabled", re.compile(".*"), timeout=T)
        expect(nav.locator("#ok")).not_to_have_attribute("disabled", "", timeout=T)
        expect(nav.locator("#des")).to_have_attribute("disabled", "", timeout=T)

    def valor_exato():
        c = nav.locator("#campo")
        reprova(expect(c).to_have_value, "a b", timeout=T)
        expect(c).to_have_value("a  b ", timeout=T)
        expect(c).not_to_have_value("a b", timeout=T)
        expect(c).to_have_value(re.compile("^a"), timeout=T)
        reprova(expect(nav.locator("#div")).to_have_value, "", timeout=T)  # <div> não tem valor

    def classes():
        p = nav.locator("#p")
        expect(p).to_have_class("aviso grande", timeout=T)
        expect(p).to_have_class("grande", timeout=T)
        reprova(expect(p).not_to_have_class, "grande aviso", timeout=T)
        reprova(expect(p).to_have_class, "aviso pequeno", timeout=T)
        expect(nav.locator("#div")).to_have_class("", timeout=T)

    def listas():
        # A lista virava o texto "['Erro', 'Falha']": a forma negada passava sempre.
        i = nav.locator(".i")
        expect(i).to_contain_text(["Erro", "Falha"], timeout=T)
        reprova(expect(i).not_to_contain_text, ["Erro", "Falha"], timeout=T)
        reprova(expect(i).to_contain_text, ["Falha", "Erro"], timeout=T)
        for m, v in (("to_have_class", ["aviso"]), ("to_have_value", None), ("to_have_text", None)):
            reprova(getattr(expect(nav.locator("#p")).not_, m), v, timeout=T, erro=TypeError)

    def marcado_so_em_quem_marca():
        # No rótulo, not_to_be_checked() passava mesmo com a caixa marcada.
        nav.locator("#cb").check()
        reprova(expect(nav.locator("#rot")).not_to_be_checked, timeout=T)
        reprova(expect(nav.locator("#campo")).to_be_checked, False, timeout=T)
        expect(nav.locator("#cb")).to_be_checked(timeout=T)
        nav.locator("#cb").uncheck()
        expect(nav.locator("#cb")).to_be_checked(False, timeout=T)
        expect(nav.locator("#cb")).not_to_be_checked(timeout=T)

    def habilitado_e_editavel():
        reprova(expect(nav.get_by_text("Enviar")).to_be_enabled, timeout=T)  # acha o <span> dentro do botão
        reprova(expect(nav.locator("#aria")).to_be_enabled, timeout=T)
        reprova(expect(nav.locator("#fs")).to_be_editable, timeout=T)  # <fieldset disabled>
        expect(nav.get_by_text("Enviar")).to_be_disabled(timeout=T)
        expect(nav.get_by_text("Livre")).to_be_enabled(timeout=T)
        expect(nav.locator("#campo")).to_be_editable(timeout=T)

    def iframe_ausente_respeita_o_prazo():
        # Esperava os 30 s do iframe qualquer que fosse o timeout do expect().
        nav.set_default_timeout(6)
        try:
            loc = nav.frame_locator("#nao-existe").locator("p")
            t0 = time.monotonic()
            reprova(expect(loc).to_be_visible, timeout=T)
            reprova(expect(loc).not_to_have_text, "x", timeout=T)
            expect(loc).to_be_hidden(timeout=T)
            expect(loc).not_to_be_visible(timeout=T)
            expect(loc).to_have_count(0, timeout=T)
            assert time.monotonic() - t0 < 5, f"levou {time.monotonic() - t0:.1f} s"
            expect(nav.frame_locator("#f").locator("p")).to_have_text("oi")
        finally:
            nav.set_default_timeout(30)

    def extrair_seletores():
        n = nav.locator(".n")
        r = n.extract_all({"m": "a[href='mailto:eu@x.com']", "mh": "a[href*='@x.com']@href", "l": "a @ href", "h": " h2 ",
                           "todos": ["a@href"], "t": ".vazio@title", "q": ".q@value"})
        assert r[0] == {"m": "escreva", "mh": "mailto:eu@x.com", "l": base + "/n/1", "h": "Um",
                        "todos": [base + "/n/1", "mailto:eu@x.com"], "t": "", "q": ""}, r[0]
        # <a> sem href devolvia '' (e passava por link: str); a documentação promete None.
        assert r[1]["l"] is None and r[1]["todos"] == [], r[1]

    def extrair_dataclass_padrao():
        @dataclasses.dataclass
        class N:
            titulo: str = dataclasses.field(metadata={"seletor": "h2"})
            nota: str = "sem nota"
            tags: list = dataclasses.field(default_factory=list, metadata={"seletor": ".nada"})
            slug: str = dataclasses.field(init=False)

            def __post_init__(self):
                self.slug = self.titulo.lower()
        r = nav.extract_all(".n", schema=N)
        assert [(x.titulo, x.nota, x.tags, x.slug) for x in r] == [("Um", "7", [], "um"), ("Dois", "sem nota", [], "dois")], r

    def extrair_schema_errado():
        # Com ignorar_invalidos, um schema que não é modelo devolvia [] calado.
        try:
            r = nav.extract_all(".n", {"t": "h2"}, schema=dict, ignorar_invalidos=True)
        except TypeError:
            return
        raise AssertionError(f"devolveu {r}")

    def extrair_pydantic():
        try:
            from pydantic import AliasChoices, BaseModel, Field
        except ImportError:
            if os.environ.get("VIGIA_EXIGIR_PYDANTIC"):
                raise
            raise Pulado("Pydantic não instalado") from None

        class N(BaseModel):
            titulo: str = Field(alias="title", json_schema_extra={"seletor": "h2"})
            nota: int = 0
            ver: str = Field(validation_alias=AliasChoices("v", "w"), json_schema_extra={"seletor": "a"})
        r = nav.extract_all(".n", schema=N)
        assert [(x.titulo, x.nota, x.ver) for x in r] == [("Um", 7, "ver"), ("Dois", 0, "sem link")], r

        class L(BaseModel):
            link: str = Field(json_schema_extra={"seletor": "a@href"})
        assert [x.link for x in nav.extract_all(".n", schema=L, ignorar_invalidos=True)] == [base + "/n/1"]

    try:
        nav.get(base)
        for f in (negada_com_elemento_ausente, negada_espera_o_elemento, chrome_sem_responder, atributo_ausente_nao_e_vazio,
                  valor_exato, classes, listas, marcado_so_em_quem_marca, habilitado_e_editavel,
                  iframe_ausente_respeita_o_prazo, extrair_seletores, extrair_dataclass_padrao, extrair_schema_errado,
                  extrair_pydantic):
            caso(f.__name__, f)
    finally:
        nav.quit()
        srv.shutdown()
    ok = sum(1 for r in resultados if r[1])
    print(f"\n{ok}/{len(resultados)} passaram" + (f", {len(pulados)} pulados" if pulados else ""))
    return 0 if ok == len(resultados) else 1


if __name__ == "__main__":
    sys.exit(main())
