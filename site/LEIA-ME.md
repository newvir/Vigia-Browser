# Site do Vigia (GitHub Pages)

O workflow `.github/workflows/pages.yml` monta esta pasta e publica em https://newvir.github.io/Vigia-Browser/ a cada
push na `main` que mexa no site, nos relatórios da suíte, nos resultados dos benchmarks ou na versão do pacote.
Uma vez só, no GitHub: Settings > Pages > Build and deployment > Source: GitHub Actions.

## Montar na sua máquina

```
pip install openpyxl
python site/build.py saida-do-site
```

Abra `saida-do-site/index.html` no navegador.

## O que fica onde

- `i18n/<idioma>.json`: todos os textos (en, pt, es, zh, ja, hi, ru, fr, de, ko). Todas as línguas têm as mesmas chaves.
- `cmp.py`: os números da tabela de comparação, tirados de `benchmarks/resultados/concorrentes_padrao.json`.
- `tpl/`: as páginas; `base.css` e `extra.css`: o visual; `vigia.js`: o script; `img/`: as imagens.
- `docs/` e `snip/`: os exemplos de código.
- A versão no rodapé e na página Sobre vem de `vigia/__init__.py`, e a seção de testes vem de `tests/ultimate/reports`
  (as três escalas e os destaques da escala completa), então ela se atualiza quando os relatórios mudam.
- `atualizar_textos_053.py`: o script que atualizou os textos para a 0.5.3 (fica como registro).
