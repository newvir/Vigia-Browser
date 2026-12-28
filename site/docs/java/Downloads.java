import com.microsoft.playwright.*;
import java.nio.file.Paths;

public class Downloads {
  public static void main(String[] args) {
    try (Playwright pw = Playwright.create()) {
      Browser browser = pw.chromium().connectOverCDP("http://127.0.0.1:9222");
      Page page = browser.contexts().get(0).newPage();
      page.navigate("https://site.com/relatorios");
      Download d = page.waitForDownload(() -> page.click("#exportar"));
      d.saveAs(Paths.get("baixados", d.suggestedFilename()));
      System.out.println("baixado: " + d.suggestedFilename());
      page.close();
    }
  }
}
