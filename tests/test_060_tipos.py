#!/usr/bin/env python3
"""Testes dos tipos da API pública (vigia/py.typed e vigia/*.pyi) da 0.6.0. Não abrem o Chrome.

    python tests/test_060_tipos.py

Falhou porque você mudou a API? Os tipos ficam em .pyi separados do código. Para atualizar:

1. `python tests/atualizar_stubs.py` lista o que falta, sobra ou mudou (nome, parâmetro, padrão), com a linha pronta.
2. `python tests/atualizar_stubs.py --escrever` acrescenta o que falta, acerta os parâmetros e refaz o aio.pyi.
   Ele aproveita os tipos que já existiam e põe Any nos novos: troque os Any pelos tipos certos.
3. Rode o passo 2 de novo (o aio.pyi é gerado dos outros .pyi) e depois este teste.

- Membro novo da Tab entra em `_MembrosDaAba` (navegador.pyi), uma vez só: a Tab e o Navegador herdam dela, como em
  execução, onde o Navegador repassa à aba atual por __getattr__.
- Função que só repassa **kwargs: ponha o alvo em REPASSA, no atualizar_stubs.py, e o stub mostra os parâmetros dele.
- Módulo novo: crie o .pyi e ponha o nome em MODULOS (ou em SEM_STUB).
- Mudou o que o vigia.aio embrulha: ele é consultado para saber o que é async; classe embrulhada nova entra em ASYNC.

O mypy é opcional: sem ele, os casos que o usam são pulados.
"""
import argparse
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, AQUI)
sys.path.insert(0, RAIZ)
COMO = "\n    Para atualizar: python tests/atualizar_stubs.py --escrever (veja o cabeçalho deste teste)"


class Pulado(Exception):
    """O caso não roda nesta máquina. Não conta como aprovado nem como falha."""


def conferir(problemas):
    assert not problemas, f"{len(problemas)} divergência(s):\n" + "\n".join(f"  - {p}" for p in problemas) + COMO


def stub_igual_ao_codigo():
    import atualizar_stubs as a
    conferir(a.comparar())


def aio_igual_ao_codigo():
    import atualizar_stubs as a
    conferir(a.conferir_aio())


def navegador_expoe_a_aba():
    import atualizar_stubs as a
    from vigia import Navegador, Tab
    st = a.Stubs()
    nomes = [n for n in dir(Tab) if not n.startswith("_")] + ["keyboard", "mouse", "console_logs", "page_errors"]
    faltam = [n for n in nomes if not st.achar("Navegador", n)]
    assert not faltam, f"nav. não mostra no autocompletar: {', '.join(faltam)}" + COMO
    assert not hasattr(Navegador, "get"), "o Navegador passou a ter get(): reveja _MembrosDaAba"


def pacote_declara_tipos():
    assert os.path.exists(os.path.join(RAIZ, "vigia", "py.typed")), "falta vigia/py.typed: sem ele os tipos são ignorados"
    espaco = {}
    exec("from vigia import *", espaco)  # noqa: S102
    import vigia
    faltam = set(vigia.__all__) - set(espaco)
    assert not faltam, f"no __all__, mas não importam: {faltam}"
    faltam = set(vigia.__all__) - set(dir(vigia))
    assert not faltam, f"dir(vigia) não mostra: {faltam}"
    try:
        vigia.Navegadorr
    except AttributeError as e:
        assert "vigia" in str(e) and "Navegadorr" in str(e), f"erro sem explicação: {e}"
    else:
        raise AssertionError("vigia.Navegadorr não deu erro")


def _rodar(cmd, cwd=None, **env):
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd,
                       env=dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1", **env))
    return p.returncode, (p.stdout + p.stderr).strip()


def divergencia_e_apontada_e_corrigida():
    """Numa cópia: muda o código, confere que o script aponta cada mudança e que o --escrever resolve."""
    with tempfile.TemporaryDirectory(prefix="vigia-tipos-") as d:
        shutil.copytree(os.path.join(RAIZ, "vigia"), os.path.join(d, "vigia"), ignore=shutil.ignore_patterns("__pycache__"))
        os.mkdir(os.path.join(d, "tests"))
        script = shutil.copy(os.path.join(AQUI, "atualizar_stubs.py"), os.path.join(d, "tests"))
        with open(os.path.join(d, "vigia", "navegador.py"), "a", encoding="utf-8") as f:
            f.write("\n\ndef _novo(self, a, b=3, *, c='x'):\n    pass\n\n\n"
                    "def _hover(self, demora=0.5):\n    pass\n\n\n"
                    "Tab.metodo_novo = _novo\nElement.hover = _hover\ndel Tab.block_urls\n")
        cod, saida = _rodar([sys.executable, script], cwd=d, PYTHONPATH=d)
        assert cod == 1, f"o script não acusou as mudanças:\n{saida}"
        for trecho in ("navegador.Tab.metodo_novo: falta no stub", "falta no stub o parâmetro demora",
                       "navegador.Tab.block_urls: está no stub, mas não existe mais"):
            assert trecho in saida, f"não apontou {trecho!r}:\n{saida}"
        stub = os.path.join(d, "vigia", "navegador.pyi")
        with open(stub, encoding="utf-8") as f:
            linhas = [x for x in f if "def block_urls(" not in x]   # sobra no stub: quem tira é a pessoa
        with open(stub, "w", encoding="utf-8") as f:
            f.writelines(linhas)
        cod, saida = _rodar([sys.executable, script, "--escrever"], cwd=d, PYTHONPATH=d)
        assert cod == 0, f"o --escrever não resolveu:\n{saida}"
        with open(stub, encoding="utf-8") as f:
            texto = f.read()
        with open(os.path.join(d, "vigia", "aio.pyi"), encoding="utf-8") as f:
            texto_aio = f.read()
        certo = 'def metodo_novo(self, a: Any, b: int = 3, *, c: str = "x") -> Any: ...'
        assert certo in texto and "async " + certo in texto_aio, "o método novo não entrou nos dois stubs"
        assert "def hover(self, demora: float = 0.5) -> None: ..." in texto, "o parâmetro novo não entrou no stub"


def _mypy(*arquivos):
    if importlib.util.find_spec("mypy") is None:
        raise Pulado("sem o mypy (pip install mypy)")
    with tempfile.TemporaryDirectory(prefix="vigia-mypy-") as d:
        cod, saida = _rodar([sys.executable, "-m", "mypy", "--strict", "--config-file", "", "--cache-dir", d,
                             "--python-version", "%d.%d" % sys.version_info[:2], *arquivos], cwd=RAIZ, MYPYPATH=RAIZ)
    assert cod == 0, "o mypy reclamou:\n" + saida


def mypy_nos_stubs():
    pasta = os.path.join(RAIZ, "vigia")
    _mypy(*(os.path.join("vigia", x) for x in sorted(os.listdir(pasta)) if x.endswith(".pyi")))


def mypy_no_exemplo():
    _mypy(os.path.join("tests", "exemplo_tipos.py"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--chrome", help="aceito para combinar com os outros testes; este não abre o Chrome")
    ap.parse_args()
    resultados, pulados = [], []

    def caso(nome, fn):
        try:
            fn()
        except Pulado as e:
            pulados.append(nome)
            print(f"PULADO {nome}: {e}", flush=True)
        except Exception as e:  # noqa: BLE001
            resultados.append((nome, False))
            print(f"FALHA  {nome}: {type(e).__name__}: {e}", flush=True)
        else:
            resultados.append((nome, True))
            print(f"OK     {nome}", flush=True)

    caso("os .pyi têm os mesmos nomes, parâmetros e padrões do código", stub_igual_ao_codigo)
    caso("o aio.pyi bate com o aio.py e com os outros .pyi", aio_igual_ao_codigo)
    caso("nav. mostra os membros da aba", navegador_expoe_a_aba)
    caso("py.typed existe e tudo do __all__ importa e aparece no dir()", pacote_declara_tipos)
    caso("uma mudança no código é apontada, e o --escrever corrige", divergencia_e_apontada_e_corrigida)
    caso("mypy --strict nos .pyi", mypy_nos_stubs)
    caso("mypy --strict num exemplo de uso", mypy_no_exemplo)
    ok = sum(1 for r in resultados if r[1])
    print(f"\n{ok}/{len(resultados)} passaram" + (f", {len(pulados)} pulado(s)" if pulados else ""))
    sys.exit(0 if ok == len(resultados) else 1)


if __name__ == "__main__":
    main()
