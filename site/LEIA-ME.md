# Site do Vigia (GitHub Pages)

O workflow `.github/workflows/pages.yml` monta esta pasta e publica em https://newvir.github.io/Vigia-Browser/ a cada
push na `main` que mexa no site, nos relatórios da suíte, nos resultados dos benchmarks ou na versão do pacote.
Uma vez só, no GitHub: Settings > Pages > Build and deployment > Source: GitHub Actions.

## Montar na sua máquina

```
pip install openpyxl
python site/build.py saida-do-site
```

Roda no Python 3.10 ou mais novo, e dois builds do mesmo código saem iguais.
Abra `saida-do-site/index.html` no navegador.

## O que fica onde

- `i18n/<idioma>.json`: todos os textos (en, pt, es, zh, ja, hi, ru, fr, de, ko). Todas as línguas têm as mesmas chaves.
- `cmp.py`: a tabela de comparação. Os números vêm direto de `benchmarks/resultados/concorrentes_padrao.json` (cada uma no
  seu navegador) e `concorrentes_shell.json` (todas no mesmo); os vereditos são escritos à mão. A versão do Vigia vem do
  pacote, e a data dela, de `LANCAMENTOS`: acrescente a data ao publicar uma versão.
- `tpl/`: as páginas; `base.css` e `extra.css`: o visual; `img/`: as imagens.
- `render.py`: escreve no HTML os recursos, o tutorial, os exemplos, a comparação e o `<head>` (canonical, Open Graph, dados
  estruturados, `sitemap.xml`). Tudo aparece sem JavaScript; `vigia.js` só cuida de abas, filtros, cópia, menu e tema.
- `fontes/` e `fontes.css`: as fontes, servidas pelo próprio site. As `-ja` só têm os caracteres de `i18n/ja.json`: um
  ideograma novo aparece na fonte do sistema até o recorte ser refeito (`pyftsubset FONTE --text-file=... --flavor=woff2`).
- `tests/test_060_site_ui.py --chrome CAMINHO` confere a interface no navegador.
- `docs/` e `snip/`: os exemplos de código, com comentários em português. Fora do pt, o build troca cada comentário pelo
  de `docs/comentarios_en.json` e para com erro se faltar algum.
- Os números dentro dos textos (`cifras`, `desc`, `ficha`...) são escritos à mão. Depois de mexer em textos, números ou
  exemplos, rode `python tests/test_060_site_conteudo.py --chrome CAMINHO`, que confere tudo contra os dados.
- A versão no rodapé e na página Sobre vem de `vigia/__init__.py`, e a seção de testes vem de `tests/ultimate/reports`
  (as três escalas e os destaques da escala completa), então ela se atualiza quando os relatórios mudam.
- `atualizar_textos_053.py`: o script que atualizou os textos para a 0.5.3 (fica como registro).
