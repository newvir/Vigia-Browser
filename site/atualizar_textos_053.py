"""Atualiza os textos do site para a 0.5.3 (rodado uma vez; fica no repositório como registro do que mudou).
Números novos dos benchmarks e chaves novas: seção de testes, memória por VPS, recursos e módulos da 0.5."""
import json
import pathlib
import re

R = pathlib.Path(__file__).parent / "i18n"
VIRG = {"pt", "es", "ru", "fr", "de"}

# trocas de números por unidade (MB, МБ, Mo / ms, мс): valores do benchmarks/resultados/concorrentes_padrao.json
MB, MS = r"(?=\s?(?:MB|МБ|Mo))", r"(?=\s?(?:ms|мс))"
TROCAS = [(r"\b159" + MB, "163"), (r"\b5[.,]3" + MS, "4{s}1"), (r"\b1[.,]25" + MS, "0{s}61"),
          (r"\b2[.,]6" + MS, "1{s}6"), (r"\b269" + MB, "272"), (r"\b137" + MB, "143"), (r"0\.4\.1", "0.5.0")]
CIFRAS = ["163", "332", "6", "0{s}08", "4{s}1", "4{s}0", "1{s}6", "0{s}61", "11", "143"]

NOVO = {
 "pt": {
  "n_testes": "Testes",
  "testes_h": "Testado até quebrar",
  "testes_p": "36 testes de carga, falhas e segurança, só com servidores locais: um simulador de Chrome que falha de propósito, um proxy de rede ruim e perda real de pacotes. Cada teste roda em três escalas. Teste que não pode rodar na máquina fica como inconclusivo, nunca como aprovado.",
  "t_col": ["Escala", "Executados", "Aprovados", "Reprovados", "Inconclusivos", "Tempo"],
  "t_esc": {"pequena": "Pequena (cabe numa VPS de 1 GB)", "media": "Média", "completa": "Completa"},
  "t_dest_h": "Na escala completa",
  "t_dest": {"T006": "500 ciclos de abrir e fechar o navegador", "T008": "10.000 navegações seguidas", "T009": "10.000 contextos anônimos", "T013": "50 abas navegando ao mesmo tempo", "T016": "91.000 requisições HTTP misturadas", "T017": "161.000 mensagens de console", "T019": "Carga mista com 10, 30 e 50 abas", "T036": "Perda real de 1%, 5% e 10% dos pacotes TCP"},
  "t_st": {"aprovado": "aprovado", "reprovado": "reprovado", "inconclusivo": "inconclusivo", "nao": "não executado"},
  "t_nota": "Linux, 4 núcleos, 16 GB, Chrome 159. Os relatórios (JSON, CSV e HTML com gráficos de memória e latência) ficam em tests/ultimate/reports no repositório. Windows e Python 3.10 rodam no GitHub Actions.",
  "vps_h": "Quanta memória reservar",
  "vps": [["1 GB", "1 ou 2 abas, uma automação por vez, preset leve e imagens bloqueadas quando der."], ["2 GB", "Algumas abas ao mesmo tempo, conforme o peso das páginas."], ["4 GB ou mais", "Mais concorrência, dimensionada medindo as suas páginas."]],
  "vps_nota": "Pico do Chrome com páginas de teste: {a10} com 10 abas, {a30} com 30 e {a50} com 50.",
  "versao_05": "Localizadores com espera automática, contextos, HTTP com a sessão do navegador, extração estruturada e a suíte de 36 testes. Até a 0.5.3, com as correções pedidas nas revisões.",
  "mods_05": ["localizadores, espera automática e expect()", "contextos isolados e popups", "HTTP com os cookies do navegador e downloads"],
  "rec_05": [["Localizadores com espera", "<code>get_by_role</code>, <code>get_by_text</code>, <code>get_by_label</code> e <code>get_by_test_id</code> esperam o elemento ficar visível, parado e habilitado antes de agir. <code>expect()</code> repete a verificação até passar."], ["Contextos isolados", "<code>nav.new_context()</code>: cookies, armazenamento, proxy, idioma e permissões separados, no mesmo navegador. Popups entram no contexto certo."], ["HTTP com a sessão", "<code>nav.http.get</code> e <code>post</code> usam os cookies da página, inclusive HttpOnly. Downloads retomam de onde pararam, e credenciais não seguem para outra origem."], ["Extração estruturada", "<code>extract_all</code> devolve dicionários, dataclasses ou modelos Pydantic numa chamada só."]],
 },
 "en": {
  "n_testes": "Tests",
  "testes_h": "Tested until it breaks",
  "testes_p": "36 load, failure and security tests, with local servers only: a Chrome simulator that fails on purpose, a bad-network proxy and real packet loss. Each test runs at three scales. A test that can't run on the machine is marked inconclusive, never passed.",
  "t_col": ["Scale", "Run", "Passed", "Failed", "Inconclusive", "Time"],
  "t_esc": {"pequena": "Small (fits a 1 GB VPS)", "media": "Medium", "completa": "Full"},
  "t_dest_h": "At full scale",
  "t_dest": {"T006": "500 cycles of opening and closing the browser", "T008": "10,000 navigations in a row", "T009": "10,000 incognito contexts", "T013": "50 tabs navigating at the same time", "T016": "91,000 mixed HTTP requests", "T017": "161,000 console messages", "T019": "Mixed load with 10, 30 and 50 tabs", "T036": "Real loss of 1%, 5% and 10% of TCP packets"},
  "t_st": {"aprovado": "passed", "reprovado": "failed", "inconclusivo": "inconclusive", "nao": "not run"},
  "t_nota": "Linux, 4 cores, 16 GB, Chrome 159. The reports (JSON, CSV and HTML with memory and latency charts) are in tests/ultimate/reports in the repository. Windows and Python 3.10 run on GitHub Actions.",
  "vps_h": "How much memory to set aside",
  "vps": [["1 GB", "1 or 2 tabs, one automation at a time, the leve preset and images blocked when you can."], ["2 GB", "A few tabs at once, depending on how heavy the pages are."], ["4 GB or more", "More concurrency, sized by measuring your own pages."]],
  "vps_nota": "Chrome peak with test pages: {a10} with 10 tabs, {a30} with 30 and {a50} with 50.",
  "versao_05": "Locators with auto-wait, contexts, HTTP with the browser session, structured extraction and the 36-test suite. Up to 0.5.3, with the fixes asked for in the reviews.",
  "mods_05": ["locators, auto-wait and expect()", "isolated contexts and popups", "HTTP with the browser's cookies, and downloads"],
  "rec_05": [["Locators that wait", "<code>get_by_role</code>, <code>get_by_text</code>, <code>get_by_label</code> and <code>get_by_test_id</code> wait for the element to be visible, still and enabled before acting. <code>expect()</code> retries the check until it passes."], ["Isolated contexts", "<code>nav.new_context()</code>: separate cookies, storage, proxy, language and permissions in the same browser. Popups land in the right context."], ["HTTP with the session", "<code>nav.http.get</code> and <code>post</code> use the page's cookies, HttpOnly included. Downloads resume where they stopped, and credentials don't follow a redirect to another origin."], ["Structured extraction", "<code>extract_all</code> returns dicts, dataclasses or Pydantic models in one call."]],
 },
 "es": {
  "n_testes": "Pruebas",
  "testes_h": "Probado hasta romperse",
  "testes_p": "36 pruebas de carga, fallos y seguridad, solo con servidores locales: un simulador de Chrome que falla a propósito, un proxy de red mala y pérdida real de paquetes. Cada prueba corre en tres escalas. Una prueba que no puede correr en la máquina queda como inconclusa, nunca como aprobada.",
  "t_col": ["Escala", "Ejecutadas", "Aprobadas", "Reprobadas", "Inconclusas", "Tiempo"],
  "t_esc": {"pequena": "Pequeña (cabe en una VPS de 1 GB)", "media": "Media", "completa": "Completa"},
  "t_dest_h": "En la escala completa",
  "t_dest": {"T006": "500 ciclos de abrir y cerrar el navegador", "T008": "10.000 navegaciones seguidas", "T009": "10.000 contextos de incógnito", "T013": "50 pestañas navegando a la vez", "T016": "91.000 peticiones HTTP mezcladas", "T017": "161.000 mensajes de consola", "T019": "Carga mixta con 10, 30 y 50 pestañas", "T036": "Pérdida real del 1%, 5% y 10% de los paquetes TCP"},
  "t_st": {"aprovado": "aprobada", "reprovado": "reprobada", "inconclusivo": "inconclusa", "nao": "no ejecutada"},
  "t_nota": "Linux, 4 núcleos, 16 GB, Chrome 159. Los informes (JSON, CSV y HTML con gráficos de memoria y latencia) están en tests/ultimate/reports en el repositorio. Windows y Python 3.10 corren en GitHub Actions.",
  "vps_h": "Cuánta memoria reservar",
  "vps": [["1 GB", "1 o 2 pestañas, una automatización a la vez, el preset leve e imágenes bloqueadas cuando se pueda."], ["2 GB", "Algunas pestañas a la vez, según el peso de las páginas."], ["4 GB o más", "Más concurrencia, dimensionada midiendo tus propias páginas."]],
  "vps_nota": "Pico de Chrome con páginas de prueba: {a10} con 10 pestañas, {a30} con 30 y {a50} con 50.",
  "versao_05": "Localizadores con espera automática, contextos, HTTP con la sesión del navegador, extracción estructurada y la suite de 36 pruebas. Hasta la 0.5.3, con las correcciones pedidas en las revisiones.",
  "mods_05": ["localizadores, espera automática y expect()", "contextos aislados y popups", "HTTP con las cookies del navegador y descargas"],
  "rec_05": [["Localizadores que esperan", "<code>get_by_role</code>, <code>get_by_text</code>, <code>get_by_label</code> y <code>get_by_test_id</code> esperan a que el elemento sea visible, esté quieto y habilitado antes de actuar. <code>expect()</code> repite la comprobación hasta que pasa."], ["Contextos aislados", "<code>nav.new_context()</code>: cookies, almacenamiento, proxy, idioma y permisos separados en el mismo navegador. Los popups entran en el contexto correcto."], ["HTTP con la sesión", "<code>nav.http.get</code> y <code>post</code> usan las cookies de la página, también las HttpOnly. Las descargas siguen donde se cortaron y las credenciales no van a otro origen."], ["Extracción estructurada", "<code>extract_all</code> devuelve diccionarios, dataclasses o modelos de Pydantic en una sola llamada."]],
 },
 "fr": {
  "n_testes": "Tests",
  "testes_h": "Testé jusqu'à la rupture",
  "testes_p": "36 tests de charge, de pannes et de sécurité, uniquement avec des serveurs locaux : un simulateur de Chrome qui échoue exprès, un proxy de mauvais réseau et une vraie perte de paquets. Chaque test tourne à trois échelles. Un test qui ne peut pas tourner sur la machine est marqué non concluant, jamais réussi.",
  "t_col": ["Échelle", "Exécutés", "Réussis", "Échoués", "Non concluants", "Durée"],
  "t_esc": {"pequena": "Petite (tient sur un VPS de 1 Go)", "media": "Moyenne", "completa": "Complète"},
  "t_dest_h": "À l'échelle complète",
  "t_dest": {"T006": "500 cycles d'ouverture et de fermeture du navigateur", "T008": "10 000 navigations d'affilée", "T009": "10 000 contextes de navigation privée", "T013": "50 onglets qui naviguent en même temps", "T016": "91 000 requêtes HTTP mélangées", "T017": "161 000 messages de console", "T019": "Charge mixte avec 10, 30 et 50 onglets", "T036": "Perte réelle de 1 %, 5 % et 10 % des paquets TCP"},
  "t_st": {"aprovado": "réussi", "reprovado": "échoué", "inconclusivo": "non concluant", "nao": "non exécuté"},
  "t_nota": "Linux, 4 cœurs, 16 Go, Chrome 159. Les rapports (JSON, CSV et HTML avec graphiques de mémoire et de latence) sont dans tests/ultimate/reports du dépôt. Windows et Python 3.10 tournent sur GitHub Actions.",
  "vps_h": "Combien de mémoire prévoir",
  "vps": [["1 Go", "1 ou 2 onglets, une automatisation à la fois, le preset leve et les images bloquées quand c'est possible."], ["2 Go", "Quelques onglets en même temps, selon le poids des pages."], ["4 Go ou plus", "Plus de concurrence, dimensionnée en mesurant vos propres pages."]],
  "vps_nota": "Pic de Chrome avec des pages de test : {a10} avec 10 onglets, {a30} avec 30 et {a50} avec 50.",
  "versao_05": "Localisateurs avec attente automatique, contextes, HTTP avec la session du navigateur, extraction structurée et la suite de 36 tests. Jusqu'à la 0.5.3, avec les corrections demandées par les revues.",
  "mods_05": ["localisateurs, attente automatique et expect()", "contextes isolés et popups", "HTTP avec les cookies du navigateur, et téléchargements"],
  "rec_05": [["Des localisateurs qui attendent", "<code>get_by_role</code>, <code>get_by_text</code>, <code>get_by_label</code> et <code>get_by_test_id</code> attendent que l'élément soit visible, immobile et activé avant d'agir. <code>expect()</code> répète la vérification jusqu'à ce qu'elle passe."], ["Contextes isolés", "<code>nav.new_context()</code> : cookies, stockage, proxy, langue et permissions séparés dans le même navigateur. Les popups arrivent dans le bon contexte."], ["HTTP avec la session", "<code>nav.http.get</code> et <code>post</code> utilisent les cookies de la page, HttpOnly compris. Les téléchargements reprennent là où ils se sont arrêtés, et les identifiants ne suivent pas une redirection vers une autre origine."], ["Extraction structurée", "<code>extract_all</code> renvoie des dicts, des dataclasses ou des modèles Pydantic en un seul appel."]],
 },
 "de": {
  "n_testes": "Tests",
  "testes_h": "Getestet, bis es bricht",
  "testes_p": "36 Last-, Fehler- und Sicherheitstests, nur mit lokalen Servern: ein Chrome-Simulator, der absichtlich versagt, ein Proxy für schlechtes Netz und echter Paketverlust. Jeder Test läuft in drei Stufen. Ein Test, der auf der Maschine nicht laufen kann, gilt als nicht eindeutig, nie als bestanden.",
  "t_col": ["Stufe", "Ausgeführt", "Bestanden", "Fehlgeschlagen", "Nicht eindeutig", "Dauer"],
  "t_esc": {"pequena": "Klein (passt auf einen VPS mit 1 GB)", "media": "Mittel", "completa": "Voll"},
  "t_dest_h": "In der vollen Stufe",
  "t_dest": {"T006": "500 Zyklen Browser öffnen und schließen", "T008": "10.000 Navigationen hintereinander", "T009": "10.000 Inkognito-Kontexte", "T013": "50 Tabs, die gleichzeitig navigieren", "T016": "91.000 gemischte HTTP-Anfragen", "T017": "161.000 Konsolenmeldungen", "T019": "Gemischte Last mit 10, 30 und 50 Tabs", "T036": "Echter Verlust von 1 %, 5 % und 10 % der TCP-Pakete"},
  "t_st": {"aprovado": "bestanden", "reprovado": "fehlgeschlagen", "inconclusivo": "nicht eindeutig", "nao": "nicht ausgeführt"},
  "t_nota": "Linux, 4 Kerne, 16 GB, Chrome 159. Die Berichte (JSON, CSV und HTML mit Speicher- und Latenzdiagrammen) liegen im Repository unter tests/ultimate/reports. Windows und Python 3.10 laufen auf GitHub Actions.",
  "vps_h": "Wie viel Speicher einplanen",
  "vps": [["1 GB", "1 oder 2 Tabs, eine Automatisierung zur Zeit, das Preset leve und wenn möglich blockierte Bilder."], ["2 GB", "Einige Tabs gleichzeitig, je nachdem, wie schwer die Seiten sind."], ["4 GB oder mehr", "Mehr Parallelität, bemessen an Messungen deiner eigenen Seiten."]],
  "vps_nota": "Chrome-Spitze mit Testseiten: {a10} mit 10 Tabs, {a30} mit 30 und {a50} mit 50.",
  "versao_05": "Locator mit automatischem Warten, Kontexte, HTTP mit der Browsersitzung, strukturierte Extraktion und die Suite mit 36 Tests. Bis 0.5.3, mit den Korrekturen aus den Reviews.",
  "mods_05": ["Locator, automatisches Warten und expect()", "isolierte Kontexte und Popups", "HTTP mit den Cookies des Browsers und Downloads"],
  "rec_05": [["Locator, die warten", "<code>get_by_role</code>, <code>get_by_text</code>, <code>get_by_label</code> und <code>get_by_test_id</code> warten, bis das Element sichtbar, ruhig und aktiviert ist. <code>expect()</code> wiederholt die Prüfung, bis sie besteht."], ["Isolierte Kontexte", "<code>nav.new_context()</code>: getrennte Cookies, Speicher, Proxy, Sprache und Berechtigungen im selben Browser. Popups landen im richtigen Kontext."], ["HTTP mit der Sitzung", "<code>nav.http.get</code> und <code>post</code> nutzen die Cookies der Seite, auch HttpOnly. Downloads setzen dort fort, wo sie abgebrochen sind, und Zugangsdaten folgen keiner Weiterleitung zu einem anderen Ursprung."], ["Strukturierte Extraktion", "<code>extract_all</code> liefert Dicts, Dataclasses oder Pydantic-Modelle in einem Aufruf."]],
 },
 "ru": {
  "n_testes": "Тесты",
  "testes_h": "Проверено до отказа",
  "testes_p": "36 тестов нагрузки, сбоев и безопасности, только с локальными серверами: симулятор Chrome, который нарочно ломается, прокси плохой сети и настоящая потеря пакетов. Каждый тест идёт в трёх масштабах. Тест, который не может запуститься на машине, получает статус «не определён», а не «пройден».",
  "t_col": ["Масштаб", "Запущено", "Пройдено", "Не пройдено", "Не определено", "Время"],
  "t_esc": {"pequena": "Малый (помещается на VPS с 1 ГБ)", "media": "Средний", "completa": "Полный"},
  "t_dest_h": "В полном масштабе",
  "t_dest": {"T006": "500 циклов открытия и закрытия браузера", "T008": "10 000 переходов подряд", "T009": "10 000 контекстов инкогнито", "T013": "50 вкладок, которые переходят одновременно", "T016": "91 000 смешанных HTTP-запросов", "T017": "161 000 сообщений консоли", "T019": "Смешанная нагрузка с 10, 30 и 50 вкладками", "T036": "Настоящая потеря 1 %, 5 % и 10 % TCP-пакетов"},
  "t_st": {"aprovado": "пройден", "reprovado": "не пройден", "inconclusivo": "не определён", "nao": "не запускался"},
  "t_nota": "Linux, 4 ядра, 16 ГБ, Chrome 159. Отчёты (JSON, CSV и HTML с графиками памяти и задержки) лежат в репозитории в tests/ultimate/reports. Windows и Python 3.10 проверяются в GitHub Actions.",
  "vps_h": "Сколько памяти выделить",
  "vps": [["1 ГБ", "1–2 вкладки, одна автоматизация за раз, пресет leve и, где можно, заблокированные картинки."], ["2 ГБ", "Несколько вкладок одновременно, смотря насколько тяжёлые страницы."], ["4 ГБ и больше", "Больше параллельности, рассчитанной по замерам ваших страниц."]],
  "vps_nota": "Пик Chrome на тестовых страницах: {a10} с 10 вкладками, {a30} с 30 и {a50} с 50.",
  "versao_05": "Локаторы с автоожиданием, контексты, HTTP с сессией браузера, структурированное извлечение и набор из 36 тестов. До 0.5.3, с исправлениями из ревью.",
  "mods_05": ["локаторы, автоожидание и expect()", "изолированные контексты и всплывающие окна", "HTTP с cookie браузера и загрузки"],
  "rec_05": [["Локаторы, которые ждут", "<code>get_by_role</code>, <code>get_by_text</code>, <code>get_by_label</code> и <code>get_by_test_id</code> ждут, пока элемент станет видимым, неподвижным и доступным. <code>expect()</code> повторяет проверку, пока она не пройдёт."], ["Изолированные контексты", "<code>nav.new_context()</code>: отдельные cookie, хранилище, прокси, язык и разрешения в одном браузере. Всплывающие окна попадают в нужный контекст."], ["HTTP с сессией", "<code>nav.http.get</code> и <code>post</code> берут cookie страницы, включая HttpOnly. Загрузки продолжаются с места обрыва, а учётные данные не уходят при редиректе на другой источник."], ["Структурированное извлечение", "<code>extract_all</code> возвращает словари, dataclass или модели Pydantic за один вызов."]],
 },
 "zh": {
  "n_testes": "测试",
  "testes_h": "测到崩为止",
  "testes_p": "36 个负载、故障和安全测试，只用本地服务器：一个故意出错的 Chrome 模拟器、一个模拟坏网络的代理，以及真实的丢包。每个测试分三个规模运行。机器上跑不了的测试记为“不确定”，绝不算通过。",
  "t_col": ["规模", "已运行", "通过", "失败", "不确定", "用时"],
  "t_esc": {"pequena": "小（1 GB 的 VPS 也能跑）", "media": "中", "completa": "完整"},
  "t_dest_h": "完整规模下",
  "t_dest": {"T006": "500 次打开并关闭浏览器", "T008": "连续 10,000 次导航", "T009": "10,000 个无痕上下文", "T013": "50 个标签页同时导航", "T016": "91,000 个混合 HTTP 请求", "T017": "161,000 条控制台消息", "T019": "10、30 和 50 个标签页的混合负载", "T036": "真实丢弃 1%、5% 和 10% 的 TCP 包"},
  "t_st": {"aprovado": "通过", "reprovado": "失败", "inconclusivo": "不确定", "nao": "未运行"},
  "t_nota": "Linux，4 核，16 GB，Chrome 159。报告（JSON、CSV，以及带内存和延迟图表的 HTML）在仓库的 tests/ultimate/reports。Windows 和 Python 3.10 在 GitHub Actions 上运行。",
  "vps_h": "该预留多少内存",
  "vps": [["1 GB", "1 到 2 个标签页，一次跑一个自动化，用 leve 预设，能屏蔽图片就屏蔽。"], ["2 GB", "可以同时开几个标签页，取决于页面有多重。"], ["4 GB 或更多", "更高的并发，按你自己页面的实测来定。"]],
  "vps_nota": "测试页面下 Chrome 的峰值：10 个标签页 {a10}，30 个 {a30}，50 个 {a50}。",
  "versao_05": "自动等待的定位器、上下文、带浏览器会话的 HTTP、结构化提取和 36 个测试的测试套件。直到 0.5.3，包含评审中要求的修复。",
  "mods_05": ["定位器、自动等待和 expect()", "隔离的上下文和弹出窗口", "带浏览器 cookie 的 HTTP 和下载"],
  "rec_05": [["会等待的定位器", "<code>get_by_role</code>、<code>get_by_text</code>、<code>get_by_label</code> 和 <code>get_by_test_id</code> 会等元素可见、静止、可用后再操作。<code>expect()</code> 会重复检查直到通过。"], ["隔离的上下文", "<code>nav.new_context()</code>：同一个浏览器里，cookie、存储、代理、语言和权限各自独立。弹出窗口进入正确的上下文。"], ["带会话的 HTTP", "<code>nav.http.get</code> 和 <code>post</code> 使用页面的 cookie，包括 HttpOnly。下载可以断点续传，凭据不会跟着重定向去别的源。"], ["结构化提取", "<code>extract_all</code> 一次调用返回字典、dataclass 或 Pydantic 模型。"]],
 },
 "ja": {
  "n_testes": "テスト",
  "testes_h": "壊れるまで試した",
  "testes_p": "負荷・障害・セキュリティの 36 テスト。使うのはローカルサーバーだけです。わざと失敗する Chrome シミュレーター、悪いネットワークを再現するプロキシ、そして実際のパケットロス。各テストは 3 つの規模で動きます。マシン上で動かせないテストは「判定不能」とし、合格にはしません。",
  "t_col": ["規模", "実行", "合格", "不合格", "判定不能", "時間"],
  "t_esc": {"pequena": "小（1 GB の VPS でも可）", "media": "中", "completa": "フル"},
  "t_dest_h": "フル規模では",
  "t_dest": {"T006": "ブラウザの起動と終了を 500 回", "T008": "連続 10,000 回のナビゲーション", "T009": "シークレットコンテキスト 10,000 個", "T013": "50 タブが同時にナビゲーション", "T016": "混在した HTTP リクエスト 91,000 件", "T017": "コンソールメッセージ 161,000 件", "T019": "10・30・50 タブでの混合負荷", "T036": "TCP パケットを実際に 1%・5%・10% 破棄"},
  "t_st": {"aprovado": "合格", "reprovado": "不合格", "inconclusivo": "判定不能", "nao": "未実行"},
  "t_nota": "Linux、4 コア、16 GB、Chrome 159。レポート（JSON、CSV、メモリとレイテンシのグラフ付き HTML）はリポジトリの tests/ultimate/reports にあります。Windows と Python 3.10 は GitHub Actions で動きます。",
  "vps_h": "確保すべきメモリ",
  "vps": [["1 GB", "タブは 1〜2 個、自動化は一度に 1 つ、leve プリセット、できれば画像をブロック。"], ["2 GB", "ページの重さ次第で、いくつかのタブを同時に。"], ["4 GB 以上", "より多くの並行処理。自分のページを測って決めます。"]],
  "vps_nota": "テストページでの Chrome のピーク：10 タブで {a10}、30 タブで {a30}、50 タブで {a50}。",
  "versao_05": "自動待機つきロケーター、コンテキスト、ブラウザのセッションを使う HTTP、構造化抽出、36 テストのスイート。0.5.3 まで、レビューで求められた修正を含みます。",
  "mods_05": ["ロケーター、自動待機と expect()", "分離されたコンテキストとポップアップ", "ブラウザの Cookie を使う HTTP とダウンロード"],
  "rec_05": [["待ってくれるロケーター", "<code>get_by_role</code>、<code>get_by_text</code>、<code>get_by_label</code>、<code>get_by_test_id</code> は、要素が見えて、止まって、有効になるまで待ってから操作します。<code>expect()</code> は通るまで確認を繰り返します。"], ["分離されたコンテキスト", "<code>nav.new_context()</code>：同じブラウザで Cookie、ストレージ、プロキシ、言語、権限を分けます。ポップアップは正しいコンテキストに入ります。"], ["セッション付き HTTP", "<code>nav.http.get</code> と <code>post</code> はページの Cookie（HttpOnly も）を使います。ダウンロードは途中から再開でき、認証情報は別オリジンへのリダイレクトについていきません。"], ["構造化抽出", "<code>extract_all</code> は 1 回の呼び出しで dict、dataclass、Pydantic モデルを返します。"]],
 },
 "ko": {
  "n_testes": "테스트",
  "testes_h": "부서질 때까지 테스트",
  "testes_p": "부하, 장애, 보안 테스트 36개, 로컬 서버만 사용합니다. 일부러 실패하는 Chrome 시뮬레이터, 나쁜 네트워크를 흉내 내는 프록시, 실제 패킷 손실까지. 테스트마다 세 가지 규모로 돌립니다. 기기에서 돌릴 수 없는 테스트는 통과가 아니라 ‘판단 불가’로 남깁니다.",
  "t_col": ["규모", "실행", "통과", "실패", "판단 불가", "시간"],
  "t_esc": {"pequena": "작게 (1 GB VPS에서도 가능)", "media": "중간", "completa": "전체"},
  "t_dest_h": "전체 규모에서",
  "t_dest": {"T006": "브라우저 열고 닫기 500회", "T008": "연속 탐색 10,000회", "T009": "시크릿 컨텍스트 10,000개", "T013": "50개 탭이 동시에 탐색", "T016": "섞인 HTTP 요청 91,000개", "T017": "콘솔 메시지 161,000개", "T019": "10, 30, 50개 탭의 혼합 부하", "T036": "TCP 패킷을 실제로 1%, 5%, 10% 손실"},
  "t_st": {"aprovado": "통과", "reprovado": "실패", "inconclusivo": "판단 불가", "nao": "실행 안 함"},
  "t_nota": "Linux, 4코어, 16 GB, Chrome 159. 보고서(JSON, CSV, 메모리와 지연 시간 그래프가 있는 HTML)는 저장소의 tests/ultimate/reports에 있습니다. Windows와 Python 3.10은 GitHub Actions에서 돌아갑니다.",
  "vps_h": "메모리는 얼마나 잡아야 할까",
  "vps": [["1 GB", "탭 1~2개, 한 번에 자동화 하나, leve 프리셋, 가능하면 이미지 차단."], ["2 GB", "페이지 무게에 따라 탭 몇 개를 동시에."], ["4 GB 이상", "더 높은 동시성, 직접 페이지를 측정해서 정하세요."]],
  "vps_nota": "테스트 페이지에서 Chrome 최고치: 탭 10개 {a10}, 30개 {a30}, 50개 {a50}.",
  "versao_05": "자동 대기 로케이터, 컨텍스트, 브라우저 세션을 쓰는 HTTP, 구조화된 추출, 36개 테스트 모음. 0.5.3까지, 리뷰에서 요청한 수정 포함.",
  "mods_05": ["로케이터, 자동 대기와 expect()", "격리된 컨텍스트와 팝업", "브라우저 쿠키를 쓰는 HTTP와 다운로드"],
  "rec_05": [["기다려 주는 로케이터", "<code>get_by_role</code>, <code>get_by_text</code>, <code>get_by_label</code>, <code>get_by_test_id</code>는 요소가 보이고, 멈추고, 활성화될 때까지 기다린 뒤 동작합니다. <code>expect()</code>는 통과할 때까지 다시 확인합니다."], ["격리된 컨텍스트", "<code>nav.new_context()</code>: 같은 브라우저에서 쿠키, 저장소, 프록시, 언어, 권한을 따로 둡니다. 팝업은 맞는 컨텍스트로 들어갑니다."], ["세션을 쓰는 HTTP", "<code>nav.http.get</code>과 <code>post</code>는 페이지의 쿠키(HttpOnly 포함)를 씁니다. 다운로드는 끊긴 곳부터 이어 받고, 자격 증명은 다른 출처로 가는 리디렉션을 따라가지 않습니다."], ["구조화된 추출", "<code>extract_all</code>은 한 번의 호출로 dict, dataclass, Pydantic 모델을 돌려줍니다."]],
 },
 "hi": {
  "n_testes": "टेस्ट",
  "testes_h": "टूटने तक टेस्ट किया",
  "testes_p": "लोड, फ़ेल्योर और सुरक्षा के 36 टेस्ट, सिर्फ़ लोकल सर्वर के साथ: जानबूझकर फ़ेल होने वाला Chrome सिम्युलेटर, खराब नेटवर्क वाला प्रॉक्सी और असली पैकेट लॉस। हर टेस्ट तीन स्केल पर चलता है। जो टेस्ट मशीन पर नहीं चल सकता, वह “अनिर्णीत” रहता है, कभी पास नहीं।",
  "t_col": ["स्केल", "चले", "पास", "फ़ेल", "अनिर्णीत", "समय"],
  "t_esc": {"pequena": "छोटा (1 GB की VPS पर भी)", "media": "मध्यम", "completa": "पूरा"},
  "t_dest_h": "पूरे स्केल पर",
  "t_dest": {"T006": "ब्राउज़र खोलने और बंद करने के 500 चक्र", "T008": "लगातार 10,000 नेविगेशन", "T009": "10,000 इनकॉग्निटो कॉन्टेक्स्ट", "T013": "50 टैब एक साथ नेविगेट करते हुए", "T016": "91,000 मिले-जुले HTTP अनुरोध", "T017": "1,61,000 कंसोल संदेश", "T019": "10, 30 और 50 टैब के साथ मिला-जुला लोड", "T036": "TCP पैकेट का असली 1%, 5% और 10% लॉस"},
  "t_st": {"aprovado": "पास", "reprovado": "फ़ेल", "inconclusivo": "अनिर्णीत", "nao": "नहीं चला"},
  "t_nota": "Linux, 4 कोर, 16 GB, Chrome 159. रिपोर्ट (JSON, CSV और मेमोरी व लेटेंसी ग्राफ़ वाला HTML) रिपॉज़िटरी में tests/ultimate/reports में हैं। Windows और Python 3.10 GitHub Actions पर चलते हैं।",
  "vps_h": "कितनी मेमोरी रखें",
  "vps": [["1 GB", "1 या 2 टैब, एक बार में एक ऑटोमेशन, leve प्रीसेट, और हो सके तो इमेज ब्लॉक।"], ["2 GB", "पेजों के वज़न के हिसाब से कुछ टैब एक साथ।"], ["4 GB या ज़्यादा", "ज़्यादा concurrency, अपने पेज नापकर तय करें।"]],
  "vps_nota": "टेस्ट पेजों के साथ Chrome का पीक: 10 टैब पर {a10}, 30 पर {a30} और 50 पर {a50}.",
  "versao_05": "अपने आप इंतज़ार करने वाले लोकेटर, कॉन्टेक्स्ट, ब्राउज़र सेशन वाला HTTP, स्ट्रक्चर्ड एक्सट्रैक्शन और 36 टेस्ट का सूट। 0.5.3 तक, रिव्यू में माँगे गए सुधारों के साथ।",
  "mods_05": ["लोकेटर, ऑटो-वेट और expect()", "अलग-अलग कॉन्टेक्स्ट और पॉपअप", "ब्राउज़र की कुकी वाला HTTP और डाउनलोड"],
  "rec_05": [["इंतज़ार करने वाले लोकेटर", "<code>get_by_role</code>, <code>get_by_text</code>, <code>get_by_label</code> और <code>get_by_test_id</code> एलिमेंट के दिखने, रुकने और चालू होने का इंतज़ार करके ही काम करते हैं। <code>expect()</code> पास होने तक जाँच दोहराता है।"], ["अलग-अलग कॉन्टेक्स्ट", "<code>nav.new_context()</code>: एक ही ब्राउज़र में अलग कुकी, स्टोरेज, प्रॉक्सी, भाषा और अनुमतियाँ। पॉपअप सही कॉन्टेक्स्ट में आते हैं।"], ["सेशन वाला HTTP", "<code>nav.http.get</code> और <code>post</code> पेज की कुकी इस्तेमाल करते हैं, HttpOnly भी। डाउनलोड जहाँ रुका वहीं से चलता है, और क्रेडेंशियल दूसरे origin के रीडायरेक्ट के साथ नहीं जाते।"], ["स्ट्रक्चर्ड एक्सट्रैक्शन", "<code>extract_all</code> एक ही कॉल में dict, dataclass या Pydantic मॉडल लौटाता है।"]],
 },
}

for l, novo in NOVO.items():
    p = R / f"{l}.json"
    d = json.loads(p.read_text())
    s = "," if l in VIRG else "."

    def troca(v):
        if isinstance(v, str):
            for pad, rep in TROCAS:
                v = re.sub(pad, rep.format(s=s), v)
            return v
        if isinstance(v, list):
            return [troca(x) for x in v]
        if isinstance(v, dict):
            return {k: troca(x) for k, x in v.items()}
        return v
    for k in list(d):
        if k not in ("_u",):
            d[k] = troca(d[k])
    for i, val in enumerate(CIFRAS):
        d["cifras"][i][0] = re.sub(r"^[\d.,]+", val.format(s=s), d["cifras"][i][0])
    for k in ("n_testes", "testes_h", "testes_p", "t_col", "t_esc", "t_dest_h", "t_dest", "t_st", "t_nota", "vps_h", "vps",
              "vps_nota"):
        d[k] = novo[k]
    if len(d["versoes"]) == 4:
        d["versoes"].append(novo["versao_05"])
    if len(d["mods"]) == 8:
        d["mods"] += novo["mods_05"]
    if len(d["recursos"]) == 12:
        d["recursos"] += novo["rec_05"]
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n")
print("ok")
