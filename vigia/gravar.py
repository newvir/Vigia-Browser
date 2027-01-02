"""Gravador de ações: você usa o site numa janela do Chrome e ele escreve o script Python do vigia.

    python -m vigia.gravar https://exemplo.com --saida meu_script.py
    (ou: vigia-gravar https://exemplo.com)

Feche a janela do Chrome (ou aperte Ctrl+C no terminal) para terminar. O script vai sendo salvo a cada ação.
Senhas, códigos e números de cartão não são gravados: o script os lê do ambiente, ex.: os.environ["VIGIA_SENHA"].
Precisa do Chrome completo (o headless-shell não abre janela): usa o Chrome/Edge instalado, ou
`python -m vigia.instalar --completo`.
"""
import argparse
import heapq
import itertools
import json
import logging
import os
import re
import shutil
import sys
import threading
import time

from .cdp import CDPError
from .localizador import _JS as _ACHAR_JS
from .navegador import Navegador, Tab, _CAMINHOS_COMUNS

log = logging.getLogger("vigia")

_JS = r"""
(() => {
  if (window.__slGravando) return; window.__slGravando = true;
  const achar = (__ACHAR__);  // o mesmo buscador dos localizadores: só usamos um get_by_*() que ele acha sozinho
  const topo = window === window.top;
  let seq = 0;
  const envia = (o) => {
    o.t = performance.timeOrigin + performance.now(); o.n = seq++; o.host = location.host;
    try { vigiaGravador(JSON.stringify(o)); } catch (e) {}
  };
  const norm = (s) => (s || '').replace(/[\s\u00a0\u200b]+/g, ' ').trim();
  const aspas = (s) => '"' + s.replace(/["\\]/g, '\\$&').replace(/\n/g, '\\a ').replace(/\r/g, '\\d ') + '"';
  const attr = (a, v) => `[${a}=${aspas(v)}]`;
  // ids que mudam a cada carregamento: muitos números, React (:r1:), Radix, MUI, Ember...
  const estavel = (id) => id && !/\d{3,}|^[0-9]|^:|:r[0-9a-z]+:|«|^(ember|mui|radix|headlessui|react-select)[-\d]/i.test(id);
  const soEle = (raiz, css, el) => { try { const l = raiz.querySelectorAll(css); return l.length === 1 && l[0] === el; } catch (e) { return false; } };

  function caminho(el, raiz) {  // caminho CSS a partir do <body> ou do primeiro pai com id estável
    const partes = [];
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const id = n.getAttribute('id');
      if (estavel(id) && soEle(raiz, '#' + CSS.escape(id), n)) { partes.unshift('#' + CSS.escape(id)); break; }
      let p = CSS.escape(n.localName);
      if (n === document.body || n === document.documentElement) { partes.unshift(p); break; }
      const irmaos = n.parentNode ? Array.from(n.parentNode.children).filter(x => x.localName === n.localName) : [];
      if (irmaos.length > 1) p += `:nth-of-type(${irmaos.indexOf(n) + 1})`;
      partes.unshift(p);
    }
    return partes.join(' > ');
  }
  function quadros() {  // seletores dos iframes até aqui; null se algum é de outro site (não dá para ver de dentro)
    const q = [];
    for (let w = window; w !== w.top; w = w.parent) {
      let f = null; try { f = w.frameElement; } catch (e) {}
      if (!f || f.getRootNode() !== f.ownerDocument) return null;
      const d = f.ownerDocument, id = f.getAttribute('id'), nome = f.getAttribute('name');
      const c = estavel(id) && '#' + CSS.escape(id), m = nome && !/\d{3,}/.test(nome) && f.localName + attr('name', nome);
      q.unshift(c && soEle(d, c, f) ? c : m && soEle(d, m, f) ? m : caminhoDe(f, d));
    }
    return q;
  }
  const caminhoDe = (f, d) => {  // igual a caminho(), mas para um elemento do documento de fora
    const partes = [];
    for (let n = f; n && n !== d.documentElement; n = n.parentElement) {
      const irmaos = Array.from(n.parentElement.children).filter(x => x.localName === n.localName);
      partes.unshift(CSS.escape(n.localName) + (irmaos.length > 1 ? `:nth-of-type(${irmaos.indexOf(n) + 1})` : ''));
    }
    return 'html > ' + partes.join(' > ');
  };
  const papelDe = (el) => {
    const r = norm(el.getAttribute('role')).split(' ')[0].toLowerCase(); if (r) return r;
    const t = el.tagName, ty = el.type;
    if (t === 'BUTTON' || t === 'SUMMARY') return 'button';
    if (t === 'A') return el.hasAttribute('href') ? 'link' : null;
    if (t === 'INPUT') return ['button', 'submit', 'reset', 'image'].includes(ty) ? 'button'
                              : ty === 'checkbox' || ty === 'radio' ? ty : null;
    return null;
  };
  // {q: iframes, loc: usa localizador (iframe, shadow DOM ou ação que só ele tem), k: tipo, v: valor}
  function seletor(el, loc) {
    const q = quadros(), raiz = el.getRootNode(), sombra = raiz !== document;
    loc = !!(loc || sombra || (q && q.length));
    const so = (...passos) => { try { const l = achar.call(document, passos, 'lista'); return l.length === 1 && l[0] === el; } catch (e) { return false; } };
    const r = (k, v, mais) => Object.assign({q, loc, k, v}, mais);
    const css = (c) => loc ? so({k: 'css', v: c}) : soEle(document, c, el);
    const tag = el.localName, id = el.getAttribute('id');
    if (estavel(id) && css('#' + CSS.escape(id))) return loc ? r('css selector', '#' + CSS.escape(id)) : r('id', id);
    for (const a of ['data-testid', 'data-test', 'data-qa', 'data-cy']) {
      const v = el.getAttribute(a); if (v && css(attr(a, v))) return r('css selector', attr(a, v));
    }
    const nome = el.getAttribute('name');
    if (nome) {
      if (css(attr('name', nome))) return loc ? r('css selector', attr('name', nome)) : r('name', nome);
      const c = tag + attr('name', nome);  // ex.: <meta name=description> e <textarea name=description>
      if (css(c)) return r('css selector', c);
      if (el.type === 'radio' || el.type === 'checkbox') {
        const cv = c + attr('value', el.value); if (css(cv)) return r('css selector', cv);
      }
    }
    const al = el.getAttribute('aria-label');
    if (al && css(attr('aria-label', al))) return r('css selector', attr('aria-label', al));
    const t = norm(el.textContent);
    if ((tag === 'button' || tag === 'a') && t && t.length < 60 && !(t.includes("'") && t.includes('"'))) {
      const xp = `//${tag}[normalize-space()=${t.includes("'") ? '"' + t + '"' : "'" + t + "'"}]`;
      if (so({k: 'xpath', v: xp})) return r('xpath', xp);
    }
    for (const l of el.labels || []) for (const s of [norm(l.innerText), norm(l.textContent)])
      if (s && s.length < 80 && so({k: 'rotulo', m: {v: s, exato: true}})) return r('rotulo', s);
    const papel = papelDe(el);
    for (const s of papel ? [norm(al), norm(el.innerText), t, ['submit', 'button', 'reset'].includes(el.type) ? norm(el.value) : '', norm(el.title)] : [])
      if (s && s.length < 80 && so({k: 'papel', r: papel, m: {v: s, exato: true}, ocultos: false})) return r('papel', papel, {nome: s});
    const ph = el.getAttribute('placeholder');
    if (ph && so({k: 'attr', a: 'placeholder', m: {v: ph, exato: true}})) return r('placeholder', ph);
    const c = caminho(el, raiz);
    if (!loc || so({k: 'css', v: c})) return r('css selector', c);
    return r('css selector', c, {i: achar.call(document, [{k: 'css', v: c}], 'lista').indexOf(el)});
  }

  const NAO_TEXTO = ['checkbox', 'radio', 'button', 'submit', 'reset', 'file', 'image', 'hidden'];
  const campo = (el) => !!el && ((el.tagName === 'INPUT' && !NAO_TEXTO.includes(el.type)) || el.tagName === 'TEXTAREA' || el.isContentEditable);
  const ESPECIAL = {date: 'locator', time: 'locator', 'datetime-local': 'locator', month: 'locator', week: 'locator',
                    range: 'js', color: 'js'};  // onde digitar não funciona
  const alvo = (e) => e.composedPath()[0] || e.target;  // dentro do shadow DOM, e.target seria só o hospedeiro
  const editor = (el) => { while (el.isContentEditable && el.parentElement && el.parentElement.isContentEditable) el = el.parentElement; return el; };
  const ler = (el) => el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' ? el.value : el.innerText;

  // Segredos: o valor nem sai da página. Um campo que já foi type=password continua secreto com "mostrar senha".
  const foiSenha = new WeakSet();
  new MutationObserver(ms => { for (const m of ms) if ((m.oldValue || '').toLowerCase() === 'password') foiSenha.add(m.target); })
    .observe(document, {subtree: true, attributes: true, attributeFilter: ['type'], attributeOldValue: true});
  const segredo = (el) => {
    if (el.type === 'password') foiSenha.add(el);
    const ac = (el.getAttribute('autocomplete') || '').toLowerCase();
    const nomes = [el.getAttribute('name'), el.getAttribute('id')].join(' ');
    if (/cc-number|cc-csc/.test(ac) || /\b(cvv|cvc|csc)\b|card.?number/i.test(nomes)) return 'CARTAO';
    if (/one-time-code/.test(ac)) return 'CODIGO';
    return foiSenha.has(el) || /-password/.test(ac) || /senha|passw(or)?d|passphrase|contrase/i.test(nomes) ? 'SENHA' : null;
  };

  const ultimo = new WeakMap(), sujos = new Map();  // último valor enviado; campos digitados e ainda não enviados
  function preencheu(el, sel) {
    const s = segredo(el), valor = ler(el), modo = ESPECIAL[el.type] || '';
    sujos.delete(el); ultimo.set(el, valor);
    envia({acao: 'fill', sel: sel || seletor(el, !!modo), modo, segredo: s, chave: el.getAttribute('name') || el.getAttribute('id') || '',
           valor: s ? null : valor});
  }
  let relogio = 0;
  const descarregar = () => { clearTimeout(relogio); for (const [el, sel] of Array.from(sujos)) preencheu(el, sel); };
  const repetido = (el, v) => {  // 'input' e 'change' da mesma escolha
    const a = ultimo.get(el), agora = performance.now(); v = JSON.stringify(v);
    ultimo.set(el, {v, t: agora}); return !!a && a.v === v && agora - a.t < 100;
  };
  function mudou(e) {
    const el = alvo(e); if (!el || !el.tagName) return;
    if (el.tagName === 'SELECT') {
      descarregar();
      const marc = Array.from(el.selectedOptions);
      if (repetido(el, marc.map(o => o.index))) return;
      if (el.multiple) return envia({acao: 'multi', sel: seletor(el, true), valor: marc.map(o => o.value)});
      if (!marc.length) return;
      const igual = Array.from(el.options).filter(o => o.value === el.value).length > 1;
      envia({acao: 'select', sel: seletor(el), valor: el.value, indice: igual ? el.selectedIndex : null});
    } else if (el.tagName === 'INPUT' && el.type === 'file') {
      descarregar();
      const nomes = Array.from(el.files).map(f => f.name);
      if (!repetido(el, nomes)) envia({acao: 'upload', sel: seletor(el), valor: nomes});
    } else if (campo(el)) {
      const ed = editor(el);
      if (e.type === 'input') {
        if (!sujos.has(ed)) { descarregar(); sujos.set(ed, seletor(ed, !!ESPECIAL[ed.type])); }
        clearTimeout(relogio); relogio = setTimeout(descarregar, 500);
      } else if (sujos.has(ed)) descarregar();
      else if (ultimo.get(ed) !== ler(ed)) preencheu(ed);
    }
  }
  const ouvir = (tipo, fn) => window.addEventListener(tipo, fn, true);
  ouvir('input', mudou); ouvir('change', mudou);
  ouvir('focusout', descarregar); ouvir('pagehide', descarregar);

  let enter = null;  // campo onde o Enter acabou de ser apertado
  function clicou(e) {
    if (!e.isTrusted) return;  // el.click() do próprio site: a ação que o causou já foi gravada
    const a = alvo(e); if (!a || !a.closest) return;
    const el = a.closest('a,button,input,select,textarea,label,summary,[role=button],[role=link],[role=tab],[role=menuitem],'
                         + '[role=option],[role=checkbox],[role=radio],[role=switch],[onclick]') || a;
    // Enter num campo: o Chrome "clica" sozinho no botão de enviar. Gravar os dois enviaria o formulário duas vezes.
    if (enter && e.detail === 0 && el.form && el.form === enter.form) return;
    descarregar();
    if (el.tagName === 'LABEL' && el.control) return;  // o Chrome repassa o clique ao campo, e esse é gravado
    if (['SELECT', 'OPTION', 'HTML', 'BODY'].includes(el.tagName) || (el.tagName === 'INPUT' && el.type === 'file')) return;
    if (campo(el)) { if (!el.isContentEditable) envia({acao: 'foco', sel: seletor(el)}); return; }
    const botao = e.button === 1 ? 'middle' : null, teclas = [];
    if (e.ctrlKey) teclas.push('Control'); if (e.metaKey) teclas.push('Meta'); if (e.shiftKey) teclas.push('Shift');
    let js = false;
    if (el.tagName === 'INPUT' && (el.type === 'checkbox' || el.type === 'radio')) {  // escondido atrás do rótulo?
      const r = el.getBoundingClientRect(), c = el.getRootNode().elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      js = !r.width || !r.height || !el.checkVisibility({visibilityProperty: true}) || c !== el;
    }
    envia({acao: 'click', sel: seletor(el, js || botao || teclas.length), js, botao, teclas});
  }
  ouvir('click', clicou);
  ouvir('auxclick', (e) => { if (e.button === 1 && e.target.closest && e.target.closest('a')) clicou(e); });
  ouvir('dblclick', (e) => { if (e.isTrusted && !campo(alvo(e))) envia({acao: 'duplo'}); });
  ouvir('keyup', () => { enter = null; }); ouvir('pointerdown', () => { enter = null; });
  ouvir('keydown', (e) => {
    const el = alvo(e);
    if (e.key !== 'Enter' || e.isComposing || e.repeat || !campo(el)) return;
    const sel = seletor(el);
    if (el.tagName === 'INPUT') {
      enter = el; setTimeout(() => { enter = null; }, 1000);
      descarregar(); if (ultimo.get(el) !== el.value) preencheu(el);
      envia({acao: 'enter', sel});
    } else if (!e.shiftKey) {  // em várias linhas o Enter só é ação se o site o usa para enviar (ex.: chat)
      const ed = editor(el), valor = ler(ed), s = segredo(ed);
      setTimeout(() => {
        if (!e.defaultPrevented) return;
        sujos.delete(ed); ultimo.set(ed, ler(ed));
        envia({acao: 'fill', sel: seletor(ed), modo: '', segredo: s, chave: '', valor: s ? null : valor});
        envia({acao: 'enter', sel: seletor(ed)});
      }, 0);
    }
  });
  if (topo) {
    const doc = (tipo) => envia({acao: 'doc', tipo, url: location.href});
    const nav = performance.getEntriesByType('navigation')[0];
    doc(nav ? nav.type : 'navigate');
    ouvir('pageshow', (e) => { if (e.persisted) doc('back_forward'); });
    // o foco foi para um iframe de outro site, onde este script não enxerga
    ouvir('blur', () => setTimeout(() => {
      const f = document.activeElement;
      if (f && f.tagName === 'IFRAME' && !f.contentDocument) envia({acao: 'fora'});
    }, 0));
  }
})();
""".replace("__ACHAR__", _ACHAR_JS)

_BY = {"id": "By.ID", "name": "By.NAME", "xpath": "By.XPATH", "css selector": "By.CSS_SELECTOR"}
_MUNDO = "vigia_gravador"  # mundo isolado: a página não vê o gravador nem consegue forjar passos
_PELO_USUARIO = ("typed", "address_bar", "auto_bookmark", "generated", "keyword", "keyword_generated")
_VALOR_JS = "(e, v) => { e.value = v; for (const t of ['input', 'change']) e.dispatchEvent(new Event(t, {bubbles: true})); }"
_MULTIPLO = ("(e, vs) => { for (const o of e.options) o.selected = vs.includes(o.value); "
             "for (const t of ['input', 'change']) e.dispatchEvent(new Event(t, {bubbles: true})); }")
_FORA = "# houve uso de um iframe de outro site, que o gravador não enxerga: escreva essa parte à mão"


def _recuar(codigo):
    return "\n".join("    " + l for l in codigo.split("\n"))


class Gravador:
    """Grava as ações feitas em `nav` (aba atual, popups e abas que você abrir) e gera código Python."""

    ESPERA = 0.2  # os avisos do Chrome chegam por várias threads: espera este tanto e trata na ordem em que aconteceram

    def __init__(self, nav, saida=None):
        self.nav, self.saida, self.linhas = nav, saida, []
        self.erro = None            # último erro ao salvar o arquivo
        self._lock = threading.RLock()
        self._cv = threading.Condition()
        self._fila, self._ordem, self._fim = [], itertools.count(), False
        self._abas = {}             # session_id -> nome da variável da aba no script ("nav", "aba2"...)
        self._tabs = []
        self._acao = {}             # variável da aba -> posição em linhas da última ação que ainda não abriu página
        self._hora = {}             # variável da aba -> quando foi essa ação
        self._historico = {}        # variável da aba -> (ids, posição) do histórico
        self._vistas, self._manuais = set(), set()  # abas que já abriram uma página; abertas à mão
        self._segredos = {}         # (site, campo) -> variável de ambiente
        self._foco = None           # clique num campo de texto: só interessa se abrir algo (ex.: um calendário)
        self._alvos = set()
        self._thread = None

    # ---- ligar e desligar -----------------------------------------------------------------------------------
    def iniciar(self, url):
        tab = self.nav.current_tab
        self._alvos = {t.target_id for t in self.nav.tabs}
        self._thread = threading.Thread(target=self._trabalhar, daemon=True, name="vigia-gravador")
        self._thread.start()
        self.nav.on_page(self._aba_nova)
        self.nav._conn.on("Target.targetCreated", self._aba_do_usuario)
        self._add(f"nav.get({self._url(url)})")
        self._ligar(tab, "nav")
        try:
            tab.get(url)
        except TimeoutError:
            pass  # um recurso que nunca termina de carregar não impede de usar a página
        self._historico["nav"] = self._ler_historico(tab)[:2]

    def parar(self):
        """Trata o que ainda está na fila e salva o arquivo."""
        with self._cv:
            self._fim = True
            self._cv.notify_all()
        if self._thread:
            self._thread.join(10)
        self._salvar()

    def gravando(self):
        """Ainda há alguma aba gravada aberta? (fechar a última termina a gravação)"""
        return any(not getattr(t, "fechada", False) for t in self._tabs)

    def _ligar(self, tab, var):
        self._abas[tab.session_id] = var
        self._tabs.append(tab)
        c = tab._conn
        c.on("Runtime.bindingCalled", lambda p: self._recebeu(tab, p), tab.session_id)
        aberto = {}
        c.on("Page.javascriptDialogOpening", lambda p: aberto.update(tipo=p.get("type", "")), tab.session_id)
        c.on("Page.javascriptDialogClosed", lambda p: self._por(tab, dict(p, acao="dialogo", tipo=aberto.get("tipo"))),
             tab.session_id)
        tab._send("Runtime.addBinding", {"name": "vigiaGravador", "executionContextName": _MUNDO})
        tab._send("Runtime.enable")
        tab._send("Page.addScriptToEvaluateOnNewDocument", {"source": _JS, "worldName": _MUNDO, "runImmediately": True})

    def _aba_nova(self, tab, popup=True):
        """Popup ou target=_blank: a última ação da aba que o abriu vira `with nav.expect_page()`."""
        with self._cv:
            if popup and tab.target_id in self._alvos:
                return
            self._alvos.add(tab.target_id)
        with self._lock:
            var = f"aba{len(self._tabs) + 1}"
            self._abas[tab.session_id] = var
            abridor = (tab.opener or self._tabs[0]) if popup else None
            self._por(tab, {"acao": "aba", "abridor": abridor and self._abas.get(abridor.session_id, "nav")})
            self._ligar(tab, var)

    def _aba_do_usuario(self, p):
        """Aba aberta à mão (Ctrl+T): não tem quem a abriu, então o on_page() não avisa."""
        info = p.get("targetInfo", {})
        if info.get("type") != "page" or info.get("openerId"):
            return
        with self._cv:
            if info["targetId"] in self._alvos:
                return
            self._alvos.add(info["targetId"])
        if not self.gravando():
            return  # a última aba gravada fechou: esta é a aba em branco que o Navegador põe no lugar

        def adotar():  # criar a Tab espera respostas: não pode ser na thread que entrega os eventos
            try:
                tab = Tab(self.nav, info["targetId"])
                self.nav.tabs.append(tab)
                self._aba_nova(tab, popup=False)
            except CDPError:
                pass  # a aba fechou antes
        threading.Thread(target=adotar, daemon=True, name="vigia-gravador-aba").start()

    # ---- fila em ordem --------------------------------------------------------------------------------------
    def _recebeu(self, tab, p):
        if p.get("name") == "vigiaGravador":
            self._por(tab, json.loads(p["payload"]))

    def _por(self, tab, o):
        agora = time.time()
        with self._cv:
            heapq.heappush(self._fila, (o.get("t", agora * 1000), o.get("n", 0), next(self._ordem), agora, tab, o))
            self._cv.notify_all()

    def _trabalhar(self):
        while True:
            with self._cv:
                while not self._fila and not self._fim:
                    self._cv.wait()
                if not self._fila:
                    return
                falta = self._fila[0][3] + self.ESPERA - time.time()
                if falta > 0 and not self._fim:
                    self._cv.wait(falta)
                    continue
                t, _, _, _, tab, o = heapq.heappop(self._fila)
            try:
                with self._lock:
                    self._evento(tab, t, o)
                self._salvar()
            except Exception as e:  # noqa: BLE001
                log.warning("gravador: passo ignorado (%s): %s", o.get("acao"), e)

    # ---- eventos -> código ----------------------------------------------------------------------------------
    def _evento(self, tab, t, o):
        var, a, foco = self._abas[tab.session_id], o["acao"], self._foco
        if a == "doc":
            return self._pagina(tab, var, t, o)
        if a == "aba":
            return self._abriu_aba(var, o["abridor"])
        if a == "duplo":  # os dois cliques já foram gravados
            if len(self.linhas) > 1 and self.linhas[-1] == self.linhas[-2] and self.linhas[-1].endswith(".click()"):
                self.linhas.pop()
                duplo = ".double_click()" if ".find_element(" in self.linhas[-1] else ".dblclick()"
                self._passo(var, t, self.linhas.pop()[:-len(".click()")] + duplo)
            return
        self._foco = None
        if a == "dialogo":
            if o["tipo"] in ("alert", "confirm", "prompt"):
                resposta = "dismiss_alert()" if not o.get("result") else \
                    f"accept_alert({o.get('userInput', '')!r})" if o["tipo"] == "prompt" else "accept_alert()"
                self._passo(var, t, f"{var}.wait_alert()\n{var}.{resposta}")
            return
        if a == "fora" or o["sel"]["q"] is None:
            if not (self.linhas and self.linhas[-1] == _FORA):
                self.linhas.append(_FORA)
            return
        el, loc = self._alvo(var, o["sel"])
        if a == "foco":
            self._foco = (var, f"{el}.click()")
        elif a == "fill":
            self._preencher(var, t, el, o)
        elif a == "enter":
            self._passo(var, t, f'{el}.press("Enter")' if loc else f"{el}.send_keys(Keys.ENTER)")
        elif a == "click":
            if foco and foco[0] == var:  # clicou num campo e depois em outra coisa: um calendário, uma lista...
                self._passo(var, t, foco[1])
            args = ([f"button={o['botao']!r}"] if o["botao"] else []) + ([f"modifiers={o['teclas']!r}"] if o["teclas"] else [])
            self._passo(var, t, f'{el}.evaluate("e => e.click()")  # o campo fica escondido atrás do rótulo' if o["js"]
                        else f"{el}.click({', '.join(args)})")
        elif a == "select":
            escolha = f"value={o['valor']!r}" if o["indice"] is None else f"index={o['indice']!r}"
            self._passo(var, t, f"{el}.select_option({escolha})")
        elif a == "multi":
            self._passo(var, t, f"{el}.evaluate({_MULTIPLO!r}, {o['valor']!r})")
        elif a == "upload":
            nomes = ", ".join(repr(n) for n in o["valor"])
            self._passo(var, t, f"{el}.{'set_input_files' if loc else 'upload'}({nomes})  # ajuste os caminhos dos arquivos")

    def _passo(self, var, t, codigo):
        self._acao[var], self._hora[var] = len(self.linhas), t
        self.linhas.append(codigo)

    def _alvo(self, var, sel):
        """Código que acha o elemento e se ele é um localizador (senão é um find_element)."""
        k, v, base = sel["k"], sel["v"], var + "".join(f".frame_locator({q!r})" for q in sel["q"])
        if k == "papel":
            return f"{base}.get_by_role({v!r}, name={sel['nome']!r}, exact=True)", True
        if k == "rotulo":
            return f"{base}.get_by_label({v!r}, exact=True)", True
        if k == "placeholder":
            return f"{base}.get_by_placeholder({v!r}, exact=True)", True
        if not sel["loc"]:
            return f"{base}.find_element({_BY[k]}, {v!r}, timeout=10)", False
        nth = f".nth({sel['i']!r})" if "i" in sel else ""
        return f"{base}.locator({('xpath=' if k == 'xpath' else '') + v!r}){nth}", True

    def _preencher(self, var, t, el, o):
        valor, nota = repr(o["valor"]), ""
        if o["segredo"]:
            tipo = o["segredo"] if o["segredo"] in ("SENHA", "CODIGO", "CARTAO") else "SENHA"
            valor, nota = self._segredo(tipo, (o["host"], o["chave"] or repr(o["sel"]))), "  # valor não gravado"
        inicio = el + (".evaluate(" if o["modo"] == "js" else ".fill(")
        if self.linhas and self.linhas[-1].startswith(inicio):
            self.linhas.pop()  # mesmo campo: guarda só o valor final
        self._passo(var, t, inicio + (f"{_VALOR_JS!r}, " if o["modo"] == "js" else "") + valor + ")" + nota)

    def _segredo(self, tipo, chave):
        if chave not in self._segredos:
            n = sum(1 for v in self._segredos.values() if v.startswith(f"VIGIA_{tipo}")) + 1
            self._segredos[chave] = f"VIGIA_{tipo}" + (f"_{n}" if n > 1 else "")
        return f'os.environ["{self._segredos[chave]}"]'

    def _url(self, url):
        m = re.match(r"(\w+://[^/?#@:]*:)([^/?#]*)(@.*)", url, re.S)  # https://usuario:senha@site
        return f"{m[1]!r} + {self._segredo('SENHA_URL', m[3])} + {m[3]!r}" if m else repr(url)

    def _pagina(self, tab, var, t, o):
        """Abriu outra página nesta aba: foi a última ação, a barra de endereço ou o botão Voltar?"""
        if not o["url"].startswith(("http:", "https:", "file:", "data:")):
            return
        ids, pos, como = self._ler_historico(tab)
        ids0, pos0 = self._historico.get(var, (ids, pos))
        self._historico[var] = ids, pos
        if var not in self._vistas:  # a página com que a aba abriu
            self._vistas.add(var)
            if var in self._manuais:
                self.linhas.append(f"{var}.get({self._url(o['url'])})")
            return
        i = self._acao.get(var)
        if o["tipo"] == "navigate" and como in _PELO_USUARIO:
            self.linhas.append(f"{var}.get({self._url(o['url'])})")
        elif o["tipo"] == "back_forward" and (i is None or t - self._hora[var] > 1000):
            passos = pos - pos0
            self.linhas += [f"{var}.{'back' if passos < 0 else 'forward'}()"] * abs(passos)
        elif i is not None:
            self.linhas[i] = f"with {var}.expect_navigation():\n{_recuar(self.linhas[i])}"
            self.linhas.append(f"{var}.wait_load()")
        self._acao.pop(var, None)

    def _ler_historico(self, tab):
        try:
            h = tab._send("Page.getNavigationHistory", timeout=5)
            return [e["id"] for e in h["entries"]], h["currentIndex"], h["entries"][h["currentIndex"]]["transitionType"]
        except Exception:  # noqa: BLE001  (a aba fechou)
            return [], 0, ""

    def _abriu_aba(self, var, abridor):
        if abridor is None:
            self._manuais.add(var)
            self.linhas.append(f"{var} = nav.new_tab(switch=False)")
            return
        i = self._acao.get(abridor)
        if i is None:
            self.linhas.append("with nav.expect_page() as nova:\n    pass  # abriu sem uma ação sua")
        else:
            self.linhas[i] = f"with nav.expect_page() as nova:\n{_recuar(self.linhas[i])}"
        self.linhas.append(f"{var} = nova.value")

    # ---- arquivo --------------------------------------------------------------------------------------------
    def _add(self, linha):
        with self._lock:
            self.linhas.append(linha)
        self._salvar()

    def codigo(self):
        with self._lock:
            corpo = "\n".join(_recuar(l) for l in self.linhas) or "    pass"
            segredos = list(self._segredos.values())
        if not any(l.lstrip() and not l.lstrip().startswith("#") for l in corpo.split("\n")):
            corpo += "\n    pass"
        aviso = f"# O gravador não escreve senhas. Antes de rodar, defina no ambiente: {', '.join(segredos)}\n" if segredos else ""
        usa = ["os"] if segredos else []
        if not corpo.endswith((".wait_load()", ".back()", ".forward()")) and len(self.linhas) > 1:
            usa.append("time")
            corpo += "\n    time.sleep(1)  # a última ação pode ainda estar falando com o servidor"
        aviso += "".join(f"import {m}\n" for m in usa) + ("\n" if usa else "")
        return ("# Gerado pelo gravador do vigia. Revise antes de usar.\n" + aviso +
                "from vigia import By, Keys, Navegador\n\n"
                "with Navegador() as nav:\n"
                "    nav.implicitly_wait(10)  # cada clique espera o elemento ficar visível\n" + corpo + "\n")

    def _salvar(self):
        if not self.saida:
            return
        with self._lock:
            tmp = self.saida + ".tmp"
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)  # sobra de uma gravação anterior, talvez com outra permissão
                # só para o dono: o script guarda o que foi digitado na página
                with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
                    f.write(self.codigo())
                os.replace(tmp, self.saida)
                self.erro = None
            except OSError as e:  # no Windows, um antivírus ou editor pode segurar o arquivo: a próxima ação tenta de novo
                self.erro = e


def _chrome_completo():
    for n in ("google-chrome", "chrome", "chromium", "chromium-browser", "msedge"):
        p = shutil.which(n)
        if p:
            return p
    from .instalar import binario_instalado
    b = binario_instalado(completo=True)
    if b:
        return b
    for p in _CAMINHOS_COMUNS():
        if os.path.exists(p):
            return p
    raise FileNotFoundError("Chrome completo não encontrado. Instale o Chrome/Edge ou rode "
                            "`python -m vigia.instalar --completo`, ou passe --chrome.")


def _completar_url(url):
    """exemplo.com -> https://exemplo.com (e http:// para um servidor local)."""
    if "://" in url or url.startswith(("about:", "data:", "file:")):
        return url
    return ("http://" if re.match(r"(localhost|127\.|\[::1\])", url) else "https://") + url


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--saida", default="gravado.py")
    ap.add_argument("--chrome", help="Chrome completo (não o headless-shell)")
    a = ap.parse_args()
    pasta = os.path.dirname(os.path.abspath(a.saida))
    if os.path.isdir(a.saida) or not os.path.isdir(pasta):  # antes de abrir o Chrome e perder a gravação
        ap.error(f"não dá para escrever em --saida {a.saida}: " +
                 ("é uma pasta" if os.path.isdir(a.saida) else f"a pasta {pasta} não existe"))
    nav = Navegador(a.chrome or _chrome_completo(), preset="seguro", headless=False)
    g = Gravador(nav, a.saida)
    try:
        if os.path.exists(a.saida):  # um script que você já revisou não se perde
            os.replace(a.saida, a.saida + ".bak")
            print(f"{a.saida} já existia: a versão antiga ficou em {a.saida}.bak")
        g.iniciar(_completar_url(a.url))
        print(f"Gravando em {a.saida}. Use o site na janela; feche a janela ou aperte Ctrl+C para terminar.", flush=True)
        while nav.process.poll() is None and not nav._conn._closed and g.gravando():
            time.sleep(0.3)
    except KeyboardInterrupt:
        pass
    except CDPError as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 1
    finally:
        g.parar()
        try:
            nav.quit()
        except Exception:
            pass
    if g.erro:
        print(f"Não deu para salvar {a.saida} ({g.erro}). O script:\n\n{g.codigo()}", file=sys.stderr)
        return 1
    print(f"\nPronto: {len(g.linhas)} passos salvos em {a.saida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
