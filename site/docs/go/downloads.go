package main

import (
	"context"
	"fmt"
	"log"
	"path/filepath"

	"github.com/chromedp/cdproto/browser"
	"github.com/chromedp/chromedp"
	"github.com/chromedp/chromedp/remote"
)

func main() {
	alloc, cancel := remote.NewAllocator(context.Background(), "http://127.0.0.1:9222")
	defer cancel()
	ctx, cancel := chromedp.NewContext(alloc)
	defer cancel()

	if err := chromedp.Do(ctx); err != nil {
		log.Fatal(err)
	}
	pasta, _ := filepath.Abs("baixados")
	ligado := true
	progresso := chromedp.BrowserEvents(ctx, browser.DownloadProgress)
	_, err := chromedp.CallBrowser(ctx, browser.SetDownloadBehavior, browser.SetDownloadBehaviorParams{
		Behavior: browser.SetDownloadBehaviorBehaviorAllow, DownloadPath: pasta, EventsEnabled: &ligado,
	})
	if err != nil {
		log.Fatal(err)
	}
	if err := chromedp.Do(ctx,
		chromedp.Navigate("https://site.com/relatorios"),
		chromedp.Click("#exportar"),
	); err != nil {
		log.Fatal(err)
	}
	for ev, err := range progresso {
		if err != nil {
			log.Fatal(err)
		}
		if ev.State == browser.DownloadProgressStateCompleted {
			fmt.Println("baixado em", pasta)
			break
		}
	}
}
