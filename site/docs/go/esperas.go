package main

import (
	"context"
	"fmt"
	"log"

	"github.com/chromedp/chromedp"
	"github.com/chromedp/chromedp/remote"
)

func main() {
	alloc, cancel := remote.NewAllocator(context.Background(), "http://127.0.0.1:9222")
	defer cancel()
	ctx, cancel := chromedp.NewContext(alloc)
	defer cancel()

	err := chromedp.Do(ctx,
		chromedp.Navigate("https://site.com/produtos"),
		chromedp.WaitVisible("#lista li"), // espera um elemento aparecer
	)
	if err != nil {
		log.Fatal(err)
	}
	// espera uma condição em JavaScript
	if _, err := chromedp.Run(ctx, chromedp.Poll[bool](
		`document.querySelector('#status').textContent === 'pronto'`)); err != nil {
		log.Fatal(err)
	}
	nomes, err := chromedp.Run(ctx, chromedp.Evaluate[[]string](
		`[...document.querySelectorAll('#lista li')].map(li => li.textContent)`))
	if err != nil {
		log.Fatal(err)
	}
	fmt.Println(nomes)
}
