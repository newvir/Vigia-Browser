"""Localizadores (como os do Playwright): achar elementos pelo significado, esperar e agir.

    nav.get_by_role("button", name="Entrar").click()
    nav.get_by_label("E-mail").fill("eu@exemplo.com")
    expect(nav.get_by_text("Bem-vindo")).to_be_visible()

Um Locator não guarda o elemento: ele procura de novo a cada uso, então não fica "velho" quando a página muda.
Antes de agir, espera o elemento existir, ser um só, ficar visível, parar de se mexer, estar habilitado e
receber o clique (nada por cima). Tudo roda num único script por tentativa, sem dependência nova.
"""
import re
import time

from .cdp import CDPError, UnexpectedAlertOpenException

__all__ = ["Locator", "FrameLocator", "StrictModeViolation", "expect", "LocalizadorMixin"]


class StrictModeViolation(Exception):
    """A ação pede um elemento só, mas o localizador achou vários. Use .first, .nth(i) ou .filter()."""


class _NaoAchado(TimeoutError):
    """O prazo acabou sem achar o elemento (ou o iframe). Separa isso do TimeoutError de um Chrome que não responde."""


# ---------------------------------------------------------------------------------------------------------------
# O script que roda na página. `this` é o window (busca no documento) ou um elemento (busca dentro dele).
# chain: lista de passos. Busca: procura dentro de cada item atual. Filtro: tira itens. modo: o que devolver.
# Atravessa shadow DOM aberto em todas as buscas (como o Playwright).
_JS = r"""function(chain, modo, extra){
const norm = s => (s == null ? '' : String(s)).replace(/[\s\u00a0\u200b]+/g, ' ').trim();
const limpo = s => norm((s == null ? '' : String(s)).replace(/[\u00ad\u200b]/g, ''));  // tira o que não aparece na tela
const casa = (m, s) => {
  if (m == null) return true;
  s = limpo(s);
  if (m.re !== undefined) {
    try { m.rx = m.rx || new RegExp(m.re, m.fl); } catch (e) { throw new Error('o Chrome não entende esta regex: ' + e.message); }
    return m.rx.test(s);
  }
  return m.exato ? s === limpo(m.v) : s.toLowerCase().includes(limpo(m.v).toLowerCase());
};
const IGNORAR = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'HEAD', 'META', 'LINK', 'TITLE']);
const raizes = r => {  // r e os shadow roots abertos dentro dele
  const out = [r];
  for (let i = 0; i < out.length; i++)
    for (const e of out[i].querySelectorAll('*')) if (e.shadowRoot) out.push(e.shadowRoot);
  return out;
};
const todos = r => { const out = []; for (const x of raizes(r)) for (const e of x.querySelectorAll('*')) out.push(e); return out; };
const pai = x => x.parentElement || (x.getRootNode && x.getRootNode().host) || null;
// display: contents não tem caixa própria (checkVisibility diz false), mas o conteúdo aparece.
const semCaixa = (e, est) => est.display === 'contents' && est.visibility === 'visible'
  && (() => { let x = e.assignedSlot || pai(e); while (x && getComputedStyle(x).display === 'contents') x = x.assignedSlot || pai(x);
              return !x || !x.checkVisibility || x.checkVisibility(); })();
const desenhado = e => !e.checkVisibility || e.checkVisibility({visibilityProperty: true}) || semCaixa(e, getComputedStyle(e));
const visivel = e => {
  if (!e.isConnected || !desenhado(e)) return false;
  const r = e.getBoundingClientRect(); if (r.width > 0 && r.height > 0) return true;
  if (getComputedStyle(e).display !== 'contents') return false;
  return [...e.childNodes].some(n => {
    if (n.nodeType === 1) return visivel(n);
    if (n.nodeType !== 3) return false;
    const g = document.createRange(); g.selectNode(n); const q = g.getBoundingClientRect(); return q.width > 0 && q.height > 0;
  });
};
const escondidoAria = e => {
  for (let x = e; x; x = pai(x)) if (x.getAttribute && x.getAttribute('aria-hidden') === 'true') return true;
  if (e.tagName === 'OPTION' || e.tagName === 'OPTGROUP') {  // lista fechada: a opção não é desenhada, mas existe
    const s = e.closest('select'); if (s) return !desenhado(s);
  }
  return !desenhado(e);
};
let _rot = null;  // controle -> rótulos, montado uma vez por busca (e.labels é lento: varre o documento a cada um)
const rotulosDe = e => {
  if (!_rot) {
    _rot = new Map();
    for (const r of raizes(document)) for (const l of r.querySelectorAll('label')) {
      const c = l.control; if (c) { if (!_rot.has(c)) _rot.set(c, []); _rot.get(c).push(l); }
    }
  }
  return _rot.get(e) || [];
};
const porId = (e, id) => { const r = e.getRootNode(); return (r.getElementById ? r.getElementById(id) : null) || document.getElementById(id); };
const TAGROLE = {BUTTON:'button', TEXTAREA:'textbox', OPTION:'option', NAV:'navigation', MAIN:'main', ASIDE:'complementary',
  FORM:'form', DIALOG:'dialog', TABLE:'table', TR:'row', TD:'cell', TH:'columnheader', THEAD:'rowgroup', TBODY:'rowgroup',
  TFOOT:'rowgroup', UL:'list', OL:'list', MENU:'list', LI:'listitem', PROGRESS:'progressbar', ARTICLE:'article',
  FIELDSET:'group', DETAILS:'group', HR:'separator', P:'paragraph', OUTPUT:'status', METER:'meter', FIGURE:'figure',
  DL:'list', DT:'term', DD:'definition', BLOCKQUOTE:'blockquote', CAPTION:'caption', CODE:'code', IFRAME:'iframe',
  H1:'heading', H2:'heading', H3:'heading', H4:'heading', H5:'heading', H6:'heading', SUMMARY:'button',
  EM:'emphasis', STRONG:'strong', DEL:'deletion', INS:'insertion', SUB:'subscript', SUP:'superscript', TIME:'time',
  MARK:'mark', DFN:'term', SEARCH:'search', OPTGROUP:'group', svg:'img', math:'math'};
const PAPEIS = new Set(('alert alertdialog application article banner blockquote button caption cell checkbox code ' +
  'columnheader combobox comment complementary contentinfo definition deletion dialog directory document emphasis feed ' +
  'figure form generic grid gridcell group heading image img insertion link list listbox listitem log main mark marquee ' +
  'math menu menubar menuitem menuitemcheckbox menuitemradio meter navigation none note option paragraph presentation ' +
  'progressbar radio radiogroup region row rowgroup rowheader scrollbar search searchbox separator slider spinbutton ' +
  'status strong subscript suggestion superscript switch tab table tablist tabpanel term textbox time timer toolbar ' +
  'tooltip tree treegrid treeitem').split(' '));
const decorativo = r => r === 'none' || r === 'presentation';
// role=none não vale em quem recebe foco ou tem aria-* global: o navegador mantém o papel da tag.
const resisteANone = e => e.hasAttribute('tabindex') || e.matches('a[href],button,input,select,textarea,summary,[contenteditable]')
  ? !e.matches(':disabled') : ['aria-label', 'aria-labelledby', 'aria-describedby', 'aria-live', 'aria-controls', 'aria-owns',
  'aria-details', 'aria-roledescription', 'aria-atomic', 'aria-busy', 'aria-current', 'aria-relevant', 'aria-keyshortcuts']
    .some(a => e.getAttribute(a));
const papel = e => {
  const r = e.getAttribute('role');
  if (r && r.trim()) {  // vale o primeiro papel conhecido da lista; se nenhum for, vale o da tag
    for (const x of r.trim().toLowerCase().split(/\s+/)) {
      if (!PAPEIS.has(x)) { if (/^(doc|graphics)-/.test(x)) return x; continue; }
      if (decorativo(x) && resisteANone(e)) { const i = papelDaTag(e); return i && !decorativo(i) ? i : x; }
      return x;
    }
  }
  return papelDaTag(e);
};
const tabelaDe = e => { const t = e.closest('table'); return t ? (t.getAttribute('role') || '').trim().toLowerCase() : ''; };
const papelDaTag = e => {
  const t = e.tagName;
  if (t === 'A' || t === 'AREA') return e.hasAttribute('href') ? 'link' : null;
  if (t === 'INPUT') {
    const ty = (e.getAttribute('type') || 'text').toLowerCase();
    if (ty === 'hidden' || ty === 'file') return null;
    if (['button', 'submit', 'reset', 'image'].includes(ty)) return 'button';
    if (ty === 'checkbox') return 'checkbox';
    if (ty === 'radio') return 'radio';
    if (ty === 'range') return 'slider';
    if (ty === 'number') return 'spinbutton';
    if (ty === 'search') return e.list ? 'combobox' : 'searchbox';
    if (['text', 'email', 'tel', 'url'].includes(ty) || !ty) return e.list ? 'combobox' : 'textbox';
    return 'textbox';
  }
  if (t === 'SELECT') return (e.multiple || e.size > 1) ? 'listbox' : 'combobox';
  if (t === 'IMG') return e.getAttribute('alt') === '' && !e.getAttribute('title') && !resisteANone(e) ? 'presentation' : 'img';
  if (t === 'SECTION') return (e.hasAttribute('aria-label') || e.hasAttribute('aria-labelledby')) ? 'region' : null;
  if (t === 'HEADER') return e.closest('article,aside,main,nav,section') ? null : 'banner';
  if (t === 'FOOTER') return e.closest('article,aside,main,nav,section') ? null : 'contentinfo';
  if (t === 'LI') { const l = e.parentElement; return l && /^(UL|OL|MENU)$/.test(l.tagName) && decorativo(papel(l)) ? null : 'listitem'; }
  if (/^(TR|TD|TH|THEAD|TBODY|TFOOT)$/.test(t) && decorativo(tabelaDe(e))) return null;  // tabela só de leiaute
  if (t === 'TD') return /^(tree)?grid$/.test(tabelaDe(e)) ? 'gridcell' : 'cell';
  if (t === 'TH') {
    const sc = (e.getAttribute('scope') || '').toLowerCase();
    if (sc === 'row' || sc === 'rowgroup') return 'rowheader';
    if (sc === 'col' || sc === 'colgroup') return 'columnheader';
    const a = e.previousElementSibling, d = e.nextElementSibling, dado = x => x && x.tagName === 'TD' && norm(x.textContent);
    return dado(a) || dado(d) ? 'rowheader' : 'columnheader';  // <tr><th>Nome</th><td>Ana</td></tr>
  }
  return TAGROLE[t] || null;
};
const DO_CONTEUDO = new Set(['button', 'link', 'heading', 'cell', 'columnheader', 'rowheader', 'checkbox', 'radio',
  'option', 'tab', 'menuitem', 'menuitemcheckbox', 'menuitemradio', 'switch', 'tooltip', 'treeitem', 'gridcell', 'row',
  'term', 'caption', 'listitem']);
// Texto como o leitor de tela monta: inclui alt, aria-label e título dos filhos. o.fora: controle a pular (o campo dentro
// do próprio rótulo não faz parte do nome dele); o.ocultos: soma também o que está escondido; o.ref: já dentro de aria-labelledby.
const textoDe = (e, fundo, o) => {
  let out = '';
  // Com shadow DOM, os filhos de fora só aparecem onde houver <slot>.
  for (const n of (e.shadowRoot || e).childNodes) out += parteDe(n, fundo, o || {});
  return out;
};
const tituloSvg = e => { if (e.namespaceURI !== 'http://www.w3.org/2000/svg') return '';
  for (const f of e.children) if (f.tagName === 'title') return limpo(f.textContent); return ''; };
const porRefs = (e, o) => {  // o texto dos elementos citados em aria-labelledby, mesmo que estejam escondidos
  const lb = e.getAttribute('aria-labelledby'); if (!lb) return '';
  return limpo(lb.trim().split(/\s+/).map(id => {
    const x = porId(e, id); if (!x) return '';
    if (limpo(x.getAttribute('aria-label'))) return x.getAttribute('aria-label');
    return textoDe(x, 0, {...o, ref: true, ocultos: !desenhado(x)}) || (x.tagName === 'IMG' ? x.alt : '');
  }).join(' '));
};
const parteDe = (n, fundo, o) => {
  if (n.nodeType === 3) return n.data;
  if (n.nodeType !== 1 || IGNORAR.has(n.tagName) || n === o.fora || fundo > 30) return '';
  if (n.tagName === 'BR') return ' ';
  const est = getComputedStyle(n);
  if (!o.ocultos && (n.getAttribute('aria-hidden') === 'true'
      || (n.checkVisibility && !n.checkVisibility({visibilityProperty: true}) && !semCaixa(n, est)))) return '';
  const t = n.tagName, ty = (n.type || '').toLowerCase();
  let parte = (!o.ref && porRefs(n, o)) || n.getAttribute('aria-label') || '';
  if (!limpo(parte)) {
    if (t === 'IMG') parte = n.getAttribute('alt') || '';
    else if (t === 'INPUT') parte = ['text', 'email', 'tel', 'url', 'search', 'number'].includes(ty) ? n.value : '';
    else if (t === 'SELECT') parte = [...n.selectedOptions].map(x => x.textContent).join(' ');
    else if (t === 'SLOT' && n.assignedNodes().length) parte = n.assignedNodes().map(x => parteDe(x, fundo + 1, o)).join('');
    else parte = tituloSvg(n) || textoDe(n, fundo + 1, o);
    if (!limpo(parte)) parte = n.getAttribute('title') || parte;
  }
  return est.display === 'inline' || est.display === 'contents' ? parte : ' ' + parte + ' ';
};
const nomeDe = (e, p, ocultos) => {
  const o = {ocultos: !!ocultos};
  const lb = porRefs(e, o); if (lb) return lb;
  const al = e.getAttribute('aria-label'); if (al && limpo(al)) return limpo(al);
  const t = e.tagName;
  if (t === 'INPUT') {
    const ty = (e.type || '').toLowerCase();
    if (ty === 'submit' || ty === 'reset' || ty === 'button') {
      const v = limpo(e.value) || (ty === 'submit' ? 'Submit' : ty === 'reset' ? 'Reset' : ''); if (v) return v;
    }
    if (ty === 'image') return limpo(e.alt || e.value) || 'Submit';
  }
  const s = limpo(rotulosDe(e).map(l => limpo(l.getAttribute('aria-label'))
    || textoDe(l, 0, {fora: e, ocultos: o.ocultos || !desenhado(l)})).join(' '));
  if (s) return s;
  if (t === 'IMG' || t === 'AREA') { const a = e.getAttribute('alt'); if (a && limpo(a)) return limpo(a); }
  if (t === 'OPTGROUP' && limpo(e.label)) return limpo(e.label);
  const filho = {FIELDSET: 'legend', TABLE: 'caption', FIGURE: 'figcaption'}[t], f = filho && e.querySelector(':scope > ' + filho);
  if (f) { const x = limpo(textoDe(f, 0, o)); if (x) return x; }
  const sv = tituloSvg(e); if (sv) return sv;
  if (p && DO_CONTEUDO.has(p)) {  // a opção de uma lista fechada não é desenhada: vale o texto dela
    const x = limpo(t === 'OPTION' ? e.label || e.textContent : textoDe(e, 0, o)); if (x) return x;
  }
  return limpo(e.getAttribute('title')) || limpo(e.getAttribute('placeholder'));
};
const desabilitado = e => {
  const a = e.closest('[aria-disabled="true"],[aria-disabled="false"]');  // vale o mais próximo
  if (a && a.getAttribute('aria-disabled') === 'true') return true;
  try { return e.matches(':disabled'); } catch (x) { return false; }
};
const marcado = (e, p) => {  // no controle nativo vale o estado real; aria-checked pode estar velho
  if (e.tagName === 'INPUT' && (e.type === 'checkbox' || e.type === 'radio')) return e.indeterminate ? 'mixed' : e.checked;
  const a = e.getAttribute('aria-checked');
  if (a === 'true') return true; if (a === 'mixed') return 'mixed'; if (a === 'false') return false;
  return /^(checkbox|radio|switch|menuitemcheckbox|menuitemradio)$/.test(p) ? false : null;  // sem o atributo = desmarcado
};
const expandido = e => {  // null: o elemento não abre nem fecha nada
  const d = e.tagName === 'DETAILS' ? e : e.tagName === 'SUMMARY' ? e.parentElement : null;
  if (d && d.tagName === 'DETAILS') return d.open;
  const a = e.getAttribute('aria-expanded'); return a === 'true' ? true : a === 'false' ? false : null;
};
const pressionado = e => { const a = e.getAttribute('aria-pressed'); return a === 'mixed' ? 'mixed' : a === 'true'; };
const nivel = e => { const a = e.getAttribute('aria-level'); if (a) return +a; const m = /^H([1-6])$/.exec(e.tagName); return m ? +m[1] : null; };
let _hosp = null;  // elementos que têm shadow DOM em algum ponto dentro deles (o textContent não inclui esse texto)
const temSombra = e => {
  if (!_hosp) { _hosp = new Set(); for (const r of raizes(document)) for (let h = r.host; h && !_hosp.has(h); h = pai(h)) _hosp.add(h); }
  return _hosp.has(e);
};
const textoEl = e => {  // rápido: textContent sem o conteúdo de <script>/<style>, com o do shadow DOM
  if (e.tagName === 'INPUT') return ['button','submit','reset'].includes((e.type||'').toLowerCase()) ? e.value : '';
  if (temSombra(e)) {
    let s = ''; const ir = x => { for (const n of x.childNodes) {
      if (n.nodeType === 3) s += n.data; else if (n.nodeType === 1 && !IGNORAR.has(n.tagName)) s += textoEl(n); } };
    ir(e); if (e.shadowRoot) ir(e.shadowRoot); return s;
  }
  if (!e.querySelector('script,style,noscript,template')) return e.textContent;
  const c = e.cloneNode(true); c.querySelectorAll('script,style,noscript,template').forEach(x => x.remove()); return c.textContent;
};
const emOrdem = l => {  // na ordem da página (o shadow DOM fica no lugar do elemento que o hospeda)
  const trilha = e => { const o = [e]; for (let h = e.getRootNode().host; h; h = h.getRootNode().host) o.unshift(h); return o; };
  const t = new Map(l.map(e => [e, trilha(e)]));
  return l.sort((a, b) => {
    const x = t.get(a), y = t.get(b); let i = 0;
    while (i < x.length && i < y.length && x[i] === y[i]) i++;
    if (i === x.length || i === y.length) return x.length - y.length;
    return x[i].compareDocumentPosition(y[i]) & 4 ? -1 : 1;
  });
};
const unicos = l => { const s = new Set(), o = []; for (const e of l) if (e && !s.has(e)) { s.add(e); o.push(e); } return o; };
const xpath = (raiz, ex) => {
  const doc = raiz.ownerDocument || raiz;
  if (raiz.nodeType !== 9 && ex.startsWith('/')) ex = '.' + ex;  // '//x' a partir de um elemento procura dentro dele
  const r = doc.evaluate(ex, raiz.nodeType === 9 ? raiz : raiz, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
  const o = []; for (let i = 0; i < r.snapshotLength; i++) if (r.snapshotItem(i).nodeType === 1) o.push(r.snapshotItem(i)); return o;
};
const buscar = (raiz, p) => {
  switch (p.k) {
    case 'css': if (p.v.startsWith('>')) return [...raiz.querySelectorAll(':scope ' + p.v)];  // '> li': filhos diretos
      { const o = []; for (const x of raizes(raiz)) o.push(...x.querySelectorAll(p.v)); return o; }
    case 'xpath': return xpath(raiz, p.v);
    case 'texto': {
      const cand = todos(raiz).filter(e => !IGNORAR.has(e.tagName) && e.tagName !== 'HTML' && e.tagName !== 'BODY'
                                     && casa(p.m, textoEl(e)));
      const temFilho = new Set();
      for (const e of cand) for (let x = pai(e); x && !temFilho.has(x); x = pai(x)) temFilho.add(x);
      return cand.filter(e => !temFilho.has(e));
    }
    case 'attr': return todos(raiz).filter(e => e.hasAttribute(p.a) && casa(p.m, e.getAttribute(p.a)));
    case 'rotulo': return todos(raiz).filter(e => {
      if (rotulosDe(e).some(l => casa(p.m, textoDe(l, 0, {fora: e.tagName === 'BUTTON' ? null : e, ocultos: !desenhado(l)})))) return true;
      const al = e.getAttribute('aria-label'); if (al && casa(p.m, al)) return true;
      const lb = porRefs(e, {}); return !!lb && casa(p.m, lb);
    });
    case 'papel': return todos(raiz).filter(e => {
      const r = papel(e);
      if (r !== p.r && !(p.r === 'cell' && r === 'gridcell' && e.tagName === 'TD' && !e.hasAttribute('role'))) return false;
      if (!p.ocultos && escondidoAria(e)) return false;
      if (p.nivel != null && nivel(e) !== p.nivel) return false;
      if (p.marcado != null && marcado(e, r) !== p.marcado) return false;
      if (p.desabilitado != null && desabilitado(e) !== p.desabilitado) return false;
      if (p.expandido != null && expandido(e) !== p.expandido) return false;
      if (p.pressionado != null && pressionado(e) !== p.pressionado) return false;
      if (p.selecionado != null && ((e.getAttribute('aria-selected') === 'true') || !!e.selected) !== p.selecionado) return false;
      return p.m == null || casa(p.m, nomeDe(e, r, p.ocultos));
    });
  }
  return [];
};
const resolver = (cadeia, inicio) => {
  let atual = [inicio];
  for (const p of cadeia) {
    if (p.k === 'filtro') {
      atual = atual.filter(e => {
        if (p.tem_texto && !casa(p.tem_texto, textoEl(e))) return false;
        if (p.sem_texto && casa(p.sem_texto, textoEl(e))) return false;
        if (p.tem && resolver(p.tem, e).length === 0) return false;
        if (p.sem && resolver(p.sem, e).length > 0) return false;
        if (p.visivel != null && visivel(e) !== p.visivel) return false;
        return true;
      });
    } else if (p.k === 'nth') {
      const i = p.i < 0 ? atual.length + p.i : p.i;
      atual = (i >= 0 && i < atual.length) ? [atual[i]] : [];
    } else if (p.k === 'ou') {
      atual = emOrdem(unicos([...atual, ...resolver(p.c, p.doc ? document : inicio)]));
    } else if (p.k === 'e') {
      const outro = new Set(resolver(p.c, p.doc ? document : inicio));
      atual = atual.filter(e => outro.has(e));
    } else if (p.k === 'dentro') {  // outro localizador inteiro, a partir de cada item (o .first dele vale para cada um)
      atual = unicos([].concat(...atual.map(r => resolver(p.c, r))));
    } else {
      const o = [];
      for (const r of atual) o.push(...buscar(r.nodeType ? r : document, p));
      atual = unicos(o);
    }
  }
  return atual.filter(e => e && e.nodeType === 1);
};
const inicio = (this && this.nodeType) ? this : document;
const achados = resolver(chain, inicio);
if (modo === 'contar') return achados.length;
if (modo === 'visiveis') return achados.map(visivel);
if (modo === 'extrair') {
  const REFLETIDOS = new Set(['href', 'src', 'srcset', 'poster', 'cite', 'id', 'title', 'alt', 'name', 'lang', 'rel',
    'target', 'content', 'placeholder']);  // a propriedade é '' quando o atributo não existe
  const val = (c, s) => {
    const alvos = s.sel ? (s.multi ? Array.from(c.querySelectorAll(s.sel)) : [c.querySelector(s.sel)]) : [c];
    const v = alvos.map(a => {
      if (!a) return null;
      if (s.attr) { const x = a[s.attr];
        if (x === '' && REFLETIDOS.has(s.attr) && !a.hasAttribute(s.attr)) return null;  // <a> sem href: não existe
        return (x != null && typeof x !== 'object' && typeof x !== 'function') ? x : a.getAttribute(s.attr); }
      if (s.html) return a.innerHTML;
      return norm(a.innerText !== undefined && a.isConnected ? a.innerText : a.textContent);
    });
    return s.multi ? v.filter(x => x != null) : v[0];
  };
  return achados.map(c => { const o = {}; for (const [k, s] of Object.entries(extra)) o[k] = val(c, s); return o; });
}
if (modo === 'textos') return achados.map(e => extra ? e.textContent : norm(e.innerText !== undefined ? e.innerText : e.textContent));
return achados;
}"""

# O controle a que um elemento pertence: o texto dentro de um botão fala pelo botão; o rótulo, pelo campo dele.
_CONTROLE_JS = r"""(e => {
  if (e.matches('a,input,textarea,select,button,[role=link],[role=button],[role=checkbox],[role=radio],[role=switch]')
      || e.isContentEditable) return e;
  const c = e.closest('button,[role=button],[role=checkbox],[role=radio],[role=switch]'); if (c) return c;
  const l = e.closest('label'); return l && l.control ? l.control : e;
})"""

# Desabilitado de verdade (:disabled) ou por aria-disabled, que um controle também herda do grupo onde está.
_DESABILITADO_JS = r"""(e0 => {
  const e = """ + _CONTROLE_JS + r"""(e0);
  if (e0.getAttribute('aria-disabled') === 'true') return true;
  try { if (e.matches(':disabled')) return true; } catch (x) {}
  if (!e.matches('a[href],input,textarea,select,button,[role]')) return e.getAttribute('aria-disabled') === 'true';
  const a = e.closest('[aria-disabled="true"],[aria-disabled="false"]');
  return !!a && a.getAttribute('aria-disabled') === 'true';
})"""

# Antes de agir: rola até o elemento e confere tudo de uma vez. A estabilidade compara a posição em dois quadros.
_PRONTO_JS = r"""function(acao, forcar, pos){
  const e = this;
  const TEXTO = new Set(['text', 'email', 'password', 'search', 'tel', 'url', 'number']);
  const VALOR = new Set(['date', 'time', 'datetime-local', 'month', 'week']);  // recebem o valor pronto
  if (!e.isConnected) return {ok: false, motivo: 'saiu da página'};
  if (e.scrollIntoViewIfNeeded) e.scrollIntoViewIfNeeded(true); else e.scrollIntoView({block: 'center', inline: 'center'});
  const vis = () => { if (e.checkVisibility && !e.checkVisibility({visibilityProperty: true})) return false;
                      const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  if (!forcar && !vis()) return {ok: false, motivo: 'não está visível'};
  if (!forcar && acao !== 'hover' && acao !== 'foco') {
    if ((""" + _DESABILITADO_JS + r""")(e)) return {ok: false, motivo: 'está desabilitado'};
  }
  if (acao === 'preencher') {
    const tipo = (e.type || 'text').toLowerCase();  // a propriedade já troca tipo inválido por text
    if (e.tagName === 'INPUT' && !TEXTO.has(tipo) && !VALOR.has(tipo)) {
      const dica = {checkbox: 'use check() ou uncheck()', radio: 'use check()', file: 'use set_input_files()'}[tipo]
                   || 'não aceita texto';
      return {ok: false, fatal: true, motivo: 'campo do tipo ' + tipo + ': ' + dica};
    }
    if (e.tagName === 'SELECT') return {ok: false, fatal: true, motivo: '<select>: use select_option()'};
    if (e.tagName !== 'INPUT' && e.tagName !== 'TEXTAREA' && !e.isContentEditable)
      return {ok: false, fatal: true, motivo: 'o elemento <' + e.tagName.toLowerCase() + '> não é um campo de texto'};
    if (!forcar && (e.readOnly)) return {ok: false, motivo: 'o campo é somente leitura'};
  }
  if (acao === 'escolher' && e.tagName !== 'SELECT')
    return {ok: false, fatal: true, motivo: 'select_option() só funciona em <select>'};
  const r1 = e.getBoundingClientRect();
  return new Promise(res => {
    let feito = false;
    const fim = () => {
      if (feito) return; feito = true;
      const r = e.getBoundingClientRect();
      if (!forcar && (r.x !== r1.x || r.y !== r1.y || r.width !== r1.width || r.height !== r1.height))
        return res({ok: false, motivo: 'ainda está se mexendo (animação)'});
      let x = r.left + r.width / 2, y = r.top + r.height / 2;
      if (pos) { x = r.left + pos[0]; y = r.top + pos[1]; }
      else {
        // Link quebrado em duas linhas: o centro da caixa pode cair fora dele, então vale a primeira linha.
        const ls = [...e.getClientRects()].filter(q => q.width > 0 && q.height > 0);
        const q = ls.length > 1 && !ls.some(q => x > q.left && x < q.right && y > q.top && y < q.bottom) ? ls[0] : r;
        // Elemento maior que a janela: o centro da parte que aparece.
        const meio = (a, b, fim) => { const c = (a + b) / 2; if (c >= 0 && c < fim) return c;
                                      const i = Math.max(a, 0), f = Math.min(b, fim); return i < f ? (i + f) / 2 : c; };
        x = meio(q.left, q.right, innerWidth); y = meio(q.top, q.bottom, innerHeight);
      }
      if (!forcar && acao !== 'preencher' && acao !== 'foco' && acao !== 'escolher') {
        let topo = document.elementFromPoint(x, y);
        while (topo && topo.shadowRoot) { const t = topo.shadowRoot.elementFromPoint(x, y); if (!t || t === topo) break; topo = t; }
        if (!topo) return res({ok: false, motivo: 'está fora da área visível da janela'});
        let ok = topo === e;
        for (let n = topo; !ok && n; n = n.assignedSlot || n.parentNode || n.host) if (n === e) ok = true;
        if (!ok) { const d = topo.id ? '#' + topo.id : (topo.className && typeof topo.className === 'string' ? '.' + topo.className.trim().split(/\s+/)[0] : '');
                   return res({ok: false, motivo: 'outro elemento está por cima: ' + topo.tagName.toLowerCase() + d}); }
      }
      res({ok: true, x, y});
    };
    requestAnimationFrame(() => requestAnimationFrame(fim));
    setTimeout(fim, 100);  // aba em segundo plano não desenha quadros
  });
}"""


_LETRA = r"\wªµºÀ-ÖØ-öø-ɏͰ-ԯ"  # o \w do Python inclui letras com acento; o do JavaScript, não


def _regex_js(rx):
    """Passa a regex do Python para a sintaxe do JavaScript: \\A, \\Z, (?P<nome>), (?i) no começo e \\w com acento."""
    p = re.sub(r"^\(\?[aiLmsux]+\)", "", rx.pattern)  # as flags já vão à parte
    letra = r"\w" if rx.flags & re.A else _LETRA
    fora = {"A": r"(?<![\s\S])", "Z": r"(?![\s\S])", "w": f"[{letra}]", "W": f"[^{letra}]",
            "b": f"(?:(?<=[{letra}])(?![{letra}])|(?<![{letra}])(?=[{letra}]))"}
    out, i, ini, classe = [], 0, 0, False
    while i < len(p):
        c = p[i]
        if c == "\\" and i + 1 < len(p):
            d = p[i + 1]
            out.append((letra if d == "w" else c + d) if classe else fora.get(d, c + d))
            i += 2
            continue
        if classe:
            classe = c != "]" or i == ini
        elif c == "[":
            classe, ini = True, i + (2 if p[i + 1:i + 2] == "^" else 1)  # em []a] o primeiro ] é um caractere
            if p[ini:ini + 1] == "]":
                out.append(p[i:ini] + "\\")
                i = ini
                continue
        elif p.startswith("(?P<", i):
            out.append("(?<")
            i += 4
            continue
        elif p.startswith("(?P=", i):
            f = p.index(")", i)
            out.append(f"\\k<{p[i + 4:f]}>")
            i = f + 1
            continue
        out.append(c)
        i += 1
    return "".join(out)


def _casador(v, exato):
    if v is None:
        return None
    if isinstance(v, re.Pattern):
        if v.flags & re.X or not isinstance(v.pattern, str):
            raise ValueError("a busca roda no navegador: use uma regex de texto, sem re.VERBOSE")
        fl = "".join(f for f, b in (("i", re.I), ("m", re.M), ("s", re.S)) if v.flags & b)
        return {"re": _regex_js(v), "fl": fl}
    return {"v": str(v), "exato": bool(exato)}


def _soltar(esc, *oids):
    """Libera no Chrome os objetos que só usamos por dentro; sem isso eles ficam vivos até a página navegar."""
    for oid in oids:
        if oid:
            try:
                esc.tab._conn.send_async("Runtime.releaseObject", {"objectId": oid}, esc._sid)
            except Exception:
                pass


def _cadeia(loc):
    return loc._passos


def _espec_campo(nome, s):
    """'h2' = texto; 'a@href' = atributo (URL absoluta); '@href' = atributo do próprio item;
    'div::html' = HTML; ['li'] = lista de textos; '' ou '.' = texto do próprio item."""
    multi = isinstance(s, (list, tuple))
    if multi:
        if len(s) != 1:
            raise ValueError(f"campo {nome!r}: use uma lista com um seletor só, ex.: ['li']")
        s = s[0]
    if not isinstance(s, str):
        raise TypeError(f"campo {nome!r}: o seletor deve ser texto, ex.: 'h2' ou 'a@href'")
    s = s.strip()
    html = s.endswith("::html")
    if html:
        s = s[:-6]
    attr = None
    # O @ do atributo é o último, fora de colchetes e aspas: "a[href='mailto:eu@x.com']" é só um seletor.
    m = re.fullmatch(r"(|.*[^\\])@([^@'\"\[\]()]*)", s, re.S)
    if m:
        s, attr = m.group(1).strip(), m.group(2).strip()
    return {"sel": "" if s in ("", ".") else s, "attr": attr or None, "html": html, "multi": multi}


def _campos_do_schema(schema):
    """Lê os seletores do modelo: Pydantic Field(json_schema_extra={'seletor': ...}) ou dataclass
    field(metadata={'seletor': ...}). Campo sem seletor usa [itemprop=nome], [data-campo=nome] ou .nome."""
    import dataclasses
    campos = {}
    if dataclasses.is_dataclass(schema):
        for f in dataclasses.fields(schema):
            if f.init:
                campos[f.name] = f.metadata.get("seletor")
    elif hasattr(schema, "model_fields"):        # Pydantic 2
        for n, f in schema.model_fields.items():
            extra = f.json_schema_extra if isinstance(f.json_schema_extra, dict) else {}
            campos[n] = extra.get("seletor")
    elif hasattr(schema, "__fields__"):          # Pydantic 1
        for n, f in schema.__fields__.items():
            campos[n] = f.field_info.extra.get("seletor")
    else:
        raise TypeError("schema deve ser um modelo Pydantic ou uma dataclass")
    for n, s in campos.items():
        if s is None:
            alt = f", .{n}" if re.fullmatch(r"[A-Za-z_][\w-]*", n) else ""
            campos[n] = f"[itemprop='{n}'], [data-campo='{n}'], [data-field='{n}']{alt}"
    return campos


def _validar(schema, d):
    """Monta o objeto. Campo que não existe na página (None) usa o valor padrão do modelo, se ele tiver um."""
    import dataclasses
    if dataclasses.is_dataclass(schema):
        campos = {f.name: f for f in dataclasses.fields(schema) if f.init}
        falta = dataclasses.MISSING
        return schema(**{k: v for k, v in d.items() if k in campos and not (
            v is None and (campos[k].default is not falta or campos[k].default_factory is not falta))})
    v2 = hasattr(schema, "model_validate")
    campos = schema.model_fields if v2 else schema.__fields__
    por_alias = not v2 or schema.model_config.get("validate_by_alias") is not False
    dados = {}
    for k, v in d.items():
        f = campos.get(k)
        if f is not None:
            if v is None and not (f.is_required() if v2 else f.required):
                continue
            alias = f.validation_alias if v2 else f.alias
            alias = getattr(alias, "choices", [alias])[0]  # AliasChoices: qualquer um serve
            if por_alias and isinstance(alias, str):  # Field(alias=...): o modelo espera o dado com esse nome
                k = alias
        dados[k] = v
    return schema.model_validate(dados) if v2 else schema.parse_obj(dados)


class Locator:
    """Um jeito de achar elementos que procura de novo a cada uso. Crie com nav.locator(), nav.get_by_role() etc."""

    def __init__(self, escopo, passos, raiz=None):
        self._escopo_fn = escopo if callable(escopo) else (lambda e=escopo: e)
        self._passos = list(passos)
        self._raiz = raiz  # Element de onde a busca parte (Element.locator), ou None para o documento

    # ---- montar ------------------------------------------------------------------------------------------
    def _mais(self, *passos):
        return Locator(self._escopo_fn, self._passos + list(passos), self._raiz)

    def locator(self, seletor=None, has_text=None, has_not_text=None, has=None, has_not=None):
        """Busca dentro deste. seletor: CSS, 'xpath=...', 'text=...' ou '..' (o pai); também aceita outro Locator."""
        if isinstance(seletor, Locator):
            loc = self._mais({"k": "dentro", "c": seletor._passos}) if self._passos else self._mais(*seletor._passos)
        else:
            loc = self._mais(_passo_seletor(seletor))
        if any(x is not None for x in (has_text, has_not_text, has, has_not)):
            loc = loc.filter(has_text=has_text, has_not_text=has_not_text, has=has, has_not=has_not)
        return loc

    def get_by_role(self, role, name=None, exact=False, checked=None, disabled=None, expanded=None, pressed=None,
                    selected=None, level=None, include_hidden=False):
        p = {"k": "papel", "r": role.lower(), "m": _casador(name, exact), "ocultos": include_hidden}
        for k, v in (("marcado", checked), ("desabilitado", disabled), ("expandido", expanded),
                     ("pressionado", pressed), ("selecionado", selected), ("nivel", level)):
            if v is not None:
                p[k] = v
        return self._mais(p)

    def get_by_text(self, text, exact=False):
        return self._mais({"k": "texto", "m": _casador(text, exact)})

    def get_by_label(self, text, exact=False):
        return self._mais({"k": "rotulo", "m": _casador(text, exact)})

    def get_by_placeholder(self, text, exact=False):
        return self._mais({"k": "attr", "a": "placeholder", "m": _casador(text, exact)})

    def get_by_alt_text(self, text, exact=False):
        return self._mais({"k": "attr", "a": "alt", "m": _casador(text, exact)})

    def get_by_title(self, text, exact=False):
        return self._mais({"k": "attr", "a": "title", "m": _casador(text, exact)})

    def get_by_test_id(self, test_id):
        attr = getattr(self._navegador(), "_atributo_test_id", "data-testid")
        return self._mais({"k": "attr", "a": attr, "m": _casador(test_id, not isinstance(test_id, re.Pattern))})

    def filter(self, has_text=None, has_not_text=None, has=None, has_not=None, visible=None):
        p = {"k": "filtro"}
        if has_text is not None:
            p["tem_texto"] = _casador(has_text, False)
        if has_not_text is not None:
            p["sem_texto"] = _casador(has_not_text, False)
        if has is not None:
            p["tem"] = has._passos
        if has_not is not None:
            p["sem"] = has_not._passos
        if visible is not None:
            p["visivel"] = bool(visible)
        return self._mais(p)

    def nth(self, i):
        return self._mais({"k": "nth", "i": int(i)})

    @property
    def first(self):
        return self.nth(0)

    @property
    def last(self):
        return self.nth(-1)

    def _junta(self, k, outro):
        p = {"k": k, "c": outro._passos}
        if outro._raiz is None:
            if self._raiz is not None:
                p["doc"] = True  # este parte de um elemento (el.locator), o outro da página toda
        elif self._raiz is None or self._raiz._oid != outro._raiz._oid:
            raise ValueError("or_ e and_ precisam de localizadores que partam do mesmo elemento ou da página")
        return p

    def or_(self, outro):
        """Um ou outro (o que aparecer), ex.: botão novo ou o antigo."""
        return self._mais(self._junta("ou", outro))

    def and_(self, outro):
        """Os dois ao mesmo tempo, ex.: get_by_role('button').and_(get_by_title('Salvar'))."""
        return self._mais(self._junta("e", outro))

    # ---- consultar ----------------------------------------------------------------------------------------
    def _escopo(self):
        return self._escopo_fn()

    def _navegador(self):
        nav = getattr(self._escopo_fn, "navegador", None)
        if nav is not None:  # dentro de um FrameLocator: não depende de o iframe já existir
            return nav()
        try:
            return self._escopo().tab.browser
        except Exception:
            return None

    def _rodar(self, modo, extra=None):
        fim = time.monotonic() + 2
        while True:
            try:
                return self._rodar_uma(modo, extra)
            except CDPError as e:  # a página navegou no meio da busca: procura de novo na página nova
                if self._raiz is not None or time.monotonic() >= fim or not re.search(
                        r"context|navigated|could not find object|trocou de", str(e), re.I):
                    raise
            time.sleep(0.02)

    def _rodar_uma(self, modo, extra=None):
        try:
            esc = self._escopo()
        except _SemIframe:  # o iframe ainda não existe: nada achado por enquanto; quem chamou espera o prazo dele
            return 0 if modo == "contar" else []
        raiz = self._raiz._oid if self._raiz else None
        if modo == "lista":
            ro = esc._call(_JS, (self._passos, modo, extra), this_oid=raiz)
            r = esc._to_python(ro)
            return r if isinstance(r, list) else []
        return esc._call(_JS, (self._passos, modo, extra), this_oid=raiz, by_value=True).get("value")

    def count(self):
        return self._rodar("contar")

    def all(self):
        """Um Locator para cada elemento achado agora (como o all() do Playwright)."""
        return [self.nth(i) for i in range(self.count())]

    def element_handles(self):
        """Os elementos achados agora (objetos Element, que não procuram de novo)."""
        return self._rodar("lista")

    def all_inner_texts(self):
        return self._rodar("textos") or []

    def all_text_contents(self):
        return self._rodar("textos", True) or []

    def _timeout(self, timeout):
        if timeout is not None:
            return timeout
        nav = self._navegador()
        return getattr(nav, "_timeout_padrao", 30)

    def _um(self, timeout, estado="attached"):
        """Espera achar exatamente um elemento (no estado pedido) e devolve o Element."""
        fim = time.monotonic() + self._timeout(timeout)
        ultimo = "não achou nenhum elemento"
        while True:
            els = self._rodar("lista")
            if len(els) > 1:
                _soltar(els[0]._scope, *[e._oid for e in els])
                raise StrictModeViolation(f"{self} achou {len(els)} elementos; a ação precisa de um só. "
                                          "Use .first, .nth(i) ou .filter() para escolher")
            if els:
                if estado != "visible" or els[0].is_displayed():
                    return els[0]
                _soltar(els[0]._scope, els[0]._oid)
                ultimo = "o elemento não está visível"
            if time.monotonic() >= fim:
                raise _NaoAchado(f"{self}: {ultimo} em {self._timeout(timeout)} s")
            time.sleep(0.05)

    def _com(self, timeout, fn, estado="attached"):
        """Acha o elemento, usa e solta a referência no Chrome."""
        el = self._um(timeout, estado)
        try:
            return fn(el)
        finally:
            _soltar(el._scope, el._oid)

    def element_handle(self, timeout=None):
        return self._um(timeout)

    def wait_for(self, state="visible", timeout=None):
        """state: 'attached' (existe), 'visible', 'hidden' (não existe ou está escondido) ou 'detached' (não existe)."""
        if state not in ("attached", "visible", "hidden", "detached"):
            raise ValueError("state deve ser attached, visible, hidden ou detached")
        t = self._timeout(timeout)
        fim = time.monotonic() + t
        while True:
            vis = self._rodar("visiveis") or []
            if len(vis) > 1 and state in ("attached", "visible"):
                raise StrictModeViolation(f"{self} achou {len(vis)} elementos; use .first ou .nth(i) para esperar um")
            ok = {"attached": len(vis) == 1, "visible": vis == [True], "detached": not vis,
                  "hidden": not any(vis)}[state]
            if ok:
                return self
            if time.monotonic() >= fim:
                raise TimeoutError(f"{self}: não ficou {state} em {t} s")
            time.sleep(0.05)

    # ---- agir (com espera automática) ---------------------------------------------------------------------
    def _pronto(self, acao, timeout, force=False, posicao=None):
        """Espera o elemento ficar pronto para a ação e devolve (Element, x, y) já com o deslocamento de iframes."""
        fim = time.monotonic() + self._timeout(timeout)
        motivo = "não achou nenhum elemento"
        while True:
            els = self._rodar("lista")
            if len(els) > 1:
                _soltar(els[0]._scope, *[e._oid for e in els])
                raise StrictModeViolation(f"{self} achou {len(els)} elementos; a ação precisa de um só. "
                                          "Use .first, .nth(i) ou .filter() para escolher")
            if els:
                el = els[0]
                try:
                    r = el._value_promise(_PRONTO_JS, acao, bool(force), posicao)
                except Exception as e:  # sumiu entre achar e conferir: tenta de novo
                    r = {"ok": False, "motivo": str(e)}
                if r.get("ok"):
                    mira = acao in ("clicar", "hover")  # as outras ações não usam o ponto
                    try:
                        return (el, *el._scope._para_aba(r["x"], r["y"], conferir=mira and not force, assentar=mira))
                    except Exception as e:  # algo por cima do iframe, ou ele mudou agora
                        r = {"motivo": str(e)}
                if r.get("fatal"):  # esperar não resolve: o tipo do campo não aceita a ação
                    _soltar(el._scope, el._oid)
                    raise ValueError(f"{self}: {r['motivo']}")
                motivo = r.get("motivo", motivo)
                _soltar(el._scope, el._oid)
            if time.monotonic() >= fim:
                raise TimeoutError(f"{self}: {motivo} (esperou {self._timeout(timeout)} s)")
            time.sleep(0.05)

    def _agir(self, acao, timeout, force, fn, posicao=None):
        el, x, y = self._pronto(acao, timeout, force, posicao)
        try:
            fn(el, x, y)
        finally:
            _soltar(el._scope, el._oid)
        return self

    def click(self, timeout=None, button="left", click_count=1, force=False, modifiers=None, position=None):
        def clicar(el, x, y):
            el._clicar_xy(x, y, button=button, cliques=click_count, modificadores=modifiers)
        return self._agir("clicar", timeout, force, clicar, list(position) if position else None)

    def dblclick(self, timeout=None, force=False):
        return self.click(timeout, click_count=2, force=force)

    def hover(self, timeout=None, force=False):
        return self._agir("hover", timeout, force, lambda el, x, y: el._tab.mouse.move(x, y))

    def fill(self, value, timeout=None, force=False):
        def preencher(el, x, y):
            if el._value("function(){return ['date','time','datetime-local','month','week']"
                         ".includes((this.type||'').toLowerCase())}"):
                # O setter do protótipo: o React troca o da instância e ignoraria o evento. Valor fora do formato vira ''.
                v = str(value)
                ok = el._value("function(v){this.focus();const a=this.value;const por=x=>Object.getOwnPropertyDescriptor("
                               "HTMLInputElement.prototype,'value').set.call(this,x);por(v);"
                               "if(v&&!this.value){por(a);return false}"
                               "this.dispatchEvent(new Event('input',{bubbles:true}));"
                               "this.dispatchEvent(new Event('change',{bubbles:true}));return true}", v)
                if not ok:
                    raise ValueError(f"{self}: {v!r} não serve para este campo; use o formato do HTML, "
                                     "ex.: 2026-12-31, 23:59, 2026-12-31T23:59, 2026-12 ou 2026-W52")
            else:
                el.fill(value)
        return self._agir("preencher", timeout, force, preencher)

    def clear(self, timeout=None):
        return self.fill("", timeout)

    def press(self, key, timeout=None):
        """Tecla ou combinação, ex.: 'Enter', 'Control+A'."""
        def apertar(el, x, y):
            el._value("function(){this.focus()}")
            el._tab.press_key(key)
        return self._agir("foco", timeout, False, apertar)

    def press_sequentially(self, text, timeout=None):
        return self._agir("preencher", timeout, False, lambda el, x, y: el._digitar(
            str(text), el._value(el._TIPO_JS) == "password"))

    type = press_sequentially

    def focus(self, timeout=None):
        self._com(timeout, lambda e: e._value("function(){this.focus()}"))
        return self

    def check(self, timeout=None, force=False):
        return self._marcar(True, timeout, force)

    def uncheck(self, timeout=None, force=False):
        return self._marcar(False, timeout, force)

    def set_checked(self, checked, timeout=None, force=False):
        return self._marcar(bool(checked), timeout, force)

    def _marcar(self, alvo, timeout, force):
        if self.is_checked(timeout) == alvo:
            return self
        self.click(timeout, force=force)
        if self.is_checked(timeout) != alvo:
            raise RuntimeError(f"{self}: o clique não {'marcou' if alvo else 'desmarcou'} o elemento")
        return self

    def select_option(self, value=None, label=None, index=None, timeout=None):
        return self._agir("escolher", timeout, False,
                          lambda el, x, y: el.select_option(value=value, text=label, index=index))

    def set_input_files(self, *caminhos, timeout=None):
        self._com(timeout, lambda e: e.upload(*caminhos))
        return self

    def scroll_into_view_if_needed(self, timeout=None):
        self._com(timeout, lambda e: e.scroll_into_view())
        return self

    def screenshot(self, path=None, timeout=None):
        png = self._com(timeout, lambda e: e.screenshot_as_png(), "visible")
        if path:
            with open(path, "wb") as f:
                f.write(png)
        return png

    def evaluate(self, js, *args, timeout=None):
        """Roda uma função JS com o elemento como primeiro argumento, ex.: 'e => e.dataset.id'."""
        return self._com(timeout, lambda el: el._scope._to_python(
            el._scope._call(f"function(e,...a){{return ({js})(e,...a)}}", (el, *args))))

    # ---- ler -------------------------------------------------------------------------------------------------
    def inner_text(self, timeout=None):
        return self._com(timeout, lambda e: e.text)

    def text_content(self, timeout=None):
        return self._com(timeout, lambda e: e.get_property("textContent"))

    def inner_html(self, timeout=None):
        return self._com(timeout, lambda e: e.get_property("innerHTML"))

    def input_value(self, timeout=None):
        return self._com(timeout, lambda e: e.get_property("value"))

    def get_attribute(self, name, timeout=None):
        return self._com(timeout, lambda e: e._value("function(n){return this.getAttribute(n)}", name))

    def is_visible(self):
        """Na hora, sem esperar (como no Playwright)."""
        v = self._rodar("visiveis") or []
        if len(v) > 1:
            raise StrictModeViolation(f"{self} achou {len(v)} elementos")
        return bool(v and v[0])

    def is_hidden(self):
        return not self.is_visible()

    def is_enabled(self, timeout=None):
        return not self._com(timeout, lambda e: e._value(
            "function(){return " + _DESABILITADO_JS + "(this)}"))

    def is_disabled(self, timeout=None):
        return not self.is_enabled(timeout)

    def is_checked(self, timeout=None):
        v = self._com(timeout, lambda e: e._value(
            "function(){const e=" + _CONTROLE_JS + "(this);if(e.tagName==='INPUT'&&/^(checkbox|radio)$/.test(e.type))"
            "return e.checked;const a=e.getAttribute('aria-checked');return a!==null?a==='true':!!e.checked}"))
        return bool(v)

    def is_editable(self, timeout=None):
        """Aceita texto com fill()? Campo de texto, número, data ou textarea habilitado e sem readonly, ou
        contenteditable. Checkbox, radio, arquivo, faixa (range), cor, botão e <select> não: para eles há
        check(), set_input_files() e select_option()."""
        return bool(self._com(timeout, lambda e: e._value(
            "function(){if(this.isContentEditable)return true;if(this.matches(':disabled')||this.readOnly)return false;"
            "if(this.tagName==='TEXTAREA')return true;if(this.tagName!=='INPUT')return false;"
            "return ['text','email','password','search','tel','url','number','date','time','datetime-local','month',"
            "'week'].includes((this.type||'text').toLowerCase())}")))

    # ---- extrair -------------------------------------------------------------------------------------------
    def extract_all(self, campos=None, schema=None, ignorar_invalidos=False):
        """Uma linha por elemento achado. campos: {'titulo': 'h2', 'link': 'a@href', 'tags': ['li']}.
        schema: modelo Pydantic ou dataclass; sem campos, os seletores vêm do próprio modelo."""
        if campos is None:
            if schema is None:
                raise ValueError("passe campos={'nome': 'seletor'} ou um schema")
            campos = _campos_do_schema(schema)
        elif schema is not None:
            _campos_do_schema(schema)  # schema de tipo errado: TypeError aqui, e não escondido por ignorar_invalidos
        espec = {k: _espec_campo(k, s) for k, s in campos.items()}
        linhas = self._rodar("extrair", espec) or []
        if schema is None:
            return linhas
        out = []
        for d in linhas:
            try:
                out.append(_validar(schema, d))
            except Exception:
                if not ignorar_invalidos:
                    raise
        return out

    def extract(self, campos=None, schema=None):
        """Como extract_all, mas do primeiro elemento achado (ou None)."""
        r = self.first.extract_all(campos, schema)
        return r[0] if r else None

    def __repr__(self):
        return f"Locator({_descrever(self._passos)})"

    __str__ = __repr__


def _descrever(passos):
    partes = []
    for p in passos:
        k = p["k"]
        m = p.get("m")
        mm = (repr(m["v"]) if "v" in m else f"/{m['re']}/") if m else ""
        if k in ("css", "xpath"):
            partes.append(f"{k}={p['v']!r}" if k == "xpath" else repr(p["v"]))
        elif k == "papel":
            partes.append(f"role={p['r']}" + (f" name={mm}" if mm else ""))
        elif k == "texto":
            partes.append(f"text={mm}")
        elif k == "rotulo":
            partes.append(f"label={mm}")
        elif k == "attr":
            partes.append(f"[{p['a']}]={mm}")
        elif k == "dentro":
            partes.append(_descrever(p["c"]))
        elif k == "nth":
            partes.append(f"nth={p['i']}")
        elif k == "filtro":
            partes.append("filter(...)")
        else:
            partes.append(k)
    return " >> ".join(partes)


def _passo_seletor(s):
    if not isinstance(s, str) or not s.strip():
        raise ValueError("seletor vazio")
    s = s.strip()
    if s == "..":
        return {"k": "xpath", "v": ".."}
    if s.startswith("xpath=") or s.startswith("//") or s.startswith("(//"):
        return {"k": "xpath", "v": s[6:] if s.startswith("xpath=") else s}
    if s.startswith("text="):
        t = s[5:]
        exato = len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'"
        return {"k": "texto", "m": _casador(t[1:-1] if exato else t, exato)}
    if s.startswith("css="):
        s = s[4:]
    return {"k": "css", "v": s}


class _SemIframe(TimeoutError):
    """O iframe de um FrameLocator não está na página agora."""


class FrameLocator:
    """Localizadores dentro de um iframe: nav.frame_locator('iframe#pagamento').get_by_label('Cartão')."""

    def __init__(self, escopo_fn, seletor):
        self._pai = escopo_fn
        self._seletor = seletor

    def _escopo(self):
        """Entra no iframe se ele já existe; senão, _SemIframe (sem esperar: o prazo é de quem chamou)."""
        pai = self._pai()
        els = Locator(lambda: pai, [_passo_seletor(self._seletor)]).first._rodar("lista")
        if not els:
            raise _SemIframe(f"o iframe {self._seletor!r} não está na página")
        return pai.frame(els[0])

    def _navegador(self):
        nav = getattr(self._pai, "navegador", None)
        return nav() if nav is not None else self._pai().tab.browser

    def _raiz(self):
        cache = {}

        def esc():
            # Reaproveita a entrada no iframe enquanto ele for o mesmo (se ele navegar, o Frame entra de novo
            # sozinho); acha outro se ele saiu da página.
            f = cache.get("f")
            if f is not None:
                try:
                    if f.iframe_el._value("function(){return this.isConnected}"):
                        return f
                except Exception:
                    pass
            cache["f"] = self._escopo()
            return cache["f"]
        esc.navegador = self._navegador
        return esc

    def locator(self, seletor):
        return Locator(self._raiz(), [_passo_seletor(seletor)])

    def frame_locator(self, seletor):
        return FrameLocator(self._raiz(), seletor)

    def get_by_role(self, role, name=None, exact=False, **kw):
        return Locator(self._raiz(), []).get_by_role(role, name=name, exact=exact, **kw)

    def get_by_text(self, text, exact=False):
        return Locator(self._raiz(), []).get_by_text(text, exact)

    def get_by_label(self, text, exact=False):
        return Locator(self._raiz(), []).get_by_label(text, exact)

    def get_by_placeholder(self, text, exact=False):
        return Locator(self._raiz(), []).get_by_placeholder(text, exact)

    def get_by_alt_text(self, text, exact=False):
        return Locator(self._raiz(), []).get_by_alt_text(text, exact)

    def get_by_title(self, text, exact=False):
        return Locator(self._raiz(), []).get_by_title(text, exact)

    def get_by_test_id(self, test_id):
        return Locator(self._raiz(), []).get_by_test_id(test_id)


class LocalizadorMixin:
    """Dá locator() e get_by_*() à aba, ao iframe e ao navegador (que repassa para a aba atual)."""

    def _loc(self):
        return Locator(self, [])

    def locator(self, seletor, has_text=None, has_not_text=None, has=None, has_not=None):
        return self._loc().locator(seletor, has_text, has_not_text, has, has_not)

    def get_by_role(self, role, name=None, exact=False, **kw):
        return self._loc().get_by_role(role, name=name, exact=exact, **kw)

    def get_by_text(self, text, exact=False):
        return self._loc().get_by_text(text, exact)

    def get_by_label(self, text, exact=False):
        return self._loc().get_by_label(text, exact)

    def get_by_placeholder(self, text, exact=False):
        return self._loc().get_by_placeholder(text, exact)

    def get_by_alt_text(self, text, exact=False):
        return self._loc().get_by_alt_text(text, exact)

    def get_by_title(self, text, exact=False):
        return self._loc().get_by_title(text, exact)

    def get_by_test_id(self, test_id):
        return self._loc().get_by_test_id(test_id)

    def frame_locator(self, seletor):
        return FrameLocator(lambda s=self: s, seletor)

    def extract_all(self, seletor, campos=None, schema=None, ignorar_invalidos=False):
        """Ex.: nav.extract_all('.noticia', {'titulo': 'h2', 'link': 'a@href'}, schema=Noticia)."""
        return self.locator(seletor).extract_all(campos, schema, ignorar_invalidos)

    def extract(self, seletor, campos=None, schema=None):
        return self.locator(seletor).extract(campos, schema)


# ---------------------------------------------------------------------------------------------------------------
# expect(): asserções que tentam de novo até passar ou acabar o tempo (padrão 5 s, como o Playwright).

class _Expect:
    _padrao = 5.0

    def __init__(self, alvo, negado=False, mensagem=None):
        self._alvo, self._negado, self._msg = alvo, negado, mensagem

    @property
    def not_(self):
        return _Expect(self._alvo, not self._negado, self._msg)

    def __getattr__(self, nome):
        if nome.startswith("not_to_"):
            return getattr(_Expect(self._alvo, not self._negado, self._msg), nome[4:])
        raise AttributeError(nome)

    def _tentar(self, desc, ler, cond, timeout):
        t = self._padrao if timeout is None else timeout
        fim = time.monotonic() + t
        valor, erro = None, None
        while True:
            try:
                valor = ler()
                erro = None
                if bool(cond(valor)) != self._negado:
                    return
            except (StrictModeViolation, TypeError, ValueError, UnexpectedAlertOpenException):
                raise
            except Exception as e:  # elemento ainda não existe, página trocando, Chrome sem responder etc.
                erro = e            # sem ler não dá para afirmar nada, nem na forma negada: tenta de novo
            if time.monotonic() >= fim:
                quem = self._msg or str(self._alvo)
                extra = f" (erro: {erro})" if erro else f" (valor: {valor!r})"
                raise AssertionError(f"{quem}: esperava {'não ' if self._negado else ''}{desc} em {t} s{extra}")
            time.sleep(0.05)

    # -- Locator ---------------------------------------------------------------------------------------------
    def _el(self, f):
        loc = self._alvo
        return lambda: f(loc)

    def _existe(self, f, ausente):
        """Como _el, para o que pergunta se o elemento existe: com o iframe ausente, o elemento também está."""
        def ler():
            try:
                return f(self._alvo)
            except _NaoAchado:
                return ausente
        return ler

    def to_be_visible(self, timeout=None):
        self._tentar("visível", self._existe(lambda l: l.is_visible(), False), bool, timeout)

    def to_be_hidden(self, timeout=None):
        self._tentar("escondido", self._existe(lambda l: l.is_hidden(), True), bool, timeout)

    def to_be_attached(self, timeout=None):
        self._tentar("na página", self._existe(lambda l: l.count(), 0), lambda n: n >= 1, timeout)

    def to_be_enabled(self, timeout=None):
        self._tentar("habilitado", self._el(lambda l: l.is_enabled(0)), bool, timeout)

    def to_be_disabled(self, timeout=None):
        self._tentar("desabilitado", self._el(lambda l: l.is_disabled(0)), bool, timeout)

    def to_be_checked(self, checked=True, timeout=None):
        self._tentar("marcado" if checked else "desmarcado", self._el(_ler_marcado),
                     lambda v: v == checked, timeout)

    def to_be_editable(self, timeout=None):
        self._tentar("editável", self._el(lambda l: l.is_editable(0)), bool, timeout)

    def to_be_focused(self, timeout=None):
        self._tentar("com foco", self._el(lambda l: l.evaluate(
            "e=>{let a=document.activeElement;while(a&&a.shadowRoot&&a.shadowRoot.activeElement)a=a.shadowRoot.activeElement;"
            "return a===e}", timeout=0)), bool, timeout)

    def to_have_count(self, n, timeout=None):
        self._tentar(f"{n} elementos", self._existe(lambda l: l.count(), 0), lambda v: v == n, timeout)

    def to_have_text(self, esperado, timeout=None):
        if isinstance(esperado, (list, tuple)):
            self._tentar(f"os textos {list(esperado)!r}", self._el(lambda l: l.all_inner_texts()),
                         lambda v: len(v) == len(esperado) and all(_bate(a, b, True) for a, b in zip(v, esperado)), timeout)
        else:
            _um_valor("to_have_text", esperado)
            self._tentar(f"o texto {esperado!r}", self._el(lambda l: _norm(l.inner_text(0))),
                         lambda v: _bate(v, esperado, True), timeout)

    def to_contain_text(self, esperado, timeout=None):
        """Com uma lista, cada texto deve estar num elemento diferente, na mesma ordem (pode haver outros no meio)."""
        if isinstance(esperado, (list, tuple)):
            def em_ordem(v):
                it = iter(v)
                return all(any(_bate(a, b, False) for a in it) for b in esperado)
            self._tentar(f"conter os textos {list(esperado)!r}", self._el(lambda l: l.all_inner_texts()), em_ordem, timeout)
        else:
            _um_valor("to_contain_text", esperado)
            self._tentar(f"conter {esperado!r}", self._el(lambda l: _norm(l.inner_text(0))),
                         lambda v: _bate(v, esperado, False), timeout)

    def to_have_value(self, esperado, timeout=None):
        """O valor do campo, igual caractere por caractere (espaços contam)."""
        _um_valor("to_have_value", esperado)
        self._tentar(f"o valor {esperado!r}", self._el(_ler_valor), lambda v: _igual(v, esperado), timeout)

    def to_have_attribute(self, nome, valor=None, timeout=None):
        """Sem valor, basta o atributo existir. Com valor, deve existir e ser igual (espaços contam)."""
        if valor is not None:
            _um_valor("to_have_attribute", valor)
        self._tentar(f"o atributo {nome}" + ("" if valor is None else f"={valor!r}"),
                     self._el(lambda l: l.get_attribute(nome, 0)),
                     lambda v: v is not None and (valor is None or _igual(v, valor)), timeout)

    def to_have_class(self, esperado, timeout=None):
        """Tem a classe; com várias ('btn ativo'), tem todas, em qualquer ordem. Um re.compile() olha o atributo inteiro."""
        _um_valor("to_have_class", esperado)

        def tem(v):
            if isinstance(esperado, re.Pattern):
                return esperado.search(v)
            pedidas = str(esperado).split()
            return set(pedidas) <= set(v.split()) if pedidas else not v.split()
        self._tentar(f"a classe {esperado!r}", self._el(lambda l: l.get_attribute("class", 0) or ""), tem, timeout)

    # -- página (Tab ou Navegador) ---------------------------------------------------------------------------
    def to_have_url(self, esperado, timeout=None):
        self._tentar(f"a URL {esperado!r}", lambda: self._alvo.current_url, lambda v: _bate(v, esperado, True), timeout)

    def to_have_title(self, esperado, timeout=None):
        self._tentar(f"o título {esperado!r}", lambda: self._alvo.title, lambda v: _bate(v, esperado, True), timeout)


def _norm(s):
    return re.sub(r"\s+", " ", s or "").strip()


def _bate(valor, esperado, exato):
    if isinstance(esperado, re.Pattern):
        return bool(esperado.search(valor or ""))
    valor, esperado = _norm(str(valor if valor is not None else "")), _norm(str(esperado))
    return valor == esperado if exato else esperado in valor


def _igual(valor, esperado):
    """Como _bate, mas sem juntar espaços: para valor de campo e atributo, 'a  b' não é 'a b'."""
    return bool(esperado.search(str(valor))) if isinstance(esperado, re.Pattern) else str(valor) == str(esperado)


def _um_valor(metodo, esperado):
    # Uma lista onde não cabe (ou None) nunca bateria: a verificação negada passaria sempre.
    if esperado is None or isinstance(esperado, (list, tuple, set, dict)):
        raise TypeError(f"{metodo}() recebe um texto ou re.compile(), e não {type(esperado).__name__}")


def _ler_valor(loc):
    v = loc.input_value(0)
    if v is None:
        raise LookupError("o elemento não é um campo: não tem valor")
    return v


def _ler_marcado(loc):
    v = loc._com(0, lambda e: e._value(
        "function(){const a=this.getAttribute('aria-checked');if(a!==null)return a==='true';"
        "if(this.tagName==='INPUT'?['checkbox','radio'].includes(this.type):'checked' in this)return !!this.checked;"
        "return /^(checkbox|radio|switch|menuitemcheckbox|menuitemradio|option|treeitem)$/"
        ".test((this.getAttribute('role')||'').trim())?false:null}"))
    if v is None:
        raise LookupError("o elemento não é checkbox nem radio")
    return v


def expect(alvo, mensagem=None):
    """expect(locator).to_be_visible(); expect(nav).to_have_url(re.compile('/painel'))."""
    return _Expect(alvo, mensagem=mensagem)


def set_expect_timeout(segundos):
    _Expect._padrao = float(segundos)
