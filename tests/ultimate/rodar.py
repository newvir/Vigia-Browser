#!/usr/bin/env python3
"""Roda a Ultimate Test Suite do Vigia (T001 a T036) e gera os relatórios.

    python tests/ultimate/rodar.py --chrome CAMINHO                       # tudo, escala pequena
    python tests/ultimate/rodar.py --chrome CAMINHO --grupo A,B --escala media
    python tests/ultimate/rodar.py --chrome CAMINHO --teste T013 --escala completa
    python tests/ultimate/rodar.py --chrome CAMINHO --comparar tests/ultimate/reports

Escalas: pequena (minutos, cabe numa VPS de 1 GB), media e completa (os volumes do plano: 10.000 navegações,
50 abas, 50.000 requisições, 100.000 mensagens). Antes de cada teste pesado, a suíte confere a RAM livre e pula o
teste como inconclusivo se faltar (--reserva-mb fica livre para o sistema). --limite-chrome-mb para o teste se o
Chrome passar do limite.

Saída em --saida (padrão relatorio-suite, fora do git; tests/ultimate/reports guarda as rodadas que o site mostra, então
só grave lá de propósito): json/T0xx.json, csv/consolidado.csv, raw/excecoes.log,
final_report.html. Testes bloqueados ou não executados nunca contam como aprovados.
Código de saída: 0 se algum teste foi aprovado e nenhum reprovado; 1 se não; 2 se não dá para começar (código ou grupo
que não existe, navegador que não existe).
"""
import argparse
import csv
import json
import os
import sys
import time

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)

import base  # noqa: E402
import grupo_a, grupo_b, grupo_c, grupo_d, grupo_e, grupo_f  # noqa: E402,F401
from fixtures.servidor import Servidor  # noqa: E402
import relatorio  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--chrome", help="chrome-headless-shell (padrão: o instalado pelo vigia-instalar)")
    ap.add_argument("--teste", help="códigos separados por vírgula, ex.: T001,T016")
    ap.add_argument("--grupo", help="grupos separados por vírgula, ex.: A,C")
    ap.add_argument("--escala", default="pequena", choices=["pequena", "media", "completa"])
    ap.add_argument("--reserva-mb", type=int, default=512, help="RAM que fica livre para o sistema")
    ap.add_argument("--limite-chrome-mb", type=int, default=0, help="para o teste se o Chrome passar disso (0 = sem)")
    ap.add_argument("--saida", default="relatorio-suite")
    ap.add_argument("--comparar", help="pasta de um relatório anterior (outra versão) para comparar")
    cfg = ap.parse_args()
    if not cfg.chrome:
        from vigia.navegador import _achar_binario
        cfg.chrome = _achar_binario(None)
    import shutil
    if not (os.path.isfile(cfg.chrome) or shutil.which(cfg.chrome)):
        ap.error(f"não achei o navegador em {cfg.chrome!r}")
    escolhidos = sorted(base.TESTES)
    if cfg.teste:
        pedidos = {x.strip().upper() for x in cfg.teste.split(",")}
        if pedidos - set(base.TESTES):
            ap.error(f"teste que não existe: {', '.join(sorted(pedidos - set(base.TESTES))) or '(vazio)'}")
        escolhidos = [c for c in escolhidos if c in pedidos]
    if cfg.grupo:
        grupos = {x.strip().upper() for x in cfg.grupo.split(",")}
        if grupos - set(base.GRUPOS):
            ap.error(f"grupo que não existe: {', '.join(sorted(grupos - set(base.GRUPOS))) or '(vazio)'}")
        escolhidos = [c for c in escolhidos if base.TESTES[c]["grupo"] in grupos]
    if not escolhidos:
        ap.error("nenhum teste escolhido (--teste e --grupo juntos só rodam o que está nos dois)")
    for d in ("json", "csv", "raw"):
        os.makedirs(os.path.join(cfg.saida, d), exist_ok=True)
    with open(os.path.join(cfg.saida, "raw", "excecoes.log"), "a", encoding="utf-8") as f:
        f.write(f"##### rodada {time.strftime('%Y-%m-%d %H:%M:%S')}: exceções inesperadas abaixo (falhas provocadas "
                "de propósito ficam em falhas_esperadas, no JSON de cada teste)\n")
    amb = base.ambiente(cfg.chrome)
    amb["configuracao"] = {"escala": cfg.escala, "reserva_mb": cfg.reserva_mb, "limite_chrome_mb": cfg.limite_chrome_mb,
                           "preset": "seguro", "inicio": time.strftime("%Y-%m-%d %H:%M:%S")}
    print(f"Vigia {amb['vigia']} · Python {amb['python']} · {amb['chromium']} · escala {cfg.escala}", flush=True)
    srv = Servidor()
    resultados = []
    try:
        for cod in escolhidos:
            info = base.TESTES[cod]
            print(f"{cod} {info['titulo']} ...", end=" ", flush=True)
            r = base.rodar_um(info, cfg, srv)
            r["ambiente"] = amb
            resultados.append(r)
            with open(os.path.join(cfg.saida, "json", cod + ".json"), "w", encoding="utf-8") as f:
                json.dump(r, f, indent=1, ensure_ascii=False, default=str)
            if r["excecoes"]:
                with open(os.path.join(cfg.saida, "raw", "excecoes.log"), "a", encoding="utf-8") as f:
                    f.write(f"===== {cod} {time.strftime('%H:%M:%S')}\n" + "\n".join(r["excecoes"]) + "\n")
            falhou = [f"{c['criterio']} (mediu: {str(c['detalhe'])[:200]})" for c in r["criterios"] if not c["ok"]]
            if r["status"] == "reprovado" and os.environ.get("GITHUB_ACTIONS"):  # aparece na página da execução
                print(f"\n::error title={cod}::" + "; ".join(falhou or [str(r["motivo"])]).replace("%", "%25").replace("\n", " "))
            print(f"{r['status'].upper()} ({r['fim']['duracao_s']} s)"
                  + (f" · {r['motivo']}" if r["motivo"] else "") + (f" · falhou: {falhou}" if falhou else ""),
                  flush=True)
    finally:
        srv.fechar()
    _csv(resultados, os.path.join(cfg.saida, "csv", "consolidado.csv"))
    anteriores = relatorio.carregar(cfg.comparar) if cfg.comparar else {}
    relatorio.html(cfg.saida, amb, anteriores, os.path.join(cfg.saida, "final_report.html"))
    cont = {s: sum(r["status"] == s for r in resultados) for s in ("aprovado", "reprovado", "inconclusivo")}
    print(f"\n{len(resultados)} executados: {cont['aprovado']} aprovados, {cont['reprovado']} reprovados, "
          f"{cont['inconclusivo']} inconclusivos. Relatório: {os.path.join(cfg.saida, 'final_report.html')}")
    return cont["reprovado"] == 0 and cont["aprovado"] > 0  # só inconclusivos não prova nada


def _csv(resultados, caminho):
    campos = ["codigo", "grupo", "titulo", "status", "motivo", "escala", "operacoes", "sucessos", "falhas_inesperadas",
              "falhas_esperadas", "taxa_sucesso", "media_ms", "p50_ms", "p95_ms", "p99_ms", "max_ms", "pico_python_mb",
              "pico_chrome_mb", "pico_threads", "duracao_s", "processos_chrome_orfaos", "futures_pendentes_antes_de_fechar",
              "ouvintes", "entrada_pico", "entrada_descartados", "criterios_falhos"]
    # junta com o que já está no CSV (rodadas de grupos separados)
    linhas = {}
    if os.path.exists(caminho):
        with open(caminho, encoding="utf-8") as f:
            for l in csv.DictReader(f):
                linhas[l["codigo"]] = l
    for r in resultados:
        l = {k: r.get(k) for k in campos}
        l.update(r["latencia"])
        l.update({k: r["fim"].get(k) for k in ("duracao_s", "processos_chrome_orfaos",
                                                "futures_pendentes_antes_de_fechar", "ouvintes", "entrada_pico",
                                                "entrada_descartados")})
        l["criterios_falhos"] = "; ".join(c["criterio"] for c in r["criterios"] if not c["ok"])
        linhas[r["codigo"]] = {k: l.get(k) for k in campos}
    with open(caminho, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for k in sorted(linhas):
            w.writerow(linhas[k])


if __name__ == "__main__":
    sys.exit(0 if main() else 1)
