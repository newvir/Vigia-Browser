#!/usr/bin/env python3
"""Testes de regressão da 0.5.2: popup que abre e fecha na hora não deixa ouvintes, credenciais não voltam numa
cadeia A → B → A, comando em aba caída falha na hora, execute_async_script aceita prazo acima de 30 s, downloads do
Chrome com o mesmo nome não se sobrescrevem e quit() só volta depois que os processos do Chrome terminam.

    python tests/test_regressao_052.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, os, shutil, sys, tempfile, time, urllib.parse, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(AQUI, ".."))
sys.path.insert(0, os.path.join(AQUI, "ultimate"))
from fixtures.servidor import Servidor  # noqa: E402
from vigia import CDPError, Navegador  # noqa: E402

warnings.simplefilter("ignore", RuntimeWarning)  # aviso de root sem sandbox no contêiner


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    sa, sb = Servidor(), Servidor()
    burl = sb.url.replace("127.0.0.1", "localhost")
    resultados = []

    def caso(nome, fn):
        t0 = time.monotonic()
        try:
            fn()
            resultados.append((nome, True, ""))
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False, f"{type(e).__name__}: {e}"))
        print(f"{'ok ' if resultados[-1][1] else 'ERRO'} {nome} ({time.monotonic() - t0:.1f} s) {resultados[-1][2]}")

    nav = Navegador(binario=a.chrome)

    def popup_instantaneo():
        nav.get(sa.url + "/normal")
        for _ in range(5):  # aquece
            nav.execute_script("const w = window.open('about:blank', '_blank'); w.close()")
        time.sleep(1)
        antes = len(nav._conn._listeners)
        for _ in range(30):
            nav.execute_script("const w = window.open('about:blank', '_blank'); w.close()")
        fim = time.monotonic() + 15  # numa máquina lenta (CI) os avisos de aba fechada demoram mais
        while (len(nav._conn._listeners) - antes > 2 or len(nav.tabs) > 1) and time.monotonic() < fim:
            time.sleep(0.1)
        depois = len(nav._conn._listeners)
        assert depois - antes <= 2, f"ouvintes {antes} → {depois}"
        assert len(nav.tabs) == 1, f"{len(nav.tabs)} abas na lista"

    def credenciais_nao_voltam():
        sa.zerar()
        volta = urllib.parse.quote(sa.url + "/echo?voltou=1")
        nav.http.get(sa.url + "/redirect?n=1&to=" + urllib.parse.quote(sb.url + "/redirect?n=1&to=" + volta),
                     headers={"Authorization": "Bearer S", "Cookie": "sid=S"})
        fim = [p for p in sa.pedidos if p["caminho"].startswith("/echo?voltou=1")][0]["headers"]
        assert "authorization" not in fim and fim.get("cookie") != "sid=S", fim

    def cookies_do_navegador_por_host():
        nav.get(burl + "/set-cookie?de_b=1")
        nav.get(sa.url + "/set-cookie?de_a=1")
        sb.zerar()
        nav.http.get(sa.url + "/redirect?n=1&to=" + urllib.parse.quote(burl + "/echo"))
        c = [p for p in sb.pedidos if p["caminho"] == "/echo"][0]["headers"].get("cookie")
        assert c == "de_b=1", c

    def aba_caida_falha_na_hora():
        aba = nav.new_tab(sa.url + "/normal")
        try:
            nav._conn.send_async("Page.crash", None, aba.session_id)
        except CDPError:
            pass
        fim = time.monotonic() + 30
        while not aba._caiu and time.monotonic() < fim:
            time.sleep(0.05)
        t0 = time.monotonic()
        try:
            aba.execute_script("return 1")
            raise AssertionError("o comando não falhou")
        except CDPError as e:
            assert "caiu" in str(e), e
        assert time.monotonic() - t0 < 2, time.monotonic() - t0
        aba.get(sa.url + "/normal")
        assert aba.execute_script("return 1 + 1") == 2
        nav.close_tab(aba)

    def async_script_longo():
        t0 = time.monotonic()
        r = nav.execute_async_script("setTimeout(() => arguments[0]('fim'), 32000)", timeout=45)
        assert r == "fim" and time.monotonic() - t0 > 31, r

    def downloads_mesmo_nome():
        pasta = tempfile.mkdtemp(prefix="vigia-dl-")
        try:
            nav.set_download_dir(pasta)
            nav.get(sa.url + "/normal")
            caminhos = []
            for i in range(3):
                nav.execute_script("const a = document.createElement('a'); a.href = '/download/mesmo.bin?mb=1&i=' + arguments[0];"
                                   "a.download = ''; document.body.append(a); a.click();", i)
                caminhos.append(nav.wait_download(timeout=30))
            nomes = sorted(os.path.basename(c) for c in caminhos)
            assert nomes == ["mesmo (1).bin", "mesmo (2).bin", "mesmo.bin"], nomes
            assert all(os.path.getsize(c) == 2**20 for c in caminhos)
            assert sorted(os.listdir(pasta)) == nomes, os.listdir(pasta)  # nada com nome de guid sobrando
        finally:
            shutil.rmtree(pasta, ignore_errors=True)

    def arvore_acessibilidade_completa():
        # O Chrome às vezes devolve só a raiz logo depois de carregar; o Vigia pede de novo.
        aba = nav.current_tab
        original, chamadas = aba._send, []

        def falso(metodo, params=None, timeout=None):
            r = original(metodo, params, timeout)
            if metodo == "Accessibility.getFullAXTree":
                chamadas.append(1)
                if len(chamadas) == 1:
                    return {"nodes": r["nodes"][:1]}
            return r
        nav.get(sa.url + "/pagina/contador")
        aba._send = falso
        try:
            nomes = [x["name"] for x in nav.accessibility_tree()]
        finally:
            del aba._send
        assert "Somar" in nomes and len(chamadas) == 2, (nomes, len(chamadas))

    caso("árvore de acessibilidade não volta só com a raiz", arvore_acessibilidade_completa)
    caso("popup que abre e fecha na hora não deixa ouvintes nem aba", popup_instantaneo)

    def popups_fechados_de_varios_jeitos():
        # Se a aba fechava enquanto o Vigia a preparava, os comandos dela esperavam 30 s e os ouvintes ficavam presos.
        nav.get(sa.url + "/pagina/popup")
        vivos = lambda: {t.session_id for t in nav.tabs}  # noqa: E731
        for i in range(300):
            modo = i % 4
            if modo == 0:
                nav.execute_script("const w = window.open('about:blank', '_blank'); w.close()")
                continue
            with nav.expect_page(timeout=10) as info:
                nav.execute_script("window.open('/normal', '_blank')")
            p = info.value
            if modo == 1:
                p.execute_script("window.close()")
            elif modo == 2:
                nav.cdp_browser("Target.closeTarget", {"targetId": p.target_id})
            else:
                nav.close_tab(p)
        fim = time.monotonic() + 20
        orfas = {1}
        while orfas and time.monotonic() < fim:
            time.sleep(0.2)
            orfas = {s for m, s, cb in nav._conn._listeners if s and s not in vivos()}
        assert not orfas and len(nav.tabs) == 1, (len(orfas), len(nav.tabs))

    caso("300 popups fechados de vários jeitos não deixam ouvintes", popups_fechados_de_varios_jeitos)
    caso("credenciais não voltam numa cadeia A → B → A", credenciais_nao_voltam)
    caso("no destino vão só os cookies do navegador para aquele host", cookies_do_navegador_por_host)
    caso("comando em aba caída falha na hora e get() recupera", aba_caida_falha_na_hora)
    caso("execute_async_script com prazo acima de 30 s", async_script_longo)
    caso("downloads do Chrome com o mesmo nome não se sobrescrevem", downloads_mesmo_nome)

    pid = nav.process.pid if getattr(nav, "process", None) else None
    nav.quit()
    if os.name == "posix" and pid and sys.platform.startswith("linux"):
        from vigia.navegador import _membros_vivos
        caso("quit() volta só depois que os processos do Chrome terminam",
             lambda: (lambda v: None if not v else (_ for _ in ()).throw(AssertionError(f"vivos: {v}")))(_membros_vivos(pid)))
    sa.fechar()
    sb.fechar()
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
