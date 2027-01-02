# Benchmarks do Vigia

Compara o Vigia com Selenium, Playwright, Puppeteer, SeleniumBase, Cypress, chromedp, DrissionPage e Helium
na mesma máquina, com o mesmo Chrome e as mesmas páginas. Um comando:

```
python benchmarks/run.py --runs 10
```

(ou `python -m benchmarks --runs 10`, rodando da raiz do repositório)

## O que é medido

| Medida | Como |
|---|---|
| RAM parado | soma da memória de todos os processos: o Python/Node/Go, o driver (chromedriver, o processo Node do Playwright) e o Chrome. PSS no Linux, USS no Windows e no Mac. 1,5 s depois de abrir. |
| Pico de RAM | maior soma durante o carregamento de uma página pesada (120 imagens, 3.000 linhas, JS rodando) |
| Abrir | tempo até o navegador estar pronto para receber comandos |
| Executar JS, achar e ler, clicar, digitar, navegar | mediana de 200 repetições (100 para digitar, 40 para navegar) dentro de cada rodada |
| Instalação | MB da biblioteca e das dependências dela (sem o navegador, o Python ou o Node) |

Cada número é a **mediana das rodadas** (padrão 10, mais 1 de aquecimento descartada).
O JSON e o CSV trazem também o 1º e o 3º quartil e o mínimo e o máximo de cada medida.

As rodadas são intercaladas: uma de cada biblioteca por vez, e cada volta começa por uma biblioteca diferente. Assim,
se a máquina ficar mais lenta no meio, todas pagam por isso. Uma rodada que passa de `--prazo` segundos (padrão 600) é
encerrada, a biblioteca sai das rodadas seguintes, e o motivo fica no campo `erro` do resultado.

Os números guardados em `resultados/` são anteriores a isso e têm dois limites: cada biblioteca foi medida inteira antes
da seguinte, e nem todas na mesma sessão (o Vigia e o Helium foram medidos de novo depois das outras; veja o campo
`nota` do JSON). Diferenças pequenas entre duas bibliotecas, como as de menos de 1 ms, não querem dizer nada.

As páginas são servidas por um servidor local (`paginas.py`), então a internet não interfere.

### Como cada biblioteca faz cada comando

| | Achar e ler | Clicar | Digitar |
|---|---|---|---|
| Vigia | `find_element(By.ID).text` | `find_element(...).click()` | `send_keys("abc")` |
| Selenium, Helium, SeleniumBase | API de cada um, via chromedriver | idem | idem |
| Playwright | `locator("#b").inner_text()` | `locator("#b").click()` | `locator("#i").fill("abc")` |
| Puppeteer | `page.$eval("#b", e => e.innerText)` | `page.click("#b")` | `page.type("#i", "abc")` |
| chromedp | `Text(CSS("#b"))` | `Click(CSS("#b"))` | `SendKeys(CSS("#i"), "abc")` |
| DrissionPage | `ele("#b").text` | `ele("#b").click()` | `ele("#i").input("abc")` |
| Cypress | `cy.get("#b").invoke("text")` | `cy.get("#b").click()` | `cy.get("#i").type("abc")` |

Playwright, Puppeteer e SeleniumBase checam se o elemento está visível e parado antes de clicar, o que torna o clique mais lento
e mais seguro. O Vigia checa visibilidade e se há algo por cima, mas não espera animações terminarem.

### Modos

- `--modo padrao` (padrão): cada biblioteca com o navegador que ela usa por padrão. Selenium, Puppeteer, chromedp,
  SeleniumBase, DrissionPage e Helium usam o Chrome completo sem janela; Playwright e Vigia usam o chrome-headless-shell.
- `--modo shell`: todas no chrome-headless-shell, para comparar só o custo da biblioteca. O DrissionPage não conecta no
  headless-shell e o Cypress usa o navegador dele, então os dois ficam fora deste modo.
- No modo padrão, o Chrome completo pesa bem mais que o headless-shell, e o peso dele mudou de uma medição para outra na
  mesma máquina (cerca de 90 MB entre a medição da 0.4.1 e a da 0.4.3, com a parte das bibliotecas igual). Por isso o
  modo shell é o melhor para comparar as bibliotecas entre si.
- O Vigia aparece duas vezes: `vigia` (preset padrão, "seguro") e `vigia-leve` (`preset="leve"`).

## Preparar (Linux ou Windows)

1. O navegador, da mesma versão para os três:

   ```
   pip install vigia-browser
   vigia-instalar --versao 159.0.8154.36
   vigia-instalar --completo --versao 159.0.8154.36
   vigia-instalar --driver --versao 159.0.8154.36
   ```

   Ou passe `--shell`, `--chrome` e `--driver` com os caminhos que você já tem.

2. As bibliotecas que você quer comparar (as que faltarem são puladas com aviso):

   ```
   pip install selenium playwright seleniumbase DrissionPage helium psutil
   ```

   Para Puppeteer: com o Node instalado, `npm install puppeteer-core` dentro de `benchmarks/`.
   Para chromedp: com o Go instalado, o `run.py` compila `benchmarks/chromedp` sozinho.
   Para Cypress: com o Node instalado, `npm install` dentro de `benchmarks/cypress` (baixa também o binário do Cypress;
   se não baixar, rode `npx cypress install` ali). Confira com `npx cypress verify`.

3. Para medir cada biblioteca num ambiente virtual próprio (instalação mais justa):
   `--python playwright=caminho/do/venv/bin/python` (pode repetir para cada uma).

O Vigia medido é o desta pasta, mesmo que o Python tenha outra versão instalada. Para medir a instalada num ambiente
virtual, use `--python vigia=caminho/do/venv/bin/python`.

Resultados em `benchmarks/resultados/concorrentes_<modo>.json` e `.csv`.

## Estabilidade

```
python benchmarks/estabilidade.py --navegacoes 10000
```

Faz milhares de navegações seguidas num navegador só. Em cada uma, abre uma página, clica, e a página faz uma
requisição que um `route()` responde. A cada 10 há uma navegação sem recarregar (pushState), a cada 100 uma página
pesada, e a cada 500 uma aba anônima que abre e fecha. A cada 200 navegações (`--amostra`), guarda a RAM do Python e do
Chrome, as threads, os ouvintes de eventos e as filas. O resultado fica em `benchmarks/resultados/estabilidade.json`, com a
inclinação da RAM em MB a cada 1.000 navegações. O script termina com erro se alguma navegação falhar.

## Estresse dos handlers

```
python benchmarks/estresse_handlers.py --requisicoes 10000 --simultaneas 1000 --handler-ms 200
```

A página faz milhares de requisições, mantendo `--simultaneas` abertas ao mesmo tempo, e um `route()` responde cada uma
depois de `--handler-ms`. Mede os picos da fila de entrada e dos handlers, a RAM do Python e do Chrome, quantas passaram pelo
handler e quantas seguiram sem ele, e o tempo de uma navegação comum em outra aba no meio da rajada. O resultado fica em
`benchmarks/resultados/estresse_handlers.json`. Com 10.000 abertas ao mesmo tempo, o próprio Chrome falha a maior parte delas
(`Failed to fetch`), mesmo sem interceptar nada; por isso o padrão é 1.000 simultâneas.

## Testes longos

Estes rodam por muito tempo e servem para o seu PC ou uma VPS. Os resultados vão para `benchmarks/resultados/`.

| Script | O que faz |
|---|---|
| `estabilidade.py --horas 8 --amostra 1000` | navega sem parar por 8 horas; salva o parcial a cada 10 amostras (`.parcial`) |
| `abas.py --abas 1,10,50 --minutos 30` | RAM com 1, 10 e 50 abas paradas; depois todas navegando ao mesmo tempo |
| `estresse_eventos.py --eventos 50000` | dezenas de milhares de eventos com um ouvinte lento: comandos e outra aba continuam rápidos? |
| `memoria_05.py` | memória dos recursos da 0.5: import, 2.000 ações com localizadores, 500 pedidos HTTP e 100 contextos abertos e fechados |
| `estresse_handlers.py --requisicoes 10000` | milhares de requisições interceptadas por um handler lento |

Numa VPS de 1 GB, use `--preset leve` no `abas.py` e menos abas (ex.: `--abas 1,10,25`) se a memória apertar.

## Como o Cypress é medido

O Cypress roda os testes dentro do próprio executor, sem uma API que um script de fora chame comando a comando.
Por isso o `w_cypress.js` inicia `cypress run` com o spec `benchmarks/cypress/bench.cy.js`, que faz as mesmas operações dos
outros medidores e avisa o `w_cypress.js` em cada ponto de medição por uma conexão HTTP local.

- Navegador: o padrão do Cypress, o Electron que vem com ele, sem janela. Só entra no modo `padrao`.
- Abrir: do início até o spec começar a rodar, o que inclui a partida do Cypress e do navegador dele.
- Cada operação é medida com `cy.then()` antes e depois, então inclui a fila de comandos do Cypress.
- A RAM soma o Node que inicia o Cypress, o processo do Cypress e o navegador dele.
- Uma rodada do Cypress demora bem mais que as outras (são cerca de 2.800 comandos do Cypress).

## Conferência da 0.5.2

`resultados/conferencia_052.json` traz o Vigia 0.5.2 e o chromedp medidos na mesma hora, no modo shell, com a máquina mais
lenta que na tabela do README (chromedp com 6 rodadas, Vigia com 10):

| | RAM parado | Pico | Clicar | Achar e ler | Executar JS |
|---|---|---|---|---|---|
| Vigia 0.5.2 | 160 MB | 332 MB | 5,3 ms | 2,5 ms | 1,0 ms |
| chromedp | 150 MB | 316 MB | 6,1 ms | 2,2 ms | 0,5 ms |

A RAM não mudou. O clique subiu 30% no Vigia e 21% no chromedp; achar e ler subiu 105% no Vigia e 45% no chromedp. Nessa
medição, achar e ler e executar JS foram mais rápidos no chromedp.

## Resultados longos (0.5.1, ainda valem para a 0.5.2)

Os arquivos estão em `resultados/`. Dois pontos da revisão da 0.5.1 pedem explicação:

- **10.000 navegações, 0 erro.** A RAM total foi de 245 MB para 410 MB, uma inclinação de 11,16 MB a cada 1.000
  navegações. Quase tudo é cache do próprio Chrome (cache de páginas, de ida e volta e de código compilado): depois de
  liberar esses caches e o lixo do JavaScript (o script pede coleta de lixo, limpa o cache e simula pouca memória), o
  total volta para 271 MB. O Python cresceu 0,03 MB a cada 1.000 navegações, e threads,
  ouvintes e comandos pendentes terminaram iguais ao início. Num processo que roda por dias, reabrir o navegador de
  vez em quando devolve essa memória.
- **50 abas navegando ao mesmo tempo: não passou nesta máquina.** Das 6.242 navegações, 58 estouraram o prazo, e o
  Chrome chegou a 7,6 GB. Os erros vêm todos da página pesada, que as 50 abas carregam juntas a cada 100 navegações:
  50 páginas pesadas em 4 núcleos não carregam em 30 s. Com páginas leves, 50 abas trabalhando juntas passam (teste
  T013 da suíte em `tests/ultimate`, 8,5 s). Para muitas abas com páginas pesadas, limite quantas carregam de uma vez
  (por exemplo, 10) ou use uma máquina com mais núcleos e memória.

## O que não foi medido

- Execução por 8 ou 24 horas: o script existe (`estabilidade.py --horas 8`), mas não rodou nesta máquina.
- Windows: o GitHub Actions roda os testes funcionais, não os benchmarks.

## Limites

- O pico de RAM é o maior valor visto em leituras a cada 0,15 s, mais o tempo de ler a memória de cada processo. Um pico
  mais curto que isso não aparece, e a leitura gasta CPU enquanto a página pesada carrega, igual para todas.
- Como usuário comum no Linux, o kernel não deixa ler o PSS dos processos no sandbox do Chrome. O script usa o RSS
  deles, que é maior, avisa no fim e guarda quantos foram em `processos_medidos_por_rss`. Só o Vigia roda com sandbox
  nesse caso (os outros medidores passam `--no-sandbox`), então compare a RAM rodando como root.

- Números de uma máquina de nuvem (Linux, 4 núcleos, 16 GB, sem GPU). Na sua máquina eles mudam; rode o script.
- Como root no Linux, todos os navegadores rodam com `--no-sandbox` (o Chrome exige). Como usuário comum, o resultado do
  preset "seguro" do Vigia inclui o sandbox.
