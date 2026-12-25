# Mudanças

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
