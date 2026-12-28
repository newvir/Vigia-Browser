#!/usr/bin/env python3
"""Roda todos os testes funcionais e de regressão e guarda a saída de cada um, para virar evidência (o CI sobe a pasta
como artefato em cada sistema e versão do Python).

    python tests/rodar_todos.py --chrome SHELL --chrome-completo CHROME --saida ci-logs

Grava SAIDA/NOME.log com a saída completa de cada teste e SAIDA/resumo.json com sistema, Python, Chrome, código de
saída e a linha de resultado de cada um. Termina com erro se algum teste falhar.
"""
import argparse
import json
import os
import platform
import subprocess
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
TESTES = ["test_funcoes", "test_recursos", "test_regressao_041", "test_regressao_042", "test_regressao_043",
          "test_regressao_044", "test_regressao_045", "test_regressao_046", "test_050", "test_regressao_051",
          "test_regressao_052", "test_regressao_053", "test_regressao_054", "test_v03"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chrome", required=True)
    ap.add_argument("--chrome-completo", help="Chrome com janela, para o test_v03")
    ap.add_argument("--saida", default="ci-logs")
    a = ap.parse_args()
    os.makedirs(a.saida, exist_ok=True)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    resumo = {"sistema": platform.platform(), "python": sys.version.split()[0], "inicio": time.strftime("%Y-%m-%d %H:%M:%S"),
              "testes": []}
    try:
        resumo["chrome"] = subprocess.run([a.chrome, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()
    except Exception:  # noqa: BLE001
        resumo["chrome"] = None
    comandos = []
    for t in TESTES:
        cmd = [sys.executable, os.path.join(AQUI, t + ".py"), "--chrome", a.chrome]
        if t == "test_v03":
            if not a.chrome_completo:
                continue
            cmd += ["--chrome-completo", a.chrome_completo]
        comandos.append((t, cmd))
    comandos.append(("test_com_pytest", [sys.executable, "-m", "pytest", "-q", os.path.join(AQUI, "test_com_pytest.py"),
                                         "--vigia-chrome", a.chrome]))
    falhas = 0
    for nome, cmd in comandos:
        t0 = time.monotonic()
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
                           timeout=1800)
        saida = p.stdout + p.stderr
        with open(os.path.join(a.saida, nome + ".log"), "w", encoding="utf-8") as f:
            f.write(saida)
        linhas = [l for l in saida.splitlines() if "passaram" in l or "passed" in l or "failed" in l]
        resumo["testes"].append({"teste": nome, "codigo_saida": p.returncode, "segundos": round(time.monotonic() - t0, 1),
                                 "resultado": linhas[-1].strip() if linhas else None})
        falhas += p.returncode != 0
        print(f"{'ok  ' if p.returncode == 0 else 'ERRO'} {nome}: {linhas[-1].strip() if linhas else ''}", flush=True)
    with open(os.path.join(a.saida, "resumo.json"), "w", encoding="utf-8") as f:
        json.dump(resumo, f, ensure_ascii=False, indent=1)
    # No GitHub Actions, o resumo aparece na página da execução (aba Summary), visível sem baixar os logs.
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if destino:
        with open(destino, "a", encoding="utf-8") as f:
            f.write(f"### Testes · {resumo['sistema']} · Python {resumo['python']}\n\n| teste | resultado |\n|---|---|\n")
            for x in resumo["testes"]:
                f.write(f"| {'✅' if x['codigo_saida'] == 0 else '❌'} {x['teste']} | {x['resultado'] or ''} |\n")
            for x in resumo["testes"]:
                if x["codigo_saida"] != 0:
                    with open(os.path.join(a.saida, x["teste"] + ".log"), encoding="utf-8") as g:
                        linhas = [l for l in g.read().splitlines()
                                  if l.startswith(("FALHA", "ERRO")) or "Error" in l or "assert" in l.lower()]
                    f.write(f"\n**{x['teste']}**\n\n```\n" + "\n".join(linhas[-30:]) + "\n```\n")
    sys.exit(1 if falhas else 0)


if __name__ == "__main__":
    main()
