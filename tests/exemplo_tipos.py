"""Uso típico da API, só para o mypy conferir (test_060_tipos.py). Não é executado.

assert_type: o tipo tem de ser exatamente esse. "type: ignore[...]": o erro tem de aparecer; se o stub deixar de
pegar o erro, o mypy --strict reclama do ignore que sobrou.
"""
import re
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from typing_extensions import assert_type

from vigia import (By, Contexto, Element, FrameLocator, Keys, Locator, Navegacao, Navegador, Requisicao, Resposta, SessaoHTTP,
                   ShadowRoot, Tab, expect, set_expect_timeout)
from vigia import aio

if TYPE_CHECKING:
    from vigia.aio import _ElementAsync, _LocatorAsync, _NavegadorAsync, _RespostaAsync, _TabAsync


@dataclass
class Noticia:
    titulo: str
    link: str


def trata(req: Requisicao) -> None:
    if req.url.endswith(".png"):
        req.abort()
    elif req.method == "POST":
        req.fulfill(status=201, body="{}", content_type="application/json")
    else:
        req.continue_(headers={**req.headers, "X-Teste": "1"})


def da_aba(aba: Tab) -> None:
    assert_type(aba.title, str)
    assert_type(aba.http, SessaoHTTP)
    assert_type(aba.opener, Tab | None)


def sincrono() -> None:
    with Navegador(preset="leve", tamanho_janela=(800, 600), extra_flags=["--lang=pt-BR"]) as nav:
        assert_type(nav, Navegador)
        # o Navegador repassa à aba atual: os métodos da Tab aparecem nele
        nav.get("https://example.com", timeout=10)
        assert_type(nav.title, str)
        assert_type(nav.current_tab, Tab)
        assert_type(nav.execute_script("return 1"), Any)
        nav.keyboard.press("Control+A")
        nav.mouse.click(10, 20, button="right")
        nav.route("*/api/*", trata)
        nav.route(re.compile("x"), lambda r: r.abort())
        nav.on_request(lambda r: print(r["url"]))
        nav.on_page(da_aba)
        el = nav.find_element(By.ID, "q", timeout=5)
        assert_type(el, Element)
        assert_type(nav.find_elements(By.TAG_NAME, "a"), list[Element])
        el.send_keys("texto", Keys.ENTER)
        assert_type(el.text, str)
        assert_type(el.shadow_root, ShadowRoot)
        assert_type(el.locator("a"), Locator)
        with nav.expect_navigation() as info:
            el.click()
        assert_type(info, Navegacao)
        with nav.expect_page(timeout=5) as nova:
            el.click()
        da_aba(nova.value)
        # localizadores
        botao = nav.get_by_role("button", name=re.compile("Entrar"), disabled=False)
        assert_type(botao.click(timeout=3).first.nth(2), Locator)
        assert_type(nav.frame_locator("iframe"), FrameLocator)
        nav.frame_locator("iframe").get_by_role("button", name="Pagar", exact=True).click()
        assert_type(botao.get_attribute("href"), str | None)
        expect(botao).to_be_visible()
        expect(botao, "o botão some").not_to_be_visible(timeout=1)
        expect(nav).to_have_url(re.compile("/painel"))
        set_expect_timeout(3)
        # extração: o schema decide o tipo
        assert_type(nav.extract_all(".n", {"titulo": "h2", "tags": ["li"]}), list[dict[str, Any]])
        assert_type(nav.extract_all(".n", schema=Noticia), list[Noticia])
        assert_type(nav.extract_all(".n", {"titulo": "h2"}, Noticia), list[Noticia])
        assert_type(nav.locator(".n").extract(schema=Noticia), Noticia | None)
        # contextos e HTTP
        with nav.new_context(proxy="http://p:3128", viewport=(390, 844), permissions=["geolocation"]) as ctx:
            assert_type(ctx, Contexto)
            assert_type(ctx.new_page("https://example.com"), Tab)
        r = nav.http.get("https://example.com", params={"pagina": 2}, timeout=5)
        assert_type(r, Resposta)
        assert_type(r.status, int)
        assert_type(nav.http.download("https://example.com/a.pdf", "baixados/"), str)

        # erros que o verificador tem de apontar
        nav.get_by_rol("button")  # type: ignore[attr-defined]
        nav.get(url=1)  # type: ignore[arg-type]
        nav.new_context(user_agnt="x")  # type: ignore[call-arg]
        nav.get_by_role("button", nome="x")  # type: ignore[call-arg]
        nav.http.get("x", tempo=1)  # type: ignore[call-arg]
        botao.wait_for("sumido")  # type: ignore[arg-type]
        expect(botao).to_be_visivel()  # type: ignore[attr-defined]
        Navegador(preset="rapido")  # type: ignore[arg-type]


async def entrar(nav: "_NavegadorAsync") -> "_ElementAsync":
    await nav.get("https://example.com")
    return await nav.find_element(By.ID, "q")


async def assincrono() -> None:
    async with await aio.iniciar(headless=True) as nav:
        el = await entrar(nav)
        assert_type(await el.text, str)
        assert_type(await nav.title, str)
        titulo = nav.title   # sem await: uma corrotina, não o texto
        await assert_type(titulo, Coroutine[Any, Any, str])
        # montar localizadores não espera
        botao = nav.get_by_role("button", name="Ok")
        assert_type(botao, "_LocatorAsync")
        assert_type(botao.first, "_LocatorAsync")
        await botao.click()
        await aio.expect(botao).to_be_visible()
        await aio.expect(nav).not_to_have_title("x")
        assert_type(await nav.new_incognito_tab(), "_TabAsync")
        assert_type(nav.tabs, "list[_TabAsync]")
        assert_type(await nav.extract_all(".n", schema=Noticia), list[Noticia])
        await nav.route("*", trata)   # o handler recebe a Requisicao comum
        async with await nav.new_context(locale="pt-BR") as ctx:
            assert_type(await ctx.new_page(), "_TabAsync")
        r = await nav.http.get("https://example.com")
        assert_type(r, "_RespostaAsync")
        assert_type(await r.json(), Any)

        await el.text.upper()  # type: ignore[attr-defined]
        await nav.find_elemnt(By.ID, "q")  # type: ignore[attr-defined]
