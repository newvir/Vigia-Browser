#!/usr/bin/env python3
"""Testes do conteúdo do site (pasta site/):

- o build funciona com a codificação do sistema em ASCII, em todo Python 3.10+, sai igual a cada vez e explica o erro;
- cada número da página confere com benchmarks/resultados e com tests/ultimate/reports, e os vereditos da tabela
  ("o menor", "o mais rápido") são verdade nos dados, também com todas as bibliotecas no mesmo navegador;
- os textos sobre os presets dizem qual é o padrão e o que o "leve" desliga, nos 10 idiomas;
- os exemplos em Python rodam de verdade contra um servidor local.

    python tests/test_060_site_conteudo.py --chrome CAMINHO_DO_chrome-headless-shell

Sem --chrome (e sem VIGIA_CHROME), os exemplos que abrem o navegador são pulados. Sem o openpyxl, os do build também.
"""
import argparse, csv, glob, html, http.server, importlib.util, json, os, re, shutil, subprocess, sys, tempfile, threading
from decimal import ROUND_HALF_UP, Decimal

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
SITE = os.path.join(RAIZ, "site")
sys.path.insert(0, RAIZ)
IDIOMAS = ["en", "pt", "es", "zh", "ja", "hi", "ru", "fr", "de", "ko"]
VIRGULA = {"pt", "es", "ru", "fr", "de"}


class Pulado(Exception):
    """O caso não roda nesta máquina. Não conta como aprovado nem como falha."""


def ler(*caminho):
    with open(os.path.join(*caminho), encoding="utf-8") as f:
        return f.read()


def textos(idioma):
    return json.loads(ler(SITE, "i18n", idioma + ".json"))


def medidas(modo):
    d = json.loads(ler(RAIZ, "benchmarks", "resultados", f"concorrentes_{modo}.json"))
    return {r["biblioteca"]: r for r in d["resumo"] if r.get("rodadas")}


def arred(v, casas):
    return str(Decimal(str(v)).quantize(Decimal(1).scaleb(-casas), ROUND_HALF_UP))


def folhas(o, p=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from folhas(v, f"{p}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from folhas(v, f"{p}[{i}]")
    else:
        yield p, o


# ---------------------------------------------------------------- o site de mentira que os exemplos usam
PAGINAS = {
    "/login": "<title>Login</title><form action=/painel><label>Usuário <input id=usuario name=u></label>"
              "<input id=senha type=password name=s><button type=submit>Entrar</button></form>",
    "/painel": "<title>Painel</title><div class=painel>Olá, ana</div>",
    "/form": "<title>Cadastro</title><h1>Cadastro</h1><input id=nome><select id=plano><option value=free>Free"
             "<option value=pro>Pro</select><input type=file id=arquivo>"
             "<button id=enviar onclick=\"setTimeout(()=>alert('Enviado, '+document.getElementById('nome').value),0)\">"
             "Enviar</button><iframe id=anuncio srcdoc='<h2>Anúncio</h2>'></iframe>",
    "/produtos": "<title>Produtos</title><img src=/foto.png><label>Buscar <input></label><p id=status data-testid=status>"
                 "carregando</p><button onclick='mais()'>Carregar mais</button><ul id=lista></ul><script>"
                 "const li=n=>`<li><h3>${n}</h3><span class=preco>R$ 1</span><a href=/p>ver</a></li>`;"
                 "const mais=()=>{document.querySelector('#lista').innerHTML=Array.from({length:20},(_,i)=>li('p'+i)).join('')};"
                 "fetch('/api/produtos?x').then(r=>r.json()).then(ps=>{document.querySelector('#lista').innerHTML="
                 "ps.map(p=>li(p.nome)).join('');document.querySelector('#status').textContent='pronto'})</script>",
    "/perfil": "<title>Perfil</title><p id=quem data-testid=quem>ana</p>",
    "/relatorios": "<title>Relatórios</title><a id=exportar href=/relatorio.csv>Exportar</a>",
}


class SiteFalso:
    def __init__(self):
        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                cam, extra = self.path.split("?")[0], []
                if cam in PAGINAS:
                    tipo, corpo = "text/html; charset=utf-8", "<!doctype html>" + PAGINAS[cam]
                elif cam == "/api/produtos":
                    tipo, corpo = "application/json", json.dumps([{"nome": "Cadeira"}, {"nome": "Mesa"}])
                elif cam == "/api/pedidos":
                    tipo, corpo = "application/json", '[{"pedido": 1}]'
                elif cam == "/relatorio.csv":
                    tipo, corpo = "text/csv", "a,b\n1,2\n"
                    extra.append(("Content-Disposition", 'attachment; filename="relatorio.csv"'))
                else:
                    tipo, corpo = "text/html; charset=utf-8", "<!doctype html><title>site</title>"
                b = corpo.encode()
                self.send_response(200)
                for k, v in [("Content-Type", tipo), ("Content-Length", str(len(b)))] + extra:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b)

        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


def montar_site(destino, env=None, python=sys.executable, raiz=RAIZ):
    r = subprocess.run([python, os.path.join(raiz, "site", "build.py"), destino], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env={**os.environ, **(env or {})}, timeout=300)
    return r.returncode, r.stdout + r.stderr


# ---------------------------------------------------------------- build
def precisa_openpyxl():
    if importlib.util.find_spec("openpyxl") is None:
        raise Pulado("precisa do openpyxl (pip install openpyxl)")


def build_em_ascii():
    precisa_openpyxl()
    with tempfile.TemporaryDirectory() as d:
        cod, saida = montar_site(os.path.join(d, "s"), {"LC_ALL": "C", "PYTHONUTF8": "0", "PYTHONCOERCECLOCALE": "0"})
        assert cod == 0, saida[-600:]


def build_igual_a_cada_vez():
    precisa_openpyxl()
    with tempfile.TemporaryDirectory() as d:
        a, b = os.path.join(d, "a"), os.path.join(d, "b")
        for alvo in (a, b):
            cod, saida = montar_site(alvo)
            assert cod == 0, saida[-600:]
            if alvo == a:
                threading.Event().wait(2.5)  # o zip guarda a hora de 2 em 2 segundos
        for f in glob.glob(a + "/**/*", recursive=True):
            if os.path.isfile(f):
                with open(f, "rb") as x, open(f.replace(a, b, 1), "rb") as y:
                    assert x.read() == y.read(), f"{os.path.relpath(f, a)} mudou entre dois builds"


def build_em_python_antigo():
    """O projeto pede Python 3.10+, e o build tinha uma sintaxe que só existe a partir do 3.12."""
    achados = [p for v in ("3.10", "3.11") if (p := shutil.which("python" + v))]
    if not achados and sys.version_info < (3, 12):
        achados = [sys.executable]
    if not achados:
        raise Pulado("sem Python 3.10 ou 3.11 nesta máquina")
    for p in achados:
        r = subprocess.run([p, "-c", "import sys; compile(open(sys.argv[1], encoding='utf-8').read(), 'build.py', 'exec')",
                            os.path.join(SITE, "build.py")], capture_output=True, text=True)
        assert r.returncode == 0, f"{p}: {r.stderr[-300:]}"


def build_explica_o_erro():
    precisa_openpyxl()
    with tempfile.TemporaryDirectory() as d:
        for p in ("site", "vigia", os.path.join("benchmarks", "resultados"), os.path.join("tests", "ultimate", "reports")):
            shutil.copytree(os.path.join(RAIZ, p), os.path.join(d, p), ignore=shutil.ignore_patterns("__pycache__", "raw"))
        alvo = os.path.join(d, "site", "i18n", "fr.json")
        original = ler(alvo)

        def falha(conteudo, *esperado):
            if conteudo is None:
                os.remove(alvo)
            else:
                with open(alvo, "w", encoding="utf-8") as f:
                    f.write(conteudo)
            cod, saida = montar_site(os.path.join(d, "s"), raiz=d)
            assert cod != 0, f"o build aceitou o erro: {esperado}"
            assert "Traceback" not in saida and all(e in saida for e in esperado), saida[-500:]
        sem = json.loads(original)
        del sem["cmp"]["r_ram"]
        falha(json.dumps(sem, ensure_ascii=False), "fr", "r_ram")
        falha(original[:200], "fr.json")
        falha(None, "fr.json")  # antes, o idioma sumia do site sem aviso
        with open(alvo, "w", encoding="utf-8") as f:
            f.write(original)
        ocupada = os.path.join(d, "ocupada")
        os.mkdir(ocupada)
        with open(os.path.join(ocupada, "meu.txt"), "w") as f:
            f.write("x")
        cod, saida = montar_site(ocupada, raiz=d)
        assert cod != 0 and "Traceback" not in saida and os.path.exists(os.path.join(ocupada, "meu.txt")), saida[-500:]


# ---------------------------------------------------------------- números
# linha da tabela -> (campo do benchmark, casas decimais)
LINHAS = {"r_ram": ("parado_mb", 0), "r_peak": ("pesada_pico_mb", 0), "r_proc": ("procs", 0), "r_start": ("abrir_s", 2),
          "r_click": ("clicar_ms", 1), "r_type": ("digitar_ms", 1), "r_find": ("achar_e_ler_ms", 1),
          "r_js": ("executar_js_ms", 2), "r_nav": ("navegar_ms", 0), "r_disk": ("instalacao_mb", 1)}


def tabela():
    spec = importlib.util.spec_from_file_location("cmp_do_site", os.path.join(SITE, "cmp.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def tabela_confere_com_o_benchmark():
    m = tabela()
    grupos = dict(m.GRUPOS)
    for grupo, modo, linhas in (("g_med", "padrao", list(LINHAS)[:-1]), ("g_shell", "shell", list(LINHAS)[:-1]),
                                ("g_inst", "padrao", ["r_disk"])):
        assert grupo in grupos, f"falta o grupo {grupo}: a comparação com todas no mesmo navegador"
        d = medidas(modo)
        por_linha = {r[0]: r for r in grupos[grupo]}
        for nome in linhas:
            _, celulas, sinal, veredito = por_linha[nome]
            campo, casas = LINHAS[nome]
            vistos = {}
            for ferr, c in zip(m.FERR, celulas):
                real = d.get(ferr.lower(), {}).get(campo)
                if real is None:
                    assert c == "@nm", (grupo, nome, ferr, c)
                else:
                    assert arred(c[0], casas) == arred(real, casas), f"{grupo} {nome} {ferr}: {c[0]} no site, {real} medido"
                    vistos[ferr] = float(real)
            melhor = all(vistos["Vigia"] < v for f, v in vistos.items() if f != "Vigia")
            assert (sinal == "+") <= melhor, f"{grupo} {nome}: o site diz que o Vigia ganha, e os dados não: {vistos}"
            assert sinal != "-" or not melhor, (grupo, nome, vistos)


def textos_conferem_com_o_benchmark():
    d = medidas("padrao")
    v, leve = d["vigia"], d["vigia-leve"]
    esperado = [(v["parado_mb"], 0), (v["pesada_pico_mb"], 0), (v["procs"], 0), (v["abrir_s"], 2), (v["clicar_ms"], 1),
                (v["digitar_ms"], 1), (v["achar_e_ler_ms"], 1), (v["executar_js_ms"], 2), (v["navegar_ms"], 0),
                (leve["parado_mb"], 0)]
    for l in IDIOMAS:
        t = textos(l)
        f = lambda par: arred(*par).replace(".", "," if l in VIRGULA else ".")
        for (valor, rotulo, _), par in zip(t["cifras"], esperado):
            assert valor.split()[0] == f(par), f"{l}, {rotulo}: {valor} no site, {par[0]} medido"
        for chave, pares in (("desc", (0, 4, 3)), ("num_lead", (0, 4)), ("og", (0, 4))):
            assert all(f(esperado[i]) in t[chave] for i in pares), (l, chave, t[chave])
        assert f((leve["pesada_pico_mb"], 0)) in t["p3_pico"], (l, t["p3_pico"])
        # a versão medida aparece, e a atual também, para não parecer que os números são da versão do rodapé
        for chave in ("ficha", "cmp_ficha"):
            assert v["versao"] in t[chave], (l, chave)
        assert "{versao}" in t["ficha"], f"{l}: a ficha cita a {v['versao']} e não diz qual é a versão atual"


def destaques_conferem_com_a_suite():
    pasta = os.path.join(RAIZ, "tests", "ultimate", "reports", "completa", "json")
    r = {c: json.loads(ler(pasta, c + ".json")) for c in ("T006", "T008", "T009", "T016", "T017")}
    real = {c: r[c]["operacoes"] for c in ("T006", "T008", "T009")}
    real["T016"] = r["T016"]["latencia"]["n"]
    real["T017"] = sum(x["geradas"] for x in r["T017"]["metricas"]["rodadas"]) // 1000 * 1000
    for l in IDIOMAS:
        for c, n in real.items():
            dito = re.sub(r"(?<=\d)[.,\s\u00a0\u202f](?=\d{2,3})", "", textos(l)["t_dest"][c])
            assert str(n) in dito, f"{l} {c}: {textos(l)['t_dest'][c]} no site, {n} no relatório"


def versao_do_vigia_na_tabela():
    precisa_openpyxl()
    versao = re.search(r'__version__ = "([^"]+)"', ler(RAIZ, "vigia", "__init__.py")).group(1)
    with tempfile.TemporaryDirectory() as d:
        cod, saida = montar_site(os.path.join(d, "s"))
        assert cod == 0, saida[-600:]
        for l in IDIOMAS:
            pasta = os.path.join(d, "s", textos(l)["_dir"])
            with open(os.path.join(pasta, "compare.csv"), encoding="utf-8-sig", newline="") as f:
                linha = next(x for x in csv.reader(f) if x[1] == textos(l)["cmp"]["r_version"])
            assert linha[3].split()[0] == versao, f"{l}: a tabela diz {linha[3]}, o pacote é {versao}"
            for p in ("index.html", "about.html", "migrate.html"):
                pagina = ler(pasta, p)
                assert "{versao}" not in pagina and "{{" not in pagina.split("<script")[0], (l, p)
                assert versao in pagina, (l, p)


# ---------------------------------------------------------------- textos
GLOSA = {"en": ("safe", "light"), "zh": ("安全", "轻量"), "ja": ("安全", "軽量"), "hi": ("सुरक्षित", "हल्का"),
         "ru": ("безопасный", "лёгкий"), "fr": ("sûr", "léger"), "de": ("sicher", "leicht"), "ko": ("안전", "경량"),
         "es": ("seguro", "ligero")}


def presets_explicados():
    for l in IDIOMAS:
        t = textos(l)
        presets = t["compat"][6][1]
        for termo, glosa in zip(("seguro", "leve"), GLOSA.get(l, ("seguro", "leve"))):
            assert termo in presets and glosa in presets, f"{l}: {termo} sem explicação em: {presets}"
        assert glosa in t["pecas_h"] and "leve" in t["pecas_h"], (l, t["pecas_h"])
        v, leve = medidas("padrao")["vigia"], medidas("padrao")["vigia-leve"]
        for x in (v, leve):  # a figura do "Sobre" mostra o padrão e o leve, cada um com o seu nome
            assert str(round(x["parado_mb"])) in t["como_fim"] and str(int(x["procs"])) in t["como_fim"], (l, t["como_fim"])
        assert "leve" in t["como_fim"], (l, t["como_fim"])
        assert "sandbox" in t["subir_txt"].lower(), f"{l}: os scripts abrem o Chrome sem sandbox e o texto não avisa"
        assert "leve" in t["compat"][8][1], f"{l}: o --optimize-for-size só existe no leve: {t['compat'][8][1]}"


def exemplos_dizem_o_preset_certo():
    from vigia.flags import montar
    for f in glob.glob(SITE + "/docs/**/*.py", recursive=True) + glob.glob(SITE + "/snip/*.py"):
        s = ler(f)
        assert not re.search(r'"?leve"? é o padrão', s), f"{os.path.relpath(f, RAIZ)} diz que o leve é o padrão"
        assert "selenio_leve" not in s, f"{os.path.relpath(f, RAIZ)} importa um pacote que não existe mais"
    leve = {s: montar("leve", sistema=s) for s in ("linux", "win32")}
    for arq, s in (("vigia.sh", "linux"), ("vigia.ps1", "win32")):
        txt = ler(SITE, "snip", arq).replace('"', "")
        falta = [x for x in leve[s] if x.replace('"', "") not in txt]
        assert not falta, f"{arq} não tem as flags do preset leve: {falta}"
    sobre = ler(SITE, "tpl", "about.html")
    citadas = set(re.findall(r"<code>(--[\w-]+(?:=\w+)?)</code>", sobre))
    faltam = [c for c in citadas if c not in " ".join(leve["linux"])]
    assert citadas and not faltam, f"about.html cita flags que o preset leve não usa: {faltam}"


def idiomas_iguais_e_sem_sobras():
    ref = dict(folhas(textos("pt")))
    for l in IDIOMAS:
        t = textos(l)
        t.pop("_u", None)
        d = dict(folhas(t))
        assert set(d) == set(ref), (l, set(d) ^ set(ref))
        for k, v in d.items():
            assert sorted(re.findall(r"\{\w+\}", v)) == sorted(re.findall(r"\{\w+\}", ref[k])), (l, k, v)
            assert len(re.findall("<code>", v)) == len(re.findall("</code>", v)), (l, k, v)
            if l not in ("pt", "es"):
                achou = re.search(r"\b(não|você|padrão|navegador leve|página|também)\b", v)
                assert not achou, f"{l}{k} tem português: {v}"


def comentarios_traduzidos():
    """Fora do português, os comentários dos exemplos saem em inglês."""
    precisa_openpyxl()
    with tempfile.TemporaryDirectory() as d:
        cod, saida = montar_site(os.path.join(d, "s"))
        assert cod == 0, saida[-600:]

        def codigo(p):
            """{painel: {arquivo: código}}, lido dos blocos que o build escreve na página."""
            pagina, out = ler(d, "s", p), {}
            for ling, painel in re.findall(r'role="tabpanel" id="p-(\w+)"(.*?)(?=role="tabpanel"|</section>\s*<section class="band cmp)',
                                           pagina, re.S):
                blocos = re.findall(r'<div class="codigo"><header><span>(.*?)</span>.*?<pre>(.*?)</pre>', painel, re.S)
                out[ling] = {re.sub(r"  \(.*", "", n): html.unescape(re.sub(r"<[^>]+>", "", c)) for n, c in blocos}
            return out
        en, pt = codigo("index.html"), codigo(os.path.join("pt", "index.html"))
        assert len(en) == 6 and len(en["node"]) >= 5, {k: list(v) for k, v in en.items()}
        assert "espera" in pt["node"]["esperas.mjs"] and "// wait" in en["node"]["esperas.mjs"], en["node"]["esperas.mjs"]
        for ling, arquivos in en.items():
            for nome, src in arquivos.items():
                for c in re.findall(r"(?:^|\s)(?:#|//) (.*)$", src, re.M):
                    assert not re.search(r"[ãõçáéíóú]|\b(espera|abre|fecha|bloqueia|guarda|digita|porta)\b", c), (ling, nome, c)
                # só os comentários mudam: o código é o mesmo
                limpo = lambda s: re.sub(r"(^|\s)(#|//) .*$", "", s, flags=re.M)
                assert limpo(src) == limpo(pt[ling][nome]), (ling, nome)


# ---------------------------------------------------------------- exemplos em Python
def rodar_exemplos(chrome):
    if not chrome:
        raise Pulado("passe --chrome")
    site = SiteFalso()
    env = {**os.environ, "VIGIA_CHROME": chrome, "PYTHONPATH": RAIZ, "SITE_SENHA": "x", "PYTHONIOENCODING": "utf-8",
           "PYTHONWARNINGS": "ignore"}
    tut = [ler(f) for f in sorted(glob.glob(SITE + "/docs/tut/*.py"))]
    dentro = "".join("    " + l if l.strip() else l for l in "\n".join(tut[1:]).splitlines(True))
    abrir = re.sub(r"^    \.\.\..*$", lambda m: dentro, tut[0], flags=re.M)
    casos = {"tutorial": (abrir, "Ana Souza"), "sel/vigia.py": (ler(SITE, "docs/sel/vigia.py"), "Anúncio")}
    for n, saida in (("inicio", "Olá, ana"), ("esperas", "'p19'"), ("rede", "Produto de teste"), ("cookies", "'pedido': 1"),
                     ("downloads", "relatorio.csv")):
        casos["py/" + n] = (ler(SITE, "docs", "py", n + ".py"), saida)
    erros = []
    try:
        for nome, (src, esperado) in casos.items():
            with tempfile.TemporaryDirectory() as d:
                with open(os.path.join(d, "foto.png"), "wb") as f:
                    f.write(b"x")
                with open(os.path.join(d, "outra-conta.json"), "w") as f:
                    f.write('{"cookies": [], "origins": []}')
                arq = os.path.join(d, "exemplo.py")
                with open(arq, "w", encoding="utf-8") as f:
                    f.write(src.replace("https://site.com", site.url))
                r = subprocess.run([sys.executable, arq], cwd=d, env=env, capture_output=True, text=True, encoding="utf-8",
                                   errors="replace", timeout=180)
                if r.returncode or esperado not in r.stdout:
                    erros.append(f"{nome}: código {r.returncode}\n{r.stdout[-300:]}{r.stderr[-700:]}")
    finally:
        site.http.shutdown()
    assert not erros, "\n".join(erros)


def main():
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", default=os.environ.get("VIGIA_CHROME"))
    a = ap.parse_args()
    resultados, pulados = [], []

    def caso(nome, fn):
        try:
            fn()
            resultados.append((nome, True)); print(f"  ok  {nome}", flush=True)
        except Pulado as e:
            pulados.append(nome); print(f"pulado {nome}: {e}", flush=True)
        except Exception as e:
            resultados.append((nome, False)); print(f"FALHA {nome}: {type(e).__name__}: {str(e)[:900]}", flush=True)

    caso("o build roda com o sistema em ASCII", build_em_ascii)
    caso("dois builds seguidos saem iguais, byte a byte", build_igual_a_cada_vez)
    caso("o build compila no Python 3.10 e 3.11", build_em_python_antigo)
    caso("o build explica o erro em vez de mostrar um assert", build_explica_o_erro)
    caso("a tabela confere com o benchmark, e os vereditos são verdade nos dois modos", tabela_confere_com_o_benchmark)
    caso("os números dos textos conferem com o benchmark", textos_conferem_com_o_benchmark)
    caso("os destaques da suíte conferem com os relatórios", destaques_conferem_com_a_suite)
    caso("a versão do Vigia na tabela é a do pacote", versao_do_vigia_na_tabela)
    caso("seguro e leve explicados nos 10 idiomas", presets_explicados)
    caso("os exemplos dizem o preset certo e as flags existem", exemplos_dizem_o_preset_certo)
    caso("os 10 idiomas têm as mesmas chaves e nenhum resto de português", idiomas_iguais_e_sem_sobras)
    caso("comentários dos exemplos em inglês fora do português", comentarios_traduzidos)
    caso("os exemplos em Python rodam contra um servidor local", lambda: rodar_exemplos(a.chrome))
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram" + (f", {len(pulados)} pulado(s)" if pulados else ""))
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
