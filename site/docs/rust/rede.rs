use base64::Engine;
use chromiumoxide::cdp::browser_protocol::fetch::{
    EnableParams, EventRequestPaused, FailRequestParams, FulfillRequestParams, HeaderEntry, RequestPattern,
};
use chromiumoxide::cdp::browser_protocol::network::{ErrorReason, ResourceType};
use chromiumoxide::Browser;
use futures::StreamExt;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let (browser, mut handler) = Browser::connect("http://127.0.0.1:9222").await?;
    tokio::spawn(async move { while handler.next().await.is_some() {} });

    let page = browser.new_page("about:blank").await?;
    let mut pausadas = page.event_listener::<EventRequestPaused>().await?;
    page.execute(EnableParams::builder()
        .pattern(RequestPattern::builder().url_pattern("*/api/produtos*").build())
        .pattern(RequestPattern::builder().url_pattern("*.png").build())
        .build()).await?;

    let p = page.clone();
    tokio::spawn(async move {
        while let Some(ev) = pausadas.next().await {
            if ev.resource_type == ResourceType::Image { // bloqueia imagens
                let _ = p.execute(FailRequestParams::new(ev.request_id.clone(), ErrorReason::Failed)).await;
                continue;
            }
            // responde a API com dados falsos, sem tocar no servidor
            let corpo = base64::engine::general_purpose::STANDARD.encode(r#"[{"nome": "Produto de teste"}]"#);
            let resposta = FulfillRequestParams::builder()
                .request_id(ev.request_id.clone())
                .response_code(200)
                .response_header(HeaderEntry::new("Content-Type", "application/json"))
                .body(corpo)
                .build()
                .unwrap();
            let _ = p.execute(resposta).await;
        }
    });

    page.goto("https://site.com/produtos").await?;
    tokio::time::sleep(std::time::Duration::from_secs(1)).await; // a página busca a API depois de carregar
    println!("{:?}", page.find_element("#lista li").await?.inner_text().await?);
    page.close().await?;
    Ok(())
}
