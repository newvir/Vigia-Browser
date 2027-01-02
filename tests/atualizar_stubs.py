#!/usr/bin/env python3
"""Compara os tipos (vigia/*.pyi) com o código em execução e aponta o que falta, sobra ou mudou.

    python tests/atualizar_stubs.py              # só aponta; sai com erro se houver divergência
    python tests/atualizar_stubs.py --escrever   # acrescenta o que falta, corrige parâmetros e padrões e refaz o aio.pyi

O --escrever aproveita os tipos que já estão no stub e põe Any no que é novo: troque os Any pelos tipos certos e rode
de novo (o aio.pyi é gerado dos outros, não edite à mão). O que sobra no stub e as funções com @overload ficam para você.
Não abre o Chrome. Só biblioteca padrão.
"""
import argparse
import ast
import importlib
import inspect
import os
import sys

RAIZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PACOTE = os.path.join(RAIZ, "vigia")
sys.path.insert(0, RAIZ)

MODULOS = ["cdp", "flags", "instalar", "gravar", "cliente_http", "contexto", "recursos", "localizador", "navegador"]
SEM_STUB = {"pytest_plugin"}            # só fixtures e ganchos do pytest: nada para importar
ONDE_ESCREVER = {"Tab": "_MembrosDaAba"}   # o que a Tab define entra nesta classe do stub, e o Navegador herda dela
# Funções que repassam **kwargs: o stub mostra os parâmetros do alvo, para o autocompletar. {} = o que fica de fora.
REPASSA = {
    "navegador.Navegador.new_context": ("contexto.Contexto.__init__", {"nav"}),
    "localizador.LocalizadorMixin.get_by_role": ("localizador.Locator.get_by_role", set()),
    "localizador.FrameLocator.get_by_role": ("localizador.Locator.get_by_role", set()),
    **{f"cliente_http.SessaoHTTP.{m}": ("cliente_http.SessaoHTTP.request", {"metodo"})
       for m in ("get", "post", "put", "patch", "delete", "head", "options")},
    "aio.iniciar": ("navegador.Navegador.__init__", set()),
    "aio.conectar": ("navegador.Navegador.conectar", set()),
}
P = inspect.Parameter
VAZIO = P.empty


def _mod(nome):
    return importlib.import_module("vigia" if nome == "__init__" else f"vigia.{nome}")


def _publico(nome):
    return not nome.startswith("_")


# ---- o lado da execução (inspect) ----------------------------------------------------------------------------
def _objeto(caminho):
    partes = caminho.split(".")
    o = _mod(partes[0])
    for x in partes[1:]:
        o = getattr(o, x)
    return o


def _params(fn, metodo):
    ps = list(inspect.signature(fn).parameters.values())
    return ps[1:] if metodo else ps


def params_execucao(caminho, membro, metodo):
    """Parâmetros (sem o self) que o stub deve ter, já com os **kwargs trocados pelos do alvo em REPASSA."""
    if isinstance(membro, (staticmethod, classmethod)):
        metodo = metodo and isinstance(membro, classmethod)
        membro = membro.__func__
    ps = _params(membro, metodo)
    alvo = REPASSA.get(caminho)
    if alvo and any(p.kind is P.VAR_KEYWORD for p in ps):
        posicionais = any(p.kind is P.VAR_POSITIONAL for p in ps)
        ps = [p for p in ps if p.kind not in (P.VAR_KEYWORD, P.VAR_POSITIONAL)]
        fora = {p.name for p in ps} | alvo[1]
        f = _objeto(alvo[0])
        for p in _params(f, not inspect.ismethod(f) and "." in alvo[0][alvo[0].index(".") + 1:]):
            if p.name not in fora:
                ps.append(p if posicionais else p.replace(kind=P.KEYWORD_ONLY))
    # parâmetro interno com padrão (request(..., _stream=False)) não entra nos tipos
    return [p for p in ps if _publico(p.name) or p.default is VAZIO]


def atributos_do_codigo(modulo):
    """{classe: nomes públicos que ela guarda em self}. Sem instância, o inspect não os vê: saem do código-fonte."""
    with open(os.path.join(PACOTE, modulo + ".py"), encoding="utf-8") as f:
        arvore = ast.parse(f.read())
    out = {}
    for c in arvore.body:
        if isinstance(c, ast.ClassDef):
            out[c.name] = {n.attr for n in ast.walk(c) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store)
                           and isinstance(n.value, ast.Name) and n.value.id == "self" and _publico(n.attr)}
    return out


# ---- o lado do stub (ast) ------------------------------------------------------------------------------------
class Stubs:
    def __init__(self):
        self.fonte, self.arvore = {}, {}
        for m in [*MODULOS, "aio", "__init__"]:
            caminho = os.path.join(PACOTE, m + ".pyi")
            if os.path.exists(caminho):
                with open(caminho, encoding="utf-8") as f:
                    self.fonte[m] = f.read()
                self.arvore[m] = ast.parse(self.fonte[m])
        self.classes = {c.name: (m, c) for m in MODULOS if m in self.arvore for c in self.arvore[m].body
                        if isinstance(c, ast.ClassDef)}

    def membros(self, corpo):
        out = {}
        for n in corpo:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out.setdefault(n.name, []).append(n)
            elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name):
                out[n.target.id] = [n]
            elif isinstance(n, ast.ClassDef):
                out[n.name] = [n]
        return out

    def achar(self, classe, nome):
        """Procura o membro na classe do stub e nas de que ela herda. Devolve [(módulo, nó), ...] ou []."""
        if classe not in self.classes:
            return []
        m, c = self.classes[classe]
        nos = self.membros(c.body).get(nome)
        if nos:
            return [(m, n) for n in nos]
        for b in c.bases:
            r = self.achar(b.id, nome) if isinstance(b, ast.Name) else []
            if r:
                return r
        return []


def params_stub(no, metodo):
    """[(nome, tipo, nó do padrão ou None, nó da anotação)] de um def do stub."""
    a = no.args
    pos = [(x, P.POSITIONAL_ONLY) for x in a.posonlyargs] + [(x, P.POSITIONAL_OR_KEYWORD) for x in a.args]
    padroes = [None] * (len(pos) - len(a.defaults)) + list(a.defaults)
    out = [(x.arg, k, d, x.annotation) for (x, k), d in zip(pos, padroes)]
    if metodo:
        out = out[1:]
    if a.vararg:
        out.append((a.vararg.arg, P.VAR_POSITIONAL, None, a.vararg.annotation))
    out += [(x.arg, P.KEYWORD_ONLY, d, x.annotation) for x, d in zip(a.kwonlyargs, a.kw_defaults)]
    if a.kwarg:
        out.append((a.kwarg.arg, P.VAR_KEYWORD, None, a.kwarg.annotation))
    return out


def _decoradores(no):
    return {d.id for d in getattr(no, "decorator_list", []) if isinstance(d, ast.Name)}


def _valor(no, modulo):
    """O valor de um padrão escrito no stub ("seguro", By.CSS_SELECTOR, 1 << 16), visto do módulo .py."""
    return eval(compile(ast.Expression(no), modulo, "eval"), dict(vars(_mod(modulo))))  # noqa: S307  (nosso arquivo)


def _igual(a, b):
    return type(a) is type(b) and a == b


def comparar_funcao(nos, modulo, esperado, metodo):
    """Diferenças entre os def do stub (mais de um = @overload) e os parâmetros da execução."""
    dif = []
    for no in nos:
        tem = params_stub(no, metodo)
        nomes, quer = [t[0] for t in tem], [p.name for p in esperado]
        faltam, sobram = [n for n in quer if n not in nomes], [n for n in nomes if n not in quer]
        if faltam:
            dif.append("falta no stub o parâmetro " + ", ".join(faltam))
        if sobram:
            dif.append("o stub tem um parâmetro que o código não tem: " + ", ".join(sobram))
        if faltam or sobram:
            continue
        if nomes != quer:
            dif.append(f"a ordem dos parâmetros mudou: no código é {', '.join(quer)}")
            continue
        for (nome, tipo, padrao, _), p in zip(tem, esperado):
            if len(nos) == 1 and tipo is not p.kind:
                dif.append(f"{nome}: no código é {p.kind.description}; no stub, {tipo.description}")
            if padrao is None:
                if p.default is not VAZIO and len(nos) == 1:
                    dif.append(f"{nome}: falta no stub o padrão {p.default!r}")
            elif p.default is VAZIO:
                dif.append(f"{nome}: no código é obrigatório, no stub tem padrão")
            elif not _igual(_valor(padrao, modulo), p.default):
                dif.append(f"{nome}: o padrão no código é {p.default!r}; no stub, {ast.unparse(padrao)}")
    return list(dict.fromkeys(dif))


# ---- a comparação --------------------------------------------------------------------------------------------
class Problema:
    def __init__(self, caminho, texto, arquivo=None, sugestao=None, troca=None, dentro=None):
        self.caminho, self.texto, self.arquivo = caminho, texto, arquivo
        self.sugestao, self.troca, self.dentro = sugestao, troca, dentro   # linhas novas; nó trocado; classe do stub

    def __str__(self):
        s = f"{self.caminho}: {self.texto}"
        if self.sugestao:
            onde = f"vigia/{self.arquivo}.pyi" + (f", class {self.dentro}" if self.dentro else "")
            s += f"\n    escreva em {onde}:\n" + "\n".join("      " + x for x in self.sugestao)
        return s


def _simples(valor):
    nome = type(valor).__name__
    return nome if nome in ("bool", "int", "float", "str", "bytes") else "Any"


def _texto(no):
    s = ast.unparse(no)
    return s.replace("'", '"') if '"' not in s else s


def _escrever_def(nome, ps, retorno, metodo, recuo, assincrona=False):
    """Linhas de um def de stub. ps: [(nome, tipo, padrão em texto ou None, anotação em texto)]."""
    partes = ["self"] if metodo is True else [metodo] if metodo else []
    estrela = False
    for n, k, d, a in ps:
        if k is P.VAR_POSITIONAL:
            estrela = True
        elif k is P.KEYWORD_ONLY and not estrela:
            partes.append("*")
            estrela = True
        partes.append({P.VAR_POSITIONAL: "*", P.VAR_KEYWORD: "**"}.get(k, "") + f"{n}: {a}" + (f" = {d}" if d else ""))
    linha = f"{recuo}{'async ' if assincrona else ''}def {nome}("
    margem, linhas = " " * len(linha), []
    for i, x in enumerate(partes):
        x += "," if i < len(partes) - 1 else f") -> {retorno}: ..."
        if len(linha) + len(x) > 119 and linha.strip() and i:
            linhas.append(linha.rstrip())
            linha = margem
        linha += x + " "
    if not partes:
        linha += f") -> {retorno}: ..."
    return [*linhas, linha.rstrip()]


def _sugerir(nome, esperado, metodo, no, modulo, recuo):
    """O def certo, com as anotações que o stub já tinha (ou Any)."""
    velho = {n: (a, d) for n, _, d, a in params_stub(no, bool(metodo))} if no is not None else {}
    ps = []
    for p in esperado:
        a, d = velho.get(p.name, (None, None))
        anot = _texto(a) if a is not None else _simples(p.default)
        if p.default is VAZIO:
            padrao = None
        elif d is not None and _igual(_valor(d, modulo), p.default):
            padrao = _texto(d)
        else:
            r = p.default.__name__ if isinstance(p.default, type) else repr(p.default)
            padrao = r.replace("'", '"') if '"' not in r else r
        ps.append((p.name, p.kind, padrao, anot))
    ret = _texto(no.returns) if no is not None and no.returns else "None" if nome == "__init__" else "Any"
    return _escrever_def(nome, ps, ret, metodo, recuo)


def _conferir_membro(st, problemas, caminho, membro, nos, modulo_stub, dentro, metodo):
    """Um método, propriedade ou função contra o que o stub tem (nos = [(módulo, nó)])."""
    nome, recuo = caminho.rsplit(".", 1)[1], "    " if metodo else ""
    if isinstance(membro, property):
        if not nos:
            problemas.append(Problema(caminho, "propriedade sem tipo", modulo_stub,
                                      ["    @property", f"    def {nome}(self) -> Any: ..."], dentro=dentro))
        elif "property" not in _decoradores(nos[0][1]):
            problemas.append(Problema(caminho, "no código é uma propriedade; no stub, não", nos[0][0]))
        return
    if isinstance(membro, type) or not callable(getattr(membro, "__func__", membro)):
        if not nos:
            problemas.append(Problema(caminho, "atributo sem tipo", modulo_stub, [f"{recuo}{nome}: {_simples(membro)}"],
                                      dentro=dentro))
        return
    esperado = params_execucao(caminho, membro, metodo)
    primeiro = ("cls" if isinstance(membro, classmethod) else None if isinstance(membro, staticmethod) else True) \
        if metodo else None
    decorador = [f"{recuo}@{type(membro).__name__}"] if isinstance(membro, (classmethod, staticmethod)) else []
    if not nos:
        problemas.append(Problema(caminho, "falta no stub", modulo_stub, decorador +
                                  _sugerir(nome, esperado, primeiro, None, modulo_stub, recuo), dentro=dentro))
        return
    m, defs = nos[0][0], [n for _, n in nos]
    if any(not isinstance(n, ast.FunctionDef) or "property" in _decoradores(n) for n in defs):
        problemas.append(Problema(caminho, "no código é um método; no stub, não", m))
        return
    dif = comparar_funcao(defs, m, esperado, bool(primeiro))
    if dif:
        um = defs[0] if len(defs) == 1 else None
        nova = _sugerir(nome, esperado, primeiro, um, m, recuo) if um is not None else None
        problemas.append(Problema(caminho, "; ".join(dif), m, nova, troca=um))


def comparar(st=None):
    """Todas as divergências entre os .pyi (menos o aio, que é gerado) e o código."""
    st = st or Stubs()
    problemas, vistos = [], set()
    atributos = {m: atributos_do_codigo(m) for m in MODULOS}
    for arq in sorted(os.listdir(PACOTE)):
        nome = arq[:-3]
        if arq.endswith(".py") and nome not in {*MODULOS, *SEM_STUB, "aio", "__init__"}:
            problemas.append(Problema(f"vigia/{arq}", "módulo novo sem tipos: crie o .pyi e ponha o nome em MODULOS "
                                      "(ou em SEM_STUB) de tests/atualizar_stubs.py"))
    for m in MODULOS:
        if m not in st.arvore:
            problemas.append(Problema(f"vigia/{m}.pyi", "o arquivo não existe"))
            continue
        mod, topo = _mod(m), st.membros(st.arvore[m].body)
        with open(os.path.join(PACOTE, m + ".py"), encoding="utf-8") as f:
            constantes = {t.id for n in ast.parse(f.read()).body if isinstance(n, ast.Assign) for t in n.targets
                          if isinstance(t, ast.Name) and _publico(t.id) and t.id != "log"}
        for nome in sorted(constantes - set(topo)):
            problemas.append(Problema(f"{m}.{nome}", "constante sem tipo", m,
                                      [f"{nome}: {_simples(getattr(mod, nome))}"]))
        proprios = {n: o for n, o in vars(mod).items() if getattr(o, "__module__", None) == mod.__name__}
        for nome, o in proprios.items():
            if inspect.isfunction(o) and _publico(nome):
                _conferir_membro(st, problemas, f"{m}.{nome}", o, [(m, n) for n in topo.get(nome, [])], m, None, False)
            elif inspect.isclass(o) and (_publico(nome) or nome in topo):
                if nome not in topo:
                    problemas.append(Problema(f"{m}.{nome}", "classe sem tipos", m, [f"class {nome}:", "    pass"]))
                    continue
                _conferir_classe(st, problemas, vistos, atributos, m, o)
        for nome in topo:   # o que sobrou no stub
            if not hasattr(mod, nome) and _publico(nome):
                problemas.append(Problema(f"{m}.{nome}", "está no stub, mas não existe mais no código"))
    _conferir_init(st, problemas)
    return problemas


def _conferir_classe(st, problemas, vistos, atributos, modulo, cls):
    instancia = set()
    for k in cls.__mro__:
        if not k.__module__.startswith("vigia"):
            continue
        mk = k.__module__.rsplit(".", 1)[-1]
        alvo = ONDE_ESCREVER.get(k.__name__, k.__name__)
        alvo = alvo if alvo in st.classes else cls.__name__
        mstub = st.classes[alvo][0]
        instancia |= atributos[mk].get(k.__name__, set())
        nomes = {n: v for n, v in vars(k).items() if _publico(n) or n == "__init__"}
        if k.__name__ == "_Expect":   # expect(x).not_to_*: existem em execução pelo __getattr__
            nomes.update({"not_" + n: v for n, v in list(nomes.items()) if n.startswith("to_")})
        for nome, v in nomes.items():
            chave = (cls.__name__, k.__name__, nome)
            if chave in vistos or k is not cls and nome == "__init__":
                continue
            vistos.add(chave)
            if inspect.getattr_static(cls, nome, v) is not v:
                continue   # uma classe mais próxima redefine este membro: ela é que vale
            dentro = cls.__name__ if nome == "__init__" else alvo
            _conferir_membro(st, problemas, f"{mk}.{k.__name__}.{nome}", v, st.achar(cls.__name__, nome),
                             mstub, dentro, True)
        for nome in sorted(atributos[mk].get(k.__name__, set()) - set(dir(cls))):
            if not st.achar(cls.__name__, nome):
                problemas.append(Problema(f"{mk}.{k.__name__}.{nome}", "atributo sem tipo", mstub, [f"    {nome}: Any"],
                                          dentro=alvo))
    for c in {cls.__name__, ONDE_ESCREVER.get(cls.__name__, cls.__name__)}:
        for nome in st.membros(st.classes[c][1].body):
            base = nome[4:] if nome.startswith("not_to_") and cls.__name__ == "_Expect" else nome
            if not hasattr(cls, base) and nome not in instancia:
                problemas.append(Problema(f"{modulo}.{cls.__name__}.{nome}",
                                          "está no stub, mas não existe mais no código"))


def _conferir_init(st, problemas):
    import vigia
    no = st.arvore.get("__init__")
    if no is None:
        problemas.append(Problema("vigia/__init__.pyi", "o arquivo não existe"))
        return
    nomes = {a.asname for n in no.body if isinstance(n, ast.ImportFrom) for a in n.names if a.asname}
    todos = next((ast.literal_eval(n.value) for n in no.body if isinstance(n, ast.Assign)
                  and isinstance(n.targets[0], ast.Name) and n.targets[0].id == "__all__"), [])
    for nome in sorted(set(vigia.__all__) ^ set(todos)):
        problemas.append(Problema(f"vigia.__all__: {nome}", "está só em um dos dois (__init__.py e __init__.pyi)"))
    for nome in sorted(set(vigia.__all__) - nomes):
        problemas.append(Problema(f"vigia.{nome}", "está no __all__, mas o __init__.pyi não importa (from .x import A as A)"))
    for nome in vigia.__all__:
        if not hasattr(vigia, nome):
            problemas.append(Problema(f"vigia.{nome}", "está no __all__, mas não existe no pacote"))


# ---- aio.pyi: gerado dos outros stubs ------------------------------------------------------------------------
ASYNC = ["LocalizadorMixin", "_Scope", "TabExtras", "_MembrosDaAba", "Tab", "Frame", "ElementoExtras", "Element",
         "ShadowRoot", "Mouse", "Teclado", "NavegadorExtras", "Navegador", "Locator", "FrameLocator", "_Expect",
         "Contexto", "SessaoHTTP", "Resposta"]


def _nome_async(n):
    return f"_{n.lstrip('_')}Async"


class _ParaAsync(ast.NodeTransformer):
    """Troca Tab por _TabAsync etc. Callbacks e gerenciadores de contexto ficam como são: o vigia.aio não os embrulha."""

    def visit_Name(self, no):
        return ast.Name(_nome_async(no.id)) if no.id in ASYNC else no

    def visit_Subscript(self, no):
        if isinstance(no.value, ast.Name) and no.value.id in ("Callable", "AbstractContextManager"):
            return no
        return self.generic_visit(no)


def _amostras():
    """Um objeto de cada classe (sem Chrome), para perguntar ao vigia.aio o que ele faz com cada método."""
    from vigia import cliente_http, contexto, localizador as l, navegador as n, recursos as r
    vazio = object.__new__
    aba, nav, loc = vazio(n.Tab), vazio(n.Navegador), l.Locator(None, [])
    nav.__dict__["current_tab"] = aba
    return {"LocalizadorMixin": aba, "_Scope": aba, "TabExtras": aba, "_MembrosDaAba": aba, "Tab": aba,
            "Frame": vazio(n.Frame), "ElementoExtras": vazio(n.Element), "Element": vazio(n.Element),
            "ShadowRoot": vazio(r.ShadowRoot), "Mouse": vazio(r.Mouse), "Teclado": vazio(r.Teclado),
            "NavegadorExtras": nav, "Navegador": nav, "Locator": loc, "FrameLocator": l.FrameLocator(None, "x"),
            "_Expect": l._Expect(loc), "Contexto": vazio(contexto.Contexto),
            "SessaoHTTP": vazio(cliente_http.SessaoHTTP), "Resposta": vazio(cliente_http.Resposta)}


def _eh_async(obj, nome):
    """O vigia.aio devolve uma corrotina para este membro? (montar localizadores é síncrono)"""
    from vigia.aio import Async
    if nome not in dir(obj) and not (nome.startswith("not_to_") and nome[4:] in dir(obj)):
        return True   # sobrou no stub: comparar() já aponta
    v = getattr(Async(obj), nome)
    if inspect.iscoroutine(v):
        v.close()
        return True
    return inspect.iscoroutinefunction(v)


def gerar_aio(st=None):
    """O texto do aio.pyi: os mesmos membros, com os métodos async e as propriedades devolvendo uma corrotina."""
    st = st or Stubs()
    tr, amostras = _ParaAsync(), _amostras()

    def anot(no, trocar=True):
        # a árvore do stub é usada de novo: troca os nomes numa cópia
        return _texto(tr.visit(ast.parse(ast.unparse(no), mode="eval").body) if trocar else no)

    def assinatura(no, metodo):
        return [(n, k, _texto(d) if d is not None else None, anot(a)) for n, k, d, a in params_stub(no, metodo)]

    corpo = []
    for nome in ASYNC:
        cls = st.classes[nome][1]
        bases = [_nome_async(b.id) for b in cls.bases if isinstance(b, ast.Name) and b.id in ASYNC] or ["Async"]
        corpo += ["", "@type_check_only", f"class {_nome_async(nome)}({', '.join(bases)}):"]
        antes = len(corpo)
        for n in cls.body:
            if isinstance(n, ast.AnnAssign):
                corpo.append(f"    {n.target.id}: {anot(n.annotation)}")
            elif isinstance(n, ast.FunctionDef) and _publico(n.name) and "classmethod" not in _decoradores(n):
                espera, dec = _eh_async(amostras[nome], n.name), _decoradores(n)
                ret = anot(n.returns)
                if n.name.startswith("expect_"):  # async with nav.expect_page() as info: info.value é uma aba do aio
                    espera, ret = False, "AbstractAsyncContextManager[" + ("Navegacao" if "Navegacao" in ret else "Any") + "]"
                elif n.name == "http" or (n.name == "locator" and nome.startswith("Element")):  # montados na hora (_Pronto)
                    espera = False
                corpo += ["    @overload"] if "overload" in dec else []
                if "property" in dec:
                    ret = f"Coroutine[Any, Any, {ret}]" if espera else ret
                    corpo += ["    @property", f"    def {n.name}(self) -> {ret}: ..."]
                else:
                    corpo += _escrever_def(n.name, assinatura(n, True), ret, True, "    ", espera)
        if nome in ("Navegador", "Contexto"):   # os que o __aexit__ sabe fechar
            corpo += ["    async def __aenter__(self) -> Self: ...", "    async def __aexit__(self, *exc: object) -> None: ..."]
        if len(corpo) == antes:
            corpo[-1] += " ..."
    fim = [""]
    ex = st.membros(st.arvore["localizador"].body)["expect"][0]
    fim += _escrever_def("expect", assinatura(ex, False), "_ExpectAsync", None, "")
    ini = next(n for _, n in st.achar("Navegador", "__init__"))
    fim += _escrever_def("iniciar", assinatura(ini, True), "_NavegadorAsync", None, "", True)
    con = next(n for _, n in st.achar("Navegador", "conectar"))
    ps = assinatura(con, True)   # aio.conectar(endereco, **kwargs): o resto só por nome
    ps[1:] = [(nome, P.KEYWORD_ONLY, *resto) for nome, _, *resto in ps[1:]]
    fim += _escrever_def("conectar", ps, "_NavegadorAsync", None, "", True)
    publicas = [n for n in ASYNC if n not in ("LocalizadorMixin", "_Scope", "TabExtras", "_MembrosDaAba", "ElementoExtras",
                                              "NavegadorExtras")]
    base = ["", "# Em execução só existe esta classe: ela embrulha qualquer objeto do vigia.", "class Async:"]
    for n in publicas:
        base += ["    @overload", f"    def __new__(cls, obj: {n}) -> {_nome_async(n)}: ..."]
    texto = base + corpo + fim
    return "\n".join([
        "# GERADO por `python tests/atualizar_stubs.py --escrever` a partir dos outros .pyi. Não edite à mão.",
        "# As classes _...Async só existem nos tipos. Para anotar uma função sua:",
        "#     from typing import TYPE_CHECKING",
        "#     if TYPE_CHECKING:",
        "#         from vigia.aio import _NavegadorAsync",
        "#     async def entrar(nav: \"_NavegadorAsync\") -> None: ...",
        *_imports(st, texto), *texto, ""])


def _imports(st, linhas):
    """Os import de que o texto gerado precisa, achados nos stubs de onde os nomes vieram."""
    usados = {n.id for n in ast.walk(ast.parse("\n".join(linhas))) if isinstance(n, ast.Name)}
    origem = {"Coroutine": "collections.abc", "AbstractAsyncContextManager": "contextlib", "Any": "typing", "overload": "typing", "type_check_only": "typing",
              "Self": "typing_extensions"}
    for m in MODULOS:
        for n in st.arvore[m].body:
            alvo = n.target if isinstance(n, ast.AnnAssign) else n.targets[0] if isinstance(n, ast.Assign) else None
            if isinstance(n, ast.ClassDef):
                origem[n.name] = "." + m
            elif isinstance(alvo, ast.Name):
                origem[alvo.id] = "." + m
            elif isinstance(n, ast.ImportFrom) and not n.level:
                origem.update({a.name: n.module for a in n.names})
    por = {}
    for n in usados & set(origem):
        por.setdefault(origem[n], []).append(n)
    return [f"from {m} import {', '.join(sorted(ns))}" for m, ns in sorted(por.items(), key=lambda x: (x[0][0] == ".", x[0]))]


def aio_em_dia(st=None):
    st = st or Stubs()
    return "aio" in st.fonte and ast.dump(st.arvore["aio"]) == ast.dump(ast.parse(gerar_aio(st)))


def conferir_aio(st=None):
    """As funções públicas do aio.py e os parâmetros delas contra o aio.pyi."""
    st, problemas = st or Stubs(), []
    if "aio" not in st.arvore:
        return [Problema("vigia/aio.pyi", "o arquivo não existe; rode com --escrever")]
    mod, topo = _mod("aio"), st.membros(st.arvore["aio"].body)
    for nome, o in vars(mod).items():
        if inspect.isfunction(o) and _publico(nome) and o.__module__ == mod.__name__:
            if nome not in topo:
                problemas.append(Problema(f"aio.{nome}", "falta no stub: ensine gerar_aio() a escrevê-la"))
                continue
            no = topo[nome][0]
            dif = comparar_funcao(topo[nome], "aio", params_execucao(f"aio.{nome}", o, False), False)
            if isinstance(no, ast.AsyncFunctionDef) != inspect.iscoroutinefunction(o):
                dif.append("async no código e no stub não batem")
            problemas += [Problema(f"aio.{nome}", d) for d in dif]
    if not aio_em_dia(st):
        problemas.append(Problema("vigia/aio.pyi", "desatualizado em relação aos outros .pyi; rode "
                                  "`python tests/atualizar_stubs.py --escrever`"))
    return problemas


# ---- escrever ------------------------------------------------------------------------------------------------
def escrever(problemas, st):
    """Aplica as sugestões. Devolve quantas. De baixo para cima, para os números de linha continuarem valendo."""
    por_arquivo, feitos = {}, set()
    for p in problemas:
        if p.sugestao and p.arquivo in st.arvore:
            chave = (p.arquivo, p.dentro, tuple(p.sugestao))
            if chave in feitos:
                continue
            feitos.add(chave)
            if p.troca is not None:
                ini, fim = p.troca.lineno - 1, p.troca.end_lineno
            elif p.dentro:
                ini = fim = st.classes[p.dentro][1].end_lineno
            else:
                ini = fim = st.arvore[p.arquivo].body[-1].end_lineno
            por_arquivo.setdefault(p.arquivo, []).append((ini, fim, p))
    for m, itens in por_arquivo.items():
        linhas = st.fonte[m].splitlines()
        for ini, fim, p in sorted(itens, key=lambda x: (x[0], x[1]), reverse=True):
            if p.dentro and p.troca is None and linhas[ini - 1].rstrip().endswith(": ...") \
                    and linhas[ini - 1].startswith("class "):
                linhas[ini - 1] = linhas[ini - 1].rstrip()[:-4]   # class X: ...  ->  class X:
            linhas[ini:fim] = p.sugestao
        texto = "\n".join(linhas) + "\n"
        arv = ast.parse(texto)
        if not any(isinstance(n, ast.ImportFrom) and n.module == "typing" and any(a.name == "Any" for a in n.names)
                   for n in arv.body) and "Any" in {n.id for n in ast.walk(arv) if isinstance(n, ast.Name)}:
            i = next(i for i, x in enumerate(linhas) if not x.startswith("#"))
            linhas.insert(i, "from typing import Any")
            texto = "\n".join(linhas) + "\n"
        _gravar(m, texto)
    return len(feitos)


def _gravar(modulo, texto):
    with open(os.path.join(PACOTE, modulo + ".pyi"), "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--escrever", action="store_true", help="corrige os .pyi em vez de só apontar")
    a = ap.parse_args()
    if a.escrever:
        st = Stubs()
        antes = comparar(st)
        for p in antes:
            print("-", p.caminho + ":", p.texto)
        n = escrever(antes, st)
        st = Stubs()
        if not aio_em_dia(st):
            _gravar("aio", gerar_aio(st))
            print("- vigia/aio.pyi refeito")
        print(f"{n} correção(ões) escrita(s). Troque os Any novos pelos tipos certos." if n else "nada a acrescentar.")
    st = Stubs()
    sobra = comparar(st) + conferir_aio(st)
    for p in sobra:
        print(("RESTA: " if a.escrever else "") + str(p))
    print(f"{len(sobra)} divergência(s) entre os .pyi e o código" if sobra else "os .pyi estão em dia com o código")
    return 1 if sobra else 0


if __name__ == "__main__":
    sys.exit(main())
