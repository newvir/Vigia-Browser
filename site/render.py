"""O conteúdo das páginas em HTML pronto: recursos, tutorial, exemplos, comparação e o <head> para buscadores.

Até a 0.5.4 o vigia.js montava tudo isso no navegador: sem JavaScript (e para muitos buscadores) as seções ficavam
vazias, e um link como index.html#comparar parava no lugar errado. Agora o build escreve o HTML e o vigia.js só cuida
das abas, dos filtros e dos botões.
"""
import html
import json
import re

REPO = 'https://github.com/newvir/Vigia-Browser'
PYPI = 'https://pypi.org/project/vigia-browser/'
esc = lambda s: html.escape(str(s), quote=True)
PASSOS = ['1-abrir', '2-navegar', '3-achar', '4-interagir', '5-esperar', '6-ler', '7-abas', '8-arquivos']
VG = ' class="vg"'   # a coluna do Vigia na comparação
RECEITAS = ['esperas', 'rede', 'cookies', 'downloads']
METODOS = [
    ['Navegador()', 'Navegador.conectar(url)', 'nav.quit()'],
    ['get(url) · back() · forward() · refresh()', 'title · current_url · page_source', 'wait_load()'],
    ['find_element(By.CSS_SELECTOR, "...", timeout=5)', 'find_elements(...)', 'wait_visible(By.ID, "x", timeout=10)',
     'implicitly_wait(s)'],
    ['click() · fill(texto) · send_keys(..., Keys.ENTER) · clear()', 'text · get_attribute(n) · is_displayed()',
     'hover() · double_click() · context_click() · drag_to(alvo)', 'select_option(text=...) · upload(arquivo)'],
    ['wait_for_function(js)', 'wait_for_url(padrao)', 'wait_for_network_idle()',
     'wait_alert() · accept_alert() · dismiss_alert()'],
    ['execute_script(js, *args)', 'add_init_script(js)', 'expose_function(nome, fn)'],
    ['route(padrao, fn)', 'on_request(fn) · on_response(fn)', 'set_extra_headers({...}) · authenticate(u, s)',
     'set_offline(True) · throttle(kbps, kbps, ms)'],
    ['add_cookie({...}) · get_cookies() · delete_all_cookies()', 'save_storage_state(arq) · load_storage_state(arq)',
     'new_incognito_tab(url)'],
    ['new_tab(url) · switch_to_tab(aba) · close_tab()', 'frame(el)',
     'save_screenshot(arq, full_page=True) · print_page()', 'wait_download()'],
    ['emulate_device(nome) · set_geolocation · set_timezone · set_locale',
     'start_har() · stop_har(arq) · route_from_har(arq)', 'capture_console() → console_logs, page_errors',
     'cdp(metodo, params)'],
]


def realce(src, lang):
    marca = '#' if lang in ('py', 'sh', 'ps') else '//'
    return re.sub(rf'(^|\s)({marca}\s.*)$', r'\1<span class="c">\2</span>', esc(src), flags=re.M)


def bloco(t, nome, src, lang):
    return (f'<div class="codigo"><header><span>{esc(nome)}</span><button type="button" class="copiar" '
            f'aria-label="{esc(t["copiar"])}: {esc(nome)}">{esc(t["copiar"])}</button></header>'
            f'<pre>{realce(src, lang)}</pre></div>')


def tabela_selenium(t):
    linhas = [
        ('driver = webdriver.Chrome(options=opts)', 'nav = Navegador()', 1),
        ('driver.get(url) · title · current_url · page_source', t['sel_iguais'], 0),
        ('find_element(By.ID, "x") · find_elements(...)', t['sel_timeout'], 0),
        ('click() · send_keys() · clear() · text · get_attribute()', t['sel_fill'], 0),
        ('execute_script(js) · execute_async_script(js)', t['sel_iguais'], 0),
        ('add_cookie · get_cookies · delete_all_cookies', t['sel_iguais'], 0),
        ('implicitly_wait(s) · save_screenshot(arq) · quit()', t['sel_iguais'], 0),
        ('WebDriverWait(d, 10).until(EC.visibility_of_element_located((By.ID, "x")))',
         'nav.wait_visible(By.ID, "x", timeout=10)', 1),
        ('Select(el).select_by_visible_text("Pro")', 'el.select_option(text="Pro")', 1),
        ('driver.switch_to.alert.accept()', 'nav.wait_alert() · nav.accept_alert()', 1),
        ('driver.switch_to.frame(el)', 'frame = nav.frame(el)', 1),
        ('driver.switch_to.new_window("tab")', 'nav.new_tab(url) · nav.switch_to_tab(aba)', 1),
        ('ActionChains(d).move_to_element(el).perform()', 'el.hover()', 1),
        ('ActionChains(d).drag_and_drop(a, b).perform()', 'a.drag_to(b)', 1),
        ('driver.execute_cdp_cmd(metodo, params)', 'nav.cdp(metodo, params)', 1),
        ('driver.print_page()  ' + t['sel_b64'], 'nav.print_page()  ' + t['sel_bytes'], 1),
    ]
    return ''.join(f'<tr><td data-l="{esc(t["sel_col_a"])}"><code>{esc(a)}</code></td>'
                   f'<td data-l="{esc(t["sel_col_b"])}"><code>{esc(b)}</code></td>'
                   f'<td><span class="m {"muda" if m else "igual"}">{t["muda" if m else "igual"]}</span></td></tr>'
                   for a, b, m in linhas)


def linguagens(t, versao):
    cap = lambda n: n[0].upper() + n[1:]
    cdp = t['via_cdp']
    return [
        ('py', 'Python', t['nativo'], f'vigia-browser {versao}', 'pip install vigia-browser\nvigia-instalar',
         lambda n: n + '.py', 'py'),
        ('node', 'Node.js', cdp, 'puppeteer-core 26.3.0', 'npm i puppeteer-core', lambda n: n + '.mjs', 'js'),
        ('rust', 'Rust', cdp, 'chromiumoxide 0.9.1', 'cargo add chromiumoxide futures tokio -F tokio/full\n'
         'cargo add base64 serde_json   ' + t['rust_cmt'], lambda n: f'src/bin/{n}.rs', 'rs'),
        ('go', 'Go', cdp, 'chromedp 0.24.8', 'go get github.com/chromedp/chromedp', lambda n: f'{n}/main.go', 'go'),
        ('java', 'Java', cdp, 'Playwright 1.66.1', '<dependency>\n  <groupId>com.microsoft.playwright</groupId>\n'
         '  <artifactId>playwright</artifactId>\n  <version>1.66.1</version>\n</dependency>',
         lambda n: cap(n) + '.java', 'java'),
        ('cs', 'C#', cdp, 'PuppeteerSharp 26.3.0', 'dotnet add package PuppeteerSharp', lambda n: cap(n) + '.cs', 'cs'),
    ]


def abas(t, versao):
    """Os botões das abas e os painéis. Sem JavaScript o <noscript> do head.html mostra todos os painéis em sequência."""
    def passo(n, titulo, corpo):
        return f'<div class="passo"><div class="n" aria-hidden="true">{n}</div><div><h3>{titulo}</h3>{corpo}</div></div>'

    def subir(n, C):
        nome = lambda arq, cmd: f'{arq}  ({t["rode_com"]}: {cmd})'
        b = ''.join(f'<div data-so-bloco="{k}"{h}>{bloco(t, nome(arq, cmd), C[k]["vigia"], k)}</div>'
                    for k, h, arq, cmd in (('sh', '', 'vigia.sh', 'sh vigia.sh &'),
                                           ('ps', ' hidden', 'vigia.ps1', '.\\vigia.ps1')))
        return passo(n, t['p_subir'], f'<p>{t["subir_txt"]}</p><div class="so" role="group" aria-label="{esc(t["sistema"])}">'
                     '<button type="button" aria-pressed="true" data-so="sh">Linux</button>'
                     '<button type="button" aria-pressed="false" data-so="ps">Windows</button></div>'
                     f'{b}<div class="aviso">{t["aviso"]}</div>')

    def montar(C):
        botoes, paineis = [], []
        for i, (lid, nome, tipo, ok, instalar, arq, lang) in enumerate(linguagens(t, versao)):
            botoes.append(f'<button type="button" role="tab" id="aba-{lid}" aria-controls="p-{lid}" '
                          f'aria-selected="{"false" if i else "true"}" tabindex="{-1 if i else 0}">{nome}<small>{esc(tipo)}</small></button>')
            xml = lid == 'java'
            nota = f'<p class="nota-l">{esc(t["java_nota"])}</p>' if xml else ''
            partes = [lambda n: passo(n, t['p_instale'], bloco(t, 'pom.xml' if xml else 'terminal', instalar,
                                                               'xml' if xml else 'sh') + nota)]
            if lid != 'py':
                partes.append(lambda n: subir(n, C))
            partes.append(lambda n: passo(n, t['p_inicio'],
                                          f'<p>{t["inicio_txt"]}</p>{bloco(t, arq("inicio"), C[lid]["inicio"], lang)}'))
            chips = ''.join(f'<button type="button" aria-pressed="{"false" if j else "true"}" data-rec="{lid}:{k}">'
                            f'{t["receitas"][k]}</button>' for j, k in enumerate(RECEITAS))
            blocos = ''.join(f'<div data-rec-bloco="{lid}:{k}"{" hidden" if j else ""}>{bloco(t, arq(k), C[lid][k], lang)}</div>'
                             for j, k in enumerate(RECEITAS))
            partes.append(lambda n: passo(n, t['p_receitas'], f'<div class="chips" role="group" '
                                          f'aria-label="{esc(t["p_receitas"])}">{chips}</div>{blocos}'))
            if lid == 'py':
                ref = ''.join(f'<section><h4>{g}</h4><dl>'
                              + ''.join(f'<dt>{esc(m)}</dt><dd>{esc(d)}</dd>' for m, d in zip(METODOS[k], ds))
                              + '</dl></section>' for k, (g, ds) in enumerate(t['ref']))
                partes.append(lambda n: passo(n, t['p_ref'], f'<p>{t["ref_txt"]}</p><div class="ref">{ref}</div>'))
            paineis.append(f'<div class="painel" role="tabpanel" id="p-{lid}" aria-labelledby="aba-{lid}"{" hidden" if i else ""}>'
                           f'<p class="nome-painel" hidden>{nome} · {esc(tipo)}</p><span class="selo ok">{esc(ok)}</span>'
                           + ''.join(f(n) for n, f in enumerate(partes, 1)) + '</div>')
        return ''.join(botoes), ''.join(paineis)
    return montar


def tabela_cmp(l, t, ferr, grupos, num):
    M = t['cmp']
    sim = {'+': ('mais', '▲'), '-': ('menos', '▼'), '=': ('igual', '='), '?': ('nm', '?')}

    def cel(c):
        if isinstance(c, str):
            return f'<span class="nm">{esc(M["nm"])}</span>' if c == '@nm' else esc(M[c[1:]] if c.startswith('@') else c)
        if len(c) == 3:
            return esc(num(l, c[0], c[2], c[1]))
        quando = f'<time datetime="{esc(c[1])}">{esc(c[1])}</time>' if c[1] else esc(M['unpub'])
        return f'{esc(c[0])} <small>({quando})</small>'

    h = [f'<thead><tr><th scope="col">{esc(t["cmp_ponto"])}</th><th scope="col" class="res">{esc(t["cmp_res"])}</th>'
         + ''.join(f'<th scope="col"{VG if not i else ""}>{esc(f)}</th>' for i, f in enumerate(ferr)) + '</tr></thead>']
    for g, linhas in grupos:
        h.append(f'<tbody><tr class="g"><th colspan="{len(ferr) + 2}" scope="rowgroup">{esc(M[g])}</th></tr>')
        for r, cs, s, v in linhas:
            cl, sy = sim[s]
            nms = sum(1 for c in cs if c == '@nm') > 2
            tds = ''
            for i, c in enumerate(cs):
                cls = VG if not i else ' class="nmc"' if nms and c == '@nm' else ''
                tds += f'<td data-l="{esc(ferr[i])}"{cls}>{cel(c)}</td>'
            if nms:
                tds += f'<td class="so-cel nm">{esc(t["cmp_outros_nm"])}</td>'
            h.append(f'<tr data-s="{s}"><th scope="row">{esc(M[r])}</th><td class="res">'
                     f'<span class="s {cl}" aria-hidden="true">{sy}</span>{esc(M[v])}</td>{tds}</tr>')
        h.append('</tbody>')
    leg = ''.join(f'<span><span class="s {c}" aria-hidden="true">{s}</span>{esc(t[k])}</span>' for c, s, k in
                  (('mais', '▲', 'leg_mais'), ('menos', '▼', 'leg_menos'), ('igual', '=', 'leg_igual'), ('nm', '?', 'leg_nm')))
    return ''.join(h), leg


def conteudo(l, t, C, versao, num, ferr, grupos):
    """As partes que os tpl/*.html pedem com {{@NOME}}."""
    botoes, paineis = abas(t, versao)(C)
    cmp_tab, leg = tabela_cmp(l, t, ferr, grupos, num)
    return {
        'CIFRAS': ''.join(f'<div class="cifra"><b>{v}</b><span>{r}</span>{f"<small>{d}</small>" if d else ""}</div>'
                          for v, r, d in t['cifras']),
        'GRADE': ''.join(f'<div class="item"><h3>{a}</h3><p>{b}</p></div>' for a, b in t['recursos']),
        'COMPAT': ''.join(f'<tr><th scope="row">{a}</th><td>{b}</td></tr>' for a, b in t['compat']),
        'PASSOS': ''.join(f'<li><div><h3><span>{i}</span>{a}</h3><p>{b}</p></div>'
                          f'{bloco(t, k[2:] + ".py", C["tut"][k], "py")}</li>'
                          for i, (k, (a, b)) in enumerate(zip(PASSOS, t['passos']), 1)),
        'TABSEL': tabela_selenium(t),
        'DUAS': bloco(t, 'selenium.py', C['sel']['selenium'], 'py') + bloco(t, 'vigia.py', C['sel']['vigia'], 'py'),
        'ABAS': botoes, 'PAINEIS': paineis, 'CMP': cmp_tab, 'LEG2': leg,
    }


def endereco(base, pasta, pagina):
    """O endereço canônico: a pasta, sem index.html (as duas formas abrem a mesma página no GitHub Pages)."""
    return base + (pasta + '/' if pasta else '') + ('' if pagina == 'index.html' else pagina)


def cabeca(base, T, l, pagina, titulo, descricao, versao, ogloc):
    """canonical, hreflang, Open Graph, cartão do Twitter e dados estruturados, tudo com endereço completo."""
    url = endereco(base, T[l]['_dir'], pagina)
    h = [f'<link rel="canonical" href="{url}">']
    h += [f'<link rel="alternate" hreflang="{d["_lang"]}" href="{endereco(base, d["_dir"], pagina)}">' for d in T.values()]
    h.append(f'<link rel="alternate" hreflang="x-default" href="{endereco(base, "", pagina)}">')
    meta = [('og:type', 'website'), ('og:site_name', 'Vigia'), ('og:url', url), ('og:title', titulo),
            ('og:description', T[l]['og'] if pagina == 'index.html' else descricao), ('og:image', base + 'vigia-og.jpg'),
            ('og:image:width', '1200'), ('og:image:height', '630'), ('og:image:alt', T[l]['alt_heroi']), ('og:locale', ogloc[l])]
    meta += [('og:locale:alternate', ogloc[o]) for o in T if o != l]
    h += [f'<meta property="{k}" content="{esc(v)}">' for k, v in meta]
    h.append('<meta name="twitter:card" content="summary_large_image">')
    if pagina == 'index.html':
        ld = {'@context': 'https://schema.org', '@type': ['SoftwareApplication', 'SoftwareSourceCode'], 'name': 'Vigia',
              'alternateName': 'vigia-browser', 'description': descricao, 'url': url, 'image': base + 'vigia-og.jpg',
              'applicationCategory': 'DeveloperApplication', 'operatingSystem': 'Linux, Windows',
              'programmingLanguage': 'Python', 'runtimePlatform': 'Python 3.10+', 'softwareVersion': versao,
              'license': 'https://opensource.org/license/mit', 'codeRepository': REPO, 'downloadUrl': PYPI,
              'inLanguage': T[l]['_lang'], 'author': {'@type': 'Person', 'name': 'Newvir', 'url': 'https://github.com/newvir'},
              'offers': {'@type': 'Offer', 'price': 0, 'priceCurrency': 'USD'}}
        h.append('<script type="application/ld+json">' + json.dumps(ld, ensure_ascii=False).replace('</', '<\\/') + '</script>')
    return '\n'.join(h) + '\n'


def redireciona(T):
    """Só na raiz: manda para o idioma já escolhido ou, na primeira visita, para o do navegador.

    Quem veio de outra página do site pediu o inglês (até pelo "abrir em nova guia", que não dispara click): fica."""
    mapa = {o: d['_dir'] for o, d in T.items()}
    return ('<script>(()=>{const m=' + json.dumps(mapa) + ';let s=null;try{s=localStorage.getItem("vigia-idioma")}catch(e){}'
            'const aqui=location.origin+location.pathname.replace(/[^/]*$/,"");if(document.referrer.startsWith(aqui))return;'
            'for(const x of s?[s]:(navigator.languages||[navigator.language||"en"])){const k=String(x).toLowerCase().split("-")[0];'
            'if(k in m){if(m[k])location.replace(m[k]+"/index.html"+location.search+location.hash);return}}})();</script>\n')


def sitemap(base, T, paginas):
    """Um <url> por página e idioma, cada um com as versões nas outras línguas."""
    h = ['<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
         'xmlns:xhtml="http://www.w3.org/1999/xhtml">']
    for p in paginas:
        alt = ''.join(f'\n  <xhtml:link rel="alternate" hreflang="{d["_lang"]}" href="{endereco(base, d["_dir"], p)}"/>'
                      for d in T.values())
        h += [f' <url>\n  <loc>{endereco(base, d["_dir"], p)}</loc>{alt}\n </url>' for d in T.values()]
    return '\n'.join(h) + '\n</urlset>\n'
