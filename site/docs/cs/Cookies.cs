using System.Text.Json;
using PuppeteerSharp;

var browser = await Puppeteer.ConnectAsync(new ConnectOptions { BrowserURL = "http://127.0.0.1:9222" });
var page = await browser.NewPageAsync();
await page.GoToAsync("https://site.com/");
await page.SetCookieAsync(new CookieParam { Name = "sessao", Value = "abc123", Domain = "site.com" });
await page.GoToAsync("https://site.com/perfil");
Console.WriteLine(await page.EvaluateExpressionAsync<string>("document.querySelector('#quem').textContent"));

// guarda os cookies para a próxima execução
var cookies = await page.GetCookiesAsync();
await File.WriteAllTextAsync("sessao.json", JsonSerializer.Serialize(cookies));
// ...e depois carrega de volta
await page.SetCookieAsync(JsonSerializer.Deserialize<CookieParam[]>(await File.ReadAllTextAsync("sessao.json")));
await page.CloseAsync();
browser.Disconnect();
