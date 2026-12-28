use chromiumoxide::cdp::browser_protocol::browser::{
    DownloadProgressState, EventDownloadProgress, SetDownloadBehaviorBehavior, SetDownloadBehaviorParams,
};
use chromiumoxide::Browser;
use futures::StreamExt;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let (browser, mut handler) = Browser::connect("http://127.0.0.1:9222").await?;
    tokio::spawn(async move { while handler.next().await.is_some() {} });

    let pasta = std::fs::canonicalize(".")?.join("baixados");
    let mut progresso = browser.event_listener::<EventDownloadProgress>().await?;
    browser.execute(SetDownloadBehaviorParams::builder()
        .behavior(SetDownloadBehaviorBehavior::Allow)
        .download_path(pasta.to_string_lossy())
        .events_enabled(true)
        .build()?).await?;

    let page = browser.new_page("https://site.com/relatorios").await?;
    page.find_element("#exportar").await?.click().await?;
    while let Some(ev) = progresso.next().await {
        if ev.state == DownloadProgressState::Completed {
            println!("baixado em {}", pasta.display());
            break;
        }
    }
    page.close().await?;
    Ok(())
}
