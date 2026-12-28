package main

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"os"

	"github.com/chromedp/cdproto/network"
	"github.com/chromedp/chromedp"
	"github.com/chromedp/chromedp/remote"
)

func main() {
	alloc, cancel := remote.NewAllocator(context.Background(), "http://127.0.0.1:9222")
	defer cancel()
	ctx, cancel := chromedp.NewContext(alloc)
	defer cancel()

	if err := chromedp.Do(ctx); err != nil { // abre a aba
		log.Fatal(err)
	}
	_, err := chromedp.Call(ctx, network.SetCookie, network.SetCookieParams{
		Name: "sessao", Value: "abc123", URL: "https://site.com/",
	})
	if err != nil {
		log.Fatal(err)
	}
	if err := chromedp.Do(ctx, chromedp.Navigate("https://site.com/perfil")); err != nil {
		log.Fatal(err)
	}
	quem, _ := chromedp.Run(ctx, chromedp.Text("#quem"))
	fmt.Println(quem)

	// guarda os cookies para a próxima execução
	res, err := chromedp.Call(ctx, network.GetCookies, network.GetCookiesParams{})
	if err != nil {
		log.Fatal(err)
	}
	dados, _ := json.Marshal(res.Cookies)
	os.WriteFile("sessao.json", dados, 0o600)
}
