import com.microsoft.playwright.*;
import com.microsoft.playwright.options.Cookie;
import java.nio.file.Paths;
import java.util.List;

public class Cookies {
  public static void main(String[] args) {
    try (Playwright pw = Playwright.create()) {
      Browser browser = pw.chromium().connectOverCDP("http://127.0.0.1:9222");
      BrowserContext ctx = browser.contexts().get(0);
      ctx.addCookies(List.of(new Cookie("sessao", "abc123").setDomain("site.com").setPath("/")));
      Page page = ctx.newPage();
      page.navigate("https://site.com/perfil");
      System.out.println(page.textContent("#quem"));
      // guarda cookies + localStorage para a próxima execução
      ctx.storageState(new BrowserContext.StorageStateOptions().setPath(Paths.get("sessao.json")));
      page.close();

      // depois: um contexto novo que já começa logado
      BrowserContext logado = browser.newContext(
          new Browser.NewContextOptions().setStorageStatePath(Paths.get("sessao.json")));
      Page p2 = logado.newPage();
      p2.navigate("https://site.com/perfil");
      System.out.println(p2.textContent("#quem"));
      logado.close();
    }
  }
}
