using PuppeteerSharp;

var browser = await Puppeteer.ConnectAsync(new ConnectOptions { BrowserURL = "http://127.0.0.1:9222" });
var page = await browser.NewPageAsync();
await page.SetRequestInterceptionAsync(true);
page.Request += async (_, e) =>
{
    if (e.Request.Url.Contains("/api/produtos"))       // dados falsos, sem tocar no servidor
        await e.Request.RespondAsync(new ResponseData
        {
            ContentType = "application/json",
            Body = "[{\"nome\": \"Produto de teste\"}]",
        });
    else if (e.Request.Url.EndsWith(".png"))           // bloqueia imagens
        await e.Request.AbortAsync();
    else
        await e.Request.ContinueAsync();
};
await page.GoToAsync("https://site.com/produtos");
var li = await page.WaitForSelectorAsync("#lista li");
Console.WriteLine(await li.EvaluateFunctionAsync<string>("el => el.textContent"));
await page.CloseAsync();
browser.Disconnect();
