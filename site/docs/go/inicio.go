package main

import (
	"context"
	"fmt"
	"log"
	"os"
	"time"

	"github.com/chromedp/chromedp"
	"github.com/chromedp/chromedp/remote"
)

func main() {
	alloc, cancel := remote.NewAllocator(context.Background(), "http://127.0.0.1:9222")
	defer cancel()
	ctx, cancel := chromedp.NewContext(alloc) // abre uma aba nova
	defer cancel()

	tctx, tcancel := context.WithTimeout(ctx, 10*time.Second) // limite para estes passos
	defer tcancel()
	err := chromedp.Do(tctx,
		chromedp.Navigate("https://site.com/login"),
		chromedp.SendKeys("#usuario", "ana"), // espera o campo e digita
		chromedp.SendKeys("#senha", os.Getenv("SITE_SENHA")),
		chromedp.Click("button[type=submit]"),
		chromedp.WaitVisible(".painel"),
	)
	if err != nil {
		log.Fatal(err)
	}
	texto, _ := chromedp.Run(ctx, chromedp.Text(".painel"))
	fmt.Println(texto)

	png, err := chromedp.Run(ctx, chromedp.FullScreenshot(90))
	if err != nil {
		log.Fatal(err)
	}
	os.WriteFile("painel.png", png, 0o644)
} // o cancel fecha a aba; o navegador do Vigia continua aberto
