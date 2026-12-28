# dados da tabela de comparação (neutros de idioma; @chave = texto traduzido em T.cmp)
FERR = ['Vigia', 'Selenium', 'Playwright', 'Puppeteer', 'SeleniumBase', 'Cypress', 'chromedp', 'DrissionPage', 'Helium']
NM = '@nm'
L3 = 'Linux, macOS, Windows'
def m(u, d, *vals):  # um valor por ferramenta, na ordem de FERR; None = não medido
    return [NM if v is None else [v, u, d] for v in vals]
#            Vigia  Selenium Playwright Puppeteer SeleniumBase Cypress chromedp DrissionPage Helium
GRUPOS = [
 ('g_med', [
  ('r_ram', m('MB', 0, 163, 406, 300, 400, 433, None, 391, 473, 455), '+', 'v_menor'),
  ('r_peak', m('MB', 0, 332, 574, 473, 571, 616, None, 553, 639, 620), '+', 'v_menor'),
  ('r_proc', m('',   0, 6, 11, 6, 11, 11, None, 13, 14, 11), '=', 'v_proc'),
  ('r_start', m('s',  2, 0.08, 0.50, 0.50, 0.29, 0.42, None, 0.28, 0.41, 0.78), '+', 'v_rapido'),
  ('r_click', m('ms', 1, 4.1, 77.2, 43.0, 32.6, 92.9, None, 6.9, 252.4, 316.8), '+', 'v_rapido'),
  ('r_type', m('ms', 1, 4.0, 43.7, 7.3, 15.6, 42.1, None, 12.3, 19.2, 108.2), '+', 'v_rapido'),
  ('r_find', m('ms', 1, 1.6, 20.6, 2.5, 6.4, 39.7, None, 2.0, 7.7, 49.3), '+', 'v_rapido'),
  ('r_js', m('ms', 2, 0.61, 7.27, 2.19, 1.31, 7.26, None, 0.43, 1.25, 5.08), '-', 'v_js'),
  ('r_nav', m('ms', 0, 11, 28, 15, 21, 26, None, 21, 29, 26), '+', 'v_rapido'),
 ]),
 ('g_inst', [
  ('r_disk', m('MB', 1, 1.3, 40.9, 168.8, 26.3, 101.6, None, 5.5, 23.8, 41.2), '+', 'v_menor'),
  ('r_deps', ['1', '6', '@n1_py', '@n6_npm', '58', '@n38_npm', '@n1_go', '9', '@n1_sel'], '=', 'v_deps'),
  ('r_driver', ['@no', '@sel_driver', '@pw_driver', '@no', '@sb_driver', '@cy_driver', '@no', '@no', '@he_driver'], '=', 'v_driver'),
 ]),
 ('g_alc', [
  ('r_langs', ['@vigia_langs', 'Java, Python, C#, Ruby, JavaScript', 'JavaScript, TypeScript, Python, Java, .NET', 'JavaScript, TypeScript', 'Python', 'JavaScript, TypeScript', 'Go', 'Python', 'Python'], '-', 'v_langs'),
  ('r_browsers', ['Chrome, Chromium, Edge', 'Chrome, Edge, Firefox, Safari', 'Chromium, Firefox, WebKit', 'Chrome, Firefox', 'Chrome, Edge, Firefox, Safari', '@cy_browsers', 'Chrome, Chromium', 'Chrome, Edge', 'Chrome, Firefox'], '-', 'v_browsers'),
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
  ('r_version', [['0.5.3', '2026-12-25'], ['4.55.0', '2026-12-10'], ['1.66.1', '2026-12-18'], ['26.3.0', '2026-12-17'], ['4.60.5', '2026-12-24'], ['16.7.0', '2026-12-22'], ['0.24.8', '2026-12-08'], ['4.1.1.4', '2026-05-27'], ['7.0.4', '2026-10-22']], '-', 'v_version'),
  ('r_maint', ['@vigia_maint', 'Selenium Project', 'Microsoft', 'Google', 'Michael Mintz', 'Cypress.io', '@community', 'g1879', '@he_maint'], '-', 'v_maint'),
  ('r_lic', ['MIT', 'Apache-2.0', 'Apache-2.0', 'Apache-2.0', 'MIT', 'MIT', 'MIT', '@dp_lic', 'MIT'], '=', 'v_lic'),
 ]),
]
