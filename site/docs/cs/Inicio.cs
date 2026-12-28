using PuppeteerSharp;

var browser = await Puppeteer.ConnectAsync(new ConnectOptions { BrowserURL = "http://127.0.0.1:9222" });
var page = await browser.NewPageAsync();
await page.GoToAsync("https://site.com/login");
await page.TypeAsync("#usuario", "ana");
await page.TypeAsync("#senha", Environment.GetEnvironmentVariable("SITE_SENHA"));
await page.ClickAsync("button[type=submit]");
var painel = await page.WaitForSelectorAsync(".painel", new WaitForSelectorOptions { Visible = true });
Console.WriteLine(await painel.EvaluateFunctionAsync<string>("el => el.textContent"));
await page.ScreenshotAsync("painel.png");
await page.CloseAsync();
browser.Disconnect(); // o navegador do Vigia continua aberto
