#!/usr/bin/env python3
"""Roda todos os testes funcionais e de regressão e guarda a saída de cada um, para virar evidência (o CI sobe a pasta
como artefato em cada sistema e versão do Python).

    python tests/rodar_todos.py --chrome SHELL --chrome-completo CHROME --saida ci-logs
    python tests/rodar_todos.py --chrome SHELL --testes test_050,test_060_infra

Roda todo tests/test_*.py que existir: um arquivo novo entra sozinho. Cada arquivo tem --prazo segundos; quem passa do
prazo é encerrado (com o Chrome que abriu) e conta como falha, e os outros continuam.

Grava SAIDA/NOME.log com a saída completa de cada teste e SAIDA/resumo.json com sistema, Python, Chrome, código de
saída e a linha de resultado de cada um. Termina com 1 se algum teste falhar e com 2 se não der para começar (por
exemplo, sem o binário do Chrome). Um arquivo só passa se sair com 0 E disser que todos os casos passaram: sem linha de
resultado, com 0 casos ou com "25/26" ele conta como falha. Caso pulado aparece à parte, com o motivo.
"""
import argparse
import ast
import glob
import json
import os
import platform
import re
import shutil
import signal
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
# Só a ordem dos mais antigos; os que não estão aqui (test_060_* e os próximos) entram depois, em ordem alfabética.
ORDEM = ["test_funcoes", "test_recursos", "test_regressao_041", "test_regressao_042", "test_regressao_043",
         "test_regressao_044", "test_regressao_045", "test_regressao_046", "test_050", "test_regressao_051",
         "test_regressao_052", "test_regressao_053", "test_regressao_054", "test_v03"]
PYTEST = "test_com_pytest"  # este é do pytest, não um script
MARCA = "VIGIA_RODAR_TODOS"  # o Chrome que um teste abre herda a variável: é por ela que as sobras são achadas


def descobrir():
    nomes = {os.path.splitext(os.path.basename(x))[0] for x in glob.glob(os.path.join(AQUI, "test_*.py"))} - {PYTEST}
    return [t for t in ORDEM if t in nomes] + sorted(nomes - set(ORDEM))


def aceita_opcao(arq, opcao):
    """O arquivo declara a opção com add_argument()? Lê o código, porque citar o nome num texto não conta."""
    with open(arq, encoding="utf-8") as f:
        try:
            arvore = ast.parse(f.read())
        except SyntaxError:
            return False  # o erro aparece no log, quando o arquivo rodar
    return any(isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "add_argument"
               and any(isinstance(x, ast.Constant) and x.value == opcao for x in n.args) for n in ast.walk(arvore))


def conferir_binario(caminho, opcao):
    """Devolve (versão ou None, erro ou None)."""
    if not (os.path.isfile(caminho) or shutil.which(caminho)):
        return None, f"{opcao}: não achei o navegador em {caminho!r}. Rode `python -m vigia.instalar`."
    try:
        return subprocess.run([caminho, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=30).stdout.strip() or None, None
    except subprocess.TimeoutExpired:  # o Chrome completo no Windows não responde a --version
        return None, None
    except OSError as e:
        return None, f"{opcao}: {caminho!r} não roda: {e}"


def _sobras(valor):
    """PIDs ainda vivos que herdaram a marca deste teste (só Linux; o Chrome roda em outro grupo de processos)."""
    alvo, pids = f"{MARCA}={valor}".encode(), []
    for d in os.listdir("/proc") if os.path.isdir("/proc/self") else ():
        if d.isdigit() and int(d) != os.getpid():
            try:
                with open(f"/proc/{d}/environ", "rb") as f:
                    if alvo in f.read().split(b"\0"):
                        pids.append(int(d))
            except OSError:
                pass
    return pids


def _encerrar(p, valor):
    """Encerra o teste e tudo o que ele abriu. Começa com SIGTERM, que faz o Vigia fechar o Chrome dele."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    p.wait(30)
    for pid in _sobras(valor):
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass


def rodar(nome, cmd, log, prazo):
    """Roda um teste com a saída direto no arquivo (um pipe ficaria preso se sobrasse um Chrome com ele aberto)."""
    valor = f"{os.getpid()}-{nome}-{time.time_ns()}"
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", PYTHONUNBUFFERED="1", **{MARCA: valor})
    t0, erro, codigo = time.monotonic(), None, None
    with open(log, "wb") as f:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT, env=env)
        try:
            codigo = p.wait(prazo)
        except subprocess.TimeoutExpired:
            erro = f"passou do prazo de {prazo:g} s"
        except BaseException:  # Ctrl+C: não deixa o teste nem o Chrome para trás
            _encerrar(p, valor)
            raise
        if erro:
            _encerrar(p, valor)
    with open(log, encoding="utf-8", errors="replace") as f:
        linhas = f.read().splitlines()
    resultado = next((x.strip() for x in reversed(linhas) if re.search(r"\d+/\d+ passaram|\d+ (passed|failed|error)", x)), None)
    if not erro:
        erro = _motivo_da_falha(codigo, resultado)
    casos = [x.strip() for x in linhas if re.match(r"\s*(ERRO|FALHA|FALHOU|FAILED)\b", x)]
    if erro and not casos:  # o arquivo quebrou antes de contar os casos
        casos = [x.strip() for x in linhas if x.strip()][-3:]
    return {"teste": nome, "ok": erro is None, "falhas": casos if erro else [], "codigo_saida": codigo, "segundos": round(time.monotonic() - t0, 1),
            "resultado": resultado, "erro": erro, "pulados": [x.strip() for x in linhas if x.startswith("PULADO")]}


def _motivo_da_falha(codigo, resultado):
    """None se passou de verdade; senão, por que não conta como aprovado."""
    if codigo != 0:
        return f"saiu com o código {codigo}"
    if not resultado:
        return "saiu com 0 sem dizer quantos casos passaram"
    m = re.search(r"(\d+)/(\d+) passaram", resultado)
    if m and m[1] != m[2]:
        return "saiu com 0, mas nem todos os casos passaram"
    if m and m[2] == "0":
        return "nenhum caso rodou"
    return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--chrome", required=True)
    ap.add_argument("--chrome-completo", help="Chrome com janela, para os testes que aceitam --chrome-completo")
    ap.add_argument("--saida", default="ci-logs")
    ap.add_argument("--prazo", type=float, default=900, help="segundos por arquivo de teste (padrão 900)")
    ap.add_argument("--testes", help="só estes, separados por vírgula (ex.: test_050,test_060_infra)")
    a = ap.parse_args()
    versao, erro = conferir_binario(a.chrome, "--chrome")
    if not erro and a.chrome_completo:
        erro = conferir_binario(a.chrome_completo, "--chrome-completo")[1]
    nomes = descobrir() + ([PYTEST] if os.path.exists(os.path.join(AQUI, PYTEST + ".py")) else [])
    if a.testes:
        pedidos = [x.strip().removesuffix(".py") for x in a.testes.split(",") if x.strip()]
        faltam = [x for x in pedidos if x not in nomes]
        if faltam or not pedidos:
            erro = erro or f"--testes: não existe {', '.join(faltam) or 'nenhum'} em {AQUI}"
        nomes = [x for x in nomes if x in pedidos]
    if erro or not nomes:
        print("ERRO " + (erro or f"nenhum teste em {AQUI}"), file=sys.stderr)
        sys.exit(2)
    os.makedirs(a.saida, exist_ok=True)
    resumo = {"sistema": platform.platform(), "python": sys.version.split()[0], "inicio": time.strftime("%Y-%m-%d %H:%M:%S"),
              "chrome": versao, "testes": []}
    for nome in nomes:
        arq = os.path.join(AQUI, nome + ".py")
        if nome == PYTEST:
            cmd = [sys.executable, "-m", "pytest", "-q", arq, "--vigia-chrome", a.chrome]
        else:
            cmd = [sys.executable, arq, "--chrome", a.chrome]
            if a.chrome_completo and aceita_opcao(arq, "--chrome-completo"):
                cmd += ["--chrome-completo", a.chrome_completo]
        r = rodar(nome, cmd, os.path.join(a.saida, nome + ".log"), a.prazo)
        resumo["testes"].append(r)
        print(f"{'ok  ' if r['ok'] else 'ERRO'} {nome}: {r['resultado'] or ''}{' · ' + r['erro'] if r['erro'] else ''}", flush=True)
        for x in r["falhas"]:
            print(f"       {x[:600]}", flush=True)
            if os.environ.get("GITHUB_ACTIONS"):  # anotação: a causa aparece na página da execução, sem abrir o log
                print(f"::error title={nome}::" + x[:600].replace("%", "%25"), flush=True)
        for x in r["pulados"]:
            print(f"       {x}", flush=True)
        # regravado a cada teste: se a execução for interrompida, fica o que já rodou
        with open(os.path.join(a.saida, "resumo.json"), "w", encoding="utf-8") as f:
            json.dump(resumo, f, ensure_ascii=False, indent=1)
    falhas = [r for r in resumo["testes"] if not r["ok"]]
    print(f"\n{len(nomes) - len(falhas)}/{len(nomes)} arquivos passaram"
          + (f"; falharam: {[r['teste'] for r in falhas]}" if falhas else ""), flush=True)
    # No GitHub Actions, o resumo aparece na página da execução (aba Summary), visível sem baixar os logs.
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if destino:
        with open(destino, "a", encoding="utf-8") as f:
            f.write(f"### Testes · {resumo['sistema']} · Python {resumo['python']}\n\n| teste | resultado |\n|---|---|\n")
            for x in resumo["testes"]:
                f.write(f"| {'✅' if x['ok'] else '❌'} {x['teste']} | "
                        + "<br>".join(filter(None, [x["resultado"], x["erro"], *x["pulados"]])).replace("|", "\\|") + " |\n")
            for x in falhas:
                with open(os.path.join(a.saida, x["teste"] + ".log"), encoding="utf-8", errors="replace") as g:
                    linhas = [l for l in g.read().splitlines()
                              if l.startswith(("FALHA", "ERRO")) or "Error" in l or "assert" in l.lower()]
                f.write(f"\n**{x['teste']}** ({x['erro']})\n\n```\n" + "\n".join(linhas[-30:]) + "\n```\n")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
