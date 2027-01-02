{
const $ = s => document.querySelector(s);
const T = JSON.parse($('#t').textContent);
const aviso = $('#aviso');

/* o HTML já vem pronto do build (render.py); aqui ficam só as abas, os filtros e os botões */
if ($('#paineis')) {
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
      const j = { ArrowRight: (i + 1) % abas.length, ArrowLeft: (i + abas.length - 1) % abas.length, Home: 0, End: abas.length - 1 }[e.key];
      if (j === undefined) return;
      e.preventDefault();
      escolher(abas[j].id.slice(4), true);
    });
  });
  try { const s = localStorage.getItem('vigia-aba'); if (s && document.getElementById('aba-' + s)) escolher(s); } catch (e) {}
}

if ($('#cmp')) {
  const df = new Intl.DateTimeFormat(T._lang, { year: 'numeric', month: 'short', day: 'numeric', timeZone: 'UTC' });
  document.querySelectorAll('#cmp time').forEach(t => { t.textContent = df.format(new Date(t.dateTime + 'T00:00:00Z')); });
  document.querySelectorAll('[data-f]').forEach(b => b.addEventListener('click', () => {
    const f = b.dataset.f;
    document.querySelectorAll('[data-f]').forEach(x => x.setAttribute('aria-pressed', x === b));
    document.querySelectorAll('#cmp tr[data-s]').forEach(tr => { tr.hidden = f !== 'todos' && tr.dataset.s !== f; });
    document.querySelectorAll('#cmp tbody').forEach(tb => { tb.hidden = !tb.querySelector('tr[data-s]:not([hidden])'); });
  }));
}

/* código e tabelas que rolam para o lado entram na ordem do Tab (o Safari não faz isso sozinho) */
if (window.ResizeObserver) {
  const ro = new ResizeObserver(xs => xs.forEach(({ target: x }) => {
    if (x.scrollWidth > x.clientWidth + 1) x.tabIndex = 0; else x.removeAttribute('tabindex');
  }));
  document.querySelectorAll('pre, .scroll').forEach(x => ro.observe(x));
}

/* 404: textos pelo idioma da URL ou do navegador */
const E = $('#e404');
if (E) {
  const L = JSON.parse(E.textContent);
  const seg = location.pathname.split('/').filter(Boolean);
  const nav0 = (navigator.language || 'en').toLowerCase().split('-')[0];
  const cod = seg.find(s => L[s]) || (L[nav0] ? nav0 : 'en');
  const pular = $('.pular'); /* com <base>, um href só com # sairia da página */
  if (pular) pular.href = location.pathname + '#conteudo';
  const x = L[cod];
  if (x) {
    const pre = x._dir ? x._dir + '/' : '';
    document.documentElement.lang = x._lang;
    document.title = x.e_title;
    document.querySelectorAll('[data-e]').forEach(el => { el.textContent = x[el.dataset.e]; if (el.dataset.eHref) el.setAttribute('href', pre + el.dataset.eHref); });
    document.querySelectorAll('[data-e-alt]').forEach(el => el.alt = x[el.dataset.eAlt]);
  }
}

const idioma = $('.idioma');
if (idioma) {
  document.addEventListener('keydown', e => {
    if (e.key !== 'Escape' || !idioma.open) return;
    const dentro = idioma.contains(document.activeElement);
    idioma.open = false;
    if (dentro) idioma.querySelector('summary').focus();
  });
  document.addEventListener('click', e => { if (!idioma.contains(e.target)) idioma.open = false; });
  idioma.addEventListener('focusout', e => { if (e.relatedTarget && !idioma.contains(e.relatedTarget)) idioma.open = false; });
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
  const txt = c.dataset.copia ?? c.closest('.codigo').querySelector('pre').textContent;
  const volta = c.dataset.volta ??= c.textContent;
  const dizer = m => {
    c.textContent = aviso.textContent = m;
    clearTimeout(c.relogio);
    c.relogio = setTimeout(() => { c.textContent = volta; aviso.textContent = ''; }, 1600);
  };
  /* sem HTTPS o navegador não oferece a área de transferência */
  if (!navigator.clipboard) { dizer(T.copiar_erro); return; }
  navigator.clipboard.writeText(txt).then(() => dizer(T.copiado), () => dizer(T.copiar_erro));
});

const r = document.documentElement, b = document.getElementById('tema');
if (b) {
  const rot = () => { const cl = r.dataset.tema === 'claro'; b.setAttribute('aria-label', cl ? b.dataset.aEscuro : b.dataset.aClaro); };
  b.addEventListener('click', () => {
    r.dataset.tema = r.dataset.tema === 'claro' ? 'escuro' : 'claro'; r.dataset.temaFixo = '1';
    try { localStorage.setItem('vigia-tema', r.dataset.tema); } catch (e) {}
    rot();
  });
  new MutationObserver(rot).observe(r, { attributes: true, attributeFilter: ['data-tema'] });
  rot();
}
}
