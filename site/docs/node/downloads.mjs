import puppeteer from 'puppeteer-core';
import path from 'node:path';

const browser = await puppeteer.connect({ browserURL: 'http://127.0.0.1:9222' });
const cdp = await browser.target().createCDPSession();
await cdp.send('Browser.setDownloadBehavior', {
  behavior: 'allow', downloadPath: path.resolve('baixados'), eventsEnabled: true,
});
const terminou = new Promise(ok =>
  cdp.on('Browser.downloadProgress', e => e.state === 'completed' && ok(e)));

const page = await browser.newPage();
await page.goto('https://site.com/relatorios');
await page.click('#exportar');
await terminou;
console.log('baixado em', path.resolve('baixados'));
await page.close();
await browser.disconnect();
