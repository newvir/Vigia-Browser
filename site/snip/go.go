package main

import (
	"context"
	"fmt"
	"log"
	"os"

	"github.com/chromedp/chromedp"
	"github.com/chromedp/chromedp/remote"
)

func main() {
	alloc, cancel := remote.NewAllocator(context.Background(), "http://127.0.0.1:9222")
	defer cancel()
	ctx, cancel := chromedp.NewContext(alloc)
	defer cancel()

	if err := chromedp.Do(ctx, chromedp.Navigate("https://example.com")); err != nil {
		log.Fatal(err)
	}
	titulo, _ := chromedp.Run(ctx, chromedp.Title())
	h1, _ := chromedp.Run(ctx, chromedp.Text("h1"))
	fmt.Println(titulo, h1)

	png, err := chromedp.Run(ctx, chromedp.FullScreenshot(90))
	if err != nil {
		log.Fatal(err)
	}
	os.WriteFile("tela.png", png, 0o644)
}
