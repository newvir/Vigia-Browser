# Mudanças

## 0.6.1

A 0.6.0 não chegou ao PyPI: os testes no GitHub acharam estes problemas. Quem vem da 0.5.4 deve ler também a 0.6.0, abaixo.

- **Aba que cai no Ubuntu:** onde o sistema recolhe a memória dos programas que caem (o apport, por exemplo), o Chrome podia
  demorar a avisar que a aba caiu, e os comandos nela esperavam o prazo. O Vigia agora pede que o Chrome não grave a
  memória. Ela também pode ter senhas.
- Site: o título "Совместимость", em russo, passava da coluna em computadores sem as fontes do site para esse idioma.
- Documentação: nova seção de segurança (cofre de senhas, porta de controle do Chrome, URLs de terceiros, preset "leve").
- Testes: corrigidos os que dependiam do sistema (Ubuntu 26.04 e Windows). Quando algo falha, `rodar_todos.py` mostra o
  caso e o motivo, e no GitHub eles aparecem na página da execução.

## 0.6.0 (revisão de 20 áreas)

O projeto foi dividido em 20 áreas, cada uma revisada e corrigida à parte. Cada defeito foi reproduzido antes da correção e
tem um caso em `tests/test_060_*.py`. Quase todas as pendências que a 0.5.4 deixou para a 0.6 entraram.

### O que pode mudar nos seus scripts

- **`expect()` negado exige prova.** `not_to_have_text`, `not_to_be_enabled` e outras passavam na hora com o elemento
  ausente (um seletor errado aprovava o teste) ou com o Chrome sem responder. Para conferir ausência, use
  `not_to_be_attached()` ou `to_be_hidden()`. Testes que passavam por engano podem falhar.
- **Alerta aberto:** os comandos que dependem da página lançam `UnexpectedAlertOpenException` na hora, em vez de esperar
  30 s e dar `TimeoutError`. O alerta continua aberto para `accept_alert()` ou `dismiss_alert()`.
- **Campo de senha agora é `textbox`** em `get_by_role`, como no Playwright: numa tela de login, sem `name=`, dá modo
  estrito. `expanded=False` e `pressed=False` exigem o atributo na página.
- **`send_keys()` e `keyboard.type()` mandam os eventos de cada tecla** (cerca de 1 ms por letra). Para texto longo use
  `fill()`, ou `keyboard.insert_text()`, que é o modo antigo. `keyboard.type("\n")` aperta Enter.
- **Campos desabilitados ou somente leitura** dão `ElementNotInteractableException`; antes o texto ia para o campo que
  tinha o foco, ou o campo era apagado. Data, cor e range inválidos dão `ValueError`.
- **Preset "seguro" sem teto de 256 MB de JavaScript:** páginas pesadas não derrubam mais a aba, mas podem usar mais RAM.
  Numa VPS pequena, use `js_heap_mb=256` ou o preset "leve", que mantém o teto.
- **`load_storage_state()` só preenche o contexto da aba atual**, e o login não volta sozinho depois do logout.
- **`nav.http`:** no 301, só POST vira GET; o proxy escolhido vale mesmo com `NO_PROXY` no sistema (`proxy=False` vai direto).
- **`execute_script()`:** `Date` vira texto ISO, `NaN` e `BigInt` viram `float` e `int`, `Map` vira `dict`.
- **Gravador:** senhas saem como `os.environ["VIGIA_SENHA"]`; um `--saida` que já existe vira `.bak`.
- `frame_locator(...).count()` e `is_visible()` não esperam mais o iframe aparecer.

### Segurança

- Um iframe de terceiros que tomava o foco recebia a senha digitada por `fill()`. Em campos de senha, foco e texto agora
  vão juntos (sem `keydown` nem `beforeinput` nesses campos).
- `fill()` num campo que a página trocou por `type=file` enviava um arquivo da máquina. Agora dá `ValueError`; use `upload()`.
- O HAR, o script do gravador e um perfil novo só podem ser lidos pelo dono. A senha de uma URL não aparece mais em exceções.
- A página podia forjar passos no gravador, inclusive um `upload()`.
- Uma entrada inválida no HAR ia para a rede; agora é bloqueada.
- Limites que continuam, agora documentados: `route()` e `block_urls()` não são barreira de segurança; o
  chrome-headless-shell não isola iframes de outro site em processo próprio.

### Navegador, navegação e abas

- `get()` segue redirecionamento por JavaScript (esperava até o prazo) e volta quando a URL vira download.
- `title`, `current_url` e `page_source` não falham mais quando a página troca de documento na hora da leitura.
- Sair sem `quit()` não perde mais o login de um perfil guardado. `quit()` não trava com o Chrome congelado, e
  `os.fork()` com `conectar()` é seguro.
- Proxy sem esquema, sem porta ou com IPv6 funciona em `Navegador`, em `new_context()` e no `nav.http`.
- As opções do contexto (headers, user agent, idioma, scripts, `route()`, login) valem já no primeiro pedido dos popups.
  Contexto com `locale` volta a receber popups; `geolocation` vale só no contexto; `grant_permissions()` soma.
- Eventos muito mais rápidos com muitas abas; `sys.exit()` num ouvinte não para os outros; com o orjson, texto com emoji
  cortado não se perde mais.

### Elementos, localizadores e iframes

- **Iframes de outro site** funcionam com o isolamento de sites ligado (Chrome completo): achar, clicar, preencher, rodar JS.
- Clique certo em iframes com padding ou escala, em shadow DOM, em links de várias linhas e com `position=` na página rolada.
- `Keys` tem todas as teclas do Selenium 4, com modificadores: `send_keys(Keys.CONTROL, "a")`. `clear()` avisa o React.
- `check()` não desmarca mais uma caixa já marcada; clicar no texto de um botão desabilitado espera o botão.
- Nome acessível, papéis, estados e regex dos localizadores conferidos contra o Playwright.
- `find_element("h1")`, com um argumento só, é um seletor CSS.
- Extração: campo ausente usa o padrão do modelo, `alias` funciona e `@` pode aparecer no seletor.

### Rede, downloads e sessão

- Um erro no padrão ou `sys.exit()` no handler de `route()` não pendura mais a requisição. `fulfill()` aceita qualquer
  status e cabeçalhos repetidos, e responde à consulta de CORS. Novo `req.post_data_bytes`.
- `wait_for_network_idle()` funciona com Web Workers e espera o documento inteiro.
- HAR: falhas, status incomuns e POSTs são reproduzidos sem ir à rede. `set_offline()` e `throttle()` são independentes.
- `nav.http`: cookies `Partitioned`, com JSON, espaço ou mais de 4 KB não se perdem; `download()` não grava conteúdo
  comprimido, não mistura versões ao retomar e não sobrescreve downloads simultâneos.
- Nome de download longo demais é cortado; `set_download_dir()` vale para contextos abertos; captura de elemento certa
  dentro de iframe. `delete_cookie`, `set_geolocation` e `set_locale` corrigidos.

### asyncio, pytest, tipos e gravador

- `async with nav.expect_navigation()` e `expect_page()`; `route`, `on_*` e `expose_function` aceitam funções `async`;
  `await nav.http.get(url)`; muitas esperas juntas não travam as outras chamadas; cancelar não deixa o Chrome aberto.
- pytest: captura também em falha de setup e teardown, sem nomes repetidos.
- **Tipos na API pública (`py.typed`):** autocompletar e verificação com mypy e pyright.
- O gravador grava iframes, popups, abas novas, shadow DOM, diálogos e datas, e termina quando a janela fecha.

### Instalador, documentação, site e testes

- `vigia-instalar` só troca o Chrome depois de baixar e conferir o novo; se falhar, o antigo continua. Suporte a Linux ARM
  de 64 bits (ainda não testado numa máquina ARM).
- A publicação no PyPI exige os testes aprovados e a tag igual à versão; as ações do CI estão fixadas por commit.
- Referência com tabelas de opções, prazos e exceções, Docker e problemas comuns; um teste confere a documentação contra
  o código.
- Site: o conteúdo aparece sem JavaScript, fontes locais, celular, teclado e contraste corrigidos, e a comparação também com
  todas as bibliotecas no mesmo navegador.
- `rodar_todos.py` descobre os testes sozinho e tem prazo por arquivo. O benchmark não encerra mais navegadores que não abriu.

Ficam para depois: conexão por pipe em vez da porta local (hoje outro usuário da mesma máquina pode achar a porta e
controlar o navegador); `route()` nas requisições de iframes de outro site no Chrome completo; origem permitida em
`expose_function()`; refazer o benchmark numa máquina livre.

## 0.5.4 (segurança)

Corrige as falhas de segurança e de proxy apontadas na revisão da 0.5.3 e os pontos que mais duas revisões acharam nas
correções. Cada um foi reproduzido antes de ser corrigido e tem um caso em `tests/test_regressao_054.py`, que passa 16 de
16 no chrome-headless-shell e no Chrome completo.

- **A senha do proxy ia para os sites.** Com `proxy="http://usuario:senha@..."`, um site que respondesse 401 recebia o
  usuário e a senha do proxy, e o Vigia repetia até o Chrome desistir (31 vezes). Agora a senha do proxy só responde ao
  proxy, e a de `authenticate()` só aos sites, nunca ao proxy. Cada requisição recebe cada senha uma vez: se o mesmo
  servidor pede de novo, a senha estava errada e o login é cancelado. Proxy com senha e site com senha juntos entram no
  primeiro acesso.
- **`authenticate(usuario, senha, origem=...)`:** prende a senha a um site. Sem `origem`, continua indo a qualquer
  site que pedir. `new_context(http_credentials={"username", "password", "origin"})` faz o mesmo.
- **`nav.authenticate_proxy(usuario, senha)`:** para um proxy cuja URL não traz a senha (por exemplo, passado em
  `extra_flags`). Antes, `authenticate()` respondia também ao proxy; quem dependia disso passa a usar este método.
- **`nav.http` lia arquivos locais.** Um redirecionamento para `file://` devolvia o conteúdo do arquivo. O cliente
  agora só aceita http e https, no primeiro endereço e em cada redirecionamento (`file://`, `ftp://` e `data:` dão
  `ValueError`).
- **Um site gravava cookie em nome de outro.** Um `Set-Cookie` com `Domain=banco.example` vindo de outro host entrava no
  navegador. Agora o Domain tem de ser o próprio host ou um domínio acima dele, um IP só vale para ele mesmo, e um
  sufixo público (`com`, `com.br`, `co.uk`, `github.io`) é recusado, pela lista pública de sufixos da Mozilla, a mesma
  que o Chrome usa. Ela vai junto no pacote (`vigia/sufixos_publicos.dat.gz`, 45 KB, versão de 23/12/2026, licença MPL
  2.0) e só é lida quando chega um cookie com Domain. O cookie recusado é ignorado com um aviso no log.
- **Proxy com senha só funcionava na primeira aba.** A nova aba, a aba anônima e as abas de `new_context()` ficavam em
  branco. Agora toda aba responde ao proxy, inclusive popups; um contexto com proxy próprio usa a senha dele.
- **Chrome que sobrava aberto.** Quando o script terminava sem `quit()`, saía com erro, o construtor falhava no meio ou o
  processo recebia SIGTERM (`docker stop`, systemd) ou SIGHUP (terminal fechado), o Chrome e o perfil temporário ficavam
  para trás. Agora eles são fechados e apagados. SIGTERM e SIGHUP viram `SystemExit`, como o Ctrl+C vira
  `KeyboardInterrupt`, então os blocos `with` e `finally` rodam; isso só é instalado onde o sinal tem o comportamento
  padrão, na thread principal, no Linux e no Mac, e `VIGIA_SINAIS=0` desliga. Um Python morto com `kill -9` ainda deixa
  o Chrome aberto. No `vigia.aio`, o tratamento é instalado em `aio.iniciar()`, na thread do loop, porque o navegador é
  criado numa thread de trabalho. Um `Navegador` que você cria numa thread sua não instala nada: trate o sinal no seu
  programa ou chame `quit()`.
- **`os.fork()`:** o filho que sai (por `sys.exit`, `with` ou `finally`) não fecha mais o Chrome nem a conexão do
  processo pai. `quit()` e a limpeza da saída só agem no processo que abriu o navegador.
- **`refresh()`, `back()` e `forward()` não esperavam página lenta.** Voltavam em 0,25 s mesmo com o servidor levando
  1,5 s. Agora esperam a navegação começar e o `load` do documento novo, como o `expect_navigation()`, e aceitam
  `timeout`. Sem página para trás ou para a frente, não fazem nada; uma página restaurada pelo cache de voltar e avançar
  do Chrome volta na hora, porque já está pronta. Logo depois de um clique que navega, `back()` espera a página nova
  entrar no histórico (o clique agenda a navegação numa tarefa da página) e repete o comando por um prazo curto se o
  Chrome responder "Not attached to an active page" durante a troca de documento.
  Ele espera só a página nova entrar no histórico, não terminar de carregar: uma imagem ou um iframe que nunca responde
  (comum em anúncios) não o prende.
- **README:** o exemplo `Navegador().load_storage_state(...)` perdia o navegador, porque o método devolve `None`.

Ficam para a 0.6, nesta ordem: alerta aberto que trava os comandos; limite de 256 MB de memória do JS no preset padrão
(e refazer o benchmark de RAM); digitação sem `keydown`; iframe de outro site no Chrome completo. Depois: headers extras
no primeiro pedido de popups de contexto, cookies `Partitioned` no `nav.http`, `async with expect_navigation()`, teclas
que faltam em `Keys`, tipos na API pública com `py.typed`, gravador sem senha em texto puro e instalador que não apaga o
Chrome antigo antes e baixa a versão certa no Linux ARM.

## 0.5.3 (consolidação)

Atende os pontos da revisão da 0.5.2, sem recursos novos.

- **Fila de eventos medida por tipo:** `fila()` passa a dar o pico de eventos descartáveis guardados
  (`entrada_descartaveis_pico`) e o limite dos críticos (`entrada_limite_criticos`), além do pico de críticos que já
  existia, e conta os descartes por evento (`entrada_descartados_por_metodo`). O T020 confere cada pico contra o
  próprio limite e fecha a conta do console: recebidos + descartados = gerados.
- **Tempo na fila dos handlers:** `fila()` mostra quanto os eventos de handler esperaram um trabalhador livre
  (`espera_trabalhador_ms_max` e o total), e a `Requisicao` de `route()` tem `recebida_em`, o momento em que o Chrome
  avisou da requisição.
- **T016 por requisição:** latência p50, p95 e p99 de cada tipo de requisição, vazão a cada segundo, espera até o
  handler e tempo para mandar a resposta ao Chrome. Os percentis do teste passam a ser os de cada requisição, não a
  duração das rodadas. Isso mostrou que o teto de 141 requisições por segundo era do servidor de teste (o algoritmo de
  Nagle com o ACK atrasado prendia cada resposta por cerca de 40 ms); sem isso, o mesmo teste passa de 1.200 por
  segundo.
- **Perda real de pacotes (T036):** o `packetLoss` do `Network.emulateNetworkConditions` só vale para WebRTC, como diz o
  próprio protocolo do Chrome, então ele saiu do T026. O T036 descarta de verdade 1%, 5% e 10% dos pacotes TCP de e para
  um servidor local (iptables) e confere navegação, clique, fetch, o cliente HTTP e um download com o conteúdo certo.
  Sem root e iptables, fica como inconclusivo.
- **Windows e Python 3.10:** `tests/rodar_todos.py` roda todos os testes funcionais e de regressão e guarda a saída de
  cada um. O CI faz isso em Linux e Windows, com Python 3.10 e 3.13, e sobe os logs e os relatórios da suíte como
  artefatos. O T035 passou a provar só a máquina em que roda (sistema e cada Python achado nela).
- **Escala completa:** a suíte inteira rodou nas três escalas; os resultados estão em `tests/ultimate/reports`.
- **Suíte só conta o próprio Chrome:** antes, um Chrome de outro programa aberto durante um teste contava como órfão e
  era encerrado no fim do teste. Agora a suíte marca os navegadores que ela abre (variável de ambiente herdada) e só
  conta e encerra esses.
- **Windows no CI:** com 30.000 mensagens de console, a resposta de um comando passou de 1 s no Windows. A thread que
  lê o Chrome escrevia um aviso de fila cheia a cada 100 descartes (cerca de 190 linhas), e o console do Windows é
  lento. Agora sai no máximo um aviso de cada tipo a cada 5 s; no Linux, o pior caso caiu de 139 para 61 ms. O CI
  também passou a usar UTF-8, então os acentos saem certos no log.
- **CI que mostra tudo:** `tests/rodar_todos.py` roda todos os testes mesmo depois de uma falha e só termina com erro
  no fim; o resumo, com as linhas das falhas, aparece na página da execução (Summary), e os logs completos ficam como
  artefatos. As ações do GitHub foram atualizadas para as versões com Node 24. Os testes de popups esperam até os
  avisos de aba fechada chegarem, em vez de um tempo fixo, porque numa máquina de CI lenta eles demoram mais.
- **Site no repositório:** a pasta `site/` tem o código do site (10 idiomas), e o workflow `pages.yml` publica no
  GitHub Pages a cada push na `main`. O site traz a tabela de comparação com os números atuais, a seção de testes lida
  dos relatórios da suíte, quanta memória reservar por tamanho de VPS, os recursos e módulos da 0.5 e receitas em
  Python com localizadores, `expect()`, contextos e o cliente HTTP.

## 0.5.2 (versão corretiva e suíte de testes)

Corrige os pontos da revisão da 0.5.1 e o que a nova suíte de 35 testes (`tests/ultimate`) achou. Cada correção tem
um teste em `tests/test_regressao_052.py` (9 testes; 7 deles falham na 0.5.1).

- **Segurança, cadeia A → B → A:** depois que um redirecionamento sai da origem, `Authorization`,
  `Proxy-Authorization` e `Cookie` passados em `headers=` não voltam nem se a cadeia retornar à origem do pedido
  (antes, voltavam). Os cookies do navegador continuam sendo calculados para cada destino.
- **Popup que abre e fecha na hora:** se a aba sumia enquanto o Vigia a preparava, os comandos dela esperavam os 30 s do
  prazo, os ouvintes ficavam presos nesse tempo e a aba podia ficar na lista. Agora o aviso de aba fechada faz os
  comandos dela falharem na hora, os ouvintes são soltos, e uma aba que fecha antes de entrar na lista não entra. Em
  300 popups fechados de quatro jeitos, não sobra nada (na 0.5.1 sobravam 74 sessões).
- **Aba caída:** quando o processo da página cai, cada comando esperava os 30 s do prazo. Agora falha na hora com uma
  mensagem clara, e `get()` ou `refresh()` carregam de novo.
- **execute_async_script com prazo longo:** com `timeout` acima de 30 s, o script era cortado aos 30 s. Agora vale o
  prazo pedido.
- **Downloads do Chrome com o mesmo nome:** o segundo sobrescrevia o primeiro, e `wait_download()` devolvia o mesmo
  caminho. Agora cada um ganha um nome livre (`arquivo (1).pdf`), como no `nav.http.download`.
- **quit() no Linux:** voltava antes de os processos do Chrome terminarem. Agora espera até 3 s e encerra quem sobrar.
- **accessibility_tree():** logo depois de carregar, às vezes vinha só a raiz. Agora pede de novo por até 1 s.
- **Suíte de testes `tests/ultimate`:** 35 testes (interação, navegação, concorrência, carga, falhas, segurança e
  instalação), só com servidores locais, um simulador de Chrome com falhas de propósito e um proxy de rede ruim. Cada
  teste roda sozinho, com carga em três escalas e parada por limite de RAM, e grava JSON, CSV, HTML com gráficos de
  memória e latência, e a comparação com a rodada anterior. Teste que não roda fica como inconclusivo.
- **CI:** o Pydantic é exigido em todos os testes, e um job novo roda a suíte inteira na escala pequena no Linux.
- **Benchmarks:** o README diz que os números do Vigia são da 0.5.0, e `resultados/conferencia_052.json` traz a
  medição da 0.5.2 (mesma RAM). O `benchmarks/README.md` explica o crescimento antes de liberar o cache e as 50 abas.

## 0.5.1 (versão corretiva)

Corrige os pontos da revisão da 0.5.0, sem recursos novos. Cada correção tem um teste em
`tests/test_regressao_051.py` (10 testes).

- **Segurança, credenciais em redirecionamento:** num redirecionamento para outra origem (esquema, host ou porta), o
  cliente HTTP repassava `Authorization` e `Cookie` passados em `headers=`. Agora `Authorization`,
  `Proxy-Authorization` e `Cookie` ficam só na origem do pedido, e o destino recebe apenas os cookies que o navegador
  tem para ele. Na mesma origem, nada muda.
- **Abas fechadas fora do Vigia:** uma aba fechada por `window.close()`, pelo próprio Chrome ou junto com o contexto
  continuava em `nav.tabs` e em `contexto.pages`, e o conjunto interno de popups vistos só crescia. Agora o aviso do
  Chrome tira a aba de todas as listas e solta os ouvintes dela. Em 200 contextos abertos e fechados, não sobra nada.
- **fill e is_editable por tipo:** `is_editable()` dizia que checkbox, arquivo e range eram editáveis, e `fill()`
  aceitava um checkbox. Agora os dois só valem para campos de texto, número e data, `<textarea>` e contenteditable;
  nos outros, `fill()` falha na hora e diz o método certo. Campos de data recebem o valor pronto.
- **async with com contexto:** `async with await nav.new_context() as ctx` chamava `quit()`, que o contexto não tem, e
  o contexto ficava aberto. Agora chama `close()`.
- **params com #fragmento:** os parâmetros iam para depois do `#` e não chegavam ao servidor. Agora entram na query.
- **User-Agent no cliente HTTP:** depois de `set_user_agent()`, `emulate_device()`, `set_locale()` ou
  `nav.cdp("Emulation.setUserAgentOverride", ...)`, o HTTP continuava com o User-Agent antigo. Agora relê no pedido
  seguinte, sem custo nos outros (0,9 ms por pedido).
- **CI:** o GitHub Actions instala `.[pytest,extrair]` e o teste do Pydantic falha se ele faltar, em vez de pular.

## 0.5.0

Recursos novos de nível mais alto, sem dependência obrigatória nova. Testes em `tests/test_050.py` (21).

- **Localizadores:** `get_by_role`, `get_by_text`, `get_by_label`, `get_by_placeholder`, `get_by_alt_text`,
  `get_by_title`, `get_by_test_id`, `locator`, `filter` (has_text, has, has_not, visible), `nth`, `first`, `last`,
  `and_`, `or_`, `count`, `all`, `wait_for` e `frame_locator`. Atravessam shadow DOM aberto.
- **Espera automática:** antes de clicar ou preencher, o localizador espera o elemento ser um só, ficar visível, parar
  de se mexer, estar habilitado e receber o clique. O erro diz o motivo quando o tempo acaba. Ação que acha vários
  elementos lança `StrictModeViolation`.
- **expect():** `to_be_visible`, `to_have_text`, `to_have_count`, `to_have_value`, `to_have_url` e outros, com
  `not_to_...`, repetindo até passar (5 s por padrão).
- **Contextos:** `nav.new_context()` com várias abas, proxy, user agent, idioma, viewport, cabeçalhos, permissões,
  localização e estado salvo por contexto. Popups e `target=_blank` entram no contexto certo (`expect_page`, `on_page`).
- **HTTP com a sessão:** `nav.http.get/post/put/patch/delete` e `nav.http.download` usam os cookies (inclusive
  HttpOnly), o User-Agent e o proxy do navegador, e devolvem ao navegador os cookies que o servidor mandar. O download
  retoma de onde parou e não sobrescreve. Só biblioteca padrão.
- **Extração:** `extract_all(seletor, campos, schema)` devolve dicionários, objetos Pydantic (extra opcional
  `[extrair]`) ou dataclasses, numa chamada só ao navegador.
- **Assíncrono:** localizadores e `expect` funcionam em `vigia.aio`.
- `import vigia` continua leve: o cliente HTTP e os contextos só carregam quando usados.
- **Memória:** `import vigia` passou de 12,2 para 12,6 MB. A RAM parada do navegador é a mesma da 0.4.6 (163 MB no
  "seguro", 142 MB no "leve"). Em `benchmarks/memoria_05.py`: 2.000 ações com localizadores não mudam a memória do
  Python, 500 pedidos HTTP somam 4 MB uma vez só (0,9 ms por pedido), e 100 contextos abertos e fechados não deixam
  aba, contexto nem thread para trás. Os localizadores soltam no Chrome as referências que usam por dentro.

Correções vindas da revisão da 0.4.6:

- `docs/referencia.md` dizia que o Vigia só foi testado no Linux e que todas as abas dividem um processo de
  renderização. Ele foi testado no Linux e no Windows, e o processo único só vale para o preset "leve".
- A referência agora explica que, numa rajada maior do que o ouvinte consegue tratar, as mensagens de console mais
  antigas são descartadas (e contadas), enquanto navegação, abas, alertas e downloads nunca são.
- `benchmarks/estresse_eventos.py` grava qual leitor de JSON foi usado. O resultado da 0.4.6 (pior resposta de 170 ms)
  foi com o json da biblioteca padrão, sem o orjson.
- **Benchmark:** o DrissionPage, quando falha, e o Helium deixavam processos do navegador abertos fora da árvore
  medida. Eles dividem a memória compartilhada e baixavam o PSS de quem era medido depois, então o Helium no modo
  shell aparecia com 200 MB, mas usa 243 MB. O `run.py` agora fecha essas sobras e avisa quando já há um navegador
  aberto antes de medir. O Helium foi medido de novo nos dois modos.


## 0.4.6 (versão corretiva)

Corrige os pontos da sexta revisão da 0.4.5, sem recursos novos. Cada correção tem um teste em
`tests/test_regressao_046.py`.

- **Itens mortos na fila de entrada:** com um evento crítico normal pendente, cada evento prioritário consumido deixava
  um item morto numa estrutura auxiliar (10.000 prioritários: 10.001 itens guardados para 1 vivo). A fila foi refeita:
  cada estrutura auxiliar só guarda um tipo de item e é consumida na ordem, e os itens descartados com a thread de
  despacho parada são compactados quando passam dos vivos. No mesmo teste, ficam 1 ou 2 itens guardados.
- **Justiça:** eventos prioritários seguidos podiam deixar a fila normal parada para sempre (em 5.000 prioritários, o
  normal nunca saiu). Agora, a cada 8 prioritários seguidos, sai um da fila normal.
- **Métricas:** `nav.fila_eventos()["entrada_estruturas"]` mostra o tamanho real de cada estrutura interna, inclusive os
  itens mortos, e `entrada_compactacoes` conta as compactações.
- **Pico de 3,3 s nas respostas:** a causa era a checagem de UTF-8 do websocket-client, feita em Python puro para cada
  mensagem. Numa rajada de 50.000 eventos, a resposta ficava atrás de milhares de mensagens sendo checadas. O Chrome sempre
  manda UTF-8 válido, então a checagem foi desligada: o pior caso caiu de 3,2 s para cerca de 0,2 s.
- **Acelerador opcional:** com `pip install vigia-browser[rapido]` (instala o orjson), o JSON do Chrome é lido cerca de 3
  vezes mais rápido e o pior caso cai para cerca de 75 ms. Sem ele, tudo funciona com o json da biblioteca padrão.
- Os resultados de estabilidade, estresse, abas e comparação foram refeitos com a 0.4.6.

## 0.4.5 (versão corretiva)

Corrige o ponto da quinta revisão da 0.4.4, sem recursos novos. Cada correção tem um teste em
`tests/test_regressao_045.py`.

- **A leitura do Chrome nunca espera.** Na 0.4.4, com a fila comum cheia, a thread que lê o Chrome esperava até 1 s por
  evento, e ela também entrega as respostas dos comandos: com um ouvinte travado e 200 requisições, uma resposta de
  comando não chegou em 60 s. Agora a leitura só coloca o evento na fila e volta a ler; as respostas saem na hora (1 ms no
  mesmo teste).
- **Eventos críticos e descartáveis.** Navegação, alertas, abas, downloads e o início e fim de cada requisição nunca são
  descartados. Os descartáveis (detalhes de rede, console, quadros de screencast) têm limite; acima dele, o mais antigo sai
  e é contado. Os críticos têm um teto de segurança de 10 vezes o limite, só para a memória nunca crescer sem fim.
- **Prioridade.** Eventos de navegação, abas, alertas e downloads saem antes dos outros. Com um ouvinte lento recebendo
  50.000 console.log de uma aba, outra aba navega em 62 ms (antes: 10 s).
- **Eventos repetitivos são juntados:** progresso de download (fica o mais novo), quadros de screencast (o que sai é
  confirmado ao Chrome, para ele não parar de mandar), dados recebidos de uma requisição (somados) e mudanças de aba.
- **Limite configurável:** `Navegador(fila_entrada=10000)`.
- **Métricas:** `nav.fila_eventos()` separa handlers `rodando` (no máximo 16) e `esperando`, com os picos, e a fila de entrada
  em críticos, descartáveis, juntados e descartados.
- **route() com glob pausa só o que casa.** Antes o Chrome pausava todas as requisições, e cada imagem e script passava pelo
  Python. Com routes só de glob (`*` e `?`), agora ele pausa só as URLs que casam. Com 50 abas navegando, os handlers
  esperando caíram de 483 para 5. Com regex, função ou `authenticate()`, continua pausando tudo.
- Novos scripts para testes longos: `benchmarks/estabilidade.py --horas 8`, `benchmarks/abas.py` (1, 10 e 50 abas) e
  `benchmarks/estresse_eventos.py` (dezenas de milhares de eventos com um ouvinte lento).

## 0.4.4 (versão corretiva)

Corrige o ponto da quarta revisão da 0.4.3. Cada correção tem um teste em `tests/test_regressao_044.py`.

- **Fila de entrada de eventos:** a thread de despacho esperava até 2 s por uma vaga de handler, e enquanto isso todos os
  eventos se acumulavam numa fila sem limite. Numa rajada de 600 requisições com handlers lentos, a fila chegou a 579 eventos
  e uma navegação comum em outra aba não terminava (TimeoutError depois de 20 s). Agora:
  - os eventos de handler (route, autenticação, expose_function) vão direto da leitura para o grupo de threads, sem
    passar pela fila comum, e nenhuma thread espera vaga. Sem vaga, a resposta padrão sai na hora;
  - a fila de espera dos handlers ficou maior (`fila_eventos=1024`), porque agora é ela que segura a rajada;
  - a fila comum tem limite (10.000 eventos). Se um ouvinte seu travar a thread de despacho e ela encher, a leitura espera
    até 1 s e depois descarta e conta o evento, sem parar de ler as respostas do Chrome.
  Na mesma rajada, a fila de entrada não passa de 5 eventos e a outra aba navega em 67 ms.
- `nav.fila_eventos()` mostra também `entrada`, `entrada_pico`, `entrada_descartados`, `entrada_limite` e `em_uso_pico`.
- Novo `benchmarks/estresse_handlers.py`: milhares de requisições interceptadas por um handler lento, medindo os picos das
  filas e da RAM e se outra aba continua navegando.
- `benchmarks/estabilidade.py` agora libera os caches do Chrome no fim e mede de novo, para separar cache de vazamento.

## 0.4.3 (versão corretiva)

Corrige os três pontos de uma terceira revisão da 0.4.2, sem recursos novos. Cada correção tem um teste em
`tests/test_regressao_043.py`, junto com testes de estresse dos handlers.

- **Prazos dos handlers:** cancelar um prazo que já tinha vencido deixava o código guardado para sempre, e
  `fila_eventos()` podia mostrar prazos negativos. Agora o relógio guarda só os prazos ativos, e os cancelados saem da
  fila interna; com 20.000 prazos cancelados, ela não passa de 130 itens. `fila_eventos()` mostra também `prazos_guardados`.
- **expose_function com a fila cheia:** a chamada era descartada e a Promise na página nunca terminava. Agora ela é
  rejeitada com um erro que diz que a fila estava cheia.
- **Fila cheia:** antes de usar a resposta padrão, o evento espera até 2 s por uma vaga. Numa rajada, os handlers
  continuam valendo; só um handler travado por muito tempo faz a requisição seguir sem ele.
- **Resposta de route que falha no envio:** a requisição ficava marcada como respondida, e o prazo não a soltava mais.
  Agora ela tem um estado intermediário (`req.estado`: livre, enviando, respondida). Se o envio falhar, volta a ficar
  livre: o Vigia a deixa seguir, ou o prazo faz isso.
- **Estabilidade:** novo `benchmarks/estabilidade.py`, que faz milhares de navegações seguidas e registra a RAM, as threads,
  os ouvintes e as filas ao longo do tempo.
- **Benchmarks:** refeitos com a 0.4.3 no modo padrão e no modo shell.

## 0.4.2 (versão corretiva)

Corrige os quatro pontos de uma segunda revisão da 0.4.1. A API continua a mesma; só ganhou opções.
Cada correção tem um teste em `tests/test_regressao_042.py`.

- **Arquivo de sessão:** `save_storage_state()` grava num temporário e troca de uma vez. O arquivo fica só do dono (0600)
  mesmo quando já existia com outra permissão, e um erro no meio não estraga o arquivo anterior.
- **Navegação em SPA:** `expect_navigation()` reconhece navegação sem recarregar (mudança de hash, `history.pushState()` e
  `history.replaceState()`), pelo evento `Page.navigatedWithinDocument`. Ele devolve um objeto com `url` e `mesmo_documento`.
- **Downloads:** a consulta interna de downloads usa a mesma trava das outras threads.
- **Fila dos handlers:** a fila de eventos de `route()`, autenticação e `expose_function()` tem limite
  (`Navegador(fila_eventos=256)`). Cheia, a requisição segue sem passar pelo handler, em vez de acumular memória.
  Cada handler de `route()` tem prazo (`Navegador(prazo_route=30)`); passou, a requisição segue sem mudança e o que o
  handler responder depois é ignorado. `nav.fila_eventos()` mostra o uso e os contadores.
- **Testes:** os scripts de teste agora terminam com erro quando algum teste falha, então o GitHub Actions fica vermelho de
  verdade. Antes ele ficava verde mesmo com falhas.

## 0.4.1 (versão corretiva)

Corrige os problemas apontados numa auditoria do código da 0.4.0. A API continua a mesma; só o preset padrão mudou.
Cada correção tem um teste em `tests/test_regressao_041.py`.

### Segurança
- **O preset padrão agora é `"seguro"`**: mantém o sandbox e o isolamento de sites do Chrome.
  O `"leve"` (menos RAM, sem isolamento de sites e, no Linux, sem o sandbox) só é usado quando você pede: `Navegador(preset="leve")`.
- **Limite de processos de renderização configurável**: `Navegador(limite_renderizadores=N)`. No "seguro" o padrão é o do Chrome
  (normalmente um processo por aba); no "leve" é 1. O `--renderer-process-limit=1` não vem mais em todos os presets.
- Rodando como root no Linux, o Chrome só abre sem o sandbox; agora o Vigia avisa (`RuntimeWarning`) em vez de tirar em silêncio.
- O arquivo de `save_storage_state()` é criado com permissão só do dono (0600) no Linux e no Mac.

### Abas e contextos
- `close_tab()` agora apaga o contexto anônimo (`Target.disposeBrowserContext`) e remove todos os ouvintes de eventos da aba.
  Antes, cada aba anônima fechada deixava o contexto e os ouvintes para trás (a fixture `aba` do pytest acumulava um por teste).
- Fechar a última aba abre uma em branco, para o navegador continuar usável.

### Navegação
- `get(url, timeout=...)` lança `TimeoutError` quando passa do prazo (antes seguia em frente em silêncio).
- A espera agora segue o `loaderId` da própria navegação (eventos de ciclo de vida do Chrome), então um "load" de uma página
  anterior não encerra a espera antes da hora.
- `wait_load()` também lança `TimeoutError` e acompanha a navegação certa.
- Novo `expect_navigation()`: `with nav.expect_navigation(): botao.click()` espera a navegação que o clique provocar, sem depender de tempo.

### Elementos
- Um elemento removido da página agora lança `StaleElementReferenceException` em qualquer uso (antes o texto continuava acessível).

### Downloads e sessão
- `wait_download()` não perde mais um download que terminou antes da chamada; cada download é entregue uma vez só.
- Downloads em abas anônimas vão para a mesma pasta.
- `save_storage_state()` e `load_storage_state()` usam os cookies do contexto da aba atual (o normal ou o anônimo).
  Eles não guardam sessionStorage nem IndexedDB; isso agora está documentado.

### Conexão com o Chrome (CDP)
- Se o envio de um comando falha, ele lança `CDPError` na hora e não deixa nada pendurado.
- Uma mensagem inválida do Chrome é ignorada (com aviso no log) em vez de derrubar a leitura.
- Handlers lentos de `route()`, autenticação e `expose_function()` rodam num grupo de threads: um handler lento não atrasa
  mais os outros eventos nem as outras requisições.
- Os avisos internos usam o módulo `logging` (logger `vigia`) em vez de `print`.

### Projeto
- Python 3.10 ou mais novo (o GitHub Actions não tem mais o 3.9 no Ubuntu); testes em 3.10 e 3.13, no Linux e no Windows.
- `vigia-instalar --driver` baixa o chromedriver da mesma versão (só para comparar com o Selenium).
- Pasta `benchmarks/` com o benchmark completo: `python benchmarks/run.py --runs 10`. Mede o Vigia contra Selenium, Playwright,
  Puppeteer, SeleniumBase, chromedp, DrissionPage e Helium; os resultados ficam em `benchmarks/resultados/`.
- Tabelas do README e do site refeitas com essa medição (mediana de 10 rodadas, preset padrão "seguro").
- O CI libera o sandbox do Chrome no Ubuntu (AppArmor) antes dos testes.

## 0.4.0
- Primeira versão publicada como `vigia-browser`.
