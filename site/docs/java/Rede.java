import com.microsoft.playwright.*;

public class Rede {
  public static void main(String[] args) {
    try (Playwright pw = Playwright.create()) {
      Browser browser = pw.chromium().connectOverCDP("http://127.0.0.1:9222");
      Page page = browser.contexts().get(0).newPage();
      // responde a API com dados falsos, sem tocar no servidor
      page.route("**/api/produtos*", route -> route.fulfill(new Route.FulfillOptions()
          .setContentType("application/json")
          .setBody("[{\"nome\": \"Produto de teste\"}]")));
      page.route("**/*.png", route -> route.abort()); // bloqueia imagens
      page.navigate("https://site.com/produtos");
      System.out.println(page.locator("#lista li").first().textContent());
      page.close();
    }
  }
}
