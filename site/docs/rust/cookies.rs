use chromiumoxide::cdp::browser_protocol::network::CookieParam;
use chromiumoxide::Browser;
use futures::StreamExt;

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let (browser, mut handler) = Browser::connect("http://127.0.0.1:9222").await?;
    tokio::spawn(async move { while handler.next().await.is_some() {} });

    let page = browser.new_page("https://site.com/").await?;
    page.set_cookie(CookieParam::new("sessao", "abc123")).await?;
    page.goto("https://site.com/perfil").await?;
    println!("{:?}", page.find_element("#quem").await?.inner_text().await?);

    // guarda os cookies para a próxima execução (serde_json)
    let cookies = page.get_cookies().await?;
    std::fs::write("sessao.json", serde_json::to_string(&cookies)?)?;
    page.close().await?;
    Ok(())
}
