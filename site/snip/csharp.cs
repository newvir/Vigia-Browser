using PuppeteerSharp;

var browser = await Puppeteer.ConnectAsync(new ConnectOptions { BrowserURL = "http://127.0.0.1:9222" });
var page = await browser.NewPageAsync();
await page.GoToAsync("https://example.com");
var h1 = await page.EvaluateExpressionAsync<string>("document.querySelector('h1').textContent");
Console.WriteLine($"{await page.GetTitleAsync()} {h1}");
await page.ScreenshotAsync("tela.png");
await page.CloseAsync();
browser.Disconnect(); // o navegador do Vigia continua aberto
