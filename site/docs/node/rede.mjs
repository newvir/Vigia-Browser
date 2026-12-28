import puppeteer from 'puppeteer-core';

const browser = await puppeteer.connect({ browserURL: 'http://127.0.0.1:9222' });
const page = await browser.newPage();
await page.setRequestInterception(true);
page.on('request', req => {
  if (req.url().includes('/api/produtos')) {
    // responde a API com dados falsos, sem tocar no servidor
    req.respond({ contentType: 'application/json', body: JSON.stringify([{ nome: 'Produto de teste' }]) });
  } else if (req.url().endsWith('.png')) {
    req.abort(); // bloqueia imagens
  } else {
    req.continue();
  }
});
await page.goto('https://site.com/produtos');
const li = await page.waitForSelector('#lista li');
console.log(await li.evaluate(el => el.textContent));
await page.close();
await browser.disconnect();
