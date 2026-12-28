import com.microsoft.playwright.*;
import java.nio.file.Paths;

public class Exemplo {
  public static void main(String[] args) {
    try (Playwright pw = Playwright.create()) {
      Browser browser = pw.chromium().connectOverCDP("http://127.0.0.1:9222");
      Page page = browser.contexts().get(0).newPage();
      page.navigate("https://example.com");
      System.out.println(page.title() + " " + page.textContent("h1"));
      page.screenshot(new Page.ScreenshotOptions().setPath(Paths.get("tela.png")));
      page.close();
    }
  }
}
