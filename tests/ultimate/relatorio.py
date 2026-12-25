"""Relatório HTML da suíte, com gráficos de memória e latência em SVG (sem dependências)."""
import glob
import html as _h
import json
import os

COR = {"aprovado": "#1a7f37", "reprovado": "#cf222e", "inconclusivo": "#9a6700", "não executado": "#6e7781"}


def carregar(pasta):
    out = {}
    for arq in glob.glob(os.path.join(pasta, "json", "T*.json")) + glob.glob(os.path.join(pasta, "T*.json")):
        try:
            with open(arq, encoding="utf-8") as f:
                r = json.load(f)
            out[r["codigo"]] = r
        except (OSError, ValueError, KeyError):
            pass
    return out


def _grafico_memoria(amostras, largura=520, altura=120):
    if len(amostras) < 2:
        return "<p class=m>poucas amostras</p>"
    xs = [a["s"] for a in amostras]
    mx = max(xs) or 1
    my = max(max(a["chrome_mb"] for a in amostras), max(a["python_mb"] for a in amostras), 1)

    def linha(chave, cor):
        pts = " ".join(f"{a['s'] / mx * (largura - 40) + 35:.1f},{altura - 15 - a[chave] / my * (altura - 25):.1f}"
                       for a in amostras)
        return f'<polyline fill="none" stroke="{cor}" stroke-width="1.5" points="{pts}"/>'
    return (f'<svg width="{largura}" height="{altura}" role="img" aria-label="memória ao longo do teste">'
            f'<text x="2" y="12" font-size="10">{my:.0f} MB</text><text x="2" y="{altura - 15}" font-size="10">0</text>'
            f'<text x="{largura - 40}" y="{altura - 2}" font-size="10">{mx:.0f} s</text>'
            + linha("chrome_mb", "#0969da") + linha("python_mb", "#bf3989")
            + '<text x="40" y="12" font-size="10" fill="#0969da">Chrome</text>'
              '<text x="90" y="12" font-size="10" fill="#bf3989">Python</text></svg>')


def _grafico_latencia(lat, largura=260, altura=90):
    if not lat:
        return ""
    chaves = ["p50_ms", "p95_ms", "p99_ms", "max_ms"]
    m = max(lat.get(k, 0) for k in chaves) or 1
    barras = []
    for i, k in enumerate(chaves):
        v = lat.get(k, 0)
        h = v / m * (altura - 30)
        x = 10 + i * 62
        barras.append(f'<rect x="{x}" y="{altura - 15 - h:.1f}" width="40" height="{h:.1f}" fill="#8250df"/>'
                      f'<text x="{x}" y="{altura - 2}" font-size="10">{k[:-3]}</text>'
                      f'<text x="{x}" y="{altura - 18 - h:.1f}" font-size="10">{v:g}</text>')
    return f'<svg width="{largura}" height="{altura}" role="img" aria-label="latência">{"".join(barras)}</svg>'


def html(pasta, amb, anteriores, caminho):
    import base
    res = carregar(pasta)
    linhas, detalhes = [], []
    cont = {"aprovado": 0, "reprovado": 0, "inconclusivo": 0, "não executado": 0}
    for cod in sorted(base.TESTES):
        info = base.TESTES[cod]
        r = res.get(cod)
        st = r["status"] if r else "não executado"
        cont[st] += 1
        ant = anteriores.get(cod)
        comp = ""
        if ant:
            mud = []
            if ant["status"] != st:
                mud.append(f"status {ant['status']} → {st}")
            for k in ("p95_ms",):
                a, b = ant.get("latencia", {}).get(k), (r or {}).get("latencia", {}).get(k)
                if a and b and b > a * 1.2:
                    mud.append(f"{k} {a:g} → {b:g} (pior)")
            for k in ("pico_chrome_mb", "pico_python_mb"):
                a, b = ant.get(k), (r or {}).get(k)
                if a and b and b > a * 1.2:
                    mud.append(f"{k} {a:g} → {b:g} (pior)")
            comp = ("regressão: " if any("pior" in x or "→ reprovado" in x for x in mud) else "") + "; ".join(mud) \
                if mud else f"igual à {ant.get('ambiente', {}).get('vigia', 'anterior')}"
        lat = (r or {}).get("latencia", {})
        linhas.append(
            f"<tr><td>{cod}</td><td>{info['grupo']}</td><td>{_h.escape(info['titulo'])}</td>"
            f"<td style='color:{COR[st]};font-weight:600'>{st}</td><td>{(r or {}).get('operacoes', '')}</td>"
            f"<td>{lat.get('p50_ms', '')}</td><td>{lat.get('p95_ms', '')}</td><td>{lat.get('p99_ms', '')}</td>"
            f"<td>{(r or {}).get('pico_chrome_mb', '')}</td><td>{(r or {}).get('pico_python_mb', '')}</td>"
            f"<td>{_h.escape(comp)}</td></tr>")
        if not r:
            continue
        crit = "".join(f"<li class={'ok' if c['ok'] else 'no'}>{'✓' if c['ok'] else '✗'} {_h.escape(c['criterio'])}"
                       + (f" <span class=m>({_h.escape(str(c['detalhe'])[:160])})</span>" if c.get("detalhe") is not None
                          and not c["ok"] else "") + "</li>" for c in r["criterios"])
        motivos = "".join(f"<li>{_h.escape(k)}: {v}</li>" for k, v in r.get("motivos_de_falha", {}).items())
        met = "".join(f"<li>{_h.escape(k)}: {_h.escape(json.dumps(v, ensure_ascii=False))[:300]}</li>"
                      for k, v in {**r.get("metricas", {}), **r.get("fim", {})}.items())
        detalhes.append(
            f"<details id={cod}><summary><b>{cod}</b> {_h.escape(info['titulo'])} — "
            f"<span style='color:{COR[st]}'>{st}</span>"
            + (f" · {_h.escape(r['motivo'])}" if r.get("motivo") else "") + "</summary>"
            f"<div class=g>{_grafico_memoria(r.get('amostras', []))}{_grafico_latencia(lat)}</div>"
            f"<p>Operações: {r['operacoes']} · sucesso {r['sucessos']} · falhas inesperadas {r['falhas_inesperadas']} · "
            f"falhas provocadas pelo teste {r['falhas_esperadas']} · escala {r['escala']}</p>"
            f"<h4>Critérios</h4><ul>{crit}</ul>"
            + (f"<h4>Motivos das falhas</h4><ul>{motivos}</ul>" if motivos else "")
            + f"<h4>Medidas</h4><ul class=m>{met}</ul></details>")
    a = amb
    doc = f"""<!doctype html><html lang="pt"><head><meta charset="utf-8"><title>Vigia {a['vigia']}: Ultimate Test Suite</title>
<style>body{{font:14px system-ui,sans-serif;margin:24px;max-width:1100px;color:#1f2328}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #d0d7de;padding:4px 6px;text-align:left;font-size:13px}}.m{{color:#57606a;font-size:12px}}
.ok{{color:#1a7f37}}.no{{color:#cf222e}}details{{border:1px solid #d0d7de;border-radius:6px;padding:8px;margin:8px 0}}
.g{{display:flex;gap:16px;flex-wrap:wrap;margin:8px 0}}.c span{{display:inline-block;margin-right:18px;font-size:18px}}</style></head><body>
<h1>Vigia {a['vigia']}: Ultimate Test Suite</h1>
<p class=m>Python {a['python']} · {_h.escape(str(a['chromium']))} · {_h.escape(a['sistema'])} · {_h.escape(a['processador'])}
({a['nucleos']} núcleos, {a['ram_gb']} GB) · escala {a['configuracao']['escala']} · {a['configuracao']['inicio']}</p>
<p class=c><span style="color:{COR['aprovado']}">{cont['aprovado']} aprovados</span>
<span style="color:{COR['reprovado']}">{cont['reprovado']} reprovados</span>
<span style="color:{COR['inconclusivo']}">{cont['inconclusivo']} inconclusivos</span>
<span style="color:{COR['não executado']}">{cont['não executado']} não executados</span></p>
<p class=m>Inconclusivo: não deu para rodar aqui ou foi parado por limite (nunca conta como aprovado). Falhas provocadas pelo
próprio teste (rede derrubada, Chrome encerrado) não reprovam; reprovam falhas inesperadas, operações penduradas e
estados inconsistentes.</p>
<table><tr><th>Teste</th><th>Grupo</th><th>Título</th><th>Status</th><th>Operações</th><th>p50 ms</th><th>p95 ms</th>
<th>p99 ms</th><th>Pico Chrome MB</th><th>Pico Python MB</th><th>Comparação</th></tr>{''.join(linhas)}</table>
<h2>Detalhes</h2>{''.join(detalhes)}</body></html>"""
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(doc)
