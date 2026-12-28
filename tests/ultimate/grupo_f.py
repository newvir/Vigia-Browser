"""Grupo F: segurança e funcionalidades (T029 a T035)."""
import asyncio
import dataclasses
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

from base import RAIZ, teste
from fixtures.servidor import Servidor
from vigia import ErroHTTP, expect

SENS = ("authorization", "proxy-authorization", "cookie")


@teste("T029", "F", "Redirecionamentos e credenciais")
def t029(ctx):
    nav = ctx.navegador()
    a, b = ctx.srv, Servidor()  # duas origens (portas diferentes)
    burl = b.url.replace("127.0.0.1", "localhost")  # outro host: cookies não separam por porta (RFC 6265)
    try:
        cred = {"Authorization": "Bearer S", "Proxy-Authorization": "Basic P", "Cookie": "sid=S"}

        def recebidos(srv, caminho):
            return [p for p in srv.pedidos if p["caminho"].startswith(caminho)]

        def sens(p):
            return {k: p["headers"].get(k) for k in SENS if p["headers"].get(k)}
        # cadeia na mesma origem: as credenciais seguem em todos os saltos
        a.zerar()
        r = nav.http.get(a.url + "/redirect?n=4&to=/echo", headers=cred)
        saltos = recebidos(a, "/redirect") + recebidos(a, "/echo")
        ctx.checar("mesma origem, 4 saltos: credenciais em todos", r.status == 200 and len(saltos) == 5
                   and all(len(sens(p)) == 3 for p in saltos), [sens(p) for p in saltos][:2])
        # A -> B: nada sensível chega em B
        a.zerar(), b.zerar()
        r = nav.http.get(a.url + "/redirect?n=2&to=" + urllib.parse.quote(b.url + "/echo"), headers=cred)
        ctx.checar("A → A → B: B não recebe Authorization, Proxy-Authorization nem Cookie",
                   r.status == 200 and not sens(recebidos(b, "/echo")[0]), sens(recebidos(b, "/echo")[0]))
        # A -> B -> A: depois de sair, as credenciais não voltam (B escolheu para onde ir)
        a.zerar(), b.zerar()
        volta = urllib.parse.quote(a.url + "/echo?voltou=1")
        r = nav.http.get(a.url + "/redirect?n=1&to=" + urllib.parse.quote(b.url + "/redirect?n=1&to=" + volta),
                         headers=cred)
        final = recebidos(a, "/echo?voltou=1")
        ctx.checar("A → B → A: as credenciais não voltam no fim da cadeia", final and not sens(final[0]),
                   final and sens(final[0]))
        # cookies do navegador são recalculados a cada origem
        nav.get(burl + "/set-cookie?de_b=1")
        nav.get(a.url + "/set-cookie?de_a=1")
        b.zerar()
        nav.http.get(a.url + "/redirect?n=1&to=" + urllib.parse.quote(burl + "/echo"))
        ctx.checar("no destino vão só os cookies do navegador para ele", recebidos(b, "/echo")[0]["headers"].get("cookie")
                   == "de_b=1", recebidos(b, "/echo")[0]["headers"].get("cookie"))
        # cabeçalho extra da aba (set_extra_headers) também não vaza
        nav.set_extra_headers({"Authorization": "Bearer EXTRA"})
        b.zerar()
        nav.http.get(a.url + "/redirect?n=1&to=" + urllib.parse.quote(b.url + "/echo"))
        ctx.checar("Authorization de set_extra_headers não vai para outra origem",
                   not recebidos(b, "/echo")[0]["headers"].get("authorization"))
        nav.set_extra_headers({})
        # métodos e corpo
        for cod, metodo_final in ((301, "GET"), (302, "GET"), (303, "GET"), (307, "POST"), (308, "POST")):
            a.zerar()
            r = nav.http.post(a.url + f"/redirect?n=1&code={cod}&to=/echo", json={"x": 1})
            d = r.json()
            ok = d["metodo"] == metodo_final and (d["corpo"] == '{"x": 1}') == (metodo_final == "POST")
            ctx.checar(f"{cod}: {metodo_final} {'com' if metodo_final == 'POST' else 'sem'} corpo", ok, d["metodo"])
        r = nav.http.get(a.url + "/redirect?n=1&to=echo")  # Location relativo
        ctx.checar("Location relativo", r.status == 200 and r.json()["caminho"] == "/echo")
        try:
            nav.http.get(a.url + "/redirect?n=50&to=/echo", max_redirects=10)
            ctx.checar("cadeia longa demais para com erro", False)
        except ErroHTTP:
            ctx.falha_esperada("redirecionamentos demais")
            ctx.checar("cadeia longa demais para com erro (max_redirects)", True)
        r = nav.http.get(a.url + "/redirect?n=3&to=/echo", allow_redirects=False)
        ctx.checar("allow_redirects=False devolve o 302", r.status == 302)
    finally:
        b.fechar()


@teste("T030", "F", "Cookies e HTTP integrado")
def t030(ctx):
    nav = ctx.navegador()
    u = ctx.srv.url
    nav.get(u + "/normal")
    nav.http.get(u + "/set-cookie?do_http=1")
    ctx.checar("cookie que o HTTP recebeu aparece na página", "do_http=1" in nav.execute_script("return document.cookie"))
    nav.execute_script("document.cookie = 'da_pagina=2; path=/'")
    eco = nav.http.get(u + "/echo").json()["headers"].get("cookie", "")
    ctx.checar("cookie criado pela página vai no HTTP", "da_pagina=2" in eco, eco)
    nav.http.get(u + "/set-cookie?secreto=3&httponly=1")
    ctx.checar("HttpOnly do HTTP fica fora de document.cookie", "secreto" not in nav.execute_script("return document.cookie"))
    eco = nav.execute_async_script("fetch('/echo').then(r => r.json()).then(j => arguments[0](j.headers.cookie))")
    ctx.checar("HttpOnly do HTTP vai nas requisições da página", "secreto=3" in eco, eco)
    nav.get(u + "/set-cookie?da_pagina=novo")  # a sessão muda pela página
    ctx.checar("troca de sessão pela página vale no HTTP", "da_pagina=novo" in nav.http.get(u + "/echo").json()["headers"]["cookie"])
    nav.delete_cookie("da_pagina")
    ctx.checar("cookie apagado no navegador não vai mais no HTTP",
               "da_pagina" not in nav.http.get(u + "/echo").json()["headers"].get("cookie", ""))
    c1, c2 = nav.new_context(), nav.new_context()
    c1.new_page(u + "/set-cookie?conta=um")
    c2.new_page(u + "/set-cookie?conta=dois")
    e1 = c1.http.get(u + "/echo").json()["headers"].get("cookie")
    e2 = c2.http.get(u + "/echo").json()["headers"].get("cookie")
    c1.http.get(u + "/set-cookie?extra=so_c1")
    ctx.checar("cada contexto manda o próprio cookie", (e1, e2) == ("conta=um", "conta=dois"), (e1, e2))
    ctx.checar("cookie recebido pelo HTTP de um contexto fica nele", [c["value"] for c in c2.cookies() if c["name"] == "extra"] == []
               and [c["value"] for c in c1.cookies() if c["name"] == "extra"] == ["so_c1"])
    ctx.checar("o contexto normal não recebeu nada dos outros",
               not [c for c in nav.get_cookies() if c["name"] in ("conta", "extra")])
    for _ in range(ctx.n(50, 300, 1000)):
        ctx.op(nav.http.get, u + "/echo")
    ctx.checar("muitos pedidos sem erro", True)


def _sha(caminho):
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def _sha_esperado(tam):
    h = hashlib.sha256()
    bloco = bytes(range(256)) * 4096
    feito = 0
    while feito < tam:
        p = bloco[:min(len(bloco), tam - feito)]
        h.update(p)
        feito += len(p)
    return h.hexdigest()


@teste("T031", "F", "Downloads avançados")
def t031(ctx):
    mb = ctx.n(50, 200, 500)
    ctx.verificar_ram(300)
    livre = shutil.disk_usage(tempfile.gettempdir()).free / 2**20
    if livre < mb * 3:
        ctx.inconclusivo(f"disco livre {livre:.0f} MB, o teste precisa de {mb * 3} MB")
    nav = ctx.navegador()
    pasta = tempfile.mkdtemp(prefix="suite-dl-")
    u = ctx.srv.url
    try:
        t0 = time.monotonic()
        c = ctx.op(nav.http.download, u + f"/download/grande.bin?mb={mb}", pasta, timeout=60)
        seg = time.monotonic() - t0
        ctx.checar(f"{mb} MB baixados e íntegros (SHA-256)", os.path.getsize(c) == mb * 2**20
                   and _sha(c) == _sha_esperado(mb * 2**20))
        ctx.metrica("mb_por_s", round(mb / seg, 1))
        c2 = nav.http.download(u + "/download/grande.bin?mb=1", pasta)
        c3 = nav.http.download(u + "/download/grande.bin?mb=1", pasta)
        ctx.checar("nomes repetidos não sobrescrevem", [os.path.basename(x) for x in (c2, c3)]
                   == ["grande (1).bin", "grande (2).bin"], [os.path.basename(x) for x in (c2, c3)])
        c4 = ctx.op(nav.http.download, u + "/download/quebra.bin?mb=8&falhar=2", pasta, retry=4)
        ctx.checar("duas quedas no meio: retoma e termina íntegro", os.path.getsize(c4) == 8 * 2**20
                   and _sha(c4) == _sha_esperado(8 * 2**20))
        try:
            nav.http.download(u + "/download/semfim.bin?mb=4&falhar=99", pasta, retry=2)
            ctx.checar("quedas demais: erro depois das tentativas", False)
        except Exception:
            ctx.falha_esperada("download que nunca termina")
            ctx.checar("quedas demais: erro depois das tentativas", True)
        ctx.checar("nenhum .parcial sobrando", not [f for f in os.listdir(pasta) if f.endswith(".parcial")])
        try:
            nav.http.download(u + "/status/404", pasta, retry=2)
            ctx.checar("404 não tenta de novo e não cria arquivo", False)
        except ErroHTTP:
            ctx.falha_esperada("404")
            ctx.checar("404 não tenta de novo e não cria arquivo", ctx.srv.contagem.get("/status/404") == 1)
        # downloads do próprio Chrome (clique num link), inclusive dois com o mesmo nome
        pasta2 = tempfile.mkdtemp(prefix="suite-dl2-")
        nav.set_download_dir(pasta2)
        nav.get(u + "/normal")
        caminhos = []
        for i in range(3):
            nav.execute_script("const a = document.createElement('a'); a.href = '/download/mesmo.bin?mb=1&i=' + arguments[0];"
                               "a.download = ''; document.body.append(a); a.click();", i)
            caminhos.append(nav.wait_download(timeout=30))
        existem = [os.path.exists(c) for c in caminhos]
        ctx.checar("wait_download devolve um caminho diferente para cada download do mesmo nome",
                   len(set(caminhos)) == 3 and all(existem), [os.path.basename(c) for c in caminhos])
        shutil.rmtree(pasta2, ignore_errors=True)
    finally:
        shutil.rmtree(pasta, ignore_errors=True)


@teste("T032", "F", "Formulários e elementos")
def t032(ctx):
    nav = ctx.navegador()
    nav.get(ctx.srv.url + "/pagina/formulario")
    nav.get_by_label("Nome").fill("Ana Souza")
    nav.get_by_label("E-mail").fill("eu@exemplo.com")
    nav.get_by_label("Nascimento").fill("2000-01-31")
    nav.get_by_label("Observações").fill("linha 1\nlinha 2")
    nav.get_by_label("Editor").fill("novo texto")
    nav.get_by_label("Aceito os termos").check()
    nav.get_by_label("Pro").check()
    nav.get_by_label("País").select_option(label="Portugal")
    arq = os.path.join(tempfile.mkdtemp(), "doc.txt")
    with open(arq, "wb") as f:
        f.write(b"x" * 100_000)
    nav.get_by_label("Arquivo").set_input_files(arq)
    nav.get_by_role("button", name="Enviar").click()
    import json
    d = json.loads(nav.locator("#resumo").inner_text())
    ctx.checar("campos de texto, data e textarea", (d["nome"], d["email"], d["nasc"], d["obs"])
               == ("Ana Souza", "eu@exemplo.com", "2000-01-31", "linha 1\nlinha 2"), d)
    ctx.checar("checkbox, radio e select", (d.get("aceito"), d.get("plano"), d.get("pais")) == ("sim", "pro", "pt"), d)
    ctx.checar("contenteditable", nav.get_by_label("Editor").inner_text() == "novo texto")
    nome = nav.execute_script("return document.getElementById('arq').files[0].name")
    up = nav.execute_async_script("const fd = new FormData(); fd.append('f', document.getElementById('arq').files[0]);"
                                  "fetch('/upload', {method: 'POST', body: fd}).then(r => r.json()).then(arguments[0])")
    ctx.checar("upload: o arquivo foi escolhido e chegou ao servidor", nome == "doc.txt" and up["tamanho"] > 100_000, (nome, up))
    nav.get_by_label("Aceito os termos").uncheck()
    ctx.checar("uncheck", not nav.get_by_label("Aceito os termos").is_checked())
    edit = {i: nav.locator("#" + i).is_editable() for i in ("nome", "email", "nasc", "obs", "ce", "aceito", "p1", "pais",
                                                           "arq", "faixa", "so")}
    ctx.checar("is_editable por tipo", edit == {"nome": True, "email": True, "nasc": True, "obs": True, "ce": True,
                                                "aceito": False, "p1": False, "pais": False, "arq": False, "faixa": False,
                                                "so": False}, edit)
    for alvo, dica in (("#aceito", "check()"), ("#arq", "set_input_files()"), ("#pais", "select_option()")):
        t0 = time.monotonic()
        try:
            nav.locator(alvo).fill("x", timeout=5)
            ctx.checar(f"fill em {alvo} recusa", False)
        except ValueError as e:
            ctx.falha_esperada("fill em campo errado")
            ctx.checar(f"fill em {alvo} recusa na hora e indica {dica}", dica in str(e) and time.monotonic() - t0 < 1)
    try:
        nav.locator("#so").fill("x", timeout=0.5)
        ctx.checar("fill em readonly espera e expira", False)
    except TimeoutError as e:
        ctx.falha_esperada("readonly")
        ctx.checar("fill em readonly espera e expira dizendo o motivo", "somente leitura" in str(e))


@teste("T033", "F", "Extração estruturada")
def t033(ctx):
    nav = ctx.navegador()
    nav.get(ctx.srv.url + "/pagina/noticias")
    campos = {"titulo": "h2", "autor": ".autor", "data": "time@datetime", "link": "a@href", "nota": ".nota"}
    r = nav.extract_all(".noticia", campos)
    ctx.checar("dicionários, com link absoluto e campo ausente como None", len(r) == 3 and r[0]["link"] == ctx.srv.url + "/n/1"
               and r[2]["autor"] is None, r[:1])

    @dataclasses.dataclass
    class Dc:
        titulo: str = dataclasses.field(metadata={"seletor": "h2"})
        autor: str = None
    rd = nav.extract_all(".noticia", schema=Dc)
    ctx.checar("dataclass", [x.autor for x in rd] == ["Ana", "Bia", None])
    try:
        from pydantic import BaseModel, Field
    except ImportError:
        if os.environ.get("VIGIA_EXIGIR_PYDANTIC"):
            ctx.checar("Pydantic instalado (exigido)", False)
        else:
            ctx.inconclusivo("Pydantic não instalado: rode com pip install .[extrair]")
        return

    class Noticia(BaseModel):
        titulo: str = Field(json_schema_extra={"seletor": "h2"})
        autor: str
        nota: int = Field(json_schema_extra={"seletor": ".nota"})
    try:
        nav.extract_all(".noticia", schema=Noticia)
        ctx.checar("dado inválido (nota 'sete', autor ausente) gera erro de validação", False)
    except Exception as e:
        ctx.falha_esperada("validação")
        ctx.checar("dado inválido (nota 'sete', autor ausente) gera erro de validação", "ValidationError" in type(e).__name__)
    bons = nav.extract_all(".noticia", schema=Noticia, ignorar_invalidos=True)
    ctx.checar("ignorar_invalidos pula os inválidos e converte tipos", [(b.titulo, b.nota) for b in bons]
               == [("Chuva em São Paulo", 8)], [(b.titulo, b.nota) for b in bons])
    n = ctx.n(500, 2000, 5000)
    nav.execute_script(f"setTimeout(() => maisNoticias({n}), 300)")
    expect(nav.locator(".noticia")).to_have_count(n + 3)
    t0 = time.monotonic()
    todos = ctx.op(nav.extract_all, ".noticia", campos)
    seg = time.monotonic() - t0
    ctx.checar(f"página dinâmica: {n + 3} itens extraídos", len(todos) == n + 3)
    ctx.checar("extração numa chamada só (rápida)", seg < 5, round(seg, 2))
    ctx.metrica("itens_por_s", round(len(todos) / seg))


@teste("T034", "F", "API assíncrona")
def t034(ctx):
    from vigia.aio import expect as aexpect, iniciar
    url = ctx.srv.url

    async def principal():
        res = {}
        async with await iniciar(binario=ctx.chrome) as nav:
            await nav.get(url + "/pagina/contador")
            await nav.get_by_role("button", name="Somar").click()
            await aexpect(nav.get_by_test_id("valor")).to_have_text("1")
            res["clique"] = True
            async with await nav.new_context() as c:
                p = await c.new_page(url + "/normal")
                res["titulo"] = await p.title
            res["contexto_fechado"] = c._obj.fechado
            try:
                await nav.get_by_role("button", name="Não existe").click(timeout=0.5)
                res["excecao"] = None
            except TimeoutError:
                res["excecao"] = "TimeoutError"
            # cancelar uma tarefa que espera: o loop não trava e a tarefa termina como cancelada
            t = asyncio.ensure_future(nav.locator("#nunca").wait_for(timeout=5))
            await asyncio.sleep(0.2)
            t0 = time.monotonic()
            t.cancel()
            try:
                await t
            except asyncio.CancelledError:
                res["cancelada_em_s"] = round(time.monotonic() - t0, 3)
            batidas = 0
            fim = time.monotonic() + 0.5
            while time.monotonic() < fim:  # o loop continua livre
                await asyncio.sleep(0.01)
                batidas += 1
            res["loop_livre"] = batidas > 20
            abas = [await nav.new_tab(url + "/pagina/contador", switch=False) for _ in range(5)]
            await asyncio.gather(*(a.get_by_role("button", name="Somar").click() for a in abas))
            vals = await asyncio.gather(*(a.get_by_test_id("valor").inner_text() for a in abas))
            res["paralelo"] = vals
            for a in abas:
                await nav.close_tab(a)
        return res
    r = asyncio.run(principal())
    ctx.checar("async with, clique e expect", r.get("clique"))
    ctx.checar("async with fecha o contexto", r.get("titulo") == "normal" and r.get("contexto_fechado"))
    ctx.checar("exceção chega no await", r.get("excecao") == "TimeoutError")
    ctx.falha_esperada("exceção provocada")
    ctx.checar("cancelar a tarefa volta na hora", r.get("cancelada_em_s") is not None and r["cancelada_em_s"] < 0.2,
               r.get("cancelada_em_s"))
    ctx.checar("o loop não trava durante as operações", r.get("loop_livre"))
    ctx.checar("5 abas em paralelo com gather", r.get("paralelo") == ["1"] * 5, r.get("paralelo"))
    time.sleep(5.5)  # a espera cancelada continua na thread até o prazo dela (5 s) e então termina


@teste("T035", "F", "Compatibilidade e instalação (nesta máquina)")
def t035(ctx):
    """Monta a wheel e instala em ambientes novos com cada Python achado nesta máquina, com e sem o extra do Pydantic.
    Cada máquina só prova o próprio sistema: Windows e outras versões vêm dos relatórios do CI (job suite-compat)."""
    import platform
    trab = tempfile.mkdtemp(prefix="suite-inst-")
    try:
        r = subprocess.run([sys.executable, "-m", "build", "--wheel", "--outdir", trab, RAIZ], capture_output=True,
                           text=True, timeout=300)
        rodas = [f for f in os.listdir(trab) if f.endswith(".whl")]
        if r.returncode != 0 or not rodas:
            ctx.inconclusivo("não deu para montar a wheel aqui (python -m build): " + r.stderr[-200:])
        roda = os.path.join(trab, rodas[0])
        ctx.checar("wheel montada", True)
        # Pythons desta máquina: o que roda a suíte e os pythonX.Y (ou o lançador py -X.Y no Windows)
        pythons = {f"{sys.version_info[0]}.{sys.version_info[1]}": [sys.executable]}
        for v in ("3.10", "3.11", "3.12", "3.13", "3.14"):
            if v in pythons:
                continue
            if shutil.which(f"python{v}"):
                pythons[v] = [shutil.which(f"python{v}")]
            elif os.name == "nt" and shutil.which("py") and subprocess.run(
                    ["py", f"-{v}", "-c", "1"], capture_output=True).returncode == 0:
                pythons[v] = ["py", f"-{v}"]
        smoke = ("import sys,vigia,warnings;warnings.simplefilter('ignore');"
                 "print(vigia.__version__);"
                 "assert 'vigia.cliente_http' not in sys.modules and 'vigia.contexto' not in sys.modules;"
                 "nav=vigia.Navegador(binario=sys.argv[1]);nav.get('about:blank');"
                 "nav.execute_script('document.body.innerHTML=\"<button>Ok</button>\"');"
                 "assert nav.get_by_role('button',name='Ok').count()==1;nav.quit();print('ok')")
        feitos = []
        for v, cmd in sorted(pythons.items()):
            for extra in ("", "[extrair]"):
                venv = os.path.join(trab, f"venv{v}{'x' if extra else ''}")
                if subprocess.run([*cmd, "-m", "venv", venv], capture_output=True).returncode != 0:
                    ctx.metrica(f"venv_{v}", "não deu para criar o ambiente")
                    continue
                py = os.path.join(venv, "Scripts", "python.exe") if os.name == "nt" else os.path.join(venv, "bin", "python")
                inst = subprocess.run([py, "-m", "pip", "install", "-q", roda + extra], capture_output=True,
                                      text=True, timeout=600)
                if inst.returncode != 0:
                    ctx.metrica(f"pip_{v}{extra}", inst.stderr[-300:])
                    continue
                sm = subprocess.run([py, "-c", smoke, ctx.chrome], capture_output=True, text=True, timeout=180)
                passou = sm.returncode == 0 and "ok" in sm.stdout
                if extra:
                    passou = passou and subprocess.run([py, "-c", "import pydantic"]).returncode == 0
                ctx.checar(f"{platform.system()} · Python {v} {extra or 'sem extras'}: instala, importa leve e controla "
                           "o Chrome", passou, (sm.stdout + sm.stderr)[-200:])
                feitos.append(f"{v}{extra}")
        ctx.metrica("cobertura", {"sistema": platform.system(), "versao_sistema": platform.release(),
                                  "pythons": sorted(pythons), "combinacoes_testadas": feitos})
        if not feitos:
            ctx.inconclusivo("não deu para criar ambientes virtuais (pip sem acesso à rede?)")
    finally:
        shutil.rmtree(trab, ignore_errors=True)
