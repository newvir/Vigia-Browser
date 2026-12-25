"""Grupo A: interação e localizadores (T001 a T005)."""
import re
import time

from base import teste
from vigia import By, StrictModeViolation, expect


@teste("T001", "A", "100 cliques e leituras")
def t001(ctx):
    nav = ctx.navegador()
    nav.get(ctx.srv.url + "/pagina/contador")
    botao, valor = nav.get_by_role("button", name="Somar"), nav.get_by_test_id("valor")
    n = ctx.n(100, 100, 100)
    lidos = []
    for _ in range(n):
        ctx.op(botao.click)
        lidos.append(int(ctx.op(valor.inner_text)))
    ctx.checar("exatamente 100 incrementos", int(valor.inner_text()) == n, valor.inner_text())
    ctx.checar("cada leitura viu o clique anterior", lidos == list(range(1, n + 1)), lidos[:5])


@teste("T002", "A", "1.000 operações mistas")
def t002(ctx):
    nav = ctx.navegador()
    nav.get(ctx.srv.url + "/pagina/contador")
    n = ctx.n(200, 1000, 1000)
    soma = 0
    erros_de_valor = 0
    for i in range(n):
        tipo = i % 5
        if tipo == 0:
            ctx.op(nav.get_by_role("button", name="Somar").click)
            soma += 1
        elif tipo == 1:
            v = int(ctx.op(nav.get_by_test_id("valor").inner_text))
            erros_de_valor += v != soma
        elif tipo == 2:
            ctx.op(nav.get_by_label("Nome").fill, f"nome {i}")
        elif tipo == 3:
            ctx.op(nav.get_by_role("button", name="Salvar").click)
        else:
            ctx.op(expect(nav.locator("#saida")).to_have_text, f"nome {i - 2}")
    ctx.checar("leituras sempre iguais à soma dos cliques", erros_de_valor == 0, erros_de_valor)
    ctx.checar("contador final certo", int(nav.get_by_test_id("valor").inner_text()) == soma)


@teste("T003", "A", "Elementos dinâmicos")
def t003(ctx):
    nav = ctx.navegador()
    nav.set_default_timeout(3)
    nav.get(ctx.srv.url + "/pagina/dinamico")
    alvo = nav.get_by_role("button", name="Alvo")
    n = ctx.n(30, 200, 500)
    certos = 0
    for i in range(n):
        tipo = ("normal", "remover", "oculto", "desabilitado", "atrasado")[i % 5]
        if tipo == "atrasado":  # aparece 300 ms depois: o clique tem de esperar
            nav.execute_script("recriar('remover'); setTimeout(() => recriar('normal'), 300)")
        else:
            nav.execute_script(f"recriar('{tipo}')")
        if tipo in ("normal", "atrasado"):
            ctx.op(alvo.click)
            n_atual = nav.execute_script("return +document.getElementById('alvo').dataset.n")
            certos += ctx.op(nav.locator("#r").inner_text) == f"clicou {n_atual}"
        else:
            try:
                ctx.op(alvo.click, timeout=0.3, esperada=True)
                ctx.checar(f"não clica em elemento {tipo}", False, i)
            except TimeoutError as e:
                # get_by_role ignora elementos escondidos (como um leitor de tela): o oculto some da busca
                motivos = {"remover": ("não achou",), "oculto": ("não achou", "não está visível"),
                           "desabilitado": ("desabilitado",)}[tipo]
                if not any(m in str(e) for m in motivos):
                    ctx.checar(f"erro de {tipo} explica o motivo", False, str(e)[:120])
    esperados = sum(1 for i in range(n) if i % 5 in (0, 4))
    ctx.checar("cliques foram no elemento novo, nunca num antigo", certos == esperados, f"{certos}/{esperados}")
    # elemento trocado entre achar e clicar (o antigo ficou velho): o localizador acha o novo
    nav.execute_script("recriar('normal')")
    velho = nav.find_element(By.ID, "alvo")
    nav.execute_script("recriar('normal')")
    try:
        velho.click()
        ctx.checar("Element antigo avisa que ficou velho", False)
    except Exception as e:
        ctx.checar("Element antigo avisa que ficou velho", "Stale" in type(e).__name__, type(e).__name__)
    ctx.op(alvo.click)
    ctx.checar("Locator acha o elemento novo", nav.locator("#r").inner_text().startswith("clicou"))


@teste("T004", "A", "Localizadores inteligentes")
def t004(ctx):
    nav = ctx.navegador()
    nav.get(ctx.srv.url + "/pagina/formulario")
    c = ctx.checar
    c("role com nome", ctx.op(nav.get_by_role("button", name="Enviar").count) == 1)
    c("role com estado", ctx.op(nav.get_by_role("checkbox", name="Aceito os termos", checked=False).count) == 1)
    c("label", ctx.op(nav.get_by_label("E-mail").evaluate, "e => e.id") == "email")
    c("label que envolve o campo", ctx.op(nav.get_by_label("Aceito os termos").evaluate, "e => e.id") == "aceito")
    c("aria-label", ctx.op(nav.get_by_label("Editor").evaluate, "e => e.id") == "ce")
    c("texto exato e parcial", (nav.get_by_text("Básico", exact=True).count(), nav.get_by_text("básic").count()) == (1, 1))
    c("regex", nav.get_by_text(re.compile(r"^Pro$")).count() == 1)
    nav.get(ctx.srv.url + "/pagina/contador")
    c("placeholder", nav.get_by_placeholder("Seu nome").count() == 1)
    c("test_id", nav.get_by_test_id("valor").inner_text() == "0")
    nav.get(ctx.srv.url + "/pagina/noticias")
    itens = nav.locator(".noticia")
    c("filter has_text", itens.filter(has_text="livros").locator(".autor").inner_text() == "Bia")
    c("filter has / has_not", (itens.filter(has=nav.locator(".autor")).count(),
                              itens.filter(has_not=nav.locator(".autor")).count()) == (2, 1))
    c("nth, first, last", (itens.nth(1).locator("h2").inner_text(), itens.first.locator("h2").inner_text(),
                          itens.last.locator("h2").inner_text()) == ("Feira de livros", "Chuva em São Paulo", "Sem autor"))
    try:
        itens.locator("a").click(timeout=1)
        c("modo estrito recusa vários", False)
    except StrictModeViolation:
        c("modo estrito recusa vários", True)


@teste("T005", "A", "Espera automática e asserções")
def t005(ctx):
    nav = ctx.navegador()
    nav.set_default_timeout(5)
    nav.get(ctx.srv.url + "/pagina/dinamico")
    n = ctx.n(10, 50, 100)
    atrasos = []
    for i in range(n):
        atraso = (i % 5) * 0.1 + 0.1
        nav.execute_script(f"recriar('remover'); setTimeout(() => recriar('normal'), {int(atraso * 1000)})")
        t0 = time.monotonic()
        ctx.op(nav.get_by_role("button", name="Alvo").click)
        atrasos.append(time.monotonic() - t0 - atraso)
    ctx.checar("clique espera o elemento aparecer, sem demora a mais (< 300 ms)", max(atrasos) < 0.3,
               round(max(atrasos), 3))
    ctx.metrica("espera_a_mais_max_s", round(max(atrasos), 3))
    ctx.op(nav.get_by_role("button", name="Animado").click)  # anda 0,5 s: só clica quando para
    ctx.checar("clique espera a animação", nav.locator("#r").inner_text() == "anima")
    nav.execute_script("setTimeout(() => r.textContent = 'carregado', 400)")
    ctx.op(expect(nav.locator("#r")).to_have_text, "carregado")
    ctx.checar("expect espera o texto", True)
    t0 = time.monotonic()
    try:
        expect(nav.locator("#r")).to_have_text("nunca", timeout=1)
        ctx.checar("condição que nunca acontece dá AssertionError", False)
    except AssertionError:
        ctx.falha_esperada("expect sem resultado")
        ctx.checar("condição que nunca acontece dá AssertionError no prazo", 0.9 < time.monotonic() - t0 < 2)
    t0 = time.monotonic()
    try:
        nav.get_by_role("button", name="Não existe").click(timeout=1)
        ctx.checar("clique em elemento que não existe dá TimeoutError", False)
    except TimeoutError:
        ctx.falha_esperada("clique sem elemento")
        ctx.checar("clique em elemento que não existe dá TimeoutError no prazo", 0.9 < time.monotonic() - t0 < 2)
    try:
        nav.locator("#r").wait_for(state="detached", timeout=0.5)
        ctx.checar("wait_for detached de elemento presente expira", False)
    except TimeoutError:
        ctx.falha_esperada("wait_for sem resultado")
        ctx.checar("wait_for detached de elemento presente expira", True)
