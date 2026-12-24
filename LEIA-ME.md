# Site do Vigia (GitHub Pages)

Tudo nesta pasta é o site pronto. O workflow `.github/workflows/pages.yml` do repositório do Vigia publica a pasta `site/` a cada push na `main`.

## Idiomas

- Raiz (`index.html`, `about.html`, `migrate.html`): inglês, que é também o `x-default` do hreflang.
- `pt/`, `es/`, `zh/`, `ja/`, `hi/`, `ru/`, `fr/`, `de/`, `ko/`: as outras versões, com as mesmas páginas.
- Na primeira visita à raiz, o navegador vai para o idioma do sistema da pessoa, se existir uma versão dele. Quem escolhe um idioma no menu fica com ele (guardado em `localStorage`).
- `404.html` é um só e troca o texto pelo idioma da URL ou do navegador.
- Os exemplos de código são os mesmos em todos os idiomas.

## Tabela de comparação

Cada idioma tem `compare.csv` e `compare.xlsx` com a mesma tabela do site. Os números vêm de `benchmarks/run.py --runs 10` (Vigia 0.4.1 no preset "seguro" e 7 concorrentes); o Cypress aparece como "não medido" porque o binário dele não pôde ser baixado na máquina de teste. Os dados completos, com a variação, ficam em `benchmarks/resultados/` no repositório.

## Para mudar o site

O código-fonte fica em `fonte/`:

- `i18n/<idioma>.json`: todos os textos de cada idioma.
- `cmp.py`: os dados da tabela de comparação.
- `tpl/`: as páginas, `base.css` + `extra.css`: o visual, `vigia.js`: o script.
- `docs/` e `snip/`: os exemplos de código.

Para gerar de novo: `python3 build.py <pasta-de-saída>`. Para hreflang com endereço completo, preencha `BASE_URL` no `build.py` com o endereço do GitHub Pages.
