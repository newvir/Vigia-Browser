#!/usr/bin/env python3
"""Testes de regressão da 0.6.0, infraestrutura: tests/rodar_todos.py, tests/ultimate/rodar.py e benchmarks/.

- rodar_todos.py acha arquivos novos, encerra o que passa do prazo sem parar o resto e não aceita "passou" sem prova;
- sem o binário do Chrome, para logo e diz o motivo;
- a suíte ultimate não termina com 0 sem ter aprovado nada;
- o benchmark não encerra o navegador de outra pessoa, não fica preso num medidor travado e intercala as bibliotecas;
- os testes longos do benchmark salvam o resultado com --saida sem pasta;
- WebGL: desligado pelo --disable-gpu do Vigia, e volta com --enable-unsafe-swiftshader.

    python tests/test_060_infra.py --chrome CAMINHO_DO_chrome-headless-shell
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, textwrap, time, warnings

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.abspath(os.path.join(AQUI, ".."))
BENCH = os.path.join(RAIZ, "benchmarks")
sys.path[:0] = [RAIZ, BENCH]


class Pulado(Exception):
    """O caso não roda nesta máquina. Não conta como aprovado nem como falha."""


def rodar(*cmd, prazo=120, **kw):
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    env.pop("GITHUB_STEP_SUMMARY", None)  # as execuções falsas daqui não vão para o resumo do CI
    return subprocess.run([sys.executable, *cmd], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=prazo, env=env, **kw)


def precisa_psutil():
    try:
        import psutil  # noqa: F401
    except ImportError:
        raise Pulado("precisa do psutil (pip install psutil)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome")
    a = ap.parse_args()
    if not a.chrome:
        from vigia.navegador import _achar_binario
        a.chrome = _achar_binario(None)
    resultados, pulados = [], []
    tmp = tempfile.mkdtemp(prefix="vigia-infra-")

    def caso(nome, fn):
        t0 = time.monotonic()
        try:
            fn()
            resultados.append((nome, True, ""))
        except Pulado as e:
            pulados.append(nome)
            print(f"PULADO {nome}: {e}", flush=True)
            return
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False, f"{type(e).__name__}: {e}"[:600]))
        print(f"{'ok ' if resultados[-1][1] else 'ERRO'} {nome} ({time.monotonic() - t0:.1f} s) {resultados[-1][2]}",
              flush=True)

    def pasta_de_testes(nome, arquivos):
        """Uma cópia do rodar_todos.py com arquivos de teste de mentira ao lado."""
        d = os.path.join(tmp, nome)
        os.makedirs(d)
        shutil.copy(os.path.join(AQUI, "rodar_todos.py"), d)
        for arq, codigo in arquivos.items():
            with open(os.path.join(d, arq), "w", encoding="utf-8") as f:
                f.write(textwrap.dedent(codigo))
        return d

    def resumo(d):
        with open(os.path.join(d, "s", "resumo.json"), encoding="utf-8") as f:
            return {x["teste"]: x for x in json.load(f)["testes"]}

    # ---- rodar_todos.py ------------------------------------------------------------------------------------
    def acha_e_isola_o_travado():
        # Antes: a lista era fixa, e um arquivo que passava do prazo derrubava a execução inteira, sem resumo.json.
        d = pasta_de_testes("travado", {
            "test_060_a_trava.py": """
                import subprocess, sys, time
                print("caso 1 ok")
                # um neto com a saída herdada, como o Chrome: não pode segurar o corredor nem sobrar
                p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"], start_new_session=True)
                print("neto", p.pid)
                time.sleep(300)
                """,
            "test_060_b_bom.py": "print('PULADO x: motivo do x'); print('3/3 passaram, 1 pulado(s)')",
            "test_060_c_falha.py": "import sys; print('1/2 passaram'); sys.exit(1)"})
        t0 = time.monotonic()
        r = rodar(os.path.join(d, "rodar_todos.py"), "--chrome", a.chrome, "--saida", os.path.join(d, "s"), "--prazo", "6")
        assert r.returncode == 1, (r.returncode, r.stderr[-300:])
        assert time.monotonic() - t0 < 60, "ficou preso no arquivo travado"
        x = resumo(d)
        assert list(x) == ["test_060_a_trava", "test_060_b_bom", "test_060_c_falha"], list(x)
        assert [v["ok"] for v in x.values()] == [False, True, False], x
        assert "prazo" in x["test_060_a_trava"]["erro"], x["test_060_a_trava"]
        assert x["test_060_b_bom"]["pulados"] == ["PULADO x: motivo do x"], x["test_060_b_bom"]
        assert "motivo do x" in r.stdout, r.stdout
        with open(os.path.join(d, "s", "test_060_a_trava.log"), encoding="utf-8") as f:
            log = f.read()
        assert "caso 1 ok" in log, "a saída de antes do prazo se perdeu"
        if os.path.isdir("/proc/self"):
            neto = int(log.split("neto ")[1].split()[0])
            try:
                with open(f"/proc/{neto}/stat") as f:
                    assert f.read().rsplit(")", 1)[1].split()[0] == "Z", "o processo que o teste abriu sobrou"
            except FileNotFoundError:
                pass
    caso("rodar_todos acha test_060_*, encerra o travado e segue com os outros", acha_e_isola_o_travado)

    def nao_aceita_sem_prova():
        # Antes: sair com 0 bastava, mesmo sem rodar caso nenhum ou com "25/26 passaram".
        d = pasta_de_testes("prova", {"test_060_mudo.py": "def test_x():\n    assert False\n",
                                      "test_060_parcial.py": "print('25/26 passaram')",
                                      "test_060_zero.py": "print('0/0 passaram')",
                                      "test_060_certo.py": "print('2/2 passaram')"})
        r = rodar(os.path.join(d, "rodar_todos.py"), "--chrome", a.chrome, "--saida", os.path.join(d, "s"))
        x = {k: v["ok"] for k, v in resumo(d).items()}
        assert r.returncode == 1 and x == {"test_060_certo": True, "test_060_mudo": False, "test_060_parcial": False,
                                           "test_060_zero": False}, (r.returncode, x)
    caso("rodar_todos não aceita como aprovado quem não provou nada", nao_aceita_sem_prova)

    def chrome_completo_so_a_quem_aceita():
        # Os arquivos novos rodam sem cadastro: o corredor tem de ver sozinho quem aceita --chrome-completo.
        base = "import argparse\nap = argparse.ArgumentParser(); ap.add_argument('--chrome')\n"
        d = pasta_de_testes("completo", {
            "test_060_com.py": base + "ap.add_argument('--chrome-completo'); assert ap.parse_args().chrome_completo\n"
                                      "print('1/1 passaram')",
            "test_060_sem.py": base + "ap.parse_args()  # cita \"--chrome-completo\" sem aceitar\nprint('1/1 passaram')"})
        r = rodar(os.path.join(d, "rodar_todos.py"), "--chrome", a.chrome, "--chrome-completo", a.chrome, "--saida",
                  os.path.join(d, "s"))
        assert r.returncode == 0 and len(resumo(d)) == 2, r.stdout
    caso("rodar_todos passa --chrome-completo só a quem aceita", chrome_completo_so_a_quem_aceita)

    def sem_binario():
        # Antes: rodava tudo contra um caminho que não existe, e cada teste falhava com um erro diferente.
        d = pasta_de_testes("binario", {"test_060_certo.py": "print('2/2 passaram')"})
        for cmd in (["--chrome", os.path.join(tmp, "nao-existe")], ["--chrome", "None"],  # "None": vigia.instalar falhou no CI
                    ["--chrome", a.chrome, "--chrome-completo", os.path.join(tmp, "nao-existe")],
                    ["--chrome", a.chrome, "--testes", "test_999"]):
            r = rodar(os.path.join(d, "rodar_todos.py"), *cmd, "--saida", os.path.join(d, "s"))
            assert r.returncode == 2 and "ERRO --" in r.stderr and "Traceback" not in r.stderr, (cmd, r.returncode, r.stderr[-300:])
            assert not os.path.exists(os.path.join(d, "s", "resumo.json")), "rodou testes sem o navegador"
    caso("rodar_todos sem o navegador para logo, com o motivo", sem_binario)

    # ---- tests/ultimate ------------------------------------------------------------------------------------
    def ultimate_sem_teste():
        # Antes: --teste T999 dizia "0 executados" e saía com 0, igual a uma suíte aprovada.
        precisa_psutil()
        r_py = os.path.join(AQUI, "ultimate", "rodar.py")
        for cmd in (["--chrome", a.chrome, "--teste", "T999"], ["--chrome", a.chrome, "--grupo", "Z"],
                    ["--chrome", a.chrome, "--teste", "T001", "--grupo", "E"],
                    ["--chrome", os.path.join(tmp, "nao-existe"), "--teste", "T028"]):
            r = rodar(r_py, *cmd, "--saida", os.path.join(tmp, "u"))
            assert r.returncode == 2, (cmd[2:], r.returncode, r.stdout[-200:])
    caso("a suíte ultimate recusa teste, grupo ou navegador que não existe", ultimate_sem_teste)

    def ultimate_so_inconclusivo():
        # Antes: uma rodada em que nada rodou (falta de RAM) também saía com 0. Aqui a reserva pedida nunca cabe.
        precisa_psutil()
        r = rodar(os.path.join(AQUI, "ultimate", "rodar.py"), "--chrome", a.chrome, "--teste", "T011", "--reserva-mb",
                  "99999999", "--saida", os.path.join(tmp, "u2"))
        assert "1 inconclusivos" in r.stdout and r.returncode == 1, (r.returncode, r.stdout[-300:], r.stderr[-300:])
    caso("a suíte ultimate só com inconclusivos não conta como aprovada", ultimate_so_inconclusivo)

    # ---- benchmarks ----------------------------------------------------------------------------------------
    MEDIDOR = """
        import json, sys, time
        def marca(n): print("MARK " + n, flush=True); sys.stdin.readline()
        marca("parado"); marca("pesada_ini"); marca("pesada_fim")
        print("RESULT " + json.dumps({"navegar_ms": 1, "clicar_ms": 1}), flush=True); marca("fim")
        """

    def medidor(nome, codigo):
        arq = os.path.join(tmp, nome)
        with open(arq, "w", encoding="utf-8") as f:
            f.write(textwrap.dedent(codigo))
        return [sys.executable, arq]

    def nao_mata_o_navegador_dos_outros():
        # Antes: qualquer processo com "chrome" no nome que aparecesse durante a rodada era encerrado, inclusive o
        # navegador do usuário e as abas novas dele.
        precisa_psutil()
        if os.name != "posix":
            raise Pulado("usa um executável de mentira com o nome chrome")
        import run as bench
        falso = os.path.join(tmp, "chrome")
        # Um processo que só se chama chrome. Não é uma cópia do sleep: no Ubuntu 26.04 ele é um programa só para todos
        # os comandos, que escolhe o que fazer pelo nome, e com outro nome sai na hora.
        dorme = {"args": [falso, "-c", "sleep 60; :"], "executable": "/bin/sh"}
        aberto = []
        original = bench._navegadores

        def olhar():  # depois da foto inicial da rodada, "o usuário" abre o navegador dele
            r = original()
            if not aberto:
                aberto.append(subprocess.Popen(**dorme))
            return r
        bench._navegadores = olhar
        try:
            bench.uma_rodada(medidor("ok.py", MEDIDOR), dict(os.environ))
            time.sleep(0.3)
            assert aberto[0].poll() is None, "o benchmark encerrou um navegador que não era dele"
        finally:
            bench._navegadores = original
            for p in aberto:
                p.kill()
                p.wait()
        # a sobra do próprio medidor continua sendo encerrada
        pid_arq = os.path.join(tmp, "pid")
        sobra = (f"import subprocess\np = subprocess.Popen(**{dorme!r}, start_new_session=True, stdout=-3, stderr=-3)\n"
                 f"open({pid_arq!r}, 'w').write(str(p.pid))\n") + textwrap.dedent(MEDIDOR)
        bench.uma_rodada(medidor("sobra.py", sobra), dict(os.environ))
        import psutil
        pid = int(open(pid_arq).read())
        assert not psutil.pid_exists(pid) or psutil.Process(pid).status() == "zombie", "a sobra do medidor ficou aberta"
    caso("o benchmark só encerra os navegadores que ele abriu", nao_mata_o_navegador_dos_outros)

    def medidor_travado():
        # Antes: um medidor travado segurava o run.py para sempre (não havia prazo na leitura da saída dele).
        precisa_psutil()
        cod = textwrap.dedent(f"""
            import sys, time
            sys.path.insert(0, {BENCH!r})
            import run
            t0 = time.monotonic()
            try:
                run.uma_rodada([sys.executable, "-c", "import time; time.sleep(300)"], {{}}, prazo=3)
            except RuntimeError as e:
                print("erro", e, round(time.monotonic() - t0))
            """)
        r = rodar("-c", cod, prazo=60)
        assert "prazo de 3 s" in r.stdout, (r.stdout, r.stderr[-300:])
    caso("o benchmark encerra um medidor travado", medidor_travado)

    def rodadas_intercaladas():
        # Antes: as 10 rodadas de uma biblioteca vinham antes das da seguinte, e a falha de uma não ficava no resultado.
        precisa_psutil()
        import run as bench
        ordem, original = [], bench.uma_rodada

        def falsa(cmd, env, prazo=None):
            ordem.append(cmd)
            if cmd == "c" and ordem.count("c") == 3:
                raise RuntimeError("quebrou")
            return {"parado_mb": 1.0, "clicar_ms": 1.0}
        bench.uma_rodada = falsa
        try:
            brutos, erros = bench.medir_rodadas({n: {"cmd": n} for n in "abc"}, "teste", {}, 3, 1, 10)
        finally:
            bench.uma_rodada = original
        voltas = [ordem[i:i + 3] for i in range(0, 9, 3)]
        assert all(sorted(v) == ["a", "b", "c"] for v in voltas) and len({v[0] for v in voltas[1:]}) == 2, ordem
        assert {k: len(v) for k, v in brutos.items()} == {"a": 3, "b": 3, "c": 1} and erros == {"c": "quebrou"}, (brutos, erros)
    caso("o benchmark intercala as bibliotecas e guarda o erro de quem falhou", rodadas_intercaladas)

    def mede_o_vigia_desta_pasta():
        # Antes: o medidor importava o vigia instalado no Python (outra versão), ou falhava sem nenhum instalado.
        precisa_psutil()
        import types
        import run as bench
        libs, _ = bench.preparar(types.SimpleNamespace(only="vigia,vigia-leve", python=None, node_modules=None, recompilar=False))
        import vigia
        outro = os.path.join(tmp, "outro", "vigia")
        os.makedirs(outro)
        with open(os.path.join(outro, "__init__.py"), "w") as f:
            f.write("")
        for nome, lib in libs.items():
            env = dict(os.environ, **dict({"PYTHONPATH": os.path.dirname(outro)}, **lib.get("env", {})))
            r = subprocess.run([sys.executable, "-c", "import vigia; print(vigia.__file__)"], cwd=tmp, env=env,
                               capture_output=True, text=True, timeout=60)
            assert r.stdout.strip() and os.path.samefile(r.stdout.strip(), vigia.__file__), (nome, r.stdout, r.stderr[-200:])
            assert lib["versao"] == vigia.__version__ and lib["instalacao_mb"] > 0.3, lib
    caso("o benchmark mede o vigia desta pasta, não o instalado", mede_o_vigia_desta_pasta)

    def saida_sem_pasta():
        # Antes: --saida resultado.json (sem pasta) dava FileNotFoundError no fim, depois de horas de teste.
        precisa_psutil()
        r = rodar(os.path.join(BENCH, "estabilidade.py"), "--chrome", a.chrome, "--navegacoes", "4", "--amostra", "2",
                  "--saida", "resultado.json", cwd=tmp, prazo=180)
        assert r.returncode == 0 and os.path.exists(os.path.join(tmp, "resultado.json")), (r.returncode, r.stderr[-300:])
    caso("estabilidade.py --saida sem pasta salva o resultado", saida_sem_pasta)

    def ram_sem_permissao():
        # Antes: sem permissão para ler o PSS (usuário comum e sandbox ligado), o processo contava como 0 MB.
        precisa_psutil()
        import psutil
        import abas, estabilidade, estresse_eventos, estresse_handlers  # noqa: E401

        class SemPSS:
            pid = 1

            def memory_full_info(self):
                raise psutil.AccessDenied(1)

            def memory_info(self):
                return psutil.Process().memory_info()
        for m in (abas, estabilidade, estresse_eventos, estresse_handlers):
            assert m._mem(SemPSS()) > 1, f"{m.__name__}: contou {m._mem(SemPSS())} MB"
    caso("a RAM de um processo sem permissão de PSS não some da soma", ram_sem_permissao)

    # ---- WebGL ---------------------------------------------------------------------------------------------
    def webgl():
        # O test_funcoes dizia que "o headless-shell não tem WebGL" e ignorava a falha. Ele tem: quem tira é a opção
        # --disable-gpu que o Vigia passa.
        from vigia import Navegador
        js = "return !!document.createElement('canvas').getContext('webgl')"
        r = {}
        for nome, extra in (("padrão", []), ("swiftshader", ["--enable-unsafe-swiftshader"])):
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                nav = Navegador(a.chrome, extra_flags=extra)
            try:
                nav.get("data:text/html,<title>x</title>")
                r[nome] = nav.execute_script(js)
                gpu = "--disable-gpu" in nav.flags
            finally:
                nav.quit()
        assert r["swiftshader"] is True and (r["padrão"] or gpu), r
        with open(os.path.join(AQUI, "test_funcoes.py"), encoding="utf-8") as f:
            assert 'f != "webgl"' not in f.read(), "o test_funcoes voltou a esconder a falha do webgl"
    caso("WebGL funciona no mesmo navegador com --enable-unsafe-swiftshader", webgl)

    shutil.rmtree(tmp, ignore_errors=True)
    falhas = [r for r in resultados if not r[1]]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} passaram" + (f", {len(pulados)} pulado(s)" if pulados else ""))
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
