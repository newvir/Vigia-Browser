use chromiumoxide::{page::ScreenshotParams, Browser};
use futures::StreamExt;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let (browser, mut handler) = Browser::connect("http://127.0.0.1:9222").await?;
    tokio::spawn(async move { while handler.next().await.is_some() {} });

    let page = browser.new_page("https://example.com").await?;
    let h1 = page.find_element("h1").await?.inner_text().await?;
    println!("{:?} {:?}", page.get_title().await?, h1);
    page.save_screenshot(ScreenshotParams::default(), "tela.png").await?;
    page.close().await?;
    Ok(())
}
