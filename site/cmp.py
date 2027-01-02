# dados da tabela de comparação (neutros de idioma; @chave = texto traduzido em T.cmp)
import json, pathlib, re
from decimal import ROUND_HALF_UP, Decimal

FERR = ['Vigia', 'Selenium', 'Playwright', 'Puppeteer', 'SeleniumBase', 'Cypress', 'chromedp', 'DrissionPage', 'Helium']
NM = '@nm'
L3 = 'Linux, macOS, Windows'
# dia em que cada versão saiu no PyPI; versão que não está aqui aparece na tabela sem data
LANCAMENTOS = {'0.5.2': '2026-12-25', '0.5.4': '2026-12-28', '0.6.0': '2027-01-01', '0.6.1': '2027-01-02'}


def versao_do_pacote():
    txt = (pathlib.Path(__file__).resolve().parent.parent / 'vigia' / '__init__.py').read_text(encoding='utf-8')
    v = re.search(r'__version__ = "([^"]+)"', txt).group(1)
    return [v, LANCAMENTOS[v]] if v in LANCAMENTOS else v


RESULTADOS = pathlib.Path(__file__).resolve().parent.parent / 'benchmarks' / 'resultados'


def _ler(modo):
    """Medianas de benchmarks/resultados/concorrentes_<modo>.json por biblioteca (sem as que não rodaram)."""
    d = json.loads((RESULTADOS / f'concorrentes_{modo}.json').read_text(encoding='utf-8'))
    return {r['biblioteca']: r for r in d['resumo'] if r.get('rodadas')}


MEDIDAS = {'padrao': _ler('padrao'), 'shell': _ler('shell')}


def arred(v, d):
    """Arredonda como se faz à mão (4,05 vira 4,1). O format() do Python daria 4,0, porque 4.05 não é exato em binário."""
    return float(Decimal(str(v)).quantize(Decimal(1).scaleb(-d), ROUND_HALF_UP))


def m(campo, u, d, modo='padrao'):
    """Uma linha medida: um valor por ferramenta, na ordem de FERR; '@nm' para a que não foi medida."""
    out = []
    for f in FERR:
        v = MEDIDAS[modo].get(f.lower(), {}).get(campo)
        out.append(NM if v is None else [arred(v, d), u, d])
    return out


# O sinal de cada linha é o do Vigia: '+' só quando ele é o melhor de todos os medidos (tests/test_060_site_conteudo.py confere).
GRUPOS = [
 # cada uma com o navegador que usa por padrão: o Vigia e o Playwright no headless-shell, as outras no Chrome completo
 ('g_med', [
  ('r_ram', m('parado_mb', 'MB', 0), '+', 'v_ram'),
  ('r_peak', m('pesada_pico_mb', 'MB', 0), '+', 'v_ram'),
  ('r_proc', m('procs', '', 0), '=', 'v_proc'),
  ('r_start', m('abrir_s', 's', 2), '+', 'v_rapido'),
  ('r_click', m('clicar_ms', 'ms', 1), '+', 'v_rapido'),
  ('r_type', m('digitar_ms', 'ms', 1), '+', 'v_rapido'),
  ('r_find', m('achar_e_ler_ms', 'ms', 1), '+', 'v_rapido'),
  ('r_js', m('executar_js_ms', 'ms', 2), '-', 'v_js'),
  ('r_nav', m('navegar_ms', 'ms', 0), '+', 'v_rapido'),
 ]),
 # todas no chrome-headless-shell: compara só a biblioteca
 ('g_shell', [
  ('r_ram', m('parado_mb', 'MB', 0, 'shell'), '-', 'v_sh_ram'),
  ('r_peak', m('pesada_pico_mb', 'MB', 0, 'shell'), '-', 'v_sh_ram'),
  ('r_proc', m('procs', '', 0, 'shell'), '=', 'v_sh_proc'),
  ('r_start', m('abrir_s', 's', 2, 'shell'), '=', 'v_sh_start'),
  ('r_click', m('clicar_ms', 'ms', 1, 'shell'), '+', 'v_rapido'),
  ('r_type', m('digitar_ms', 'ms', 1, 'shell'), '+', 'v_rapido'),
  ('r_find', m('achar_e_ler_ms', 'ms', 1, 'shell'), '+', 'v_rapido'),
  ('r_js', m('executar_js_ms', 'ms', 2, 'shell'), '-', 'v_js'),
  ('r_nav', m('navegar_ms', 'ms', 0, 'shell'), '+', 'v_rapido'),
 ]),
 ('g_inst', [
  ('r_disk', m('instalacao_mb', 'MB', 1), '+', 'v_menor'),
  ('r_deps', ['1', '6', '@n1_py', '@n6_npm', '58', '@n38_npm', '@n1_go', '9', '@n1_sel'], '=', 'v_deps'),
  ('r_driver', ['@no', '@sel_driver', '@pw_driver', '@no', '@sb_driver', '@cy_driver', '@no', '@no', '@he_driver'], '=', 'v_driver'),
 ]),
 ('g_alc', [
  ('r_langs', ['@vigia_langs', 'Java, Python, C#, Ruby, JavaScript', 'JavaScript, TypeScript, Python, Java, .NET', 'JavaScript, TypeScript', 'Python', 'JavaScript, TypeScript', 'Go', 'Python', 'Python'], '-', 'v_langs'),
  ('r_browsers', ['@vigia_browsers', 'Chrome, Edge, Firefox, Safari', 'Chromium, Firefox, WebKit', 'Chrome, Firefox', 'Chrome, Edge, Firefox, Safari', '@cy_browsers', 'Chrome, Chromium', 'Chrome, Edge', 'Chrome, Firefox'], '-', 'v_browsers'),
  ('r_os', ['@vigia_os', L3, L3, L3, L3, L3, L3, L3, L3], '-', 'v_os'),
 ]),
 ('g_rec', [
  ('r_async', ['@yes_aio', '@sel_async', '@yes', '@yes', '@sb_cdp', '@cy_async', '@go_async', '@no', '@no'], '=', 'v_async'),
  ('r_net', ['@yes', '@sel_net', '@yes', '@yes', '@sb_cdp', '@yes', '@yes', '@dp_listen', '@no_own'], '=', 'v_net'),
  ('r_har', ['@har_both', '@no', '@har_both', '@no', '@no', '@no', '@no', '@no', '@no'], '+', 'v_har'),
  ('r_rec', ['vigia-gravar', '@sel_ide', 'codegen', '@pup_rec', 'Recorder Mode', 'Cypress Studio', '@no', '@no', '@no'], '=', 'v_rec'),
  ('r_runner', ['@vigia_pytest', '@lang_runner', 'Playwright Test, pytest-playwright', '@none', 'pytest, pynose, behave', '@own', '@lang_runner', '@none', '@none'], '=', 'v_runner'),
  ('r_mobile', ['@yes', '@sel_mobile', '@yes', '@yes', '@yes', '@viewport', '@yes', '@ua_only', '@no_own'], '=', 'v_mobile'),
 ]),
 ('g_proj', [
  ('r_version', [versao_do_pacote(), ['4.55.0', '2026-12-10'], ['1.66.1', '2026-12-18'], ['26.3.0', '2026-12-17'], ['4.60.5', '2026-12-24'], ['16.7.0', '2026-12-22'], ['0.24.8', '2026-12-08'], ['4.1.1.4', '2026-05-27'], ['7.0.4', '2026-10-22']], '-', 'v_version'),
  ('r_maint', ['@vigia_maint', 'Selenium Project', 'Microsoft', 'Google', 'Michael Mintz', 'Cypress.io', '@community', 'g1879', '@he_maint'], '-', 'v_maint'),
  ('r_lic', ['MIT', 'Apache-2.0', 'Apache-2.0', 'Apache-2.0', 'MIT', 'MIT', 'MIT', '@dp_lic', 'MIT'], '=', 'v_lic'),
 ]),
]
