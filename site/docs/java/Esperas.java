import com.microsoft.playwright.*;
import com.microsoft.playwright.options.LoadState;

public class Esperas {
  public static void main(String[] args) {
    try (Playwright pw = Playwright.create()) {
      Browser browser = pw.chromium().connectOverCDP("http://127.0.0.1:9222");
      Page page = browser.contexts().get(0).newPage();
      page.navigate("https://site.com/produtos");
      page.waitForSelector("#lista li");            // espera um elemento
      page.waitForFunction("() => document.querySelector('#status').textContent === 'pronto'");
      page.waitForLoadState(LoadState.NETWORKIDLE); // espera a rede parar
      System.out.println(page.locator("#lista li").allTextContents());
      page.close();
    }
  }
}
