import puppeteer from 'puppeteer-core';
import { readFile, writeFile } from 'node:fs/promises';

const browser = await puppeteer.connect({ browserURL: 'http://127.0.0.1:9222' });
await browser.setCookie({ name: 'sessao', value: 'abc123', domain: 'site.com' });
const page = await browser.newPage();
await page.goto('https://site.com/perfil');
console.log(await page.$eval('#quem', el => el.textContent));

// guarda a sessão para a próxima execução
await writeFile('sessao.json', JSON.stringify(await browser.cookies()));
// ...e depois carrega de volta
await browser.setCookie(...JSON.parse(await readFile('sessao.json', 'utf8')));
await page.close();
await browser.disconnect();
