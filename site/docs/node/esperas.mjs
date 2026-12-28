import puppeteer from 'puppeteer-core';

const browser = await puppeteer.connect({ browserURL: 'http://127.0.0.1:9222' });
const page = await browser.newPage();
await page.goto('https://site.com/produtos');
// espera um elemento existir
await page.waitForSelector('#lista li', { timeout: 10_000 });
// espera uma condição em JavaScript
await page.waitForFunction(() => document.querySelector('#status').textContent === 'pronto');
// espera a rede ficar parada por meio segundo
await page.waitForNetworkIdle({ idleTime: 500 });
console.log(await page.$$eval('#lista li', lis => lis.map(li => li.textContent)));
await page.close();
await browser.disconnect();
