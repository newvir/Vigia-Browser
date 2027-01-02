#!/usr/bin/env python3
"""Confere a documentação contra o código: README.md, README.en.md, README.es.md, docs/referencia.md e exemplo.py.

Sem Chrome: todo bloco python compila; cada método citado existe e aceita os argumentos do exemplo; as tabelas de
opções, tempos e exceções batem com o código; nenhum método público fica sem documentação; os três READMEs têm a mesma
estrutura e os números de benchmarks/resultados; os links para dentro do projeto existem.
Com Chrome: os exemplos rodam de verdade contra um servidor local (site.com vira 127.0.0.1).

    python tests/test_060_docs.py --chrome CAMINHO_DO_chrome-headless-shell   (sem --chrome, só a primeira parte)
"""
import argparse, ast, contextlib, csv, http.server, inspect, io, json, os, re, sys, tempfile, threading, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.environ.get("VIGIA_DOCS_RAIZ") or os.path.join(AQUI, ".."))  # onde estão os documentos
sys.path.insert(0, os.path.join(AQUI, ".."))
import vigia  # noqa: E402
from vigia import aio, cliente_http, contexto, localizador, navegador, recursos  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)
READMES = ["README.md", "README.en.md", "README.es.md"]
REF = "docs/referencia.md"
DOCS = READMES + [REF]


def ler(nome):
    with open(os.path.join(RAIZ, nome), encoding="utf-8") as f:
        return f.read()


def blocos(nome, lingua="python"):
    """(linha, código) de cada bloco ```python do documento."""
    texto = ler(nome)
    if nome.endswith(".py"):
        return [(1, texto)]
    return [(texto[:m.start(1)].count("\n") + 1, m.group(1))
            for m in re.finditer(r"^```%s\n(.*?)^```" % lingua, texto, re.M | re.S)]


def exigir(erros):
    if erros:
        raise AssertionError("\n      ".join([f"{len(erros)} problema(s)"] + erros))


# ---- quem é quem nos exemplos ------------------------------------------------------------------------------------
N, T, F = navegador.Navegador, navegador.Tab, navegador.Frame
E, S, Q = navegador.Element, recursos.ShadowRoot, recursos.Requisicao
M, K = recursos.Mouse, recursos.Teclado
L, FL, X = localizador.Locator, localizador.FrameLocator, localizador._Expect
C, H, R = contexto.Contexto, cliente_http.SessaoHTTP, cliente_http.Resposta
CLASSES = [N, T, F, E, S, Q, M, K, L, FL, X, C, H, R, navegador.Navegacao, contexto._Popup]
# Variáveis que os exemplos usam sem definir. Com mais de um tipo, basta um deles ter o método.
NOMES = {"nav": [N], "nav2": [N], "aba": [T], "el": [E], "a": [T, E, L], "b": [T, L], "c": [T], "conta1": [C],
         "conta2": [C], "botao": [L], "campo": [L], "caixa": [L], "lista": [L], "loc": [L], "itens": [L], "f": [F],
         "r": [R, Q], "req": [Q], "info": [contexto._Popup], "n": [navegador.Navegacao]}
DEVOLVE = {"find_element": [E], "wait_visible": [E], "element_handle": [E], "frame": [F], "frame_locator": [FL],
           "new_context": [C], "new_page": [T], "new_tab": [T], "new_incognito_tab": [T], "conectar": [N], "http": [H],
           "keyboard": [K], "mouse": [M], "shadow_root": [S], "not_": [X], "request": [R]}
for _m in ("locator", "filter", "nth", "first", "last", "and_", "or_", "click", "fill", "wait_for"):
    DEVOLVE[_m] = [L]
SOLTAS = {"Navegador": [N], "iniciar": [N], "conectar": [N], "expect": [X], "SessaoHTTP": [H]}


def de_instancia(cls):
    """Atributos que só existem na instância (self.pages = ...)."""
    return {n for c in cls.__mro__ if c.__module__.startswith("vigia")
            for linha in re.findall(r"^\s+((?:self|nav)\.\w+(?:, (?:self|nav)\.\w+)*) =", inspect.getsource(c), re.M)
            for n in re.findall(r"\.(\w+)", linha)}


INST = {c: de_instancia(c) for c in CLASSES}


def achar(cls, nome):
    """O atributo na classe (ou True se só existe na instância); None se não existe."""
    if cls is X and nome.startswith("not_to_"):
        nome = nome[4:]
    for c in ([N, T] if cls is N else [cls]):  # o Navegador repassa para a aba atual
        v = inspect.getattr_static(c, nome, None)
        if v is not None:
            return v
        if nome in INST[c]:
            return True
    return None


class Conferente(ast.NodeVisitor):
    def __init__(self, onde):
        self.onde, self.erros, self.vars = onde, [], dict(NOMES)

    def tipos(self, no):
        if isinstance(no, ast.Await):
            return self.tipos(no.value)
        if isinstance(no, ast.Name):
            return self.vars.get(no.id, [])
        if isinstance(no, ast.Call):
            if isinstance(no.func, ast.Name):
                return SOLTAS.get(no.func.id, [])
            return self.tipos(no.func)
        if isinstance(no, ast.Attribute):
            donos = self.tipos(no.value)
            if isinstance(no.value, ast.Name) and no.value.id == "Navegador":
                return DEVOLVE.get(no.attr, [])
            if H in donos and no.attr in ("get", "post", "put", "patch", "delete", "head", "options"):
                return [R]
            return DEVOLVE.get(no.attr, []) if donos else []
        return []

    def visit_Assign(self, no):
        self.generic_visit(no)
        if len(no.targets) == 1 and isinstance(no.targets[0], ast.Name):
            self.vars[no.targets[0].id] = self.tipos(no.value)

    def _com(self, no):
        for i in no.items:
            if isinstance(i.optional_vars, ast.Name) and self.tipos(i.context_expr):
                self.vars[i.optional_vars.id] = self.tipos(i.context_expr)
        self.generic_visit(no)
    visit_With = visit_AsyncWith = _com

    def visit_Attribute(self, no):
        self.generic_visit(no)
        donos = self.tipos(no.value)
        if isinstance(no.value, ast.Name) and no.value.id in ("By", "Keys", "Navegador"):
            if not hasattr(getattr(vigia, no.value.id), no.attr):
                self.erros.append(f"{self.onde}: {no.value.id}.{no.attr} não existe")
        elif donos and not any(achar(c, no.attr) for c in donos):
            self.erros.append(f"{self.onde}: {ast.unparse(no)} não existe em {'/'.join(c.__name__ for c in donos)}")

    def visit_Call(self, no):
        self.generic_visit(no)
        pos, nomes = no.args, [k.arg for k in no.keywords]
        if None in nomes or any(isinstance(a, ast.Starred) for a in pos):
            return
        if len(pos) == 1 and isinstance(pos[0], ast.Constant) and pos[0].value is ... and not nomes:
            return  # metodo(...): só o nome importa
        if isinstance(no.func, ast.Name):
            alvos = {"Navegador": [N], "iniciar": [N], "SessaoHTTP": [H], "expect": [localizador.expect],
                     "set_expect_timeout": [localizador.set_expect_timeout]}.get(no.func.id, [])
        elif isinstance(no.func, ast.Attribute):
            alvos = [achar(c, no.func.attr) for c in self.tipos(no.func.value)]
            if no.func.attr == "new_context":
                alvos = [C]
                pos = [None] + list(pos)  # Contexto(nav, **opcoes)
        else:
            return
        alvos = [a for a in alvos if a is not None]
        falhas = []
        for a in alvos:
            if isinstance(a, property):
                falhas.append("é uma propriedade, não um método")
                continue
            if a is True or not callable(getattr(a, "__func__", a)):
                return
            a = getattr(a, "__func__", a)
            eu = [None] if inspect.isfunction(a) and "self" in inspect.signature(a).parameters else []
            try:
                inspect.signature(a).bind(*eu, *pos, **dict.fromkeys(nomes))
                return
            except TypeError as e:
                falhas.append(str(e))
        if falhas:
            self.erros.append(f"{self.onde}: {ast.unparse(no)[:90]}: {falhas[0]}")


def arvore(codigo):
    return ast.parse(codigo) if compile(codigo, "doc", "exec", ast.PyCF_ALLOW_TOP_LEVEL_AWAIT | ast.PyCF_ONLY_AST) else None


# ---- testes sem Chrome -------------------------------------------------------------------------------------------
def t_sintaxe():
    erros, n = [], 0
    for doc in DOCS + ["exemplo.py"]:
        for linha, cod in blocos(doc):
            n += 1
            try:
                compile(cod, doc, "exec", ast.PyCF_ALLOW_TOP_LEVEL_AWAIT | ast.PyCF_ONLY_AST)
            except SyntaxError as e:
                erros.append(f"{doc}:{linha + (e.lineno or 1) - 1}: {e.msg}")
    exigir(erros)
    assert n >= 20, f"só achei {n} blocos python"


def t_metodos_dos_blocos():
    erros = []
    for doc in DOCS + ["exemplo.py"]:
        for linha, cod in blocos(doc):
            c = Conferente(f"{doc}:{linha}")
            c.visit(arvore(cod))
            erros += c.erros
    exigir(erros)


def _trechos(doc):
    """Os `trechos` no meio do texto e das tabelas, sem a coluna do Selenium."""
    texto = re.sub(r"^```.*?^```", lambda m: "\n" * m.group(0).count("\n"), ler(doc), flags=re.M | re.S)
    selenium = False
    for i, linha in enumerate(texto.split("\n"), 1):
        if linha.startswith("| Selenium |"):
            selenium = True
        elif not linha.startswith("|"):
            selenium = False
        if selenium:
            linha = linha.split(" | ", 1)[-1]
        for t in re.findall(r"`([^`]+)`", linha):
            yield i, t


def t_metodos_no_texto():
    publicos = {n for c in CLASSES for n in dir(c)} | set(vigia.__all__) | set(dir(aio)) | {"print"}
    exemplos = {"arquivo (1).pdf", "arquivo (1)"}  # nomes de arquivo, não código
    javascript = {"replaceState"}
    erros, n = [], 0
    for doc in DOCS:
        for linha, t in _trechos(doc):
            if t in exemplos or "nav.metodo(" in t:
                continue
            if re.fullmatch(r"[\w.]+\(\)", t) and "." in t:
                t = t[:-1] + "...)"  # `nav.get()` no texto é só o nome do método
            try:
                no = arvore(t)
            except SyntaxError:
                continue
            c = Conferente(f"{doc}:{linha}")
            c.visit(no)
            erros += c.erros
            n += 1
            for x in ast.walk(no):  # `wait_for_url(padrao)`, sem dizer de quem é
                if isinstance(x, ast.Call) and isinstance(x.func, ast.Name) and x.func.id not in publicos | javascript:
                    erros.append(f"{doc}:{linha}: {t}: {x.func.id} não existe")
    exigir(erros)
    assert n > 200, f"só conferi {n} trechos"


def t_tudo_documentado():
    """Cada método público, exceção e opção aparece na referência."""
    ref = ler(REF)
    tem = lambda n: re.search(r"(?<!\w)%s(?!\w)" % re.escape(n), ref)
    internos = {"context_id", "tab", "DISPOSITIVOS", "LIVRE", "ENVIANDO", "RESPONDIDA", "estado", "respondida",
                "encoding", "status_code"}
    faltam = {f"{c.__name__}.{n}" for c in CLASSES for n in dir(c)
              if not n.startswith("_") and n not in internos and not tem(n)}
    faltam |= {n for n in vigia.__all__ if n.endswith("Exception") and not tem(n)}
    exigir(sorted(faltam))


def _tabela(titulo):
    """As linhas da primeira tabela depois do título, sem o cabeçalho."""
    texto = ler(REF)
    assert titulo in texto, f"a referência não tem a seção {titulo!r}"
    linhas = texto.split(titulo, 1)[1].split("\n")
    i = next(k for k, l in enumerate(linhas) if l.startswith("|"))
    out = []
    while linhas[i].startswith("|"):
        out.append([x.strip() for x in linhas[i].strip("|").split(" | ")])
        i += 1
    return out[2:]


def t_opcoes():
    ps = inspect.signature(N).parameters
    doc = {l[0].strip("`"): ast.literal_eval(l[1].strip("`")) for l in _tabela("### Opções do `Navegador`")}
    exigir([f"{k}: a referência diz {doc.get(k, 'nada')!r}, o código {p.default!r}" for k, p in ps.items()
            if k not in doc or doc[k] != p.default] + [f"{k} não existe" for k in doc if k not in ps])


def t_tempos():
    erros, vistos = [], 0
    for metodos, tempo in (l[:2] for l in _tabela("### Tempos de espera")):
        segundos = int(re.match(r"\d+", tempo).group())
        if metodos.startswith("Localizadores"):
            nav = object.__new__(N); nav._iniciar_05()
            real = {"set_default_timeout": nav._timeout_padrao}
        elif metodos.startswith("`expect("):
            real = {"expect": X._padrao}
        else:
            real = {}
            for m in re.findall(r"`(\w+)`", metodos):
                p = inspect.signature(achar(N, m)).parameters["timeout"].default
                real[m] = 0 if p is None else p  # None: o implicitly_wait, que começa em 0
        for m, v in real.items():
            vistos += 1
            if v != segundos:
                erros.append(f"{m}: a referência diz {segundos}, o código {v}")
    exigir(erros)
    assert vistos >= 15, vistos


def t_excecoes():
    import builtins
    nomes = [l[0].strip("`") for l in _tabela("### Exceções")]
    erros = [f"{n} não existe" for n in nomes if not (n in vigia.__all__ or hasattr(builtins, n))]
    for n in vigia.__all__:
        v = getattr(vigia, n)
        if isinstance(v, type) and issubclass(v, Exception) and n not in nomes:
            erros.append(f"{n} falta na tabela")
    exigir(erros)


def t_idiomas():
    """Mesma estrutura nos três: títulos, itens, tabelas, blocos e os métodos usados neles."""
    def forma(doc):
        s = ler(doc)
        fora = re.sub(r"^```.*?^```", "", s, flags=re.M | re.S)
        return {"títulos": [len(m) for m in re.findall(r"^(#+) ", fora, re.M)],
                "itens": [[len(re.findall(r"^- ", p, re.M)), len(re.findall(r"^\|", p, re.M))]
                          for p in re.split(r"^#+ ", fora, flags=re.M)],
                "blocos": [re.findall(r"\.(\w+)\(|(\w+)=", c) for _, c in blocos(doc)],
                "comandos": re.findall(r"^(?:pip|vigia-).*$", s, re.M),
                "opções": sorted(x for x in re.findall(r"`([\w]+(?:=[\w\"]+)?)`", fora))}
    base = forma(READMES[0])
    exigir([f"{d}: {k} diferentes de README.md: {forma(d)[k]} x {base[k]}"[:400] for d in READMES[1:] for k in base
            if forma(d)[k] != base[k]])


def t_numeros():
    """A tabela dos READMEs e a linha de RAM da referência saem dos CSVs de benchmarks/resultados."""
    def dados(modo):
        with open(os.path.join(RAIZ, "benchmarks", "resultados", f"concorrentes_{modo}.csv"), encoding="utf-8") as f:
            return {l["biblioteca"]: l for l in csv.DictReader(f)}
    shell, padrao = dados("shell"), dados("padrao")
    colunas = [("parado_mb", 0), ("pesada_pico_mb", 0), ("abrir_s", 2), ("clicar_ms", 1), ("achar_e_ler_ms", 1)]
    if "achar_e_ler_ms" not in shell["vigia"]:
        colunas[-1] = (next(k for k in shell["vigia"] if k.startswith("achar") and k.endswith("_ms")), 1)
    erros = []
    for doc in READMES:
        vistas = 0
        for linha in re.findall(r"^\| ((?:\*\*)?[A-Za-z]+.*\d MB.*)\|$", ler(doc), re.M):
            cel = [c.strip().replace("*", "") for c in linha.split("|")]
            quem = "vigia-leve" if "leve" in cel[0] else cel[0].split()[0].lower()
            vistas += 1
            for texto, (col, casas) in zip(cel[1:], colunas):
                v, real = float(texto.split()[0].replace(",", ".")), float(shell[quem][col])
                if abs(v - real) > 0.5 * 10 ** -casas + 1e-6:
                    erros.append(f"{doc}: {quem} {col}: {v} no texto, {real} no CSV")
        if vistas != 8:
            erros.append(f"{doc}: {vistas} linhas na tabela")
    linha = re.search(r"^\| RAM parada.*$", ler(REF), re.M).group()
    nums = [int(n) for n in re.findall(r"(\d+) MB", linha)]
    reais = [round(float(padrao[b]["parado_mb"])) for b in ("selenium", "puppeteer", "playwright", "vigia")]
    if nums[:4] != reais:
        erros.append(f"{REF}: RAM parada {nums[:4]}, nos resultados {reais}")
    exigir(erros)


def _ancoras(doc):
    fora = re.sub(r"^```.*?^```", "", ler(doc), flags=re.M | re.S)
    return {re.sub(r"[^\w\- ]", "", t.strip().lower()).replace(" ", "-") for t in re.findall(r"^#+ (.+)$", fora, re.M)}


def t_links():
    erros, n = [], 0
    for doc in DOCS:
        for url in re.findall(r"\]\(([^)\s]+)\)", ler(doc)):
            alvo, _, ancora = url.partition("#")
            m = re.match(r"https://github\.com/newvir/Vigia-Browser/(?:blob|tree)/main/(.+)", alvo)
            if alvo.startswith("http") and not m:
                continue  # site e issues: fora do repositório
            n += 1
            caminho = m.group(1) if m else os.path.normpath(os.path.join(os.path.dirname(doc), alvo)) if alvo else doc
            if not os.path.exists(os.path.join(RAIZ, caminho)):
                erros.append(f"{doc}: {url}: o arquivo não existe")
            elif ancora and ancora not in _ancoras(caminho):
                erros.append(f"{doc}: {url}: a seção não existe")
    exigir(erros)
    assert n >= 20, n


def t_comandos():
    """Opções de linha de comando e arquivos citados existem."""
    fontes = {"vigia.instalar": "vigia/instalar.py", "vigia-instalar": "vigia/instalar.py", "vigia.gravar": "vigia/gravar.py",
              "vigia-gravar": "vigia/gravar.py"}
    erros = []
    for doc in DOCS:
        for linha in ler(doc).split("\n"):
            for prog in re.findall(r"(?:python|pytest) ((?:tests|benchmarks)/[\w/]+\.py)", linha):
                if not os.path.exists(os.path.join(RAIZ, prog)) and prog != "tests/test_060_docs.py":
                    erros.append(f"{doc}: {prog} não existe")
            m = re.search(r"(python -m vigia\.\w+|vigia-(?:instalar|gravar)|python ((?:tests|benchmarks)/[\w/]+\.py))(.*)", linha)
            if not m:
                continue
            arq = fontes.get(m.group(1).split()[-1]) or m.group(2)
            if not arq or not os.path.exists(os.path.join(RAIZ, arq)):
                continue
            for op in re.findall(r"(?<!\w)--[a-z][\w-]+", m.group(3).split("#")[0].split(" e `binario")[0]):
                if f'"{op}"' not in ler(arq):
                    erros.append(f"{doc}: {arq} não tem {op}")
    exigir(erros)


def t_exemplo_py():
    cod, padrao = ler("exemplo.py"), inspect.signature(N).parameters["preset"].default
    for p in re.findall(r'preset "(\w+)"', cod):
        assert p == padrao, f'o comentário diz preset "{p}" e o padrão é "{padrao}"'


def t_keys():
    """As teclas de Keys que a referência cita existem, e ela não diz que faltam teclas."""
    linha = next((l for l in ler(REF).split("\n") if "Keys.ENTER" in l and l.startswith("|")), None)
    assert linha, "a referência não lista as teclas de Keys"
    citadas = [k for k in re.findall(r"`(?:Keys\.)?([A-Z][A-Z0-9_]+)`", linha.split("|")[1])]
    faltam = [k for k in citadas if not hasattr(vigia.Keys, k)]
    assert len(citadas) >= 3 and "só existem" not in linha, linha
    assert not faltam, faltam


# ---- testes com Chrome: os exemplos rodam ------------------------------------------------------------------------
PAGINA = """<!doctype html><meta charset=utf-8><title>Wikipedia</title><h1>Exemplo</h1>
<form action=/busca><input name=search><input name=q></form>
<label>E-mail <input name=user></label><label>Email <input></label><label>Correo <input></label>
<label>Senha <input type=password></label><label>Password <input type=password></label>
<label>Contraseña <input type=password></label>
<button type=button onclick="ok.hidden=false">Entrar</button><button type=button onclick="ok.hidden=false">Sign in</button>
<p id=ok hidden>Bem-vindo Welcome Bienvenido</p>
<a href=/nova target=_blank>Abrir em nova janela</a>
<div class=noticia><h2>Chuva</h2><a href=/n/1>ler</a><i class=autor>Ana</i><time datetime=2026-01-01></time>
<ul class=tags><li>clima<li>sp</ul></div><div class=noticia><h2>Sem link</h2></div>"""


class Site(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        tipo, corpo = "text/html; charset=utf-8", PAGINA.encode()
        if "/api/" in self.path:
            tipo, corpo = "application/json", b'[{"id": 1}]'
        elif self.path.endswith(".pdf"):
            tipo, corpo = "application/pdf", b"%PDF-1.4"
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)
    do_POST = do_GET


def local(cod):
    """Troca os sites dos exemplos pelo servidor local."""
    cod = cod.replace("json={...}", "json={'a': 1}")  # as reticências são do texto
    return re.sub(r"https://(?:www\.)?(?:site\.com|sitio\.com|wikipedia\.org|google\.com|example\.com)", BASE, cod)


def com_chrome():
    """Navegador() dos exemplos, sem binario=, usa o Chrome do teste."""
    os.environ["VIGIA_CHROME"] = CHROME


def rodar(cod, **nomes):
    amb = dict({"Navegador": N, "By": vigia.By, "Keys": vigia.Keys, "expect": vigia.expect, "re": re}, **nomes)
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida):
        exec(compile(local(cod), "doc", "exec"), amb)
    amb["saida"] = saida.getvalue()
    return amb


def t_vivo_readmes():
    com_chrome()
    for doc in READMES:
        bs = [c for _, c in blocos(doc)]
        assert len(bs) == 4, f"{doc}: {len(bs)} blocos python"
        assert "Wikipedia" in rodar(bs[0])["saida"], doc
        assert os.path.exists("resultado.png") or os.path.exists("result.png"), doc
        with N() as nav:
            nav.get(BASE + "/")
            amb = rodar(bs[1], nav=nav)
            try:
                assert nav.execute_script("return fetch('/api/%s').then(r => r.text()) && 1") == 1
                assert amb["nav2"].title == "Wikipedia", f"{doc}: {amb['nav2'].title!r}"
            finally:
                amb["nav2"].quit()
        amb = rodar(bs[2])
        assert (amb.get("noticias") or amb.get("news")) == [{"id": 1}], doc
        funcoes = [v for k, v in rodar(bs[3]).items() if k.startswith("test_")]
        with N() as nav:
            for fn in funcoes:
                fn(nav.new_incognito_tab())
        assert funcoes, doc


def t_vivo_exemplo():
    com_chrome()
    assert "Wikipedia" in rodar(ler("exemplo.py"))["saida"]


def _bloco_ref(marca):
    return next(c for _, c in blocos(REF) if marca in c)


def t_vivo_referencia():
    """Os blocos da referência que são programas inteiros ou quase."""
    com_chrome()
    assert "Exemplo" in rodar(_bloco_ref("nav.save_screenshot(\"tela.png\")"))["saida"]
    assert "Exemplo" in rodar(_bloco_ref("from vigia.aio import iniciar"))["saida"]
    with N() as nav:
        nav.get(BASE + "/")
        rodar(_bloco_ref("def test_login(aba)"))["test_login"](nav.new_incognito_tab(BASE))
        nav.switch_to_tab(nav.tabs[0])
        linhas = nav.extract_all(".noticia", ast.literal_eval(
            re.search(r'extract_all\("\.noticia", (\{.*?\})\)', _bloco_ref('"data": "time@datetime"'), re.S).group(1)))
        assert linhas[0] == {"titulo": "Chuva", "autor": "Ana", "data": "2026-01-01", "link": BASE + "/n/1",
                             "tags": ["clima", "sp"]}, linhas
        try:
            import pydantic  # noqa: F401
        except ImportError:
            pass
        else:
            bloco = _bloco_ref("class Noticia(BaseModel)")
            assert [x.titulo for x in rodar(bloco, nav=nav)["noticias"]] == ["Chuva"]
        rodar(_bloco_ref("nav.start_har()"), nav=nav)
        nav.unroute()
        rodar(_bloco_ref("nav.http.download("), nav=nav, conta1=nav.new_context(), url=BASE + "/api/x")
        assert os.path.exists("baixados/relatorio.pdf")


def t_vivo_textos():
    """O que as tabelas de exceções e de problemas dizem."""
    com_chrome()

    def lanca(tipo, fn, trecho=""):
        try:
            fn()
        except tipo as e:
            assert trecho in str(e), f"{trecho!r} não está em {e}"
        else:
            raise AssertionError(f"não lançou {tipo.__name__}: {trecho}")
    with N(timeout=30) as nav:
        nav.get(BASE + "/")
        lanca(vigia.NoSuchElementException, lambda: nav.find_element(vigia.By.ID, "nao"))
        lanca(vigia.ElementNotInteractableException, lambda: nav.find_element(vigia.By.ID, "ok").click())
        lanca(vigia.StrictModeViolation, lambda: nav.locator(".noticia").click())
        lanca(vigia.JavascriptException, lambda: nav.execute_script("return naoexiste.x"))
        lanca(vigia.CDPError, lambda: nav.get("http://127.0.0.1:1/"), "net::ERR_")
        lanca(TimeoutError, lambda: nav.locator("#nao").click(timeout=0.2), "não achou")
        lanca(AssertionError, lambda: vigia.expect(nav.locator("#nao")).to_be_visible(timeout=0.2))
        nav.get(BASE + "/")
        el = nav.find_element(vigia.By.TAG_NAME, "h1")
        assert el.screenshot_as_png()[:4] == b"\x89PNG"
        nav.get(BASE + "/outra")
        lanca(vigia.StaleElementReferenceException, lambda: el.text)
        with nav.expect_page() as info:
            nav.get_by_text("Abrir em nova janela").click()
        assert info.value in nav.tabs and nav.current_tab is not info.value
        for d in re.findall(r'"(iPhone 13|Pixel 7|iPad)"', ler(REF)):
            nav.emulate_device(d)
    if "headless-shell" in os.path.basename(CHROME):
        lanca(ValueError, lambda: N(headless=False), "não abre janela")
    if os.name == "posix":  # a mensagem do sistema chega ao usuário, como a seção Problemas comuns promete
        with open("falso", "w") as f:
            f.write("#!/bin/sh\necho 'error while loading shared libraries: libnss3.so' >&2\nexit 127\n")
        os.chmod("falso", 0o755)
        lanca(RuntimeError, lambda: N(os.path.abspath("falso")), "libnss3.so")


def main():
    global CHROME, BASE
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    testes = [(k[2:], v) for k, v in globals().items() if k.startswith("t_") and (a.chrome or "vivo" not in k)]
    if a.chrome:
        CHROME = os.path.abspath(a.chrome)
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        BASE = f"http://127.0.0.1:{srv.server_port}"
    falhas, volta = [], os.getcwd()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as pasta:
        os.chdir(pasta)
        for nome, fn in testes:
            try:
                fn()
                print(f"ok    {nome}", flush=True)
            except Exception as e:  # noqa: BLE001
                falhas.append(nome)
                print(f"FALHA {nome}: {type(e).__name__}: {e}", flush=True)
        os.chdir(volta)
    print(f"\n{len(testes) - len(falhas)}/{len(testes)} passaram" + (f". Falhas: {falhas}" if falhas else ""))
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
