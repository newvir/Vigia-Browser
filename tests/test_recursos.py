#!/usr/bin/env python3
"""Testes dos recursos que vieram de Puppeteer/Playwright/Selenium (versão 0.2).

    python tests/test_recursos.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, base64, http.server, json, os, re, shutil, subprocess, sys, tempfile, threading, time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from vigia import By, Navegador  # noqa: E402

PAGINA = """<!doctype html><html><head><meta charset=utf-8><title>Recursos</title>
<style>#hv:hover{color:rgb(255,0,0)} .caixa{width:80px;height:60px;border:1px solid #000;display:inline-block;margin:10px}</style>
</head><body>
<div id=origem class=caixa draggable=true>arraste</div><div id=destino class=caixa>solte aqui</div>
<div id=bloco class=caixa style="position:absolute;left:300px;top:20px;background:#ccc">bloco</div>
<input type=file id=arq multiple><p id=arq_info></p>
<select id=sel><option value=a>Alfa</option><option value=b>Beta</option><option value=c>Gama</option></select>
<p id=hv>passe o mouse</p>
<button id=dbl>duplo</button><button id=ctx>direito</button>
<input id=txt value="texto antigo">
<div id=host></div>
<div style="height:3000px"></div><p id=fundo>fim</p>
<script>
const o=document.getElementById('origem'), d=document.getElementById('destino');
o.addEventListener('dragstart',e=>e.dataTransfer.setData('text/plain','dados-arrastados'));
d.addEventListener('dragover',e=>e.preventDefault());
d.addEventListener('drop',e=>{e.preventDefault();d.textContent='soltou:'+e.dataTransfer.getData('text/plain')});
// arrasto "na mão" (mousedown/move/up), como em listas ordenáveis e sliders
const b=document.getElementById('bloco');let pega=null;
b.addEventListener('mousedown',e=>{pega=[e.clientX-b.offsetLeft,e.clientY-b.offsetTop]});
document.addEventListener('mousemove',e=>{if(pega){b.style.left=(e.clientX-pega[0])+'px';b.style.top=(e.clientY-pega[1])+'px'}});
document.addEventListener('mouseup',()=>{pega=null});
document.getElementById('arq').addEventListener('change',async e=>{
  const fs=Array.from(e.target.files);const t=await Promise.all(fs.map(f=>f.text()));
  document.getElementById('arq_info').textContent=fs.map((f,i)=>f.name+'='+t[i]).join(';')});
document.getElementById('dbl').addEventListener('dblclick',e=>e.target.textContent='duplo ok');
document.getElementById('ctx').addEventListener('contextmenu',e=>{e.preventDefault();e.target.textContent='direito ok'});
const sh=document.getElementById('host').attachShadow({mode:'open'});sh.innerHTML='<span class=dentro>no shadow</span>';
console.log('ola', 42);
setTimeout(()=>{throw new Error('erro de proposito')},10);
</script></body></html>"""


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _s(self, b, t="text/html", code=200, extra=None):
        if isinstance(b, str): b = b.encode()
        self.send_response(code); self.send_header("Content-Type", t)
        for k, v in (extra or {}).items(): self.send_header(k, v)
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path.startswith("http://"):  # pedido feito através do proxy
            if self.headers.get("Proxy-Authorization") != "Basic " + base64.b64encode(b"pu:ps").decode():
                return self._s("precisa de senha", code=407, extra={"Proxy-Authenticate": 'Basic realm="p"'})
            return self._s("<title>via proxy</title>passou pelo proxy")
        p, _, q = self.path.partition("?")
        if p == "/pag": return self._s(PAGINA)
        if p == "/eco": return self._s(json.dumps(dict(self.headers)), "application/json")
        if p == "/api": return self._s('{"real":true}', "application/json")
        if p == "/lento": time.sleep(int(q or 300) / 1000); return self._s("ok", "text/plain")
        if p == "/rede": return self._s("<title>rede</title><script>for(let i=0;i<4;i++)fetch('/lento?'+(200+i*100))</script>")
        if p == "/privado":
            if self.headers.get("Authorization") != "Basic " + base64.b64encode(b"ana:123").decode():
                return self._s("negado", code=401, extra={"WWW-Authenticate": 'Basic realm="x"'})
            return self._s("<title>logado</title>entrou")
        if p == "/download": return self._s("x,y\n", "text/csv", extra={"Content-Disposition": "attachment; filename=dados.csv"})
        if p == "/cookie": return self._s("<title>c</title>", extra={"Set-Cookie": "fica=sim; Max-Age=3600; Path=/"})
        if p == "/ir": return self._s("<title>ir</title><script>setTimeout(()=>location.href='/destino?x=1',200)</script>")
        if p == "/destino": return self._s("<title>destino</title>")
        self._s("", code=404)


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--chrome")
    a = ap.parse_args()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    porta = srv.server_address[1]
    base = f"http://127.0.0.1:{porta}"
    tmp = tempfile.mkdtemp()
    res = {}

    def t(nome, fn):
        t0 = time.perf_counter()
        try:
            ok = bool(fn()); err = ""
        except Exception as e:
            ok, err = False, f"{type(e).__name__}: {str(e).splitlines()[0][:150]}"
        res[nome] = ok
        print(f"{'OK   ' if ok else 'FALHA'} {nome:26} {(time.perf_counter()-t0)*1000:7.1f} ms {err}", flush=True)

    with Navegador(a.chrome, pasta_download=os.path.join(tmp, "dl")) as n:
        n.capture_console()
        n.get(base + "/pag")
        E = lambda i: n.find_element(By.ID, i)
        t("arrastar_html5", lambda: (E("origem").drag_to(E("destino")), E("destino").text == "soltou:dados-arrastados")[1])
        def arrastar_mao():
            antes = E("bloco").rect["x"]; E("bloco").drag_to(E("sel")); return abs(E("bloco").rect["x"] - antes) > 50
        t("arrastar_mouse", arrastar_mao)
        def upload():
            f1, f2 = os.path.join(tmp, "a.txt"), os.path.join(tmp, "b.txt")
            open(f1, "w").write("um"); open(f2, "w").write("dois")
            E("arq").upload(f1, f2); time.sleep(0.2)
            ok1 = E("arq_info").text == "a.txt=um;b.txt=dois"
            E("arq").send_keys(f1); time.sleep(0.2)  # jeito do Selenium
            return ok1 and E("arq_info").text == "a.txt=um"
        t("upload_arquivo", upload)
        t("select_opcao", lambda: (E("sel").select_option(text="Beta"), E("sel").selected_options)[1] == ["Beta"]
          and (E("sel").select_option(value="c"), E("sel").selected_options)[1] == ["Gama"])
        t("hover", lambda: (E("hv").hover(), E("hv").value_of_css_property("color") == "rgb(255, 0, 0)")[1])
        t("duplo_clique", lambda: (E("dbl").double_click(), E("dbl").text == "duplo ok")[1])
        t("clique_direito", lambda: (E("ctx").context_click(), E("ctx").text == "direito ok")[1])
        def atalho():
            E("txt").click(); n.keyboard.press("Control+A"); n.keyboard.type("novo")
            return E("txt").get_attribute("value") == "novo"
        t("atalho_ctrl_a", atalho)
        t("shadow_dom", lambda: E("host").shadow_root.find_element(By.CSS_SELECTOR, ".dentro").text == "no shadow")
        t("rolar_roda_mouse", lambda: (n.mouse.wheel(dy=800), time.sleep(0.3), n.execute_script("return scrollY") > 0)[2])
        t("posicao_tamanho", lambda: E("origem").size["width"] > 70 and "x" in E("origem").location)
        t("console_log", lambda: any(l["text"] == "ola 42" for l in n.console_logs))
        t("erros_da_pagina", lambda: any("erro de proposito" in e for e in n.page_errors))
        # rede
        def route_mock():
            n.route("*/api", lambda r: r.fulfill(body='{"falso":true}', content_type="application/json"))
            v = n.execute_async_script("fetch('/api').then(r=>r.json()).then(arguments[0])")
            n.unroute("*/api"); return v == {"falso": True}
        t("interceptar_responder", route_mock)
        def route_abort():
            n.route(re.compile(r"/api$"), lambda r: r.abort())
            v = n.execute_async_script("fetch('/api').then(()=>arguments[0]('foi')).catch(()=>arguments[0]('bloqueado'))")
            n.unroute(); return v == "bloqueado"
        t("interceptar_bloquear", route_abort)
        def route_muda_header():
            n.route("*/eco", lambda r: r.continue_(headers=dict(r.headers, **{"X-Teste": "123"})))
            v = n.execute_async_script("fetch('/eco').then(r=>r.json()).then(arguments[0])")
            n.unroute(); return v.get("X-Teste") == "123"
        t("interceptar_mudar_header", route_muda_header)
        def ouvir():
            reqs, resps = [], []
            n.on_request(lambda r: reqs.append(r["url"])); n.on_response(lambda r: resps.append(r))
            n.execute_async_script("fetch('/api').then(()=>arguments[0]())"); time.sleep(0.2)
            r = next(r for r in resps if r["url"].endswith("/api"))
            return any(u.endswith("/api") for u in reqs) and r["status"] == 200 and n.response_body(r["request_id"]) == b'{"real":true}'
        t("ouvir_requisicoes", ouvir)
        t("headers_extras", lambda: (n.set_extra_headers({"X-Meu": "abc"}),
                                     n.execute_async_script("fetch('/eco').then(r=>r.json()).then(arguments[0])").get("X-Meu") == "abc")[1])
        n.set_extra_headers({})
        t("login_http_basic", lambda: (n.authenticate("ana", "123"), n.get(base + "/privado"), n.title == "logado")[2])
        def offline():
            n.set_offline(True)
            v = n.execute_async_script("fetch('/api').then(()=>arguments[0]('on')).catch(()=>arguments[0]('off'))")
            n.set_offline(False); return v == "off"
        t("modo_offline", offline)
        def lento():
            n.throttle(latencia_ms=400); t0 = time.perf_counter()
            n.execute_async_script("fetch('/api?'+Math.random()).then(()=>arguments[0]())")
            dt = time.perf_counter() - t0; n.throttle(); return dt > 0.35
        t("internet_lenta", lento)
        def rede_parada():
            n.get(base + "/rede"); t0 = time.perf_counter(); n.wait_for_network_idle(300, timeout=10)
            return time.perf_counter() - t0 > 0.3
        t("esperar_rede_parada", rede_parada)
        t("esperar_url", lambda: (n.get(base + "/ir"), n.wait_for_url("*/destino*", timeout=5).endswith("x=1"))[1])
        t("esperar_funcao", lambda: n.wait_for_function("document.title==='destino' && 7", timeout=2) == 7)
        # emulação
        t("viewport_e_celular", lambda: (n.emulate_device("iPhone 13"), n.execute_script("return [screen.width, navigator.userAgent.includes('iPhone')]") == [390, True])[1])
        n.set_viewport(1366, 768); n.set_user_agent(n.execute_script("return navigator.userAgent").replace("iPhone", "X"))
        t("geolocalizacao", lambda: (n.set_geolocation(-23.55, -46.63), n.execute_async_script(
            "navigator.geolocation.getCurrentPosition(p=>arguments[0]([p.coords.latitude,p.coords.longitude]),e=>arguments[0](e.message))") == [-23.55, -46.63])[1])
        t("fuso_horario", lambda: (n.set_timezone("Asia/Tokyo"), n.execute_script("return Intl.DateTimeFormat().resolvedOptions().timeZone") == "Asia/Tokyo")[1])
        t("idioma", lambda: (n.set_locale("pt-BR"), n.get(base + "/eco"), n.execute_script("return navigator.language") == "pt-BR"
                             and "pt-BR" in n.execute_script("return document.body.innerText"))[2])
        t("modo_escuro", lambda: (n.emulate_media(color_scheme="dark"), n.execute_script("return matchMedia('(prefers-color-scheme: dark)').matches"))[1])
        t("script_inicial", lambda: (n.add_init_script("window.__antes = 'sim'"), n.get(base + "/destino"), n.execute_script("return window.__antes") == "sim")[2])
        t("expor_funcao_python", lambda: (n.expose_function("soma", lambda x, y: x + y),
                                          n.execute_async_script("soma(2,3).then(arguments[0])") == 5)[1])
        def download():
            n.get(base + "/pag")
            n.execute_script("location.href='/download'"); p = n.wait_download(10)
            return os.path.basename(p) == "dados.csv" and open(p).read() == "x,y\n"
        t("esperar_download", download)
        t("apagar_cookie", lambda: (n.get(base + "/cookie"), n.delete_cookie("fica"), n.get_cookie("fica") is None)[2])
        def anonima():
            n.get(base + "/cookie"); principal = n.current_tab
            aba = n.new_incognito_tab(base + "/destino")
            sem = n.get_cookie("fica") is None
            n.close_tab(aba); n.switch_to_tab(principal); return sem and n.get_cookie("fica") is not None
        t("aba_anonima", anonima)
        def espera_implicita():
            n.get(base + "/destino")
            n.execute_script("setTimeout(()=>{const b=document.createElement('button');b.id='tarde';b.onclick=()=>b.textContent='ok';document.body.append(b)},300)")
            n.implicitly_wait(3); n.find_element(By.ID, "tarde").click(); n.implicitly_wait(0)
            return n.find_element(By.ID, "tarde").text == "ok"
        t("espera_implicita", espera_implicita)
        t("metricas", lambda: n.metrics().get("Nodes", 0) > 0)
        t("acessibilidade", lambda: (n.get(base + "/pag"), any(x["role"] == "button" and x["name"] == "duplo" for x in n.accessibility_tree()))[1])
        def gravar():
            pasta = os.path.join(tmp, "video"); n.start_screencast(pasta)
            n.execute_script("let i=0;window.__an=setInterval(()=>document.body.style.background=(i++%2)?'#fff':'#f00',50)")
            time.sleep(1); q = n.stop_screencast(); n.execute_script("clearInterval(window.__an)")
            return q > 3 and len(os.listdir(pasta)) == q
        t("gravar_tela", gravar)
        def trace():
            n.start_tracing(); n.get(base + "/pag"); arq = n.stop_tracing(os.path.join(tmp, "trace.json"))
            return os.path.getsize(arq) > 1000 and "traceEvents" in open(arq).read(200)
        t("trace_desempenho", trace)
        n.get(base + "/cookie"); n.execute_script("localStorage.setItem('tok','abc')")
        estado = os.path.join(tmp, "sessao.json"); n.save_storage_state(estado)

    def sessao():
        with Navegador(a.chrome) as n2:
            n2.load_storage_state(estado); n2.get(base + "/destino")
            return n2.get_cookie("fica")["value"] == "sim" and n2.execute_script("return localStorage.getItem('tok')") == "abc"
    t("salvar_carregar_sessao", sessao)

    def perfil():
        pasta = os.path.join(tmp, "perfil")
        with Navegador(a.chrome, perfil=pasta) as n3:
            n3.get(base + "/cookie")
        time.sleep(0.5)
        with Navegador(a.chrome, perfil=pasta) as n3:
            n3.get(base + "/destino"); return (n3.get_cookie("fica") or {}).get("value") == "sim"
    t("perfil_persistente", perfil)

    def proxy():
        with Navegador(a.chrome, proxy=f"http://pu:ps@127.0.0.1:{porta}") as n4:
            n4.get("http://site-de-teste.exemplo/"); return n4.title == "via proxy"
    t("proxy_com_senha", proxy)

    def conectar():
        udd = os.path.join(tmp, "ext")
        p = subprocess.Popen([a.chrome or shutil.which("chrome-headless-shell"), "--no-sandbox", "--remote-debugging-port=0",  # o Chrome escolhe uma livre
                              f"--user-data-dir={udd}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            arq, linhas = os.path.join(udd, "DevToolsActivePort"), []
            for _ in range(600):  # até 30 s: numa máquina carregada o Chrome demora a abrir
                if os.path.exists(arq) and len(linhas := open(arq).read().split("\n")) >= 2: break
                time.sleep(0.05)
            n5 = Navegador.conectar(f"http://127.0.0.1:{linhas[0]}"); n5.get(base + "/destino"); ok = n5.title == "destino"; n5.quit()
            return ok and p.poll() is None
        finally:
            p.terminate(); p.wait(15)
    t("conectar_chrome_aberto", conectar)

    falhas = [k for k, v in res.items() if not v]
    print(f"\n{len(res) - len(falhas)}/{len(res)} passaram. Falhas: {falhas or 'nenhuma'}")
    srv.shutdown(); shutil.rmtree(tmp, ignore_errors=True)
    return falhas


if __name__ == "__main__":
    sys.exit(1 if main() else 0)
