"""Monta o site do Vigia: python site/build.py [PASTA_DE_SAIDA]. Veja site/LEIA-ME.md.

Roda no Python 3.10+, lê e grava sempre em UTF-8 com fim de linha \\n, e dois builds do mesmo código saem iguais.
"""
import json, pathlib, shutil, sys, csv, html, io, os, re, time, zipfile


def erro(msg):
    """Para o build com uma mensagem, sem traceback."""
    sys.exit(f'build.py: {msg}')


def ler(f):
    try:
        return f.read_text(encoding='utf-8')
    except FileNotFoundError:
        erro(f'falta o arquivo {f}')
    except UnicodeDecodeError as e:
        erro(f'{f} não está em UTF-8: {e}')


def ler_json(f):
    try:
        return json.loads(ler(f))
    except ValueError as e:
        erro(f'{f} não é um JSON válido: {e}')


def gravar(f, txt):
    with open(f, 'w', encoding='utf-8', newline='\n') as arq:
        arq.write(txt)


R0 = pathlib.Path(__file__).parent
sys.path.insert(0, str(R0))
try:
    import cmp
except (OSError, ValueError, KeyError) as e:
    erro(f'não consegui ler os números de benchmarks/resultados: {type(e).__name__}: {e}')
import render as rd   # o HTML das seções e o <head> para buscadores
RAIZ = R0.parent   # o repositório: o site lê a versão do pacote e os relatórios da suíte de lá
_v = re.search(r'__version__ = "([^"]+)"', ler(RAIZ / 'vigia' / '__init__.py'))
VERSAO = _v.group(1) if _v else erro('não achei __version__ em vigia/__init__.py')
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else R0 / 'out'
ASSETS = R0 / 'img'
BASE_URL = 'https://newvir.github.io/Vigia-Browser/'   # hreflang com endereço completo (GitHub Pages)
LANGS = ['en', 'pt', 'es', 'zh', 'ja', 'hi', 'ru', 'fr', 'de', 'ko']
OGLOC = {'en': 'en_US', 'pt': 'pt_BR', 'es': 'es_ES', 'zh': 'zh_CN', 'ja': 'ja_JP', 'hi': 'hi_IN', 'ru': 'ru_RU', 'fr': 'fr_FR', 'de': 'de_DE', 'ko': 'ko_KR'}
VIRG = {'pt', 'es', 'ru', 'fr', 'de'}


def com_versao(o):
    """Troca {versao} pela versão do pacote em todos os textos."""
    if isinstance(o, str):
        return o.replace('{versao}', VERSAO)
    if isinstance(o, list):
        return [com_versao(x) for x in o]
    return {k: com_versao(v) for k, v in o.items()} if isinstance(o, dict) else o


T = {l: com_versao(ler_json(R0 / 'i18n' / f'{l}.json')) for l in LANGS}


def conferir(a, b, onde):
    """Todos os idiomas têm as mesmas chaves e o mesmo formato do português."""
    if type(a) is not type(b):
        erro(f'i18n/{onde}: devia ser {type(a).__name__}, como no pt.json, e é {type(b).__name__}')
    if isinstance(a, dict):
        if falta := sorted(set(a) - set(b)):
            erro(f'i18n/{onde}: faltam as chaves {", ".join(falta)} (estão no pt.json)')
        if sobra := sorted(set(b) - set(a)):
            erro(f'i18n/{onde}: sobram as chaves {", ".join(sobra)} (não estão no pt.json)')
        for k in a:
            conferir(a[k], b[k], f'{onde}.{k}')
    elif isinstance(a, list):
        if len(a) != len(b):
            erro(f'i18n/{onde}: devia ter {len(a)} itens, como no pt.json, e tem {len(b)}')
        for i, (x, y) in enumerate(zip(a, b)):
            conferir(x, y, f'{onde}[{i}]')


for l, d in T.items():
    conferir(T['pt'], {k: v for k, v in d.items() if k != '_u'}, f'{l}.json')
tpl = lambda n: ler(R0 / 'tpl' / n)
docs = R0 / 'docs'
ext = {'py': '.py', 'node': '.mjs', 'rust': '.rs', 'go': '.go', 'java': '.java', 'cs': '.cs'}
C = {}
for lang, e in ext.items():
    C[lang] = {}
    for n in ('inicio', 'esperas', 'rede', 'cookies', 'downloads'):
        f = docs / lang / ((n[0].upper() + n[1:]) if lang in ('java', 'cs') else n)
        C[lang][n] = ler(f.with_suffix(e)).rstrip('\n')
C['tut'] = {f.stem: ler(f).rstrip('\n') for f in sorted((docs / 'tut').glob('*.py'))}
C['sel'] = {f.stem: ler(f).rstrip('\n') for f in sorted((docs / 'sel').glob('*.py'))}
C['sh'] = {'vigia': ler(R0 / 'snip/vigia.sh').rstrip('\n')}
C['ps'] = {'vigia': ler(R0 / 'snip/vigia.ps1').rstrip('\n')}
COMENT = ler_json(docs / 'comentarios_en.json')   # comentário em português -> em inglês


def codigo_em(l, arvore):
    """Os exemplos com os comentários no idioma da página: português no pt, inglês nos outros."""
    if l == 'pt':
        return arvore

    def rep(m):
        c = m.group(3)
        if re.match(r"'|True$|cookies \+", c):   # valor de exemplo, igual em todo idioma
            return m.group(0)
        if c not in COMENT:
            erro(f'docs/comentarios_en.json: falta a tradução do comentário "{c}"')
        return m.group(1) + m.group(2) + COMENT[c]
    # comentário de linha inteira ou depois do código; "#/" do #!/bin/sh não entra, porque precisa de espaço
    return {k: {n: re.sub(r'(^|\s)((?:#|//) )(.*)$', rep, src, flags=re.M) for n, src in v.items()}
            for k, v in arvore.items()}


js = lambda o: json.dumps(o, ensure_ascii=False).replace('</', '<\\/').replace('<!--', '<\\!--')

def num(l, v, d, u):
    u = T[l].get('_u', {}).get(u, u)
    s = f'{v:.{d}f}'
    if l in VIRG: s = s.replace('.', ',')
    return s + (' ' + u if u else '')

def render(s, t, extra):
    def rep(m):
        k = m.group(1)
        if k.removeprefix('a:').lstrip('@') not in (extra if '@' in k else t):
            erro(f'o modelo pede {{{{{k}}}}}, que não existe nos textos nem no build')
        if k.startswith('a:'):
            k = k[2:]
            v = extra[k[1:]] if k.startswith('@') else t[k]
            return html.escape(v, quote=True)
        if k.startswith('@'): return extra[k[1:]]
        return t[k]
    return re.sub(r'\{\{([^}]+)\}\}', rep, s)

def cell_txt(l, c, M):
    if isinstance(c, str): return M[c[1:]] if c.startswith('@') else c
    if len(c) == 3: return num(l, c[0], c[2], c[1])
    return c[0] + (f' ({c[1]})' if c[1] else f' ({M["unpub"]})')

RELATORIOS = RAIZ / 'tests' / 'ultimate' / 'reports'
ESCALAS = [('pequena', RELATORIOS), ('media', RELATORIOS / 'media'), ('completa', RELATORIOS / 'completa')]
DEST = ['T006', 'T008', 'T009', 'T013', 'T016', 'T017', 'T019', 'T036']


def ler_suite():
    """Resultados da suíte (tests/ultimate/reports) por escala, lidos dos JSON de cada teste."""
    out = {}
    for nome, pasta in ESCALAS:
        rs = [ler_json(f) for f in sorted((pasta / 'json').glob('T*.json'))] if (pasta / 'json').exists() else []
        out[nome] = {r['codigo']: r for r in rs}
    return out


SUITE = ler_suite()
N_TESTES = 36


def tempo_txt(l, seg):
    m, s = divmod(int(round(seg)), 60)
    return f'{m} min {s:02d} s' if m else f'{s} s'


def bloco_testes(l, t):
    """A tabela das três escalas, os destaques da escala completa e a memória por VPS."""
    col, st = t['t_col'], t['t_st']
    linhas = []
    for nome, _ in ESCALAS:
        rs = SUITE.get(nome, {})
        if not rs:
            continue
        cont = {k: sum(1 for r in rs.values() if r['status'] == k) for k in ('aprovado', 'reprovado', 'inconclusivo')}
        seg = sum(r.get('fim', {}).get('duracao_s', 0) for r in rs.values())
        linhas.append(f'<tr><td>{t["t_esc"][nome]}</td><td>{len(rs)}/{N_TESTES}</td><td>{cont["aprovado"]}</td>'
                      f'<td>{cont["reprovado"]}</td><td>{cont["inconclusivo"]}</td><td>{tempo_txt(l, seg)}</td></tr>')
    cab = ''.join(f'<th scope="col">{c}</th>' for c in col)
    tab = f'<table class="testes"><thead><tr>{cab}</tr></thead><tbody>{"".join(linhas)}</tbody></table>'
    comp = SUITE.get('completa', {})
    dest = []
    for c in DEST:
        r = comp.get(c)
        estado = st.get(r['status'], r['status']) if r else st['nao']
        tempo = f' · {tempo_txt(l, r["fim"]["duracao_s"])}' if r and r.get('fim', {}).get('duracao_s') else ''
        dest.append(f'<li><b>{t["t_dest"][c]}</b><span>{c} · {estado}{tempo}</span></li>')
    pico = lambda c: num(l, comp[c]['pico_chrome_mb'], 0, 'MB') if c in comp and comp[c].get('pico_chrome_mb') else '?'
    vps = ''.join(f'<tr><td>{a}</td><td>{b}</td></tr>' for a, b in t['vps'])
    nota_vps = t['vps_nota'].format(a10=pico('T011'), a30=pico('T012'), a50=pico('T013'))
    return (f'{tab}<h3>{t["t_dest_h"]}</h3><ul class="destaques">{"".join(dest)}</ul>'
            f'<p class="ficha">{t["t_nota"]}</p><h3 id="memoria">{t["vps_h"]}</h3>'
            f'<table class="testes vps"><tbody>{vps}</tbody></table><p class="ficha">{nota_vps}</p>')


def exportar(l, t, pasta):
    M = t['cmp']; S = {'+': '▲', '-': '▼', '=': '=', '?': '?'}
    linhas = []
    for g, rows in cmp.GRUPOS:
        for r, cs, s, v in rows:
            linhas.append([M[g], M[r], S[s] + ' ' + M[v]] + [cell_txt(l, c, M) for c in cs])
    cab = ['', t['cmp_ponto'], t['cmp_res']] + cmp.FERR
    with open(pasta / 'compare.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f); w.writerow(cab); w.writerows(linhas)
    try:
        from openpyxl import Workbook
    except ImportError:
        erro('falta o openpyxl, que gera o compare.xlsx: pip install openpyxl')
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    wb = Workbook(); ws = wb.active; ws.title = 'Vigia'
    ws.append(cab)
    for x in linhas: ws.append(x)
    for c in ws[1]: c.font = Font(bold=True, color='FFFFFF'); c.fill = PatternFill('solid', fgColor='B01224')
    for row in ws.iter_rows(min_row=2):
        for c in row: c.alignment = Alignment(wrap_text=True, vertical='top')
        row[1].font = Font(bold=True)
        row[3].fill = PatternFill('solid', fgColor='FBE3E3')
        sym = row[2].value[0]
        row[2].font = Font(bold=True, color={'▲': '1F7A4A', '▼': 'B01224'}.get(sym, '4B443C'))
    for i, wdt in enumerate([14, 26, 40] + [24] * len(cmp.FERR), 1): ws.column_dimensions[get_column_letter(i)].width = wdt
    ws.freeze_panes = 'C2'
    n = ws.max_row + 2
    for k in ('cmp_ficha', 'cmp_fontes', 'cmp_fora'):
        ws.cell(n, 1, t[k]); n += 1
    salvar_xlsx(wb, pasta / 'compare.xlsx')


def salvar_xlsx(wb, destino):
    """Grava a planilha sem a hora do build (nem dentro, nem no zip), para dois builds iguais darem arquivos iguais."""
    buf = io.BytesIO(); wb.save(buf)
    quando = time.gmtime(max(int(os.environ.get('SOURCE_DATE_EPOCH') or 0), 315532800))   # o zip começa em 1980
    iso = time.strftime('%Y-%m-%dT%H:%M:%SZ', quando).encode()
    with zipfile.ZipFile(buf) as ent, zipfile.ZipFile(destino, 'w', zipfile.ZIP_DEFLATED) as sai:
        for n in sorted(ent.namelist()):
            dados = ent.read(n)
            if n == 'docProps/core.xml':
                dados = re.sub(rb'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', iso, dados)
            info = zipfile.ZipInfo(n, quando[:6]); info.compress_type = zipfile.ZIP_DEFLATED; info.external_attr = 0o644 << 16
            sai.writestr(info, dados)


USADOS = {'adesivo.webp','apontando.webp','chaves.webp','cronometro.webp','deitada.webp','erro-404.webp','favicon.png','heroi.webp','icone.png','logo.webp','pixel.png','sumi-a.webp','sumi-b.webp','tutorial.webp','vigia-og.jpg'}
MARCA = OUT / '.vigia-build'
if OUT.exists() and any(OUT.iterdir()):
    if not MARCA.exists():
        erro(f'{OUT} não é uma pasta de build (sem .vigia-build); use uma pasta nova ou vazia')
    shutil.rmtree(OUT)
OUT.mkdir(parents=True, exist_ok=True)
gravar(MARCA, '')
for f in ASSETS.iterdir():
    if f.name in USADOS:
        shutil.copy(f, OUT / f.name)
shutil.copytree(R0 / 'fontes', OUT / 'fontes')
gravar(OUT / 'vigia.css', ler(R0 / 'fontes.css') + ler(R0 / 'base.css') + ler(R0 / 'extra.css'))
shutil.copy(R0 / 'vigia.js', OUT / 'vigia.js')
gravar(OUT / '.nojekyll', '')
HL = {l: T[l]['_lang'] for l in LANGS}
mini = lambda t: {k: t[k] for k in ('_lang', 'copiado', 'copiar_erro')}   # os textos que o vigia.js troca na hora
ATUAL = ' aria-current="page"'   # fora da f-string: barra dentro de {} só vale a partir do Python 3.12
V0 = cmp.MEDIDAS['padrao']['vigia']
PAGES = ['index.html', 'about.html', 'migrate.html']
for l in LANGS:
    t = T[l]; d = t['_dir']
    pasta = OUT / d if d else OUT; pasta.mkdir(exist_ok=True)
    R = '../' if d else ''
    for p in PAGES:
        sw = ''.join(f'<li><a href="{R}{T[o]["_dir"] + "/" if T[o]["_dir"] else ""}{p}" hreflang="{HL[o]}" lang="{HL[o]}"{ATUAL if o == l else ""}>{T[o]["_nome"]}<small>{o.upper()}</small></a></li>' for o in LANGS)
        if p == 'index.html':
            links = [('#numeros', 'n_num'), ('#recursos', 'n_rec'), ('#tutorial', 'n_tut'), ('#como-usar', 'n_ling'), ('#comparar', 'n_cmp'), ('#testes', 'n_testes'), ('#compatibilidade', 'n_compat'), ('about.html', 'n_sobre'), ('migrate.html', 'n_mig')]
            body = tpl('index.html'); title = t['title']; desc = t['desc']; marca = t['marca_aria']; home = '#topo'
            foot = f'pip install vigia-browser · import vigia · vigia-instalar · vigia-gravar · <a href="about.html">{t["rod_sobre"]}</a>'
        elif p == 'about.html':
            links = [('index.html#tutorial', 'n_tut'), ('index.html#como-usar', 'n_ling'), ('index.html#comparar', 'n_cmp'), ('#ficha', 'n_ficha'), ('#como-funciona', 'n_como'), ('#versoes', 'n_versoes')]
            body = tpl('about.html'); title = t['sobre_title'] + ' · Vigia'; desc = t['sobre_desc']; marca = t['marca_inicio']; home = 'index.html'
            foot = f'<a href="index.html">{t["rod_inicio"]}</a>'
        else:
            links = [('index.html#tutorial', 'n_tut'), ('index.html#como-usar', 'n_ling'), ('index.html#comparar', 'n_cmp'), ('about.html', 'n_sobre')]
            body = tpl('migrate.html'); title = t['mig_title']; desc = t['mig_desc']; marca = t['marca_inicio']; home = 'index.html'
            foot = f'<a href="index.html">{t["rod_inicio"]}</a>'
        redir = rd.redireciona(T) if not d and p == 'index.html' else ''
        hrl = rd.cabeca(BASE_URL, T, l, p, title, desc, VERSAO, OGLOC)
        extra = {**rd.conteudo(l, t, codigo_em(l, C), VERSAO, num, cmp.FERR, cmp.GRUPOS), 'R': R, 'TITLE': html.escape(title), 'DESC': html.escape(desc, quote=True), 'BASE404': '', 'REDIR': redir, 'HREFLANG': hrl,
                 'HOME': home, 'MARCA': marca, 'CODE': l.upper(), 'SWITCH': sw,
                 'LINKS': ''.join(f'<a href="{h}">{t[k]}</a>' for h, k in links), 'FOOTDIR': foot, 'TJSON': js(mini(t)), 'EXTRA_JSON': '',
                 'N146': num(l, cmp.arred(V0['parado_mb'], 0), 0, 'MB'), 'N39': num(l, cmp.arred(V0['clicar_ms'], 1), 1, 'ms'),
                 'N020': num(l, cmp.arred(V0['abrir_s'], 2), 2, 's'),
                 'VERSAO': VERSAO, 'TESTES': bloco_testes(l, t) if p == 'index.html' else '',
                 'P1': ''.join(f'<li>{x}</li>' for x in t['p1']),
                 'MODS': ''.join(f'<tr><td>{m}</td><td>{x}</td></tr>' for m, x in zip(['navegador.py', 'recursos.py', 'cdp.py', 'flags.py', 'aio.py', 'gravar.py', 'instalar.py', 'pytest_plugin.py', 'localizador.py', 'contexto.py', 'cliente_http.py'], t['mods'])),
                 'VERSOES': ''.join(f'<li><b>0.{i + 1}</b><span>{x}</span></li>' for i, x in enumerate(t['versoes']))}
        page = render(tpl('head.html') + tpl('nav.html') + body + tpl('foot.html'), t, extra)
        gravar(pasta / p, page)
    exportar(l, t, pasta)
RAIZ_URL = '/' + BASE_URL.split('/', 3)[3]
# 404 (só um, na raiz; textos trocam pelo idioma da URL ou do navegador)
t = T['en']
E = {o: {k: T[o][k] for k in ('_lang', '_dir', 'e_title', 'e_h', 'e_p', 'e_inicio', 'e_tut', 'alt_404')} for o in LANGS}
sw = ''.join(f'<li><a href="{T[o]["_dir"] + "/" if T[o]["_dir"] else ""}index.html" hreflang="{HL[o]}" lang="{HL[o]}">{T[o]["_nome"]}<small>{o.upper()}</small></a></li>' for o in LANGS)
extra = {'R': '', 'TITLE': html.escape(t['e_title']), 'DESC': html.escape(t['e_p'], quote=True),
         # o 404 abre em qualquer pasta: endereços a partir da raiz do site, com ou sem JavaScript
         'BASE404': f'<base href="{RAIZ_URL}">\n<script>(()=>{{const b=document.querySelector("base"),r=b.getAttribute("href");if(!location.pathname.startsWith(r))b.href=location.hostname.endsWith(".github.io")?"/"+location.pathname.split("/")[1]+"/":"/"}})();</script>\n',
         'REDIR': '', 'HREFLANG': '<meta name="robots" content="noindex">\n', 'HOME': 'index.html', 'MARCA': t['marca_inicio'], 'CODE': 'EN', 'SWITCH': sw,
         'LINKS': f'<a href="index.html#tutorial">{t["n_tut"]}</a><a href="index.html#como-usar">{t["n_ling"]}</a><a href="about.html">{t["n_sobre"]}</a>',
         'FOOTDIR': f'<a href="index.html">{t["rod_inicio"]}</a>', 'TJSON': js(mini(t)),
         'EXTRA_JSON': f'<script type="application/json" id="e404">{js(E)}</script>\n'}
gravar(OUT / '404.html', render(tpl('head.html') + tpl('nav.html') + tpl('404.html') + tpl('foot.html'), t, extra))
gravar(OUT / 'sitemap.xml', rd.sitemap(BASE_URL, T, PAGES))
print('ok:', VERSAO, ' '.join(LANGS))
