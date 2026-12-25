# Vigia Ultimate Test Suite (T001 a T035)

Testes de interação, navegação, concorrência, carga, falhas e segurança. Tudo roda com servidores locais
(`fixtures/servidor.py`), um simulador de Chrome que falha de propósito (`fixtures/cdp_falso.py`) e um proxy que deixa
a rede lenta, perde conexões ou cai (`fixtures/rede.py`). Nada depende de sites externos.

```
pip install psutil
python tests/ultimate/rodar.py --chrome CAMINHO                          # tudo, escala pequena
python tests/ultimate/rodar.py --chrome CAMINHO --grupo D --escala media
python tests/ultimate/rodar.py --chrome CAMINHO --teste T013 --escala completa --limite-chrome-mb 4000
python tests/ultimate/rodar.py --chrome CAMINHO --saida nova --comparar anterior
```

| Grupo | Testes |
|---|---|
| A, interação e localizadores | T001 a T005 |
| B, navegação e recursos | T006 a T010 |
| C, concorrência | T011 a T015 |
| D, requisições e eventos em massa | T016 a T020 |
| E, falhas e recuperação | T021 a T028 |
| F, segurança e funcionalidades | T029 a T035 |

## Regras

- Cada teste roda sozinho (`--teste`) e tem três escalas: `pequena` (cabe numa VPS de 1 GB), `media` e `completa`
  (os volumes do plano: 500 ciclos de navegador, 10.000 navegações, 50 abas, 50.000 requisições, 100.000 mensagens).
- Antes de cada etapa pesada, a suíte confere a RAM livre (`--reserva-mb`, padrão 512) e marca o teste como
  inconclusivo se faltar. `--limite-chrome-mb` interrompe o teste se o Chrome passar do limite.
- Aprovado só quando todos os critérios do teste passam e, no fim, não sobra processo do Chrome, thread a mais, comando
  esperando resposta ou falha inesperada. Falhas provocadas de propósito são contadas à parte e não reprovam.
- Evento descartado pelo limite da fila é contado como descarte, nunca como processado.
- Teste que não pode rodar na máquina fica como inconclusivo, nunca como aprovado (o T035 fica inconclusivo fora do
  Windows, por exemplo).

## Saída

Em `--saida` (padrão `tests/ultimate/reports`):

- `json/T0xx.json`: ambiente (versões do Vigia, Python e Chrome, sistema, processador, RAM), critérios, métricas,
  latências (média, p50, p95, p99), amostras de memória do Python e do Chrome, CPU, threads, ouvintes, filas, comandos
  pendentes, eventos descartados e exceções.
- `csv/consolidado.csv`: uma linha por teste.
- `raw/excecoes.log`: as exceções, separadas entre esperadas e inesperadas.
- `final_report.html`: a tabela de resultados, gráficos de memória e latência de cada teste e, com `--comparar`, o que
  mudou em relação à rodada anterior.

## Resultados guardados aqui

`reports/` traz a rodada da 0.5.2 na escala pequena, `reports/media/` a escala média e `reports/completa/` os testes de
carga na escala completa, todos numa máquina Linux de 4 núcleos e 16 GB.
