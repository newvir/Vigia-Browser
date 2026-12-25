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

__all__ = ["Locator", "FrameLocator", "StrictModeViolation", "expect", "LocalizadorMixin"]


class StrictModeViolation(Exception):
    """A ação pede um elemento só, mas o localizador achou vários. Use .first, .nth(i) ou .filter()."""


# ---------------------------------------------------------------------------------------------------------------
# O script que roda na página. `this` é o window (busca no documento) ou um elemento (busca dentro dele).
# chain: lista de passos. Busca: procura dentro de cada item atual. Filtro: tira itens. modo: o que devolver.
# Atravessa shadow DOM aberto em todas as buscas (como o Playwright).
_JS = r"""function(chain, modo, extra){
const norm = s => (s == null ? '' : String(s)).replace(/[\s\u00a0\u200b]+/g, ' ').trim();
const casa = (m, s) => {
  if (m == null) return true;
  s = norm(s);
  if (m.re !== undefined) { try { return new RegExp(m.re, m.fl).test(s); } catch (e) { return false; } }
  return m.exato ? s === norm(m.v) : s.toLowerCase().includes(norm(m.v).toLowerCase());
};
const IGNORAR = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'HEAD', 'META', 'LINK', 'TITLE']);
const raizes = r => {  // r e os shadow roots abertos dentro dele
  const out = [r];
  for (let i = 0; i < out.length; i++)
    for (const e of out[i].querySelectorAll('*')) if (e.shadowRoot) out.push(e.shadowRoot);
  return out;
};
const todos = r => { const out = []; for (const x of raizes(r)) for (const e of x.querySelectorAll('*')) out.push(e); return out; };
const visivel = e => {
  if (!e.isConnected) return false;
  if (e.checkVisibility && !e.checkVisibility({visibilityProperty: true, opacityProperty: false})) return false;
  const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0;
};
const escondidoAria = e => {
  for (let x = e; x; x = x.parentElement || (x.getRootNode && x.getRootNode().host)) {
    if (x.getAttribute && x.getAttribute('aria-hidden') === 'true') return true;
  }
  return !!(e.checkVisibility && !e.checkVisibility({visibilityProperty: true}));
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
  H1:'heading', H2:'heading', H3:'heading', H4:'heading', H5:'heading', H6:'heading', SUMMARY:'button'};
const papel = e => {
  const r = e.getAttribute('role');
  if (r && r.trim()) return r.trim().split(/\s+/)[0].toLowerCase();
  const t = e.tagName;
  if (t === 'A' || t === 'AREA') return e.hasAttribute('href') ? 'link' : null;
  if (t === 'INPUT') {
    const ty = (e.getAttribute('type') || 'text').toLowerCase();
    if (ty === 'hidden' || ty === 'password' || ty === 'file') return null;
    if (['button', 'submit', 'reset', 'image'].includes(ty)) return 'button';
    if (ty === 'checkbox') return 'checkbox';
    if (ty === 'radio') return 'radio';
    if (ty === 'range') return 'slider';
    if (ty === 'number') return 'spinbutton';
    if (ty === 'search') return e.hasAttribute('list') ? 'combobox' : 'searchbox';
    if (['text', 'email', 'tel', 'url'].includes(ty) || !ty) return e.hasAttribute('list') ? 'combobox' : 'textbox';
    return 'textbox';
  }
  if (t === 'SELECT') return (e.multiple || e.size > 1) ? 'listbox' : 'combobox';
  if (t === 'IMG') return e.getAttribute('alt') === '' ? 'presentation' : 'img';
  if (t === 'SECTION') return (e.hasAttribute('aria-label') || e.hasAttribute('aria-labelledby')) ? 'region' : null;
  if (t === 'HEADER') return e.closest('article,aside,main,nav,section') ? null : 'banner';
  if (t === 'FOOTER') return e.closest('article,aside,main,nav,section') ? null : 'contentinfo';
  if (t === 'TH') return e.getAttribute('scope') === 'row' ? 'rowheader' : 'columnheader';
  return TAGROLE[t] || null;
};
const DO_CONTEUDO = new Set(['button', 'link', 'heading', 'cell', 'columnheader', 'rowheader', 'checkbox', 'radio',
  'option', 'tab', 'menuitem', 'menuitemcheckbox', 'menuitemradio', 'switch', 'tooltip', 'treeitem', 'gridcell', 'row',
  'term', 'caption', 'listitem']);
const textoDe = (e, fundo) => {  // texto como o leitor de tela monta: inclui alt e aria-label dos filhos
  let out = '';
  for (const n of (e.shadowRoot ? [...e.shadowRoot.childNodes, ...e.childNodes] : e.childNodes)) {
    if (n.nodeType === 3) { out += n.data; continue; }
    if (n.nodeType !== 1 || IGNORAR.has(n.tagName)) continue;
    if (n.getAttribute('aria-hidden') === 'true') continue;
    if (n.checkVisibility && !n.checkVisibility({visibilityProperty: true})) continue;
    const al = n.getAttribute('aria-label');
    let parte;
    if (al && norm(al)) parte = al;
    else if (n.tagName === 'IMG') parte = n.getAttribute('alt') || '';
    else if (n.tagName === 'INPUT' && ['text','email','tel','url','search','number'].includes((n.type||'').toLowerCase())) parte = n.value;
    else if (n.tagName === 'SLOT') parte = n.assignedNodes().map(x => x.nodeType === 3 ? x.data : textoDe(x, fundo + 1)).join(' ');
    else parte = fundo > 30 ? '' : textoDe(n, fundo + 1);
    const bloco = getComputedStyle(n).display;
    out += (bloco && !bloco.startsWith('inline')) ? ' ' + parte + ' ' : parte;
  }
  return out;
};
const nomeDe = (e, p) => {
  const lb = e.getAttribute('aria-labelledby');
  if (lb) { const s = lb.trim().split(/\s+/).map(id => { const x = porId(e, id); return x ? (norm(x.getAttribute('aria-label')) || textoDe(x, 0)) : ''; }).join(' ');
            if (norm(s)) return norm(s); }
  const al = e.getAttribute('aria-label'); if (al && norm(al)) return norm(al);
  const t = e.tagName;
  if (t === 'INPUT') {
    const ty = (e.type || '').toLowerCase();
    if (ty === 'submit' || ty === 'reset' || ty === 'button') return norm(e.value) || (ty === 'submit' ? 'Submit' : ty === 'reset' ? 'Reset' : '');
    if (ty === 'image') return norm(e.alt || e.value) || 'Submit';
  }
  const ls = rotulosDe(e);
  if (ls.length) { const s = ls.map(l => textoDe(l, 0)).join(' '); if (norm(s)) return norm(s); }
  if (t === 'IMG' || t === 'AREA') { const a = e.getAttribute('alt'); if (a && norm(a)) return norm(a); }
  if (t === 'FIELDSET') { const l = e.querySelector(':scope > legend'); if (l) return norm(textoDe(l, 0)); }
  if (t === 'TABLE') { const c = e.querySelector(':scope > caption'); if (c) return norm(textoDe(c, 0)); }
  if (t === 'FIGURE') { const c = e.querySelector(':scope > figcaption'); if (c) return norm(textoDe(c, 0)); }
  if (p && DO_CONTEUDO.has(p)) { const s = norm(textoDe(e, 0)); if (s) return s; }
  const ti = e.getAttribute('title'); if (ti && norm(ti)) return norm(ti);
  const ph = e.getAttribute('placeholder'); if (ph && norm(ph)) return norm(ph);
  return '';
};
const desabilitado = e => {
  if (e.getAttribute('aria-disabled') === 'true') return true;
  if (e.closest && e.closest('[aria-disabled="true"]')) return true;
  try { return e.matches(':disabled'); } catch (x) { return false; }
};
const marcado = e => {
  const a = e.getAttribute('aria-checked');
  if (a === 'true') return true; if (a === 'mixed') return 'mixed'; if (a === 'false') return false;
  if (e.tagName === 'INPUT' && (e.type === 'checkbox' || e.type === 'radio')) return e.indeterminate ? 'mixed' : e.checked;
  return null;
};
const nivel = e => { const a = e.getAttribute('aria-level'); if (a) return +a; const m = /^H([1-6])$/.exec(e.tagName); return m ? +m[1] : null; };
const textoEl = e => {  // rápido: textContent sem o conteúdo de <script>/<style>
  if (e.tagName === 'INPUT') return ['button','submit','reset'].includes((e.type||'').toLowerCase()) ? e.value : '';
  if (!e.querySelector('script,style,noscript,template')) return e.textContent;
  const c = e.cloneNode(true); c.querySelectorAll('script,style,noscript,template').forEach(x => x.remove()); return c.textContent;
};
const unicos = l => { const s = new Set(), o = []; for (const e of l) if (e && !s.has(e)) { s.add(e); o.push(e); } return o; };
const xpath = (raiz, ex) => {
  const doc = raiz.ownerDocument || raiz;
  const r = doc.evaluate(ex, raiz.nodeType === 9 ? raiz : raiz, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);
  const o = []; for (let i = 0; i < r.snapshotLength; i++) if (r.snapshotItem(i).nodeType === 1) o.push(r.snapshotItem(i)); return o;
};
const buscar = (raiz, p) => {
  switch (p.k) {
    case 'css': { const o = []; for (const x of raizes(raiz)) o.push(...x.querySelectorAll(p.v)); return o; }
    case 'xpath': return xpath(raiz, p.v);
    case 'texto': {
      const cand = todos(raiz).filter(e => !IGNORAR.has(e.tagName) && e.tagName !== 'HTML' && e.tagName !== 'BODY'
                                     && casa(p.m, textoEl(e)));
      const temFilho = new Set();
      for (const e of cand) for (let x = e.parentElement; x && !temFilho.has(x); x = x.parentElement) temFilho.add(x);
      return cand.filter(e => !temFilho.has(e));
    }
    case 'attr': return todos(raiz).filter(e => e.hasAttribute(p.a) && casa(p.m, e.getAttribute(p.a)));
    case 'rotulo': return todos(raiz).filter(e => {
      if (rotulosDe(e).some(l => casa(p.m, textoDe(l, 0)))) return true;
      const al = e.getAttribute('aria-label'); if (al && casa(p.m, al)) return true;
      const lb = e.getAttribute('aria-labelledby');
      return !!(lb && casa(p.m, lb.trim().split(/\s+/).map(id => { const x = porId(e, id); return x ? textoDe(x, 0) : ''; }).join(' ')));
    });
    case 'papel': return todos(raiz).filter(e => {
      const r = papel(e);
      if (r !== p.r) return false;
      if (!p.ocultos && escondidoAria(e)) return false;
      if (p.nivel != null && nivel(e) !== p.nivel) return false;
      if (p.marcado != null && marcado(e) !== p.marcado) return false;
      if (p.desabilitado != null && desabilitado(e) !== p.desabilitado) return false;
      if (p.expandido != null && (e.getAttribute('aria-expanded') === 'true') !== p.expandido) return false;
      if (p.pressionado != null && (e.getAttribute('aria-pressed') === 'true') !== p.pressionado) return false;
      if (p.selecionado != null && ((e.getAttribute('aria-selected') === 'true') || !!e.selected) !== p.selecionado) return false;
      return p.m == null || casa(p.m, nomeDe(e, r));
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
      const outro = resolver(p.c, inicio);
      atual = unicos([...atual, ...outro]);
    } else if (p.k === 'e') {
      const outro = new Set(resolver(p.c, inicio));
      atual = atual.filter(e => outro.has(e));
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
  const val = (c, s) => {
    const alvos = s.sel ? (s.multi ? Array.from(c.querySelectorAll(s.sel)) : [c.querySelector(s.sel)]) : [c];
    const v = alvos.map(a => {
      if (!a) return null;
      if (s.attr) { const x = a[s.attr]; return (x != null && typeof x !== 'object' && typeof x !== 'function') ? x : a.getAttribute(s.attr); }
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

# Antes de agir: rola até o elemento e confere tudo de uma vez. A estabilidade compara a posição em dois quadros.
_PRONTO_JS = r"""function(acao, forcar){
  const e = this;
  const TEXTO = new Set(['text', 'email', 'password', 'search', 'tel', 'url', 'number']);
  const VALOR = new Set(['date', 'time', 'datetime-local', 'month', 'week']);  // recebem o valor pronto
  if (!e.isConnected) return {ok: false, motivo: 'saiu da página'};
  if (e.scrollIntoViewIfNeeded) e.scrollIntoViewIfNeeded(true); else e.scrollIntoView({block: 'center', inline: 'center'});
  const vis = () => { if (e.checkVisibility && !e.checkVisibility({visibilityProperty: true})) return false;
                      const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  if (!forcar && !vis()) return {ok: false, motivo: 'não está visível'};
  if (!forcar && acao !== 'hover' && acao !== 'foco') {
    const d = e.getAttribute('aria-disabled') === 'true' || (()=>{ try { return e.matches(':disabled'); } catch (x) { return false; } })();
    if (d) return {ok: false, motivo: 'está desabilitado'};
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
      const x = r.left + r.width / 2, y = r.top + r.height / 2;
      if (!forcar && acao !== 'preencher' && acao !== 'foco' && acao !== 'escolher') {
        let topo = document.elementFromPoint(x, y);
        while (topo && topo.shadowRoot) { const t = topo.shadowRoot.elementFromPoint(x, y); if (!t || t === topo) break; topo = t; }
        let ok = !topo || topo === e;
        for (let n = topo; !ok && n; n = n.parentNode || n.host) if (n === e) ok = true;
        if (!ok) { const d = topo.id ? '#' + topo.id : (topo.className && typeof topo.className === 'string' ? '.' + topo.className.trim().split(/\s+/)[0] : '');
                   return res({ok: false, motivo: 'outro elemento está por cima: ' + topo.tagName.toLowerCase() + d}); }
      }
      res({ok: true, x, y});
    };
    requestAnimationFrame(() => requestAnimationFrame(fim));
    setTimeout(fim, 100);  // aba em segundo plano não desenha quadros
  });
}"""


def _casador(v, exato):
    if v is None:
        return None
    if isinstance(v, re.Pattern):
        fl = "".join(f for f, b in (("i", re.I), ("m", re.M), ("s", re.S)) if v.flags & b)
        return {"re": v.pattern, "fl": fl}
    return {"v": str(v), "exato": bool(exato)}


def _soltar(esc, *oids):
    """Libera no Chrome os objetos que só usamos por dentro; sem isso eles ficam vivos até a página navegar."""
    for oid in oids:
        if oid:
            try:
                esc.tab._conn.send_async("Runtime.releaseObject", {"objectId": oid}, esc.tab.session_id)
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
    html = s.endswith("::html")
    if html:
        s = s[:-6]
    attr = None
    if "@" in s:
        s, attr = s.rsplit("@", 1)
    s = s.strip()
    return {"sel": "" if s in ("", ".") else s, "attr": attr or None, "html": html, "multi": multi}


def _campos_do_schema(schema):
    """Lê os seletores do modelo: Pydantic Field(json_schema_extra={'seletor': ...}) ou dataclass
    field(metadata={'seletor': ...}). Campo sem seletor usa [itemprop=nome], [data-campo=nome] ou .nome."""
    import dataclasses
    campos = {}
    if dataclasses.is_dataclass(schema):
        for f in dataclasses.fields(schema):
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
    import dataclasses
    if dataclasses.is_dataclass(schema):
        nomes = {f.name for f in dataclasses.fields(schema)}
        return schema(**{k: v for k, v in d.items() if k in nomes})
    if hasattr(schema, "model_validate"):
        return schema.model_validate(d)
    return schema.parse_obj(d)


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
        """Busca dentro deste. seletor: CSS, 'xpath=...' ou 'texto=...'; também aceita outro Locator."""
        if isinstance(seletor, Locator):
            loc = self._mais(*seletor._passos)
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

    def or_(self, outro):
        """Um ou outro (o que aparecer), ex.: botão novo ou o antigo."""
        return self._mais({"k": "ou", "c": outro._passos})

    def and_(self, outro):
        """Os dois ao mesmo tempo, ex.: get_by_role('button').and_(get_by_title('Salvar'))."""
        return self._mais({"k": "e", "c": outro._passos})

    # ---- consultar ----------------------------------------------------------------------------------------
    def _escopo(self):
        return self._escopo_fn()

    def _navegador(self):
        try:
            return self._escopo().tab.browser
        except Exception:
            return None

    def _rodar(self, modo, extra=None):
        esc = self._escopo()
        raiz = self._raiz._oid if self._raiz else None
        if modo == "lista":
            ro = esc._call(_JS, (self._passos, modo, extra), this_oid=raiz)
            r = esc._to_python(ro)
            _soltar(esc, ro.get("objectId"))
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
                raise TimeoutError(f"{self}: {ultimo} em {self._timeout(timeout)} s")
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
    def _pronto(self, acao, timeout, force=False):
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
                    r = el._value_promise(_PRONTO_JS, acao, bool(force))
                except Exception as e:  # sumiu entre achar e conferir: tenta de novo
                    r = {"ok": False, "motivo": str(e)}
                if r.get("ok"):
                    ox, oy = el._scope._offset()
                    return el, r["x"] + ox, r["y"] + oy
                if r.get("fatal"):  # esperar não resolve: o tipo do campo não aceita a ação
                    _soltar(el._scope, el._oid)
                    raise ValueError(f"{self}: {r['motivo']}")
                motivo = r.get("motivo", motivo)
                _soltar(el._scope, el._oid)
            if time.monotonic() >= fim:
                raise TimeoutError(f"{self}: {motivo} (esperou {self._timeout(timeout)} s)")
            time.sleep(0.05)

    def _agir(self, acao, timeout, force, fn):
        el, x, y = self._pronto(acao, timeout, force)
        try:
            fn(el, x, y)
        finally:
            _soltar(el._scope, el._oid)
        return self

    def click(self, timeout=None, button="left", click_count=1, force=False, modifiers=None, position=None):
        def clicar(el, x, y):
            if position:
                b = el.rect
                ox, oy = el._scope._offset()
                x, y = b["x"] + ox + position[0], b["y"] + oy + position[1]
            el._clicar_xy(x, y, button=button, cliques=click_count, modificadores=modifiers)
        return self._agir("clicar", timeout, force, clicar)

    def dblclick(self, timeout=None, force=False):
        return self.click(timeout, click_count=2, force=force)

    def hover(self, timeout=None, force=False):
        return self._agir("hover", timeout, force, lambda el, x, y: el._tab._send(
            "Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y}))

    def fill(self, value, timeout=None, force=False):
        def preencher(el, x, y):
            if el._value("function(){return ['date','time','datetime-local','month','week']"
                         ".includes((this.type||'').toLowerCase())}"):
                el._value("function(v){this.focus();this.value=v;this.dispatchEvent(new Event('input',{bubbles:true}));"
                          "this.dispatchEvent(new Event('change',{bubbles:true}))}", str(value))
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
        return self._agir("preencher", timeout, False, lambda el, x, y: el.send_keys(text))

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
            "function(){return this.getAttribute('aria-disabled')==='true'||this.matches(':disabled')}"))

    def is_disabled(self, timeout=None):
        return not self.is_enabled(timeout)

    def is_checked(self, timeout=None):
        v = self._com(timeout, lambda e: e._value("function(){const a=this.getAttribute('aria-checked');"
                                                  "if(a!==null)return a==='true';return !!this.checked}"))
        return bool(v)

    def is_editable(self, timeout=None):
        """Aceita texto com fill()? Campo de texto, número, data ou textarea habilitado e sem readonly, ou
        contenteditable. Checkbox, radio, arquivo, faixa (range), cor, botão e <select> não: para eles há
        check(), set_input_files() e select_option()."""
        return bool(self._com(timeout, lambda e: e._value(
            "function(){if(this.isContentEditable)return true;if(this.disabled||this.readOnly)return false;"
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
    if s.startswith("xpath=") or s.startswith("//") or s.startswith("(//"):
        return {"k": "xpath", "v": s[6:] if s.startswith("xpath=") else s}
    if s.startswith("text="):
        t = s[5:]
        exato = len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'"
        return {"k": "texto", "m": _casador(t[1:-1] if exato else t, exato)}
    if s.startswith("css="):
        s = s[4:]
    return {"k": "css", "v": s}


class FrameLocator:
    """Localizadores dentro de um iframe: nav.frame_locator('iframe#pagamento').get_by_label('Cartão')."""

    def __init__(self, escopo_fn, seletor):
        self._pai = escopo_fn
        self._seletor = seletor

    def _escopo(self):
        pai = self._pai()
        el = Locator(lambda: pai, [_passo_seletor(self._seletor)]).first._um(None)
        return pai.frame(el)

    def _raiz(self):
        cache = {}

        def esc():
            # Reaproveita o mundo isolado enquanto o iframe for o mesmo; acha de novo se ele mudou.
            f = cache.get("f")
            if f is not None:
                try:
                    if f.iframe_el._value("function(){return this.isConnected}"):
                        f.execute_script("return 1")
                        return f
                except Exception:
                    pass
            cache["f"] = self._escopo()
            return cache["f"]
        return esc

    def locator(self, seletor):
        return Locator(self._raiz(), [_passo_seletor(seletor)])

    def frame_locator(self, seletor):
        return FrameLocator(self._raiz(), seletor)

    def get_by_role(self, role, **kw):
        return Locator(self._raiz(), []).get_by_role(role, **kw)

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
            except (StrictModeViolation, TypeError, ValueError):
                raise
            except Exception as e:  # elemento ainda não existe etc.
                erro = e
                if self._negado and isinstance(e, TimeoutError):
                    return
            if time.monotonic() >= fim:
                quem = self._msg or str(self._alvo)
                extra = f" (erro: {erro})" if erro else f" (valor: {valor!r})"
                raise AssertionError(f"{quem}: esperava {'não ' if self._negado else ''}{desc} em {t} s{extra}")
            time.sleep(0.05)

    # -- Locator ---------------------------------------------------------------------------------------------
    def _el(self, f):
        loc = self._alvo
        return lambda: f(loc)

    def to_be_visible(self, timeout=None):
        self._tentar("visível", self._el(lambda l: l.is_visible()), bool, timeout)

    def to_be_hidden(self, timeout=None):
        self._tentar("escondido", self._el(lambda l: l.is_hidden()), bool, timeout)

    def to_be_attached(self, timeout=None):
        self._tentar("na página", self._el(lambda l: l.count()), lambda n: n >= 1, timeout)

    def to_be_enabled(self, timeout=None):
        self._tentar("habilitado", self._el(lambda l: l.is_enabled(0)), bool, timeout)

    def to_be_disabled(self, timeout=None):
        self._tentar("desabilitado", self._el(lambda l: l.is_disabled(0)), bool, timeout)

    def to_be_checked(self, checked=True, timeout=None):
        self._tentar("marcado" if checked else "desmarcado", self._el(lambda l: l.is_checked(0)),
                     lambda v: v == checked, timeout)

    def to_be_editable(self, timeout=None):
        self._tentar("editável", self._el(lambda l: l.is_editable(0)), bool, timeout)

    def to_be_focused(self, timeout=None):
        self._tentar("com foco", self._el(lambda l: l.evaluate(
            "e=>{let a=document.activeElement;while(a&&a.shadowRoot&&a.shadowRoot.activeElement)a=a.shadowRoot.activeElement;"
            "return a===e}", timeout=0)), bool, timeout)

    def to_have_count(self, n, timeout=None):
        self._tentar(f"{n} elementos", self._el(lambda l: l.count()), lambda v: v == n, timeout)

    def to_have_text(self, esperado, timeout=None):
        if isinstance(esperado, (list, tuple)):
            self._tentar(f"os textos {list(esperado)!r}", self._el(lambda l: l.all_inner_texts()),
                         lambda v: len(v) == len(esperado) and all(_bate(a, b, True) for a, b in zip(v, esperado)), timeout)
        else:
            self._tentar(f"o texto {esperado!r}", self._el(lambda l: _norm(l.inner_text(0))),
                         lambda v: _bate(v, esperado, True), timeout)

    def to_contain_text(self, esperado, timeout=None):
        self._tentar(f"conter {esperado!r}", self._el(lambda l: _norm(l.inner_text(0))),
                     lambda v: _bate(v, esperado, False), timeout)

    def to_have_value(self, esperado, timeout=None):
        self._tentar(f"o valor {esperado!r}", self._el(lambda l: l.input_value(0)),
                     lambda v: _bate(v, esperado, True), timeout)

    def to_have_attribute(self, nome, valor=None, timeout=None):
        self._tentar(f"o atributo {nome}={valor!r}", self._el(lambda l: l.get_attribute(nome, 0)),
                     lambda v: v is not None if valor is None else _bate(v, valor, True), timeout)

    def to_have_class(self, esperado, timeout=None):
        self._tentar(f"a classe {esperado!r}", self._el(lambda l: l.get_attribute("class", 0) or ""),
                     lambda v: esperado.search(v) if isinstance(esperado, re.Pattern) else esperado in v.split(), timeout)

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


def expect(alvo, mensagem=None):
    """expect(locator).to_be_visible(); expect(nav).to_have_url(re.compile('/painel'))."""
    return _Expect(alvo, mensagem=mensagem)


def set_expect_timeout(segundos):
    _Expect._padrao = float(segundos)
