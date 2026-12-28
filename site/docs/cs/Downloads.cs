using PuppeteerSharp;

var browser = await Puppeteer.ConnectAsync(new ConnectOptions { BrowserURL = "http://127.0.0.1:9222" });
var pasta = Path.GetFullPath("baixados");
var cdp = await browser.Target.CreateCDPSessionAsync();
var terminou = new TaskCompletionSource<bool>();
cdp.MessageReceived += (_, e) =>
{
    if (e.MessageID == "Browser.downloadProgress" && e.MessageData.ToString().Contains("\"completed\""))
        terminou.TrySetResult(true);
};
await cdp.SendAsync("Browser.setDownloadBehavior",
    new { behavior = "allow", downloadPath = pasta, eventsEnabled = true });

var page = await browser.NewPageAsync();
await page.GoToAsync("https://site.com/relatorios");
await page.ClickAsync("#exportar");
await terminou.Task;
Console.WriteLine($"baixado em {pasta}");
await page.CloseAsync();
browser.Disconnect();
