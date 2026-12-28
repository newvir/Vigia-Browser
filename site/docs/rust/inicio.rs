use chromiumoxide::{element::Element, page::ScreenshotParams, Browser, Page};
use futures::StreamExt;
use std::time::Duration;

// o chromiumoxide não espera sozinho: tenta de 100 em 100 ms até o limite
async fn esperar(page: &Page, seletor: &str, limite: Duration) -> chromiumoxide::Result<Element> {
    let fim = tokio::time::Instant::now() + limite;
    loop {
        match page.find_element(seletor).await {
            Ok(el) => return Ok(el),
            Err(e) if tokio::time::Instant::now() >= fim => return Err(e),
            Err(_) => tokio::time::sleep(Duration::from_millis(100)).await,
        }
    }
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let (browser, mut handler) = Browser::connect("http://127.0.0.1:9222").await?;
    tokio::spawn(async move { while handler.next().await.is_some() {} });

    let page = browser.new_page("https://site.com/login").await?;
    page.find_element("#usuario").await?.click().await?.type_str("ana").await?;
    let senha = std::env::var("SITE_SENHA")?;
    page.find_element("#senha").await?.click().await?.type_str(&senha).await?;
    page.find_element("button[type=submit]").await?.click().await?;

    let painel = esperar(&page, ".painel", Duration::from_secs(10)).await?;
    println!("{}", painel.inner_text().await?.unwrap_or_default());
    page.save_screenshot(ScreenshotParams::default(), "painel.png").await?;
    page.close().await?; // fecha a aba; o navegador do Vigia continua aberto
    Ok(())
}
