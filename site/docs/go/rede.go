package main

import (
	"context"
	"fmt"
	"log"

	"github.com/chromedp/cdproto/fetch"
	"github.com/chromedp/chromedp"
	"github.com/chromedp/chromedp/remote"
)

func main() {
	alloc, cancel := remote.NewAllocator(context.Background(), "http://127.0.0.1:9222")
	defer cancel()
	ctx, cancel := chromedp.NewContext(alloc)
	defer cancel()

	pausadas := chromedp.Events(ctx, fetch.RequestPaused) // assina antes de ligar
	_, err := chromedp.Call(ctx, fetch.Enable, fetch.EnableParams{
		Patterns: []*fetch.RequestPattern{{URLPattern: "*/api/produtos*"}, {URLPattern: "*.png"}},
	})
	if err != nil {
		log.Fatal(err)
	}
	go func() {
		for ev, err := range pausadas {
			if err != nil {
				return
			}
			if ev.ResourceType == "Image" { // bloqueia imagens
				chromedp.Call(ctx, fetch.FailRequest, fetch.FailRequestParams{RequestID: ev.RequestID, ErrorReason: "Failed"})
				continue
			}
			// responde a API com dados falsos, sem tocar no servidor
			chromedp.Call(ctx, fetch.FulfillRequest, fetch.FulfillRequestParams{
				RequestID:       ev.RequestID,
				ResponseCode:    200,
				ResponseHeaders: []*fetch.HeaderEntry{{Name: "Content-Type", Value: "application/json"}},
				Body:            []byte(`[{"nome": "Produto de teste"}]`),
			})
		}
	}()

	if err := chromedp.Do(ctx,
		chromedp.Navigate("https://site.com/produtos"),
		chromedp.WaitVisible("#lista li"),
	); err != nil {
		log.Fatal(err)
	}
	texto, _ := chromedp.Run(ctx, chromedp.Text("#lista li"))
	fmt.Println(texto)
}
