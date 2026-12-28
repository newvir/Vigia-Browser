use chromiumoxide::{Browser, Page};
use futures::StreamExt;
use std::time::Duration;

// espera uma expressão JavaScript ficar verdadeira
async fn esperar_js(page: &Page, js: &str, limite: Duration) -> Result<(), Box<dyn std::error::Error>> {
    let fim = tokio::time::Instant::now() + limite;
    while tokio::time::Instant::now() < fim {
        if page.evaluate(js).await?.into_value::<bool>().unwrap_or(false) {
            return Ok(());
        }
        tokio::time::sleep(Duration::from_millis(100)).await;
    }
    Err(format!("não ficou verdadeiro: {js}").into())
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let (browser, mut handler) = Browser::connect("http://127.0.0.1:9222").await?;
    tokio::spawn(async move { while handler.next().await.is_some() {} });

    let page = browser.new_page("https://site.com/produtos").await?;
    esperar_js(&page, "document.querySelector('#status').textContent === 'pronto'",
               Duration::from_secs(10)).await?;
    let nomes: Vec<String> = page
        .evaluate("[...document.querySelectorAll('#lista li')].map(li => li.textContent)")
        .await?
        .into_value()?;
    println!("{nomes:?}");
    page.close().await?;
    Ok(())
}
