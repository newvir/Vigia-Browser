import json, pathlib, shutil, sys, csv, html, re
R0 = pathlib.Path(__file__).parent
sys.path.insert(0, str(R0))
import cmp
RAIZ = R0.parent   # o repositório: o site lê a versão do pacote e os relatórios da suíte de lá
VERSAO = re.search(r'__version__ = "([^"]+)"', (RAIZ / 'vigia' / '__init__.py').read_text()).group(1)
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else R0 / 'out'
ASSETS = R0 / 'img'
BASE_URL = 'https://newvir.github.io/Vigia-Browser/'   # hreflang com endereço completo (GitHub Pages)
LANGS = ['en', 'pt', 'es', 'zh', 'ja', 'hi', 'ru', 'fr', 'de', 'ko']
OGLOC = {'en': 'en_US', 'pt': 'pt_BR', 'es': 'es_ES', 'zh': 'zh_CN', 'ja': 'ja_JP', 'hi': 'hi_IN', 'ru': 'ru_RU', 'fr': 'fr_FR', 'de': 'de_DE', 'ko': 'ko_KR'}
VIRG = {'pt', 'es', 'ru', 'fr', 'de'}
T = {l: json.loads((R0 / 'i18n' / f'{l}.json').read_text()) for l in LANGS if (R0 / 'i18n' / f'{l}.json').exists()}
LANGS = [l for l in LANGS if l in T]
ref = T['pt']
for l, d in T.items():   # todas as chaves e o mesmo formato
    def chk(a, b, p):
        assert type(a) == type(b), (l, p)
        if isinstance(a, dict):
            assert set(a) == set(b), (l, p, set(a) ^ set(b))
            for k in a: chk(a[k], b[k], p + '.' + k)
        elif isinstance(a, list):
            assert len(a) == len(b), (l, p)
            for i, (x, y) in enumerate(zip(a, b)): chk(x, y, f'{p}[{i}]')
    chk(ref, {k: v for k, v in d.items() if k != '_u'}, l)
tpl = lambda n: (R0 / 'tpl' / n).read_text()
docs = R0 / 'docs'
ext = {'py': '.py', 'node': '.mjs', 'rust': '.rs', 'go': '.go', 'java': '.java', 'cs': '.cs'}
C = {}
for lang, e in ext.items():
    C[lang] = {}
    for n in ('inicio', 'esperas', 'rede', 'cookies', 'downloads'):
        f = docs / lang / ((n[0].upper() + n[1:]) if lang in ('java', 'cs') else n)
        C[lang][n] = f.with_suffix(e).read_text().rstrip('\n')
C['tut'] = {f.stem: f.read_text().rstrip('\n') for f in sorted((docs / 'tut').glob('*.py'))}
C['sel'] = {f.stem: f.read_text().rstrip('\n') for f in (docs / 'sel').glob('*.py')}
C['sh'] = {'vigia': (R0 / 'snip/vigia.sh').read_text().rstrip('\n')}
C['ps'] = {'vigia': (R0 / 'snip/vigia.ps1').read_text().rstrip('\n')}
js = lambda o: json.dumps(o, ensure_ascii=False).replace('</', '<\\/').replace('<!--', '<\\!--')
CMP = {'ferr': cmp.FERR, 'grupos': cmp.GRUPOS}

def num(l, v, d, u):
    u = T[l].get('_u', {}).get(u, u)
    s = f'{v:.{d}f}'
    if l in VIRG: s = s.replace('.', ',')
    return s + (' ' + u if u else '')

def render(s, t, extra):
    import re
    def rep(m):
        k = m.group(1)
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
        rs = [json.loads(f.read_text()) for f in sorted((pasta / 'json').glob('T*.json'))] if (pasta / 'json').exists() else []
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
    from openpyxl import Workbook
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
    wb.save(pasta / 'compare.xlsx')

USADOS = {'adesivo.webp','apontando.webp','chaves.webp','cronometro.webp','deitada.webp','erro-404.webp','favicon.png','heroi.webp','icone.png','logo.webp','pixel.png','sumi-a.webp','sumi-b.webp','tutorial.webp','vigia-og.jpg'}
MARCA = OUT / '.vigia-build'
if OUT.exists() and any(OUT.iterdir()):
    assert MARCA.exists(), f'{OUT} não é uma pasta de build (sem .vigia-build); use uma pasta nova ou vazia'
    shutil.rmtree(OUT)
OUT.mkdir(parents=True, exist_ok=True)
MARCA.write_text('')
for f in ASSETS.iterdir():
    if f.name in USADOS:
        shutil.copy(f, OUT / f.name)
(OUT / 'vigia.css').write_text((R0 / 'base.css').read_text() + (R0 / 'extra.css').read_text())
shutil.copy(R0 / 'vigia.js', OUT / 'vigia.js')
(OUT / '.nojekyll').write_text('')
HL = {l: T[l]['_lang'] for l in LANGS}
PAGES = ['index.html', 'about.html', 'migrate.html']
for l in LANGS:
    T[l]['rod_pacote'] = T[l]['rod_pacote'].replace('{versao}', VERSAO)
    t = T[l]; d = t['_dir']
    pasta = OUT / d if d else OUT; pasta.mkdir(exist_ok=True)
    R = '../' if d else ''
    for p in PAGES:
        sw = ''.join(f'<li><a href="{R}{T[o]["_dir"] + "/" if T[o]["_dir"] else ""}{p}" hreflang="{HL[o]}" lang="{HL[o]}"{" aria-current=\"page\"" if o == l else ""}>{T[o]["_nome"]}<small>{o.upper()}</small></a></li>' for o in LANGS)
        hrl = ''.join(f'<link rel="alternate" hreflang="{HL[o]}" href="{BASE_URL if BASE_URL else R}{T[o]["_dir"] + "/" if T[o]["_dir"] else ""}{p}">\n' for o in LANGS)
        hrl += f'<link rel="alternate" hreflang="x-default" href="{BASE_URL if BASE_URL else R}{p}">\n'
        if p == 'index.html':
            links = [('#numeros', 'n_num'), ('#recursos', 'n_rec'), ('#tutorial', 'n_tut'), ('#como-usar', 'n_ling'), ('#comparar', 'n_cmp'), ('#testes', 'n_testes'), ('#compatibilidade', 'n_compat'), ('about.html', 'n_sobre'), ('migrate.html', 'n_mig')]
            body = tpl('index.html'); title = t['title']; desc = t['desc']; marca = t['marca_aria']; home = '#topo'
            foot = f'pip install vigia-browser · import vigia · vigia-instalar · vigia-gravar · <a href="about.html">{t["rod_sobre"]}</a>'
            ex = f'<script type="application/json" id="codigo">{js(C)}</script>\n<script type="application/json" id="cmpdados">{js(CMP)}</script>\n'
        elif p == 'about.html':
            links = [('index.html#tutorial', 'n_tut'), ('index.html#como-usar', 'n_ling'), ('index.html#comparar', 'n_cmp'), ('#ficha', 'n_ficha'), ('#como-funciona', 'n_como'), ('#versoes', 'n_versoes')]
            body = tpl('about.html'); title = t['sobre_title'] + ' · Vigia'; desc = t['sobre_desc']; marca = t['marca_inicio']; home = 'index.html'
            foot = f'<a href="index.html">{t["rod_inicio"]}</a>'; ex = ''
        else:
            links = [('index.html#tutorial', 'n_tut'), ('index.html#como-usar', 'n_ling'), ('index.html#comparar', 'n_cmp'), ('about.html', 'n_sobre')]
            body = tpl('migrate.html'); title = t['mig_title']; desc = t['mig_desc']; marca = t['marca_inicio']; home = 'index.html'
            foot = f'<a href="index.html">{t["rod_inicio"]}</a>'
            ex = f'<script type="application/json" id="codigo">{js({"sel": C["sel"]})}</script>\n'
        redir = ''
        if not d and p == 'index.html':
            mapa = {o: T[o]['_dir'] for o in LANGS if T[o]['_dir']}
            redir = '<script>(()=>{try{if(localStorage.getItem("vigia-idioma"))return;}catch(e){}const m=' + json.dumps(mapa) + ';for(const x of(navigator.languages||[navigator.language||"en"])){const k=String(x).toLowerCase().split("-")[0];if(k==="en")return;if(m[k]){location.replace(m[k]+"/index.html"+location.hash);return;}}})();</script>\n'
        tj = {k: v for k, v in t.items() if not k.startswith(('alt_', 'e_', 'p1', 'mods', 'versoes', 'f_', 'como_', 'sobre_', 'mig_title', 'mig_desc', 'search', 'desc', 'og', 'title', 't_', 'vps', 'testes_'))}
        extra = {'R': R, 'TITLE': html.escape(title), 'DESC': html.escape(desc, quote=True), 'BASE404': '', 'REDIR': redir, 'HREFLANG': hrl,
                 'OGLOC': OGLOC[l], 'HOME': home, 'MARCA': marca, 'CODE': l.upper(), 'SWITCH': sw,
                 'LINKS': ''.join(f'<a href="{h}">{t[k]}</a>' for h, k in links), 'FOOTDIR': foot, 'TJSON': js(tj), 'EXTRA_JSON': ex,
                 'N146': num(l, 163, 0, 'MB'), 'N39': num(l, 4.1, 1, 'ms'), 'N020': num(l, 0.08, 2, 's'),
                 'VERSAO': VERSAO, 'TESTES': bloco_testes(l, t) if p == 'index.html' else '',
                 'P1': ''.join(f'<li>{x}</li>' for x in t['p1']),
                 'MODS': ''.join(f'<tr><td>{m}</td><td>{x}</td></tr>' for m, x in zip(['navegador.py', 'recursos.py', 'cdp.py', 'flags.py', 'aio.py', 'gravar.py', 'instalar.py', 'pytest_plugin.py', 'localizador.py', 'contexto.py', 'cliente_http.py'], t['mods'])),
                 'VERSOES': ''.join(f'<li><b>0.{i + 1}</b><span>{x}</span></li>' for i, x in enumerate(t['versoes']))}
        page = render(tpl('head.html') + tpl('nav.html') + body + tpl('foot.html'), t, extra)
        (pasta / p).write_text(page)
    exportar(l, t, pasta)
# 404 (só um, na raiz; textos trocam pelo idioma da URL ou do navegador)
t = T['en']
E = {o: {k: T[o][k] for k in ('_lang', '_dir', 'e_title', 'e_h', 'e_p', 'e_inicio', 'e_tut', 'alt_404')} for o in LANGS}
sw = ''.join(f'<li><a href="{T[o]["_dir"] + "/" if T[o]["_dir"] else ""}index.html" hreflang="{HL[o]}" lang="{HL[o]}">{T[o]["_nome"]}<small>{o.upper()}</small></a></li>' for o in LANGS)
extra = {'R': '', 'TITLE': html.escape(t['e_title']), 'DESC': html.escape(t['e_p'], quote=True),
         'BASE404': '<script>if (location.hostname.endsWith(".github.io")) { const p = location.pathname.split("/")[1]; if (p) document.write(\'<base href="/\' + p + \'/">\'); }</script>\n',
         'REDIR': '', 'HREFLANG': '', 'OGLOC': 'en_US', 'HOME': 'index.html', 'MARCA': t['marca_inicio'], 'CODE': 'EN', 'SWITCH': sw,
         'LINKS': f'<a href="index.html#tutorial">{t["n_tut"]}</a><a href="index.html#como-usar">{t["n_ling"]}</a><a href="about.html">{t["n_sobre"]}</a>',
         'FOOTDIR': f'<a href="index.html">{t["rod_inicio"]}</a>', 'TJSON': js({k: t[k] for k in ('_lang', 'copiar', 'copiado', 'copiar_erro')}),
         'EXTRA_JSON': f'<script type="application/json" id="e404">{js(E)}</script>\n'}
(OUT / '404.html').write_text(render(tpl('head.html') + tpl('nav.html') + tpl('404.html') + tpl('foot.html'), t, extra))
print('ok', LANGS)
