"""Gravador de ações: você usa o site numa janela do Chrome e ele escreve o script Python do vigia.

    python -m vigia.gravar https://exemplo.com --saida meu_script.py
    (ou: vigia-gravar https://exemplo.com)

Feche a janela do Chrome (ou aperte Ctrl+C no terminal) para terminar. O script vai sendo salvo a cada ação.
Precisa do Chrome completo (o headless-shell não abre janela): usa o Chrome/Edge instalado, ou
`python -m vigia.instalar --completo`.
"""
import argparse
import os
import shutil
import threading
import time

from .navegador import Navegador, _CAMINHOS_COMUNS

_JS = r"""
(() => {
  if (window.__slGravando) return; window.__slGravando = true;
  const envia = (o) => { try { window.__sl_grava && window.__sl_grava(o); } catch (e) {} };
  const unico = (sel) => { try { return document.querySelectorAll(sel).length === 1; } catch (e) { return false; } };
  const esc = (s) => CSS.escape(s);
  const texto = (el) => (el.innerText || el.value || '').trim().replace(/\s+/g, ' ');
  function seletor(el) {
    if (el.id && !/\d{3,}|^[0-9]/.test(el.id) && unico('#' + esc(el.id))) return ['id', el.id];
    for (const a of ['data-testid', 'data-test', 'data-qa', 'data-cy']) {
      const v = el.getAttribute(a); if (v && unico(`[${a}="${v}"]`)) return ['css selector', `[${a}="${v}"]`];
    }
    if (el.name && unico(`${el.tagName.toLowerCase()}[name="${el.name}"]`)) return ['name', el.name];
    const al = el.getAttribute('aria-label');
    if (al && unico(`[aria-label="${al}"]`)) return ['css selector', `[aria-label="${al}"]`];
    const tag = el.tagName.toLowerCase(), t = texto(el);
    if ((tag === 'button' || tag === 'a') && t && t.length < 60 && !t.includes("'")) {
      const xp = `//${tag}[normalize-space()='${t}']`;
      if (document.evaluate(`count(${xp})`, document, null, XPathResult.NUMBER_TYPE, null).numberValue === 1) return ['xpath', xp];
    }
    const partes = []; let n = el;
    while (n && n.nodeType === 1 && n !== document.body) {
      let p = n.tagName.toLowerCase();
      if (n.id && unico('#' + esc(n.id))) { partes.unshift('#' + esc(n.id)); break; }
      const irmaos = n.parentElement ? Array.from(n.parentElement.children).filter(x => x.tagName === n.tagName) : [];
      if (irmaos.length > 1) p += `:nth-of-type(${irmaos.indexOf(n) + 1})`;
      partes.unshift(p); n = n.parentElement;
    }
    return ['css selector', partes.join(' > ')];
  }
  const campo = (el) => el && ((el.tagName === 'INPUT' && !['checkbox','radio','button','submit','reset','file','image'].includes(el.type))
                             || el.tagName === 'TEXTAREA' || el.isContentEditable);
  document.addEventListener('click', (e) => {
    const el = e.target.closest('a,button,input,select,textarea,label,[role=button],[onclick]') || e.target;
    if (campo(el) || el.tagName === 'SELECT' || el.tagName === 'OPTION' || (el.tagName === 'INPUT' && el.type === 'file')) return;
    envia({acao: 'click', sel: seletor(el)});
  }, true);
  document.addEventListener('change', (e) => {
    const el = e.target;
    if (el.tagName === 'SELECT') envia({acao: 'select', sel: seletor(el), valor: el.value});
    else if (el.tagName === 'INPUT' && el.type === 'file') envia({acao: 'upload', sel: seletor(el), valor: Array.from(el.files).map(f => f.name)});
    else if (campo(el)) envia({acao: 'fill', sel: seletor(el), valor: el.isContentEditable ? el.innerText : el.value});
  }, true);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && campo(e.target) && e.target.tagName !== 'TEXTAREA')
      envia({acao: 'enter', sel: seletor(e.target), valor: e.target.value});
  }, true);
})();
"""

_BY = {"id": "By.ID", "name": "By.NAME", "xpath": "By.XPATH", "css selector": "By.CSS_SELECTOR"}


class Gravador:
    """Grava as ações feitas na aba atual de `nav` e gera código Python."""

    def __init__(self, nav, saida=None):
        self.nav, self.saida, self.linhas, self._ultimo = nav, saida, [], None
        self._lock = threading.Lock()
        self._navegou = False
        self._valores = {}  # último valor gravado de cada campo (o 'change' repete ao sair do campo)

    def iniciar(self, url):
        tab = self.nav.current_tab
        tab.expose_function("__sl_grava", self._evento)
        tab.add_init_script(_JS)
        tab._conn.on("Page.frameNavigated", self._nav_evento, tab.session_id)
        tab.get(url)
        tab.execute_script(_JS)
        self._add(f"nav.get({url!r})")

    def _nav_evento(self, p):
        if not p["frame"].get("parentId") and self.linhas:
            self._navegou = True

    def _el(self, sel):
        return f"nav.find_element({_BY[sel[0]]}, {sel[1]!r}, timeout=10)"

    def _evento(self, o):
        a, sel = o["acao"], o["sel"]
        with self._lock:
            if self._navegou:  # a ação anterior abriu outra página
                self._navegou = False
                if self.linhas and not self.linhas[-1].startswith("nav.wait_load"):
                    self.linhas.append("nav.wait_load()")
            if a == "fill" and self._valores.get(tuple(sel)) == o["valor"]:
                return True
            if a in ("fill", "enter"):
                self._valores[tuple(sel)] = o["valor"]
            if a == "fill":
                linha = f"{self._el(sel)}.fill({o['valor']!r})"
                if self.linhas and self.linhas[-1].startswith(self._el(sel) + ".fill("):
                    self.linhas[-1] = linha  # mesmo campo: guarda só o valor final
                else:
                    self.linhas.append(linha)
            elif a == "enter":
                fill = f"{self._el(sel)}.fill({o['valor']!r})"
                if not (self.linhas and self.linhas[-1] == fill):
                    if self.linhas and self.linhas[-1].startswith(self._el(sel) + ".fill("):
                        self.linhas[-1] = fill
                    else:
                        self.linhas.append(fill)
                self.linhas.append(f"{self._el(sel)}.send_keys(Keys.ENTER)")
            elif a == "click":
                self.linhas.append(f"{self._el(sel)}.click()")
            elif a == "select":
                self.linhas.append(f"{self._el(sel)}.select_option(value={o['valor']!r})")
            elif a == "upload":
                nomes = ", ".join(repr(n) for n in o["valor"])
                self.linhas.append(f"{self._el(sel)}.upload({nomes})  # ajuste os caminhos dos arquivos")
            self._salvar()
        return True

    def _add(self, linha):
        with self._lock:
            self.linhas.append(linha)
            self._salvar()

    def codigo(self):
        corpo = "\n".join("    " + l for l in self.linhas) or "    pass"
        return ("# Gerado pelo gravador do vigia. Revise antes de usar.\n"
                "from vigia import By, Keys, Navegador\n\n"
                "with Navegador() as nav:\n" + corpo + "\n")

    def _salvar(self):
        if self.saida:
            tmp = self.saida + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(self.codigo())
            os.replace(tmp, self.saida)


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


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url")
    ap.add_argument("--saida", default="gravado.py")
    ap.add_argument("--chrome", help="Chrome completo (não o headless-shell)")
    a = ap.parse_args()
    nav = Navegador(a.chrome or _chrome_completo(), preset="seguro", headless=False)
    g = Gravador(nav, a.saida)
    g.iniciar(a.url)
    print(f"Gravando em {a.saida}. Use o site na janela; feche a janela ou aperte Ctrl+C para terminar.")
    try:
        while nav.process.poll() is None and not nav._conn._closed:
            time.sleep(0.3)
    except KeyboardInterrupt:
        pass
    try:
        nav.quit()
    except Exception:
        pass
    g._salvar()
    print(f"\nPronto: {len(g.linhas)} passos salvos em {a.saida}")


if __name__ == "__main__":
    main()
