import com.microsoft.playwright.*;
import java.nio.file.Paths;

public class Inicio {
  public static void main(String[] args) {
    try (Playwright pw = Playwright.create()) {
      Browser browser = pw.chromium().connectOverCDP("http://127.0.0.1:9222");
      Page page = browser.contexts().get(0).newPage();
      page.navigate("https://site.com/login");
      page.fill("#usuario", "ana");                 // espera o campo e digita
      page.fill("#senha", System.getenv("SITE_SENHA"));
      page.click("button[type=submit]");
      Locator painel = page.locator(".painel");
      painel.waitFor();                             // espera aparecer
      System.out.println(painel.textContent());
      page.screenshot(new Page.ScreenshotOptions().setPath(Paths.get("painel.png")));
      page.close();
    } // fecha só a conexão; o navegador do Vigia continua aberto
  }
}
