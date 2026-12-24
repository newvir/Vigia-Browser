{
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const T = JSON.parse($('#t').textContent);
const cj = $('#codigo'); const C = cj ? JSON.parse(cj.textContent) : {};
const realce = (src, lang) => {
  let h = esc(src);
  if (lang === 'py' || lang === 'sh' || lang === 'ps') h = h.replace(/(^|\s)(#\s.*)$/gm, '$1<span class="c">$2</span>');
  else h = h.replace(/(^|\s)(\/\/\s.*)$/gm, '$1<span class="c">$2</span>');
  return h;
};
const bloco = (nome, src, lang) => `<div class="codigo"><header><span>${esc(nome)}</span><button class="copiar" data-src="${esc(src)}">${esc(T.copiar)}</button></header><pre>${realce(src, lang)}</pre></div>`;
const tem = s => document.querySelector(s);

if (tem('#cifras')) $('#cifras').innerHTML = T.cifras.map(([v, r, d]) => `<div class="cifra"><b>${v}</b><span>${r}</span>${d ? `<small>${d}</small>` : ''}</div>`).join('');
if (tem('#grade')) $('#grade').innerHTML = T.recursos.map(([t, d]) => `<div class="item"><h3>${t}</h3><p>${d}</p></div>`).join('');
if (tem('#compat')) $('#compat tbody').innerHTML = T.compat.map(([k, v]) => `<tr><th>${k}</th><td>${v}</td></tr>`).join('');

if (tem('#passos')) {
  const ks = ['1-abrir', '2-navegar', '3-achar', '4-interagir', '5-esperar', '6-ler', '7-abas', '8-arquivos'];
  $('#passos').innerHTML = T.passos.map(([t, d], i) => `<li><div><h3><span>${i + 1}</span>${t}</h3><p>${d}</p></div>${bloco(ks[i].slice(2) + '.py', C.tut[ks[i]], 'py')}</li>`).join('');
}

if (tem('#tabsel')) {
  const sel = [
    ['driver = webdriver.Chrome(options=opts)', 'nav = Navegador()', 1],
    ['driver.get(url) · title · current_url · page_source', T.sel_iguais, 0],
    ['find_element(By.ID, "x") · find_elements(...)', T.sel_timeout, 0],
    ['click() · send_keys() · clear() · text · get_attribute()', T.sel_fill, 0],
    ['execute_script(js) · execute_async_script(js)', T.sel_iguais, 0],
    ['add_cookie · get_cookies · delete_all_cookies', T.sel_iguais, 0],
    ['implicitly_wait(s) · save_screenshot(arq) · quit()', T.sel_iguais, 0],
    ['WebDriverWait(d, 10).until(EC.visibility_of_element_located((By.ID, "x")))', 'nav.wait_visible(By.ID, "x", timeout=10)', 1],
    ['Select(el).select_by_visible_text("Pro")', 'el.select_option(text="Pro")', 1],
    ['driver.switch_to.alert.accept()', 'nav.wait_alert() · nav.accept_alert()', 1],
    ['driver.switch_to.frame(el)', 'frame = nav.frame(el)', 1],
    ['driver.switch_to.new_window("tab")', 'nav.new_tab(url) · nav.switch_to_tab(aba)', 1],
    ['ActionChains(d).move_to_element(el).perform()', 'el.hover()', 1],
    ['ActionChains(d).drag_and_drop(a, b).perform()', 'a.drag_to(b)', 1],
    ['driver.execute_cdp_cmd(metodo, params)', 'nav.cdp(metodo, params)', 1],
    ['driver.print_page()  ' + T.sel_b64, 'nav.print_page()  ' + T.sel_bytes, 1],
  ];
  $('#tabsel tbody').innerHTML = sel.map(([a, b, m]) => `<tr><td><code>${esc(a)}</code></td><td><code>${esc(b)}</code></td><td><span class="m ${m ? 'muda' : 'igual'}">${m ? T.muda : T.igual}</span></td></tr>`).join('');
  $('#duas').innerHTML = bloco('selenium.py', C.sel.selenium, 'py') + bloco('vigia.py', C.sel.vigia, 'py');
}

if (tem('#paineis')) {
  const passo = (n, titulo, corpo) => `<div class="passo"><div class="n">${n}</div><div><h3>${titulo}</h3>${corpo}</div></div>`;
  const subir = n => passo(n, T.p_subir, `
    <p>${T.subir_txt}</p>
    <div class="so" role="group" aria-label="${esc(T.sistema)}"><button aria-pressed="true" data-so="sh">Linux</button><button aria-pressed="false" data-so="ps">Windows</button></div>
    <div data-so-bloco="sh">${bloco(`vigia.sh  (${T.rode_com}: sh vigia.sh &)`, C.sh.vigia, 'sh')}</div>
    <div data-so-bloco="ps" hidden>${bloco(`vigia.ps1  (${T.rode_com}: .\\vigia.ps1)`, C.ps.vigia, 'ps')}</div>
    <div class="aviso">${T.aviso}</div>`);
  const RECEITAS = ['esperas', 'rede', 'cookies', 'downloads'];
  const linguagens = [
    {id:'py', nome:'Python', tipo:T.nativo, ok:'vigia-browser 0.4.0', instalar:'pip install vigia-browser\nvigia-instalar', arq:n => n + '.py', lang:'py'},
    {id:'node', nome:'Node.js', tipo:T.via_cdp, ok:'puppeteer-core 26.3.0', instalar:'npm i puppeteer-core', arq:n => n + '.mjs', lang:'js'},
    {id:'rust', nome:'Rust', tipo:T.via_cdp, ok:'chromiumoxide 0.9.1', instalar:'cargo add chromiumoxide futures tokio -F tokio/full\ncargo add base64 serde_json   ' + T.rust_cmt, arq:n => `src/bin/${n}.rs`, lang:'rs'},
    {id:'go', nome:'Go', tipo:T.via_cdp, ok:'chromedp 0.24.8', instalar:'go get github.com/chromedp/chromedp', arq:n => `${n}/main.go`, lang:'go'},
    {id:'java', nome:'Java', tipo:T.via_cdp, ok:'Playwright 1.66.1', instalar:'<dependency>\n  <groupId>com.microsoft.playwright</groupId>\n  <artifactId>playwright</artifactId>\n  <version>1.66.1</version>\n</dependency>', arq:n => n[0].toUpperCase() + n.slice(1) + '.java', lang:'java', nota:T.java_nota},
    {id:'cs', nome:'C#', tipo:T.via_cdp, ok:'PuppeteerSharp 26.3.0', instalar:'dotnet add package PuppeteerSharp', arq:n => n[0].toUpperCase() + n.slice(1) + '.cs', lang:'cs'},
  ];
  const METODOS = [
    ['Navegador(preset="leve")', 'Navegador.conectar(url)', 'nav.quit()'],
    ['get(url) · back() · forward() · refresh()', 'title · current_url · page_source', 'wait_load()'],
    ['find_element(By.CSS_SELECTOR, "...", timeout=5)', 'find_elements(...)', 'wait_visible(By.ID, "x", timeout=10)', 'implicitly_wait(s)'],
    ['click() · fill(texto) · send_keys(..., Keys.ENTER) · clear()', 'text · get_attribute(n) · is_displayed()', 'hover() · double_click() · context_click() · drag_to(alvo)', 'select_option(text=...) · upload(arquivo)'],
    ['wait_for_function(js)', 'wait_for_url(padrao)', 'wait_for_network_idle()', 'wait_alert() · accept_alert() · dismiss_alert()'],
    ['execute_script(js, *args)', 'add_init_script(js)', 'expose_function(nome, fn)'],
    ['route(padrao, fn)', 'on_request(fn) · on_response(fn)', 'set_extra_headers({...}) · authenticate(u, s)', 'set_offline(True) · throttle(kbps, kbps, ms)'],
    ['add_cookie({...}) · get_cookies() · delete_all_cookies()', 'save_storage_state(arq) · load_storage_state(arq)', 'new_incognito_tab(url)'],
    ['new_tab(url) · switch_to_tab(aba) · close_tab()', 'frame(el)', 'save_screenshot(arq, full_page=True) · print_page()', 'wait_download()'],
    ['emulate_device(nome) · set_geolocation · set_timezone · set_locale', 'start_har() · stop_har(arq) · route_from_har(arq)', 'capture_console() → console_logs, page_errors', 'cdp(metodo, params)'],
  ];
  $('#abas').innerHTML = linguagens.map((l, i) => `<button role="tab" id="aba-${l.id}" aria-controls="p-${l.id}" aria-selected="${i === 0}" tabindex="${i === 0 ? 0 : -1}">${l.nome}<small>${esc(l.tipo)}</small></button>`).join('');
  $('#paineis').innerHTML = linguagens.map((l, i) => {
    const cod = C[l.id], py = l.id === 'py';
    let n = 1;
    let h = passo(n++, T.p_instale, `${bloco(l.id === 'java' ? 'pom.xml' : 'terminal', l.instalar, l.id === 'java' ? 'xml' : 'sh')}${l.nota ? `<p style="margin-top:10px">${esc(l.nota)}</p>` : ''}`);
    if (!py) h += subir(n++);
    h += passo(n++, T.p_inicio, `<p>${T.inicio_txt}</p>${bloco(l.arq('inicio'), cod.inicio, l.lang)}`);
    h += passo(n++, T.p_receitas, `<div class="chips" role="group" aria-label="${esc(T.p_receitas)}">${RECEITAS.map((k, j) => `<button aria-pressed="${j === 0}" data-rec="${l.id}:${k}">${T.receitas[k]}</button>`).join('')}</div>
      ${RECEITAS.map((k, j) => `<div data-rec-bloco="${l.id}:${k}" ${j ? 'hidden' : ''}>${bloco(l.arq(k), cod[k], l.lang)}</div>`).join('')}`);
    if (py) h += passo(n++, T.p_ref, `<p>${T.ref_txt}</p>
      <div class="ref">${T.ref.map(([t, ds], g) => `<section><h4>${t}</h4><dl>${ds.map((d, k) => `<dt>${esc(METODOS[g][k])}</dt><dd>${esc(d)}</dd>`).join('')}</dl></section>`).join('')}</div>`);
    return `<div class="painel" role="tabpanel" id="p-${l.id}" aria-labelledby="aba-${l.id}" ${i ? 'hidden' : ''}><span class="selo ok">${esc(l.ok)}</span>${h}</div>`;
  }).join('');
  const abas = [...document.querySelectorAll('#abas [role=tab]')];
  const escolher = (id, foco) => {
    abas.forEach(b => {
      const on = b.id === 'aba-' + id;
      b.setAttribute('aria-selected', on); b.tabIndex = on ? 0 : -1;
      document.getElementById(b.getAttribute('aria-controls')).hidden = !on;
      if (on && foco) b.focus();
    });
    try { localStorage.setItem('vigia-aba', id); } catch (e) {}
  };
  abas.forEach((b, i) => {
    b.addEventListener('click', () => escolher(b.id.slice(4)));
    b.addEventListener('keydown', e => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      const j = (i + (e.key === 'ArrowRight' ? 1 : abas.length - 1)) % abas.length;
      escolher(abas[j].id.slice(4), true);
    });
  });
  try { const s = localStorage.getItem('vigia-aba'); if (s && document.getElementById('aba-' + s)) escolher(s); } catch (e) {}
}

const cmpj = $('#cmpdados');
if (cmpj && tem('#cmp')) {
  const D = JSON.parse(cmpj.textContent), M = T.cmp;
  const nf = (v, d) => new Intl.NumberFormat(T._lang, { minimumFractionDigits: d, maximumFractionDigits: d }).format(v);
  const df = s => new Intl.DateTimeFormat(T._lang, { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' }).format(new Date(s + 'T00:00:00Z'));
  const cel = c => {
    if (typeof c === 'string') return c === '@nm' ? `<span class="nm">${esc(M.nm)}</span>` : esc(c[0] === '@' ? M[c.slice(1)] : c);
    if (c.length === 3) return esc(nf(c[0], c[2]) + (c[1] ? ' ' + ((T._u || {})[c[1]] || c[1]) : ''));
    return esc(c[0]) + (c[1] ? ` <small>(${esc(df(c[1]))})</small>` : ` <small>(${esc(M.unpub)})</small>`);
  };
  const SIM = { '+': ['mais', '▲'], '-': ['menos', '▼'], '=': ['igual', '='], '?': ['nm', '?'] };
  let h = `<thead><tr><th scope="col">${esc(T.cmp_ponto)}</th><th scope="col" class="res">${esc(T.cmp_res)}</th>${D.ferr.map((f, i) => `<th scope="col"${i ? '' : ' class="vg"'}>${esc(f)}</th>`).join('')}</tr></thead><tbody>`;
  for (const [g, rows] of D.grupos) {
    h += `<tr class="g" data-g="${g}"><th colspan="${D.ferr.length + 2}" scope="rowgroup">${esc(M[g])}</th></tr>`;
    for (const [r, cs, s, v] of rows) {
      const [cl, sy] = SIM[s];
      const nms = cs.filter(c => c === '@nm').length > 2;
      h += `<tr data-s="${s}" data-grupo="${g}"><th scope="row">${esc(M[r])}</th><td class="res"><span class="s ${cl}" aria-hidden="true">${sy}</span>${esc(M[v])}</td>${cs.map((c, i) => `<td data-l="${esc(D.ferr[i])}" class="${i ? '' : 'vg'}${nms && c === '@nm' ? ' nmc' : ''}">${cel(c)}</td>`).join('')}${nms ? `<td class="so-cel nm">${esc(T.cmp_outros_nm)}</td>` : ''}</tr>`;
    }
  }
  $('#cmp').innerHTML = h + '</tbody>';
  $('#leg2').innerHTML = [['mais', '▲', T.leg_mais], ['menos', '▼', T.leg_menos], ['igual', '=', T.leg_igual], ['nm', '?', T.leg_nm]].map(([c, s, t]) => `<span><span class="s ${c}" aria-hidden="true">${s}</span>${esc(t)}</span>`).join('');
  document.querySelectorAll('[data-f]').forEach(b => b.addEventListener('click', () => {
    const f = b.dataset.f;
    document.querySelectorAll('[data-f]').forEach(x => x.setAttribute('aria-pressed', x === b));
    document.querySelectorAll('#cmp tbody tr[data-s]').forEach(tr => tr.hidden = f !== 'todos' && tr.dataset.s !== f);
    document.querySelectorAll('#cmp tbody tr.g').forEach(tr => tr.hidden = f !== 'todos' && !document.querySelector(`#cmp tr[data-grupo="${tr.dataset.g}"]:not([hidden])`));
  }));
}

/* 404: textos pelo idioma da URL ou do navegador */
const E = $('#e404');
if (E) {
  const L = JSON.parse(E.textContent);
  const seg = location.pathname.split('/').filter(Boolean);
  const nav0 = (navigator.language || 'en').toLowerCase().split('-')[0];
  const cod = seg.find(s => L[s]) || (L[nav0] ? nav0 : 'en');
  const x = L[cod];
  if (x) {
    const pre = x._dir ? x._dir + '/' : '';
    document.documentElement.lang = x._lang;
    document.title = x.e_title;
    document.querySelectorAll('[data-e]').forEach(el => { el.textContent = x[el.dataset.e]; if (el.dataset.eHref) el.setAttribute('href', pre + el.dataset.eHref); });
    document.querySelectorAll('[data-e-alt]').forEach(el => el.alt = x[el.dataset.eAlt]);
  }
}

document.querySelectorAll('.idioma a[hreflang]').forEach(a => a.addEventListener('click', () => { try { localStorage.setItem('vigia-idioma', a.getAttribute('hreflang')); } catch (e) {} }));

document.addEventListener('click', e => {
  const so = e.target.closest('[data-so]');
  if (so) {
    const v = so.dataset.so;
    document.querySelectorAll('[data-so]').forEach(b => b.setAttribute('aria-pressed', b.dataset.so === v));
    document.querySelectorAll('[data-so-bloco]').forEach(d => d.hidden = d.dataset.soBloco !== v);
    return;
  }
  const rc = e.target.closest('[data-rec]');
  if (rc) {
    const [lid] = rc.dataset.rec.split(':');
    document.querySelectorAll(`[data-rec^="${lid}:"]`).forEach(b => b.setAttribute('aria-pressed', b === rc));
    document.querySelectorAll(`[data-rec-bloco^="${lid}:"]`).forEach(d => d.hidden = d.dataset.recBloco !== rc.dataset.rec);
    return;
  }
  const c = e.target.closest('.copiar');
  if (!c) return;
  const txt = c.dataset.src ?? c.dataset.copia;
  const volta = c.textContent;
  navigator.clipboard.writeText(txt).then(() => { c.textContent = T.copiado; }, () => { c.textContent = T.copiar_erro; })
    .finally(() => setTimeout(() => { c.textContent = volta; }, 1600));
});

const r = document.documentElement, b = document.getElementById('tema');
if (b) {
  const rot = () => { const cl = r.dataset.tema === 'claro'; b.querySelector('span').textContent = cl ? b.dataset.escuro : b.dataset.claro; b.setAttribute('aria-label', cl ? b.dataset.aEscuro : b.dataset.aClaro); };
  b.addEventListener('click', () => {
    r.dataset.tema = r.dataset.tema === 'claro' ? 'escuro' : 'claro'; r.dataset.temaFixo = '1';
    try { localStorage.setItem('vigia-tema', r.dataset.tema); } catch (e) {}
    rot();
  });
  new MutationObserver(rot).observe(r, { attributes: true, attributeFilter: ['data-tema'] });
  rot();
}
}
