using PuppeteerSharp;

var browser = await Puppeteer.ConnectAsync(new ConnectOptions { BrowserURL = "http://127.0.0.1:9222" });
var page = await browser.NewPageAsync();
await page.GoToAsync("https://site.com/produtos");
await page.WaitForSelectorAsync("#lista li");                 // espera um elemento
await page.WaitForFunctionAsync("() => document.querySelector('#status').textContent === 'pronto'");
await page.WaitForNetworkIdleAsync(new WaitForNetworkIdleOptions { IdleTime = 500 });
var nomes = await page.EvaluateExpressionAsync<string[]>(
    "[...document.querySelectorAll('#lista li')].map(li => li.textContent)");
Console.WriteLine(string.Join(", ", nomes));
await page.CloseAsync();
browser.Disconnect();
