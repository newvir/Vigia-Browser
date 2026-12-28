import puppeteer from 'puppeteer-core';

const browser = await puppeteer.connect({ browserURL: 'http://127.0.0.1:9222' });
const page = await browser.newPage();
await page.goto('https://site.com/login');
await page.type('#usuario', 'ana');
await page.type('#senha', process.env.SITE_SENHA);
await page.click('button[type=submit]');
const painel = await page.waitForSelector('.painel', { visible: true, timeout: 10_000 });
console.log(await painel.evaluate(el => el.textContent));
await page.screenshot({ path: 'painel.png' });
await page.close();
await browser.disconnect(); // o navegador do Vigia continua aberto
