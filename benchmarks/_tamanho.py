"""Versão e tamanho instalado de uma distribuição Python (com dependências). Só usa a biblioteca padrão,
para poder rodar no Python de qualquer ambiente virtual."""
import importlib.metadata as md
import importlib.util
import json
import os
import sys


def versao(dist):
    try:
        return md.version(dist)
    except md.PackageNotFoundError:
        return None


def _tam(nome, vistos):
    chave = nome.lower().replace("_", "-")
    if chave in vistos:
        return 0
    vistos.add(chave)
    try:
        d = md.distribution(nome)
    except md.PackageNotFoundError:
        return 0
    tot = 0
    for f in d.files or []:
        try:
            tot += os.path.getsize(d.locate_file(f))
        except OSError:
            pass
    for req in d.requires or []:
        if "extra ==" in req:
            continue
        dep = req.split(";")[0].strip().split()[0]
        for c in "<>=!~[(":
            dep = dep.split(c)[0]
        tot += _tam(dep.strip(), vistos)
    return tot


def tamanho_mb(dist):
    return round(_tam(dist, set()) / 2**20, 1)


if __name__ == "__main__":
    mod, dist = sys.argv[1], sys.argv[2]
    ok = importlib.util.find_spec(mod) is not None
    print(json.dumps({"versao": versao(dist) or "?", "mb": tamanho_mb(dist)} if ok else None))
