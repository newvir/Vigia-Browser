# Benchmarks do Vigia

Compara o Vigia com Selenium, Playwright, Puppeteer, SeleniumBase, chromedp, DrissionPage e Helium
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

Playwright, Puppeteer e SeleniumBase checam se o elemento está visível e parado antes de clicar, o que torna o clique mais lento
e mais seguro. O Vigia checa visibilidade e se há algo por cima, mas não espera animações terminarem.

### Modos

- `--modo padrao` (padrão): cada biblioteca com o navegador que ela usa por padrão. Selenium, Puppeteer, chromedp,
  SeleniumBase, DrissionPage e Helium usam o Chrome completo sem janela; Playwright e Vigia usam o chrome-headless-shell.
- `--modo shell`: todas no chrome-headless-shell, para comparar só o custo da biblioteca.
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

3. Para medir cada biblioteca num ambiente virtual próprio (instalação mais justa):
   `--python playwright=caminho/do/venv/bin/python` (pode repetir para cada uma).

Resultados em `benchmarks/resultados/concorrentes_<modo>.json` e `.csv`.

## O que não foi medido

- **Cypress:** roda os testes dentro do próprio executor e do próprio navegador, sem uma API que um script de fora chame
  comando a comando. Dá para medir a RAM de uma suíte, mas não a latência de cada comando do mesmo jeito.
  Além disso, o download do binário do Cypress (download.cypress.io) foi bloqueado no ambiente onde estes números foram medidos.
- Concorrência (muitas abas ao mesmo tempo) e execução por horas ficam para a 0.5.

## Limites

- Números de uma máquina de nuvem (Linux, 4 núcleos, 16 GB, sem GPU). Na sua máquina eles mudam; rode o script.
- Como root no Linux, todos os navegadores rodam com `--no-sandbox` (o Chrome exige). Como usuário comum, o resultado do
  preset "seguro" do Vigia inclui o sandbox.
